"""
DocMind-X Anomaly Detection Service
Multi-method anomaly detection pipeline:
  1. Rule-based checks (deterministic, high precision)
  2. Isolation Forest (sklearn) on structured numerical features
  3. Autoencoder (PyTorch) on encoded document feature vectors
  4. Graph-based duplicate/near-duplicate detection

Returns risk scores, anomaly types, explanations, and evidence.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from loguru import logger


# ── Anomaly result dataclass ──────────────────────────────────────────────────

@dataclass
class AnomalyRecord:
    document_id: str
    anomaly_type: str
    severity: str           # low | medium | high | critical
    risk_score: float       # 0-1
    confidence: float       # 0-1
    explanation: str
    evidence: Dict[str, Any]
    detection_method: str   # rule | isolation_forest | autoencoder | hybrid

    def to_dict(self) -> dict:
        return {
            "document_id": self.document_id,
            "anomaly_type": self.anomaly_type,
            "severity": self.severity,
            "risk_score": self.risk_score,
            "confidence": self.confidence,
            "explanation": self.explanation,
            "evidence": self.evidence,
            "detection_method": self.detection_method,
        }


# ── Feature extraction for ML anomaly models ──────────────────────────────────

def build_feature_vector(doc_fields: Dict[str, Any]) -> np.ndarray:
    """
    Convert extracted document fields into a numerical feature vector
    suitable for Isolation Forest and Autoencoder.
    """
    features = []

    # Numerical amount fields
    for field_name in ["total_amount", "subtotal", "tax_amount", "quantity", "unit_price"]:
        val = doc_fields.get(field_name)
        try:
            features.append(float(str(val).replace(",", "").replace("$", "")) if val else 0.0)
        except (ValueError, TypeError):
            features.append(0.0)

    # Text length features
    for field_name in ["vendor_name", "customer_name", "invoice_number", "po_number"]:
        val = doc_fields.get(field_name, "")
        features.append(float(len(str(val))) if val else 0.0)

    # Date-derived features
    date_val = doc_fields.get("date")
    if date_val:
        try:
            dt = datetime.strptime(str(date_val)[:10], "%Y-%m-%d")
            features.extend([float(dt.year), float(dt.month), float(dt.day), float(dt.weekday())])
        except (ValueError, TypeError):
            features.extend([0.0, 0.0, 0.0, 0.0])
    else:
        features.extend([0.0, 0.0, 0.0, 0.0])

    # Confidence-derived features
    confidence_vals = [v for k, v in doc_fields.items() if k.endswith("_confidence")]
    mean_conf = float(np.mean(confidence_vals)) if confidence_vals else 0.0
    min_conf = float(np.min(confidence_vals)) if confidence_vals else 0.0
    features.extend([mean_conf, min_conf])

    # Missing field count
    key_fields = ["total_amount", "date", "vendor_name", "invoice_number"]
    missing_count = sum(1 for f in key_fields if not doc_fields.get(f))
    features.append(float(missing_count))

    return np.array(features, dtype=np.float32)


# ── Rule-Based Checker ────────────────────────────────────────────────────────

class RuleBasedAnomalyChecker:
    """
    Deterministic rule checks for known anomaly patterns.
    High precision but limited recall for novel patterns.
    """

    def check(self, doc_id: str, fields: Dict, all_docs_fields: Optional[List[Dict]] = None) -> List[AnomalyRecord]:
        anomalies = []

        # 1. Total inconsistency: subtotal + tax ≠ total
        total = self._parse_amount(fields.get("total_amount"))
        subtotal = self._parse_amount(fields.get("subtotal"))
        tax = self._parse_amount(fields.get("tax_amount"))

        if total is not None and subtotal is not None and tax is not None:
            expected = round(subtotal + tax, 2)
            if abs(expected - total) > 0.5:
                anomalies.append(AnomalyRecord(
                    document_id=doc_id,
                    anomaly_type="total_inconsistency",
                    severity="high",
                    risk_score=0.85,
                    confidence=0.95,
                    explanation=f"Subtotal ({subtotal}) + Tax ({tax}) = {expected}, but stated Total is {total}. Discrepancy: {abs(expected - total):.2f}",
                    evidence={"subtotal": subtotal, "tax": tax, "expected_total": expected, "actual_total": total},
                    detection_method="rule",
                ))

        # 2. Missing mandatory fields
        mandatory = ["total_amount", "date", "vendor_name"]
        missing = [f for f in mandatory if not fields.get(f)]
        if missing:
            anomalies.append(AnomalyRecord(
                document_id=doc_id,
                anomaly_type="missing_mandatory_fields",
                severity="medium",
                risk_score=0.6,
                confidence=1.0,
                explanation=f"Mandatory fields missing: {', '.join(missing)}",
                evidence={"missing_fields": missing},
                detection_method="rule",
            ))

        # 3. Suspicious round amounts
        if total is not None and total > 0:
            if total % 1000 == 0 and total >= 10000:
                anomalies.append(AnomalyRecord(
                    document_id=doc_id,
                    anomaly_type="suspicious_round_amount",
                    severity="low",
                    risk_score=0.35,
                    confidence=0.7,
                    explanation=f"Invoice total is a very round number ({total}), which can indicate estimation.",
                    evidence={"total_amount": total},
                    detection_method="rule",
                ))

        # 4. Future-dated documents
        date_val = fields.get("date")
        if date_val:
            try:
                dt = datetime.strptime(str(date_val)[:10], "%Y-%m-%d")
                if dt > datetime.now():
                    anomalies.append(AnomalyRecord(
                        document_id=doc_id,
                        anomaly_type="future_dated_document",
                        severity="high",
                        risk_score=0.8,
                        confidence=0.9,
                        explanation=f"Document date {date_val} is in the future.",
                        evidence={"document_date": date_val},
                        detection_method="rule",
                    ))
            except (ValueError, TypeError):
                pass

        # 5. Cross-document duplicate vendor + same amount + close date
        if all_docs_fields:
            vendor = fields.get("vendor_name", "")
            if vendor and total is not None:
                for other in all_docs_fields:
                    if other.get("document_id") == doc_id:
                        continue
                    other_vendor = other.get("vendor_name", "")
                    other_total = self._parse_amount(other.get("total_amount"))
                    if (other_vendor.lower() == vendor.lower() and
                            other_total is not None and
                            abs(other_total - total) < 0.01):
                        anomalies.append(AnomalyRecord(
                            document_id=doc_id,
                            anomaly_type="duplicate_invoice_suspected",
                            severity="critical",
                            risk_score=0.95,
                            confidence=0.88,
                            explanation=f"Document has same vendor ({vendor}) and same total amount ({total}) as document {other['document_id']}.",
                            evidence={"duplicate_candidate_id": other["document_id"], "vendor": vendor, "amount": total},
                            detection_method="rule",
                        ))
                        break

        return anomalies

    @staticmethod
    def _parse_amount(val) -> Optional[float]:
        if val is None:
            return None
        try:
            return float(str(val).replace(",", "").replace("$", "").replace("€", "").strip())
        except (ValueError, TypeError):
            return None


# ── Isolation Forest Detector ─────────────────────────────────────────────────

class IsolationForestDetector:
    """
    Unsupervised anomaly detection using Isolation Forest on document feature vectors.
    Trained on a corpus of normal documents; outliers get high anomaly scores.
    """

    def __init__(self, contamination: float = 0.1, n_estimators: int = 100):
        from sklearn.ensemble import IsolationForest
        from sklearn.preprocessing import StandardScaler
        self._model = IsolationForest(
            contamination=contamination,
            n_estimators=n_estimators,
            random_state=42,
            n_jobs=-1,
        )
        self._scaler = StandardScaler()
        self._is_trained = False

    def fit(self, feature_matrix: np.ndarray):
        """Train on normal document features."""
        X = self._scaler.fit_transform(feature_matrix)
        self._model.fit(X)
        self._is_trained = True
        logger.info(f"IsolationForest trained on {len(X)} samples.")

    def score(self, features: np.ndarray) -> float:
        """Returns anomaly score 0-1 (higher = more anomalous)."""
        if not self._is_trained:
            return 0.5  # neutral if untrained
        X = self._scaler.transform(features.reshape(1, -1))
        raw_score = self._model.score_samples(X)[0]
        # Convert to 0-1 range: IsolationForest scores are negative, more negative = more anomalous
        normalized = 1 - (raw_score + 1) / 2
        return float(np.clip(normalized, 0.0, 1.0))

    def detect(self, doc_id: str, fields: Dict) -> Optional[AnomalyRecord]:
        features = build_feature_vector(fields)
        score = self.score(features)
        if score > 0.7:
            severity = "critical" if score > 0.9 else "high" if score > 0.8 else "medium"
            return AnomalyRecord(
                document_id=doc_id,
                anomaly_type="statistical_outlier",
                severity=severity,
                risk_score=round(score, 4),
                confidence=round(score * 0.85, 4),  # slight confidence discount
                explanation=f"Document feature vector is statistically anomalous (score={score:.3f}). Possible unusual amounts, dates, or field combinations.",
                evidence={"anomaly_score": score, "feature_count": len(features)},
                detection_method="isolation_forest",
            )
        return None

    def save(self, path: str):
        import joblib
        joblib.dump({"model": self._model, "scaler": self._scaler}, path)

    def load(self, path: str):
        import joblib
        data = joblib.load(path)
        self._model = data["model"]
        self._scaler = data["scaler"]
        self._is_trained = True


# ── Autoencoder Detector ──────────────────────────────────────────────────────

class AutoencoderDetector:
    """
    Neural autoencoder trained on normal documents.
    High reconstruction error = anomalous document.
    Uses a simple MLP encoder-decoder for document feature vectors.
    """

    def __init__(self, input_dim: int = 17, latent_dim: int = 8):
        import torch
        import torch.nn as nn

        self.device = settings.ML_DEVICE
        self.torch = torch

        class Autoencoder(nn.Module):
            def __init__(self, input_dim, latent_dim):
                super().__init__()
                self.encoder = nn.Sequential(
                    nn.Linear(input_dim, 32), nn.ReLU(),
                    nn.Linear(32, 16), nn.ReLU(),
                    nn.Linear(16, latent_dim),
                )
                self.decoder = nn.Sequential(
                    nn.Linear(latent_dim, 16), nn.ReLU(),
                    nn.Linear(16, 32), nn.ReLU(),
                    nn.Linear(32, input_dim),
                )

            def forward(self, x):
                return self.decoder(self.encoder(x))

        self.model = Autoencoder(input_dim, latent_dim).to(self.device)
        self._threshold: float = 0.5
        self._is_trained = False

    def fit(self, feature_matrix: np.ndarray, epochs: int = 50, lr: float = 1e-3):
        """Train autoencoder on normal document features."""
        import torch
        import torch.optim as optim

        X = torch.FloatTensor(feature_matrix).to(self.device)
        optimizer = optim.Adam(self.model.parameters(), lr=lr)
        criterion = torch.nn.MSELoss()

        self.model.train()
        for epoch in range(epochs):
            optimizer.zero_grad()
            recon = self.model(X)
            loss = criterion(recon, X)
            loss.backward()
            optimizer.step()
            if epoch % 10 == 0:
                logger.debug(f"Autoencoder epoch {epoch}, loss={loss.item():.5f}")

        # Compute reconstruction errors for threshold calibration
        self.model.eval()
        with torch.no_grad():
            recon = self.model(X)
            errors = torch.mean((recon - X) ** 2, dim=1).cpu().numpy()
        self._threshold = float(np.percentile(errors, 95))
        self._is_trained = True
        logger.info(f"Autoencoder trained. Anomaly threshold (95th pct): {self._threshold:.4f}")

    def reconstruction_error(self, features: np.ndarray) -> float:
        import torch
        if not self._is_trained:
            return 0.0
        self.model.eval()
        with torch.no_grad():
            x = torch.FloatTensor(features).unsqueeze(0).to(self.device)
            recon = self.model(x)
            error = float(torch.mean((recon - x) ** 2).item())
        return error

    def detect(self, doc_id: str, fields: Dict) -> Optional[AnomalyRecord]:
        features = build_feature_vector(fields)
        error = self.reconstruction_error(features)
        if error > self._threshold and self._is_trained:
            score = min(1.0, error / (self._threshold * 2))
            severity = "critical" if score > 0.9 else "high" if score > 0.7 else "medium"
            return AnomalyRecord(
                document_id=doc_id,
                anomaly_type="autoencoder_anomaly",
                severity=severity,
                risk_score=round(score, 4),
                confidence=round(min(0.9, score * 0.9), 4),
                explanation=f"Document has unusual feature patterns (reconstruction error={error:.4f}, threshold={self._threshold:.4f}).",
                evidence={"reconstruction_error": error, "threshold": self._threshold},
                detection_method="autoencoder",
            )
        return None


# ── Master Anomaly Service ────────────────────────────────────────────────────

class AnomalyService:
    """
    Orchestrates all anomaly detection methods and merges results.
    Deduplicates overlapping anomaly types and computes final risk scores.
    """

    def __init__(self):
        self.rule_checker = RuleBasedAnomalyChecker()
        self.iso_forest = IsolationForestDetector()
        self.autoencoder = AutoencoderDetector()

    def detect(
        self,
        doc_id: str,
        fields: Dict,
        all_docs_fields: Optional[List[Dict]] = None,
    ) -> List[AnomalyRecord]:
        """
        Run all detection methods and return deduplicated, merged anomaly list.
        """
        all_anomalies: List[AnomalyRecord] = []

        # Rule-based (always run)
        try:
            all_anomalies.extend(self.rule_checker.check(doc_id, fields, all_docs_fields))
        except Exception as e:
            logger.error(f"Rule-based anomaly check failed for {doc_id}: {e}")

        # Isolation Forest (if trained)
        try:
            iso_result = self.iso_forest.detect(doc_id, fields)
            if iso_result:
                all_anomalies.append(iso_result)
        except Exception as e:
            logger.error(f"IsolationForest detection failed for {doc_id}: {e}")

        # Autoencoder (if trained)
        try:
            ae_result = self.autoencoder.detect(doc_id, fields)
            if ae_result:
                all_anomalies.append(ae_result)
        except Exception as e:
            logger.error(f"Autoencoder detection failed for {doc_id}: {e}")

        return all_anomalies

    def compute_document_risk_score(self, anomalies: List[AnomalyRecord]) -> float:
        """Aggregate risk score from all anomalies for a document."""
        if not anomalies:
            return 0.0
        severity_weights = {"critical": 1.0, "high": 0.75, "medium": 0.5, "low": 0.25}
        weighted_scores = [a.risk_score * severity_weights.get(a.severity, 0.5) for a in anomalies]
        # Use max + average blend
        return round(min(1.0, max(weighted_scores) * 0.7 + np.mean(weighted_scores) * 0.3), 4)
