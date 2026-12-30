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


@dataclass(frozen=True)
class BookPoint:
    day: date
    positions: tuple[BookPosition, ...]
    valid: bool=True
    quality: str | None=None
    outside_session: bool=False


def previous_weekday(day: date) -> date:
    day -= DAY
    while day.weekday() >= 5:
        day -= DAY
    return day


def normalize_weekday_observations(
    observations: Iterable[tuple[datetime, BookPoint]],
) -> list[BookPoint]:
    """Project observations onto a weekday P&L calendar, without writing snapshots.

    A normal Shanghai morning capture (06:00-09:29) observes the previous
    weekday's combined A/US session. The 06:00 cutoff is after either US
    regular closing time; 09:30 is the A-share opening. For other captures
    there is no reliable historical quote-date metadata, so retain their
    observation date. Weekends with unchanged book values are not returns.
    Nonzero changes observed outside that normal morning cycle are preserved.
    This intentionally uses weekdays, not an asserted exchange holiday calendar.
    """
    result: dict[date, BookPoint] = {}
    previous: BookPoint | None = None
    previous_capture_day: date | None = None
    shanghai = ZoneInfo("Asia/Shanghai")
    for captured_at, point in sorted(observations, key=lambda pair: pair[0]):
        local = captured_at.astimezone(shanghai)
        morning = local.date() == point.day and time(6) <= local.time() < time(9, 30)
        yesterday = point.day - DAY
        target = yesterday if point.valid and morning and yesterday.weekday() < 5 else point.day
        # Do not move a late observation earlier than one already accounted for.
        if previous and target < previous.day:
            target = point.day
        # If a stored morning observation already captured the previous session,
        # a subsequent live edit before opening must not silently change that day.
        same_book = previous is not None and {p.holding_id:p for p in previous.positions} == {
            p.holding_id:p for p in point.positions}
        live_edit = (point.valid and morning and previous_capture_day == point.day and
                     previous is not None and target == previous.day and not same_book)
        if live_edit:
            target = point.day
        outside_session = target == point.day and (point.day.weekday() >= 5 or
                                                   (morning and yesterday.weekday() >= 5) or live_edit)
        if outside_session and point.valid:
            if same_book:
                continue
            point = replace(point, outside_session=True)
        normalized = replace(point, day=target)
        result[target] = normalized
        if normalized.valid:
            previous = normalized
            previous_capture_day = point.day
    return sorted(result.values(), key=lambda p:p.day)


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
    valid={d:p for d,p in observed.items() if p.valid}
    dates=sorted(valid)
    initial=dates[0] if dates else None
    zero=BookPoint(initial-DAY,()) if initial else None

    def period(a: date,b: date,*,daily:bool=False) -> Period:
        if require_end and b==end and (b not in observed or not observed[b].valid):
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
        leading_gap = prior.day+DAY!=a and (not weekdays_only or _has_weekday(prior.day+DAY,a-DAY))
        trailing_gap = terminal.day!=b and (not weekdays_only or _has_weekday(terminal.day+DAY,b))
        reason=("initial_baseline" if opening else
                "non_trading_adjustment" if daily and terminal.outside_session else
                "snapshot_gap" if leading_gap else
                "partial_coverage" if trailing_gap else
                "snapshot_stale" if "snapshot_stale" in (prior.quality,terminal.quality) else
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

