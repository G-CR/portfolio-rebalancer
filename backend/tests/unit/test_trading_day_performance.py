
from datetime import date, datetime
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest
from app.services import performance as svc


def snap(day, pnl, *, hour=8, cost=1000):
    d = date.fromisoformat(day)
    from zoneinfo import ZoneInfo
    captured = datetime(d.year, d.month, d.day, hour, tzinfo=ZoneInfo("Asia/Shanghai"))
    return NS(local_date=d, captured_at=captured, data_complete=True,
              has_stale_data=False, has_manual_data=False,
              items=[NS(holding_id="a", symbol="ETF", holding_name="ETF",
                        unrealized_pnl_amount_cny=D(pnl), cost_value_cny=D(cost),
                        market_value_cny=D(cost)+D(pnl))])


class Session:
    def __init__(self, rows):
        self.rows = rows
        self.calls = 0
        self.query_end = None

    async def scalar(self, statement):
        self.calls += 1
        return self.rows[0].local_date if self.calls == 1 else self.rows[-1].local_date

    async def scalars(self, statement):
        self.query_end = max(v for v in statement.compile().params.values() if isinstance(v, date))
        return [row for row in self.rows if row.local_date <= self.query_end]


def freeze(monkeypatch, day, hour=15):
    from zoneinfo import ZoneInfo
    d = date.fromisoformat(day)
    moment = datetime(d.year, d.month, d.day, hour, tzinfo=ZoneInfo("Asia/Shanghai"))
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return moment.astimezone(tz)
    monkeypatch.setattr(svc, "datetime", Clock)


def days(report):
    return {d.date_from.isoformat(): d for d in report.days}


@pytest.mark.asyncio
async def test_morning_friday_snapshot_and_weekend_do_not_create_fake_weekend_returns(monkeypatch):
    freeze(monkeypatch, "2026-08-05")
    session = Session([snap("2026-07-30", 10), snap("2026-07-31", 20),
                       snap("2026-08-01", 50), snap("2026-08-02", 50),
                       snap("2026-08-03", 50), snap("2026-08-04", 70)])
    report = await svc.get_performance(session, date(2026,7,30), date(2026,8,3))
    by_day = days(report)
    assert session.query_end == date(2026,8,4)
    assert by_day["2026-07-31"].pnl == D(30)
    assert by_day["2026-08-01"].pnl is None and by_day["2026-08-01"].reason == "market_closed"
    assert by_day["2026-08-02"].pnl is None and by_day["2026-08-02"].reason == "market_closed"
    assert by_day["2026-08-03"].pnl == D(20)
    assert by_day["2026-08-03"].complete
    assert [m.pnl for m in report.months] == [D(40),D(20)]
    assert report.summary.pnl == D(60)
    assert sum(d.pnl for d in report.days if d.pnl is not None) == report.summary.pnl


@pytest.mark.asyncio
async def test_historical_month_end_includes_following_morning_snapshot(monkeypatch):
    freeze(monkeypatch, "2026-08-05")
    session = Session([snap("2026-07-31", 20), snap("2026-08-01", 50)])
    report = await svc.get_performance(session, date(2026,7,31), date(2026,7,31))
    assert report.summary.pnl == D(30)
    assert report.days[0].pnl == D(30)
    assert session.query_end == date(2026,8,3)


@pytest.mark.asyncio
async def test_weekend_real_book_change_is_retained_and_labeled(monkeypatch):
    freeze(monkeypatch, "2026-08-05")
    session = Session([snap("2026-07-31", 20), snap("2026-08-01", 50),
                       snap("2026-08-02", 45, cost=1005),
                       snap("2026-08-03", 45, cost=1005),
                       snap("2026-08-04", 70, cost=1005)])
    report = await svc.get_performance(session, date(2026,7,31), date(2026,8,3))
    by_day = days(report)
    assert by_day["2026-08-02"].pnl is None
    assert by_day["2026-08-02"].reason == "market_closed"
    assert by_day["2026-08-03"].pnl == D(20)
    assert by_day["2026-08-03"].reason == "non_trading_adjustment"
    assert report.summary.pnl == D(50)


@pytest.mark.asyncio
async def test_december_end_uses_january_morning_without_shifting_annual_pnl(monkeypatch):
    freeze(monkeypatch, "2027-01-05")
    session = Session([snap("2026-12-31", 10), snap("2027-01-01", 30),
                       snap("2027-01-02", 30), snap("2027-01-03", 30),
                       snap("2027-01-04", 30), snap("2027-01-05", 55)])
    # Use the historical day before the frozen current day; no live read needed.
    # The Jan 5 morning point must be included in Jan 4.
    report = await svc.get_performance(session, date(2026,12,30), date(2027,1,4))
    assert [y.pnl for y in report.years] == [D(30), D(25)]
    assert report.summary.pnl == D(55)


@pytest.mark.asyncio
async def test_sunday_live_unchanged_does_not_hide_current_cumulative(monkeypatch):
    freeze(monkeypatch, "2026-08-02")
    session = Session([snap("2026-07-31", 20), snap("2026-08-01", 50)])
    async def current(_session):
        return NS(holdings=[NS(holding_id="a",symbol="ETF",name="ETF",unrealized_pnl="50",cost_cny="1000")],
                  has_stale_data=False,has_manual_data=False)
    monkeypatch.setattr(svc,"get_portfolio_analytics",current)
    report = await svc.get_performance(session)
    assert report.summary.pnl == D(50)
    assert days(report)["2026-08-02"].reason == "market_closed"
    assert days(report)["2026-08-02"].pnl is None



@pytest.mark.asyncio
async def test_live_cost_edit_after_saturday_morning_is_not_backdated(monkeypatch):
    freeze(monkeypatch, "2026-08-01", hour=9)
    session = Session([snap("2026-07-31", 20), snap("2026-08-01", 50)])
    async def current(_session):
        return NS(holdings=[NS(holding_id="a",symbol="ETF",name="ETF",unrealized_pnl="45",cost_cny="1005")],
                  has_stale_data=False,has_manual_data=False)
    monkeypatch.setattr(svc,"get_portfolio_analytics",current)
    report=await svc.get_performance(session)
    assert days(report)["2026-07-31"].pnl==D(30)
    assert days(report)["2026-08-01"].pnl is None
    assert days(report)["2026-08-01"].reason=="market_closed"
    assert report.summary.pnl==D(45)
    assert report.summary.reason=="pending_weekday_adjustment"
    assert sum(d.pnl for d in report.days if d.pnl is not None)==D(50)


@pytest.mark.asyncio
async def test_missing_weekday_is_not_mistaken_for_weekend(monkeypatch):
    freeze(monkeypatch, "2026-08-06")
    session=Session([snap("2026-08-01",50),snap("2026-08-05",65)])
    report=await svc.get_performance(session,date(2026,7,31),date(2026,8,4))
    by_day=days(report)
    assert by_day["2026-08-01"].reason=="market_closed"
    assert by_day["2026-08-03"].reason=="snapshot_missing"
    assert by_day["2026-08-04"].reason=="snapshot_gap"
    assert by_day["2026-08-04"].pnl==D(15)


@pytest.mark.asyncio
async def test_weekend_live_unavailable_is_not_replaced_by_last_friday_total(monkeypatch):
    freeze(monkeypatch, "2026-08-02")
    session=Session([snap("2026-07-31",20),snap("2026-08-01",50)])
    async def current(_session, today):
        return svc.BookPoint(today,(),valid=False,quality="current_holdings_unavailable")
    monkeypatch.setattr(svc,"live_book_point",current)
    report=await svc.get_performance(session)
    assert report.summary.pnl is None
    assert days(report)["2026-08-02"].reason=="market_closed"


@pytest.mark.asyncio
@pytest.mark.parametrize("late_day,hour", [("2026-08-01", 15), ("2026-08-02", 16), ("2026-08-03", 8)])
async def test_delayed_weekend_capture_backfills_friday_including_fx_change(monkeypatch, late_day, hour):
    freeze(monkeypatch, "2026-08-05")
    a=snap("2026-07-31",20,cost=1000)
    b=snap(late_day,50,hour=hour,cost=1010)
    # Native quantity and basis are unchanged: CNY cost changed only via FX.
    for row in (a,b):
        row.items[0].quantity=D(10)
        row.items[0].average_cost_price=D(100)
    session=Session([a,b])
    report=await svc.get_performance(session,date(2026,7,31),date(2026,8,3))
    by_day=days(report)
    assert by_day["2026-07-31"].pnl==D(30)
    assert by_day["2026-08-01"].reason=="market_closed"
    assert by_day["2026-08-02"].reason=="market_closed"
    assert report.summary.pnl==D(30)
    friday=await svc.get_performance(session,date(2026,7,31),date(2026,7,31))
    assert friday.summary.pnl==D(30)
    assert session.query_end==date(2026,8,3)


@pytest.mark.asyncio
async def test_delayed_sunday_capture_does_not_hide_real_weekend_native_basis_edit(monkeypatch):
    freeze(monkeypatch, "2026-08-05")
    a=snap("2026-07-31",20,cost=1000)
    b=snap("2026-08-02",50,hour=16,cost=1000)
    a.items[0].quantity=b.items[0].quantity=D(10)
    a.items[0].average_cost_price=D(100)
    b.items[0].average_cost_price=D(101)
    report=await svc.get_performance(Session([a,b]),date(2026,7,31),date(2026,8,3))
    assert days(report)["2026-08-02"].reason=="market_closed"
    assert days(report)["2026-08-02"].pnl is None
    assert days(report)["2026-08-03"].reason=="non_trading_adjustment"
    assert days(report)["2026-08-03"].pnl==D(30)
    assert report.summary.pnl==D(30)


@pytest.mark.asyncio
async def test_sunday_late_quote_can_update_existing_friday_but_not_after_real_adjustment(monkeypatch):
    freeze(monkeypatch, "2026-08-05")
    a,b,c=[snap("2026-07-31",20),snap("2026-08-01",40),snap("2026-08-02",50,hour=16)]
    report=await svc.get_performance(Session([a,b,c]),date(2026,7,31),date(2026,8,2))
    assert days(report)["2026-07-31"].pnl==D(30)
    assert days(report)["2026-08-02"].reason=="market_closed"
    assert report.summary.pnl==D(30)


@pytest.mark.asyncio
async def test_deferred_correction_crosses_year_and_month_without_changing_total(monkeypatch):
    freeze(monkeypatch,"2028-01-05")
    session=Session([snap("2027-12-31",10),snap("2028-01-01",30),
                     snap("2028-01-02",25,cost=1005),
                     snap("2028-01-03",25,cost=1005),
                     snap("2028-01-04",35,cost=1005)])
    report=await svc.get_performance(session,date(2027,12,30),date(2028,1,3))
    by_day=days(report)
    assert by_day["2028-01-01"].reason=="market_closed"
    assert by_day["2028-01-02"].reason=="market_closed"
    assert by_day["2028-01-03"].reason=="non_trading_adjustment"
    assert by_day["2028-01-03"].pnl==D(5)
    assert [row.pnl for row in report.months]==[D(30),D(5)]
    assert [row.pnl for row in report.years]==[D(30),D(5)]
    assert report.summary.pnl==D(35)


@pytest.mark.asyncio
async def test_month_end_sunday_edit_only_enters_next_month(monkeypatch):
    freeze(monkeypatch,"2027-02-04")
    session=Session([snap("2027-01-29",20),snap("2027-01-30",50),
                     snap("2027-01-31",45,cost=1005),snap("2027-02-01",45,cost=1005),
                     snap("2027-02-02",70,cost=1005)])
    jan=await svc.get_performance(session,date(2027,1,29),date(2027,1,31))
    feb=await svc.get_performance(session,date(2027,2,1),date(2027,2,1))
    assert jan.summary.pnl==D(30)
    assert feb.summary.pnl==D(20)
    assert days(feb)["2027-02-01"].reason=="non_trading_adjustment"
    assert days(jan)["2027-01-31"].pnl is None


@pytest.mark.asyncio
async def test_weekend_invalid_does_not_show_number_or_hide_available_pending_total(monkeypatch):
    freeze(monkeypatch,"2026-08-02")
    session=Session([snap("2026-07-31",20),snap("2026-08-01",50),snap("2026-08-02",45,cost=1005)])
    async def current(_session,today):
        return svc.BookPoint(today,(svc.BookPosition("a","ETF","ETF",D(45),D(1005)),))
    monkeypatch.setattr(svc,"live_book_point",current)
    report=await svc.get_performance(session)
    assert report.summary.pnl==D(45)
    assert report.summary.reason=="pending_weekday_adjustment"
    assert days(report)["2026-08-02"].reason=="market_closed"
    assert days(report)["2026-08-02"].pnl is None

def freeze_minute(monkeypatch, day, hour, minute):
    from zoneinfo import ZoneInfo
    d=date.fromisoformat(day)
    moment=datetime(d.year,d.month,d.day,hour,minute,tzinfo=ZoneInfo("Asia/Shanghai"))
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):
            return moment.astimezone(tz)
    monkeypatch.setattr(svc,"datetime",Clock)


def live_value(monkeypatch,pnl,cost=1000,quantity=10,native_cost=1000,valid=True):
    async def current(session,today):
        if not valid:
            return svc.BookPoint(today,(),valid=False,quality="current_holdings_unavailable")
        return svc.BookPoint(today,(svc.BookPosition("a","ETF","ETF",D(pnl),D(cost),D(quantity),D(native_cost)),))
    monkeypatch.setattr(svc,"live_book_point",current)


def native_snap(day,pnl,hour=8,minute=0,cost=1000,valid=True):
    point=snap(day,pnl,hour=hour,cost=cost)
    point.captured_at=point.captured_at.replace(minute=minute)
    point.data_complete=valid
    point.items[0].quantity=D(10)
    point.items[0].average_cost_price=D(100)
    return point


@pytest.mark.asyncio
@pytest.mark.parametrize("hour,minute",[(0,0),(1,35),(5,59),(6,0),(8,0),(9,15),(9,29)])
async def test_rollover_before_daily_capture_keeps_prior_day_live_in_both_queries(monkeypatch,hour,minute):
    freeze_minute(monkeypatch,"2026-12-31",hour,minute)
    rows=[native_snap("2026-12-30",20)]
    live_value(monkeypatch,35)
    result=await svc.get_performance(Session(rows))
    historical=await svc.get_performance(Session(rows),date(2026,12,30),date(2026,12,30))
    assert days(result)["2026-12-30"].pnl==D(15)
    assert days(result)["2026-12-30"].reason=="pending_daily_snapshot"
    assert days(result)["2026-12-31"].pnl is None
    assert days(result)["2026-12-31"].reason=="market_not_open"
    assert historical.days[0].pnl==D(15)
    assert historical.days[0].reason=="pending_daily_snapshot"
    assert result.summary.pnl==D(35)


@pytest.mark.asyncio
@pytest.mark.parametrize("hour,minute",[(8,51),(9,15),(9,29),(9,30),(10,0)])
async def test_valid_close_is_immutable_and_live_delta_belongs_to_new_session(monkeypatch,hour,minute):
    freeze_minute(monkeypatch,"2026-12-31",hour,minute)
    rows=[native_snap("2026-12-30",20),native_snap("2026-12-31",30,hour=8,minute=51)]
    live_value(monkeypatch,35,cost=1001)
    result=await svc.get_performance(Session(rows))
    historical=await svc.get_performance(Session(rows),date(2026,12,30),date(2026,12,30))
    assert days(result)["2026-12-30"].pnl==historical.days[0].pnl==D(10)
    assert result.summary.pnl==D(35)
    if (hour,minute)<(9,30):
        assert days(result)["2026-12-31"].pnl is None
        assert days(result)["2026-12-31"].reason=="market_not_open"
        assert result.summary.reason=="pending_premarket_valuation"
    else:
        assert days(result)["2026-12-31"].pnl==D(5)
        assert sum(d.pnl for d in result.days if d.pnl is not None)==D(35)


@pytest.mark.asyncio
async def test_invalid_or_missing_capture_after_eight_remains_provisional(monkeypatch):
    freeze_minute(monkeypatch,"2026-12-31",9,15)
    rows=[native_snap("2026-12-30",20),native_snap("2026-12-31",30,valid=False)]
    live_value(monkeypatch,35)
    result=await svc.get_performance(Session(rows))
    assert days(result)["2026-12-30"].pnl==D(15)
    assert days(result)["2026-12-30"].reason=="pending_daily_snapshot"
    assert days(result)["2026-12-31"].pnl is None


@pytest.mark.asyncio
async def test_real_post_capture_edit_stays_on_actual_day(monkeypatch):
    freeze_minute(monkeypatch,"2026-12-31",9,15)
    rows=[native_snap("2026-12-30",20),native_snap("2026-12-31",30)]
    live_value(monkeypatch,35,cost=1005,native_cost=1005)
    result=await svc.get_performance(Session(rows))
    assert days(result)["2026-12-30"].pnl==D(10)
    assert days(result)["2026-12-31"].pnl==D(5)
    assert days(result)["2026-12-31"].reason=="non_trading_adjustment"
    assert result.summary.pnl==D(35)


@pytest.mark.asyncio
async def test_cross_year_preopen_and_opening_use_same_finalized_baseline(monkeypatch):
    rows=[native_snap("2026-12-31",20),native_snap("2027-01-01",30)]
    live_value(monkeypatch,35)
    freeze_minute(monkeypatch,"2027-01-01",1,0)
    pending=await svc.get_performance(Session(rows[:1]))
    assert days(pending)["2026-12-31"].pnl==D(15)
    assert pending.years[-1].pnl is None
    freeze_minute(monkeypatch,"2027-01-01",9,15)
    saved=await svc.get_performance(Session(rows))
    assert days(saved)["2026-12-31"].pnl==D(10)
    assert saved.years[0].pnl==D(30)
    assert saved.years[1].pnl is None
    assert saved.summary.pnl==D(35)
    freeze_minute(monkeypatch,"2027-01-01",9,30)
    opened=await svc.get_performance(Session(rows))
    assert [y.pnl for y in opened.years]==[D(30),D(5)]
    assert opened.summary.pnl==D(35)


@pytest.mark.asyncio
async def test_after_open_missing_final_snapshot_remains_honest_gap(monkeypatch):
    freeze_minute(monkeypatch,"2026-12-31",9,30)
    live_value(monkeypatch,35)
    result=await svc.get_performance(Session([native_snap("2026-12-30",20)]))
    assert days(result)["2026-12-30"].pnl is None
    assert days(result)["2026-12-31"].reason=="snapshot_gap"


@pytest.mark.asyncio
async def test_invalid_live_never_overwrites_valid_finalized_yesterday(monkeypatch):
    freeze_minute(monkeypatch,"2026-12-31",9,15)
    live_value(monkeypatch,35,valid=False)
    result=await svc.get_performance(Session([native_snap("2026-12-30",20),native_snap("2026-12-31",30)]))
    assert days(result)["2026-12-30"].pnl==D(10)
    assert result.summary.pnl is None

@pytest.mark.asyncio
async def test_digest_historical_range_can_exclude_unsettled_live_value(monkeypatch):
    freeze_minute(monkeypatch,"2026-12-31",1,35)
    live_value(monkeypatch,35)
    rows=[native_snap("2026-12-30",20)]
    historical=await svc.get_performance(Session(rows),date(2026,12,30),date(2026,12,30),allow_provisional=False)
    assert historical.days[0].pnl is None


@pytest.mark.asyncio
async def test_monday_premarket_preserves_saved_friday_and_real_weekend_adjustment(monkeypatch):
    freeze_minute(monkeypatch,"2026-08-03",9,15)
    rows=[native_snap("2026-07-31",20),native_snap("2026-08-01",50)]
    live_value(monkeypatch,55,cost=1001)
    report=await svc.get_performance(Session(rows))
    assert days(report)["2026-07-31"].pnl==D(30)
    assert days(report)["2026-08-03"].pnl is None
    assert report.summary.pnl==D(55)
    assert report.summary.reason=="pending_premarket_valuation"
    live_value(monkeypatch,45,cost=1005,native_cost=1005)
    report=await svc.get_performance(Session(rows))
    assert days(report)["2026-07-31"].pnl==D(30)
    assert days(report)["2026-08-03"].pnl==D(-5)
    assert days(report)["2026-08-03"].reason=="non_trading_adjustment"

@pytest.mark.asyncio
async def test_stale_morning_snapshots_are_blank_on_attributed_days_and_no_month_total(monkeypatch):
    freeze_minute(monkeypatch,"2026-12-10",10,0)
    rows=[native_snap("2026-11-28",100),native_snap("2026-12-01",777),
          native_snap("2026-12-02",888),native_snap("2026-12-03",999),
          native_snap("2026-12-05",150),native_snap("2026-12-08",160)]
    for row in rows[1:4]: row.has_stale_data=True
    result=await svc.get_performance(Session(rows),date(2026,12,1),date(2026,12,7))
    by=days(result)
    assert by["2026-12-01"].pnl is None and by["2026-12-01"].reason=="snapshot_stale"
    assert by["2026-12-02"].pnl is None and by["2026-12-02"].reason=="snapshot_stale"
    assert by["2026-12-04"].pnl==D(50) and by["2026-12-04"].reason=="snapshot_gap"
    assert by["2026-12-07"].pnl==D(10)
    assert result.summary.pnl is None and result.summary.partial_pnl==D(10)
    assert result.summary.reason=="opening_snapshot_missing"
    end_nov=await svc.get_performance(Session(rows),date(2026,11,30),date(2026,11,30))
    assert end_nov.days[0].pnl is None and end_nov.days[0].reason=="snapshot_stale"


@pytest.mark.asyncio
async def test_stale_intraday_capture_can_be_superseded_by_actual_valid_close(monkeypatch):
    freeze_minute(monkeypatch,"2026-09-23",10,0)
    rows=[native_snap("2026-09-19",100),native_snap("2026-09-21",777,hour=23,minute=36),
          native_snap("2026-09-22",110)]
    rows[1].has_stale_data=True
    result=await svc.get_performance(Session(rows),date(2026,9,18),date(2026,9,21))
    assert days(result)["2026-09-21"].pnl==D(10)
    assert days(result)["2026-09-21"].reason is None


@pytest.mark.asyncio
async def test_invalid_live_does_not_replace_valid_saved_previous_close(monkeypatch):
    freeze_minute(monkeypatch,"2026-12-31",9,15)
    async def analytics(_session):
        return NS(holdings=[NS(holding_id="a",symbol="ETF",name="ETF",unrealized_pnl="35",cost_cny="1000")],
                  has_stale_data=True,has_manual_data=False)
    monkeypatch.setattr(svc,"get_portfolio_analytics",analytics)
    rows=[native_snap("2026-12-30",20),native_snap("2026-12-31",30)]
    result=await svc.get_performance(Session(rows))
    assert days(result)["2026-12-30"].pnl==D(10)
    assert days(result)["2026-12-31"].pnl is None
    assert result.summary.pnl is None and result.summary.reason=="current_market_data_stale"
