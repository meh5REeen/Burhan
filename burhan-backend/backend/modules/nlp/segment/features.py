"""Hand-crafted line features for the line tagger (spec 6.3). Works for training JSONL and inference."""
from __future__ import annotations

import re
import statistics

import numpy as np

FEAT_DIM = 9
LABELS = ["B", "I", "H", "O"]
_PUNCT_END = ".۔;,،"


def line_features(lines: list[str], hits, bboxes=None, width=None, lang="en", drop_layout=False) -> np.ndarray:
    n = len(lines)
    F = np.zeros((n, FEAT_DIM), dtype=np.float32)
    layout = bboxes is not None and width and not drop_layout
    if layout:
        hs = [max(1.0, b[3] - b[1]) for b in bboxes]
        med_h = statistics.median(hs)
    for i, t in enumerate(lines):
        s = t.strip()
        h = hits[i]
        letters = [c for c in s if c.isalpha()]
        F[i, 0] = 0.0 if (h.is_noise or h.kind == "none") else h.conf
        F[i, 1] = 1.0 if re.match(r"^\s*\(?[\w؀-ۿ]{1,5}[\.\)۔]", t) and re.match(r"^\s*\(?\d", t) else 0.0
        F[i, 2] = 1.0 if 0 < len(s.split()) <= 6 else 0.0
        F[i, 3] = 1.0 if s.endswith(":") else 0.0
        F[i, 4] = (sum(1 for c in letters if c.isupper()) / len(letters)) if letters else 0.0
        if layout:
            x0, y0, x1, y1 = bboxes[i]
            ur = lang == "ur" or sum(1 for c in s if "؀" <= c <= "ۿ") > len(s) / 2
            F[i, 5] = ((width - x1) if ur else x0) / width
            if i > 0:
                F[i, 6] = max(0.0, (y0 - bboxes[i - 1][3])) / med_h + 1.0
            F[i, 7] = hs[i] / med_h
            F[i, 8] = 1.0
    return F
