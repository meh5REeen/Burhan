"""
FastAPI routes for the Document Intelligence (OCR) module.

Mount in the main app with:
    from backend.modules.document_intelligence.router import health_router, router
    app.include_router(router, dependencies=[...])   # /extract: the host app decides who may use it
    app.include_router(health_router)                # engine status: always open
"""

import shutil
import tempfile
import threading
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, File, Header, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool

from .ocr.gemini_engine import GeminiOCREngine
from .service import extract_document, get_pipeline
from .services.ocr_pipeline import SUPPORTED_EXTENSIONS

router = APIRouter(prefix="/api/v1/documents", tags=["Document Intelligence"])
health_router = APIRouter(prefix="/api/v1/documents", tags=["Document Intelligence"])

# One document at a time: OCR saturates the CPU (Tesseract ensemble) or GPU (Qaari).
_gpu_lock = threading.Lock()


def _trim_pdf(path: Path, max_pages: int) -> Path:
    import pymupdf
    with pymupdf.open(path) as src:
        if src.page_count <= max_pages:
            return path
        dst = pymupdf.open()
        dst.insert_pdf(src, from_page=0, to_page=max_pages - 1)
        out = path.with_name(f"{path.stem}__first{max_pages}.pdf")
        dst.save(out)
        return out


def _run_extraction(path: Path, force_ocr: bool, ocr_engine: str, gemini_key: Optional[str],
                    language: str) -> dict:
    with _gpu_lock:
        return extract_document(path, force_ocr=force_ocr, ocr_engine=ocr_engine,
                                gemini_api_key=gemini_key, language=language).to_dict()


@router.post("/extract", summary="Extract English/Urdu text from a document")
async def extract(
    file: UploadFile = File(..., description="PDF, image (PNG/JPG/TIFF) or DOCX"),
    force_ocr: bool = Query(False, description="OCR every page even if the PDF has a text layer"),
    max_pages: int = Query(0, ge=0, description="Only process the first N pages (0 = all)"),
    ocr_engine: Literal["tesseract", "surya", "qaari", "gemini"] = Query(
        "tesseract",
        description="OCR engine for pages that need OCR. 'tesseract' = local & private, CPU (default). "
                    "'surya' = most accurate, local & private, GPU: Surya 2.5 reads the page and "
                    "Tesseract repairs its numbers (falls back to Tesseract if Surya is unavailable). "
                    "'qaari' = local vision-language model (GPU). "
                    "'gemini' = Google cloud; page images are sent to Google.",
    ),
    language: Literal["auto", "english", "urdu"] = Query(
        "auto",
        description="'auto' (default) routes each line to the English or Urdu reader and handles "
                    "mixed documents. 'english' / 'urdu' send every line to that reader "
                    "(local engines only).",
    ),
    # Header, not query param: keys in URLs end up in logs and browser history
    x_gemini_api_key: Optional[str] = Header(
        None, description="Optional Gemini API key for this request (else server GEMINI_API_KEY)"
    ),
):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(415, f"Unsupported file type '{ext}'. "
                                 f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}")

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"upload{ext}"
        with path.open("wb") as fh:
            shutil.copyfileobj(file.file, fh)
        if max_pages and ext == ".pdf":
            path = _trim_pdf(path, max_pages)
        try:
            result = await run_in_threadpool(_run_extraction, path, force_ocr, ocr_engine,
                                             x_gemini_api_key, language)
        except ValueError as e:
            raise HTTPException(422, str(e))

    result["filename"] = file.filename
    return result


@health_router.get("/health", summary="OCR engine status")
def health():
    pipeline = get_pipeline()
    try:
        tess = pipeline.tesseract
        tesseract = {"ready": True, "urdu_model": tess.urdu_model, "tessdata_dir": tess.tessdata_dir,
                     "languages": sorted(tess.available_languages() & {"eng", "urd_naw", tess.urdu_model})}
    except RuntimeError as e:
        tesseract = {"ready": False, "error": str(e)}
    qaari = pipeline._qaari
    surya = pipeline.surya.status()
    return {
        "status": "ok" if tesseract["ready"] else "degraded",
        "default_engine": "tesseract",
        "tesseract": tesseract,
        "surya": surya,
        "qaari_loaded": bool(qaari and qaari.is_loaded()),
        "gemini_available": GeminiOCREngine.is_configured(),
        "supported_types": sorted(SUPPORTED_EXTENSIONS),
    }
