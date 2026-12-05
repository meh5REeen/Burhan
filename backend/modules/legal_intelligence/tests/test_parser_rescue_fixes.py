"""Regression tests for the 2026-11-19 loading audit: heading rescue for odd PDF layouts, placeholders in clean text, partial-omission footnotes."""
import pytest

from backend.modules.legal_intelligence.corpus_indexing.pipeline.amendments import _STARS, classify_footnote
from backend.modules.legal_intelligence.corpus_indexing.pipeline.sections import _SEC, _rescue_regex


@pytest.mark.parametrize("n,line", [
    ("135A", "3[l35A. Exemption of members of Legislative bodies"),      # the text layer prints digit 1 as the letter l
    ("417", "6[4l7. Appeal in case of acquittal.__ (1) Subject to"),
    ("21F", "2IF. Remissions.__ Notwithstanding anything"),               # capital I for 1
    ("33H", "33. H. Powers to require specifications of defective parts"),  # a space and full stop inside the number
    ("9A", "1[9 A. Power to transfer Centres. The Federal Government may"),
    ("112", "7, ⟦8⟧112. Order to be made. When a Magistrate acting under"),   # two footnote markers glued in front
    ("562", "9 ⟦10⟧[562. Power of Court to release certain convicted offenders"),
    ("7A", "⟦2⟧[(7A) National faceless centre and application of the"),
])
def test_rescue_regex_accepts_odd_layouts(n, line):
    assert _rescue_regex(n).match(line), line


@pytest.mark.parametrize("n,line", [
    ("3A", "3. A person shall not"),              # "3. A ..." is section 3 followed by a word, never 3A
    ("5", "50. Something else entirely"),          # a different number (a glued footnote digit is one or two digits BEFORE the number, never after)
    ("417", "416. Something else"),
])
def test_rescue_regex_does_not_overreach(n, line):
    assert not _rescue_regex(n).match(line), line


def test_strict_rescue_check_stays_exact():
    # the unbounded "is it anywhere in the PDF" check must not accept look-alike letters
    assert not _rescue_regex("417", loose=False).match("6[4l7. Appeal")


def test_section_heading_grammar_accepts_stacked_markers():
    assert _SEC.match("⟦7⟧⟦8⟧112. Order to be made. When a Magistrate")["num"] == "112"
    assert _SEC.match("⟦6⟧[417. Appeal in case of acquittal.")["num"] == "417"


@pytest.mark.parametrize("inner,placeholder", [
    (" * * *:", True), (" * * * *:", True), ("omitted", True), ("Omitted", True), ("*", True), ("(repealed)", True),
    ("Pakistan", False), ("Sind Regulation No. VIII of 1827", False), ("omitted by the Federal Government", False),
])
def test_placeholder_brackets(inner, placeholder):
    assert bool(_STARS.fullmatch(inner)) is placeholder


def test_partial_omission_footnote_keeps_the_marked_text():
    assert classify_footnote("The words “or to a dependent” omitted by the Repealing and Amending Act, 1924")["removes_content"] is False
    assert classify_footnote("The original words “Royal license or” omitted by the Adaptation Order, 1950")["removes_content"] is False
    assert classify_footnote("Omitted by the Law Reforms Ordinance, 1972 (XII of 1972), s.2 and sch.")["removes_content"] is True
    assert classify_footnote("Rep. by Probation of Offenders Ordinance, 1960 (LXV of 1960).")["removes_content"] is True
