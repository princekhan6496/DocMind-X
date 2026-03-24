"""Anomaly routes — list, filter, review."""
from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import get_current_active_user
from app.models.document import AnomalyRecord, Document

router = APIRouter(prefix="/anomalies", tags=["Anomalies"])


@router.get("")
async def list_anomalies(
    severity: str | None = Query(default=None),
    anomaly_type: str | None = Query(default=None),
    is_reviewed: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    q = (select(AnomalyRecord)
         .join(Document)
         .where(Document.user_id == user["sub"], Document.is_archived == False))
    if severity:
        q = q.where(AnomalyRecord.severity == severity)
    if anomaly_type:
        q = q.where(AnomalyRecord.anomaly_type == anomaly_type)
    if is_reviewed is not None:
        q = q.where(AnomalyRecord.is_reviewed == is_reviewed)
    q = q.order_by(AnomalyRecord.risk_score.desc()).offset((page-1)*per_page).limit(per_page)
    result = await db.execute(q)
    anomalies = result.scalars().all()
    return {"items": [_a(a) for a in anomalies], "page": page, "per_page": per_page}


@router.post("/{anomaly_id}/review")
async def review_anomaly(
    anomaly_id: uuid.UUID,
    outcome: str,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    r = await db.execute(select(AnomalyRecord).where(AnomalyRecord.id == anomaly_id))
    anomaly = r.scalar_one_or_none()
    if not anomaly:
        raise HTTPException(status_code=404, detail="Anomaly not found")
    anomaly.is_reviewed = True
    anomaly.review_outcome = outcome
    await db.commit()
    return {"message": "Anomaly reviewed", "outcome": outcome}


def _a(a) -> dict:
    return {
        "id": str(a.id), "document_id": str(a.document_id),
        "anomaly_type": a.anomaly_type, "severity": a.severity,
        "risk_score": a.risk_score, "confidence": a.confidence,
        "description": a.description, "evidence": a.evidence,
        "detection_method": a.detection_method, "is_reviewed": a.is_reviewed,
        "review_outcome": a.review_outcome,
    }
