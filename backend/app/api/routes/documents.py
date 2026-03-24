"""
Documents API — upload, list, detail, process, corrections, cross-doc links.
"""
from __future__ import annotations

import uuid

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import get_current_active_user
from app.schemas.document import (
    CorrectionRequest, DocumentUploadResponse
)
from app.services.document_service import document_service
from app.services.pipeline import run_full_pipeline

router = APIRouter(prefix="/documents", tags=["Documents"])
log = structlog.get_logger()


@router.post("/upload", response_model=DocumentUploadResponse, status_code=201)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    batch_id: str | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Upload a single document and start background processing pipeline."""
    file_bytes = await file.read()
    content_type = file.content_type or "application/octet-stream"

    doc = await document_service.create_document(
        db=db,
        file_bytes=file_bytes,
        original_filename=file.filename or "upload",
        content_type=content_type,
        user_id=user["sub"],
        batch_id=batch_id,
    )
    await db.commit()

    background_tasks.add_task(_run_pipeline_bg, str(doc.id), file_bytes, doc.file_type)

    log.info("upload_complete", doc_id=str(doc.id), filename=file.filename)
    return DocumentUploadResponse(
        document_id=doc.id,
        filename=doc.filename,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        status=doc.status,
        message="Document uploaded. Processing started.",
    )


@router.post("/upload/batch", status_code=201)
async def upload_batch(
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(...),
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Upload multiple documents as a batch."""
    import secrets

    batch_id = secrets.token_urlsafe(8)
    results = []
    docs_to_process: list[tuple[str, bytes, str]] = []

    for file in files:
        file_bytes = await file.read()
        content_type = file.content_type or "application/octet-stream"

        try:
            doc = await document_service.create_document(
                db=db,
                file_bytes=file_bytes,
                original_filename=file.filename or "upload",
                content_type=content_type,
                user_id=user["sub"],
                batch_id=batch_id,
            )
            docs_to_process.append((str(doc.id), file_bytes, doc.file_type))
            results.append(
                {
                    "filename": file.filename,
                    "document_id": str(doc.id),
                    "status": "queued",
                }
            )
        except ValueError as e:
            results.append({"filename": file.filename, "error": str(e)})

    await db.commit()

    for doc_id_str, file_bytes, file_ext in docs_to_process:
        background_tasks.add_task(_run_pipeline_bg, doc_id_str, file_bytes, file_ext)

    return {"batch_id": batch_id, "documents": results}


@router.get("", response_model=dict)
async def list_documents(
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    status: str | None = Query(default=None),
    doc_type: str | None = Query(default=None),
    batch_id: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """List documents with pagination and filtering."""
    docs, total = await document_service.list_documents(
        db=db,
        user_id=user["sub"],
        page=page,
        per_page=per_page,
        status=status,
        doc_type=doc_type,
        batch_id=batch_id,
    )
    return {
        "items": [_to_list_item(d) for d in docs],
        "total": total,
        "page": page,
        "per_page": per_page,
        "pages": (total + per_page - 1) // per_page,
    }


@router.get("/{doc_id}")
async def get_document(
    doc_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Get full document detail with fields, tables, anomalies."""
    doc = await document_service.get_document(db, doc_id, user["sub"])
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return _to_detail(doc)


@router.get("/{doc_id}/status")
async def get_processing_status(
    doc_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Poll document processing status."""
    doc = await document_service.get_document(db, doc_id, user["sub"])
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return {
        "document_id": doc_id,
        "status": doc.status,
        "error": doc.error_message,
        "processing_duration_ms": doc.processing_duration_ms,
    }


@router.post("/{doc_id}/reprocess")
async def reprocess_document(
    doc_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Re-run the full pipeline on an existing document."""
    doc = await document_service.get_document(db, doc_id, user["sub"])
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")

    from app.services.storage import storage_service

    file_bytes = await storage_service.download_file(doc.storage_path)
    background_tasks.add_task(_run_pipeline_bg, str(doc_id), file_bytes, doc.file_type)
    await document_service.update_status(db, doc_id, "pending")
    await db.commit()
    return {"message": "Reprocessing started", "document_id": doc_id}


@router.post("/{doc_id}/corrections")
async def submit_correction(
    doc_id: uuid.UUID,
    correction: CorrectionRequest,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Submit a human correction for active learning."""
    doc = await document_service.get_document(db, doc_id, user["sub"])
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    saved = await document_service.save_correction(db, doc_id, user["sub"], correction)
    await db.commit()
    return {"message": "Correction saved", "correction_id": str(saved.id)}


@router.get("/{doc_id}/links")
async def get_document_links(
    doc_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Find cross-document links for this document."""
    from app.ml.cross_doc_service import cross_doc_service

    doc = await document_service.get_document(db, doc_id, user["sub"])
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    links = await cross_doc_service.find_links(doc_id, db)
    await db.commit()
    return {"document_id": doc_id, "links": links}


@router.delete("/{doc_id}", status_code=204)
async def delete_document(
    doc_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: dict = Depends(get_current_active_user),
):
    """Soft-delete (archive) a document."""
    from sqlalchemy import select
    from app.models.document import Document

    r = await db.execute(select(Document).where(Document.id == doc_id, Document.user_id == user["sub"]))
    doc = r.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    doc.is_archived = True
    await db.commit()


async def _run_pipeline_bg(doc_id_str: str, file_bytes: bytes, file_ext: str):
    """Run pipeline in an isolated session (background task)."""
    from app.core.database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        try:
            doc_id = uuid.UUID(doc_id_str)
            await run_full_pipeline(doc_id, db, file_bytes, file_ext=file_ext)
        except Exception as e:
            log.error("bg_pipeline_error", doc_id=doc_id_str, error=str(e))


def _to_list_item(doc) -> dict:
    return {
        "id": str(doc.id),
        "filename": doc.filename,
        "original_name": doc.original_name,
        "file_type": doc.file_type,
        "file_size_bytes": doc.file_size_bytes,
        "doc_type": doc.doc_type,
        "status": doc.status,
        "created_at": doc.created_at.isoformat(),
        "anomaly_count": len(doc.anomalies) if hasattr(doc, "anomalies") and doc.anomalies else 0,
        "field_count": len(doc.fields) if hasattr(doc, "fields") and doc.fields else 0,
    }


def _to_detail(doc) -> dict:
    return {
        "id": str(doc.id),
        "filename": doc.filename,
        "original_name": doc.original_name,
        "file_type": doc.file_type,
        "file_size_bytes": doc.file_size_bytes,
        "storage_url": doc.storage_url,
        "page_count": doc.page_count,
        "doc_type": doc.doc_type,
        "classification_confidence": doc.classification_confidence,
        "classification_model": doc.classification_model,
        "classification_alternatives": doc.classification_alternatives,
        "status": doc.status,
        "error_message": doc.error_message,
        "ocr_engine": doc.ocr_engine,
        "batch_id": doc.batch_id,
        "processing_duration_ms": doc.processing_duration_ms,
        "created_at": doc.created_at.isoformat(),
        "updated_at": doc.updated_at.isoformat(),
        "fields": [_field_to_dict(f) for f in (doc.fields or [])],
        "tables": [_table_to_dict(t) for t in (doc.tables or [])],
        "anomalies": [_anomaly_to_dict(a) for a in (doc.anomalies or [])],
    }


def _field_to_dict(f) -> dict:
    return {
        "id": str(f.id),
        "field_name": f.field_name,
        "raw_value": f.raw_value,
        "normalized_value": f.normalized_value,
        "confidence": f.confidence,
        "source_page": f.source_page,
        "source_bbox": f.source_bbox,
        "extraction_method": f.extraction_method,
        "is_corrected": f.is_corrected,
        "corrected_value": f.corrected_value,
    }


def _table_to_dict(t) -> dict:
    return {
        "id": str(t.id),
        "table_index": t.table_index,
        "page_number": t.page_number,
        "bbox": t.bbox,
        "headers": t.headers,
        "rows": t.rows,
        "num_rows": t.num_rows,
        "num_cols": t.num_cols,
        "confidence": t.confidence,
        "table_type": t.table_type,
    }


def _anomaly_to_dict(a) -> dict:
    return {
        "id": str(a.id),
        "anomaly_type": a.anomaly_type,
        "severity": a.severity,
        "risk_score": a.risk_score,
        "confidence": a.confidence,
        "description": a.description,
        "evidence": a.evidence,
        "detection_method": a.detection_method,
        "is_reviewed": a.is_reviewed,
    }