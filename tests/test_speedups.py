"""The speed-ups must not change results: parallel clause checks keep clause order, a rate-limited clause is tried
again instead of becoming a weaker result, OCR keeps finished pages, and the law searches are unchanged."""
import threading
import time
from types import SimpleNamespace

import pymupdf

from backend.services import engines, pipeline


def test_parallel_results_keep_clause_order(monkeypatch):
    monkeypatch.setattr(pipeline, "get_settings", lambda: SimpleNamespace(CLAUSE_WORKERS=3))
    seen, lock = [], threading.Lock()

    def slow_first(n):
        time.sleep(0.05 if n == 0 else 0.0)   # the first item finishes last
        return n * 10

    def progress(f):
        with lock:
            seen.append(f)

    assert pipeline._in_parallel(list(range(6)), slow_first, progress) == [0, 10, 20, 30, 40, 50]
    assert sorted(seen) == seen and seen[-1] == 1.0 and len(seen) == 6


def test_one_worker_runs_in_order(monkeypatch):
    monkeypatch.setattr(pipeline, "get_settings", lambda: SimpleNamespace(CLAUSE_WORKERS=1))
    order = []
    assert pipeline._in_parallel([1, 2, 3], lambda n: order.append(n) or n, lambda f: None) == [1, 2, 3]
    assert order == [1, 2, 3]


def _fake_judge_setup(monkeypatch, answers):
    """_judge with the database, embedder and judge replaced; `answers` is the error of each successive call."""
    from backend.database import postgresql
    from backend.modules.legal_intelligence.compliance import config as judge_config
    from backend.modules.legal_intelligence.compliance import judge

    calls = []

    def fake_judge_clause(conn, clause, profile, embedder, config=None):
        calls.append(clause.clause_id)
        error = answers[len(calls) - 1] if len(calls) <= len(answers) else None
        return SimpleNamespace(clause_id=clause.clause_id, error=error)

    monkeypatch.setattr(judge, "judge_clause", fake_judge_clause)
    monkeypatch.setattr(postgresql, "connect", lambda: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(judge_config.JudgeConfig, "from_env", staticmethod(lambda **kw: None))
    monkeypatch.setattr(engines, "get_embedder", lambda: SimpleNamespace(encode=lambda t: t))
    monkeypatch.setattr(pipeline, "asdict", lambda r: {"error": r.error})
    monkeypatch.setattr(pipeline.an, "judge_entry", lambda cid, d: {"clause_id": cid, "error": d["error"]})
    monkeypatch.setattr(pipeline.time, "sleep", lambda s: None)
    monkeypatch.setattr(pipeline, "get_settings", lambda: SimpleNamespace(CLAUSE_WORKERS=1))
    return calls


def test_rate_limited_clause_is_tried_again(monkeypatch):
    calls = _fake_judge_setup(monkeypatch, ["rate_limit: Groq rate limit persisted after one retry", None])
    nlp = {"clauses": [{"clause_id": "C1", "text": "The employer may end the job without notice at any time."}]}
    out = pipeline._judge(nlp, "employment", lambda f: None)
    assert calls == ["C1", "C1"]
    assert out == [{"clause_id": "C1", "error": None}]


def test_other_failures_are_not_retried(monkeypatch):
    calls = _fake_judge_setup(monkeypatch, ["timeout: the model call timed out"])
    nlp = {"clauses": [{"clause_id": "C1", "text": "The employer may end the job without notice at any time."}]}
    out = pipeline._judge(nlp, "employment", lambda f: None)
    assert calls == ["C1"] and out[0]["error"].startswith("timeout")


def _pdf(tmp_path, texts):
    doc = pymupdf.open()
    for t in texts:
        doc.new_page().insert_text((72, 72), t)
    path = tmp_path / "doc.pdf"
    doc.save(path)
    return path


def test_ocr_keeps_finished_pages_and_reports_each_page(tmp_path):
    path = _pdf(tmp_path, ["This agreement is made at Karachi between the parties named below.",
                           "The employee shall receive the salary on the first day of every month."])
    first = engines.run_ocr(path, "tesseract", "auto")
    page_one = first["pages"][0]
    reported = []
    again = engines.run_ocr(path, "tesseract", "auto", known_pages={"1": {**page_one, "text": "KEPT FROM BEFORE"}},
                            on_page=lambda n, total, page: reported.append((n, total, page["text"][:12])))
    assert again["pages"][0]["text"] == "KEPT FROM BEFORE"        # not read again
    assert again["pages"][1]["text"] == first["pages"][1]["text"]
    assert reported == [(2, 2, first["pages"][1]["text"][:12])]   # only the page actually read


class _Cursor:
    def __init__(self):
        self.sql = []
        self.description = []

    def execute(self, sql, args=None):
        self.sql.append((sql, args))

    def fetchall(self):
        return []


def test_keyword_search_drops_repeated_words_only():
    from backend.modules.legal_intelligence.corpus_indexing.pipeline import query
    cur = _Cursor()
    query._keyword_hits(cur, ["Employer", "notice", "employer", "Employer", "notice"], "SELECT 1", "true", [], 20)
    first_pass_query = cur.sql[0][1][0]
    assert first_pass_query == "Employer & notice & employer"   # case kept: 'Employer' and 'employer' both stay


def test_vector_searches_are_unchanged():
    from backend.modules.legal_intelligence.corpus_indexing.pipeline import query
    cur = _Cursor()
    embedder = SimpleNamespace(encode=lambda texts: [[0.0] * 4])
    query._vector_hits(cur, embedder, "clause", "SELECT 1", "true", [], 20)
    query._heading_hits(cur, "[0,0,0,0]", "SELECT 1", "true", [], 20)
    assert len(cur.sql) == 3
    # The same ORDER BY the stored results were made with (PostgreSQL may use the HNSW index for it, as it always has).
    assert all(sql.rstrip().endswith("embedding <=> %s::vector LIMIT %s") for sql, _ in cur.sql)


def test_tesseract_threads_are_capped_by_default(monkeypatch):
    from backend.modules.document_intelligence.ocr.tesseract_engine import TesseractLineReader
    engine = object.__new__(TesseractLineReader)
    engine.threads = "1"
    assert engine._env()["OMP_THREAD_LIMIT"] == "1"
    engine.threads = ""
    assert engine._env() is None   # empty setting: Tesseract's own choice, as before
