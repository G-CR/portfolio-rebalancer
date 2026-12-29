from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace as NS
from app.domain.cost_basis import FeeRule
from app.schemas.cost_adjustment import PurchasePreviewRequest, SellPreviewRequest
from app.services.cost_adjustments import ResolvedFeeDefaults, _preview_purchase_from_holding, _preview_sell_from_holding

def holding():
    return NS(quantity=D("10"),average_cost_price=D("8.234"),trade_currency="CNY")

def test_manual_broker_cost_does_not_change_actual_purchase_flow(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("broker cost must not be recalculated")
    monkeypatch.setattr("app.services.cost_adjustments.add_purchase", forbidden)
    p=PurchasePreviewRequest(quantity="5",price="10",actual_fee="1",broker_average_cost_price="8.999",trade_date=date(2026,12,1))
    result=_preview_purchase_from_holding(holding(),p,ResolvedFeeDefaults("CNY",FeeRule(D(0),D(0),D(0),D(0))),D(1))
    assert result.after.quantity==D(15)
    assert result.after.average_price==D("8.999")
    assert D(result.input_summary["price"])==D(10)
    assert D(result.input_summary["resolved_fee_cny"])==D(1)
    assert result.input_summary["trade_date"]=="2026-12-01"

def test_sale_preserves_actual_settlement_independent_of_broker_cost():
    p=SellPreviewRequest(quantity="5",net_proceeds_trade_currency="59",broker_average_cost_price="7.999",trade_date=date(2026,12,1))
    result=_preview_sell_from_holding(holding(),p,D(1))
    assert result.after.average_price==D("7.999")
    assert result.after.quantity==D(5)
    assert D(result.input_summary["net_proceeds_trade_currency"])==D(59)
    assert D(result.input_summary["reference_fx"])==D(1)
