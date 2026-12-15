from dataclasses import asdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AssetClass, Holding, Setting
from app.domain.valuation_strategy import ZERO, ValuationTrade, valuation_trade
from app.schemas.strategy import StrategyState
from app.services.errors import ServiceError


def local_today() -> date:
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()


def latest_completed_month() -> str:
    return (local_today().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")


async def strategy_setting(session: AsyncSession, *, lock: bool = False) -> Setting | None:
    statement = select(Setting)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    return await session.scalar(statement)


def read_strategy(setting: Setting | None) -> StrategyState | None:
    if setting is None or setting.valuation_strategy is None:
        return None
    return StrategyState.model_validate(setting.valuation_strategy)


def save_strategy(setting: Setting, state: StrategyState) -> None:
    setting.valuation_strategy = StrategyState.model_validate(
        state.model_dump(mode="json")
    ).model_dump(mode="json")


async def strategy_holding(session: AsyncSession, state: StrategyState) -> Holding:
    holding = await session.get(Holding, state.holding_id)
    if (
        holding is None or not holding.is_active or holding.trade_currency != "CNY"
        or not await session.scalar(select(AssetClass.is_active).where(AssetClass.id == holding.asset_class_id))
    ):
        raise ServiceError(409, "STRATEGY_HOLDING_UNAVAILABLE", "沪深 300 策略持仓不可用。")
    other = await session.scalar(
        select(Holding.id).where(
            Holding.asset_class_id == holding.asset_class_id,
            Holding.is_active.is_(True),
            Holding.id != holding.id,
        ).limit(1)
    )
    if other is not None:
        raise ServiceError(409, "STRATEGY_CLASS_SHARED", "沪深 300 策略需要单独的资产类别，且类别内只有一个启用持仓。")
    return holding


async def quote_for(session: AsyncSession, holding: Holding) -> Decimal | None:
    from app.services.rebalancing import _effective_inputs_for_holdings

    inputs, _ = await _effective_inputs_for_holdings(session, [holding])
    quote = inputs[f"price:{holding.symbol}"]
    return quote.value if quote.status in {"valid", "manual"} and quote.value and quote.value > 0 else None


def suggestion_for(state: StrategyState, holding: Holding, price: Decimal) -> ValuationTrade | None:
    if state.signal is None or state.signal.month != latest_completed_month():
        return None
    return valuation_trade(
        state.signal.percentile, price=price, quantity=holding.quantity,
        cash=state.csi_cash, pending_repo=state.csi_repo,
        lot=holding.lot_size, cycle=state.cycle,
    )


async def strategy_view(session: AsyncSession, state: StrategyState) -> dict:
    holding = await strategy_holding(session, state)
    price = await quote_for(session, holding)
    valid_signal = state.signal is not None and state.signal.month == latest_completed_month()
    trade = suggestion_for(state, holding, price) if price is not None else None
    return {
        "state": state,
        "symbol": holding.symbol,
        "completed_month": latest_completed_month(),
        "signal_current": valid_signal,
        "trade": {key: str(value) if isinstance(value, Decimal) else value for key, value in asdict(trade).items()} if trade else None,
        "csi_holdings_value": str(holding.quantity * price) if price is not None else None,
    }


async def apply_strategy_fill(
    session: AsyncSession, holding: Holding, *, after_quantity: Decimal,
    is_buy: bool, amount: Decimal | None, cny_fee: Decimal = ZERO,
) -> None:
    setting = await strategy_setting(session, lock=True)
    state = read_strategy(setting)
    if state is None:
        return
    if amount is None:
        raise ServiceError(422, "STRATEGY_SETTLEMENT_REQUIRED", "请填写实际卖出到账金额。")
    if holding.trade_currency not in {"CNY", "USD"}:
        raise ServiceError(422, "STRATEGY_UNSUPPORTED_CURRENCY", "资金池只支持人民币及美元成交。")
    is_csi = holding.id == state.holding_id
    field = "csi_cash" if is_csi else ("rebalance_usd" if holding.trade_currency == "USD" else "rebalance_cny")
    balance = getattr(state, field) + (-amount if is_buy else amount)
    if balance < ZERO or state.rebalance_cny < cny_fee:
        raise ServiceError(409, "STRATEGY_CASH_INSUFFICIENT", "该资金池余额不足，请先核对可用资金。")
    if is_csi:
        await strategy_holding(session, state)
        price = await quote_for(session, holding)
        trade = suggestion_for(state, holding, price) if price is not None else None
        cycle = state.cycle
        if is_buy:
            cycle.sell_completed = None
            cycle.sell_start = None
            cycle.sold = ZERO
            if trade and trade.action == "buy":
                if trade.target_quantity - after_quantity < holding.lot_size:
                    cycle.buy_completed = trade.tier
                    cycle.buy_pending = {tier: target for tier, target in cycle.buy_pending.items() if tier < trade.tier}
                else:
                    cycle.buy_pending[trade.tier] = trade.target_quantity
        else:
            cycle.buy_completed = None
            cycle.buy_pending.clear()
            if cycle.sell_start is None:
                cycle.sell_start = holding.quantity
            cycle.sold += holding.quantity - after_quantity
            if trade and trade.action == "sell" and (
                cycle.sold >= trade.target_quantity or after_quantity == ZERO
            ):
                cycle.sell_completed = trade.tier
    setattr(state, field, balance.quantize(Decimal(".000001")))
    state.rebalance_cny = (state.rebalance_cny - cny_fee).quantize(Decimal(".000001"))
    state.version += 1
    save_strategy(setting, state)
