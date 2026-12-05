"""Build clause-segmentation documents with labels by construction (spec 7.1).

Inputs (all public): LEDGAR provisions + label names (D2), D1 documents, CUAD contracts (D3),
optionally NLLB-translated LEDGAR (data/processed/translated/ledgar_ur.jsonl).
Output: data/processed/seg/{train,val,test}_{set}.jsonl with fields
  doc_id, set, lang, lines[str], labels[B|I|H|O], bbox[[x0,y0,x1,y1]] | null, width, height
"""
from __future__ import annotations

import argparse
import re
import textwrap
from pathlib import Path

from .common import PROC, RAW, read_jsonl, rng, write_jsonl
from .noise import noisy_lines

EN_SCHEMES = ["dot", "decimal", "alpha", "clause", "article", "none"]
UR_SCHEMES = ["dot", "dot_ur", "alpha_ur", "shaq", "none"]
ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII", "XIII", "XIV", "XV", "XVI",
         "XVII", "XVIII", "XIX", "XX", "XXI", "XXII", "XXIII", "XXIV", "XXV", "XXVI", "XXVII", "XXVIII", "XXIX", "XXX"]
UR_D = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
UR_ALPHA = ["الف", "ب", "ج", "د", "ہ", "و", "ز", "ح", "ط", "ی"]
NOISE_UR = ["تصدیق شدہ"]
NOISE_EN = ["ATTESTED"]


def number_prefix(scheme: str, i: int, lang: str) -> str:
    n = i + 1
    if scheme == "dot":
        return f"{n}. " if lang == "en" else f"{n}۔ "
    if scheme == "decimal":
        return f"1.{n} "
    if scheme == "alpha":
        return f"({chr(96 + (n - 1) % 26 + 1)}) "
    if scheme == "clause":
        return f"Clause {n}. "
    if scheme == "article":
        return f"ARTICLE {ROMAN[(n - 1) % 30]}. "
    if scheme == "dot_ur":
        return f"{str(n).translate(UR_D)}۔ "
    if scheme == "alpha_ur":
        return f"({UR_ALPHA[(n - 1) % 10]}) "
    if scheme == "shaq":
        return f"شق {n}۔ "
    return ""


def wrap(text: str, lo: int, hi: int, r) -> list[str]:
    w = r.randint(lo, hi)
    return textwrap.wrap(text, width=w) or [text]


def layout(labels: list[str], lines: list[str], lang: str, r, width=1240, line_h=44):
    """Synthetic bboxes: gap_above ~N(1.8,.4) for B/H, N(1.0,.15) for I (in line heights)."""
    y, boxes = 120, []
    for t, y_lab in zip(lines, labels):
        gap = r.gauss(1.8, 0.4) if y_lab in ("B", "H") else r.gauss(1.0, 0.15)
        y += int(max(0.6, gap) * line_h)
        ind = 0 if y_lab in ("B", "H", "O") else r.randint(0, 6) * 0
        wpx = min(width - 200, 14 * len(t))
        if lang == "ur":
            x1 = width - 100 - ind
            x0 = max(100, x1 - wpx)
        else:
            x0 = 100 + ind
            x1 = x0 + wpx
        boxes.append([x0, y, x1, y + line_h])
    return boxes


def build_doc(doc_id, clauses, headings, lang, set_name, r, wrap_range, title, trailer, noise_prob=0.5,
              page_every=40, scheme_pool=None):
    scheme = r.choice(scheme_pool)
    lines, labels = [], []
    if title:
        lines.append(title)
        labels.append("H")
    for i, (c, h) in enumerate(zip(clauses, headings)):
        pre = number_prefix(scheme, i, lang)
        if h:
            lines.append((f"{number_prefix(scheme, i, lang)}" if scheme == "article" else "") + h)
            labels.append("H")
            pre = "" if scheme == "article" else pre
        ws = wrap(pre + c, *wrap_range, r)
        for j, w in enumerate(ws):
            lines.append(w)
            labels.append("B" if (j == 0 and not h) else ("B" if j == 0 and h and scheme != "article" else "I"))
    for t in trailer:
        lines.append(t)
        labels.append("I")
    # noise lines: repeated header + page numbers at ~40 line intervals
    out_l, out_y, k, pg = [], [], 0, 1
    for t, y in zip(lines, labels):
        if k and k % page_every == 0:
            pg += 1
            out_l += [(f"صفحہ {pg}" if lang == "ur" else f"Page {pg} of 9")]
            out_y += ["O"]
            if title:
                out_l.append(title)
                out_y.append("O")
        out_l.append(t)
        out_y.append(y)
        k += 1
    if r.random() < 0.3:
        out_l.append((r.choice(NOISE_UR) if lang == "ur" else r.choice(NOISE_EN)))
        out_y.append("O")
    # a heading label directly before a numbered B is fine; headings keep "H"
    boxes = layout(out_y, out_l, lang, r)
    doc = {"doc_id": doc_id, "set": set_name, "lang": lang, "lines": out_l, "labels": out_y,
           "bbox": boxes, "width": 1240, "height": 1754, "noisy": False}
    if r.random() < noise_prob:
        cer = r.uniform(0.01, 0.10)
        nl, ny = noisy_lines(out_l, out_y, cer, r)
        doc.update(lines=nl, labels=ny, bbox=layout(ny, nl, lang, r), noisy=True, cer=round(cer, 3))
    return doc


def _ledgar():
    from datasets import load_from_disk
    ds = load_from_disk(str(RAW / "d2_ledgar"))
    names = ds["train"].features["label"].names
    out = {}
    for sp in ("train", "validation", "test"):
        out[sp] = [(ex["text"], names[ex["label"]]) for ex in ds[sp]]
    return out


def build_en(n_docs, split_rows, split, r, prefix="S-EN"):
    from collections import Counter
    docs = []
    for d in range(n_docs):
        k = r.randint(8, 30)
        rows = r.sample(split_rows, k)
        common = Counter(l for _, l in rows).most_common(1)[0][0]
        title = f"{common.upper()} AGREEMENT"
        heads = [lab if r.random() < 0.5 else None for _, lab in rows]
        heads = [h.title() if h else h for h in heads]
        docs.append(build_doc(f"{prefix}_{split}_{d}", [t.replace("\n", " ") for t, _ in rows], heads, "en", prefix, r,
                              (50, 110), title, ["IN WITNESS WHEREOF the parties have signed this Agreement."],
                              scheme_pool=EN_SCHEMES))
    return docs


def build_ur_a(n_docs, d1_docs, split, r):
    docs = []
    pool = [d for d in d1_docs if d["split"] == split]
    for d in range(min(n_docs, len(pool) * 3)):
        src = r.choice(pool)
        text = " ".join(src["tokens"])
        sents = [s.strip() for s in re.split(r"(?<=۔)\s*", text) if s.strip()]
        clauses, i = [], 0
        while i < len(sents) and len(clauses) < 30:
            g = r.randint(1, 3)
            clauses.append(" ".join(sents[i:i + g]))
            i += g
        if len(clauses) < 4:
            continue
        docs.append(build_doc(f"S-UR-a_{split}_{d}", clauses, [None] * len(clauses), "ur", "S-UR-a", r, (40, 90),
                              None, [], scheme_pool=UR_SCHEMES))
    return docs


def build_ur_b(n_docs, trans_rows, split, r):
    docs = []
    for d in range(n_docs):
        rows = r.sample(trans_rows, min(len(trans_rows), r.randint(8, 30)))
        heads = [x.get("label_ur") if r.random() < 0.5 else None for x in rows]
        docs.append(build_doc(f"S-UR-b_{split}_{d}", [x["text_ur"] for x in rows], heads, "ur", "S-UR-b", r,
                              (40, 90), None, [], scheme_pool=UR_SCHEMES))
    return docs


def build_mix(n_docs, en_docs, ur_docs, r):
    docs = []
    for d in range(n_docs):
        a, b = r.choice(en_docs), r.choice(ur_docs)
        cut_a = max(3, len(a["lines"]) // 2)
        cut_b = max(3, len(b["lines"]) // 2)
        if r.random() < 0.5:   # alternating blocks
            lines = a["lines"][:cut_a] + b["lines"][:cut_b]
            labels = a["labels"][:cut_a] + b["labels"][:cut_b]
        else:                  # English headings with Urdu bodies
            lines = [l for l, y in zip(a["lines"], a["labels"]) if y == "H"][:6]
            labels = ["H"] * len(lines)
            for l, y in zip(b["lines"][:cut_b], b["labels"][:cut_b]):
                lines.append(l)
                labels.append(y)
        # a mixed document must start a clause
        docs.append({"doc_id": f"S-MIX_{d}", "set": "S-MIX", "lang": "mixed", "lines": lines, "labels": labels,
                     "bbox": layout(labels, lines, "en", r), "width": 1240, "height": 1754, "noisy": False})
    return docs


def build_cuad(max_docs, r):
    """Weak labels from high-confidence rules on real CUAD contracts (spec 7.1 S-CUAD)."""
    from backend.modules.nlp.segment import rules
    files = sorted((RAW / "d3_cuad").rglob("full_contract_txt/**/*.txt"))
    docs = []
    for p in files:
        lines = [l.rstrip() for l in p.read_text(encoding="utf-8", errors="ignore").splitlines()]
        lines = [l for l in lines if l.strip()]
        if len(lines) < 30:
            continue
        hits = rules.detect(lines)
        strong = [i for i, h in enumerate(hits) if h.conf >= 0.95 and h.kind == "num" and h.level == 0]
        nums = [int(hits[i].label) for i in strong]
        if len(strong) < 5 or nums != sorted(nums):
            continue
        labels = ["B" if (hits[i].conf >= 0.95 and hits[i].kind == "num") else ("O" if hits[i].is_noise else "I")
                  for i in range(len(lines))]
        docs.append({"doc_id": f"S-CUAD_{p.stem[:40]}", "set": "S-CUAD", "lang": "en", "lines": lines,
                     "labels": labels, "bbox": None, "width": None, "height": None, "noisy": False})
    r.shuffle(docs)
    return docs[:max_docs]


def split_write(docs, name):
    out = PROC / "seg"
    sizes = {}
    for sp in ("train", "val", "test"):
        part = [d for d in docs if d.get("split", sp) == sp]
        sizes[sp] = write_jsonl(out / f"{sp}_{name}.jsonl", part)
    return sizes


def main(scale: float = 1.0):
    r = rng()
    stats = {}
    led = _ledgar()
    # LEDGAR split by provision ID == by HF split (train/validation/test)
    for sp, key, n in (("train", "train", 8000), ("val", "validation", 500), ("test", "test", 500)):
        docs = build_en(int(n * scale), led[key], sp, r)
        for d in docs:
            d["split"] = sp
        stats[f"S-EN_{sp}"] = write_jsonl(PROC / "seg" / f"{sp}_S-EN.jsonl", docs)
    d1_path = PROC / "seg_src" / "d1_docs.jsonl"
    if d1_path.exists():
        d1 = list(read_jsonl(d1_path))
        for sp, n in (("train", 4000), ("val", 250), ("test", 250)):
            docs = build_ur_a(int(n * scale), d1, sp, r)
            stats[f"S-UR-a_{sp}"] = write_jsonl(PROC / "seg" / f"{sp}_S-UR-a.jsonl", docs)
    tp = PROC / "translated" / "ledgar_ur.jsonl"
    if tp.exists():
        rows = list(read_jsonl(tp))
        r.shuffle(rows)
        cut = int(len(rows) * 0.9)
        for sp, part, n in (("train", rows[:cut], 4000), ("val", rows[cut:], 250), ("test", rows[cut:], 250)):
            stats[f"S-UR-b_{sp}"] = write_jsonl(PROC / "seg" / f"{sp}_S-UR-b.jsonl", build_ur_b(int(n * scale), part, sp, r))
    for sp in ("train", "val", "test"):
        en = list(read_jsonl(PROC / "seg" / f"{sp}_S-EN.jsonl"))
        ur_path = PROC / "seg" / f"{sp}_S-UR-a.jsonl"
        if ur_path.exists():
            ur = list(read_jsonl(ur_path))
            stats[f"S-MIX_{sp}"] = write_jsonl(PROC / "seg" / f"{sp}_S-MIX.jsonl",
                                               build_mix(int({"train": 1000, "val": 60, "test": 60}[sp] * scale), en, ur, r))
    if (RAW / "d3_cuad").exists():
        cu = build_cuad(300, r)
        n = len(cu)
        for sp, part in (("train", cu[: int(n * .7)]), ("val", cu[int(n * .7): int(n * .85)]), ("test", cu[int(n * .85):])):
            stats[f"S-CUAD_{sp}"] = write_jsonl(PROC / "seg" / f"{sp}_S-CUAD.jsonl", part)
    import json
    (PROC / "seg" / "stats.json").write_text(json.dumps(stats, indent=1))
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", type=float, default=1.0)
    print(main(ap.parse_args().scale))
