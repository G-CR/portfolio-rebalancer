import calendar
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.schemas.strategy import BalanceReconciliation, Balances, MonthlyAllocation, StrategySetup, StrategyState, ValuationSignal
from app.services.errors import ServiceError
from app.services.valuation_strategy import (
    latest_completed_month, local_today, read_strategy, save_strategy,
    strategy_holding, strategy_setting, strategy_view,
)

router = APIRouter(prefix="/strategy", tags=["strategy"])


@router.get("")
async def get_strategy(session: AsyncSession = Depends(get_session)):
    state = read_strategy(await strategy_setting(session))
    if state is None:
        return None
    try:
        return await strategy_view(session, state)
    except ServiceError as exc:
        raise HTTPException(exc.status_code, detail=exc.to_detail()) from exc


async def write_strategy(session: AsyncSession, operation):
    try:
        async with session.begin():
            setting = await strategy_setting(session, lock=True)
            if setting is None:
                raise HTTPException(409, "应用设置尚未初始化。")
            current = read_strategy(setting)
            updated = await operation(current)
            save_strategy(setting, updated)
            return await strategy_view(session, updated)
    except ServiceError as exc:
        raise HTTPException(exc.status_code, detail=exc.to_detail()) from exc


def require_strategy(state: StrategyState | None) -> StrategyState:
    if state is None:
        raise HTTPException(409, "请先启用 V1.5。")
    return state


@router.post("/setup")
async def setup_strategy(payload: StrategySetup, session: AsyncSession = Depends(get_session)):
    async def update(current):
        if current is not None:
            raise HTTPException(409, "V1.5 已启用。")
        state = StrategyState(**payload.model_dump())
        await strategy_holding(session, state)
        return state

    return await write_strategy(session, update)


@router.post("/contribution")
async def record_contribution(payload: MonthlyAllocation, session: AsyncSession = Depends(get_session)):
    async def update(current):
        state = require_strategy(current)
        if payload.month in state.contributions:
            if payload.amount == state.contributions[payload.month]:
                return state
            raise HTTPException(409, "该月已登记，请通过余额核对处理差额。")
        if payload.month > local_today().strftime("%Y-%m"):
            raise HTTPException(422, "只能登记本月或之前的资金。")
        csi_share = payload.amount / 5
        state.csi_cash += csi_share
        state.rebalance_cny += payload.amount - csi_share
        state.contributions[payload.month] = payload.amount
        state.version += 1
        return state

    return await write_strategy(session, update)


@router.put("/balances")
async def reconcile_balances(payload: BalanceReconciliation, session: AsyncSession = Depends(get_session)):
    async def update(current):
        state = require_strategy(current)
        if payload.expected_version != state.version:
            raise HTTPException(409, "余额已变化，请刷新后重新核对。")
        event = {"note": payload.note, "at": datetime.now(timezone.utc).isoformat()}
        for field in Balances.model_fields:
            event[f"before_{field}"] = str(getattr(state, field))
            event[f"after_{field}"] = str(getattr(payload, field))
            setattr(state, field, getattr(payload, field))
        state.balance_events.append(event)
        state.version += 1
        return state

    return await write_strategy(session, update)


@router.put("/signal")
async def record_signal(payload: ValuationSignal, session: AsyncSession = Depends(get_session)):
    async def update(current):
        state = require_strategy(current)
        observation = payload.observation_date
        month_end = date(observation.year, observation.month, calendar.monthrange(observation.year, observation.month)[1])
        if (
            payload.month != latest_completed_month() or observation.strftime("%Y-%m") != payload.month
            or (month_end - observation).days > 10 or observation.weekday() >= 5
        ):
            raise HTTPException(422, "请填写最近已结束月份的最后交易日及其十年 PE 分位。")
        if state.signal is not None and state.signal.source != payload.source:
            raise HTTPException(409, "请沿用已登记的估值数据来源和统计口径。")
        state.signal = payload
        state.version += 1
        return state

    return await write_strategy(session, update)
