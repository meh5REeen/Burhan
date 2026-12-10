"""Database access for user documents. One short-lived connection per call; psycopg2 commits on success."""
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

from psycopg2.extras import Json, RealDictCursor

from backend.database.postgresql import connect


@contextmanager
def db() -> Iterator[RealDictCursor]:
    conn = connect()
    try:
        with conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                yield cur
    finally:
        conn.close()


def _iso(value) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def document_json(row: dict) -> dict:
    """The shape the mobile app's LegalDoc model reads."""
    return {
        "id": row["id"],
        "title": row["title"],
        "subtitle": row["subtitle"],
        "kind": row["kind"],
        "date": _iso(row["created_at"]),
        "pages": row["page_count"],
        "risk": row["risk"],
        "status": row["status"],
        "stage": row["stage"],
        "progress": float(row["progress"]),
        "error": row["error"],
    }


def create_document(doc_id: str, owner: str, title: str, kind: str, subtitle: str,
                    files: list[tuple[str, str]], device_id: str = "anonymous") -> None:
    """owner: the user id. files: (stored path, original file name) in page order."""
    with db() as cur:
        cur.execute("""INSERT INTO user_documents (id, user_id, device_id, title, kind, subtitle, status, stage)
                       VALUES (%s, %s, %s, %s, %s, %s, 'queued', 'queued')""",
                    (doc_id, owner, device_id, title, kind, subtitle))
        for position, (path, name) in enumerate(files, start=1):
            cur.execute("""INSERT INTO user_document_files (document_id, position, path, original_name)
                           VALUES (%s, %s, %s, %s)""", (doc_id, position, path, name))


def get_document(doc_id: str, owner: Optional[str] = None) -> Optional[dict]:
    """owner: a user id; None reads the document whoever owns it (the pipeline does this)."""
    with db() as cur:
        if owner is None:
            cur.execute("SELECT * FROM user_documents WHERE id = %s", (doc_id,))
        else:
            cur.execute("SELECT * FROM user_documents WHERE id = %s AND user_id = %s", (doc_id, owner))
        return cur.fetchone()


def document_exists(doc_id: str) -> bool:
    with db() as cur:
        cur.execute("SELECT 1 FROM user_documents WHERE id = %s", (doc_id,))
        return cur.fetchone() is not None


def list_documents(owner: str) -> list[dict]:
    with db() as cur:
        cur.execute("SELECT * FROM user_documents WHERE user_id = %s ORDER BY created_at DESC", (owner,))
        return list(cur.fetchall())


def list_unfinished() -> list[str]:
    with db() as cur:
        cur.execute("SELECT id FROM user_documents WHERE status IN ('queued', 'analyzing')")
        return [r["id"] for r in cur.fetchall()]


def file_paths(doc_id: str) -> list[tuple[str, str]]:
    with db() as cur:
        cur.execute("SELECT path, original_name FROM user_document_files WHERE document_id = %s ORDER BY position",
                    (doc_id,))
        return [(r["path"], r["original_name"]) for r in cur.fetchall()]


def set_progress(doc_id: str, status: str, stage: str, progress: float, risk: Optional[str] = None,
                 page_count: Optional[int] = None, error: Optional[str] = None) -> None:
    with db() as cur:
        cur.execute("""UPDATE user_documents SET status = %s, stage = %s, progress = %s,
                         risk = COALESCE(%s, risk), page_count = COALESCE(%s, page_count),
                         error = %s, updated_at = now()
                       WHERE id = %s""",
                    (status, stage, progress, risk, page_count, error, doc_id))


def set_status(doc_id: str, status: str, error: Optional[str] = None) -> None:
    with db() as cur:
        cur.execute("UPDATE user_documents SET status = %s, error = %s, updated_at = now() WHERE id = %s",
                    (status, error, doc_id))


def rename(doc_id: str, owner: str, title: str) -> bool:
    with db() as cur:
        cur.execute("UPDATE user_documents SET title = %s, updated_at = now() WHERE id = %s AND user_id = %s",
                    (title, doc_id, owner))
        return cur.rowcount == 1


def delete_document(doc_id: str, owner: str) -> bool:
    with db() as cur:
        cur.execute("DELETE FROM user_documents WHERE id = %s AND user_id = %s", (doc_id, owner))
        return cur.rowcount == 1


def delete_all(owner: str) -> list[str]:
    with db() as cur:
        cur.execute("DELETE FROM user_documents WHERE user_id = %s RETURNING id", (owner,))
        return [r["id"] for r in cur.fetchall()]


# --- accounts ---------------------------------------------------------------------------------------------------

def user_json(row: dict) -> dict:
    """What the app sees of an account (never the password hash)."""
    return {"id": row["id"], "name": row["name"], "email": row["email"]}


def create_user(user_id: str, name: str, email: str, password_hash: str) -> Optional[dict]:
    """None when the email is already registered (in any letter case)."""
    with db() as cur:
        cur.execute("""INSERT INTO users (id, name, email, password_hash) VALUES (%s, %s, %s, %s)
                       ON CONFLICT DO NOTHING RETURNING *""", (user_id, name, email, password_hash))
        return cur.fetchone()


def user_by_email(email: str) -> Optional[dict]:
    with db() as cur:
        cur.execute("SELECT * FROM users WHERE lower(email) = lower(%s)", (email,))
        return cur.fetchone()


def create_session(token_hash: str, user_id: str, device_id: Optional[str]) -> None:
    with db() as cur:
        cur.execute("INSERT INTO user_sessions (token_hash, user_id, device_id) VALUES (%s, %s, %s)",
                    (token_hash, user_id, device_id))
        cur.execute("UPDATE users SET last_login_at = now() WHERE id = %s", (user_id,))


def user_by_session(token_hash: str) -> Optional[dict]:
    with db() as cur:
        cur.execute("""UPDATE user_sessions SET last_used_at = now() WHERE token_hash = %s
                       RETURNING user_id""", (token_hash,))
        row = cur.fetchone()
        if row is None:
            return None
        cur.execute("SELECT * FROM users WHERE id = %s", (row["user_id"],))
        return cur.fetchone()


def delete_session(token_hash: str) -> None:
    with db() as cur:
        cur.execute("DELETE FROM user_sessions WHERE token_hash = %s", (token_hash,))


def claim_device_documents(user_id: str, device_id: str) -> int:
    """Documents made on this phone before accounts existed now belong to this user."""
    with db() as cur:
        cur.execute("UPDATE user_documents SET user_id = %s WHERE device_id = %s AND user_id IS NULL",
                    (user_id, device_id))
        return cur.rowcount


def save_result(doc_id: str, stage: str, data: dict) -> None:
    with db() as cur:
        cur.execute("""INSERT INTO user_document_results (document_id, stage, data) VALUES (%s, %s, %s)
                       ON CONFLICT (document_id, stage) DO UPDATE SET data = EXCLUDED.data, created_at = now()""",
                    (doc_id, stage, Json(data)))


def get_result(doc_id: str, stage: str) -> Optional[dict]:
    with db() as cur:
        cur.execute("SELECT data FROM user_document_results WHERE document_id = %s AND stage = %s", (doc_id, stage))
        row = cur.fetchone()
        return row["data"] if row else None


def clear_results(doc_id: str, stages: Optional[tuple[str, ...]] = None) -> None:
    """Delete the saved results of a document: all of them, or only the given stages."""
    with db() as cur:
        if stages is None:
            cur.execute("DELETE FROM user_document_results WHERE document_id = %s", (doc_id,))
        else:
            cur.execute("DELETE FROM user_document_results WHERE document_id = %s AND stage = ANY(%s)",
                        (doc_id, list(stages)))


def add_chat(doc_id: str, question: str, answer: dict) -> None:
    with db() as cur:
        cur.execute("INSERT INTO user_document_chat (document_id, question, answer) VALUES (%s, %s, %s)",
                    (doc_id, question, Json(answer)))
