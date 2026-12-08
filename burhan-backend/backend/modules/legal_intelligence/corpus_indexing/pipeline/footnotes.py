"""Stage 4a: split each page into body and footnotes, and link amendment markers to footnotes.

Findings from the real corpus that shape these rules:
  * Footnotes start with a superscript marker: the line begins with  ⟦n⟧  followed by text
    (never "1.", and never  ⟦n⟧[  which is a body amendment bracket).
  * Footnote text is set smaller than body text, at one consistent size (e.g. 8.04 pt), while
    schedule tables are often 9-10 pt. So the footnote size is measured from the start lines.
  * Numbering restarts on every page. A footnote may overflow onto the TOP of the next page.
  * One footnote may be cited by several bracketed spans (legitimate reuse, not an error).
  * Some Acts type markers as plain characters ("5[Provided..." or "l[" for 1). Per the plan's
    fallback such a token counts as a marker ONLY if a footnote with that number exists on the
    same page. Nothing is guessed beyond that.
  * Source PDFs contain real numbering errors. They are reported, never repaired.
"""
import re
from collections import Counter

FOOT_SIZE_RATIO = 0.85          # a footnote START line is <= 0.85 x the document's body size
FOOT_SIZE_TOLERANCE = 0.5       # footnote lines match the start lines' size (+/- this many points)
DIGIT_SPACE_MAX_RATIO = 0.75     # "1 Omitted ..." counts as a footnote only at footnote size (<= 0.75 x body)
TINY_DIGIT_RATIO = 0.6          # a lone digit line this small (<= 0.6 x body) is a footnote NUMBER set on its own line
FOOT_MIN_Y = 0.45               # normal footnotes sit in the lower part of the page

_START_SUP = re.compile(r"^⟦(\d{1,3})⟧(?!\[)\s*")
_START_GLUED_DIGIT = re.compile(r"^(\d{1,3})(?=[A-Z][a-z]|S\.\s*\d)")  # "2Subs. by ..." and "7S. 13 ins. by ..." (marker typed as text)
_START_DIGIT_SPACE = re.compile(r"^(\d{1,3})\s+(?=[A-Z][a-z])")       # "1 Omitted by ..."  (digit, space, text)
_START_LETTER_ONE = re.compile(r"^[lI](?=[A-Z][a-z])")            # "lSubs. by ..."  ('l' for '1')
_PLAIN_MARKER = re.compile(r"(?:^|(?<=[\s(]))(\d{1,3}|[lI])\[")   # " 5[Provided", " l[word"


def body_font_size(lines: list[dict]) -> float:
    """The largest line size that carries a substantial share (>= 10%) of the text.

    'Most common size' is wrong for short Acts that are mostly footnotes (footnote text then
    outweighs the body). Footnotes are always smaller than body text, so taking the largest
    significant size is robust; titles and headings are far too little text to reach 10%.
    """
    c: Counter = Counter()
    for l in lines:
        if l["size"] > 0:
            c[round(l["size"] * 2) / 2] += len(l["text"])
    if not c:
        return 12.0
    total = sum(c.values())
    return max(size for size, w in c.items() if w >= 0.1 * total)


def footnote_start(text: str) -> tuple[int, str, str] | None:
    """If a line starts a footnote: (number, style, text_without_marker)."""
    m = _START_SUP.match(text)
    if m:
        return int(m[1]), "superscript", text[m.end():]
    m = _START_GLUED_DIGIT.match(text)
    if m:
        return int(m[1]), "plain_digit", text[m.end():]
    m = _START_DIGIT_SPACE.match(text)
    if m:
        return int(m[1]), "digit_space", text[m.end():]
    m = _START_LETTER_ONE.match(text)
    if m:
        return 1, "letter_as_one", text[m.end():]
    return None


def _is_small(line: dict, body_size: float) -> bool:
    return 0 < line["size"] <= FOOT_SIZE_RATIO * body_size


def _near(size: float, sizes: set[float]) -> bool:
    return any(abs(size - s) <= FOOT_SIZE_TOLERANCE for s in sizes)


def find_starts(page_lines: list[dict], body_size: float, page_height: float,
                known_sizes: set[float] | None = None) -> list[dict]:
    """Footnote start lines. Lower-page ones always count; upper-page ones (overflow from the
    previous page) count only when their size matches a footnote size seen elsewhere in the Act."""
    out = []
    for l in page_lines:
        st = footnote_start(l["text"]) if _is_small(l, body_size) else None
        if not st:
            continue
        if st[1] == "digit_space" and l["size"] > DIGIT_SPACE_MAX_RATIO * body_size:
            continue                                        # "1 Salaries" at table size is a form row, not a footnote
        lower = l["bbox"][1] >= FOOT_MIN_Y * page_height
        if lower or (known_sizes and _near(l["size"], known_sizes)):
            out.append(l)
    return out


def split_page(page_lines: list[dict], body_size: float, page_height: float,
               known_sizes: set[float] | None = None
               ) -> tuple[list[dict], list[dict], list[dict], float | None]:
    """Geometry-based split. Returns (body, footnote_zone, continuation, footnote_size).

    Zone lines are the small lines at or below the topmost start line, returned in reading order by
    position (PyMuPDF block order is unreliable on these PDFs). Footnote sizes can differ within one
    page (8.04 and 9.0 pt), so position decides, not exact size. Schedule tables are protected
    because they sit above the first footnote.
    """
    starts = find_starts(page_lines, body_size, page_height, known_sizes)
    if not starts:
        return page_lines, [], [], None
    fs = Counter(round(l["size"], 1) for l in starts).most_common(1)[0][0]
    top = min(l["bbox"][1] for l in starts if abs(l["size"] - fs) <= FOOT_SIZE_TOLERANCE) - 1.0
    zone, rest, cont = [], [], []
    for l in page_lines:
        same_size = 0 < l["size"] <= fs + FOOT_SIZE_TOLERANCE
        below = l["bbox"][1] >= top
        if below and (same_size or (_is_small(l, body_size) and l["bbox"][1] >= FOOT_MIN_Y * page_height)):
            zone.append(l)
        elif same_size and _is_small(l, body_size) and FOOT_MIN_Y * page_height <= l["bbox"][1] < top:
            cont.append(l)       # small text just above the first footnote: continuation from the previous page?
        else:
            rest.append(l)
    zone.sort(key=lambda l: (l["bbox"][1], l["bbox"][0]))
    return rest, zone, cont, fs


def group_footnotes(zone_lines: list[dict], page_height: float) -> list[dict]:
    notes: list[dict] = []
    for l in zone_lines:
        start = footnote_start(l["text"])
        if start:
            num, style, rest = start
            notes.append({"number": num, "style": style, "lines": [l], "parts": [rest],
                          "overflow": l["bbox"][1] < FOOT_MIN_Y * page_height})
        elif notes:
            notes[-1]["lines"].append(l)
            notes[-1]["parts"].append(l["text"])
    return [{
        "number": n["number"], "style": n["style"],
        "overflow_from_previous_page": n["overflow"],
        "verbatim": " ".join(x["raw_text"] for x in n["lines"]),
        "text": " ".join(p.strip() for p in n["parts"]).strip(),
        "lines": [[x["page"], x["block"], x["line"]] for x in n["lines"]],
    } for n in notes]


def retag_plain_markers(body_lines: list[dict], footnote_numbers: set[int]) -> tuple[list[dict], list[dict]]:
    """Fallback: '5[' / 'l[' becomes '⟦5⟧[' only when that footnote exists on this page."""
    out, log = [], []
    for l in body_lines:
        text, extra = l["text"], []

        def repl(m):
            tok = m.group(1)
            num = 1 if tok in ("l", "I") else int(tok)
            if num in footnote_numbers:
                extra.append(num)
                log.append({"line": [l["page"], l["block"], l["line"]], "from": f"{tok}[", "to": f"⟦{num}⟧["})
                return f"⟦{num}⟧["
            return m.group(0)

        new_text = _PLAIN_MARKER.sub(repl, text)
        if extra:
            l = dict(l)
            l["text"] = new_text
            l["markers"] = list(l["markers"]) + extra
            l["marker_source"] = list(l.get("marker_source", [])) + ["fallback_plain"] * len(extra)
        out.append(l)
    return out, log


def retag_orphan_markers(body_lines: list[dict], footnote_numbers: set[int], body_size: float) -> tuple[list[dict], list[dict]]:
    """A marker the PDF put on a line of its own (a lone small '1'). Accepted only when it is a
    small digit-only line AND a footnote with that number exists on the same page."""
    out, log = [], []
    for l in body_lines:
        t = l["text"].strip()
        if t.isdigit() and len(t) <= 3 and _is_small(l, body_size) and int(t) in footnote_numbers and not l["markers"]:
            n = int(t)
            l = dict(l, text=f"⟦{n}⟧", markers=[n], marker_source=["orphan_line"])
            log.append({"line": [l["page"], l["block"], l["line"]], "from": t, "to": f"⟦{n}⟧", "kind": "orphan_line"})
        out.append(l)
    return out, log


def _height(heights: dict | None, page: int) -> float:
    h = heights or {}
    return float(h.get(str(page), h.get(page, 842.0)))


def _footnote_sizes(by_page: dict[int, list[dict]], body_size: float, heights: dict | None) -> set[float]:
    """Pass 1: footnote font sizes of the Act, from ordinary lower-page starts."""
    c: Counter = Counter()
    for page, lines in by_page.items():
        for l in find_starts(lines, body_size, _height(heights, page)):
            c[round(l["size"], 1)] += 1
    common = {s for s, n in c.items() if n >= 3}
    return common or set(c)


def merge_split_digit_footnotes(page_lines: list[dict], body_size: float, page_height: float) -> list[dict]:
    """Some Acts set the footnote number as a tiny separate line ('1') with the text on the same row.
    Merge each such pair into one line '⟦n⟧text' so later rules see an ordinary footnote.
    Only a tiny digit-only line in the lower page, with a small non-digit line on the same row, is merged."""
    digits = [l for l in page_lines if l["text"].strip().isdigit() and len(l["text"].strip()) <= 3
              and 0 < l["size"] <= TINY_DIGIT_RATIO * body_size and l["bbox"][1] >= FOOT_MIN_Y * page_height]
    if not digits:
        return page_lines
    drop, repl = set(), {}
    for d in digits:
        cands = [t for t in page_lines if t is not d and id(t) not in drop and not t["text"].strip().isdigit()
                 and 0 < t["size"] <= FOOT_SIZE_RATIO * body_size and abs(t["bbox"][1] - d["bbox"][1]) <= 6
                 and t["bbox"][0] >= d["bbox"][0] - 2 and footnote_start(t["text"]) is None]
        if not cands:
            continue
        t = min(cands, key=lambda c: (abs(c["bbox"][1] - d["bbox"][1]), c["bbox"][0]))
        n = int(d["text"].strip())
        merged = dict(t, text=f"⟦{n}⟧{t['text']}", raw_text=f"{d['raw_text']}{t['raw_text']}", merged_digit_line=[d["page"], d["block"], d["line"]])
        drop.add(id(d))
        repl[id(t)] = merged
    return [repl.get(id(l), l) for l in page_lines if id(l) not in drop]


def classify_footnotes(lines: list[dict], page_heights: dict | None = None) -> tuple[list[dict], dict]:
    """lines = denoised lines. Returns (classified_lines, report)."""
    body_all = [l for l in lines if l["zone"] == "body"]
    bsize = body_font_size(body_all)
    by_page: dict[int, list[dict]] = {}
    for l in body_all:
        by_page.setdefault(l["page"], []).append(l)
    for pg in list(by_page):
        by_page[pg] = merge_split_digit_footnotes(by_page[pg], bsize, _height(page_heights, pg))
    known = _footnote_sizes(by_page, bsize, page_heights)

    classified: list[dict] = [dict(l, kind="front_matter") for l in lines if l["zone"] != "body"]
    pages_report: dict[int, dict] = {}
    totals: Counter = Counter()

    for page in sorted(by_page):
        h = _height(page_heights, page)
        by_page[page] = merge_split_digit_footnotes(by_page[page], bsize, h)
        body, zone, leading, fsize = split_page(by_page[page], bsize, h, known)
        notes = group_footnotes(zone, h)
        fn_nums = {n["number"] for n in notes}
        body, retagged = retag_orphan_markers(body, fn_nums, bsize)
        body, retagged_plain = retag_plain_markers(body, fn_nums)
        retagged += retagged_plain
        fn_by_line = {tuple(ref): n["number"] for n in notes for ref in n["lines"]}
        classified += [dict(l, kind="body") for l in body]
        classified += [dict(l, kind="footnote_unmarked") for l in leading]
        classified += [dict(l, kind="footnote", footnote_no=fn_by_line.get((l["page"], l["block"], l["line"]))) for l in zone]
        body_markers = [m for l in body for m in l["markers"]]
        pages_report[page] = {
            "page": page, "footnote_size": fsize, "footnotes": notes, "body_markers": body_markers,
            "reused_markers": sorted(n for n, c in Counter(body_markers).items() if c > 1),
            "retagged": retagged, "continuation_lines": len(leading), "issues": [],
        }
        totals["pages"] += 1
        totals["pages_with_footnotes"] += bool(notes)
        totals["retagged_plain_markers"] += len(retagged)

    # Pass 2: link markers to footnotes, allowing a footnote to overflow onto the next page's top.
    for page, rep in pages_report.items():
        nums = [n["number"] for n in rep["footnotes"]]
        here_overflow = {n["number"] for n in rep["footnotes"] if n["overflow_from_previous_page"]}
        nxt = pages_report.get(page + 1)
        carried = {n["number"] for n in nxt["footnotes"] if n["overflow_from_previous_page"]} if nxt else set()
        prev = pages_report.get(page - 1)
        prev_markers = set(prev["body_markers"]) if prev else set()
        markers = set(rep["body_markers"])
        no_fn = sorted(markers - set(nums) - carried)
        # a top-of-page footnote belongs to the previous page's marker, so it needs no marker here
        unused = sorted(n for n in set(nums) - markers if not (n in here_overflow and n in prev_markers))
        dup_fn = sorted(n for n, c in Counter(nums).items() if c > 1)
        rep["overflow_links"] = sorted((markers & carried) - set(nums))
        if no_fn:
            rep["issues"].append({"kind": "marker_without_footnote", "numbers": no_fn})
        if unused:
            rep["issues"].append({"kind": "footnote_without_marker", "numbers": unused})
        if dup_fn:
            rep["issues"].append({"kind": "duplicate_footnote_number", "numbers": dup_fn})
        if rep["continuation_lines"]:
            rep["issues"].append({"kind": "possible_footnote_continuation_from_previous_page",
                                  "count": rep["continuation_lines"]})
        for i in rep["issues"]:
            totals[i["kind"]] += 1
        totals["overflow_links"] += len(rep["overflow_links"])

    classified.sort(key=lambda l: (l["page"], l["block"], l["line"]))
    report = {"body_size": bsize, "footnote_sizes": sorted(known),
              "pages": [pages_report[p] for p in sorted(pages_report)], "summary": dict(totals)}
    return classified, report
