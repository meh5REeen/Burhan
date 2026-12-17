"""The switch for external models, and the redaction every error passes through."""
import os
import re
import sys
from urllib.parse import urlparse

EXTERNAL = ("groq", "ollama_remote")

_SECRET_ENVS = ("GROQ_API_KEY", "GROQ_API_KEY_2", "OLLAMA_REMOTE_TOKEN", "OLLAMA_REMOTE_URL")
_BEARER = re.compile(r"Bearer\s+\S+")
_NGROK = re.compile(r"https?://[A-Za-z0-9-]+\.ngrok-free\.app\S*")
_HEX = re.compile(r"\b[0-9a-fA-F]{20,}\b")
_TOKEN = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{20,}={0,2}(?![A-Za-z0-9+/])")

_notice_printed = False


def check(config) -> None:
    """External providers stay off unless ALLOW_EXTERNAL_LLM is the literal 1. true, yes, and on do not count."""
    from backend.modules.legal_intelligence.compliance.llm.base import LLMError

    if config.provider in EXTERNAL and os.environ.get("ALLOW_EXTERNAL_LLM") != "1":
        raise LLMError(
            "external providers are disabled. Set ALLOW_EXTERNAL_LLM to 1 to send clause text off this machine.",
            "config",
        )


def notice(config, host: str) -> str:
    """Tell the operator, once per process, that clause text is about to leave the machine."""
    global _notice_printed
    shown = host if "://" not in str(host) else safe_host(host)
    if "ngrok" in shown and not shown.startswith("[redacted]"):
        shown = "[redacted].ngrok-free.app"
    text = (
        f"EXTERNAL LLM: provider={config.provider} model={config.model} host={shown} - "
        "the clause text and the law excerpts in this prompt are being sent off this machine."
    )
    if not _notice_printed:
        print(text, file=sys.stderr, flush=True)
        _notice_printed = True
    return text


def redact(text: str) -> str:
    """Remove secret values, bearer tokens, ngrok subdomains, and long hex or base64 runs."""
    out = "" if text is None else str(text)
    values = []
    for name in _SECRET_ENVS:
        value = os.environ.get(name) or ""
        if len(value) >= 8:
            values.append(value)
    for value in sorted(values, key=len, reverse=True):
        out = out.replace(value, "[redacted]")
    out = _BEARER.sub("Bearer [redacted]", out)
    out = _NGROK.sub("https://[redacted].ngrok-free.app/...", out)
    out = _HEX.sub("[redacted]", out)
    out = _TOKEN.sub("[redacted]", out)
    return out


def safe_host(url: str) -> str:
    """A host safe to print: api.groq.com, localhost:11434, or [redacted].ngrok-free.app."""
    raw = (url or "").strip()
    if not raw:
        return ""
    if raw.startswith("[redacted]"):
        return "[redacted].ngrok-free.app"
    parsed = urlparse(raw if "://" in raw else "//" + raw)
    host = (parsed.hostname or "").lower()
    if not host:
        return ""
    if "ngrok" in host:
        return "[redacted].ngrok-free.app"
    port = parsed.port
    if host in ("localhost", "127.0.0.1"):
        return f"{host}:{port}" if port else host
    if port and port not in (80, 443):
        return f"{host}:{port}"
    return host
