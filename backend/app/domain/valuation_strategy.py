from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel, Field

ZERO = Decimal(0)
BUY_TARGETS = {30: Decimal(".5"), 25: Decimal(".7"), 20: Decimal(".9"), 15: Decimal(1)}
SELL_TARGETS = {70: Decimal(".2"), 75: Decimal(".4"), 80: Decimal(".6"), 85: Decimal(".8"), 90: Decimal(1)}


class ValuationCycle(BaseModel):
    buy_completed: int | None = None
    buy_pending: dict[int, Decimal] = Field(default_factory=dict)
    sell_completed: int | None = None
    sell_start: Decimal | None = Field(default=None, ge=0)
    sold: Decimal = Field(default=ZERO, ge=0)


@dataclass(frozen=True)
class ValuationTrade:
    action: str
    tier: int
    quantity: Decimal
    amount: Decimal
    target_quantity: Decimal


def valuation_trade(
    percentile: Decimal,
    *,
    price: Decimal,
    quantity: Decimal,
    cash: Decimal,
    pending_repo: Decimal,
    lot: Decimal,
    cycle: ValuationCycle,
) -> ValuationTrade | None:
    buy = min((tier for tier in BUY_TARGETS if percentile <= tier), default=None)
    if buy is not None and (cycle.buy_completed is None or buy < cycle.buy_completed):
        target = ((price * quantity + cash + pending_repo) * BUY_TARGETS[buy] / price // lot) * lot
        target = cycle.buy_pending.get(buy, target)
        needed = max(ZERO, (target - quantity) // lot * lot)
        affordable = max(ZERO, cash // (price * lot) * lot)
        order = min(needed, affordable)
        return ValuationTrade("buy", buy, order, order * price, target)
    sell = max((tier for tier in SELL_TARGETS if percentile >= tier), default=None)
    if sell is not None and (cycle.sell_completed is None or sell > cycle.sell_completed):
        base = cycle.sell_start if cycle.sell_start is not None else quantity
        target = base if sell == 90 else base * SELL_TARGETS[sell] // lot * lot
        needed = min(quantity, max(ZERO, target - cycle.sold))
        order = needed if needed == quantity else needed // lot * lot
        return ValuationTrade("sell", sell, order, order * price, target)
    return None
