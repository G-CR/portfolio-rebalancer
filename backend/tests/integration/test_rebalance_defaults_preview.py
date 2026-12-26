from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import update

from app.db.models import MarketData, Setting
from app.services.rebalancing import preview_rebalance_with_defaults


def _holding_payload(asset_class_id: str, *, symbol: str, quantity: str) -> dict[str, object]:
    return {
        "asset_class_id": asset_class_id,
        "symbol": symbol,
        "name": symbol,
        "market": "SH",
        "account_name": symbol,
        "trade_currency": "CNY",
        "quantity": quantity,
        "average_cost_price": "1",
        "lot_size": "1",
        "quantity_precision": 12,
        "is_rebalance_preferred": True,
    }


async def test_preview_with_defaults_uses_persisted_constraints(api_client, db_session) -> None:
    asset_classes = (await api_client.get("/api/asset-classes")).json()
    quantities = ("18", "20", "30", "20", "10")
    for index, (asset_class, quantity) in enumerate(zip(asset_classes, quantities, strict=True)):
        await api_client.post(
            "/api/holdings",
            json=_holding_payload(
                asset_class["id"],
                symbol=f"51010{index}",
                quantity=quantity,
            ),
        )
    now = datetime.now(UTC)
    for index in range(5):
        db_session.add(
            MarketData(
                data_type="price",
                symbol=f"51010{index}",
                source="test-provider",
                value=Decimal("1"),
                market_time=now,
                fetched_at=now,
                status="valid",
            )
        )
    await db_session.execute(
        update(Setting).values(
            rebalance_available_cny=Decimal("10000"),
            default_tolerance=Decimal("0.01"),
            minimum_trade_amount_cny=Decimal("999999999"),
            allow_sell=True,
            allow_fx=False,
        )
    )
    await db_session.commit()

    preview = await preview_rebalance_with_defaults(db_session)

    assert preview.status == "ok"
    assert len(preview.result.projected_weights) == 5
    assert preview.result.feasible is True
    assert preview.result.optimization_precision == Decimal("0.0001")
    assert preview.result.optimization_certified is True
    assert preview.result.optimality_gap <= Decimal("0.0001")
    assert preview.result.net_fx_direction in {"cny_to_usd", "usd_to_cny", "none"}
    assert preview.result.sell_phase_used is False
    assert any(trade.action == "buy" for trade in preview.result.trades), preview.result


async def test_csi_reserve_participates_in_weights_but_never_funds_orders(api_client, db_session) -> None:
    from app.services.analytics import get_portfolio_analytics
    from app.services.email_digest import build_digest_html
    from app.services.rebalancing import preview_rebalance_from_current_data
    from app.schemas.rebalance import RebalancePreviewRequest

    classes = (await api_client.get("/api/asset-classes")).json()
    now = datetime.now(UTC)
    csi = next(item for item in classes if Decimal(item["target_weight"]) == Decimal(".20"))
    for index, item in enumerate(classes):
        is_csi = item == csi
        symbol = "510300" if is_csi else f"51010{index}"
        quantity = 10000 if is_csi else int(Decimal(item["target_weight"]) * 100000)
        response = await api_client.post("/api/holdings", json={
            **_holding_payload(item["id"], symbol=symbol, quantity=str(quantity)), "lot_size": "100",
        })
        assert response.status_code == 201, response.text
        db_session.add(MarketData(
            data_type="price", symbol=symbol, source="fixture", value=Decimal(1),
            market_time=now, fetched_at=now, status="valid",
        ))
    await db_session.commit()
    defaults = {
        "available_cny": "20000", "available_usd": "0", "minimum_contribution_cny": "20000",
        "allow_sell": True, "allow_fx": True, "tolerance": "0.02", "csi_reserve_cny": "5000",
    }
    saved = await api_client.put("/api/settings/rebalance-defaults", json=defaults)
    assert saved.status_code == 200, saved.text
    assert Decimal(saved.json()["csi_reserve_cny"]) == 5000
    preview = await preview_rebalance_with_defaults(db_session)
    assert preview.csi_reserve.existing_cny == 5000
    assert preview.csi_reserve.additional_cny == 8000
    assert preview.csi_reserve.total_cny == 13000
    assert sum(t.amount_cny for t in preview.result.trades) == 12000
    assert all(t.symbol != "510300" and t.action == "buy" for t in preview.result.trades)
    assert len(preview.result.projected_weights) == 5
    assert all(weight.after == weight.target for weight in preview.result.projected_weights)
    assert preview.result.remaining_cny == 0
    html = build_digest_html(
        analytics=await get_portfolio_analytics(db_session), rebalance=preview, local_date=now.date(),
    )
    assert "本次预留 ¥8,000.00" in html and "共留 ¥13,000.00" in html
    assert "¥12,000.00" in html
    for budget in ("0", "2000"):
        request = RebalancePreviewRequest(
            **{**defaults, "available_cny": budget, "csi_reserve_cny": "30000"},
            session_token="protected", request_token=budget,
        )
        locked = await preview_rebalance_from_current_data(db_session, request)
        assert locked.csi_reserve.additional_cny == 0
        assert locked.csi_reserve.total_cny == 30000
        assert all(t.symbol != "510300" and t.action == "buy" for t in locked.result.trades)
        assert sum(t.amount_cny for t in locked.result.trades) + locked.result.remaining_cny == Decimal(budget)
    again = await api_client.get("/api/settings/rebalance-defaults")
    assert Decimal(again.json()["csi_reserve_cny"]) == 5000
