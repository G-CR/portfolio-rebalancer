"""Read-only daily snapshot and effective ledger performance."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.db.ledger_models import LedgerEntry, LedgerPeriod
from app.db.models import Holding, Snapshot
from app.domain.performance import Flow, Point, Position, build_report
from app.schemas.performance import PerformanceResponse
from app.services.errors import ServiceError

DAY = timedelta(days=1)
MAX_DAYS = 3660
SHANGHAI = ZoneInfo("Asia/Shanghai")


def snapshot_point(snapshot) -> Point:
    reason = ("snapshot_invalid" if not snapshot.data_complete or not snapshot.items else
              "snapshot_stale" if snapshot.has_stale_data else
              "snapshot_manual" if snapshot.has_manual_data else None)
    positions = tuple(Position(str(row.holding_id) if row.holding_id else "",
                               row.symbol, row.holding_name, row.quantity, row.market_value_cny)
                      for row in snapshot.items)
    return Point(snapshot.local_date, positions, reason is None, reason)


def ledger_flows(rows, capture_by_day: dict[date, datetime]) -> list[Flow]:
    """Allocate by snapshot boundary; same-day entry timestamp is observable, not fill time.

    A backfilled dated event without its intraday timestamp is attributed after
    that day's snapshot; quantity reconciliation rejects incompatible intervals.
    """
    reversed_ids = {entry.reverses_id for entry, _, _ in rows if entry.kind == "reversal"}
    flows = []
    for entry, symbol, name in rows:
        if entry.kind == "reversal" or entry.id in reversed_ids:
            continue
        on = entry.occurred_on
        created_day = entry.created_at.astimezone(SHANGHAI).date()
        capture = capture_by_day.get(on)
        if created_day != on or capture is None or entry.created_at > capture:
            on += DAY
        flows.append(Flow(on=on, holding_id=str(entry.holding_id), kind=entry.kind,
                          quantity=entry.quantity, price=entry.price, cash=entry.reference_cash_flow_cny,
                          fx=entry.reference_fx, ratio=entry.ratio, amount=entry.amount,
                          sequence=entry.sequence, symbol=symbol or "", name=name or ""))
    return flows


async def get_performance(session: AsyncSession, from_date: date | None = None,
                          to_date: date | None = None) -> PerformanceResponse:
    today = datetime.now(ZoneInfo(get_settings().timezone)).date()
    end = to_date or today
    if end > today:
        raise ServiceError(422, "PERFORMANCE_DATE_RANGE", "结束日期不能晚于今天。")
    ledger = await session.scalar(select(LedgerPeriod).where(LedgerPeriod.singleton == 1))
    opened_on = ledger.opened_on if ledger else None
    base_filter = (Snapshot.snapshot_type == "daily", Snapshot.local_date <= end)
    if from_date is None:
        floor = max(end - timedelta(days=MAX_DAYS - 1), opened_on or end - timedelta(days=MAX_DAYS - 1))
        first = await session.scalar(select(func.min(Snapshot.local_date)).where(
            *base_filter, Snapshot.local_date >= floor))
        start = min(first + DAY, end) if first else end
    else:
        start = from_date
    if start < date(1900, 1, 1) or start > end or (end - start).days >= MAX_DAYS:
        raise ServiceError(422, "PERFORMANCE_DATE_RANGE", "起止日期无效，查询最多3660天。")
    latest = await session.scalar(select(func.max(Snapshot.local_date)).where(
        Snapshot.snapshot_type == "daily", Snapshot.local_date <= today))
    snapshots = list(await session.scalars(select(Snapshot).options(selectinload(Snapshot.items)).where(
        *base_filter, Snapshot.local_date >= start - DAY).order_by(Snapshot.local_date)))
    flows = []
    if ledger:
        # Reversals may have been recorded later; resolve them across the entire
        # ledger before selecting interval flows. This is current effective history.
        rows = (await session.execute(select(LedgerEntry, Holding.symbol, Holding.name).join(
            Holding, Holding.id == LedgerEntry.holding_id).where(
            LedgerEntry.period_id == ledger.id).order_by(LedgerEntry.occurred_on, LedgerEntry.sequence))).all()
        flows = ledger_flows(rows, {s.local_date: s.captured_at for s in snapshots})
    report = build_report([snapshot_point(s) for s in snapshots], flows, opened_on, start, end)
    return PerformanceResponse.from_report(report, opened_on, latest)
