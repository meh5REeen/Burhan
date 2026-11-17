"""
Document Intelligence Module Configuration.

Centralizes all configurable settings: model paths, hardware detection,
processing parameters, and file storage paths.
"""

import os
import torch
from pathlib import Path
from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional


def detect_device() -> str:
    """Auto-detect the best available compute device."""
    if torch.cuda.is_available():
        gpu_name = torch.cuda.get_device_name(0)
        vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3)
        print(f"[CONFIG] CUDA GPU detected: {gpu_name} ({vram_gb:.1f} GB VRAM)")
        return "cuda"
    elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        print("[CONFIG] Apple MPS detected")
        return "mps"
    else:
        print("[CONFIG] No GPU detected, using CPU (slower performance)")
        return "cpu"


class Settings(BaseSettings):
    """Application settings with environment variable support."""

    # --- Hardware ---
    DEVICE: str = Field(default_factory=detect_device)
    MAX_LOADED_MODELS: int = 3  # LRU cap to limit memory usage

    # --- File Storage (MVP: local filesystem) ---
    BASE_DIR: Path = Path(os.getenv(
        "DI_BASE_DIR",
        str(Path(__file__).parent.parent.parent.parent / "data" / "document_intelligence")
    ))
    UPLOAD_DIR: Path = Field(default=None)
    RESULTS_DIR: Path = Field(default=None)
    
    # --- OCR Models ---
    QAARI_MODEL_ID: str = "oddadmix/Qaari-0.1-Urdu-OCR-VL-2B-Instruct"
    QAARI_TORCH_DTYPE: str = "bfloat16"  # bfloat16 for GPU, float32 for CPU
    QAARI_MAX_NEW_TOKENS: int = 2048

    # --- NER Models ---
    URDU_NER_MODEL_ID: str = "mirfan899/urdu-bert-ner"
    SPACY_MODEL: str = "en_core_web_sm"

    # --- Zero-Shot Classification ---
    ZERO_SHOT_MODEL_ID: str = "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"

    # --- Embeddings ---
    EMBEDDING_MODEL_ID: str = "BAAI/bge-m3"

    # --- LLM (Optional) ---
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen2.5:7b"
    GROQ_API_KEY: Optional[str] = None
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    LLM_ENABLED: bool = True  # Set False to disable LLM analysis entirely

    # --- Processing Parameters ---
    OCR_CONFIDENCE_THRESHOLD: float = 0.60  # Flag for manual review if below
    CHUNK_SIZE_MIN: int = 300   # tokens
    CHUNK_SIZE_MAX: int = 1500  # tokens
    CHUNK_OVERLAP: int = 100    # tokens

    # --- Image Preprocessing ---
    SAUVOLA_WINDOW_SIZE: int = 25
    SAUVOLA_K: float = 0.2
    TARGET_DPI: int = 300
    STAMP_HEADER_CROP_INCHES: float = 4.5  # Crop top N inches for stamp paper headers

    # --- Database (SQLite for MVP) ---
    DATABASE_URL: str = "sqlite+aiosqlite:///data/document_intelligence/di.db"

    class Config:
        env_prefix = "DI_"
        env_file = ".env"
        extra = "ignore"

    def model_post_init(self, __context):
        """Set derived paths after initialization."""
        if self.UPLOAD_DIR is None:
            self.UPLOAD_DIR = self.BASE_DIR / "uploads"
        if self.RESULTS_DIR is None:
            self.RESULTS_DIR = self.BASE_DIR / "results"

        # Create directories
        self.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        self.RESULTS_DIR.mkdir(parents=True, exist_ok=True)

        # Adjust dtype for CPU
        if self.DEVICE == "cpu":
            self.QAARI_TORCH_DTYPE = "float32"


# Singleton settings instance
settings = Settings()
