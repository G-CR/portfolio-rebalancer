"""Read-only invested-asset price/FX performance from existing snapshots and adjustments.

No schema change, dividend assumption, or backfilled trade FX. Sale proceeds
are used only when explicitly recorded; older missing intervals stay incomplete.
"""
from bisect import bisect_left
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.db.models import CostAdjustment, Holding, Snapshot
from app.domain.performance import Flow, Point, Position, build_report
from app.schemas.performance import PerformanceResponse
from app.services.errors import ServiceError

DAY = timedelta(days=1)
MAX_DAYS = 3660
ZERO = Decimal(0)
ONE = Decimal(1)


def snapshot_point(snapshot) -> Point:
    reason = ("snapshot_invalid" if not snapshot.data_complete or not snapshot.items else
              "snapshot_stale" if snapshot.has_stale_data else
              "snapshot_manual" if snapshot.has_manual_data else None)
    positions = tuple(Position(str(row.holding_id) if row.holding_id else "",
                               row.symbol, row.holding_name, row.quantity, row.market_value_cny)
                      for row in snapshot.items)
    return Point(snapshot.local_date, positions, reason is None, reason)


def _decimal(raw):
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return value if value.is_finite() else None


def adjustment_flows(rows, snapshots) -> list[Flow]:
    """Use the real capture timestamps rather than calendar/trading-day guesses."""
    ordered = sorted(snapshots, key=lambda s: s.captured_at)
    if len(ordered) < 2:
        return []
    captures = [s.captured_at for s in ordered]
    flows = []
    for seq, (row, symbol, name, currency) in enumerate(rows):
        i = bisect_left(captures, row.created_at)
        if i == 0 or i >= len(ordered):
            continue
        common = dict(on=ordered[i].local_date, holding_id=str(row.holding_id),
                      sequence=seq, symbol=symbol, name=name)
        data = row.input_summary
        # Correcting cost is not a cash flow. The snapshot quantity checks still
        # protect against an actual change mistakenly recorded as a correction.
        if row.operation_type in {"MANUAL_CORRECTION", "RESTORE"} and row.before_quantity == row.after_quantity:
            continue
        if row.operation_type == "SELL":
            proceeds = _decimal(data.get("net_proceeds_trade_currency"))
            quantity = _decimal(data.get("quantity"))
            fx = ONE if currency == "CNY" else _decimal(data.get("reference_fx"))
            if proceeds is None or proceeds < ZERO:
                flows.append(Flow(kind="unknown", reason="transaction_amount_missing", **common))
            elif quantity is None or quantity <= ZERO or row.before_quantity - row.after_quantity != quantity:
                flows.append(Flow(kind="unknown", reason="quantity_mismatch", **common))
            elif fx is None or fx <= ZERO:
                flows.append(Flow(kind="unknown", reason="reference_fx_missing", **common))
            else:
                flows.append(Flow(kind="sale", quantity=quantity, price=proceeds / quantity,
                                  cash=proceeds * fx, fx=fx, **common))
            continue
        if row.operation_type != "PURCHASE":
            flows.append(Flow(kind="unknown", reason="manual_correction", **common))
            continue
        quantity = _decimal(data.get("quantity"))
        price = _decimal(data.get("price"))
        if (quantity is None or quantity <= ZERO or price is None or price <= ZERO
                or row.after_quantity - row.before_quantity != quantity):
            flows.append(Flow(kind="unknown", reason="quantity_mismatch", **common))
            continue
        gross = _decimal(data.get("actual_trade_amount")) if data.get("actual_trade_amount") is not None else quantity * price
        if gross is None or gross <= ZERO:
            flows.append(Flow(kind="unknown", reason="transaction_amount_missing", **common))
            continue
        fx = ONE if currency == "CNY" else _decimal(data.get("fee_conversion_fx"))
        fee = _decimal(data.get("resolved_fee_cny"))
        if fee is None:
            native_fee = _decimal(data.get("resolved_fee"))
            if native_fee is not None:
                if data.get("fee_currency") == "CNY":
                    fee = native_fee
                elif data.get("fee_currency") == currency and fx is not None:
                    fee = native_fee * fx
        if fx is None or fx <= ZERO or fee is None or fee < ZERO:
            flows.append(Flow(kind="unknown", reason="reference_fx_missing", **common))
            continue
        flows.append(Flow(kind="purchase", quantity=quantity, price=gross / quantity,
                          cash=-(gross * fx + fee), fx=fx, **common))
    return flows


async def get_performance(session: AsyncSession, from_date: date | None = None,
                          to_date: date | None = None) -> PerformanceResponse:
    today = datetime.now(ZoneInfo(get_settings().timezone)).date()
    end = to_date or today
    if end > today:
        raise ServiceError(422, "PERFORMANCE_DATE_RANGE", "结束日期不能晚于今天。")
    base_filter = (Snapshot.snapshot_type == "daily", Snapshot.local_date <= end)
    first = await session.scalar(select(func.min(Snapshot.local_date)).where(*base_filter))
    if from_date is None:
        floor = end - timedelta(days=MAX_DAYS - 1)
        start = min(max(floor, first + DAY), end) if first else end
    else:
        start = from_date
    if start < date(1900, 1, 1) or start > end or (end - start).days >= MAX_DAYS:
        raise ServiceError(422, "PERFORMANCE_DATE_RANGE", "起止日期无效，查询最多3660天。")
    latest = await session.scalar(select(func.max(Snapshot.local_date)).where(
        Snapshot.snapshot_type == "daily", Snapshot.local_date <= today))
    snapshots = list(await session.scalars(select(Snapshot).options(selectinload(Snapshot.items)).where(
        *base_filter, Snapshot.local_date >= start - DAY).order_by(Snapshot.local_date)))
    flows = []
    if len(snapshots) >= 2:
        captures = [s.captured_at for s in snapshots]
        rows = (await session.execute(
            select(CostAdjustment, Holding.symbol, Holding.name, Holding.trade_currency)
            .join(Holding, Holding.id == CostAdjustment.holding_id)
            .where(CostAdjustment.created_at > min(captures),
                   CostAdjustment.created_at <= max(captures))
            .order_by(CostAdjustment.created_at, CostAdjustment.id))).all()
        flows = adjustment_flows(rows, snapshots)
    report = build_report([snapshot_point(s) for s in snapshots], flows, first, start, end)
    return PerformanceResponse.from_report(report, first, latest)
