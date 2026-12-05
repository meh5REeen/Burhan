"""Stages 4b + 5 tests: block classification and section parsing."""
import json

import pytest

from backend.modules.legal_intelligence.corpus_indexing.pipeline import config
from backend.modules.legal_intelligence.corpus_indexing.pipeline.runner import run_act
from backend.modules.legal_intelligence.corpus_indexing.pipeline.sections import (
    classify_line, expand, is_schedule_heading, num_key, parse_contents, parse_structure)

_i = {"n": 0}


def ln(text, bold=0.0, page=2, kind="body"):
    _i["n"] += 1
    return {"page": page, "block": 0, "line": _i["n"], "bbox": [72, 100, 400, 110], "text": text, "raw_text": text,
            "size": 12.0, "markers": [], "bold": bold, "kind": kind}


def front(*texts):
    return [ln(t, page=1, kind="front_matter") for t in texts]


# ---------- block classification ----------
def test_block_kinds():
    assert classify_line("THE GOVERNMENT TRADING TAXATION ACT, 1926") == "TITLE"
    assert classify_line("ACT No. III OF 1926") == "ACT_NO"
    assert classify_line("[24th February, 1926]") == "ASSENT_DATE"
    assert classify_line("An Act to determine the liability of certain Governments") == "LONG_TITLE"
    assert classify_line("WHEREAS it is expedient to determine") == "PREAMBLE"
    assert classify_line("It is hereby enabled as follow:") == "ENACTING"      # official typo is not corrected
    assert classify_line("PART II") == "PART" and classify_line("CHAPTER IV") == "PART"
    assert classify_line("This is ordinary section text") is None


def test_schedule_heading_must_look_like_a_heading():
    assert is_schedule_heading("THE SCHEDULE") and is_schedule_heading("FIRST SCHEDULE")
    assert not is_schedule_heading("Schedule.")                                 # a mention inside a section
    assert is_schedule_heading({"text": "Schedule", "bold": 1.0})


def test_number_ranges_and_keys():
    assert expand("4", "to", "8") == ["4", "5", "6", "7", "8"] and expand("4", "and", "5") == ["4", "5"]
    assert expand("12-B", None, None) == ["12B"]
    assert num_key("3A") < num_key("3AA") < num_key("4") and num_key("2") < num_key("3A")


# ---------- contents ----------
def test_contents_split_layout_and_ranges():
    f = front("THE TEST ACT, 1926", "CONTENTS", "1.", "Short title", "2.", "Definitions", "3A.", "Inserted", "4 to 6.", "Omitted")
    c = parse_contents(f)
    assert c["found"] and c["section_numbers"] == ["1", "2", "3A", "4", "5", "6"] and c["title"] == "THE TEST ACT, 1926"


# ---------- section parsing ----------
def body_of(*items):
    return [ln(t, b) for t, b in items]


def test_two_sections_with_subsections_and_provisos_stay_inside_their_section():
    lines = front("THE TEST ACT, 1926", "CONTENTS", "1.", "Short title", "2.", "Definitions") + body_of(
        ("THE TEST ACT, 1926", 1), ("WHEREAS it is expedient;", 0), ("It is hereby enabled as follow:", 0),
        ("1. Short title.—(1) This Act may be called the Test Act.", 0.3), ("(2) It extends to Pakistan.", 0),
        ("2. Definitions.—In this Act,", 0.3), ("(a)", 0), ("“foo” means bar;", 0), ("Provided that nothing", 0))
    s = parse_structure(lines)
    assert [x["section_no"] for x in s["sections"]] == ["1", "2"] and s["contents_check"]["status"] == "match"
    s1, s2 = s["sections"]
    assert s1["heading"] == "Short title" and [k["label"] for k in s1["children"]] == ["1", "2"]
    assert "(a) “foo” means bar;" in s2["text_verbatim"]                 # lone label merged with its clause
    assert [k["label"] for k in s2["children"]] == ["a", "Provided"]               # proviso is a child, not a section
    assert [p["kind"] for p in s["preamble"]][:3] == ["TITLE", "PREAMBLE", "ENACTING"]
    assert "enabled as follow" in s["preamble"][2]["text"]                          # typo kept


def test_whole_section_substitution_wrapper_is_flagged_not_part_of_the_number():
    lines = body_of(("1. Short.—(1) text", 0.3), ("⟦2⟧[2. Definitions.—In this Act, x.]", 0.3))
    lines[1]["markers"] = [2]
    s = parse_structure(lines)
    s2 = s["sections"][1]
    assert s2["section_no"] == "2" and s2["wrapper_marker"] == 2 and s2["wholly_wrapped"] is True


def test_sequence_must_increase_and_bad_hits_are_reported_not_accepted():
    lines = body_of(("1. One.—a", 0.3), ("2. Two.—b", 0.3), ("1. Looks like a section.—c", 0.3),
                    ("1965. Year at line start.—d", 0.3), ("3. Three.—e", 0.3))
    s = parse_structure(lines)
    assert [x["section_no"] for x in s["sections"]] == ["1", "2", "3"]
    assert {r["why"] for r in s["rejected_candidates"]} == {"not_increasing", "suspicious_jump"}


def test_a_year_cannot_be_the_first_section():
    s = parse_structure(body_of(("1965. In the year.—x", 0.3), ("1. Short title.—y", 0.3)))
    assert [x["section_no"] for x in s["sections"]] == ["1"]


def test_non_bold_list_items_are_not_sections_but_a_listed_wrapped_one_is():
    f = front("CONTENTS", "1.", "One", "2.", "Two")
    lines = f + body_of(("1. One.—a", 0.3), ("2. The Institution shall report yearly", 0.0), ("3. not listed, not bold", 0.0))
    s = parse_structure(lines)
    assert [x["section_no"] for x in s["sections"]] == ["1", "2"]                  # 2 is listed in the contents


def test_omitted_stub_and_range_stub_keep_numbering_continuous():
    lines = body_of(("1. One.—a", 0.3), ("2. [Repeal.] Omitted by the Ordinance, 1981", 0.0), ("3 to 5. ⟦9⟧[Omitted]", 0.3),
                    ("6. Six.—z", 0.3))
    s = parse_structure(lines)
    assert [x["covers"] for x in s["sections"]] == [["1"], ["2"], ["3", "4", "5"], ["6"]]
    assert [x["is_omitted_stub"] for x in s["sections"]] == [False, True, True, False]


def test_marker_glued_to_number_and_split_layout():
    lines = body_of(("⟦1⟧4. Valuation of relief.—text", 0.9), ("5.", 1.0), ("Penalty", 1.0), ("Whoever does it.", 0))
    s = parse_structure([ln("1. One.—a", 0.3), ln("2. Two.—a", 0.3), ln("3. Three.—a", 0.3)] + lines)
    assert [x["section_no"] for x in s["sections"]][-2:] == ["4", "5"]
    assert s["sections"][-1]["heading"] == "Penalty"


def test_inserted_sections_are_in_order_and_part_headings_form_the_path():
    lines = body_of(("PART I", 0), ("PRELIMINARY", 1), ("1. One.—a", 0.3), ("PART II", 0), ("GENERAL", 1),
                    ("2. Two.—b", 0.3), ("2A. Inserted.—c", 0.3), ("3. Three.—d", 0.3))
    s = parse_structure(lines)
    assert [x["section_no"] for x in s["sections"]] == ["1", "2", "2A", "3"]
    assert s["sections"][0]["hierarchy_path"] == ["PART I — PRELIMINARY"]
    assert s["sections"][1]["hierarchy_path"] == ["PART II — GENERAL"] == s["sections"][3]["hierarchy_path"]
    assert "PART II" not in s["sections"][0]["text_verbatim"]                       # heading is not section text


def test_schedule_is_its_own_record_and_numbered_items_in_it_are_not_sections():
    lines = body_of(("1. One.—a", 0.3), ("2. Two.—b", 0.3), ("THE SCHEDULE", 1), ("1. Item one in the schedule", 0.4),
                    ("2. Item two", 0.4))
    s = parse_structure(lines)
    assert [x["section_no"] for x in s["sections"]] == ["1", "2"]
    assert len(s["schedules"]) == 1 and "Item two" in s["schedules"][0]["text_verbatim"]


def test_contents_mismatch_and_inserted_not_in_contents_are_distinguished():
    f = front("CONTENTS", "1.", "A", "2.", "B", "3.", "C")
    s = parse_structure(f + body_of(("1. A.—x", 0.3), ("2. B.—x", 0.3), ("2A. New.—x", 0.3)))
    cc = s["contents_check"]
    # section 3 is listed but no heading for it exists anywhere in the body: a gap in the source PDF, recorded as such (never invented)
    assert cc["missing_from_parse"] == [] and cc["absent_from_pdf"] == ["3"] and cc["inserted_not_in_contents"] == ["2A"]
    s = parse_structure(f + body_of(("1. A.—x", 0.3), ("2. B.—x", 0.3), ("2A. New.—x", 0.3), ("3. C.—x", 0.3)))
    assert s["contents_check"]["status"] == "match_with_inserted"


def test_footnotes_never_leak_into_section_text():
    lines = body_of(("1. One.—text here", 0.3))
    lines.append(ln("⟦1⟧Subs. by Act 5 of 1990", kind="footnote"))
    assert "Subs." not in parse_structure(lines)["sections"][0]["text_verbatim"]


# ---------- real data ----------
GTTA = config.DATASETS_DIR / "ExciseTaxation Laws" / "Government Trading Taxation Act, 1926.pdf"
ELEC = config.DATASETS_DIR / "Electricity Act, 1910.pdf"


@pytest.mark.skipif(not GTTA.exists(), reason="corpus not present")
def test_government_trading_taxation_act_matches_the_plans_example(tmp_path):
    r = run_act(GTTA, config.DATASETS_DIR, tmp_path)
    s = json.loads((tmp_path / r["dir"] / "structure.json").read_text(encoding="utf-8"))
    assert s["contents_check"]["status"] == "match" and [x["section_no"] for x in s["sections"]] == ["1", "2"]
    kinds = [p["kind"] for p in s["preamble"]]
    assert kinds[:2] == ["TITLE", "ACT_NO"] and "LONG_TITLE" in kinds and "PREAMBLE" in kinds and "ENACTING" in kinds
    s2 = s["sections"][1]
    assert s2["wrapper_marker"] == 2 and s2["wholly_wrapped"] and s2["markers"]       # whole-section substitution
    assert "⟦1⟧" in "\n".join(p["text"] for p in s["preamble"])             # preamble markers kept verbatim


@pytest.mark.skipif(not ELEC.exists(), reason="corpus not present")
def test_electricity_act_parts_schedule_and_count(tmp_path):
    r = run_act(ELEC, config.DATASETS_DIR, tmp_path)
    s = json.loads((tmp_path / r["dir"] / "structure.json").read_text(encoding="utf-8"))
    assert s["contents_check"]["status"] in ("match", "match_with_inserted")
    assert [x["section_no"] for x in s["sections"]][:3] == ["1", "2", "3"] and s["schedules"]
    assert s["sections"][0]["hierarchy_path"] and s["sections"][0]["hierarchy_path"][0].startswith("PART I")
    assert s["sections"][0]["heading"] == "Short title, extent and commencement"
