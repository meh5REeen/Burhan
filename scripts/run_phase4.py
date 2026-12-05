"""Phase 4 corpus pass: cross-references -> validation gate -> report (-> optional database load).

  python scripts/run_phase4.py               # link xrefs, run the gate, write the reports
  python scripts/run_phase4.py --load        # also load PASSED Acts into PostgreSQL
  python scripts/run_phase4.py --load --embed  # also embed current sections with BAAI/bge-m3
Run scripts/run_phase1.py --all first (it produces the per-Act stage outputs).
Outputs: data/pipeline/<act>/xrefs.json, gate.json, and data/gate_report.json / gate_report.md.
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.modules.legal_intelligence.corpus_indexing.pipeline import config  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.gate import load_waivers, run_gate  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.xrefs import build_title_index, link_act  # noqa: E402


def rj(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def wj(p: Path, obj) -> None:
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--load", action="store_true")
    ap.add_argument("--embed", action="store_true")
    ap.add_argument("--pilot", action="store_true", help="only the pilot Acts")
    ap.add_argument("--only-quarantine", action="store_true",
                    help="with --load: process ONLY the Acts that need quarantine, leaving already-loaded Acts untouched "
                         "(safe while another job, e.g. embedding, is writing to the same tables)")
    ap.add_argument("--allow-quarantine", action="store_true",
                    help="load Acts whose ONLY blockers are section-local (brackets, unlinked markers, empty sections); "
                         "those sections are stored verbatim-only and flagged. Off by default: the plan says nothing loads on a failure.")
    a = ap.parse_args()

    dirs = sorted(d for d in config.OUTPUT_DIR.iterdir() if d.is_dir() and (d / "amendments.json").exists())
    if a.pilot:
        names = {n.strip() for n in config.PILOT_FILE.read_text(encoding="utf-8").splitlines() if n.strip() and not n.startswith("#")}
        dirs = [d for d in dirs if rj(d / "ingest.json")["relative_path"] in names]
    acts = {}
    for d in dirs:
        ing, st, am = rj(d / "ingest.json"), rj(d / "structure.json"), rj(d / "amendments.json")
        acts[d] = {"ingest": ing, "structure": st, "amend": am, "act_id": am["act_id"]}

    # corpus-level: the title index uses ALL Acts, not only the ones being processed now
    all_titles = [{"act_id": v["act_id"], "title": v["structure"].get("title")} for v in acts.values()]
    index = build_title_index(all_titles)
    waivers = load_waivers()

    by_hash = defaultdict(list)
    for d, v in acts.items():
        by_hash[v["amend"]["content_sha256"]].append(d)

    results = []
    for d, v in acts.items():
        xr = link_act(v["structure"], v["amend"], v["act_id"], index)
        wj(d / "xrefs.json", xr)
        tri = rj(d / "triage.json")
        if (d / "ocr.json").exists():
            tri["ocr"] = rj(d / "ocr.json")
        g = run_gate(v["ingest"], tri, rj(d / "metadata.json"), v["structure"], rj(d / "footnotes.json"),
                     v["amend"], xr, waivers)
        twins = by_hash[v["amend"]["content_sha256"]]
        if len(twins) > 1:
            first = sorted(twins, key=lambda x: (acts[x]["ingest"]["category"] == "uncategorized", x.name))[0]
            g["duplicate_of"] = None if d == first else acts[first]["ingest"]["relative_path"]
            g["info"].append({"reason_code": "duplicate_content", "severity": "info", "message": "identical content hash to another file",
                              "same_as": [acts[x]["ingest"]["relative_path"] for x in twins]})
        wj(d / "gate.json", g)
        results.append((d, g))

    counts = Counter(g["status"] for _, g in results)
    quarantinable = sum(1 for _, g in results if g["status"] == "blocked" and g.get("quarantine"))
    block_codes, warn_codes = Counter(), Counter()
    per_cat = defaultdict(Counter)
    for _, g in results:
        per_cat[g["category"]][g["status"]] += 1
        for f in g["blocking"]:
            block_codes[f["reason_code"]] += 1
        for f in g["warnings"]:
            warn_codes[f["reason_code"]] += 1
    report = {"acts": len(results), "status": dict(counts), "blocking_by_code": dict(block_codes.most_common()),
              "warning_by_code": dict(warn_codes.most_common()),
              "duplicates_skipped": sum(1 for _, g in results if g.get("duplicate_of")),
              "by_category": {k: dict(v) for k, v in sorted(per_cat.items())},
              "blocked": [{"act": g["relative_path"], "codes": sorted({f["reason_code"] for f in g["blocking"]})}
                          for _, g in results if g["status"] == "blocked"]}
    wj(config.REPO_ROOT / "data" / "gate_report.json", report)
    md = ["# Gate report", "", f"Acts: {report['acts']} | passed: {counts.get('passed', 0)} | blocked: {counts.get('blocked', 0)}",
          "", "## Blocking by reason code (fix the biggest first)", "| code | Acts |", "|---|---|"]
    md += [f"| {k} | {v} |" for k, v in block_codes.most_common()]
    md += ["", "## Warnings by reason code", "| code | Acts |", "|---|---|"] + [f"| {k} | {v} |" for k, v in warn_codes.most_common()]
    (config.REPO_ROOT / "data" / "gate_report.md").write_text("\n".join(md), encoding="utf-8")

    report["blocked_but_quarantinable"] = quarantinable
    wj(config.REPO_ROOT / "data" / "gate_report.json", report)
    print(f"Acts {report['acts']} | passed {counts.get('passed', 0)} | blocked {counts.get('blocked', 0)} "
          f"(of which {quarantinable} could load with section quarantine) | duplicates {report['duplicates_skipped']}")
    print("blocking:", dict(block_codes.most_common()))
    print("warnings:", dict(warn_codes.most_common()))

    if a.load:
        from backend.modules.legal_intelligence.corpus_indexing.pipeline.loader import load_all
        todo = [(d, g) for d, g in results if g["status"] == "blocked" and g.get("quarantine")] if a.only_quarantine else list(results)
        load_all(todo, embed=a.embed, allow_quarantine=a.allow_quarantine or a.only_quarantine)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
