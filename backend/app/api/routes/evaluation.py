"""Evaluation routes — model metrics, comparison, active learning queue."""
from __future__ import annotations
from fastapi import APIRouter, Depends
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import get_current_active_user
from app.models.document import Document, Correction, AnomalyRecord, ExtractedField

router = APIRouter(prefix="/evaluation", tags=["Evaluation"])


@router.get("/metrics")
async def get_metrics(
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Return aggregated model performance metrics."""
    # Correction-based accuracy estimation
    total_fields = await db.execute(
        select(func.count(ExtractedField.id))
        .join(Document)
        .where(Document.user_id == user["sub"])
    )
    corrected_fields = await db.execute(
        select(func.count(ExtractedField.id))
        .join(Document)
        .where(Document.user_id == user["sub"], ExtractedField.is_corrected == True)
    )
    tf = total_fields.scalar_one() or 1
    cf = corrected_fields.scalar_one()
    field_accuracy = round(1 - cf / tf, 3) if tf > 0 else None

    # Classification model distribution
    model_dist = await db.execute(
        select(Document.classification_model, func.count(Document.id))
        .where(Document.user_id == user["sub"], Document.classification_model.isnot(None))
        .group_by(Document.classification_model)
    )
    # Anomaly type distribution
    anomaly_dist = await db.execute(
        select(AnomalyRecord.anomaly_type, func.count(AnomalyRecord.id))
        .join(Document)
        .where(Document.user_id == user["sub"])
        .group_by(AnomalyRecord.anomaly_type)
    )
    return {
        "extraction": {
            "total_fields": tf,
            "corrected_fields": cf,
            "estimated_accuracy": field_accuracy,
        },
        "classification_model_usage": {row[0]: row[1] for row in model_dist},
        "anomaly_type_distribution": {row[0]: row[1] for row in anomaly_dist},
    }


@router.get("/active-learning-queue")
async def get_active_learning_queue(
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Return low-confidence examples needing human review."""
    low_conf_fields = await db.execute(
        select(ExtractedField, Document.original_name)
        .join(Document)
        .where(
            Document.user_id == user["sub"],
            ExtractedField.confidence < 0.6,
            ExtractedField.is_corrected == False,
        )
        .order_by(ExtractedField.confidence)
        .limit(50)
    )
    items = [
        {
            "field_id": str(row[0].id),
            "document_id": str(row[0].document_id),
            "document_name": row[1],
            "field_name": row[0].field_name,
            "raw_value": row[0].raw_value,
            "confidence": row[0].confidence,
            "extraction_method": row[0].extraction_method,
        }
        for row in low_conf_fields
    ]
    return {"queue": items, "count": len(items)}


@router.get("/corrections-export")
async def export_corrections(
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Export correction dataset for retraining."""
    result = await db.execute(
        select(Correction)
        .join(Document)
        .where(Document.user_id == user["sub"], Correction.used_in_training == False)
        .order_by(Correction.created_at.desc())
        .limit(500)
    )
    corrections = result.scalars().all()
    return {
        "corrections": [
            {
                "id": str(c.id), "document_id": str(c.document_id),
                "correction_type": c.correction_type, "target_id": c.target_id,
                "original_value": c.original_value, "corrected_value": c.corrected_value,
                "created_at": c.created_at.isoformat(),
            }
            for c in corrections
        ],
        "count": len(corrections),
    }
