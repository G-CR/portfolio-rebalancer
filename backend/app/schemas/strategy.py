from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

from app.domain.valuation_strategy import ValuationCycle

Money = Annotated[Decimal, Field(ge=0, max_digits=22, decimal_places=6)]
ZERO = Decimal(0)
Month = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


class Balances(BaseModel):
    csi_cash: Money = ZERO
    csi_repo: Money = ZERO
    rebalance_cny: Money = ZERO
    rebalance_usd: Money = ZERO


class StrategySetup(Balances):
    holding_id: UUID


class MonthlyAllocation(BaseModel):
    month: Month
    amount: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=2)]


class ValuationSignal(BaseModel):
    month: Month
    observation_date: date
    percentile: Annotated[Decimal, Field(ge=0, le=100, decimal_places=6)]
    source: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class StrategyState(StrategySetup):
    contributions: dict[Month, Money] = Field(default_factory=dict)
    balance_events: list[dict[str, str]] = Field(default_factory=list)
    signal: ValuationSignal | None = None
    cycle: ValuationCycle = Field(default_factory=ValuationCycle)
    version: int = Field(default=1, ge=1)


class BalanceReconciliation(Balances):
    expected_version: int
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
