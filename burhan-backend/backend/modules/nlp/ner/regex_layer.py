"""C1: regex entity layer with value normalisation. Runs on NORMALISED text."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz.distance import Levenshtein

from . import numwords_en as nen
from . import numwords_ur as nur
from .textutil import LEFT, RIGHT

CNIC = r"(?<!\d)\d{5}\s*[-‐–]?\s*\d{7}\s*[-‐–]?\s*\d(?!\d)"
PHONE = r"(?<!\d)(?:\+92[\s-]?|0)3\d{2}[\s-]?\d{7}(?!\d)"
PCT = (r"\d+(?:\.\d+)?\s*(?:%(?:\s*فیصد)?|percent|per\s*cent|فیصد)"
       r"|(?<![\d%])(?<!\d )%\d+(?:\.\d+)?(?:\s*فیصد)?")   # Urdu typing often puts the sign first: %50
UR_NUM = rf"(?:{nur.NUMWORD_PATTERN})(?:\s+(?:{nur.NUMWORD_PATTERN}))*"
EN_NUM = rf"(?:{nen.NUMWORD_PATTERN})(?:[\s-]+(?:and\s+)?(?:{nen.NUMWORD_PATTERN}))*"
MONEY_EN = (r"(?:Rs\.?|PKR|Rupees)\s*\d[\d,]*(?:\.\d+)?(?:\s*/-)?(?:\s*(?:lakh|lac|crore|million|thousand)\b)?"
            r"|\d[\d,]*(?:\.\d+)?\s*(?:/-\s*)?(?:rupees|PKR)\b(?:\s*(?:روپے|روپیہ|روپئے))?"   # "PKR روپے" is one amount
            rf"|\b{EN_NUM}\s+rupees\b|\brupees\s+(?:{EN_NUM})(?:\s+only)?\b")
MONEY_UR = rf"{LEFT}(?:مبلغ\s*)?(?:\d[\d,]*|{UR_NUM})\s*(?:/-\s*)?(?:روپے|روپیہ|روپئے)"
MONTHS_EN = ("January|February|March|April|May|June|July|August|September|October|November|December|"
             "Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec")
MONTHS_UR = "جنوری|فروری|مارچ|اپریل|مئی|جون|جولائی|اگست|ستمبر|اکتوبر|نومبر|دسمبر"
DATE = (r"\b\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}\b"
        rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?(?:{MONTHS_EN})\.?,?\s+\d{{4}}"
        rf"|\b(?:{MONTHS_EN})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}"
        rf"|(?:مورخہ\s*)?\d{{1,2}}\s*(?:{MONTHS_UR})\s*\d{{4}}")
DATE_FUZZ = r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?([A-Za-z]{3,9}),?\s+\d{4}"
DUR_EN = (rf"\b(?:\d+|{EN_NUM})(?:\s*\(\d+\))?[\s-]*(?:calendar\s+|working\s+|business\s+)?"   # also "two-month"
          r"(?:hour|day|week|month|year)s?\b")
DUR_UR = (rf"{LEFT}(?:\d+|{UR_NUM})(?:\s*\(\s*\d+\s*\))?\s*"     # also "تین (3) سال"
          rf"(?:گھنٹے|گھنٹہ|دن|یوم|ایام|ہفتے|ہفتہ|ماہ|مہینے|مہینہ|سال|برس){RIGHT}")

MONTH_NUM = {m.lower(): i + 1 for i, m in enumerate(
    "January February March April May June July August September October November December".split())}
MONTH_NUM.update({k[:3].lower(): v for k, v in list(MONTH_NUM.items())})
MONTH_NUM["sept"] = 9
_UR_MONTHS = "جنوری فروری مارچ اپریل مئی جون جولائی اگست ستمبر اکتوبر نومبر دسمبر".split()
MONTH_NUM.update({m: i + 1 for i, m in enumerate(_UR_MONTHS)})

UNIT_MAP = {"hour": "hour", "hours": "hour", "گھنٹے": "hour", "گھنٹہ": "hour", "day": "day","days": "day", "week": "week", "weeks": "week", "month": "month",
            "months": "month", "year": "year", "years": "year",
            "دن": "day", "یوم": "day", "ایام": "day", "ہفتے": "week", "ہفتہ": "week",
            "ماہ": "month", "مہینے": "month", "مہینہ": "month", "سال": "year", "برس": "year"}


@dataclass
class Ent:
    type: str
    start: int
    end: int
    text: str
    value: object = None
    source: str = "regex"
    conf: float = 0.99
    ent_id: str = ""
    clause_id: str = ""
    extra: dict = field(default_factory=dict)


def _num_from_digits_or_words(s: str) -> int | None:
    s = s.strip()
    if re.fullmatch(r"\d[\d,]*", s):
        return int(s.replace(",", ""))
    if re.fullmatch(r"\d+\.\d+", s):
        return int(float(s))
    return nur.parse(s) if nur.parse(s) is not None else nen.parse(s)


def parse_money(text: str) -> int | None:
    t = text.strip().rstrip(".,")
    mult = 1
    m = re.search(r"\b(lakh|lac|crore|million|thousand)\b", t, re.I)
    if m:
        mult = nen.SCALES.get(m.group(1).lower()) or {"thousand": 1000}.get(m.group(1).lower(), 1)
    digits = re.search(r"\d[\d,]*(?:\.\d+)?", t)
    if digits:
        val = float(digits.group(0).replace(",", ""))
        return int(round(val * mult))
    body = re.sub(r"(?:مبلغ|روپے|روپیہ|روپئے|rupees|/-)", " ", t, flags=re.I).strip()
    v = nur.parse(body)
    if v is None:
        v = nen.parse(body)
    return v


def parse_duration(text: str) -> dict | None:
    unit = None
    for w, u in UNIT_MAP.items():
        if re.search(rf"{LEFT}{w}{RIGHT}", text, re.I):
            unit = u
            break
    if unit is None:
        return None
    paren = re.search(r"\(\s*(\d+)\s*\)", text)
    if paren:
        return {"amount": int(paren.group(1)), "unit": unit}
    d = re.search(r"\d+", text)
    if d:
        return {"amount": int(d.group(0)), "unit": unit}
    body = re.sub(r"(calendar|working|business)|(hours?|days?|weeks?|months?|years?)|"
                  r"(گھنٹے|گھنٹہ|دن|یوم|ایام|ہفتے|ہفتہ|ماہ|مہینے|مہینہ|سال|برس)", " ", text, flags=re.I).strip(" -")
    v = nur.parse(body)
    if v is None:
        v = nen.parse(body)
    return None if v is None else {"amount": v, "unit": unit}


def _month(token: str) -> int | None:
    t = token.lower().strip(".")
    if t in MONTH_NUM:
        return MONTH_NUM[t]
    best = None
    for name, num in MONTH_NUM.items():
        if len(name) >= 4 and Levenshtein.distance(t, name) <= 1:
            best = num
    return best


def parse_date(text: str) -> str | None:
    t = text.replace("مورخہ", "").strip()
    m = re.match(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})$", t)
    if m:
        d, mo, y = int(m[1]), int(m[2]), int(m[3])
        y += 2000 if y < 100 else 0
        return _iso(y, mo, d)
    m = re.match(r"(\d{1,2})(?:st|nd|rd|th)?\s*(?:day\s+of\s+)?([^\d\s,.]+)\.?,?\s*(\d{4})$", t, re.I)
    if m:
        mo = _month(m[2])
        return _iso(int(m[3]), mo, int(m[1])) if mo else None
    m = re.match(r"([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$", t)
    if m:
        mo = _month(m[1])
        return _iso(int(m[3]), mo, int(m[2])) if mo else None
    return None


def _iso(y: int, m: int, d: int) -> str | None:
    import datetime
    try:
        return datetime.date(y, m, d).isoformat()
    except ValueError:
        return None


def parse_cnic(text: str) -> str | None:
    d = re.sub(r"\D", "", text)
    return f"{d[:5]}-{d[5:12]}-{d[12]}" if len(d) == 13 else None


def _trim(text: str, s: int, e: int) -> tuple[int, int]:
    while e > s and text[e - 1] in " ,.\n":
        # keep a trailing '/-' marker or abbreviation dot after Rs
        e -= 1
    return s, e


_PATTERNS = [
    ("CNIC", re.compile(CNIC)), ("PHONE", re.compile(PHONE)), ("PERCENT", re.compile(PCT, re.I)),
    ("MONEY", re.compile(MONEY_EN, re.I)), ("MONEY", re.compile(MONEY_UR)),
    ("DATE", re.compile(DATE, re.I)), ("DURATION", re.compile(DUR_EN, re.I)),
    ("DURATION", re.compile(DUR_UR)),
]


def extract(text: str) -> list[Ent]:
    """Find regex entities in normalised `text`. Longest span wins among overlaps."""
    cands: list[Ent] = []
    for typ, pat in _PATTERNS:
        for m in pat.finditer(text):
            s, e = _trim(text, m.start(), m.end())
            frag = text[s:e]
            val: object
            if typ == "CNIC":
                val = parse_cnic(frag)
                if val is None:
                    continue
            elif typ == "PHONE":
                val = re.sub(r"[\s-]", "", frag)
            elif typ == "PERCENT":
                val = float(re.search(r"\d+(?:\.\d+)?", frag).group(0))
            elif typ == "MONEY":
                val = parse_money(frag)
                if not val:
                    continue
            elif typ == "DATE":
                val = parse_date(frag)
                if val is None:
                    continue
            else:
                val = parse_duration(frag)
                if val is None:
                    continue
            cands.append(Ent(typ, s, e, frag, val))
    # OCR-tolerant month names (edit distance 1)
    for m in re.finditer(DATE_FUZZ, text):
        if _month(m.group(1)) and not any(c.type == "DATE" and c.start <= m.start() < c.end for c in cands):
            frag = text[m.start():m.end()]
            v = parse_date(frag)
            if v:
                cands.append(Ent("DATE", m.start(), m.end(), frag, v, conf=0.9))
    # resolve overlaps: longest first, ties -> earlier
    cands.sort(key=lambda e: (-(e.end - e.start), e.start))
    kept: list[Ent] = []
    for c in cands:
        if not any(c.start < k.end and k.start < c.end for k in kept):
            kept.append(c)
    return sorted(kept, key=lambda e: e.start)
