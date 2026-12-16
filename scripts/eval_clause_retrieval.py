"""Retrieval-only eval for the clause judge: does the expected section reach the model? No model call is made.

Reads data/clause_retrieval_eval.json (assistant-written, NOT lawyer-reviewed). 'tune' clauses are for choosing a
method; 'holdout' clauses are for one look at the end.

  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TQDM_DISABLE=1 python scripts/eval_clause_retrieval.py --split tune
  ... --variants baseline,category,heading,focus,all --misses
"""
import argparse
import dataclasses
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

# Each variant is a set of JudgeConfig overrides. A field that does not exist yet is skipped, so the same script
# measures the untouched baseline before any change exists.
VARIANTS = {
    "baseline": {},
    "category": {"boost_category": True},
    "heading": {"heading_search": True},
    "focus": {"focus_query": True},
    "cat+head": {"boost_category": True, "heading_search": True},
    "all": {"boost_category": True, "heading_search": True, "focus_query": True},
    "head0.2": {"heading_search": True, "heading_weight": 0.2},
    "head0.4": {"heading_search": True, "heading_weight": 0.4},
    "cat+head0.3": {"boost_category": True, "heading_search": True, "heading_weight": 0.3},
    "deep100": {"search_limit": 100},
    "cat+deep100": {"boost_category": True, "search_limit": 100},
    "topics": {"topic_map": True},
    "topics0.5": {"topic_map": True, "topic_weight": 0.5},
    "topics2": {"topic_map": True, "topic_weight": 2.0},
    "cat+topics": {"boost_category": True, "topic_map": True},
    "cat+topics2": {"boost_category": True, "topic_map": True, "topic_weight": 2.0},
}
KS = (1, 3, 6, 10, 20, 50, 100)


def first_rank(keys: list[str], expect: list[str]) -> int | None:
    for index, key in enumerate(keys, 1):
        if key in expect:
            return index
    return None


def summarise(ranks: list[int | None]) -> dict:
    n = len(ranks)
    out = {f"r@{k}": sum(1 for r in ranks if r is not None and r <= k) / n for k in KS}
    out["mrr"] = sum(1 / r for r in ranks if r) / n
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=str(ROOT / "data" / "clause_retrieval_eval.json"))
    ap.add_argument("--split", default="tune", choices=["tune", "holdout", "all"])
    ap.add_argument("--variants", default="baseline")
    ap.add_argument("--misses", action="store_true", help="print the rank of every clause for every variant")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    from backend.database.postgresql import connect
    from backend.modules.legal_intelligence.compliance.config import JudgeConfig
    from backend.modules.legal_intelligence.compliance.retrieval import build, clause_search, decide
    from backend.modules.legal_intelligence.compliance.types import ClauseInput, ContractProfile
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder

    rows = json.loads(Path(args.input).read_text(encoding="utf-8"))["clauses"]
    if args.split != "all":
        rows = [r for r in rows if r["split"] == args.split]
    conn = connect()
    embedder = Embedder()
    known = {f.name for f in dataclasses.fields(JudgeConfig)}
    report = {}
    for name in [v.strip() for v in args.variants.split(",") if v.strip()]:
        overrides = VARIANTS[name]
        missing = set(overrides) - known
        if missing:
            print(f"[{name}] skipped: JudgeConfig has no field {sorted(missing)} yet")
            continue
        config = JudgeConfig.from_env(provider="fake", **overrides)
        ranks, shown_ranks, gated, detail = [], [], 0, []
        for row in rows:
            clause = ClauseInput(row["id"], row["text"])
            profile = ContractProfile(row.get("contract_type") or "")
            found = clause_search(conn, clause, embedder, config, profile=profile) if "profile" in _params(clause_search) \
                else clause_search(conn, clause, embedder, config)
            keys = [c.section_key for c in found]
            rank = first_rank(keys, row["expect"])
            shown = build(found, config)
            decision, best = decide(shown, config)
            ranks.append(rank)
            shown_ranks.append(first_rank([c.section_key for c in shown], row["expect"]))
            if decision == "nothing_matched" and rank is not None:
                gated += 1
            detail.append({"id": row["id"], "topic": row["topic"], "rank": rank, "decision": decision,
                           "best_cosine": None if best is None else round(best, 3), "top3": keys[:3]})
        stats = summarise(ranks)
        stats["shown_r@6"] = sum(1 for r in shown_ranks if r is not None) / len(rows)
        stats["gated_but_retrievable"] = gated
        report[name] = {"summary": stats, "rows": detail}
        line = "  ".join(f"{k} {v:.3f}" if isinstance(v, float) else f"{k} {v}" for k, v in stats.items())
        print(f"[{name:9}] {args.split} n={len(rows)}  {line}")
        if args.misses:
            for d in detail:
                mark = "" if d["rank"] and d["rank"] <= 6 else "   <-- not shown"
                print(f"    {d['id']} {d['topic']:28} rank={d['rank']} {d['decision']} cos={d['best_cosine']}{mark}")
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


def _params(fn) -> set:
    import inspect
    return set(inspect.signature(fn).parameters)


if __name__ == "__main__":
    raise SystemExit(main())
