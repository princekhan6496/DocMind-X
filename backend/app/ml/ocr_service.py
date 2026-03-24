"""
OCR Service — PaddleOCR (default) or docTR backend.
Returns structured OCRResult with tokens, bboxes, and confidence per page.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field

import numpy as np
import structlog
from PIL import Image

from app.core.config import get_settings
from app.ml.preprocessing_service import ProcessedPage
from app.schemas.document import BoundingBox, OCRPageResult, OCRResult, OCRToken

settings = get_settings()
log = structlog.get_logger()

_paddle_ocr = None
_doctr_model = None


def _get_paddle():
    global _paddle_ocr
    if _paddle_ocr is None:
        try:
            from paddleocr import PaddleOCR
            langs = settings.OCR_LANGUAGES
            _paddle_ocr = PaddleOCR(use_angle_cls=True, lang=langs, show_log=False)
        except ImportError:
            log.warning("PaddleOCR not installed, using mock OCR")
    return _paddle_ocr


def _get_doctr():
    global _doctr_model
    if _doctr_model is None:
        try:
            from doctr.models import ocr_predictor
            _doctr_model = ocr_predictor(pretrained=True)
        except ImportError:
            log.warning("docTR not installed, using mock OCR")
    return _doctr_model


class OCRService:
    """Runs OCR on preprocessed pages and returns structured results."""

    def __init__(self):
        self.engine = settings.OCR_ENGINE

    async def run(self, pages: list[ProcessedPage]) -> OCRResult:
        ocr_pages = []
        for page in pages:
            if self.engine == "paddleocr":
                page_result = self._run_paddle(page)
            elif self.engine == "doctr":
                page_result = self._run_doctr(page)
            else:
                page_result = self._mock_ocr(page)
            ocr_pages.append(page_result)

        total_tokens = sum(len(p.tokens) for p in ocr_pages)
        avg_conf = (
            sum(p.ocr_confidence for p in ocr_pages) / len(ocr_pages)
            if ocr_pages else 0.0
        )
        return OCRResult(
            document_id=None,  # type: ignore[arg-type]  # set by caller
            engine=self.engine,
            pages=ocr_pages,
            total_tokens=total_tokens,
            avg_confidence=avg_conf,
        )

    def _run_paddle(self, page: ProcessedPage) -> OCRPageResult:
        ocr = _get_paddle()
        if ocr is None:
            return self._mock_ocr(page)
        try:
            img_array = np.array(page.image)
            result = ocr.ocr(img_array, cls=True)
            tokens: list[OCRToken] = []
            lines = result[0] if result else []
            for line_id, line in enumerate(lines or []):
                bbox_pts, (text, conf) = line
                x_coords = [p[0] for p in bbox_pts]
                y_coords = [p[1] for p in bbox_pts]
                bbox = BoundingBox(
                    x0=min(x_coords), y0=min(y_coords),
                    x1=max(x_coords), y1=max(y_coords),
                    page=page.page_number,
                )
                tokens.append(OCRToken(text=text, bbox=bbox, confidence=float(conf), line_id=line_id))

            full_text = " ".join(t.text for t in tokens)
            avg_conf = float(np.mean([t.confidence for t in tokens])) if tokens else 0.0
            return OCRPageResult(
                page_number=page.page_number,
                width=page.width, height=page.height,
                tokens=tokens, full_text=full_text, ocr_confidence=avg_conf,
            )
        except Exception as e:
            log.warning("paddle_ocr_failed", error=str(e))
            return self._mock_ocr(page)

    def _run_doctr(self, page: ProcessedPage) -> OCRPageResult:
        model = _get_doctr()
        if model is None:
            return self._mock_ocr(page)
        try:
            from doctr.io import DocumentFile
            buf = io.BytesIO()
            page.image.save(buf, format="PNG")
            buf.seek(0)
            doc = DocumentFile.from_images([buf.getvalue()])
            result = model(doc)
            tokens: list[OCRToken] = []
            page_data = result.pages[0] if result.pages else None
            if page_data:
                for block in page_data.blocks:
                    for line in block.lines:
                        for word in line.words:
                            geo = word.geometry
                            bbox = BoundingBox(
                                x0=geo[0][0] * page.width,
                                y0=geo[0][1] * page.height,
                                x1=geo[1][0] * page.width,
                                y1=geo[1][1] * page.height,
                                page=page.page_number,
                            )
                            tokens.append(OCRToken(
                                text=word.value, bbox=bbox,
                                confidence=float(word.confidence),
                            ))
            full_text = " ".join(t.text for t in tokens)
            avg_conf = float(np.mean([t.confidence for t in tokens])) if tokens else 0.0
            return OCRPageResult(
                page_number=page.page_number,
                width=page.width, height=page.height,
                tokens=tokens, full_text=full_text, ocr_confidence=avg_conf,
            )
        except Exception as e:
            log.warning("doctr_ocr_failed", error=str(e))
            return self._mock_ocr(page)

    def _mock_ocr(self, page: ProcessedPage) -> OCRPageResult:
        """Fallback OCR when no engine is available — returns empty result."""
        return OCRPageResult(
            page_number=page.page_number,
            width=page.width, height=page.height,
            tokens=[], full_text="[OCR engine not available]",
            ocr_confidence=0.0,
        )


ocr_service = OCRService()
