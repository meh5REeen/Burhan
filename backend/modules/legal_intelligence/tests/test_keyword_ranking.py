"""Keyword-ranking fixes of 2026-11-19: a clause statement is classed as a question (meaning-first), and a coincidental "all the words" match inside a
huge text no longer outranks every real match. Plus the two score fields that replace the ambiguous `score`. Synthetic Acts, rolled back."""
import pytest

from backend.database.postgresql import vector_literal
from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import DIM
from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import ALL_WORDS_MAX_CHARS, classify_query, search


@pytest.mark.parametrize("text,expected", [
    ("The Employee shall work 60 hours per week.", "question"),             # the case that surfaced a 447,000-character schedule at rank 2
    ("you are required to work 45 hours per week", "question"),             # nine words: already a question before this change
    ("Employees get 14 days annual leave", "lookup"),                       # six words but no modal verb: a plain statement stays a lookup
    ("The tenant must pay the rent monthly", "question"),
    ("The buyer may terminate this agreement", "question"),
    ("Can a minor enter into a contract?", "question"),
    ("Daily, weekly hours and over-time", "lookup"),                        # a heading
    ("Contract Act section 73", "lookup"),
    ("Power to make rules", "lookup"),
    ("no person may enter", "lookup"),                                      # four words: too short to be a clause
])
def test_clause_statements_are_questions_but_headings_and_lookups_are_not(text, expected):
    assert classify_query(text) == expected


def _conn():
    try:
        from backend.database.postgresql import connect
        c = connect()
        c.cursor().execute("SELECT 1")
        return c
    except Exception:
        return None


needs_db = pytest.mark.skipif(_conn() is None, reason="database not available")
ACT = "ZZ_TEST_ACT_KEYWORD_RANKING"


def vec(i: int) -> str:
    v = [0.0] * DIM
    v[i] = 1.0
    return vector_literal(v)


class FakeEmbedder:
    def __init__(self, i):
        self.i = i

    def encode(self, texts):
        v = [0.0] * DIM
        v[self.i] = 1.0
        return [v]


@pytest.fixture()
def conn():
    c = _conn()
    c.cursor().execute("INSERT INTO acts (act_id,title,category,source) VALUES (%s,'THE KEYWORD RANKING TEST ACT, 2000','Test','t')", (ACT,))
    yield c
    c.rollback()
    c.close()


def add(cur, key, no, heading, text, schedule=False, embedding=None):
    cur.execute("INSERT INTO sections (section_key,act_id,section_no,heading,ordinal,is_schedule) VALUES (%s,%s,%s,%s,%s,%s)", (f"{ACT}:{key}", ACT, no, heading, len(key), schedule))
    cur.execute("""INSERT INTO section_versions (version_id,section_key,version_no,text_verbatim,text_clean,hash_spec,is_current,heading,embedding)
                   VALUES (%s,%s,1,%s,%s,'v1',true,%s,%s::vector)""", (f"{ACT}:{key}:v1", f"{ACT}:{key}", text, text, heading, embedding))


@needs_db
def test_a_coincidental_all_words_match_in_a_huge_text_does_not_outrank_a_real_match(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Hours of work", "An employee shall work for not more than forty-eight hours.")         # real, but lacks the word "week"
    filler = "The Government may make rules about fees, forms and procedure for the purposes of this Schedule. " * 250
    huge = filler + " employee " + filler + " work " + filler + " hours " + filler + " week " + filler        # every query word, scattered over a huge text
    assert len(huge) > ALL_WORDS_MAX_CHARS
    add(cur, "SCH1", None, "THE FIRST SCHEDULE", huge, schedule=True)
    got = [r["section_key"].split(":")[-1] for r in search(conn, "employee work hours week", act_id=ACT, mode="fts")]
    assert got == ["S1", "SCH1"]                          # the real section first; the huge text is still found, in the "any word" tier


@needs_db
def test_a_text_under_the_limit_still_wins_with_all_words(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Hours of work", "An employee shall work for not more than forty-eight hours.")
    add(cur, "S2", "2", "Weekly hours", "No employee shall work more than forty-eight hours in any week.")      # has all four words
    got = [r["section_key"].split(":")[-1] for r in search(conn, "employee work hours week", act_id=ACT, mode="fts")]
    assert got[0] == "S2"


@needs_db
def test_results_carry_separate_keyword_and_meaning_scores(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Keyword section", "The quarterly levy applies to manufacturers.", embedding=vec(1))
    add(cur, "S2", "2", "Different words entirely", "Persons who make goods must pay a charge every three months.", embedding=vec(2))
    by = {r["section_key"].split(":")[-1]: r for r in search(conn, "quarterly levy on manufacturers", embedder=FakeEmbedder(2), act_id=ACT, mode="hybrid")}
    assert by["S1"]["kw_score"] is not None and by["S1"]["vec_score"] is not None        # in both lists
    assert by["S2"]["kw_score"] is None and abs(by["S2"]["vec_score"] - 1.0) < 1e-6      # meaning only: no keyword score, cosine similarity 1.0
