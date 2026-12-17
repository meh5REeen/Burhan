"""Clause-judge LLM clients. No network: urllib.request.urlopen is patched."""
import io
import json
import logging
import urllib.error
import urllib.request
from http.client import HTTPMessage

import pytest

from backend.modules.legal_intelligence.compliance.config import JudgeConfig
from backend.modules.legal_intelligence.compliance.llm import FakeClient, LLMError, get_client
from backend.modules.legal_intelligence.compliance.llm import guard
from backend.modules.legal_intelligence.compliance.llm.groq import GroqClient
from backend.modules.legal_intelligence.compliance.llm.ollama import OllamaClient
from backend.modules.legal_intelligence.compliance.schema import OUTPUT_SCHEMA

KEY = "skPlantedGroqSecret9f3a2c1bXXXX"
TOKEN = "tokPlantedOllamaSecret9f3a2c1b"
SUB = "plantedsubdomain12345"
REMOTE = f"https://{SUB}.ngrok-free.app"
LOGGER = "backend.modules.legal_intelligence.compliance.llm"


class Resp:
    def __init__(self, status, body, headers=None):
        self.status = status
        self.headers = headers or {"Content-Type": "application/json"}
        self._body = body if isinstance(body, bytes) else body.encode("utf-8")

    def read(self):
        return self._body

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _http_error(status, body=b"", headers=None, url="https://api.groq.com/openai/v1/chat/completions"):
    hdr = HTTPMessage()
    for key, value in (headers or {}).items():
        hdr.add_header(key, value)
    raw = body if isinstance(body, bytes) else body.encode("utf-8")
    return urllib.error.HTTPError(url, status, "err", hdr, io.BytesIO(raw))


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for name in ("GROQ_API_KEY", "GROQ_API_KEY_2", "OLLAMA_REMOTE_TOKEN", "OLLAMA_REMOTE_URL", "ALLOW_EXTERNAL_LLM"):
        monkeypatch.delenv(name, raising=False)
    guard._notice_printed = False


def plant(monkeypatch, *, key=True, token=True, url=True, allow=True):
    if key:
        monkeypatch.setenv("GROQ_API_KEY", KEY)
    if token:
        monkeypatch.setenv("OLLAMA_REMOTE_TOKEN", TOKEN)
    if url:
        monkeypatch.setenv("OLLAMA_REMOTE_URL", REMOTE)
    if allow:
        monkeypatch.setenv("ALLOW_EXTERNAL_LLM", "1")


def watch(caplog):
    caplog.set_level(logging.DEBUG, logger=LOGGER)


def assert_clean(caplog, capsys, *extra):
    captured = capsys.readouterr()
    blob = "\n".join([caplog.text, captured.out, captured.err, *(str(item) for item in extra)])
    assert KEY not in blob
    assert TOKEN not in blob
    assert SUB not in blob
    return captured


def _ollama_body(content, prompt_eval_count=10, thinking="chain of thought that must stay hidden"):
    return json.dumps({
        "message": {"role": "assistant", "content": content, "thinking": thinking},
        "prompt_eval_count": prompt_eval_count,
        "eval_count": 4,
    })


def _groq_body(content):
    return json.dumps({"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]})


def test_error_message_is_redacted_at_construction(monkeypatch, caplog, capsys):
    plant(monkeypatch)
    watch(caplog)
    err = LLMError(f"auth failed {KEY} bearer {TOKEN} at {REMOTE}/v1", "http")
    assert err.kind == "http"
    assert_clean(caplog, capsys, err)
    assert "[redacted]" in str(err)


def test_redact_and_safe_host_cover_bearer_ngrok_and_long_tokens(monkeypatch):
    plant(monkeypatch)
    from backend.modules.legal_intelligence.compliance.llm.guard import redact, safe_host

    assert redact(f"see {KEY}") == "see [redacted]"
    assert redact("Authorization: Bearer abcdefghij0123456789xxxx") == "Authorization: Bearer [redacted]"
    assert redact("see https://abc.ngrok-free.app/foo?x=1") == "see https://[redacted].ngrok-free.app/..."
    assert redact("id " + ("ab" * 10) + " ok") == "id [redacted] ok"
    assert redact("the remote Ollama tunnel is not reachable; update OLLAMA_REMOTE_URL") == (
        "the remote Ollama tunnel is not reachable; update OLLAMA_REMOTE_URL"
    )
    assert safe_host("https://api.groq.com/openai/v1/chat/completions") == "api.groq.com"
    assert safe_host(REMOTE + "/api/chat") == "[redacted].ngrok-free.app"
    assert safe_host("http://localhost:11434") == "localhost:11434"


def test_factory_returns_fake_and_fake_records_calls(monkeypatch):
    def explode(*args, **kwargs):
        raise AssertionError("network")

    monkeypatch.setattr(urllib.request, "urlopen", explode)
    client = get_client(JudgeConfig())
    assert isinstance(client, FakeClient)
    schema = {"type": "object"}
    assert client.complete("sys", "user", schema) == '{"findings": []}'
    scripted = FakeClient(responses=['{"findings": [1]}'])
    assert scripted.complete("a", "b", schema) == '{"findings": [1]}'
    assert scripted.complete("a", "b", schema) == '{"findings": []}'
    assert scripted.calls == [("a", "b", schema), ("a", "b", schema)]
    failing = FakeClient(raise_on_call=LLMError("stopped", "timeout"))
    with pytest.raises(LLMError) as caught:
        failing.complete("a", "b", schema)
    assert caught.value.kind == "timeout"
    assert failing.calls == [("a", "b", schema)]


def test_factory_refuses_external_without_the_flag_and_allows_local():
    for provider in ("groq", "ollama_remote"):
        with pytest.raises(LLMError) as caught:
            get_client(JudgeConfig(provider=provider, model="m", allow_external=True))
        assert caught.value.kind == "config"
    client = get_client(JudgeConfig(provider="ollama_local", model="qwen3.5:9b"))
    assert client.name == "ollama_local" and client.model == "qwen3.5:9b"


@pytest.mark.parametrize("raw", ["true", "yes", "True", "on", ""])
def test_only_the_literal_1_enables_external(monkeypatch, raw):
    monkeypatch.setenv("ALLOW_EXTERNAL_LLM", raw)
    with pytest.raises(LLMError) as caught:
        get_client(JudgeConfig(provider="groq", model="openai/gpt-oss-20b", allow_external=True))
    assert caught.value.kind == "config"
    with pytest.raises(LLMError):
        get_client(JudgeConfig(provider="ollama_remote", model="qwen3.5:9b", allow_external=True))


def test_literal_1_allows_groq_and_remote(monkeypatch):
    monkeypatch.setenv("ALLOW_EXTERNAL_LLM", "1")
    assert get_client(JudgeConfig(provider="groq", model="openai/gpt-oss-20b")).name == "groq"
    assert get_client(JudgeConfig(provider="ollama_remote", model="qwen3.5:9b")).name == "ollama_remote"


def test_notice_names_provider_model_and_host_and_prints_once(capsys):
    config = JudgeConfig(provider="groq", model="openai/gpt-oss-20b")
    first = guard.notice(config, "api.groq.com")
    second = guard.notice(config, "api.groq.com")
    err = capsys.readouterr().err
    assert err.count("EXTERNAL LLM:") == 1
    assert first == second
    assert "provider=groq" in first
    assert "model=openai/gpt-oss-20b" in first
    assert "host=api.groq.com" in first
    assert "are being sent off this machine" in first


def _capture(monkeypatch, handler):
    seen = []

    def urlopen(req, timeout=None):
        seen.append((req, timeout))
        result = handler(req, timeout)
        if isinstance(result, BaseException):
            raise result
        return result

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return seen


def _headers(req):
    return {key.lower(): value for key, value in req.header_items()}


def test_ollama_body_puts_schema_think_and_options_in_the_right_places(monkeypatch):
    cfg = JudgeConfig(provider="ollama_local", model="qwen3.5:9b", timeout_s=12)
    seen = _capture(monkeypatch, lambda req, timeout: Resp(200, _ollama_body('{"findings": []}')))
    client = OllamaClient(cfg)
    assert client.complete("SYS", "USER", OUTPUT_SCHEMA) == '{"findings": []}'
    req, timeout = seen[0]
    body = json.loads(req.data.decode())
    assert req.full_url == "http://localhost:11434/api/chat"
    assert timeout == 12
    assert body["model"] == "qwen3.5:9b"
    assert body["think"] is False
    assert body["stream"] is False
    assert body["format"] == OUTPUT_SCHEMA
    assert body["keep_alive"] == cfg.keep_alive
    assert body["options"] == {"temperature": cfg.temperature, "seed": cfg.seed, "num_ctx": cfg.num_ctx, "num_predict": cfg.num_predict}
    assert body["messages"] == [{"role": "system", "content": "SYS"}, {"role": "user", "content": "USER"}]
    assert "temperature" not in body


def test_remote_sends_both_ngrok_headers_and_the_notice_hides_the_host(monkeypatch, caplog, capsys):
    plant(monkeypatch)
    watch(caplog)
    cfg = JudgeConfig(provider="ollama_remote", model="qwen3.5:9b", timeout_s=12)

    def handler(req, timeout):
        return Resp(200, _ollama_body('{"findings": []}'))

    seen = _capture(monkeypatch, handler)
    client = OllamaClient(cfg)
    assert client.complete("SYS", "USER", OUTPUT_SCHEMA) == '{"findings": []}'
    client.complete("SYS", "USER", OUTPUT_SCHEMA)
    req, timeout = seen[0]
    headers = _headers(req)
    assert headers["ngrok-skip-browser-warning"] == "1"
    assert headers["user-agent"] == "burhan-clause-judge/1"
    assert headers["authorization"] == f"Bearer {TOKEN}"
    assert req.full_url == REMOTE + "/api/chat"
    assert timeout == 240
    body = json.loads(req.data.decode())
    assert body["think"] is False and body["format"] == OUTPUT_SCHEMA and body["keep_alive"] == "30m"
    captured = assert_clean(caplog, capsys)
    assert captured.err.count("EXTERNAL LLM:") == 1
    assert "host=[redacted].ngrok-free.app" in captured.err
    assert len(client.calls) == 2


def test_missing_remote_url_is_a_config_error(monkeypatch, caplog, capsys):
    plant(monkeypatch, url=False)
    watch(caplog)
    client = OllamaClient(JudgeConfig(provider="ollama_remote", model="qwen3.5:9b"))
    with pytest.raises(LLMError) as caught:
        client.complete("s", "u", OUTPUT_SCHEMA)
    assert caught.value.kind == "config"
    assert "OLLAMA_REMOTE_URL" in str(caught.value)
    assert_clean(caplog, capsys, caught.value)


def test_html_body_is_a_tunnel_error(monkeypatch, caplog, capsys):
    plant(monkeypatch)
    watch(caplog)
    page = f"<html><body>ERR_NGROK_6022 {KEY} {TOKEN}</body></html>"
    _capture(monkeypatch, lambda req, timeout: Resp(200, page, {"Content-Type": "text/html"}))
    client = OllamaClient(JudgeConfig(provider="ollama_remote", model="qwen3.5:9b"))
    with pytest.raises(LLMError) as caught:
        client.complete("s", "u", OUTPUT_SCHEMA)
    assert caught.value.kind == "transport"
    assert "the tunnel returned an HTML page, not JSON" in str(caught.value)
    assert_clean(caplog, capsys, caught.value)


def test_prompt_eval_count_at_num_ctx_is_truncated_and_think_is_stripped(monkeypatch, caplog, capsys):
    plant(monkeypatch, url=False)
    watch(caplog)
    cfg = JudgeConfig(provider="ollama_local", model="qwen3.5:9b", num_ctx=100)
    content = '<think>{"secret": "hidden"}</think>\n{"findings": []} trailing'
    _capture(monkeypatch, lambda req, timeout: Resp(200, _ollama_body(content, prompt_eval_count=67)))
    client = OllamaClient(cfg)
    shown = client.complete("s", "u", OUTPUT_SCHEMA)
    assert shown == '{"findings": []}'
    assert "secret" not in shown and "chain of thought" not in shown

    _capture(monkeypatch, lambda req, timeout: Resp(200, _ollama_body(content, prompt_eval_count=68, thinking=f"thought {TOKEN}")))
    with pytest.raises(LLMError) as caught:
        client.complete("s", "u", OUTPUT_SCHEMA)
    assert caught.value.kind == "truncated"
    assert "prompt_eval_count=68" in caplog.text
    assert_clean(caplog, capsys, caught.value)


def test_groq_request_uses_strict_json_schema(monkeypatch, caplog, capsys):
    plant(monkeypatch)
    watch(caplog)
    cfg = JudgeConfig(provider="groq", model="openai/gpt-oss-20b", temperature=0.0, seed=7, num_predict=700)
    seen = _capture(monkeypatch, lambda req, timeout: Resp(200, _groq_body('{"findings": []}')))
    client = GroqClient(cfg)
    assert client.complete("SYS", "USER", OUTPUT_SCHEMA) == '{"findings": []}'
    req, timeout = seen[0]
    body = json.loads(req.data.decode())
    assert req.full_url == "https://api.groq.com/openai/v1/chat/completions"
    assert timeout == cfg.timeout_s
    formed = body["response_format"]
    assert formed["type"] == "json_schema"
    assert formed["json_schema"]["name"] == "clause_findings"
    assert formed["json_schema"]["strict"] is True
    assert formed["json_schema"]["schema"] == OUTPUT_SCHEMA
    assert body["model"] == "openai/gpt-oss-20b"
    assert body["temperature"] == 0
    assert body["seed"] == 7
    assert body["max_tokens"] == 1700  # gpt-oss: answer budget + room for its hidden reasoning
    assert body["reasoning_effort"] == "low"
    assert client.rate_limited is False
    captured = assert_clean(caplog, capsys)
    assert "host=api.groq.com" in captured.err


def test_429_retries_once_then_succeeds_and_counts_as_one_call(monkeypatch, caplog, capsys):
    plant(monkeypatch)
    watch(caplog)
    attempts = {"n": 0}

    def handler(req, timeout):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise _http_error(429, f'{{"error":"{KEY}"}}', {"Retry-After": "12", "x-ratelimit-remaining": "0"})
        return Resp(200, _groq_body('{"findings": []}'))

    _capture(monkeypatch, handler)
    slept = []
    monkeypatch.setattr("backend.modules.legal_intelligence.compliance.llm.groq.time.sleep", lambda seconds: slept.append(seconds))
    client = GroqClient(JudgeConfig(provider="groq", model="openai/gpt-oss-20b"))
    assert client.complete("s", "u", OUTPUT_SCHEMA) == '{"findings": []}'
    assert attempts["n"] == 2
    assert slept == [12]
    assert len(client.calls) == 1
    assert client.rate_limited is True
    assert "x-ratelimit-remaining" in caplog.text
    assert_clean(caplog, capsys)


def test_second_429_raises_rate_limit(monkeypatch, caplog, capsys):
    plant(monkeypatch)
    watch(caplog)
    attempts = {"n": 0}

    def handler(req, timeout):
        attempts["n"] += 1
        raise _http_error(429, f"slow down {TOKEN}", {"Retry-After": "90"})

    _capture(monkeypatch, handler)
    slept = []
    monkeypatch.setattr("backend.modules.legal_intelligence.compliance.llm.groq.time.sleep", lambda seconds: slept.append(seconds))
    client = GroqClient(JudgeConfig(provider="groq", model="openai/gpt-oss-20b"))
    with pytest.raises(LLMError) as caught:
        client.complete("s", "u", OUTPUT_SCHEMA)
    assert caught.value.kind == "rate_limit"
    assert attempts["n"] == 2
    assert slept == [30]
    assert len(client.calls) == 1
    assert_clean(caplog, capsys, caught.value)


def test_a_rate_limited_key_falls_back_to_the_second_key_without_waiting(monkeypatch, caplog, capsys):
    plant(monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY_2", "second-key-0123456789abcdefXYZ")
    watch(caplog)
    used = []

    def handler(req, timeout):
        used.append(req.get_header("Authorization"))
        if len(used) == 1:
            raise _http_error(429, "slow", {"Retry-After": "12"})
        return Resp(200, _groq_body('{"findings": []}'))

    _capture(monkeypatch, handler)
    slept = []
    monkeypatch.setattr("backend.modules.legal_intelligence.compliance.llm.groq.time.sleep", lambda seconds: slept.append(seconds))
    client = GroqClient(JudgeConfig(provider="groq", model="openai/gpt-oss-20b"))
    assert client.complete("s", "u", OUTPUT_SCHEMA) == '{"findings": []}'
    assert used == [f"Bearer {KEY}", "Bearer second-key-0123456789abcdefXYZ"] and slept == []
    client.complete("s", "u", OUTPUT_SCHEMA)                       # the next call starts with the key that worked
    assert used[2] == "Bearer second-key-0123456789abcdefXYZ"
    assert "second-key-0123456789abcdefXYZ" not in caplog.text + capsys.readouterr().err


def test_when_both_keys_are_limited_it_waits_once_then_raises(monkeypatch, caplog, capsys):
    plant(monkeypatch)
    monkeypatch.setenv("GROQ_API_KEY_2", "second-key-0123456789abcdefXYZ")
    attempts = {"n": 0}

    def handler(req, timeout):
        attempts["n"] += 1
        raise _http_error(429, "slow", {"Retry-After": "5"})

    _capture(monkeypatch, handler)
    slept = []
    monkeypatch.setattr("backend.modules.legal_intelligence.compliance.llm.groq.time.sleep", lambda seconds: slept.append(seconds))
    client = GroqClient(JudgeConfig(provider="groq", model="openai/gpt-oss-20b"))
    with pytest.raises(LLMError) as caught:
        client.complete("s", "u", OUTPUT_SCHEMA)
    assert caught.value.kind == "rate_limit" and attempts["n"] == 3 and slept == [5]


@pytest.mark.parametrize("provider", ["groq", "ollama_local", "ollama_remote"])
def test_timeout_transport_and_http_errors_hide_secrets(monkeypatch, caplog, capsys, provider):
    plant(monkeypatch)
    watch(caplog)
    cfg = JudgeConfig(provider=provider, model="m")
    client = GroqClient(cfg) if provider == "groq" else OllamaClient(cfg)
    failures = [
        TimeoutError(f"timed out {KEY} {TOKEN}"),
        urllib.error.URLError(OSError(f"connection refused {REMOTE} {KEY}")),
    ]
    if provider == "groq":
        failures.append(_http_error(500, f"bad {KEY}"))
    elif provider == "ollama_remote":
        failures.append(Resp(502, f"ERR_NGROK_6022 {TOKEN}"))
    else:
        failures.append(Resp(404, f"missing {KEY}"))
    for failure in failures:
        _capture(monkeypatch, lambda req, timeout, failure=failure: failure)
        with pytest.raises(LLMError) as caught:
            client.complete("s", "u", OUTPUT_SCHEMA)
        assert caught.value.kind in {"timeout", "transport", "http"}
        assert_clean(caplog, capsys, caught.value)


def test_local_404_says_to_pull_the_model(monkeypatch, caplog, capsys):
    plant(monkeypatch)
    watch(caplog)
    _capture(monkeypatch, lambda req, timeout: Resp(404, f"no such model {KEY}"))
    client = OllamaClient(JudgeConfig(provider="ollama_local", model="qwen3.5:9b"))
    with pytest.raises(LLMError) as caught:
        client.complete("s", "u", OUTPUT_SCHEMA)
    assert "run ollama pull qwen3.5:9b" in str(caught.value)
    assert_clean(caplog, capsys, caught.value)


def test_missing_groq_key_names_the_variable_only(monkeypatch, caplog, capsys):
    plant(monkeypatch, key=False)
    watch(caplog)
    client = GroqClient(JudgeConfig(provider="groq", model="openai/gpt-oss-20b"))
    with pytest.raises(LLMError) as caught:
        client.complete("s", "u", OUTPUT_SCHEMA)
    assert caught.value.kind == "config"
    assert str(caught.value) == "GROQ_API_KEY is not set"
    assert_clean(caplog, capsys, caught.value)


def test_remote_without_a_token_still_sends_the_ngrok_headers(monkeypatch):
    plant(monkeypatch, token=False)
    seen = _capture(monkeypatch, lambda req, timeout: Resp(200, _ollama_body('{"findings": []}')))
    OllamaClient(JudgeConfig(provider="ollama_remote", model="qwen3.5:9b")).complete("s", "u", OUTPUT_SCHEMA)
    headers = _headers(seen[0][0])
    assert headers["ngrok-skip-browser-warning"] == "1"
    assert headers["user-agent"] == "burhan-clause-judge/1"
    assert "authorization" not in headers
