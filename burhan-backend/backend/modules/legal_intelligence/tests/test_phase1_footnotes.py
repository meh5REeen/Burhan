"""Stage 4a tests: footnote zone, marker linking and the real-corpus quirks behind each rule."""
import json
from pathlib import Path

import pytest

from backend.modules.legal_intelligence.corpus_indexing.pipeline import config
from backend.modules.legal_intelligence.corpus_indexing.pipeline.footnotes import (
    body_font_size, classify_footnotes, footnote_start)
from backend.modules.legal_intelligence.corpus_indexing.pipeline.runner import run_act

H = 842.0
_n = {"i": 0}


def ln(page, y, text, size=12.0, markers=None, zone="body"):
    _n["i"] += 1
    return {"page": page, "block": 0, "line": _n["i"], "bbox": [72, y, 400, y + 10], "text": text, "raw_text": text,
            "size": size, "markers": list(markers or []), "marker_source": ["flag"] * len(markers or []),
            "bold": 0.0, "italic": 0.0, "zone": zone, "flags": {}}


def run(lines):
    classified, report = classify_footnotes(lines, {"1": H, "2": H, "3": H})
    return classified, {p["page"]: p for p in report["pages"]}, report


def kinds(classified, page):
    return {l["text"][:20]: l["kind"] for l in classified if l["page"] == page}


# ---------- what a footnote start looks like ----------
def test_footnote_starts_with_marker_followed_by_text_not_a_bracket():
    assert footnote_start("⟦1⟧Subs. by Act 5 of 1990")[:2] == (1, "superscript")
    assert footnote_start("⟦1⟧[* * *]") is None           # body amendment bracket at line start
    assert footnote_start("1. Short title") is None                 # a section heading is not a footnote
    assert footnote_start("2Subs. by SRO 930")[:2] == (2, "plain_digit")
    assert footnote_start("lSubs. by A. O., 1937")[:2] == (1, "letter_as_one")
    assert footnote_start("It was held") is None


# ---------- body size must survive footnote-heavy short Acts ----------
def test_body_size_is_not_fooled_by_footnote_heavy_pages():
    body = [ln(1, 100, "x" * 400, 12.0)]
    foot = [ln(1, 600 + i * 9, "y" * 300, 7.5) for i in range(10)]       # footnote text outweighs body 7:1 by length
    title = [ln(1, 60, "THE ACT", 14.0)]                                 # headings are too little text to count
    assert body_font_size(body + foot + title) == 12.0


# ---------- zone detection ----------
def test_basic_split_links_marker_to_footnote():
    lines = [ln(1, 100, "1. Short title.—(1) the ⟦2⟧[Federal Government] may", markers=[2]),
             ln(1, 700, "⟦2⟧Subs. by F.A.O., 1975, for “Central”", 8.04),
             ln(1, 710, "continued footnote text", 8.04)]
    classified, pages, _ = run(lines)
    assert [f["number"] for f in pages[1]["footnotes"]] == [2]
    assert pages[1]["footnotes"][0]["text"] == "Subs. by F.A.O., 1975, for “Central” continued footnote text"
    assert pages[1]["issues"] == []
    assert [l["kind"] for l in classified] == ["body", "footnote", "footnote"]


def test_small_schedule_table_above_footnotes_is_not_swallowed():
    table = [ln(1, 300 + i * 12, f"Row {i} .. .. ..", 9.96) for i in range(6)]      # 9.96 pt form, body is 12 pt
    lines = [ln(1, 100, "x" * 400, 12.0)] + table + [ln(1, 720, "⟦1⟧Subs. by Act", 6.96)]
    classified, pages, _ = run(lines)
    assert all(l["kind"] == "body" for l in classified if l["text"].startswith("Row"))
    assert [f["number"] for f in pages[1]["footnotes"]] == [1]


def test_list_order_does_not_matter_only_position_does():
    # PyMuPDF can list the footnote BEFORE the table in the line list; geometry must still win.
    foot = ln(1, 720, "⟦1⟧Subs. by Act", 6.96)
    table = [ln(1, 300 + i * 12, f"Row {i}", 9.96) for i in range(4)]
    classified, pages, _ = run([ln(1, 100, "x" * 400), foot] + table)
    assert all(l["kind"] == "body" for l in classified if l["text"].startswith("Row"))


def test_footnotes_of_two_sizes_on_one_page_are_all_footnotes():
    lines = [ln(1, 100, "x" * 400), ln(1, 600, "⟦1⟧Subs. A", 8.04), ln(1, 640, "⟦2⟧Subs. B", 9.0),
             ln(1, 700, "⟦3⟧Subs. C", 8.04)]
    _, pages, _ = run(lines)
    assert [f["number"] for f in pages[1]["footnotes"]] == [1, 2, 3]


def test_body_marker_at_line_start_is_not_a_footnote():
    lines = [ln(1, 100, "⟦3⟧[Provided further that the State Bank", 9.0, markers=[3]), ln(1, 700, "⟦3⟧Subs. by Act", 8.04),
             ln(1, 720, "x" * 400, 12.0)]
    _, pages, _ = run(lines)
    assert pages[1]["body_markers"] == [3] and [f["number"] for f in pages[1]["footnotes"]] == [3]


# ---------- linking rules ----------
def test_one_footnote_cited_by_several_spans_is_legitimate():
    lines = [ln(1, 100, "the ⟦3⟧[Federal Government] and ⟦3⟧[Federal Government]", markers=[3, 3]),
             ln(1, 700, "⟦3⟧See foot-note 1", 8.04)]
    _, pages, _ = run(lines)
    assert pages[1]["issues"] == [] and pages[1]["reused_markers"] == [3]


def test_marker_without_footnote_is_reported_never_invented():
    lines = [ln(1, 100, "the ⟦5⟧[Federal Government]", markers=[5]), ln(1, 700, "⟦1⟧Subs. by Act", 8.04)]
    _, pages, _ = run(lines)
    kinds_ = {i["kind"]: i["numbers"] for i in pages[1]["issues"]}
    assert kinds_["marker_without_footnote"] == [5] and kinds_["footnote_without_marker"] == [1]


def test_duplicate_footnote_numbers_are_reported_not_repaired():
    lines = [ln(1, 100, "x ⟦1⟧[a]", markers=[1]), ln(1, 700, "⟦1⟧Subs. one", 8.04), ln(1, 720, "⟦1⟧Subs. two", 8.04)]
    _, pages, _ = run(lines)
    assert any(i["kind"] == "duplicate_footnote_number" for i in pages[1]["issues"])


def test_footnote_overflowing_to_top_of_next_page_is_linked_across_pages():
    page1 = [ln(1, 100, "x" * 300), ln(1, 200, "the ⟦8⟧[pesticide]", markers=[8])]
    page1 += [ln(1, 600 + i * 12, f"⟦{i + 1}⟧Subs. fn {i + 1}", 8.04) for i in range(7)]
    # a normal page elsewhere teaches the Act's footnote size (>= 3 starts)
    page3 = [ln(3, 100, "x" * 300)] + [ln(3, 600 + i * 12, f"⟦{i + 1}⟧Subs. fn", 8.04) for i in range(3)]
    page3[0]["markers"] = []
    page2 = [ln(2, 60, "⟦8⟧Subs. by Act 19 of 1992, s. 4 for brand", 8.04), ln(2, 100, "y" * 400, 12.0)]
    _, pages, _ = run(page1 + page2 + page3)
    p1 = {i["kind"]: i["numbers"] for i in pages[1]["issues"]}
    assert "marker_without_footnote" not in p1 and pages[1]["overflow_links"] == [8]
    assert not any(i["kind"] == "footnote_without_marker" for i in pages[2]["issues"])
    assert pages[2]["footnotes"][0]["overflow_from_previous_page"] is True


# ---------- the typed-marker fallbacks (only with a matching footnote on the page) ----------
def test_plain_digit_and_letter_l_markers_are_retagged_only_with_matching_footnote():
    lines = [ln(1, 100, "5[Provided further that the Bank may"), ln(1, 130, "The l[provincial Government] may"),
             ln(1, 160, "see 9[something] else"),
             ln(1, 700, "⟦5⟧Added ibid.", 8.04), ln(1, 715, "lSubs. by A. O., 1937, for L. G.", 8.04)]
    classified, pages, _ = run(lines)
    body = {l["text"][:12]: l for l in classified if l["kind"] == "body"}
    assert body["⟦5⟧[Provided"]["markers"] == [5]
    assert any("⟦1⟧[provincial" in l["text"] for l in classified)
    assert any(l["text"].startswith("see 9[something]") for l in classified)        # no footnote 9 -> left alone
    assert len(pages[1]["retagged"]) == 2


def test_lone_small_digit_line_is_a_marker_only_if_the_footnote_exists():
    lines = [ln(1, 100, "THE REVENUE RECOVERY ACT, 1890", 14.0), ln(1, 103, "1", 8.04), ln(1, 130, "ACT NO. I OF 1890"),
             ln(1, 200, "7", 8.04),                                              # no footnote 7: stays plain text
             ln(1, 700, "⟦1⟧For Statement of Objects", 8.04)]
    classified, pages, _ = run(lines)
    orphan = [l for l in classified if l["marker_source"] == ["orphan_line"]]
    assert len(orphan) == 1 and orphan[0]["text"] == "⟦1⟧" and orphan[0]["markers"] == [1]
    assert any(l["text"] == "7" for l in classified)
    assert pages[1]["issues"] == []


# ---------- real data ----------
ELECTRICITY = config.DATASETS_DIR / "Electricity Act, 1910.pdf"


@pytest.mark.skipif(not ELECTRICITY.exists(), reason="corpus not present")
def test_electricity_act_page5_footnotes_link_exactly(tmp_path):
    r = run_act(ELECTRICITY, config.DATASETS_DIR, tmp_path)
    rep = json.loads((tmp_path / r["dir"] / "footnotes.json").read_text(encoding="utf-8"))
    p5 = next(p for p in rep["pages"] if p["page"] == 5)
    assert [f["number"] for f in p5["footnotes"]] == [1, 2, 3, 4, 5, 6, 7]
    assert sorted(set(p5["body_markers"])) == [1, 2, 3, 4, 5, 6, 7] or sorted(set(p5["body_markers"])) == [2, 3, 4, 5, 6, 7]
    assert p5["footnotes"][4]["text"].startswith("Subs. by F.A.O., 1975")
    assert "⟦" not in p5["footnotes"][4]["text"]
