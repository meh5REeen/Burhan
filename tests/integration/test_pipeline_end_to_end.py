"""Stage checks that need the real engines. Each test skips with a reason when its engine is not installed
or its model weights are missing, so the suite stays green on a machine without torch or the models."""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def test_ocr_reads_a_text_pdf(tmp_path):
    pytest.importorskip("torch")
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "The Employee shall work sixty hours per week.")
    pdf = tmp_path / "letter.pdf"
    doc.save(pdf)
    doc.close()

    from backend.modules.document_intelligence.service import extract_document
    result = extract_document(pdf, ocr_engine="tesseract").to_dict()
    assert result["page_count"] == 1
    assert "Employee" in result["full_text"]


def test_nlp_stages_on_the_sample_ocr_output():
    pytest.importorskip("torch")
    pytest.importorskip("transformers")
    from backend.modules.nlp.model_files import ModelWeightsUnavailable
    from backend.modules.nlp.service import extract_entities, segment_document
    from backend.services import analysis

    sample = json.loads((ROOT / "backend" / "modules" / "nlp" / "examples" / "sample_ocr.json").read_text(encoding="utf-8"))
    try:
        seg = segment_document(sample)
    except ModelWeightsUnavailable as exc:
        pytest.skip(f"NLP weights not available: {exc}")
    nlp = extract_entities(seg)
    assert nlp["clauses"], "segmentation found no clauses in the sample"
    built = analysis.build_analysis(title="Sample", kind="other", page_count=1, nlp=nlp, judged=[], explained={})
    assert len(built["clauses"]) == len(nlp["clauses"])
