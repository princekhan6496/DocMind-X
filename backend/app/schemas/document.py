from __future__ import annotations
import uuid
from datetime import datetime
from typing import Any
from pydantic import BaseModel, Field


class DocumentUploadResponse(BaseModel):
    document_id: uuid.UUID
    filename: str
    file_type: str
    file_size_bytes: int
    status: str
    message: str

class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float
    page: int = 0

class OCRToken(BaseModel):
    text: str
    bbox: BoundingBox
    confidence: float
    line_id: int | None = None

class OCRPageResult(BaseModel):
    page_number: int
    width: int
    height: int
    tokens: list[OCRToken]
    full_text: str
    ocr_confidence: float

class OCRResult(BaseModel):
    document_id: uuid.UUID
    engine: str
    pages: list[OCRPageResult]
    total_tokens: int
    avg_confidence: float

class ExtractedFieldSchema(BaseModel):
    id: uuid.UUID
    field_name: str
    raw_value: str | None
    normalized_value: str | None
    confidence: float | None
    source_page: int | None
    source_bbox: BoundingBox | None
    extraction_method: str | None
    is_corrected: bool
    corrected_value: str | None

class TableSchema(BaseModel):
    id: uuid.UUID
    table_index: int
    page_number: int
    bbox: BoundingBox | None
    headers: list[str]
    rows: list[list[str | None]]
    num_rows: int
    num_cols: int
    confidence: float | None
    table_type: str | None

class AnomalySchema(BaseModel):
    id: uuid.UUID
    anomaly_type: str
    severity: str
    risk_score: float | None
    confidence: float | None
    description: str | None
    evidence: dict[str, Any] | None
    detection_method: str | None
    is_reviewed: bool

class CrossDocLinkSchema(BaseModel):
    id: uuid.UUID
    source_doc_id: uuid.UUID
    target_doc_id: uuid.UUID
    link_type: str
    similarity_score: float | None
    match_evidence: dict[str, Any] | None
    mismatch_details: dict[str, Any] | None

class ClassificationResult(BaseModel):
    doc_type: str
    confidence: float
    model: str
    alternatives: list[dict[str, Any]] = Field(default_factory=list)

class DocumentDetail(BaseModel):
    id: uuid.UUID
    filename: str
    original_name: str
    file_type: str
    file_size_bytes: int
    storage_url: str | None
    page_count: int
    doc_type: str | None
    classification_confidence: float | None
    classification_model: str | None
    classification_alternatives: list[dict] | None
    status: str
    error_message: str | None
    ocr_engine: str | None
    batch_id: str | None
    created_at: datetime
    updated_at: datetime
    fields: list[ExtractedFieldSchema] = []
    tables: list[TableSchema] = []
    anomalies: list[AnomalySchema] = []

class DocumentListItem(BaseModel):
    id: uuid.UUID
    filename: str
    original_name: str
    file_type: str
    file_size_bytes: int
    doc_type: str | None
    status: str
    created_at: datetime
    anomaly_count: int = 0
    field_count: int = 0

class QARequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000)
    document_ids: list[uuid.UUID] | None = None
    top_k: int = Field(default=5, ge=1, le=20)

class EvidenceCard(BaseModel):
    document_id: uuid.UUID
    document_name: str
    page_number: int | None
    chunk_type: str
    content: str
    bbox: BoundingBox | None
    relevance_score: float

class QAResponse(BaseModel):
    question: str
    answer: str
    evidence: list[EvidenceCard]
    confidence: float
    no_answer_reason: str | None = None

class ReportRequest(BaseModel):
    prompt: str = Field(..., min_length=5, max_length=2000)
    document_ids: list[uuid.UUID] | None = None
    output_format: str = Field(default="pdf", pattern="^(pdf|csv|xlsx|json)$")
    include_anomalies: bool = True
    include_tables: bool = True

class CorrectionRequest(BaseModel):
    correction_type: str
    target_id: str | None = None
    original_value: str | None = None
    corrected_value: str
    notes: str | None = None

class ModelMetrics(BaseModel):
    model_name: str
    task: str
    accuracy: float | None = None
    precision: float | None = None
    recall: float | None = None
    f1: float | None = None
    latency_ms: float | None = None
    confusion_matrix: list[list[int]] | None = None
    class_labels: list[str] | None = None
    additional_metrics: dict[str, Any] = {}
