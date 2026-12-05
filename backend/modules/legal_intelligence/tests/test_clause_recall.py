"""Recall helpers for clause retrieval: category list, shortened clause, rank fusion, config switches. No database."""
import dataclasses

import pytest

from backend.modules.legal_intelligence.compliance.config import JudgeConfig
from backend.modules.legal_intelligence.compliance.focus import focus_queries, strip_noise
from backend.modules.legal_intelligence.compliance.recall import categories_for, fuse


def test_categories_always_include_civil_laws_for_a_known_type():
    assert categories_for("employment")[0] == "Civil Laws"
    assert "Labour Laws" in categories_for("Employment agreement")
    assert "Rent Laws" in categories_for("residential lease")


def test_no_contract_type_means_no_boost():
    assert categories_for("") == []
    assert categories_for(None) == []


def test_unknown_type_boosts_only_civil_laws():
    assert categories_for("franchise") == ["Civil Laws"]


def test_strip_noise_removes_amounts_and_dates_but_keeps_quantities():
    out = strip_noise("The Employee shall pay PKR 5,000,000 and work 60 hours per week from 1 March 2025.")
    assert "5,000,000" not in out and "2025" not in out
    assert "60 hours per week" in out


def test_focus_never_returns_the_clause_itself():
    text = "The Employee shall not work for any competitor anywhere in Pakistan for ten years after leaving."
    assert text not in focus_queries(text)


def test_focus_drops_the_amount_of_a_one_sentence_clause():
    found = focus_queries("If the Employee resigns, the Employee shall pay PKR 5,000,000 as liquidated damages to the Company.")
    assert found and "5,000,000" not in found[0]


def test_focus_splits_a_long_clause_into_sentences_and_caps_the_count():
    text = ("The Contractor shall deliver the goods within thirty days of the order. The Client may reject goods that are late; "
            "the Contractor shall refund the price in that case. Disputes go to a sole arbitrator in Lahore. "
            "The Contractor shall indemnify the Client against every loss caused by the goods.")
    found = focus_queries(text)
    assert 1 <= len(found) <= 3 and len(set(found)) == len(found)


def test_focus_is_deterministic():
    text = "The Seller gives no warranty of any kind. The goods are sold as is and the Buyer accepts them."
    assert focus_queries(text) == focus_queries(text)


def _row(key: str, rrf: float = 0.0) -> dict:
    return {"section_key": key, "rrf": rrf}


def test_fuse_rewards_a_section_that_ranks_well_in_two_lists():
    merged = fuse([[_row("A"), _row("B"), _row("C")], [_row("C"), _row("D")]], limit=10)
    keys = [r["section_key"] for r in merged]
    assert keys[0] == "C"
    assert keys.index("C") < keys.index("B")


def test_fuse_keeps_the_first_row_and_respects_limit():
    first = {"section_key": "A", "cosine": 0.7, "rrf": 1.0}
    other = {"section_key": "A", "cosine": 0.1, "rrf": 2.0}
    merged = fuse([[first], [other, _row("B")]], limit=1)
    assert len(merged) == 1 and merged[0]["cosine"] == 0.7


def test_fuse_is_deterministic_on_ties():
    a = fuse([[_row("B")], [_row("A")]], limit=5)
    b = fuse([[_row("B")], [_row("A")]], limit=5)
    assert [r["section_key"] for r in a] == [r["section_key"] for r in b] == ["A", "B"]


def test_recall_switches_default_off_and_come_from_the_environment(monkeypatch):
    for name in ("JUDGE_BOOST_CATEGORY", "JUDGE_HEADING_SEARCH", "JUDGE_FOCUS_QUERY"):
        monkeypatch.delenv(name, raising=False)
    base = JudgeConfig.from_env()
    assert (base.boost_category, base.heading_search, base.focus_query) == (False, False, False)
    monkeypatch.setenv("JUDGE_HEADING_SEARCH", "1")
    assert JudgeConfig.from_env().heading_search is True
    monkeypatch.setenv("JUDGE_HEADING_SEARCH", "true")           # only the literal "1" enables it
    assert JudgeConfig.from_env().heading_search is False


def test_override_beats_environment_and_unknown_field_still_raises():
    assert JudgeConfig.from_env(boost_category=True).boost_category is True
    with pytest.raises(TypeError):
        JudgeConfig.from_env(not_a_field=1)
    assert "heading_weight" in {f.name for f in dataclasses.fields(JudgeConfig)}
