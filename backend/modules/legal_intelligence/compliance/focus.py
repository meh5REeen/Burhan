"""Shorter versions of a clause for retrieval. The embedding of a long clause is diluted by names, amounts and dates that
say nothing about which law applies. These are extra queries; the full clause is always searched as well."""
import re

_AMOUNT = re.compile(
    r"(?:PKR|Rs\.?|Rupees|USD|US\$|\$)\s*[\d,]+(?:\.\d+)?(?:/-)?(?:\s*(?:million|lakh|lac|crore|thousand))?"
    r"|\b[\d,]+(?:\.\d+)?(?:/-)?\s*(?:rupees|PKR)\b", re.I)
_DATE = re.compile(r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:January|February|March|April|May|June|July|August|September|October|November|December)\b"
                   r"(?:\s*,?\s*\d{4})?|\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b", re.I)
_BOILERPLATE = re.compile(r"\b(?:hereby|herein|hereinafter|notwithstanding anything to the contrary|for the avoidance of doubt)\b[,]?\s*", re.I)
_SENTENCE = re.compile(r"(?<=[.;])\s+(?=[A-Z(])")
MIN_WORDS = 6
MAX_EXTRA = 3


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip(" ,;")


def strip_noise(text: str) -> str:
    """Remove money amounts, dates and legal filler. Numbers that are quantities (hours, days, years) stay."""
    return _squash(_BOILERPLATE.sub("", _DATE.sub("", _AMOUNT.sub("", text or ""))))


def focus_queries(text: str) -> list[str]:
    """Extra queries for one clause, never including the clause itself. At most MAX_EXTRA, in a fixed order."""
    original = _squash(text or "")
    found: list[str] = []

    def add(candidate: str) -> None:
        candidate = _squash(candidate)
        if len(candidate.split()) >= MIN_WORDS and candidate != original and candidate not in found:
            found.append(candidate)

    add(strip_noise(original))
    parts = [part for part in _SENTENCE.split(original) if len(part.split()) >= MIN_WORDS]
    if len(parts) > 1:
        for part in sorted(parts, key=lambda p: -len(p.split())):
            add(strip_noise(part))
    return found[:MAX_EXTRA]
