from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.schemas.performance import PerformanceResponse
from app.services.errors import ServiceError
from app.services.performance import get_performance

router = APIRouter(prefix="/performance", tags=["performance"])


@router.get("", response_model=PerformanceResponse)
async def performance(from_date: date | None = None, to_date: date | None = None,
                      session: AsyncSession = Depends(get_session)) -> PerformanceResponse:
    try:
        return await get_performance(session, from_date, to_date)
    except ServiceError as exc:
        raise HTTPException(exc.status_code, detail=exc.to_detail()) from exc
