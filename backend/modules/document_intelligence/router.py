"""
FastAPI routes for the Document Intelligence (OCR) module.

Mount in the main app with:
    from backend.modules.document_intelligence.router import router
    app.include_router(router)
"""

import shutil
import tempfile
import threading
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool

from .service import extract_document, get_pipeline
from .services.ocr_pipeline import SUPPORTED_EXTENSIONS

router = APIRouter(prefix="/api/v1/documents", tags=["Document Intelligence"])

# One GPU, one model: process one document at a time.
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


def _run_extraction(path: Path, force_ocr: bool) -> dict:
    with _gpu_lock:
        return extract_document(path, force_ocr=force_ocr).to_dict()


@router.post("/extract", summary="Extract English/Urdu text from a document")
async def extract(
    file: UploadFile = File(..., description="PDF, image (PNG/JPG/TIFF) or DOCX"),
    force_ocr: bool = Query(False, description="OCR every page even if the PDF has a text layer"),
    max_pages: int = Query(0, ge=0, description="Only process the first N pages (0 = all)"),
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
            result = await run_in_threadpool(_run_extraction, path, force_ocr)
        except ValueError as e:
            raise HTTPException(422, str(e))

    result["filename"] = file.filename
    return result


@router.get("/health", summary="OCR engine status")
def health():
    import torch
    pipeline = get_pipeline()
    engine = pipeline._engine
    return {
        "status": "ok",
        "ocr_model_loaded": bool(engine and engine.is_loaded()),
        "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
        "supported_types": sorted(SUPPORTED_EXTENSIONS),
    }
