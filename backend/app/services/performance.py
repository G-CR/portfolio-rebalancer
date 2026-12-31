"""Read-only book-P&L movement from stored snapshot valuations and live holdings.
Legacy transaction-flow helpers remain for compatibility, but the report
uses only observed account book P&L and requires no historical sale proceeds.
"""
from bisect import bisect_left
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation, localcontext
from hashlib import sha256
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.db.models import CostAdjustment, Holding, Snapshot
from app.domain.performance import Flow, Point, Position
from app.domain.book_performance import BookPoint, BookPosition, build_book_report, normalize_weekday_observations, defer_weekend_adjustments, merge_preopen_live, previous_weekday
from app.services.analytics import get_portfolio_analytics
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


def _quality(stale: bool, manual: bool) -> str | None:
    return "snapshot_stale" if stale else "snapshot_manual" if manual else None


def snapshot_book_point(snapshot) -> BookPoint:
    if not snapshot.data_complete:
        return BookPoint(snapshot.local_date, (), valid=False, quality="snapshot_invalid")
    if snapshot.has_stale_data or any("stale" in (
            getattr(item,"price_status",None),getattr(item,"fx_status",None)) for item in snapshot.items):
        return BookPoint(snapshot.local_date, (), valid=False, quality="snapshot_stale")
    holdings: dict[str, BookPosition] = {}
    with localcontext() as ctx:
        ctx.prec = 200
        for item in snapshot.items:
            pnl, cost = _decimal(item.unrealized_pnl_amount_cny), _decimal(item.cost_value_cny)
            market = _decimal(item.market_value_cny)
            if pnl is None and market is not None and cost is not None:
                pnl = market - cost
            if cost is None and market is not None and pnl is not None:
                cost = market - pnl
            if pnl is None or cost is None or cost < ZERO:
                return BookPoint(snapshot.local_date, (), valid=False, quality="snapshot_invalid")
            # Deleted legacy holdings can lose their FK. Use an opaque stable key
            # for their historical attribution; aggregate duplicates safely.
            key = str(item.holding_id) if item.holding_id else "archived-" + sha256(
                ("|".join((item.symbol, item.account_name, item.trade_currency))).encode()
            ).hexdigest()
            previous = holdings.get(key)
            quantity = _decimal(getattr(item,"quantity",None))
            unit_cost = _decimal(getattr(item,"average_cost_price",None))
            native_cost = quantity * unit_cost if quantity is not None and unit_cost is not None else None
            if previous:
                quantity = quantity + previous.quantity if quantity is not None and previous.quantity is not None else None
                native_cost = native_cost + previous.native_cost if native_cost is not None and previous.native_cost is not None else None
            holdings[key] = BookPosition(key, item.symbol, item.holding_name,
                                         pnl + (previous.pnl if previous else ZERO),
                                         cost + (previous.cost if previous else ZERO),
                                         quantity,native_cost)
    return BookPoint(snapshot.local_date, tuple(holdings.values()),
                     quality=_quality(snapshot.has_stale_data, snapshot.has_manual_data))


async def live_book_point(session: AsyncSession, today: date) -> BookPoint:
    try:
        analytics = await get_portfolio_analytics(session)
    except ServiceError as exc:
        if exc.code != "PORTFOLIO_DATA_INCOMPLETE":
            raise
        return BookPoint(today, (), valid=False, quality="current_holdings_unavailable")
    if analytics.has_stale_data:
        return BookPoint(today, (), valid=False, quality="current_market_data_stale")
    positions = []
    for item in analytics.holdings:
        pnl, cost = _decimal(item.unrealized_pnl), _decimal(item.cost_cny)
        if pnl is None or cost is None or cost < ZERO:
            return BookPoint(today, (), valid=False, quality="current_holdings_unavailable")
        positions.append(BookPosition(str(item.holding_id), item.symbol, item.name, pnl, cost,
                                      _decimal(getattr(item,"quantity",None)),
                                      _decimal(getattr(item,"cost_trade_currency",None))))
    return BookPoint(today, tuple(positions),
                     quality=_quality(analytics.has_stale_data, analytics.has_manual_data))


async def get_performance(session: AsyncSession, from_date: date | None = None,
                          to_date: date | None = None, *, allow_provisional: bool = True) -> PerformanceResponse:
    now = datetime.now(ZoneInfo(get_settings().timezone))
    today = now.date()
    end = to_date or today
    if end > today:
        raise ServiceError(422, "PERFORMANCE_DATE_RANGE", "截止日期不能晚于今天。")
    if end < date(1900, 1, 1) or (from_date is not None and
            (from_date < date(1900, 1, 1) or from_date > end or (end - from_date).days >= MAX_DAYS)):
        raise ServiceError(422, "PERFORMANCE_DATE_RANGE", "起止日期无效，查询最多3660天。")
    # Friday may be captured late on Saturday/Sunday or before Monday opens.
    # Read through Monday for a Friday/weekend end date, then filter by
    # attributed date so later Monday intraday observations never enter Friday.
    lookahead = 3 if end.weekday()==4 else 2 if end.weekday()==5 else 1
    query_end = min(today, end + DAY*lookahead)
    base_filter = (Snapshot.snapshot_type == "daily", Snapshot.local_date <= query_end)
    first = await session.scalar(select(func.min(Snapshot.local_date)).where(*base_filter))
    latest = await session.scalar(select(func.max(Snapshot.local_date)).where(
        Snapshot.snapshot_type == "daily", Snapshot.local_date <= today))
    snapshots = list(await session.scalars(select(Snapshot).options(selectinload(Snapshot.items)).where(
        *base_filter).order_by(Snapshot.local_date)))
    observations = [(s.captured_at, snapshot_book_point(s)) for s in snapshots]
    previous_day = previous_weekday(today)
    closed_window = today.weekday()>=5 or now.time()<time(9,30)
    current = None
    frozen_live = False
    if closed_window:
        # Historical snapshots retain their weekday attribution rules. Track
        # successful saved observations attributed to an earlier day.
        finalized_days: set[date] = set()
        normalized = normalize_weekday_observations(observations, finalized_days=finalized_days)
        finalized = previous_day in finalized_days and any(
            p.day==previous_day and p.valid for p in normalized)
        provisional_slice = (allow_provisional and previous_day<=end<today and not finalized
                             and any(p.valid and p.day<=previous_day for p in normalized))
        if end==today or provisional_slice:
            current = await live_book_point(session,today)
            normalized, frozen_live = merge_preopen_live(normalized,current,previous_day,finalized)
    else:
        if end==today:
            current = await live_book_point(session,today)
            observations.append((now,current))
        normalized = normalize_weekday_observations(observations)
    raw_points = [point for point in normalized if point.day <= end]
    projected = defer_weekend_adjustments(normalized)
    points = [point for point in projected if point.day <= end]
    effective_first = min((point.day for point in raw_points), default=None)
    # A failed current read must not be masked by a known but partial
    # weekend adjustment projected onto today's date.
    if end==today and current is not None and not current.valid and today.weekday()<5:
        points=[point for point in points if point.day!=today]+[current]
    elif (end==today and closed_window and today.weekday()<5 and current is not None
          and current.valid and not any(p.day==today and p.valid for p in points)):
        # No new session yet is not a missing-data error. Real pre-open
        # edits (including deferred weekend edits) still have an observation.
        points=[point for point in points if point.day!=today]+[
            BookPoint(today,(),valid=False,quality="market_not_open")]
    if from_date is None:
        floor = end - timedelta(days=MAX_DAYS - 1)
        start = min(max(floor, effective_first), end) if effective_first else end
    else:
        start = from_date
    report = build_book_report(points, effective_first, start, end,
                               require_end=(end==today and current is not None and not current.valid),
                               cumulative=(from_date is None), weekdays_only=True)
    # On the weekend itself the cumulative card remains the actual current
    # holding book P&L. The calendar/month/year allocation waits until Monday,
    # with a visible pending label rather than silently discarding that amount.
    pending = (from_date is None and end==today and current is not None and current.valid
               and today.weekday()>=5 and any(p.valid and p.day>end for p in projected))
    if pending:
        actual = build_book_report(raw_points,effective_first,start,end,cumulative=True,weekdays_only=True)
        report = replace(report,summary=replace(actual.summary,complete=False,reason="pending_weekday_adjustment"))
    if from_date is None and end==today and frozen_live and current is not None and current.valid:
        # Use the actual holding book P&L for the cumulative card, without
        # reopening yesterday or adding a pre-open calendar entry. Any
        # quote/FX movement after the close belongs to the next session.
        actual=build_book_report([p for p in points if p.day!=today]+[current],
                                 effective_first,start,end,cumulative=True,weekdays_only=True)
        last=next((p for p in reversed(points) if p.valid),None)
        changed=last is not None and {p.holding_id:(p.pnl,p.cost) for p in last.positions} != {
            p.holding_id:(p.pnl,p.cost) for p in current.positions}
        summary=replace(actual.summary,complete=False,reason="pending_premarket_valuation") if changed else actual.summary
        report=replace(report,summary=summary)
    return PerformanceResponse.from_report(report, first, latest)
