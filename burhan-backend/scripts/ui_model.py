"""The embedding model for the test UI, loaded once per process.

scripts/start_ui.py calls preload() BEFORE the web server starts, so the model is ready when the first page opens.
scripts/ui.py also calls get() as soon as a page loads, so even `streamlit run scripts/ui.py` loads the model when the page opens,
never when the first question is asked. This module stays in memory between page reruns, which is why the model lives here and not in ui.py.
"""
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_lock = threading.Lock()
_embedder = None


def get():
    """The shared Embedder (BAAI/bge-m3, CPU). The first call loads it; later calls return the same object."""
    global _embedder
    with _lock:
        if _embedder is None:
            # Progress bars write to stderr; when stderr is closed or piped they raise "OSError: [Errno 22]". They are not needed here.
            os.environ.setdefault("TQDM_DISABLE", "1")
            os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
            try:
                from transformers.utils import logging as hf_logging
                hf_logging.disable_progress_bar()
            except Exception:  # noqa: BLE001
                pass
            from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder
            _embedder = Embedder()
        return _embedder


def preload() -> None:
    get()
