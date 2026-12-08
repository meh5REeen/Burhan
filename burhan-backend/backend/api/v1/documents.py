"""Document endpoints used by the Burhan mobile app. Field names match the app's Dart models."""
import logging
import re
import shutil


from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from backend.api.dependencies import device_id, max_upload_bytes, owner_id
from backend.config import get_settings
from backend.services import analysis as an
from backend.services import assistant, engines, jobs, store

LOG = logging.getLogger("burhan.api")
router = APIRouter(prefix="/api/v1/documents", tags=["Documents"])

ALLOWED_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".docx"}
KINDS = {"employment", "nda", "tenancy", "sale", "service", "agreement", "other"}
ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")


class AskBody(BaseModel):
    question: str = Field(min_length=2, max_length=500)


class RenameBody(BaseModel):
    title: str = Field(min_length=1, max_length=120)


def _owned(doc_id: str, owner: str) -> dict:
    row = store.get_document(doc_id, owner)
    if row is None:
        raise HTTPException(404, "Document not found.")
    return row


def _ready_analysis(doc_id: str, owner: str) -> dict:
    row = _owned(doc_id, owner)
    if row["status"] == "failed":
        raise HTTPException(422, row["error"] or "Analysis failed.")
    if row["status"] != "ready":
        raise HTTPException(409, "The document is still being analysed.")
    analysis = store.get_result(doc_id, "analysis")
    if analysis is None:
        raise HTTPException(500, "The analysis is missing. Use retry.")
    return analysis


@router.post("", status_code=202, summary="Upload pages and start the analysis")
async def create_document(
    id: str = Form(..., description="Client-chosen id (letters, digits, - or _; 4-64 characters)"),
    title: str = Form(..., max_length=120),
    kind: str = Form("other"),
    files: list[UploadFile] = File(..., description="Pages in order: PDF, PNG, JPG, TIFF or one DOCX"),
    owner: str = Depends(owner_id),
    device: str = Depends(device_id),
):
    settings = get_settings()
    if not ID_RE.match(id):
        raise HTTPException(400, "Invalid document id.")
    if kind not in KINDS:
        raise HTTPException(400, f"kind must be one of: {', '.join(sorted(KINDS))}.")
    title = title.strip()
    if not title:
        raise HTTPException(400, "A title is required.")
    if not files or len(files) > settings.MAX_FILES_PER_DOCUMENT:
        raise HTTPException(400, f"Upload between 1 and {settings.MAX_FILES_PER_DOCUMENT} files.")
    if store.get_document(id) is not None:
        raise HTTPException(409, "A document with this id already exists.")

    src_dir = settings.DATA_DIR / id / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    saved: list[tuple[str, str]] = []
    try:
        limit = max_upload_bytes()
        for position, upload in enumerate(files, start=1):
            name = upload.filename or f"page{position}"
            ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
            if ext not in ALLOWED_EXT:
                raise HTTPException(415, f"Unsupported file '{name}'. Allowed: {', '.join(sorted(ALLOWED_EXT))}.")
            path = src_dir / f"{position:03d}{ext}"
            written = 0
            with path.open("wb") as fh:
                while chunk := await upload.read(1024 * 1024):
                    written += len(chunk)
                    if written > limit:
                        raise HTTPException(413, f"'{name}' is larger than {settings.MAX_UPLOAD_MB} MB.")
                    fh.write(chunk)
            saved.append((str(path), name))
        store.create_document(id, owner, title, kind, "", saved, device_id=device)
    except HTTPException:
        shutil.rmtree(settings.DATA_DIR / id, ignore_errors=True)
        raise
    jobs.submit(id)
    return store.document_json(store.get_document(id))


@router.get("", summary="Documents of the logged-in user, newest first")
def list_documents(owner: str = Depends(owner_id)):
    return [store.document_json(r) for r in store.list_documents(owner)]


@router.get("/{doc_id}", summary="One document (status and progress)")
def get_document(doc_id: str, owner: str = Depends(owner_id)):
    return store.document_json(_owned(doc_id, owner))


@router.get("/{doc_id}/status", summary="Progress of the analysis (the app polls this)")
def document_status(doc_id: str, owner: str = Depends(owner_id)):
    row = store.document_json(_owned(doc_id, owner))
    return {k: row[k] for k in ("id", "status", "stage", "progress", "risk", "pages", "error")}


@router.get("/{doc_id}/analysis", summary="Full analysis of a ready document")
def get_analysis(doc_id: str, owner: str = Depends(owner_id)):
    analysis = dict(_ready_analysis(doc_id, owner))
    analysis.pop("pages", None)  # served per page by /pages/{n}
    return analysis


@router.get("/{doc_id}/pages", summary="Number of pages")
def page_count(doc_id: str, owner: str = Depends(owner_id)):
    return {"count": _owned(doc_id, owner)["page_count"]}


@router.get("/{doc_id}/pages/{number}", summary="Paragraphs of one page, with plain-language text")
def page_paragraphs(doc_id: str, number: int, owner: str = Depends(owner_id)):
    if number < 1:
        raise HTTPException(400, "Pages start at 1.")
    analysis = _ready_analysis(doc_id, owner)
    return analysis.get("pages", {}).get(str(number), [])


_WORD = re.compile(r"[a-z0-9]{3,}")


def _lexical_scores(question: str, texts: list[str]) -> list[float]:
    """Fallback when the embedding model is not available: share of the question's words found in each clause."""
    words = set(_WORD.findall(question.lower()))
    return [len(words & set(_WORD.findall(t.lower()))) / max(1, len(words)) for t in texts]


def _clause_hits(nlp: dict, question: str, embedder) -> list[dict]:
    # Same numbering as the analysis: the printed number, else the clause's position in the document.
    position = {c["clause_id"]: i for i, c in enumerate(nlp.get("clauses") or [], start=1)}
    clauses = [c for c in nlp.get("clauses") or [] if len((c.get("text") or "").strip()) >= an.MIN_CLAUSE_CHARS]
    if not clauses:
        return []
    texts = [c["text"] for c in clauses]
    try:
        import numpy as np
        q = embedder.encode([question])[0]
        scores = [float(x) for x in np.asarray(embedder.encode(texts)) @ np.asarray(q)]
    except Exception as exc:  # no embedding model on this machine: rank by shared words instead
        LOG.warning("embedding unavailable for clause ranking, using word overlap: %s", exc)
        scores = _lexical_scores(question, texts)
    ranked = sorted(range(len(clauses)), key=lambda i: -scores[i])[:3]
    hits = []
    for i in ranked:
        c = clauses[i]
        hits.append({"label": f"Clause {c.get('number') or position.get(c['clause_id'], i + 1)}", "text": c["text"]})
    return hits


def _law_hits(question: str, embedder) -> list[dict]:
    from backend.database.postgresql import connect
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import search
    try:
        conn = connect()
    except Exception:
        return []  # the law corpus is optional at answer time; the clause answer still works
    try:
        rows = search(conn, question, embedder=embedder, limit=3)
    except Exception as exc:
        LOG.warning("law search failed: %s", exc)
        return []
    finally:
        conn.close()
    hits = []
    for r in rows[:3]:
        text = r.get("text_verbatim") or ""
        if not text.strip():
            continue
        label = f"{r.get('act_title') or 'Act'}, section {r.get('section_no') or '?'}"
        hits.append({"label": label, "text": text})
    return hits


def _answer(doc_id: str, question: str, nlp: dict) -> dict:
    try:
        embedder = engines.get_embedder()
    except Exception as exc:
        LOG.warning("embedder not loaded: %s", exc)
        embedder = None
    clause_hits = _clause_hits(nlp, question, embedder)
    client = assistant.llm_client()
    if client is None:
        return assistant.fallback_answer(question, clause_hits)
    law_hits = _law_hits(question, embedder)
    return assistant.answer_question(client, question, clause_hits, law_hits)


@router.post("/{doc_id}/ask", summary="Ask a question about this document")
async def ask(doc_id: str, body: AskBody, owner: str = Depends(owner_id)):
    _ready_analysis(doc_id, owner)
    nlp = store.get_result(doc_id, "nlp") or {}
    answer = await run_in_threadpool(_answer, doc_id, body.question.strip(), nlp)
    store.add_chat(doc_id, body.question.strip(), answer)
    return answer


def _quiz(doc_id: str, analysis: dict) -> list[dict]:
    client = assistant.llm_client()
    if client is None:
        return []
    # "ref" is shown to the user under each answer, so give the readable clause number, not the internal id.
    clauses = [{"ref": f"Clause {c['number']}", "text": c["original"]} for c in analysis.get("clauses", [])
               if len(c.get("original", "").strip()) >= an.MIN_CLAUSE_CHARS]
    return assistant.make_quiz(client, clauses)


@router.get("/{doc_id}/quiz", summary="Multiple-choice questions about this document")
async def quiz(doc_id: str, owner: str = Depends(owner_id)):
    analysis = _ready_analysis(doc_id, owner)
    stored = store.get_result(doc_id, "quiz")
    if stored is not None:
        return stored["questions"]
    questions = await run_in_threadpool(_quiz, doc_id, analysis)
    if questions:  # only real questions are cached; an empty list is retried next time (LLM may be set up later)
        store.save_result(doc_id, "quiz", {"questions": questions})
    return questions


@router.patch("/{doc_id}", summary="Rename a document")
def rename(doc_id: str, body: RenameBody, owner: str = Depends(owner_id)):
    _owned(doc_id, owner)
    store.rename(doc_id, owner, body.title.strip())
    return store.document_json(_owned(doc_id, owner))


@router.post("/{doc_id}/retry", status_code=202, summary="Run a failed analysis again")
def retry(doc_id: str, owner: str = Depends(owner_id)):
    row = _owned(doc_id, owner)
    if row["status"] != "failed":
        raise HTTPException(409, "Only a failed analysis can be retried.")
    store.set_progress(doc_id, "queued", "queued", 0.0, error=None)
    jobs.submit(doc_id)
    return store.document_json(store.get_document(doc_id))


@router.delete("/{doc_id}", status_code=204, summary="Delete a document and its files")
def delete_one(doc_id: str, owner: str = Depends(owner_id)):
    if not store.delete_document(doc_id, owner):
        raise HTTPException(404, "Document not found.")
    shutil.rmtree(get_settings().DATA_DIR / doc_id, ignore_errors=True)
    return Response(status_code=204)


@router.delete("", status_code=204, summary="Delete all documents of the logged-in user")
def delete_all(owner: str = Depends(owner_id)):
    for doc_id in store.delete_all(owner):
        shutil.rmtree(get_settings().DATA_DIR / doc_id, ignore_errors=True)
    return Response(status_code=204)
