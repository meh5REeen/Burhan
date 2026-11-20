"""Stage 3: remove page furniture, keep an audit log of everything removed.

Works on a copy of the stage-2 lines. Each kept line carries both `raw_text` (as extracted)
and `text` (normalised). Removed lines are logged with a reason, never silently dropped.
"""
import math
import re
from collections import Counter
from datetime import date

from . import config
from .textnorm import char_flags, normalize_line

_PAGE_LABEL = re.compile(r"^Page\s+(\d+)\s+of\s+(\d+)$", re.I)
_DMY = r"(\d{1,2})[-./](\d{1,2})[-./](\d{4})"
_PRINTED_DATE = re.compile(r"^(?:_+\s*)?Date\s*:\s*" + _DMY + r"$", re.I)
_UPDATED_TILL = re.compile(r"^(?:Updated\s+till|Updated\s+on|Update\s+on|Updated\s+upto)\s*:?\s*" + _DMY + r"$", re.I)
_UPLOADED_ON = re.compile(r"^(?:_+\s*)?(?:RGN\s+)?(?:Last\s+)?Uploaded\s+(?:on|Date)\s*:?\s*" + _DMY + r"$", re.I)
_DATED_STAMP = re.compile(r"^(?:_+\s*)?Dated\s*:\s*" + _DMY + r"$", re.I)
_OTHER_DATE = re.compile(r"^(?:RGN|RI)\b.*?\bDated?\b\W*" + _DMY + r"$", re.I)
_TRAILING_STAMP = re.compile(r"^(?P<head>.*\S)\s+(?P<stamp>Date\s*:\s*(?P<d>\d{1,2})[-./](?P<m>\d{1,2})[-./](?P<y>\d{4}))$", re.I)
_CONTENTS = re.compile(r"^CONTENTS?\s*[:.]?$", re.I)
_BODY_START = re.compile(
    r"^(?:(?:ACT|ORDINANCE|REGULATION)\s+NO\b|AN\s+ACT\b|AN\s+ORDINANCE\b|(?:PREAMBLE\.?\s*)?WHEREAS\b|"
    r"IT\s+IS\s+HEREBY\s+ENACTED|BE\s+IT\s+ENACTED|PRESIDENT'?S\s+ORDER)", re.I)
_DATE_LIKE = re.compile(r"\b\d{1,2}[-./]\d{1,2}[-./]\d{2,4}\b")


def _parse_dmy(d: str, m: str, y: str) -> str | None:
    try:
        return date(int(y), int(m), int(d)).isoformat()      # day-first
    except ValueError:
        return None


def _date_record(raw: str, groups: tuple[str, str, str], page: int, kind: str) -> dict:
    return {"raw": raw, "iso": _parse_dmy(*groups), "precision": "day", "page": page,
            "kind": kind, "meaning": "unconfirmed"}


def _in_margin(line: dict, page_height: float) -> bool:
    y0, y1 = line["bbox"][1], line["bbox"][3]
    return y0 < config.MARGIN_TOP * page_height or y1 > config.MARGIN_BOTTOM * page_height


_STAMP_ONLY = re.compile(r"^(?:_+\s*)?(?:(?:RGN|RI)\s*[-.]?\s*(?:Dated?)|(?:RGN\s+)?(?:Last\s+)?Uploaded\s+(?:on|Date)|Updated\s+(?:till|on|upto)|Update\s+on|Dated?)\s*:?\s*" + _DMY + r"$", re.I)


def _trailing_stamp_ids(prepared, widths) -> set:
    """A date stamp that is the LAST line on its page and right-aligned is page furniture even
    when it sits above the bottom margin (short last pages). Identified by (page, block, line)."""
    last_y: dict[int, float] = {}
    for line, norm, _ in prepared:
        if norm.strip("_ 	") and not _PAGE_LABEL.match(norm):
            last_y[line["page"]] = max(last_y.get(line["page"], 0.0), line["bbox"][1])
    ids = set()
    for line, norm, _ in prepared:
        # a whole line that is only a stamp and sits right-aligned is furniture; real body text never is
        if (_STAMP_ONLY.match(norm) and line["bbox"][0] > 0.5 * widths[line["page"]]
                and line["bbox"][2] >= 0.85 * widths[line["page"]]):
            ids.add((line["page"], line["block"], line["line"]))
    return ids


def _repeated_margin_signatures(prepared: list[tuple[dict, str, bool]], n_pages: int) -> set:
    if n_pages < 5:
        return set()
    pages_by_sig: dict[tuple, set] = {}
    for line, norm, in_margin in prepared:
        if in_margin and norm and len(norm) <= 100:
            sig = (re.sub(r"\d+", "9", norm.lower()), round(line["bbox"][1] / 4))
            pages_by_sig.setdefault(sig, set()).add(line["page"])
    need = max(4, math.ceil(0.6 * n_pages))
    return {sig for sig, pages in pages_by_sig.items() if len(pages) >= need}


def denoise(raw: dict, lines: list[dict]) -> tuple[list[dict], list[dict], dict]:
    heights = {p["number"]: p["height"] for p in raw["pages"]}
    n_pages = len(raw["pages"])
    removed: list[dict] = []

    for p in raw["pages"]:                                   # watermark, QR code, crest
        for b in p["blocks"]:
            if b["type"] == 1:
                removed.append({"reason": "image_block", "page": p["number"], "bbox": b["bbox"],
                                "image_bytes": b.get("image_bytes")})

    prepared = []
    for line in lines:
        norm = normalize_line(line["text"])
        prepared.append((line, norm, _in_margin(line, heights[line["page"]])))
    repeated = _repeated_margin_signatures(prepared, n_pages)
    widths = {p["number"]: p["width"] for p in raw["pages"]}
    trailing = _trailing_stamp_ids(prepared, widths)
    prepared = [(ln, nm, im or (ln["page"], ln["block"], ln["line"]) in trailing) for ln, nm, im in prepared]

    meta = {"printed_date": None, "updated_till": None, "uploaded_on": None, "furniture_dates_other": [],
            "unmatched_margin_dates": [], "page_labels": {"declared_totals": [], "mismatches": []}}
    declared: set[int] = set()
    kept: list[dict] = []

    def drop(line, reason, norm):
        removed.append({"reason": reason, "page": line["page"], "bbox": line["bbox"],
                        "text": line["text"] if reason != "empty_or_symbol_only" else repr(line["text"])})

    for line, norm, in_margin in prepared:
        visible = re.sub(r"[-\s]", "", norm)
        if not visible:
            drop(line, "empty_or_symbol_only", norm)
            continue
        if in_margin and re.fullmatch(r"_{5,}", norm):
            drop(line, "footer_rule", norm)
            continue
        m = _PAGE_LABEL.match(norm)
        if m:
            drop(line, "page_label", norm)
            n, total = int(m[1]), int(m[2])
            declared.add(total)
            if n != line["page"]:
                meta["page_labels"]["mismatches"].append({"page": line["page"], "label": norm})
            continue
        ts = _TRAILING_STAMP.match(norm)
        # "*]      Date: 03-02-2025": the portal stamp is glued to a table cell at the foot of the page: right-aligned, in the bottom fifth, a wide gap before it,
        # with real text before the stamp (not just RGN / RI / rules, which the margin rules below already handle).
        if (ts and line["bbox"][0] > 0.5 * widths[line["page"]] and line["bbox"][2] >= 0.85 * widths[line["page"]]
                and line["bbox"][1] >= 0.8 * heights[line["page"]] and re.search(r"\s{3,}Date\s*:", line["text"])
                and not re.fullmatch(r"(?:_+|RGN|RI)?[\s\-–.:]*", ts["head"], re.I)):
            meta["furniture_dates_other"].append(_date_record(ts["stamp"], (ts["d"], ts["m"], ts["y"]), line["page"], "stamp_glued_to_text"))
            removed.append({"reason": "trailing_stamp_stripped", "page": line["page"], "bbox": line["bbox"], "text": ts["stamp"]})
            norm = ts["head"].rstrip()
        if in_margin:
            for regex, key, kind in ((_PRINTED_DATE, "printed_date", "printed_date"),
                                     (_UPDATED_TILL, "updated_till", "updated_till"),
                                     (_UPLOADED_ON, "uploaded_on", "uploaded_on")):
                m = regex.match(norm)
                if m:
                    rec = _date_record(norm, m.groups(), line["page"], kind)
                    if meta[key] is None:
                        meta[key] = rec
                    else:
                        meta["furniture_dates_other"].append(rec)
                    drop(line, kind, norm)
                    break
            else:
                m = _DATED_STAMP.match(norm) or _OTHER_DATE.match(norm)
                if m:
                    meta["furniture_dates_other"].append(_date_record(norm, m.groups(), line["page"], "other_dated_stamp"))
                    drop(line, "other_dated_stamp", norm)
                    continue
                sig = (re.sub(r"\d+", "9", norm.lower()), round(line["bbox"][1] / 4))
                if sig in repeated:
                    drop(line, "repeated_margin_text", norm)
                    continue
                if _DATE_LIKE.search(norm) and "⟦" not in norm and len(norm) <= 60:   # footnotes sit here too
                    meta["unmatched_margin_dates"].append({"page": line["page"], "text": norm})
                kept.append(_keep(line, norm))
                continue
            continue
        kept.append(_keep(line, norm))

    meta["page_labels"]["declared_totals"] = sorted(declared)
    meta["page_labels"]["total_matches_pdf"] = (declared == {n_pages}) if declared else None
    meta["front_matter"] = _tag_front_matter(kept)
    front = set(meta["front_matter"]["pages"])
    for k in kept:
        k["zone"] = "front_matter" if k["page"] in front else "body"

    meta["page_heights"] = {str(k): v for k, v in heights.items()}
    meta["stats"] = {
        "lines_in": len(lines), "lines_kept": len(kept),
        "removed_by_reason": dict(Counter(r["reason"] for r in removed)),
        "markers_kept": sum(len(k["markers"]) for k in kept),
        "pua_chars": sum(k["flags"]["pua"] for k in kept),
        "bad_chars": sum(k["flags"]["bad"] for k in kept),
        "stray_underscores": sum(k["flags"]["stray_underscores"] for k in kept),
    }
    return kept, removed, meta


def _keep(line: dict, norm: str) -> dict:
    out = dict(line)
    out["raw_text"] = line["text"]
    out["text"] = norm
    out["flags"] = char_flags(norm)
    return out


def _tag_front_matter(kept: list[dict]) -> dict:
    """Front matter = cover + contents pages, i.e. pages before the body starts."""
    contents_pages = sorted({k["page"] for k in kept if _CONTENTS.match(k["text"])})
    if not contents_pages:
        return {"pages": [], "method": "no_contents_heading", "confidence": "high"}
    c = contents_pages[0]
    starts = sorted({k["page"] for k in kept if k["page"] >= c and _BODY_START.match(k["text"])})
    if not starts:
        return {"pages": [], "method": "contents_without_body_start", "confidence": "low"}
    b = starts[0]
    # An Act with no "AN ACT / WHEREAS" line starts straight at section 1: "1." then "Short title ....—(1) ..." (a contents entry has no dash and no text).
    # If that appears on a page before the detected start, the body starts there; otherwise sections 1, 2 ... would be taken for front matter.
    for i, k in enumerate(kept[:-1]):
        if c < k["page"] < b and re.match(r"^1\s*\.(?:\s|$)", k["text"]):
            tail = (k["text"][2:] + " " + kept[i + 1]["text"]).strip()
            if re.search(r"\.\s*[—–-]\s*\(?\w", tail[:200]):
                b = k["page"]
                break
    if b == c:
        return {"pages": [], "method": "body_starts_on_contents_page", "confidence": "low"}
    return {"pages": list(range(1, b)), "method": "contents_heading_to_body_start",
            "body_starts_on_page": b, "confidence": "high"}
