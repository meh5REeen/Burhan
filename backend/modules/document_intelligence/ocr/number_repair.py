"""
Fix numbers in Surya's text using the Tesseract reading of the same page.

Why: Surya reads Urdu letters and dots far better than Tesseract, but numbers
inside right-to-left text come out with their digit groups reordered, often
with a stray digit (measured on our pages):

    truth      Surya       Tesseract
    1995-96    196-1995    1995-96
    2:30       30:20       2:30
    -/4,000    -4,000      -/4,000
    50%        %150        ب50      (Tesseract misreads the symbol here)

Tesseract reads each number as one left-to-right run, so its digit ORDER is
reliable; it does misread symbols and sometimes drops digits. So:

1. Align the two texts word by word with every number replaced by a
   placeholder, so numbers pair up by the words around them. A pair is only
   used when the surrounding words really match (context check).
2. Take Tesseract's number only when it is well formed, its digits are all
   among Surya's (Surya adds digits, it doesn't lose them), and Surya's form
   shows the right-to-left reordering pattern. Anything else keeps Surya.
3. A '%' written in front of the number (RTL visual order) is moved behind it.
"""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Optional

_D = "0-9۰-۹"
# a number with its separators and attached signs: 1995-96, 2:30, -/4,000, 50%, %50, 6-
NUMBER = re.compile(rf"(?:-/|/-|-)?%?[{_D}]+(?:[.,:/\-][{_D}]+)*%?(?:/-|-)?")
WELL_FORMED = re.compile(rf"(?:-/|-)?[{_D}]+(?:[.,:/\-][{_D}]+)*%?(?:/-)?")
_GROUPS = re.compile(rf"[{_D}]+")
_LETTERS = re.compile(r"[^\W\d_]+")
PLACEHOLDER = "\x00N"


def _digits(s: str) -> str:
    return "".join(_GROUPS.findall(s))


def _close(a: str, b: str) -> bool:
    """Same digit group, allowing Surya's one stray digit ('196' ~ '96')."""
    return a == b or (abs(len(a) - len(b)) == 1 and (a.endswith(b) or b.endswith(a)
                                                     or a.startswith(b) or b.startswith(a)))


def _rtl_reordered(s: str, t: str) -> bool:
    """Does Surya's number s look like t mangled by right-to-left reordering?"""
    if s.startswith("%") and not t.startswith("%"):
        return True
    gs, gt = _GROUPS.findall(s), _GROUPS.findall(t)
    if len(gs) >= 2 and len(gs) == len(gt) and gs != gt:
        return all(_close(a, b) for a, b in zip(gs[::-1], gt))
    # rupee notation "-/4,000" or "4,000/-" with the slash dropped: same digits
    if gs == gt and ("-/" in t or "/-" in t) and "/" not in s:
        return True
    # sign moved to the other end: "6-" vs "-6"
    return (s.endswith("-") and t.startswith("-") and gs == gt)


def choose(s: str, t: Optional[str]) -> str:
    """Pick the number for one aligned pair (Surya s, Tesseract t or None)."""
    if t is not None and s != t and WELL_FORMED.fullmatch(t):
        ds, dt = Counter(_digits(s)), Counter(_digits(t))
        if dt and not (dt - ds) and _rtl_reordered(s, t):
            if "%" in s and "%" not in t:
                t += "%"
            return t
    if s.startswith("%") and not s.endswith("%"):
        s = s[1:] + "%"
    return s


def _words(text: str) -> list[tuple[int, int, str]]:
    return [(m.start(), m.end(), m.group()) for m in re.finditer(r"\S+", text)]


def _key(word: str) -> str:
    """Alignment key: numbers -> placeholder, words -> letters only."""
    if NUMBER.search(word) and _GROUPS.search(word):
        return PLACEHOLDER
    return "".join(_LETTERS.findall(word))


def _context_ok(sk: list[str], i: int, tk: list[str], j: int, span: int = 3) -> bool:
    """At least one real word near the pair matches (exactly or nearly) on both sides."""
    def near(keys, k, step):
        out, p = [], k + step
        while 0 <= p < len(keys) and len(out) < span:
            if keys[p] and keys[p] != PLACEHOLDER:
                out.append(keys[p])
            p += step
        return out
    for step in (-1, 1):
        for a in near(sk, i, step):
            for b in near(tk, j, step):
                if a == b or (len(a) >= 3 and SequenceMatcher(None, a, b).ratio() >= 0.75):
                    return True
    return False


def repair_numbers(surya_text: str, tesseract_text: str) -> tuple[str, list[dict]]:
    """Return Surya's text with numbers fixed, plus a log of every change."""
    sw, tw = _words(surya_text), _words(tesseract_text)
    sk, tk = [_key(w) for _, _, w in sw], [_key(w) for _, _, w in tw]

    # Pair number words through a global word alignment
    pairs: dict[int, int] = {}
    sm = SequenceMatcher(None, sk, tk, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        si = [i for i in range(i1, i2) if sk[i] == PLACEHOLDER]
        tj = [j for j in range(j1, j2) if tk[j] == PLACEHOLDER]
        if tag == "equal" or (tag == "replace" and len(si) == len(tj)):
            for i, j in zip(si, tj):
                if _context_ok(sk, i, tk, j):
                    pairs[i] = j

    out, pos, changes = [], 0, []
    for i, (a, b, word) in enumerate(sw):
        if sk[i] != PLACEHOLDER:
            continue
        s_nums = _numbers(word)
        t_nums = _numbers(tw[pairs[i]][2]) if i in pairs else []
        if len(t_nums) != len(s_nums):  # can't tell which number is which
            t_nums = [None] * len(s_nums)
        new_word = word
        for m, t in reversed(list(zip(s_nums, t_nums))):   # right to left keeps offsets valid
            fixed = choose(m.group(), t.group() if t else None)
            if fixed != m.group():
                new_word = new_word[:m.start()] + fixed + new_word[m.end():]
                changes.append({"surya": m.group(), "tesseract": t.group() if t else None,
                                "used": fixed})
        if new_word != word:
            out.append(surya_text[pos:a] + new_word)
            pos = b
    out.append(surya_text[pos:])
    return "".join(out), changes


def _numbers(word: str) -> list[re.Match]:
    return [m for m in NUMBER.finditer(word) if _GROUPS.search(m.group())]
