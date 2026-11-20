"""Enrichment job tests. A fake provider is used, so nothing is ever sent anywhere."""
import json

import pytest

from backend.modules.legal_intelligence.corpus_indexing.pipeline import enrich
from backend.modules.legal_intelligence.corpus_indexing.pipeline.enrich import (
    Eligible, build_prompt, estimate, parse_situations, parse_summary, run_situations)

SRC = "Whoever demands dowry shall be punished with imprisonment for a term which may extend to six months."


def test_valid_situations_are_accepted():
    raw = json.dumps(["Someone asks my family for dowry before the wedding", "A groom demands gifts as a condition of marriage",
                      "A relative is pressuring us to hand over property at the marriage"])
    lines, why = parse_situations("Here you go:\n" + raw, SRC)
    assert why is None and len(lines) == 3


@pytest.mark.parametrize("raw,reason", [
    ("no json here", "no_json_array"),
    ("[not valid json", "no_json_array"),
    ('["only one", "only two"]', "wrong_count_2"),
    (json.dumps(["a b c"] * 6), "wrong_count_6"),
    (json.dumps(["x " * 40, "b", "c"]), "line_too_long"),
    ('{"a": 1}', "no_json_array"),
    (json.dumps([1, 2, 3]), "not_a_list_of_strings"),
])
def test_bad_shapes_are_rejected_not_repaired(raw, reason):
    lines, why = parse_situations(raw, SRC)
    assert lines is None and why == reason


def test_an_invented_number_rejects_the_whole_answer():
    raw = json.dumps(["Someone demands dowry and faces five years in prison", "A groom asks for 50000 rupees",
                      "A family is pressured before the wedding"])
    lines, why = parse_situations(raw, SRC)
    assert lines is None and why.startswith("invented_numbers")
    ok = json.dumps(["Dowry demanded and the punishment is up to six months", "Imprisonment for a dowry demand", "Pressure to give dowry"])
    assert parse_situations(ok, SRC)[1] is None                                  # a figure written as a word is not a number


def test_a_number_that_is_in_the_source_is_allowed():
    src = "A fine of 5000 rupees may be imposed under section 12."
    raw = json.dumps(["I was fined 5000 rupees", "Someone breaks the rule in section 12", "A fine is imposed"])
    assert parse_situations(raw, src)[1] is None


def test_summary_validation():
    good = " ".join(["The Act regulates dowry and bridal gifts and applies to citizens"] * 6)
    assert parse_summary(good, "THE DOWRY ACT\n1. Restriction on dowry")[0] is not None
    assert parse_summary("too short", "x")[1].startswith("wrong_length")
    assert parse_summary(good + " It was passed in 1999.", "THE DOWRY ACT")[1].startswith("invented_numbers")


def test_estimate_calls_nothing_and_scales_with_the_queue():
    items = [Eligible("v", "k", "h", "THE ACT", "1", "Heading", "word " * 100)] * 10
    e = estimate(items, 1.0, 2.0)
    assert e["sections"] == 10 and e["input_tokens"] > 0 and e["output_tokens"] == 1100 and e["estimated_usd"] > 0
    assert "estimated_usd" not in estimate(items)                                # no prices given -> no invented cost


def test_prompt_contains_the_rules_and_the_section_but_is_capped():
    big = Eligible("v", "k", "h", "THE ACT", "7", "Penalty", "x " * 10000)
    p = build_prompt(big)
    assert "Do not invent numbers" in p and "Section 7: Penalty" in p and len(p) < enrich.MAX_INPUT_CHARS + 1500


def test_provider_needs_an_explicit_key_variable(monkeypatch):
    monkeypatch.delenv("NOPE_KEY", raising=False)
    with pytest.raises(RuntimeError):
        enrich.OpenAICompatProvider("https://example.invalid/v1", "m", "NOPE_KEY")


# ------------------------------------------------------------------ against the database (synthetic Act, rolled back)
def _conn():
    try:
        from backend.database.postgresql import connect
        c = connect()
        c.cursor().execute("SELECT 1")
        return c
    except Exception:
        return None


db = pytest.mark.skipif(_conn() is None, reason="database not available")
ACT = "ZZ_TEST_ACT_ENRICH"


class FakeProvider(enrich.Provider):
    name = "fake"

    def __init__(self, answers):
        self.answers, self.calls = list(answers), 0

    def complete(self, prompt):
        self.calls += 1
        a = self.answers[min(self.calls - 1, len(self.answers) - 1)]
        if isinstance(a, Exception):
            raise a
        return a


GOOD = json.dumps(["A person is asked for dowry", "A family is pressured at the wedding", "Someone demands gifts as a condition"])


class NoCommit:
    """The code under test commits after each stored result (that is what makes it resumable). A test must never do
    that to the real database, so commit() is a no-op here and the final rollback really discards everything."""
    def __init__(self, c):
        self._c = c

    def commit(self):
        pass

    def __getattr__(self, name):
        return getattr(self._c, name)


@pytest.fixture()
def conn():
    real = _conn()
    c = NoCommit(real)
    cur = c.cursor()
    cur.execute("INSERT INTO acts (act_id,title,category,source) VALUES (%s,'THE ENRICH TEST ACT, 2000','Test','t')", (ACT,))
    for i, (heading, text, q, stub) in enumerate([("Penalty", "Whoever demands dowry shall be punished. " * 6, False, False),
                                                  ("Short title", "This Act may be called the Test Act. " * 6, False, False),
                                                  ("Tiny", "Short.", False, False),
                                                  ("Quarantined", "Whoever breaks this rule is liable. " * 6, True, False),
                                                  ("Repealed", "Omitted. " * 30, False, True)], 1):
        cur.execute("INSERT INTO sections (section_key,act_id,section_no,heading,ordinal,is_omitted_stub,quarantined) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (f"{ACT}:S{i}", ACT, str(i), heading, i, stub, q))
        cur.execute("INSERT INTO section_versions (version_id,section_key,version_no,text_verbatim,text_clean,section_sha256,hash_spec,is_current,heading) "
                    "VALUES (%s,%s,1,%s,%s,%s,'v1',true,%s)", (f"{ACT}:S{i}:v1", f"{ACT}:S{i}", text, text, f"hash{i}", heading))
    yield c
    real.rollback()
    real.close()


@db
def test_selection_skips_boilerplate_tiny_quarantined_and_stub_sections(conn):
    got = [e.section_key.split(":")[-1] for e in enrich.eligible_sections(conn, "ENRICH TEST")]
    assert got == ["S1"]


@db
def test_results_are_cached_and_a_second_run_costs_nothing(conn):
    prov = FakeProvider([GOOD])
    items = enrich.eligible_sections(conn, "ENRICH TEST")
    assert run_situations(conn, prov, items)["stored"] == 1 and prov.calls == 1
    assert enrich.eligible_sections(conn, "ENRICH TEST") == []                   # cached: nothing left to do
    cur = conn.cursor()
    cur.execute("SELECT lines, prompt_version FROM situations WHERE section_key=%s", (f"{ACT}:S1",))
    lines, pv = cur.fetchone()
    assert len(lines) == 3 and pv == enrich.SITUATIONS_PROMPT_VERSION
    cur.execute("UPDATE section_versions SET section_sha256='changed' WHERE section_key=%s", (f"{ACT}:S1",))   # the text changed
    assert len(enrich.eligible_sections(conn, "ENRICH TEST")) == 1                                           # so it is redone


@db
def test_a_rejected_answer_stores_nothing_and_provider_errors_stop_the_run_early(conn):
    items = enrich.eligible_sections(conn, "ENRICH TEST")
    bad = run_situations(conn, FakeProvider(["no json"]), items)
    assert bad["stored"] == 0 and bad["rejected"] == 1 and "no_json_array" in bad["reasons"]
    many = items * 8
    broken = FakeProvider([RuntimeError("quota exceeded")])
    out = run_situations(conn, broken, many, max_errors=3)
    assert out["errors"] == 3 and broken.calls == 3 and out["stored"] == 0       # stopped after 3, did not burn the queue
