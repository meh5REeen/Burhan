"""Convert generated segmentation documents (spec 7.1) into the OCR JSON format of spec 4.1."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .common import PROC, ROOT, read_jsonl


def convert(d: dict, per_page: int = 45) -> dict:
    pages, bbox = [], d.get("bbox") or [None] * len(d["lines"])
    for pi, s in enumerate(range(0, len(d["lines"]), per_page), start=1):
        lines = []
        for li, (t, b) in enumerate(zip(d["lines"][s:s + per_page], bbox[s:s + per_page]), start=1):
            ln = {"line_id": f"p{pi}_l{li}", "text": t, "conf": 0.9, "lang": "ur" if d["lang"] == "ur" else "en"}
            if b:
                ln["bbox"] = [b[0], b[1] - (b[1] // 1754) * 1754, b[2], b[3] - (b[1] // 1754) * 1754]
            lines.append(ln)
        pages.append({"page": pi, "width": 1240, "height": 1754, "lines": lines})
    return {"doc_id": d["doc_id"].replace("-", "").replace("_", ""), "source": "docx", "pages": pages}


def main(n_en=10, n_ur=10, out: Path | None = None):
    out = out or ROOT / "data" / "ocr_inputs" / "mock"
    out.mkdir(parents=True, exist_ok=True)
    k = 0
    for name, n in (("S-EN", n_en), ("S-UR-a", n_ur)):
        f = PROC / "seg" / f"test_{name}.jsonl"
        if not f.exists():
            continue
        for i, d in enumerate(read_jsonl(f)):
            if i >= n:
                break
            (out / f"mock_{name}_{i}.json").write_text(json.dumps(convert(d), ensure_ascii=False), encoding="utf-8")
            k += 1
    return k


if __name__ == "__main__":
    print(main())
