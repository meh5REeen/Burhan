"""
Standalone demo server for the Document Intelligence OCR module.

    python -m backend.modules.document_intelligence.demo_server
    -> open http://127.0.0.1:8000        (upload page)
    -> open http://127.0.0.1:8000/docs   (Swagger API docs)
"""

import warnings
from contextlib import asynccontextmanager
from pathlib import Path

warnings.filterwarnings("ignore")

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from .router import health_router, router
from .service import get_pipeline

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Check the default OCR engine at startup (Tesseract + its language data),
    # so a missing install fails here, not on the first upload. No GPU model load.
    get_pipeline().warm_up()
    yield


app = FastAPI(
    title="Document Intelligence - OCR",
    description="Extract English and Urdu (Nastaliq) text from PDFs, scans, photos and DOCX files.",
    version="0.1.0",
    lifespan=lifespan,
)
app.include_router(router)
app.include_router(health_router)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index():
    return (STATIC / "index.html").read_text(encoding="utf-8")


if __name__ == "__main__":
    import os

    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))
