"""Can better fusion help? For each clause, the rank of the expected section in each single list, and in today's fused list.

If the section ranks high in at least one list but low after fusion, a better fusion could help. If it ranks low in every
list, no way of merging them can. Retrieval only; no model call. Tuning split by default (holdout is looked at once, at the end).
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")


def rank_of(rows, expect):
    for index, row in enumerate(rows, 1):
        if row["section_key"] in expect:
            return index
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="tune", choices=["tune", "holdout", "all"])
    ap.add_argument("--depth", type=int, default=100)
    args = ap.parse_args()
    from backend.database.postgresql import connect
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import search
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder

    rows = json.loads((ROOT / "data" / "clause_retrieval_eval.json").read_text(encoding="utf-8"))["clauses"]
    if args.split != "all":
        rows = [r for r in rows if r["split"] == args.split]
    conn, embedder = connect(), Embedder()
    print(f"{'id':4} {'topic':28} {'keyword':>8} {'vector':>8} {'fused':>8} {'best':>6}")
    best_any, fused_hit = [], []
    for row in rows:
        kw = search(conn, row["text"], embedder=embedder, limit=args.depth, mode="fts")
        vec = search(conn, row["text"], embedder=embedder, limit=args.depth, mode="vector")
        fused = search(conn, row["text"], embedder=embedder, limit=args.depth, mode="hybrid", fts_weight=0.1)
        ranks = {"kw": rank_of(kw, row["expect"]), "vec": rank_of(vec, row["expect"]), "fused": rank_of(fused, row["expect"])}
        found = [r for r in ranks.values() if r]
        best = min(found) if found else None
        best_any.append(best)
        fused_hit.append(ranks["fused"])
        show = lambda v: "-" if v is None else str(v)
        print(f"{row['id']:4} {row['topic']:28} {show(ranks['kw']):>8} {show(ranks['vec']):>8} {show(ranks['fused']):>8} {show(best):>6}")
    n = len(rows)
    for k in (3, 6, 10):
        print(f"top {k:2}: fused {sum(1 for r in fused_hit if r and r <= k) / n:.2f}   "
              f"best single list (an upper bound for any fusion of these lists) {sum(1 for r in best_any if r and r <= k) / n:.2f}")
    print(f"never in any list's top {args.depth}: {sum(1 for r in best_any if r is None)} of {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
