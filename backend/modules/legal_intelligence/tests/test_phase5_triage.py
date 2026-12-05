"""Phase 5 tests: the parser fixes that the blocked-Act triage drove, and the opt-in section quarantine."""
import copy
import json

import pytest

from backend.modules.legal_intelligence.corpus_indexing.pipeline import config
from backend.modules.legal_intelligence.corpus_indexing.pipeline.footnotes import (
    classify_footnotes, footnote_start, merge_split_digit_footnotes)
from backend.modules.legal_intelligence.corpus_indexing.pipeline.gate import quarantine_plan
from backend.modules.legal_intelligence.corpus_indexing.pipeline.loader import _delete_act_content, load_act, read_act
from backend.modules.legal_intelligence.corpus_indexing.pipeline.runner import run_act
from backend.modules.legal_intelligence.corpus_indexing.pipeline.sections import (
    clean_heading, heading_brackets, parse_structure)
from backend.modules.legal_intelligence.corpus_indexing.pipeline.textnorm import normalize_line

H = 842.0
_i = {"n": 0}


def fl(text, size=12.0, y=100.0, page=1, bold=0.0, x=72.0, kind="body", zone="body"):
    _i["n"] += 1
    return {"page": page, "block": 0, "line": _i["n"], "bbox": [x, y, x + 300, y + 10], "text": text, "raw_text": text, "size": size,
            "markers": [], "marker_source": [], "bold": bold, "italic": 0.0, "zone": zone, "kind": kind, "flags": {}}


def body(*items):
    return [fl(t, bold=b) for t, b in items]


# ---------- Symbol-font characters ----------
def test_symbol_font_glyphs_are_mapped_and_unknown_ones_are_left_for_the_gate():
    assert normalize_line("Short title(1) This Act") == "Short title— (1) This Act".replace("— (", "— (")
    assert normalize_line("[(1) The Council").startswith("1[(1)")
    assert normalize_line("ab") == "a-b"
    assert "" in normalize_line("xy")                                     # not a Symbol-font ASCII glyph: kept, flagged later


# ---------- heading brackets ----------
def test_unmatched_opener_in_a_heading_belongs_to_the_text_and_balanced_spans_are_heading_markers():
    openers, markers = heading_brackets("⟦2⟧[* *")
    assert openers == [("⟦2⟧[", 2)] and markers == []
    openers, markers = heading_brackets("⟦2⟧[Old-age pension]")
    assert openers == [] and markers == [2]
    assert clean_heading("⟦2⟧[Old-age pension]") == "Old-age pension"
    assert clean_heading("⟦1⟧[* * *]") == ""                                 # omitted-words heading is empty, not '* * *'


def test_stub_heading_with_opener_and_closer_in_text_parses_as_an_omitted_section():
    lines = body(("1. One.—a", 0.3), ("9. ⟦2⟧[* *", 0.4), ("*].", 0), ("10. Ten.—b", 0.3))
    s = parse_structure(lines)
    nine = next(x for x in s["sections"] if x["section_no"] == "9")
    assert nine["heading_open"] == ["⟦2⟧["] and nine["heading"] == "" and nine["is_omitted_stub"] is True


def test_empty_section_with_a_marked_or_stars_heading_is_a_stub_not_an_error():
    s = parse_structure(body(("1. One.—a", 0.3), ("2. ⟦4⟧[Repealed]", 0.3), ("3. Three.—b", 0.3)))
    assert [x["is_omitted_stub"] for x in s["sections"]] == [False, True, False]


# ---------- sections printed out of order ----------
def test_a_listed_strong_section_printed_out_of_order_is_kept_and_flagged():
    f = [fl(t, page=1, kind="front_matter") for t in ("CONTENTS", "1.", "A", "2.", "B", "3.", "C", "4.", "D")]
    lines = f + body(("1. A.—x", 0.3), ("2. B.—x", 0.3), ("4. D.—x", 0.3), ("3. C.—x", 0.3))
    s = parse_structure(lines)
    assert [x["section_no"] for x in s["sections"]] == ["1", "2", "4", "3"]                # print order kept
    assert [x["out_of_order"] for x in s["sections"]] == [False, False, False, True]
    assert "C" not in s["sections"][2]["text_verbatim"] and s["contents_check"]["status"] == "match"


def test_duplicate_numbers_and_non_bold_list_items_are_still_rejected():
    lines = body(("1. One.—a", 0.3), ("2. Two.—b", 0.3), ("2. Two again.—c", 0.3), ("1.", 0.0))
    s = parse_structure(lines)
    assert [x["section_no"] for x in s["sections"]] == ["1", "2"]
    assert any(r.get("duplicate") for r in s["rejected_candidates"])


# ---------- contents index gaps ----------
def test_a_number_the_contents_skips_between_listed_neighbours_is_an_index_gap_not_a_mismatch():
    f = [fl(t, page=1, kind="front_matter") for t in ("CONTENTS", "1.", "A", "2.", "B", "4.", "D", "5.", "E")]
    lines = f + body(("1. A.—x", 0.3), ("2. B.—x", 0.3), ("3. C.—x", 0.3), ("4. D.—x", 0.3), ("5. E.—x", 0.3))
    cc = parse_structure(lines)["contents_check"]
    assert cc["index_gap_extra"] == ["3"] and cc["unexplained_extra"] == [] and cc["status"] == "match_with_inserted"


def test_a_contents_page_that_failed_to_parse_is_still_a_mismatch():
    f = [fl(t, page=1, kind="front_matter") for t in ("CONTENTS", "5A.", "X", "5B.", "Y")]
    lines = f + body(("1. A.—x", 0.3), ("2. B.—x", 0.3))
    assert parse_structure(lines)["contents_check"]["status"] == "mismatch"


# ---------- two more footnote formats ----------
def test_digit_space_footnote_start_only_at_footnote_size():
    assert footnote_start("1 Omitted by Ordinance No. XI of 1999, s. 4.")[:2] == (1, "digit_space")
    lines = [fl("x" * 400, 12.0, 100), fl("⟦1⟧[word]", 12.0, 120),
             fl("1 Omitted by Ordinance No. XI of 1999.", 6.96, 700), fl("2 Salaries and wages", 9.96, 400)]       # a form row at 9.96 pt
    lines[1]["markers"] = [1]
    c, rep = classify_footnotes(lines, {"1": H})
    kinds = {l["text"][:8]: l["kind"] for l in c}
    assert kinds["1 Omitte"] == "footnote" and kinds["2 Salari"] == "body"


def test_footnote_number_on_its_own_tiny_line_is_merged_with_the_text_on_the_same_row():
    page = [fl("x" * 400, 12.0, 100), fl("1", 3.96, 649, x=72), fl("Inserted vide Finance Act, 2007.", 6.0, 649, x=76),
            fl("2", 3.96, 656, x=72), fl("The words substituted by Finance Act, 2019.", 6.0, 654, x=76)]
    merged = merge_split_digit_footnotes(page, 12.0, H)
    texts = [l["text"] for l in merged]
    assert "⟦1⟧Inserted vide Finance Act, 2007." in texts and "⟦2⟧The words substituted by Finance Act, 2019." in texts
    assert not any(t in ("1", "2") for t in texts)


def test_a_lone_digit_that_is_not_tiny_is_not_a_footnote_number():
    page = [fl("x" * 400, 12.0, 100), fl("5", 9.96, 649, x=72), fl("Rent", 8.0, 649, x=76)]
    assert merge_split_digit_footnotes(page, 12.0, H) == page


# ---------- quarantine plan ----------
def f_(code, keys, **kw):
    return {"reason_code": code, "severity": "blocking", "unit_keys": keys, **kw}


def test_quarantine_only_when_every_blocker_is_section_local_and_named():
    plan = quarantine_plan([f_("unbalanced_brackets", ["S12"]), f_("marker_without_footnote", ["S12", "S40"])])
    assert plan["units"] == ["S12", "S40"] and plan["reasons"]["S12"] == ["marker_without_footnote", "unbalanced_brackets"]
    assert quarantine_plan([f_("unbalanced_brackets", ["S12"]), f_("contents_section_not_found", [])]) is None   # an Act-level failure
    assert quarantine_plan([f_("unbalanced_brackets", ["PREAMBLE"])]) is None                                    # the preamble is Act-level
    assert quarantine_plan([f_("unbalanced_brackets", [])]) is None                                              # unnamed sections
    assert quarantine_plan([]) is None


# ---------- quarantine on the real database (skipped when it is down) ----------
def _conn():
    try:
        from backend.database.postgresql import connect
        c = connect()
        c.cursor().execute("SELECT 1")
        return c
    except Exception:
        return None


GTTA = config.DATASETS_DIR / "ExciseTaxation Laws" / "Government Trading Taxation Act, 1926.pdf"


@pytest.mark.skipif(_conn() is None or not GTTA.exists(), reason="database or corpus not available")
def test_quarantined_section_keeps_verbatim_only_and_never_reaches_search(tmp_path):
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import get_current, search
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.xrefs import build_title_index, link_act
    r = run_act(GTTA, config.DATASETS_DIR, tmp_path)
    d = tmp_path / r["dir"]
    st = json.loads((d / "structure.json").read_text(encoding="utf-8"))
    am = json.loads((d / "amendments.json").read_text(encoding="utf-8"))
    idx = build_title_index([{"act_id": am["act_id"], "title": st["title"]}])
    (d / "xrefs.json").write_text(json.dumps(link_act(st, am, am["act_id"], idx)), encoding="utf-8")
    (d / "gate.json").write_text(json.dumps({"status": "blocked", "blocking": [], "warnings": [], "info": [], "relative_path": "x/g.pdf"}), encoding="utf-8")
    a = read_act(d)
    aid = a["amend"]["act_id"]
    conn = _conn()
    try:
        cur = conn.cursor()
        _delete_act_content(cur, aid)
        cur.execute("DELETE FROM act_versions WHERE act_id=%s", (aid,))
        cur.execute("DELETE FROM acts WHERE act_id=%s", (aid,))
        out = load_act(conn, a, quarantine={"units": ["S2"], "reasons": {"S2": ["unbalanced_brackets"]}})
        assert out["quarantined_sections"] == ["S2"]
        cur.execute("SELECT load_status FROM acts WHERE act_id=%s", (aid,)); assert cur.fetchone()[0] == "partial_quarantine"
        cur.execute("SELECT quarantined, quarantine_reason, amended FROM sections WHERE section_key=%s", (aid + ":S2",))
        assert cur.fetchone() == (True, "unbalanced_brackets", False)
        cur.execute("SELECT quarantined FROM sections WHERE section_key=%s", (aid + ":S1",)); assert cur.fetchone()[0] is False
        q = get_current(conn, aid + ":S2")
        assert q["text_verbatim"].startswith("⟦2⟧[") and q["text_clean"] is None          # verbatim kept, no clean text
        cur.execute("SELECT count(*) FROM amendments WHERE act_id=%s AND applies_to LIKE 'S2%%'", (aid,)); assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM xrefs WHERE section_key=%s", (aid + ":S2",)); assert cur.fetchone()[0] == 0
        assert not [h for h in search(conn, "liability of Provincial Governments taxation trading", act_id=aid) if h["section_key"].endswith(":S2")]
        assert any(h["section_key"].endswith(":S1") for h in search(conn, "short title commencement Federal Government gazette", act_id=aid))
    finally:
        conn.rollback(); conn.close()
