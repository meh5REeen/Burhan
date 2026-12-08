"""search(..., signals=True) adds judge signals and must not change a normal search.

signals=False (the default) is the regression guard: the key set below is the whole result.
Synthetic Act, rolled back, same shape as test_keyword_ranking.py.
"""
import json

import pytest
from psycopg2.extras import Json

from backend.database.postgresql import vector_literal
from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import DIM
from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import search


# The keys search() returned before signals existed. signals=False must stay this set and nothing else.
OLD_KEYS = {
    "version_id", "section_key", "section_no", "heading", "act_title", "category", "load_status",
    "text_flag", "amended", "score", "rrf", "kw_score", "vec_score", "chunk_no", "chunk_count",
    "label", "text_kind", "section_chars", "truncated", "text_verbatim",
}


def _conn():
    try:
        from backend.database.postgresql import connect
        c = connect()
        c.cursor().execute("SELECT 1")
        return c
    except Exception:
        return None


needs_db = pytest.mark.skipif(_conn() is None, reason="database not available")
ACT = "ZZ_TEST_ACT_SEARCH_SIGNALS"
NOTES = {"source_gaps": {"numbers": ["14", "15"], "count": 2,
                         "meaning": "listed in the contents page, not present in the PDF body"}}


def axis(i: int) -> str:
    v = [0.0] * DIM
    v[i] = 1.0
    return vector_literal(v)


def tilted(tilt: float) -> str:
    """Unit vector in the plane of axes 0 and 1. Cosine with axis(0) is 1/sqrt(1+tilt^2), so each tilt is a different score."""
    v = [0.0] * DIM
    v[0] = 1.0
    v[1] = tilt
    n = (1.0 + tilt * tilt) ** 0.5
    v[0] /= n
    v[1] /= n
    return vector_literal(v)


class AxisEmbedder:
    """Encodes every text as a unit vector on one axis. Documents use stored embeddings; only the query comes from here."""

    def __init__(self, i: int = 0):
        self.i = i

    def encode(self, texts):
        v = [0.0] * DIM
        v[self.i] = 1.0
        return [v for _ in texts]


@pytest.fixture()
def conn():
    c = _conn()
    c.cursor().execute(
        "INSERT INTO acts (act_id,title,category,source) VALUES (%s,'THE SEARCH SIGNALS TEST ACT, 2000','Test','t')",
        (ACT,))
    yield c
    c.rollback()
    c.close()


def add(cur, key, no, heading, text, ordinal, *, schedule=False, stub=False, quarantined=False,
        embedding=None, sha=None, chunks=None):
    """chunks = [(chunk_no, lead_in, body, embedding_literal, tokens), ...]. A chunked section has no whole-section vector."""
    cur.execute("""INSERT INTO sections (section_key,act_id,section_no,heading,ordinal,is_schedule,is_omitted_stub,quarantined)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                (f"{ACT}:{key}", ACT, no, heading, ordinal, schedule, stub, quarantined))
    vid = f"{ACT}:{key}:v1"
    cur.execute("""INSERT INTO section_versions
                   (version_id,section_key,version_no,text_verbatim,text_clean,section_sha256,hash_spec,is_current,heading,embedding,chunked)
                   VALUES (%s,%s,1,%s,%s,%s,'v1',true,%s,%s::vector,%s)""",
                (vid, f"{ACT}:{key}", text, text, sha, heading, None if chunks else embedding, bool(chunks)))
    for chunk_no, lead, body, emb, tokens in chunks or []:
        cur.execute("""INSERT INTO section_chunks
                       (chunk_id,version_id,section_key,chunk_no,lead_in,body,method,tokens,embedding)
                       VALUES (%s,%s,%s,%s,%s,%s,'window',%s,%s::vector)""",
                    (f"{vid}:c{chunk_no}", vid, f"{ACT}:{key}", chunk_no, lead, body, tokens, emb))


def _notes(value):
    return json.loads(value) if isinstance(value, str) else value


@needs_db
def test_signals_off_returns_exactly_the_old_keys(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Hours", "No adult employee shall work more than nine hours a day.", 1, embedding=axis(0), sha="sha-s1")
    add(cur, "S2", "2", "Leave", "Rules about leave of absence follow.", 2, sha="sha-s2", chunks=[
        (1, None, "Rules about leave of absence follow.", axis(0), 10),
    ])
    for kwargs in ({}, {"signals": False}):
        rows = search(conn, "hours leave absence", embedder=AxisEmbedder(0), act_id=ACT, mode="hybrid", **kwargs)
        kinds = {r["text_kind"] for r in rows}
        assert kinds == {"verbatim_section", "clean_chunk"}          # both attachment paths, same key set
        assert rows and all(set(r) == OLD_KEYS for r in rows)


@needs_db
def test_every_ranked_row_has_a_cosine_when_an_embedder_is_given(conn):
    cur = conn.cursor()
    # Six perfect vector hits fill the candidate list (limit 2 → 6). The keyword section is a worse vector, so it is
    # found by keywords only: vec_score stays None, and the signal query is what gives it a cosine.
    for i in range(6):
        add(cur, f"F{i}", str(i + 1), "Filler", f"Unrelated filler {i} about postage stamps.", i + 1, embedding=axis(0))
    add(cur, "KW", "9", "Levy", "The quarterly levy applies to manufacturers of goods.", 9, embedding=axis(9), sha="sha-kw")
    rows = search(conn, "quarterly levy manufacturers", embedder=AxisEmbedder(0), act_id=ACT, mode="hybrid", limit=2, signals=True)
    kw = next(r for r in rows if r["section_key"].endswith(":KW"))
    others = [r for r in rows if r is not kw]
    assert kw["vec_score"] is None and kw["cosine"] == pytest.approx(0.0, abs=1e-6)
    assert kw["kw_rank"] == 1 and "vec_rank" not in kw
    assert others and others[0]["cosine"] == pytest.approx(1.0, abs=1e-6) and others[0]["vec_score"] == pytest.approx(1.0, abs=1e-6)
    assert all(r["cosine"] is not None for r in rows)


@needs_db
def test_chunk_rows_are_in_order_with_their_own_cosines(conn):
    cur = conn.cursor()
    chunks = [
        (1, "(1) scope.", "Rules about classification of workmen.", axis(1), 11),
        (2, "(2) leave.", "Rules about leave of absence and the register.", axis(0), 22),
        (3, None, "Rules about shift working and discontinuance.", axis(2), 33),
        (201, None, "A late part about leave of absence that must not be listed.", axis(0), 44),
    ]
    full = "\n".join(c[2] for c in chunks)
    add(cur, "LONG", "4", "Orders", full, 1, sha="sha-long", chunks=chunks)
    r = search(conn, "leave of absence", embedder=AxisEmbedder(0), act_id=ACT, mode="hybrid", signals=True)[0]
    got = r["chunk_rows"]
    assert [c["chunk_no"] for c in got] == [1, 2, 3]                 # document order; chunk 201 is past the cap
    assert r["chunks_truncated"] is True
    assert [c["tokens"] for c in got] == [11, 22, 33]
    assert got[1]["lead_in"] == "(2) leave." and got[2]["lead_in"] is None
    assert got[1]["cosine"] == pytest.approx(1.0, abs=1e-6)
    assert got[0]["cosine"] == pytest.approx(0.0, abs=1e-6) and got[2]["cosine"] == pytest.approx(0.0, abs=1e-6)
    assert got[1]["kw_score"] > got[0]["kw_score"] and got[1]["kw_score"] > got[2]["kw_score"]
    assert r["cosine"] == pytest.approx(1.0, abs=1e-6)               # section cosine is the best chunk, cap does not apply to it


@needs_db
def test_signals_do_not_change_ranking(conn):
    cur = conn.cursor()
    add(cur, "S1", "1", "Alpha", "alpha bravo charlie delta echo", 1, embedding=tilted(0.0), sha="sha-1")
    add(cur, "S2", "2", "Bravo", "alpha bravo only here", 2, embedding=tilted(1.0), sha="sha-2")
    add(cur, "S3", "3", "Minerals", "Notes on feldspar and basalt.", 3, sha="sha-3", chunks=[
        (1, None, "Mineral notes on feldspar deposits.", tilted(4.0), 20),
        (2, None, "A second note on basalt.", axis(3), 21),
    ])
    off = search(conn, "alpha bravo charlie", embedder=AxisEmbedder(0), act_id=ACT, mode="hybrid", signals=False)
    on = search(conn, "alpha bravo charlie", embedder=AxisEmbedder(0), act_id=ACT, mode="hybrid", signals=True)
    assert [r["section_key"] for r in off] == [r["section_key"] for r in on]
    assert [r["rrf"] for r in off] == [r["rrf"] for r in on]
    assert [r["section_key"].split(":")[-1] for r in off] == ["S1", "S2", "S3"]
    for a, b in zip(off, on):
        assert set(a) == OLD_KEYS and set(OLD_KEYS) < set(b)          # signals only adds keys
        for k in OLD_KEYS:
            assert a[k] == b[k]


@needs_db
def test_source_gaps_and_stub_flags_exposed(conn):
    cur = conn.cursor()
    cur.execute("UPDATE acts SET load_notes=%s, load_status='partial_incomplete' WHERE act_id=%s", (Json(NOTES), ACT))
    stub = "This omitted xylophone provision is a stub."
    schedule = "The quartzite fee table is a schedule."
    add(cur, "STUB", "7", "Omitted", stub, 1, stub=True, sha="sha-stub")
    add(cur, "SCH", None, "FIRST SCHEDULE", schedule, 2, schedule=True, quarantined=True, sha="sha-sch")
    by = {r["section_key"].split(":")[-1]: r
          for r in search(conn, "xylophone quartzite", act_id=ACT, mode="fts", signals=True)}
    assert by["STUB"]["is_omitted_stub"] is True and by["STUB"]["is_schedule"] is False and by["STUB"]["quarantined"] is False
    assert by["STUB"]["chunked"] is False and by["STUB"]["act_id"] == ACT
    assert by["STUB"]["section_sha256"] == "sha-stub" and by["STUB"]["verbatim_chars"] == len(stub)
    assert by["SCH"]["is_schedule"] is True and by["SCH"]["quarantined"] is True and by["SCH"]["is_omitted_stub"] is False
    assert by["SCH"]["section_sha256"] == "sha-sch"
    assert _notes(by["STUB"]["load_notes"])["source_gaps"]["numbers"] == ["14", "15"]
    assert _notes(by["SCH"]["load_notes"])["source_gaps"] == NOTES["source_gaps"]
