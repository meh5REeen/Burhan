"""Embed every current section heading into section_heading_vectors (resumable: only missing rows are done).


The embedded text is "<Act title>: <heading>". Law text is not changed or sent anywhere; this runs on the local CPU.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

from backend.database.postgresql import connect, vector_literal

_MARKERS = re.compile(r"⟦\d{1,3}⟧")


def heading_text(act_title: str | None, heading: str | None) -> str:
    head = re.sub(r"\s+", " ", _MARKERS.sub("", heading or "")).strip(" .—-")
    title = re.sub(r"\s+", " ", act_title or "").strip()
    return f"{title}: {head}" if title and head else head


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--batch", type=int, default=64)
    args = ap.parse_args()
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder

    conn = connect()
    cur = conn.cursor()
    cur.execute("""SELECT v.version_id, a.title, coalesce(v.heading, s.heading)
                   FROM section_versions v JOIN sections s USING (section_key) JOIN acts a ON a.act_id = s.act_id
                   LEFT JOIN section_heading_vectors h ON h.version_id = v.version_id
                   WHERE v.is_current AND NOT s.quarantined AND h.version_id IS NULL
                     AND length(btrim(coalesce(v.heading, s.heading, ''))) >= 3
                   ORDER BY v.version_id""" + (f" LIMIT {int(args.limit)}" if args.limit else ""))
    todo = [(vid, heading_text(title, heading)) for vid, title, heading in cur.fetchall()]
    todo = [(vid, text) for vid, text in todo if text]
    todo.sort(key=lambda item: len(item[1]))         # similar lengths together: much faster on CPU, same vectors
    print(f"{len(todo)} headings to embed")
    embedder = Embedder(max_seq_length=64)
    for start in range(0, len(todo), args.batch):
        part = todo[start:start + args.batch]
        vectors = embedder.encode([text for _, text in part], batch_size=args.batch)
        for (vid, _), vector in zip(part, vectors):
            cur.execute("INSERT INTO section_heading_vectors (version_id, embedding) VALUES (%s, %s::vector) "
                        "ON CONFLICT (version_id) DO UPDATE SET embedding = EXCLUDED.embedding", (vid, vector_literal(vector)))
        conn.commit()
        if (start // args.batch) % 10 == 0:
            print(f"  {min(start + args.batch, len(todo))}/{len(todo)}", flush=True)
    cur.execute("SELECT count(*) FROM section_heading_vectors")
    print("section_heading_vectors rows:", cur.fetchone()[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
