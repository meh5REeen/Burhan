"""Pattern rules for what the tagger has no label for: land area, property / vehicle / document numbers, year ranges,
recurring dates. English and Urdu. Runs on NORMALISED text."""
from __future__ import annotations

import re

from . import numwords_en as nen
from . import numwords_ur as nur
from .regex_layer import EN_NUM, MONTH_NUM, MONTHS_EN, MONTHS_UR, UR_NUM, Ent
from .textutil import LEFT, RIGHT

# ---------------------------------------------------------------- land area
UNITS = {   # unit: (pattern, size rank; a smaller unit may follow a larger one: "2 کنال 5 مرلہ")
    "acre": (r"acres?|ایکڑ", 4), "bigha": (r"bighas?|بیگھہ|بیگھے", 4), "kanal": (r"kanals?|کنال", 3),
    "marla": (r"marlas?|مرلہ|مرلے|مرلا", 2), "sarsai": (r"sarsais?|سرسائی", 1),
    "square_feet": (r"sq\.?\s*(?:ft|feet)\b\.?|square\s+f(?:ee|oo)t|مربع\s+فٹ|اسکوائر\s+فٹ|سکوائر\s+فٹ", 1),
    "square_yard": (r"sq\.?\s*(?:yds?|yards?)\b\.?|square\s+yards?|مربع\s+گز", 1),
    "square_metre": (r"sq\.?\s*(?:m|met(?:er|re)s?)\b\.?|square\s+met(?:er|re)s?|مربع\s+میٹر", 1)}
_UNIT_ALT = "|".join(f"(?P<{u}>{p})" for u, (p, _) in UNITS.items())
_AREA = re.compile(rf"{LEFT}(?P<n>\d[\d,]*(?:\.\d+)?|{UR_NUM}|{EN_NUM})\s*-?\s*(?:{_UNIT_ALT}){RIGHT}", re.I)
_DIM = re.compile(rf"{LEFT}(\d+(?:\.\d+)?)\s*['’]?\s*[x×*]\s*(\d+(?:\.\d+)?)\s*['’]?\s*"
                  rf"(?:sq\.?\s*ft\.?|feet|ft\.?|فٹ)", re.I)


def _number(s: str) -> float | int | None:
    s = s.strip()
    if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", s):
        v = float(s.replace(",", ""))
        return int(v) if v.is_integer() else v
    v = nur.parse(s)
    return v if v is not None else nen.parse(s)


def areas(text: str) -> list[Ent]:
    parts = []
    for m in _AREA.finditer(text):
        n, unit = _number(m["n"]), next(u for u in UNITS if m[u])
        if n is not None:
            parts.append((m.start(), m.end(), {"amount": n, "unit": unit}))
    out: list[Ent] = []
    for s, e, v in parts:
        prev = out[-1] if out else None
        if prev is not None and re.fullmatch(r"\s*(?:و|,|and)?\s*", text[prev.end:s]) \
                and UNITS[v["unit"]][1] < UNITS[(prev.value.get("parts") or [prev.value])[-1]["unit"]][1]:
            prev.value = {"parts": [*(prev.value.get("parts") or [prev.value]), v]}
            prev.end, prev.text = e, text[prev.start:e]
        else:
            out.append(Ent("AREA", s, e, text[s:e], v, source="rule", conf=0.95))
    for m in _DIM.finditer(text):
        if not any(a.start < m.end() and m.start() < a.end for a in out):
            out.append(Ent("AREA", m.start(), m.end(), m.group(0), {"dimensions": f"{m[1]}x{m[2]}", "unit": "feet"},
                           source="rule", conf=0.9))
    return out


# ---------------------------------------------------------------- numbers of land records, buildings, vehicles, documents
_KINDS = {   # kind: (English words, Urdu words, number may be a list or a range)
    "khewat": (r"khewat|khewet", r"کھیوٹ|کیوٹ|کھیوت", True), "khatooni": (r"khat(?:oo|u|au)ni", r"کھتونی|کھتونیات", True),
    "khasra": (r"khasra", r"خسرہ|خسرہ\s+جات", True), "khata": (r"khata", r"کھاتہ", True),
    "plot": (r"plot", r"پلاٹ", False), "house": (r"house|h\.", r"مکان", False),
    "flat": (r"flat|apartment|apt\.?", r"فلیٹ|اپارٹمنٹ", False), "shop": (r"shop", r"دکان|دوکان", False),
    "registration": (r"registration|reg\.?", r"رجسٹریشن", False), "engine": (r"engine", r"انجن", False),
    "chassis": (r"chassis", r"چیسس|چیسز|چیسیز", False), "mutation": (r"mutation|inteqal", r"انتقال", False),
    "registry": (r"registry|sale\s+deed", r"رجسٹری|بیع\s+نامہ", False),
    "allotment_letter": (r"allotment\s+letter", r"الاٹمنٹ\s+لیٹر", False), "cheque": (r"cheque|check", r"چیک", False),
    "pay_order": (r"pay\s+order|demand\s+draft", r"پے\s+آرڈر", False),
    "bank_account": (r"account|a/c|iban", r"اکاؤنٹ|کھاتہ\s+بینک", False)}
LAND_KINDS = {"khewat", "khatooni", "khasra", "khata"}
_EN_VAL = r"(?=[\w/\-]*\d)[A-Za-z0-9][\w/\-]*"
_UR_VAL = r"(?:[A-Z]{1,5}[ -]?)?\d[\d/\-]*(?:\s?(?:اے|بی|سی|ڈی|الف|ب|ج|د)(?!\w))?"
_MORE_EN, _MORE_UR = r"(?:\s*(?:to|,|&|and|-)\s*\d[\d/\-]*)*", r"(?:\s*(?:تا|،|,|و|اور|-)\s*\d[\d/\-]*)*"
_ID = []
for _k, (_en, _ur, _many) in _KINDS.items():
    _no = r"\s*(?:no|nos|number|numbers|#)\.?" if not _many else r"(?:\s*(?:no|nos|number|numbers|#)\.?)?"
    _ID.append((_k, re.compile(rf"{LEFT}(?:{_en}){_no}\s*[:\-]?\s*({_EN_VAL}{_MORE_EN if _many else ''})"
                               rf"{RIGHT}", re.I)))
    _no = r"\s*(?:نمبرات|نمبران|نمبر)" if not _many else r"\s*(?:نمبرات|نمبران|نمبر)?"
    _ID.append((_k, re.compile(rf"{LEFT}(?:{_ur}){_no}\s*[:\-]?\s*({_UR_VAL}{_MORE_UR if _many else ''}){RIGHT}")))
_MAUZA = re.compile(rf"{LEFT}(?:موضع|موضوع(?=\s+\S+\s+(?:تحصیل|کھیوٹ)))\s+((?:(?!(?:{'|'.join(v[1] for v in _KINDS.values())}|تحصیل|ضلع|"
                    rf"میں|کی|کے|کا|سے|پر|نے|کو|نمبر|رقبہ|واقع){RIGHT})[^\s\d،۔,()]+\s*){{1,4}})|"
                    rf"{LEFT}(?:Mauza|Mouza|Moza)\s+((?:[A-Z][\w'-]+\s*){{1,4}})")


def _clean_number(s: str) -> str:
    s = re.sub(r"\s*(?:تا|to)\s*", "-", s.strip())
    return re.sub(r"\s*(?:،|,|&|and|و|اور)\s*", ", ", s).strip()


def identifiers(text: str, area_ents: list[Ent] = ()) -> list[Ent]:
    out: list[Ent] = []
    for kind, rx in _ID:
        for m in rx.finditer(text):
            s, e = m.start(), m.end()
            for a in area_ents:          # "Khasra No. 12, 5 Marla": the 5 belongs to the area
                if s < a.start < e:
                    e = s + len(text[s:a.start].rstrip(" ،,"))
            num = text[m.start(1):e]
            if not re.search(r"\d", num) or any(o.start < e and s < o.end for o in out):
                continue
            out.append(Ent("ID", s, e, text[s:e], {"kind": kind, "number": _clean_number(num)}, source="rule", conf=0.95))
    return out


def mauzas(text: str) -> list[Ent]:
    out = []
    for m in _MAUZA.finditer(text):
        name = (m[1] or m[2]).strip()
        e = m.start(1 if m[1] else 2) + len((m[1] or m[2]).rstrip())
        out.append(Ent("LOCATION", m.start(), e, text[m.start():e], {"kind": "mauza", "name": name}, source="rule", conf=0.85))
    return out


# ---------------------------------------------------------------- dates without a year, and year ranges
_PERIOD = re.compile(r"(?<![\d/\-.])((?:19|20)\d{2})\s*(?:-|–|/|تا)\s*((?:19|20)?\d{2})(?![\d/\-.]\d|\d)")
_DAY_OF_MONTH = re.compile(rf"{LEFT}(?:ہر\s+(?:ماہ|مہینے|مہینہ)\s+کی\s+(\d{{1,2}})\s*تاریخ|"
                           r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:day\s+)?of\s+(?:each|every)\s+(?:calendar\s+)?month)", re.I)
_DAY_MONTH = re.compile(rf"{LEFT}(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({MONTHS_EN}|{MONTHS_UR}){RIGHT}(?!\.?,?\s*\d{{4}})", re.I)


def partial_dates(text: str) -> list[Ent]:
    """Values follow ISO 8601 with the unknown part left out: '---10' = the 10th of the month, '--06-30' = 30 June."""
    out = []
    for m in _PERIOD.finditer(text):
        a, b = int(m[1]), int(m[2])
        b = b if b > 99 else a // 100 * 100 + b + (100 if b < a % 100 else 0)
        if 0 < b - a <= 99 and (len(m[2]) == 4 or b - a == 1):
            out.append(Ent("PERIOD", m.start(), m.end(), m.group(0), {"from_year": a, "to_year": b}, source="rule", conf=0.9))
    for m in _DAY_OF_MONTH.finditer(text):
        d = int(m[1] or m[2])
        if 1 <= d <= 31:
            out.append(Ent("DATE", m.start(), m.end(), m.group(0), f"---{d:02d}", source="rule", conf=0.9))
    for m in _DAY_MONTH.finditer(text):
        d, mo = int(m[1]), MONTH_NUM.get(m[2].lower())
        if mo and 1 <= d <= 31 and not any(o.start < m.end() and m.start() < o.end for o in out):
            out.append(Ent("DATE", m.start(), m.end(), m.group(0), f"--{mo:02d}-{d:02d}", source="rule", conf=0.9))
    return out


def extract(text: str) -> list[Ent]:
    a = areas(text)
    out = a + identifiers(text, a) + mauzas(text)
    out += [p for p in partial_dates(text) if not any(p.start < o.end and o.start < p.end for o in out)]
    return sorted(out, key=lambda e: e.start)


_BLANK = re.compile(r"(?P<label>[^\n|.،,:()؛۔_-]{2,60})[\s:.]*(?P<line>[-_]{3,}|\.{5,})")


def blanks(text: str, lo: int, hi: int) -> list[tuple[str, int]]:
    """Fields left empty in the document: (words just before the blank line, position)."""
    out = []
    for m in _BLANK.finditer(text, lo, hi):
        label = re.sub(r"\s+", " ", m["label"]).strip()
        label = re.split(r"(?:^|\s)(?:میں|کی|کا|کے|سے|نے|کو|پر|vide|through|by|at)\s", label)[-1] if len(label.split()) > 2 else label
        label = re.sub(r"^(?:\S*\d\S*\s+)+(?=\S)", "", " ".join(label.split()[-4:]))
        if re.search(r"[^\W\d_]{2}", label):
            out.append((label, m.start("line")))
    return out
