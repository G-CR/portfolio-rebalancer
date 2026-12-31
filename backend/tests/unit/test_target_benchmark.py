from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal as D, localcontext

from app.domain.target_benchmark import Observation, CashEvent, build_benchmark


def obs(day, amount, quantities, hour=20):
    return Observation(day, datetime.combine(day, time(hour), timezone.utc),
                       D(str(amount)), {k: D(str(v)) for k,v in quantities.items()})


def event(day, before, after, cash, *, key="x", recorded=None, fallback=False, reason=None):
    return CashEvent(day, recorded or datetime.combine(day,time(12),timezone.utc),
                     key,D(str(before)),D(str(after)),
                     D(str(cash)) if cash is not None else None,
                     fallback,reason)


def test_same_capital_and_half_year_contribution_compound():
    start=date(2025,1,1)
    middle=start+timedelta(days=182)
    end=start+timedelta(days=365)
    r=build_benchmark([obs(start,10000,{"x":10}),obs(middle,20000,{"x":20}),obs(end,21000,{"x":20})],
                      [event(middle,10,20,10000)],D(".06"))
    assert r.coverage_from==start and r.coverage_to==end
    assert r.points[-1].actual_pnl==D(1000)
    with localcontext() as ctx:
        ctx.prec=60
        expected=D(600)+D(10000)*(D("1.06")**(D(183)/365)-1)
    assert r.points[-1].benchmark_pnl.quantize(D(".01"))==expected.quantize(D(".01"))
    assert r.points[1].benchmark_pnl.quantize(D(".01"))==(D(10000)*(D("1.06")**(D(182)/365)-1)).quantize(D(".01"))
    assert r.points[-1].excess_pnl.quantize(D(".01"))==(D(1000)-expected).quantize(D(".01"))


def test_weekend_days_accrue_and_partial_sale_at_actual_date():
    friday=date(2026,12,25)
    saturday=friday+timedelta(days=1)
    monday=friday+timedelta(days=3)
    r=build_benchmark([obs(friday,1000,{"x":10}),obs(monday,750,{"x":8})],
                      [event(saturday,10,8,-200)],D(".06"))
    assert r.points[-1].actual_pnl==D(-50)
    expected=D(1000)*D("1.06")**(D(3)/365)-D(200)*D("1.06")**(D(2)/365)-D(800)
    assert r.points[-1].benchmark_pnl.quantize(D(".01"))==expected.quantize(D(".01"))
    assert r.points[-1].net_contribution==D(-200)


def test_unknown_transaction_restarts_at_next_verified_valuation_and_labels_coverage():
    start=date(2026,10,15)
    next_day=start+timedelta(days=1)
    end=start+timedelta(days=4)
    r=build_benchmark([obs(start,1000,{"x":10}),obs(next_day,1700,{"x":17}),obs(end,1704,{"x":17})],
                      [event(next_day,10,17,None,reason="reference_fx_missing")],D(".06"))
    assert r.coverage_from==next_day
    assert r.partial_reason=="reference_fx_missing"
    assert len(r.points)==2
    assert r.points[-1].actual_pnl==D(4)


def test_unrecorded_quantity_change_cannot_be_counted_as_profit():
    start=date(2026,10,15)
    next_day=start+timedelta(days=1)
    r=build_benchmark([obs(start,100,{"x":1}),obs(next_day,200,{"x":2})],[],D(".06"))
    assert r.points==()
    assert r.coverage_from==next_day
    assert r.partial_reason=="quantity_mismatch"


def test_zero_rate_and_record_date_fallback_are_disclosed():
    start=date(2026,10,15)
    end=start+timedelta(days=1)
    r=build_benchmark([obs(start,100,{"x":1}),obs(end,200,{"x":2})],
                      [event(end,1,2,100,fallback=True)],D(0))
    assert r.points[-1].benchmark_pnl==0
    assert r.record_date_fallback_count==1


def test_future_attributed_trade_cannot_be_backdated():
    friday=date(2026,12,25)
    monday=friday+timedelta(days=3)
    tuesday=monday+timedelta(days=1)
    trade=event(monday,1,2,100)
    early=obs(friday,100,{"x":1})
    # An observation attributed to Friday but captured on Monday after a trade
    # must not be silently used as the first valuation.
    invalid=Observation(friday, datetime.combine(monday,time(14),timezone.utc), D(200),{"x":D(2)})
    r=build_benchmark([early,invalid,obs(monday,200,{"x":2}),obs(tuesday,202,{"x":2})],[trade],D(".06"))
    assert r.coverage_from==friday
    assert r.points[-1].actual_pnl==2
    assert len(r.points)==3


def test_backdated_trade_invalidates_earlier_unadjusted_observations():
    first=date(2026,12,25)
    monday=first+timedelta(days=3)
    tuesday=monday+timedelta(days=1)
    later=tuesday+timedelta(days=1)
    trade=event(first,1,2,100,recorded=datetime.combine(tuesday,time(12),timezone.utc))
    r=build_benchmark([obs(first,100,{"x":1}),obs(monday,110,{"x":1}),obs(tuesday,200,{"x":2}),obs(later,205,{"x":2})],[trade],D(".06"))
    assert r.coverage_from==tuesday
    assert r.partial_reason=="backdated_trade"
    assert r.points[-1].actual_pnl==5
