"""
Digital text extraction (no OCR) for PDFs and DOCX files.

Many Pakistani Urdu PDFs (e.g. SMEDA templates) are typeset with legacy,
non-Unicode Nastaliq fonts (InPage-style). Their embedded "text layer" is
junk: control characters and ASCII symbols instead of Urdu letters. We
therefore score every page's text and only trust it if it looks like real
language; otherwise the page is sent to OCR.
"""

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

# Real letters/digits in the scripts we expect (Latin, Arabic/Urdu)
_GOOD_CHARS = re.compile(r"[A-Za-z0-9؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_ARABIC_PRESENTATION_FORMS = re.compile(r"[ﭐ-﷿ﹰ-﻿]")


def text_quality(text: str) -> float:
    """
    Fraction of non-whitespace characters that are real letters/digits.
    ~0.8+ for normal text, near 0 for legacy-font junk.
    """
    stripped = re.sub(r"\s+", "", text)
    if not stripped:
        return 0.0
    return len(_GOOD_CHARS.findall(stripped)) / len(stripped)


def is_usable_text(text: str, min_chars: int = 40, min_quality: float = 0.6) -> bool:
    """Decide whether an embedded text layer can be trusted instead of OCR."""
    stripped = re.sub(r"\s+", "", text)
    if len(stripped) < min_chars:
        return False
    if text_quality(text) < min_quality:
        return False
    # Urdu stored as Arabic "presentation forms" is usually visually-ordered
    # (reversed) text from old PDF generators; OCR gives better output.
    if len(_ARABIC_PRESENTATION_FORMS.findall(stripped)) > 0.3 * len(stripped):
        return False
    return True


def extract_docx_text(path: str | Path) -> str:
    """
    Extract paragraph text from a .docx without extra dependencies
    (a .docx is a zip; the body lives in word/document.xml).
    """
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/document.xml")
    root = ElementTree.fromstring(xml)
    paragraphs = []
    for p in root.iter(f"{{{ns['w']}}}p"):
        texts = [t.text or "" for t in p.iter(f"{{{ns['w']}}}t")]
        paragraphs.append("".join(texts))
    text = "\n".join(paragraphs)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
