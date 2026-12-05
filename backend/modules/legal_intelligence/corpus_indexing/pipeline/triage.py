"""Stage 1: decide, per page, whether the text layer can be trusted."""
import re

import pymupdf

COMMON_WORDS = frozenset(
    "the of and to in a is be by or for any shall may as that this with on at from under it not which "
    "such who has are was were have been but if its their his her an all other person act section "
    "than then there where when what upon into out so no only also one two said such provided "
    "government order rules rule law court".split()
)
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
_ARABIC = re.compile("[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_VOWEL = re.compile(r"[aeiouyàáâäèéêëìíîïòóôöùúûü]")
_GARBAGE = re.compile("[-�\x00-\x08\x0b\x0c\x0e-\x1f]")


def triage_page(page: pymupdf.Page) -> dict:
    text = page.get_text()
    stripped = text.strip()
    chars = len(stripped)
    words = _WORD.findall(stripped.lower())
    hit_rate = (sum(w in COMMON_WORDS for w in words) / len(words)) if words else 0.0
    garbage = len(_GARBAGE.findall(text)) / max(chars, 1)
    long_words = [w for w in words if len(w) >= 4]
    vowelless = (sum(not _VOWEL.search(w) for w in long_words) / len(long_words)) if long_words else 0.0
    arabic = len(_ARABIC.findall(text)) / max(chars, 1)

    page_area = page.rect.width * page.rect.height
    image_cover = 0.0
    for b in page.get_text("dict")["blocks"]:
        if b["type"] == 1:
            x0, y0, x1, y1 = b["bbox"]
            image_cover = max(image_cover, ((x1 - x0) * (y1 - y0)) / page_area)

    if chars < 20:
        status = "scanned" if image_cover >= 0.7 else "blank_or_sparse"
    elif arabic > 0.3:
        status = "non_latin"                 # e.g. Urdu text: warn, do not treat as garbled
    elif garbage > 0.02 or (len(long_words) >= 30 and vowelless > 0.25):
        status = "garbled"
    else:
        status = "ok"

    return {
        "page": page.number + 1,
        "status": status,
        "chars": chars,
        "words": len(words),
        "dictionary_hit_rate": round(hit_rate, 3),
        "garbage_ratio": round(garbage, 4),
        "vowelless_ratio": round(vowelless, 3),
        # informational only: schedules and tables of names legitimately score low
        "low_dictionary_hit": len(words) >= 40 and hit_rate < 0.10,
        "arabic_script_ratio": round(arabic, 3),
        "image_cover": round(image_cover, 3),
    }


def triage(pdf_path) -> dict:
    with pymupdf.open(pdf_path) as doc:
        pages = [triage_page(p) for p in doc]
    needs_ocr = [p["page"] for p in pages if p["status"] in ("scanned", "garbled")]
    counts: dict[str, int] = {}
    for p in pages:
        counts[p["status"]] = counts.get(p["status"], 0) + 1
    return {"pages": pages, "status_counts": counts, "needs_ocr_pages": needs_ocr}
