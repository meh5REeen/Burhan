"""Stage A: text normalisation with an offset map back to the original text."""
from __future__ import annotations

import re

DIGITS = {
    **{chr(0x06F0 + i): str(i) for i in range(10)},
    **{chr(0x0660 + i): str(i) for i in range(10)},
}
LETTERS = {"ي": "ی", "ى": "ی", "ك": "ک", "ـ": ""}
_ARABIC_LETTER = re.compile(r"[؀-ۿ]")
_WORD_BREAK = re.compile(r"[\s۔؟،.,;:!?()\[\]\"'/\\\-]")


def normalize(text: str) -> tuple[str, list[int]]:
    """Return (norm_text, offset_map). offset_map[i] = index in `text` of norm char i.

    offset_map has len(norm_text)+1 entries; the last is len(text).
    Newlines are preserved one-to-one so line structure is unchanged.
    """
    out: list[str] = []
    omap: list[int] = []
    n = len(text)
    for i, ch in enumerate(text):
        rep = DIGITS.get(ch, LETTERS.get(ch, ch))
        # isolated word-final Arabic heh -> Urdu heh goal
        if ch == "ه" and i > 0 and _ARABIC_LETTER.match(text[i - 1]) and (
            i + 1 == n or _WORD_BREAK.match(text[i + 1])
        ):
            rep = "ہ"
        for c in rep:
            if c in " \t" and out and out[-1] == " ":
                continue  # collapse repeated spaces
            if c == "\t":
                c = " "
            out.append(c)
            omap.append(i)
    omap.append(n)
    return "".join(out), omap


def span_to_original(omap: list[int], start: int, end: int) -> tuple[int, int]:
    """Map a [start, end) span in normalised text to the original text."""
    if end <= start:
        return omap[start], omap[start]
    return omap[start], omap[end - 1] + 1
