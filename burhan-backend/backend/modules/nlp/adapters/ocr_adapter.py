"""OCR JSON adapter. If the teammate's format differs from spec section 4.1, change ONLY this file."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Line:
    line_id: str
    page: int
    text: str
    bbox: list[float] | None = None
    conf: float | None = None
    lang: str | None = None
    page_width: float | None = None
    page_height: float | None = None
    start: int = 0  # offsets into doc_text (original text)
    end: int = 0


@dataclass
class OcrDoc:
    doc_id: str
    source: str
    lines: list[Line]
    doc_text: str = ""
    lang: str = "en"
    has_layout: bool = False
    meta: dict = field(default_factory=dict)


def detect_lang(text: str) -> str:
    """Script-ratio language: >50% Urdu letters -> ur, >50% Latin -> en, else mixed."""
    ur = sum(1 for c in text if "؀" <= c <= "ۿ" and c.isalpha())
    en = sum(1 for c in text if c.isascii() and c.isalpha())
    tot = ur + en
    if tot == 0:
        return "en"
    if ur / tot > 0.5:
        return "ur"
    if en / tot > 0.5:
        return "en"
    return "mixed"


def _doc_lang(lines: list[Line]) -> str:
    ur = sum(1 for l in lines if l.lang == "ur")
    en = sum(1 for l in lines if l.lang == "en")
    n = max(1, ur + en)
    if ur / n > 0.8:
        return "ur"
    if en / n > 0.8:
        return "en"
    return "mixed"


def from_dict(data: dict) -> OcrDoc:
    lines: list[Line] = []
    for pi, page in enumerate(data.get("pages", []), start=1):
        pno = page.get("page", page.get("page_no", page.get("page_number", pi)))
        w, h = page.get("width"), page.get("height")
        raw = page.get("lines")
        if raw is None:   # second accepted format: one text block per page, one printed line per "\n"
            raw = [{"text": t} for t in str(page.get("text") or "").replace("\r\n", "\n").split("\n")]
        for li, ln in enumerate(raw, start=1):
            text = ln.get("text", "")
            lang = ln.get("lang") or detect_lang(text)
            lines.append(Line(
                line_id=ln.get("line_id") or f"p{pno}_l{li}", page=pno, text=text,
                bbox=ln.get("bbox"), conf=ln.get("conf"), lang=lang,
                page_width=w, page_height=h))
    if not any(l.text.strip() for l in lines):   # an unknown format must not give a silent, empty result
        raise ValueError("no text found in the OCR JSON: each entry of 'pages' needs 'lines' (each with 'text') "
                         "or a 'text' string")
    pos = 0
    parts = []
    for i, l in enumerate(lines):
        l.start, l.end = pos, pos + len(l.text)
        parts.append(l.text)
        pos = l.end + 1  # "\n" separator
    name = Path(str(data.get("filename") or "")).stem
    doc = OcrDoc(doc_id=data.get("doc_id") or name or "DOC", source=data.get("source", "unknown"),
                 lines=lines, doc_text="\n".join(parts))
    doc.lang = _doc_lang(lines)
    doc.has_layout = bool(lines) and all(l.bbox and l.page_width for l in lines)
    return doc


def from_document_result(result, source: str = "document_intelligence") -> OcrDoc:
    """Build an OcrDoc from the Document Intelligence OCR output.

    `result` is a `DocumentResult` (anything with `.to_dict()`) or its dict: {filename, pages:[{page_number, text, ...}], ...}.
    Only each page's `page_number` and `text` are used (the OCR output has no per-line boxes, so `has_layout` is False);
    `full_text` is ignored because it carries "--- Page N ---" markers that are not document text.
    """
    data = result.to_dict() if hasattr(result, "to_dict") else dict(result)
    pages = []
    for i, p in enumerate(data.get("pages", []), start=1):
        page = {"page_number": p.get("page_number", p.get("page_no", p.get("page", i))), "text": p.get("text") or ""}
        if p.get("lines") is not None:   # already line-structured (native NLP format): keep lines, boxes and sizes
            page.update(lines=p["lines"], width=p.get("width"), height=p.get("height"))
        pages.append(page)
    return from_dict({"doc_id": data.get("doc_id"), "filename": data.get("filename"),
                      "source": data.get("source", source), "pages": pages})


def load(path: str | Path) -> OcrDoc:
    with open(path, encoding="utf-8") as f:
        return from_dict(json.load(f))


def load_dir(path: str | Path) -> list[OcrDoc]:
    return [load(p) for p in sorted(Path(path).glob("*.json"))]
