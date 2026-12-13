"""Groq chat completions. This is the only Groq code; removing the provider starts here.

The only retry in the clause judge: one sleep and one repeat after HTTP 429. A second 429 raises.
"""
import json
import os
import time

from backend.modules.legal_intelligence.compliance.llm.base import LOG, LLMClient, LLMError, WireError, extract_json, header_value, post_json
from backend.modules.legal_intelligence.compliance.llm.guard import check, notice, redact, safe_host
from backend.modules.legal_intelligence.compliance.schema import OUTPUT_SCHEMA

_URL = "https://api.groq.com/openai/v1/chat/completions"
_USER_AGENT = "burhan-clause-judge/1"


class GroqClient(LLMClient):
    def __init__(self, config):
        self.name = "groq"
        self.model = config.model
        self.config = config
        self.calls = []
        self.rate_limited = False

    def complete(self, system, user, schema) -> str:
        self.calls.append((system, user, schema))
        check(self.config)
        key = os.environ.get("GROQ_API_KEY")
        if not key:
            raise LLMError("GROQ_API_KEY is not set", "config")
        notice(self.config, safe_host(_URL))
        payload = self._payload(system, user, schema)
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "User-Agent": _USER_AGENT,
        }
        status, response_headers, raw = self._attempt(payload, headers)
        self._log_limits(response_headers)
        if status == 429:
            self.rate_limited = True
            time.sleep(_retry_after(response_headers))
            status, response_headers, raw = self._attempt(payload, headers)
            self._log_limits(response_headers)
            if status == 429:
                raise LLMError("Groq rate limit persisted after one retry", "rate_limit")
        return self._read(status, raw)

    def _payload(self, system, user, schema) -> dict:
        payload = {
            "model": self.model,
            "temperature": self.config.temperature,
            "seed": self.config.seed,
            "max_tokens": self.config.num_predict,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": _response_format(schema),
        }
        if "gpt-oss" in str(self.model):
            # Reasoning model: its hidden thinking tokens count against max_tokens, so at 700 the JSON was cut
            # off mid-answer (HTTP 400 json_validate_failed). Think briefly and leave room for the answer.
            payload["reasoning_effort"] = "low"
            payload["max_tokens"] = self.config.num_predict + 1000
        return payload

    def _attempt(self, payload: dict, headers: dict) -> tuple[int, dict, bytes]:
        try:
            return post_json(_URL, payload, headers, self.config.timeout_s)
        except WireError as exc:
            if exc.kind == "timeout":
                raise LLMError("the model call timed out", "timeout") from None
            raise LLMError("the model service is not reachable", "transport") from None

    def _read(self, status: int, raw: bytes) -> str:
        if status >= 400:
            raise LLMError(f"Groq request failed with HTTP {status}{_error_detail(raw)}", "http")
        text = raw.decode("utf-8", errors="replace")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            raise LLMError("Groq returned a response that is not JSON", "bad_output") from None
        choices = payload.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise LLMError("Groq returned no choices", "bad_output")
        choice = choices[0]
        if choice.get("finish_reason") == "length":
            raise LLMError("the model output was cut off", "truncated")
        message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
        content = message.get("content") if isinstance(message.get("content"), str) else ""
        return extract_json(content)

    def _log_limits(self, headers: dict) -> None:
        limits = {key: value for key, value in headers.items() if key.lower().startswith("x-ratelimit")}
        if limits:
            LOG.info("groq rate headers %s", redact(json.dumps(limits, sort_keys=True)))


def _error_detail(raw: bytes) -> str:
    """Groq's own error code and message (never the request or the model's draft), so a 400 says why. At most 200 characters."""
    try:
        error = json.loads(raw.decode("utf-8", errors="replace")).get("error") or {}
        text = f"{error.get('code') or error.get('type') or ''}: {error.get('message') or ''}".strip(": ")
    except Exception:
        return ""
    return f" ({' '.join(text.split())[:200]})" if text else ""


def _response_format(schema) -> dict:
    if not isinstance(schema, dict):
        schema = OUTPUT_SCHEMA
    if schema.get("type") == "json_schema":
        return schema
    return {
        "type": "json_schema",
        "json_schema": {"name": "clause_findings", "strict": True, "schema": schema},
    }


def _retry_after(headers: dict) -> int:
    raw = header_value(headers, "Retry-After")
    try:
        seconds = int(raw) if raw else 5
    except ValueError:
        seconds = 5
    return min(seconds, 30)
