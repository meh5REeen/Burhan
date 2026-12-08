"""The shipped settings must let a clear clause number start a clause even when the model sees no boundary."""
import json
from pathlib import Path

import pytest

from backend.modules.nlp.pipeline import apply_thresholds
from backend.modules.nlp.segment import merge, rules

SHIPPED = Path(__file__).resolve().parents[1] / "artifacts" / "thresholds.json"
LINES = ["معاہدہ کرایہ داری", "1. کرایہ دار ہر ماہ کرایہ ادا کرے گا۔", "2. معاہدہ ایک سال کے لیے ہے۔",
         "3. تنازع عدالت میں جائے گا۔"]


@pytest.mark.skipif(not SHIPPED.exists(), reason="no shipped settings file")
def test_clause_numbers_split_without_model_support():
    no_boundary = [{"B": 0.0, "I": 1.0, "H": 0.0, "O": 0.0}] * len(LINES)
    values = json.loads(SHIPPED.read_text(encoding="utf-8"))
    try:
        apply_thresholds(values=values)
        segs = merge.build_segments(LINES, rules.detect(LINES), no_boundary)
    finally:
        apply_thresholds()
    assert [s.number for s in segs if s.number] == ["1", "2", "3"]
