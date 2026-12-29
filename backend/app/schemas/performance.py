from datetime import date

from pydantic import BaseModel, ConfigDict

from app.domain.performance import Report
from app.schemas.common import DecimalString


class ContributionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    holding_id: str
    symbol: str
    name: str
    pnl: DecimalString


class PeriodPerformanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    date_from: date
    date_to: date
    coverage_from: date | None
    coverage_to: date | None
    pnl: DecimalString | None
    return_rate: DecimalString | None
    complete: bool
    reason: str | None
    contributions: list[ContributionResponse]
    partial_pnl: DecimalString | None = None
    known_days: int = 0
    total_days: int = 0


class PerformanceResponse(BaseModel):
    first_snapshot_date: date | None
    latest_snapshot_date: date | None
    currency: str = "CNY"
    methodology: str = "modified_dietz_daily_midpoint"
    summary: PeriodPerformanceResponse
    days: list[PeriodPerformanceResponse]
    months: list[PeriodPerformanceResponse]
    years: list[PeriodPerformanceResponse]

    @classmethod
    def from_report(cls, report: Report, opened_on: date | None, latest: date | None):
        return cls(first_snapshot_date=opened_on, latest_snapshot_date=latest,
                   summary=PeriodPerformanceResponse.model_validate(report.summary),
                   days=[PeriodPerformanceResponse.model_validate(row) for row in report.days],
                   months=[PeriodPerformanceResponse.model_validate(row) for row in report.months],
                   years=[PeriodPerformanceResponse.model_validate(row) for row in report.years])
