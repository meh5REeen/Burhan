"""Fixed sentences the judge shows. Wording is decided here, never by the model."""
import json
import re
from pathlib import Path

NO_EXTENT = "No extent or application section is indexed for this Act. Do not assume where it applies."

# Negatives say the indexed copy is silent. They never say the law does not exist.
OUTSIDE_CORPUS = "This subject was not found in the indexed laws. The indexed collection does not cover it."
KNOWN_GAP = "That section was not found in the indexed laws. It is named in an Act's contents, and the indexed text does not include it."
NOTHING_MATCHED = "A matching provision was not found in the indexed laws."
RETRIEVED_BUT_IRRELEVANT = ("No provision relevant to this clause was found in the excerpts retrieved from the indexed laws. "
                            "This is not a finding that the clause is lawful. It needs a human check.")
NEEDS_REVIEW = "The indexed excerpts do not settle this clause. It needs a further look."
CHECKED = "The clause was checked against the indexed excerpts."
NO_LATIN = "The clause is not in Latin script; the index searches it by meaning only."

_SECTION_REF = re.compile(r"\b(?:sections?|sec\.|ss\.|s\.)\s*([0-9]+[A-Za-z]*)", re.I)
_DEFAULT_COVERAGE = Path(__file__).resolve().parents[4] / "data" / "coverage.json"


def status_for(clause_text: str, retrieval: str, overall: str, *, candidates=(), findings=(), error: str | None = None, coverage_path: str | Path | None = None) -> tuple[str, str]:
    """Pick the user-facing status. First match wins.

    outside_corpus, then known_gap, then nothing_matched, then retrieved_but_irrelevant,
    then needs_review, then checked. coverage.json is read only when retrieval found nothing.
    A missing or unreadable file leaves outside_corpus unused.
    """
    text = clause_text or ""
    if retrieval == "nothing_matched":
        coverage = _load_coverage(_DEFAULT_COVERAGE if coverage_path is None else Path(coverage_path))
        if _outside(text, coverage):
            key, message = "outside_corpus", OUTSIDE_CORPUS
        elif _known_gap(text, candidates):
            key, message = "known_gap", KNOWN_GAP
        else:
            key, message = "nothing_matched", NOTHING_MATCHED
    elif error:
        key, message = "needs_review", NEEDS_REVIEW
    elif not findings:
        key, message = "retrieved_but_irrelevant", RETRIEVED_BUT_IRRELEVANT
    elif overall == "needs_review":
        key, message = "needs_review", NEEDS_REVIEW
    else:
        key, message = "checked", CHECKED
    if text and re.search(r"[A-Za-z]", text) is None:
        message = f"{message} {NO_LATIN}"
    return key, message


def _load_coverage(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _outside(clause: str, coverage: dict | None) -> bool:
    if not coverage:
        return False
    hay = clause.lower()
    for topic in coverage.get("not_covered") or []:
        phrases = topic.get("phrases") if isinstance(topic, dict) else [topic]
        for phrase in phrases or []:
            if isinstance(phrase, str) and len(phrase.strip()) >= 4 and phrase.lower() in hay:
                return True
    return False


def _known_gap(clause: str, candidates) -> bool:
    mentioned = {match.group(1).lower() for match in _SECTION_REF.finditer(clause)}
    if not mentioned:
        return False
    for cand in candidates:
        gaps = getattr(cand, "source_gaps", None) or {}
        numbers = {str(number).lower() for number in (gaps.get("numbers") or [])}
        if mentioned & numbers:
            return True
    return False
