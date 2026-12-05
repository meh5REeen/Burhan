"""Final NER mix: partial-label fix for N2/N3, per-epoch mixing weights, noise, leakage report (spec 7.3, 7.7)."""
from __future__ import annotations

import json

from backend.modules.nlp.normalize import normalize
from backend.modules.nlp.ner import regex_layer

from .common import PROC, bio_repair, detok, read_jsonl, rng, write_jsonl
from .noise import noisy_tokens

MIX = {"n1": .30, "n2": .15, "n3": .15, "n4": .10, "n5": .10, "n6": .10, "n7": .10}
FORMAT_TYPES = {"CNIC": "ID", "MONEY": "MONEY", "DATE": "DATE", "DURATION": "DURATION", "PERCENT": "PERCENT"}


def regex_fix(row):
    """Add regex-found MONEY/DATE/DURATION/PERCENT/ID spans as labels where tokens are currently O."""
    text, offs = detok(row["tokens"])
    n, _ = normalize(text)
    if len(n) != len(text):
        return row
    tags = list(row["tags"])
    for e in regex_layer.extract(n):
        typ = FORMAT_TYPES.get(e.type)
        if not typ:
            continue
        idx = [i for i, (a, b) in enumerate(offs) if a < e.end and e.start < b]
        if idx and all(tags[i] == "O" for i in idx):
            tags[idx[0]] = f"B-{typ}"
            for i in idx[1:]:
                tags[i] = f"I-{typ}"
    return dict(row, tags=bio_repair(tags))


def main(noise_frac: float = 0.3):
    r = rng()
    out_stats, leak = {}, {}
    for sp in ("train", "val", "test"):
        rows = {}
        for name in MIX:
            f = PROC / "ner" / f"{name}_{sp}.jsonl"
            if f.exists():
                rows[name] = list(read_jsonl(f))
        for name in ("n2", "n3"):
            if name in rows:
                rows[name] = [regex_fix(x) for x in rows[name]]
        from .translate import span_ok   # drop translated rows whose projected entities are implausibly long
        for name in ("n5", "n6"):
            if name in rows:
                before = len(rows[name])
                rows[name] = [x for x in rows[name] if span_ok(x["tokens"], x["tags"])]
                print(f"{name}_{sp}: kept {len(rows[name])}/{before} after span-length check", flush=True)
        merged = []
        if sp == "train":
            total = sum(len(v) for v in rows.values())
            budget = max(total, 1)
            wsum = sum(MIX[k] for k in rows)
            for k, v in rows.items():
                want = int(budget * MIX[k] / wsum)
                take = v if len(v) >= want else [r.choice(v) for _ in range(want)]
                merged += r.sample(take, min(len(take), want)) if len(v) >= want else take
        else:
            for v in rows.values():
                merged += v
        # OCR-style noise on 30% of training sentences (CER 1-10%)
        if sp == "train":
            for i, x in enumerate(merged):
                if r.random() < noise_frac:
                    t, g = noisy_tokens(x["tokens"], x["tags"], r.uniform(0.01, 0.10), r)
                    merged[i] = dict(x, tokens=t, tags=g, noisy=True)
        r.shuffle(merged)
        out_stats[sp] = write_jsonl(PROC / "ner" / f"mix_{sp}.jsonl", merged)
        leak[sp] = {" ".join(x["tokens"]) for x in merged}
    # leakage: exact sentence overlap between train and held-out sets
    report = {f"train_vs_{k}": len(leak["train"] & leak[k]) for k in ("val", "test")}
    # entity-value overlap on the N7 test pool
    n7 = PROC / "ner" / "n7_stats.json"
    report["n7_pool_overlap_examples"] = json.loads(n7.read_text(encoding="utf-8")).get("pool_overlap_examples", {}) if n7.exists() else None
    (PROC / "ner" / "leakage_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    return {"sizes": out_stats, "leakage": report}


if __name__ == "__main__":
    print(main())
