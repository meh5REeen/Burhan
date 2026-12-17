"""Check a model's answer against the excerpts it was shown. The overall verdict is decided here.

Bad model output becomes needs_review. This module does not import the LLM clients: the same checks
apply no matter which provider produced the text.
"""
import json
import re

from backend.modules.legal_intelligence.compliance.quotemap import map_quote
from backend.modules.legal_intelligence.compliance.types import Finding

_VERDICTS = {"conflicts", "compliant", "needs_review"}
_KEYS = ("quote", "section_key", "verdict", "explanation")
_THINK = re.compile(r"^\s*<think>.*?</think>", re.DOTALL)
_YEAR = re.compile(r"\b(?:1[7-9]\d{2}|20\d{2})\b")
_SECTION = re.compile(r"(?:§|section|sec\.|s\.)\s*([0-9]+[A-Za-z-]*)", re.I)
_ACT = re.compile(r"\b([A-Z][A-Za-z'’.-]*(?:\s+[A-Z][A-Za-z'’.-]*){0,6}\s+Act)\b")
_TIME = re.compile(r"repeal|amended|in force", re.I)
_DATE = re.compile(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b|\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\b", re.I)
_MARKER = re.compile(r"\[context:.*?\]|\[\.\.\. part\(s\).*?not shown \.\.\.\]|\[truncated\]", re.DOTALL)
_QUOTES = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u201c": "\u0022", "\u201d": "\u0022", "\u201e": "\u0022", "\u201f": "\u0022",
    "\u00ab": "\u0022", "\u00bb": "\u0022",
    "\u2013": "-", "\u2014": "-", "\u2015": "-", "\u2212": "-",
    "\u00a0": " ",
})
_FOOTNOTE = re.compile(r"\u27e6\d{1,3}\u27e7")                    # footnote marker printed before an amendment bracket
_OMITTED = re.compile(r"\[\s*(?:\*\s*)+\]")                         # [*] stands for words that were removed
_VERBATIM_KINDS = {"verbatim_section", "extent", "xref"}
_GENERIC_ACTS = {"this act", "the act", "an act"}


def normalise(text) -> str:
    """Collapse whitespace and map curly quotes and dashes to ASCII.

    Letters, digits, and word order stay as they are.
    """
    if text is None:
        return ""
    flattened = re.sub(r"\s+", " ", str(text).translate(_QUOTES)).strip()
    return flattened


def _plain(text) -> str:
    """Normalise, and drop the amendment marks the printed law carries: footnote markers, [*], and the
    square brackets around amended words. The gap markers we add ([context: ...], [... part(s) ... not shown ...],
    [truncated]) become a NUL, so a quote can never match across one. Words and their order are untouched."""
    if text is None:
        return ""
    cleaned = _MARKER.sub("\x00", str(text))
    cleaned = _FOOTNOTE.sub("", cleaned)
    cleaned = _OMITTED.sub("", cleaned)
    cleaned = cleaned.replace("[", "").replace("]", "")
    return re.sub(r" +", " ", normalise(cleaned))


def verify(raw, blocks, candidates, weak_match) -> tuple[list[Finding], str, str | None]:
    """Return (findings, overall, error). A malformed answer is ([], 'needs_review', 'unparseable_output')."""
    parsed = _parse(raw)
    if parsed is None:
        return [], "needs_review", "unparseable_output"
    silent = len(parsed) == 0
    drafts, malformed = _well_formed(parsed)
    if parsed and not drafts:
        return [], "needs_review", "no_valid_findings"
    shown = {block.section_key: block for block in blocks or []}
    by_section = {}
    for cand in candidates or []:
        by_section.setdefault(cand.section_key, cand)
    weak = weak_match is True or weak_match == "weak"
    kept: list[Finding] = []
    for draft in drafts[:3]:
        finding = _check(draft, shown, by_section, blocks or [], weak)
        if finding is not None:
            kept.append(finding)
    if not kept and not silent:
        return [], "needs_review", "no_valid_findings" if malformed and not drafts else None
    return kept, _overall(kept, blocks or [], weak, silent), None


def _parse(raw):
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    if isinstance(raw, dict):
        data = raw
    elif isinstance(raw, str):
        data = _json_object(raw)
        if data is None:
            return None
    else:
        return None
    findings = data.get("findings") if isinstance(data, dict) else None
    if not isinstance(findings, list):
        return None
    return findings


def _json_object(raw: str):
    stripped = _THINK.sub("", raw, count=1).strip()
    start = stripped.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(stripped)):
        char = stripped[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(stripped[start:index + 1])
                except json.JSONDecodeError:
                    return None
    return None


def _well_formed(items) -> tuple[list[dict], bool]:
    good = []
    malformed = False
    for item in items:
        if not isinstance(item, dict) or any(key not in item for key in _KEYS):
            malformed = True
            continue
        values = [item[key] for key in _KEYS]
        if not all(isinstance(value, str) for value in values) or values[2] not in _VERDICTS:
            malformed = True
            continue
        good.append({"quote": values[0], "section_key": values[1], "verdict": values[2], "explanation": values[3]})
    return good, malformed


def _check(draft: dict, shown: dict, by_section: dict, blocks, weak: bool) -> Finding | None:
    block = shown.get(draft["section_key"])
    if block is None:
        return None
    warnings: list[str] = []
    verdict = draft["verdict"]
    origin = None
    quote = draft["quote"]
    shown_text = block.shown_text or ""
    norm_quote = _plain(quote)
    verified = bool(norm_quote) and norm_quote in _plain(shown_text)
    location = "unverified"
    verbatim = None
    if not verified:
        if verdict != "needs_review":
            origin = verdict
            verdict = "needs_review"
    elif block.text_kind in _VERBATIM_KINDS:
        span, location = map_quote(quote, shown_text)
        if location == "clean_only":
            warnings.append("clean_only")
            verbatim = None
        else:
            verbatim = span
    else:
        location = "clean_only"
        warnings.append("clean_only")
    if _hits_marker(quote, shown_text):
        return None
    if block.is_partial and verdict == "compliant":
        origin = origin or verdict
        verdict = "needs_review"
        warnings.append("compliant_on_partial_text")
    elif block.is_partial and verdict == "conflicts":
        warnings.append("conflict_from_partial_text")
    if weak and verdict in ("compliant", "conflicts"):
        origin = origin or verdict
        verdict = "needs_review"
    cand = by_section.get(draft["section_key"])
    if cand is not None:
        if cand.text_flag:
            warnings.append(f"text_flag: {cand.text_flag}")
        gaps = cand.source_gaps or {}
        if gaps:
            numbers = [str(number) for number in (gaps.get("numbers") or [])]
            meaning = gaps.get("meaning") or "listed in the contents page, not present in the indexed text"
            detail = ", ".join(numbers)
            warnings.append(f"source_gaps: {detail}; {meaning}" if detail else f"source_gaps: {meaning}")
        if cand.is_omitted_stub and verdict != "needs_review":
            origin = origin or verdict
            verdict = "needs_review"
            warnings.append("section_is_not_live_text")
        elif cand.is_omitted_stub:
            warnings.append("section_is_not_live_text")
    explanation = draft["explanation"]
    if _unshown(explanation, blocks):
        warnings.append("unshown_authority")
    if _TIME.search(explanation) or _DATE.search(explanation) or _YEAR.search(explanation):
        warnings.append("explanation_makes_a_time_claim")
    return Finding(
        quote=quote, section_key=draft["section_key"], verdict=verdict, explanation=explanation,
        quote_verified=verified, quote_location=location, verbatim_quote=verbatim,
        downgraded_from=origin, warnings=tuple(warnings),
    )


def _hits_marker(quote: str, shown: str) -> bool:
    if _MARKER.search(quote or ""):
        return True
    if not quote or not shown:
        return False
    start = shown.find(quote)
    if start < 0:
        return False
    end = start + len(quote)
    return any(start < marker.end() and end > marker.start() for marker in _MARKER.finditer(shown))


def _unshown(explanation: str, blocks) -> bool:
    blob = normalise("\n".join(f"{block.label}\n{block.shown_text}\n{block.section_key}" for block in blocks)).lower()
    for year in _YEAR.findall(explanation or ""):
        if year not in blob:
            return True
    for number in _SECTION.findall(explanation or ""):
        if re.search(r"(?<![0-9])" + re.escape(number) + r"(?![0-9])", blob, re.I) is None and f"s{number}".lower() not in blob:
            return True
    for match in _ACT.finditer(explanation or ""):
        name = normalise(match.group(1)).lower()
        if name in _GENERIC_ACTS:
            continue
        if name not in blob:
            return True
    return False


def _overall(findings: list[Finding], blocks, weak: bool, silent: bool) -> str:
    """conflicts > needs_review > compliant. `weak` and `silent` are kept in the signature; silence can no longer yield compliant."""
    if any(finding.verdict == "conflicts" for finding in findings):
        return "conflicts"
    if any(finding.verdict == "needs_review" for finding in findings):
        return "needs_review"
    partial = any(block.is_partial for block in blocks)
    if findings and any(finding.verdict == "compliant" for finding in findings) and not partial:
        return "compliant"
    # Silence (no findings) is NOT evidence of compliance. When the right law was never retrieved the model has nothing to
    # quote, so it answers with no findings - measured 2026-11-23 on a non-compete clause (Contract Act s.27 not retrieved)
    # and a liquidated-damages clause (s.74 not retrieved). "compliant" needs a verified quote that supports it.
    return "needs_review"
