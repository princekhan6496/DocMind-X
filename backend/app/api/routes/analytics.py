"""Analytics / Dashboard routes."""
from __future__ import annotations
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import get_current_active_user
from app.services.document_service import document_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/dashboard")
async def get_dashboard(
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Return all dashboard metrics."""
    stats = await document_service.get_dashboard_stats(db, user["sub"])
    return stats
