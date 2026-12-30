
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
