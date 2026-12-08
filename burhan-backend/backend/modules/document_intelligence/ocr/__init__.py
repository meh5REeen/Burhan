"""
OCR package for Document Intelligence module.

Provides multiple OCR engines with a unified interface:
- QaariOCREngine: Nastaliq Urdu specialist (VLM-based)
- PaddleOCREngine: English + layout detection (Phase 2)
- TextExtractor: Digital PDF/DOCX text extraction (Phase 2)
"""

from .base import BaseOCREngine, OCRResult, DocumentPage
from .qaari_engine import QaariOCREngine
from .preprocessor import ImagePreprocessor, PreprocessingConfig

__all__ = [
    "BaseOCREngine",
    "OCRResult",
    "DocumentPage",
    "QaariOCREngine",
    "ImagePreprocessor",
    "PreprocessingConfig",
]
