"""Burhan API. Start with:  uvicorn backend.main:app --host 0.0.0.0 --port 8000  (run from the repo root)."""
import logging
import os
import threading
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import ROOT, get_settings
from backend.services import assistant, engines, jobs, store

load_dotenv(ROOT / ".env")  # POSTGRES_*, LLM_* and JUDGE_* are read from os.environ by their modules
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
LOG = logging.getLogger("burhan")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        resumed = jobs.resume_unfinished()
        if resumed:
            LOG.info("resumed %d unfinished document(s)", len(resumed))
    except Exception as exc:  # database not up yet: the API still starts; see /health
        LOG.warning("could not resume unfinished documents: %s", exc)
    if settings.PRELOAD_MODELS:
        threading.Thread(target=lambda: LOG.info("models: %s", engines.warm_up()), daemon=True).start()
    yield


app = FastAPI(
    title="Burhan API",
    version="1.0.0",
    description="Understand legal documents: OCR, clause segmentation, NER, law-grounded clause checks, Q&A and quiz.",
    lifespan=lifespan,
)
_origins = [o.strip() for o in get_settings().CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=_origins or ["*"], allow_methods=["*"], allow_headers=["*"])

# The OCR module's own routes (/api/v1/documents/extract, /health) are mounted first so the document
# routes below never shadow them. /extract needs a login: it is heavy, runs one document at a time and
# can spend the server's Gemini key. The OCR status check stays open.
from backend.modules.document_intelligence.router import health_router as ocr_health_router  # noqa: E402
from backend.modules.document_intelligence.router import router as ocr_router  # noqa: E402
from backend.api.dependencies import current_user  # noqa: E402
from backend.api.router import api_router  # noqa: E402

app.include_router(ocr_router, dependencies=[Depends(current_user)])
app.include_router(ocr_health_router)
app.include_router(api_router)


@app.get("/health", tags=["System"], summary="Service status")
def health():
    try:
        with store.db() as cur:
            cur.execute("SELECT 1")
        database = True
    except Exception:
        database = False
    return {
        "status": "ok" if database else "degraded",
        "database": database,
        "ocr_engine": get_settings().OCR_ENGINE,
        "nlp_models": "rules_only" if get_settings().NLP_RULES_ONLY else "trained",
        "llm_provider": os.environ.get("LLM_PROVIDER", "fake"),
        "llm_configured": assistant.llm_client() is not None,
    }
