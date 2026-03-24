# DocMind-X
## Advanced Multimodal Document Intelligence and Reasoning Platform

DocMind-X is a production-grade, research-level document AI platform.

---

## What it does

- **Multimodal OCR** — PaddleOCR or docTR, deskew/denoise preprocessing
- **Layout-Aware Classification** — TF-IDF baseline → DistilBERT → LayoutLMv3
- **Key-Value Extraction** — Rule-based NER → LayoutLMv3 token classification → optional Donut
- **Table Detection** — Table Transformer (TATR) with structure recognition + cell mapping
- **Evidence-Grounded QA** — Sentence Transformers + Qdrant + GPT-4o/Claude
- **Cross-Document Linking** — Semantic + field-based matching; mismatch detection
- **Anomaly Detection** — Rule checks + Isolation Forest + statistical outliers
- **Active Learning Loop** — Low-confidence queue → human corrections → retraining export
- **Prompt-Based Reports** — JSON / CSV / XLSX export via LLM

---

## Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 14, TypeScript, Tailwind CSS, Recharts, Zustand |
| Backend | FastAPI, Python 3.11, SQLAlchemy async |
| Database | Supabase (Postgres + Auth + Storage) |
| Cache | Upstash Redis |
| Vector DB | Qdrant Cloud |
| OCR | PaddleOCR / docTR |
| Doc AI | LayoutLMv3, Donut, Table Transformer |
| Embeddings | Sentence Transformers all-mpnet-base-v2 |
| Anomaly | Isolation Forest, rule-based |
| LLM | OpenAI GPT-4o or Anthropic Claude |

---

## Quick Start

### 1. Configure environment

```bash
cp .env.example .env
# Fill in Supabase, Upstash Redis, Qdrant, and LLM credentials
```

### 2. Run Supabase migration

```bash
# Option A: Supabase Dashboard → SQL Editor → paste supabase/migrations/001_initial.sql
# Option B:
psql $DATABASE_URL < supabase/migrations/001_initial.sql
```

### 3. Backend

```bash
cd backend
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
# API docs: http://localhost:8000/docs
```

### 4. Download ML models

```bash
cd ml
python training/train_classifier.py --model tfidf   # baseline (no GPU)
# For neural models — run after installing GPU deps:
# python training/train_classifier.py --model layoutlmv3
```

### 5. Frontend

```bash
cd frontend
npm install
npm run dev
# Open: http://localhost:3000
```

---

## Project Structure

```
docmind-x/
├── backend/
│   ├── app/
│   │   ├── api/routes/          # FastAPI routes (auth, documents, qa, anomalies, reports, evaluation)
│   │   ├── core/                # Config, database, cache, security
│   │   ├── ml/                  # ML service wrappers (OCR, classify, extract, tables, QA, anomaly)
│   │   ├── models/              # SQLAlchemy ORM models
│   │   ├── schemas/             # Pydantic request/response schemas
│   │   └── services/            # Business logic (document_service, pipeline, storage)
│   └── requirements.txt
├── frontend/
│   └── src/
│       ├── app/                 # Next.js 14 pages (dashboard, upload, documents, qa, anomaly, reports, evaluation)
│       ├── components/          # UI components (layout, upload, tables, QA, anomaly)
│       ├── lib/                 # API client, utilities
│       └── stores/              # Zustand state management
├── ml/
│   ├── training/train_classifier.py    # Train TF-IDF / DistilBERT / LayoutLMv3
│   └── evaluation/run_evaluation.py   # Evaluate models, generate reports
├── scripts/
│   └── data/download_datasets.py      # Download CORD, SROIE, FUNSD, RVL-CDIP
├── supabase/
│   └── migrations/001_initial.sql     # Database schema
├── tests/
│   └── backend/test_pipeline.py       # Unit tests
└── .env.example
```

---

## API Reference

Full Swagger docs at `http://localhost:8000/docs` after starting backend.

Key endpoints:

| Method | Path | Description |
|---|---|---|
| POST | /api/v1/auth/login | JWT login |
| POST | /api/v1/documents/upload | Upload + process document |
| POST | /api/v1/documents/upload/batch | Batch upload |
| GET | /api/v1/documents | List documents |
| GET | /api/v1/documents/{id} | Document detail + fields + tables + anomalies |
| POST | /api/v1/qa | Evidence-grounded QA |
| GET | /api/v1/anomalies | List anomalies with filters |
| POST | /api/v1/reports/generate | AI-generated report |
| GET | /api/v1/evaluation/metrics | Model performance metrics |
| GET | /api/v1/evaluation/active-learning-queue | Low-confidence review queue |

---

## Training Models

```bash
# Baseline (no GPU needed)
python ml/training/train_classifier.py --model tfidf

# Transformer (GPU recommended)
python ml/training/train_classifier.py --model distilbert

# Layout-aware (GPU required)
python ml/training/train_classifier.py --model layoutlmv3

# Evaluate
python ml/evaluation/run_evaluation.py --model all --output reports/
```

---

## Datasets

```bash
python scripts/data/download_datasets.py --dataset cord funsd
```

Supported: CORD (receipts), FUNSD (forms), RVL-CDIP (classification), SROIE (invoices), DocVQA

---

## Environment Variables

See `.env.example` for full configuration. Minimum required:

```
SUPABASE_URL=...
SUPABASE_ANON_KEY=...
SUPABASE_SERVICE_KEY=...
DATABASE_URL=postgresql+asyncpg://...
```

All other services (Redis, Qdrant, LLM) degrade gracefully with in-memory fallbacks for development.

---

## License

MIT License
