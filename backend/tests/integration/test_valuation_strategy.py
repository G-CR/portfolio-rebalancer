from datetime import UTC, datetime
from decimal import Decimal

from app.db.models import MarketData
from app.services.rebalancing import preview_rebalance_with_defaults


async def test_cash_isolation_and_ladder_follow_actual_fills(api_client, db_session, monkeypatch):
    monkeypatch.setattr("app.services.valuation_strategy.latest_completed_month", lambda: "2026-11")
    monkeypatch.setattr("app.api.routes.strategy.latest_completed_month", lambda: "2026-11")
    classes = (await api_client.get("/api/asset-classes")).json()
    for index, item in enumerate(classes):
        symbol = f"51030{index}"
        response = await api_client.post("/api/holdings", json={
            "asset_class_id": item["id"], "symbol": symbol, "name": symbol, "market": "SH",
            "account_name": symbol, "trade_currency": "CNY", "quantity": "20", "average_cost_price": "10",
            "lot_size": "1", "quantity_precision": 0, "is_rebalance_preferred": True,
        })
        assert response.status_code == 201, response.text
        if index == 0:
            csi = response.json()
        now = datetime.now(UTC)
        db_session.add(MarketData(
            data_type="price", symbol=symbol, source="test", value=Decimal(10),
            market_time=now, fetched_at=now, status="valid",
        ))
    await db_session.commit()
    holding_id = csi["id"]
    setup = await api_client.post("/api/strategy/setup", json={"holding_id": holding_id, "csi_cash": "800"})
    assert setup.status_code == 200, setup.text

    endpoint = "/api/strategy/contribution"
    allocation = {"month": "2026-11", "amount": "500"}
    for _ in range(2):
        result = await api_client.post(endpoint, json=allocation)
        assert result.status_code == 200, result.text
        assert Decimal(result.json()["state"]["csi_cash"]) == 900
        assert Decimal(result.json()["state"]["rebalance_cny"]) == 400

    preview = await preview_rebalance_with_defaults(db_session)
    assert len(preview.result.projected_weights) == 4
    assert classes[0]["id"] not in [str(weight.asset_class_id) for weight in preview.result.projected_weights]
    net_spending = sum(
        trade.amount_cny if trade.action == "buy" else -trade.amount_cny
        for trade in preview.result.trades if trade.action in {"buy", "sell"}
    )
    assert net_spending <= 400

    async def signal(percentile):
        response = await api_client.put("/api/strategy/signal", json={
            "month": "2026-11", "observation_date": "2026-11-30",
            "percentile": percentile, "source": "fixture · PE TTM",
        })
        assert response.status_code == 200, response.text
        return response.json()

    plan = await signal("20")
    assert plan["trade"]["tier"] == 20
    assert Decimal(plan["trade"]["quantity"]) == 79
    assert (await api_client.get("/api/strategy")).json()["state"] == plan["state"]

    async def fill(operation, payload, version):
        response = await api_client.post(f"/api/cost-adjustments/{holding_id}/confirm", json={
            "operation": operation, "expected_version": version, "payload": payload,
        })
        assert response.status_code == 200, response.text
        return response.json()["holding_version"]

    version = await fill("purchase", {"quantity": "30", "price": "10", "actual_fee": "0"}, csi["version"])
    partial = (await api_client.get("/api/strategy")).json()
    assert Decimal(partial["state"]["csi_cash"]) == 600
    assert Decimal(partial["trade"]["quantity"]) == 49
    version = await fill("purchase", {"quantity": "49", "price": "10", "actual_fee": "0"}, version)
    assert (await signal("25"))["trade"] is None

    first_sell = await signal("70")
    assert Decimal(first_sell["trade"]["quantity"]) == 19
    version = await fill("sell", {"quantity": "19", "settlement_amount": "189"}, version)
    assert (await signal("70"))["trade"] is None
    later = await signal("80")
    assert Decimal(later["trade"]["quantity"]) == 40
    assert later["state"]["cycle"]["buy_completed"] is None
    assert Decimal(later["state"]["csi_cash"]) == 299
    clear = await signal("90")
    assert Decimal(clear["trade"]["quantity"]) == 80
    await fill("sell", {"quantity": "80", "settlement_amount": "799"}, version)
    assert (await signal("90"))["trade"] is None
    restarted = await signal("30")
    assert Decimal(restarted["trade"]["quantity"]) == 54
