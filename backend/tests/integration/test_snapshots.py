from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, Mock
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker

import app.services.market_data as market_data_service
from app import worker
from app.db.models import MarketData, MarketDataOverride, Snapshot, SnapshotItem
from app.db.session import engine as app_engine
from app.providers.base import MarketQuote
from app.services.snapshots import create_daily_snapshot_if_complete


NOW = datetime(2026, 7, 14, 8, 0, tzinfo=UTC)


def _holding_payload(
    asset_class_id: str,
    *,
    symbol: str = "SPY",
    account_name: str = "USD account",
) -> dict[str, object]:
    return {
        "asset_class_id": asset_class_id,
        "symbol": symbol,
        "name": "SPDR S&P 500 ETF Trust",
        "market": "US",
        "account_name": account_name,
        "trade_currency": "USD",
        "quantity": "3.000000000000",
        "average_cost_price": "90.000000000000",
        "lot_size": "1.000000000000",
        "quantity_precision": 12,
        "is_rebalance_preferred": True,
    }


async def _seed_complete_portfolio(api_client, db_session) -> dict[str, object]:
    asset_class = (await api_client.get("/api/asset-classes")).json()[2]
    holding_response = await api_client.post(
        "/api/holdings",
        json=_holding_payload(asset_class["id"]),
    )
    assert holding_response.status_code == 201, holding_response.text
    holding = holding_response.json()
    db_session.add_all(
        [
            MarketData(
                data_type="price",
                symbol="SPY",
                source="test-provider",
                value=Decimal("100.000000000000"),
                market_time=NOW,
                fetched_at=NOW,
                status="valid",
            ),
            MarketData(
                data_type="fx",
                symbol="USD/CNY",
                source="test-provider",
                value=Decimal("7.200000000000"),
                market_time=NOW,
                fetched_at=NOW,
                status="valid",
            ),
        ]
    )
    await db_session.commit()
    return {"asset_class": asset_class, "holding": holding}


async def test_daily_snapshot_is_upserted_for_same_configured_local_date(
    api_client,
    db_session,
) -> None:
    await _seed_complete_portfolio(api_client, db_session)
    timezone = ZoneInfo("Asia/Shanghai")

    first = await create_daily_snapshot_if_complete(
        db_session,
        now=datetime(2026, 7, 14, 8, 5, tzinfo=timezone),
    )
    await db_session.commit()
    first_id = first.id
    first_captured_at = first.captured_at

    second = await create_daily_snapshot_if_complete(
        db_session,
        now=datetime(2026, 7, 14, 9, 10, tzinfo=timezone),
    )
    await db_session.commit()

    assert second.id == first_id
    assert second.captured_at > first_captured_at
    assert len(list(await db_session.scalars(select(Snapshot)))) == 1
    assert len(list(await db_session.scalars(select(SnapshotItem)))) == 1


async def test_daily_snapshot_uses_configured_timezone_across_utc_date_boundary(
    api_client,
    db_session,
    monkeypatch,
) -> None:
    await _seed_complete_portfolio(api_client, db_session)
    monkeypatch.setenv("TIMEZONE", "Asia/Shanghai")

    first = await create_daily_snapshot_if_complete(
        db_session,
        now=datetime(2026, 7, 13, 16, 30, tzinfo=UTC),
    )
    await db_session.commit()
    second = await create_daily_snapshot_if_complete(
        db_session,
        now=datetime(2026, 7, 14, 1, 0, tzinfo=UTC),
    )
    await db_session.commit()

    assert first.id == second.id
    assert second.local_date.isoformat() == "2026-07-14"


async def test_concurrent_daily_snapshot_attempts_share_one_row(api_client, db_session) -> None:
    await _seed_complete_portfolio(api_client, db_session)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)

    async def capture(captured_at: datetime):
        async with factory() as session:
            async with session.begin():
                snapshot = await create_daily_snapshot_if_complete(session, now=captured_at)
            return snapshot.id

    ids = await asyncio.gather(
        capture(datetime(2026, 7, 14, 8, 5, tzinfo=ZoneInfo("Asia/Shanghai"))),
        capture(datetime(2026, 7, 14, 8, 6, tzinfo=ZoneInfo("Asia/Shanghai"))),
    )

    assert ids[0] == ids[1]
    assert len(list(await db_session.scalars(select(Snapshot)))) == 1
    assert len(list(await db_session.scalars(select(SnapshotItem)))) == 1


async def test_incomplete_market_data_skips_automatic_snapshot(api_client, db_session) -> None:
    asset_class = (await api_client.get("/api/asset-classes")).json()[2]
    response = await api_client.post(
        "/api/holdings",
        json=_holding_payload(asset_class["id"]),
    )
    assert response.status_code == 201
    db_session.add(
        MarketData(
            data_type="price",
            symbol="SPY",
            source="test-provider",
            value=Decimal("100"),
            market_time=NOW,
            fetched_at=NOW,
            status="valid",
        )
    )
    await db_session.commit()

    result = await create_daily_snapshot_if_complete(db_session, now=NOW)

    assert result is None
    assert list(await db_session.scalars(select(Snapshot))) == []


async def test_worker_refresh_creates_daily_snapshot_with_refreshed_values(
    api_client,
    db_session,
    monkeypatch,
) -> None:
    asset_class = (await api_client.get("/api/asset-classes")).json()[2]
    response = await api_client.post(
        "/api/holdings",
        json=_holding_payload(asset_class["id"]),
    )
    assert response.status_code == 201

    class _Registry:
        async def fetch_price(self, symbol: str, **_kwargs) -> MarketQuote:
            return MarketQuote(
                key=f"price:{symbol}",
                symbol=symbol,
                value=Decimal("101.25"),
                currency="USD",
                source="smoke-provider",
                as_of=NOW,
                fetched_at=NOW,
            )

        async def fetch_fx(self, base: str, quote: str, **_kwargs) -> MarketQuote:
            return MarketQuote(
                key=f"fx:{base}/{quote}",
                symbol=f"{base}/{quote}",
                value=Decimal("7.22"),
                currency=quote,
                source="smoke-provider",
                as_of=NOW,
                fetched_at=NOW,
            )

    monkeypatch.setattr(market_data_service, "get_provider_registry", _Registry)

    await worker.scheduled_refresh()
    db_session.expire_all()

    snapshot = await db_session.scalar(select(Snapshot).where(Snapshot.snapshot_type == "daily"))
    item = await db_session.scalar(select(SnapshotItem).where(SnapshotItem.snapshot_id == snapshot.id))
    quotes = list(await db_session.scalars(select(MarketData).order_by(MarketData.data_type)))
    assert [(quote.data_type, quote.value, quote.status) for quote in quotes] == [
        ("fx", Decimal("7.220000000000"), "valid"),
        ("price", Decimal("101.250000000000"), "valid"),
    ]
    assert item.market_price == Decimal("101.250000000000")
    assert item.current_fx_to_cny == Decimal("7.220000000000")


async def test_worker_refresh_commit_survives_snapshot_failure(
    api_client,
    db_session,
    monkeypatch,
) -> None:
    asset_class = (await api_client.get("/api/asset-classes")).json()[2]
    response = await api_client.post(
        "/api/holdings",
        json=_holding_payload(asset_class["id"]),
    )
    assert response.status_code == 201

    class _Registry:
        async def fetch_price(self, symbol: str, **_kwargs) -> MarketQuote:
            return MarketQuote(
                key=f"price:{symbol}", symbol=symbol, value=Decimal("101.25"),
                currency="USD", source="commit-provider", as_of=NOW, fetched_at=NOW,
            )

        async def fetch_fx(self, base: str, quote: str, **_kwargs) -> MarketQuote:
            return MarketQuote(
                key=f"fx:{base}/{quote}", symbol=f"{base}/{quote}", value=Decimal("7.22"),
                currency=quote, source="commit-provider", as_of=NOW, fetched_at=NOW,
            )

    monkeypatch.setattr(market_data_service, "get_provider_registry", _Registry)

    async def failing_snapshot(session) -> None:
        session.add(
            Snapshot(
                snapshot_type="manual",
                local_date=NOW.date(),
                captured_at=NOW,
                note="must rollback",
                data_complete=True,
                has_stale_data=False,
                has_manual_data=False,
                created_at=NOW,
            )
        )
        await session.flush()
        raise RuntimeError("snapshot failed after write")

    monkeypatch.setattr(worker, "create_daily_snapshot_if_complete", failing_snapshot)
    log_exception = Mock()
    monkeypatch.setattr(worker.logger, "exception", log_exception)

    await worker.scheduled_refresh()
    db_session.expire_all()

    quotes = list(await db_session.scalars(select(MarketData).order_by(MarketData.data_type)))
    assert [(quote.data_type, quote.source) for quote in quotes] == [
        ("fx", "commit-provider"),
        ("price", "commit-provider"),
    ]
    assert list(await db_session.scalars(select(Snapshot))) == []
    log_exception.assert_called_once_with(
        "Daily snapshot creation failed after successful market refresh"
    )


async def test_worker_refresh_rollback_skips_snapshot(
    api_client,
    db_session,
    monkeypatch,
) -> None:
    asset_class = (await api_client.get("/api/asset-classes")).json()[2]
    response = await api_client.post(
        "/api/holdings",
        json=_holding_payload(asset_class["id"]),
    )
    assert response.status_code == 201
    snapshot = AsyncMock()

    async def failing_refresh(session) -> None:
        session.add(
            MarketData(
                data_type="price",
                symbol="SPY",
                source="rollback-provider",
                value=Decimal("101.25"),
                market_time=NOW,
                fetched_at=NOW,
                status="valid",
            )
        )
        await session.flush()
        raise RuntimeError("refresh failed after write")

    monkeypatch.setattr(worker, "refresh_all_required_data", failing_refresh)
    monkeypatch.setattr(worker, "create_daily_snapshot_if_complete", snapshot)

    with pytest.raises(RuntimeError, match="refresh failed after write"):
        await worker.scheduled_refresh()
    db_session.expire_all()

    assert list(await db_session.scalars(select(MarketData))) == []
    assert list(await db_session.scalars(select(Snapshot))) == []
    snapshot.assert_not_awaited()


async def test_snapshot_copies_complete_immutable_holding_payload(api_client, db_session) -> None:
    seeded = await _seed_complete_portfolio(api_client, db_session)

    response = await api_client.post("/api/snapshots/manual", json={"note": None})

    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["snapshot_type"] == "manual"
    assert payload["data_complete"] is True
    assert payload["has_stale_data"] is False
    assert payload["has_manual_data"] is False
    assert payload["total_market_value_cny"] == "2160.000000000000"
    assert payload["total_cost_value_cny"] == "1944.000000000000"
    assert payload["total_unrealized_pnl_cny"] == "216.000000000000"
    assert len(payload["items"]) == 1
    item = payload["items"][0]
    assert item == {
        "id": item["id"],
        "holding_id": seeded["holding"]["id"],
        "asset_class_name": seeded["asset_class"]["name"],
        "holding_name": "SPDR S&P 500 ETF Trust",
        "symbol": "SPY",
        "account_name": "USD account",
        "trade_currency": "USD",
        "quantity": "3.000000000000",
        "market_price": "100.000000000000",
        "current_fx_to_cny": "7.200000000000",
        "average_cost_price": "90.000000000000",
        "target_weight": "0.300000000000",
        "market_value_cny": "2160.000000000000",
        "cost_value_cny": "1944.000000000000",
        "unrealized_pnl_amount_cny": "216.000000000000",
        "unrealized_pnl_rate": "0.111111111111",
        "actual_weight": "1.000000000000",
        "price_status": "valid",
        "fx_status": "valid",
    }

    holding_response = await api_client.patch(
        f"/api/holdings/{seeded['holding']['id']}",
        json={"name": "Renamed", "quantity": "4"},
    )
    assert holding_response.status_code == 200
    detail = await api_client.get(f"/api/snapshots/{payload['id']}")
    assert detail.json()["items"][0]["holding_name"] == "SPDR S&P 500 ETF Trust"
    assert detail.json()["items"][0]["quantity"] == "3.000000000000"


async def test_manual_snapshots_are_append_only(api_client, db_session) -> None:
    await _seed_complete_portfolio(api_client, db_session)

    first = await api_client.post("/api/snapshots/manual", json={"note": "first"})
    second = await api_client.post("/api/snapshots/manual", json={"note": "second"})

    assert first.status_code == second.status_code == 201
    assert first.json()["id"] != second.json()["id"]
    assert len(list(await db_session.scalars(select(Snapshot)))) == 2


async def test_manual_snapshot_requires_note_for_stale_or_manual_inputs(
    api_client,
    db_session,
) -> None:
    seeded = await _seed_complete_portfolio(api_client, db_session)
    db_session.add(
        MarketDataOverride(
            data_type="fx",
            symbol="USD/CNY",
            value=Decimal("7.25"),
            note="broker settlement rate",
            effective_at=datetime.now(UTC) - timedelta(minutes=5),
            expires_at=None,
        )
    )
    await db_session.commit()

    missing_note = await api_client.post("/api/snapshots/manual", json={"note": "  "})
    assert missing_note.status_code == 422
    assert missing_note.json()["detail"] == {
        "code": "SNAPSHOT_NOTE_REQUIRED",
        "message": "A note is required when snapshot inputs are stale or manually overridden.",
        "has_stale_data": False,
        "has_manual_data": True,
        "items": [
            {
                "holding_id": seeded["holding"]["id"],
                "symbol": "SPY",
                "input": "fx",
                "status": "manual",
            }
        ],
    }

    created = await api_client.post(
        "/api/snapshots/manual",
        json={"note": "使用券商结算汇率"},
    )
    assert created.status_code == 201
    assert created.json()["has_manual_data"] is True
    assert created.json()["note"] == "使用券商结算汇率"


async def test_list_filters_orders_and_paginates_without_loading_items(
    api_client,
    db_session,
) -> None:
    await _seed_complete_portfolio(api_client, db_session)
    await api_client.post("/api/snapshots/manual", json={"note": "older"})
    await api_client.post("/api/snapshots/manual", json={"note": "newer"})
    await create_daily_snapshot_if_complete(
        db_session,
        now=datetime(2026, 7, 14, 9, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
    )
    await db_session.commit()

    query_count = 0

    def count_queries(*_args) -> None:
        nonlocal query_count
        query_count += 1

    event.listen(app_engine.sync_engine, "before_cursor_execute", count_queries)
    try:
        response = await api_client.get(
            "/api/snapshots",
            params={"snapshot_type": "manual", "page": 1, "page_size": 1},
        )
    finally:
        event.remove(app_engine.sync_engine, "before_cursor_execute", count_queries)

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["page"] == 1
    assert payload["page_size"] == 1
    assert payload["total"] == 2
    assert payload["items"][0]["note"] == "newer"
    assert "items" not in payload["items"][0]
    assert query_count <= 2


async def test_detail_loads_items_in_one_bounded_query_set(api_client, db_session) -> None:
    await _seed_complete_portfolio(api_client, db_session)
    created = await api_client.post("/api/snapshots/manual", json={"note": "detail"})
    query_count = 0

    def count_queries(*_args) -> None:
        nonlocal query_count
        query_count += 1

    event.listen(app_engine.sync_engine, "before_cursor_execute", count_queries)
    try:
        response = await api_client.get(f"/api/snapshots/{created.json()['id']}")
    finally:
        event.remove(app_engine.sync_engine, "before_cursor_execute", count_queries)

    assert response.status_code == 200
    assert len(response.json()["items"]) == 1
    assert query_count <= 2


async def test_snapshot_not_found_returns_structured_error(api_client) -> None:
    response = await api_client.get("/api/snapshots/00000000-0000-4000-8000-000000000099")

    assert response.status_code == 404
    assert response.json()["detail"] == {
        "code": "SNAPSHOT_NOT_FOUND",
        "message": "Snapshot was not found.",
    }


@pytest.mark.parametrize("late_day, hour", [(1,8),(2,16),(3,8)])
async def test_performance_api_attributes_weekend_morning_and_preserves_raw_snapshots(
    api_client, db_session, monkeypatch, late_day, hour,
) -> None:
    from app.services import performance as performance_service

    shanghai = ZoneInfo("Asia/Shanghai")
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 8, 5, 15, tzinfo=shanghai).astimezone(tz)
    monkeypatch.setattr(performance_service, "datetime", FixedClock)
    await _seed_complete_portfolio(api_client, db_session)

    # Snapshot captures are real persisted daily rows, not mocked BookPoints.
    captures=[(7,31,8,"100"),(8,late_day,hour,"105")]
    captures.extend((8,day,8,"105") for day in range(late_day+1,4))
    captures.append((8,4,8,"110"))
    for month, day, hour, price in captures:
        captured = datetime(2026, month, day, hour, tzinfo=shanghai)
        db_session.add(MarketData(data_type="price", symbol="SPY", source="test-provider",
                                 value=Decimal(price), market_time=captured, fetched_at=captured,
                                 status="valid"))
        if month == 8:
            db_session.add(MarketData(data_type="fx", symbol="USD/CNY", source="test-provider",
                                     value=Decimal("7.21"), market_time=captured, fetched_at=captured,
                                     status="valid"))
        await db_session.flush()
        assert await create_daily_snapshot_if_complete(db_session, now=captured) is not None
        await db_session.commit()

    async def raw_rows():
        rows = (await db_session.execute(select(Snapshot.id, Snapshot.local_date,
                 Snapshot.captured_at).where(Snapshot.snapshot_type == "daily")
                 .order_by(Snapshot.local_date))).all()
        return list(rows)

    before = await raw_rows()
    response = await api_client.get("/api/performance", params={
        "from_date": "2026-07-31", "to_date": "2026-08-03"})
    assert response.status_code == 200, response.text
    payload = response.json()
    by_date = {row["date_from"]: row for row in payload["days"]}
    assert Decimal(by_date["2026-07-31"]["pnl"]) == Decimal("108.45")
    assert by_date["2026-08-01"]["pnl"] is None
    assert by_date["2026-08-01"]["reason"] == "market_closed"
    assert by_date["2026-08-02"]["reason"] == "market_closed"
    assert Decimal(by_date["2026-08-03"]["pnl"]) == Decimal("108.15")
    assert [Decimal(row["pnl"]) for row in payload["months"]] == [Decimal("108.45"), Decimal("108.15")]
    assert Decimal(payload["summary"]["pnl"]) == Decimal("216.60")
    friday = await api_client.get("/api/performance", params={
        "from_date": "2026-07-31", "to_date": "2026-07-31"})
    assert friday.status_code == 200, friday.text
    assert Decimal(friday.json()["summary"]["pnl"]) == Decimal("108.45")
    assert await raw_rows() == before


async def test_weekend_native_cost_change_rolls_into_next_month(api_client, db_session, monkeypatch):
    from uuid import UUID
    from app.db.models import Holding
    from app.services import performance as performance_service
    shanghai=ZoneInfo("Asia/Shanghai")
    class FixedClock(datetime):
        @classmethod
        def now(cls,tz=None):
            return datetime(2027,2,5,15,tzinfo=shanghai).astimezone(tz)
    monkeypatch.setattr(performance_service,"datetime",FixedClock)
    seeded=await _seed_complete_portfolio(api_client,db_session)
    holding=await db_session.get(Holding,UUID(seeded["holding"]["id"]))
    for month,day,price in [(1,29,"100"),(1,30,"105"),(1,31,"105"),(2,1,"105"),(2,2,"110")]:
        captured=datetime(2027,month,day,8,tzinfo=shanghai)
        if month==1 and day==31:
            holding.average_cost_price=Decimal("91")
        db_session.add(MarketData(data_type="price",symbol="SPY",source="test-provider",value=Decimal(price),
                                  market_time=captured,fetched_at=captured,status="valid"))
        await db_session.flush()
        assert await create_daily_snapshot_if_complete(db_session,now=captured) is not None
        await db_session.commit()
    before=(await db_session.execute(select(Snapshot.id,Snapshot.local_date,Snapshot.captured_at)
                                    .order_by(Snapshot.captured_at))).all()
    response=await api_client.get("/api/performance",params={"from_date":"2027-01-29","to_date":"2027-02-01"})
    assert response.status_code==200,response.text
    payload=response.json()
    by_date={row["date_from"]:row for row in payload["days"]}
    assert Decimal(by_date["2027-01-29"]["pnl"])==Decimal("108")
    assert by_date["2027-01-30"]["reason"]=="market_closed"
    assert by_date["2027-01-31"]["reason"]=="market_closed"
    assert Decimal(by_date["2027-02-01"]["pnl"])==Decimal("86.40")
    assert by_date["2027-02-01"]["reason"]=="non_trading_adjustment"
    assert [Decimal(row["pnl"]) for row in payload["months"]]==[Decimal("108"),Decimal("86.4")]
    assert Decimal(payload["summary"]["pnl"])==Decimal("194.4")
    after=(await db_session.execute(select(Snapshot.id,Snapshot.local_date,Snapshot.captured_at)
                                   .order_by(Snapshot.captured_at))).all()
    assert after==before


async def test_failed_daily_capture_does_not_create_or_overwrite_and_recovery_can_capture(api_client,db_session):
    await _seed_complete_portfolio(api_client,db_session)
    first=await create_daily_snapshot_if_complete(db_session,now=NOW)
    await db_session.commit()
    first_id=first.id
    first_time=first.captured_at
    db_session.add(MarketData(data_type="price",symbol="SPY",source="test-provider",
        value=None,market_time=None,fetched_at=NOW+timedelta(minutes=1),status="failed",error_summary="test"))
    await db_session.commit()
    assert await create_daily_snapshot_if_complete(db_session,now=NOW+timedelta(minutes=2)) is None
    assert await create_daily_snapshot_if_complete(db_session,now=NOW+timedelta(days=1)) is None
    await db_session.commit()
    saved=list(await db_session.scalars(select(Snapshot)))
    assert len(saved)==1 and saved[0].id==first_id and saved[0].captured_at==first_time and not saved[0].has_stale_data
    good=NOW+timedelta(days=1,minutes=1)
    db_session.add(MarketData(data_type="price",symbol="SPY",source="test-provider",
        value=Decimal("101"),market_time=good,fetched_at=good,status="valid"))
    await db_session.commit()
    recovered=await create_daily_snapshot_if_complete(db_session,now=good)
    await db_session.commit()
    assert recovered is not None and not recovered.has_stale_data
    assert len(list(await db_session.scalars(select(Snapshot))))==2


async def test_legacy_stale_snapshots_preserved_but_never_enter_month_return(api_client,db_session,monkeypatch):
    from app.services import performance as performance_service
    shanghai=ZoneInfo("Asia/Shanghai")
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None): return datetime(2026,12,10,10,tzinfo=shanghai).astimezone(tz)
    monkeypatch.setattr(performance_service,"datetime",Clock)
    await _seed_complete_portfolio(api_client,db_session)
    for m,d,price,stale in [(11,28,"100",False),(12,1,"999",True),(12,2,"888",True),
                              (12,3,"777",True),(12,5,"105",False),(12,8,"110",False)]:
        captured=datetime(2026,m,d,8,tzinfo=shanghai)
        db_session.add(MarketData(data_type="price",symbol="SPY",source="test-provider",value=Decimal(price),
                                  market_time=captured,fetched_at=captured,status="valid"))
        await db_session.flush()
        snap=await create_daily_snapshot_if_complete(db_session,now=captured)
        assert snap is not None
        if stale: snap.has_stale_data=True
        await db_session.commit()
    async def raw():
        return (await db_session.execute(select(Snapshot.id,Snapshot.local_date,Snapshot.has_stale_data)
                         .order_by(Snapshot.local_date))).all()
    before=await raw()
    response=await api_client.get("/api/performance",params={"from_date":"2026-12-01","to_date":"2026-12-07"})
    assert response.status_code==200,response.text
    data=response.json()
    by_day={x["date_from"]:x for x in data["days"]}
    assert by_day["2026-12-01"]["pnl"] is None and by_day["2026-12-01"]["reason"]=="snapshot_stale"
    assert by_day["2026-12-02"]["pnl"] is None
    assert Decimal(by_day["2026-12-04"]["pnl"])==Decimal("108")
    assert by_day["2026-12-04"]["reason"]=="snapshot_gap"
    assert Decimal(by_day["2026-12-07"]["pnl"])==Decimal("108")
    assert Decimal(data["summary"]["pnl"])==Decimal("108") and data["summary"]["reason"]=="opening_snapshot_partial"
    assert not data["summary"]["complete"] and data["summary"]["coverage_from"]=="2026-12-04" and data["summary"]["coverage_to"]=="2026-12-07"
    assert await raw()==before


async def test_target_benchmark_real_snapshot_and_trade_rows_excludes_closed_holding(api_client,db_session,monkeypatch):
    from uuid import UUID
    from app.db.models import Holding, CostAdjustment
    from app.services import target_benchmark as svc
    shanghai=ZoneInfo("Asia/Shanghai")
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None): return datetime(2026,12,22,8,tzinfo=shanghai).astimezone(tz)
    monkeypatch.setattr(svc,"datetime",Clock)
    seeded=await _seed_complete_portfolio(api_client,db_session)
    active=await db_session.get(Holding,UUID(seeded["holding"]["id"]))
    other_response=await api_client.post("/api/holdings",json=_holding_payload(seeded["asset_class"]["id"],symbol="QQQ",account_name="other"))
    assert other_response.status_code==201
    await db_session.refresh(active)
    retired=await db_session.get(Holding,UUID(other_response.json()["id"]))
    first=datetime(2026,12,18,16,tzinfo=shanghai)
    second=datetime(2026,12,21,16,tzinfo=shanghai)
    for symbol in ("SPY","QQQ"):
        db_session.add(MarketData(data_type="price",symbol=symbol,source="test-provider",value=Decimal("100"),market_time=first,fetched_at=first,status="valid"))
    db_session.add(MarketData(data_type="fx",symbol="USD/CNY",source="test-provider",value=Decimal("7.2"),market_time=first,fetched_at=first,status="valid"))
    await db_session.flush()
    assert await create_daily_snapshot_if_complete(db_session,now=first)
    await db_session.commit()
    trade=second-timedelta(hours=1)
    active.quantity=Decimal(4)
    active.average_cost_price=Decimal("92.5")
    retired.quantity=Decimal(0)
    retired.is_active=False
    retired.is_rebalance_preferred=False
    db_session.add_all([
        CostAdjustment(holding_id=active.id,operation_type="PURCHASE",before_quantity=Decimal(3),after_quantity=Decimal(4),
            before_average_cost_price=Decimal(90),after_average_cost_price=Decimal("92.5"),
            input_summary={"quantity":"1","price":"100","resolved_fee_cny":"0","fee_conversion_fx":"7.2","trade_date":"2026-12-21"},created_at=trade),
        CostAdjustment(holding_id=retired.id,operation_type="SELL",before_quantity=Decimal(3),after_quantity=Decimal(0),
            before_average_cost_price=Decimal(90),after_average_cost_price=Decimal(0),
            input_summary={"quantity":"3"},created_at=trade),
        MarketData(data_type="price",symbol="SPY",source="test-provider",value=Decimal("110"),market_time=second,fetched_at=second,status="valid"),
    ])
    await db_session.flush()
    assert await create_daily_snapshot_if_complete(db_session,now=second)
    await db_session.commit()
    before=(await db_session.execute(select(Snapshot.id,Snapshot.captured_at).order_by(Snapshot.captured_at))).all()
    response=await api_client.get("/api/performance/benchmark",params={"annual_rate":"0.06"})
    assert response.status_code==200, response.text
    result=response.json()
    assert result["coverage_from"]=="2026-12-18" and result["coverage_to"]=="2026-12-21"
    assert result["partial_reason"] is None and result["record_date_fallback_count"]==0
    assert Decimal(result["initial_market_value"])==Decimal(2160)
    last=result["points"][-1]
    assert Decimal(last["market_value"])==Decimal(3168)
    assert Decimal(last["net_contribution"])==Decimal(720)
    assert Decimal(last["actual_pnl"])==Decimal(288)
    expected=Decimal(2160)*(Decimal("1.06")**(Decimal(3)/365)-1)
    assert Decimal(last["benchmark_pnl"]).quantize(Decimal(".01"))==expected.quantize(Decimal(".01"))
    assert (await db_session.execute(select(Snapshot.id,Snapshot.captured_at).order_by(Snapshot.captured_at))).all()==before
