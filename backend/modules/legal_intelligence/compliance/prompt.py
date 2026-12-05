"""The clause-judge prompt. Wording is part of the cache key: bump PROMPT_VERSION if any sentence changes."""

from backend.modules.legal_intelligence.compliance.types import Candidate

PROMPT_VERSION = "clause-judge-3"

SYSTEM_PROMPT = """\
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

_TASK = ("Judge the clause above against the LAW EXCERPTS. Use WHERE THESE ACTS APPLY only to decide "
         "whether a law covers this contract. Reply with the JSON object only.")
_WEAK_NOTE = ("WARNING: the search match was weak. The excerpts may be on a different subject. "
              "If none is on the clause's subject, return no findings.")


def _stated(value) -> str:
    if value is None:
        return "not stated"
    if isinstance(value, str):
        return value if value.strip() else "not stated"
    return str(value)


def _parties(parties) -> str:
    names = [str(party) for party in parties if party is not None and str(party).strip()]
    return "; ".join(names) if names else "not stated"


def _quantity(item: dict) -> str:
    """`- nine hours (value 9, unit hours, per day)`; fields that are missing are left out."""
    raw = item.get("raw")
    details = [f"{key} {item[key]}" for key in ("value", "unit", "per") if item.get(key) not in (None, "")]
    head = str(raw) if raw not in (None, "") else "(no text)"
    return f"- {head}" + (f" ({', '.join(details)})" if details else "")


def _source_note(cand: Candidate) -> str:
    """Caveat for a flagged section, an Act with missing source text, or an omitted stub. Empty when none apply."""
    bits = []
    if cand.text_flag:
        bits.append(f"source issue: {cand.text_flag}")
    gaps = cand.source_gaps or {}
    if gaps:
        numbers = [str(n) for n in (gaps.get("numbers") or [])]
        listed = ", ".join(numbers)
        gap = f"Act text is missing sections {listed}" if listed else "Act text has missing sections"
        if gaps.get("count") is not None:
            gap += f" (count {gaps.get('count')})"
        meaning = gaps.get("meaning") or "listed in the contents page, not present in the PDF body"
        bits.append(f"{gap}; {meaning}")
    if cand.is_omitted_stub:
        bits.append("this section is an omitted or repealed stub, not live text")
    return "; ".join(bits)


def _excerpt(number: int, block, cand: Candidate | None) -> list[str]:
    """One excerpt: header lines (label, section_key, PARTIAL, SOURCE NOTE), then TEXT: and the law words."""
    rows = [f"[{number}] {block.label}", f"section_key: {block.section_key}"]
    if block.is_partial:
        shown = ", ".join(str(part) for part in block.parts_shown)
        if shown:
            word = "part" if len(block.parts_shown) == 1 else "parts"
            rows.append(f"PARTIAL: only {word} {shown} of {block.parts_total} shown")
        else:
            rows.append(f"PARTIAL: only some of {block.parts_total} parts shown")
    if cand is not None:
        note = _source_note(cand)
        if note:
            rows.append(f"SOURCE NOTE: {note}")
    rows += ["TEXT:", block.shown_text if block.shown_text is not None else ""]
    return rows


def _section(blocks, notes: dict[str, Candidate]) -> list[str]:
    if not blocks:
        return ["none"]
    rows: list[str] = []
    for number, block in enumerate(blocks, start=1):
        if rows:
            rows.append("")
        rows.extend(_excerpt(number, block, notes.get(block.section_key)))
    return rows


def render_user_prompt(clause, profile, law_blocks, context_blocks, weak_match, *, candidates=()) -> str:
    """The user message. Same inputs always produce the same bytes; the cache key hashes this string.

    Layout: background first (contract, applicability, law), then the clause and its numbers, then the
    task, so the question sits next to the instruction. `candidates` supplies source notes (text_flag,
    source_gaps, omitted stub) for excerpts whose section_key matches. Blocks are printed in the order given.
    """
    notes: dict[str, Candidate] = {}
    for cand in candidates:
        notes.setdefault(cand.section_key, cand)
    lines = [
        "## CONTRACT",
        f"type: {_stated(getattr(profile, 'contract_type', None))}",
        f"parties: {_parties(getattr(profile, 'parties', ()) or ())}",
        f"jurisdiction: {_stated(getattr(profile, 'jurisdiction', None))}",
        f"summary: {_stated(getattr(profile, 'summary', None))}",
        "",
        "## WHERE THESE ACTS APPLY",
        *_section(context_blocks, notes),
        "",
        "## LAW EXCERPTS",
        *_section(law_blocks, notes),
        "",
        f"## CLAUSE {clause.clause_id}",
        f"heading: {_stated(clause.heading)}",
        "TEXT:",
        clause.text if clause.text is not None else "",
        "",
        "## NUMBERS (found in the clause by a program)",
    ]
    if clause.quantities:
        lines.extend(_quantity(item) for item in clause.quantities)
    else:
        lines.append("none")
    lines += ["", "## TASK", _TASK]
    if weak_match:
        lines.append(_WEAK_NOTE)
    return "\n".join(lines) + "\n"
