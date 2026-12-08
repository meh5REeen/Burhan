"""Phase 4 tests: cross-references, validation gate, loader decision table, as-of queries."""
import copy
import json

import pytest

from backend.modules.legal_intelligence.corpus_indexing.pipeline import config
from backend.modules.legal_intelligence.corpus_indexing.pipeline.gate import run_gate
from backend.modules.legal_intelligence.corpus_indexing.pipeline.loader import _delete_act_content, decide, load_act, read_act
from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import _range, as_of, get_current, search
from backend.modules.legal_intelligence.corpus_indexing.pipeline.runner import run_act
from backend.modules.legal_intelligence.corpus_indexing.pipeline.xrefs import build_title_index, extract_xrefs, link_act

# ------------------------------------------------------------------ cross-references
IDX = build_title_index([{"act_id": "ITO1979", "title": "THE INCOME TAX ORDINANCE, 1979"}, {"act_id": "LA1908", "title": "THE LIMITATION ACT, 1908"}])
OWN = {"1", "2", "3", "3A", "10", "11", "12", "13", "14", "15"}


def xr(text, **kw):
    return extract_xrefs(text, OWN, IDX, has_schedule=kw.get("has_schedule", True))


def test_internal_references_resolve_only_against_real_sections():
    r = xr("subject to section 12 and sections 10 to 15 of this Act and sub-section (2) of section 3A")
    assert [(x["method"], x["resolved"]) for x in r] == [("exact_internal", True)] * 3
    assert r[1]["sections"] == ["10", "11", "12", "13", "14", "15"] and r[2]["matched_text"] == "sub-section (2) of section 3A"


def test_unknown_section_is_unresolved_never_guessed():
    r = xr("see section 99")
    assert r[0]["resolved"] is False and r[0]["method"] == "unresolved" and r[0]["missing_sections"] == ["99"]


def test_section_of_an_external_act_is_external_not_internal():
    r = xr("as provided in section 7 of the Income Tax Ordinance, 1979 the tax is due")
    assert len(r) == 1 and r[0]["target_kind"] == "external_act" and r[0]["target_key"] == "ITO1979" and r[0]["sections"] == ["7"]
    assert r[0]["method"] == "exact_title_year"


def test_external_title_needs_exact_name_and_year_and_otherwise_stays_unresolved():
    assert xr("under the Limitation Act, 1908")[0]["target_key"] == "LA1908"
    r = xr("under the Limitation Act, 1909")[0]
    assert r["resolved"] is False and r["method"] == "unresolved"                      # wrong year: no fuzzy match
    assert xr("under the Foo Bar Ordinance, 1981")[0]["superseded_warning"] is True   # heuristic flag only


def test_matched_text_and_span_point_at_the_source():
    t = "the tax under section 12 applies"
    r = xr(t)[0]
    assert t[r["span_start"]:r["span_end"]] == r["matched_text"] == "section 12"


def test_ambiguous_title_is_not_resolvable():
    idx = build_title_index([{"act_id": "A", "title": "THE X ACT, 1950"}, {"act_id": "B", "title": "X ACT, 1950"}])
    assert "x act 1950" not in idx


def test_schedule_reference_resolves_only_if_the_act_has_a_schedule():
    assert xr("as in the Schedule", has_schedule=True)[0]["resolved"] is True
    assert xr("as in the Schedule", has_schedule=False)[0]["resolved"] is False


# ------------------------------------------------------------------ the gate
def good():
    sec = {"section_no": "1", "covers": ["1"], "heading": "Short title", "text_verbatim": "This Act may be called the Test Act, 1926.",
           "is_omitted_stub": False}
    structure = {"title": "THE TEST ACT, 1926", "preamble": [{"kind": "TITLE", "text": "THE TEST ACT, 1926"}], "sections": [sec], "schedules": [],
                 "rejected_candidates": [], "contents": {"section_numbers": ["1"], "found": True},
                 "contents_check": {"status": "match", "missing_from_parse": [], "extra_in_parse": [], "inserted_not_in_contents": [], "unexplained_extra": []}}
    unit = {"key": "S1", "section_no": "1", "section_key": "T:S1", "nodes": [], "issues": [], "brackets_ok": True, "clean": "x",
            "versions": [{"valid_from": "1926-01-01", "valid_to": None, "interval_uncertain": False, "is_current": True}]}
    amend = {"preamble": {"key": "PREAMBLE", "nodes": [], "issues": [], "brackets_ok": True}, "sections": [unit], "issues": [], "summary": {}}
    ingest = {"file": "t.pdf", "relative_path": "Civil Laws/t.pdf", "category": "Civil Laws"}
    triage = {"needs_ocr_pages": []}
    meta = {"front_matter": {"confidence": "high", "method": "x"}, "page_labels": {"mismatches": [], "total_matches_pdf": True}}
    return ingest, triage, meta, structure, {"pages": []}, amend


def gate(mut=None, waivers=None, xrefs=None):
    ingest, triage, meta, structure, fn, amend = good()
    if mut:
        mut(structure, amend, triage, meta)
    return run_gate(ingest, triage, meta, structure, fn, amend, xrefs, waivers)


def codes(g, tier="blocking"):
    return {f["reason_code"] for f in g[{"warning": "warnings"}.get(tier, tier)]}


def test_a_clean_act_passes_with_no_blocking_findings():
    g = gate()
    assert g["status"] == "passed" and not g["blocking"]


def test_contents_mismatch_blocks():
    def m(s, a, t, me):
        s["contents_check"].update(status="mismatch", missing_from_parse=["2"])
    assert "contents_section_not_found" in codes(gate(m))
    def m2(s, a, t, me):
        s["contents_check"].update(status="mismatch", unexplained_extra=["9"])
    assert "section_not_in_contents" in codes(gate(m2))


def test_inserted_sections_missing_from_contents_do_not_block():
    def m(s, a, t, me):
        s["contents_check"].update(status="match_with_inserted", inserted_not_in_contents=["3A"])
    g = gate(m)
    assert g["status"] == "passed" and "inserted_section_not_in_contents" in codes(g, "info")


@pytest.mark.parametrize("text,code", [
    ("", "section_text_empty"),
    ("The tax is due. Page 3 of 9", "page_furniture_in_section"),
    ("The tax is due. RGN Uploaded on 28.2.2024", "page_furniture_in_section"),
    ("The tax is due. � broken", "bad_characters"),
    ("The tax is due  here", "bad_characters"),
])
def test_text_integrity_blocks(text, code):
    def m(s, a, t, me):
        s["sections"][0]["text_verbatim"] = text
    assert code in codes(gate(m))


def test_an_omitted_stub_may_be_empty_and_short_text_only_warns():
    def stub(s, a, t, me):
        s["sections"][0].update(text_verbatim="", is_omitted_stub=True)
    assert gate(stub)["status"] == "passed"
    def short(s, a, t, me):
        s["sections"][0]["text_verbatim"] = "Short."
    g = gate(short)
    assert g["status"] == "passed" and "section_very_short" in codes(g, "warning")


def test_brackets_markers_scans_and_version_overlap_block_but_orphan_footnotes_only_warn():
    def m(s, a, t, me):
        a["sections"][0]["brackets_ok"] = False
        a["issues"] += [{"kind": "marker_without_footnote", "marker": 3, "page": 2, "unit": "S1"}]
        t["needs_ocr_pages"] = [6]
        a["sections"][0]["versions"] = [{"valid_from": "1926", "valid_to": "1950", "interval_uncertain": False},
                                         {"valid_from": "1940", "valid_to": None, "interval_uncertain": False}]
    assert {"unbalanced_brackets", "marker_without_footnote", "scanned_or_garbled_pages", "version_interval_overlap"} <= codes(gate(m))
    def orphan(s, a, t, me):
        a["issues"] += [{"kind": "footnote_without_node", "page": 4, "number": 2}]
    g = gate(orphan)
    assert g["status"] == "passed" and "footnote_without_marker" in codes(g, "warning")


def test_unknown_boundary_date_is_info_and_not_a_failure():
    def m(s, a, t, me):
        a["sections"][0]["versions"][0]["interval_uncertain"] = True
    g = gate(m)
    assert g["status"] == "passed" and "version_interval_uncertain" in codes(g, "info")


def test_a_recorded_waiver_downgrades_a_blocking_finding_and_says_so():
    def m(s, a, t, me):
        t["needs_ocr_pages"] = [6]
    w = {"Civil Laws/t.pdf": {"waive": ["scanned_or_garbled_pages"], "note": "page 6 checked by hand"}}
    g = gate(m, waivers=w)
    assert g["status"] == "passed" and any(f.get("waived") for f in g["warnings"])


def test_unresolved_internal_xref_warns():
    g = gate(xrefs=[{"target_kind": "section", "resolved": False, "matched_text": "section 99", "missing_sections": ["99"]}])
    assert g["status"] == "passed" and "xref_unresolved_internal" in codes(g, "warning")


# ------------------------------------------------------------------ loader decision table
def row(file, content, v=1):
    return {"version_no": v, "file_sha256": file, "content_sha256": content}


def test_reingest_decision_table():
    assert decide([], "f1", "c1") == "new_act"
    assert decide([row("f1", "c1")], "f1", "c1") == "skipped_same"
    assert decide([row("f1", "c1")], "f2", "c1") == "cosmetic_redownload"      # new file, same content
    assert decide([row("f1", "c1")], "f2", "c2") == "new_version"              # new file, new content
    assert decide([row("f1", "c1")], "f1", "c2") == "reparsed"                 # same file, new content = parser changed


# ------------------------------------------------------------------ the database (skipped when it is down)
def _conn():
    try:
        from backend.database.postgresql import connect
        c = connect()
        c.cursor().execute("SELECT 1")
        return c
    except Exception:
        return None


GTTA = config.DATASETS_DIR / "ExciseTaxation Laws" / "Government Trading Taxation Act, 1926.pdf"
pytestmark_db = pytest.mark.skipif(_conn() is None or not GTTA.exists(), reason="database or corpus not available")


def _wipe(conn, aid):
    """Remove one Act INSIDE the test's own transaction (rolled back at the end), so the tests behave the same
    whether or not the real database already holds that Act."""
    cur = conn.cursor()
    _delete_act_content(cur, aid)
    cur.execute("DELETE FROM act_versions WHERE act_id=%s", (aid,))
    cur.execute("DELETE FROM acts WHERE act_id=%s", (aid,))


@pytest.fixture()
def loaded(tmp_path):
    """GTTA run through every stage into a scratch dir, plus its xrefs and gate."""
    r = run_act(GTTA, config.DATASETS_DIR, tmp_path)
    d = tmp_path / r["dir"]
    a = {"x": 0}
    st = json.loads((d / "structure.json").read_text(encoding="utf-8"))
    am = json.loads((d / "amendments.json").read_text(encoding="utf-8"))
    idx = build_title_index([{"act_id": am["act_id"], "title": st["title"]}])
    (d / "xrefs.json").write_text(json.dumps(link_act(st, am, am["act_id"], idx)), encoding="utf-8")
    g = run_gate(json.loads((d / "ingest.json").read_text()), json.loads((d / "triage.json").read_text()), json.loads((d / "metadata.json").read_text(encoding="utf-8")),
                 st, json.loads((d / "footnotes.json").read_text(encoding="utf-8")), am, json.loads((d / "xrefs.json").read_text()))
    (d / "gate.json").write_text(json.dumps(g), encoding="utf-8")
    return d


@pytestmark_db
def test_gtta_passes_the_gate_and_loads_with_the_plans_data(loaded):
    a = read_act(loaded)
    assert a["gate"]["status"] == "passed"
    conn = _conn()
    try:
        _wipe(conn, a["amend"]["act_id"])
        r = load_act(conn, a)
        assert r["action"] == "new_act" and r["sections"] == 2 and r["amendments"] == 7
        cur = conn.cursor()
        cur.execute("SELECT version_no, text_known, is_current, valid_from, valid_from_precision, valid_to FROM section_versions WHERE section_key=%s ORDER BY version_no",
                    (a["amend"]["act_id"] + ":S2",))
        assert cur.fetchall() == [(1, False, False, "1926-02-24", "day", "1981"), (2, True, True, "1981", "year", None)]
        cur.execute("SELECT effective_source, retrospective, effective_from FROM amendments WHERE act_id=%s AND marker=1 LIMIT 1", (a["amend"]["act_id"],))
        assert cur.fetchone() == ("stated", True, "1955-10-14")
        cur.execute("SELECT current_as_of, current_as_of_kind, printed_date_meaning FROM act_versions WHERE act_id=%s", (a["amend"]["act_id"],))
        assert cur.fetchone() == ("1981", "lower_bound", "unconfirmed")
        cur.execute("SELECT matched_text, target_kind, resolved FROM xrefs WHERE section_key=%s", (a["amend"]["act_id"] + ":S2",))
        assert any(k == "external_act" and not ok for _, k, ok in cur.fetchall())          # the 1979 Ordinance is not in the corpus
    finally:
        conn.rollback(); conn.close()


@pytestmark_db
def test_reload_follows_the_decision_table(loaded):
    a = read_act(loaded)
    aid = a["amend"]["act_id"]
    conn = _conn()
    try:
        _wipe(conn, aid)
        assert load_act(conn, a)["action"] == "new_act"
        assert load_act(conn, a)["action"] == "skipped_same"
        cosmetic = copy.deepcopy(a); cosmetic["ingest"]["file_sha256"] = "f" * 64                    # new download, same law
        assert load_act(conn, cosmetic)["action"] == "cosmetic_redownload"
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM act_versions WHERE act_id=%s", (aid,)); assert cur.fetchone()[0] == 1
        reparsed = copy.deepcopy(a); reparsed["amend"]["content_sha256"] = "c" * 64                  # same file, parser changed
        assert load_act(conn, reparsed)["action"] == "reparsed"
        cur.execute("SELECT count(*), max(version_no) FROM act_versions WHERE act_id=%s", (aid,)); assert cur.fetchone() == (1, 1)
        newv = copy.deepcopy(a); newv["ingest"]["file_sha256"] = "e" * 64; newv["amend"]["content_sha256"] = "d" * 64
        s1 = newv["amend"]["sections"][0]; s1["section_sha256"] = "9" * 64; s1["verbatim"] += " (changed)"; s1["clean"] += " (changed)"
        r = load_act(conn, newv)
        assert r["action"] == "new_version" and r["changed_sections"] == [aid + ":S1"]
        cur.execute("SELECT version_no, is_current FROM section_versions WHERE section_key=%s ORDER BY version_no", (aid + ":S1",))
        rows = cur.fetchall(); assert rows[-1] == (max(v for v, _ in rows), True) and sum(c for _, c in rows) == 1
        cur.execute("SELECT count(*) FROM section_versions WHERE section_key=%s AND is_current", (aid + ":S2",))
        assert cur.fetchone()[0] == 1                                                              # unchanged section kept its version
        cur.execute("SELECT version_no, superseded_on IS NOT NULL FROM act_versions WHERE act_id=%s ORDER BY version_no", (aid,))
        assert cur.fetchall() == [(1, True), (2, False)]
    finally:
        conn.rollback(); conn.close()


@pytestmark_db
def test_current_query_and_as_of_are_precision_aware(loaded):
    a = read_act(loaded)
    key = a["amend"]["act_id"] + ":S2"
    conn = _conn()
    try:
        _wipe(conn, a["amend"]["act_id"])
        load_act(conn, a)
        cur_ver = get_current(conn, key)
        assert cur_ver["text_verbatim"].startswith("⟦2⟧[") and "Income Tax Ordinance" in cur_ver["text_clean"] and "⟦" not in cur_ver["text_clean"]
        exact = as_of(conn, key, "1950-06-01")
        assert exact["ambiguity"] == "exact" and [v["version_no"] for v in exact["versions"]] == [1]
        later = as_of(conn, key, "2020-01-01")
        assert later["ambiguity"] == "exact" and [v["version_no"] for v in later["versions"]] == [2]
        amb = as_of(conn, key, "1981-06-01")                                      # the boundary is only known to the year
        assert amb["ambiguity"] == "approximate_date" and [v["version_no"] for v in amb["versions"]] == [1, 2] and "warning" in amb
        hits = search(conn, "provincial government trading taxation", act_id=a["amend"]["act_id"], limit=5)
        assert hits and hits[0]["section_key"].startswith(a["amend"]["act_id"]) and "⟦" in hits[0]["text_verbatim"]
    finally:
        conn.rollback(); conn.close()


def test_range_helper_handles_year_and_day():
    from datetime import date
    assert _range("1981") == (date(1981, 1, 1), date(1982, 1, 1))
    assert _range("1981-06-01") == (date(1981, 6, 1), date(1981, 6, 2)) and _range(None) is None
