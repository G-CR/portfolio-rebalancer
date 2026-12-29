"""Observed holdings' book-P&L changes; no historical trade cash-flow reconstruction.

Each point is the aggregate unrealized P&L at observation time. The first
recorded year uses a zero opening book-P&L by convention, not a fictitious
market return. Missing days stay blank; the next observation spans the gap.
"""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, localcontext
from typing import Iterable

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


def build_book_report(points: Iterable[BookPoint], opened_on: date | None,
                      start: date, end: date, *, require_end: bool=False,
                      cumulative: bool=False) -> Report:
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
        reason=("initial_baseline" if opening else
                "snapshot_gap" if prior.day+DAY!=a else
                "partial_coverage" if terminal.day!=b else
                "snapshot_stale" if "snapshot_stale" in (prior.quality,terminal.quality) else
                "snapshot_manual" if "snapshot_manual" in (prior.quality,terminal.quality) else
                "return_denominator_invalid" if rate is None else None)
        return Period(a,b,prior.day+DAY,terminal.day,pnl,rate,reason is None,reason,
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

