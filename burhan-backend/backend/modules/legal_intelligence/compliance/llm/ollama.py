"""Local and remote Ollama. One class. think:false is sent, and a leading think block is still stripped.

Whether think:false removes the thinking trace entirely is unconfirmed against a live server. No live
response has been recorded in this step. The first real call should be checked, and what came back
written here: message.thinking is ignored, and a leading <think>...</think> is removed before the JSON
is taken.
"""
import json
import os

from backend.modules.legal_intelligence.compliance.llm.base import LOG, LLMClient, LLMError, WireError, extract_json, header_value, post_json
from backend.modules.legal_intelligence.compliance.llm.guard import check, notice, safe_host
from backend.modules.legal_intelligence.compliance.schema import OUTPUT_SCHEMA

_LOCAL = "http://localhost:11434"
_USER_AGENT = "burhan-clause-judge/1"


class OllamaClient(LLMClient):
    def __init__(self, config):
        self.name = config.provider
        self.model = config.model
        self.config = config
        self.calls = []

    def complete(self, system, user, schema) -> str:
        self.calls.append((system, user, schema))
        check(self.config)
        url, headers, timeout = self._endpoint()
        if self.config.provider == "ollama_remote":
            notice(self.config, safe_host(url))
        try:
            status, response_headers, raw = post_json(url, self._payload(system, user, schema), headers, timeout)
        except WireError as exc:
            self._raise_wire(exc)
        return self._read(status, response_headers, raw)

    def _endpoint(self) -> tuple[str, dict, int]:
        headers = {"Content-Type": "application/json", "User-Agent": _USER_AGENT}
        if self.config.provider == "ollama_remote":
            base = (os.environ.get("OLLAMA_REMOTE_URL") or "").strip()
            if not base:
                raise LLMError("OLLAMA_REMOTE_URL is not set", "config")
            token = os.environ.get("OLLAMA_REMOTE_TOKEN")
            if token:
                headers["Authorization"] = f"Bearer {token}"
            headers["ngrok-skip-browser-warning"] = "1"
            return base.rstrip("/") + "/api/chat", headers, max(self.config.timeout_s, 240)
        return _LOCAL + "/api/chat", headers, self.config.timeout_s

    def _payload(self, system, user, schema) -> dict:
        return {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "format": _format(schema),
            "think": False,
            "stream": False,
            "keep_alive": self.config.keep_alive,
            "options": {
                "temperature": self.config.temperature,
                "seed": self.config.seed,
                "num_ctx": self.config.num_ctx,
                "num_predict": self.config.num_predict,
            },
        }

    def _raise_wire(self, exc: WireError) -> None:
        if exc.kind == "timeout":
            raise LLMError("the model call timed out", "timeout") from None
        if self.config.provider == "ollama_remote":
            raise LLMError("the remote Ollama tunnel is not reachable; update OLLAMA_REMOTE_URL", "transport") from None
        raise LLMError("Ollama is not reachable at localhost:11434", "transport") from None

    def _read(self, status: int, headers: dict, raw: bytes) -> str:
        text = raw.decode("utf-8", errors="replace")
        ctype = header_value(headers, "Content-Type").lower()
        remote = self.config.provider == "ollama_remote"
        html = text.lstrip().startswith("<") or "text/html" in ctype
        if html:
            if remote:
                raise LLMError("the tunnel returned an HTML page, not JSON", "transport")
            raise LLMError("Ollama returned an HTML page, not JSON", "transport")
        if remote and (status in (502, 504) or "ERR_NGROK" in text):
            raise LLMError("the remote Ollama tunnel is not reachable; update OLLAMA_REMOTE_URL", "transport")
        if status == 404 and not remote:
            raise LLMError(f"run ollama pull {self.model}", "http")
        if status >= 400:
            raise LLMError(f"Ollama returned HTTP {status}", "http")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            raise LLMError("Ollama returned a response that is not JSON", "bad_output") from None
        count = payload.get("prompt_eval_count")
        LOG.info("ollama prompt_eval_count=%s eval_count=%s", count, payload.get("eval_count"))
        if count is not None and int(count) >= self.config.num_ctx - 32:
            raise LLMError(
                f"the prompt was truncated before the model answered (prompt_eval_count={int(count)} num_ctx={self.config.num_ctx})",
                "truncated",
            )
        message = payload.get("message") if isinstance(payload.get("message"), dict) else {}
        content = message.get("content") if isinstance(message.get("content"), str) else ""
        return extract_json(content)


def _format(schema):
    """Ollama's format field is the schema itself. A Groq response_format wrapper is unwrapped."""
    if not isinstance(schema, dict):
        return OUTPUT_SCHEMA
    inner = schema.get("json_schema")
    if schema.get("type") == "json_schema" and isinstance(inner, dict) and "schema" in inner:
        return inner["schema"]
    return schema
