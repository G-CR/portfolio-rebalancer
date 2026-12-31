from datetime import date

from pydantic import BaseModel, ConfigDict

from app.schemas.common import DecimalString


class BenchmarkPointResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    day: date
    actual_pnl: DecimalString
    benchmark_pnl: DecimalString
    excess_pnl: DecimalString
    market_value: DecimalString
    benchmark_value: DecimalString
    net_contribution: DecimalString
    provisional: bool


class TargetBenchmarkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    annual_rate: DecimalString
    coverage_from: date | None
    coverage_to: date | None
    first_observation_date: date | None
    initial_market_value: DecimalString | None
    partial_reason: str | None
    record_date_fallback_count: int
    points: list[BenchmarkPointResponse]
