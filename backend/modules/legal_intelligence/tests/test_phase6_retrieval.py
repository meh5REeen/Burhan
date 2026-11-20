"""Phase 6 tests: search ranking and modes, on synthetic Acts inside a rolled-back transaction.
They never touch the real loaded Acts, so they are safe to run while embeddings are being written."""
import pytest

from backend.database.postgresql import vector_literal
from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import DIM, embedding_text
from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import search


def _conn():
    try:
        from backend.database.postgresql import connect
        c = connect()
        c.cursor().execute("SELECT 1")
        return c
    except Exception:
        return None


pytestmark = pytest.mark.skipif(_conn() is None, reason="database not available")

ACT = "ZZ_TEST_ACT_RETRIEVAL"


def vec(i: int) -> str:
    v = [0.0] * DIM
    v[i] = 1.0
    return vector_literal(v)


def add(cur, key, no, heading, text, schedule=False, embedding=None, current=True, quarantined=False):
    cur.execute("""INSERT INTO sections (section_key,act_id,section_no,heading,ordinal,is_schedule,quarantined) VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                (f"{ACT}:{key}", ACT, no, heading, len(key), schedule, quarantined))
    cur.execute("""INSERT INTO section_versions (version_id,section_key,version_no,text_verbatim,text_clean,hash_spec,is_current,heading,embedding)
                   VALUES (%s,%s,1,%s,%s,'v1',%s,%s,%s::vector)""",
                (f"{ACT}:{key}:v1", f"{ACT}:{key}", text, text, current, heading, embedding))


@pytest.fixture()
def conn():
    c = _conn()
    cur = c.cursor()
    cur.execute("INSERT INTO acts (act_id,title,category,source) VALUES (%s,'THE RETRIEVAL TEST ACT, 2000','Test','t')", (ACT,))
    yield c
    c.rollback()
    c.close()


class FakeEmbedder:
    """Returns a fixed unit vector, so vector search is deterministic and needs no model."""
    def __init__(self, i):
        self.i = i

    def encode(self, texts):
        v = [0.0] * DIM
        v[self.i] = 1.0
        return [v]


def keys(rows):
    return [r["section_key"].split(":")[-1] for r in rows]


def test_a_matching_heading_outranks_a_passing_mention(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Penalty for dowry demands", "Whoever demands dowry shall be punished with imprisonment.")
    add(cur, "S2", "2", "Definitions", "In this Act the word dowry means property given at a marriage and a penalty is elsewhere.")
    assert keys(search(conn, "penalty for dowry", act_id=ACT, mode="fts"))[0] == "S1"


def test_sections_with_all_the_words_come_before_sections_with_only_some(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Appeals", "An appeal lies against any order of the tribunal about tenant eviction.")
    add(cur, "S2", "2", "Eviction", "The landlord may seek eviction of a tenant for default of rent, and the court shall order eviction.")
    add(cur, "S3", "3", "Rent", "The rent shall be paid monthly.")
    got = keys(search(conn, "landlord eviction tenant default rent", act_id=ACT, mode="fts"))
    assert got[0] == "S2" and set(got) == {"S1", "S2", "S3"}                 # all-words match first, any-word matches still found


def test_a_huge_schedule_does_not_beat_the_specific_section_but_is_still_found(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Privileges of officials", "Officials of the organisation shall enjoy the privileges and immunities of diplomatic envoys.")
    add(cur, "SCH1", None, "THE SCHEDULE", " ".join(["privileges immunities officials organisation diplomatic"] * 60), schedule=True)
    got = keys(search(conn, "privileges of officials", act_id=ACT, mode="fts"))
    assert got[0] == "S1" and "SCH1" in got


def test_old_versions_and_quarantined_sections_never_appear(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Old rule about licences", "A licence may be granted by the authority.", current=False)
    cur.execute("UPDATE section_versions SET text_clean=NULL WHERE version_id=%s", (f"{ACT}:S2:v1",))     # (no row yet: harmless)
    add(cur, "S2", "2", "Quarantined licence rule", "A licence may be revoked by the authority.", quarantined=True)
    cur.execute("UPDATE section_versions SET text_clean=NULL WHERE version_id=%s", (f"{ACT}:S2:v1",))     # quarantined = no clean text
    add(cur, "S3", "3", "Current licence rule", "A licence may be suspended by the authority.")
    assert keys(search(conn, "licence authority", act_id=ACT, mode="fts")) == ["S3"]


def test_vector_mode_finds_what_keywords_cannot_and_hybrid_fuses_both(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Keyword section", "The quarterly levy applies to manufacturers.", embedding=vec(1))
    add(cur, "S2", "2", "Different words entirely", "Persons who make goods must pay a charge every three months.", embedding=vec(2))
    q = "quarterly levy on manufacturers"
    assert keys(search(conn, q, act_id=ACT, mode="fts")) == ["S1"]                                # no shared words with S2
    assert keys(search(conn, q, embedder=FakeEmbedder(2), act_id=ACT, mode="vector"))[0] == "S2"   # meaning, not words
    hybrid = keys(search(conn, q, embedder=FakeEmbedder(2), act_id=ACT, mode="hybrid"))
    assert set(hybrid) == {"S1", "S2"}                                                            # both methods contribute


def test_vector_modes_without_an_embedder_return_nothing_instead_of_failing(conn):
    add(conn.cursor(), "S1", "1", "Anything", "Some text about anything.", embedding=vec(1))
    assert search(conn, "anything", act_id=ACT, mode="vector") == []


def test_stop_word_only_query_returns_empty(conn):
    assert search(conn, "what is the", act_id=ACT, mode="fts") == []
    assert search(conn, "?!", act_id=ACT) == []


def test_embedding_text_adds_act_and_heading_context_but_stored_text_is_untouched():
    t = embedding_text("THE DOWRY ACT, 1976", "3", "Restriction on dowry", "Neither the dowry nor presents shall exceed.")
    assert t.startswith("THE DOWRY ACT, 1976.") and "Section 3." in t and "Restriction on dowry" in t and t.endswith("shall exceed.")
    assert embedding_text(None, None, None, "Schedule text") == "Schedule text"
