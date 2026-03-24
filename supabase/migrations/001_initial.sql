-- DocMind-X Supabase Schema Migration
-- Run: psql $DATABASE_URL < supabase/migrations/001_initial.sql
-- Or use Supabase Dashboard SQL editor

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    original_name TEXT NOT NULL,
    file_type TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    storage_path TEXT NOT NULL,
    storage_url TEXT,
    page_count INTEGER DEFAULT 1,
    doc_type TEXT,
    classification_confidence FLOAT,
    classification_model TEXT,
    classification_alternatives JSONB,
    status TEXT DEFAULT 'pending',
    error_message TEXT,
    processing_started_at TIMESTAMPTZ,
    processing_completed_at TIMESTAMPTZ,
    processing_duration_ms INTEGER,
    ocr_engine TEXT,
    ocr_text_preview TEXT,
    metadata JSONB DEFAULT '{}'::jsonb,
    is_archived BOOLEAN DEFAULT FALSE,
    batch_id TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX idx_documents_user_id ON documents(user_id);
CREATE INDEX idx_documents_status ON documents(status);
CREATE INDEX idx_documents_doc_type ON documents(doc_type);
CREATE INDEX idx_documents_batch_id ON documents(batch_id);

CREATE TABLE IF NOT EXISTS extracted_fields (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    field_name TEXT NOT NULL,
    raw_value TEXT,
    normalized_value TEXT,
    confidence FLOAT,
    source_page INTEGER,
    source_bbox JSONB,
    extraction_method TEXT,
    is_corrected BOOLEAN DEFAULT FALSE,
    corrected_value TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_fields_document_id ON extracted_fields(document_id);
CREATE INDEX idx_fields_field_name ON extracted_fields(field_name);

CREATE TABLE IF NOT EXISTS table_records (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    table_index INTEGER DEFAULT 0,
    page_number INTEGER NOT NULL,
    bbox JSONB,
    headers JSONB,
    rows JSONB,
    num_rows INTEGER DEFAULT 0,
    num_cols INTEGER DEFAULT 0,
    confidence FLOAT,
    is_corrected BOOLEAN DEFAULT FALSE,
    corrected_data JSONB,
    table_type TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_tables_document_id ON table_records(document_id);

CREATE TABLE IF NOT EXISTS anomaly_records (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    anomaly_type TEXT NOT NULL,
    severity TEXT DEFAULT 'medium',
    risk_score FLOAT,
    confidence FLOAT,
    description TEXT,
    evidence JSONB,
    detection_method TEXT,
    is_reviewed BOOLEAN DEFAULT FALSE,
    review_outcome TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_anomalies_document_id ON anomaly_records(document_id);
CREATE INDEX idx_anomalies_severity ON anomaly_records(severity);
CREATE INDEX idx_anomalies_type ON anomaly_records(anomaly_type);

CREATE TABLE IF NOT EXISTS cross_doc_links (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    source_doc_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    target_doc_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    link_type TEXT NOT NULL,
    similarity_score FLOAT,
    match_evidence JSONB,
    mismatch_details JSONB,
    is_confirmed BOOLEAN,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_links_source ON cross_doc_links(source_doc_id);
CREATE INDEX idx_links_target ON cross_doc_links(target_doc_id);

CREATE TABLE IF NOT EXISTS document_chunks (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    chunk_type TEXT DEFAULT 'text',
    content TEXT NOT NULL,
    page_number INTEGER,
    bbox JSONB,
    qdrant_id TEXT,
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_chunks_document_id ON document_chunks(document_id);

CREATE TABLE IF NOT EXISTS corrections (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    correction_type TEXT NOT NULL,
    target_id TEXT,
    original_value TEXT,
    corrected_value TEXT,
    notes TEXT,
    used_in_training BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX idx_corrections_document_id ON corrections(document_id);
CREATE INDEX idx_corrections_user_id ON corrections(user_id);

-- Auto-update updated_at
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$ BEGIN NEW.updated_at = NOW(); RETURN NEW; END; $$ LANGUAGE plpgsql;
CREATE TRIGGER update_documents_updated_at BEFORE UPDATE ON documents FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- Row Level Security (enable per-user data isolation)
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE extracted_fields ENABLE ROW LEVEL SECURITY;
ALTER TABLE table_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE anomaly_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE corrections ENABLE ROW LEVEL SECURITY;

-- RLS policies (adjust to match your auth setup)
CREATE POLICY "Users see own documents" ON documents FOR ALL USING (user_id = auth.uid()::text);
