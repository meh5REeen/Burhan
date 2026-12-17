"""Quote checks, the overall verdict, and the fixed status sentences. No network. One test reads the database."""
import ast
import json
from pathlib import Path

import pytest

from backend.modules.legal_intelligence.compliance.messages import (
    CHECKED, KNOWN_GAP, NEEDS_REVIEW, NO_EXTENT, NO_LATIN, NOTHING_MATCHED, OUTSIDE_CORPUS,
    RETRIEVED_BUT_IRRELEVANT, status_for,
)
from backend.modules.legal_intelligence.compliance.quotemap import map_quote
from backend.modules.legal_intelligence.compliance.types import Candidate, ContextBlock
from backend.modules.legal_intelligence.compliance.verify import normalise, verify

_BANNED = ("no law", "there is no law", "not illegal", "is legal", "does not exist")
_MISSING = Path("data/coverage-not-present.json")


def _block(key="A:S1", text="No adult shall work more than nine hours.", partial=False, kind="verbatim_section", label=None):
    return ContextBlock(key, label or "Hours Act §1 - Hours", text, partial, (1,), 1, 20, kind)


def _cand(key="A:S1", **kw) -> Candidate:
    base = dict(section_key=key, version_id=key + ":v1", act_id="A", act_title="Hours Act", section_no="1",
                heading="Hours", category="Labour", is_schedule=False, is_omitted_stub=False, text_flag=None,
                load_status="complete", source_gaps=None, section_sha256="sha", section_chars=40, chunked=False,
                cosine=0.8, kw_rank=None, kw_score=None, rrf=0.1, chunks=())
    base.update(kw)
    return Candidate(**base)


def _raw(findings):
    return json.dumps({"findings": findings})


def _finding(quote, key="A:S1", verdict="conflicts", explanation="The clause exceeds the quoted limit."):
    return {"quote": quote, "section_key": key, "verdict": verdict, "explanation": explanation}


def test_unparseable_output_is_needs_review_and_does_not_raise():
    for raw in ("not json", "", "<think>no object</think>", None, "{", '{"findings": "nope"}'):
        findings, overall, error = verify(raw, [_block()], [], False)
        assert findings == [] and overall == "needs_review" and error == "unparseable_output"


def test_think_block_is_stripped_before_the_json_object():
    raw = '<think>{"findings": [{"quote": "hidden", "section_key": "NOPE", "verdict": "conflicts", "explanation": "no"}]}</think>{"findings": []}'
    findings, overall, error = verify(raw, [_block()], [], False)
    assert findings == [] and error is None and overall == "needs_review"      # the hidden finding was ignored; silence is not compliance


def test_unknown_section_key_is_dropped_and_more_than_three_are_cut():
    shown = "No adult shall work more than nine hours."
    block = [_block(text=shown)]
    raw = _raw([
        _finding(shown, "A:S1", explanation="one"),
        _finding(shown, "A:S1", explanation="two"),
        _finding(shown, "A:S1", explanation="three"),
        _finding(shown, "A:S1", explanation="fourth is cut"),
        {"quote": shown, "verdict": "conflicts"},
    ])
    findings, overall, error = verify(raw, block, [], False)
    assert error is None and overall == "conflicts"
    assert [item.explanation for item in findings] == ["one", "two", "three"]
    assert findings[0].quote_verified is True
    dropped, _, _ = verify(_raw([_finding(shown, "NOPE"), _finding(shown, "A:S1", explanation="kept")]), block, [], False)
    assert [item.section_key for item in dropped] == ["A:S1"]
    _, _, malformed = verify(_raw([{"quote": shown, "verdict": "conflicts"}]), block, [], False)
    assert malformed == "no_valid_findings"


def test_a_quote_missing_from_the_excerpt_is_downgraded():
    findings, overall, _ = verify(_raw([_finding("this sentence is not in the excerpt")]), [_block()], [], False)
    assert findings[0].verdict == "needs_review" and findings[0].quote_verified is False
    assert findings[0].downgraded_from == "conflicts" and overall == "needs_review"


def test_whitespace_and_curly_quotes_still_match_and_letters_and_digits_do_not():
    shown = "No adult shall work more than nine hours in the worker's duty."
    curly = "the worker\u2019s duty"
    spaced = "more  than\nnine hours"
    block = _block(text=shown)
    assert normalise(curly) == "the worker's duty"
    assert normalise("Labour 60") == "Labour 60"
    matched, _, _ = verify(_raw([_finding(spaced, verdict="compliant"), _finding(curly, verdict="compliant", explanation="ok")]), [block], [], False)
    assert all(item.quote_verified and item.verdict == "compliant" for item in matched)
    changed, _, _ = verify(_raw([_finding("Nine hours", verdict="compliant"), _finding("60 hours", verdict="conflicts")]), [block], [], False)
    assert all(item.verdict == "needs_review" and item.quote_verified is False for item in changed)


def test_a_quote_without_amendment_marks_still_matches_the_printed_text():
    printed = "No adult worker shall work for more than \u27e62\u27e7[forty- eight] hours in any week \u27e63\u27e7[*] in a factory."
    block = _block(text=printed)
    for quote in ("more than forty- eight hours in any week", "more than [forty- eight] hours in any week"):
        findings, overall, _ = verify(_raw([_finding(quote)]), [block], [], False)
        assert findings[0].quote_verified and findings[0].verdict == "conflicts" and overall == "conflicts"
    findings, _, _ = verify(_raw([_finding("more than forty hours in any week")]), [block], [], False)
    assert not findings[0].quote_verified and findings[0].verdict == "needs_review"      # other words still fail


def test_a_quote_cannot_match_across_a_gap_marker():
    block = _block(text="No adult shall work\n[... part(s) 2-3 not shown ...]\nmore than nine hours.")
    findings, _, _ = verify(_raw([_finding("No adult shall work more than nine hours.")]), [block], [], False)
    assert findings == [] or not findings[0].quote_verified


def test_compliant_on_partial_text_is_downgraded_and_a_conflict_is_kept():
    text = "No adult shall work more than nine hours."
    block = _block(text=text, partial=True)
    compliant, overall, _ = verify(_raw([_finding(text, verdict="compliant")]), [block], [], False)
    assert compliant[0].verdict == "needs_review" and compliant[0].downgraded_from == "compliant"
    assert "compliant_on_partial_text" in compliant[0].warnings and overall == "needs_review"
    conflict, overall, _ = verify(_raw([_finding(text, verdict="conflicts")]), [block], [], False)
    assert conflict[0].verdict == "conflicts" and "conflict_from_partial_text" in conflict[0].warnings
    assert overall == "conflicts"


def test_a_weak_match_downgrades_compliant_and_conflicts():
    text = "No adult shall work more than nine hours."
    raw = _raw([_finding(text, verdict="conflicts"), _finding(text, verdict="compliant", explanation="agrees")])
    findings, overall, _ = verify(raw, [_block(text=text)], [], True)
    assert [item.verdict for item in findings] == ["needs_review", "needs_review"]
    assert [item.downgraded_from for item in findings] == ["conflicts", "compliant"]
    assert overall == "needs_review"


def test_a_stub_is_downgraded_and_flags_and_gaps_are_warnings():
    text = "No adult shall work more than nine hours."
    cand = _cand(is_omitted_stub=True, text_flag="bracket_mismatch_in_source",
                 source_gaps={"numbers": ["14"], "count": 1, "meaning": "listed in the contents page, not present in the PDF body"})
    findings, overall, _ = verify(_raw([_finding(text, verdict="conflicts")]), [_block(text=text)], [cand], False)
    warnings = findings[0].warnings
    assert findings[0].verdict == "needs_review" and findings[0].downgraded_from == "conflicts"
    assert "section_is_not_live_text" in warnings
    assert any(item.startswith("text_flag: bracket_mismatch_in_source") for item in warnings)
    assert any("source_gaps:" in item and "14" in item for item in warnings)
    assert overall == "needs_review"


def test_an_authority_that_was_not_shown_and_a_time_claim_are_warnings():
    text = "No adult shall work more than nine hours."
    explanation = "The Shops Act, 1999 section 4 repealed this rule and it is in force."
    findings, _, _ = verify(_raw([_finding(text, explanation=explanation)]), [_block(text=text)], [], False)
    assert "unshown_authority" in findings[0].warnings
    assert "explanation_makes_a_time_claim" in findings[0].warnings
    shown = verify(_raw([_finding(text, explanation="Hours Act section 1 matches the excerpt.")]), [_block(text=text, label="Hours Act §1 - Hours")], [], False)[0]
    assert "unshown_authority" not in shown[0].warnings


def test_a_quote_that_hits_a_gap_marker_or_context_line_is_dropped():
    text = "No adult shall work more than nine hours.\n[... part(s) 2-2 not shown ...]\n[context: (1) scope.]"
    raw = _raw([
        _finding("[... part(s) 2-2 not shown ...]"),
        _finding("[context: (1) scope.]"),
        _finding("No adult shall work more than nine hours."),
    ])
    findings, overall, _ = verify(raw, [_block(text=text)], [], False)
    assert len(findings) == 1 and findings[0].quote.startswith("No adult")
    assert overall == "conflicts"


def test_overall_is_conflicts_if_any_finding_still_conflicts():
    text = "No adult shall work more than nine hours."
    raw = _raw([_finding(text, verdict="needs_review", explanation="unsure"), _finding(text, verdict="conflicts")])
    _, overall, error = verify(raw, [_block(text=text)], [], False)
    assert overall == "conflicts" and error is None


def test_silence_is_never_compliant():
    """A model that says nothing may simply not have been shown the right law (measured 2026-11-23: Contract Act s.27 and s.74 were
    not retrieved for a non-compete and a liquidated-damages clause). No findings must not read as 'compliant', whatever the text."""
    for blocks, weak in (([_block()], False), ([_block(partial=True)], False), ([_block()], "weak"), ([], False)):
        findings, overall, error = verify('{"findings": []}', blocks, [], weak)
        assert findings == [] and overall == "needs_review" and error is None


def test_compliant_still_needs_a_verified_quote_and_complete_text():
    text = "No adult shall work more than forty-eight hours in a week."
    raw = _raw([_finding(text, verdict="compliant", explanation="the clause stays within the limit")])
    findings, overall, _ = verify(raw, [_block(text=text)], [], False)
    assert findings[0].verdict == "compliant" and findings[0].quote_verified and overall == "compliant"
    _, partial_overall, _ = verify(raw, [_block(text=text, partial=True)], [], False)
    assert partial_overall == "needs_review"
    fabricated = _raw([_finding("A sentence that is not in the excerpt at all.", verdict="compliant")])
    _, fake_overall, _ = verify(fabricated, [_block(text=text)], [], False)
    assert fake_overall == "needs_review"


def test_a_marker_quote_maps_to_the_printed_span_and_an_unknown_quote_is_clean_only():
    printed = "The ⟦2⟧[Federal] Government may pay with [Pakistan coin] today."
    span, location = map_quote("The Federal Government may", printed)
    assert location == "verbatim" and span == "The ⟦2⟧[Federal] Government may"
    assert "⟦2⟧" in span and span in printed
    coin, coin_where = map_quote("[Pakistan coin]", printed)
    assert coin_where == "verbatim" and coin == "[Pakistan coin]"
    gapped = "shall ⟦3⟧[not exceed nine hours] work"
    gap_span, gap_where = map_quote("shall work", gapped)
    assert gap_where == "verbatim_with_gap" and gap_span == gapped
    missing, missing_where = map_quote("this phrase is absent", printed)
    assert missing is None and missing_where == "clean_only"
    assert map_quote(" ".join(f"w{i}" for i in range(121)), printed) == (None, "clean_only")
    two = "one [alpha] two [beta] three"
    assert map_quote("one two three", two)[1] == "clean_only"


def test_a_verbatim_excerpt_keeps_the_printed_span_and_clean_parts_stay_clean_only():
    printed = "The ⟦2⟧[Federal] Government may."
    raw = _raw([_finding("The  ⟦2⟧[Federal]   Government may", verdict="compliant")])
    verbatim, _, _ = verify(raw, [_block(text=printed, kind="verbatim_section")], [], False)
    assert verbatim[0].quote_verified is True
    assert verbatim[0].quote_location == "verbatim" and verbatim[0].verbatim_quote == "The ⟦2⟧[Federal] Government may"
    clean_raw = _raw([_finding("The Federal Government may", verdict="compliant")])
    clean, _, _ = verify(clean_raw, [_block(text="The Federal Government may.", kind="clean_parts")], [], False)
    assert clean[0].quote_verified is True and clean[0].quote_location == "clean_only"
    assert "clean_only" in clean[0].warnings and clean[0].verdict == "compliant"


def test_verify_imports_nothing_from_the_llm_package():
    import backend.modules.legal_intelligence.compliance.verify as verify_mod
    source = Path(verify_mod.__file__).read_text(encoding="utf-8")
    assert "compliance.llm" not in source
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            assert all("llm" not in alias.name for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            assert "llm" not in (node.module or "")


def test_status_messages_avoid_the_banned_phrases_and_follow_the_order(tmp_path):
    for sentence in (NO_EXTENT, OUTSIDE_CORPUS, KNOWN_GAP, NOTHING_MATCHED, RETRIEVED_BUT_IRRELEVANT, NEEDS_REVIEW, CHECKED, NO_LATIN):
        lowered = sentence.lower()
        assert all(phrase not in lowered for phrase in _BANNED)
    missing = tmp_path / "missing.json"
    assert status_for("overtime pay", "nothing_matched", "needs_review", coverage_path=missing)[0] == "nothing_matched"
    coverage = tmp_path / "coverage.json"
    coverage.write_text(json.dumps({"covered_categories": ["Labour"], "not_covered": [{"topic": "tax", "phrases": ["income tax"]}]}), encoding="utf-8")
    gap = _cand(source_gaps={"numbers": ["14"], "count": 1})
    assert status_for("income tax section 14", "nothing_matched", "needs_review", candidates=[gap], coverage_path=coverage)[0] == "outside_corpus"
    assert status_for("see section 14", "nothing_matched", "needs_review", candidates=[gap], coverage_path=missing)[0] == "known_gap"
    key, message = status_for("کام کے اوقات", "nothing_matched", "needs_review", coverage_path=missing)
    assert key == "nothing_matched" and "not found in the indexed laws" in message and message.endswith(NO_LATIN)
    assert status_for("hours", "proceed", "needs_review", findings=(), coverage_path=missing)[0] == "retrieved_but_irrelevant"
    assert "not a finding that the clause is lawful" in RETRIEVED_BUT_IRRELEVANT
    assert status_for("hours", "proceed", "needs_review", findings=[object()], error="unparseable_output")[0] == "needs_review"
    assert status_for("hours", "proceed", "conflicts", findings=[object()])[0] == "checked"
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    assert status_for("income tax", "nothing_matched", "needs_review", coverage_path=broken)[0] == "nothing_matched"


def _conn():
    try:
        from backend.database.postgresql import connect
        conn = connect()
        conn.cursor().execute("SELECT 1")
        return conn
    except Exception:
        return None


needs_db = pytest.mark.skipif(_conn() is None, reason="database not available")


@needs_db
def test_a_real_clean_slice_maps_back_into_the_printed_text():
    conn = _conn()
    cur = conn.cursor()
    cur.execute("""SELECT v.text_clean, v.text_verbatim
                   FROM section_versions v
                   WHERE v.is_current AND v.text_clean IS NOT NULL AND v.text_verbatim IS NOT NULL
                     AND length(v.text_clean) > 80
                   ORDER BY length(v.text_clean)
                   LIMIT 40""")
    mapped = None
    for clean, verbatim in cur.fetchall():
        words = (clean or "").split()
        if len(words) < 15 or not verbatim:
            continue
        for start in range(0, min(len(words) - 14, 80)):
            quote = " ".join(words[start:start + 15])
            span, location = map_quote(quote, verbatim)
            if location in ("verbatim", "verbatim_with_gap") and span and span in verbatim:
                mapped = (quote, span, location)
                break
        if mapped:
            break
    conn.rollback()
    conn.close()
    assert mapped is not None
    quote, span, location = mapped
    assert location in ("verbatim", "verbatim_with_gap")
    assert all(word in span for word in quote.split())
