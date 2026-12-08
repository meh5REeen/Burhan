"""
Surya OCR 2.5 (datalab-to/surya-ocr-2.5), a document vision-language model,
served locally by llama.cpp's `llama-server` (GPU, ~3 GB VRAM). Measured on our
Urdu pages: 0.2-6% CER vs 3.5-12.5% for the Tesseract pipeline -- it gets the
letters and dots right. Its weakness is numbers inside right-to-left text
(digit groups reordered); ocr/number_repair.py fixes those from Tesseract.

Everything stays on this machine. Configuration (environment or repo-root .env):

    SURYA_INFERENCE_URL  OpenAI-style URL of a running server
                         (default http://127.0.0.1:8090/v1)
    LLAMA_CPP_BINARY     llama-server executable used to start the server when
                         none is running (default: `llama-server` on PATH)
    SURYA_AUTOSTART      "0" to never start a server ourselves

The GGUF weights (datalab-to/surya-ocr-2.5-gguf, ~2 GB) come from the
Hugging Face cache and are downloaded on first use.

Windows note: surya's own server spawner checks processes with os.kill(pid, 0),
which on Windows *terminates* the process. We therefore always start and stop
the server ourselves and let surya only attach to it via SURYA_INFERENCE_URL.
"""

from __future__ import annotations

import atexit
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Optional

from PIL import Image

from .gemini_engine import _setting

DEFAULT_URL = "http://127.0.0.1:8090/v1"
GGUF_REPO = "datalab-to/surya-ocr-2.5-gguf"
MODEL_FILE, MMPROJ_FILE = "surya-2.5.gguf", "surya-2.5-mmproj.gguf"
MODEL_ALIAS = "datalab-to/surya-ocr-2.5"  # surya checks the server reports this name
LOG_DIR = Path(__file__).resolve().parents[4] / "data" / "document_intelligence"


class SuryaError(RuntimeError):
    pass


def html_to_text(html: str) -> str:
    """Surya returns each block as HTML: keep line breaks, table rows as 'a | b'."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html or "", "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for tr in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
        tr.replace_with(" | ".join(c for c in cells if c) + "\n")
    text = soup.get_text("\n")
    return re.sub(r"\n\s*\n+", "\n", text).strip()


class SuryaPageReader:
    """Whole-page OCR with Surya 2.5 via a local llama-server."""

    def __init__(self, url: Optional[str] = None, binary: Optional[str] = None,
                 autostart: Optional[bool] = None, startup_timeout: float = 600.0):
        self.url = (url or _setting("SURYA_INFERENCE_URL") or DEFAULT_URL).rstrip("/")
        self.health_url = self.url[:-3] if self.url.endswith("/v1") else self.url
        self.binary = binary or _setting("LLAMA_CPP_BINARY") or "llama-server"
        if autostart is None:
            autostart = (_setting("SURYA_AUTOSTART") or "1").strip() not in ("0", "false", "no")
        self.autostart = autostart
        self.startup_timeout = startup_timeout
        self._server: Optional[subprocess.Popen] = None
        self._predictor = None
        self._lock = threading.Lock()

    # ---------------------------------------------------------------- server
    def server_up(self) -> bool:
        try:
            with urllib.request.urlopen(self.health_url + "/health", timeout=2) as r:
                return r.status == 200 and b"ok" in r.read()
        except Exception:
            return False

    def binary_path(self) -> Optional[str]:
        p = Path(self.binary)
        return str(p) if p.is_file() else shutil.which(self.binary)

    def status(self) -> dict:
        """Cheap readiness report for /health (never starts anything)."""
        up = self.server_up()
        return {"server_running": up, "url": self.url,
                "can_autostart": bool(self.autostart and self.binary_path()),
                "available": up or bool(self.autostart and self.binary_path())}

    def _start_server(self) -> None:
        binary = self.binary_path()
        if not binary:
            raise SuryaError(
                f"Surya server is not running at {self.health_url} and llama-server was not found "
                f"('{self.binary}'). Install llama.cpp and set LLAMA_CPP_BINARY, or start the server "
                f"yourself and set SURYA_INFERENCE_URL.")
        from huggingface_hub import hf_hub_download
        model, mmproj = (hf_hub_download(GGUF_REPO, f) for f in (MODEL_FILE, MMPROJ_FILE))
        port = self.health_url.rsplit(":", 1)[-1].strip("/")
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        log = open(LOG_DIR / "surya_server.log", "wb")
        cmd = [binary, "-m", model, "--mmproj", mmproj, "-ngl", "99",
               "--host", "127.0.0.1", "--port", port, "--parallel", "2", "--ctx-size", "16384",
               "--alias", MODEL_ALIAS, "--jinja", "--special"]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._server = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
        atexit.register(self.close)
        deadline = time.time() + self.startup_timeout
        while time.time() < deadline:
            if self._server.poll() is not None:
                raise SuryaError(f"llama-server exited with code {self._server.returncode}; "
                                 f"see {LOG_DIR / 'surya_server.log'}")
            if self.server_up():
                return
            time.sleep(1.0)
        self.close()
        raise SuryaError(f"llama-server did not become ready within {self.startup_timeout:.0f}s")

    def ensure_ready(self) -> None:
        with self._lock:
            if not self.server_up():
                if not self.autostart:
                    raise SuryaError(f"Surya server is not running at {self.health_url} "
                                     f"(autostart disabled).")
                self._start_server()
            if self._predictor is None:
                # surya reads its settings at import: attach to our server, never spawn
                os.environ["SURYA_INFERENCE_URL"] = self.url
                os.environ["SURYA_INFERENCE_BACKEND"] = "llamacpp"
                os.environ.setdefault("TQDM_DISABLE", "1")
                from surya.inference import SuryaInferenceManager
                from surya.recognition import RecognitionPredictor
                self._predictor = RecognitionPredictor(SuryaInferenceManager())

    def close(self) -> None:
        """Stop the server if we started it (a server someone else runs is left alone)."""
        if self._server is not None and self._server.poll() is None:
            self._server.terminate()
            try:
                self._server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._server.kill()
        self._server = None

    # ------------------------------------------------------------------ OCR
    def read_page(self, image: Image.Image) -> str:
        """Page text, blocks in Surya's reading order, one block per paragraph."""
        self.ensure_ready()
        try:
            page = self._predictor([image.convert("RGB")], full_page=True)[0]
        except Exception as e:  # server died mid-run, timeout, ...
            raise SuryaError(f"Surya failed on this page: {e}") from e
        blocks = sorted((b for b in page.blocks if not getattr(b, "skipped", False)),
                        key=lambda b: b.reading_order)
        return "\n".join(t for t in (html_to_text(b.html) for b in blocks) if t)
