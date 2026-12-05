"""Shared helpers for data construction."""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
SEED = 42

# Model label set (spec 6.8)
ENT_TYPES = ["PERSON", "ORG", "LOCATION", "ROLE", "ITEM", "ID", "DATE", "MONEY", "DURATION", "PERCENT"]
BIO = ["O"] + [f"{p}-{t}" for t in ENT_TYPES for p in ("B", "I")]
L2I = {l: i for i, l in enumerate(BIO)}

D1_MAP = {"PERSON": "PERSON", "ORG": "ORG", "LOCATION": "LOCATION", "DESIGNATION": "ROLE", "DATE": "DATE",
          "AMOUNT": "MONEY", "DURATION": "DURATION", "PERCENTAGE": "PERCENT", "ID": "ID",
          "CASE_NUMBER": "ID", "ITEM": "ITEM", "LEGAL_ACTION": None}
WIKIANN_MAP = {"PER": "PERSON", "ORG": "ORG", "LOC": "LOCATION"}
INLEGAL_MAP = {"PETITIONER": "PERSON", "RESPONDENT": "PERSON", "JUDGE": "PERSON", "LAWYER": "PERSON",
               "WITNESS": "PERSON", "OTHER_PERSON": "PERSON", "COURT": "ORG", "ORG": "ORG",
               "GPE": "LOCATION", "DATE": "DATE", "CASE_NUMBER": "ID",
               "STATUTE": None, "PROVISION": None, "PRECEDENT": None}


def rng(seed: int = SEED) -> random.Random:
    return random.Random(seed)


def write_jsonl(path: Path, rows) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(path, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    return n


def read_jsonl(path: Path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def bio_repair(tags: list[str]) -> list[str]:
    out, prev = [], "O"
    for t in tags:
        if t.startswith("I-") and (prev == "O" or prev[2:] != t[2:]):
            t = "B-" + t[2:]
        out.append(t)
        prev = t
    return out


def map_tags(tags: list[str], mapping: dict) -> list[str]:
    out = []
    for t in tags:
        if t == "O" or "-" not in t:
            out.append("O")
            continue
        p, typ = t.split("-", 1)
        m = mapping.get(typ)
        out.append(f"{p}-{m}" if m else "O")
    return bio_repair(out)


def spans_from_bio(tags: list[str]) -> list[tuple[int, int, str]]:
    """Token-level spans (start, end_exclusive, type)."""
    spans, s, typ = [], None, None
    for i, t in enumerate(tags + ["O"]):
        if t.startswith("B-") or t == "O" or (t.startswith("I-") and t[2:] != typ):
            if s is not None:
                spans.append((s, i, typ))
                s, typ = None, None
            if t.startswith("B-") or (t.startswith("I-")):
                s, typ = i, t[2:]
    return spans


def bio_from_spans(n: int, spans: list[tuple[int, int, str]]) -> list[str]:
    tags = ["O"] * n
    for s, e, t in spans:
        tags[s] = f"B-{t}"
        for i in range(s + 1, e):
            tags[i] = f"I-{t}"
    return tags


def detok(tokens: list[str]) -> tuple[str, list[tuple[int, int]]]:
    """Join tokens with single spaces; return text and token char offsets."""
    text, offs, pos = [], [], 0
    for t in tokens:
        offs.append((pos, pos + len(t)))
        text.append(t)
        pos += len(t) + 1
    return " ".join(text), offs


_SKEL_RE = re.compile(r"\s+")


def skeleton(tokens: list[str], tags: list[str]) -> str:
    """Sentence pattern with entity spans masked (leakage control for template data)."""
    out, prev = [], None
    for t, g in zip(tokens, tags):
        if g == "O":
            out.append(t)
            prev = None
        elif g.startswith("B-") or prev != g[2:]:
            out.append("<" + g[2:] + ">")
            prev = g[2:]
    return _SKEL_RE.sub(" ", " ".join(out))
