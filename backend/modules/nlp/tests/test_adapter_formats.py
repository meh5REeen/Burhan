"""The reader accepts both OCR formats and never returns an empty document silently. All text here is made up."""
import pytest

from backend.modules.nlp.adapters import ocr_adapter
from backend.modules.nlp.cli import validate
from backend.modules.nlp.pipeline import Pipeline

PAGE_TEXT = {"filename": "scan_7.webp", "pages": [
    {"page_number": 4, "text": "کرایہ نامہ\n1. کرایہ دار ہر ماہ کرایہ ادا کرے گا۔\n2. منافع 50% ہوگا۔"},
    {"page_number": 5, "text": "3. تنازع عدالت میں جائے گا۔"}]}


def test_page_text_format():
    doc = ocr_adapter.from_dict(PAGE_TEXT)
    assert doc.doc_id == "scan_7" and doc.lang == "ur" and not doc.has_layout
    assert [l.line_id for l in doc.lines] == ["p4_l1", "p4_l2", "p4_l3", "p5_l1"]
    assert all(doc.doc_text[l.start:l.end] == l.text for l in doc.lines)
    assert doc.doc_text == "\n".join(p["text"] for p in PAGE_TEXT["pages"])


def test_page_text_format_runs_both_stages():
    pipe = Pipeline(models_dir="no_models")
    stage1 = pipe.segment(PAGE_TEXT)
    stage2 = pipe.extract(stage1)
    validate(stage2)
    assert [c["number"] for c in stage1["clauses"] if c["number"]] == ["1", "2", "3"]


@pytest.mark.parametrize("bad", [{}, {"pages": []}, {"pages": [{"content": "x"}]}, {"full_text": "x"}])
def test_unknown_format_is_an_error_not_an_empty_result(bad):
    with pytest.raises(ValueError, match="no text found"):
        ocr_adapter.from_dict(bad)
