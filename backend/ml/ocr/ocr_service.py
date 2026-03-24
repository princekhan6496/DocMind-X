"""
DocMind-X OCR Service
Modular OCR layer supporting PaddleOCR and docTR backends.
Returns token text, bounding boxes, confidence scores, and page-level layout data.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np
from loguru import logger
from PIL import Image

from app.core.config import settings


# ── Data Structures ────────────────────────────────────────────────────────────

@dataclass
class OCRToken:
    text: str
    bbox: List[float]     # [x0, y0, x1, y1] normalized 0-1
    confidence: float
    line_id: int = -1
    block_id: int = -1


@dataclass
class OCRPage:
    page_number: int
    width: int
    height: int
    tokens: List[OCRToken] = field(default_factory=list)
    full_text: str = ""
    mean_confidence: float = 0.0
    latency_ms: int = 0

    def to_dict(self) -> dict:
        return {
            "page_number": self.page_number,
            "width": self.width,
            "height": self.height,
            "tokens": [
                {
                    "text": t.text,
                    "bbox": t.bbox,
                    "confidence": t.confidence,
                    "line_id": t.line_id,
                    "block_id": t.block_id,
                }
                for t in self.tokens
            ],
            "full_text": self.full_text,
            "mean_confidence": self.mean_confidence,
            "latency_ms": self.latency_ms,
        }


@dataclass
class OCRResult:
    document_id: str
    pages: List[OCRPage] = field(default_factory=list)
    total_latency_ms: int = 0
    backend: str = ""

    @property
    def full_text(self) -> str:
        return "\n\n".join(p.full_text for p in self.pages)

    @property
    def all_tokens(self) -> List[OCRToken]:
        return [t for p in self.pages for t in p.tokens]


# ── Abstract Base ─────────────────────────────────────────────────────────────

class OCRBackend(ABC):
    name: str = "base"

    @abstractmethod
    def run_page(self, image: np.ndarray, page_number: int) -> OCRPage:
        ...

    def run_document(self, images: List[np.ndarray], document_id: str) -> OCRResult:
        t0 = time.perf_counter()
        pages = []
        for i, img in enumerate(images):
            page = self.run_page(img, page_number=i + 1)
            pages.append(page)
        total_ms = int((time.perf_counter() - t0) * 1000)
        return OCRResult(document_id=document_id, pages=pages, total_latency_ms=total_ms, backend=self.name)

    @staticmethod
    def _normalize_bbox(bbox_abs: List[float], width: int, height: int) -> List[float]:
        """Normalize absolute pixel bbox to [0,1] range."""
        x0, y0, x1, y1 = bbox_abs
        return [
            round(x0 / width, 4),
            round(y0 / height, 4),
            round(x1 / width, 4),
            round(y1 / height, 4),
        ]


# ── PaddleOCR Backend ─────────────────────────────────────────────────────────

class PaddleOCRBackend(OCRBackend):
    name = "paddleocr"

    def __init__(self):
        try:
            from paddleocr import PaddleOCR
            self._ocr = PaddleOCR(
                use_angle_cls=True,
                lang=settings.OCR_LANG,
                use_gpu=settings.ML_DEVICE == "cuda",
                show_log=False,
            )
            logger.info("PaddleOCR backend initialized.")
        except ImportError:
            logger.error("PaddleOCR not installed. Run: pip install paddleocr paddlepaddle")
            raise

    def run_page(self, image: np.ndarray, page_number: int) -> OCRPage:
        t0 = time.perf_counter()
        h, w = image.shape[:2]
        result = self._ocr.ocr(image, cls=True)
        tokens: List[OCRToken] = []
        lines_text = []

        if result and result[0]:
            for line_id, line in enumerate(result[0]):
                # PaddleOCR returns: [[poly_pts], (text, conf)]
                poly, (text, conf) = line
                # Convert polygon to axis-aligned bbox
                xs = [p[0] for p in poly]
                ys = [p[1] for p in poly]
                bbox_abs = [min(xs), min(ys), max(xs), max(ys)]
                bbox_norm = self._normalize_bbox(bbox_abs, w, h)
                tokens.append(OCRToken(
                    text=text.strip(),
                    bbox=bbox_norm,
                    confidence=float(conf),
                    line_id=line_id,
                ))
                lines_text.append(text.strip())

        mean_conf = float(np.mean([t.confidence for t in tokens])) if tokens else 0.0
        latency_ms = int((time.perf_counter() - t0) * 1000)

        return OCRPage(
            page_number=page_number,
            width=w,
            height=h,
            tokens=tokens,
            full_text=" ".join(lines_text),
            mean_confidence=mean_conf,
            latency_ms=latency_ms,
        )


# ── docTR Backend ─────────────────────────────────────────────────────────────

class DocTRBackend(OCRBackend):
    name = "doctr"

    def __init__(self):
        try:
            from doctr.io import DocumentFile
            from doctr.models import ocr_predictor
            self._model = ocr_predictor(pretrained=True)
            self._DocumentFile = DocumentFile
            logger.info("docTR backend initialized.")
        except ImportError:
            logger.error("docTR not installed. Run: pip install 'doctr[torch]'")
            raise

    def run_page(self, image: np.ndarray, page_number: int) -> OCRPage:
        t0 = time.perf_counter()
        h, w = image.shape[:2]

        doc = self._DocumentFile.from_images([image])
        result = self._model(doc)
        tokens: List[OCRToken] = []
        all_text = []

        for block_id, block in enumerate(result.pages[0].blocks):
            for line_id, line in enumerate(block.lines):
                for word in line.words:
                    # docTR geometry: ((x_min, y_min), (x_max, y_max)) normalized
                    (x0, y0), (x1, y1) = word.geometry
                    tokens.append(OCRToken(
                        text=word.value,
                        bbox=[round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)],
                        confidence=float(word.confidence),
                        line_id=line_id,
                        block_id=block_id,
                    ))
                    all_text.append(word.value)

        mean_conf = float(np.mean([t.confidence for t in tokens])) if tokens else 0.0
        latency_ms = int((time.perf_counter() - t0) * 1000)

        return OCRPage(
            page_number=page_number,
            width=w,
            height=h,
            tokens=tokens,
            full_text=" ".join(all_text),
            mean_confidence=mean_conf,
            latency_ms=latency_ms,
        )


# ── Factory ───────────────────────────────────────────────────────────────────

_backend_instance: Optional[OCRBackend] = None


def get_ocr_backend() -> OCRBackend:
    global _backend_instance
    if _backend_instance is None:
        backend_name = settings.OCR_BACKEND.lower()
        if backend_name == "paddleocr":
            _backend_instance = PaddleOCRBackend()
        elif backend_name == "doctr":
            _backend_instance = DocTRBackend()
        else:
            raise ValueError(f"Unknown OCR backend: {backend_name}. Choose paddleocr or doctr.")
    return _backend_instance


# ── OCR Service ───────────────────────────────────────────────────────────────

class OCRService:
    """
    High-level OCR service that handles document loading, page rendering,
    and dispatches to the configured OCR backend.
    """

    def __init__(self):
        self.backend = get_ocr_backend()

    async def process_document(
        self,
        file_path: str,
        document_id: str,
        dpi: int = 200,
    ) -> OCRResult:
        """
        Main entry point: accepts a path to a PDF or image file.
        Returns structured OCRResult with all pages.
        """
        path = Path(file_path)
        ext = path.suffix.lower()

        if ext == ".pdf":
            images = self._render_pdf(str(path), dpi=dpi)
        elif ext in {".png", ".jpg", ".jpeg", ".tiff", ".bmp", ".webp"}:
            images = [self._load_image(str(path))]
        else:
            raise ValueError(f"Unsupported file type: {ext}")

        logger.info(f"Running OCR on {document_id}: {len(images)} pages, backend={self.backend.name}")
        return self.backend.run_document(images, document_id=document_id)

    @staticmethod
    def _render_pdf(pdf_path: str, dpi: int = 200) -> List[np.ndarray]:
        """Render PDF pages to numpy arrays."""
        try:
            from pdf2image import convert_from_path
            pil_images = convert_from_path(pdf_path, dpi=dpi, fmt="RGB")
            return [np.array(img) for img in pil_images]
        except Exception as e:
            logger.error(f"PDF rendering failed: {e}")
            raise

    @staticmethod
    def _load_image(image_path: str) -> np.ndarray:
        """Load image file to numpy array."""
        img = Image.open(image_path).convert("RGB")
        return np.array(img)

    def estimate_scan_quality(self, page: OCRPage) -> float:
        """
        Heuristic scan quality score 0-1 based on OCR confidence distribution.
        Used to route low-quality scans through enhanced preprocessing.
        """
        if not page.tokens:
            return 0.0
        confidences = [t.confidence for t in page.tokens]
        mean_conf = np.mean(confidences)
        pct_low = np.mean([c < 0.5 for c in confidences])
        quality = mean_conf * (1 - pct_low)
        return round(float(quality), 4)
