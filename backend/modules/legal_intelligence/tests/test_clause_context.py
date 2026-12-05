"""What the model is shown for one clause. The tokenizer is a word split, except the one test that reads a real section."""
import pytest

from backend.modules.legal_intelligence.compliance.config import JudgeConfig
from backend.modules.legal_intelligence.compliance.context import (
    applicability_blocks, build_blocks, content_cap, matching_terms, render_parts, select_parts, token_count, _fit_applicability, _grants,
)
from backend.modules.legal_intelligence.compliance.messages import NO_EXTENT
from backend.modules.legal_intelligence.compliance.types import Candidate, Chunk, ClauseInput, ContextBlock


class _Tok:
    def __call__(self, texts, add_special_tokens=False):
        return {"input_ids": [t.split() for t in texts]}


class Words:
    """One token per whitespace-separated word. Same shape as embedder.model.tokenizer."""
    def __init__(self):
        self.model = self
        self.tokenizer = _Tok()


def cand(key="A:S1", **kw) -> Candidate:
    base = dict(section_key=key, version_id=key + ":v1", act_id="A", act_title="The Test Act", section_no="1",
                heading="Hours", category="Labour", is_schedule=False, is_omitted_stub=False, text_flag=None,
                load_status="complete", source_gaps=None, section_sha256="sha", section_chars=40, chunked=False,
                cosine=0.8, kw_rank=1, kw_score=0.2, rrf=0.1, chunks=())
    base.update(kw)
    return Candidate(**base)


class Conn:
    """Serves verbatim text, and nothing else, for build_blocks."""
    def __init__(self, versions):
        self.versions = versions
        self.sql = ""

    def cursor(self):
        return self

    def execute(self, sql, args=None):
        self.sql = sql
        self.args = args

    def fetchall(self):
        if "section_chunks" in self.sql:
            return []
        vids = self.args[0]
        return [(vid, self.versions.get(vid, ("", ""))[0], self.versions.get(vid, ("", ""))[1]) for vid in vids]


def chunk(no, body, cosine, total=6, lead=None, kw_rank=None, tokens=None):
    return Chunk(no, total, lead, body, tokens if tokens is not None else len(body.split()), cosine=cosine, kw_rank=kw_rank)


def test_token_count_uses_the_embedder_tokenizer():
    assert token_count(Words(), ["one two", "three"]) == [2, 1]
    assert content_cap(900, JudgeConfig()) == int((900 - 64) / 1.15)


def test_short_section_is_shown_whole_and_verbatim():
    text = "No adult shall work more than nine hours."
    c = cand()
    block = build_blocks(Conn({c.version_id: (text, text)}), [c], Words(), JudgeConfig())[0]
    assert block.shown_text == text and block.is_partial is False and block.text_kind == "verbatim_section"
    assert block.tokens == len(text.split())


def test_is_partial_is_false_only_when_everything_is_shown():
    whole = "alpha beta gamma delta"
    chunks = (chunk(1, "alpha beta", 0.2, total=2), chunk(2, "gamma delta", 0.9, total=2))
    long = "word " * 80
    full = cand(key="A:FULL", chunked=True, chunks=chunks, version_id="A:FULL:v1")
    # verbatim does not fit, but both clean parts do: everything stored as chunks is shown
    shown = build_blocks(Conn({full.version_id: (long, long)}), [full], Words(), JudgeConfig(token_margin=0, per_section_tokens=40, context_tokens=40))[0]
    assert shown.is_partial is False and shown.parts_shown == (1, 2) and "alpha beta" in shown.shown_text and "gamma delta" in shown.shown_text
    tight = build_blocks(Conn({full.version_id: (long, long)}), [full], Words(), JudgeConfig(token_margin=0, per_section_tokens=4, context_tokens=4))[0]
    assert tight.is_partial is True and tight.parts_shown != (1, 2)


def test_priority_picks_best_then_chunk_1_and_returns_document_order():
    chunks = [
        chunk(1, "one", 0.1, tokens=10), chunk(2, "two", 0.2, tokens=10, kw_rank=1), chunk(3, "three", 0.05, tokens=10),
        chunk(4, "four", 0.4, tokens=10), chunk(5, "five", 0.9, tokens=10), chunk(6, "six", 0.8, tokens=10),
    ]
    assert select_parts(chunks, 20) == [1, 5]                 # best (5), then chunk 1
    assert select_parts(chunks, 50) == [1, 2, 4, 5, 6]        # keyword hit on 2 before the leftover part 3
    assert select_parts(chunks, 100) == [1, 2, 3, 4, 5, 6]    # everything comes back in document order


def test_gap_markers_name_missing_parts_and_adjacent_parts_have_none():
    chunks = [chunk(n, f"body {n}", 0.1, total=4) for n in (1, 2, 3, 4)]
    adjacent = render_parts(chunks, [1, 2])
    assert "[... part(s) 3-4 not shown ...]" in adjacent
    assert "not shown" not in adjacent.split("body 1")[1].split("body 2")[0]
    gapped = render_parts(chunks, [1, 4])
    assert "[... part(s) 2-3 not shown ...]" in gapped
    middle = render_parts(chunks, [2, 3])
    assert "[... part(s) 1-1 not shown ...]" in middle and "[... part(s) 4-4 not shown ...]" in middle
    assert "not shown" not in middle.split("body 2")[1].split("body 3")[0]


def test_lead_in_is_rendered_as_context():
    chunks = [chunk(1, "the operative words", 0.5, total=1, lead="(1) scope.")]
    assert render_parts(chunks, [1]) == "[context: (1) scope.]\nthe operative words"


def test_an_oversize_chunk_is_truncated_and_marked_partial():
    body = "Alpha sentence here. " + " ".join(f"w{i}" for i in range(30))
    ch = chunk(1, body, 0.9, total=1)
    c = cand(chunked=True, chunks=(ch,), section_chars=len(body))
    block = build_blocks(Conn({c.version_id: (body, body)}), [c], Words(), JudgeConfig(token_margin=0, per_section_tokens=12, context_tokens=12))[0]
    assert block.is_partial is True and block.shown_text.endswith("[truncated]")
    assert "Alpha sentence here." in block.shown_text and "w29" not in block.shown_text


def test_shown_text_stays_within_the_budget_plus_the_margin():
    chunks = tuple(chunk(n, " ".join(f"s{n}w{i}" for i in range(200)), 0.9 - n / 10, total=4) for n in (1, 2, 3, 4))
    cands = [cand(key=f"A:S{n}", version_id=f"A:S{n}:v1", cosine=0.9 - n / 10, chunked=True, chunks=chunks) for n in (1, 2, 3)]
    versions = {c.version_id: (" ".join(ch.body for ch in chunks), "") for c in cands}
    cfg = JudgeConfig()
    blocks = build_blocks(Conn(versions), cands, Words(), cfg)
    assert blocks
    assert all(b.tokens <= cfg.per_section_tokens + cfg.token_margin for b in blocks)
    assert sum(b.tokens for b in blocks) <= cfg.context_tokens + cfg.token_margin


def test_spare_budget_goes_to_the_highest_cosine_first():
    high = cand(key="A:HIGH", cosine=0.9)
    low = cand(key="A:LOW", cosine=0.4)
    cfg = JudgeConfig(per_section_tokens=40, context_tokens=100, token_margin=0)
    assert _grants([low, high], [100, 100], cfg) == [40, 60]


def test_definition_match_is_a_word_boundary_not_a_substring():
    terms = [("work", "labour"), ("worker", "a person employed"), ("payment", "money paid"), ("act", "statute")]
    clause = "The worker shall receive payment for the work."
    got = [term for term, _ in matching_terms(terms, clause)]
    assert got == ["payment", "worker", "work"]          # longest term first; "act" is under 4 characters
    assert matching_terms([("pay", "money"), ("employ", "hire")], "payment to an employee") == []


def test_budget_drops_xrefs_before_definitions_before_extent():
    def block(key, kind, words):
        text = " ".join(f"{kind}{i}" for i in range(words))
        return ContextBlock(key, kind, text, False, (1,), 1, words, kind), words

    kept = _fit_applicability([block("e", "extent", 200), block("d", "definitions", 200), block("x", "xref", 300)])
    assert [b.text_kind for b in kept] == ["extent", "definitions"]
    kept = _fit_applicability([block("e", "extent", 200), block("d", "definitions", 500), block("x", "xref", 50)])
    assert [b.text_kind for b in kept] == ["extent"]


class AppConn:
    def __init__(self, extent, definitions, xrefs):
        self.extent, self.definitions, self.xrefs = extent, definitions, xrefs
        self.sql = ""

    def cursor(self):
        return self

    def execute(self, sql, args=None):
        self.sql = sql

    def fetchall(self):
        if "FROM definitions" in self.sql:
            return self.definitions
        if "FROM xrefs" in self.sql:
            return self.xrefs
        return self.extent


def test_an_act_with_no_extent_section_gets_the_fixed_note_and_not_section_one():
    c = cand()
    extent = [("A", "A:S1", "Short title", 1, "1", "The Test Act", "This Act may be called the Test Act.")]
    blocks = applicability_blocks(AppConn(extent, [], []), [c], ClauseInput("c", "The worker shall work."), Words(), JudgeConfig())
    assert len(blocks) == 1 and blocks[0].shown_text == NO_EXTENT and blocks[0].text_kind == "note"
    assert "called the Test Act" not in blocks[0].shown_text


# ---------------------------------------------------------------- a real chunked section
def _conn():
    try:
        from backend.database.postgresql import connect
        c = connect()
        c.cursor().execute("SELECT 1")
        return c
    except Exception:
        return None


needs_db = pytest.mark.skipif(_conn() is None, reason="database not available")


@needs_db
def test_a_real_chunked_section_reports_its_chunk_count_as_parts_total():
    conn = _conn()
    cur = conn.cursor()
    cur.execute("""SELECT v.version_id, v.section_key, s.section_no, coalesce(s.heading, ''), a.title, a.act_id, a.category,
                          (SELECT count(*) FROM section_chunks c WHERE c.version_id = v.version_id) AS n
                   FROM section_versions v
                   JOIN sections s USING (section_key)
                   JOIN acts a ON a.act_id = s.act_id
                   WHERE v.is_current AND v.chunked
                   ORDER BY (a.title ILIKE '%%standing order%%') DESC,
                            (a.title ILIKE '%%criminal procedure%%' AND s.heading ILIKE '%%schedule ii%%') DESC,
                            n DESC
                   LIMIT 1""")
    vid, key, no, heading, title, act_id, category, n = cur.fetchone()
    assert n and n > 1
    c = cand(key=key, version_id=vid, act_id=act_id, act_title=title, section_no=no, heading=heading, category=category,
             chunked=True, is_schedule=True, section_chars=100000)
    block = build_blocks(conn, [c], Words(), JudgeConfig(token_margin=0, per_section_tokens=80, context_tokens=80))[0]
    assert block.parts_total == n and block.is_partial is True and block.parts_shown
    conn.rollback()
    conn.close()
