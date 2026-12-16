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
    LOG.info("[DEBUG] judge: %d clause(s), provider=%s model=%s, workers=%s", len(clauses), getattr(config, "provider", None),
             getattr(config, "model", None), get_settings().CLAUSE_WORKERS)  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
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
            LOG.info("[DEBUG] judge %s: skipped, only %d characters", c["clause_id"], len(text))  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
            return an.skipped_entry(c["clause_id"], "Too short to judge")
        clause = ClauseInput(c["clause_id"], text, c.get("heading"))
        result = judge_clause(conn(), clause, profile, embedder, config=config)
        for pause in _RATE_LIMIT_PAUSES:
            if not _rate_limited(result.error):
                break
            LOG.info("clause %s rate-limited; trying again in %ss", c["clause_id"], pause)
            time.sleep(pause)
            result = judge_clause(conn(), clause, profile, embedder, config=config)
        LOG.info("[DEBUG] judge %s: overall=%s findings=%d sections=%s best_cosine=%s llm_called=%s cached=%s "
                 "error=%s %sms", c["clause_id"], getattr(result, "overall", None), len(getattr(result, "findings", ())),
                 list(getattr(result, "candidates_shown", ())), getattr(result, "best_cosine", None),
                 getattr(result, "llm_called", None), getattr(result, "cached", None), getattr(result, "error", None),
                 getattr(result, "latency_ms", None))  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
        return an.judge_entry(c["clause_id"], asdict(result))

    try:
        return _in_parallel(clauses, check, progress)
    finally:
        for c in conns:
            c.close()


def _harm(nlp: dict, judged: list[dict], progress) -> dict[str, dict]:
    """Harm check for the clauses the law check left unsettled (see services/harm.py)."""
    client = assistant.llm_client()
    LOG.info("[DEBUG] harm: llm_client=%s", type(client).__name__ if client is not None else None)  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
    out = harm_check.check_clauses(nlp, judged, client, cache_dir=get_settings().DATA_DIR / "harm-cache", progress=progress)
    for cid, h in out.items():
        LOG.info("[DEBUG] harm %s: harmful=%s by=%s reason=%s", cid, h.get("harmful"), h.get("by"), (h.get("reason") or "")[:100])  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
    return out


def _explain(nlp: dict, judged: list[dict], progress, only: set | None = None) -> dict[str, dict]:
    """Plain-language meaning, questions and Urdu for the clauses that need attention. Empty without an LLM."""
    client = assistant.llm_client()
    if client is None:
        LOG.info("[DEBUG] explain: skipped, no LLM configured")  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
        return {}
    by_id = {j["clause_id"]: j for j in judged}
    targets = [c for c in nlp.get("clauses") or [] if by_id.get(c["clause_id"], {}).get("risk") in ("high", "medium")
               and (only is None or c["clause_id"] in only)]
    LOG.info("[DEBUG] explain: %d clause(s) to explain, of %d", len(targets), len(nlp.get("clauses") or []))  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements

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
    LOG.info("[DEBUG] explain: %d of %d explained", sum(1 for r in results if r is not None), len(targets))  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
    return {c["clause_id"]: r for c, r in zip(targets, results) if r is not None}


def run(doc_id: str) -> None:
    row = store.get_document(doc_id)
    if row is None:
        return
    state = {"stage": "ocr", "progress": 0.0}
    started = clock = time.perf_counter()
    timings: dict[str, float] = {}

    def lap(stage: str, reused: bool = False) -> None:
        """Log how long the stage that just finished took (a stage whose saved output was reused costs nothing)."""
        nonlocal clock
        now = time.perf_counter()
        timings[stage] = 0.0 if reused else round(now - clock, 1)
        clock = now
        LOG.info("document %s: %s %s", doc_id, stage, "reused" if reused else f"{timings[stage]}s")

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
        LOG.info("[DEBUG] document %s: started, kind=%s title=%r status=%s", doc_id, row["kind"], row["title"], row["status"])  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements

        ocr = store.get_result(doc_id, "ocr")
        ocr_reused = ocr is not None
        if ocr is None:
            sources = [Path(p) for p, _ in store.file_paths(doc_id)]
            if not sources:
                raise ValueError("No pages were uploaded for this document.")
            LOG.info("[DEBUG] ocr: %d file(s) %s, configured engine=%s (only used for images and scanned pages) language=%s",
                     len(sources), sorted({p.suffix.lower() for p in sources}), settings.OCR_ENGINE, settings.OCR_LANGUAGE)  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
            pdf = prepare_pdf(sources, out_dir)
            # Each page is kept as soon as it is read, so a restart continues from the next page.
            read = (store.get_result(doc_id, OCR_PAGES) or {}).get("pages") or {}

            def page_read(number: int, total: int, page: dict) -> None:
                read[str(number)] = page
                LOG.info("[DEBUG] ocr page %d/%d: method=%s confidence=%s lines=%s chars=%d %ss", number, total,
                         page.get("method"), page.get("confidence"), page.get("line_count"), len(page.get("text") or ""),
                         page.get("processing_time_seconds"))  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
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
        LOG.info("[DEBUG] ocr done: reused=%s pages=%d chars=%d language=%s method(s)=%s", ocr_reused, pages,
                 len(ocr.get("full_text") or ""), ocr.get("language"),
                 sorted({str(pg.get("method")) for pg in ocr.get("pages") or []}))  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
        lap("ocr", ocr_reused)

        nlp = store.get_result(doc_id, "nlp")
        nlp_reused = nlp is not None
        if nlp is None:
            at("nlp", 0.38, page_count=pages)
            nlp = engines.extract(engines.segment(ocr))
            store.save_result(doc_id, "nlp", nlp)
        at("nlp", 0.5, page_count=pages)
        LOG.info("[DEBUG] nlp done: reused=%s clauses=%d entities=%d relations=%d obligations=%d noise_segments=%d",
                 nlp_reused, len(nlp.get("clauses") or []), len(nlp.get("entities") or []),
                 len(nlp.get("relations") or []), len(nlp.get("obligations") or []), len(nlp.get("noise_segments") or []))  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
        lap("nlp", nlp_reused)

        judged = store.get_result(doc_id, "judge")
        judge_reused = judged is not None
        if judged is None:
            at("judge", 0.52, page_count=pages)
            judged = _judge(nlp, row["kind"], between("judge", 0.52, 0.86, pages))
            store.save_result(doc_id, "judge", {"clauses": judged})
        else:
            judged = judged["clauses"]
        at("judge", 0.86, page_count=pages)
        LOG.info("[DEBUG] judge done: reused=%s risks=%s", judge_reused, {r: sum(1 for j in judged if j["risk"] == r) for r in ("high", "medium", "low", "safe", "none")})  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
        lap("judge", judge_reused)

        harmed = store.get_result(doc_id, "harm")
        harm_reused = harmed is not None
        if harmed is None:
            at("harm", 0.86, page_count=pages)
            harmed = {"clauses": _harm(nlp, judged, between("harm", 0.86, 0.9, pages))}
            store.save_result(doc_id, "harm", harmed)
        judged = an.apply_harm(judged, harmed["clauses"])
        at("harm", 0.9, page_count=pages)
        LOG.info("[DEBUG] harm done: reused=%s risks after harm check=%s", harm_reused, {r: sum(1 for j in judged if j["risk"] == r) for r in ("high", "medium", "low", "safe", "none")})  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
        lap("harm", harm_reused)

        explained = store.get_result(doc_id, "explain")
        explain_reused = explained is not None
        if explained is None:
            at("explain", 0.9, page_count=pages)
            explained = _explain(nlp, judged, between("explain", 0.9, 0.98, pages))
            store.save_result(doc_id, "explain", {"clauses": explained})
        else:
            explained = explained["clauses"]

        LOG.info("[DEBUG] explain done: reused=%s explained=%d clause(s)", explain_reused, len(explained))  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
        lap("explain", explain_reused)

        at("analysis", 0.98, page_count=pages)
        result = an.build_analysis(title=row["title"], kind=row["kind"], page_count=pages, nlp=nlp,
                                   judged=judged, explained=explained)
        store.save_result(doc_id, "analysis", result)
        store.set_progress(doc_id, "ready", "done", 1.0, risk=result["risk"], page_count=pages, error=None)
        LOG.info("[DEBUG] analysis done: risk=%s clauses=%d findings=%d", result["risk"], len(result["clauses"]),
                 len(result["findings"]))  # DEBUG-TEMP: remove this line when the user asks to remove the debug statements
        lap("analysis")
        LOG.info("document %s ready: %d clauses, risk %s | total %.1fs | %s", doc_id, len(result["clauses"]),
                 result["risk"], time.perf_counter() - started,
                 " ".join(f"{k}={v}s" for k, v in timings.items()))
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
