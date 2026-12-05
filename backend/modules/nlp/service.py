"""
NLP service -- public entry point for the rest of the backend (clause segmentation + NER).

    from backend.modules.nlp.service import process_document
    result = process_document(extract_document("contract.pdf"))   # DocumentResult or its to_dict()
    result["clauses"], result["entities"], result["obligations"], result["summary"]

Mirrors backend/modules/document_intelligence/service.py: one lazily created, process-wide Pipeline, so the
two XLM-R models are loaded once. This module does not import the OCR module (it only reads its output), and the
OCR module does not import this one.

Model weights are Git LFS objects. If they are only LFS pointers, get_pipeline() raises ModelWeightsUnavailable
instead of silently falling back; pass rules_only=True to run rules + regex without the trained models.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Optional

from .adapters import ocr_adapter
from .adapters.ocr_adapter import OcrDoc
from .model_files import ModelWeightsUnavailable  # noqa: F401  (re-exported for callers)
from .pipeline import Pipeline

_lock = threading.Lock()
_pipelines: dict[tuple, Pipeline] = {}


def get_pipeline(models_dir: str | Path | None = None, rules_only: bool = False,
                 sat_model: Optional[str] = None) -> Pipeline:
    """Process-wide pipeline per configuration (normally exactly one).

    models_dir: folder holding line_tagger/ and ner/ (default: $NLP_MODELS_DIR, else the module's artifacts/).
    rules_only: skip the trained models (rules and regex only; much less accurate).
    """
    models_dir = models_dir or os.getenv("NLP_MODELS_DIR") or None
    key = (str(models_dir), rules_only, sat_model)
    with _lock:
        if key not in _pipelines:
            _pipelines[key] = Pipeline(
                models_dir=models_dir, use_sat_model=sat_model,
                segmenter_mode="rules" if rules_only else "auto", ner_mode="regex" if rules_only else "auto")
        return _pipelines[key]


def reset_pipelines() -> None:
    """Drop cached pipelines (frees model memory; used by tests)."""
    with _lock:
        _pipelines.clear()


def to_ocr_doc(ocr_result) -> OcrDoc:
    """Convert Document Intelligence output (DocumentResult / its dict / an OcrDoc) to the NLP input."""
    if isinstance(ocr_result, OcrDoc):
        return ocr_result
    return ocr_adapter.from_document_result(ocr_result)


def segment_document(ocr_result, **pipeline_kw) -> dict:
    """STAGE 1: OCR result -> {"stage": "segmentation", clauses, noise_segments, doc_text, ...}."""
    return get_pipeline(**pipeline_kw).segment(to_ocr_doc(ocr_result))


def extract_entities(segmentation: dict, **pipeline_kw) -> dict:
    """STAGE 2: output of segment_document() -> entities, relations, slots, obligations, summary (+ clauses)."""
    return get_pipeline(**pipeline_kw).extract(segmentation)


def process_document(ocr_result, **pipeline_kw) -> dict:
    """Both stages: OCR result -> the full structured result (validates against schema/output.schema.json)."""
    return get_pipeline(**pipeline_kw).process(to_ocr_doc(ocr_result))
