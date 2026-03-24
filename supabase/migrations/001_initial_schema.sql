-- ============================================================
-- DocMind-X Supabase Schema Migration
-- Run in Supabase SQL Editor or via migration tool
-- ============================================================

-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_trgm"; -- for text similarity search

-- ── Enums ─────────────────────────────────────────────────────────────────────

CREATE TYPE document_status AS ENUM (
    'uploaded', 'queued', 'processing', 'processed', 'failed', 'archived'
);

CREATE TYPE document_class AS ENUM (
    'invoice', 'receipt', 'purchase_order', 'bank_statement',
    'reimbursement_form', 'official_letter', 'report', 'ledger',
    'salary_slip', 'unknown'
);

CREATE TYPE anomaly_severity AS ENUM ('low', 'medium', 'high', 'critical');

CREATE TYPE extraction_method AS ENUM ('rule_based', 'layoutlmv3', 'donut', 'hybrid');

CREATE TYPE user_role AS ENUM ('admin', 'analyst', 'reviewer', 'viewer');

-- ── Users ─────────────────────────────────────────────────────────────────────

CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    email           VARCHAR(255) UNIQUE NOT NULL,
    hashed_password VARCHAR(255),
    full_name       VARCHAR(255),
    role            user_role DEFAULT 'analyst',
    is_active       BOOLEAN DEFAULT TRUE,
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ
);

CREATE INDEX ix_users_email ON users(email);

-- Row Level Security
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Users can read own profile" ON users FOR SELECT USING (auth.uid() = id);
CREATE POLICY "Admins can read all users" ON users FOR SELECT USING (
    EXISTS (SELECT 1 FROM users WHERE id = auth.uid() AND role = 'admin')
);

-- ── Documents ─────────────────────────────────────────────────────────────────

CREATE TABLE documents (
    id                      UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    owner_id                UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename                VARCHAR(500) NOT NULL,
    original_filename       VARCHAR(500) NOT NULL,
    file_path               VARCHAR(1000) NOT NULL,
    file_size_bytes         INTEGER,
    mime_type               VARCHAR(100),
    page_count              INTEGER DEFAULT 1,
    status                  document_status DEFAULT 'uploaded',
    document_class          document_class,
    class_confidence        FLOAT,
    batch_id                UUID,
    processing_error        TEXT,
    processing_started_at   TIMESTAMPTZ,
    processing_completed_at TIMESTAMPTZ,
    scan_quality_score      FLOAT,
    metadata                JSONB DEFAULT '{}',
    created_at              TIMESTAMPTZ DEFAULT NOW(),
    updated_at              TIMESTAMPTZ
);

CREATE INDEX ix_documents_owner_status ON documents(owner_id, status);
CREATE INDEX ix_documents_owner_class ON documents(owner_id, document_class);
CREATE INDEX ix_documents_batch_id ON documents(batch_id);
CREATE INDEX ix_documents_created_at ON documents(created_at DESC);

ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Users can access own documents" ON documents
    FOR ALL USING (owner_id = auth.uid());
CREATE POLICY "Admins can access all documents" ON documents
    FOR ALL USING (EXISTS (SELECT 1 FROM users WHERE id = auth.uid() AND role = 'admin'));

-- ── Document Pages ────────────────────────────────────────────────────────────

CREATE TABLE document_pages (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id     UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page_number     INTEGER NOT NULL,
    image_path      VARCHAR(1000),
    width           INTEGER,
    height          INTEGER,
    ocr_tokens      JSONB DEFAULT '[]',
    ocr_text        TEXT,
    ocr_confidence  FLOAT,
    layout_blocks   JSONB DEFAULT '[]',
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(document_id, page_number)
);

CREATE INDEX ix_pages_document_id ON document_pages(document_id);
-- Full-text search index
CREATE INDEX ix_pages_ocr_text_fts ON document_pages USING GIN (to_tsvector('english', COALESCE(ocr_text, '')));

-- ── Extractions ───────────────────────────────────────────────────────────────

CREATE TABLE extractions (
    id                  UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id         UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    field_name          VARCHAR(200) NOT NULL,
    raw_value           TEXT,
    normalized_value    TEXT,
    confidence          FLOAT,
    source_page         INTEGER,
    source_bbox         JSONB,
    extraction_method   extraction_method DEFAULT 'layoutlmv3',
    is_corrected        BOOLEAN DEFAULT FALSE,
    corrected_value     TEXT,
    created_at          TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX ix_extractions_document_field ON extractions(document_id, field_name);
CREATE INDEX ix_extractions_field_name ON extractions(field_name);

-- ── Detected Tables ───────────────────────────────────────────────────────────

CREATE TABLE detected_tables (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id     UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page_number     INTEGER NOT NULL,
    bbox            JSONB,
    detection_conf  FLOAT,
    row_count       INTEGER,
    col_count       INTEGER,
    headers         JSONB DEFAULT '[]',
    cells           JSONB DEFAULT '[]',
    normalized_data JSONB DEFAULT '[]',
    is_corrected    BOOLEAN DEFAULT FALSE,
    corrected_cells JSONB,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX ix_tables_document_id ON detected_tables(document_id);

-- ── Document Links ────────────────────────────────────────────────────────────

CREATE TABLE document_links (
    id               UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_doc_id    UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    target_doc_id    UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    link_type        VARCHAR(100),
    similarity_score FLOAT,
    matched_fields   JSONB DEFAULT '{}',
    mismatches       JSONB DEFAULT '[]',
    link_method      VARCHAR(50),
    created_at       TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(source_doc_id, target_doc_id, link_type)
);

CREATE INDEX ix_links_source ON document_links(source_doc_id);
CREATE INDEX ix_links_target ON document_links(target_doc_id);

-- ── Anomalies ─────────────────────────────────────────────────────────────────

CREATE TABLE anomalies (
    id               UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id      UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    anomaly_type     VARCHAR(100) NOT NULL,
    severity         anomaly_severity NOT NULL,
    risk_score       FLOAT,
    confidence       FLOAT,
    explanation      TEXT,
    evidence         JSONB DEFAULT '{}',
    detection_method VARCHAR(50),
    is_reviewed      BOOLEAN DEFAULT FALSE,
    review_outcome   VARCHAR(50),
    reviewed_by      UUID,
    created_at       TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX ix_anomalies_document_severity ON anomalies(document_id, severity);
CREATE INDEX ix_anomalies_type_severity ON anomalies(anomaly_type, severity);
CREATE INDEX ix_anomalies_is_reviewed ON anomalies(is_reviewed);

-- ── Corrections ───────────────────────────────────────────────────────────────

CREATE TABLE corrections (
    id                      UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id             UUID NOT NULL REFERENCES documents(id),
    user_id                 UUID NOT NULL REFERENCES users(id),
    correction_type         VARCHAR(50),
    field_name              VARCHAR(200),
    original_value          JSONB,
    corrected_value         JSONB,
    model_confidence        FLOAT,
    is_accepted             BOOLEAN DEFAULT TRUE,
    annotation_notes        TEXT,
    exported_for_training   BOOLEAN DEFAULT FALSE,
    created_at              TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX ix_corrections_document_type ON corrections(document_id, correction_type);
CREATE INDEX ix_corrections_exported ON corrections(exported_for_training);
CREATE INDEX ix_corrections_user ON corrections(user_id);

-- ── Embeddings ────────────────────────────────────────────────────────────────

CREATE TABLE embeddings (
    id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id   UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index   INTEGER,
    chunk_text    TEXT,
    chunk_type    VARCHAR(50),
    page_number   INTEGER,
    source_bbox   JSONB,
    vector_id     VARCHAR(200),
    created_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX ix_embeddings_document_id ON embeddings(document_id);

-- ── QA Sessions ───────────────────────────────────────────────────────────────

CREATE TABLE qa_sessions (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id     UUID NOT NULL REFERENCES users(id),
    scope       JSONB DEFAULT '[]',
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE qa_messages (
    id              UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    session_id      UUID NOT NULL REFERENCES qa_sessions(id) ON DELETE CASCADE,
    role            VARCHAR(20),
    content         TEXT,
    evidence_chunks JSONB DEFAULT '[]',
    latency_ms      INTEGER,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX ix_qa_messages_session ON qa_messages(session_id);

-- ── Evaluation Runs ───────────────────────────────────────────────────────────

CREATE TABLE evaluation_runs (
    id               UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name             VARCHAR(200),
    task             VARCHAR(100),
    model_name       VARCHAR(200),
    dataset          VARCHAR(100),
    metrics          JSONB DEFAULT '{}',
    confusion_matrix JSONB,
    latency_ms_avg   FLOAT,
    sample_count     INTEGER,
    config           JSONB DEFAULT '{}',
    created_at       TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX ix_eval_task_model ON evaluation_runs(task, model_name);

-- ── Analytics View ────────────────────────────────────────────────────────────

CREATE OR REPLACE VIEW document_analytics AS
SELECT
    d.owner_id,
    COUNT(*) AS total_documents,
    COUNT(*) FILTER (WHERE d.status = 'processed') AS processed_count,
    COUNT(*) FILTER (WHERE d.status = 'failed') AS failed_count,
    COUNT(*) FILTER (WHERE d.status IN ('queued', 'processing')) AS pending_count,
    AVG(EXTRACT(EPOCH FROM (d.processing_completed_at - d.processing_started_at)) * 1000)
        FILTER (WHERE d.processing_completed_at IS NOT NULL) AS avg_processing_ms,
    COUNT(DISTINCT d.document_class) AS distinct_classes,
    SUM(d.file_size_bytes) AS total_storage_bytes
FROM documents d
GROUP BY d.owner_id;

-- ── Supabase Storage Buckets (run separately if needed) ──────────────────────
-- INSERT INTO storage.buckets (id, name, public) VALUES ('documents', 'documents', false);
-- INSERT INTO storage.buckets (id, name, public) VALUES ('processed', 'processed', false);
-- INSERT INTO storage.buckets (id, name, public) VALUES ('exports', 'exports', false);
