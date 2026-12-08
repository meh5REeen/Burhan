"""Phase 1 tests: stages 0-3. Run from the repo root:  python -m pytest backend/modules/legal_intelligence/tests -q"""
import json
from pathlib import Path

import pymupdf
import pytest

from backend.modules.legal_intelligence.corpus_indexing.pipeline import config
from backend.modules.legal_intelligence.corpus_indexing.pipeline.denoise import denoise
from backend.modules.legal_intelligence.corpus_indexing.pipeline.extract import extract
from backend.modules.legal_intelligence.corpus_indexing.pipeline.runner import run_act
from backend.modules.legal_intelligence.corpus_indexing.pipeline.textnorm import normalize_line
from backend.modules.legal_intelligence.corpus_indexing.pipeline.triage import triage


# ---------- helpers ----------
def make_pdf(path: Path, pages: list[list[tuple]]) -> Path:
    """pages = list of pages; each page = list of (x, y, text, fontsize)."""
    doc = pymupdf.open()
    for items in pages:
        page = doc.new_page(width=595, height=842)
        for x, y, text, size in items:
            page.insert_text((x, y), text, fontsize=size, fontname="helv")
    doc.save(path)
    doc.close()
    return path


def L(page, y, text, x=72, h=14):
    return {"page": page, "block": 0, "line": 0, "bbox": [x, y, x + 300, y + h], "text": text,
            "size": 12.0, "markers": [], "marker_source": [], "bold": 0.0, "italic": 0.0, "sup_other": []}


def raw_for(n_pages):
    return {"pages": [{"number": i, "width": 595, "height": 842, "blocks": []} for i in range(1, n_pages + 1)]}


# ---------- text normalisation ----------
def test_dash_artefacts_become_em_dash():
    assert normalize_line("Short title.___(1) This Act") == "Short title.—(1) This Act"
    assert normalize_line("in the following cases, namely:___") == "in the following cases, namely:—"
    assert normalize_line("under this Part___") == "under this Part—"
    assert normalize_line("a⸻b") == "a—b"


def test_underscore_dash_between_words_and_after_punctuation():
    assert normalize_line("of a contract of sale__according to") == "of a contract of sale—according to"
    assert normalize_line("the following matters, namely: __") == "the following matters, namely:—"
    assert normalize_line("(a)___When presented") == "(a)—When presented"


def test_real_form_blanks_are_left_alone():
    assert normalize_line("Name: ________") == "Name: ________"
    assert normalize_line("Name ___ here") == "Name ___ here"


def test_unicode_and_spaces():
    assert normalize_line("a  b") == "a b"
    assert normalize_line("x;y") == "x;y"        # Greek question mark -> semicolon
    assert normalize_line("soft­hyphen") == "softhyphen"
    assert normalize_line("pre‑fix") == "pre-fix"


def test_markers_and_official_typos_survive_normalisation():
    s = "It is enabled as follow: ⟦2⟧[word] 1. Short"
    assert normalize_line(s) == s


# ---------- stage 2: superscripts ----------
def test_superscript_digit_becomes_marker_but_section_number_does_not(tmp_path):
    pdf = make_pdf(tmp_path / "a.pdf", [[
        (72, 100, "2. Definitions. In this Act the Government of", 12),
        (72, 130, "may be called the", 12), (170, 126, "5", 7), (176, 130, "[Federal Government] here", 12),
    ]])
    _, lines = extract(pdf)
    text = "\n".join(l["text"] for l in lines)
    assert "2. Definitions" in text and "⟦2⟧" not in text      # section number stays plain
    assert "⟦5⟧" in text                                       # raised small digit is a marker
    marked = [l for l in lines if l["markers"]]
    assert marked and marked[0]["markers"] == [5]


def _span(text, size, flags=0, y=100.0):
    return {"text": text, "size": size, "flags": flags, "origin": (0, y)}


def test_ordinal_suffix_is_not_a_marker_even_when_superscript():
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.extract import line_from_spans
    built = line_from_spans([_span("[18", 12), _span("th", 8, flags=1, y=96), _span(" March, 1910]", 12)])
    assert built["text"] == "[18th March, 1910]" and built["markers"] == [] and built["sup_other"] == ["th"]


def test_flagged_superscript_digits_are_markers_and_long_numbers_are_not():
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.extract import line_from_spans
    built = line_from_spans([_span("word", 12), _span("12", 8, flags=1, y=96), _span(" and year", 12), _span("1998", 8, flags=1, y=96)])
    assert built["markers"] == [12] and "1998" in built["text"] and built["marker_source"] == ["flag"]


def test_raw_extraction_is_kept_untouched(tmp_path):
    pdf = make_pdf(tmp_path / "a.pdf", [[(72, 100, "hello", 12), (130, 96, "3", 7)]])
    raw, lines = extract(pdf)
    raw_text = "".join(s["text"] for b in raw["pages"][0]["blocks"] if b["type"] == 0
                       for l in b["lines"] for s in l["spans"])
    assert "⟦" not in raw_text and "3" in raw_text


# ---------- stage 1: triage ----------
def test_triage_flags_scanned_page_and_not_plain_text(tmp_path):
    doc = pymupdf.open()
    p = doc.new_page(width=595, height=842)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 100, 140), False)
    pix.set_rect(pix.irect, (200, 200, 200))
    p.insert_image(p.rect, pixmap=pix)                       # full-page image, no text
    q = doc.new_page(width=595, height=842)
    q.insert_text((72, 100), "The Government may by notification in the official Gazette make rules for the purposes of this Act.", fontsize=11)
    path = tmp_path / "t.pdf"
    doc.save(path)
    res = triage(path)
    assert [p["status"] for p in res["pages"]] == ["scanned", "ok"]
    assert res["needs_ocr_pages"] == [1]


def test_table_of_names_is_not_called_garbled(tmp_path):
    names = " ".join(["Methylphosphonyl", "dichloride", "Dimethyl", "methylphosphonate", "Armourer", "Blacksmith",
                      "Springsmith", "Bronzer", "Lacquerer", "Draughtsman", "Riveter", "Engine", "driver"] * 4)
    pdf = make_pdf(tmp_path / "n.pdf", [[(40, 100 + 14 * i, names[i * 60:(i + 1) * 60], 10) for i in range(8)]])
    assert triage(pdf)["pages"][0]["status"] == "ok"


def test_gibberish_is_called_garbled(tmp_path):
    junk = " ".join(["xqzt", "brgl", "kvnrp", "tplm", "wzcd", "hgfk"] * 12)
    pdf = make_pdf(tmp_path / "g.pdf", [[(40, 100 + 14 * i, junk[i * 70:(i + 1) * 70], 10) for i in range(8)]])
    assert triage(pdf)["pages"][0]["status"] == "garbled"


# ---------- stage 3: denoise ----------
def test_page_label_removed_and_checked_against_pdf_page_count():
    lines = [L(1, 100, "1. Short title.—(1) text"), L(1, 790, "Page 1 of 2"), L(2, 790, "Page 2 of 2")]
    kept, removed, meta = denoise(raw_for(2), lines)
    assert [k["text"] for k in kept] == ["1. Short title.—(1) text"]
    assert sum(r["reason"] == "page_label" for r in removed) == 2
    assert meta["page_labels"]["total_matches_pdf"] is True and not meta["page_labels"]["mismatches"]


def test_page_label_mismatch_is_reported():
    _, _, meta = denoise(raw_for(3), [L(1, 790, "Page 1 of 2")])
    assert meta["page_labels"]["total_matches_pdf"] is False


def test_printed_date_is_parsed_day_first_and_never_called_legal_currency():
    _, _, meta = denoise(raw_for(1), [L(1, 20, "Date: 24-03-2025")])
    pd = meta["printed_date"]
    assert pd["iso"] == "2025-03-24" and pd["precision"] == "day" and pd["meaning"] == "unconfirmed"


def test_updated_till_is_captured_separately_from_printed_date():
    _, _, meta = denoise(raw_for(1), [L(1, 20, "Updated till 05.07.2019")])
    assert meta["printed_date"] is None
    assert meta["updated_till"]["iso"] == "2019-07-05" and meta["updated_till"]["meaning"] == "unconfirmed"


def test_invalid_date_keeps_raw_but_no_iso():
    _, _, meta = denoise(raw_for(1), [L(1, 20, "Date: 31-02-2025")])
    assert meta["printed_date"]["iso"] is None and meta["printed_date"]["raw"] == "Date: 31-02-2025"


def test_uploaded_on_and_dated_stamps_are_furniture_not_law():
    kept, removed, meta = denoise(raw_for(1), [L(1, 800, "Last uploaded on 25.9.2023"), L(1, 810, "Dated: 24-06-2026")])
    assert not kept and meta["uploaded_on"]["iso"] == "2023-09-25"
    assert meta["furniture_dates_other"][0]["iso"] == "2026-06-24"


def test_footnote_in_bottom_margin_is_kept_and_not_flagged():
    fn = L(1, 780, "⟦4⟧Subs. by the Act, 1972 (30 of 1972), s.3 (w.e.f. 13-10-1972).")
    kept, _, meta = denoise(raw_for(1), [fn])
    assert len(kept) == 1 and not meta["unmatched_margin_dates"]


def test_body_text_that_looks_like_a_date_is_not_removed():
    kept, _, _ = denoise(raw_for(1), [L(1, 300, "Date: 24-03-2025")])        # mid-page, not furniture
    assert len(kept) == 1


def test_repeated_margin_text_removed_only_in_long_documents():
    many = [L(p, 20, "THE PAKISTAN CODE") for p in range(1, 7)]
    kept, removed, _ = denoise(raw_for(6), many)
    assert not kept and removed[0]["reason"] == "repeated_margin_text"
    few = [L(p, 20, "THE PAKISTAN CODE") for p in range(1, 3)]
    kept, _, _ = denoise(raw_for(2), few)
    assert len(kept) == 2                                                # short Acts: never guess


def test_empty_and_symbol_only_lines_dropped_text_kept_verbatim_with_markers():
    lines = [L(1, 100, ""), L(1, 120, "   "), L(1, 140, "It is hereby enabled as follow:—")]
    lines.append(L(1, 160, "the ⟦2⟧[word]"))
    kept, removed, meta = denoise(raw_for(1), lines)
    assert [k["text"] for k in kept] == ["It is hereby enabled as follow:—", "the ⟦2⟧[word]"]
    assert kept[1]["raw_text"] == "the ⟦2⟧[word]"
    assert {r["reason"] for r in removed} == {"empty_or_symbol_only"}


def test_front_matter_is_cover_and_contents_pages_only():
    lines = [L(1, 100, "THE TEST ACT, 1926"), L(1, 130, "CONTENTS"), L(1, 160, "1. Short title"),
             L(2, 100, "ACT No. III OF 1926"), L(2, 130, "WHEREAS it is expedient")]
    kept, _, meta = denoise(raw_for(2), lines)
    assert meta["front_matter"]["pages"] == [1] and meta["front_matter"]["confidence"] == "high"
    assert {k["page"]: k["zone"] for k in kept} == {1: "front_matter", 2: "body"}


def test_no_contents_means_no_front_matter():
    _, _, meta = denoise(raw_for(1), [L(1, 100, "ACT No. III OF 1926")])
    assert meta["front_matter"]["pages"] == []


# ---------- runner: idempotent, resumable, failure-tolerant ----------
def test_runner_is_idempotent_and_force_reruns(tmp_path):
    ds = tmp_path / "datasets" / "Civil Laws"
    ds.mkdir(parents=True)
    pdf = make_pdf(ds / "Test Act, 1926.pdf", [[(72, 100, "1. Short title.", 12)]])
    out = tmp_path / "out"
    r1 = run_act(pdf, tmp_path / "datasets", out)
    assert r1["ok"]
    d = out / r1["dir"]
    for f in ("ingest.json", "triage.json", "raw_spans.json.gz", "lines.json", "denoised.json", "removed.json", "metadata.json"):
        assert (d / f).exists(), f
    st1 = json.loads((d / "stage_status.json").read_text())
    r2 = run_act(pdf, tmp_path / "datasets", out)
    assert json.loads((d / "stage_status.json").read_text()) == st1           # nothing re-ran
    r3 = run_act(pdf, tmp_path / "datasets", out, force=True)
    assert r3["ok"] and all(v["status"] == "done" for v in json.loads((d / "stage_status.json").read_text())["stages"].values())
    ing = json.loads((d / "ingest.json").read_text())
    assert ing["category"] == "Civil Laws" and ing["content_sha256"] is None and ing["printed_date_meaning"] == "unconfirmed"


def test_uncategorized_when_pdf_is_in_datasets_root(tmp_path):
    ds = tmp_path / "datasets"
    ds.mkdir()
    pdf = make_pdf(ds / "Loose Act.pdf", [[(72, 100, "hello", 12)]])
    r = run_act(pdf, ds, tmp_path / "out")
    assert json.loads((tmp_path / "out" / r["dir"] / "ingest.json").read_text())["category"] == "uncategorized"


def test_corrupt_pdf_is_recorded_not_raised(tmp_path):
    ds = tmp_path / "datasets" / "Civil Laws"
    ds.mkdir(parents=True)
    bad = ds / "Broken.pdf"
    bad.write_bytes(b"not a pdf")
    r = run_act(bad, tmp_path / "datasets", tmp_path / "out")
    assert r["ok"] is False and r["failed_stage"] in ("ingest", "triage") and r["review"]


# ---------- real data (skipped if the corpus is absent) ----------
ELECTRICITY = config.DATASETS_DIR / "Electricity Act, 1910.pdf"


@pytest.mark.skipif(not ELECTRICITY.exists(), reason="corpus not present")
def test_electricity_act_markers_footnotes_and_noise(tmp_path):
    r = run_act(ELECTRICITY, config.DATASETS_DIR, tmp_path)
    d = tmp_path / r["dir"]
    kept = json.loads((d / "denoised.json").read_text(encoding="utf-8"))
    meta = json.loads((d / "metadata.json").read_text(encoding="utf-8"))
    p5 = [k for k in kept if k["page"] == 5]
    assert sorted({m for k in p5 for m in k["markers"]}) == [1, 2, 3, 4, 5, 6, 7]
    assert any("⟦2⟧[*] Electricity" in k["text"] for k in p5)           # marker before a bracket
    assert any(k["text"].startswith("⟦5⟧[Federal Government]") or "⟦5⟧[Federal Government]" in k["text"] for k in p5)
    assert any("[18th March, 1910]" in k["text"] for k in p5)                    # ordinal not tagged
    assert meta["front_matter"]["pages"] == [1, 2, 3, 4]
    assert meta["page_labels"]["total_matches_pdf"] is True
    joined = "\n".join(k["text"] for k in kept)
    assert "Page 5 of 49" not in joined and "___" not in joined.replace("________", "")
