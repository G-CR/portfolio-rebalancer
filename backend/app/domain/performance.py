"""Read-only performance of the invested sleeve, never account cash."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from typing import Iterable

ZERO = Decimal(0)
ONE = Decimal(1)
HALF = Decimal("0.5")
DAY = timedelta(days=1)
QUANTITY_TOLERANCE = Decimal("0.000000000001")


@dataclass(frozen=True)
class Position:
    holding_id: str
    symbol: str
    name: str
    quantity: Decimal
    value: Decimal | None


@dataclass(frozen=True)
class Point:
    day: date
    positions: tuple[Position, ...]
    valid: bool = True
    reason: str | None = None


@dataclass(frozen=True)
class Flow:
    on: date
    holding_id: str
    kind: str
    quantity: Decimal = ZERO
    price: Decimal = ZERO
    cash: Decimal | None = None
    fx: Decimal | None = None
    ratio: Decimal = ONE
    amount: Decimal = ZERO
    sequence: int = 0
    symbol: str = ""
    name: str = ""
    reason: str | None = None


@dataclass(frozen=True)
class Contribution:
    holding_id: str
    symbol: str
    name: str
    pnl: Decimal


@dataclass(frozen=True)
class Period:
    date_from: date
    date_to: date
    coverage_from: date | None = None
    coverage_to: date | None = None
    pnl: Decimal | None = None
    return_rate: Decimal | None = None
    complete: bool = False
    reason: str | None = None
    contributions: tuple[Contribution, ...] = ()
    # A separately labelled subtotal; never substitute it for complete P&L.
    partial_pnl: Decimal | None = None
    known_days: int = 0
    total_days: int = 0


@dataclass(frozen=True)
class Report:
    summary: Period
    days: tuple[Period, ...]
    months: tuple[Period, ...]
    years: tuple[Period, ...]


def missing(start: date, end: date, reason: str) -> Period:
    return Period(start, end, reason=reason)


def calculate_period(begin: Point, end: Point, flows: Iterable[Flow], opened_on: date | None) -> Period:
    first, last = begin.day + DAY, end.day
    if begin.day >= end.day:
        return missing(first, last, "no_interval")
    if opened_on is None or begin.day < opened_on:
        return missing(first, last, "ledger_not_open")
    if not begin.valid or not end.valid:
        return missing(first, last, begin.reason or end.reason or "snapshot_invalid")
    start = {p.holding_id: p for p in begin.positions}
    finish = {p.holding_id: p for p in end.positions}
    if len(start) != len(begin.positions) or len(finish) != len(end.positions):
        return missing(first, last, "snapshot_invalid")
    if any(not p.holding_id or p.value is None or p.value < ZERO or p.quantity < ZERO
           for p in (*begin.positions, *end.positions)):
        return missing(first, last, "snapshot_invalid")

    quantities = {key: pos.quantity for key, pos in start.items()}
    cash_by_id: dict[str, Decimal] = {}
    flow_names: dict[str, tuple[str, str]] = {}
    weighted_capital = ZERO
    length = Decimal((last - begin.day).days)
    applicable = sorted((f for f in flows if begin.day < f.on <= last),
                        key=lambda item: (item.on, item.sequence))
    for flow in applicable:
        if flow.reason:
            return missing(first, last, flow.reason)
        key = flow.holding_id
        if not key or flow.kind not in {"purchase", "sale", "dividend", "split"}:
            return missing(first, last, "manual_correction")
        flow_names[key] = (flow.symbol, flow.name)
        old = quantities.get(key, ZERO)
        capital = ZERO
        if flow.kind in {"purchase", "sale", "dividend"}:
            if flow.cash is None or flow.fx is None or flow.fx <= ZERO:
                return missing(first, last, "reference_fx_missing")
            cash_by_id[key] = cash_by_id.get(key, ZERO) + flow.cash
        if flow.kind == "purchase":
            quantities[key] = old + flow.quantity
            capital = flow.quantity * flow.price * flow.fx
        elif flow.kind == "sale":
            quantities[key] = old - flow.quantity
            if quantities[key] < -QUANTITY_TOLERANCE:
                return missing(first, last, "quantity_mismatch")
            capital = -flow.quantity * flow.price * flow.fx
        elif flow.kind == "dividend":
            # Paid to the cash account outside this invested sleeve.
            capital = -flow.amount * flow.fx
        elif flow.kind == "split":
            if flow.ratio <= ZERO:
                return missing(first, last, "quantity_mismatch")
            quantities[key] = old * flow.ratio
        weight = (Decimal((last - flow.on).days) + HALF) / length
        weighted_capital += weight * capital

    ids = set(start) | set(finish) | set(quantities) | set(cash_by_id)
    contributions = []
    for key in sorted(ids):
        a, b = start.get(key), finish.get(key)
        if abs(quantities.get(key, ZERO) - (b.quantity if b else ZERO)) > QUANTITY_TOLERANCE:
            return missing(first, last, "quantity_mismatch")
        value_start = a.value if a else ZERO
        value_end = b.value if b else ZERO
        pos = b or a
        symbol, name = (pos.symbol, pos.name) if pos else flow_names.get(key, (key, key))
        pnl = value_end - value_start + cash_by_id.get(key, ZERO)
        contributions.append(Contribution(key, symbol or key, name or symbol or key, pnl))

    pnl = sum((c.pnl for c in contributions), ZERO)
    denominator = sum((p.value for p in begin.positions), ZERO) + weighted_capital
    rate = pnl / denominator if denominator > ZERO else None
    if rate is not None and rate < -ONE:
        rate = None
    return Period(first, last, first, last, pnl, rate, True,
                  None if rate is not None else "return_denominator_invalid",
                  tuple(sorted(contributions, key=lambda c: (-abs(c.pnl), c.holding_id))))


def build_report(points: Iterable[Point], flows: Iterable[Flow], opened_on: date | None,
                 start: date, end: date) -> Report:
    if end < start:
        raise ValueError("start date must not be after end date")
    by_date = {p.day: p for p in points if p.day <= end}
    rows = tuple(flows)
    date_rows = []
    d = start
    while d <= end:
        before, after = by_date.get(d - DAY), by_date.get(d)
        if before is None or after is None:
            date_rows.append(missing(d, d, "snapshot_missing"))
        else:
            date_rows.append(calculate_period(before, after, rows, opened_on))
        d += DAY
    daily_map = {day.date_from: day for day in date_rows}
    chronological = sorted(by_date)

    def partial(a: date, b: date, reason: str | None) -> Period:
        known = [daily_map[a + DAY * n] for n in range((b - a).days + 1)
                 if daily_map[a + DAY * n].pnl is not None]
        contributions: dict[str, Contribution] = {}
        for row in known:
            for contribution in row.contributions:
                prev = contributions.get(contribution.holding_id)
                contributions[contribution.holding_id] = replace(
                    contribution, pnl=contribution.pnl + (prev.pnl if prev else ZERO))
        return Period(a, b, reason=reason,
                      contributions=tuple(sorted(contributions.values(), key=lambda c: (-abs(c.pnl), c.holding_id))),
                      partial_pnl=sum((r.pnl for r in known), ZERO) if known else None,
                      known_days=len(known), total_days=(b - a).days + 1)

    def period(a: date, b: date) -> Period:
        # Do not attribute a gap spanning before the requested window to this window.
        baseline_date = a - DAY
        if baseline_date not in by_date or (opened_on and baseline_date < opened_on):
            baseline_date = next((x for x in chronological if a <= x <= b
                                  and (opened_on is None or x >= opened_on)), None)
        terminal_date = next((x for x in reversed(chronological) if a <= x <= b), None)
        if baseline_date is None or terminal_date is None or baseline_date >= terminal_date:
            return partial(a, b, "snapshot_missing")
        result = calculate_period(by_date[baseline_date], by_date[terminal_date], rows, opened_on)
        if result.pnl is None:
            return partial(a, b, result.reason)
        actual_start = baseline_date + DAY
        wanted = [daily_map.get(actual_start + DAY * n) for n in range((terminal_date - baseline_date).days)]
        linked = ONE
        for row in wanted:
            if row is None or row.return_rate is None:
                linked = None
                break
            linked *= ONE + row.return_rate
        full_window = actual_start == a and terminal_date == b
        reason = ("partial_coverage" if not full_window else
                  "daily_gaps" if linked is None else None)
        linked_rate = (wanted[0].return_rate if len(wanted) == 1 and wanted[0] is not None
                       else None if linked is None else linked - ONE)
        return replace(result, date_from=a, date_to=b, return_rate=linked_rate,
                       complete=full_window and linked is not None, reason=reason,
                       known_days=sum(row is not None and row.pnl is not None for row in wanted),
                       total_days=(b - a).days + 1)

    months, years = [], []
    d = start
    while d <= end:
        next_month = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        last = min(end, next_month - DAY)
        months.append(period(d, last))
        d = last + DAY
    d = start
    while d <= end:
        last = min(end, date(d.year, 12, 31))
        years.append(period(d, last))
        d = last + DAY
    return Report(period(start, end), tuple(date_rows), tuple(months), tuple(years))
