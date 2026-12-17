"""
OCR package for Document Intelligence module.

Provides multiple OCR engines with a unified interface:
- PaddleOCREngine: English + layout detection (Phase 2)
- TextExtractor: Digital PDF/DOCX text extraction (Phase 2)
"""

from .base import BaseOCREngine, OCRResult, DocumentPage
from .preprocessor import ImagePreprocessor, PreprocessingConfig

__all__ = [
    "BaseOCREngine",
    "OCRResult",
    "DocumentPage",
    "ImagePreprocessor",
    "PreprocessingConfig",
]
