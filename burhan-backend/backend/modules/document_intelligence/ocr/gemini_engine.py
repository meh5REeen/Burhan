"""
Gemini OCR engine -- OPTIONAL, cloud, opt-in only.

Used only when a caller explicitly asks for ocr_engine="gemini". Qaari
(local, private) is always the default.

Why it exists: Qaari 0.1 gets roughly 1 in 4 Urdu characters wrong on real
Pakistani documents. Gemini reads printed Nastaliq far more accurately and
has a free tier (Google AI Studio API key).

PRIVACY: page images are sent to Google. On the free tier Google may use
submitted content to improve its models. Do not send client documents
unless your team has agreed to that.

Configuration (environment variable or the repo-root .env file):
    GEMINI_API_KEY=...            required
    GEMINI_MODEL=gemini-2.5-flash optional
"""

import base64
import io
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional

from PIL import Image

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-2.5-flash"
_REPO_ENV_FILE = Path(__file__).resolve().parents[4] / ".env"

OCR_PROMPT = (
    "You are an OCR system. Transcribe ALL text in this document image exactly as written. "
    "The document may contain Urdu (Nastaliq script), English, or both.\n"
    "Rules:\n"
    "- Copy the text verbatim. Do not translate, summarise, correct or explain.\n"
    "- Keep Urdu in Urdu script and English in English. Keep digits as they appear.\n"
    "- Preserve the reading order and put each printed line on its own line.\n"
    "- For blank form fields write ______ ; for signatures or stamps write [signature] or [stamp].\n"
    "- Output only the transcribed text, with no preamble and no markdown."
)


class GeminiError(RuntimeError):
    """Gemini request failed (no key, network, quota, blocked response...)."""


def _read_env_file(name: str) -> Optional[str]:
    """Minimal .env reader (no python-dotenv dependency)."""
    try:
        for line in _REPO_ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                if key.strip() == name:
                    return value.strip().strip('"').strip("'") or None
    except FileNotFoundError:
        pass
    return None


def _setting(name: str) -> Optional[str]:
    return os.environ.get(name) or _read_env_file(name)


class GeminiOCREngine:
    """Whole-page OCR through the Gemini API (stdlib HTTP only)."""

    def __init__(
        self,
        model: Optional[str] = None,
        timeout: int = 120,
        max_side: int = 3000,
        api_key: Optional[str] = None,
    ):
        """api_key: per-request key (e.g. typed into the demo page); overrides env/.env."""
        self._explicit_key = (api_key or "").strip() or None
        self.model = model or _setting("GEMINI_MODEL") or DEFAULT_MODEL
        self.timeout = timeout
        self.max_side = max_side

    @staticmethod
    def api_key() -> Optional[str]:
        return _setting("GEMINI_API_KEY") or _setting("GOOGLE_API_KEY")

    @classmethod
    def is_configured(cls) -> bool:
        return bool(cls.api_key())

    def _encode(self, image: Image.Image) -> str:
        image = image.convert("RGB")
        if max(image.size) > self.max_side:
            image.thumbnail((self.max_side, self.max_side), Image.LANCZOS)
        buf = io.BytesIO()
        image.save(buf, format="JPEG", quality=92)
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def extract_page(self, image: Image.Image, retries: int = 2) -> str:
        key = self._explicit_key or self.api_key()
        if not key:
            raise GeminiError(
                "Gemini is not configured: set GEMINI_API_KEY in the environment "
                "or in the repo-root .env file."
            )

        body = json.dumps({
            "contents": [{
                "parts": [
                    {"inline_data": {"mime_type": "image/jpeg", "data": self._encode(image)}},
                    {"text": OCR_PROMPT},
                ]
            }],
            "generationConfig": {"temperature": 0.0},
        }).encode("utf-8")

        request = urllib.request.Request(
            API_URL.format(model=self.model),
            data=body,
            method="POST",
            # Key goes in a header, never in the URL (URLs end up in logs)
            headers={"Content-Type": "application/json", "x-goog-api-key": key},
        )

        last_error = ""
        for attempt in range(retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                return self._parse(data)
            except urllib.error.HTTPError as e:
                raw = e.read().decode("utf-8", "replace")
                try:
                    detail = json.loads(raw)["error"]["message"]
                except (ValueError, KeyError, TypeError):
                    detail = raw[:200]
                last_error = f"HTTP {e.code}: {detail}"
                if e.code in (429, 500, 503) and attempt < retries:
                    time.sleep(5 * (attempt + 1))  # rate limit / overloaded: back off
                    continue
                if e.code == 404:
                    last_error += f" (model '{self.model}' not found; set GEMINI_MODEL)"
                raise GeminiError(last_error) from None
            except (urllib.error.URLError, TimeoutError) as e:
                last_error = f"network error: {e}"
                if attempt < retries:
                    time.sleep(3)
                    continue
                raise GeminiError(last_error) from None
        raise GeminiError(last_error)

    @staticmethod
    def _parse(data: dict) -> str:
        candidates = data.get("candidates") or []
        if not candidates:
            reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
            raise GeminiError(f"Gemini returned no text ({reason})")
        cand = candidates[0]
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        if not text.strip():
            raise GeminiError(f"Gemini returned empty text (finishReason={cand.get('finishReason')})")
        # Strip markdown fences if the model added them anyway
        text = text.strip()
        if text.startswith("```"):
            text = text.strip("`").split("\n", 1)[-1]
        return text.strip()
