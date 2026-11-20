"""The golden checker: a prefilled-and-verified entry must pass, a deliberately wrong one must be caught, an unverified one is only pending."""
import copy
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location("golden_check", ROOT / "scripts" / "golden_check.py")
gc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gc)

pytestmark = pytest.mark.skipif(not gc.OUT.exists() or not any(gc.OUT.glob("*/structure.json")), reason="no pipeline output")


def golden_from_parse():
    d = next(p for p in sorted(gc.OUT.iterdir()) if (p / "structure.json").exists() and json.loads((p / "structure.json").read_text(encoding="utf-8"))["sections"])
    ing = json.loads((d / "ingest.json").read_text(encoding="utf-8"))
    s = json.loads((d / "structure.json").read_text(encoding="utf-8"))["sections"][0]
    txt = " ".join(re.sub(r"⟦\d+⟧", "", s["text_verbatim"]).split())
    return {"file": ing["file"], "relative_path": ing["relative_path"],
            "sections": [{"section_no": s["section_no"], "verified": True, "heading": s["heading"], "page": s["page_start"],
                          "starts_with": txt[:50], "ends_with": txt[-30:], "is_omitted_or_repealed": bool(s["is_omitted_stub"])}],
            "must_contain": [], "footnotes": []}


def test_a_correct_verified_entry_passes():
    r = gc.check_file(golden_from_parse())
    assert r["checked"] >= 1 and r["failures"] == []


def test_wrong_heading_text_page_or_missing_section_is_caught():
    g = golden_from_parse()
    for field, bad in (("heading", "Something else entirely"), ("starts_with", "Nonsense words that are not there"), ("page", 999),
                       ("section_no", "999999")):
        h = copy.deepcopy(g)
        h["sections"][0][field] = bad
        assert gc.check_file(h)["failures"], field


def test_unverified_entries_are_pending_not_checked():
    g = golden_from_parse()
    g["sections"][0]["verified"] = False
    g["sections"][0]["heading"] = "wrong on purpose"
    r = gc.check_file(g)
    assert r["pending"] == 1 and r["failures"] == []


def test_footnote_markers_and_whitespace_do_not_cause_false_alarms():
    assert gc.norm("The ⟦2⟧[Provincial  Government]\nmay.") == gc.norm("The [Provincial Government] may")
