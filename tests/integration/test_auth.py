"""Sign up, log in, log out, and the rules around them. Runs against the in-memory store from conftest.py."""
from backend.services import auth as auth_service

ME = "/api/v1/auth/me"


def _body(**kw):
    return {"name": "Ayesha Khan", "email": "ayesha@example.com", "password": "correct horse 1", **kw}


def test_sign_up_returns_a_token_that_works(client):
    r = client.post("/api/v1/auth/signup", json=_body())
    assert r.status_code == 201
    body = r.json()
    assert body["user"] == {"id": body["user"]["id"], "name": "Ayesha Khan", "email": "ayesha@example.com"}
    me = client.get(ME, headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200 and me.json()["email"] == "ayesha@example.com"


def test_password_is_never_stored_or_returned(client, fake_db):
    r = client.post("/api/v1/auth/signup", json=_body())
    stored = next(iter(fake_db.users.values()))["password_hash"]
    assert "correct horse 1" not in stored and stored.startswith("scrypt$")
    assert "password" not in r.text.lower().replace('"password"', "")
    assert r.json()["token"] not in fake_db.sessions            # only a hash of the token is kept


def test_sign_up_checks_its_input(client):
    assert client.post("/api/v1/auth/signup", json=_body(name=" ")).status_code == 400
    assert client.post("/api/v1/auth/signup", json=_body(email="not-an-email")).status_code == 400
    r = client.post("/api/v1/auth/signup", json=_body(password="short"))
    assert r.status_code == 400 and "8 characters" in r.json()["detail"]


def test_email_can_only_be_used_once_whatever_the_case(client):
    assert client.post("/api/v1/auth/signup", json=_body()).status_code == 201
    r = client.post("/api/v1/auth/signup", json=_body(email="Ayesha@Example.com"))
    assert r.status_code == 409


def test_log_in_and_wrong_password(client):
    client.post("/api/v1/auth/signup", json=_body())
    ok = client.post("/api/v1/auth/login", json={"email": "AYESHA@example.com", "password": "correct horse 1"})
    assert ok.status_code == 200 and ok.json()["token"]
    bad = client.post("/api/v1/auth/login", json={"email": "ayesha@example.com", "password": "wrong password"})
    unknown = client.post("/api/v1/auth/login", json={"email": "nobody@example.com", "password": "correct horse 1"})
    assert bad.status_code == unknown.status_code == 401
    assert bad.json()["detail"] == unknown.json()["detail"]       # never reveals which emails exist


def test_log_out_ends_the_session(client, auth):
    assert client.get(ME, headers=auth).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=auth).status_code == 204
    assert client.get(ME, headers=auth).status_code == 401


def test_documents_made_on_the_phone_before_logging_in_move_to_the_account(client, fake_db, signup):
    from datetime import datetime, timezone
    fake_db.docs["old-doc-1"] = {"id": "old-doc-1", "user_id": None, "device_id": "phone-1", "title": "Old",
                                 "kind": "other", "subtitle": "", "status": "ready", "stage": "done", "progress": 1.0,
                                 "risk": "none", "page_count": 1, "error": None,
                                 "created_at": datetime.now(timezone.utc)}
    headers = signup(client, device="phone-1")
    assert [d["id"] for d in client.get("/api/v1/documents", headers=headers).json()] == ["old-doc-1"]


def test_too_many_wrong_passwords_are_slowed_down(client, monkeypatch):
    from backend.api.v1 import auth as auth_api
    monkeypatch.setattr(auth_api, "_MAX_FAILS", 3)
    monkeypatch.setattr(auth_api, "_fails", type(auth_api._fails)(auth_api._fails.default_factory))
    client.post("/api/v1/auth/signup", json=_body())
    for _ in range(3):
        assert client.post("/api/v1/auth/login", json={"email": "ayesha@example.com", "password": "nope nope"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "ayesha@example.com", "password": "correct horse 1"}).status_code == 429


def test_password_hash_round_trip():
    h = auth_service.hash_password("s3cret pass")
    assert auth_service.verify_password("s3cret pass", h)
    assert not auth_service.verify_password("s3cret pasS", h)
    assert not auth_service.verify_password("x", "garbage")


def test_ocr_extract_needs_a_login(client, auth):
    """Reading text out of a file costs CPU, GPU and possibly the server's Gemini key: logged-in users only."""
    pdf = {"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}
    assert client.post("/api/v1/documents/extract", files=pdf).status_code == 401
    bad = {"Authorization": "Bearer not-a-real-token"}
    assert client.post("/api/v1/documents/extract", files=pdf, headers=bad).status_code == 401
    assert client.post("/api/v1/documents/extract", files=pdf, headers=auth).status_code == 200
    # The engine status check stays open.
    assert client.get("/api/v1/documents/health").status_code == 200
