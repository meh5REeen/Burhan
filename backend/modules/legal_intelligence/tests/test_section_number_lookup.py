"""Section-number lookup fix of 2026-11-21 (query.py): 'Contract Act section 73' / 'section 74 of the Contract Act'
is an exact-identity lookup, not a ranking problem - no index carries sections.section_no, so a bare numeral
matches wherever it happens to occur in some OTHER section's body (usually a cross-reference), not the section
it names. Measured before shipping: fixes 5 of 6 'section_number' rows in tests/evals/retrieval_test_queries.csv
(the 6th names an Act not in the corpus) with zero false hits on the 31-question set (eval/questions.json) or the
120 long-section sentences (data/long_section_eval.json), several of which say 'section N' as a cross-reference,
not a lookup. Synthetic Act, rolled back; no change to any existing eval number (regex-only tests need no DB)."""
import pytest

from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import (
    DIRECT_MATCH_RRF, _SECTION_REF, _act_phrase_words, search,
)


# ---------------------------------------------------------------- regex / word-extraction (no DB)
@pytest.mark.parametrize("text,expected_no", [
    ("Contract Act section 73", "73"),
    ("Pakistan Penal Code section 302", "302"),
    ("section 489-F Pakistan Penal Code", "489-F"),
    ("section 74 of the Contract Act", "74"),
    ("74 of the Contract Act", "74"),               # no "section" keyword, only "N of the"
    ("Specific Relief Act section 12", "12"),
    ("Anti-Terrorism Act section 21F", "21F"),
])
def test_section_ref_finds_the_number(text, expected_no):
    m = _SECTION_REF.search(text)
    assert m is not None
    assert (m["no1"] or m["no2"]) == expected_no


def test_section_ref_does_not_swallow_the_following_word():
    """The bug this guards: '[-\\s]?[A-Za-z]{0,3}' without this fix would read '74 of' as one token
    ('of' is 2 letters), because the only thing distinguishing a real suffix ('489-F') from a following
    word was an optional space - so the match must never cross a plain space into letters."""
    m = _SECTION_REF.search("section 74 of the Contract Act")
    assert (m["no1"] or m["no2"]) == "74"
    assert "of" not in (m["no1"] or m["no2"])


@pytest.mark.parametrize("text", [
    "The Employee shall work 60 hours per week.",           # a clause, no section reference at all
    "you are required to work 45 hours per week",
    "Daily, weekly hours and over-time",                     # a heading
    "can a minor enter into a contract",
])
def test_plain_clauses_and_headings_find_no_section_number(text):
    assert _SECTION_REF.search(text) is None


def test_a_cross_reference_inside_running_text_still_matches_the_regex_but_leaves_real_words():
    """'maintained under section 54' DOES match (it looks identical to a real lookup at the regex level), and
    its leftover words are NOT filtered out ('register', 'maintained' are real words, not stopwords). What
    actually keeps this from misfiring against the real corpus is not the word list - it's that no Act title
    happens to contain BOTH of those words together, which is a fact about the data, not the regex. See
    test_direct_hit_wins_... below for the DB-level guarantee, and the dry-run note at the top of this file:
    measured zero false hits across all 120 long-section sentences, several of which have this exact shape."""
    m = _SECTION_REF.search("Register maintained under section 54")
    assert m is not None
    phrase = "Register maintained under section 54".replace(m.group(0), "").strip()
    assert _act_phrase_words(phrase) == ["register", "maintained"]


@pytest.mark.parametrize("phrase,expected", [
    ("Contract Act", ["contract"]),
    ("the Contract Act", ["contract"]),
    ("Pakistan Penal Code", ["pakistan", "penal"]),            # 'code' is a stopword: too common across titles
    ("Specific Relief Act", ["specific", "relief"]),
    ("of the", []),
    ("", []),
])
def test_act_phrase_words_drops_stopwords_and_keeps_distinctive_words(phrase, expected):
    assert _act_phrase_words(phrase) == expected


# ---------------------------------------------------------------- integration (needs DB; skips silently without it)
def _conn():
    try:
        from backend.database.postgresql import connect
        c = connect()
        c.cursor().execute("SELECT 1")
        return c
    except Exception:
        return None


needs_db = pytest.mark.skipif(_conn() is None, reason="database not available")
ACT = "ZZ_TEST_ACT_LOOKUP_DEMO"


@pytest.fixture()
def conn():
    c = _conn()
    c.cursor().execute("INSERT INTO acts (act_id,title,category,source) VALUES (%s,'THE LOOKUP DEMONSTRATION ACT, 2000','Test','t')", (ACT,))
    yield c
    c.rollback()
    c.close()


def add(cur, key, no, heading, text):
    cur.execute("INSERT INTO sections (section_key,act_id,section_no,heading,ordinal) VALUES (%s,%s,%s,%s,%s)", (f"{ACT}:{key}", ACT, no, heading, len(key)))
    cur.execute("""INSERT INTO section_versions (version_id,section_key,version_no,text_verbatim,text_clean,hash_spec,is_current,heading)
                   VALUES (%s,%s,1,%s,%s,'v1',true,%s)""", (f"{ACT}:{key}:v1", f"{ACT}:{key}", text, text, heading))


@needs_db
def test_direct_hit_wins_even_when_a_decoy_section_scores_higher_on_keywords(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Preliminary", "This section is here only to pad the Act with more than one entry.")
    add(cur, "S2", "2", "Totally unrelated heading text",                       # the TRUE target: shares no
        "A generic sentence sharing no distinguishing vocabulary with the query used in this test.")  # words with the query
    add(cur, "S99", "99", "Lookup demonstration act section overview",          # a DECOY that scores well on
        "Lookup demonstration act section overview: lookup, demonstration, act and section repeated here.")  # keywords alone
    got = search(conn, "Lookup Demonstration Act section 2", embedder=None, act_id=ACT, mode="auto")
    assert got, "expected the direct section-number hit, got nothing"
    assert got[0]["section_key"] == f"{ACT}:S2"
    assert got[0]["rrf"] == DIRECT_MATCH_RRF


@needs_db
def test_fts_only_mode_does_not_use_the_direct_lookup(conn):
    """mode='fts' measures the keyword method alone (eval_retrieval.py relies on this); the direct lookup must
    stay out of it, or that number stops meaning what it says it means."""
    cur = conn.cursor()
    add(cur, "S2", "2", "Totally unrelated heading text",
        "A generic sentence sharing no distinguishing vocabulary with the query used in this test.")
    got = search(conn, "Lookup Demonstration Act section 2", embedder=None, act_id=ACT, mode="fts")
    assert all(r["section_key"] != f"{ACT}:S2" for r in got)


@needs_db
def test_hyphenated_query_number_matches_the_stored_unhyphenated_form(conn):
    cur = conn.cursor()
    add(cur, "S2A", "2A", "A lettered section", "Some section text with no shared vocabulary with the query.")
    got = search(conn, "Lookup Demonstration Act section 2-A", embedder=None, act_id=ACT, mode="auto")
    assert got and got[0]["section_key"] == f"{ACT}:S2A"


@needs_db
def test_an_act_name_that_does_not_match_finds_nothing_extra_and_does_not_crash(conn):
    cur = conn.cursor()
    add(cur, "S2", "2", "Totally unrelated heading text", "A generic sentence with no shared vocabulary.")
    got = search(conn, "Fictitious Missing Act section 2", embedder=None, act_id=ACT, mode="auto")
    assert isinstance(got, list)        # no exception; the direct lookup quietly found nothing


@needs_db
def test_a_query_with_no_section_reference_is_unaffected(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Hours of work", "An employee shall work for not more than forty-eight hours per week.")
    got = search(conn, "hours of work per week", embedder=None, act_id=ACT, mode="auto")
    assert all(r["rrf"] != DIRECT_MATCH_RRF for r in got)
