"""Re-process the Acts that have quarantined sections (or whose text changes under the current parser) and gate, and release every section that can now be
trusted. Only those Acts are touched; sections that stay as they are keep their rows, vectors and chunks.

  python scripts/repair_quarantine.py --dry     # show what would be released, change nothing
  python scripts/repair_quarantine.py           # re-run footnotes/structure/amendments + xrefs + gate for those Acts, update the database
  python scripts/repair_quarantine.py --embed   # then chunk + embed what became searchable (CPU, resumable)
Needs migration 007 (python scripts/migrate.py).
"""
import argparse
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.modules.legal_intelligence.corpus_indexing.pipeline import config  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.amend_stage import process_act  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.denoise import denoise  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.footnotes import classify_footnotes  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.gate import load_waivers, run_gate  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.loader import decide, flag_map, load_act, read_act, repair_act, _rows  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.sections import parse_structure  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.xrefs import build_title_index, link_act  # noqa: E402


def rj(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def wj(p: Path, obj) -> None:
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--embed", action="store_true")
    a = ap.parse_args()
    from backend.database.postgresql import connect
    conn = connect()
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT act_id FROM sections WHERE quarantined UNION SELECT act_id FROM acts WHERE load_status <> 'complete'")
    todo_ids = {r[0] for r in cur.fetchall()}
    cur.execute("SELECT section_key, text_flag FROM sections WHERE act_id IS NOT NULL")
    db_flags: dict[str, str | None] = dict(cur.fetchall())
    dirs = sorted(d for d in config.OUTPUT_DIR.iterdir() if d.is_dir() and (d / "amendments.json").exists())
    info = {d: (rj(d / "ingest.json"), rj(d / "structure.json"), rj(d / "amendments.json")) for d in dirs}
    index = build_title_index([{"act_id": am["act_id"], "title": st.get("title")} for _, st, am in info.values()])
    waivers = load_waivers()
    summary = Counter()
    for d in dirs:
        ing, _, old_am = info[d]
        if not (d / "raw_spans.json.gz").exists():
            continue
        with gzip.open(d / "raw_spans.json.gz", "rt", encoding="utf-8") as f:
            raw = json.load(f)
        den, removed, meta = denoise(raw, rj(d / "lines.json"))
        classified, fr = classify_footnotes(den, meta["page_heights"])
        st = parse_structure(classified)
        am = process_act(st, fr, ing)
        xr = link_act(st, am, am["act_id"], index)
        tri = rj(d / "triage.json")
        if (d / "ocr.json").exists():
            tri["ocr"] = rj(d / "ocr.json")
        g = run_gate(ing, tri, meta, st, fr, am, xr, waivers)
        new_flags = flag_map(g)
        # only sections that exist in the database: an Act whose output is on disk but was never loaded (e.g. the old Anti-Terrorism
        # extract) must not be pulled in just because its flags differ from "nothing"
        flag_changes = {k: (db_flags[f"{am['act_id']}:{k}"], new_flags.get(k)) for k in {u["key"] for u in am["sections"]}
                        if f"{am['act_id']}:{k}" in db_flags and db_flags[f"{am['act_id']}:{k}"] != new_flags.get(k)}
        if (old_am["act_id"] not in todo_ids and am["content_sha256"] == old_am["content_sha256"] and not flag_changes
                and not any(f["reason_code"] == "contents_section_absent_from_pdf" for f in g["warnings"])):
            continue                                  # not quarantined/incomplete, nothing changed, nothing to record: untouched
        quarantine = g.get("quarantine")
        if g["status"] == "blocked" and not quarantine:
            summary["act stays blocked (not loadable)"] += 1
            continue
        if not a.dry:
            wj(d / "denoised.json", den); wj(d / "removed.json", removed); wj(d / "metadata.json", meta)
            wj(d / "classified.json", classified); wj(d / "footnotes.json", fr); wj(d / "structure.json", st)
            wj(d / "amendments.json", am); wj(d / "xrefs.json", xr); wj(d / "gate.json", g)
            act = read_act(d)
            existing = _rows(cur, "SELECT version_no, file_sha256, content_sha256 FROM act_versions WHERE act_id=%s ORDER BY version_no DESC", (am["act_id"],))
            action = decide(existing, ing["file_sha256"], am["content_sha256"])
            cur.execute("SAVEPOINT act")
            try:
                r = load_act(conn, act, quarantine=quarantine) if action == "reparsed" else repair_act(conn, act, quarantine)
                cur.execute("RELEASE SAVEPOINT act")
                summary[r["action"]] += 1
                summary["sections released"] += len(r.get("released", []))
                summary["sections still quarantined"] += len(r.get("still_quarantined", []))
            except Exception as e:                    # noqa: BLE001 - one bad Act must not stop the rest
                cur.execute("ROLLBACK TO SAVEPOINT act")
                summary["FAILED"] += 1
                print("FAILED", ing["relative_path"], type(e).__name__, e)
        else:
            cur.execute("SELECT section_key FROM sections WHERE act_id=%s AND quarantined", (am["act_id"],))
            was = {k.split(":", 1)[1] for (k,) in cur.fetchall()}
            now = set((quarantine or {}).get("reasons", {}))
            summary["would release"] += len(was - now)
            summary["would stay quarantined"] += len(was & now)
            summary["Acts affected"] += 1
            summary["flags removed"] += sum(1 for o, n in flag_changes.values() if o and not n)
            summary["flags added"] += sum(1 for o, n in flag_changes.values() if n and not o)
            summary["flags changed"] += sum(1 for o, n in flag_changes.values() if o and n)
            for k, (o, n) in sorted(flag_changes.items()):
                print("  flag", f"{am['act_id']}:{k}", o, "->", n)
    if not a.dry:
        conn.commit()
    print(dict(summary))
    if a.embed and not a.dry:
        from backend.modules.legal_intelligence.corpus_indexing.pipeline.chunking import embed_everything
        from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder
        print("embedding:", embed_everything(conn, Embedder()))
        conn.commit()
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
