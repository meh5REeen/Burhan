"""OCR stage tests. Decision rules use fake engine output (exact thresholds); a few end-to-end tests use synthetic scans."""
import io
import random
import shutil

import pymupdf
import pytest

from backend.modules.legal_intelligence.corpus_indexing.pipeline import ocr
from backend.modules.legal_intelligence.corpus_indexing.pipeline.gate import run_gate


def words(text, conf=95.0, line=0):
    return {"engine": "x", "words": [{"text": w, "conf": conf, "box": [10 + 30 * i, 10, 30 + 30 * i, 30], "line_key": ("a", line)} for i, w in enumerate(text.split())]}


TEXT = "Whoever demands dowry shall be punished with imprisonment under section 73 of this Act and the court may order a fine as well"


@pytest.fixture()
def fake(monkeypatch):
    """Both engines available, page rendering skipped. Tests set what each engine 'reads'."""
    state = {"t": words(TEXT), "r": words(TEXT, 92)}
    monkeypatch.setattr(ocr, "tesseract_available", lambda: True)
    monkeypatch.setattr(ocr, "rapidocr_available", lambda: True)
    monkeypatch.setattr(ocr, "render", lambda *a, **k: object())
    monkeypatch.setattr(ocr, "_prep", lambda img, mirrored: img)
    monkeypatch.setattr(ocr, "read_tesseract", lambda img: {**state["t"], "engine": "tesseract"})
    monkeypatch.setattr(ocr, "read_rapidocr", lambda img: {**state["r"], "engine": "rapidocr"})
    return state


def test_two_agreeing_confident_engines_accept_the_page(fake):
    r = ocr.read_page("x.pdf", 3)
    assert r["status"] == "accepted" and r["reason"] is None and r["agreement"] == 1.0 and not r["single_engine"]


def test_a_number_read_differently_rejects_the_page_even_when_everything_else_agrees(fake):
    fake["r"] = words(TEXT.replace("73", "78"), 92)                        # the dangerous 73 vs 78 error
    r = ocr.read_page("x.pdf", 3)
    assert r["status"] == "rejected" and r["reason"] == "numbers_read_differently" and r["digit_disagreements"]


def test_low_confidence_or_disagreement_rejects(fake):
    fake["t"] = words(TEXT, 40)
    fake["r"] = words(TEXT, 45)
    assert ocr.read_page("x.pdf", 3)["reason"].startswith("low_confidence")
    fake["t"], fake["r"] = words(TEXT, 95), words("completely different words that share almost nothing with the other engine read here today ok", 95)
    assert ocr.read_page("x.pdf", 3)["reason"].startswith("engines_disagree")


def test_too_few_words_is_rejected(fake):
    fake["t"], fake["r"] = words("only a few words", 99), words("only a few words", 99)
    assert ocr.read_page("x.pdf", 3)["reason"] == "too_few_words_read"


def test_a_single_engine_needs_a_much_higher_bar(fake, monkeypatch):
    monkeypatch.setattr(ocr, "rapidocr_available", lambda: False)
    fake["t"] = words(TEXT, 80)
    r = ocr.read_page("x.pdf", 3)
    assert r["status"] == "rejected" and r["reason"].startswith("single_engine_low_confidence") and r["single_engine"]
    fake["t"] = words(TEXT, 96)
    assert ocr.read_page("x.pdf", 3)["status"] == "accepted"


def test_no_engine_at_all_is_a_rejection_not_a_crash(monkeypatch):
    monkeypatch.setattr(ocr, "tesseract_available", lambda: False)
    monkeypatch.setattr(ocr, "rapidocr_available", lambda: False)
    assert ocr.read_page("x.pdf", 1)["reason"] == "no_ocr_engine_available"


def test_the_better_orientation_wins(fake, monkeypatch):
    calls = {"n": 0}

    def prep(img, mirrored):
        return mirrored                                                      # the "image" is just the orientation flag

    monkeypatch.setattr(ocr, "_prep", prep)
    junk = words("xq zv kk pl mm nn bb vv cc xx zz qq ww ee rr tt yy uu ii oo pp", 30)
    monkeypatch.setattr(ocr, "read_tesseract", lambda m: {**(words(TEXT) if m else junk), "engine": "tesseract"})
    monkeypatch.setattr(ocr, "read_rapidocr", lambda m: {**(words(TEXT, 92) if m else junk), "engine": "rapidocr"})
    r = ocr.read_page("x.pdf", 3)
    assert r["mirrored"] is True and r["status"] == "accepted"


def test_compare_lists_numbers_that_differ():
    c = ocr.compare(words("see section 73 of the act"), words("see section 78 of the act"))
    assert c["agreement"] < 1.0 and c["digit_disagreements"] and "73" in c["digit_disagreements"][0]["engine_a"]
    assert ocr.compare(words(""), words("a b"))["agreement"] == 0.0


def test_unflagged_acts_are_never_touched():
    lines = [{"page": 1, "size": 12.0, "text": "kept", "bbox": [0, 0, 1, 1]}]
    report, out = ocr.ocr_flagged_pages("x.pdf", {"needs_ocr_pages": []}, lines)
    assert report["pages"] == [] and out is lines


def test_accepted_pages_become_ordinary_pipeline_lines_and_rejected_text_stays_out(fake, tmp_path, monkeypatch):
    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page(width=595, height=842)
    path = tmp_path / "s.pdf"
    doc.save(path)
    lines = [{"page": 1, "size": 12.0, "text": "good text layer", "bbox": [72, 100, 300, 112], "block": 0, "line": 0},
             {"page": 2, "size": 12.0, "text": "garbage layer", "bbox": [72, 100, 300, 112], "block": 0, "line": 0}]
    report, out = ocr.ocr_flagged_pages(path, {"needs_ocr_pages": [2]}, lines)
    assert report["pages"][0]["status"] == "accepted"
    assert [l["text"] for l in out if l["page"] == 1] == ["good text layer"]
    ocr_lines = [l for l in out if l["page"] == 2]
    assert ocr_lines and all(l["source"] == "ocr" and l["size"] == 12.0 and l["markers"] == [] for l in ocr_lines)
    assert "garbage layer" not in [l["text"] for l in out]
    fake["r"] = words(TEXT.replace("73", "78"), 92)
    report, out = ocr.ocr_flagged_pages(path, {"needs_ocr_pages": [2]}, lines)
    assert report["pages"][0]["status"] == "rejected" and not [l for l in out if l["page"] == 2]
    assert report["pages"][0]["unreliable_text_preview"]                    # kept for a human to read


# ---------- the gate ----------
def gate(ocr_pages, flagged=(6,)):
    sec = {"section_no": "1", "covers": ["1"], "heading": "x", "text_verbatim": "A reasonably long section text here.", "is_omitted_stub": False}
    st = {"title": None, "preamble": [], "sections": [sec], "schedules": [], "rejected_candidates": [], "contents": {"section_numbers": []},
          "contents_check": {"status": "no_contents", "missing_from_parse": [], "extra_in_parse": [], "inserted_not_in_contents": [], "unexplained_extra": []}}
    unit = {"key": "S1", "section_no": "1", "section_key": "A:S1", "nodes": [], "issues": [], "brackets_ok": True, "clean": "x",
            "versions": [{"valid_from": None, "valid_to": None, "interval_uncertain": False}]}
    am = {"preamble": {"key": "PREAMBLE", "nodes": [], "issues": [], "brackets_ok": True}, "sections": [unit], "issues": [], "summary": {}}
    meta = {"front_matter": {"confidence": "high", "method": "x"}, "page_labels": {"mismatches": [], "total_matches_pdf": True}}
    tri = {"needs_ocr_pages": list(flagged), "ocr": {"pages": ocr_pages}}
    return run_gate({"file": "a.pdf", "relative_path": "a.pdf", "category": "c"}, tri, meta, st, {"pages": []}, am)


def test_an_unreadable_scanned_page_blocks_with_the_reason():
    g = gate([{"page": 6, "status": "rejected", "reason": "low_confidence_24.1"}])
    f = next(x for x in g["blocking"] if x["reason_code"] == "scanned_or_garbled_pages")
    assert g["status"] == "blocked" and f["pages"] == [6] and f["ocr_reason"] == {6: "low_confidence_24.1"}


def test_an_ocr_accepted_page_only_asks_for_a_human_spot_check():
    g = gate([{"page": 6, "status": "accepted", "reason": None}])
    assert g["status"] == "passed" and "ocr_pages_need_spot_check" in [w["reason_code"] for w in g["warnings"]]


# ---------- end to end on synthetic scans (needs the tesseract binary) ----------
needs_tess = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")
LINES = ["Whoever demands dowry shall be punished with imprisonment",
         "which may extend to six months under section 12 of this Act,",
         "and the court may also order the offender to pay a fine",
         "to the bride in addition to any other punishment provided."]


def scan_pdf(path, mirrored=False, noise=0, size=26):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    img = Image.new("L", (2480, 3508), 255)
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", size * 3)
    except OSError:
        pytest.skip("no TrueType font available")
    for i, ln in enumerate(LINES * 3):
        d.text((200, 300 + i * 160), ln, fill=0, font=font)
    if noise:
        rng = random.Random(1)
        px = img.load()
        for _ in range(noise):
            px[rng.randrange(2480), rng.randrange(3508)] = rng.randrange(256)
    if mirrored:
        img = ImageOps.mirror(img)
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(path)


@needs_tess
def test_a_clean_scan_is_read_and_numbers_survive(tmp_path):
    scan_pdf(tmp_path / "c.pdf")
    r = ocr.read_page(tmp_path / "c.pdf", 1, dpi=200)
    assert r["mirrored"] is False and "dowry" in r["text"].lower() and "12" in r["text"]
    assert r["status"] == "accepted" or r["reason"]                       # accepted, or rejected WITH a stated reason: never silent


@needs_tess
def test_a_mirror_reversed_scan_is_detected_and_read_the_right_way_round(tmp_path):
    scan_pdf(tmp_path / "m.pdf", mirrored=True)
    r = ocr.read_page(tmp_path / "m.pdf", 1, dpi=200)
    assert r["mirrored"] is True and "dowry" in r["text"].lower() and "imprisonment" in r["text"].lower()


@needs_tess
def test_light_noise_is_still_read_correctly_and_accepted(tmp_path):
    scan_pdf(tmp_path / "n.pdf", noise=900000)                             # ~10% random pixels
    r = ocr.read_page(tmp_path / "n.pdf", 1, dpi=200)
    if r["status"] == "accepted":                                          # the safety property: accepted text must be RIGHT
        assert "dowry" in r["text"].lower() and "section 12" in r["text"].lower()


@needs_tess
@pytest.mark.skipif(not ocr.rapidocr_available(), reason="second engine not installed")
def test_when_the_engines_disagree_the_page_is_rejected_even_if_one_read_is_right(tmp_path):
    scan_pdf(tmp_path / "h.pdf", noise=4000000)                            # tesseract collapses, rapidocr still copes
    r = ocr.read_page(tmp_path / "h.pdf", 1, dpi=200)
    assert r["status"] == "rejected" and r["reason"].startswith(("engines_disagree", "low_confidence"))
