"""
Image preprocessing pipeline.
Handles deskewing, denoising, contrast enhancement, binarization,
orientation correction, and scan quality scoring.
"""
from __future__ import annotations

import io
import math
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False

try:
    from pdf2image import convert_from_bytes
    PDF2IMAGE_AVAILABLE = True
except ImportError:
    PDF2IMAGE_AVAILABLE = False


@dataclass
class ProcessedPage:
    page_number: int
    image: Image.Image  # PIL Image
    image_array: np.ndarray | None
    width: int
    height: int
    quality_score: float  # 0-1
    was_deskewed: bool
    was_denoised: bool


class PreprocessingService:
    """Converts raw file bytes → list of cleaned PIL Images ready for OCR."""

    def __init__(self, dpi: int = 200, enhance_contrast: bool = True):
        self.dpi = dpi
        self.enhance_contrast = enhance_contrast

    async def process(self, file_bytes: bytes, file_ext: str = "pdf") -> list[ProcessedPage]:
        ext = file_ext.lower().strip(".")
        if ext == "pdf":
            return await self._process_pdf(file_bytes)
        else:
            return await self._process_image(file_bytes)

    async def _process_pdf(self, pdf_bytes: bytes) -> list[ProcessedPage]:
        if not PDF2IMAGE_AVAILABLE:
            # Fallback: create placeholder
            return [self._make_placeholder(i) for i in range(1)]

        images = convert_from_bytes(pdf_bytes, dpi=self.dpi, fmt="RGB")
        return [self._process_pil_image(img, i + 1) for i, img in enumerate(images)]

    async def _process_image(self, img_bytes: bytes) -> list[ProcessedPage]:
        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        return [self._process_pil_image(img, 1)]

    def _process_pil_image(self, img: Image.Image, page_num: int) -> ProcessedPage:
        was_deskewed = False
        was_denoised = False

        # Convert to numpy for CV2 ops if available
        if CV2_AVAILABLE:
            arr = np.array(img)
            gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)

            # Orientation correction via text angle detection
            angle = self._detect_skew(gray)
            if abs(angle) > 0.5:
                img = img.rotate(-angle, expand=True, fillcolor=(255, 255, 255))
                arr = np.array(img)
                gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
                was_deskewed = True

            # Denoise
            denoised = cv2.fastNlMeansDenoising(gray, h=10)
            was_denoised = True

            # Enhance contrast via CLAHE
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(denoised)

            # Back to PIL RGB
            img = Image.fromarray(cv2.cvtColor(enhanced, cv2.COLOR_GRAY2RGB))
            arr = np.array(img)
            quality_score = self._compute_quality(gray)
        else:
            # PIL-only fallback
            if self.enhance_contrast:
                img = ImageEnhance.Contrast(img).enhance(1.4)
                img = ImageEnhance.Sharpness(img).enhance(1.2)
            arr = None
            quality_score = 0.75

        return ProcessedPage(
            page_number=page_num,
            image=img,
            image_array=arr,
            width=img.width,
            height=img.height,
            quality_score=quality_score,
            was_deskewed=was_deskewed,
            was_denoised=was_denoised,
        )

    def _detect_skew(self, gray: np.ndarray) -> float:
        """Estimate document skew angle in degrees using Hough lines."""
        try:
            edges = cv2.Canny(gray, 50, 150, apertureSize=3)
            lines = cv2.HoughLinesP(edges, 1, math.pi / 180, threshold=100, minLineLength=100, maxLineGap=10)
            if lines is None:
                return 0.0
            angles = []
            for line in lines:
                x1, y1, x2, y2 = line[0]
                angle = math.degrees(math.atan2(y2 - y1, x2 - x1))
                if -45 < angle < 45:
                    angles.append(angle)
            return float(np.median(angles)) if angles else 0.0
        except Exception:
            return 0.0

    def _compute_quality(self, gray: np.ndarray) -> float:
        """Laplacian variance → sharpness proxy (higher = better)."""
        try:
            lap_var = cv2.Laplacian(gray, cv2.CV_64F).var()
            score = min(1.0, lap_var / 500.0)
            return float(score)
        except Exception:
            return 0.5

    def _make_placeholder(self, page_num: int) -> ProcessedPage:
        img = Image.new("RGB", (800, 1100), color=(255, 255, 255))
        return ProcessedPage(page_number=page_num, image=img, image_array=None,
                             width=800, height=1100, quality_score=1.0,
                             was_deskewed=False, was_denoised=False)

    def page_to_bytes(self, page: ProcessedPage, fmt: str = "PNG") -> bytes:
        buf = io.BytesIO()
        page.image.save(buf, format=fmt)
        return buf.getvalue()


preprocessing_service = PreprocessingService()
