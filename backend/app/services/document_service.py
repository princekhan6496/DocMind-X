"""
Document service — orchestrates the full processing pipeline.
Upload → Preprocess → OCR → Classify → Extract → Tables → Embed → Anomaly
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

import structlog
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.cache import cache_delete, cache_get, cache_set
from app.models.document import (
    AnomalyRecord, Correction, CrossDocLink, Document, DocumentChunk,
    ExtractedField, TableRecord
)
from app.schemas.document import (
    AnomalySchema, ClassificationResult, CorrectionRequest,
    CrossDocLinkSchema, DocumentDetail, DocumentListItem,
    ExtractedFieldSchema, TableSchema
)
from app.services.storage import storage_service

log = structlog.get_logger()

CACHE_TTL = 300  # 5 minutes


class DocumentService:

    async def create_document(
        self,
        db: AsyncSession,
        file_bytes: bytes,
        original_filename: str,
        content_type: str,
        user_id: str,
        batch_id: str | None = None,
    ) -> Document:
        error = storage_service.validate_file(original_filename, file_bytes)
        if error:
            raise ValueError(error)

        storage_path, storage_url = await storage_service.upload_file(
            file_bytes, original_filename, user_id, content_type
        )
        doc = Document(
            user_id=user_id,
            filename=Path(storage_path).name,
            original_name=original_filename,
            file_type=Path(original_filename).suffix.lower().lstrip("."),
            file_size_bytes=len(file_bytes),
            storage_path=storage_path,
            storage_url=storage_url,
            status="pending",
            batch_id=batch_id,
        )
        db.add(doc)
        await db.flush()
        log.info("document_created", doc_id=str(doc.id), filename=original_filename)
        return doc

    async def get_document(self, db: AsyncSession, doc_id: uuid.UUID, user_id: str) -> Document | None:
        cache_key = f"doc:{doc_id}"
        if cached := cache_get(cache_key):
            return cached  # type: ignore[return-value]

        result = await db.execute(
            select(Document)
            .options(
                selectinload(Document.fields),
                selectinload(Document.tables),
                selectinload(Document.anomalies),
            )
            .where(Document.id == doc_id, Document.user_id == user_id, Document.is_archived == False)
        )
        return result.scalar_one_or_none()

    async def list_documents(
        self,
        db: AsyncSession,
        user_id: str,
        page: int = 1,
        per_page: int = 20,
        status: str | None = None,
        doc_type: str | None = None,
        batch_id: str | None = None,
    ) -> tuple[list[Document], int]:
        query = select(Document).where(Document.user_id == user_id, Document.is_archived == False)
        if status:
            query = query.where(Document.status == status)
        if doc_type:
            query = query.where(Document.doc_type == doc_type)
        if batch_id:
            query = query.where(Document.batch_id == batch_id)

        count_result = await db.execute(
            select(func.count()).select_from(query.subquery())
        )
        total = count_result.scalar_one()

        query = query.order_by(Document.created_at.desc()).offset((page - 1) * per_page).limit(per_page)
        result = await db.execute(query)
        docs = result.scalars().all()
        return list(docs), total

    async def update_status(
        self,
        db: AsyncSession,
        doc_id: uuid.UUID,
        status: str,
        error: str | None = None,
    ) -> None:
        result = await db.execute(select(Document).where(Document.id == doc_id))
        doc = result.scalar_one_or_none()
        if doc:
            doc.status = status
            if error:
                doc.error_message = error
            if status == "preprocessing":
                doc.processing_started_at = datetime.now(UTC)
            if status in ("done", "failed"):
                doc.processing_completed_at = datetime.now(UTC)
                if doc.processing_started_at:
                    delta = doc.processing_completed_at - doc.processing_started_at
                    doc.processing_duration_ms = int(delta.total_seconds() * 1000)
            cache_delete(f"doc:{doc_id}")

    async def save_classification(
        self, db: AsyncSession, doc_id: uuid.UUID, result: ClassificationResult
    ) -> None:
        r = await db.execute(select(Document).where(Document.id == doc_id))
        doc = r.scalar_one_or_none()
        if doc:
            doc.doc_type = result.doc_type
            doc.classification_confidence = result.confidence
            doc.classification_model = result.model
            doc.classification_alternatives = result.alternatives
            cache_delete(f"doc:{doc_id}")

    async def save_fields(
        self,
        db: AsyncSession,
        doc_id: uuid.UUID,
        fields: list[dict],
    ) -> list[ExtractedField]:
        # Remove old extractions first
        existing = await db.execute(select(ExtractedField).where(ExtractedField.document_id == doc_id))
        for f in existing.scalars():
            await db.delete(f)

        saved = []
        for f in fields:
            field = ExtractedField(document_id=doc_id, **f)
            db.add(field)
            saved.append(field)
        await db.flush()
        cache_delete(f"doc:{doc_id}")
        return saved

    async def save_tables(self, db: AsyncSession, doc_id: uuid.UUID, tables: list[dict]) -> list[TableRecord]:
        existing = await db.execute(select(TableRecord).where(TableRecord.document_id == doc_id))
        for t in existing.scalars():
            await db.delete(t)

        saved = []
        for t in tables:
            table = TableRecord(document_id=doc_id, **t)
            db.add(table)
            saved.append(table)
        await db.flush()
        cache_delete(f"doc:{doc_id}")
        return saved

    async def save_anomalies(self, db: AsyncSession, doc_id: uuid.UUID, anomalies: list[dict]) -> None:
        for a in anomalies:
            record = AnomalyRecord(document_id=doc_id, **a)
            db.add(record)
        cache_delete(f"doc:{doc_id}")

    async def save_correction(
        self,
        db: AsyncSession,
        doc_id: uuid.UUID,
        user_id: str,
        req: CorrectionRequest,
    ) -> Correction:
        correction = Correction(
            document_id=doc_id,
            user_id=user_id,
            correction_type=req.correction_type,
            target_id=req.target_id,
            original_value=req.original_value,
            corrected_value=req.corrected_value,
            notes=req.notes,
        )
        db.add(correction)

        # Apply to the relevant record
        if req.correction_type == "field_value" and req.target_id:
            r = await db.execute(
                select(ExtractedField).where(ExtractedField.id == uuid.UUID(req.target_id))
            )
            field = r.scalar_one_or_none()
            if field:
                field.is_corrected = True
                field.corrected_value = req.corrected_value

        elif req.correction_type == "doc_class":
            r = await db.execute(select(Document).where(Document.id == doc_id))
            doc = r.scalar_one_or_none()
            if doc:
                doc.doc_type = req.corrected_value

        await db.flush()
        cache_delete(f"doc:{doc_id}")
        return correction

    async def get_dashboard_stats(self, db: AsyncSession, user_id: str) -> dict:
        cache_key = f"stats:{user_id}"
        if cached := cache_get(cache_key):
            return cached

        total = await db.execute(
            select(func.count(Document.id)).where(Document.user_id == user_id, Document.is_archived == False)
        )
        processed = await db.execute(
            select(func.count(Document.id)).where(
                Document.user_id == user_id, Document.status == "done", Document.is_archived == False
            )
        )
        anomalies = await db.execute(
            select(func.count(AnomalyRecord.id))
            .join(Document)
            .where(Document.user_id == user_id, AnomalyRecord.is_reviewed == False)
        )
        # Doc type distribution
        type_dist = await db.execute(
            select(Document.doc_type, func.count(Document.id))
            .where(Document.user_id == user_id, Document.doc_type.isnot(None))
            .group_by(Document.doc_type)
        )
        stats = {
            "total_documents": total.scalar_one(),
            "processed_documents": processed.scalar_one(),
            "pending_anomalies": anomalies.scalar_one(),
            "doc_type_distribution": {row[0]: row[1] for row in type_dist},
        }
        cache_set(cache_key, stats, ttl_seconds=60)
        return stats


document_service = DocumentService()
