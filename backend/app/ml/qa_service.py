"""
Evidence-Grounded Question Answering Service.
Pipeline: retrieve relevant chunks → format context → LLM generates grounded answer.
Anti-hallucination: answer only from retrieved evidence; admit uncertainty.
"""
from __future__ import annotations

import re
import uuid

import structlog

from app.core.config import get_settings
from app.ml.retrieval_service import retrieval_service
from app.schemas.document import EvidenceCard, QARequest, QAResponse

settings = get_settings()
log = structlog.get_logger()

QA_SYSTEM_PROMPT = """You are DocMind-X, an expert document analyst AI.
You answer questions STRICTLY based on the provided document evidence.
Rules:
1. Only use information from the EVIDENCE CHUNKS below. Do not use outside knowledge.
2. If the answer is not found in the evidence, say exactly: "The provided documents do not contain enough information to answer this question."
3. Cite the specific document name and page when making factual claims.
4. For numerical answers, quote exact figures from the evidence.
5. For multi-document questions, compare values across documents explicitly.
6. Confidence: state your confidence (high/medium/low) based on evidence quality.
"""


class QAService:

    async def answer(self, request: QARequest, user_id: str, db=None) -> QAResponse:
        doc_id_strs = [str(d) for d in request.document_ids] if request.document_ids else None

        # 1. Retrieve relevant chunks
        chunks = await retrieval_service.retrieve(
            query=request.question,
            top_k=request.top_k,
            doc_ids=doc_id_strs,
        )

        if not chunks:
            return QAResponse(
                question=request.question,
                answer="No indexed documents found. Please process documents first.",
                evidence=[],
                confidence=0.0,
                no_answer_reason="no_indexed_chunks",
            )

        # 2. Fetch document names for evidence cards
        doc_names: dict[str, str] = {}
        if db:
            from sqlalchemy import select
            from app.models.document import Document
            doc_ids_needed = list({c.get("doc_id") for c in chunks if c.get("doc_id")})
            for did in doc_ids_needed:
                try:
                    r = await db.execute(select(Document.id, Document.original_name).where(
                        Document.id == uuid.UUID(did)
                    ))
                    row = r.first()
                    if row:
                        doc_names[did] = row[1]
                except Exception:
                    pass

        # 3. Build evidence cards
        evidence_cards: list[EvidenceCard] = []
        for chunk in chunks:
            doc_id_str = chunk.get("doc_id", "unknown")
            evidence_cards.append(EvidenceCard(
                document_id=uuid.UUID(doc_id_str) if self._is_valid_uuid(doc_id_str) else uuid.uuid4(),
                document_name=doc_names.get(doc_id_str, f"Document {doc_id_str[:8]}"),
                page_number=chunk.get("page_number"),
                chunk_type=chunk.get("chunk_type", "text"),
                content=chunk.get("text", ""),
                bbox=None,
                relevance_score=float(chunk.get("score", 0.0)),
            ))

        # 4. Build LLM context
        context = self._build_context(evidence_cards)

        # 5. Call LLM
        answer_text, confidence = await self._call_llm(request.question, context)

        return QAResponse(
            question=request.question,
            answer=answer_text,
            evidence=evidence_cards,
            confidence=confidence,
        )

    def _build_context(self, evidence: list[EvidenceCard]) -> str:
        parts = ["EVIDENCE CHUNKS:\n"]
        for i, e in enumerate(evidence, 1):
            parts.append(
                f"[Chunk {i}] Source: {e.document_name}, Page {e.page_number or 'N/A'}, "
                f"Type: {e.chunk_type}\nContent: {e.content}\n"
            )
        return "\n".join(parts)

    async def _call_llm(self, question: str, context: str) -> tuple[str, float]:
        if settings.LLM_PROVIDER == "openai" and settings.OPENAI_API_KEY:
            return await self._openai_call(question, context)
        elif settings.LLM_PROVIDER == "anthropic" and settings.ANTHROPIC_API_KEY:
            return await self._anthropic_call(question, context)
        else:
            return self._extractive_fallback(question, context), 0.5

    async def _openai_call(self, question: str, context: str) -> tuple[str, float]:
        try:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
            response = await client.chat.completions.create(
                model=settings.OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": QA_SYSTEM_PROMPT},
                    {"role": "user", "content": f"{context}\n\nQUESTION: {question}"},
                ],
                temperature=0.1,
                max_tokens=800,
            )
            answer = response.choices[0].message.content or ""
            # Parse confidence from answer if model states it
            confidence = self._extract_confidence(answer)
            return answer, confidence
        except Exception as e:
            log.warning("openai_qa_failed", error=str(e))
            return self._extractive_fallback(question, context), 0.4

    async def _anthropic_call(self, question: str, context: str) -> tuple[str, float]:
        try:
            import anthropic
            client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
            msg = await client.messages.create(
                model=settings.ANTHROPIC_MODEL,
                max_tokens=800,
                system=QA_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": f"{context}\n\nQUESTION: {question}"}],
            )
            answer = msg.content[0].text if msg.content else ""
            confidence = self._extract_confidence(answer)
            return answer, confidence
        except Exception as e:
            log.warning("anthropic_qa_failed", error=str(e))
            return self._extractive_fallback(question, context), 0.4

    def _extractive_fallback(self, question: str, context: str) -> str:
        """Simple extractive answer when no LLM is configured."""
        q_words = set(question.lower().split())
        lines = context.split("\n")
        best_line = ""
        best_score = 0
        for line in lines:
            if "Content:" in line:
                content = line.replace("Content:", "").strip()
                score = sum(1 for w in q_words if w in content.lower())
                if score > best_score:
                    best_score = score
                    best_line = content
        if best_line:
            return f"Based on the document content: {best_line}"
        return "The provided documents do not contain enough information to answer this question."

    def _extract_confidence(self, answer: str) -> float:
        if "high confidence" in answer.lower():
            return 0.9
        if "medium confidence" in answer.lower():
            return 0.65
        if "low confidence" in answer.lower() or "not contain" in answer.lower():
            return 0.3
        return 0.75

    @staticmethod
    def _is_valid_uuid(val: str) -> bool:
        try:
            uuid.UUID(val)
            return True
        except (ValueError, AttributeError):
            return False


qa_service = QAService()
