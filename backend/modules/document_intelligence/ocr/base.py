"""
Abstract base class for OCR engines.

All OCR engines (Qaari, PaddleOCR, UTRNet) implement this interface
so they can be swapped transparently by the orchestrator.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional
from PIL import Image


@dataclass
class OCRResult:
    """Result from an OCR engine."""
    text: str
    confidence: float = 0.0  # 0.0 - 1.0, average confidence
    language: str = "unknown"  # "english", "urdu", "mixed"
    processing_time_seconds: float = 0.0
    engine: str = "unknown"
    page_number: int = 1
    warnings: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    @property
    def is_low_confidence(self) -> bool:
        """Flag if OCR output quality may be poor."""
        return self.confidence < 0.60


@dataclass
class DocumentPage:
    """A single page extracted from a document, ready for OCR."""
    image: Image.Image
    page_number: int
    source_file: str
    dpi: int = 300


class BaseOCREngine(ABC):
    """Abstract OCR engine interface."""

    @abstractmethod
    def load_model(self) -> None:
        """Load the OCR model into memory."""
        ...

    @abstractmethod
    def extract_text(self, image: Image.Image, language_hint: str = "auto") -> OCRResult:
        """
        Extract text from a single image.
        
        Args:
            image: PIL Image to process
            language_hint: "english", "urdu", "mixed", or "auto"
            
        Returns:
            OCRResult with extracted text and metadata
        """
        ...

    @abstractmethod
    def is_loaded(self) -> bool:
        """Check if the model is currently loaded in memory."""
        ...

    @abstractmethod
    def unload_model(self) -> None:
        """Unload the model to free memory."""
        ...

    def extract_text_batch(self, pages: list[DocumentPage]) -> list[OCRResult]:
        """
        Extract text from multiple pages. Default: sequential processing.
        Override for batch-optimized engines.
        """
        results = []
        for page in pages:
            result = self.extract_text(page.image)
            result.page_number = page.page_number
            results.append(result)
        return results
