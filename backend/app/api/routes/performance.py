from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.schemas.performance import PerformanceResponse
from app.services.errors import ServiceError
from app.services.performance import get_performance
from app.services.target_benchmark import get_target_benchmark
from app.schemas.target_benchmark import TargetBenchmarkResponse

router = APIRouter(prefix="/performance", tags=["performance"])


@router.get("", response_model=PerformanceResponse)
async def performance(from_date: date | None = None, to_date: date | None = None,
                      session: AsyncSession = Depends(get_session)) -> PerformanceResponse:
    try:
        return await get_performance(session, from_date, to_date)
    except ServiceError as exc:
        raise HTTPException(exc.status_code, detail=exc.to_detail()) from exc


@router.get("/benchmark", response_model=TargetBenchmarkResponse)
async def target_benchmark(annual_rate: Decimal = Query(Decimal("0.06"), ge=0, le=1),
                           session: AsyncSession = Depends(get_session)) -> TargetBenchmarkResponse:
    report = await get_target_benchmark(session, annual_rate)
    return TargetBenchmarkResponse.model_validate(report)
