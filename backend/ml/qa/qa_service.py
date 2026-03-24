"""
DocMind-X Evidence-Grounded QA Service
RAG pipeline:
  1. Chunk OCR text / extracted fields / table segments
  2. Embed with Sentence Transformers
  3. Index in FAISS (local) or Qdrant (cloud)
  4. Retrieve top-k evidence chunks
  5. Generate answer via LLM grounded strictly in retrieved evidence
  6. Return answer + cited sources (doc ID, page, bbox)

Anti-hallucination: LLM is instructed to say "not found" if evidence is weak.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from loguru import logger

from app.core.config import settings


# ── Data structures ───────────────────────────────────────────────────────────

@dataclass
class DocumentChunk:
    chunk_id: str
    document_id: str
    text: str
    chunk_type: str     # "ocr_block" | "extracted_field" | "table_row" | "table_header"
    page_number: Optional[int] = None
    source_bbox: Optional[List[float]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class EvidenceCard:
    chunk_id: str
    document_id: str
    text: str
    chunk_type: str
    page_number: Optional[int]
    source_bbox: Optional[List[float]]
    relevance_score: float

    def to_dict(self) -> dict:
        return {
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "text": self.text,
            "chunk_type": self.chunk_type,
            "page_number": self.page_number,
            "source_bbox": self.source_bbox,
            "relevance_score": round(self.relevance_score, 4),
        }


@dataclass
class QAAnswer:
    question: str
    answer: str
    evidence: List[EvidenceCard]
    confidence: float
    latency_ms: int
    grounded: bool  # False if evidence was insufficient


# ── Embedding model ───────────────────────────────────────────────────────────

class EmbeddingModel:
    _instance = None

    @classmethod
    def get(cls):
        if cls._instance is None:
            from sentence_transformers import SentenceTransformer
            logger.info(f"Loading sentence transformer: {settings.SENTENCE_TRANSFORMER_MODEL}")
            cls._instance = SentenceTransformer(settings.SENTENCE_TRANSFORMER_MODEL)
        return cls._instance

    @classmethod
    def encode(cls, texts: List[str], batch_size: int = 64) -> np.ndarray:
        model = cls.get()
        return model.encode(texts, batch_size=batch_size, show_progress_bar=False, normalize_embeddings=True)


# ── Vector Store (FAISS or Qdrant) ────────────────────────────────────────────

class FAISSVectorStore:
    """Local FAISS vector store for development / FAISS fallback."""

    def __init__(self, dim: int = 384):
        import faiss
        self._dim = dim
        self._index = faiss.IndexFlatIP(dim)  # Inner product (cosine with normalized vectors)
        self._chunks: List[DocumentChunk] = []
        self._faiss = faiss

    def add(self, chunks: List[DocumentChunk], embeddings: np.ndarray):
        assert embeddings.shape[1] == self._dim
        self._index.add(embeddings.astype("float32"))
        self._chunks.extend(chunks)
        logger.debug(f"FAISS index size: {self._index.ntotal}")

    def search(self, query_vec: np.ndarray, k: int = 10) -> List[Tuple[DocumentChunk, float]]:
        if self._index.ntotal == 0:
            return []
        k = min(k, self._index.ntotal)
        D, I = self._index.search(query_vec.reshape(1, -1).astype("float32"), k)
        results = []
        for score, idx in zip(D[0], I[0]):
            if idx >= 0 and idx < len(self._chunks):
                results.append((self._chunks[idx], float(score)))
        return results

    def remove_by_document(self, document_id: str):
        """Remove all chunks for a document. Rebuilds index."""
        surviving = [(c, i) for i, c in enumerate(self._chunks) if c.document_id != document_id]
        if len(surviving) == len(self._chunks):
            return
        import faiss
        old_chunks = [c for c, _ in surviving]
        old_idxs = [i for _, i in surviving]
        if old_idxs:
            # Rebuild
            all_vecs = self._index.reconstruct_n(0, self._index.ntotal)
            new_vecs = all_vecs[old_idxs]
            self._index = faiss.IndexFlatIP(self._dim)
            self._index.add(new_vecs)
        else:
            self._index = faiss.IndexFlatIP(self._dim)
        self._chunks = old_chunks


class QdrantVectorStore:
    """Qdrant Cloud vector store."""

    def __init__(self):
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, VectorParams, PointStruct
        self._client = QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY)
        self._collection = settings.QDRANT_COLLECTION_NAME
        self._PointStruct = PointStruct
        self._ensure_collection()

    def _ensure_collection(self):
        from qdrant_client.models import Distance, VectorParams
        existing = [c.name for c in self._client.get_collections().collections]
        if self._collection not in existing:
            self._client.create_collection(
                collection_name=self._collection,
                vectors_config=VectorParams(size=settings.EMBEDDING_DIM, distance=Distance.COSINE),
            )
            logger.info(f"Created Qdrant collection: {self._collection}")

    def add(self, chunks: List[DocumentChunk], embeddings: np.ndarray):
        points = [
            self._PointStruct(
                id=str(uuid.uuid4()),
                vector=emb.tolist(),
                payload={
                    "chunk_id": c.chunk_id,
                    "document_id": c.document_id,
                    "text": c.text,
                    "chunk_type": c.chunk_type,
                    "page_number": c.page_number,
                    "source_bbox": c.source_bbox,
                    "metadata": c.metadata,
                },
            )
            for c, emb in zip(chunks, embeddings)
        ]
        self._client.upsert(collection_name=self._collection, points=points)

    def search(self, query_vec: np.ndarray, k: int = 10, document_ids: Optional[List[str]] = None):
        from qdrant_client.models import Filter, FieldCondition, MatchAny
        query_filter = None
        if document_ids:
            query_filter = Filter(must=[FieldCondition(key="document_id", match=MatchAny(any=document_ids))])
        results = self._client.search(
            collection_name=self._collection,
            query_vector=query_vec.tolist(),
            limit=k,
            query_filter=query_filter,
        )
        output = []
        for r in results:
            chunk = DocumentChunk(
                chunk_id=r.payload["chunk_id"],
                document_id=r.payload["document_id"],
                text=r.payload["text"],
                chunk_type=r.payload["chunk_type"],
                page_number=r.payload.get("page_number"),
                source_bbox=r.payload.get("source_bbox"),
                metadata=r.payload.get("metadata", {}),
            )
            output.append((chunk, r.score))
        return output


# ── Chunking ──────────────────────────────────────────────────────────────────

class DocumentChunker:
    def __init__(self, chunk_size: int = 512, overlap: int = 64):
        self.chunk_size = chunk_size
        self.overlap = overlap

    def chunk_ocr_pages(self, document_id: str, pages: List[Dict]) -> List[DocumentChunk]:
        chunks = []
        for page in pages:
            text = page.get("full_text", "")
            page_num = page.get("page_number", 1)
            # Sliding window chunking
            words = text.split()
            for i in range(0, max(1, len(words)), self.chunk_size - self.overlap):
                window = words[i : i + self.chunk_size]
                if not window:
                    break
                chunk_text = " ".join(window)
                chunks.append(DocumentChunk(
                    chunk_id=f"{document_id}_p{page_num}_c{i}",
                    document_id=document_id,
                    text=chunk_text,
                    chunk_type="ocr_block",
                    page_number=page_num,
                ))
        return chunks

    def chunk_extractions(self, document_id: str, extractions: List[Dict]) -> List[DocumentChunk]:
        chunks = []
        for ext in extractions:
            field = ext.get("field_name", "")
            val = ext.get("normalized_value") or ext.get("raw_value", "")
            if field and val:
                chunks.append(DocumentChunk(
                    chunk_id=f"{document_id}_field_{field}",
                    document_id=document_id,
                    text=f"{field}: {val}",
                    chunk_type="extracted_field",
                    page_number=ext.get("source_page"),
                    source_bbox=ext.get("source_bbox"),
                    metadata={"field_name": field, "confidence": ext.get("confidence")},
                ))
        return chunks

    def chunk_tables(self, document_id: str, tables: List[Dict]) -> List[DocumentChunk]:
        chunks = []
        for tbl_idx, tbl in enumerate(tables):
            headers = tbl.get("headers", [])
            rows = tbl.get("normalized_data", [])
            for row_idx, row in enumerate(rows):
                row_text = " | ".join(f"{k}: {v}" for k, v in row.items() if v)
                chunks.append(DocumentChunk(
                    chunk_id=f"{document_id}_tbl{tbl_idx}_row{row_idx}",
                    document_id=document_id,
                    text=row_text,
                    chunk_type="table_row",
                    page_number=tbl.get("page_number"),
                    source_bbox=tbl.get("bbox"),
                    metadata={"table_index": tbl_idx, "row_index": row_idx, "headers": headers},
                ))
        return chunks


# ── LLM Grounding ─────────────────────────────────────────────────────────────

class LLMGrounder:
    """
    Uses OpenAI GPT or local Ollama to generate a grounded answer.
    Strictly instructed to only use provided evidence — no hallucination.
    """

    SYSTEM_PROMPT = """You are DocMind-X, an expert document analysis assistant.
You answer questions ONLY based on the provided document evidence.
If the evidence does not contain the answer, say exactly: "I could not find sufficient evidence to answer this question."
Never invent, guess, or extrapolate information not present in the evidence.
Cite the source of each fact using [DocID:page_number] format."""

    def generate(self, question: str, evidence_texts: List[str], evidence_sources: List[str]) -> Tuple[str, float]:
        """Returns (answer_text, confidence_estimate)."""
        evidence_block = "\n\n".join(
            f"[{src}]: {text}" for src, text in zip(evidence_sources, evidence_texts)
        )
        user_prompt = f"Evidence:\n{evidence_block}\n\nQuestion: {question}\n\nAnswer:"

        if settings.use_openai:
            return self._openai(user_prompt)
        elif settings.OLLAMA_BASE_URL:
            return self._ollama(user_prompt)
        else:
            return self._fallback_extractive(question, evidence_texts, evidence_sources)

    def _openai(self, prompt: str) -> Tuple[str, float]:
        import openai
        client = openai.OpenAI(api_key=settings.OPENAI_API_KEY)
        response = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": self.SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            max_tokens=512,
            temperature=0.0,
        )
        answer = response.choices[0].message.content.strip()
        confidence = 0.85 if "could not find" not in answer.lower() else 0.1
        return answer, confidence

    def _ollama(self, prompt: str) -> Tuple[str, float]:
        import httpx
        resp = httpx.post(
            f"{settings.OLLAMA_BASE_URL}/api/generate",
            json={
                "model": settings.OLLAMA_MODEL,
                "prompt": f"<|system|>{self.SYSTEM_PROMPT}<|user|>{prompt}<|assistant|>",
                "stream": False,
            },
            timeout=60.0,
        )
        answer = resp.json().get("response", "").strip()
        confidence = 0.8 if "could not find" not in answer.lower() else 0.1
        return answer, confidence

    def _fallback_extractive(self, question: str, evidence_texts: List[str], evidence_sources: List[str]) -> Tuple[str, float]:
        """Simple extractive fallback when no LLM is available."""
        if not evidence_texts:
            return "I could not find sufficient evidence to answer this question.", 0.05
        best_text = evidence_texts[0]
        answer = f"Based on the document evidence: {best_text[:300]}..."
        return answer, 0.5


# ── QA Service ────────────────────────────────────────────────────────────────

class QAService:
    def __init__(self):
        if settings.use_qdrant:
            self.vector_store = QdrantVectorStore()
        else:
            self.vector_store = FAISSVectorStore(dim=settings.EMBEDDING_DIM)
        self.chunker = DocumentChunker(chunk_size=settings.CHUNK_SIZE, overlap=settings.CHUNK_OVERLAP)
        self.llm = LLMGrounder()

    def index_document(self, document_id: str, pages: List[Dict], extractions: List[Dict], tables: List[Dict]):
        """Chunk and embed a document into the vector store."""
        chunks = (
            self.chunker.chunk_ocr_pages(document_id, pages) +
            self.chunker.chunk_extractions(document_id, extractions) +
            self.chunker.chunk_tables(document_id, tables)
        )
        if not chunks:
            logger.warning(f"No chunks generated for document {document_id}")
            return

        texts = [c.text for c in chunks]
        embeddings = EmbeddingModel.encode(texts)
        self.vector_store.add(chunks, embeddings)
        logger.info(f"Indexed {len(chunks)} chunks for document {document_id}")

    def ask(
        self,
        question: str,
        document_ids: Optional[List[str]] = None,
        top_k: int = 10,
        min_score: float = 0.35,
    ) -> QAAnswer:
        """
        Main QA entry point.
        Retrieves evidence, generates grounded answer, returns QAAnswer.
        """
        t0 = time.perf_counter()

        # Embed question
        q_vec = EmbeddingModel.encode([question])[0]

        # Retrieve evidence
        if isinstance(self.vector_store, QdrantVectorStore):
            raw_results = self.vector_store.search(q_vec, k=top_k, document_ids=document_ids)
        else:
            raw_results = self.vector_store.search(q_vec, k=top_k)

        # Filter by document scope and minimum score
        filtered = [
            (chunk, score) for chunk, score in raw_results
            if score >= min_score and (document_ids is None or chunk.document_id in document_ids)
        ]

        evidence_cards = [
            EvidenceCard(
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                text=c.text,
                chunk_type=c.chunk_type,
                page_number=c.page_number,
                source_bbox=c.source_bbox,
                relevance_score=s,
            )
            for c, s in filtered
        ]

        # Generate grounded answer
        evidence_texts = [e.text for e in evidence_cards]
        evidence_sources = [f"{e.document_id[:8]}:p{e.page_number}" for e in evidence_cards]

        answer_text, confidence = self.llm.generate(question, evidence_texts, evidence_sources)
        grounded = len(evidence_cards) > 0 and confidence > 0.2

        latency_ms = int((time.perf_counter() - t0) * 1000)

        return QAAnswer(
            question=question,
            answer=answer_text,
            evidence=evidence_cards,
            confidence=round(confidence, 4),
            latency_ms=latency_ms,
            grounded=grounded,
        )
