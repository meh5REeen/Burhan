"""Align a clean quote with the printed section. The clean text cannot be rebuilt from the database."""
import re

# Whitespace, ⟦n⟧ markers, and amendment brackets may sit between the quote's words in the printed text.
JUNK = r"(?:\s|⟦\d{1,3}⟧|[\[\]])*"
_SOFT = r"(?:\s|⟦\d{1,3}⟧)*"
_GAP = r"(?:⟦\d{1,3}⟧\[[^\[\]]{0,400}\]|\[[^\[\]]{0,400}\])"
_MAX_TOKENS = 120


def map_quote(quote, verbatim) -> tuple[str | None, str]:
    """Return (printed span or None, location).

    location is verbatim, verbatim_with_gap, or clean_only. The span is the matched characters
    exactly as printed. More than 120 words is not searched.
    """
    if not quote or not verbatim:
        return None, "clean_only"
    tokens = str(quote).split()
    if not tokens or len(tokens) > _MAX_TOKENS:
        return None, "clean_only"
    parts = [re.escape(token) for token in tokens]
    direct = re.search(JUNK.join(parts), verbatim)
    if direct:
        return direct.group(0), "verbatim"
    for index in range(len(parts) - 1):
        left = JUNK.join(parts[:index + 1])
        right = JUNK.join(parts[index + 1:])
        found = re.search(left + _SOFT + _GAP + JUNK + right, verbatim)
        if found:
            return found.group(0), "verbatim_with_gap"
    return None, "clean_only"
