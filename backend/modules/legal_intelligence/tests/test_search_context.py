"""search() must not hand the model a whole 28,000-character schedule: a long section comes back as the ONE chunk that matched, labelled
"part k of n", a short section comes back whole, and nothing is longer than the cap. Ranking is not touched; Browse still has the full text.
Synthetic Acts inside a rolled-back transaction (the real corpus is never touched)."""
import pytest

from backend.database.postgresql import vector_literal
from backend.modules.legal_intelligence.corpus_indexing.pipeline import query as q
from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import DIM
from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import RESULT_TEXT_CAP, TRUNCATION_NOTE, cap_text, get_current, search


# ---------------------------------------------------------------- the cap (pure, no database)
def test_short_text_is_returned_unchanged():
    assert cap_text("A short section.") == "A short section."
    exactly = "x" * RESULT_TEXT_CAP
    assert cap_text(exactly) == exactly


def test_the_cap_is_above_a_normal_chunk():
    assert RESULT_TEXT_CAP >= 3000                  # chunks are about 500 tokens / 2,000 characters (the longest stored is about 2,200)


def test_cut_prefers_a_paragraph_boundary_then_a_sentence_then_a_word():
    para = ("First paragraph sentence one. " * 40).strip() + "\n" + ("Second paragraph sentence. " * 80).strip()
    out = cap_text(para, 1500)
    assert out.endswith(TRUNCATION_NOTE) and out.removesuffix(TRUNCATION_NOTE) == para.split("\n")[0]          # whole first paragraph kept, nothing half-cut
    sentences = "One short sentence here. " * 200
    out = cap_text(sentences, 1000)
    assert out.endswith("here." + TRUNCATION_NOTE)                                                              # cut at a full stop
    words = "word " * 1000
    out = cap_text(words, 1000)
    assert out.endswith(TRUNCATION_NOTE) and not out.removesuffix(TRUNCATION_NOTE).endswith("wor")             # never mid-word


@pytest.mark.parametrize("n", [3001, 5000, 40000, 175310])
def test_nothing_is_longer_than_the_cap_plus_the_note(n):
    out = cap_text("Lorem ipsum dolor sit amet. " * (n // 27 + 1))
    assert len(out) <= RESULT_TEXT_CAP + len(TRUNCATION_NOTE) and out.endswith(TRUNCATION_NOTE)


@pytest.mark.parametrize("text,yes", [
    ("The tribunal may grant leave, provided that", True), ("Save as otherwise expressly provided, provided further that:", True),
    ("The licence stands revoked except", True), ("This rule applies, subject to", True), ("It ends in a full stop.", False), ("Expect the unexpected", False)])
def test_proviso_ending_detection(text, yes):
    assert q._ends_with_proviso(text) is yes


# ---------------------------------------------------------------- with the database
def _conn():
    try:
        from backend.database.postgresql import connect
        c = connect()
        c.cursor().execute("SELECT 1")
        return c
    except Exception:
        return None


needs_db = pytest.mark.skipif(_conn() is None, reason="database not available")
ACT = "ZZ_TEST_ACT_SEARCH_CONTEXT"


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
    c.cursor().execute("INSERT INTO acts (act_id,title,category,source) VALUES (%s,'THE SEARCH CONTEXT TEST ACT, 2000','Test','t')", (ACT,))
    yield c
    c.rollback()
    c.close()


def add(cur, key, no, heading, text, schedule=False, embedding=None, chunks=None):
    """A section; `chunks` = [(lead_in, body, embedding_index), ...] makes it a chunked section (no whole-section vector)."""
    cur.execute("INSERT INTO sections (section_key,act_id,section_no,heading,ordinal,is_schedule) VALUES (%s,%s,%s,%s,%s,%s)", (f"{ACT}:{key}", ACT, no, heading, len(key), schedule))
    vid = f"{ACT}:{key}:v1"
    cur.execute("""INSERT INTO section_versions (version_id,section_key,version_no,text_verbatim,text_clean,hash_spec,is_current,heading,embedding,chunked)
                   VALUES (%s,%s,1,%s,%s,'v1',true,%s,%s::vector,%s)""", (vid, f"{ACT}:{key}", text, text, heading, None if chunks else embedding, bool(chunks)))
    for n, (lead, body, emb) in enumerate(chunks or [], 1):
        cur.execute("""INSERT INTO section_chunks (chunk_id,version_id,section_key,chunk_no,lead_in,body,method,tokens,embedding) VALUES (%s,%s,%s,%s,%s,%s,'window',100,%s::vector)""",
                    (f"{vid}:c{n}", vid, f"{ACT}:{key}", n, lead, body, vec(emb)))


LONG = [(None, "Standing Order one about classification of workmen and permanent staff. " * 8, 11),
        ("(5) apprentices.", "Standing Order two about leave of absence and the leave pass register. " * 8, 12),
        (None, "Standing Order three about shift working and the notice of discontinuance. " * 8, 13)]


@needs_db
def test_a_long_section_comes_back_as_one_labelled_chunk_not_the_whole_section(conn):
    cur = conn.cursor()
    full = "\n".join(c[1] for c in LONG) * 12                                  # a long schedule, tens of thousands of characters
    add(cur, "SCH1", None, "STANDING ORDERS", full, schedule=True, chunks=LONG)
    r = search(conn, "leave of absence", embedder=FakeEmbedder(12), act_id=ACT, mode="vector")[0]
    assert r["chunk_no"] == 2 and r["chunk_count"] == 3 and "(part 2 of 3)" in r["label"] and "STANDING ORDERS" in r["label"]
    assert r["text_kind"] == "clean_chunk" and "leave of absence" in r["text_verbatim"]
    assert "shift working" not in r["text_verbatim"] and "classification of workmen" not in r["text_verbatim"]
    assert "(5) apprentices." in r["text_verbatim"]                            # the lead-in line that gives the clause its stem
    assert r["section_chars"] == len(full) and len(r["text_verbatim"]) < 1500 < r["section_chars"]


@needs_db
def test_a_short_section_still_comes_back_whole(conn):
    add(conn.cursor(), "S1", "8", "Daily, weekly hours", "No adult employee shall work more than nine hours a day and forty-eight hours a week.", embedding=vec(1))
    r = search(conn, "weekly hours", embedder=FakeEmbedder(1), act_id=ACT, mode="hybrid")[0]
    assert r["text_verbatim"] == "No adult employee shall work more than nine hours a day and forty-eight hours a week."
    assert r["chunk_no"] is None and r["chunk_count"] is None and r["text_kind"] == "verbatim_section" and r["truncated"] is False
    assert "part" not in r["label"] and r["label"].endswith("§8 - Daily, weekly hours")


@needs_db
def test_keyword_only_hit_on_a_chunked_section_returns_the_best_matching_chunk(conn):
    add(conn.cursor(), "S1", "2", "Orders", "\n".join(c[1] for c in LONG), chunks=LONG)
    r = search(conn, "discontinuance of shift working", act_id=ACT, mode="fts")[0]            # no embedder: the chunk is picked by keyword rank
    assert (r["chunk_no"], r["chunk_count"]) == (3, 3) and "shift working" in r["text_verbatim"]


@needs_db
def test_an_unchunked_section_over_the_cap_is_cut_and_says_so(conn):
    text = ("The Government may by notification make rules for the purposes of this Ordinance. " * 150)
    add(conn.cursor(), "S9", "9", "Power to make rules", text, embedding=vec(1))
    r = search(conn, "power to make rules", act_id=ACT, mode="fts")[0]
    assert r["truncated"] is True and r["text_verbatim"].endswith(TRUNCATION_NOTE)
    assert len(r["text_verbatim"]) <= RESULT_TEXT_CAP + len(TRUNCATION_NOTE) and r["section_chars"] == len(text)


@needs_db
def test_a_chunk_ending_in_a_proviso_carries_the_first_line_of_the_next_chunk(conn):
    chunks = [(None, "A person may apply for a licence, provided that", 21), (None, "the applicant has paid the fee.\nA second line follows.", 22)]
    add(conn.cursor(), "S1", "4", "Licences", "A person may apply for a licence, provided that\nthe applicant has paid the fee.\nA second line follows.", chunks=chunks)
    r = search(conn, "apply for a licence", embedder=FakeEmbedder(21), act_id=ACT, mode="vector")[0]
    assert r["chunk_no"] == 1 and "the applicant has paid the fee." in r["text_verbatim"] and "A second line follows." not in r["text_verbatim"]


@needs_db
def test_ranking_is_exactly_what_it_was_before_the_text_is_attached(conn, monkeypatch):
    cur = conn.cursor()
    add(cur, "S1", "1", "Leave rules", "Leave of absence shall be granted by the employer.", embedding=vec(1))
    add(cur, "S2", "2", "Orders", "\n".join(c[1] for c in LONG), chunks=LONG)
    add(cur, "S3", "3", "Hours", "Working hours of absence are limited.", embedding=vec(3))
    after = [(r["section_key"], round(r["rrf"], 9)) for r in search(conn, "leave of absence", embedder=FakeEmbedder(12), act_id=ACT, mode="hybrid")]
    monkeypatch.setattr(q, "_attach_returned_text", lambda cur, rows, qv, words: rows)
    before = [(r["section_key"], round(r["rrf"], 9)) for r in search(conn, "leave of absence", embedder=FakeEmbedder(12), act_id=ACT, mode="hybrid")]
    assert after == before and len(after) == 3


@needs_db
def test_browse_still_has_the_full_section_text(conn):
    full = "\n".join(c[1] for c in LONG) * 5
    add(conn.cursor(), "SCH1", None, "STANDING ORDERS", full, schedule=True, chunks=LONG)
    assert get_current(conn, f"{ACT}:SCH1")["text_verbatim"] == full
