"""
DocMind-X Database Models
SQLAlchemy ORM models mapped to Supabase PostgreSQL tables.
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import (
    Column, String, Integer, Float, Boolean, DateTime, Text,
    ForeignKey, JSON, Enum as SAEnum, Index, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB, ARRAY
from sqlalchemy.orm import DeclarativeBase, relationship
from sqlalchemy.sql import func
import enum


class Base(DeclarativeBase):
    pass


# ── Enums ─────────────────────────────────────────────────────────────────────

class DocumentStatus(str, enum.Enum):
    UPLOADED    = "uploaded"
    QUEUED      = "queued"
    PROCESSING  = "processing"
    PROCESSED   = "processed"
    FAILED      = "failed"
    ARCHIVED    = "archived"


class DocumentClass(str, enum.Enum):
    INVOICE             = "invoice"
    RECEIPT             = "receipt"
    PURCHASE_ORDER      = "purchase_order"
    BANK_STATEMENT      = "bank_statement"
    REIMBURSEMENT_FORM  = "reimbursement_form"
    OFFICIAL_LETTER     = "official_letter"
    REPORT              = "report"
    LEDGER              = "ledger"
    SALARY_SLIP         = "salary_slip"
    UNKNOWN             = "unknown"


class AnomalySeverity(str, enum.Enum):
    LOW    = "low"
    MEDIUM = "medium"
    HIGH   = "high"
    CRITICAL = "critical"


class ExtractionMethod(str, enum.Enum):
    RULE_BASED   = "rule_based"
    LAYOUTLMV3   = "layoutlmv3"
    DONUT        = "donut"
    HYBRID       = "hybrid"


class UserRole(str, enum.Enum):
    ADMIN    = "admin"
    ANALYST  = "analyst"
    REVIEWER = "reviewer"
    VIEWER   = "viewer"


# ── Models ─────────────────────────────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"

    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email         = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=True)  # null if Supabase Auth
    full_name     = Column(String(255))
    role          = Column(SAEnum(UserRole), default=UserRole.ANALYST)
    is_active     = Column(Boolean, default=True)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())
    updated_at    = Column(DateTime(timezone=True), onupdate=func.now())

    documents     = relationship("Document", back_populates="owner")
    corrections   = relationship("Correction", back_populates="user")
    qa_sessions   = relationship("QASession", back_populates="user")


class Document(Base):
    __tablename__ = "documents"

    id               = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id         = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    filename         = Column(String(500), nullable=False)
    original_filename = Column(String(500), nullable=False)
    file_path        = Column(String(1000), nullable=False)  # Supabase storage path
    file_size_bytes  = Column(Integer)
    mime_type        = Column(String(100))
    page_count       = Column(Integer, default=1)
    status           = Column(SAEnum(DocumentStatus), default=DocumentStatus.UPLOADED, index=True)
    document_class   = Column(SAEnum(DocumentClass), nullable=True, index=True)
    class_confidence = Column(Float, nullable=True)
    batch_id         = Column(UUID(as_uuid=True), nullable=True, index=True)
    processing_error = Column(Text, nullable=True)
    processing_started_at  = Column(DateTime(timezone=True), nullable=True)
    processing_completed_at = Column(DateTime(timezone=True), nullable=True)
    scan_quality_score = Column(Float, nullable=True)
    created_at       = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at       = Column(DateTime(timezone=True), onupdate=func.now())
    metadata_        = Column("metadata", JSONB, default=dict)

    owner            = relationship("User", back_populates="documents")
    pages            = relationship("DocumentPage", back_populates="document", cascade="all, delete-orphan")
    extractions      = relationship("Extraction", back_populates="document", cascade="all, delete-orphan")
    tables           = relationship("DetectedTable", back_populates="document", cascade="all, delete-orphan")
    anomalies        = relationship("Anomaly", back_populates="document", cascade="all, delete-orphan")
    corrections      = relationship("Correction", back_populates="document")
    source_links     = relationship("DocumentLink", foreign_keys="DocumentLink.source_doc_id", back_populates="source_doc")
    target_links     = relationship("DocumentLink", foreign_keys="DocumentLink.target_doc_id", back_populates="target_doc")

    __table_args__ = (
        Index("ix_documents_owner_status", "owner_id", "status"),
        Index("ix_documents_owner_class", "owner_id", "document_class"),
    )


class DocumentPage(Base):
    __tablename__ = "document_pages"

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id  = Column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    page_number  = Column(Integer, nullable=False)
    image_path   = Column(String(1000))       # Supabase storage path for page render
    width        = Column(Integer)
    height       = Column(Integer)
    ocr_tokens   = Column(JSONB, default=list)  # [{text, bbox:[x0,y0,x1,y1], conf}]
    ocr_text     = Column(Text)                 # Full page text for FTS
    ocr_confidence = Column(Float)
    layout_blocks = Column(JSONB, default=list) # [{type, bbox, text, tokens}]
    created_at   = Column(DateTime(timezone=True), server_default=func.now())

    document     = relationship("Document", back_populates="pages")

    __table_args__ = (
        UniqueConstraint("document_id", "page_number"),
        Index("ix_pages_document_id", "document_id"),
    )


class Extraction(Base):
    __tablename__ = "extractions"

    id               = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id      = Column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    field_name       = Column(String(200), nullable=False, index=True)
    raw_value        = Column(Text)
    normalized_value = Column(Text)
    confidence       = Column(Float)
    source_page      = Column(Integer)
    source_bbox      = Column(JSONB)  # [x0, y0, x1, y1]
    extraction_method = Column(SAEnum(ExtractionMethod), default=ExtractionMethod.LAYOUTLMV3)
    is_corrected     = Column(Boolean, default=False)
    corrected_value  = Column(Text, nullable=True)
    created_at       = Column(DateTime(timezone=True), server_default=func.now())

    document         = relationship("Document", back_populates="extractions")

    __table_args__ = (
        Index("ix_extractions_document_field", "document_id", "field_name"),
    )


class DetectedTable(Base):
    __tablename__ = "detected_tables"

    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id     = Column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    page_number     = Column(Integer, nullable=False)
    bbox            = Column(JSONB)           # [x0, y0, x1, y1]
    detection_conf  = Column(Float)
    row_count       = Column(Integer)
    col_count       = Column(Integer)
    headers         = Column(JSONB)           # list of header strings
    cells           = Column(JSONB)           # 2D array of {text, bbox, row, col, rowspan, colspan}
    normalized_data = Column(JSONB)           # list of dicts keyed by header
    is_corrected    = Column(Boolean, default=False)
    corrected_cells = Column(JSONB, nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())

    document        = relationship("Document", back_populates="tables")

    __table_args__ = (
        Index("ix_tables_document_id", "document_id"),
    )


class DocumentLink(Base):
    __tablename__ = "document_links"

    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_doc_id   = Column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    target_doc_id   = Column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    link_type       = Column(String(100))     # e.g. "invoice_to_po", "receipt_to_claim", "near_duplicate"
    similarity_score = Column(Float)
    matched_fields  = Column(JSONB)           # {field: {source_val, target_val, match: bool}}
    mismatches      = Column(JSONB)           # list of mismatch descriptions
    link_method     = Column(String(50))      # "field_match", "embedding", "siamese", "hybrid"
    created_at      = Column(DateTime(timezone=True), server_default=func.now())

    source_doc      = relationship("Document", foreign_keys=[source_doc_id], back_populates="source_links")
    target_doc      = relationship("Document", foreign_keys=[target_doc_id], back_populates="target_links")

    __table_args__ = (
        UniqueConstraint("source_doc_id", "target_doc_id", "link_type"),
    )


class Anomaly(Base):
    __tablename__ = "anomalies"

    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id     = Column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    anomaly_type    = Column(String(100), nullable=False, index=True)
    severity        = Column(SAEnum(AnomalySeverity), nullable=False, index=True)
    risk_score      = Column(Float)
    confidence      = Column(Float)
    explanation     = Column(Text)
    evidence        = Column(JSONB)           # supporting data/values
    detection_method = Column(String(50))    # "rule", "isolation_forest", "autoencoder"
    is_reviewed     = Column(Boolean, default=False)
    review_outcome  = Column(String(50), nullable=True)  # "confirmed", "dismissed"
    reviewed_by     = Column(UUID(as_uuid=True), nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())

    document        = relationship("Document", back_populates="anomalies")

    __table_args__ = (
        Index("ix_anomalies_document_severity", "document_id", "severity"),
        Index("ix_anomalies_type_severity", "anomaly_type", "severity"),
    )


class Correction(Base):
    __tablename__ = "corrections"

    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id     = Column(UUID(as_uuid=True), ForeignKey("documents.id"), nullable=False)
    user_id         = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    correction_type = Column(String(50))      # "classification", "extraction", "table", "anomaly"
    field_name      = Column(String(200), nullable=True)
    original_value  = Column(JSONB)
    corrected_value = Column(JSONB)
    model_confidence = Column(Float, nullable=True)
    is_accepted     = Column(Boolean, default=True)
    annotation_notes = Column(Text, nullable=True)
    exported_for_training = Column(Boolean, default=False)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())

    document        = relationship("Document", back_populates="corrections")
    user            = relationship("User", back_populates="corrections")

    __table_args__ = (
        Index("ix_corrections_document_type", "document_id", "correction_type"),
        Index("ix_corrections_exported", "exported_for_training"),
    )


class Embedding(Base):
    """Stores chunk embeddings for RAG. Can be synced to Qdrant."""
    __tablename__ = "embeddings"

    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id   = Column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    chunk_index   = Column(Integer)
    chunk_text    = Column(Text)
    chunk_type    = Column(String(50))  # "ocr_block", "extracted_field", "table_row"
    page_number   = Column(Integer, nullable=True)
    source_bbox   = Column(JSONB, nullable=True)
    vector_id     = Column(String(200), nullable=True)  # Qdrant point ID
    created_at    = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_embeddings_document_id", "document_id"),
    )


class QASession(Base):
    __tablename__ = "qa_sessions"

    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id       = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    scope         = Column(JSONB)          # list of document IDs in scope, or "all"
    created_at    = Column(DateTime(timezone=True), server_default=func.now())

    user          = relationship("User", back_populates="qa_sessions")
    messages      = relationship("QAMessage", back_populates="session", cascade="all, delete-orphan")


class QAMessage(Base):
    __tablename__ = "qa_messages"

    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    session_id      = Column(UUID(as_uuid=True), ForeignKey("qa_sessions.id", ondelete="CASCADE"), nullable=False)
    role            = Column(String(20))   # "user" | "assistant"
    content         = Column(Text)
    evidence_chunks = Column(JSONB)        # [{chunk_text, doc_id, page, bbox, score}]
    latency_ms      = Column(Integer, nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())

    session         = relationship("QASession", back_populates="messages")


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"

    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name          = Column(String(200))
    task          = Column(String(100))    # "classification", "extraction", "table", "qa", "anomaly"
    model_name    = Column(String(200))
    dataset       = Column(String(100))
    metrics       = Column(JSONB)
    confusion_matrix = Column(JSONB, nullable=True)
    latency_ms_avg = Column(Float, nullable=True)
    sample_count  = Column(Integer)
    config        = Column(JSONB)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        Index("ix_eval_task_model", "task", "model_name"),
    )
