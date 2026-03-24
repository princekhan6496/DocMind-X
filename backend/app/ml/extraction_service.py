"""
Key-Value Extraction Service.
Three approaches:
  1. Rule/NER baseline
  2. LayoutLMv3 token classification (primary)
  3. Donut end-to-end (optional research track)
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

import numpy as np
import structlog

from app.core.config import get_settings
from app.schemas.document import OCRResult

settings = get_settings()
log = structlog.get_logger()

# Fields to extract per document type
FIELD_SCHEMA: dict[str, list[str]] = {
    "invoice": ["invoice_number", "vendor_name", "customer_name", "date", "due_date",
                "subtotal", "tax_amount", "total_amount", "payment_method", "address"],
    "receipt": ["receipt_number", "vendor_name", "date", "subtotal", "tax_amount",
                "total_amount", "payment_method"],
    "purchase_order": ["po_number", "vendor_name", "customer_name", "date",
                       "total_amount", "reference_number", "address"],
    "bank_statement": ["account_number", "account_holder", "date", "opening_balance",
                       "closing_balance", "bank_name"],
    "reimbursement_form": ["claimant_name", "date", "total_amount", "approver",
                           "reference_number", "description"],
    "salary_slip": ["employee_name", "employee_id", "date", "gross_pay",
                    "net_pay", "deductions", "employer_name"],
    "default": ["date", "total_amount", "reference_number", "vendor_name", "address"],
}

# Regex patterns for normalization
PATTERNS = {
    "amount": re.compile(r"[\$€£₹]?\s*\d{1,3}(?:[,\s]\d{3})*(?:\.\d{2})?"),
    "date": re.compile(
        r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}[/-]\d{1,2}[/-]\d{1,2}|"
        r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4})\b",
        re.IGNORECASE,
    ),
    "invoice_number": re.compile(r"(?:invoice|inv|bill)\s*#?\s*:?\s*([A-Z0-9\-]+)", re.IGNORECASE),
    "po_number": re.compile(r"(?:purchase order|p\.?o\.?)\s*#?\s*:?\s*([A-Z0-9\-]+)", re.IGNORECASE),
    "email": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"),
    "phone": re.compile(r"(?:\+?\d[\d\s\-\(\)]{8,14}\d)"),
}

_layoutlm_model = None
_layoutlm_processor = None
_donut_model = None
_donut_processor = None


def _load_layoutlm_extraction():
    global _layoutlm_model, _layoutlm_processor
    if _layoutlm_model is None:
        try:
            from pathlib import Path
            from transformers import LayoutLMv3ForTokenClassification, LayoutLMv3Processor
            model_path = Path(settings.ML_MODELS_DIR) / "layoutlmv3_extraction"
            if model_path.exists():
                _layoutlm_processor = LayoutLMv3Processor.from_pretrained(str(model_path))
                _layoutlm_model = LayoutLMv3ForTokenClassification.from_pretrained(str(model_path))
                _layoutlm_model.eval()
                log.info("LayoutLMv3 extraction model loaded")
        except ImportError:
            pass
    return _layoutlm_model, _layoutlm_processor


def _load_donut():
    global _donut_model, _donut_processor
    if not settings.ENABLE_DONUT_PIPELINE:
        return None, None
    if _donut_model is None:
        try:
            from pathlib import Path
            from transformers import DonutProcessor, VisionEncoderDecoderModel
            model_path = Path(settings.ML_MODELS_DIR) / "donut_extraction"
            if model_path.exists():
                _donut_processor = DonutProcessor.from_pretrained(str(model_path))
                _donut_model = VisionEncoderDecoderModel.from_pretrained(str(model_path))
                _donut_model.eval()
        except ImportError:
            pass
    return _donut_model, _donut_processor


class ExtractionService:

    async def extract(
        self, ocr_result: OCRResult, pages: list, doc_type: str
    ) -> list[dict]:
        target_fields = FIELD_SCHEMA.get(doc_type, FIELD_SCHEMA["default"])

        # Try LayoutLMv3 first
        model, processor = _load_layoutlm_extraction()
        if model is not None:
            try:
                return self._extract_layoutlm(ocr_result, pages, target_fields, model, processor)
            except Exception as e:
                log.warning("layoutlm_extract_failed", error=str(e))

        # Fallback: rule-based NER
        return self._extract_rules(ocr_result, target_fields)

    def _extract_layoutlm(self, ocr_result, pages, target_fields, model, processor) -> list[dict]:
        import torch
        results = []
        page0 = pages[0] if pages else None
        ocr_page = ocr_result.pages[0] if ocr_result.pages else None
        if not ocr_page or not page0:
            return self._extract_rules(ocr_result, target_fields)

        words = [t.text for t in ocr_page.tokens[:512]]
        bboxes = [
            [int(t.bbox.x0 * 1000 / page0.width), int(t.bbox.y0 * 1000 / page0.height),
             int(t.bbox.x1 * 1000 / page0.width), int(t.bbox.y1 * 1000 / page0.height)]
            for t in ocr_page.tokens[:512]
        ]
        if not words:
            return self._extract_rules(ocr_result, target_fields)

        encoding = processor(
            page0.image, words, boxes=bboxes,
            return_tensors="pt", truncation=True, max_length=512,
        )
        with torch.no_grad():
            outputs = model(**encoding)

        predictions = outputs.logits.argmax(-1).squeeze().tolist()
        id2label = model.config.id2label
        token_boxes = encoding["bbox"].squeeze().tolist()

        # Group consecutive tokens with same label
        field_groups: dict[str, list] = {}
        for idx, (pred, word, box) in enumerate(zip(predictions, words, bboxes)):
            label = id2label.get(pred, "O")
            if label != "O" and not label.startswith("B-") and not label.startswith("I-"):
                continue
            if label.startswith(("B-", "I-")):
                field_name = label[2:].lower()
                if field_name not in field_groups:
                    field_groups[field_name] = []
                field_groups[field_name].append({"word": word, "box": box, "conf": 0.9})

        for field_name, tokens in field_groups.items():
            raw_value = " ".join(t["word"] for t in tokens)
            first_token = ocr_page.tokens[min(len(tokens) - 1, len(ocr_page.tokens) - 1)]
            results.append({
                "field_name": field_name,
                "raw_value": raw_value,
                "normalized_value": self._normalize(field_name, raw_value),
                "confidence": 0.88,
                "source_page": 1,
                "source_bbox": {"x0": tokens[0]["box"][0], "y0": tokens[0]["box"][1],
                                "x1": tokens[-1]["box"][2], "y1": tokens[-1]["box"][3]},
                "extraction_method": "layoutlmv3",
            })
        return results

    def _extract_rules(self, ocr_result: OCRResult, target_fields: list[str]) -> list[dict]:
        """Rule-based extraction using regex patterns + contextual heuristics."""
        results = []
        full_text = "\n".join(p.full_text for p in ocr_result.pages[:3])
        lines = full_text.split("\n")

        for field in target_fields:
            value, confidence, bbox_hint = self._extract_field_rule(field, full_text, lines)
            if value:
                results.append({
                    "field_name": field,
                    "raw_value": value,
                    "normalized_value": self._normalize(field, value),
                    "confidence": confidence,
                    "source_page": 1,
                    "source_bbox": None,
                    "extraction_method": "rule_based",
                })
        return results

    def _extract_field_rule(self, field: str, text: str, lines: list[str]) -> tuple:
        """Extract a single field with contextual rules."""
        patterns_map = {
            "invoice_number": (PATTERNS["invoice_number"], 0.82),
            "po_number": (PATTERNS["po_number"], 0.82),
            "date": (PATTERNS["date"], 0.75),
            "email": (PATTERNS["email"], 0.92),
            "phone": (PATTERNS["phone"], 0.85),
        }
        amount_fields = {"subtotal", "tax_amount", "total_amount", "gross_pay", "net_pay",
                         "opening_balance", "closing_balance", "deductions"}

        if field in patterns_map:
            pat, base_conf = patterns_map[field]
            m = pat.search(text)
            if m:
                return m.group(1) if m.lastindex else m.group(), base_conf, None

        if "amount" in field or field in amount_fields:
            # Find amounts near field-related keywords
            keyword = field.replace("_", " ")
            for line in lines:
                if keyword.lower() in line.lower():
                    amount_m = PATTERNS["amount"].search(line)
                    if amount_m:
                        return amount_m.group().strip(), 0.78, None
            # Fallback: find largest amount
            amounts = PATTERNS["amount"].findall(text)
            if amounts:
                return amounts[-1], 0.55, None

        if "name" in field or "vendor" in field or "customer" in field:
            # First non-empty line after keyword
            keyword = field.replace("_", " ").replace("name", "").strip()
            for i, line in enumerate(lines):
                if keyword.lower() in line.lower() and i + 1 < len(lines):
                    next_line = lines[i + 1].strip()
                    if next_line and len(next_line) > 2:
                        return next_line, 0.65, None

        return None, 0.0, None

    def _normalize(self, field: str, value: str) -> str:
        """Normalize extracted values to consistent formats."""
        if not value:
            return value
        amount_fields = {"subtotal", "tax_amount", "total_amount", "gross_pay", "net_pay",
                         "opening_balance", "closing_balance"}
        if any(kw in field for kw in ["amount", "total", "pay", "balance"]):
            cleaned = re.sub(r"[,$€£₹\s]", "", value)
            try:
                return f"{float(cleaned):.2f}"
            except ValueError:
                return value
        if "date" in field:
            try:
                for fmt in ("%m/%d/%Y", "%d/%m/%Y", "%Y-%m-%d", "%B %d, %Y", "%b %d, %Y"):
                    try:
                        dt = datetime.strptime(value.strip(), fmt)
                        return dt.strftime("%Y-%m-%d")
                    except ValueError:
                        continue
            except Exception:
                pass
        return value.strip()

    async def extract_donut(self, ocr_result: OCRResult, pages: list, doc_type: str) -> list[dict]:
        """Optional Donut end-to-end extraction (no OCR needed)."""
        model, processor = _load_donut()
        if model is None:
            return await self.extract(ocr_result, pages, doc_type)
        try:
            import torch
            page_img = pages[0].image
            task_prompt = f"<s_{doc_type}>"
            decoder_input_ids = processor.tokenizer(
                task_prompt, add_special_tokens=False, return_tensors="pt"
            ).input_ids
            pixel_values = processor(page_img, return_tensors="pt").pixel_values
            with torch.no_grad():
                outputs = model.generate(
                    pixel_values,
                    decoder_input_ids=decoder_input_ids,
                    max_length=model.decoder.config.max_position_embeddings,
                    early_stopping=True, pad_token_id=processor.tokenizer.pad_token_id,
                    eos_token_id=processor.tokenizer.eos_token_id,
                    use_cache=True, num_beams=1, bad_words_ids=[[processor.tokenizer.unk_token_id]],
                    return_dict_in_generate=True,
                )
            sequence = processor.batch_decode(outputs.sequences)[0]
            sequence = sequence.replace(processor.tokenizer.eos_token, "").replace(
                processor.tokenizer.pad_token, ""
            )
            parsed = processor.token2json(sequence)
            return [
                {"field_name": k, "raw_value": str(v), "normalized_value": self._normalize(k, str(v)),
                 "confidence": 0.88, "source_page": 1, "source_bbox": None,
                 "extraction_method": "donut"}
                for k, v in parsed.items() if v
            ]
        except Exception as e:
            log.warning("donut_extract_failed", error=str(e))
            return await self.extract(ocr_result, pages, doc_type)


extraction_service = ExtractionService()
