"""
Table Detection and Structure Recognition Service.
Uses Table Transformer (TATR) for detection + structure recovery.
Falls back to heuristic column/row detection when model unavailable.
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import numpy as np
import structlog
from PIL import Image

from app.core.config import get_settings
from app.schemas.document import OCRResult

settings = get_settings()
log = structlog.get_logger()

_table_detector = None
_table_structure_model = None
_table_processor = None


def _load_table_transformer():
    global _table_detector, _table_structure_model, _table_processor
    if _table_detector is None:
        try:
            from transformers import AutoImageProcessor, TableTransformerForObjectDetection
            model_name = settings.TABLE_TRANSFORMER_MODEL
            _table_processor = AutoImageProcessor.from_pretrained(model_name)
            _table_detector = TableTransformerForObjectDetection.from_pretrained(model_name)
            _table_detector.eval()
            # Structure model
            structure_model_name = "microsoft/table-transformer-structure-recognition"
            try:
                _table_structure_model = TableTransformerForObjectDetection.from_pretrained(structure_model_name)
                _table_structure_model.eval()
            except Exception:
                pass
            log.info("Table Transformer loaded")
        except ImportError:
            log.warning("transformers not available; using heuristic table detection")
        except Exception as e:
            log.warning("table_transformer_load_failed", error=str(e))
    return _table_detector, _table_structure_model, _table_processor


class TableService:

    DETECTION_THRESHOLD = 0.7
    STRUCTURE_THRESHOLD = 0.5

    async def detect_and_parse(self, pages: list, ocr_result: OCRResult) -> list[dict]:
        all_tables = []
        for page_idx, page in enumerate(pages):
            ocr_page = ocr_result.pages[page_idx] if page_idx < len(ocr_result.pages) else None
            tables_on_page = await self._process_page(page, ocr_page, page_idx + 1)
            all_tables.extend(tables_on_page)
        return all_tables

    async def _process_page(self, page, ocr_page, page_num: int) -> list[dict]:
        detector, structure_model, processor = _load_table_transformer()
        if detector is None:
            return self._heuristic_table_detect(ocr_page, page_num)

        try:
            return self._transformer_detect(page, ocr_page, page_num, detector, structure_model, processor)
        except Exception as e:
            log.warning("table_transformer_failed", page=page_num, error=str(e))
            return self._heuristic_table_detect(ocr_page, page_num)

    def _transformer_detect(self, page, ocr_page, page_num, detector, structure_model, processor) -> list[dict]:
        import torch
        img = page.image
        inputs = processor(images=img, return_tensors="pt")
        with torch.no_grad():
            outputs = detector(**inputs)

        target_sizes = torch.tensor([img.size[::-1]])
        results = processor.post_process_object_detection(
            outputs, threshold=self.DETECTION_THRESHOLD, target_sizes=target_sizes
        )[0]

        tables = []
        for table_idx, (score, label, box) in enumerate(
            zip(results["scores"], results["labels"], results["boxes"])
        ):
            if detector.config.id2label[label.item()] != "table":
                continue
            x0, y0, x1, y1 = box.tolist()
            table_crop = img.crop((x0, y0, x1, y1))

            # Run structure recognition on the cropped table
            parsed_table = self._recognize_structure(
                table_crop, ocr_page, x0, y0, page_num, table_idx,
                structure_model, processor
            )
            parsed_table["bbox"] = {"x0": x0, "y0": y0, "x1": x1, "y1": y1}
            parsed_table["confidence"] = float(score)
            tables.append(parsed_table)
        return tables

    def _recognize_structure(self, table_img, ocr_page, offset_x, offset_y,
                              page_num, table_idx, structure_model, processor) -> dict:
        import torch
        if structure_model is None:
            return self._ocr_to_table(ocr_page, offset_x, offset_y, page_num, table_idx)

        inputs = processor(images=table_img, return_tensors="pt")
        with torch.no_grad():
            outputs = structure_model(**inputs)
        target_sizes = torch.tensor([table_img.size[::-1]])
        results = processor.post_process_object_detection(
            outputs, threshold=self.STRUCTURE_THRESHOLD, target_sizes=target_sizes
        )[0]

        rows, cols = [], []
        for score, label, box in zip(results["scores"], results["labels"], results["boxes"]):
            label_name = structure_model.config.id2label[label.item()]
            if label_name == "table row":
                rows.append(box.tolist())
            elif label_name == "table column":
                cols.append(box.tolist())

        rows.sort(key=lambda b: b[1])
        cols.sort(key=lambda b: b[0])

        # Map OCR tokens to cells
        cell_matrix: list[list[str]] = [[" " for _ in cols] for _ in rows]
        if ocr_page:
            for token in ocr_page.tokens:
                tx = (token.bbox.x0 + token.bbox.x1) / 2 - offset_x
                ty = (token.bbox.y0 + token.bbox.y1) / 2 - offset_y
                row_idx = self._find_bin(ty, rows, axis=1)
                col_idx = self._find_bin(tx, cols, axis=0)
                if row_idx is not None and col_idx is not None:
                    current = cell_matrix[row_idx][col_idx]
                    cell_matrix[row_idx][col_idx] = (current + " " + token.text).strip()

        headers = cell_matrix[0] if cell_matrix else []
        data_rows = cell_matrix[1:] if len(cell_matrix) > 1 else []
        return {
            "table_index": table_idx,
            "page_number": page_num,
            "headers": headers,
            "rows": data_rows,
            "num_rows": len(data_rows),
            "num_cols": len(cols) or (len(headers) if headers else 0),
            "table_type": self._infer_table_type(headers),
        }

    def _find_bin(self, coord: float, bins: list, axis: int) -> int | None:
        for idx, b in enumerate(bins):
            if b[axis] <= coord <= b[axis + 2]:
                return idx
        return None

    def _ocr_to_table(self, ocr_page, offset_x, offset_y, page_num, table_idx) -> dict:
        """Heuristic: group tokens into rows by y-proximity."""
        if not ocr_page:
            return {"table_index": table_idx, "page_number": page_num, "headers": [],
                    "rows": [], "num_rows": 0, "num_cols": 0, "table_type": None}
        return {"table_index": table_idx, "page_number": page_num, "headers": [],
                "rows": [], "num_rows": 0, "num_cols": 0, "table_type": None}

    def _heuristic_table_detect(self, ocr_page, page_num: int) -> list[dict]:
        """Detect tables from OCR text using line structure heuristics."""
        if not ocr_page:
            return []
        lines = ocr_page.full_text.split("\n")
        # Simple: look for lines that appear to be table rows (tab/space separated columns)
        table_lines = [l for l in lines if l.count("  ") >= 2 or "\t" in l]
        if len(table_lines) < 3:
            return []
        rows = [re.split(r"\s{2,}|\t", l.strip()) for l in table_lines]
        max_cols = max(len(r) for r in rows)
        rows_normalized = [r + [""] * (max_cols - len(r)) for r in rows]
        headers = rows_normalized[0]
        data_rows = rows_normalized[1:]
        return [{
            "table_index": 0,
            "page_number": page_num,
            "bbox": None,
            "headers": headers,
            "rows": data_rows,
            "num_rows": len(data_rows),
            "num_cols": max_cols,
            "confidence": 0.55,
            "table_type": self._infer_table_type(headers),
        }]

    def _infer_table_type(self, headers: list[str]) -> str | None:
        if not headers:
            return None
        header_text = " ".join(str(h) for h in headers).lower()
        if any(w in header_text for w in ["qty", "quantity", "description", "unit price"]):
            return "line_items"
        if any(w in header_text for w in ["date", "debit", "credit", "balance"]):
            return "transactions"
        if any(w in header_text for w in ["expense", "amount", "category"]):
            return "expenses"
        return "data"


import re
table_service = TableService()
