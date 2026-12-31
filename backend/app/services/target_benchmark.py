"""Read-only adapter: verified transaction facts and weekday observations."""
from dataclasses import dataclass, replace
from datetime import date, datetime, time
from decimal import Decimal, localcontext
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.db.models import CostAdjustment, Holding, Snapshot
from app.domain.book_performance import BookPoint, normalize_weekday_observations
from app.domain.target_benchmark import (
    BenchmarkReport, CashEvent, Observation, ZERO, ONE, QUANTITY_TOLERANCE, build_benchmark,
)
from app.services.performance import _decimal, snapshot_book_point, live_book_point

SHANGHAI = ZoneInfo("Asia/Shanghai")


def event_from_adjustment(row, currency: str) -> CashEvent | None:
    before, after = row.before_quantity, row.after_quantity
    kind, data = row.operation_type, row.input_summary or {}
    if kind in {"MANUAL_CORRECTION", "RESTORE"} and before == after:
        return None
    recorded_day = row.created_at.astimezone(SHANGHAI).date()
    fallback = not data.get("trade_date")
    try:
        trade_day = recorded_day if fallback else date.fromisoformat(data["trade_date"])
    except (ValueError, TypeError):
        trade_day = recorded_day
        invalid_date = True
    else:
        invalid_date = trade_day > recorded_day
    common = dict(day=trade_day if not invalid_date else recorded_day, recorded_at=row.created_at,
                  holding_id=str(row.holding_id), before_quantity=before,
                  after_quantity=after, fallback_date=fallback)
    def missing(reason: str) -> CashEvent:
        return CashEvent(amount=None, reason=reason, **common)

    if invalid_date:
        return missing("trade_date_invalid")
    if kind not in {"PURCHASE", "SELL"}:
        return missing("manual_correction")
    qty = _decimal(data.get("quantity"))
    delta = after-before if kind == "PURCHASE" else before-after
    if qty is None or qty <= ZERO or abs(delta-qty) > QUANTITY_TOLERANCE:
        return missing("quantity_mismatch")
    with localcontext() as ctx:
        ctx.prec = 80
        if kind == "SELL":
            proceeds = _decimal(data.get("net_proceeds_trade_currency"))
            fx = ONE if currency == "CNY" else _decimal(data.get("reference_fx"))
            if proceeds is None or proceeds < ZERO:
                return missing("transaction_amount_missing")
            if fx is None or fx <= ZERO:
                return missing("reference_fx_missing")
            return CashEvent(amount=-(proceeds*fx), **common)

        price = _decimal(data.get("price"))
        gross = (_decimal(data["actual_trade_amount"]) if data.get("actual_trade_amount") is not None
                 else qty*price if price is not None and price > ZERO else None)
        if gross is None or gross <= ZERO:
            return missing("transaction_amount_missing")
        fx = ONE if currency == "CNY" else _decimal(data.get("fee_conversion_fx"))
        if fx is None or fx <= ZERO:
            return missing("reference_fx_missing")
        fee = _decimal(data.get("resolved_fee_cny"))
        if fee is None:
            native = _decimal(data.get("resolved_fee"))
            if native is not None:
                if data.get("fee_currency") == "CNY":
                    fee = native
                elif data.get("fee_currency") == currency:
                    fee = native*fx
        if fee is None or fee < ZERO:
            return missing("reference_fx_missing")
        return CashEvent(amount=gross*fx+fee, **common)


def current_scope_events(rows, current_ids: set[str]) -> list[CashEvent]:
    return [event for row,currency in rows if str(row.holding_id) in current_ids
            if (event := event_from_adjustment(row,currency)) is not None]


@dataclass(frozen=True)
class TimedBookPoint(BookPoint):
    captured_at: datetime | None = None


def _current_book_point(point: BookPoint, captured_at: datetime,
                        current_ids: set[str]) -> TimedBookPoint:
    return TimedBookPoint(point.day, tuple(p for p in point.positions if p.holding_id in current_ids),
                          point.valid, point.quality, point.outside_session, point.provisional,
                          captured_at)


def select_current_observation(point: BookPoint, captured_at: datetime,
                               current_ids: set[str]) -> Observation | None:
    if not point.valid:
        return None
    positions = [p for p in point.positions if p.holding_id in current_ids]
    if any(p.quantity is None or p.quantity < ZERO or p.cost+p.pnl < ZERO for p in positions):
        return None
    quantities = {p.holding_id:p.quantity for p in positions}
    with localcontext() as ctx:
        ctx.prec = 80
        value = sum((p.cost+p.pnl for p in positions), ZERO)
    if len(quantities) != len(positions):
        return None
    return Observation(point.day, captured_at, value, quantities, point.provisional)


async def get_target_benchmark(session: AsyncSession, annual_rate: Decimal) -> BenchmarkReport:
    now = datetime.now(ZoneInfo(get_settings().timezone))
    today = now.date()
    current_keys = list(await session.scalars(
        select(Holding.id).where(Holding.is_active.is_(True), Holding.quantity > ZERO)))
    current_ids = {str(key) for key in current_keys}
    if not current_ids:
        return build_benchmark([], [], annual_rate)
    snapshots = list(await session.scalars(
        select(Snapshot).options(selectinload(Snapshot.items))
        .where(Snapshot.snapshot_type=="daily", Snapshot.local_date <= today)
        .order_by(Snapshot.captured_at)))
    timed = [(s.captured_at, _current_book_point(snapshot_book_point(s),s.captured_at,current_ids))
             for s in snapshots]
    # As with the calendar, the early morning saved capture belongs to the
    # previous weekday. Only use current live marks after opening.
    if today.weekday()<5 and now.time() >= time(9,30):
        live = await live_book_point(session,today)
        if live.valid:
            marked = _current_book_point(live,now,current_ids)
            timed.append((now,replace(marked,provisional=True)))
    normalized=normalize_weekday_observations(timed)
    observations = [observation for point in normalized
                    if point.day.weekday()<5 and point.captured_at is not None
                    if (observation:=select_current_observation(point,point.captured_at,current_ids)) is not None]
    if not observations:
        return build_benchmark([], [], annual_rate)

    rows = (await session.execute(select(CostAdjustment,Holding.trade_currency).join(Holding)
            .where(CostAdjustment.holding_id.in_(current_keys))
            .order_by(CostAdjustment.created_at,CostAdjustment.id))).all()
    events = current_scope_events(rows,current_ids)
    return build_benchmark(observations,events,annual_rate)
