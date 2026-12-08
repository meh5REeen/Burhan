"""B1: rule-based clause splitter with numbering-sequence check. Operates on NORMALISED lines."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

EN_NUM = re.compile(r"^\s*(?:(?:clause|section|article)\s+)?(\d+(?:\.\d+){0,3})[\.\):]?\s+\S", re.I)
EN_ALPHA = re.compile(r"^\s*\(?([a-z]|[ivxlc]{1,5})\)\s+\S", re.I)
EN_HEAD = re.compile(r"^\s*(?:ARTICLE|SECTION|SCHEDULE|ANNEXURE|RECITALS|WHEREAS)\b", re.I)
UR_NUM = re.compile(r"^\s*(?:(?:شق|دفعہ|شرط|نمبر)\s*)?(\d+(?:\.\d+){0,3})\s*[۔\.\)\-:]\s*\S")
UR_ALPHA = re.compile(r"^\s*\(?(الف|ب|ج|د|ہ|و|ز|ح|ط|ی)\)\s*\S")
ROMAN_ART = re.compile(r"^\s*(?:ARTICLE|SECTION)\s+([IVXLC]+)\b", re.I)
NOISE_RES = [
    re.compile(r"^\s*(?:page\s*\d+(?:\s*(?:of|/)\s*\d+)?|صفحہ\s*(?:نمبر\s*)?\d+(?:\s*از\s*\d+)?)\s*$", re.I),
    re.compile(r"^\s*[-–—]?\s*\d{1,3}\s*[-–—]?\s*$"),
    re.compile(r"^\s*(?:ATTESTED|NOTARIZED|NOTARISED|تصدیق\s*شدہ|مہر)\s*$", re.I),
]
ROMAN_VALUES = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
UR_ALPHA_ORDER = ["الف", "ب", "ج", "د", "ہ", "و", "ز", "ح", "ط", "ی"]

_RES = Path(__file__).resolve().parents[1] / "resources"


def _load_headings() -> set[str]:
    import yaml
    out: set[str] = set()
    for lang in ("en", "ur"):
        p = _RES / f"headings_{lang}.yaml"
        if p.exists():
            data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            for item in data.get("entries", []):
                t = item["text"] if isinstance(item, dict) else item
                out.add(re.sub(r"\W+", " ", t.lower()).strip())
    return out


HEADINGS = _load_headings()


def roman_to_int(s: str) -> int | None:
    s = s.lower()
    if not s or any(c not in ROMAN_VALUES for c in s):
        return None
    tot = 0
    for i, c in enumerate(s):
        v = ROMAN_VALUES[c]
        tot += -v if i + 1 < len(s) and ROMAN_VALUES[s[i + 1]] > v else v
    return tot


@dataclass
class RuleHit:
    kind: str = "none"          # num | alpha | roman | head | noise | none
    label: str | None = None    # numbering token
    level: int = 0              # 0 top clause, >=1 sub-clause
    conf: float = 0.0
    is_noise: bool = False
    is_heading: bool = False


@dataclass
class _State:
    last_top: int = 0
    last_path: list[int] = field(default_factory=list)
    last_alpha: int = 0
    last_roman: int = 0
    last_ur_alpha: int = -1


def _heading_like(text: str) -> bool:
    t = text.strip()
    if not t or len(t.split()) > 6 or t[-1] in ".۔;,:،" or len(t) > 60:
        return False
    key = re.sub(r"\W+", " ", t.lower()).strip()
    if key in HEADINGS:
        return True
    letters = [c for c in t if c.isalpha()]
    if len(letters) >= 3 and t.isascii() and t.upper() == t:
        return True
    return False


def detect(lines: list[str]) -> list[RuleHit]:
    """Return one RuleHit per (normalised) line."""
    hits: list[RuleHit] = []
    st = _State()
    freq: dict[str, int] = {}
    for t in lines:
        k = t.strip().lower()
        if k:
            freq[k] = freq.get(k, 0) + 1
    for t in lines:
        s = t.strip()
        if not s:
            hits.append(RuleHit())
            continue
        if any(r.match(t) for r in NOISE_RES) or (
                freq.get(s.lower(), 0) >= 3 and len(s.split()) <= 10 and not re.match(r"^\s*\(?\d", s)
                and not EN_ALPHA.match(t)):
            hits.append(RuleHit("noise", conf=0.9, is_noise=True))
            continue
        m = EN_NUM.match(t) or UR_NUM.match(t)
        if m and not re.match(r"^\s*\d{4}\b\s*$", s) and _plausible_number(m.group(1), t):
            parts = [int(x) for x in m.group(1).split(".")]
            level = len(parts) - 1
            conf = _num_conf(st, parts)
            # a bare small number followed by a unit word ("5 days") is not numbering
            if level == 0 and re.match(r"^\s*\d+\s+(?:days?|weeks?|months?|years?|%|percent|rupees|دن|ماہ|سال)\b", t, re.I):
                conf = min(conf, 0.70)
            _advance(st, parts, conf)
            hits.append(RuleHit("num", m.group(1), level, conf))
            continue
        rm = ROMAN_ART.match(t)
        if rm and roman_to_int(rm.group(1)):
            hits.append(RuleHit("head", rm.group(1), 0, 0.95 if re.match(r"^\s*ARTICLE", t, re.I) else 0.60, is_heading=True))
            st.last_top = 0
            continue
        am = EN_ALPHA.match(t)
        if am:
            tok = am.group(1).lower()
            hits.append(_alpha_hit(st, tok))
            continue
        um = UR_ALPHA.match(t)
        if um:
            idx = UR_ALPHA_ORDER.index(um.group(1))
            ok = idx == st.last_ur_alpha + 1
            st.last_ur_alpha = idx
            hits.append(RuleHit("alpha", um.group(1), 1, 0.80 if ok else 0.65))
            continue
        if EN_HEAD.match(t) or _heading_like(t):
            hits.append(RuleHit("head", None, 0, 0.60, is_heading=True))
            continue
        hits.append(RuleHit())
    return hits


_SEP_AFTER_NUM = re.compile(r"^\s*(?:(?:clause|section|article|شق|دفعہ|شرط|نمبر)\s*)?\d+(?:\.\d+)*\s*[\.\):۔\-]", re.I)


def _plausible_number(tok: str, line: str) -> bool:
    """A year or a large figure that starts a wrapped line ("2017 of Pakistan, having ...") is not clause numbering.
    Taking it as numbering would also derail the sequence check, so every real clause number after it looks wrong."""
    parts = [int(x) for x in tok.split(".")]
    if any(x >= 1000 for x in parts):
        return False
    if len(parts) == 1 and parts[0] >= 100 and not _SEP_AFTER_NUM.match(line):
        return False
    return True


def _num_conf(st: _State, parts: list[int]) -> float:
    if len(parts) == 1:
        exp = st.last_top + 1
        if st.last_top == 0:
            return 0.95 if parts[0] == 1 else 0.70
        if parts[0] == exp:
            return 0.95
        if exp < parts[0] <= exp + 2:     # OCR may have eaten a clause number: tolerate small skips
            return 0.90
        return 0.70
    parent = parts[:-1]
    if st.last_path[:len(parent)] != parent:
        return 0.70
    if len(st.last_path) == len(parts) and st.last_path[:-1] == parent:
        return 0.95 if parts[-1] == st.last_path[-1] + 1 else 0.70
    return 0.95 if parts[-1] == 1 else 0.70


def _advance(st: _State, parts: list[int], conf: float) -> None:
    if conf >= 0.90 or st.last_top == 0:
        if len(parts) == 1:
            st.last_top = parts[0]
        st.last_path = parts
        st.last_alpha = st.last_roman = 0
        st.last_ur_alpha = -1


def _alpha_hit(st: _State, tok: str) -> RuleHit:
    r = roman_to_int(tok)
    a = ord(tok) - 96 if len(tok) == 1 and tok.isalpha() else None
    alpha_next = a is not None and a == st.last_alpha + 1
    roman_next = r is not None and r == st.last_roman + 1
    if alpha_next and not (roman_next and st.last_roman > 0):
        st.last_alpha = a
        return RuleHit("alpha", tok, 1, 0.80)
    if roman_next:
        st.last_roman = r
        return RuleHit("roman", tok, 1, 0.80)
    if r is not None and (a is None or tok in ("ii", "iii", "iv")):
        st.last_roman = r
        return RuleHit("roman", tok, 1, 0.65)
    if a is not None:
        st.last_alpha = a
        return RuleHit("alpha", tok, 1, 0.65)
    return RuleHit()
