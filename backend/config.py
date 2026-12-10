"""Application settings for the Burhan API. Read from environment variables and from .env in the repo root.

Engine-specific settings (POSTGRES_*, LLM_PROVIDER, JUDGE_*, DI_*, NLP_*) are read by the modules that own them;
this file only holds what the API layer itself needs.
"""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    # Where uploaded documents and their stage results are kept (one folder per document).
    DATA_DIR: Path = ROOT / "data" / "user_documents"
    MAX_UPLOAD_MB: int = 25
    MAX_FILES_PER_DOCUMENT: int = 40

    # OCR: "tesseract" (CPU, default), "surya" or "qaari" (GPU), "gemini" (cloud, sends pages to Google).
    OCR_ENGINE: str = "tesseract"
    OCR_LANGUAGE: str = "auto"

    # NLP: NLP_MODELS_DIR empty = the models shipped in backend/modules/nlp/artifacts.
    # NLP_RULES_ONLY=1 runs without the trained models (much less accurate; for machines without the weights).
    NLP_MODELS_DIR: str = ""
    NLP_RULES_ONLY: bool = False

    # Comma-separated list of allowed browser origins. "*" is fine for local development only.
    CORS_ORIGINS: str = "*"

    # Warm the heavy models (NLP, embedder) in the background when the API starts.
    PRELOAD_MODELS: bool = True

    # How many clauses are checked against the law (and explained) at the same time. Each check waits mostly on
    # the database and the LLM, so a few at once finish several times sooner. 1 = one at a time, as before.
    # Higher values reach the LLM provider's per-minute limit sooner (rate-limited clauses wait and try again).
    CLAUSE_WORKERS: int = 3


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
