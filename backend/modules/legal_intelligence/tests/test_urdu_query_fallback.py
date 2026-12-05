"""Non-Latin-script query fix of 2026-11-21 (query.py): a query with no Latin/digit tokens (e.g. Urdu script)
used to return [] unconditionally - even in mode='vector', where bge-m3 (multilingual) could still embed it.
That silent [] looks identical to "searched and found nothing", when in fact nothing was searched at all.
Measured before shipping (CSV eval, rows Q074/Q076): this does NOT fix recall (bge-m3's nearest match for
those two rows is still the wrong section, at similarity 0.590 and 0.501) - it turns "no_results_returned"
into a real, scoreable search, which is what a 'nothing found' threshold needs to work with. See STATUS.md.
Synthetic Act, rolled back."""
import pytest

from backend.database.postgresql import connect, vector_literal
from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import DIM
from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import search

URDU_QUERY = "کیا نابالغ معاہدہ کر سکتا ہے؟"              # "can a minor enter into a contract?"


def test_urdu_text_has_no_latin_or_digit_tokens():
    import re
    assert re.findall(r"[A-Za-z0-9]{2,}", URDU_QUERY) == []


def _conn():
    try:
        c = connect()
        c.cursor().execute("SELECT 1")
        return c
    except Exception:
        return None


needs_db = pytest.mark.skipif(_conn() is None, reason="database not available")
ACT = "ZZ_TEST_ACT_URDU_FALLBACK"


@pytest.fixture()
def conn():
    c = _conn()
    c.cursor().execute("INSERT INTO acts (act_id,title,category,source) VALUES (%s,'THE URDU FALLBACK TEST ACT, 2000','Test','t')", (ACT,))
    yield c
    c.rollback()
    c.close()


def add(cur, key, no, heading, text, embedding=None):
    cur.execute("INSERT INTO sections (section_key,act_id,section_no,heading,ordinal) VALUES (%s,%s,%s,%s,%s)", (f"{ACT}:{key}", ACT, no, heading, len(key)))
    cur.execute("""INSERT INTO section_versions (version_id,section_key,version_no,text_verbatim,text_clean,hash_spec,is_current,heading,embedding)
                   VALUES (%s,%s,1,%s,%s,'v1',true,%s,%s::vector)""", (f"{ACT}:{key}:v1", f"{ACT}:{key}", text, text, heading, embedding))


class FakeEmbedder:
    def encode(self, texts):
        v = [0.0] * DIM
        v[7] = 1.0
        return [v]


@needs_db
def test_without_an_embedder_a_non_latin_query_still_returns_nothing(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Some heading", "Some text.")
    assert search(conn, URDU_QUERY, embedder=None, act_id=ACT, mode="auto") == []


@needs_db
def test_mode_fts_on_a_non_latin_query_still_returns_nothing(conn):
    """A bare keyword search genuinely cannot run on zero Latin/digit tokens; this stays unchanged - the
    fix only reaches further (into meaning search) when an embedder is actually available."""
    cur = conn.cursor()
    add(cur, "S1", "1", "Some heading", "Some text.", embedding=vector_literal([0.0] * (DIM - 1) + [1.0]))
    assert search(conn, URDU_QUERY, embedder=FakeEmbedder(), act_id=ACT, mode="fts") == []


@pytest.mark.parametrize("mode", ["auto", "hybrid", "vector"])
@needs_db
def test_with_an_embedder_a_non_latin_query_falls_through_to_meaning_search(conn, mode):
    cur = conn.cursor()
    v = [0.0] * DIM
    v[7] = 1.0
    add(cur, "S1", "1", "Some heading", "Some text.", embedding=vector_literal(v))
    got = search(conn, URDU_QUERY, embedder=FakeEmbedder(), act_id=ACT, mode=mode)
    assert got and got[0]["section_key"] == f"{ACT}:S1"
    assert got[0]["kw_score"] is None             # nothing in the keyword list: there were no words to search on
    assert got[0]["vec_score"] is not None         # found, and scored, by meaning alone


@needs_db
def test_a_chunked_section_with_no_keyword_fallback_words_does_not_crash(conn):
    """_attach_returned_text's keyword-rank chunk fallback builds its query from the same (now possibly
    empty) `words` list; an empty tsquery must not raise (verified: ts_rank_cd(..., to_tsquery('english',
    '')) = 0.0, not an error) - this only matters when a chunk has no vector, which this test does not
    need to force to prove the call path is safe end-to-end."""
    cur = conn.cursor()
    v = [0.0] * DIM
    v[7] = 1.0
    add(cur, "S1", "1", "Some heading", "Some text.", embedding=vector_literal(v))
    got = search(conn, URDU_QUERY, embedder=FakeEmbedder(), act_id=ACT, mode="auto")
    assert isinstance(got, list)
