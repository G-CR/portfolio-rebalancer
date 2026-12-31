from datetime import date
from decimal import Decimal as D

from app.domain.book_performance import BookPoint, BookPosition, build_book_report


def point(day, pnl, cost="1000", key="a", quality=None):
    return BookPoint(date.fromisoformat(day), (BookPosition(key, key, key, D(pnl), D(cost)),), quality=quality)


def make_report(points, start, end, *, first="2026-08-18", require_end=False):
    return build_book_report(points, date.fromisoformat(first), date.fromisoformat(start), date.fromisoformat(end), require_end=require_end)


def test_first_year_cumulative_months_and_observed_daily_changes_reconcile():
    points=[point("2026-08-18","-100"),point("2026-08-19","-80"),point("2026-08-22","-50"),
            point("2026-09-03","-120"),point("2026-12-29","-300","2000")]
    report=make_report(points,"2026-01-01","2026-12-29")
    assert report.summary.pnl==report.years[0].pnl==D("-300")
    assert report.summary.return_rate==report.years[0].return_rate==D("-0.15")
    assert report.months[8].pnl is None and report.months[8].reason=="opening_snapshot_missing"
    assert report.months[11].pnl is None and report.months[11].reason=="opening_snapshot_missing"
    assert sum(r.pnl for r in report.days if r.pnl is not None)==report.summary.pnl
    day=next(r for r in report.days if r.date_from==date(2026,8,22))
    assert day.pnl==D(30) and day.reason=="snapshot_gap"
    assert day.coverage_from==date(2026,8,20)
    initial=next(r for r in report.days if r.date_from==date(2026,8,18))
    assert initial.pnl==D(-100) and initial.reason=="initial_baseline"
    assert report.days[0].pnl is None
    assert report.months[0].pnl is None


def test_new_year_resets_at_previous_year_end_and_no_fake_zero():
    points=[point("2026-08-18","-100"),point("2026-12-30","-300"),
            point("2027-01-03","-200"),point("2027-02-01","-210")]
    report=make_report(points,"2026-08-18","2027-02-01")
    assert report.summary.pnl==D(-210)
    assert [r.pnl for r in report.years]==[D(-300),D(-10)]
    assert report.years[1].reason=="opening_snapshot_partial" and not report.years[1].complete
    assert report.years[1].return_rate==D("-0.01")
    assert report.years[1].coverage_from==date(2027,1,3)
    current=make_report(points,"2027-01-01","2027-02-01")
    assert current.summary.pnl==D(-10) and current.summary.reason=="opening_snapshot_partial"
    assert next(r for r in current.days if r.date_from==date(2027,1,3)).pnl==D(100)


def test_sell_and_manual_cost_change_are_book_pnl_deltas_without_trades():
    first=BookPoint(date(2026,8,18),(BookPosition("sold","SOLD","Sold",D(-100),D(1000)),
                                   BookPosition("kept","KEPT","Kept",D(20),D(500))))
    current=point("2026-08-19","10","500",key="kept")
    report=make_report([first,current],"2026-08-18","2026-08-19")
    assert report.summary.pnl==D(10)
    assert [c.holding_id for c in report.summary.contributions]==["kept"]
    assert report.days[1].pnl==D(90)
    assert {c.holding_id:c.pnl for c in report.days[1].contributions}=={"sold":D(100),"kept":D(-10)}
    empty=BookPoint(date(2026,8,20),())
    zero=make_report([first,current,empty],"2026-08-18","2026-08-20")
    assert zero.summary.pnl==0 and zero.summary.return_rate==0
    assert zero.days[-1].pnl==D(-10) and zero.days[-1].return_rate is None


def test_unavailable_current_is_not_replaced_with_previous_positive_snapshot():
    valid=point("2026-08-18","50")
    missing=BookPoint(date(2026,8,19),(),valid=False,quality="current_holdings_unavailable")
    report=make_report([valid,missing],"2026-08-18","2026-08-19",require_end=True)
    assert report.summary.pnl is None and report.years[0].pnl is None
    assert report.days[-1].pnl is None
    assert report.summary.reason=="current_holdings_unavailable"
    assert report.days[0].pnl==D(50)


def test_stale_points_are_excluded_but_manual_valuations_remain_labeled():
    a=point("2026-08-18","40")
    b=point("2026-08-19","30",quality="snapshot_manual")
    c=point("2026-08-20","50",quality="snapshot_stale")
    d=point("2026-08-21","70")
    report=make_report([a,b,c,d],"2026-08-19","2026-08-21")
    assert report.days[0].pnl==D(-10) and report.days[0].reason=="snapshot_manual"
    assert report.days[1].pnl is None and report.days[1].reason=="snapshot_stale"
    assert report.days[2].pnl==D(40) and report.days[2].reason=="snapshot_gap"
    assert report.summary.pnl==D(30)


def test_stale_end_is_not_counted_and_partial_range_stays_explicit():
    report=make_report([point("2026-08-18","40"),point("2026-08-19","30"),
        point("2026-08-20","999",quality="snapshot_stale")],"2026-08-19","2026-08-20")
    assert report.days[1].pnl is None
    assert report.summary.pnl==D(-10) and report.summary.reason=="partial_coverage"
    assert report.summary.coverage_to==date(2026,8,19)


def test_missing_month_start_keeps_cross_day_tile_but_not_cross_month_total():
    points=[point("2026-11-27","100"),point("2026-11-30","777",quality="snapshot_stale"),
            point("2026-12-01","888",quality="snapshot_stale"),point("2026-12-04","150"),
            point("2026-12-07","160")]
    report=build_book_report(points,date(2026,11,27),date(2026,12,1),date(2026,12,7),weekdays_only=True)
    days={row.date_from:row for row in report.days}
    assert days[date(2026,12,1)].pnl is None
    assert days[date(2026,12,4)].pnl==D(50) and days[date(2026,12,4)].reason=="snapshot_gap"
    assert report.summary.pnl==D(10) and report.summary.return_rate==D("0.01") and not report.summary.complete
    assert report.summary.reason=="opening_snapshot_partial"
    assert report.summary.known_days==1
    assert report.summary.coverage_from==date(2026,12,4) and report.summary.coverage_to==date(2026,12,7)
    assert report.months[0]==report.summary and report.years[0]==report.summary
    assert sum(c.pnl for c in report.summary.contributions)==D(10)
    all_time=build_book_report(points,date(2026,11,27),date(2026,11,27),date(2026,12,7),cumulative=True,weekdays_only=True)
    assert all_time.summary.pnl==D(160)


def test_complete_empty_snapshot_is_zero_but_incomplete_snapshot_is_unknown():
    from types import SimpleNamespace as NS
    from app.services.performance import snapshot_book_point
    d=date(2026,8,18)
    empty=NS(local_date=d, data_complete=True, has_stale_data=False, has_manual_data=False, items=[])
    assert snapshot_book_point(empty).valid and snapshot_book_point(empty).positions==()
    empty.data_complete=False
    assert not snapshot_book_point(empty).valid

import pytest

@pytest.mark.asyncio
async def test_daily_capture_records_real_empty_portfolio_only_after_history_exists(monkeypatch):
    from datetime import datetime,timezone
    from types import SimpleNamespace as NS
    from app.services import snapshots as svc
    analytics=NS(data_status="setup",holdings=[],has_stale_data=False,has_manual_data=False)
    async def get_analytics(session): return analytics
    monkeypatch.setattr(svc,"get_portfolio_analytics",get_analytics)
    class Session:
        def __init__(self, prior):
            self.prior=prior
            self.scalar_calls=0
            self.exec_calls=0
            self.flushed=False
        async def scalar(self, statement):
            self.scalar_calls+=1
            return self.prior if self.scalar_calls==1 else "zero-snapshot"
        async def execute(self, statement):
            self.exec_calls+=1
            return NS(scalar_one=lambda:"new-id")
        async def flush(self):self.flushed=True
    now=datetime(2026,8,19,tzinfo=timezone.utc)
    before=Session(None)
    assert await svc.create_daily_snapshot_if_complete(before,now=now) is None
    assert before.exec_calls==0
    after=Session(date(2026,8,18))
    assert await svc.create_daily_snapshot_if_complete(after,now=now)=="zero-snapshot"
    assert after.exec_calls==2 and after.flushed

@pytest.mark.asyncio
async def test_stale_automatic_capture_does_not_write_or_replace_daily_snapshot(monkeypatch):
    from datetime import datetime,timezone
    from types import SimpleNamespace as NS
    from app.services import snapshots as svc
    async def get_analytics(session):
        return NS(data_status="stale",holdings=[object()],has_stale_data=True,has_manual_data=False)
    monkeypatch.setattr(svc,"get_portfolio_analytics",get_analytics)
    class Session:
        async def execute(self,statement): raise AssertionError("Stale capture must never write")
        async def scalar(self,statement): raise AssertionError("Stale capture must return before persistence")
    assert await svc.create_daily_snapshot_if_complete(Session(),now=datetime(2026,12,1,0,tzinfo=timezone.utc)) is None


@pytest.mark.asyncio
async def test_stale_live_point_is_not_a_performance_observation(monkeypatch):
    from types import SimpleNamespace as NS
    from app.services import performance as svc
    async def analytics(session):
        return NS(holdings=[NS(holding_id="a",symbol="ETF",name="ETF",unrealized_pnl="12",cost_cny="100")],
                  has_stale_data=True,has_manual_data=False)
    monkeypatch.setattr(svc,"get_portfolio_analytics",analytics)
    live=await svc.live_book_point(object(),date(2026,12,31))
    assert not live.valid and live.quality=="current_market_data_stale"

def test_partial_interval_requires_two_valid_observations_and_not_fake_zero():
    points=[point("2026-11-27","100"),point("2026-11-30","777",quality="snapshot_stale"),
            point("2026-12-04","150"),point("2026-12-07","999",quality="snapshot_stale")]
    report=build_book_report(points,date(2026,11,27),date(2026,12,1),date(2026,12,7),weekdays_only=True)
    assert report.summary.pnl is None and report.summary.reason=="opening_snapshot_missing"
    assert not report.summary.contributions
    points.append(point("2026-12-08","150"))
    zero=build_book_report(points,date(2026,11,27),date(2026,12,1),date(2026,12,9),weekdays_only=True)
    assert zero.summary.pnl==D(0) and not zero.summary.complete
    assert zero.summary.coverage_from==date(2026,12,4) and zero.summary.coverage_to==date(2026,12,8)
    assert zero.summary.reason=="opening_snapshot_partial"
