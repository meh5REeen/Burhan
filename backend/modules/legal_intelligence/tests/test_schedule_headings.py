"""Schedule headings in the forms the Acts actually print them (found 2026-11-19: 29 Acts had their schedules glued onto the last section
because only "SCHEDULE" and "FIRST SCHEDULE" were recognised). Pure parser tests, no database."""
import pytest

from backend.modules.legal_intelligence.corpus_indexing.pipeline.sections import is_schedule_heading


@pytest.mark.parametrize("text", [
    "SCHEDULE", "THE SCHEDULE", "THE FIRST SCHEDULE", "FIRST SCHEDULE",
    "SCHEDULE I", "SCHEDULE III", "SCHEDULE 2", "SCHEDULE-I", "SCHEDULE-II", "SCHEDULE IX.",
    "SCHEDULE OF FORMS",
    "⟦1⟧THE SCHEDULE", "⟦4⟧[SCHEDULE IV", "⟦1⟧SCHEDULE–II", "[SCHEDULE-I",   # an amendment marker or bracket in front
    "THE SCHEDULE (SEE SECTION 2 AND 4)",
])
def test_real_schedule_headings_are_recognised(text):
    assert is_schedule_heading(text)


@pytest.mark.parametrize("text", [
    "REGIME FOR SCHEDULE 1 CHEMICALS AND FACILITIES RELATED TO SUCH",          # a title that mentions a schedule
    "Schedule 1 chemicals shall not be produced",                              # a sentence
    "scheduled chemicals",
    "(Scheduled Chemicals)",
    "Chemicals, except for those listed in Schedule 1.",
    "The schedule may be amended by the Federal Government.",
])
def test_text_that_only_mentions_a_schedule_is_not_a_heading(text):
    assert not is_schedule_heading(text)


def test_a_repealed_schedule_printed_on_one_line_is_a_heading():
    assert is_schedule_heading("SCHEDULE I.— [Enactments Repealed.] Rep. by the Repealing and Amending Act, 1914 (X of")
    assert is_schedule_heading({"text": "Schedule II. — (Repealed by the amending Act,", "bold": 0.3})


def test_a_mixed_case_line_needs_bold():
    assert not is_schedule_heading({"text": "Schedule II", "bold": 0.0})
    assert is_schedule_heading({"text": "Schedule II", "bold": 1.0})
