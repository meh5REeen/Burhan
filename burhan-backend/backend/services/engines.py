"""Lazy, process-wide access to the heavy engines. Each is created once, on first use, and reused."""
import threading
from functools import lru_cache
from pathlib import Path

from backend.config import get_settings

_nlp_lock = threading.Lock()


@lru_cache(maxsize=1)
def get_embedder():
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder
    return Embedder()


def _nlp_kwargs() -> dict:
    s = get_settings()
    return {"models_dir": s.NLP_MODELS_DIR or None, "rules_only": s.NLP_RULES_ONLY}


def nlp_pipeline():
    from backend.modules.nlp.service import get_pipeline
    with _nlp_lock:
        return get_pipeline(**_nlp_kwargs())


def segment(ocr: dict) -> dict:
    from backend.modules.nlp.service import segment_document
    return segment_document(ocr, **_nlp_kwargs())


def extract(seg: dict) -> dict:
    from backend.modules.nlp.service import extract_entities
    return extract_entities(seg, **_nlp_kwargs())


def run_ocr(pdf: Path, engine: str, language: str, known_pages: dict | None = None, on_page=None) -> dict:
    """known_pages: {page number: page dict} read in an earlier, interrupted run (not read again).
    on_page(page_number, page_total, page_dict) is called after each page."""
    from dataclasses import asdict
    from backend.modules.document_intelligence.service import extract_document
    from backend.modules.document_intelligence.services.ocr_pipeline import PageResult
    known = {int(k): PageResult(**v) for k, v in (known_pages or {}).items()}
    hook = (lambda i, total, page: on_page(i, total, asdict(page))) if on_page else None
    return extract_document(pdf, ocr_engine=engine, language=language, known_pages=known, on_page=hook).to_dict()


def warm_up() -> dict:
    """Load the models now so the first upload is not slow. Returns what loaded and what did not."""
    status = {}
    for name, fn in (("nlp", nlp_pipeline), ("embedder", get_embedder)):
        try:
            fn()
            status[name] = "ready"
        except Exception as exc:  # the API keeps running; the affected stage reports the error when used
            status[name] = f"unavailable: {str(exc)[:200]}"
    return status
