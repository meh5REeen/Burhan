"""Clause-judge foundations: config, frozen types, and the output schema. No database and no network."""
import dataclasses
import os
from pathlib import Path

import pytest

from backend.modules.legal_intelligence.compliance.config import PROVIDERS, JudgeConfig
from backend.modules.legal_intelligence.compliance.schema import OUTPUT_SCHEMA, groq_response_format, ollama_format
from backend.modules.legal_intelligence.compliance.types import (
    Candidate, Chunk, ClauseInput, ClauseResult, ContextBlock, ContractProfile, Finding,
)

_SECRET_VARS = ("GROQ_API_KEY", "OLLAMA_REMOTE_TOKEN", "OLLAMA_REMOTE_URL")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith("JUDGE_") or key in ("LLM_PROVIDER", "LLM_MODEL", "ALLOW_EXTERNAL_LLM", *_SECRET_VARS):
            monkeypatch.delenv(key, raising=False)


def test_defaults_are_fake_and_offline():
    for cfg in (JudgeConfig(), JudgeConfig.from_env()):
        assert cfg.provider == "fake" and cfg.allow_external is False
        assert cfg.model == "" and cfg.top_n == 6 and cfg.min_cosine == 0.56 and cfg.weak_cosine == 0.62
    assert set(PROVIDERS) == {"groq", "ollama_remote", "ollama_local", "fake"}


def test_only_the_literal_1_allows_an_external_provider(monkeypatch):
    for raw in ("true", "yes", "True", "on", ""):
        monkeypatch.setenv("ALLOW_EXTERNAL_LLM", raw)
        assert JudgeConfig.from_env().allow_external is False
    monkeypatch.setenv("ALLOW_EXTERNAL_LLM", "1")
    assert JudgeConfig.from_env().allow_external is True


def test_unknown_provider_raises_naming_the_var(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        JudgeConfig.from_env()
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        JudgeConfig(provider="openai")


def test_from_env_applies_judge_settings_and_overrides(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama_local")
    monkeypatch.setenv("LLM_MODEL", "qwen3.5:9b")
    monkeypatch.setenv("JUDGE_TOP_N", "4")
    monkeypatch.setenv("JUDGE_MIN_COSINE", "0.4")
    monkeypatch.setenv("JUDGE_CACHE_DIR", "data/other_cache")
    cfg = JudgeConfig.from_env()
    assert cfg.provider == "ollama_local" and cfg.model == "qwen3.5:9b"
    assert cfg.top_n == 4 and cfg.min_cosine == 0.4 and cfg.cache_dir == "data/other_cache"
    over = JudgeConfig.from_env(top_n=9, provider="fake")
    assert over.top_n == 9 and over.provider == "fake" and over.model == "qwen3.5:9b"


def test_config_holds_no_planted_secret(monkeypatch):
    planted = "sk-planted-secret-9f3a2c1b"
    monkeypatch.setenv("GROQ_API_KEY", planted)
    monkeypatch.setenv("OLLAMA_REMOTE_TOKEN", planted + "-token")
    monkeypatch.setenv("OLLAMA_REMOTE_URL", "https://tunnel.example/" + planted)
    cfg = JudgeConfig.from_env(model="qwen3.5:9b", cache_dir="data/clause_cache")
    blob = repr(cfg) + str(cfg)
    assert planted not in blob
    for field in dataclasses.fields(cfg):
        assert planted not in str(getattr(cfg, field.name))
    root = Path(__file__).resolve().parents[1] / "compliance"
    for path in root.glob("*.py"):
        assert planted not in path.read_text(encoding="utf-8")
        text = path.read_text(encoding="utf-8")
        for name in _SECRET_VARS:
            assert name not in text


def _objects(node):
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield node
        for value in node.values():
            yield from _objects(value)
    elif isinstance(node, list):
        for item in node:
            yield from _objects(item)


def test_schema_is_strict_mode_legal():
    found = list(_objects(OUTPUT_SCHEMA))
    assert found, "schema has no object"
    for obj in found:
        assert obj["additionalProperties"] is False
        assert set(obj["required"]) == set(obj["properties"])
    wrapped = groq_response_format()
    assert wrapped["type"] == "json_schema" and wrapped["json_schema"]["strict"] is True
    assert wrapped["json_schema"]["schema"] is OUTPUT_SCHEMA
    assert ollama_format() is OUTPUT_SCHEMA


def test_quote_is_the_first_property_and_at_most_three_findings():
    findings = OUTPUT_SCHEMA["properties"]["findings"]
    item = findings["items"]
    assert next(iter(item["properties"])) == "quote"
    assert item["required"][0] == "quote"
    assert findings["maxItems"] == 3
    assert item["properties"]["verdict"]["enum"] == ["conflicts", "compliant", "needs_review"]


def test_types_are_frozen():
    samples = [
        JudgeConfig(),
        ClauseInput("c1", "The employee shall work sixty hours."),
        ContractProfile("employment", parties=("Employer", "Employee")),
        Chunk(1, 3, "(1) scope.", "body text", 12, cosine=0.5, kw_rank=2),
        Candidate("A:S1", "A:S1:v1", "A", "The Act", "1", "Hours", "Labour",
                  False, False, None, "complete", None, "sha", 40, False, 0.7, 1, 0.2, 0.09),
        ContextBlock("A:S1", "The Act §1", "shown", False, (1,), 1, 20, "verbatim_section"),
        Finding("quoted words here", "A:S1", "needs_review", "not settled"),
        ClauseResult("c1", "needs_review", "checked", (), (), None, "fake", "", "clause-judge-1", False, False),
    ]
    for obj in samples:
        assert obj.__dataclass_params__.frozen
        name = next(iter(dataclasses.fields(obj))).name
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(obj, name, "changed")
