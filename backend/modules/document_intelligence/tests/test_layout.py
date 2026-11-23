"""
Regression test for line segmentation (ocr/layout.py).

Renders hard synthetic pages with pixel ground truth and checks that no line
is merged, split, missed or invented, and that crops stay pure.

    python -m backend.modules.document_intelligence.tests.test_layout
    pytest backend/modules/document_intelligence/tests/test_layout.py

Needs the OCR fonts in data/document_intelligence/fonts/ (see synth_pages.py);
skips if they are absent.
"""

from __future__ import annotations

import sys

from PIL import Image

from .eval_segmentation import evaluate
from .synth_pages import FONT_DIR, SPECS, make_page

# Hard cases: very tight leading, skew + low resolution, border + underlines,
# blur/JPEG low resolution. Thresholds are slightly below measured values
# (measured worst case: purity 0.989, coverage 0.978).
CASES = ["s05_very_tight", "s12_tight_skew_lowres", "s06_border_underlines", "s10_lowres_blur_jpeg"]
MIN_PURITY = 0.97
MIN_COVERAGE = 0.96


def _fonts_present() -> bool:
    return all((FONT_DIR / f).exists() for f in ("NotoNastaliqUrdu.ttf", "Gulzar-Regular.ttf"))


def check_case(name: str) -> dict:
    spec = SPECS[name]
    page = make_page(1000 + list(SPECS).index(name), spec)
    r = evaluate(page["image"], page["labels"])
    problems = []
    if r["rows"] != r["truth"]:
        problems.append(f"rows {r['rows']} != true lines {r['truth']}")
    for k in ("merges", "splits", "missed", "spurious"):
        if r[k]:
            problems.append(f"{k}={r[k]}")
    if r["purity_min"] < MIN_PURITY:
        problems.append(f"purity_min {r['purity_min']} < {MIN_PURITY}")
    if r["coverage_min"] < MIN_COVERAGE:
        problems.append(f"coverage_min {r['coverage_min']} < {MIN_COVERAGE}")
    if spec.get("skew") and abs(abs(r["skew_found"]) - abs(spec["skew"])) > 0.4:
        problems.append(f"skew found {r['skew_found']} vs true {spec['skew']}")
    r["problems"] = problems
    return r


def test_segmentation_hard_pages():
    import pytest
    if not _fonts_present():
        pytest.skip("Nastaliq fonts not present in data/document_intelligence/fonts")
    failures = {n: check_case(n)["problems"] for n in CASES}
    failures = {n: p for n, p in failures.items() if p}
    assert not failures, failures


def test_blank_page_has_no_lines():
    from ..ocr.layout import analyze_page
    layout = analyze_page(Image.new("RGB", (800, 1000), "white"))
    assert layout.lines == []


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if not _fonts_present():
        print("SKIP: fonts missing")
        return 0
    ok = True
    for n in CASES:
        r = check_case(n)
        status = "PASS" if not r["problems"] else "FAIL " + "; ".join(r["problems"])
        ok &= not r["problems"]
        print(f"{n:26} rows {r['rows']}/{r['truth']} purity {r['purity_min']:.3f} "
              f"coverage {r['coverage_min']:.3f}  {status}")
    from ..ocr.layout import analyze_page
    blank = analyze_page(Image.new("RGB", (800, 1000), "white"))
    print(f"{'blank page':26} lines {len(blank.lines)}  {'PASS' if not blank.lines else 'FAIL'}")
    ok &= not blank.lines
    print("\nALL PASS" if ok else "\nFAILURES")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
