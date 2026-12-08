"""Small text helpers shared by the stage 2 rules: word edges, joined words, sentences and sub-sentences."""
from __future__ import annotations

import re

# A letter, digit or Urdu vowel mark. Urdu punctuation (۔ ، ؟) is deliberately NOT included: treating it as a letter
# used to hide every phrase that stood at the end of an Urdu sentence.
W = r"\wً-ٰٟ"
LEFT, RIGHT = rf"(?<![{W}])", rf"(?![{W}])"
UR = r"ء-غف-يٱ-ۓەۺ-ۼ"


def words_re(terms, flags=re.I) -> re.Pattern:
    """Pattern for any of the plain-text `terms` as whole words; a space also matches a line break."""
    alt = "|".join(re.escape(t).replace(r"\ ", r"\s+") for t in sorted(set(terms), key=len, reverse=True))
    return re.compile(rf"{LEFT}(?:{alt}){RIGHT}", flags)


# OCR often joins a family or address word to the name beside it: "بابرولد ظہیر", "AwanS/o Yousaf".
_JOINED = [
    re.compile(rf"(?<=[{UR}]{{3}})(?=(?:ولد|ساکن|سکنہ|زوجہ)\s+[{UR}])"),          # name + cue
    re.compile(rf"(?<![{W}])(?:ولد|ساکن|سکنہ|زوجہ)()(?=[{UR}]{{3}})"),             # cue + name
    re.compile(rf"(?<=[{UR})])[:؛](?=[{UR}])()"),                                   # "اول:غازی"
    re.compile(r"(?<=[a-z])(?=[SDW]/[oO][\s.])"),
    re.compile(r"(?<![A-Za-z])[SDWRsdwr]/[oO]()(?=[A-Z])"),
]
_WHOLE_WORDS = re.compile(rf"(?<![{W}])(?:ولدیت|ولدین|ساکنان|ساکنین|زوجہ)")


def separate_words(text: str, omap: list[int]) -> tuple[str, list[int]]:
    """Insert a space where OCR joined words. `omap` (index -> original index) is extended to match, so every span
    still maps to the unchanged original text."""
    cuts = set()
    keep = [m.span() for m in _WHOLE_WORDS.finditer(text)]
    for rx in _JOINED:
        for m in rx.finditer(text):
            i = m.end()
            if rx is _JOINED[1] and any(s < i < e for s, e in keep):
                continue
            cuts.add(i)
    if not cuts:
        return text, omap
    out, new = [], []
    for i, ch in enumerate(text):
        if i in cuts:
            out.append(" ")
            new.append(omap[i])
        out.append(ch)
        new.append(omap[i])
    new.append(omap[-1])
    return "".join(out), new


_END = re.compile(r"[.!?۔؟](?=[\s\"”')]|$)")
_ABBR = re.compile(r"(?:(?<!\w)(?:No|Nos|Rs|Mr|Mrs|Ms|Dr|Ltd|Co|Inc|St|vs|etc|Art|Sec|cl|sq|ft|yds|Reg|Pvt|a\.k\.a|"
                   r"i\.e|e\.g|viz)|(?<!\w)[A-Za-z]|(?:^|\n)\s*\d{1,3}(?:\.\d+)*)\.$", re.I)


def sentences(text: str, lo: int, hi: int) -> list[tuple[int, int]]:
    """Sentence spans in text[lo:hi]. Full stops in 'Rs.', 'No.', 'sq. ft.' and clause numbers do not end one."""
    out, pos = [], lo
    for m in _END.finditer(text, lo, hi):
        if m.group(0) == "." and _ABBR.search(text[max(lo, m.end() - 14):m.end()]):
            continue
        out.append((pos, m.end()))
        pos = m.end()
    if text[pos:hi].strip():
        out.append((pos, hi))
    return out


_MODAL = r"(?:shall|must|will|may|undertakes?|agrees?)"
_HAS_VERB = re.compile(rf"\b{_MODAL}\b|\bdeclares?\b|\b(?:is|are)\s+(?:\w+\s+)?(?:bound|responsible|required|liable|allowed|entitled)\b|"
                       r"\b(?:has|have)\s+(?:the|a|full)\s+right\b", re.I)
_SPLIT = [
    re.compile(rf"{LEFT}(?:جبکہ|لیکن|تاہم|البتہ|جس\s+کے\s+عوض|جس\s+میں\s+سے){RIGHT}"),
    re.compile(rf"(?<=گا|گے|گی)\s+(?=(?:اور|یا){RIGHT})"),
    re.compile(r";|,\s+(?=(?:while|whereas|whereupon|provided)\b)", re.I),
    re.compile(rf"\s+(?=and\s+(?!{_MODAL}\b|that\b)[^.;]{{3,110}}?\b{_MODAL}\b)", re.I),
]


def units(text: str, s: int, e: int) -> list[tuple[int, int]]:
    """Split one sentence where a new statement with its own subject starts ('..., while the Buyer shall ...')."""
    cuts = {m.start() for rx in _SPLIT[:-1] for m in rx.finditer(text, s, e) if s < m.start() < e}
    # "X and the Y agree to ..." is one subject: cut at "and" only when the part before it already has its own verb
    cuts |= {m.start() for m in _SPLIT[-1].finditer(text, s, e)
             if _HAS_VERB.search(text[max([s, *[c for c in cuts if c < m.start()]]):m.start()])}
    cuts = sorted(cuts)
    edges = [s, *cuts, e]
    return [(a, b) for a, b in zip(edges, edges[1:]) if text[a:b].strip(" \n;,")]
