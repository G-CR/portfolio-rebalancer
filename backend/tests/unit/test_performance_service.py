from datetime import date, datetime, timezone, timedelta
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from app.services.performance import snapshot_point, adjustment_flows, get_performance
from app.domain.performance import calculate_period
from app.schemas.performance import PerformanceResponse

def snap(n, qty=10, value=100, *, stale=False, manual=False):
    return NS(local_date=date(2026,12,n), captured_at=datetime(2026,12,n,0,0,tzinfo=timezone.utc),
              data_complete=True, has_stale_data=stale, has_manual_data=manual,
              items=[NS(holding_id="x", symbol="ETF", holding_name="ETF", quantity=D(qty), market_value_cny=D(value), cost_value_cny=D(110), unrealized_pnl_amount_cny=D(value)-D(110))])

def trade(n, kind="PURCHASE", *, hour=4, currency="CNY", fx="1", fee="1"):
    return (NS(id="1", holding_id="x", operation_type=kind, before_quantity=D(10), after_quantity=D(11),
               created_at=datetime(2026,12,n,hour,0,tzinfo=timezone.utc),
               input_summary={"quantity":"1","price":"10","fee_conversion_fx":fx,"resolved_fee":fee,
                              "resolved_fee_cny":fee if currency=="CNY" else None,"fee_currency":currency}),
            "ETF","ETF",currency)

def test_snapshot_rejects_stale_and_manual():
    assert snapshot_point(snap(2)).positions[0].value==D(100)
    assert not snapshot_point(snap(2,stale=True)).valid
    assert not snapshot_point(snap(2,manual=True)).valid

def test_purchase_after_capture_is_next_snapshot_and_fee_is_cost():
    a,b=snap(2),snap(3,11,112)
    flows=adjustment_flows([trade(2)], [a,b])
    assert flows[0].on==b.local_date
    assert flows[0].cash==D(-11)
    result=calculate_period(snapshot_point(a),snapshot_point(b),flows,a.local_date)
    assert result.pnl==D(1) and result.return_rate==D(1)/D(105)

def test_us_trade_uses_recorded_reference_fx_without_guessing():
    a,b=snap(2),snap(3,11,175)
    rows=adjustment_flows([trade(2,currency="USD",fx="7",fee="0.5")],[a,b])
    assert rows[0].cash==D("-73.5")
    assert rows[0].fx==D(7)
    rows=adjustment_flows([trade(2,currency="USD",fx=None)],[a,b])
    assert calculate_period(snapshot_point(a),snapshot_point(b),rows,a.local_date).pnl is None

def test_sale_without_amount_and_manual_correction_are_missing():
    a,b=snap(2),snap(3,5,60)
    for kind,reason in [("SELL","transaction_amount_missing"),("MANUAL_CORRECTION","manual_correction")]:
        rows=adjustment_flows([trade(2,kind)],[a,b])
        result=calculate_period(snapshot_point(a),snapshot_point(b),rows,a.local_date)
        assert result.pnl is None and result.reason==reason

def test_trades_outside_capture_interval_are_not_counted():
    a,b=snap(2),snap(4,11,120)
    rows=adjustment_flows([trade(1),trade(3),trade(4)], [a,b])
    assert len(rows)==1 and rows[0].on==b.local_date

@pytest.mark.asyncio
async def test_service_uses_book_snapshot_not_transaction_amounts():
    a,b=snap(2),snap(3,11,112)
    class Session:
        calls=0
        async def scalar(self,statement):
            self.calls+=1
            return a.local_date if self.calls==1 else b.local_date
        async def scalars(self,statement): return [a,b]
        async def execute(self,statement):
            raise AssertionError("Book performance must not require transaction records")
    report=await get_performance(Session(),b.local_date-timedelta(days=1),b.local_date-timedelta(days=1))
    assert report.summary.pnl==D(12)
    assert report.first_snapshot_date==a.local_date
    assert report.methodology=="holding_book_pnl_delta"


@pytest.mark.asyncio
async def test_live_endpoint_replaces_today_snapshot_and_annual_equals_cumulative(monkeypatch):
    import app.services.performance as svc
    from zoneinfo import ZoneInfo
    today=datetime.now(ZoneInfo(svc.get_settings().timezone)).date()
    a=snap(2)
    a.local_date=date(today.year,1,2)
    b=snap(3,11,112)
    b.local_date=today
    class Session:
        calls=0
        async def scalar(self,statement):
            self.calls+=1
            return a.local_date if self.calls==1 else today
        async def scalars(self,statement): return [a,b]
    async def current(session):
        return NS(holdings=[NS(holding_id="x",symbol="ETF",name="ETF",unrealized_pnl="-50",cost_cny="500")],
                  has_stale_data=False,has_manual_data=False)
    monkeypatch.setattr(svc,"get_portfolio_analytics",current)
    report=await get_performance(Session())
    assert report.summary.pnl==D(-50)
    assert report.years[-1].pnl==D(-50)
    assert report.summary.return_rate==D("-0.1")
    assert report.days[-1].pnl==D(-40)


@pytest.mark.asyncio
async def test_api_is_read_only_and_date_range_is_validated(monkeypatch):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from app.api.routes import performance as route
    from app.db.session import get_session
    from app.services.errors import ServiceError
    from app.domain.performance import build_report
    app=FastAPI()
    app.include_router(route.router,prefix="/api")
    async def fake_session(): yield object()
    async def fake_report(session,from_date,to_date):
        if from_date>to_date:
            raise ServiceError(422,"PERFORMANCE_DATE_RANGE","bad range")
        return PerformanceResponse.from_report(build_report([],[],None,from_date,to_date),None,None)
    app.dependency_overrides[get_session]=fake_session
    monkeypatch.setattr(route,"get_performance",fake_report)
    async with AsyncClient(transport=ASGITransport(app=app),base_url="http://testserver") as client:
        assert (await client.get("/api/performance?from_date=2026-12-01&to_date=2026-12-02")).status_code==200
        assert (await client.get("/api/performance?from_date=2026-12-05&to_date=2026-12-02")).status_code==422
        assert (await client.post("/api/performance")).status_code==405

def test_broker_cost_only_corrections_never_interrupt_real_returns():
    a,b=snap(2,10,100),snap(3,10,110)
    row=trade(2,"MANUAL_CORRECTION")
    row[0].after_quantity=row[0].before_quantity
    row[0].input_summary={"quantity":"10","average_cost_price":"9.123"}
    flows=adjustment_flows([row],[a,b])
    assert flows==[]
    result=calculate_period(snapshot_point(a),snapshot_point(b),flows,a.local_date)
    assert result.pnl==D(10) and result.return_rate==D("0.1")


def test_sale_with_actual_net_proceeds_is_not_cost_basis_dependent():
    a,b=snap(2,10,100),snap(3,5,60)
    row=trade(2,"SELL")
    row[0].after_quantity=D(5)
    row[0].input_summary={"quantity":"5","net_proceeds_trade_currency":"59","reference_fx":"1","broker_average_cost_price":"1"}
    rows=adjustment_flows([row],[a,b])
    result=calculate_period(snapshot_point(a),snapshot_point(b),rows,a.local_date)
    assert result.pnl==D(19)
    assert rows[0].cash==D(59)

def test_actual_gross_buy_amount_takes_priority_over_rounded_execution_quote():
    a,b=snap(2),snap(3,11,112)
    row=trade(2)
    row[0].input_summary["actual_trade_amount"]="10.04"
    row[0].input_summary["broker_average_cost_price"]="8.777"
    rows=adjustment_flows([row],[a,b])
    assert rows[0].cash==D("-11.04")
    assert calculate_period(snapshot_point(a),snapshot_point(b),rows,a.local_date).pnl==D("0.96")
