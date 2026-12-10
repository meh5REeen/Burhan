"""Pure logic: risk rules, the analysis builder, quote checks, the PDF merge. No database, no models."""
import pymupdf
import pytest

from backend.services import analysis as an
from backend.services import assistant
from backend.services.pipeline import prepare_pdf


@pytest.mark.parametrize("overall,findings,candidates,expected", [
    ("conflicts", [{"quote_verified": True}], ["s"], "high"),
    ("conflicts", [{"quote_verified": False}], ["s"], "medium"),
    ("needs_review", [], ["s"], "medium"),
    ("needs_review", [], [], "none"),
    ("compliant", [], ["s"], "low"),
    (None, [], [], "none"),
])
def test_clause_risk_rules(overall, findings, candidates, expected):
    assert an.clause_risk(overall, findings, candidates) == expected


def test_document_risk_is_highest_clause_risk():
    assert an.max_risk(["low", "medium", "none"]) == "medium"
    assert an.max_risk(["low", "high"]) == "high"
    assert an.max_risk([]) == "none"


def test_page_of_reads_line_ids():
    assert an.page_of(["p3_l12"]) == 3
    assert an.page_of(["weird"]) == 1


def test_party_names_handles_both_shapes():
    s = {"parties": [{"party_id": "P1", "roles": [], "members": [{"name": "A"}, {"name": "B"}]},
                     {"party_id": "P2", "roles": [], "members": [{"name": "A"}]}]}
    assert an.party_names(s) == ["A", "B"]


def test_quote_must_appear_in_its_excerpt():
    source = "The Employee shall forfeit the security deposit, equal to three months salary."
    assert assistant.quote_in("forfeit the security deposit", source)
    assert assistant.quote_in("The  Employee shall FORFEIT", source)          # whitespace and case ignored
    assert not assistant.quote_in("the company may keep everything", source)  # invented quote is rejected
    assert not assistant.quote_in("short", source)                             # too short to trust


def test_judge_entry_downgrades_unverified_conflict():
    e = an.judge_entry("C9", {"overall": "conflicts", "candidates_shown": ["s"],
                              "findings": [{"quote": "x" * 12, "section_key": "s", "verdict": "conflicts",
                                            "explanation": "e", "quote_verified": False}]})
    assert e["risk"] == "medium"


def test_build_analysis_empty_document_is_safe():
    out = an.build_analysis(title="T", kind="other", page_count=0, nlp={"clauses": [], "entities": [], "summary": {}},
                            judged=[], explained={})
    assert out["clauses"] == [] and out["risk"] == "none" and out["confidence"] == 0.0
    assert out["missingTitle"] == "Nothing obvious is missing"


def test_fallback_answer_is_honest_and_quotes_document():
    hits = [{"label": "Clause 9.2", "text": "The Employee shall forfeit the deposit."}]
    a = assistant.fallback_answer("deposit?", hits)
    assert a["citations"][0] == {"label": "Clause 9.2", "verified": True}
    assert "not set up" in a["body"]
    assert assistant.fallback_answer("x", [])["citations"] == []


def test_prepare_pdf_merges_pages_in_order(tmp_path):
    paths = []
    for i, n in enumerate((2, 3), start=1):
        p = tmp_path / f"part{i}.pdf"
        doc = pymupdf.open()
        for _ in range(n):
            doc.new_page()
        doc.save(p)
        doc.close()
        paths.append(p)
    out = prepare_pdf(paths, tmp_path)
    with pymupdf.open(out) as merged:
        assert merged.page_count == 5


def test_prepare_pdf_refuses_docx_with_other_pages(tmp_path):
    a, b = tmp_path / "a.docx", tmp_path / "b.png"
    a.write_bytes(b"x")
    b.write_bytes(b"x")
    with pytest.raises(ValueError):
        prepare_pdf([a, b], tmp_path)


# ---- harm check: unsettled clauses become "medium" only if they can hurt the signer, else "safe" (No risk) ----

from backend.services import harm  # noqa: E402

IDENTITY = "Name: Kamran Siddiqui (Director)\nCNIC No.: 42301-1122334-5"
PENALTY = "If the Employee leaves before one year, the Employee shall pay a penalty of Rs. 50,000 to the Company."


class _FakeLLM:
    model = "fake"

    def __init__(self, answers=None, fail=False):
        self.answers, self.fail, self.calls = answers or {}, fail, []

    def complete(self, system, user, schema):
        self.calls.append(user)
        if self.fail:
            raise RuntimeError("rate limit")
        harmful = next((v for k, v in self.answers.items() if k in user), True)
        return '{"harmful": %s, "reason": "%s"}' % ("true" if harmful else "false",
                                                  "It makes you pay." if harmful else "Only a description.")


def _nlp(*texts):
    return {"clauses": [{"clause_id": f"C{i}", "text": t, "line_ids": []} for i, t in enumerate(texts, start=1)]}


def _judged(*overalls):
    return [{"clause_id": f"C{i}", "overall": o, "findings": [], "candidates": ["s"] if o else [],
             "risk": an.clause_risk(o, [], ["s"] if o else [])} for i, o in enumerate(overalls, start=1)]


@pytest.mark.parametrize("text,expected", [
    (IDENTITY, True),
    ("Date: 1 December 2026", True),
    (PENALTY, False),
    ("The Tenant may not sublet the premises.", False),
    ("نام: کامران صدیقی", False),               # Urdu always goes to the model
    ("", False),
])
def test_harmless_by_rule(text, expected):
    assert harm.harmless_by_rule(text) is expected


def test_identity_clause_is_no_risk_without_a_model_call():
    llm = _FakeLLM()
    checked = harm.check_clauses(_nlp(IDENTITY), _judged("needs_review"), llm)
    assert checked["C1"]["by"] == "rule" and checked["C1"]["harmful"] is False
    assert llm.calls == []
    assert an.apply_harm(_judged("needs_review"), checked)[0]["risk"] == "safe"


def test_harmful_clause_stays_medium_with_the_reason_as_finding():
    llm = _FakeLLM({"penalty": True})
    judged = an.apply_harm(_judged("needs_review"), harm.check_clauses(_nlp(PENALTY), _judged("needs_review"), llm))
    assert judged[0]["risk"] == "medium"
    result = an.build_analysis(title="T", kind="employment", page_count=1, nlp=_nlp(PENALTY), judged=judged, explained={})
    assert result["clauses"][0]["risk"] == "medium"
    assert result["findings"][0]["detail"] == "It makes you pay." and result["findings"][0]["ref"]


def test_harmless_clause_judged_by_model_is_no_risk():
    text = "The Company was incorporated under the Companies Act and has its office in Karachi."
    llm = _FakeLLM({"incorporated": False})
    judged = an.apply_harm(_judged("needs_review"), harm.check_clauses(_nlp(text), _judged("needs_review"), llm))
    result = an.build_analysis(title="T", kind="other", page_count=1, nlp=_nlp(text), judged=judged, explained={})
    assert result["clauses"][0]["risk"] == "safe" and result["risk"] == "safe"
    assert result["findings"] == []


def test_failed_check_keeps_the_earlier_risk():
    llm = _FakeLLM(fail=True)
    checked = harm.check_clauses(_nlp(PENALTY), _judged("needs_review"), llm)
    assert checked["C1"] == {"harmful": None, "reason": "", "by": "failed"}
    assert an.apply_harm(_judged("needs_review"), checked)[0]["risk"] == "medium"


def test_settled_clauses_are_not_rechecked():
    llm = _FakeLLM()
    judged = _judged("conflicts", "compliant")
    assert harm.check_clauses(_nlp(PENALTY, PENALTY), judged, llm) == {}
    assert llm.calls == []


def test_document_risk_order_includes_no_risk():
    assert an.max_risk(["safe", "none"]) == "safe"
    assert an.max_risk(["safe", "low"]) == "low"
    assert an.max_risk(["safe", "medium", "low"]) == "medium"


def test_model_answer_is_cached(tmp_path):
    llm = _FakeLLM({"penalty": True})
    harm.ask_model(llm, PENALTY, None, tmp_path)
    harm.ask_model(llm, PENALTY, None, tmp_path)
    assert len(llm.calls) == 1


# --- splitting finished documents again ----------------------------------------------------------------------------
from backend.services import pipeline as pl  # noqa: E402


class _FakeStore:
    def __init__(self, results, status="ready"):
        self.results, self.status, self.cleared = dict(results), status, None

    def get_document(self, doc_id):
        return {"status": self.status, "risk": "low", "error": None}

    def get_result(self, doc_id, stage):
        return self.results.get(stage)

    def clear_results(self, doc_id, stages=None):
        self.cleared = stages


def _fake(monkeypatch, store, new_spans):
    ran = []
    monkeypatch.setattr(pl, "store", store)
    monkeypatch.setattr(pl.engines, "segment",
                        lambda ocr: {"clauses": [{"start": a, "end": b} for a, b in new_spans]})
    monkeypatch.setattr(pl, "run", lambda doc_id: ran.append(doc_id))
    return ran


def test_resegment_leaves_an_unchanged_split_alone(monkeypatch):
    st = _FakeStore({"ocr": {}, "nlp": {"clauses": [{"start": 0, "end": 5}]}})
    ran = _fake(monkeypatch, st, [(0, 5)])
    assert pl.resegment("D1") == "unchanged" and ran == [] and st.cleared is None


def test_resegment_reruns_every_stage_after_ocr_when_clauses_change(monkeypatch):
    st = _FakeStore({"ocr": {}, "nlp": {"clauses": [{"start": 0, "end": 9}]}})
    ran = _fake(monkeypatch, st, [(0, 4), (5, 9)])
    assert pl.resegment("D1") == "low"
    assert ran == ["D1"] and st.cleared == pl.AFTER_OCR and "ocr" not in st.cleared


def test_resegment_skips_unfinished_documents(monkeypatch):
    st = _FakeStore({"ocr": {}, "nlp": {"clauses": []}}, status="analyzing")
    ran = _fake(monkeypatch, st, [(0, 4)])
    assert pl.resegment("D1") is None and ran == []
