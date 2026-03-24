"""
DocMind-X Document Classification Service
Three-tier classification pipeline:
  1. Baseline: TF-IDF + Logistic Regression
  2. Transformer: DistilBERT text classifier
  3. Advanced: LayoutLMv3 layout-aware classifier

All models share the same interface and produce comparable, evaluatable outputs.
"""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from loguru import logger

from app.core.config import settings

# ── Document classes ──────────────────────────────────────────────────────────

DOCUMENT_CLASSES = [
    "invoice",
    "receipt",
    "purchase_order",
    "bank_statement",
    "reimbursement_form",
    "official_letter",
    "report",
    "ledger",
    "salary_slip",
    "unknown",
]

NUM_LABELS = len(DOCUMENT_CLASSES)
LABEL2ID = {c: i for i, c in enumerate(DOCUMENT_CLASSES)}
ID2LABEL = {i: c for i, c in enumerate(DOCUMENT_CLASSES)}


# ── Result dataclass ──────────────────────────────────────────────────────────

@dataclass
class ClassificationResult:
    document_id: str
    predicted_class: str
    confidence: float
    top_k: List[Dict]            # [{label, confidence}]
    model_name: str
    latency_ms: int

    def to_dict(self) -> dict:
        return {
            "document_id": self.document_id,
            "predicted_class": self.predicted_class,
            "confidence": self.confidence,
            "top_k": self.top_k,
            "model_name": self.model_name,
            "latency_ms": self.latency_ms,
        }


# ── Abstract base ─────────────────────────────────────────────────────────────

class DocumentClassifier(ABC):
    model_name: str = "base"

    @abstractmethod
    def predict(self, text: str, tokens=None, bboxes=None, image=None) -> Tuple[str, float, List[Dict]]:
        """Returns (label, confidence, top_k_list)."""
        ...

    def classify(self, document_id: str, text: str, tokens=None, bboxes=None, image=None) -> ClassificationResult:
        t0 = time.perf_counter()
        label, conf, top_k = self.predict(text, tokens, bboxes, image)
        latency_ms = int((time.perf_counter() - t0) * 1000)
        return ClassificationResult(
            document_id=document_id,
            predicted_class=label,
            confidence=conf,
            top_k=top_k,
            model_name=self.model_name,
            latency_ms=latency_ms,
        )


# ── Baseline: TF-IDF + Logistic Regression ────────────────────────────────────

class TFIDFClassifier(DocumentClassifier):
    model_name = "tfidf_logreg"

    def __init__(self, model_path: Optional[str] = None):
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import Pipeline
        import joblib

        if model_path and Path(model_path).exists():
            logger.info(f"Loading TF-IDF classifier from {model_path}")
            self.pipeline = joblib.load(model_path)
        else:
            logger.warning("TF-IDF classifier not found at path; using untrained model. Train first.")
            self.pipeline = Pipeline([
                ("tfidf", TfidfVectorizer(max_features=20000, ngram_range=(1, 2), sublinear_tf=True)),
                ("clf", LogisticRegression(max_iter=1000, C=1.0, class_weight="balanced")),
            ])
            self._is_trained = False
        self._joblib = joblib

    def train(self, texts: List[str], labels: List[str], save_path: Optional[str] = None):
        label_ids = [LABEL2ID[l] for l in labels]
        self.pipeline.fit(texts, label_ids)
        self._is_trained = True
        if save_path:
            self._joblib.dump(self.pipeline, save_path)
            logger.info(f"TF-IDF classifier saved to {save_path}")

    def predict(self, text: str, tokens=None, bboxes=None, image=None):
        proba = self.pipeline.predict_proba([text])[0]
        top_k_idx = np.argsort(proba)[::-1][:5]
        top_k = [{"label": ID2LABEL[i], "confidence": round(float(proba[i]), 4)} for i in top_k_idx]
        predicted_id = int(np.argmax(proba))
        return ID2LABEL[predicted_id], round(float(proba[predicted_id]), 4), top_k


# ── Transformer: DistilBERT ───────────────────────────────────────────────────

class DistilBERTClassifier(DocumentClassifier):
    model_name = "distilbert_text"

    def __init__(self, model_path: Optional[str] = None):
        from transformers import AutoTokenizer, AutoModelForSequenceClassification
        import torch

        base = model_path or "distilbert-base-uncased"
        logger.info(f"Loading DistilBERT classifier from {base}")
        self.tokenizer = AutoTokenizer.from_pretrained(base)
        self.model = AutoModelForSequenceClassification.from_pretrained(
            base,
            num_labels=NUM_LABELS,
            id2label=ID2LABEL,
            label2id=LABEL2ID,
            ignore_mismatched_sizes=True,
        )
        self.device = settings.ML_DEVICE
        self.model.to(self.device)
        self.model.eval()
        self.torch = torch

    def predict(self, text: str, tokens=None, bboxes=None, image=None):
        inputs = self.tokenizer(
            text, return_tensors="pt", truncation=True, max_length=512, padding=True
        ).to(self.device)

        with self.torch.no_grad():
            logits = self.model(**inputs).logits
        proba = self.torch.softmax(logits, dim=-1)[0].cpu().numpy()
        top_k_idx = np.argsort(proba)[::-1][:5]
        top_k = [{"label": ID2LABEL[i], "confidence": round(float(proba[i]), 4)} for i in top_k_idx]
        predicted_id = int(np.argmax(proba))
        return ID2LABEL[predicted_id], round(float(proba[predicted_id]), 4), top_k


# ── Advanced: LayoutLMv3 ─────────────────────────────────────────────────────

class LayoutLMv3Classifier(DocumentClassifier):
    """
    Layout-aware classification using LayoutLMv3.
    Requires OCR tokens and bounding boxes alongside raw text.
    Uses both text content and spatial layout for classification.
    """
    model_name = "layoutlmv3"

    def __init__(self, model_path: Optional[str] = None):
        from transformers import (
            LayoutLMv3FeatureExtractor,
            LayoutLMv3TokenizerFast,
            LayoutLMv3ForSequenceClassification,
        )
        import torch

        base = model_path or settings.LAYOUTLMV3_MODEL
        logger.info(f"Loading LayoutLMv3 classifier from {base}")

        self.feature_extractor = LayoutLMv3FeatureExtractor(apply_ocr=False)
        self.tokenizer = LayoutLMv3TokenizerFast.from_pretrained(base)
        self.model = LayoutLMv3ForSequenceClassification.from_pretrained(
            base,
            num_labels=NUM_LABELS,
            id2label=ID2LABEL,
            label2id=LABEL2ID,
            ignore_mismatched_sizes=True,
        )
        self.device = settings.ML_DEVICE
        self.model.to(self.device)
        self.model.eval()
        self.torch = torch

    def predict(self, text: str, tokens: Optional[List[str]] = None,
                bboxes: Optional[List[List[int]]] = None, image=None):
        """
        tokens: list of word strings
        bboxes: list of [x0, y0, x1, y1] in 0-1000 scale (LayoutLM convention)
        image: PIL Image or numpy array
        """
        if tokens is None or bboxes is None or image is None:
            # Fallback: use text-only with dummy layout
            logger.warning("LayoutLMv3 called without layout data, falling back to text-only.")
            tokens = text.split()[:512]
            bboxes = [[0, 0, 1000, 1000]] * len(tokens)

        from PIL import Image as PILImage

        if not isinstance(image, PILImage.Image):
            image = PILImage.fromarray(image).convert("RGB")

        # Normalize bboxes to 0-1000 scale if needed
        norm_bboxes = []
        for bb in bboxes[:512]:
            if all(0 <= v <= 1 for v in bb):
                # Fractional → scale to 1000
                norm_bboxes.append([int(v * 1000) for v in bb])
            else:
                norm_bboxes.append([int(v) for v in bb])

        encoding = self.tokenizer(
            tokens[:512],
            boxes=norm_bboxes[:512],
            images=image,
            return_tensors="pt",
            truncation=True,
            padding="max_length",
            max_length=512,
        )
        encoding = {k: v.to(self.device) for k, v in encoding.items()}

        with self.torch.no_grad():
            outputs = self.model(**encoding)
        proba = self.torch.softmax(outputs.logits, dim=-1)[0].cpu().numpy()
        top_k_idx = np.argsort(proba)[::-1][:5]
        top_k = [{"label": ID2LABEL[i], "confidence": round(float(proba[i]), 4)} for i in top_k_idx]
        predicted_id = int(np.argmax(proba))
        return ID2LABEL[predicted_id], round(float(proba[predicted_id]), 4), top_k


# ── Ensemble / Comparison Service ────────────────────────────────────────────

class ClassificationService:
    """
    Manages multiple classifiers and supports comparison mode.
    Default mode uses LayoutLMv3. Research mode returns all models' outputs.
    """

    def __init__(self, comparison_mode: bool = False):
        self.comparison_mode = comparison_mode
        self._classifiers: Dict[str, DocumentClassifier] = {}
        self._default = "layoutlmv3"

    def _load_default(self):
        if self._default not in self._classifiers:
            path = settings.LAYOUTLMV3_FINETUNED_PATH
            self._classifiers["layoutlmv3"] = LayoutLMv3Classifier(model_path=path)

    def _load_all(self):
        self._classifiers["tfidf_logreg"] = TFIDFClassifier()
        self._classifiers["distilbert_text"] = DistilBERTClassifier()
        self._load_default()

    def classify(
        self,
        document_id: str,
        text: str,
        tokens: Optional[List] = None,
        bboxes: Optional[List] = None,
        image=None,
    ) -> ClassificationResult:
        self._load_default()
        clf = self._classifiers[self._default]
        return clf.classify(document_id, text, tokens, bboxes, image)

    def classify_all_models(
        self,
        document_id: str,
        text: str,
        tokens=None,
        bboxes=None,
        image=None,
    ) -> Dict[str, ClassificationResult]:
        """Run all classifiers and return comparison dict."""
        self._load_all()
        results = {}
        for name, clf in self._classifiers.items():
            try:
                results[name] = clf.classify(document_id, text, tokens, bboxes, image)
            except Exception as e:
                logger.error(f"Classifier {name} failed: {e}")
        return results
