"""C4: relations, definitions, slots and obligations. Works on normalised text + doc-level entity offsets."""
from __future__ import annotations

import re

from .lexicon import keywords
from .regex_layer import Ent
from .textutil import LEFT, RIGHT

_CUES = {
    "CHILD_OF": [r"s/o", r"son\s+of", r"d/o", r"daughter\s+of", "ولد", "پسر", "بنت", "دختر"],
    "SPOUSE_OF": [r"w/o", r"wife\s+of", r"widow\s+of", "زوجہ", "بیوہ"],
    "RESIDES_AT": [r"r/o", r"resident\s+of", r"residing\s+at", "ساکن", "سکنہ", "رہائشی", "مقیم"],
}
_CUE_RE = {k: re.compile(LEFT + "(?:" + "|".join(v) + ")" + RIGHT, re.I)
           for k, v in _CUES.items()}
_NAME = r"[A-Z][a-zA-Z.'-]+(?:\s+[A-Z][a-zA-Z.'-]+){0,3}"
_REL_NAME_RE = re.compile(rf"({_NAME})\s+(?:s/o|d/o|w/o|son\s+of|daughter\s+of|wife\s+of)\s+({_NAME})")
_DEF_EN = re.compile(r"hereinafter\s+(?:referred\s+to\s+as|called)\s+(?:the\s+)?[\"“”'‘’]?\s*(?:the\s+)?"
                     r"(?!the\b)(?!said\b|agreement\b|plot\b|property\b)([\w]+(?:[\s/]+[\w]+)?)[\"“”'‘’]?", re.I)
_DEF_UR = re.compile(r"جسے\s+(?:آئندہ|بعد\s*ازاں)\s+(.+?)\s+(?:کہا|لکھا|پکارا)\s+جائے\s+گا")
_ADDR_STOP = re.compile(r"\s+(?:holder\s+of|bearing|having|CNIC|C\.N\.I\.C|hereinafter|\(|،|,\s*(?:holder|CNIC)|حامل|شناختی)", re.I)
_SENT_END = re.compile(r"[.۔!?؟]")


def rule_persons(text: str, ents: list[Ent], lo: int, hi: int) -> list[Ent]:
    """Rule-based PERSON fallback around relation cues ('X s/o Y'), used when no model PERSON overlaps."""
    out = []
    seg = text[lo:hi]
    for m in _REL_NAME_RE.finditer(seg):
        for g in (1, 2):
            s, e = lo + m.start(g), lo + m.end(g)
            if not any(x.start < e and s < x.end for x in ents + out):
                out.append(Ent("PERSON", s, e, text[s:e], None, source="rule", conf=0.6))
    return out


def relations(text: str, ents: list[Ent], lo: int, hi: int) -> list[dict]:
    rels: list[dict] = []
    persons = sorted([e for e in ents if e.type == "PERSON" and lo <= e.start < hi], key=lambda e: e.start)
    locs = [e for e in ents if e.type == "LOCATION" and lo <= e.start < hi]
    for rtype, cre in _CUE_RE.items():
        for m in cre.finditer(text, lo, hi):
            before = [p for p in persons if p.end <= m.start() and m.start() - p.end <= 4]
            if rtype == "RESIDES_AT":
                before = [p for p in persons if p.end <= m.start() and m.start() - p.end <= 120]
            if not before:
                continue
            head = before[-1]
            if rtype in ("CHILD_OF", "SPOUSE_OF"):
                after = [p for p in persons if p.start >= m.end() and p.start - m.end() <= 4]
                if after:
                    rels.append({"type": rtype, "head": head, "tail": after[0], "alias": None})
            else:
                after = [l for l in locs if l.start >= m.end() and l.start - m.end() <= 10]
                if after:
                    tail = after[0]
                else:  # rule-based address span after the cue
                    s = m.end()
                    while s < hi and text[s] in " :-":
                        s += 1
                    stop = _ADDR_STOP.search(text, s, min(hi, s + 120))
                    e = stop.start() if stop else min(hi, s + 80)
                    e = min(e, (text.find("\n", s) if text.find("\n", s) != -1 else hi))
                    if e - s < 3:
                        continue
                    tail = Ent("LOCATION", s, e, text[s:e].rstrip(" ,.،۔"), None, source="rule", conf=0.5)
                    tail.end = tail.start + len(tail.text)
                rels.append({"type": rtype, "head": head, "tail": tail, "alias": None})
    ids = [e for e in ents if e.type == "CNIC" and lo <= e.start < hi]
    for cn in ids:
        prev = [p for p in persons if p.end <= cn.start and len(text[p.end:cn.start].split()) <= 15]
        if prev:
            rels.append({"type": "HAS_ID", "head": prev[-1], "tail": cn, "alias": None})
    # In "X s/o Y, r/o Z, CNIC N" the address and ID belong to X, not to the parent or spouse named just before them.
    family = [r for r in rels if r["type"] in ("CHILD_OF", "SPOUSE_OF")]
    for r in rels:
        if r["type"] in ("RESIDES_AT", "HAS_ID"):
            r["head"] = next((f["head"] for f in family if f["tail"] is r["head"]), r["head"])
    return rels


def definitions(text: str, ents: list[Ent], lo: int, hi: int, unlinked: bool = False) -> list[dict]:
    """unlinked=True also returns definitions without a name before them (a blank form), with head None."""
    out = []
    for rx in (_DEF_EN, _DEF_UR):
        for m in rx.finditer(text, lo, hi):
            prev = [e for e in ents if e.type in ("PERSON", "ORG") and e.end <= m.start()]
            if not prev and not unlinked:
                continue
            head = max(prev, key=lambda e: e.end) if prev else None
            out.append({"type": "DEFINED_AS", "head": head, "tail": None, "alias": m.group(1).strip(),
                        "span": (m.start(1), m.end(1))})
    return out


def _kw_positions(text: str, kws: list[str], lo: int, hi: int) -> list[int]:
    pos = []
    low = text.lower()
    for k in kws:
        for m in re.finditer(re.escape(k.lower()), low[lo:hi]):
            pos.append(lo + m.start())
    return pos


# A date counts as a start or an end date only when a cue word is attached to it.
_START_EN = re.compile(r"\b(?:commenc(?:e|es|ed|ing|ement)|effective|(?:tak(?:e|es|ing)|took)\s+effect|starting|starts?|w\.?e\.?f\.?)(?![a-z])", re.I)
_END_EN = re.compile(r"\b(?:expir(?:e|es|ed|ing|y|ation)|ending|ends?|until|terminat(?:e|es|ing)\s+on)(?![a-z])", re.I)
_CLAUSE_END = re.compile(r"[.۔!?؟](?=\s|$)")


def _sentence(text: str, s: int, e: int, lo: int, hi: int) -> tuple[int, int]:
    """Bounds of the sentence around [s, e). A dot inside a number or abbreviation like 'dt.19' does not end it."""
    left = max([lo] + [m.end() for m in _CLAUSE_END.finditer(text, lo, s)])
    m = _CLAUSE_END.search(text, e, hi)
    return left, (m.start() if m else hi)


def date_role(text: str, d: Ent, lo: int, hi: int) -> str | None:
    """'start_date', 'end_date' or None: one date can never be both."""
    cfg = keywords()["slots"]
    ur_cues = {"start_date": cfg["start_date"]["ur"], "end_date": [k for k in cfg["end_date"]["ur"] if k != "ختم"]}
    left, right = _sentence(text, d.start, d.end, lo, hi)
    # English: the cue comes before the date; the closest one wins.
    before = text[max(left, d.start - 100):d.start]
    found = [(m.end(), name) for name, rx in (("start_date", _START_EN), ("end_date", _END_EN))
             for m in rx.finditer(before)]
    if found:
        return max(found)[1]
    # Urdu: "01-02-2026 سے شروع", "31-12-2026 کو ختم"; the case word after the date decides.
    after = text[d.end:right]
    if re.match(r"ء?\s*(?:سے|تا)(?!\w)", after):
        return "start_date"
    if re.match(r"ء?\s*کو\s+(?:ختم|اختتام|مکمل|پوری)", after):
        return "end_date"
    if re.match(r"ء?\s*تک(?!\w)", after):  # "... سے ... تک" is a term; "30 جون تک ادا کرے گا" is a payment deadline
        return "end_date" if re.search(rf"{LEFT}(?:مدت|میعاد|شروع|سے){RIGHT}", text[left:d.start]) and "ادا" not in after[:30] else None
    # Urdu: the cue can be on either side.
    a, b = max(left, d.start - 40), min(right, d.end + 40)
    near = []
    for name, words in ur_cues.items():
        for w in words:
            for m in re.finditer(rf"{LEFT}{re.escape(w)}{RIGHT}", text[a:b]):
                s, e = a + m.start(), a + m.end()
                near.append((d.start - e if e <= d.start else s - d.end, name))
    return min(near)[1] if near else None


_NOTICE_AFTER = re.compile(r"\s*\)?\s*(?:['’]s?\s*)?(?:(?:prior|advance|written|previous|clear|of)\s+){0,3}notice\b", re.I)
_NOTICE_BEFORE = re.compile(r"\bnotice\b(?P<gap>[^.]{0,80}?)\b(?:of|not\s+less\s+than|no\s+less\s+than|at\s+least|"
                            r"minimum(?:\s+of)?|period(?:\s+(?:shall|will)\s+be|\s+is|\s*:)?)\s*(?:a\s+)?$", re.I)
# "three business days after mailing" says when a notice counts as delivered; it is not a notice period.
_DELIVERY_AFTER = re.compile(r"\s*\)?\s*(?:after|following)\b", re.I)


def is_notice_period(text: str, d: Ent, lo: int, hi: int) -> bool:
    left, right = _sentence(text, d.start, d.end, lo, hi)
    before, after = text[max(left, d.start - 120):d.start], text[d.end:right]
    if _DELIVERY_AFTER.match(after):
        return False
    if _NOTICE_AFTER.match(after):
        return True
    m = _NOTICE_BEFORE.search(before)
    if m and not re.search(r"\b(?:within|cure|remed\w+)\b", m.group("gap"), re.I):
        return True
    return "نوٹس" in text[max(left, d.start - 30):min(right, d.end + 30)]


_ENDS = re.compile(r"terminat|vacat|resign|cancel|retire|\bend\b|leave|ختم|منسوخ|خالی|علیحدہ|استعفیٰ", re.I)


def slots(text: str, ents: list[Ent], clauses: list[tuple[str, int, int]]) -> dict:
    """clauses: list of (clause_id, lo, hi) in normalised coordinates."""
    cfg = keywords()["slots"]
    out: dict = {k: None for k in cfg}
    best_notice = False
    for cid, lo, hi in clauses:
        inside = sorted((e for e in ents if lo <= e.start < hi and e.value is not None), key=lambda e: e.start)
        for d in inside:
            if d.type == "DATE" and not str(d.value).startswith("--"):   # recurring dates are not start / end dates
                role = date_role(text, d, lo, hi)
                if role and out[role] is None:
                    out[role] = {"value": d.value, "ent": d, "clause_id": cid}
            elif d.type == "DURATION" and is_notice_period(text, d, lo, hi):
                # the notice for ending the contract, rather than e.g. "24 hours notice" before an inspection
                a, b = _sentence(text, d.start, d.end, lo, hi)
                ends = bool(_ENDS.search(text, a, b))
                if out["notice_period"] is None and d.value["unit"] != "hour" or ends and not best_notice:
                    out["notice_period"] = {"value": d.value, "ent": d, "clause_id": cid}
                    best_notice = ends
        for name, spec in cfg.items():
            if out[name] is not None or name in ("start_date", "end_date", "notice_period"):
                continue
            kpos = _kw_positions(text, spec["en"] + spec["ur"], lo, hi)
            cands = [e for e in inside if e.type == spec["type"]]
            if not kpos or not cands:
                continue
            best = min(cands, key=lambda e: min(abs(e.start - k) for k in kpos))
            out[name] = {"value": best.value, "ent": best, "clause_id": cid}
    return out
