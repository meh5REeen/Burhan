"""Try the search yourself.

  python scripts/search.py "can a minor enter into a contract"            (auto: questions lean on meaning, exact headings/phrases lean on keywords)
  python scripts/search.py "dowry" --mode fts                              (keyword search)
  python scripts/search.py "punishment for theft" --mode hybrid --limit 5
  python scripts/search.py "bail" --category "Criminal Laws"
  python scripts/search.py --status                                        (what is loaded, and what is incomplete)
  python scripts/search.py --section "<act_id>:S5"                         (one section, full verbatim text)

Each result shows the Act, section, a text preview, and a warning when the Act was loaded as 'partial_incomplete'
(its contents page and body disagreed; the missing section numbers are in acts.load_notes).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

from backend.database.postgresql import connect  # noqa: E402


def status(conn) -> None:
    cur = conn.cursor()
    cur.execute("SELECT load_status, count(*) FROM acts GROUP BY 1 ORDER BY 1")
    print("Acts by load status:", dict(cur.fetchall()))
    cur.execute("SELECT count(*), count(*) FILTER (WHERE quarantined) FROM sections")
    print("Sections: %d total, %d quarantined (verbatim kept, not searchable)" % cur.fetchone())
    cur.execute("SELECT text_flag, count(*) FROM sections WHERE text_flag IS NOT NULL GROUP BY 1 ORDER BY 2 DESC")
    print("Searchable but flagged (source has a broken bracket / missing footnote; words intact):", dict(cur.fetchall()))
    cur.execute("SELECT count(*) FILTER (WHERE embedding IS NOT NULL), count(*) FROM section_versions WHERE is_current AND text_clean IS NOT NULL")
    print("Searchable sections with a vector: %d of %d" % cur.fetchone())
    cur.execute("SELECT title, load_notes FROM acts WHERE load_status='partial_incomplete' ORDER BY title")
    print("\nActs loaded as partial_incomplete (what is missing):")
    for t, n in cur.fetchall():
        print(" -", t, json.dumps(n, ensure_ascii=False)[:160])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("query", nargs="?")
    ap.add_argument("--mode", choices=["auto", "vector", "fts", "hybrid"], default="auto")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--category")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--section", help="section_key, e.g. '<act_id>:S5'")
    a = ap.parse_args()
    conn = connect()
    if a.status:
        status(conn)
        return 0
    if a.section:
        from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import get_current
        r = get_current(conn, a.section)
        print(json.dumps(r, ensure_ascii=False, indent=1, default=str) if r else "no such current section")
        return 0
    if not a.query:
        ap.error("give a query, or --status / --section")
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import search
    emb = Embedder() if a.mode in ("auto", "vector", "hybrid") else None
    for i, r in enumerate(search(conn, a.query, emb, category=a.category, limit=a.limit, mode=a.mode), 1):
        flag = "  [!] Act loaded INCOMPLETE" if r.get("load_status") == "partial_incomplete" else ""
        flag += f"  [!] source issue: {r['text_flag']}" if r.get("text_flag") else ""
        print(f"\n{i}. {r['act_title']}  -  section {r['section_no']}  ({r['category']}){flag}")
        print("   " + " ".join((r["text_verbatim"] or "").split())[:300])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
