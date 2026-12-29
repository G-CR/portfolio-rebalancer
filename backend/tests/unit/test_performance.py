from datetime import date
from decimal import Decimal as D

import pytest

from app.domain.performance import Flow, Point, Position, calculate_period, build_report


def day(n):
    return date(2026, 12, n)


def point(n, quantity, value, **kwargs):
    return Point(day(n), (Position("A", "510300", "沪深300", D(quantity), D(value)),), **kwargs)


def flow(n, kind, quantity="0", price="0", cash="0", rate="1", ratio="1", amount="0", **kwargs):
    return Flow(on=day(n), holding_id="A", kind=kind, quantity=D(quantity), price=D(price),
                cash=None if cash is None else D(cash), fx=None if rate is None else D(rate),
                ratio=D(ratio), amount=D(amount), **kwargs)


def test_price_movement_without_trades():
    result = calculate_period(point(1, "10", "100"), point(2, "10", "110"), [], day(1))
    assert result.pnl == D(10)
    assert result.return_rate == D("0.1")
    assert result.contributions[0].pnl == D(10)


def test_new_purchase_is_not_profit_and_fee_is_cost():
    result = calculate_period(point(1, "10", "100"), point(2, "15", "150"),
                              [flow(2, "purchase", "5", "10", "-51")], day(1))
    assert result.pnl == D(-1)
    assert result.return_rate == D(-1) / D(125)


def test_sale_and_dividend_capture_distributed_returns():
    result = calculate_period(point(1, "10", "100"), point(2, "5", "60"),
                             [flow(2, "sale", "5", "12", "59"), flow(2, "dividend", cash="5", amount="5")], day(1))
    assert result.pnl == D(24)
    assert result.return_rate == D(24) / D("67.5")


def test_split_does_not_create_profit():
    result = calculate_period(point(1, "10", "100"), point(2, "20", "100"),
                             [flow(2, "split", ratio="2")], day(1))
    assert result.pnl == 0


def test_unreconciled_quantity_is_missing_not_a_fake_gain():
    result = calculate_period(point(1, "10", "100"), point(2, "15", "150"), [], day(1))
    assert result.pnl is None
    assert result.reason == "quantity_mismatch"


def test_missing_foreign_exchange_and_manual_correction_are_not_returns():
    r = calculate_period(point(1, "10", "100"), point(2, "11", "110"),
                         [flow(2, "purchase", "1", "10", None, None)], day(1))
    assert r.pnl is None
    r = calculate_period(point(1, "10", "100"), point(2, "10", "100"),
                         [flow(2, "manual_correction", cash=None)], day(1))
    assert r.pnl is None


def test_no_ledger_opening_or_stale_snapshot_is_not_valid():
    assert calculate_period(point(1, "10", "100"), point(2, "10", "110"), [], None).pnl is None
    assert calculate_period(point(1, "10", "100"), point(2, "10", "110", valid=False), [], day(1)).pnl is None


def test_missing_day_stays_missing_but_stage_amount_can_be_calculated():
    report = build_report([point(1, "10", "100"), point(3, "10", "120")], [], day(1), day(2), day(3))
    assert all(row.pnl is None for row in report.days)
    assert report.summary.pnl == D(20)
    assert report.summary.return_rate is None


def test_daily_returns_link_geometrically_not_sum():
    report = build_report([point(1, "10", "100"), point(2, "10", "110"), point(3, "10", "99")], [], day(1), day(2), day(3))
    assert report.summary.pnl == D(-1)
    assert report.summary.return_rate == D("-0.01")
    assert report.months[0].pnl == D(-1)


def test_fx_and_zero_starting_capital():
    result = calculate_period(Point(day(1), ()), point(2, "1", "72"),
                              [flow(2, "purchase", "1", "10", "-70", "7")], day(1))
    assert result.pnl == D(2)
    assert result.return_rate == D(2) / D(35)


def test_requested_range_does_not_call_partial_coverage_complete():
    report = build_report([point(2, "10", "100"), point(3, "10", "105")], [], day(1), day(1), day(4))
    assert report.summary.pnl == D(5)
    assert report.summary.coverage_from == day(3)
    assert report.summary.coverage_to == day(3)
    assert not report.summary.complete


def test_links_month_and_year_boundaries_and_retains_contributions():
    nov=date(2026,11,30)
    dec=date(2026,12,1)
    positions=lambda value: (Position("A","510300","宽基",D(10),D(value)),)
    result=build_report([Point(nov,positions("100")),Point(dec,positions("110")),Point(day(2),positions("105"))],[],
                        nov,dec,day(2))
    assert result.months[0].pnl==D(5)
    assert result.years[0].return_rate==D("0.05")
    assert sum((c.pnl for c in result.summary.contributions),D(0))==result.summary.pnl

def test_unpriced_sale_does_not_hide_verified_daily_amounts_in_period():
    points=[point(1,"10","100"),point(2,"10","110"),point(3,"5","55"),point(4,"5","60")]
    report=build_report(points,[flow(3,"unknown",reason="transaction_amount_missing")],day(1),day(2),day(4))
    assert report.summary.pnl is None
    assert report.summary.partial_pnl==D(15)
    assert report.summary.known_days==2
    assert report.summary.total_days==3
    assert report.summary.return_rate is None and not report.summary.complete
    assert sum((c.pnl for c in report.summary.contributions),D(0))==D(15)
