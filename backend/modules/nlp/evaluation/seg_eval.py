"""Segmentation evaluation: boundary P/R/F1 (exact, +-1), Pk, WindowDiff, invariant pass rate (spec 10.2)."""
from __future__ import annotations

import argparse
import glob
import json
import re
from pathlib import Path

_NLP = Path(__file__).resolve().parents[1]   # backend/modules/nlp
_TRAIN = _NLP / "training"

import numpy as np

from backend.modules.nlp.pipeline import Pipeline


def to_ocr(d):
    lines = [{"text": t, **({"bbox": b} if d.get("bbox") else {})} for t, b in
             zip(d["lines"], d["bbox"] or [None] * len(d["lines"]))]
    page = {"page": 1, "lines": lines}
    if d.get("width"):
        page.update(width=d["width"], height=d["height"])
    return {"doc_id": d["doc_id"], "source": "synthetic", "pages": [page]}


def gold_starts(labels):
    return {i for i, y in enumerate(labels) if y in ("B", "H") and (i == 0 or labels[i - 1] != "H")}


def pred_starts(segs):
    return {s.first for s in segs if s.kind == "clause"}


def prf(pred, gold, tol=0):
    tpg = sum(1 for g in gold if any(abs(g - p) <= tol for p in pred))
    tpp = sum(1 for p in pred if any(abs(g - p) <= tol for g in gold))
    P, R = tpp / max(1, len(pred)), tpg / max(1, len(gold))
    return P, R, 2 * P * R / max(1e-9, P + R)


def seg_string(starts, n):
    s = ["0"] * n
    for i in starts:
        if i < n:
            s[i] = "1"
    return "".join(s)


def pk_wd(pred, gold, n):
    from nltk.metrics.segmentation import pk, windowdiff
    g, p = seg_string(gold, n), seg_string(pred, n)
    k = max(2, int(round(n / (2 * max(1, sum(c == "1" for c in g))))))
    return pk(g, p, k=k), windowdiff(g, p, k)


def evaluate(pipe, docs):
    rows, inv = [], 0
    for d in docs:
        segs, nl = pipe.segment_only(to_ocr(d))
        from backend.modules.nlp.segment.merge import check_partition
        inv += check_partition(segs, len(nl))
        ps, gs = pred_starts(segs), gold_starts(d["labels"])
        P, R, F = prf(ps, gs)
        F1t = prf(ps, gs, 1)[2]
        try:
            pkv, wd = pk_wd(ps, gs, len(nl))
        except Exception:
            pkv = wd = float("nan")
        rows.append((P, R, F, F1t, pkv, wd))
    a = np.nanmean(np.array(rows), 0)
    return {"n_docs": len(docs), "precision": a[0], "recall": a[1], "f1": a[2], "f1_tol1": a[3], "pk": a[4],
            "windowdiff": a[5], "invariant_pass_rate": inv / max(1, len(docs))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(_NLP / "training" / "data" / "processed" / "seg"))
    ap.add_argument("--split", default="test")
    ap.add_argument("--models-dir", default=None)
    ap.add_argument("--segmenter", default="auto", choices=["auto", "rules"])
    ap.add_argument("--out", default=str(_NLP / "evaluation" / "results_seg.json"))
    a = ap.parse_args()
    pipe = Pipeline(models_dir=a.models_dir, segmenter_mode=a.segmenter, ner_mode="regex")
    res = {}
    for f in sorted(glob.glob(f"{a.data}/{a.split}_*.jsonl")):
        docs = [json.loads(x) for x in open(f, encoding="utf-8") if x.strip()]
        name = Path(f).stem.replace(f"{a.split}_", "")
        for tag, sel in (("clean", [d for d in docs if not d.get("noisy")]), ("noisy", [d for d in docs if d.get("noisy")])):
            if sel:
                res[f"{name}/{tag}"] = evaluate(pipe, sel)
                print(name, tag, {k: round(float(v), 4) for k, v in res[f"{name}/{tag}"].items()})
    Path(a.out).write_text(json.dumps(res, indent=1, default=float))


if __name__ == "__main__":
    main()
