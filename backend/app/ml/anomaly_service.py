"""
Anomaly Detection and Risk Scoring Service.
Implements:
  1. Rule-based checks (mandatory fields, total consistency)
  2. Isolation Forest (structured numeric features)
  3. Autoencoder (optional, for embedding-based anomalies)
"""
from __future__ import annotations

import re
import uuid
from typing import Any

import numpy as np
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.document import ExtractedField

settings = get_settings()
log = structlog.get_logger()

_isolation_forest = None
_autoencoder = None


def _get_isolation_forest():
    global _isolation_forest
    if _isolation_forest is None:
        try:
            from sklearn.ensemble import IsolationForest
            _isolation_forest = IsolationForest(
                n_estimators=200, contamination=0.05, random_state=42
            )
        except ImportError:
            pass
    return _isolation_forest


class AnomalyService:

    MANDATORY_FIELDS_BY_TYPE = {
        "invoice": ["invoice_number", "vendor_name", "total_amount", "date"],
        "receipt": ["vendor_name", "total_amount", "date"],
        "purchase_order": ["po_number", "vendor_name", "total_amount"],
        "reimbursement_form": ["claimant_name", "total_amount", "approver"],
        "bank_statement": ["account_number", "date"],
    }

    async def detect(
        self,
        doc_id: uuid.UUID,
        fields: list[dict],
        tables: list[dict],
        db: AsyncSession,
    ) -> list[dict]:
        anomalies = []

        # Get existing documents for cross-doc comparison
        all_fields = await self._get_user_fields(doc_id, db)

        # 1. Rule-based checks
        anomalies.extend(self._check_missing_fields(doc_id, fields))
        anomalies.extend(self._check_total_consistency(fields, tables))
        anomalies.extend(self._check_date_validity(fields))
        anomalies.extend(self._check_duplicate_ref(doc_id, fields, all_fields))

        # 2. Numeric feature anomaly (Isolation Forest)
        iso_anomalies = self._isolation_forest_check(fields)
        anomalies.extend(iso_anomalies)

        # 3. Vendor frequency check
        vendor_anomalies = await self._vendor_frequency_check(doc_id, fields, db)
        anomalies.extend(vendor_anomalies)

        # 4. Amount outlier check
        amount_anomalies = await self._amount_outlier_check(doc_id, fields, db)
        anomalies.extend(amount_anomalies)

        log.info("anomaly_detection_complete", doc_id=str(doc_id), count=len(anomalies))
        return anomalies

    async def _get_user_fields(self, doc_id: uuid.UUID, db: AsyncSession) -> list:
        """Fetch extracted fields from recent documents for comparison."""
        try:
            result = await db.execute(
                select(ExtractedField)
                .join(ExtractedField.document)
                .order_by(ExtractedField.created_at.desc())
                .limit(500)
            )
            return result.scalars().all()
        except Exception:
            return []

    def _check_missing_fields(self, doc_id: uuid.UUID, fields: list[dict]) -> list[dict]:
        anomalies = []
        # Infer doc type from fields present
        doc_type = self._infer_doc_type(fields)
        mandatory = self.MANDATORY_FIELDS_BY_TYPE.get(doc_type, [])
        field_names = {f["field_name"] for f in fields if f.get("raw_value")}
        for req_field in mandatory:
            if req_field not in field_names:
                anomalies.append({
                    "anomaly_type": "missing_mandatory_field",
                    "severity": "high",
                    "risk_score": 0.8,
                    "confidence": 0.95,
                    "description": f"Mandatory field '{req_field}' is missing or could not be extracted.",
                    "evidence": {"missing_field": req_field, "doc_type": doc_type},
                    "detection_method": "rule_based",
                })
        return anomalies

    def _check_total_consistency(self, fields: list[dict], tables: list[dict]) -> list[dict]:
        """Check if subtotal + tax ≈ total; check line items sum vs total."""
        anomalies = []
        field_map = {f["field_name"]: self._parse_amount(f.get("normalized_value") or f.get("raw_value", ""))
                     for f in fields}

        subtotal = field_map.get("subtotal")
        tax = field_map.get("tax_amount")
        total = field_map.get("total_amount")

        if subtotal and tax and total:
            expected = round(subtotal + tax, 2)
            if abs(expected - total) > 0.05:
                anomalies.append({
                    "anomaly_type": "total_inconsistency",
                    "severity": "high",
                    "risk_score": 0.85,
                    "confidence": 0.9,
                    "description": f"Subtotal ({subtotal}) + Tax ({tax}) = {expected} but Total = {total}",
                    "evidence": {"subtotal": subtotal, "tax": tax, "total": total, "expected": expected},
                    "detection_method": "rule_based",
                })

        # Check line items sum vs total
        for table in tables:
            if table.get("table_type") == "line_items":
                headers = [h.lower() for h in (table.get("headers") or [])]
                amount_col = next((i for i, h in enumerate(headers)
                                   if any(kw in h for kw in ["amount", "total", "price"])), None)
                if amount_col is not None:
                    line_sum = sum(
                        self._parse_amount(row[amount_col]) or 0.0
                        for row in (table.get("rows") or [])
                        if amount_col < len(row)
                    )
                    if total and line_sum > 0 and abs(line_sum - total) > 0.5:
                        anomalies.append({
                            "anomaly_type": "line_items_total_mismatch",
                            "severity": "high",
                            "risk_score": 0.82,
                            "confidence": 0.85,
                            "description": f"Line items sum ({line_sum:.2f}) ≠ stated total ({total:.2f})",
                            "evidence": {"line_sum": line_sum, "stated_total": total},
                            "detection_method": "rule_based",
                        })
        return anomalies

    def _check_date_validity(self, fields: list[dict]) -> list[dict]:
        from datetime import datetime, timedelta
        anomalies = []
        now = datetime.now()
        for f in fields:
            if "date" in f.get("field_name", "") and f.get("normalized_value"):
                try:
                    dt = datetime.strptime(f["normalized_value"], "%Y-%m-%d")
                    # Future date on invoice
                    if dt > now + timedelta(days=1):
                        anomalies.append({
                            "anomaly_type": "future_date",
                            "severity": "medium",
                            "risk_score": 0.6,
                            "confidence": 0.9,
                            "description": f"Field '{f['field_name']}' contains a future date: {f['normalized_value']}",
                            "evidence": {"field": f["field_name"], "date": f["normalized_value"]},
                            "detection_method": "rule_based",
                        })
                    # Very old date (> 5 years)
                    if dt < now - timedelta(days=5 * 365):
                        anomalies.append({
                            "anomaly_type": "unusually_old_date",
                            "severity": "low",
                            "risk_score": 0.35,
                            "confidence": 0.8,
                            "description": f"Field '{f['field_name']}' date is more than 5 years old.",
                            "evidence": {"field": f["field_name"], "date": f["normalized_value"]},
                            "detection_method": "rule_based",
                        })
                except (ValueError, TypeError):
                    pass
        return anomalies

    def _check_duplicate_ref(self, doc_id: uuid.UUID, fields: list[dict], all_fields: list) -> list[dict]:
        anomalies = []
        ref_fields = {"invoice_number", "receipt_number", "po_number", "reference_number"}
        current_refs = {
            f["field_name"]: f.get("normalized_value") or f.get("raw_value")
            for f in fields
            if f.get("field_name") in ref_fields and f.get("raw_value")
        }
        for existing in all_fields:
            if existing.document_id == doc_id:
                continue
            if existing.field_name in ref_fields and existing.normalized_value:
                if existing.field_name in current_refs:
                    if current_refs[existing.field_name] == existing.normalized_value:
                        anomalies.append({
                            "anomaly_type": "duplicate_reference_number",
                            "severity": "critical",
                            "risk_score": 0.95,
                            "confidence": 0.98,
                            "description": f"Duplicate {existing.field_name}: '{existing.normalized_value}' "
                                           f"already exists in document {existing.document_id}",
                            "evidence": {
                                "field": existing.field_name,
                                "value": existing.normalized_value,
                                "duplicate_doc_id": str(existing.document_id),
                            },
                            "detection_method": "rule_based",
                        })
        return anomalies

    def _isolation_forest_check(self, fields: list[dict]) -> list[dict]:
        iso = _get_isolation_forest()
        if iso is None:
            return []
        amounts = [
            self._parse_amount(f.get("normalized_value") or f.get("raw_value", ""))
            for f in fields
            if any(kw in f.get("field_name", "") for kw in ["amount", "total", "pay", "balance"])
        ]
        amounts = [a for a in amounts if a is not None and a > 0]
        if len(amounts) < 2:
            return []
        vec = np.array(amounts).reshape(-1, 1)
        try:
            # Use decision function (negative = more anomalous)
            if not hasattr(iso, "estimators_"):
                iso.fit(vec)  # Fit on current doc (small, no training data)
            scores = iso.decision_function(vec)
            anomalies = []
            for i, (amount, score) in enumerate(zip(amounts, scores)):
                if score < -0.1:
                    anomalies.append({
                        "anomaly_type": "unusual_amount",
                        "severity": "medium",
                        "risk_score": min(0.9, abs(float(score)) * 2),
                        "confidence": 0.65,
                        "description": f"Amount value {amount:.2f} is statistically unusual for this document.",
                        "evidence": {"amount": amount, "isolation_score": float(score)},
                        "detection_method": "isolation_forest",
                    })
            return anomalies
        except Exception as e:
            log.warning("isolation_forest_failed", error=str(e))
            return []

    async def _vendor_frequency_check(self, doc_id, fields, db) -> list[dict]:
        from datetime import datetime, timedelta
        from sqlalchemy import text
        anomalies = []
        vendor = next((f for f in fields if "vendor" in f.get("field_name", "").lower()
                       and f.get("raw_value")), None)
        if not vendor:
            return []
        vendor_name = vendor["raw_value"].strip().lower()
        try:
            # Count recent docs from same vendor
            recent_cutoff = datetime.now() - timedelta(days=90)
            result = await db.execute(
                select(ExtractedField).where(
                    ExtractedField.field_name == vendor["field_name"],
                    ExtractedField.created_at >= recent_cutoff,
                )
            )
            similar = [
                f for f in result.scalars()
                if f.document_id != doc_id and f.raw_value
                and f.raw_value.strip().lower() == vendor_name
            ]
            if len(similar) >= 5:
                anomalies.append({
                    "anomaly_type": "high_vendor_frequency",
                    "severity": "medium",
                    "risk_score": 0.55,
                    "confidence": 0.85,
                    "description": f"Vendor '{vendor['raw_value']}' appears in {len(similar) + 1} documents this quarter.",
                    "evidence": {"vendor": vendor["raw_value"], "count": len(similar) + 1, "window_days": 90},
                    "detection_method": "rule_based",
                })
        except Exception as e:
            log.warning("vendor_frequency_check_failed", error=str(e))
        return anomalies

    async def _amount_outlier_check(self, doc_id, fields, db) -> list[dict]:
        anomalies = []
        total_field = next((f for f in fields if f.get("field_name") == "total_amount"
                            and f.get("normalized_value")), None)
        if not total_field:
            return []
        current_amount = self._parse_amount(total_field["normalized_value"])
        if current_amount is None:
            return []
        try:
            result = await db.execute(
                select(ExtractedField).where(ExtractedField.field_name == "total_amount").limit(100)
            )
            amounts = [
                self._parse_amount(f.normalized_value)
                for f in result.scalars()
                if f.document_id != doc_id and f.normalized_value
            ]
            amounts = [a for a in amounts if a and a > 0]
            if len(amounts) >= 10:
                mean = np.mean(amounts)
                std = np.std(amounts)
                z_score = abs(current_amount - mean) / std if std > 0 else 0
                if z_score > 3.0:
                    anomalies.append({
                        "anomaly_type": "statistical_amount_outlier",
                        "severity": "high" if z_score > 4 else "medium",
                        "risk_score": min(0.95, 0.5 + z_score * 0.1),
                        "confidence": 0.75,
                        "description": f"Amount {current_amount:.2f} is {z_score:.1f} standard deviations from mean ({mean:.2f}).",
                        "evidence": {"amount": current_amount, "mean": round(mean, 2),
                                     "std": round(std, 2), "z_score": round(z_score, 2)},
                        "detection_method": "statistical",
                    })
        except Exception as e:
            log.warning("amount_outlier_check_failed", error=str(e))
        return anomalies

    def _infer_doc_type(self, fields: list[dict]) -> str:
        field_names = {f["field_name"] for f in fields}
        if "invoice_number" in field_names:
            return "invoice"
        if "receipt_number" in field_names:
            return "receipt"
        if "po_number" in field_names:
            return "purchase_order"
        if "account_number" in field_names:
            return "bank_statement"
        if "claimant_name" in field_names or "approver" in field_names:
            return "reimbursement_form"
        return "unknown"

    @staticmethod
    def _parse_amount(value: str | None) -> float | None:
        if not value:
            return None
        try:
            cleaned = re.sub(r"[,$€£₹\s]", "", str(value))
            return float(cleaned)
        except (ValueError, TypeError):
            return None


anomaly_service = AnomalyService()
