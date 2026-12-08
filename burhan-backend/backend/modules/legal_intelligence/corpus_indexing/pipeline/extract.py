"""Stage 2: extract every span with font and position; tag footnote-marker superscripts.

The raw PyMuPDF structure is saved untouched (image bytes excluded). Everything later works on
the derived `lines` list. A superscript digit run becomes the token  ⟦n⟧  so that later regexes
can never confuse a footnote marker with a section number.
"""
import re

import pymupdf

from . import config

SUP_FLAG = 1       # PyMuPDF span flag bit: superscript
ITALIC_FLAG = 2
BOLD_FLAG = 16
_DIGITS = re.compile(r"^\d{1,%d}$" % config.SUP_MAX_DIGITS)


def _weighted_median(pairs: list[tuple[float, int]]) -> float:
    """pairs = (value, weight); returns the weighted median value."""
    pairs = sorted(pairs)
    total = sum(w for _, w in pairs)
    acc = 0
    for v, w in pairs:
        acc += w
        if acc * 2 >= total:
            return v
    return pairs[-1][0] if pairs else 0.0


def raw_page(page: pymupdf.Page) -> dict:
    """JSON-safe copy of get_text('dict'); image bytes replaced by their size."""
    d = page.get_text("dict")
    blocks = []
    for b in d["blocks"]:
        if b["type"] == 1:
            blocks.append({"type": 1, "bbox": list(b["bbox"]), "width": b.get("width"),
                           "height": b.get("height"), "image_bytes": len(b.get("image") or b"")})
        else:
            blocks.append(b)
    return {"number": page.number + 1, "width": d["width"], "height": d["height"],
            "rotation": page.rotation, "blocks": blocks}


def line_from_spans(spans: list[dict]) -> dict:
    """Build the text of one line, emitting ⟦n⟧ for footnote-marker superscripts."""
    visible = [s for s in spans if s["text"].strip()]
    if not visible:
        return {"text": "".join(s["text"] for s in spans), "size": 0.0, "markers": [],
                "marker_source": [], "bold": 0.0, "italic": 0.0, "sup_other": []}

    weights = [(s["size"], len(s["text"].strip())) for s in visible]
    median_size = _weighted_median(weights)
    big = [s for s in visible if s["size"] >= config.SUP_SIZE_RATIO * median_size and not s["flags"] & SUP_FLAG]
    base_pool = big or visible
    baseline = _weighted_median([(s["origin"][1], len(s["text"].strip())) for s in base_pool])

    out: list[str] = []
    markers: list[int] = []
    sources: list[str] = []
    sup_other: list[str] = []
    for s in spans:
        txt = s["text"]
        flagged = bool(s["flags"] & SUP_FLAG)
        geometric = (
            s["size"] < config.SUP_SIZE_RATIO * median_size
            and s["origin"][1] < baseline - config.SUP_RAISE_RATIO * median_size
        )
        core = txt.strip()
        if (flagged or geometric) and _DIGITS.match(core):
            lead = txt[: len(txt) - len(txt.lstrip())]
            trail = txt[len(txt.rstrip()):]
            out.append(f"{lead}⟦{int(core)}⟧{trail}")
            markers.append(int(core))
            sources.append("flag" if flagged else "geometry")
        else:
            if (flagged or geometric) and core:
                sup_other.append(core)       # e.g. ordinal "th" in "18th"; kept as plain text
            out.append(txt)

    total_chars = sum(len(s["text"].strip()) for s in visible) or 1
    bold = sum(len(s["text"].strip()) for s in visible if s["flags"] & BOLD_FLAG) / total_chars
    italic = sum(len(s["text"].strip()) for s in visible if s["flags"] & ITALIC_FLAG) / total_chars
    return {"text": "".join(out), "size": round(median_size, 2), "markers": markers,
            "marker_source": sources, "bold": round(bold, 2), "italic": round(italic, 2),
            "sup_other": sup_other}


def extract(pdf_path) -> tuple[dict, list[dict]]:
    """Returns (raw, lines). raw is the untouched structure; lines is the derived list."""
    raw_pages: list[dict] = []
    lines: list[dict] = []
    with pymupdf.open(pdf_path) as doc:
        for page in doc:
            rp = raw_page(page)
            raw_pages.append(rp)
            for bi, b in enumerate(rp["blocks"]):
                if b["type"] != 0:
                    continue
                for li, l in enumerate(b["lines"]):
                    built = line_from_spans(l["spans"])
                    built.update({
                        "page": rp["number"], "block": bi, "line": li,
                        "bbox": [round(x, 1) for x in l["bbox"]],
                        "y_baseline": round(l["spans"][0]["origin"][1], 1) if l["spans"] else None,
                    })
                    lines.append(built)
    return {"pages": raw_pages}, lines
