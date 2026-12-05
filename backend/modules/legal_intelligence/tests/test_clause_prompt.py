"""The clause-judge prompt is fixed wording. Same inputs must render the same bytes."""
import re

from backend.modules.legal_intelligence.compliance.prompt import PROMPT_VERSION, SYSTEM_PROMPT, render_user_prompt
from backend.modules.legal_intelligence.compliance.types import Candidate, ClauseInput, ContextBlock, ContractProfile

_SYSTEM = """\
You check ONE contract clause against excerpts of Pakistani statute law. A program verifies every
quote and section_key afterwards; a finding that fails is discarded. One correct finding beats three
doubtful ones.

SOURCES
Use only the excerpts in the message. Ignore anything you remember about Pakistani law. Facts not
written under CONTRACT are unknown. If NUMBERS disagrees with the clause text, trust the clause text.

HOW TO JUDGE
1. Note what the clause requires, allows or forbids, and any number it sets.
2. Use only excerpts on the same subject as the clause. Skip the rest.
3. In each, take the shortest words that state the rule. That is the quote.
4. Pick the verdict: go down this list and stop at the first true line.
   a. Whether the law covers this contract depends on an unknown fact (province, number of workers,
      kind of business, registration, wage level) -> needs_review.
   b. Clause and law use different units or periods and the excerpt gives no conversion
      -> needs_review. Never convert numbers yourself.
   c. The clause requires or allows what the quote forbids, or gives less than it requires
      -> conflicts. This holds for PARTIAL excerpts too.
   d. The quote fully settles the point, the clause meets it, the excerpt is not PARTIAL, and no
      SOURCE NOTE calls it an omitted or repealed stub -> compliant.
   e. Otherwise, or if unsure -> needs_review.
5. At most 3 findings, most relevant first. If no excerpt is on the clause's subject, return
   {"findings": []}.

QUOTE
- Copy one continuous piece of an excerpt's TEXT, character for character, 10 to 600 characters.
  No "...", no joining pieces, no fixing typos, no added quotation marks.
- Never quote the clause, a header line, or a bracketed marker such as [context: ...],
  [... part(s) ... not shown ...] or [truncated].
- section_key: copy the value from the "section_key:" line of the same excerpt.

EXPLANATION
One or two sentences, at most 400 characters: what the clause says, what the quote requires, and why
that gives the verdict. For needs_review, say what is missing. Do not name any Act, section or year
that is not printed in the excerpts. Do not mention dates, repeal, amendment or whether a law is in
force.

OUTPUT
Only this JSON, with no other text and no code fences:
{"findings": [{"quote": "...", "section_key": "...", "verdict": "conflicts|compliant|needs_review", "explanation": "..."}]}
"""


def _block(key, text, partial=False, parts=(1,), total=1, label=None):
    return ContextBlock(key, label or f"Label {key}", text, partial, parts, total, 10, "verbatim_section")


def _cand(key, **kw):
    base = dict(section_key=key, version_id=key + ":v1", act_id="A", act_title="Hours Act", section_no="1",
                heading="Hours", category="Labour", is_schedule=False, is_omitted_stub=False, text_flag=None,
                load_status="complete", source_gaps=None, section_sha256="sha", section_chars=40, chunked=False,
                cosine=0.7, kw_rank=None, kw_score=None, rrf=0.1, chunks=())
    base.update(kw)
    return Candidate(**base)


def _render(**kw):
    clause = kw.pop("clause", ClauseInput("C1", "The employee shall work nine hours.", heading="Hours",
                                           quantities=({"raw": "nine hours", "value": 9, "unit": "hours", "per": "day"},)))
    profile = kw.pop("profile", ContractProfile("employment", parties=("Employer", "Employee"),
                                                 jurisdiction="Sindh", summary="A factory hire."))
    law = kw.pop("law", [_block("A:S54", "No adult shall work more than nine hours.")])
    context = kw.pop("context", [_block("A:S1", "It extends to the whole of Pakistan.")])
    return render_user_prompt(clause, profile, law, context, kw.pop("weak", False), candidates=kw.pop("candidates", ()))


def test_prompt_version_and_system_text_are_fixed():
    assert PROMPT_VERSION == "clause-judge-3"
    assert SYSTEM_PROMPT == _SYSTEM


def test_system_prompt_contains_no_law_text():
    assert "§" not in SYSTEM_PROMPT
    assert re.search(r"\d{4}", SYSTEM_PROMPT) is None
    # The EXPLANATION rule says "Act, section" as an instruction. Any other "Act," would be a citation.
    assert "Act," not in SYSTEM_PROMPT.replace("Act, section", "")


def test_render_is_deterministic_and_ignores_dict_key_order():
    first = _render()
    second = _render()
    assert first == second
    assert first.endswith("\n") and "\r" not in first
    gaps_a = {"numbers": ["14"], "count": 1, "meaning": "missing from the PDF"}
    gaps_b = {"meaning": "missing from the PDF", "count": 1, "numbers": ["14"]}
    law = [_block("A:S54", "Nine hours.")]
    a = _render(law=law, candidates=[_cand("A:S54", source_gaps=gaps_a)])
    b = _render(law=law, candidates=[_cand("A:S54", source_gaps=gaps_b)])
    assert a == b


def test_partial_blocks_are_marked_and_every_excerpt_has_its_section_key():
    law = [
        _block("A:S54", "the operative words", partial=True, parts=(3, 4), total=21, label="Hours Act §54"),
        _block("A:S55", "a whole section", partial=False, label="Hours Act §55"),
    ]
    context = [_block("A:S1", "extent words", label="Hours Act §1")]
    text = _render(law=law, context=context)
    assert "PARTIAL: only parts 3, 4 of 21 shown" in text
    assert text.count("PARTIAL:") == 1
    for key in ("A:S54", "A:S55", "A:S1"):
        assert f"section_key: {key}" in text
    assert text.index("[1] Hours Act §1") < text.index("## LAW EXCERPTS") < text.index("[1] Hours Act §54")
    assert "section_key: A:S54\nPARTIAL: only parts 3, 4 of 21 shown\nTEXT:\nthe operative words\n" in text


def test_weak_line_appears_only_when_the_match_is_weak():
    plain = _render(weak=False)
    weak = _render(weak=True)
    note = ("WARNING: the search match was weak. The excerpts may be on a different subject. "
            "If none is on the clause's subject, return no findings.")
    assert note not in plain
    assert weak.endswith(note + "\n")
    assert weak == plain + note + "\n"


def test_missing_profile_fields_render_not_stated():
    text = _render(profile=ContractProfile(""), clause=ClauseInput("C9", "Pay is weekly.", quantities=()))
    assert "type: not stated" in text
    assert "parties: not stated" in text
    assert "jurisdiction: not stated" in text
    assert "summary: not stated" in text
    assert "heading: not stated" in text
    assert "## NUMBERS (found in the clause by a program)\nnone\n" in text


def test_source_note_covers_flag_gaps_and_stub_in_that_order():
    cand = _cand("A:S54", text_flag="bracket_mismatch_in_source", is_omitted_stub=True,
                 source_gaps={"numbers": ["14", "15"], "count": 2, "meaning": "listed in the contents page, not present in the PDF body"})
    text = _render(law=[_block("A:S54", "shown words")], candidates=[cand])
    note = text.split("SOURCE NOTE: ", 1)[1].split("\n", 1)[0]
    assert note == (
        "source issue: bracket_mismatch_in_source; "
        "Act text is missing sections 14, 15 (count 2); listed in the contents page, not present in the PDF body; "
        "this section is an omitted or repealed stub, not live text"
    )
    assert "SOURCE NOTE:" not in _render()


def test_sections_stay_in_order():
    text = _render()
    positions = [text.index(head) for head in (
        "## CONTRACT", "## WHERE THESE ACTS APPLY", "## LAW EXCERPTS", "## CLAUSE C1",
        "## NUMBERS (found in the clause by a program)", "## TASK",
    )]
    assert positions == sorted(positions)
    assert "parties: Employer; Employee" in text
    assert "- nine hours (value 9, unit hours, per day)" in text


def test_quantity_line_leaves_out_missing_fields():
    clause = ClauseInput("C2", "Paid monthly.", quantities=({"raw": "monthly", "value": None, "unit": "", "per": "month"},))
    assert "- monthly (per month)\n" in _render(clause=clause)
