"""Run ingestion stages 0-3 (ingest, triage, extract, denoise).

  python scripts/run_phase1.py --pilot          # the pilot set (default)
  python scripts/run_phase1.py --all            # every PDF under datasets/
  python scripts/run_phase1.py --file "datasets/Electricity Act, 1910.pdf"
Outputs go to data/pipeline/ (git-ignored). Nothing here touches git.
"""
import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.modules.legal_intelligence.corpus_indexing.pipeline import config  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.runner import run_act  # noqa: E402


def _job(args):
    pdf, force = args
    return run_act(Path(pdf), force=force)


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--pilot", action="store_true")
    g.add_argument("--all", action="store_true")
    g.add_argument("--file", action="append")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()

    if a.file:
        pdfs = [Path(f).resolve() for f in a.file]
    elif a.all:
        pdfs = sorted(config.DATASETS_DIR.rglob("*.pdf"))
    else:
        names = [l.strip() for l in config.PILOT_FILE.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
        pdfs = [config.DATASETS_DIR / n for n in names]
    missing = [p for p in pdfs if not p.exists()]
    if missing:
        print("missing files:", *missing, sep="\n  ")
        return 2

    jobs = [(str(p), a.force) for p in pdfs]
    if a.workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(max_workers=a.workers) as ex:
            results = list(ex.map(_job, jobs))
    else:
        results = [_job(j) for j in jobs]

    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    queue = [{"file": r["file"], "dir": r["dir"], "reasons": r["review"]} for r in results if r["review"] or not r["ok"]]
    (config.OUTPUT_DIR / "review_queue.json").write_text(json.dumps(queue, ensure_ascii=False, indent=1), encoding="utf-8")

    failed = [r for r in results if not r["ok"]]
    print(f"processed {len(results)} | failed {len(failed)} | flagged for review {len(queue)}")
    for r in failed:
        print("  FAILED", r["file"], r["failed_stage"], r["review"])
    by_reason: dict[str, int] = {}
    for q in queue:
        for rs in q["reasons"]:
            by_reason[rs["reason"]] = by_reason.get(rs["reason"], 0) + 1
    for k, v in sorted(by_reason.items(), key=lambda kv: -kv[1]):
        print(f"  {v:4d}  {k}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
