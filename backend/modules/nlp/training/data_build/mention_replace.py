"""N7: mention-replacement augmentation (Dai & Adel 2020), spec 7.6. Pools harvested from the data itself."""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict

from .common import PROC, bio_from_spans, read_jsonl, rng, spans_from_bio, write_jsonl

NAME_TYPES = ["PERSON", "ORG", "LOCATION", "ROLE", "ITEM"]
UR_D = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
MONTHS_EN = "January February March April May June July August September October November December".split()
MONTHS_UR = "جنوری فروری مارچ اپریل مئی جون جولائی اگست ستمبر اکتوبر نومبر دسمبر".split()
UNITS_UR = {"day": "دن", "week": "ہفتے", "month": "ماہ", "year": "سال"}


def _is_test(s: str) -> bool:
    return int(hashlib.md5(s.encode()).hexdigest(), 16) % 5 == 0   # 20% of pool values


def harvest(files):
    pools = {"train": defaultdict(lambda: defaultdict(set)), "test": defaultdict(lambda: defaultdict(set))}
    for f in files:
        for r in read_jsonl(f):
            for s, e, t in spans_from_bio(r["tags"]):
                if t in NAME_TYPES:
                    v = " ".join(r["tokens"][s:e])
                    pools["test" if _is_test(v) else "train"][r["lang"]][t].add(v)
    return {k: {l: {t: sorted(v) for t, v in d.items()} for l, d in p.items()} for k, p in pools.items()}


def gen_format(t: str, lang: str, r, ur_digits: bool):
    if t == "ID":
        v = f"{r.randint(10000, 99999)}-{r.randint(1000000, 9999999)}-{r.randint(1, 9)}"
    elif t == "MONEY":
        amt = r.choice([r.randint(1, 99) * 1000, r.randint(1, 20) * 100000, r.randint(1, 500) * 500])
        v = r.choice([f"Rs. {amt:,}/-", f"PKR {amt:,}", f"{amt:,} PKR"]) if lang == "en" else \
            r.choice([f"{amt:,} روپے", f"روپے {amt:,}", f"{amt:,}/- روپے"])
    elif t == "DATE":
        d, m, y = r.randint(1, 28), r.randint(0, 11), r.randint(2018, 2030)
        v = r.choice([f"{d:02d}/{m + 1:02d}/{y}", f"{d} {MONTHS_EN[m]} {y}"]) if lang == "en" else \
            r.choice([f"{d:02d}/{m + 1:02d}/{y}", f"{d} {MONTHS_UR[m]} {y}"])
    elif t == "DURATION":
        n, u = r.choice([1, 2, 3, 6, 12, 15, 30, 60, 90]), r.choice(["day", "week", "month", "year"])
        v = f"{n} {u}{'s' if n > 1 else ''}" if lang == "en" else f"{n} {UNITS_UR[u]}"
    elif t == "PERCENT":
        n = r.choice([1, 2, 5, 7.5, 10, 12, 15, 20, 25])
        v = f"{n}%" if lang == "en" else f"{n} فیصد"
    else:
        return None
    return v.translate(UR_D) if ur_digits else v


def replace_sentence(row, pools, r, p_rep=0.7):
    toks, spans, i, out_t, out_spans = row["tokens"], spans_from_bio(row["tags"]), 0, [], []
    changed = False
    for s, e, t in spans:
        out_t += toks[i:s]
        new = None
        if r.random() < p_rep:
            if t in NAME_TYPES:
                cand = pools.get(row["lang"], {}).get(t)
                if cand:
                    new = r.choice(cand)
            else:
                new = gen_format(t, row["lang"], r, ur_digits=(r.random() < 0.3))
        piece = new.split() if new else toks[s:e]
        changed |= bool(new)
        out_spans.append((len(out_t), len(out_t) + len(piece), t))
        out_t += piece
        i = e
    out_t += toks[i:]
    return {"id": row["id"] + "_mr", "lang": row["lang"], "src": "N7", "tokens": out_t,
            "tags": bio_from_spans(len(out_t), out_spans)}, changed


def main():
    r = rng()
    src = {sp: [PROC / "ner" / f"{n}_{sp}.jsonl" for n in ("n1", "n2", "n3", "n4", "n5", "n6")
                if (PROC / "ner" / f"{n}_{sp}.jsonl").exists()] for sp in ("train", "val", "test")}
    # gold/held-out values never enter the training pool: train pool <- train files only (80% hash bucket);
    # test pool <- 20% hash bucket of val/test files
    ptr = harvest(src["train"])["train"]
    pte = harvest(src["val"] + src["test"])["test"]
    pools = {"train": ptr, "test": pte}
    stats = {}
    for sp in ("train", "val", "test"):
        pool = pools["train" if sp == "train" else "test"]
        rows = []
        for f in src[sp]:
            for row in read_jsonl(f):
                new, ch = replace_sentence(row, pool, r)
                if ch:
                    rows.append(new)
        r.shuffle(rows)
        stats[sp] = write_jsonl(PROC / "ner" / f"n7_{sp}.jsonl", rows[: (60000 if sp == "train" else 3000)])
    # leakage check: no TEST-pool value appears in the train pool
    leak = {l: sorted(set(pools["train"].get(l, {}).get(t, [])) & set(pools["test"].get(l, {}).get(t, [])))[:5]
            for l in ("en", "ur") for t in NAME_TYPES}
    stats["pool_overlap_examples"] = {k: v for k, v in leak.items() if v}
    (PROC / "ner" / "n7_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1))
    return stats


if __name__ == "__main__":
    print(main())
