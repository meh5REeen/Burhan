"""
Pixel-exact evaluation of line segmentation on synthetic pages.

    python -m backend.modules.document_intelligence.tests.synth_pages      # generate once
    python -m backend.modules.document_intelligence.tests.eval_segmentation

For every true line we know which ink pixels belong to it. For every
detected line we know which pixels its crop contains (TextLine.mask).
Reported per page:
  rows / truth   detected rows vs true lines
  purity         min over detected rows: share of its ink from ONE true line
                 (<1.0 means a crop contains pieces of another line)
  coverage       min over true lines: share of its ink inside its best row
                 (<1.0 means letters/dots were lost or put on another line)
  merges         detected rows mixing >=2 true lines (each >10% of its ink)
  splits         true lines spread over >=2 rows (each >10% of the line)
  missed         true lines with <50% coverage
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from ..ocr.layout import _rotate, analyze_page

ROOT = Path(__file__).resolve().parents[4]
SYN_DIR = ROOT / "data" / "document_intelligence" / "synthetic"


def evaluate(image: Image.Image, labels: np.ndarray) -> dict:
    layout = analyze_page(image)
    if abs(layout.skew_degrees) >= 0.3:
        labels = _rotate(labels.astype(np.int16), layout.skew_degrees, 0)

    n_true = int(labels.max())
    true_total = np.bincount(labels.ravel(), minlength=n_true + 1)[1:].astype(float)

    # row -> per-true-line pixel counts
    row_counts: dict[int, np.ndarray] = {}
    for ln in layout.lines:
        x0, y0, x1, y1 = ln.bbox
        region = labels[y0:y1, x0:x1][ln.mask]
        c = np.bincount(region[region > 0], minlength=n_true + 1)[1:]
        row_counts[ln.row] = row_counts.get(ln.row, 0) + c

    rows = sorted(row_counts)
    m = np.array([row_counts[r] for r in rows], dtype=float) if rows else np.zeros((0, n_true))

    purity = [float(m[i].max() / m[i].sum()) for i in range(len(rows)) if m[i].sum() > 0]
    merges = sum(1 for i in range(len(rows)) if m[i].sum() > 0 and (m[i] / m[i].sum() > 0.10).sum() >= 2)
    spurious = sum(1 for i in range(len(rows)) if m[i].sum() == 0)

    coverage, splits, missed = [], 0, 0
    for g in range(n_true):
        if true_total[g] == 0:
            continue
        share = m[:, g] / true_total[g] if len(rows) else np.zeros(1)
        coverage.append(float(share.max()))
        if (share > 0.10).sum() >= 2:
            splits += 1
        if share.max() < 0.5:
            missed += 1

    return {
        "rows": len(rows), "truth": n_true,
        "purity_min": round(min(purity), 4) if purity else 0.0,
        "purity_mean": round(float(np.mean(purity)), 4) if purity else 0.0,
        "coverage_min": round(min(coverage), 4) if coverage else 0.0,
        "coverage_mean": round(float(np.mean(coverage)), 4) if coverage else 0.0,
        "merges": merges, "splits": splits, "missed": missed, "spurious": spurious,
        "skew_found": round(layout.skew_degrees, 2),
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    pages = sorted(p for p in SYN_DIR.glob("*.png"))
    if not pages:
        print("No synthetic pages; run tests.synth_pages first")
        return 1
    print(f"{'page':26} {'rows/true':>9} {'purity min/mean':>16} {'coverage min/mean':>18} "
          f"{'merge':>5} {'split':>5} {'miss':>4} {'spur':>4} {'skew':>6}")
    totals = {"merges": 0, "splits": 0, "missed": 0, "spurious": 0, "lines": 0, "row_err": 0}
    for p in pages:
        labels = np.load(p.with_name(p.stem + "_labels.npy"))
        spec = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))["spec"]
        r = evaluate(Image.open(p), labels)
        for k in ("merges", "splits", "missed", "spurious"):
            totals[k] += r[k]
        totals["lines"] += r["truth"]
        totals["row_err"] += abs(r["rows"] - r["truth"])
        print(f"{p.stem:26} {r['rows']:>4}/{r['truth']:<4} {r['purity_min']:>8.3f}/{r['purity_mean']:<7.3f} "
              f"{r['coverage_min']:>9.3f}/{r['coverage_mean']:<8.3f} {r['merges']:>5} {r['splits']:>5} "
              f"{r['missed']:>4} {r['spurious']:>4} {r['skew_found']:>6} (true {spec.get('skew', 0)})")
    print(f"\nTOTAL over {totals['lines']} true lines: merges={totals['merges']} splits={totals['splits']} "
          f"missed={totals['missed']} spurious={totals['spurious']} |row-count error|={totals['row_err']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
