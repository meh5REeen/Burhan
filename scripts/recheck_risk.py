"""Re-check the risk of documents that were analysed before the harm check existed.

Runs only the harm check (and explanations for clauses that become medium), then rebuilds each
document's analysis. OCR and the law check are not repeated. Run it inside the API container:

    docker compose exec api python scripts/recheck_risk.py            # every finished document
    docker compose exec api python scripts/recheck_risk.py DOC_ID ... # only these
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.services import pipeline, store  # noqa: E402


def main(ids: list[str]) -> None:
    if not ids:
        with store.db() as cur:
            cur.execute("SELECT id FROM user_documents WHERE status = 'ready' ORDER BY created_at")
            ids = [r["id"] for r in cur.fetchall()]
    if not ids:
        print("No finished documents to re-check.")
        return
    for doc_id in ids:
        try:
            risk = pipeline.recheck_risk(doc_id)
        except Exception as exc:  # one document must not stop the rest
            print(f"{doc_id}: failed: {exc}")
            continue
        print(f"{doc_id}: " + ("skipped (not finished or no saved results)" if risk is None else f"document risk now {risk}"))


if __name__ == "__main__":
    main(sys.argv[1:])
