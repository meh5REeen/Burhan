"""Step 8: one call per clause, cache only verified answers, no call below the cosine floor."""
import importlib.util
import json
import logging
from pathlib import Path

import pytest

from backend.modules.legal_intelligence.compliance import cache
from backend.modules.legal_intelligence.compliance.config import JudgeConfig
from backend.modules.legal_intelligence.compliance.judge import judge_clause, judge_clauses, preview_prompt
from backend.modules.legal_intelligence.compliance.llm.base import LLMError
from backend.modules.legal_intelligence.compliance.llm.fake import FakeClient
from backend.modules.legal_intelligence.compliance.prompt import PROMPT_VERSION, SYSTEM_PROMPT
from backend.modules.legal_intelligence.compliance.types import (
    Candidate, ClauseInput, ContextBlock, ContractProfile,
)

ROOT = Path(__file__).resolve().parents[4]
LAW = "No adult shall work more than nine hours in a day at all."
SECRET = "secret workshop zz9"


def _config(tmp_path, **overrides) -> JudgeConfig:
    values = {"provider": "fake", "model": "m", "cache_dir": str(tmp_path)}
    values.update(overrides)
    return JudgeConfig(**values)


def _clause(text=f"The employee works in the {SECRET}.", clause_id="c1") -> ClauseInput:
    return ClauseInput(clause_id, text)


def _candidate(cosine=0.9, section_key="act:S1") -> Candidate:
    return Candidate(
        section_key=section_key, version_id="v1", act_id="act", act_title="The Factories Act, 1934",
        section_no="34", heading="Weekly hours", category="Labour", is_schedule=False, is_omitted_stub=False,
        text_flag=None, load_status="complete", source_gaps=None, section_sha256="sha", section_chars=len(LAW),
        chunked=False, cosine=cosine, kw_rank=None, kw_score=None, rrf=0.5,
    )


def _block(text=LAW, section_key="act:S1") -> ContextBlock:
    return ContextBlock(section_key, "The Factories Act, 1934 §34 - Weekly hours", text, False, (), 1, 12, "verbatim_section")


def _patch(monkeypatch, cosine=0.9, text=LAW):
    monkeypatch.setattr(
        "backend.modules.legal_intelligence.compliance.judge.clause_search",
        lambda *args, **kwargs: [_candidate(cosine)],
    )
    monkeypatch.setattr(
        "backend.modules.legal_intelligence.compliance.judge.build_blocks",
        lambda *args, **kwargs: [_block(text)],
    )
    monkeypatch.setattr(
        "backend.modules.legal_intelligence.compliance.judge.applicability_blocks",
        lambda *args, **kwargs: [],
    )


def _script(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_exactly_one_call_per_clause(monkeypatch, tmp_path):
    _patch(monkeypatch)
    client = FakeClient(model="m")
    profile = ContractProfile("employment")
    results = judge_clauses(
        None, [_clause("First clause about hours."), _clause("Second clause about wages.", "c2")],
        profile, None, client=client, config=_config(tmp_path),
    )
    assert len(client.calls) == 2
    assert len(results) == 2
    assert all(item.llm_called for item in results)


def test_no_call_below_the_threshold(monkeypatch, tmp_path):
    blocks = {"n": 0}

    def build_blocks(*args, **kwargs):
        blocks["n"] += 1
        return []

    _patch(monkeypatch, cosine=0.1)
    monkeypatch.setattr("backend.modules.legal_intelligence.compliance.judge.build_blocks", build_blocks)
    client = FakeClient(raise_on_call=AssertionError("the model was called"))
    result = judge_clause(None, _clause(), ContractProfile("employment"), None, client=client, config=_config(tmp_path))
    assert client.calls == []
    assert blocks["n"] == 0
    assert result.llm_called is False
    assert result.overall == "needs_review"


def test_second_identical_call_is_served_from_cache(monkeypatch, tmp_path):
    _patch(monkeypatch)
    client = FakeClient(model="m")
    config = _config(tmp_path)
    profile = ContractProfile("employment")
    clause = _clause()
    first = judge_clause(None, clause, profile, None, client=client, config=config)
    second = judge_clause(None, clause, profile, None, client=client, config=config)
    assert len(client.calls) == 1
    assert first.cached is False
    assert second.cached is True
    stored = list(tmp_path.rglob("*.json"))
    assert stored
    assert SECRET not in stored[0].read_text(encoding="utf-8")


def test_key_changes_with_prompt_version_and_shown_law():
    base = cache.key("fake", "m", PROMPT_VERSION, SYSTEM_PROMPT, "user")
    assert base != cache.key("fake", "m", PROMPT_VERSION + "-next", SYSTEM_PROMPT, "user")
    assert base != cache.key("fake", "m", PROMPT_VERSION, SYSTEM_PROMPT, "user\n" + LAW)


def test_a_changed_excerpt_is_not_a_cache_hit(monkeypatch, tmp_path):
    texts = {"body": LAW}

    def build_blocks(*args, **kwargs):
        return [_block(texts["body"])]

    _patch(monkeypatch)
    monkeypatch.setattr("backend.modules.legal_intelligence.compliance.judge.build_blocks", build_blocks)
    client = FakeClient(model="m")
    config = _config(tmp_path)
    profile = ContractProfile("employment")
    judge_clause(None, _clause(), profile, None, client=client, config=config)
    texts["body"] = LAW + " A later sentence changes the excerpt."
    judge_clause(None, _clause(), profile, None, client=client, config=config)
    assert len(client.calls) == 2


def test_a_provider_error_is_not_cached(monkeypatch, tmp_path):
    _patch(monkeypatch)
    client = FakeClient(raise_on_call=LLMError("the model call timed out", "timeout"))
    result = judge_clause(None, _clause(), ContractProfile("employment"), None, client=client, config=_config(tmp_path))
    assert result.overall == "needs_review"
    assert result.error.startswith("timeout:")
    assert result.llm_called is True
    assert list(tmp_path.rglob("*.json")) == []


def test_an_unverified_quote_is_not_cached(monkeypatch, tmp_path):
    _patch(monkeypatch)
    raw = json.dumps({"findings": [{
        "quote": "this sentence is not in the excerpt",
        "section_key": "act:S1",
        "verdict": "conflicts",
        "explanation": "The hours differ.",
    }]})
    client = FakeClient(responses=[raw])
    result = judge_clause(None, _clause(), ContractProfile("employment"), None, client=client, config=_config(tmp_path))
    assert result.findings
    assert result.findings[0].quote_verified is False
    assert list(tmp_path.rglob("*.json")) == []


def test_malformed_json_needs_review_and_does_not_raise(monkeypatch, tmp_path):
    _patch(monkeypatch)
    client = FakeClient(responses=["nope"])
    result = judge_clause(None, _clause(), ContractProfile("employment"), None, client=client, config=_config(tmp_path))
    assert result.overall == "needs_review"
    assert "unparseable" in result.error


def test_a_plain_error_is_not_retried(monkeypatch, tmp_path):
    _patch(monkeypatch)
    client = FakeClient(raise_on_call=LLMError("Ollama returned HTTP 500", "http"))
    judge_clause(None, _clause(), ContractProfile("employment"), None, client=client, config=_config(tmp_path))
    assert len(client.calls) == 1
    assert list(tmp_path.rglob("*.json")) == []


def test_the_log_line_does_not_contain_the_clause_text(monkeypatch, tmp_path, caplog):
    _patch(monkeypatch)
    with caplog.at_level(logging.INFO, logger="backend.modules.legal_intelligence.compliance.judge"):
        result = judge_clause(None, _clause(), ContractProfile("employment"), None, client=FakeClient(), config=_config(tmp_path))
    assert SECRET not in caplog.text
    assert result.provider == "fake"
    assert result.model == "m"


def test_show_prompt_does_not_construct_a_client(monkeypatch, capsys):
    def boom(*args, **kwargs):
        raise AssertionError("a client was constructed")

    _patch(monkeypatch)
    monkeypatch.setattr("backend.modules.legal_intelligence.compliance.judge.get_client", boom)
    monkeypatch.setattr("backend.modules.legal_intelligence.compliance.llm.factory.get_client", boom)
    monkeypatch.setattr("backend.database.postgresql.connect", lambda: object())
    monkeypatch.setattr(
        "backend.modules.legal_intelligence.corpus_indexing.pipeline.embed.Embedder",
        lambda: object(),
    )
    script = _script("check_clause")
    code = script.main(["--text", "The Employee shall work 60 hours per week.", "--type", "employment", "--show-prompt"])
    assert code == 0
    out = capsys.readouterr().out
    assert "60 hours per week" in out
    assert "unit hours" in out
    view = preview_prompt(None, ClauseInput("c", "The Employee shall work 60 hours per week."), ContractProfile("employment"), None)
    assert "60 hours per week" in view["user"]
    assert view["system"] == SYSTEM_PROMPT


def test_eval_set_covers_every_required_kind_and_is_not_lawyer_reviewed():
    payload = json.loads((ROOT / "temp_data" / "clause_eval.json").read_text(encoding="utf-8"))
    assert payload["lawyer_reviewed"] is False
    rows = payload["clauses"]
    assert 15 <= len(rows) <= 30
    kinds = {row["kind"] for row in rows}
    required = {
        "clear_conflict", "compliant", "law_does_not_apply", "conflict_in_a_late_chunk",
        "proviso_reverses_the_rule", "missing_profile_fact", "out_of_corpus", "two_issues",
    }
    assert required <= kinds


def test_edge_cases_are_separate_from_the_main_set():
    payload = json.loads((ROOT / "temp_data" / "clause_edge_cases.json").read_text(encoding="utf-8"))
    main = json.loads((ROOT / "temp_data" / "clause_eval.json").read_text(encoding="utf-8"))
    assert payload["lawyer_reviewed"] is False
    rows = payload["clauses"]
    assert 10 <= len(rows) <= 20
    assert len({row["id"] for row in rows}) == len(rows)
    main_text = {row["text"] for row in main["clauses"]}
    for row in rows:
        assert row["id"].startswith("E")
        assert row["text"].strip()
        assert row["text"] not in main_text
        assert row["expect_overall"] in {"conflicts", "compliant", "needs_review"}
        assert row["why"].strip()
        assert row["look_for"].strip()


def test_miss_causes_follow_the_documented_order():
    script = _script("eval_clauses")
    flags = dict(act_in_db=False, data_problem=True, retrieved=True, in_top_n=False, shared_words=0, shown=True, words_in_parts=False)
    assert script.miss_cause(**flags) == "law_not_in_db"
    flags["act_in_db"] = True
    assert script.miss_cause(**flags) == "data_problem"
    flags["data_problem"] = False
    assert script.miss_cause(**flags) == "ranking"
    flags["retrieved"] = False
    flags["in_top_n"] = True
    assert script.miss_cause(**flags) == "wording_gap"
    flags["retrieved"] = True
    flags["in_top_n"] = True
    flags["shared_words"] = 4
    assert script.miss_cause(**flags) == "wrong_chunk"
    flags["words_in_parts"] = True
    flags["shown"] = False
    flags["retrieved"] = False
    flags["shared_words"] = 3
    assert script.miss_cause(**flags) == "wording_gap"


def test_a_final_report_name_is_refused_unless_the_provider_is_ollama():
    script = _script("eval_clauses")
    with pytest.raises(SystemExit):
        script.refuse_report_name("data/clause_eval_final.json", "fake")
    script.refuse_report_name("data/clause_eval_final.json", "ollama_local")
    script.refuse_report_name("data/clause_eval_report.json", "fake")
