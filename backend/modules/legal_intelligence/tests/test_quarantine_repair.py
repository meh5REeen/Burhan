"""The fixes that released sections from quarantine: footnote start, adjacent-page footnotes, unclosed brackets, glued stamps, sub-sections
typed as sections, part titles swallowed into headings."""
from backend.modules.legal_intelligence.corpus_indexing.pipeline.amend_stage import _adjacent_aliases
from backend.modules.legal_intelligence.corpus_indexing.pipeline.amendments import clean, parse_brackets, tidy
from backend.modules.legal_intelligence.corpus_indexing.pipeline.denoise import _TRAILING_STAMP
from backend.modules.legal_intelligence.corpus_indexing.pipeline.footnotes import footnote_start
from backend.modules.legal_intelligence.corpus_indexing.pipeline.gate import flaggable
from backend.modules.legal_intelligence.corpus_indexing.pipeline.sections import _ROMAN_PART, _heading_matches, parse_contents


def test_a_footnote_typed_as_digit_then_S_dot_is_a_footnote():
    assert footnote_start("7S. 13 ins. by A. O., 1937.")[0] == 7
    assert footnote_start("2Subs. by Act X.")[0] == 2
    assert footnote_start("5A. Something in a table") is None                       # a section number is not a footnote


def test_a_marker_whose_footnote_is_on_the_next_page_is_paired_only_when_unique():
    unit = {"nodes": [{"type": "unlinked", "page": 10, "marker": 1}]}
    result = {"issues": [{"kind": "footnote_without_node", "page": 11, "number": 1}], "preamble": {"nodes": []}, "sections": [unit]}
    assert _adjacent_aliases(result) == {(10, 1): (11, 1)}
    result["issues"].append({"kind": "footnote_without_node", "page": 9, "number": 1})        # two candidates: ambiguous, so no pairing
    assert _adjacent_aliases(result) == {}


def test_an_unclosed_omission_span_keeps_its_words_when_asked():
    root, _ = parse_brackets("keep this ⟦6⟧[or the Air Force Act, 1953. and more words", [(6, 1)], 1)
    omit = {(1, 6)}
    assert "or the Air Force Act" not in clean(root, omit)                            # old behaviour: swallowed to the end
    assert "or the Air Force Act, 1953. and more words" in tidy(clean(root, omit, keep_unclosed=True))


def test_a_flaggable_section_needs_real_text_unless_it_is_a_stub():
    assert flaggable({"clean": "x" * 60, "nodes": []}, False)
    assert not flaggable({"clean": "1980 (X of 1980), s. 7.", "nodes": []}, False)         # a footnote fragment, not a section
    assert flaggable({"clean": "", "nodes": []}, True)


def test_a_portal_date_stamp_glued_to_a_table_cell_is_found():
    m = _TRAILING_STAMP.match("*] Date: 03-02-2025")
    assert m and m["head"] == "*]" and m["d"] == "03"
    assert _TRAILING_STAMP.match("Date: 03-02-2025") is None                          # a whole-line stamp is handled elsewhere


def test_a_roman_part_title_is_recognised_without_the_word_part():
    assert _ROMAN_PART.match("II.—RIGHTS TO PENSIONS")
    assert _ROMAN_PART.match("IV.– NULLITY OF MARRIAGE")
    assert not _ROMAN_PART.match("2. It extends to the whole of Pakistan.")


def test_contents_headings_are_read_in_split_layout_and_matched_word_for_word():
    front = [{"text": t} for t in ["CONTENTS", "1.", "Short title", "2.", "Definitions", "3.", "The Academy"]]
    c = parse_contents(front)
    assert c["headings"] == {"1": "Short title", "2": "Definitions", "3": "The Academy"}
    assert _heading_matches("Definitions.—In this Ordinance", "Definitions")
    assert not _heading_matches("It extends to the whole of Pakistan.", "Definitions")


# ---------- sections the strict grammar missed (found only between their neighbours, only when the contents page lists them) ----------
from backend.modules.legal_intelligence.tests.test_phase2_sections import front, ln  # noqa: E402
from backend.modules.legal_intelligence.corpus_indexing.pipeline.sections import parse_structure  # noqa: E402


def _body(*items):
    return [ln(t, bold=b) for t, b in items]


def test_a_heading_with_a_star_or_without_a_full_stop_is_found_when_the_contents_lists_it():
    f = front("CONTENTS", "1.", "A", "2.", "B", "3.", "C", "4.", "D")
    s = parse_structure(f + _body(("1. A.\u2014x", 0.3), ("*2. B.\u2014y", 0.3), ("3 Penalty.\u2014z", 0.6), ("4. D.\u2014w", 0.3)))
    assert [x["section_no"] for x in s["sections"]] == ["1", "2", "3", "4"] and s["contents_check"]["status"] == "match"


def test_a_plain_sub_section_is_never_taken_for_a_missing_section():
    f = front("CONTENTS", "1.", "A", "2.", "B", "3.", "C")
    s = parse_structure(f + _body(("1. A.\u2014x", 0.3), ("2. B.\u2014y", 0.3), ("(3) It shall come into force at once.", 0.0)))
    assert [x["section_no"] for x in s["sections"]] == ["1", "2"] and s["contents_check"]["absent_from_pdf"] == ["3"]


def test_a_listed_number_far_ahead_is_accepted_and_the_numbers_between_are_source_gaps():
    nums = ["1", "2", "60", "61"]
    f = front("CONTENTS", *[x for n in nums for x in (f"{n}.", "T")])
    s = parse_structure(f + _body(("1. A.\u2014x", 0.3), ("2. B.\u2014y", 0.3), ("60. C.\u2014z", 0.3), ("61. D.\u2014w", 0.3)))
    assert [x["section_no"] for x in s["sections"]] == ["1", "2", "60", "61"]


def test_a_stray_number_alone_on_a_line_does_not_jump_the_sequence():
    f = front("CONTENTS", "1.", "A", "2.", "B", "3.", "C")
    s = parse_structure(f + _body(("1. A.\u2014x", 0.3), ("16.", 0.0), ("2. B.\u2014y", 0.3), ("3. C.\u2014z", 0.3)))
    assert [x["section_no"] for x in s["sections"]] == ["1", "2", "3"]


def test_contents_with_a_bare_number_column_are_read():
    c = parse_contents(front("Contents", "Section", "Description", "Page", "5", "1", "Short title", "5", "2", "Definitions", "6", "3", "Penalty",
                            "7", "3A", "Omitted", "8", "4", "Rules"))
    assert c["section_numbers"] == ["1", "2", "3", "3A", "4"]
