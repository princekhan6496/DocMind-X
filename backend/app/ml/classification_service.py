"""
Document Classification Service.
Implements three-tier approach:
  1. TF-IDF + LogReg baseline
  2. DistilBERT text classifier
  3. LayoutLMv3 layout-aware classifier (primary)
"""
from __future__ import annotations

import pickle
from pathlib import Path
from typing import Any

import numpy as np
import structlog

from app.core.config import get_settings
from app.schemas.document import ClassificationResult, OCRResult

settings = get_settings()
log = structlog.get_logger()

DOC_CLASSES = [
    "invoice", "receipt", "purchase_order", "bank_statement",
    "reimbursement_form", "official_letter", "report",
    "ledger", "salary_slip", "unknown",
]

MODELS_DIR = Path(settings.ML_MODELS_DIR)

# ── Lazy-loaded model instances ──────────────────────────────────────────────
_tfidf_pipeline = None
_distilbert_model = None
_distilbert_tokenizer = None
_layoutlm_model = None
_layoutlm_tokenizer = None
_layoutlm_processor = None


def _load_tfidf():
    global _tfidf_pipeline
    if _tfidf_pipeline is None:
        pkl_path = MODELS_DIR / "tfidf_classifier.pkl"
        if pkl_path.exists():
            with open(pkl_path, "rb") as f:
                _tfidf_pipeline = pickle.load(f)
        else:
            from sklearn.linear_model import LogisticRegression
            from sklearn.pipeline import Pipeline
            from sklearn.feature_extraction.text import TfidfVectorizer
            # Untrained — will predict "unknown" with low confidence
            _tfidf_pipeline = Pipeline([
                ("tfidf", TfidfVectorizer(max_features=20000, ngram_range=(1, 2))),
                ("clf", LogisticRegression(max_iter=500, C=1.0)),
            ])
    return _tfidf_pipeline


def _load_distilbert():
    global _distilbert_model, _distilbert_tokenizer
    if _distilbert_model is None:
        try:
            from transformers import DistilBertForSequenceClassification, DistilBertTokenizerFast
            model_path = MODELS_DIR / "distilbert_classifier"
            if model_path.exists():
                _distilbert_tokenizer = DistilBertTokenizerFast.from_pretrained(str(model_path))
                _distilbert_model = DistilBertForSequenceClassification.from_pretrained(str(model_path))
            else:
                log.warning("DistilBERT classifier not trained yet; falling back to TF-IDF")
        except ImportError:
            log.warning("transformers not installed")
    return _distilbert_model, _distilbert_tokenizer


def _load_layoutlm():
    global _layoutlm_model, _layoutlm_processor
    if _layoutlm_model is None:
        try:
            from transformers import LayoutLMv3ForSequenceClassification, LayoutLMv3Processor
            model_path = MODELS_DIR / "layoutlmv3_classifier"
            if model_path.exists():
                _layoutlm_processor = LayoutLMv3Processor.from_pretrained(str(model_path))
                _layoutlm_model = LayoutLMv3ForSequenceClassification.from_pretrained(str(model_path))
                _layoutlm_model.eval()
            else:
                log.info("LayoutLMv3 classifier not found — run training script first")
        except ImportError:
            log.warning("transformers/LayoutLMv3 not available")
    return _layoutlm_model, _layoutlm_processor


class ClassificationService:
    """Classifies documents using the best available model."""

    def _build_text(self, ocr_result: OCRResult) -> str:
        texts = []
        for page in ocr_result.pages[:3]:  # Use first 3 pages
            texts.append(page.full_text)
        return " ".join(texts)[:4096]

    async def classify(self, ocr_result: OCRResult, pages: list) -> ClassificationResult:
        # Try LayoutLMv3 first (best accuracy)
        layoutlm_model, processor = _load_layoutlm()
        if layoutlm_model is not None:
            try:
                return self._classify_layoutlm(ocr_result, pages, layoutlm_model, processor)
            except Exception as e:
                log.warning("layoutlm_classify_failed", error=str(e))

        # Fallback: DistilBERT
        distilbert_model, tokenizer = _load_distilbert()
        if distilbert_model is not None:
            try:
                return self._classify_distilbert(ocr_result, distilbert_model, tokenizer)
            except Exception as e:
                log.warning("distilbert_classify_failed", error=str(e))

        # Last resort: TF-IDF heuristics
        return self._classify_tfidf(ocr_result)

    def _classify_layoutlm(self, ocr_result, pages, model, processor) -> ClassificationResult:
        import torch
        page = pages[0]
        words = [t.text for t in ocr_result.pages[0].tokens[:512]]
        bboxes = [
            [int(t.bbox.x0 * 1000 / page.width), int(t.bbox.y0 * 1000 / page.height),
             int(t.bbox.x1 * 1000 / page.width), int(t.bbox.y1 * 1000 / page.height)]
            for t in ocr_result.pages[0].tokens[:512]
        ]
        if not words:
            return ClassificationResult(doc_type="unknown", confidence=0.1, model="layoutlmv3")

        encoding = processor(
            page.image, words, boxes=bboxes,
            return_tensors="pt", truncation=True, max_length=512,
        )
        with torch.no_grad():
            outputs = model(**encoding)
        logits = outputs.logits[0]
        probs = torch.softmax(logits, dim=-1).numpy()
        pred_idx = int(np.argmax(probs))
        id2label = model.config.id2label
        predicted_class = id2label.get(pred_idx, "unknown")
        confidence = float(probs[pred_idx])

        alternatives = [
            {"doc_type": id2label.get(i, "unknown"), "confidence": float(p)}
            for i, p in sorted(enumerate(probs), key=lambda x: -x[1])[:3]
        ]
        return ClassificationResult(
            doc_type=predicted_class, confidence=confidence,
            model="layoutlmv3", alternatives=alternatives,
        )

    def _classify_distilbert(self, ocr_result, model, tokenizer) -> ClassificationResult:
        import torch
        text = self._build_text(ocr_result)
        inputs = tokenizer(text, return_tensors="pt", truncation=True, max_length=512)
        with torch.no_grad():
            outputs = model(**inputs)
        probs = torch.softmax(outputs.logits[0], dim=-1).numpy()
        pred_idx = int(np.argmax(probs))
        id2label = model.config.id2label
        predicted = id2label.get(pred_idx, "unknown")
        return ClassificationResult(
            doc_type=predicted, confidence=float(probs[pred_idx]),
            model="distilbert",
            alternatives=[{"doc_type": id2label.get(i, "unknown"), "confidence": float(p)}
                          for i, p in sorted(enumerate(probs), key=lambda x: -x[1])[:3]],
        )

    def _classify_tfidf(self, ocr_result: OCRResult) -> ClassificationResult:
        """Rule-based heuristics + TF-IDF when no neural model is available."""
        text = self._build_text(ocr_result).lower()

        # Simple keyword heuristics
        keyword_map = {
            "invoice": ["invoice", "bill to", "invoice no", "invoice date", "due date", "amount due"],
            "receipt": ["receipt", "thank you for your purchase", "payment received", "change due"],
            "purchase_order": ["purchase order", "p.o. number", "po#", "ship to", "vendor"],
            "bank_statement": ["statement", "account number", "balance", "debit", "credit", "transaction"],
            "reimbursement_form": ["reimbursement", "expense", "claim", "reimburse"],
            "salary_slip": ["salary", "payslip", "pay stub", "gross pay", "net pay", "deduction"],
            "official_letter": ["dear", "sincerely", "regards", "herewith", "pursuant"],
            "report": ["executive summary", "introduction", "conclusion", "findings", "methodology"],
        }
        scores = {}
        for doc_type, keywords in keyword_map.items():
            score = sum(1 for kw in keywords if kw in text)
            if score > 0:
                scores[doc_type] = score

        if scores:
            best = max(scores, key=scores.get)
            total = sum(scores.values())
            confidence = min(0.85, scores[best] / total + 0.3)
            alternatives = [
                {"doc_type": k, "confidence": round(v / total, 3)}
                for k, v in sorted(scores.items(), key=lambda x: -x[1])[:3]
            ]
        else:
            best, confidence = "unknown", 0.2
            alternatives = []

        return ClassificationResult(
            doc_type=best, confidence=confidence,
            model="tfidf_heuristic", alternatives=alternatives,
        )

    async def compare_models(self, ocr_result: OCRResult, pages: list) -> dict:
        """Run all three models and return comparison."""
        results = {}
        results["tfidf_heuristic"] = self._classify_tfidf(ocr_result)

        distilbert_model, tokenizer = _load_distilbert()
        if distilbert_model:
            try:
                results["distilbert"] = self._classify_distilbert(ocr_result, distilbert_model, tokenizer)
            except Exception as e:
                results["distilbert"] = {"error": str(e)}

        layoutlm_model, processor = _load_layoutlm()
        if layoutlm_model:
            try:
                results["layoutlmv3"] = self._classify_layoutlm(ocr_result, pages, layoutlm_model, processor)
            except Exception as e:
                results["layoutlmv3"] = {"error": str(e)}

        return results


classification_service = ClassificationService()
