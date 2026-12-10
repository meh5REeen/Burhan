"""The document pipeline: OCR -> segmentation -> NER -> RAG judge -> harm check -> explanation -> analysis.

Each stage stores its output in user_document_results. A retry skips stages that already have output,
so a failure late in the pipeline never repeats OCR. Progress is written to the database as it goes.
"""
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from typing import Optional

from backend.config import get_settings
from backend.services import analysis as an
from backend.services import assistant, engines, harm as harm_check, store

LOG = logging.getLogger("burhan.pipeline")
_ERROR_CHARS = 300


def prepare_pdf(sources: list[Path], out_dir: Path) -> Path:
    """One PDF for the OCR stage. A single PDF or DOCX is passed through; images and several files are merged in order."""
    import pymupdf
    if len(sources) == 1 and sources[0].suffix.lower() in (".pdf", ".docx"):
        return sources[0]
    if any(p.suffix.lower() == ".docx" for p in sources):
        raise ValueError("A Word file must be uploaded on its own, not with other pages.")
    out = pymupdf.open()
    for path in sources:
        if path.suffix.lower() == ".pdf":
            with pymupdf.open(path) as src:
                out.insert_pdf(src)
        else:
            with pymupdf.open(path) as img:
                with pymupdf.open(stream=img.convert_to_pdf(), filetype="pdf") as page_pdf:
                    out.insert_pdf(page_pdf)
    target = out_dir / "combined.pdf"
    out.save(target)
    out.close()
    return target


# A clause whose LLM call was rate-limited is tried again after these pauses (seconds); parallel checks reach the
# provider's per-minute limit sooner, and a rate limit must never turn into a weaker result.
_RATE_LIMIT_PAUSES = (20, 40, 60)


def _rate_limited(error) -> bool:
    return bool(error) and str(error).startswith("rate_limit")


def _in_parallel(items: list, work, progress) -> list:
    """work(item) for every item, CLAUSE_WORKERS at a time. Results come back in the order of `items`, whatever order
    they finish in, so the outcome is the same as running them one by one."""
    workers = max(1, get_settings().CLAUSE_WORKERS)
    done = [0]
    lock = threading.Lock()

    def one(item):
        result = work(item)
        with lock:
            done[0] += 1
            progress(done[0] / max(1, len(items)))
        return result

    if workers == 1 or len(items) <= 1:
        return [one(item) for item in items]
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="burhan-clause") as pool:
        return list(pool.map(one, items))


class _OneAtATime:
    """The embedding model already uses every core: parallel clause checks take turns on it instead of fighting."""

    def __init__(self, embedder):
        self._embedder = embedder
        self._lock = threading.Lock()

    def encode(self, *args, **kwargs):
        with self._lock:
            return self._embedder.encode(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._embedder, name)


def _judge(nlp: dict, kind: str, progress) -> list[dict]:
    from backend.database.postgresql import connect
    from backend.modules.legal_intelligence.compliance.config import JudgeConfig
    from backend.modules.legal_intelligence.compliance.judge import judge_clause
    from backend.modules.legal_intelligence.compliance.types import ClauseInput, ContractProfile

    config = JudgeConfig.from_env()
    embedder = _OneAtATime(engines.get_embedder())
    parties = an.party_names(nlp.get("summary") or {})
    profile = ContractProfile(contract_type=kind, parties=tuple(parties[:6]), jurisdiction="Pakistan")
    clauses = nlp.get("clauses") or []
    local = threading.local()   # one database connection per worker thread
    conns, conns_lock = [], threading.Lock()

    def conn():
        if getattr(local, "conn", None) is None:
            local.conn = connect()
            with conns_lock:
                conns.append(local.conn)
        return local.conn

    def check(c: dict) -> dict:
        text = (c.get("text") or "").strip()
        if len(text) < an.MIN_CLAUSE_CHARS:
            return an.skipped_entry(c["clause_id"], "Too short to judge")
        clause = ClauseInput(c["clause_id"], text, c.get("heading"))
        result = judge_clause(conn(), clause, profile, embedder, config=config)
        for pause in _RATE_LIMIT_PAUSES:
            if not _rate_limited(result.error):
                break
            LOG.info("clause %s rate-limited; trying again in %ss", c["clause_id"], pause)
            time.sleep(pause)
            result = judge_clause(conn(), clause, profile, embedder, config=config)
        return an.judge_entry(c["clause_id"], asdict(result))

    try:
        return _in_parallel(clauses, check, progress)
    finally:
        for c in conns:
            c.close()


def _harm(nlp: dict, judged: list[dict], progress) -> dict[str, dict]:
    """Harm check for the clauses the law check left unsettled (see services/harm.py)."""
    return harm_check.check_clauses(nlp, judged, assistant.llm_client(),
                                    cache_dir=get_settings().DATA_DIR / "harm-cache", progress=progress)


def _explain(nlp: dict, judged: list[dict], progress, only: set | None = None) -> dict[str, dict]:
    """Plain-language meaning, questions and Urdu for the clauses that need attention. Empty without an LLM."""
    client = assistant.llm_client()
    if client is None:
        return {}
    by_id = {j["clause_id"]: j for j in judged}
    targets = [c for c in nlp.get("clauses") or [] if by_id.get(c["clause_id"], {}).get("risk") in ("high", "medium")
               and (only is None or c["clause_id"] in only)]

    def explain(c: dict):
        j = by_id[c["clause_id"]]
        notes = list(j["findings"])
        if (j.get("harm") or {}).get("reason"):
            notes.append({"explanation": j["harm"]["reason"]})
        for pause in (*_RATE_LIMIT_PAUSES, None):
            try:
                return assistant.explain_clause(client, c["text"], c.get("heading"), notes, want_urdu=j["risk"] == "high")
            except Exception as exc:  # one bad clause must not stop the document
                if pause is not None and _rate_limited(getattr(exc, "kind", "")):
                    LOG.info("explain for %s rate-limited; trying again in %ss", c["clause_id"], pause)
                    time.sleep(pause)
                    continue
                LOG.warning("explain failed for %s: %s", c["clause_id"], exc)
                return None

    results = _in_parallel(targets, explain, progress)
    return {c["clause_id"]: r for c, r in zip(targets, results) if r is not None}


def run(doc_id: str) -> None:
    row = store.get_document(doc_id)
    if row is None:
        return
    state = {"stage": "ocr", "progress": 0.0}

    def at(stage: str, progress: float, **kw) -> None:
        state.update(stage=stage, progress=progress)
        store.set_progress(doc_id, "analyzing", stage, progress, **kw)

    def between(stage: str, start: float, end: float, page_count=None):
        """Progress inside a long stage, written to the database so the app's bar moves while it runs."""
        def report(fraction: float) -> None:
            at(stage, round(start + (end - start) * min(1.0, max(0.0, fraction)), 4), page_count=page_count)
        return report

    try:
        settings = get_settings()
        out_dir = settings.DATA_DIR / doc_id
        out_dir.mkdir(parents=True, exist_ok=True)
        at("ocr", 0.02)

        ocr = store.get_result(doc_id, "ocr")
        if ocr is None:
            sources = [Path(p) for p, _ in store.file_paths(doc_id)]
            if not sources:
                raise ValueError("No pages were uploaded for this document.")
            pdf = prepare_pdf(sources, out_dir)
            # Each page is kept as soon as it is read, so a restart continues from the next page.
            read = (store.get_result(doc_id, OCR_PAGES) or {}).get("pages") or {}

            def page_read(number: int, total: int, page: dict) -> None:
                read[str(number)] = page
                store.save_result(doc_id, OCR_PAGES, {"pages": read})
                at("ocr", round(0.02 + 0.33 * number / max(1, total), 4), page_count=total)

            ocr = engines.run_ocr(pdf, settings.OCR_ENGINE, settings.OCR_LANGUAGE, known_pages=read, on_page=page_read)
            ocr["doc_id"] = doc_id
            store.save_result(doc_id, "ocr", ocr)
            store.clear_results(doc_id, (OCR_PAGES,))
        if not (ocr.get("full_text") or "").strip():
            raise ValueError("No text could be read from the document. Try a clearer, well-lit photo or a text PDF.")
        pages = int(ocr.get("page_count") or len(ocr.get("pages") or []))
        at("ocr", 0.35, page_count=pages)

        nlp = store.get_result(doc_id, "nlp")
        if nlp is None:
            at("nlp", 0.38, page_count=pages)
            nlp = engines.extract(engines.segment(ocr))
            store.save_result(doc_id, "nlp", nlp)
        at("nlp", 0.5, page_count=pages)

        judged = store.get_result(doc_id, "judge")
        if judged is None:
            at("judge", 0.52, page_count=pages)
            judged = _judge(nlp, row["kind"], between("judge", 0.52, 0.86, pages))
            store.save_result(doc_id, "judge", {"clauses": judged})
        else:
            judged = judged["clauses"]
        at("judge", 0.86, page_count=pages)

        harmed = store.get_result(doc_id, "harm")
        if harmed is None:
            at("harm", 0.86, page_count=pages)
            harmed = {"clauses": _harm(nlp, judged, between("harm", 0.86, 0.9, pages))}
            store.save_result(doc_id, "harm", harmed)
        judged = an.apply_harm(judged, harmed["clauses"])
        at("harm", 0.9, page_count=pages)

        explained = store.get_result(doc_id, "explain")
        if explained is None:
            at("explain", 0.9, page_count=pages)
            explained = _explain(nlp, judged, between("explain", 0.9, 0.98, pages))
            store.save_result(doc_id, "explain", {"clauses": explained})
        else:
            explained = explained["clauses"]

        at("analysis", 0.98, page_count=pages)
        result = an.build_analysis(title=row["title"], kind=row["kind"], page_count=pages, nlp=nlp,
                                   judged=judged, explained=explained)
        store.save_result(doc_id, "analysis", result)
        store.set_progress(doc_id, "ready", "done", 1.0, risk=result["risk"], page_count=pages, error=None)
        LOG.info("document %s ready: %d clauses, risk %s", doc_id, len(result["clauses"]), result["risk"])
    except Exception as exc:
        LOG.exception("document %s failed at %s", doc_id, state["stage"])
        message = re.sub(r"\s+", " ", str(exc) or type(exc).__name__).strip()[:_ERROR_CHARS]
        store.set_progress(doc_id, "failed", state["stage"], state["progress"],
                           error=f"{state['stage']}: {message}")


AFTER_OCR = ("nlp", "judge", "harm", "explain", "analysis")
OCR_PAGES = "ocr_pages"   # pages read so far, while the OCR stage runs (removed when it finishes)


def _spans(nlp: dict) -> list[tuple[int, int]]:
    return [(c["start"], c["end"]) for c in nlp.get("clauses") or []]


def resegment(doc_id: str, force: bool = False) -> Optional[str]:
    """Split a finished document into clauses again with the current segmenter, keeping its OCR.
    Clause ids follow the split, so when the clauses change every later stage runs again.
    Returns "unchanged", the new document risk, "failed: ..." or None when the document was skipped."""
    row = store.get_document(doc_id)
    ocr, nlp = store.get_result(doc_id, "ocr"), store.get_result(doc_id, "nlp")
    if row is None or ocr is None or nlp is None or row.get("status") != "ready":
        return None
    if not force and _spans(engines.segment(ocr)) == _spans(nlp):
        return "unchanged"
    store.clear_results(doc_id, AFTER_OCR)
    run(doc_id)
    row = store.get_document(doc_id) or {}
    return row.get("risk") if row.get("status") == "ready" else f"failed: {row.get('error')}"


def recheck_risk(doc_id: str) -> Optional[str]:
    """Run the harm check on a finished document and rebuild its analysis, without OCR or the law check again.
    Clauses that become medium get a plain-language explanation. Returns the new document risk, or None if skipped."""
    row = store.get_document(doc_id)
    nlp, judged = store.get_result(doc_id, "nlp"), store.get_result(doc_id, "judge")
    if row is None or nlp is None or judged is None or row.get("status") != "ready":
        return None
    judged = judged["clauses"]
    harmed = {"clauses": _harm(nlp, judged, lambda f: None)}
    store.save_result(doc_id, "harm", harmed)
    judged = an.apply_harm(judged, harmed["clauses"])
    explained = (store.get_result(doc_id, "explain") or {}).get("clauses") or {}
    missing = {j["clause_id"] for j in judged if j["risk"] in ("high", "medium") and j["clause_id"] not in explained}
    if missing:
        explained = {**explained, **_explain(nlp, judged, lambda f: None, only=missing)}
        store.save_result(doc_id, "explain", {"clauses": explained})
    analysis = store.get_result(doc_id, "analysis") or {}
    pages = int(analysis.get("pageCount") or row.get("page_count") or 1)
    result = an.build_analysis(title=row["title"], kind=row["kind"], page_count=pages, nlp=nlp,
                               judged=judged, explained=explained)
    store.save_result(doc_id, "analysis", result)
    store.set_progress(doc_id, "ready", "done", 1.0, risk=result["risk"], page_count=pages, error=None)
    return result["risk"]
