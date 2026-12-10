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
    ocr_engine: str = "tesseract",
    gemini_api_key: Optional[str] = None,
    language: str = "auto",
    known_pages: Optional[dict] = None,
    on_page=None,
) -> DocumentResult:
    """
    Extract English/Urdu text from a PDF, image or DOCX file.

    ocr_engine: "tesseract" (default: local, private, CPU), "surya" (local,
    private, GPU; most accurate: Surya 2.5 text with Tesseract-checked
    numbers), "qaari" (local VLM, GPU) or "gemini" (cloud, opt-in; needs a key; page images are sent
    to Google).
    language: "auto" (default; each line routed to the English or Urdu reader,
    handles mixed documents), "english" or "urdu" (all lines to one reader).
    """
    pipeline = get_pipeline()
    previous = pipeline.force_ocr
    pipeline.force_ocr = force_ocr
    try:
        return pipeline.extract(path, progress=progress, ocr_engine=ocr_engine,
                                gemini_api_key=gemini_api_key, language=language,
                                known_pages=known_pages, on_page=on_page)
    finally:
        pipeline.force_ocr = previous
