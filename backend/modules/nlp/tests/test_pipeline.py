import re

import pytest

from backend.modules.nlp.pipeline import Pipeline
from backend.modules.nlp.cli import validate
from backend.modules.nlp.segment import rules


def baseline():
    """Rules only. These tests must never load trained models, even when artifacts/ holds them."""
    return Pipeline(models_dir="no_models")


def mkdoc(lines, doc_id="T1"):
    return {"doc_id": doc_id, "source": "docx", "pages": [{"page": 1, "lines": [{"text": t} for t in lines]}]}


EN = [
    "RENT AGREEMENT",
    "This Agreement is made on 5th March 2026 between Ahmed Khan s/o Bashir Khan, resident of House 5, Lahore,",
    "holder of CNIC 35202-1234567-1, hereinafter referred to as \"the Landlord\" and the Tenant.",
    "1. The Tenant shall pay monthly rent of Rs. 50,000/- by the 5th day of each month.",
    "2. The Tenant shall deposit a security deposit of Rs. 100,000/- before possession.",
    "3. Either party may terminate this agreement by giving sixty (60) days written notice.",
    "(a) Notice must be in writing.",
    "(b) Notice must be delivered by hand.",
    "4. Disputes shall be settled in Lahore courts.",
    "Page 1 of 2",
]
UR = [
    "۱۔ کرایہ دار ہر ماہ کی 5 تاریخ تک کرایہ ادا کرے گا۔",
    "۲۔ ماہانہ کرایہ پچاس ہزار روپے ہوگا۔",
    "۳۔ فریقین تین ماہ کا نوٹس دے کر معاہدہ ختم کر سکتے ہیں۔",
    "صفحہ 2",
]


def nospace(s):
    return re.sub(r"\s+", "", s)


@pytest.mark.parametrize("lines", [EN, UR])
def test_invariant_and_schema(lines):
    res = baseline().process(mkdoc(lines))
    validate(res)
    doc_text = "\n".join(lines)
    segs = sorted(res["clauses"] + res["noise_segments"], key=lambda s: s["start"])
    assert nospace("".join(s["text"] for s in segs)) == nospace(doc_text)
    for a, b in zip(segs, segs[1:]):
        assert a["end"] <= b["start"]
    for s in segs:
        assert doc_text[s["start"]:s["end"]] == s["text"]
    for e in res["entities"]:
        assert doc_text[e["start"]:e["end"]] == e["text"]


def test_english_numbering_and_nesting():
    res = baseline().process(mkdoc(EN))
    nums = [c["number"] for c in res["clauses"]]
    assert ["1", "2", "3", "a", "b", "4"] == [n for n in nums if n]
    subs = [c for c in res["clauses"] if c["parent_id"]]
    assert len(subs) == 2
    assert res["noise_segments"] and "Page 1" in res["noise_segments"][0]["text"]


def test_entities_slots_relations():
    res = baseline().process(mkdoc(EN))
    types = {e["type"] for e in res["entities"]}
    assert {"CNIC", "MONEY", "DATE", "DURATION", "PERSON"} <= types
    assert res["slots"]["rent"]["value"] == {"amount": 50000, "currency": "PKR"}
    assert res["slots"]["deposit"]["value"] == {"amount": 100000, "currency": "PKR"}
    assert res["slots"]["notice_period"]["value"] == {"amount": 60, "unit": "day"}
    rel_types = {r["type"] for r in res["relations"]}
    assert "CHILD_OF" in rel_types and "DEFINED_AS" in rel_types
    assert res["obligations"]


def test_urdu_doc():
    res = baseline().process(mkdoc(UR))
    assert [c["number"] for c in res["clauses"]] == ["1", "2", "3"]
    assert res["slots"]["rent"]["value"]["amount"] == 50000
    assert res["slots"]["notice_period"]["value"] == {"amount": 3, "unit": "month"}


def test_sequence_check_rejects_wrapped_number():
    hits = rules.detect(["2. The tenant must give notice of", "5 days before leaving.", "3. Next clause"])
    assert hits[0].conf >= 0.9 or hits[0].conf == 0.70  # first number not 1
    assert hits[1].conf <= 0.70
    assert hits[2].conf >= 0.90


def test_two_stage_equals_one_stage():
    p = baseline()
    doc = mkdoc(EN)
    seg = p.segment(doc)
    assert seg["stage"] == "segmentation" and "entities" not in seg
    two = p.extract(seg)
    one = p.process(doc)
    assert two == one
    validate(two)
