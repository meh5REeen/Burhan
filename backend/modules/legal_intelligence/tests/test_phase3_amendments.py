"""Stage 6 tests: bracket tree, clean text, footnote typing, dates, hashes, version chain, fuzzing."""
import json
import random

import pytest

from backend.modules.legal_intelligence.corpus_indexing.pipeline import config
from backend.modules.legal_intelligence.corpus_indexing.pipeline.amend_stage import (
    pair_cross_section_brackets, process_act, process_unit)
from backend.modules.legal_intelligence.corpus_indexing.pipeline.amendments import (
    Node, Stray, build_amendment, canonical, classify_footnote, clean, content_hash, extract_authority,
    extract_dates, iter_nodes, parse_brackets, section_hash, tidy)
from backend.modules.legal_intelligence.corpus_indexing.pipeline.runner import run_act

O, C = "⟦", "⟧"


def refs_for(text, page=1):
    import re
    return [(int(n), page) for n in re.findall(O + r"(\d+)" + C, text)]


def parse(text):
    return parse_brackets(text, refs_for(text), 1)


def omit_set(root, types):
    return {(n.page, n.marker) for n in iter_nodes(root) if n.kind == "amend" and types.get(n.marker) == "omitted"}


# ---------- 6-i: the tree ----------
def test_nested_markers_are_separate_nodes_with_parents():
    root, issues = parse(f"in {O}1{C}[Pakistan {O}2{C}[and {O}3{C}[more]] words] end")
    assert not issues
    nodes = list(iter_nodes(root))
    assert [(n.marker, n.depth) for n in nodes] == [(1, 0), (2, 1), (3, 2)]
    assert all(n.kind == "amend" and n.closed for n in nodes)


def test_point_plain_and_amend_kinds():
    root, _ = parse(f"date{O}4{C} as the [24th February, 1926] and {O}5{C}[X]")
    assert [(n.kind, n.marker) for n in iter_nodes(root)] == [("point", 4), ("plain", None), ("amend", 5)]


def test_plan_example_verbatim_and_clean():
    v = f"in {O}1{C}[Pakistan] of {O}3{C}[* * *] {O}4{C}[the Government of a Province of Pakistan] in respect"
    root, issues = parse(v)
    assert not issues
    assert tidy(clean(root, set())) == "in Pakistan of the Government of a Province of Pakistan in respect"


def test_omitted_footnote_removes_its_content_and_nothing_else():
    v = f"keep {O}2{C}[drop this] and {O}3{C}[keep that] and {O}4{C}[* * *] end"
    root, _ = parse(v)
    assert tidy(clean(root, {(1, 2)})) == "keep and keep that and end"


def test_editorial_brackets_lose_brackets_but_keep_text():
    root, _ = parse("[24th February, 1926] text [sic]")
    assert clean(root, set()) == "24th February, 1926 text sic"


def test_unbalanced_input_is_reported_never_raised_and_no_characters_are_lost():
    root, issues = parse(f"a ] b {O}1{C}[open never closed")
    kinds = {i["kind"] for i in issues}
    assert kinds == {"unbalanced_close", "unclosed_bracket"}
    assert any(isinstance(c, Stray) for c in root.children)


def test_whole_section_wrapper_scope():
    text = f"{O}2{C}[body of the section.]"
    u = process_unit("S2", "S2", text, [(2, 1)], 1, {(1, 2): {"text": "Subs. by Ord. 27 of 1981.", "verbatim": "x", "number": 2}}, whole_wrapped=True)
    assert u["nodes"][0]["scope"] == "whole_section" and u["clean"] == "body of the section."
    assert u["nodes"][0]["type"] == "substituted" and u["nodes"][0]["enacted_on"] == "1981"


def test_markers_link_by_page_because_numbers_restart_every_page():
    fns = {(5, 1): {"text": "Subs. by A.O., 1937.", "verbatim": "", "number": 1},
           (6, 1): {"text": "Ins. by Finance Act, 1956.", "verbatim": "", "number": 1}}
    text = f"a {O}1{C}[x] b {O}1{C}[y]"
    u = process_unit("S1", "S1", text, [(1, 5), (1, 6)], 5, fns)
    assert [r["type"] for r in u["nodes"]] == ["substituted", "inserted"]
    assert [r["authority"] for r in u["nodes"]] == ["A.O., 1937", "Finance Act, 1956"]


def test_footnote_overflowing_to_next_page_is_found():
    fns = {(7, 8): {"text": "Subs. by Act 19 of 1992, s. 4", "verbatim": "", "number": 8, "overflow_from_previous_page": True}}
    u = process_unit("S1", "S1", f"w {O}8{C}[pesticide]", [(8, 6)], 6, fns)
    assert u["nodes"][0]["linked"] and u["nodes"][0]["footnote_page"] == 7


def test_missing_footnote_is_flagged_not_invented():
    u = process_unit("S1", "S1", f"w {O}9{C}[x]", [(9, 1)], 1, {})
    assert u["nodes"][0]["type"] == "unlinked" and u["issues"][0]["kind"] == "marker_without_footnote"


# ---------- fuzz: the stack parser ----------
def _gen(rng, depth=0):
    parts = []
    for _ in range(rng.randint(0, 4)):
        r = rng.random()
        if r < 0.4 or depth > 4:
            parts.append(rng.choice(["alpha ", "beta, ", "(1) ", "gamma. ", "* * * "]))
        elif r < 0.7:
            parts.append(f"{O}{rng.randint(1, 20)}{C}[{_gen(rng, depth + 1)}]")
        elif r < 0.85:
            parts.append(f"[{_gen(rng, depth + 1)}]")
        else:
            parts.append(f"w{O}{rng.randint(1, 20)}{C} ")
    return "".join(parts)


def _render(node):
    out = []
    for c in node.children:
        if isinstance(c, str):
            out.append(str(c))
        elif c.kind == "amend":
            out.append(f"{O}{c.marker}{C}[" + _render(c) + ("]" if c.closed else ""))
        elif c.kind == "plain":
            out.append("[" + _render(c) + ("]" if c.closed else ""))
        else:
            out.append(f"{O}{c.marker}{C}")
    return "".join(out)


def test_fuzz_balanced_random_trees_round_trip_exactly():
    rng = random.Random(42)
    for _ in range(400):
        text = _gen(rng)
        root, issues = parse(text)
        assert not issues, text
        assert _render(root) == text                      # no character lost or moved
        clean(root, set())                                  # never raises


def test_fuzz_random_garbage_never_crashes_and_keeps_every_character():
    rng = random.Random(7)
    alphabet = ["[", "]", f"{O}3{C}[", f"{O}7{C}", "word ", " ", "*", "(a)"]
    for _ in range(600):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 30)))
        root, issues = parse(text)
        assert _render(root) == text
        opens = text.count("[")
        closes = text.count("]")
        assert (len([i for i in issues if i["kind"] == "unclosed_bracket"]) - len([i for i in issues if i["kind"] == "unbalanced_close"])) == opens - closes


# ---------- 6-ii: footnote typing ----------
@pytest.mark.parametrize("text,kind,removes", [
    ("Subs. by F.A.O., 1975, Art. 2 and Table, for “Central Government”", "substituted", False),
    ("Ins. by the Finance Act, 1956 (I of 1956), s. 12", "inserted", False),
    ("Added ibid.", "inserted", False),
    # "The word(s) X omitted" names words taken out of a section that is still in force: the bracket it marks holds LIVE text, so it is kept
    ("The word “Indian” omitted by A.O, 1949.", "omitted", False),
    ("The words —or to the unnatural lust of any person,‖ omitted by the Offences of Zina Ordinance, 1979.", "omitted", False),
    ("Omitted by the Federal Laws (Revision and Declaration) Ordinance, 1981.", "omitted", True),
    ("Proviso omitted ibid.", "omitted", True),
    ("Rep. by the Repealing Act, 1914 (10 of 1914)", "repealed", True),
    ("Omitted, added and subs. by Ordinance No. LII of 1980, s. 16.", "mixed", False),
    ("See foot-note 1, on page 558, supra.", "reference", False),
    ("The 1st January, 1911, see Gen. R. & O.", "reference", False),
    ("Renumbered as sub-section (2) by Act 5 of 1990", "renumbered", False),
])
def test_footnote_types(text, kind, removes):
    c = classify_footnote(text)
    assert c["type"] == kind and c["removes_content"] is removes


def test_replaced_words_are_captured_never_rebuilt():
    c = classify_footnote("Subs. by F.A.O., 1975, Art. 2 and Table, for “Central Government” which had been subs. by A.O., 1937, for “G.G. in C”")
    assert c["replaced_text"] == "“Central Government”"


def test_authority_extraction_and_year():
    a = extract_authority("Subs. by F.A.O., 1975, Art. 2 and Table, for “Central Government”")
    assert a["authority"] == "F.A.O., 1975" and a["instrument_year"] == 1975
    a = extract_authority("Subs. by the Federal Laws (Revision and Declaration) Ordinance, 1981 (XXVII of 1981), s. 3 and 2nd Sch.")
    assert a["authority"].startswith("Federal Laws (Revision and Declaration) Ordinance, 1981") and a["instrument_year"] == 1981
    assert extract_authority("Subs. ibid., for “British Indian”")["ibid"] is True


def test_ibid_inherits_the_previous_authority_on_the_same_page():
    fns = {(1, 1): {"text": "Subs. by Finance Act, 1972 (30 of 1972), s. 3", "verbatim": "", "number": 1},
           (1, 2): {"text": "Subs. ibid., for “x”", "verbatim": "", "number": 2}}
    u = process_unit("S1", "S1", f"{O}1{C}[a] {O}2{C}[b]", [(1, 1), (1, 2)], 1, fns)
    n2 = u["nodes"][1]
    assert n2["authority"] == "Finance Act, 1972 (30 of 1972)" and n2["authority_inherited"] and n2["enacted_on"] == "1972"


# ---------- 6-ii: dates (day-first, precision, never guessed) ----------
def test_effective_date_numeric_and_textual_forms():
    assert extract_dates("Subs. by Act (w.e.f. 14-10-1955)")["effective_from"] == "1955-10-14"
    assert extract_dates("Subs. by Act (with effect from the 14th of October, 1955).")["effective_from"] == "1955-10-14"
    assert extract_dates("Subs. by Act, with effect from the 1st July, 1956")["effective_from"] == "1956-07-01"
    assert extract_dates("w.e.f. 01-07-2007")["effective_from"] == "2007-07-01"          # day first, not month first


def test_two_digit_year_is_kept_raw_and_not_expanded():
    d = extract_dates("Subs. by Act (w.e.f. 13-10-72)")
    assert d["effective_from"] is None and d["effective_raw"] == "13-10-72"
    assert build_amendment("Subs. by Act, 1972 (w.e.f. 13-10-72)")["effective_source"] == "stated_unparsed"


def test_invalid_calendar_date_has_no_iso_value():
    assert extract_dates("Subs. by Act (w.e.f. 31-02-1955)")["effective_from"] is None


def test_instrument_date_is_the_enacted_date_with_day_precision():
    a = build_amendment("Subs. by Notifn. No. BCD. 2/81, dt. 13-12-1981, for “x”")
    assert a["enacted_on"] == "1981-12-13" and a["enacted_precision"] == "day"


def test_no_printed_date_means_null_and_not_stated_with_year_fallback_for_enacted_only():
    a = build_amendment("Subs. by the Federal Laws (Revision and Declaration) Ordinance, 1981 (XXVII of 1981), s. 3")
    assert a["effective_from"] is None and a["effective_source"] == "not_stated"
    assert a["enacted_on"] == "1981" and a["enacted_precision"] == "year" and a["retrospective"] is None


def test_retrospective_when_effective_before_enacted():
    a = build_amendment("Subs. by the Central Laws (Statute Reform) Ordinance, 1960 (XXI of 1960), s. 3 (with effect from the 14th of October, 1955).")
    assert a["effective_from"] == "1955-10-14" and a["enacted_on"] == "1960" and a["retrospective"] is True


# ---------- 6-iii: hashes ----------
def test_canonical_ignores_whitespace_and_dash_artefacts_but_not_words():
    assert canonical("a  b\n c") == canonical("a b c")
    assert canonical("heading.___(1) x") == canonical("heading.—(1) x")
    assert canonical("enabled as follow") != canonical("enabled as follows")


def test_section_hash_changes_with_text_or_footnote_but_not_with_layout():
    h = section_hash("A:S1", "text  one", ["Subs. by X"])
    assert h == section_hash("A:S1", "text one", ["Subs.  by X"])
    assert h != section_hash("A:S1", "text two", ["Subs. by X"]) and h != section_hash("A:S1", "text one", ["Subs. by Y"])
    assert h != section_hash("A:S2", "text one", ["Subs. by X"])


def test_content_hash_depends_on_section_hashes_in_order():
    a = content_hash("T", "pre", [("k1", "h1"), ("k2", "h2")], [])
    assert a == content_hash("T", "pre", [("k1", "h1"), ("k2", "h2")], [])
    assert a != content_hash("T", "pre", [("k2", "h2"), ("k1", "h1")], []) and a != content_hash("T", "pre", [("k1", "h1")], [])


# ---------- cross-section brackets ----------
def test_wrapper_opened_in_one_section_and_closed_in_a_later_one_is_paired():
    a = process_unit("S25A", "S25A", f"{O}3{C}[(1) text continues", [(3, 1)], 1, {})
    b = process_unit("S25B", "S25B", "more text of the substitution.]", [], 1, {})
    c = process_unit("S26", "S26", "a stray ] here", [], 1, {})
    pair_cross_section_brackets([a, b, c])
    assert a["brackets_ok"] and b["brackets_ok"] and not c["brackets_ok"]      # only exact pairings are accepted
    assert any(i["kind"] == "cross_section_close" and i["opened_in"] == "S25A" for i in b["issues"])


# ---------- the plan's worked example on the real PDF ----------
GTTA = config.DATASETS_DIR / "ExciseTaxation Laws" / "Government Trading Taxation Act, 1926.pdf"


@pytest.mark.skipif(not GTTA.exists(), reason="corpus not present")
def test_gtta_matches_the_plans_amendment_table_and_versions(tmp_path):
    r = run_act(GTTA, config.DATASETS_DIR, tmp_path)
    a = json.loads((tmp_path / r["dir"] / "amendments.json").read_text(encoding="utf-8"))
    by_marker = {}
    for u in [a["preamble"]] + a["sections"]:
        for n in u["nodes"]:
            by_marker.setdefault(n["marker"], n)
    assert sorted(by_marker) == [1, 2, 3, 4, 5, 6]
    assert [by_marker[m]["type"] for m in (1, 2, 3, 4, 5, 6)] == ["substituted", "substituted", "omitted", "inserted", "substituted", "substituted"]
    assert [by_marker[m]["enacted_on"] for m in (1, 2, 3, 4, 5, 6)] == ["1960", "1981", "1964", "1956", "1975", "1937"]
    assert by_marker[1]["effective_from"] == "1955-10-14" and by_marker[1]["retrospective"] is True
    assert all(by_marker[m]["effective_from"] is None and by_marker[m]["effective_source"] == "not_stated" for m in (2, 3, 4, 5, 6))
    assert by_marker[2]["scope"] == "whole_section" and by_marker[5]["applies_to"] == "S1(2)"
    assert "in Pakistan of the Government of a Province of Pakistan in respect" in a["preamble"]["clean"].replace("\n", " ")
    assert a["current_as_of"] == "1981" and a["current_as_of_kind"] == "lower_bound" and a["current_as_of_precision"] == "year"
    v = a["sections"][1]["versions"]
    assert [x["text_known"] for x in v] == [False, True] and v[0]["valid_to"] == v[1]["valid_from"] == "1981"
    assert v[0]["valid_from"] == "1926-02-24" and v[0]["valid_from_source"] == "assent_date" and v[1]["is_current"]
    assert a["summary"]["unbalanced_units"] == 0 and a["summary"]["unlinked_markers"] == 0 and a["summary"]["footnotes_without_node"] == 0


@pytest.mark.skipif(not GTTA.exists(), reason="corpus not present")
def test_content_hash_is_stable_and_ignores_file_level_differences(tmp_path):
    r1 = run_act(GTTA, config.DATASETS_DIR, tmp_path / "a")
    r2 = run_act(GTTA, config.DATASETS_DIR, tmp_path / "b", force=True)
    a1 = json.loads((tmp_path / "a" / r1["dir"] / "amendments.json").read_text(encoding="utf-8"))
    a2 = json.loads((tmp_path / "b" / r2["dir"] / "amendments.json").read_text(encoding="utf-8"))
    assert a1["content_sha256"] == a2["content_sha256"] and a1["hash_spec"] == "v1"
    # a re-download with a different file hash (new printed date, new metadata) but identical text
    structure = json.loads((tmp_path / "a" / r1["dir"] / "structure.json").read_text(encoding="utf-8"))
    fns = json.loads((tmp_path / "a" / r1["dir"] / "footnotes.json").read_text(encoding="utf-8"))
    ing = json.loads((tmp_path / "a" / r1["dir"] / "ingest.json").read_text(encoding="utf-8"))
    ing2 = dict(ing, file_sha256="f" * 64, retrieved_on="2030-01-01", printed_date="2030-01-01")
    assert process_act(structure, fns, ing2)["content_sha256"] == a1["content_sha256"]
    structure["sections"][0]["text_verbatim"] += " changed"
    assert process_act(structure, fns, ing)["content_sha256"] != a1["content_sha256"]
