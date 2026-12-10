"""Split documents that were analysed before the clause-splitting fix into clauses again.

Uses the saved OCR text (no OCR again). A document whose clauses come out the same is left alone; one whose clauses
change is analysed again from the clause stage on (law check, harm check, explanations), which uses Groq.
Run it inside the API container:

    docker compose exec api python scripts/resegment.py            # every finished document
    docker compose exec api python scripts/resegment.py DOC_ID ... # only these
    docker compose exec api python scripts/resegment.py --force DOC_ID   # analyse again even if unchanged
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.services import pipeline, store  # noqa: E402


def main(args: list[str]) -> None:
    force = "--force" in args
    ids = [a for a in args if a != "--force"]
    if not ids:
        with store.db() as cur:
            cur.execute("SELECT id FROM user_documents WHERE status = 'ready' ORDER BY created_at")
            ids = [r["id"] for r in cur.fetchall()]
    if not ids:
        print("No finished documents to split again.")
        return
    for doc_id in ids:
        print(f"{doc_id}: checking ...", flush=True)
        try:
            out = pipeline.resegment(doc_id, force=force)
        except Exception as exc:  # one document must not stop the rest
            print(f"{doc_id}: failed: {exc}")
            continue
        if out is None:
            print(f"{doc_id}: skipped (not finished or no saved OCR)")
        elif out == "unchanged":
            print(f"{doc_id}: clauses unchanged, nothing to do")
        else:
            print(f"{doc_id}: split again and re-analysed, document risk now {out}")


if __name__ == "__main__":
    main(sys.argv[1:])
