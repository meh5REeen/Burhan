"""tests/evals/run_retrieval_eval.py: reading the free-text expectations, matching results, and writing the CSV back without touching the
user's own columns. No database and no model needed."""
import csv
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
SCRIPT = ROOT / "tests" / "evals" / "run_retrieval_eval.py"
CSV = ROOT / "tests" / "evals" / "retrieval_test_queries.csv"

spec = importlib.util.spec_from_file_location("run_retrieval_eval", SCRIPT)
ev = importlib.util.module_from_spec(spec)
sys.modules["run_retrieval_eval"] = ev
spec.loader.exec_module(ev)


def row(**kw):
    base = {"id": "Q", "group": "plain_question", "text": "t", "expected_act": "", "expected_section": "", "expected_verdict": ""}
    base.update(kw)
    return base


def res(title, no, sch=False):
    return {"act_title": title, "section_no": no, "is_schedule": sch, "heading": "h"}


def test_act_names_compare_without_punctuation_the_or_case():
    assert ev.act_matches("THE CONTRACT ACT, 1872", ev.variants("Contract Act 1872"))
    assert not ev.act_matches("THE CONTRACT ACT, 1872", ev.variants("Specific Relief Act 1877"))


def test_a_parenthesis_can_be_part_of_the_title_or_a_note():
    assert ev.act_matches("THE DOWRY AND BRIDAL GIFTS (RESTRICTION) ACT, 1976", ev.variants("Dowry and Bridal Gifts (Restriction) Act 1976"))      # part of the title
    assert ev.act_matches("Islamabad Capital Territory Child Marriage Restraint Act, 2025", ev.variants("Child Marriage Restraint Act (Islamabad and/or 1929)"))   # a note


def test_a_missing_year_is_tolerated():
    assert ev.act_matches("THE RAILWAYS ACT, 1890", ev.variants("Railways Act"))
    assert ev.act_matches("THE CONTRACT ACT, 1872", ev.variants("Contract Act 1999"))        # wrong year: the name still matches only without it
    assert not ev.act_matches("THE RAILWAYS LOCAL AUTHORITIES TAXATION ACT, 1941", ev.variants("Railways Act"))


def test_splitting_acts_only_outside_parentheses():
    assert ev.split_acts("Contract Act 1872 / Limitation Act 1908") == ["Contract Act 1872", "Limitation Act 1908"]
    assert ev.split_acts("Child Marriage Restraint Act (Islamabad and/or 1929)") == ["Child Marriage Restraint Act (Islamabad and/or 1929)"]
    assert ev.split_acts("Factories Act 1934 (hours) ; minimum wage notification (not an Act)") == ["Factories Act 1934 (hours)"]
    assert ev.split_acts("Sale of Goods Act 1930 + Contract Act 1872") == ["Sale of Goods Act 1930", "Contract Act 1872"]


def test_section_numbers_ranges_and_alphanumerics():
    assert ev.parse_sections("s.15, s.19")[0][1] == {"15", "19"}
    assert ev.parse_sections("s.489-F")[0][1] == {"489F"}
    assert ev.parse_sections("ss.106-116 area")[0][1] == {str(i) for i in range(106, 117)}
    assert ev.parse_sections("weekly / daily hours")[0][1] is None
    assert ev.parse_sections("Schedule I, Art. 115 (3 years)")[0][1] == "SCHEDULE"


def test_segments_are_bound_to_the_acts_they_name():
    e = ev.parse_expectation(row(expected_act="Registration Act 1908 / Transfer of Property Act 1882", expected_section="Registration s.17; TPA s.107"))
    assert [spec for _, spec in e.items] == [{"17"}, {"107"}]
    e = ev.parse_expectation(row(expected_act="Sale of Goods Act 1930 + Contract Act 1872", expected_section="s.55 (time of performance); SGA remedies"))
    assert [spec for _, spec in e.items] == [None, {"55"}]                  # "SGA remedies" names the first Act, so s.55 belongs to the second


def test_row_kinds():
    assert ev.parse_expectation(row(expected_act="(none)", expected_verdict="no_relevant_law_found")).kind == "none"
    assert ev.parse_expectation(row(expected_act="minimum wage notification (not an Act)", expected_verdict="outside_database")).kind == "none"
    assert ev.parse_expectation(row(expected_act="(no clear statute expected)", expected_verdict="needs_review")).kind == "na"
    assert ev.parse_expectation(row(group="known_gap", expected_act="Contract Act 1872", expected_section="NOT in corpus (76-123)", text="Contract Act section 100")).queried_section == "100"
    e = ev.parse_expectation(row(expected_act="(none or Electronic Transactions Ordinance 2002)", expected_verdict="no_relevant_law_found"))
    assert e.kind == "none" and e.accept and ev.act_matches("THE ELECTRONIC TRANSACTIONS ORDINANCE, 2002", e.accept[0])


def test_hit_requires_act_and_section_and_schedule_expectations_need_a_schedule():
    e = ev.parse_expectation(row(expected_act="Contract Act 1872", expected_section="s.27"))
    assert ev.result_hits(res("THE CONTRACT ACT, 1872", "27"), e)
    assert not ev.result_hits(res("THE CONTRACT ACT, 1872", "28"), e)
    assert not ev.result_hits(res("THE PARTNERSHIP ACT, 1932", "27"), e)
    e = ev.parse_expectation(row(expected_act="Limitation Act 1908", expected_section="Schedule I, Art. 115"))
    assert ev.result_hits(res("THE LIMITATION ACT, 1908", None, sch=True), e)
    assert not ev.result_hits(res("THE LIMITATION ACT, 1908", "5"), e)


def test_rank_is_position_of_first_hit_and_act_only_rank():
    e = ev.parse_expectation(row(expected_act="Contract Act 1872", expected_section="s.27"))
    results = [res("THE PARTNERSHIP ACT, 1932", "1"), res("THE CONTRACT ACT, 1872", "11"), res("THE CONTRACT ACT, 1872", "27")]
    assert ev.rank_of(results, e) == 3 and ev.rank_of(results, e, act_only=True) == 2


def test_judge_none_rows_use_the_similarity_cut_and_accepted_acts():
    e = ev.parse_expectation(row(expected_act="(none)", expected_verdict="no_relevant_law_found"))
    low = [{**res("X", "1"), "sim": 0.40}]
    high = [{**res("X", "1"), "sim": 0.70}]
    assert ev.judge(row(), e, low, 3, 0.55, None, False)["pass"] == "yes"
    out = ev.judge(row(), e, high, 3, 0.55, None, False)
    assert out["pass"] == "no" and "confident_match" in out["miss_reason"]


def test_judge_known_gap_fails_only_when_the_section_is_returned_as_real_text():
    e = ev.parse_expectation(row(group="known_gap", expected_act="Contract Act 1872", expected_section="NOT in corpus", text="Contract Act section 100"))
    real = [{**res("THE CONTRACT ACT, 1872", "100"), "sim": 0.6, "is_stub": False}]
    stub = [{**res("THE CONTRACT ACT, 1872", "100"), "sim": 0.6, "is_stub": True}]
    assert ev.judge(row(), e, real, 3, 0.55, None, False)["pass"] == "no"
    assert ev.judge(row(), e, stub, 3, 0.55, None, False)["pass"] == "yes"
    assert ev.judge(row(), e, [{**res("THE CONTRACT ACT, 1872", "73"), "sim": 0.6, "is_stub": False}], 3, 0.55, None, False)["pass"] == "yes"


def test_judge_find_row_pass_cut_and_rank_text():
    e = ev.parse_expectation(row(expected_act="Contract Act 1872", expected_section="s.27"))
    r = [{**res("A", "1"), "sim": 0.6}, {**res("THE CONTRACT ACT, 1872", "27"), "sim": 0.6}, {**res("B", "2"), "sim": 0.5}, {**res("C", "3"), "sim": 0.5}]
    assert ev.judge(row(), e, r, 3, 0.55, None, False) == {"rank_of_expected": "2", "pass": "yes", "miss_reason": ""}
    assert ev.judge(row(), e, r[:1], 3, 0.55, None, False)["rank_of_expected"] == ">10"


def test_no_results_for_a_query_without_latin_words_is_explained():
    e = ev.parse_expectation(row(expected_act="Contract Act 1872", expected_section="s.11"))
    out = ev.judge(row(), e, [], 3, 0.55, ("S:1", 0.61), True)
    assert out["pass"] == "no" and "no Latin words" in out["miss_reason"] and "0.610" in out["miss_reason"]


def test_csv_roundtrip_keeps_other_columns_bom_and_line_endings(tmp_path):
    src = tmp_path / "q.csv"
    src.write_bytes(b"id,text,notes,pass\r\nQ1,\"a, b\",\"has \"\"quote\"\"\",\r\nQ2,\xd8\xa7,x,\r\n")
    rows, fields, meta = ev.read_csv(src)
    assert meta == {"bom": False, "newline": "\r\n"}
    rows[0]["pass"] = "yes"
    fields.append("extra")
    rows[0]["extra"] = "e"
    ev.write_csv(src, rows, fields, meta)
    raw = src.read_bytes()
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    back = list(csv.DictReader(raw.decode("utf-8").splitlines(), delimiter=","))
    assert back[0]["text"] == "a, b" and back[0]["notes"] == 'has "quote"' and back[0]["pass"] == "yes" and back[1]["text"] == "ا"


@pytest.mark.skipif(not CSV.exists(), reason="the CSV is not present")
def test_every_row_of_the_real_csv_parses_to_a_known_kind():
    rows, fields, _ = ev.read_csv(CSV)
    assert len(rows) >= 80 and {"text", "expected_act", "expected_section", "pass", "miss_reason", "comments"} <= set(fields)
    kinds = {ev.parse_expectation(r).kind for r in rows}
    assert kinds <= {"find", "none", "known_gap", "na"}
    for r in rows:
        e = ev.parse_expectation(r)
        if e.kind == "find":
            assert e.items, r["id"]                      # a 'find' row always has at least one Act to look for
