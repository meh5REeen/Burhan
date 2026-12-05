"""Measure retrieval quality on a labelled question set: full-text only, vector only, and hybrid.

  python scripts/eval_retrieval.py                      # all three modes (needs embeddings and the bge-m3 model)
  python scripts/eval_retrieval.py --modes fts          # keyword search only, no model needed
  python scripts/eval_retrieval.py --questions my.json  # your own questions, same format

Metrics: Recall@k = share of questions whose correct section appears in the top k; MRR = mean of 1/rank of the
first correct section (0 when it is not in the top 10). A hit = the result's Act title contains `act_like`
and its section number equals `section_no`. Misses are listed so each one can be examined.
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from backend.database.postgresql import connect  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import search  # noqa: E402

DEFAULT_Q = ROOT / "backend" / "modules" / "legal_intelligence" / "corpus_indexing" / "eval" / "questions.json"
KS = (1, 3, 5, 10)


def is_hit(row: dict, expect: list[dict]) -> bool:
    return any(e["act_like"].lower() in (row["act_title"] or "").lower() and str(row["section_no"]) == str(e["section_no"]) for e in expect)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", default=str(DEFAULT_Q))
    ap.add_argument("--modes", nargs="+", default=["fts", "vector", "hybrid", "auto"], choices=["fts", "vector", "hybrid", "auto"])
    a = ap.parse_args()
    qs = json.loads(Path(a.questions).read_text(encoding="utf-8"))["questions"]
    conn = connect()
    embedder = None
    if any(m in ("vector", "hybrid", "auto") for m in a.modes):
        cur = conn.cursor()
        cur.execute("SELECT count(*) FILTER (WHERE embedding IS NOT NULL), count(*) FROM section_versions WHERE is_current AND text_clean IS NOT NULL")
        have, total = cur.fetchone()
        print(f"embeddings present for {have}/{total} current sections")
        if have == 0:
            print("no embeddings yet: dropping vector and hybrid modes")
            a.modes = [m for m in a.modes if m == "fts"]
        else:
            from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder
            t = time.time()
            embedder = Embedder()
            print(f"model ready in {time.time()-t:.0f}s")
    report = {}
    for mode in a.modes:
        ranks, misses = [], []
        for item in qs:
            rows = search(conn, item["q"], embedder=embedder, limit=10, mode=mode)
            rank = next((i for i, r in enumerate(rows, 1) if is_hit(r, item["expect"])), None)
            ranks.append(rank)
            if rank is None:
                misses.append({"q": item["q"], "expected": item["expect"], "top3": [f"{r['act_title'][:38]} S{r['section_no']}" for r in rows[:3]]})
        n = len(qs)
        res = {f"recall@{k}": round(sum(1 for r in ranks if r and r <= k) / n, 3) for k in KS}
        res["mrr"] = round(sum(1 / r for r in ranks if r) / n, 3)
        res["questions"] = n
        res["misses"] = misses
        report[mode] = res
        print(f"\n== {mode}: " + "  ".join(f"{k}={v}" for k, v in res.items() if k != "misses"))
    out = ROOT / "data" / "eval_report.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    best = max(report, key=lambda m: report[m]["mrr"])
    print(f"\nbest by MRR: {best}")
    for m in ("fts", "hybrid", "vector", "auto"):
        if m in report and report[m]["misses"]:
            print(f"\nmisses in {m} ({len(report[m]['misses'])}):")
            for x in report[m]["misses"][:12]:
                print(f"  - {x['q'][:70]} | expected {x['expected'][0]['act_like']} S{x['expected'][0]['section_no']} | got {x['top3']}")
            break
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
