"""
Retrieval + Embedding Service.
Chunks document content (text, fields, tables), creates embeddings
via Sentence Transformers, and indexes in Qdrant Cloud (or FAISS fallback).
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.document import Document, DocumentChunk
from app.schemas.document import OCRResult

settings = get_settings()
log = structlog.get_logger()

_sentence_model = None
_qdrant_client = None
_faiss_index = None
_faiss_chunks: list[dict] = []  # fallback in-memory


def _get_sentence_model():
    global _sentence_model
    if _sentence_model is None:
        try:
            from sentence_transformers import SentenceTransformer
            _sentence_model = SentenceTransformer(settings.SENTENCE_TRANSFORMER_MODEL)
            log.info("Sentence Transformer loaded")
        except ImportError:
            log.warning("sentence-transformers not installed")
    return _sentence_model


def _get_qdrant():
    global _qdrant_client
    if _qdrant_client is None and settings.QDRANT_URL:
        try:
            from qdrant_client import QdrantClient
            from qdrant_client.models import Distance, VectorParams
            _qdrant_client = QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY)
            # Ensure collection exists
            for col in [settings.QDRANT_COLLECTION_DOCUMENTS, settings.QDRANT_COLLECTION_TABLES]:
                try:
                    _qdrant_client.get_collection(col)
                except Exception:
                    _qdrant_client.create_collection(
                        collection_name=col,
                        vectors_config=VectorParams(size=768, distance=Distance.COSINE),
                    )
            log.info("Qdrant client connected")
        except ImportError:
            log.warning("qdrant-client not installed; using FAISS fallback")
        except Exception as e:
            log.warning("qdrant_connect_failed", error=str(e))
    return _qdrant_client


def _get_faiss():
    global _faiss_index
    if _faiss_index is None:
        try:
            import faiss
            _faiss_index = faiss.IndexFlatIP(768)
        except ImportError:
            log.warning("faiss not installed; retrieval disabled")
    return _faiss_index


CHUNK_SIZE = 300  # tokens approx
CHUNK_OVERLAP = 50


def _chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    words = text.split()
    chunks = []
    i = 0
    while i < len(words):
        chunk = " ".join(words[i : i + chunk_size])
        chunks.append(chunk)
        i += chunk_size - overlap
    return [c for c in chunks if c.strip()]


class RetrievalService:

    async def embed_and_index(
        self,
        doc_id: uuid.UUID,
        ocr_result: OCRResult,
        fields: list[dict],
        tables: list[dict],
        db: AsyncSession,
    ) -> None:
        model = _get_sentence_model()
        if model is None:
            log.warning("No embedding model; skipping indexing")
            return

        chunks: list[tuple[str, dict]] = []

        # OCR text chunks
        for page in ocr_result.pages:
            if not page.full_text.strip():
                continue
            for i, chunk_text in enumerate(_chunk_text(page.full_text)):
                meta = {
                    "doc_id": str(doc_id),
                    "chunk_type": "text",
                    "page_number": page.page_number,
                    "chunk_index": i,
                }
                chunks.append((chunk_text, meta))

        # Field chunks
        for field in fields:
            if field.get("raw_value"):
                text = f"{field['field_name']}: {field['raw_value']}"
                meta = {
                    "doc_id": str(doc_id),
                    "chunk_type": "field",
                    "field_name": field["field_name"],
                    "page_number": field.get("source_page", 1),
                    "chunk_index": 0,
                }
                chunks.append((text, meta))

        # Table chunks — serialize rows as text
        for table in tables:
            headers = table.get("headers", [])
            for row_idx, row in enumerate(table.get("rows", [])):
                row_text = " | ".join(f"{h}: {v}" for h, v in zip(headers, row) if v)
                if row_text.strip():
                    meta = {
                        "doc_id": str(doc_id),
                        "chunk_type": "table",
                        "table_index": table.get("table_index", 0),
                        "row_index": row_idx,
                        "page_number": table.get("page_number", 1),
                        "chunk_index": row_idx,
                    }
                    chunks.append((row_text, meta))

        if not chunks:
            return

        texts = [c[0] for c in chunks]
        embeddings = model.encode(texts, batch_size=32, show_progress_bar=False, normalize_embeddings=True)

        # Index in Qdrant
        qdrant = _get_qdrant()
        if qdrant:
            await self._index_qdrant(doc_id, chunks, embeddings, qdrant, db)
        else:
            await self._index_faiss(doc_id, chunks, embeddings, db)

    async def _index_qdrant(self, doc_id, chunks, embeddings, qdrant, db):
        from qdrant_client.models import PointStruct
        points = []
        db_chunks = []
        for i, ((text, meta), vec) in enumerate(zip(chunks, embeddings)):
            point_id = str(uuid.uuid4())
            points.append(PointStruct(
                id=point_id,
                vector=vec.tolist(),
                payload={**meta, "text": text},
            ))
            db_chunk = DocumentChunk(
                document_id=doc_id,
                chunk_index=i,
                chunk_type=meta["chunk_type"],
                content=text,
                page_number=meta.get("page_number"),
                qdrant_id=point_id,
                metadata=meta,
            )
            db_chunks.append(db_chunk)

        # Batch upsert to Qdrant
        batch_size = 100
        for start in range(0, len(points), batch_size):
            qdrant.upsert(
                collection_name=settings.QDRANT_COLLECTION_DOCUMENTS,
                points=points[start : start + batch_size],
            )
        for ch in db_chunks:
            db.add(ch)
        log.info("chunks_indexed_qdrant", doc_id=str(doc_id), count=len(points))

    async def _index_faiss(self, doc_id, chunks, embeddings, db):
        import numpy as np
        faiss_idx = _get_faiss()
        if faiss_idx is None:
            return
        vecs = np.array(embeddings, dtype="float32")
        faiss_idx.add(vecs)
        _faiss_chunks.extend([{"text": c[0], "meta": c[1]} for c in chunks])
        log.info("chunks_indexed_faiss", doc_id=str(doc_id), count=len(chunks))

    async def retrieve(
        self,
        query: str,
        top_k: int = 5,
        doc_ids: list[str] | None = None,
    ) -> list[dict]:
        model = _get_sentence_model()
        if model is None:
            return []
        query_vec = model.encode([query], normalize_embeddings=True)[0]

        qdrant = _get_qdrant()
        if qdrant:
            return self._retrieve_qdrant(query_vec, top_k, doc_ids, qdrant)
        return self._retrieve_faiss(query_vec, top_k, doc_ids)

    def _retrieve_qdrant(self, query_vec, top_k, doc_ids, qdrant) -> list[dict]:
        from qdrant_client.models import Filter, FieldCondition, MatchAny
        search_filter = None
        if doc_ids:
            search_filter = Filter(
                must=[FieldCondition(key="doc_id", match=MatchAny(any=doc_ids))]
            )
        hits = qdrant.search(
            collection_name=settings.QDRANT_COLLECTION_DOCUMENTS,
            query_vector=query_vec.tolist(),
            limit=top_k,
            query_filter=search_filter,
        )
        return [{"score": h.score, **h.payload} for h in hits]

    def _retrieve_faiss(self, query_vec, top_k, doc_ids) -> list[dict]:
        import numpy as np
        faiss_idx = _get_faiss()
        if faiss_idx is None or faiss_idx.ntotal == 0:
            return []
        vec = np.array([query_vec], dtype="float32")
        scores, indices = faiss_idx.search(vec, min(top_k, faiss_idx.ntotal))
        results = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0:
                continue
            chunk = _faiss_chunks[idx]
            if doc_ids and chunk["meta"].get("doc_id") not in doc_ids:
                continue
            results.append({"score": float(score), "text": chunk["text"], **chunk["meta"]})
        return results


retrieval_service = RetrievalService()
