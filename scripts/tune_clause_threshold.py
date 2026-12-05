"""Pick the clause-judge cosine floor from the retrieval CSV.

Uses the judge's own search (hybrid, clause keyword weight, signals), not mode=auto.
Sweeps cuts from 0.40 to 0.75 by 0.01 and prints the highest cut with zero find-row false
negatives: a find-row whose best cosine is below the cut would be reported as nothing_matched
and the real match would never be shown.

  python scripts/tune_clause_threshold.py
"""
import csv
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from backend.database.postgresql import connect  # noqa: E402
from backend.modules.legal_intelligence.compliance.config import JudgeConfig  # noqa: E402
from backend.modules.legal_intelligence.compliance.retrieval import clause_search  # noqa: E402
from backend.modules.legal_intelligence.compliance.types import ClauseInput  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder  # noqa: E402

CSV = ROOT / "tests" / "evals" / "retrieval_test_queries.csv"


def _eval():
    spec = importlib.util.spec_from_file_location("run_retrieval_eval", ROOT / "tests" / "evals" / "run_retrieval_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> int:
    ev = _eval()
    with CSV.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    classified = [(r, ev.parse_expectation(r)) for r in rows]
    find = [(r, e) for r, e in classified if e.kind == "find"]
    scope = [(r, e) for r, e in classified if (r.get("group") or "") == "out_of_scope"]
    print(f"find-rows {len(find)}   out_of_scope {len(scope)}", flush=True)
    conn = connect()
    embedder = Embedder()
    config = JudgeConfig(search_limit=20)

    def measure(pair):
        row, exp = pair
        cands = clause_search(conn, ClauseInput(row["id"], row["text"]), embedder, config)
        known = [c.cosine for c in cands if c.cosine is not None]
        best = max(known) if known else None
        rank1 = cands[0].cosine if cands else None
        hit = any(ev.result_hits({"act_title": c.act_title, "section_no": c.section_no, "is_schedule": c.is_schedule}, exp) for c in cands) if exp.kind == "find" else None
        shown = "hit" if hit else ("miss" if hit is False else "-")
        print(f"{row['id']} {shown:4} best={best if best is None else f'{best:.3f}'} rank1={rank1 if rank1 is None else f'{rank1:.3f}'}", flush=True)
        return {"id": row["id"], "best": best, "rank1": rank1, "hit": hit}

    found = [measure(p) for p in find]
    other = [measure(p) for p in scope]
    q061 = next((measure((r, e)) for r, e in classified if r["id"] == "Q061"), None)
    conn.close()

    def span(items, key):
        vals = [x[key] for x in items if x[key] is not None]
        return (min(vals), max(vals)) if vals else (None, None)

    # A false negative is a find-row whose expected section was in the retrieved set and whose best
    # cosine is below the cut: decide() would say nothing_matched and hide a match already in hand.
    # A find-row the search never retrieved does not move the floor; the threshold did not drop it.
    retrieved = [x for x in found if x["hit"]]
    cuts = [i / 100 for i in range(40, 76)]
    safe = [c for c in cuts if all(x["best"] is not None and not (x["best"] < c) for x in retrieved)]
    chosen = max(safe) if safe else None
    flo, fhi = span(retrieved, "best")
    rlo, rhi = span(retrieved, "rank1")
    olo, ohi = span(other, "best")
    lowest = sorted(retrieved, key=lambda x: x["best"] if x["best"] is not None else -1)[:5]
    print()
    print(f"retrieved the expected section: {len(retrieved)}/{len(found)}")
    print("lowest retrieved best: " + ", ".join(f"{x['id']} {x['best']:.3f}" for x in lowest))
    print(f"retrieved best       {flo:.3f} .. {fhi:.3f}" if flo is not None else "retrieved best       none")
    print(f"retrieved rank-1     {rlo:.3f} .. {rhi:.3f}" if rlo is not None else "retrieved rank-1     none")
    print(f"out_of_scope best    {olo:.3f} .. {ohi:.3f}" if olo is not None else "out_of_scope best    none")
    if chosen is None:
        print("no cut in 0.40..0.75 has zero find-row false negatives")
        return 1
    rejected = sum(1 for x in other if x["best"] is None or x["best"] < chosen)
    print(f"chosen min_cosine: {chosen:.2f}    (highest cut with 0 find-row false negatives)")
    print(f"out_of_scope below that cut: {rejected}/{len(other)}")
    if q061:
        flag = "still at or above the cut" if q061["best"] is not None and not (q061["best"] < chosen) else "below the cut"
        print(f"Q061 best {q061['best']:.3f} expects nothing and is {flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
