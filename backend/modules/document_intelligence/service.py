"""
Document Intelligence service -- public entry point for the rest of the backend.

    from backend.modules.document_intelligence.service import extract_document
    result = extract_document("contract.pdf")
    result.full_text      # all pages
    result.to_dict()      # JSON-serialisable
"""

from pathlib import Path
from typing import Optional

from .services.ocr_pipeline import DocumentOCRPipeline, DocumentResult, ProgressCallback

_pipeline: Optional[DocumentOCRPipeline] = None


def get_pipeline() -> DocumentOCRPipeline:
    """Process-wide pipeline so the OCR model is loaded only once."""
    global _pipeline
    if _pipeline is None:
        _pipeline = DocumentOCRPipeline()
    return _pipeline


def extract_document(
    path: str | Path,
    force_ocr: bool = False,
    progress: Optional[ProgressCallback] = None,
) -> DocumentResult:
    """Extract English/Urdu text from a PDF, image or DOCX file."""
    pipeline = get_pipeline()
    previous = pipeline.force_ocr
    pipeline.force_ocr = force_ocr
    try:
        return pipeline.extract(path, progress=progress)
    finally:
        pipeline.force_ocr = previous
