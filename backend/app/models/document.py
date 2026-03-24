"""
SQLAlchemy ORM models — Document, ProcessingJob, ExtractedField, TableRecord,
AnomalyRecord, CrossDocLink, Correction, Chunk.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    original_name: Mapped[str] = mapped_column(String(500), nullable=False)
    file_type: Mapped[str] = mapped_column(String(50), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    storage_url: Mapped[str | None] = mapped_column(String(1000))
    page_count: Mapped[int] = mapped_column(Integer, default=1)

    # Classification
    doc_type: Mapped[str | None] = mapped_column(String(100), index=True)
    classification_confidence: Mapped[float | None] = mapped_column(Float)
    classification_model: Mapped[str | None] = mapped_column(String(100))
    classification_alternatives: Mapped[dict | None] = mapped_column(JSONB)

    # Processing state
    status: Mapped[str] = mapped_column(
        String(50),
        default="pending",
        index=True,
        # pending | preprocessing | ocr | classifying | extracting | tables | embedding | done | failed
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_duration_ms: Mapped[int | None] = mapped_column(Integer)

    # OCR summary
    ocr_engine: Mapped[str | None] = mapped_column(String(50))
    ocr_text_preview: Mapped[str | None] = mapped_column(Text)

    # Metadata
    metadata: Mapped[dict] = mapped_column(JSONB, default=dict)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    batch_id: Mapped[str | None] = mapped_column(String(100), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    fields: Mapped[list[ExtractedField]] = relationship(back_populates="document", cascade="all, delete-orphan")
    tables: Mapped[list[TableRecord]] = relationship(back_populates="document", cascade="all, delete-orphan")
    anomalies: Mapped[list[AnomalyRecord]] = relationship(back_populates="document", cascade="all, delete-orphan")
    chunks: Mapped[list[DocumentChunk]] = relationship(back_populates="document", cascade="all, delete-orphan")
    corrections: Mapped[list[Correction]] = relationship(back_populates="document", cascade="all, delete-orphan")
    source_links: Mapped[list[CrossDocLink]] = relationship(
        foreign_keys="CrossDocLink.source_doc_id", back_populates="source_doc", cascade="all, delete-orphan"
    )


class ExtractedField(Base):
    __tablename__ = "extracted_fields"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), nullable=False, index=True)
    field_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    raw_value: Mapped[str | None] = mapped_column(Text)
    normalized_value: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    source_page: Mapped[int | None] = mapped_column(Integer)
    source_bbox: Mapped[dict | None] = mapped_column(JSONB)  # {x0, y0, x1, y1}
    extraction_method: Mapped[str | None] = mapped_column(String(100))
    is_corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    corrected_value: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped[Document] = relationship(back_populates="fields")


class TableRecord(Base):
    __tablename__ = "table_records"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), nullable=False, index=True)
    table_index: Mapped[int] = mapped_column(Integer, default=0)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    bbox: Mapped[dict | None] = mapped_column(JSONB)
    headers: Mapped[list | None] = mapped_column(JSONB)
    rows: Mapped[list | None] = mapped_column(JSONB)
    num_rows: Mapped[int] = mapped_column(Integer, default=0)
    num_cols: Mapped[int] = mapped_column(Integer, default=0)
    confidence: Mapped[float | None] = mapped_column(Float)
    is_corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    corrected_data: Mapped[dict | None] = mapped_column(JSONB)
    table_type: Mapped[str | None] = mapped_column(String(100))  # line_items, transactions, etc.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped[Document] = relationship(back_populates="tables")


class AnomalyRecord(Base):
    __tablename__ = "anomaly_records"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), nullable=False, index=True)
    anomaly_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(50), default="medium")  # low | medium | high | critical
    risk_score: Mapped[float | None] = mapped_column(Float)
    confidence: Mapped[float | None] = mapped_column(Float)
    description: Mapped[str | None] = mapped_column(Text)
    evidence: Mapped[dict | None] = mapped_column(JSONB)
    detection_method: Mapped[str | None] = mapped_column(String(100))
    is_reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    review_outcome: Mapped[str | None] = mapped_column(String(50))  # confirmed | dismissed | uncertain
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped[Document] = relationship(back_populates="anomalies")


class CrossDocLink(Base):
    __tablename__ = "cross_doc_links"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_doc_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), nullable=False, index=True)
    target_doc_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), nullable=False, index=True)
    link_type: Mapped[str] = mapped_column(String(100), nullable=False)
    # invoice_po_match | receipt_claim_match | near_duplicate | vendor_repeat | mismatch
    similarity_score: Mapped[float | None] = mapped_column(Float)
    match_evidence: Mapped[dict | None] = mapped_column(JSONB)
    mismatch_details: Mapped[dict | None] = mapped_column(JSONB)
    is_confirmed: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    source_doc: Mapped[Document] = relationship(foreign_keys=[source_doc_id], back_populates="source_links")
    target_doc: Mapped[Document] = relationship(foreign_keys=[target_doc_id])


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_type: Mapped[str] = mapped_column(String(50), default="text")  # text | table | field
    content: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer)
    bbox: Mapped[dict | None] = mapped_column(JSONB)
    qdrant_id: Mapped[str | None] = mapped_column(String(100))  # vector store ref
    metadata: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped[Document] = relationship(back_populates="chunks")


class Correction(Base):
    __tablename__ = "corrections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    correction_type: Mapped[str] = mapped_column(String(100), nullable=False)
    # doc_class | field_value | table_cell | anomaly_label
    target_id: Mapped[str | None] = mapped_column(String(100))  # id of field/table/anomaly
    original_value: Mapped[str | None] = mapped_column(Text)
    corrected_value: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    used_in_training: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    document: Mapped[Document] = relationship(back_populates="corrections")
