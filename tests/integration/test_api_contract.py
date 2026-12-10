"""HTTP contract the mobile app depends on. Runs against the in-memory store from conftest.py."""
import io



from backend.services import analysis as an



def _nlp():
    text = ("The Employee shall forfeit the security deposit, equal to three months' salary, in case of breach "
            "of the terms of service, including resignation without notice.")
    return {
        "doc_id": "d", "lang": "en",
        "clauses": [
            {"clause_id": "C1", "number": "9.2", "heading": "Security Deposit", "text": text,
             "line_ids": ["p1_l4"], "seg_conf": 0.9, "start": 0, "end": len(text)},
            {"clause_id": "C2", "number": "1", "heading": None, "text": "Short line only here.",
             "line_ids": ["p1_l1"], "seg_conf": 0.5, "start": 0, "end": 5},
        ],
        "entities": [{"ent_id": "E1", "clause_id": "C1", "type": "MONEY", "text": "PKR 255,000"}],
        "summary": {"parties": [{"party_id": "P1", "roles": ["employee"], "members": [{"name": "Ayesha"}]}],
                    "blank_fields": [{"field": "return date of deposit", "clause_id": "C1"}]},
    }


def _judged():
    return [
        an.judge_entry("C1", {"overall": "conflicts", "status_message": "x", "candidates_shown": ["act:S74"],
                              "findings": [{"quote": "forfeit the security deposit", "section_key": "act:S74",
                                            "verdict": "conflicts", "explanation": "Forfeiture is limited to the actual loss.",
                                            "quote_verified": True}]}),
        an.skipped_entry("C2", "Too short to judge"),
    ]


def _ready(fake_db, doc_id="doc-1234"):
    fake_db.results[(doc_id, "nlp")] = _nlp()
    fake_db.results[(doc_id, "analysis")] = an.build_analysis(
        title="Employment Letter", kind="employment", page_count=1, nlp=_nlp(), judged=_judged(),
        explained={"C1": {"meaning": "Leaving without notice lets the company keep the deposit up to the loss.",
                          "questions": ["When is the deposit returned?"], "urdu": None}})
    fake_db.docs[doc_id]["status"] = "ready"
    fake_db.docs[doc_id]["risk"] = "high"
    fake_db.docs[doc_id]["page_count"] = 1


def _create(client, headers, doc_id="doc-1234", name="letter.pdf"):
    return client.post("/api/v1/documents", headers=headers,
                       data={"id": doc_id, "title": "Employment Letter", "kind": "employment"},
                       files={"files": (name, io.BytesIO(b"%PDF-1.4 test"), "application/pdf")})


def test_create_returns_202_and_app_fields(client, auth):
    r = _create(client, auth)
    assert r.status_code == 202
    body = r.json()
    assert body["id"] == "doc-1234" and body["status"] == "queued" and body["kind"] == "employment"
    assert set(body) >= {"id", "title", "subtitle", "kind", "date", "pages", "risk", "status", "progress"}


def test_create_rejects_bad_input(client, auth):
    assert _create(client, auth, doc_id="x").status_code == 400          # too short
    assert _create(client, auth, name="letter.exe").status_code == 415   # not an allowed type
    assert _create(client, {**auth, "X-Device-Id": "bad id!"}).status_code == 400


def test_duplicate_id_is_conflict(client, auth):
    _create(client, auth)
    assert _create(client, auth).status_code == 409


def test_documents_are_scoped_to_the_user(client, fake_db, auth, signup):
    _create(client, auth)
    assert client.get("/api/v1/documents", headers=auth).json()[0]["id"] == "doc-1234"
    other = signup(client, email="bilal@example.com", device="device-a")   # same phone, another account
    assert client.get("/api/v1/documents", headers=other).json() == []
    assert client.get("/api/v1/documents/doc-1234", headers=other).status_code == 404


def test_documents_need_a_login(client):
    assert client.get("/api/v1/documents").status_code == 401
    assert client.get("/api/v1/documents", headers={"Authorization": "Bearer made-up"}).status_code == 401
    assert client.get("/api/v1/documents", headers={"X-Device-Id": "device-a"}).status_code == 401


def test_analysis_shape_matches_mobile_models(client, fake_db, auth):
    _create(client, auth)
    _ready(fake_db)
    a = client.get("/api/v1/documents/doc-1234/analysis", headers=auth).json()
    assert set(a) >= {"summary", "missingTitle", "missingNote", "confidence", "clauses", "findings"}
    assert "pages" not in a
    clause = a["clauses"][0]
    assert set(clause) >= {"number", "ref", "title", "summary", "risk", "original", "page", "atStake",
                           "meaning", "questions", "source", "sourceVerified", "urdu"}
    assert clause["ref"] == "9.2" and clause["risk"] == "high" and clause["atStake"] == "PKR 255,000"
    assert clause["sourceVerified"] is True
    assert any(f["missing"] for f in a["findings"])
    assert a["subtitle"].startswith("Employment letter")


def test_pages_endpoint(client, fake_db, auth):
    _create(client, auth)
    _ready(fake_db)
    assert client.get("/api/v1/documents/doc-1234/pages", headers=auth).json() == {"count": 1}
    paras = client.get("/api/v1/documents/doc-1234/pages/1", headers=auth).json()
    assert paras and set(paras[0]) >= {"number", "heading", "text", "simple", "risk"}
    assert client.get("/api/v1/documents/doc-1234/pages/0", headers=auth).status_code == 400


def test_analysis_not_ready_is_409(client, auth):
    _create(client, auth)
    assert client.get("/api/v1/documents/doc-1234/analysis", headers=auth).status_code == 409


def test_status_and_failed_retry(client, fake_db, auth):
    _create(client, auth)
    fake_db.docs["doc-1234"].update(status="failed", stage="ocr", error="ocr: no text")
    s = client.get("/api/v1/documents/doc-1234/status", headers=auth).json()
    assert s["status"] == "failed" and s["error"] == "ocr: no text"
    assert client.get("/api/v1/documents/doc-1234/analysis", headers=auth).status_code == 422
    assert client.post("/api/v1/documents/doc-1234/retry", headers=auth).status_code == 202
    assert client.post("/api/v1/documents/doc-1234/retry", headers=auth).status_code == 409


def test_ask_without_llm_returns_clause_not_invented_answer(client, fake_db, auth):
    _create(client, auth)
    _ready(fake_db)
    a = client.post("/api/v1/documents/doc-1234/ask", headers=auth,
                    json={"question": "Can the company keep my deposit?"}).json()
    assert set(a) >= {"headline", "body", "citations", "quoteRef", "quote", "followUps"}
    assert a["citations"][0]["verified"] is True
    assert "not set up" in a["body"]


def test_quiz_without_llm_is_empty_list(client, fake_db, auth):
    _create(client, auth)
    _ready(fake_db)
    assert client.get("/api/v1/documents/doc-1234/quiz", headers=auth).json() == []


def test_rename_and_delete(client, fake_db, auth):
    _create(client, auth)
    r = client.patch("/api/v1/documents/doc-1234", headers=auth, json={"title": "Offer"})
    assert r.json()["title"] == "Offer"
    assert client.delete("/api/v1/documents/doc-1234", headers=auth).status_code == 204
    assert client.get("/api/v1/documents/doc-1234", headers=auth).status_code == 404


def test_health_and_ocr_routes_still_mounted(client, auth):
    assert client.get("/health").status_code == 200
    assert client.get("/api/v1/documents", headers=auth).status_code == 200
