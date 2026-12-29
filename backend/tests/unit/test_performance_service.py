from datetime import date, datetime, timezone
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from app.services.performance import snapshot_point, ledger_flows
from app.schemas.performance import PerformanceResponse
from app.domain.performance import build_report


def snap(n, *, stale=False, manual=False):
    return NS(local_date=date(2026, 12, n), captured_at=datetime(2026,12,n,0,0,tzinfo=timezone.utc),
              data_complete=True, has_stale_data=stale, has_manual_data=manual,
              items=[NS(holding_id="x", symbol="VOO", holding_name="标普500", quantity=D(1), market_value_cny=D(100))])


def entry(n, *, id="1", kind="purchase", reverses_id=None, hour=4):
    return NS(id=id, period_id="period", holding_id="x", kind=kind, occurred_on=date(2026,12,n),
              created_at=datetime(2026,12,n,hour,0,tzinfo=timezone.utc), sequence=1,
              quantity=D(1), price=D(10), ratio=D(1), amount=D(0), reference_cash_flow_cny=D(-10),
              reference_fx=D(1), reference_details={}, reverses_id=reverses_id)


def test_map_snapshot_and_reject_stale_and_manual():
    assert snapshot_point(snap(2)).positions[0].value == D(100)
    assert not snapshot_point(snap(2, stale=True)).valid
    assert not snapshot_point(snap(2, manual=True)).valid


def test_same_day_flow_after_morning_snapshot_is_assigned_next_day():
    rows = ledger_flows([(entry(2), "VOO", "标普500")], {s.local_date: s.captured_at for s in [snap(2),snap(3)]})
    assert rows[0].on == date(2026,12,3)


def test_reversed_entries_never_reappear_in_historical_report():
    rows = ledger_flows([(entry(2), "VOO", ""), (entry(3,id="2",kind="reversal",reverses_id="1"), "VOO", "")], {})
    assert rows == []


def test_decimal_serialization_and_no_data_reason():
    d = date(2026,12,1)
    report = build_report([], [], None, d, d)
    response = PerformanceResponse.from_report(report, None, None)
    serialized = response.model_dump(mode="json")
    assert serialized["summary"]["pnl"] is None and serialized["summary"]["reason"] == "snapshot_missing"

@pytest.mark.asyncio
async def test_api_exposes_read_only_report_and_validates_dates(monkeypatch):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from app.api.routes import performance as route
    from app.db.session import get_session
    from app.services.errors import ServiceError

    app=FastAPI()
    app.include_router(route.router, prefix="/api")
    async def fake_session():
        yield object()
    async def fake_report(session, from_date, to_date):
        if from_date > to_date:
            raise ServiceError(422,"PERFORMANCE_DATE_RANGE","bad range")
        return PerformanceResponse.from_report(build_report([],[],None,from_date,to_date),None,None)
    app.dependency_overrides[get_session]=fake_session
    monkeypatch.setattr(route,"get_performance",fake_report)
    async with AsyncClient(transport=ASGITransport(app=app),base_url="http://testserver") as client:
        response=await client.get("/api/performance?from_date=2026-12-01&to_date=2026-12-02")
        assert response.status_code==200
        assert response.json()["summary"]["pnl"] is None
        invalid=await client.get("/api/performance?from_date=2026-12-05&to_date=2026-12-02")
        assert invalid.status_code==422
        assert (await client.post("/api/performance")).status_code==405

@pytest.mark.asyncio
async def test_service_reconciles_actual_morning_boundaries_with_fake_session():
    from app.services.performance import get_performance
    a,b=snap(2),snap(3)
    a.items[0].quantity=D(10)
    a.items[0].market_value_cny=D(100)
    b.items[0].quantity=D(11)
    b.items[0].market_value_cny=D(112)
    actual=entry(2)
    class FakeResult:
        def all(self):
            return [(actual,"VOO","标普500")]
    class FakeSession:
        async def scalar(self, statement):
            if not hasattr(self,"loaded"):
                self.loaded=True
                return NS(id="period",opened_on=date(2026,12,2))
            return date(2026,12,3)
        async def scalars(self, statement):
            return [a,b]
        async def execute(self, statement):
            return FakeResult()
    report=await get_performance(FakeSession(), date(2026,12,3),date(2026,12,3))
    assert report.summary.pnl==D(2)
    assert report.summary.return_rate==D(2)/D(105)
