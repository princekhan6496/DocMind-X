"""
Cross-Document Linking and Reasoning Service.
Links related documents (invoice↔PO, receipt↔claim) and detects mismatches.
"""
from __future__ import annotations

import re
import uuid
from typing import Any

import numpy as np
import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import CrossDocLink, Document, ExtractedField
from app.schemas.document import CrossDocLinkSchema

settings_log = structlog.get_logger()


class CrossDocService:

    async def find_links(self, doc_id: uuid.UUID, db: AsyncSession) -> list[dict]:
        """Find all documents that might be related to this one."""
        # Get current doc's fields
        result = await db.execute(
            select(ExtractedField).where(ExtractedField.document_id == doc_id)
        )
        current_fields = {f.field_name: f for f in result.scalars()}

        # Get all other docs' fields
        result = await db.execute(
            select(Document, ExtractedField)
            .join(ExtractedField, Document.id == ExtractedField.document_id)
            .where(Document.id != doc_id, Document.is_archived == False)
        )
        candidate_groups: dict[uuid.UUID, dict] = {}
        for doc, field in result:
            if doc.id not in candidate_groups:
                candidate_groups[doc.id] = {"doc": doc, "fields": {}}
            candidate_groups[doc.id]["fields"][field.field_name] = field

        links = []
        for cand_id, data in candidate_groups.items():
            link = self._evaluate_link(doc_id, cand_id, current_fields, data["fields"], data["doc"])
            if link:
                links.append(link)
                # Persist link
                await self._persist_link(db, link)

        await db.flush()
        return links

    def _evaluate_link(
        self,
        source_id: uuid.UUID,
        target_id: uuid.UUID,
        source_fields: dict,
        target_fields: dict,
        target_doc: Document,
    ) -> dict | None:
        """Evaluate link type and strength between two documents."""

        # Invoice ↔ Purchase Order matching
        if self._has_field(source_fields, "invoice_number") and self._has_field(target_fields, "po_number"):
            link_type = "invoice_po_potential"
            match_evidence, mismatches = self._compare_amounts_and_vendors(source_fields, target_fields)
            score = 0.6 + (0.2 if match_evidence.get("vendor_match") else 0)
            return self._make_link(source_id, target_id, link_type, score, match_evidence, mismatches)

        if self._has_field(source_fields, "po_number") and self._has_field(target_fields, "invoice_number"):
            link_type = "po_invoice_potential"
            match_evidence, mismatches = self._compare_amounts_and_vendors(source_fields, target_fields)
            score = 0.6 + (0.2 if match_evidence.get("vendor_match") else 0)
            return self._make_link(source_id, target_id, link_type, score, match_evidence, mismatches)

        # Receipt ↔ Reimbursement claim
        if (self._has_field(source_fields, "receipt_number") and
                self._has_field(target_fields, "claimant_name")):
            match_evidence, mismatches = self._compare_amounts_and_vendors(source_fields, target_fields)
            return self._make_link(source_id, target_id, "receipt_claim_match",
                                   0.75, match_evidence, mismatches)

        # Vendor repeat (same vendor in both)
        src_vendor = self._get_value(source_fields, "vendor_name")
        tgt_vendor = self._get_value(target_fields, "vendor_name")
        if src_vendor and tgt_vendor and src_vendor.lower() == tgt_vendor.lower():
            match_evidence, mismatches = self._compare_amounts_and_vendors(source_fields, target_fields)
            match_evidence["vendor_name"] = src_vendor
            return self._make_link(source_id, target_id, "same_vendor",
                                   0.8, match_evidence, mismatches)

        # Near duplicate: same vendor + similar amount + close date
        score = self._near_duplicate_score(source_fields, target_fields)
        if score > 0.85:
            return self._make_link(source_id, target_id, "near_duplicate",
                                   score, {"near_duplicate": True}, {})

        return None

    def _compare_amounts_and_vendors(self, src: dict, tgt: dict) -> tuple[dict, dict]:
        match_evidence = {}
        mismatches = {}

        src_total = self._parse_amount(self._get_value(src, "total_amount"))
        tgt_total = self._parse_amount(self._get_value(tgt, "total_amount"))
        if src_total and tgt_total:
            match_evidence["source_total"] = src_total
            match_evidence["target_total"] = tgt_total
            if abs(src_total - tgt_total) > 0.05:
                mismatches["total_mismatch"] = {
                    "source": src_total, "target": tgt_total,
                    "difference": round(abs(src_total - tgt_total), 2),
                }
            else:
                match_evidence["total_match"] = True

        src_vendor = self._get_value(src, "vendor_name")
        tgt_vendor = self._get_value(tgt, "vendor_name")
        if src_vendor and tgt_vendor:
            if src_vendor.lower() == tgt_vendor.lower():
                match_evidence["vendor_match"] = True
            else:
                mismatches["vendor_mismatch"] = {"source": src_vendor, "target": tgt_vendor}

        return match_evidence, mismatches

    def _near_duplicate_score(self, src: dict, tgt: dict) -> float:
        score = 0.0
        checks = 0

        for field in ["vendor_name", "total_amount", "invoice_number"]:
            sv = self._get_value(src, field)
            tv = self._get_value(tgt, field)
            if sv and tv:
                checks += 1
                if sv.lower() == tv.lower():
                    score += 1.0

        if checks == 0:
            return 0.0
        return score / checks

    def _make_link(self, source_id, target_id, link_type, score, evidence, mismatches) -> dict:
        return {
            "source_doc_id": source_id,
            "target_doc_id": target_id,
            "link_type": link_type,
            "similarity_score": round(score, 3),
            "match_evidence": evidence,
            "mismatch_details": mismatches if mismatches else None,
        }

    async def _persist_link(self, db: AsyncSession, link: dict) -> None:
        # Avoid duplicate links
        existing = await db.execute(
            select(CrossDocLink).where(
                CrossDocLink.source_doc_id == link["source_doc_id"],
                CrossDocLink.target_doc_id == link["target_doc_id"],
                CrossDocLink.link_type == link["link_type"],
            )
        )
        if not existing.scalar_one_or_none():
            db.add(CrossDocLink(**link))

    @staticmethod
    def _has_field(fields: dict, name: str) -> bool:
        f = fields.get(name)
        return f is not None and bool(f.raw_value or (isinstance(f, dict) and f.get("raw_value")))

    @staticmethod
    def _get_value(fields: dict, name: str) -> str | None:
        f = fields.get(name)
        if f is None:
            return None
        if isinstance(f, dict):
            return f.get("normalized_value") or f.get("raw_value")
        return f.normalized_value or f.raw_value

    @staticmethod
    def _parse_amount(val: str | None) -> float | None:
        if not val:
            return None
        try:
            return float(re.sub(r"[,$€£₹\s]", "", val))
        except (ValueError, TypeError):
            return None


cross_doc_service = CrossDocService()
