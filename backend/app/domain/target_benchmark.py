"""Cash-flow matched target benchmark for the current invested sleeve.

No historical prices or cash flows are guessed; an unprovable transition
starts a new explicitly labelled comparison interval.
"""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, localcontext
from typing import Iterable

ZERO = Decimal(0)
ONE = Decimal(1)
YEAR_DAYS = Decimal(365)
QUANTITY_TOLERANCE = Decimal("0.000000000001")


@dataclass(frozen=True)
class Observation:
    day: date
    captured_at: datetime
    market_value: Decimal
    quantities: dict[str, Decimal]
    provisional: bool = False


@dataclass(frozen=True)
class CashEvent:
    day: date
    recorded_at: datetime
    holding_id: str
    before_quantity: Decimal
    after_quantity: Decimal
    amount: Decimal | None
    fallback_date: bool = False
    reason: str | None = None


@dataclass(frozen=True)
class BenchmarkPoint:
    day: date
    actual_pnl: Decimal
    benchmark_pnl: Decimal
    excess_pnl: Decimal
    market_value: Decimal
    benchmark_value: Decimal
    net_contribution: Decimal
    provisional: bool = False


@dataclass(frozen=True)
class BenchmarkReport:
    annual_rate: Decimal
    coverage_from: date | None
    coverage_to: date | None
    first_observation_date: date | None
    initial_market_value: Decimal | None
    partial_reason: str | None
    record_date_fallback_count: int
    points: tuple[BenchmarkPoint, ...]


def _same_quantity(a: Decimal, b: Decimal) -> bool:
    return abs(a-b) <= QUANTITY_TOLERANCE


def _transition_reason(before: Observation, after: Observation,
                       events: list[CashEvent]) -> str | None:
    quantities = dict(before.quantities)
    for event in events:
        if event.day < before.day:
            return "backdated_trade"
        if event.reason or event.amount is None:
            return event.reason or "transaction_amount_missing"
        if not _same_quantity(quantities.get(event.holding_id, ZERO), event.before_quantity):
            return "quantity_mismatch"
        quantities[event.holding_id] = event.after_quantity
    if any(not _same_quantity(quantities.get(key, ZERO), after.quantities.get(key, ZERO))
           for key in quantities.keys() | after.quantities.keys()):
        return "quantity_mismatch"
    return None


def build_benchmark(observations: Iterable[Observation], events: Iterable[CashEvent],
                    annual_rate: Decimal) -> BenchmarkReport:
    if not annual_rate.is_finite() or not ZERO <= annual_rate <= ONE:
        raise ValueError("annual_rate must be between 0 and 1")
    ordered = sorted(observations, key=lambda item: item.captured_at)
    cash_events = sorted(events, key=lambda item: item.recorded_at)
    baseline = previous = None
    first_day = None
    partial_reason = None
    points: list[BenchmarkPoint] = []
    net = target = ZERO
    fallback_count = 0
    index = 0

    with localcontext() as ctx:
        ctx.prec = 60
        def grow(balance: Decimal, first: date, last: date) -> Decimal:
            return balance * (ONE+annual_rate)**(Decimal((last-first).days)/YEAR_DAYS)

        def start(observation: Observation):
            return [BenchmarkPoint(observation.day, ZERO, ZERO, ZERO,
                                   observation.market_value, observation.market_value,
                                   ZERO, observation.provisional)]

        for observation in ordered:
            if observation.market_value < ZERO or any(q < ZERO for q in observation.quantities.values()):
                continue
            # A morning snapshot may have been attributed to yesterday although
            # it already includes a trade dated today. Never backdate that trade.
            if any(event.recorded_at <= observation.captured_at and event.day > observation.day
                   for event in cash_events[index:]):
                continue
            if previous is not None and observation.day <= previous.day:
                continue
            next_index = index
            while next_index < len(cash_events) and cash_events[next_index].recorded_at <= observation.captured_at:
                next_index += 1
            interval = cash_events[index:next_index]
            index = next_index
            if baseline is None:
                first_day = observation.day
                baseline = previous = observation
                net, target, fallback_count = ZERO, observation.market_value, 0
                points = start(observation)
                continue

            reason = _transition_reason(previous, observation, interval)
            next_target, next_net = target, net
            if reason is None:
                accrual_day = previous.day
                # Value first, then enter / withdraw at the end of the trade day.
                # Net same-day events so an intraday exit/reentry cannot create
                # a fictitious overnight negative benchmark.
                grouped: dict[date, Decimal] = {}
                for event in interval:
                    grouped[event.day] = grouped.get(event.day, ZERO) + event.amount
                for day, amount in sorted(grouped.items()):
                    next_target = grow(next_target, accrual_day, day) + amount
                    next_net += amount
                    accrual_day = day
                    if next_target < ZERO:
                        reason = "benchmark_balance_negative"
                        break
                if reason is None:
                    next_target = grow(next_target, accrual_day, observation.day)

            if reason is not None:
                partial_reason = reason
                baseline = previous = observation
                net, target, fallback_count = ZERO, observation.market_value, 0
                points = start(observation)
                continue

            target, net = next_target, next_net
            fallback_count += sum(event.fallback_date for event in interval)
            actual_pnl = observation.market_value-baseline.market_value-net
            target_pnl = target-baseline.market_value-net
            points.append(BenchmarkPoint(observation.day, actual_pnl, target_pnl,
                                         actual_pnl-target_pnl, observation.market_value,
                                         target, net, observation.provisional))
            previous = observation

    return BenchmarkReport(annual_rate, baseline.day if baseline else None,
                           previous.day if previous else None, first_day,
                           baseline.market_value if baseline else None,
                           partial_reason, fallback_count,
                           tuple(points) if len(points) >= 2 else ())
