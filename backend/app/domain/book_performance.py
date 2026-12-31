"""Observed holdings' book-P&L changes; no historical trade cash-flow reconstruction.

Each point is the aggregate unrealized P&L at observation time. The first
recorded year uses a zero opening book-P&L by convention, not a fictitious
market return. Missing days stay blank; the next observation spans the gap.
"""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal, localcontext
from typing import Iterable
from zoneinfo import ZoneInfo

from app.domain.performance import Contribution, Period, Report, missing

ZERO=Decimal(0)
DAY=timedelta(days=1)


@dataclass(frozen=True)
class BookPosition:
    holding_id: str
    symbol: str
    name: str
    pnl: Decimal
    cost: Decimal
    quantity: Decimal | None=None
    native_cost: Decimal | None=None


@dataclass(frozen=True)
class BookPoint:
    day: date
    positions: tuple[BookPosition, ...]
    valid: bool=True
    quality: str | None=None
    outside_session: bool=False
    provisional: bool=False


def previous_weekday(day: date) -> date:
    day -= DAY
    while day.weekday() >= 5:
        day -= DAY
    return day


def _basis_changed(previous: BookPoint | None, point: BookPoint) -> bool:
    """Separate actual native holding/cost edits from CNY cost changes due to FX."""
    if previous is None:
        return False
    before={p.holding_id:p for p in previous.positions}
    after={p.holding_id:p for p in point.positions}
    if before.keys()!=after.keys():
        return True
    for key,a in before.items():
        b=after[key]
        if a.quantity is not None and b.quantity is not None and a.quantity!=b.quantity:
            return True
        # Older/partial inputs without a native basis stay conservative.
        if a.native_cost is not None and b.native_cost is not None:
            if a.native_cost!=b.native_cost:
                return True
        elif a.cost!=b.cost:
            return True
    return False


def normalize_weekday_observations(
    observations: Iterable[tuple[datetime, BookPoint]],
    *, finalized_days: set[date] | None = None,
) -> list[BookPoint]:
    """Project observations onto a weekday P&L calendar, without writing snapshots.

    Normal 06:00-09:29 Shanghai captures represent the preceding weekday.
    After missed refreshes, delayed weekend/premarket Monday valuations with
    unchanged native quantities and cost basis belong to the previous Friday.
    True holding/cost edits and manual valuation changes remain on their
    observed day; no observation may be assigned before a recorded edit.
    Weekend dates are not inferred to be exchange trading holidays.
    """
    result: dict[date, BookPoint] = {}
    previous: BookPoint | None = None
    previous_capture_day: date | None = None
    shanghai = ZoneInfo("Asia/Shanghai")
    for captured_at, point in sorted(observations, key=lambda pair: pair[0]):
        local = captured_at.astimezone(shanghai)
        morning = local.date() == point.day and time(6) <= local.time() < time(9, 30)
        yesterday = point.day - DAY
        closed_capture = point.day.weekday() >= 5 or (morning and yesterday.weekday() >= 5)
        # Legacy stale snapshots are audit records, never valuation points.
        # A failed morning capture belongs to the same prior session as a
        # successful one, but cannot replace a valid saved close.
        if point.quality=="snapshot_stale":
            point=replace(point,valid=False)
        if not point.valid:
            target=previous_weekday(point.day) if morning else point.day
            if previous is not None and target<previous.day:
                target=point.day
            earlier=result.get(target)
            if earlier is None or not earlier.valid:
                result[target]=replace(point,day=target)
            continue
        target = yesterday if morning and yesterday.weekday() < 5 else point.day
        same_book = previous is not None and {p.holding_id:p for p in previous.positions} == {
            p.holding_id:p for p in point.positions}
        edited = _basis_changed(previous,point) or point.quality=="snapshot_manual"
        # A second observation before opening can be a true live adjustment.
        # A late quote with unchanged native basis is still the previous session.
        live_edit = (point.valid and morning and previous_capture_day==point.day and
                     previous is not None and target==previous.day and edited and not same_book)
        if live_edit:
            target=point.day
        if point.valid and closed_capture and target==point.day:
            if same_book:
                continue
            fallback=previous_weekday(point.day)
            if previous is not None and not edited and previous.day<=fallback:
                target=fallback
        # Do not backdate a later quote past a genuine weekend edit.
        if previous and target<previous.day:
            target=point.day
        outside_session = target==point.day and (closed_capture or live_edit)
        if outside_session and point.valid:
            if same_book:
                continue
            point=replace(point,outside_session=True)
        normalized=replace(point,day=target)
        result[target]=normalized
        if finalized_days is not None and normalized.valid and target<point.day:
            finalized_days.add(target)
        if normalized.valid:
            previous=normalized
            previous_capture_day=point.day
    return sorted(result.values(),key=lambda p:p.day)


def merge_preopen_live(points: list[BookPoint], live: BookPoint, previous_day: date,
                       finalized: bool) -> tuple[list[BookPoint], bool]:
    """Keep the last saved close immutable; project estimates only before it.

    Return (calendar observations, frozen_live). A frozen live observation
    remains available separately for the cumulative holding P&L. Native edits
    are real book changes, not quote updates; keep their actual date so the
    normal weekend deferral still applies.
    """
    previous = next((p for p in reversed(points) if p.valid), None)

    def upsert(point: BookPoint) -> list[BookPoint]:
        return sorted([p for p in points if p.day!=point.day]+[point],key=lambda p:p.day)

    if not live.valid or previous is None:
        return upsert(live), False
    same_book = {p.holding_id:p for p in previous.positions} == {
        p.holding_id:p for p in live.positions}
    edited = _basis_changed(previous,live) or (live.quality=="snapshot_manual" and not same_book)
    if finalized and previous.day==previous_day and not edited:
        return points, True
    if previous.day>previous_day or (edited and (finalized or live.day.weekday() in (0,5,6))):
        if same_book:
            return points, False
        return upsert(replace(live,outside_session=True)), False
    return upsert(replace(live,day=previous_day,provisional=True)), False


def defer_weekend_adjustments(points: Iterable[BookPoint]) -> list[BookPoint]:
    """Roll weekend book observations forward; never modify the raw snapshots.

    When Monday also has a valuation, the final Monday state telescopes
    both the weekend adjustment and Monday movement exactly once. A known
    weekend adjustment survives missing Monday data as a labelled observation.
    """
    projected: dict[date,BookPoint] = {}
    for point in sorted(points,key=lambda p:p.day):
        if point.day.weekday()>=5:
            if not point.valid:
                continue
            target=point.day
            while target.weekday()>=5:
                target+=DAY
            point=replace(point,day=target,outside_session=True)
        earlier=projected.get(point.day)
        if earlier is not None and earlier.outside_session and earlier.valid:
            if not point.valid:
                continue
            point=replace(point,outside_session=True)
        projected[point.day]=point
    return sorted(projected.values(),key=lambda p:p.day)


def _has_weekday(a: date, b: date) -> bool:
    if b < a:
        return False
    return any((a+DAY*n).weekday()<5 for n in range(min(7,(b-a).days+1)))


def build_book_report(points: Iterable[BookPoint], opened_on: date | None,
                      start: date, end: date, *, require_end: bool=False,
                      cumulative: bool=False, weekdays_only: bool=False) -> Report:
    """Inclusive calendar ranges; opening is the last observation before start."""
    if end < start:
        raise ValueError("start date must not be after end date")
    observed={p.day:p for p in points if p.day<=end}
    valid={d:p for d,p in observed.items() if p.valid and p.quality!="snapshot_stale"}
    dates=sorted(valid)
    initial=dates[0] if dates else None
    zero=BookPoint(initial-DAY,()) if initial else None

    def period(a: date,b: date,*,daily:bool=False) -> Period:
        if daily and weekdays_only and b.weekday()>=5 and b not in observed:
            return missing(a,b,"market_closed")
        if require_end and b==end and b not in valid:
            return missing(a,b,(observed[b].quality if b in observed else None) or "current_holdings_unavailable")
        if opened_on and b<opened_on:
            return missing(a,b,"ledger_not_open")
        i,j=bisect_left(dates,a),bisect_right(dates,b)
        if i==j:
            if weekdays_only and not _has_weekday(a,b) and b not in observed:
                return missing(a,b,"market_closed")
            return missing(a,b,(observed[b].quality if b in observed else None) or "snapshot_missing")
        if daily and b not in valid:
            return missing(a,b,(observed[b].quality if b in observed else None) or "snapshot_missing")
        terminal=valid[dates[j-1]]
        prior=valid[dates[i-1]] if i else zero
        if prior is None:
            return missing(a,b,"snapshot_missing")
        opening=prior is zero
        leading_gap = prior.day+DAY!=a and (not weekdays_only or _has_weekday(prior.day+DAY,a-DAY))
        if leading_gap and not opening and not daily:
            # A cross-day observation may span the requested opening
            # boundary. Its delta cannot be allocated to this interval
            # without inventing the missing opening valuation. Record
            # only the separately identified movement within the interval.
            if j-i<2:
                return missing(a,b,"opening_snapshot_missing")
            first_inside=valid[dates[i]]
            with localcontext() as ctx:
                ctx.prec=200
                partial=sum((p.pnl for p in terminal.positions),ZERO)-sum(
                    (p.pnl for p in first_inside.positions),ZERO)
            return Period(a,b,first_inside.day+DAY,terminal.day,reason="opening_snapshot_missing",
                          partial_pnl=partial,known_days=j-i-1,total_days=(b-a).days+1)
        with localcontext() as ctx:
            ctx.prec=200
            x={p.holding_id:p for p in prior.positions}
            y={p.holding_id:p for p in terminal.positions}
            contributions=[]
            for key in sorted(x.keys()|y.keys()):
                before,after=x.get(key),y.get(key)
                item=after or before
                change=(after.pnl if after else ZERO)-(before.pnl if before else ZERO)
                contributions.append(Contribution(key,item.symbol,item.name,change))
            pnl=sum((item.pnl for item in contributions),ZERO)
            cost=sum((p.cost for p in terminal.positions),ZERO)
            rate=pnl/cost if cost>ZERO else ZERO if pnl==ZERO else None
        trailing_gap = terminal.day!=b and (not weekdays_only or _has_weekday(terminal.day+DAY,b))
        reason=("initial_baseline" if opening else
                "non_trading_adjustment" if daily and terminal.outside_session else
                "snapshot_gap" if leading_gap else
                "pending_daily_snapshot" if terminal.provisional and prior.quality is None and terminal.quality is None else
                "partial_coverage" if trailing_gap else
                "snapshot_manual" if "snapshot_manual" in (prior.quality,terminal.quality) else
                "return_denominator_invalid" if rate is None else None)
        return Period(a,b,prior.day+DAY if leading_gap or opening else a,terminal.day,pnl,rate,reason is None,reason,
                      tuple(sorted(contributions,key=lambda c:(-abs(c.pnl),c.holding_id))),
                      known_days=j-i,total_days=(b-a).days+1)

    days=tuple(period(start+DAY*n,start+DAY*n,daily=True)
               for n in range((end-start).days+1))
    months,years=[],[]
    d=start
    while d<=end:
        following=date(d.year+(d.month==12),d.month%12+1,1)
        last=min(end,following-DAY)
        months.append(period(d,last))
        d=last+DAY
    d=start
    while d<=end:
        last=min(end,date(d.year,12,31))
        years.append(period(d,last))
        d=last+DAY
    summary_start=initial if cumulative and initial else start
    return Report(period(summary_start,end),days,tuple(months),tuple(years))

