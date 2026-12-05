"""Threshold and candidate selection for one clause. The database test is the only one that needs Postgres."""
import pytest
from psycopg2.extras import Json

from backend.database.postgresql import vector_literal
from backend.modules.legal_intelligence.compliance.config import JudgeConfig
from backend.modules.legal_intelligence.compliance.retrieval import CLAUSE_FTS_WEIGHT, build, clause_search, decide
from backend.modules.legal_intelligence.compliance.types import Candidate, ClauseInput
from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import DIM
from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import QUESTION_FTS_WEIGHT
from backend.modules.legal_intelligence.compliance import retrieval


def _conn():
    try:
        from backend.database.postgresql import connect
        c = connect()
        c.cursor().execute("SELECT 1")
        return c
    except Exception:
        return None


needs_db = pytest.mark.skipif(_conn() is None, reason="database not available")
ACT = "ZZ_TEST_ACT_CLAUSE_RETRIEVAL"
CATEGORY = "ZZ_CLAUSE_RETRIEVAL"


def cand(**kw) -> Candidate:
    base = dict(section_key="A:S1", version_id="A:S1:v1", act_id="A", act_title="The Act", section_no="1",
                heading="Hours", category="Labour", is_schedule=False, is_omitted_stub=False, text_flag=None,
                load_status="complete", source_gaps=None, section_sha256="sha", section_chars=40, chunked=False,
                cosine=0.80, kw_rank=1, kw_score=0.2, rrf=0.1)
    base.update(kw)
    return Candidate(**base)


def test_clause_weight_matches_the_question_weight():
    assert CLAUSE_FTS_WEIGHT == QUESTION_FTS_WEIGHT == 0.1


def test_empty_is_nothing_matched():
    assert decide([], JudgeConfig()) == ("nothing_matched", None)


def test_below_min_is_nothing_matched_between_is_weak_above_is_proceed():
    cfg = JudgeConfig()
    assert cfg.min_cosine == 0.56 and cfg.weak_cosine == 0.62
    assert decide([cand(cosine=0.50)], cfg) == ("nothing_matched", 0.50)
    assert decide([cand(cosine=0.56)], cfg) == ("weak", 0.56)          # the floor itself is still judged
    assert decide([cand(cosine=0.58)], cfg) == ("weak", 0.58)
    assert decide([cand(cosine=0.62)], cfg) == ("proceed", 0.62)        # weak_cosine itself proceeds
    assert decide([cand(cosine=0.90)], cfg) == ("proceed", 0.90)


def test_best_cosine_is_the_highest_not_the_first_row():
    rows = [cand(section_key="A", cosine=0.40, rrf=0.9), cand(section_key="B", cosine=0.80, rrf=0.1)]
    assert decide(rows, JudgeConfig()) == ("proceed", 0.80)


def test_none_cosine_is_weak_and_never_nothing_matched():
    assert decide([cand(cosine=None), cand(section_key="B", cosine=None)], JudgeConfig()) == ("weak", None)


def test_threshold_comes_from_config_not_a_literal():
    row = [cand(cosine=0.50)]
    assert decide(row, JudgeConfig(min_cosine=0.40, weak_cosine=0.62))[0] == "weak"
    assert decide(row, JudgeConfig(min_cosine=0.40, weak_cosine=0.45))[0] == "proceed"
    assert decide(row, JudgeConfig(min_cosine=0.70, weak_cosine=0.80))[0] == "nothing_matched"


def test_stubs_without_text_are_dropped_and_top_n_breaks_ties_by_cosine():
    empty_stub = cand(section_key="STUB", is_omitted_stub=True, section_chars=0, rrf=5)
    live_stub = cand(section_key="LIVE", is_omitted_stub=True, section_chars=80, rrf=4)
    low = cand(section_key="LOW", rrf=1, cosine=0.99)
    tie_low = cand(section_key="B", rrf=2, cosine=0.4)
    tie_high = cand(section_key="A", rrf=2, cosine=0.7)
    got = build([empty_stub, live_stub, low, tie_low, tie_high], JudgeConfig(top_n=3))
    assert [c.section_key for c in got] == ["LIVE", "A", "B"]
    assert "STUB" not in [c.section_key for c in got]
    tied = [cand(section_key="B", rrf=2, cosine=0.5), cand(section_key="A", rrf=2, cosine=0.5)]
    assert [c.section_key for c in build(tied, JudgeConfig(top_n=2))] == ["A", "B"]
    assert [c.section_key for c in build(list(reversed(tied)), JudgeConfig(top_n=2))] == ["A", "B"]


def test_clause_search_asks_for_hybrid_at_the_clause_weight(monkeypatch):
    seen = {}

    def fake_search(conn, query, **kw):
        seen["query"] = query
        seen.update(kw)
        return []

    monkeypatch.setattr(retrieval, "search", fake_search)
    clause = ClauseInput("c1", "The employee shall work sixty hours in a week.")
    assert clause_search(object(), clause, None, JudgeConfig(search_limit=20), category="Labour") == []
    assert seen["query"] == clause.text
    assert seen["mode"] == "hybrid" and seen["fts_weight"] == CLAUSE_FTS_WEIGHT and seen["signals"] is True
    assert seen["limit"] == 20 and seen["category"] == "Labour"


def test_clause_search_drops_quarantined_and_textless_rows_and_reads_source_gaps(monkeypatch):
    notes = '{"source_gaps": {"numbers": ["14"], "count": 1}}'

    def fake_search(conn, query, **kw):
        return [
            {"version_id": "A:Q:v1", "section_key": "A:Q", "section_no": "2", "heading": "Q", "act_title": "Act",
             "category": "Labour", "load_status": "partial_quarantine", "text_flag": None, "text_verbatim": "has text",
             "amended": False, "score": 1, "rrf": 0.5, "kw_score": 0.2, "vec_score": 0.4, "chunk_no": None,
             "chunk_count": None, "label": "l", "text_kind": "verbatim_section", "section_chars": 8, "truncated": False,
             "act_id": "A", "is_schedule": False, "is_omitted_stub": False, "quarantined": True, "section_sha256": "q",
             "chunked": False, "verbatim_chars": 8, "load_notes": None, "cosine": 0.4, "kw_rank": 1},
            {"version_id": "A:E:v1", "section_key": "A:E", "section_no": "3", "heading": "Empty", "act_title": "Act",
             "category": "Labour", "load_status": "complete", "text_flag": None, "text_verbatim": "   ",
             "amended": False, "score": 1, "rrf": 0.9, "kw_score": None, "vec_score": 1.0, "chunk_no": None,
             "chunk_count": None, "label": "l", "text_kind": "verbatim_section", "section_chars": 3, "truncated": False,
             "act_id": "A", "is_schedule": False, "is_omitted_stub": True, "quarantined": False, "section_sha256": "e",
             "chunked": False, "verbatim_chars": 3, "load_notes": None, "cosine": 0.99},
            {"version_id": "A:S1:v1", "section_key": "A:S1", "section_no": "1", "heading": "Hours", "act_title": "Act",
             "category": "Labour", "load_status": "partial_incomplete", "text_flag": None,
             "text_verbatim": "No adult shall work more than nine hours.", "amended": False, "score": 0.4, "rrf": 0.2,
             "kw_score": 0.4, "vec_score": 0.7, "chunk_no": None, "chunk_count": None, "label": "l",
             "text_kind": "verbatim_section", "section_chars": 40, "truncated": False, "act_id": "A",
             "is_schedule": False, "is_omitted_stub": False, "quarantined": False, "section_sha256": "sha-1",
             "chunked": False, "verbatim_chars": 40, "load_notes": notes, "cosine": 0.7, "kw_rank": 1, "vec_rank": 2},
        ]

    monkeypatch.setattr(retrieval, "search", fake_search)
    got = clause_search(object(), ClauseInput("c", "hours of work"), object(), JudgeConfig())
    assert [c.section_key for c in got] == ["A:S1"]
    assert got[0].source_gaps == {"numbers": ["14"], "count": 1}
    assert got[0].section_sha256 == "sha-1" and got[0].cosine == 0.7 and got[0].act_id == "A"


# ---------------------------------------------------------------- database
def axis(i: int) -> str:
    v = [0.0] * DIM
    v[i] = 1.0
    return vector_literal(v)


class AxisEmbedder:
    def encode(self, texts):
        v = [0.0] * DIM
        v[0] = 1.0
        return [v for _ in texts]


@pytest.fixture()
def conn():
    c = _conn()
    c.cursor().execute(
        "INSERT INTO acts (act_id,title,category,source,load_status,load_notes) VALUES (%s,%s,%s,'t','partial_incomplete',%s)",
        (ACT, "THE CLAUSE RETRIEVAL TEST ACT, 2000", CATEGORY, Json({"source_gaps": {"numbers": ["9"], "count": 1}})))
    yield c
    c.rollback()
    c.close()


def add(cur, key, no, heading, text, ordinal, *, quarantined=False, stub=False, embedding=None, sha="sha", clean=None):
    cur.execute("""INSERT INTO sections (section_key,act_id,section_no,heading,ordinal,is_omitted_stub,quarantined)
                   VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (f"{ACT}:{key}", ACT, no, heading, ordinal, stub, quarantined))
    cur.execute("""INSERT INTO section_versions
                   (version_id,section_key,version_no,text_verbatim,text_clean,section_sha256,hash_spec,is_current,heading,embedding)
                   VALUES (%s,%s,1,%s,%s,%s,'v1',true,%s,%s::vector)""",
                (f"{ACT}:{key}:v1", f"{ACT}:{key}", text, clean if clean is not None else text, sha, heading, embedding))


@needs_db
def test_database_drops_quarantined_and_textless_and_keeps_rrf_order(conn):
    cur = conn.cursor()
    add(cur, "GOOD", "1", "Levy", "The quarterly levy applies to manufacturers of goods.", 1, embedding=axis(0), sha="sha-good")
    add(cur, "WEAK", "2", "Other", "A quarterly note.", 2, embedding=axis(1), sha="sha-weak")
    add(cur, "QUAR", "3", "Held", "The quarterly levy applies to manufacturers under quarantine.", 3, embedding=axis(2),
        quarantined=True, sha="sha-quar")
    add(cur, "EMPTY", "4", "Blank", "", 4, embedding=axis(0), stub=True, sha="sha-empty", clean="")
    got = clause_search(conn, ClauseInput("c", "quarterly levy manufacturers"), AxisEmbedder(), JudgeConfig(), category=CATEGORY)
    keys = [c.section_key.split(":")[-1] for c in got]
    assert "QUAR" not in keys and "EMPTY" not in keys
    assert keys[0] == "GOOD" and len(got) >= 2
    assert got[0].source_gaps == {"numbers": ["9"], "count": 1}
    assert got[0].section_sha256 == "sha-good" and got[0].cosine is not None
    assert all(earlier.rrf >= later.rrf for earlier, later in zip(got, got[1:]))
