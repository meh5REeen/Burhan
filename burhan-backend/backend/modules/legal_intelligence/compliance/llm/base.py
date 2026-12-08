"""Shared client types. LLMError redacts its message on the way in, so a call site cannot leak a secret."""
import json
import logging
import re
import urllib.error
import urllib.request

LOG = logging.getLogger("backend.modules.legal_intelligence.compliance.llm")

_THINK = re.compile(r"^\s*<think>.*?</think>", re.DOTALL)


class WireError(Exception):
    """A timeout or a connection failure. The message is only the kind, never the URL or the body."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


class LLMError(RuntimeError):
    """A provider failure. `kind` is timeout, http, transport, bad_output, truncated, rate_limit, or config."""

    def __init__(self, message, kind: str):
        from backend.modules.legal_intelligence.compliance.llm.guard import redact

        self.kind = kind
        clean = redact("" if message is None else str(message))
        super().__init__(clean)
        LOG.warning("llm error kind=%s %s", kind, clean)


class LLMClient:
    """One completion call. No retries here; Groq is the only client that retries, and only a 429, once."""

    name: str
    model: str

    def complete(self, system, user, schema) -> str:
        """Raw model text. Raises LLMError. Does not retry."""
        raise NotImplementedError


def extract_json(content: str) -> str:
    """Drop a leading think block and return the first balanced JSON object."""
    stripped = _THINK.sub("", content or "", count=1).strip()
    start = stripped.find("{")
    if start < 0:
        raise LLMError("the model returned no JSON object", "bad_output")
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(stripped)):
        char = stripped[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return stripped[start:index + 1]
    raise LLMError("the model returned truncated JSON", "bad_output")


def header_value(headers: dict, name: str) -> str:
    for key, value in headers.items():
        if str(key).lower() == name.lower():
            return str(value)
    return ""


def post_json(url: str, payload: dict, headers: dict, timeout: int) -> tuple[int, dict, bytes]:
    """POST JSON. HTTP statuses come back as data, including 4xx and 5xx. Timeouts and connection failures raise WireError.

    Tests patch urllib.request.urlopen. This function looks it up at call time so that patch applies.
    """
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", None)
            if status is None and hasattr(response, "getcode"):
                status = response.getcode()
            raw = response.read()
            return int(status or 0), _headers(getattr(response, "headers", {})), raw
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read() or b""
        except Exception:
            raw = b""
        return int(exc.code), _headers(exc.headers), raw
    except TimeoutError:
        raise WireError("timeout") from None
    except urllib.error.URLError as exc:
        reason = str(getattr(exc, "reason", exc)).lower()
        if isinstance(getattr(exc, "reason", None), TimeoutError) or "timed out" in reason:
            raise WireError("timeout") from None
        raise WireError("transport") from None
    except OSError:
        raise WireError("transport") from None


def _headers(headers) -> dict:
    if headers is None:
        return {}
    return {str(key): str(value) for key, value in headers.items()}
