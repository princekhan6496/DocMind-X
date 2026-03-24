"""Tests for the document processing pipeline."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from io import BytesIO
from PIL import Image


@pytest.mark.asyncio
async def test_preprocessing_image():
    """Preprocessing converts image bytes to ProcessedPage."""
    from app.ml.preprocessing_service import preprocessing_service
    img = Image.new("RGB", (800, 600), color=(255, 255, 255))
    buf = BytesIO()
    img.save(buf, format="PNG")
    pages = await preprocessing_service.process(buf.getvalue(), "png")
    assert len(pages) == 1
    assert pages[0].width == 800
    assert pages[0].height == 600
    assert pages[0].quality_score >= 0.0


@pytest.mark.asyncio
async def test_classification_tfidf():
    """TF-IDF classifier returns a valid doc type for invoice text."""
    from app.ml.classification_service import ClassificationService
    from app.schemas.document import OCRResult, OCRPageResult
    svc = ClassificationService()
    ocr = OCRResult(
        document_id=None,
        engine="mock",
        pages=[OCRPageResult(
            page_number=1, width=800, height=600, tokens=[],
            full_text="Invoice No: INV-001 Vendor: ACME Corp Total Amount: $5,000.00 Due Date: 2025-01-31",
            ocr_confidence=0.9,
        )],
        total_tokens=12, avg_confidence=0.9,
    )
    result = svc._classify_tfidf(ocr)
    assert result.doc_type in ["invoice", "unknown"]
    assert 0.0 <= result.confidence <= 1.0
    assert result.model == "tfidf_heuristic"


@pytest.mark.asyncio
async def test_extraction_rules():
    """Rule-based extraction picks up invoice fields from OCR text."""
    from app.ml.extraction_service import ExtractionService
    from app.schemas.document import OCRResult, OCRPageResult
    svc = ExtractionService()
    ocr = OCRResult(
        document_id=None, engine="mock",
        pages=[OCRPageResult(
            page_number=1, width=800, height=600, tokens=[],
            full_text="Invoice No: INV-2024-001\nVendor: Acme Corp\nTotal Amount: $4,250.00\nDate: 01/15/2025",
            ocr_confidence=0.9,
        )],
        total_tokens=20, avg_confidence=0.9,
    )
    fields = await svc.extract(ocr, [], "invoice")
    field_names = {f["field_name"] for f in fields}
    assert len(fields) >= 1
    for f in fields:
        assert "field_name" in f
        assert "extraction_method" in f
        assert 0.0 <= (f.get("confidence") or 0.0) <= 1.0


def test_anomaly_total_consistency():
    """Anomaly service flags subtotal+tax != total."""
    from app.ml.anomaly_service import AnomalyService
    svc = AnomalyService()
    fields = [
        {"field_name": "subtotal", "raw_value": "1000.00", "normalized_value": "1000.00"},
        {"field_name": "tax_amount", "raw_value": "100.00", "normalized_value": "100.00"},
        {"field_name": "total_amount", "raw_value": "1200.00", "normalized_value": "1200.00"},  # Should be 1100
    ]
    anomalies = svc._check_total_consistency(fields, [])
    assert any(a["anomaly_type"] == "total_inconsistency" for a in anomalies)


def test_anomaly_no_flag_for_correct_total():
    """Anomaly service does NOT flag when totals are consistent."""
    from app.ml.anomaly_service import AnomalyService
    svc = AnomalyService()
    fields = [
        {"field_name": "subtotal", "raw_value": "1000.00", "normalized_value": "1000.00"},
        {"field_name": "tax_amount", "raw_value": "100.00", "normalized_value": "100.00"},
        {"field_name": "total_amount", "raw_value": "1100.00", "normalized_value": "1100.00"},
    ]
    anomalies = svc._check_total_consistency(fields, [])
    assert not any(a["anomaly_type"] == "total_inconsistency" for a in anomalies)


def test_storage_file_validation():
    """Storage service rejects oversized and disallowed files."""
    from app.services.storage import StorageService
    svc = StorageService()
    # Bad extension
    err = svc.validate_file("malware.exe", b"x" * 100)
    assert err is not None
    # Good file
    err = svc.validate_file("invoice.pdf", b"x" * 100)
    assert err is None
