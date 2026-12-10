"""Shared test setup. The OCR module pulls in torch at import time; the API tests do not need it, so it is
replaced by an empty router here. Real OCR is covered by the pipeline integration test (needs the models)."""
import os
import sys
import types

import pytest
from fastapi import APIRouter

os.environ.setdefault("PRELOAD_MODELS", "0")
os.environ.setdefault("LLM_PROVIDER", "none")

_stub = types.ModuleType("backend.modules.document_intelligence.router")
_stub.router = APIRouter(prefix="/api/v1/documents")
_stub.health_router = APIRouter(prefix="/api/v1/documents")


@_stub.router.post("/extract")
def _extract():  # stands in for the real OCR route, to test how main.py mounts it
    return {"pages": []}


@_stub.health_router.get("/health")
def _ocr_health():
    return {"status": "ok"}


sys.modules.setdefault("backend.modules.document_intelligence.router", _stub)


@pytest.fixture
def fake_db(monkeypatch):
    """In-memory replacement for backend.services.store, so the HTTP contract is tested without PostgreSQL."""
    from datetime import datetime, timezone
    from backend.services import store

    docs, files, results, chats = {}, {}, {}, []
    users, sessions = {}, {}

    def create_document(doc_id, owner, title, kind, subtitle, file_list, device_id="anonymous"):
        docs[doc_id] = {"id": doc_id, "user_id": owner, "device_id": device_id, "title": title, "kind": kind,
                        "subtitle": subtitle, "status": "queued", "stage": "queued", "progress": 0.0, "risk": "none",
                        "page_count": 0, "error": None, "created_at": datetime.now(timezone.utc)}
        files[doc_id] = list(file_list)

    def get_document(doc_id, owner=None):
        row = docs.get(doc_id)
        if row is None or (owner is not None and row["user_id"] != owner):
            return None
        return dict(row)

    def list_documents(owner):
        return sorted([dict(r) for r in docs.values() if r["user_id"] == owner],
                      key=lambda r: r["created_at"], reverse=True)

    def set_progress(doc_id, status, stage, progress, risk=None, page_count=None, error=None):
        row = docs[doc_id]
        row.update(status=status, stage=stage, progress=progress, error=error)
        if risk is not None:
            row["risk"] = risk
        if page_count is not None:
            row["page_count"] = page_count

    def delete_document(doc_id, owner):
        if get_document(doc_id, owner) is None:
            return False
        docs.pop(doc_id)
        return True

    def delete_all(owner):
        ids = [d for d, r in docs.items() if r["user_id"] == owner]
        for d in ids:
            docs.pop(d)
        return ids

    def rename(doc_id, owner, title):
        if get_document(doc_id, owner) is None:
            return False
        docs[doc_id]["title"] = title
        return True

    def create_user(user_id, name, email, password_hash):
        if any(u["email"].lower() == email.lower() for u in users.values()):
            return None
        users[user_id] = {"id": user_id, "name": name, "email": email, "password_hash": password_hash}
        return dict(users[user_id])

    def user_by_email(email):
        return next((dict(u) for u in users.values() if u["email"].lower() == email.lower()), None)

    def claim_device_documents(user_id, device_id):
        n = 0
        for r in docs.values():
            if r["device_id"] == device_id and r["user_id"] is None:
                r["user_id"] = user_id
                n += 1
        return n

    monkeypatch.setattr(store, "create_user", create_user)
    monkeypatch.setattr(store, "user_by_email", user_by_email)
    monkeypatch.setattr(store, "create_session", lambda h, u, d: sessions.__setitem__(h, u))
    monkeypatch.setattr(store, "user_by_session", lambda h: dict(users[sessions[h]]) if h in sessions else None)
    monkeypatch.setattr(store, "delete_session", lambda h: sessions.pop(h, None))
    monkeypatch.setattr(store, "claim_device_documents", claim_device_documents)
    monkeypatch.setattr(store, "create_document", create_document)
    monkeypatch.setattr(store, "get_document", get_document)
    monkeypatch.setattr(store, "list_documents", list_documents)
    monkeypatch.setattr(store, "set_progress", set_progress)
    monkeypatch.setattr(store, "delete_document", delete_document)
    monkeypatch.setattr(store, "delete_all", delete_all)
    monkeypatch.setattr(store, "rename", rename)
    monkeypatch.setattr(store, "save_result", lambda d, s, data: results.__setitem__((d, s), data))
    monkeypatch.setattr(store, "get_result", lambda d, s: results.get((d, s)))
    monkeypatch.setattr(store, "add_chat", lambda d, q, a: chats.append((d, q, a)))
    monkeypatch.setattr(store, "list_unfinished", lambda: [d for d, r in docs.items() if r["status"] in ("queued", "analyzing")])
    monkeypatch.setattr(store, "file_paths", lambda d: files.get(d, []))
    return types.SimpleNamespace(docs=docs, results=results, chats=chats, users=users, sessions=sessions)


@pytest.fixture
def client(fake_db, monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from backend.config import get_settings
    from backend.services import jobs
    settings = get_settings()
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path / "user_documents")
    monkeypatch.setattr(jobs, "submit", lambda doc_id: None)   # no pipeline run: the test sets results itself
    from backend.main import app
    with TestClient(app) as c:
        yield c


def sign_up(client, email="ayesha@example.com", device="device-a", password="correct horse 1"):
    """Headers of a freshly signed-up user, as the app sends them."""
    r = client.post("/api/v1/auth/signup", headers={"X-Device-Id": device},
                    json={"name": "Ayesha", "email": email, "password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Device-Id": device}


@pytest.fixture
def auth(client):
    return sign_up(client)


@pytest.fixture
def signup():
    return sign_up
