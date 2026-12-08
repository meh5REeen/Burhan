"""Parsers + label mappings for D1 (CoNLL), D4 WikiANN, D5 InLegalNER, D6 MultiLegalSBD -> unified BIO JSONL."""
from __future__ import annotations

import argparse
import hashlib
import json
import lzma
from collections import Counter
from pathlib import Path

from .common import (D1_MAP, INLEGAL_MAP, PROC, RAW, WIKIANN_MAP, bio_repair, map_tags, rng, skeleton,
                     write_jsonl)

SENT_END = ("۔", ".", "؟", "?", "!")


def iter_d1_docs(path: Path):
    """Yield (tokens, raw_tags) per document. Format: token<ws>tag per line, blank line between documents."""
    toks, tags = [], []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line.strip():
                if toks:
                    yield toks, tags
                toks, tags = [], []
                continue
            parts = line.replace("\t", " ").rsplit(" ", 1)
            if len(parts) != 2:
                continue
            t, g = parts[0].strip(), parts[1].strip()
            if not t or "�" in t:
                continue
            toks.append(t)
            tags.append(g if g == "O" or g[:2] in ("B-", "I-") else "O")
    if toks:
        yield toks, tags


def d1_sentences(tokens: list[str], tags: list[str], max_len: int = 80):
    """Split a D1 document on sentence-final tokens; yield (tokens, tags) with the ORIGINAL d1 tags."""
    cur_t, cur_g = [], []
    for t, g in zip(tokens, tags):
        cur_t.append(t)
        cur_g.append(g)
        if t.endswith(SENT_END) or len(cur_t) >= max_len:
            if len(cur_t) >= 3:
                yield cur_t, cur_g
            cur_t, cur_g = [], []
    if len(cur_t) >= 3:
        yield cur_t, cur_g


def build_d1(limit_docs: int = 25000, src: Path | None = None):
    src = src or RAW / "d1_urdu_legal_ner" / "urdu_ner.txt"
    docs = list(iter_d1_docs(src))
    r = rng()
    r.shuffle(docs)
    docs = docs[:limit_docs]
    n = len(docs)
    splits = {"train": docs[: int(n * 0.9)], "val": docs[int(n * 0.9): int(n * 0.95)], "test": docs[int(n * 0.95):]}
    # pattern-level leakage control: skeletons of test sentences are removed from train/val
    sents = {k: [] for k in splits}
    counts = Counter()
    for k, ds in splits.items():
        for di, (t, g) in enumerate(ds):
            counts.update(x[2:] for x in g if x.startswith("B-"))
            for st, sg in d1_sentences(t, g):
                mg = map_tags(sg, D1_MAP)
                sents[k].append({"id": f"d1_{k}_{di}", "lang": "ur", "src": "N1", "tokens": st, "tags": mg,
                                 "skel": hashlib.md5(skeleton(st, mg).encode()).hexdigest()})
    test_sk = {s["skel"] for s in sents["test"]}
    dropped = {}
    for k in ("train", "val"):
        before = len(sents[k])
        sents[k] = [s for s in sents[k] if s["skel"] not in test_sk]
        dropped[k] = before - len(sents[k])
    out = PROC / "ner"
    for k, v in sents.items():
        write_jsonl(out / f"n1_{k}.jsonl", v)
    # whole documents are kept for segmentation set S-UR-a
    write_jsonl(PROC / "seg_src" / "d1_docs.jsonl",
                ({"id": f"d1_doc_{i}", "split": k, "tokens": t, "tags": g}
                 for k, ds in splits.items() for i, (t, g) in enumerate(ds)))
    return {"docs": n, "sentences": {k: len(v) for k, v in sents.items()}, "skeleton_dropped": dropped,
            "d1_raw_label_counts": dict(counts)}


def build_wikiann():
    from datasets import load_from_disk
    ds = load_from_disk(str(RAW / "d4_wikiann_ur"))
    names = ds["train"].features["ner_tags"].feature.names
    res = {}
    for split, k in (("train", "train"), ("validation", "val"), ("test", "test")):
        rows = []
        for i, ex in enumerate(ds[split]):
            tags = [names[t] for t in ex["ner_tags"]]
            tags = map_tags([t if t == "O" else t for t in tags], WIKIANN_MAP)
            rows.append({"id": f"wikiann_{k}_{i}", "lang": "ur", "src": "N2", "tokens": ex["tokens"], "tags": tags})
        res[k] = write_jsonl(PROC / "ner" / f"n2_{k}.jsonl", rows)
    return res


import re as _re

ABBR = {"rs.", "no.", "nos.", "ltd.", "co.", "mr.", "mrs.", "dr.", "sh.", "smt.", "vs.", "v.", "u/s.", "etc.",
        "i.e.", "e.g.", "p.", "pp.", "ors.", "anr.", "inc.", "st.", "hon'ble", "s.", "ss.", "art.", "sec."}

def convert(ex, key, idx):
    text = ex["data"]["text"]
    spans = []
    for ann in ex["annotations"][:1]:                      # first annotator only
        for r in ann["result"]:
            v = r["value"]
            lab = INLEGAL_MAP.get(v["labels"][0]) if v["labels"] else None
            if lab:
                spans.append((v["start"], v["end"], lab))
    toks = [(m.group(0), m.start(), m.end()) for m in _re.finditer(r"\S+", text)]
    tags = ["O"] * len(toks)
    for s, e, lab in spans:
        hit = [k for k, (_, a, b) in enumerate(toks) if a < e and s < b]
        for j, k in enumerate(hit):
            tags[k] = ("B-" if j == 0 else "I-") + lab
    rows, cur = [], []
    def flush():
        nonlocal cur
        if len(cur) >= 3:
            rows.append({"id": f"inlegal_{key}_{idx}_{len(rows)}", "lang": "en", "src": "N3",
                         "tokens": [toks[k][0] for k in cur], "tags": bio_repair([tags[k] for k in cur])})
        cur = []
    for k, (w, _, _) in enumerate(toks):
        cur.append(k)
        wl = w.lower()
        end_sent = wl.endswith((".", "?", "!", ";")) and wl not in ABBR and not _re.fullmatch(r"[a-z]\.", wl)
        if (end_sent and len(cur) >= 6) or len(cur) >= 60:
            flush()
    flush()
    return rows



def build_inlegal():
    """InLegalNER is Label-Studio style: data.text + annotations[0].result[].value{start,end,labels}."""
    from datasets import load_from_disk
    ds = load_from_disk(str(RAW / "d5_inlegalner"))
    res = {}
    for split, key in (("train", "train"), ("dev", "val"), ("validation", "val"), ("test", "test")):
        if split not in ds:
            continue
        rows = []
        for i, ex in enumerate(ds[split]):
            rows += convert(ex, key, i)
        res[key] = write_jsonl(PROC / "ner" / f"n3_{key}.jsonl", rows)
    return res


def iter_multilegalsbd(path: Path):
    """Yield (text, [(start, end) sentence spans]) from en_*.jsonl.xz. Fields: text, spans[{start,end,label}]."""
    with lzma.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            ex = json.loads(line)
            spans = [(s["start"], s["end"]) for s in ex.get("spans", []) if s.get("label", "").lower().startswith("sent")
                     or s.get("token_start") is None]
            yield ex["text"], spans


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["d1", "d4", "d5"])
    a = ap.parse_args()
    print(json.dumps({"d1": build_d1, "d4": build_wikiann, "d5": build_inlegal}[a.what](), ensure_ascii=False, indent=1))
