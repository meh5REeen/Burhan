"""B3: merge rule and model evidence into a lossless partition of lines (clauses + noise)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from .rules import RuleHit

# thresholds tuned on validation data (see docs/DECISIONS.md); defaults from spec 6.4
T_RULE = 0.90
T_MODEL = 0.60
T_RULE_LOW, T_MODEL_LOW = 0.60, 0.30
T_NOISE = 0.80


@dataclass
class Segment:
    kind: str                       # clause | noise
    first: int                      # first line index
    last: int                       # last line index (inclusive)
    number: str | None = None
    heading: str | None = None
    level: int = 0
    seg_source: str = "rule"
    seg_conf: float = 0.0
    parent: int | None = None
    hdr_end: int | None = None

def is_boundary(h: RuleHit, p: dict | None) -> tuple[bool, str, float]:
    """Return (is_boundary, source, conf). p = {'B','I','H','O'} probabilities or None."""
    rc = 0.0 if (h.is_noise or h.kind == "none") else h.conf
    if p is None:
        ok = rc >= T_RULE or h.kind == "alpha" and rc >= 0.80
        return ok, "rule", rc
    pbh = p["B"] + p["H"]
    r_ok = rc >= T_RULE or (h.kind in ("alpha", "roman") and rc >= 0.80)
    m_ok = pbh >= T_MODEL
    low = rc >= T_RULE_LOW and pbh >= T_MODEL_LOW
    if r_ok and m_ok:
        return True, "rule+model", max(rc, pbh)
    if r_ok:
        return True, "rule", rc
    if m_ok:
        return True, "model", pbh
    if low:
        return True, "rule+model", (rc + pbh) / 2
    return False, "rule", 1 - max(rc, pbh)


def build_segments(lines: list[str], hits: list[RuleHit], probs: list[dict] | None = None) -> list[Segment]:
    """Partition lines [0, n) into clause and noise segments. Every line belongs to exactly one segment."""
    n = len(lines)
    segs: list[Segment] = []
    cur: Segment | None = None

    def close():
        nonlocal cur
        if cur is not None:
            segs.append(cur)
            cur = None

    for i, (t, h) in enumerate(zip(lines, hits)):
        p = probs[i] if probs else None
        blank = not t.strip()
        noise = (h.is_noise and not (p and p["B"] > 0.5)) or (
            p is not None and p["O"] >= T_NOISE and h.kind == "none" and not blank)
        if noise:
            if cur is not None and cur.kind == "noise":
                cur.last = i
            else:
                close()
                cur = Segment("noise", i, i, seg_source="rule" if h.is_noise else "model",
                              seg_conf=h.conf if h.is_noise else p["O"])
            continue
        if cur is not None and cur.kind == "noise" and blank:
            cur.last = i
            continue
        b, src, conf = is_boundary(h, p)
        if blank:
            b = False
        if b:
            if _section_title_then_first_sub(cur, h, lines, i):
                # "5. Confidentiality" then "5.1 The Employee shall not ...": the title heads its first sub-clause
                cur.heading = _strip_number(lines[cur.first])
                cur.hdr_end = cur.first
                cur.last = i
                cur.number = h.label
                cur.seg_source, cur.seg_conf = src, max(cur.seg_conf, conf)
                continue
            heading_only = (cur is not None and cur.kind == "clause" and cur.heading is not None
                            and cur.hdr_end is not None and cur.last == cur.hdr_end and cur.number is None)
            if heading_only and h.kind in ("num", "alpha", "roman") and not h.is_heading:
                # heading line followed by a numbered clause: keep the heading with the clause
                cur.last = i
                cur.number, cur.level = h.label, h.level
                cur.seg_source, cur.seg_conf = src, conf
                continue
            if heading_only and (h.is_heading or (p is not None and p["H"] > p["B"] and h.kind == "none")):
                cur.last = i                      # consecutive heading lines form one heading block
                cur.heading = cur.heading + " " + t.strip()
                cur.hdr_end = i
                continue
            close()
            cur = Segment("clause", i, i, number=h.label, level=h.level, seg_source=src, seg_conf=conf)
            if h.is_heading or (p is not None and p["H"] > p["B"] and h.kind == "none"):
                cur.heading = t.strip()
                cur.hdr_end = i
            continue
        if cur is None or cur.kind == "noise":
            close()
            cur = Segment("clause", i, i, seg_source="rule", seg_conf=0.5)
            continue
        cur.last = i
    close()
    # headings that stand alone as H lines: attach to the following clause (merge two segments)
    return _opening_and_closing(_attach_headings(segs, lines), lines)


_NUM_PREFIX = re.compile(r"^\s*(?:(?:clause|section|article)\s+)?\d+(?:\.\d+){0,3}[\.\):]?\s+", re.I)


def _strip_number(line: str) -> str:
    return _NUM_PREFIX.sub("", line, count=1).strip()


def _section_title_then_first_sub(cur: Segment | None, h: RuleHit, lines: list[str], i: int) -> bool:
    """True when `cur` is only a numbered section title ("5. Confidentiality & Covenants") and line i opens its first
    sub-clause ("5.1 ..."). The title alone is not a clause the reader can act on."""
    if cur is None or cur.kind != "clause" or cur.number is None or cur.heading is not None:
        return False
    if h.kind != "num" or not h.label or h.level != cur.level + 1 or not h.label.startswith(cur.number + "."):
        return False
    if any(lines[k].strip() for k in range(cur.first + 1, i)):
        return False
    title = _strip_number(lines[cur.first])
    return 0 < len(title.split()) <= 12 and len(title) <= 90 and title[-1] not in ".;,،۔"


def _attach_headings(segs: list[Segment], lines: list[str]) -> list[Segment]:
    out: list[Segment] = []
    i = 0
    remap: dict[int, int] = {}
    while i < len(segs):
        s = segs[i]
        if (s.kind == "clause" and s.heading and s.number is None and s.first == s.last
                and i + 1 < len(segs) and segs[i + 1].kind == "clause" and segs[i + 1].heading is None
                and segs[i + 1].parent is None and segs[i + 1].level == 0):
            nxt = segs[i + 1]
            nxt.first = s.first
            nxt.heading = s.heading
            nxt.seg_source = "rule" if s.seg_source == nxt.seg_source else nxt.seg_source
            remap[i] = i + 1
            i += 1
            continue
        remap[i] = i
        out.append(s)
        i += 1
    return out


_PARTY_LINE = re.compile(
    r"^\s*\(?(?:(?:فریقین|فریق|شریک)\s+(?:اول|دوم|دوئم|سوم|ثانی)|مالک\s+مکان|کرایہ\s+دار|بائع|مشتری|خریدار|فروخت\s+کنندہ|"
    r"(?:first|second)\s+(?:party|part|partner)|seller|buyer|vendor|vendee|purchaser|landlord|tenant|lessor|lessee|between|and)\b", re.I)
_PERSON_LINE = re.compile(r"(?<!\w)(?:ولد|بنت|دختر|زوجہ|ساکن|سکنہ|[sdwr]/o|son\s+of|daughter\s+of|wife\s+of|resident\s+of)(?!\w)", re.I)
CLOSING = re.compile(
    r"\s*(?:in\s+witness\s+whereof|signatures?\s+of\b|signed\s+(?:by|and)\b|witness(?:es)?\s*(?:no\.?)?\s*\d?\s*[:.]|"
    r"(?:لہٰذا|لہذا)\s+(?:یہ|بقائمی)|دستخط|گواہ(?:ان)?\s*(?:نمبر|شد|:)|العبد)", re.I)


def _opening_and_closing(segs: list[Segment], lines: list[str]) -> list[Segment]:
    """Only for documents with numbered clauses: (1) the lines naming the parties before clause 1 belong to the opening,
    never to noise; (2) the closing statement, signatures and witnesses are not part of the last clause."""
    first = next((i for i, s in enumerate(segs) if s.number is not None and s.level == 0), None)
    if first is None:
        return segs
    out: list[Segment] = []
    for i, s in enumerate(segs):
        t = lines[s.first]
        if i < first and (_PARTY_LINE.match(t) or _PERSON_LINE.search(t)) and len(segs) > 1:
            if out and out[-1].kind == "clause":
                out[-1].last = s.last
                continue
            s.kind = "clause"
        if i >= first and s.kind == "clause":
            if out and s.number is None and CLOSING.match(t) and out[-1].number is None and CLOSING.match(lines[out[-1].first]):
                out[-1].last = s.last
                continue
            cut = next((k for k in range(s.first + 1, s.last + 1) if CLOSING.match(lines[k])), None)
            if cut is not None:
                out += [replace(s, last=cut - 1), Segment("clause", cut, s.last, seg_source="rule", seg_conf=0.9)]
                continue
        out.append(s)
    return out


def check_partition(segs: list[Segment], n_lines: int) -> bool:
    """Lossless invariant at line level: segments tile [0, n_lines) in order without overlap."""
    pos = 0
    for s in segs:
        if s.first != pos or s.last < s.first:
            return False
        pos = s.last + 1
    return pos == n_lines
