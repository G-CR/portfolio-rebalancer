from datetime import date, datetime, timezone
from decimal import Decimal as D
from types import SimpleNamespace as NS

from app.services.target_benchmark import event_from_adjustment, select_current_observation


def row(kind="PURCHASE", before="10", after="12", payload=None):
    return NS(holding_id="current", operation_type=kind, before_quantity=D(before), after_quantity=D(after),
              created_at=datetime(2026,12,31,12,tzinfo=timezone.utc), input_summary=payload or {})


def test_purchase_respects_real_amount_fee_and_trade_date():
    r=row(payload={"quantity":"2","price":"10.12","actual_trade_amount":"20.25",
                   "trade_date":"2026-12-30","fee_conversion_fx":"7.2","resolved_fee_cny":"0.25"})
    event=event_from_adjustment(r,"USD")
    assert event.day==date(2026,12,30)
    assert event.amount==D("146.05")
    assert not event.fallback_date


def test_legacy_uses_local_record_date_only_when_trade_date_absent():
    r=row(payload={"quantity":"2","price":"10","resolved_fee":"1","fee_currency":"CNY"})
    event=event_from_adjustment(r,"CNY")
    assert event.day==date(2026,12,31)
    assert event.amount==D(21) and event.fallback_date
    assert event_from_adjustment(r,"USD").reason=="reference_fx_missing"


def test_sell_and_cost_correction_do_not_guess_cash_flow():
    r=row("SELL","10","8",{"quantity":"2","net_proceeds_trade_currency":"20","reference_fx":"7"})
    assert event_from_adjustment(r,"USD").amount==D(-140)
    assert event_from_adjustment(row("SELL","10","8",{"quantity":"2"}),"CNY").amount is None
    assert event_from_adjustment(row("MANUAL_CORRECTION","10","10"),"CNY") is None
    assert event_from_adjustment(row("MANUAL_CORRECTION","10","12"),"CNY").reason=="manual_correction"


def test_closed_positions_absent_from_both_current_scope_valuations():
    from app.domain.book_performance import BookPoint, BookPosition
    p=BookPoint(date(2026,12,31),(
        BookPosition("current","X","X",D(10),D(90),D(10)),
        BookPosition("closed","Y","Y",D(20),D(180),D(20)),
    ))
    captured=datetime(2026,12,31,10,tzinfo=timezone.utc)
    filtered=select_current_observation(p,captured,{"current"})
    assert filtered.market_value==D(100)
    assert filtered.quantities=={"current":D(10)}
    assert select_current_observation(p,captured,{"closed"}).market_value==D(200)


def test_missing_sale_amount_of_closed_position_is_not_a_current_scope_event():
    from app.services.target_benchmark import current_scope_events
    sold=row("SELL","10","0",{"quantity":"10"})
    sold.holding_id="closed"
    bought=row(payload={"quantity":"2","price":"10","resolved_fee_cny":"1"})
    events=current_scope_events([(sold,"CNY"),(bought,"CNY")],{"current"})
    assert len(events)==1 and events[0].amount==D(21)

import pytest

@pytest.mark.asyncio
async def test_endpoint_validates_target_rate_and_preserves_old_route(monkeypatch):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from app.api.routes import performance as route
    from app.db.session import get_session
    from app.domain.target_benchmark import build_benchmark
    app=FastAPI()
    app.include_router(route.router,prefix="/api")
    async def fake_session(): yield object()
    async def fake_report(session,rate):
        return build_benchmark([],[],rate)
    app.dependency_overrides[get_session]=fake_session
    monkeypatch.setattr(route,"get_target_benchmark",fake_report)
    async with AsyncClient(transport=ASGITransport(app=app),base_url="http://testserver") as client:
        r=await client.get("/api/performance/benchmark")
        assert r.status_code==200 and r.json()["annual_rate"]=="0.06"
        assert (await client.get("/api/performance/benchmark?annual_rate=0.08")).json()["annual_rate"]=="0.08"
        for bad in ("-0.01","1.01","NaN","Infinity","abc"):
            assert (await client.get("/api/performance/benchmark",params={"annual_rate":bad})).status_code==422
        assert (await client.post("/api/performance/benchmark")).status_code==405
