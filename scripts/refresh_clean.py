"""Bring the stored clean (searchable) text of already-loaded sections in line with the current parser, then re-embed only what changed.

  python scripts/refresh_clean.py --dry     # list the sections whose clean text would change, change nothing
  python scripts/refresh_clean.py           # update text_clean for those sections, drop their old vectors/chunks
  python scripts/refresh_clean.py --embed   # ... and re-chunk + re-embed them straight away (CPU, resumable)

Why this exists: `load_act` keys on the VERBATIM text hash, so a parser fix that only changes the CLEAN text (which words an amendment bracket removes)
is not seen as a change and nothing is updated. This script does that update. It never touches verbatim text, section keys, versions, amendments or xrefs.
Only sections whose current version differs are updated; each gets embedding=NULL, chunked=false and its chunks deleted, so the embedder rebuilds them.
Needs Docker: `docker compose up -d postgres`.
"""
import argparse
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.modules.legal_intelligence.corpus_indexing.pipeline import config  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.amend_stage import process_act  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.denoise import denoise  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.footnotes import classify_footnotes  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.sections import parse_structure  # noqa: E402


def rj(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--embed", action="store_true")
    a = ap.parse_args()
    from backend.database.postgresql import connect
    conn = connect()
    cur = conn.cursor()
    changes = []                                                   # (act_id, section_key, old_len, new_len, version_id, new clean text)
    preambles = []                                                 # (act_id, verbatim, clean): the text before section 1, stored on the Act
    for d in sorted(x for x in config.OUTPUT_DIR.iterdir() if x.is_dir() and (x / "amendments.json").exists()):
        if not (d / "raw_spans.json.gz").exists():
            continue
        with gzip.open(d / "raw_spans.json.gz", "rt", encoding="utf-8") as f:
            raw = json.load(f)
        ing = rj(d / "ingest.json")
        kept, _removed, meta = denoise(raw, rj(d / "lines.json"))
        classified, fr = classify_footnotes(kept, meta["page_heights"])
        am = process_act(parse_structure(classified), fr, ing)
        pre = am.get("preamble") or {}
        cur.execute("SELECT preamble_verbatim, preamble_clean FROM acts WHERE act_id=%s", (am["act_id"],))
        row = cur.fetchone()
        if row is not None and (row[0], row[1]) != ((pre.get("verbatim") or None), (pre.get("clean") or None)):
            preambles.append((am["act_id"], pre.get("verbatim") or None, pre.get("clean") or None))
        cur.execute("""SELECT v.section_key, v.version_id, v.text_clean, v.text_verbatim FROM section_versions v JOIN sections s USING (section_key)
                       WHERE s.act_id=%s AND v.is_current""", (am["act_id"],))
        db = {r[0]: r for r in cur.fetchall()}
        for s in am["sections"]:
            row = db.get(s["section_key"])
            if row is None or row[3] != s["verbatim"]:            # only refresh when the verbatim text is exactly what the parser now produces
                continue
            if (row[2] or "") != (s["clean"] or ""):
                changes.append((am["act_id"], s["section_key"], len(row[2] or ""), len(s["clean"] or ""), row[1], s["clean"]))
    for act, key, old, new, _vid, _c in changes:
        print(f"  {act} | {key.split(':')[-1]:8} clean chars {old} -> {new}")
    print(f"{len(changes)} section(s) would change in {len({c[0] for c in changes})} Act(s); {len(preambles)} Act preamble(s) to store")
    if a.dry or not (changes or preambles):
        return 0
    for act, verb, clean in preambles:
        cur.execute("UPDATE acts SET preamble_verbatim=%s, preamble_clean=%s WHERE act_id=%s", (verb, clean, act))
    for act, key, old, new, vid, clean in changes:
        cur.execute("DELETE FROM section_chunks WHERE version_id=%s", (vid,))
        cur.execute("UPDATE section_versions SET text_clean=%s, embedding=NULL, chunked=false WHERE version_id=%s", (clean if clean else None, vid))
    conn.commit()
    print(f"updated {len(preambles)} preamble(s); {len(changes)} section(s) had their old vectors and chunks cleared")
    if a.embed:
        from backend.modules.legal_intelligence.corpus_indexing.pipeline.chunking import embed_everything
        from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder
        print("embedding:", embed_everything(conn, Embedder()))
        conn.commit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
