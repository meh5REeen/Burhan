"""Integration layer: LFS pointer detection, DocumentResult input, service singleton. No model weights needed."""
import dataclasses

import pytest

from backend.modules.nlp import service
from backend.modules.nlp.adapters import ocr_adapter
from backend.modules.nlp.cli import missing_models, validate
from backend.modules.nlp.model_files import ModelWeightsUnavailable, is_lfs_pointer, require_weights
from backend.modules.nlp.pipeline import Pipeline

POINTER = b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"0" * 64 + b"\nsize 556175875\n"

TEXT = ("RENT AGREEMENT\nThis Agreement is made on 5th March 2026 between Ahmed Khan, the Landlord, and Sara Ali, the Tenant.\n"
        "1. The Tenant shall pay monthly rent of Rs. 50,000/- by the 5th day of each month.\n"
        "2. Either party may terminate this Agreement by giving two-month notice.")


def doc_result_dict():
    """Same shape as backend.modules.document_intelligence DocumentResult.to_dict() (pages + full_text with markers)."""
    pages = [{"page_number": 1, "method": "digital_text", "text": TEXT, "language": "english",
              "processing_time_seconds": 0.1, "line_count": 4, "warnings": [], "confidence": -1.0, "diagnostics": {}}]
    return {"filename": "lease.pdf", "file_type": "pdf", "pages": pages, "processing_time_seconds": 0.1,
            "page_count": 1, "language": "english", "full_text": "--- Page 1 ---\n" + TEXT}


def test_pointer_detected(tmp_path):
    p = tmp_path / "model.pt"
    p.write_bytes(POINTER)
    assert is_lfs_pointer(p)
    with pytest.raises(ModelWeightsUnavailable, match="git lfs pull"):
        require_weights(p)
    (tmp_path / "ner").mkdir()
    (tmp_path / "ner" / "model.pt").write_bytes(POINTER)
    (tmp_path / "ner" / "config.json").write_text("{}")
    assert any(m.name == "model.pt" for m in missing_models(tmp_path, "ner"))   # pointer counts as missing


def test_real_looking_file_is_not_pointer(tmp_path):
    p = tmp_path / "model.pt"
    p.write_bytes(b"PK\x03\x04" + b"\0" * 2000)
    assert not is_lfs_pointer(p) and require_weights(p) == p
    assert not is_lfs_pointer(tmp_path / "absent.pt")


def test_pipeline_refuses_pointer_instead_of_crashing_in_torch(tmp_path):
    for name in ("line_tagger", "ner"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "model.pt").write_bytes(POINTER)
    with pytest.raises(ModelWeightsUnavailable):
        Pipeline(models_dir=tmp_path)
    Pipeline(models_dir=tmp_path, segmenter_mode="rules", ner_mode="regex")   # explicit rules-only is allowed


def test_adapter_accepts_document_result_dict_and_object():
    d = doc_result_dict()
    doc = ocr_adapter.from_document_result(d)
    assert doc.doc_id == "lease" and doc.source == "document_intelligence" and not doc.has_layout
    assert "--- Page" not in doc.doc_text and doc.doc_text.startswith("RENT AGREEMENT")

    @dataclasses.dataclass
    class Fake:                      # duck-typed DocumentResult
        def to_dict(self): return d
    assert ocr_adapter.from_document_result(Fake()).doc_text == doc.doc_text


def test_service_rules_only_end_to_end_validates_schema():
    service.reset_pipelines()
    res = service.process_document(doc_result_dict(), rules_only=True)
    validate(res)
    assert [c["number"] for c in res["clauses"] if c["number"]] == ["1", "2"]
    assert any(e["type"] == "MONEY" for e in res["entities"])
    seg = service.segment_document(doc_result_dict(), rules_only=True)
    assert seg["stage"] == "segmentation"
    validate(service.extract_entities(seg, rules_only=True))


def test_service_singleton_and_pointer_error(tmp_path, monkeypatch):
    service.reset_pipelines()
    assert service.get_pipeline(rules_only=True) is service.get_pipeline(rules_only=True)
    for name in ("line_tagger", "ner"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "model.pt").write_bytes(POINTER)
    monkeypatch.setenv("NLP_MODELS_DIR", str(tmp_path))
    with pytest.raises(ModelWeightsUnavailable):
        service.get_pipeline()
    service.reset_pipelines()


def test_adapter_keeps_native_line_format():
    native = {"doc_id": "N", "pages": [{"page_no": 1, "width": 1000, "height": 1400, "lines": [
        {"text": "1. The Tenant shall pay rent.", "bbox": [100, 200, 900, 230]}]}]}
    doc = ocr_adapter.from_document_result(native)
    assert doc.has_layout and doc.lines[0].bbox == [100, 200, 900, 230] and doc.doc_id == "N"
