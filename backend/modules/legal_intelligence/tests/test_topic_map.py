"""Clause-topic map (compliance/topics.py): detection on clause wording, ordering and limits, config switch.
No database, except the last test, which checks every mapped key against the corpus and is skipped without one."""
import pytest

from backend.modules.legal_intelligence.compliance.config import JudgeConfig
from backend.modules.legal_intelligence.compliance.topics import MAX_SECTIONS, TOPICS, detect, sections_for


def _names(text: str) -> set[str]:
    return {t.name for t in detect(text)}


def test_non_compete_in_contract_wording_maps_to_restraint_of_trade():
    keys = sections_for("After leaving, the Employee shall not join any competitor of the Company for two years.")
    assert keys[0] == "CONTRACT_ACT_1872:S27"


def test_salary_deduction_maps_to_payment_of_wages():
    keys = sections_for("The Company may deduct up to half of the monthly salary for any damage to equipment.")
    assert "THE_PAYMENT_OF_WAGES_ACT_1936:S7" in keys or "THE_PAYMENT_OF_WAGES_ACT_1936:S10" in keys


def test_employment_notice_maps_to_standing_orders_but_a_generic_notice_clause_does_not():
    assert "termination of employment, notice and probation" in _names(
        "Either party may terminate the employment by giving one month's notice.")
    assert "termination of employment, notice and probation" not in _names(
        "All notices under this Agreement shall be sent to the addresses above.")


def test_lease_topics_need_a_lease_context():
    assert "lease: notice, termination and eviction" in _names("The tenant shall vacate the premises after one month's notice.")
    assert "lease: notice, termination and eviction" not in _names("The buyer may give notice of any defect.")


def test_document_type_supplies_the_context_the_clause_leaves_out():
    text = "Either party may end this contract with one month's notice."
    assert "termination of employment, notice and probation" not in _names(text)
    assert "termination of employment, notice and probation" in {t.name for t in detect(text, "employment")}
    assert "lease: notice, termination and eviction" in {t.name for t in detect(text, "tenancy")}


def test_rent_payment_is_not_taken_for_wages():
    assert not any(n.startswith("wages") for n in _names("The Tenant agrees to pay rent of PKR 30,000 per month."))


def test_unrelated_clause_maps_to_nothing():
    assert sections_for("This Agreement is made in two copies, one for each party.") == []


def test_several_topics_get_their_lead_section_before_second_sections_and_are_capped():
    text = ("The Employee shall not work for a competitor, shall indemnify the Company, and the Company may deduct "
            "fines from wages; disputes go to arbitration and time is of the essence.")
    keys = sections_for(text)
    assert len(keys) == MAX_SECTIONS
    assert len(keys) == len(set(keys))
    assert "CONTRACT_ACT_1872:S27" in keys and "CONTRACT_ACT_1872:S124" in keys


def test_every_topic_has_sections_and_valid_keys():
    for topic in TOPICS:
        assert topic.sections, topic.name
        for key in topic.sections:
            act, _, sec = key.partition(":")
            assert act and sec.startswith("S"), key


def test_topic_map_is_off_by_default_and_switchable(monkeypatch):
    monkeypatch.delenv("JUDGE_TOPIC_MAP", raising=False)
    assert JudgeConfig.from_env(provider="fake").topic_map is False
    monkeypatch.setenv("JUDGE_TOPIC_MAP", "1")
    monkeypatch.setenv("JUDGE_TOPIC_WEIGHT", "2")
    config = JudgeConfig.from_env(provider="fake")
    assert config.topic_map is True and config.topic_weight == 2.0


def test_every_mapped_section_exists_in_the_corpus():
    try:
        from backend.database.postgresql import connect
        conn = connect()
    except Exception:
        pytest.skip("no database")
    keys = sorted({k for t in TOPICS for k in t.sections})
    cur = conn.cursor()
    cur.execute("""SELECT v.section_key FROM section_versions v JOIN sections s USING (section_key)
                   WHERE v.is_current AND v.text_clean <> '' AND NOT s.quarantined AND NOT s.is_omitted_stub
                     AND v.section_key = ANY(%s)""", (keys,))
    found = {r[0] for r in cur.fetchall()}
    assert sorted(set(keys) - found) == []
