"""
Processing pipeline orchestrator.
Runs OCR → Classify → Extract → Tables → Embed → Anomaly → CrossDoc
in sequence for each document.
"""
from __future__ import annotations

import uuid

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.services.document_service import document_service

settings = get_settings()
log = structlog.get_logger()


async def run_full_pipeline(doc_id: uuid.UUID, db: AsyncSession, file_bytes: bytes) -> None:
    """
    Full async processing pipeline.
    Each stage updates the document status so the frontend can poll progress.
    """
    try:
        # Stage 1: Preprocessing
        await document_service.update_status(db, doc_id, "preprocessing")
        await db.commit()
        preprocessed_pages = await _run_preprocessing(file_bytes)

        # Stage 2: OCR
        await document_service.update_status(db, doc_id, "ocr")
        await db.commit()
        ocr_result = await _run_ocr(doc_id, preprocessed_pages, db)

        # Stage 3: Classification
        await document_service.update_status(db, doc_id, "classifying")
        await db.commit()
        classification = await _run_classification(doc_id, ocr_result, preprocessed_pages)
        await document_service.save_classification(db, doc_id, classification)
        await db.commit()

        # Stage 4: Key-Value Extraction
        await document_service.update_status(db, doc_id, "extracting")
        await db.commit()
        fields = await _run_extraction(doc_id, ocr_result, preprocessed_pages, classification)
        await document_service.save_fields(db, doc_id, fields)
        await db.commit()

        # Stage 5: Table Detection + Structure
        await document_service.update_status(db, doc_id, "tables")
        await db.commit()
        tables = await _run_table_pipeline(doc_id, preprocessed_pages, ocr_result)
        await document_service.save_tables(db, doc_id, tables)
        await db.commit()

        # Stage 6: Chunking + Embedding
        await document_service.update_status(db, doc_id, "embedding")
        await db.commit()
        await _run_embedding(doc_id, ocr_result, fields, tables, db)
        await db.commit()

        # Stage 7: Anomaly Detection
        anomalies = await _run_anomaly_detection(doc_id, fields, tables, db)
        await document_service.save_anomalies(db, doc_id, anomalies)
        await db.commit()

        # Done
        await document_service.update_status(db, doc_id, "done")
        await db.commit()
        log.info("pipeline_complete", doc_id=str(doc_id))

    except Exception as e:
        log.error("pipeline_failed", doc_id=str(doc_id), error=str(e))
        await document_service.update_status(db, doc_id, "failed", error=str(e))
        await db.commit()
        raise


async def _run_preprocessing(file_bytes: bytes) -> list:
    from app.ml.preprocessing_service import preprocessing_service
    return await preprocessing_service.process(file_bytes)


async def _run_ocr(doc_id: uuid.UUID, pages: list, db: AsyncSession):
    from app.ml.ocr_service import ocr_service
    result = await ocr_service.run(pages)
    # Persist OCR engine info
    from sqlalchemy import select
    from app.models.document import Document
    r = await db.execute(select(Document).where(Document.id == doc_id))
    doc = r.scalar_one_or_none()
    if doc:
        doc.ocr_engine = result.engine
        doc.page_count = len(result.pages)
        doc.ocr_text_preview = result.pages[0].full_text[:500] if result.pages else ""
    return result


async def _run_classification(doc_id, ocr_result, pages):
    from app.ml.classification_service import classification_service
    return await classification_service.classify(ocr_result, pages)


async def _run_extraction(doc_id, ocr_result, pages, classification):
    from app.ml.extraction_service import extraction_service
    return await extraction_service.extract(ocr_result, pages, classification.doc_type)


async def _run_table_pipeline(doc_id, pages, ocr_result):
    from app.ml.table_service import table_service
    return await table_service.detect_and_parse(pages, ocr_result)


async def _run_embedding(doc_id, ocr_result, fields, tables, db):
    from app.ml.retrieval_service import retrieval_service
    await retrieval_service.embed_and_index(doc_id, ocr_result, fields, tables, db)


async def _run_anomaly_detection(doc_id, fields, tables, db):
    from app.ml.anomaly_service import anomaly_service
    return await anomaly_service.detect(doc_id, fields, tables, db)
