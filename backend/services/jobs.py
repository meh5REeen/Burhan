"""Background queue. One document runs at a time: OCR and the models use most of the CPU or GPU."""
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from backend.services import pipeline, store

LOG = logging.getLogger("burhan.jobs")
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="burhan-pipeline")
_lock = threading.Lock()
_pending: set[str] = set()


def submit(doc_id: str) -> None:
    with _lock:
        if doc_id in _pending:
            return
        _pending.add(doc_id)
    _executor.submit(_run, doc_id)


def _run(doc_id: str) -> None:
    try:
        pipeline.run(doc_id)
    except Exception:  # pipeline.run records its own failures; this only guards the worker thread
        LOG.exception("unexpected error in job %s", doc_id)
    finally:
        with _lock:
            _pending.discard(doc_id)


def resume_unfinished() -> list[str]:
    """Called at startup: documents interrupted by a restart run again; finished stages are reused."""
    ids = store.list_unfinished()
    for doc_id in ids:
        submit(doc_id)
    return ids
