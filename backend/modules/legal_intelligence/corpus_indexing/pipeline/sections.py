"""Stages 4b + 5: classify blocks, then parse sections. Rules only; no LLM, nothing is rewritten.

Input : classified.json (stage 4a: every line tagged body / footnote / front_matter).
Output: structure.json with the preamble blocks, the contents list, the sections (verbatim text with
        ⟦n⟧ markers kept, sub-section children, hierarchy path, omitted stubs) and schedules.

Rules that come from the real corpus:
  * A section heading is "N. Heading" at line start, optionally wrapped  ⟦n⟧[ ... , and is bold
    or ends in ".—". Non-bold, dash-less numbered lines are list items (treaty articles, forms).
  * Section numbers must strictly increase. A hit that breaks the sequence is NOT accepted as a
    section; it stays as text and is reported (never silently dropped, never invented).
  * The contents page (front matter) is parsed independently so the gate can cross-check counts.
  * Schedules start at a SCHEDULE heading; everything after is schedule text, not sections.
  * Official typos stay. Verbatim text is only re-flowed (line breaks), never edited.
"""
import re
from dataclasses import dataclass

MARK = "⟦"
_MARKER_TOKEN = re.compile(r"⟦(\d{1,3})⟧")
_NUM = r"\d{1,4}(?:-?[A-Z]{1,3})?"
_SEC = re.compile(r"^(?:⟦\d{1,3}⟧\s*)*(?:⟦(?P<wrap>\d{1,3})⟧(?P<br>\[)?\s*)?(?P<num>" + _NUM + r")(?:\s+(?P<conn>to|and)\s+(?P<num2>" + _NUM + r"))?\.\s*(?P<rest>.*)$")
_STUB_HEAD = re.compile(r"^\[[^\]]{1,200}\]\.?\s*(?:⟦\d+⟧\s*)?(?:\[\s*)?(?:Omitted|Rep\.?|Repealed|\*\s*\*\s*\*)", re.I)
_TERM = re.compile(r"\.\s*[—–\-]|[—–]")
_OMIT_BODY = re.compile(r"^\s*(?:⟦\d+⟧)?\s*\[?\s*(?:\*\s*\*\s*\*|Omitted\b|Repealed\b)", re.I)
_PART = re.compile(r"^(PART|CHAPTER|PARTS?|BOOK)\s+([IVXLCDM]+|\d+[A-Z]?|ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|TEN)\b\s*[.:—-]?\s*(.*)$")
_SCHEDULE = re.compile(r"^(THE\s+)?((FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH)\s+)?SCHEDULES?\b\.?"
                       r"(?:\s*[-\u2013\u2014]?\s*(?:[IVX]{1,5}|\d{1,2}|[A-Z])\b\.?|\s+OF\s+FORMS)?"   # "SCHEDULE I", "SCHEDULE-I", "Schedule 2", "SCHEDULE OF FORMS"
                       r"\s*(\(.*\)|\[.*\])?\s*$", re.I)
# a repealed or omitted schedule printed as one line in the schedule run: "SCHEDULE I.-- [Enactments Repealed.] Rep. by the ..."
_SCHEDULE_STUB = re.compile(r"^SCHEDULES?\s*[-\u2013\u2014]?\s*(?:[IVX]{1,5}|\d{1,2})\b\.?\s*[\u2014\u2013-]\s*.{0,80}?\b(?:Rep\.|Repealed|Omitted)", re.I)
_LEAD_NOISE = re.compile(r"^(?:\u27e6\d{1,3}\u27e7\s*|\[\s*)+")
_TITLE = re.compile(r"^THE\s+.+\b(ACT|ORDINANCE|REGULATION|ORDER)\b.*\d{4}\W*$", re.I)
_ACT_NO = re.compile(r"^(?:⟦\d+⟧)?\s*(ACT|ORDINANCE|REGULATION)\s+(NO\.?|NUMBER)\b.*", re.I)
_ASSENT = re.compile(r"^\[?\s*\d{1,2}(?:st|nd|rd|th)?\s+[A-Z][a-z]+,?\s+\d{4}\s*\]?$")
_LONG_TITLE = re.compile(r"^(?:⟦\d+⟧\[?\s*)?An\s+(Act|Ordinance)\s+to\b", re.I)
_PREAMBLE = re.compile(r"^(?:⟦\d+⟧\[?\s*)?WHEREAS\b")
_ENACTING = re.compile(r"^(?:It\s+is\s+hereby\s+(?:enacted|enabled|ordained|declared|promulgated)|Be\s+it\s+enacted|Now,?\s+therefore)", re.I)
_CHILD = re.compile(r"^\(\s*(\d{1,3}[A-Z]?|[a-z]{1,3}|[ivxl]{1,5}|[A-Z])\s*\)\s*")
_LABEL_ONLY = re.compile(r"^\(\s*(\d{1,3}[A-Z]?|[a-z]{1,3}|[ivxl]{1,5})\s*\)\s*$")
_BREAK_BEFORE = re.compile(r"^(Provided\b|Explanation\b|Illustrations?\b|\(\s*(\d{1,3}[A-Z]?|[a-z]{1,3}|[ivxl]{1,5})\s*\))", re.I)
_LETTER_GROUP = re.compile(r"^[A-Z]\s*\.\s*[_—–-]+\s*[A-Z]")                  # "B.— Sentences which may be passed...": a lettered group heading between sections
_ROMAN_PART = re.compile(r"^[IVXL]{1,6}\s*\.\s*[—–-]+\s*\S")       # "II.—RIGHTS TO PENSIONS": a part title without the word PART
_CONTENT_NUM = re.compile(r"^(" + _NUM + r")(?:\s+(?:to|and)\s+(" + _NUM + r"))?\s*\.\s*(.*)$")


def num_key(num: str) -> tuple[int, str]:
    m = re.match(r"(\d+)-?([A-Z]*)$", num)
    return (int(m[1]), m[2]) if m else (0, num)


def norm_num(num: str) -> str:
    return num.replace("-", "")


@dataclass
class Cand:
    idx: int
    num: str
    wrap: int | None
    heading_text: str
    line: dict
    covers: list[str] | None = None
    strong: bool = False             # bold or ends in ".—": a real heading, not a relaxed contents-backed guess
    out_of_order: bool = False       # a listed section printed out of sequence
    canon: str | None = None         # first line rewritten to the 'N. heading' form, for a heading the strict grammar missed


def expand(n1: str, conn: str | None, n2: str | None) -> list[str]:
    a, b = norm_num(n1), (norm_num(n2) if n2 else None)
    if b is None:
        return [a]
    if conn == "to" and a.isdigit() and b.isdigit() and 0 < int(b) - int(a) <= 200:
        return [str(i) for i in range(int(a), int(b) + 1)]
    return [a, b]


def _is_heading_line(line: dict, m: re.Match) -> bool:
    rest = m["rest"]
    if not rest:                                   # split layout: number alone on a bold line
        return line["bold"] >= 0.5
    return (line["bold"] >= 0.05 or bool(_TERM.search(rest)) or bool(_STUB_HEAD.match(rest))
            or (m["conn"] is not None and bool(re.search(r"Omitted|Rep\.|Repealed", rest, re.I))))


def is_schedule_heading(line_or_text) -> bool:
    t = (line_or_text["text"] if isinstance(line_or_text, dict) else line_or_text).strip()
    t = _LEAD_NOISE.sub("", t).strip()                 # an amendment marker or an opening bracket can sit in front of the heading
    bold = line_or_text.get("bold", 0.0) if isinstance(line_or_text, dict) else 0.0
    if _SCHEDULE_STUB.match(t):
        return t[:8].upper() == t[:8] or bold >= 0.3
    if not _SCHEDULE.match(t) or len(t) >= 60:
        return False
    return t.upper() == t or bold >= 0.5


def classify_line(text: str) -> str | None:
    t = text.strip()
    if is_schedule_heading(t):
        return "SCHEDULE"
    if _PART.match(t):
        return "PART"
    if _ACT_NO.match(t):
        return "ACT_NO"
    if _ASSENT.match(t):
        return "ASSENT_DATE"
    if _LONG_TITLE.match(t):
        return "LONG_TITLE"
    if _PREAMBLE.match(t):
        return "PREAMBLE"
    if _ENACTING.match(t):
        return "ENACTING"
    if _TITLE.match(t):
        return "TITLE"
    return None


def parse_contents(front_lines: list[dict]) -> dict:
    """Section numbers listed on the contents page(s), tolerating the 'N.' / 'Title' split layout."""
    out = _parse_contents(front_lines, bare=False)
    if len(out["section_numbers"]) < 6:                      # layouts with a bare number on its own line ("5", then "Publishing ...")
        for mode in ("after_number", "any"):                 # 'after_number': a page-number column precedes the section number
            alt = _parse_contents(front_lines, bare=mode)
            if len(alt["section_numbers"]) > len(out["section_numbers"]):
                out = alt
    return out


_BARE_NUM = re.compile(r"^(" + _NUM + r")$")


def _parse_contents(front_lines: list[dict], bare) -> dict:
    started = False
    nums: list[str] = []
    headings: dict[str, str] = {}
    title = None
    for pos, l in enumerate(front_lines):
        t = l["text"].strip()
        if title is None and _TITLE.match(t):
            title = t
        if re.match(r"^CONTENTS?\b", t, re.I):
            started = True
            continue
        if not started:
            continue
        m = _CONTENT_NUM.match(t)
        if not m and bare and _BARE_NUM.match(t):               # a number alone counts only when a heading line (not another number) follows
            nxt = front_lines[pos + 1]["text"].strip() if pos + 1 < len(front_lines) else ""
            prev = front_lines[pos - 1]["text"].strip() if pos else ""
            if (bare != "after_number" or _BARE_NUM.match(prev) or prev in ("Page", "Section", "Description") or re.fullmatch(r"[\d\s\-–]+", prev)) and nxt and not _BARE_NUM.match(nxt) and not re.fullmatch(r"[\d\s\-\u2013]+", nxt) and not re.match(r"^CONTENTS?\b|^Page$|^Section$", nxt, re.I):
                m = _CONTENT_NUM.match(t + ". " + nxt)
        if m and num_key(m[1]) > (num_key(nums[-1]) if nums else (0, "")):
            nums.extend(expand(m[1], "to" if re.search(r"\sto\s", t[:20]) else "and", m[2]))
            head = m[3] or (front_lines[pos + 1]["text"].strip() if pos + 1 < len(front_lines) else "")
            if head and not m[2]:
                headings.setdefault(norm_num(m[1]), head)
    return {"title": title, "section_numbers": nums, "found": started, "headings": headings}


# Some PDFs' text layer prints a digit as a look-alike letter ("l35A" for 135A, "4l7" for 417, "2IF" for 21F) and spaces or dots a letter suffix
# ("33. H.", "9 A."). Used only in the loose, between-neighbours search; the unbounded 'is it anywhere in the PDF' check stays exact.
_OCR_DIGIT = {"1": "[1lI|]", "0": "[0O]"}


def _num_pattern(n: str, loose: bool) -> str:
    m = re.fullmatch(r"(\d+)-?([A-Z]{1,3})?", n) if loose else None
    if not m:
        return re.escape(n)
    digits = "".join(_OCR_DIGIT.get(c, c) for c in m.group(1))
    suf = m.group(2)
    # a letter suffix set apart from the digits must be followed by its own full stop ("33. H. Powers"), so "3. A person ..." never reads as 3A
    return digits + ((r"(?:" + suf + r"|[\s.]{1,3}" + suf + r"(?=\.))") if suf else "")


def _rescue_regex(n: str, loose: bool = True):
    """loose=True (used only BETWEEN a section's two neighbours) also accepts a footnote marker printed as an ordinary digit and glued
    to the number ("1501.", "6366.", "3[ 478.") and a quote mark before it. The unbounded 'is it anywhere in the PDF' check stays strict,
    so a stray number elsewhere never turns a real source gap into a blocking miss."""
    # glue: footnote markers printed in front of the number as ordinary digits and/or already-normalised markers ("1501.", "7, \u27e68\u27e7112.", "9 \u27e610\u27e7[562.")
    pre = r"(?:(?P<glue>(?:\d{1,2}\s*,?\s*|\u27e6\d{1,3}\u27e7\s*){1,4}\[?)\s*)?[\"\u201c\u201d'\u2018\u2019*]{0,6}\s*" if loose else r"\*{0,6}\s*"
    return re.compile(r"^(?:\u27e6(?P<wrap>\d{1,3})\u27e7\s*)?(?P<br>\[)?\s*" + pre + r"(?P<paren>\()?(?P<num>" + _num_pattern(n, loose) + r")\)?"
                      r"(?:\s*[-\u2013]\s*(?P<num2>\d{1,4}))?\s*(?:\.\s*|:\s*|\s+|(?=\[))(?P<rest>\S.*)?$")


_PERIOD_DASH = re.compile(r"\.\s*[\u2014\u2013-]")


def _rescue_find(n: str, body: list[dict], lo: int, hi: int, loose: bool = True, want: str | None = None):
    """A heading line for section `n` that the strict grammar missed, searched ONLY between its two accepted neighbours:
    a star or bracket before the number ('*15.', '[30.'), no full stop after it ('21 Prohibition ...'), a number alone on its line,
    a range ('16-25.'), or the number in parentheses ('(7) Management.—'). The line must look like a heading (bold, or 'Heading.—',
    or an omitted/repealed stub); a plain sub-section such as '(3) It shall come into force.' never qualifies."""
    rx = _rescue_regex(n, loose)
    for i in range(lo, min(hi, len(body))):
        l = body[i]
        m = rx.match(l["text"].strip())
        if not m:
            continue
        rest = m["rest"] or ""
        nxt = body[i + 1]["text"].strip() if i + 1 < len(body) else ""
        probe = (rest + " " + nxt) if rest.startswith("[") else (rest or nxt)         # a bracketed title can wrap before its "Rep. by ..."
        stub = bool(re.search(r"Omitted|Rep\.|Repealed", probe[:300 if probe.startswith("[") else 120]))             or bool(re.match(r"[\s\[⟦⟧0-9]*\*\s*\*", probe))               # stars count only at the START ("[* * *]"), not mid-sentence ("... [***] as provided")
        if m["paren"]:
            ok = bool(rest) and rest[:1].isupper() and (bool(_PERIOD_DASH.search(rest[:120])) or bool(want and _heading_matches(rest + " " + nxt, want)))
        elif not rest:
            ok = bool(nxt) and (body[i + 1]["bold"] >= 0.3 or bool(_PERIOD_DASH.search(nxt[:160])) or stub)
        else:
            ok = l["bold"] >= 0.3 or bool(_PERIOD_DASH.search(rest[:160])) or stub
            # the heading the Act's own contents page gives for this number, word for word, is strong evidence even when the line is not bold
            ok = ok or bool(want and _heading_matches(rest.lstrip("[ \u201c\"'"), want))
        if ok:
            return i, m
    return None


def _rescue_missing(contents: dict, accepted: list, body: list[dict], end_body: int) -> list[str]:
    """Insert headings for contents-listed sections the strict pass missed. Returns the listed numbers that appear nowhere in the
    body as a heading: the PDF itself does not contain them (they are recorded as source gaps, never invented)."""
    absent: list[str] = []
    if not contents["found"]:
        return absent
    for n in contents["section_numbers"]:
        if any(n in (x.covers or [x.num]) for x in accepted):
            continue
        key = num_key(n)
        prev = [x for x in accepted if num_key(x.covers[-1] if x.covers else x.num) < key]
        lo = (max(x.idx for x in prev) + 1) if prev else 0
        nxt = [x for x in accepted if num_key(x.num) > key and x.idx >= lo]       # nearest in PRINT order (a stray out-of-order hit must not set the limit)
        hi = min(x.idx for x in nxt) if nxt else end_body
        hit = _rescue_find(n, body, lo, hi, want=(contents.get("headings") or {}).get(n))
        if hit is None:
            if _rescue_find(n, body, 0, end_body, loose=False) is None:
                absent.append(n)
            continue
        i, m = hit
        wrap = int(m["wrap"]) if (m["wrap"] and m["br"]) else None
        covers = expand(n, "to", m["num2"]) if m["num2"] else [n]
        rest = m["rest"] or ""
        # a footnote marker printed as an ordinary digit and glued to the number ("1501.", "6366.", "3[ 478.") becomes the number marker
        if m["wrap"]:
            pre = f"\u27e6{m['wrap']}\u27e7" + ("[" if m["br"] else "")
        else:
            gl = re.findall(r"\d+", m["glue"] or "")             # the last glued marker owns the bracket when one follows it
            pre = "".join(f"\u27e6{g}\u27e7" for g in gl) + ("[" if gl and "[" in (m["glue"] or "") else "")
        canon = pre + (f"{n} to {m['num2']}" if m["num2"] else n) + ". " + rest
        accepted.append(Cand(i, n, wrap, rest, body[i], covers, strong=True, canon=canon.strip()))
        accepted.sort(key=lambda x: x.idx)
    return absent


def _words(t: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", t.lower())


def _heading_matches(heading: str, want: str) -> bool:
    """The candidate's heading starts with the heading the contents page gives (word for word, so nothing is guessed)."""
    a, b = _words(heading), _words(want)
    return bool(b) and a[:len(b)] == b


# An inserted section whose amendment bracket is printed as an ordinary digit and "[": "1[153A. Promoting enmity ...", "5 [365B. ...".
# It is the same thing as the "<marker>[" wrapper the rest of the parser understands, so a bold numbered heading written this way is rewritten
# to it (only the normalised `text`; `raw_text` is untouched).
_PLAIN_WRAP = re.compile(r"^(\d{1,2})\s*\[\s*(?=\d{1,4}-?[A-Z]{0,3}\s*\.\s*\S)")


def _retag_plain_wrappers(body: list[dict]) -> list[dict]:
    out = []
    for l in body:
        m = _PLAIN_WRAP.match(l["text"]) if l.get("bold", 0) >= 0.3 else None
        out.append({**l, "text": "\u27e6" + m.group(1) + "\u27e7[" + l["text"][m.end():]} if m else l)
    return out


def parse_structure(lines: list[dict]) -> dict:
    front = [l for l in lines if l["kind"] == "front_matter"]
    body = _retag_plain_wrappers([l for l in lines if l["kind"] == "body"])
    contents = parse_contents(front)
    issues: list[dict] = []

    # ---- 1. find the schedule boundary (first SCHEDULE heading after at least one section) ----
    cands: list[Cand] = []
    listed = set(contents["section_numbers"])
    for i, l in enumerate(body):
        m = _SEC.match(l["text"])
        if not m:
            continue
        cov = expand(m["num"], m["conn"], m["num2"])
        strong = _is_heading_line(l, m)
        # a whole-section substitution is often not bold; accept it only when the contents page
        # lists that number (the Act's own index is the authority), or there is no index at all
        relaxed = (not strong and m["rest"][:1].isupper() or (not strong and not m["rest"] and m["br"] is None))             and (cov[0] in listed if listed else m["wrap"] is not None)
        if strong or relaxed:
            wrap = int(m["wrap"]) if (m["wrap"] and m["br"]) else None
            cands.append(Cand(i, cov[0], wrap, m["rest"], l, cov, strong=bool(strong)))

    # A printed sub-section typed "2. It extends to ..." looks like section 2. If the contents page names section 2 differently and a
    # LATER candidate carries exactly that name, the earlier one is text, not a section (the sequence then continues correctly).
    heads = contents.get("headings", {})
    drop = set()

    def _ht(c: Cand) -> str:
        """The candidate's heading text; for a number alone on its line, the line after it."""
        if c.heading_text:
            return c.heading_text
        return body[c.idx + 1]["text"] if c.idx + 1 < len(body) else ""

    for i, c in enumerate(cands):
        want = heads.get(c.num)
        h = _ht(c)
        if want and h and not any(_heading_matches(h, hv) for hv in heads.values()) \
                and any(d.num == c.num and _ht(d) and _heading_matches(_ht(d), want) for d in cands[i + 1:]):
            drop.add(i)
    rejected_early = [{"num": cands[i].num, "page": cands[i].line["page"], "why": "contents_heading_mismatch"} for i in sorted(drop)]
    cands = [c for i, c in enumerate(cands) if i not in drop]
    accepted: list[Cand] = []
    rejected: list[dict] = rejected_early
    last = (0, "")
    sched_start = None
    first_cand = cands[0].idx if cands else len(body)
    # a SCHEDULE heading only ends the sections once sections have started
    sched_idx = [i for i, l in enumerate(body) if i > first_cand and is_schedule_heading(l)]
    for ci, c in enumerate(cands):
        if sched_idx and c.idx > sched_idx[0] and accepted:
            if sched_start is None:
                sched_start = sched_idx[0]
            rejected.append({"num": c.num, "page": c.line["page"], "why": "after_schedule_heading"})
            continue
        k = num_key(c.num)
        if k <= last:
            seen = {n for x in accepted for n in (x.covers or [x.num])}
            if c.strong and c.num in listed and c.num not in seen:
                # a real section the Act's own contents list, printed out of sequence: keep it, flag it,
                # and do not move `last` (otherwise its text would be glued onto the previous section)
                c.out_of_order = True
                accepted.append(c)
            else:
                rejected.append({"num": c.num, "page": c.line["page"], "why": "not_increasing", "last": "%d%s" % last,
                                 "strong": c.strong, "duplicate": c.num in seen})
        elif (k[0] - last[0] > 30 and not (c.strong and c.num in listed)) or (k[0] - last[0] > 5 and not c.strong):
            rejected.append({"num": c.num, "page": c.line["page"], "why": "suspicious_jump", "last": "%d%s" % last})
        elif k[0] - last[0] > 30 and any(num_key(x.num) < k for x in cands[ci + 1:ci + 4]):
            # a listed number far ahead, followed by lower numbers again (e.g. "57" printed between 5 and 6): keep it where it is
            # printed, flag it, and do not move the sequence (otherwise 6, 7, 8 ... would be glued onto it)
            c.out_of_order = True
            accepted.append(c)
        else:
            accepted.append(c)
            last = num_key(c.covers[-1]) if c.covers else k
    if sched_idx and sched_start is None:
        sched_start = sched_idx[0]
    end_body = sched_start if sched_start is not None else len(body)
    absent = _rescue_missing(contents, accepted, body, end_body)

    # ---- 2. preamble blocks (everything before the first accepted section) ----
    first = accepted[0].idx if accepted else end_body
    preamble: list[dict] = []
    hierarchy: list[str] = []
    for l in body[:first]:
        kind = classify_line(l["text"]) or "OTHER"
        preamble.append({"kind": kind, "text": l["text"], "page": l["page"], "markers": l["markers"]})

    # ---- 3. sections ----
    sections: list[dict] = []
    hier: list[str] = []
    pos = 0
    for si, c in enumerate(accepted):
        stop = accepted[si + 1].idx if si + 1 < len(accepted) else end_body
        seg = body[c.idx:stop]
        if seg and c.canon:
            seg = [{**seg[0], "text": c.canon}] + seg[1:]
        if not seg:
            issues.append({"kind": "empty_section_segment", "num": c.num, "page": c.line["page"]})
            continue
        # Part/Chapter headings that sit between sections belong to the NEXT section's path
        tail_hier: list[str] = []
        trimmed = list(seg)
        j = len(trimmed)
        while j > 1 and (_PART.match(trimmed[j - 1]["text"].strip()) or _LETTER_GROUP.match(trimmed[j - 1]["text"].strip()) or _is_part_title(trimmed, j - 1)):
            j -= 1
        if j < len(trimmed):
            tail_hier = _collect_hier([x["text"] for x in trimmed[j:]])
            trimmed = trimmed[:j]
        sec = _build_section(c, trimmed, list(hier), len(sections) + 1)
        sections.append(sec)
        if tail_hier:
            hier = _apply_hier(hier, tail_hier)
    # headings between the preamble and the first section
    # (path for section 1 is taken from the preamble Part lines)
    pre_hier = _collect_hier([p["text"] for p in preamble if p["kind"] == "PART" or _is_upper_title(p["text"])])
    if pre_hier and sections:
        sections[0]["hierarchy_path"] = _apply_hier([], pre_hier)
        carry = sections[0]["hierarchy_path"]
        for s in sections[1:]:
            if not s["hierarchy_path"]:
                s["hierarchy_path"] = carry

    # ---- 4. schedules ----
    schedules: list[dict] = []
    if sched_start is not None:
        cur = None
        for l in body[sched_start:]:
            if is_schedule_heading(l):
                cur = {"heading": l["text"].strip(), "page": l["page"], "lines": []}
                schedules.append(cur)
            elif cur is not None:
                cur["lines"].append(l["text"])
        for s in schedules:
            s["text_verbatim"] = "\n".join(s.pop("lines"))

    # ---- 5. cross-check against the contents page ----
    found = [n for s in sections for n in s["covers"]]
    stubs = {n for s in sections if s["is_omitted_stub"] or re.match(r"^\s*(?:⟦\d+⟧\s*)?\[?\s*\*\s*\*", s["text_verbatim"]) for n in s["covers"]}
    check = _compare(contents, found, stubs, absent)
    for r in rejected:
        if r["why"] == "not_increasing" and r["num"] in contents["section_numbers"]:
            issues.append({"kind": "contents_section_rejected_by_sequence", **r})
    definitions = extract_definitions(sections)
    return {
        "definitions": definitions,
        "title": contents["title"] or next((p["text"] for p in preamble if p["kind"] == "TITLE"), None),
        "preamble": preamble, "contents": contents, "sections": sections, "schedules": schedules,
        "rejected_candidates": rejected, "contents_check": check, "issues": issues,
        "summary": {"sections": len(sections), "omitted_stubs": sum(s["is_omitted_stub"] for s in sections),
                    "schedules": len(schedules), "rejected": len(rejected),
                    "contents_numbers": len(contents["section_numbers"]), **{k: len(v) for k, v in check.items() if isinstance(v, list)}},
    }


_DEF_SECTION = re.compile(r"definition|interpretation|meaning of|construction of terms", re.I)
_QUOTE_OPEN = "“”\"‘’'`"
_DEF_LINE = re.compile(
    r"^(?:\(\s*[A-Za-z0-9]{1,5}\s*\)\s*)?(?:⟦\d+⟧\[?\s*)*"          # (a)  and/or an amendment marker
    r"[" + _QUOTE_OPEN + r"]{1,2}(?P<term>[^" + _QUOTE_OPEN + r"]{1,90}?)[" + _QUOTE_OPEN + r"]{1,2}"
    r"(?P<more>(?:\s*(?:,|and|or)\s*[" + _QUOTE_OPEN + r"]{1,2}[^" + _QUOTE_OPEN + r"]{1,90}?[" + _QUOTE_OPEN + r"]{1,2})*)"
    r"\s*(?P<verb>means and includes|and includes|includes|shall mean|means|mean|has the meaning|have the meaning|shall have the meaning)\b", re.I)


def extract_definitions(sections: list[dict]) -> list[dict]:
    """One record per defined term. Only inside a definitions section; verbatim text, never edited."""
    out: list[dict] = []
    for s in sections:
        if s["is_omitted_stub"] or not _DEF_SECTION.search(s["heading"] or ""):
            continue
        for line in s["text_verbatim"].split("\n"):
            m = _DEF_LINE.match(line.strip())
            if not m:
                continue
            terms = [m["term"].strip()] + [t.strip() for t in re.findall(r"[" + _QUOTE_OPEN + r"]{1,2}([^" + _QUOTE_OPEN + r"]{1,90}?)[" + _QUOTE_OPEN + r"]{1,2}", m["more"])]
            for t in terms:
                out.append({"term": t, "section_no": s["section_no"], "verb": m["verb"].lower(),
                            "text_verbatim": line.strip(), "page": s["page_start"]})
    return out


def _is_upper_title(text: str) -> bool:
    t = text.strip()
    return 2 < len(t) < 70 and t == t.upper() and not re.search(r"\d{3,}|ACT\b|ORDINANCE\b", t) and bool(re.search(r"[A-Z]{3}", t))


def _is_part_title(seg: list[dict], idx: int) -> bool:
    """An all-caps title line directly under a PART/CHAPTER line."""
    if idx == 0:
        return False
    prev = seg[idx - 1]["text"].strip()
    return bool(_PART.match(prev)) and _is_upper_title(seg[idx]["text"])


def _collect_hier(texts: list[str]) -> list[str]:
    out: list[str] = []
    for t in texts:
        t = t.strip()
        if _PART.match(t) or _LETTER_GROUP.match(t):
            out.append(t)
        elif out and _is_upper_title(t) and " — " not in out[-1]:
            out[-1] = f"{out[-1]} — {t}"
    return out


def _apply_hier(current: list[str], new: list[str]) -> list[str]:
    """A PART resets the path; a CHAPTER nests under the current PART."""
    path = list(current)
    for h in new:
        kind = h.split()[0].upper()
        if kind in ("PART", "PARTS", "BOOK"):
            path = [h]
        else:
            path = [p for p in path if p.split()[0].upper() in ("PART", "PARTS", "BOOK")] + [h]
    return path


def _build_section(c: Cand, seg: list[dict], hier: list[str], ordinal: int) -> dict:
    first = seg[0]["text"]
    m = _SEC.match(first)
    rest = m["rest"]
    skip = 1
    if not rest and len(seg) > 1:                  # split layout: heading is on the next line
        rest, skip = seg[1]["text"], 2
    # a heading can wrap onto the next line(s): keep reading until the ".—" terminator appears
    # Not when the first line already breaks "Heading. Body": the ".—" found by reading on would belong to the NEXT sub-heading
    # ("B.— Sentences ...") and the section's own body would be swallowed into its heading (Code of Criminal Procedure s.30).
    if rest and not _TERM.search(rest) and not _STUB_HEAD.match(rest) and not _HEAD_BODY_BREAK.search(rest):
        joined, k = rest, skip
        while k < len(seg) and k < skip + 3 and not _TERM.search(joined) and not _ROMAN_PART.match(seg[k]["text"].strip()):
            joined = f"{joined} {seg[k]['text'].strip()}"
            k += 1
        if _TERM.search(joined) and re.search(r"\.\s*[—–\-]", joined):
            rest, skip = joined, k
    heading, remainder = _split_heading(rest)
    lines_text = [remainder] + [x["text"] for x in seg[skip:]] if remainder else [x["text"] for x in seg[skip:]]
    text = _reflow(lines_text)
    body_start = remainder or (seg[1]["text"] if len(seg) > 1 else "")
    omitted = bool(_OMIT_BODY.match(body_start)) or bool(_STUB_HEAD.match(rest)) or (len(c.covers or []) > 1) \
        or (bool(_OMIT_BODY.match(rest)) and len(text.strip()) < 60) or bool(re.search(r"\]?\s*[.—–-]*\s*Omitted\b", rest, re.I) and len(text) < 160)
    no_real_text = not text.strip() or bool(re.fullmatch(r"[\s*\].…—-]*", text))     # empty, or only stars / a closing bracket
    if not omitted and no_real_text and (not clean_heading(heading) or re.search(r"⟦\d{1,3}⟧", heading)):
        omitted = True        # no text and a stars-only or amendment-marked heading: a repealed / omitted stub
    verbatim_all = "\n".join(x["raw_text"] for x in seg)
    markers = sorted({mk for x in seg for mk in x["markers"]})
    # (marker, page) for every ⟦n⟧ token in text_verbatim, in order. Footnote numbers restart on
    # every page, so a marker can only be linked to its footnote if its page is known.
    refs = [[int(n), seg[skip - 1]["page"]] for n in _MARKER_TOKEN.findall(remainder or "")]
    for x in seg[skip:]:
        refs += [[int(n), x["page"]] for n in _MARKER_TOKEN.findall(x["text"])]
    openers, head_markers = heading_brackets(heading)
    return {
        "out_of_order": c.out_of_order,
        "number_marker": int(m["wrap"]) if (m["wrap"] and not m["br"]) else None,
        "heading_markers": head_markers,
        "heading_open": [t for t, _ in openers],              # unmatched openers: they close inside the section text
        "heading_open_markers": [mk for _, mk in openers if mk is not None],
        "heading_verbatim": heading,
        "marker_refs": refs,
        "section_no": c.num, "covers": c.covers or [c.num], "ordinal": ordinal, "heading": clean_heading(heading),
        "hierarchy_path": hier, "page_start": seg[0]["page"], "page_end": seg[-1]["page"],
        "wrapper_marker": c.wrap, "wholly_wrapped": c.wrap is not None and _wrapper_closes_at_end(seg),
        "is_omitted_stub": omitted, "markers": markers,
        "text_verbatim": text, "children": _children(text),
        "raw_verbatim": verbatim_all,
        "line_refs": [[x["page"], x["block"], x["line"]] for x in seg],
    }


_HEAD_BODY_BREAK = re.compile(r"(?<!\betc)(?<=[a-z)\]])\.\s+(?=[A-Z(])")     # a full stop after a lower-case word (not 'etc.'), then a capital: heading ends, body begins
_HEAD_TOKEN = re.compile(r"⟦(\d{1,3})⟧\[|⟦(\d{1,3})⟧|\[|\]")


def heading_brackets(heading: str) -> tuple[list[tuple[str, int | None]], list[int]]:
    """Bracket structure of a heading line.
    Returns (unmatched openers in order, markers of balanced / point spans).
    An unmatched opener belongs to the section TEXT (it closes there), so the amendment parser
    must see it; balanced spans are heading markers."""
    stack: list[tuple[str, int | None]] = []
    markers: list[int] = []
    for m in _HEAD_TOKEN.finditer(heading):
        if m.group(1):
            stack.append((f"⟦{m.group(1)}⟧[", int(m.group(1))))
        elif m.group(2):
            markers.append(int(m.group(2)))
        elif m.group(0) == "[":
            stack.append(("[", None))
        elif stack:
            tok = stack.pop()
            if tok[1] is not None:
                markers.append(tok[1])
    return stack, markers


def clean_heading(heading: str) -> str:
    """Heading for display and indexing: markers and brackets removed; a heading that is only
    omitted-words stars is empty."""
    h = re.sub(r"⟦\d{1,3}⟧", "", heading).replace("[", "").replace("]", "")
    h = re.sub(r"\s+", " ", h).strip(" .")
    return "" if re.fullmatch(r"[\s*.…—-]*", h) else h


def _split_heading(rest: str) -> tuple[str, str]:
    """Heading ends at the first '.—' (or '.–'); otherwise at the first full stop after >= 2 chars.
    A bracketed stub heading '[Silver Coins. Standard weight.] Rep. by ...' ends at its closing ']'."""
    # The Pakistan Penal Code's PDF prints quotation marks as "—" (open) and "‖" (close): "—Special law‖ A —special law‖ is a law ...".
    # A heading written that way ends at its closing mark, so the definition after it stays section text (it used to be swallowed).
    q = re.match(r"^\s*—([^‖]{1,80}?)‖\.?\s*(.*)$", rest)
    if q:
        return rest[:q.end(1) + 1].strip(), q.group(2).strip()
    if rest.startswith("["):
        close = rest.find("]")
        if close > 0:
            return rest[1:close].strip().rstrip(".").strip(), rest[close + 1:].strip().lstrip(".—–- ").strip()
    m = re.search(r"\.\s*[—–-]+\s*", rest)
    if m:
        return rest[:m.start()].strip().rstrip("."), rest[m.end():].strip()
    m = re.search(r"\]?\s*\.\s+(?=[A-Z(⟦])", rest) or re.search(r"\.(?=[A-Z][a-z])", rest)   # 2nd form: "Short title.This Act"
    if m and m.start() >= 2:
        head = rest[:m.start()].strip()
        # '2[Procedure in trial of cases]. The following...': the ']' that the pattern consumed closes a '[' inside the heading. Keep it
        # there, otherwise the heading is left with an unclosed bracket that the section text is then blamed for.
        closes = m.group().lstrip().startswith("]") and head.count("[") > head.count("]")
        return head.strip("[]") + ("]" if closes else ""), rest[m.end():].strip()
    return rest.strip().rstrip(".").strip(), ""


def _wrapper_closes_at_end(seg: list[dict]) -> bool:
    """True when the '[' that opens the wrapper is matched by a ']' that ends the section text
    (ignoring a trailing full stop, spaces and the portal's end-of-text rule)."""
    text = " ".join(x["text"] for x in seg)
    text = re.sub(r"_{5,}", " ", text).rstrip(" .")
    start = text.find("[")
    if start < 0 or not text.endswith("]"):
        return False
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "[":
            depth += 1
        elif text[i] == "]":
            depth -= 1
            if depth == 0:
                return i == len(text) - 1          # the wrapper closes exactly at the end
    return False


def _reflow(lines: list[str]) -> str:
    """Join wrapped lines; keep a line break before provisos, explanations and (a)/(1) clauses.
    A lone '(a)' line is merged with the clause text that follows it."""
    out: list[str] = []
    pending_label = ""
    for raw in lines:
        t = raw.strip()
        if not t or re.fullmatch(r"_{5,}", t):      # portal end-of-text rule: kept in raw_verbatim, not section text
            continue
        if _LABEL_ONLY.match(t):
            pending_label = t
            continue
        if pending_label:
            t = f"{pending_label} {t}"
            pending_label = ""
            out.append(t)
            continue
        if out and not _BREAK_BEFORE.match(t):
            out[-1] = f"{out[-1]} {t}"
        else:
            out.append(t)
    if pending_label:
        out.append(pending_label)
    return "\n".join(out)


def _children(text: str) -> list[dict]:
    """Top-level sub-sections (1), (2)... and lettered clauses stay INSIDE the section as children."""
    kids = []
    for line in text.split("\n"):
        m = _CHILD.match(line)
        if m:
            kids.append({"label": m[1], "text": line})
        elif line.startswith(("Provided", "Explanation", "Illustration")):
            kids.append({"label": line.split()[0].rstrip(".:—"), "text": line})
        elif kids and line:
            kids[-1]["text"] += " " + line
    return kids


def _compare(contents: dict, found: list[str], stubs: set | None = None, absent: list | None = None) -> dict:
    """Cross-check against the Act's own contents page.

    missing_from_parse : listed in the contents but not found in the body  -> blocking in the gate
    extra_in_parse     : found in the body but not listed                  -> split in two:
      inserted_not_in_contents : letter-suffixed (3A) with its base listed. Consolidated PDFs often
                                 omit inserted sections from the index, so this is only a warning.
      unexplained_extra        : anything else                           -> blocking in the gate
    """
    cn = contents["section_numbers"]
    if not contents["found"] or not cn:
        return {"status": "no_contents", "missing_from_parse": [], "extra_in_parse": [],
                "inserted_not_in_contents": [], "index_gap_extra": [], "unexplained_extra": [], "absent_from_pdf": []}
    sc, sf = set(cn), set(found)
    extra = [n for n in found if n not in sc]
    inserted = [n for n in extra if re.match(r"^\d+[A-Z]+$", n) and re.match(r"\d+", n).group() in sc]
    # the INDEX is incomplete, not the body: a plain number whose neighbours on both sides are listed
    gap = [n for n in extra if n not in inserted and n.isdigit() and str(int(n) - 1) in sc and str(int(n) + 1) in sc]
    # the INDEX is incomplete at the end, or the extra section is an omitted stub (an index often leaves those out)
    top = max((num_key(n) for n in cn), default=(0, ""))
    tail = [n for n in extra if n not in inserted and n not in gap and (n in (stubs or ()) or (n.isdigit() and str(int(n) - 1) in sc and num_key(n) > top))]
    gap = gap + tail
    run = set(sc) | set(gap)                                  # a run of plain numbers printed straight after a listed one: the index stops early
    for n in extra:
        if n not in inserted and n not in gap and n.isdigit() and str(int(n) - 1) in run:
            gap.append(n)
            run.add(n)
    unexplained = [n for n in extra if n not in inserted and n not in gap]
    gone = set(absent or [])
    missing = [n for n in cn if n not in sf and n not in gone]
    status = "match" if not missing and not extra else         "match_with_inserted" if not missing and not unexplained else "mismatch"
    return {"status": status, "missing_from_parse": missing, "extra_in_parse": extra,
            "inserted_not_in_contents": inserted, "index_gap_extra": gap, "unexplained_extra": unexplained,
            "absent_from_pdf": sorted(gone, key=num_key)}
