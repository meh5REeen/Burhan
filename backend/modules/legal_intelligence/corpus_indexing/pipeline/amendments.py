"""Stage 6: amendments. 6-i bracket tree + verbatim/clean text, 6-ii typing/authority/dates,
6-iii hashes + version records.

Three layers, each usable without the next: a date bug never blocks the text, and a hash bug
never blocks the amendments.

Rules (from the plan and the corpus):
  * Footnote numbers restart on every page, so a marker is linked by (page, number).
  * An inner marker is its own amendment record, never merged into its parent.
  * Verbatim text is never edited. The clean text only drops markers/brackets and the content of
    spans whose footnote says it was omitted or repealed.
  * Dates carry a precision. effective_from is never guessed: no printed date -> null + 'not_stated'.
  * Two-digit years are NOT expanded (the century would be a guess): kept raw, no ISO value.
"""
import hashlib
import re
import unicodedata
from dataclasses import dataclass, field

from . import config
from .textnorm import normalize_line

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september",
     "october", "november", "december"], 1)}

# ------------------------------------------------------------------ 6-i: tokens and the bracket tree
_TOKEN = re.compile(r"⟦(\d{1,3})⟧\[|⟦(\d{1,3})⟧|\[|\]")
# a bracket that holds only a placeholder for removed text: stars (optionally with a trailing colon/semicolon/comma, "[* * *:]") or the word "omitted"/"repealed"
_STARS = re.compile(r"[\s*.…—]*\*[\s*.…—]*[:;,]?\s*|\s*\(?(?:omitted|repealed|deleted)\)?\.?\s*", re.I)


class Stray(str):
    """A ']' with no opening bracket in its unit. Kept in the verbatim text, dropped from clean text."""


@dataclass
class Node:
    kind: str                         # root | amend | plain | point
    marker: int | None = None
    page: int | None = None
    start: int = 0
    end: int = 0
    children: list = field(default_factory=list)
    depth: int = 0
    closed: bool = True

    @property
    def is_node(self) -> bool:
        return True


def parse_brackets(text: str, refs: list[tuple[int, int]], default_page: int) -> tuple[Node, list[dict]]:
    """Tokenise on  ⟦n⟧[ | ⟦n⟧ | [ | ]  and build the tree with a stack, so nested markers work.

    refs: (marker, page) for every ⟦n⟧ token in order (page of the line it was printed on).
    Never raises: problems are returned so a single glitch cannot lose the whole section.
    """
    root = Node("root", end=len(text))
    stack = [root]
    issues: list[dict] = []
    pos = 0
    k = 0
    for m in _TOKEN.finditer(text):
        if m.start() > pos:
            stack[-1].children.append(text[pos:m.start()])
        pos = m.end()
        marker_txt = m.group(1) or m.group(2)
        if marker_txt:
            n = int(marker_txt)
            if k < len(refs) and refs[k][0] == n:
                page = refs[k][1]
            else:
                page = default_page
                issues.append({"kind": "marker_page_unknown", "marker": n, "pos": m.start()})
            k += 1
        if m.group(1):                                              # ⟦n⟧[  amendment span
            node = Node("amend", n, page, m.start(), 0, depth=len(stack) - 1, closed=False)
            stack[-1].children.append(node)
            stack.append(node)
        elif m.group(2):                                            # ⟦n⟧  point marker
            stack[-1].children.append(Node("point", n, page, m.start(), m.end(), depth=len(stack) - 1))
        elif m.group(0) == "[":                                     # plain editorial bracket
            node = Node("plain", None, None, m.start(), 0, depth=len(stack) - 1, closed=False)
            stack[-1].children.append(node)
            stack.append(node)
        else:                                                       # ]
            if len(stack) == 1:
                issues.append({"kind": "unbalanced_close", "pos": m.start()})
                stack[-1].children.append(Stray("]"))               # verbatim keeps it; clean drops it
            else:
                done = stack.pop()
                done.end = m.end()
                done.closed = True
    if pos < len(text):
        stack[-1].children.append(text[pos:])
    for n in stack[1:]:
        n.end = len(text)
        n.closed = False
        issues.append({"kind": "unclosed_bracket", "marker": n.marker, "pos": n.start})
    return root, issues


def iter_nodes(node: Node):
    for c in node.children:
        if isinstance(c, Node):
            yield c
            yield from iter_nodes(c)


def raw_text(node: Node, text: str) -> str:
    return text[node.start:node.end]


def clean(node: Node, omit: set[tuple[int, int]], keep_unclosed: bool = False) -> str:
    """Clean text: markers and brackets dropped, omitted/repealed spans dropped, nothing else changed.
    omit = {(page, marker)} whose footnote says the content was omitted or repealed."""
    out = []
    for c in node.children:
        if isinstance(c, Stray):
            continue
        if not isinstance(c, Node):
            out.append(c)
        elif c.kind == "point":
            continue
        elif c.kind == "amend" and (c.page, c.marker) in omit and not (keep_unclosed and not c.closed):
            continue
        else:
            inner = clean(c, omit, keep_unclosed)
            if c.kind == "amend" and _STARS.fullmatch(inner):        # [* * *] = omitted words
                continue
            out.append(inner)
    return "".join(out)


def tidy(text: str) -> str:
    """Whitespace only: collapse runs of spaces, trim each line, drop empty lines."""
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(ln for ln in lines if ln)


# ------------------------------------------------------------------ 6-ii: footnote typing, authority, dates
_VERBS = [
    ("substituted", re.compile(r"\b(subs\b|subs\.|substituted|substitution)", re.I)),
    ("inserted", re.compile(r"\b(ins\b|ins\.|inserted|added|add\.)", re.I)),
    ("omitted", re.compile(r"\b(omitted|deleted|om\.)", re.I)),
    ("repealed", re.compile(r"\b(repealed|rep\b|rep\.)", re.I)),
    ("renumbered", re.compile(r"\b(renumbered|re-?numbered|re-?lettered|re-?designated)", re.I)),
]
_REFERENCE = re.compile(r"^\s*(?:see\b|vide\b|for\b.{0,80}?\bsee\b|i\.e\.|the \d|for statement of objects)", re.I)
_REPLACED = re.compile(r"\bfor\s+(?:the\s+)?(?:words?\s+|figures?\s+|expressions?\s+|brackets?\s+)?([“\"‘'][^”\"’']{1,300}[”\"’'])", re.I)
_EFFECT = re.compile(r"(?:w\.?e\.?f\.?|with\s+effect\s+from|from)\s+(?:the\s+)?", re.I)
_DMY_NUM = re.compile(r"(\d{1,2})[-./](\d{1,2})[-./](\d{4}|\d{2})\b")
_DMY_TXT = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:(?:day\s+)?of\s+)?(" + "|".join(m.capitalize() for m in MONTHS) + r")[,.]?\s+(\d{4})", re.I)
_YEAR = re.compile(r"\b(1[89]\d{2}|20\d{2})\b")


_PARTIAL_OMISSION = re.compile(r"^\s*(?:the\s+)?(?:original\s+)?(?:words?|figures?|expressions?|letters?|commas?|numerals?|abbreviations?|punctuation|full\s*stops?)\b", re.I)


def classify_footnote(text: str) -> dict:
    t = text.strip()
    head = t[:160]
    verbs = [name for name, rx in _VERBS if rx.search(head)]
    if "repealed" in verbs and "omitted" in verbs:
        verbs.remove("repealed")
    is_ref = bool(_REFERENCE.match(t)) and not verbs
    if is_ref:
        kind = "reference"
    elif not verbs:
        kind = "other"
    elif len(verbs) == 1:
        kind = verbs[0]
    else:
        kind = "mixed"
    # an omission only removes content when it is the ONLY thing the footnote says
    removes = kind in ("omitted", "repealed")
    # "The words “X” omitted by ..." names the words that were taken out of a section that is otherwise still in force: the bracket it is attached
    # to holds the LIVE text, so that text must stay in the clean text. (A footnote that begins "Omitted by" / "Rep. by" removes the bracketed content.)
    if removes and _PARTIAL_OMISSION.match(t):
        removes = False
    m = _REPLACED.search(t)
    return {"type": kind, "verbs": verbs, "removes_content": removes,
            "replaced_text": m.group(1) if (m and kind in ("substituted", "mixed")) else None}


def _iso(y: int, mo: int, d: int) -> str | None:
    try:
        from datetime import date
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def extract_authority(text: str) -> dict:
    """The instrument named by 'by ...' up to the first section reference / replaced-words clause.
    Heuristic and always kept raw; never used as a legal fact on its own."""
    t = text.strip()
    if re.search(r"\bibid\b", t, re.I) and not re.search(r"\b(?:Act|Ordinance|Order|Regulation|Rules?)\b.*\d{4}", t):
        return {"authority": None, "ibid": True, "instrument_year": None}
    m = re.search(r"\b(?:by|vide|under|in)\s+(?:the\s+)?(.+)", t, re.I)
    if not m:
        return {"authority": None, "ibid": False, "instrument_year": None}
    auth = m.group(1)
    auth = re.split(r",\s*(?:s{1,2}\.|Art\.|Arts\.|section|sec\.|Sch|Schedule|para|cl\.)|\s+s{1,2}\.\s*\d|,?\s+for\s+[“\"‘'\[]|\(\s*w\.?e\.?f|\(with effect|\bwith effect\b|;", auth, maxsplit=1, flags=re.I)[0]
    auth = auth.strip(" ,.;")[:200] or None
    year = None
    if auth:
        ym = _YEAR.search(auth)
        year = int(ym.group(1)) if ym else None
    return {"authority": auth, "ibid": False, "instrument_year": year}


def extract_dates(text: str) -> dict:
    """Effective date ('w.e.f.' / 'with effect from') and instrument date ('dated' / 'dt.')."""
    eff = enacted = None
    eff_raw = None
    unparsed: list[str] = []

    def num(m):
        d, mo, y = m.group(1), m.group(2), m.group(3)
        if len(y) == 2:                                    # two-digit year: century would be a guess
            return None, m.group(0)
        return _iso(int(y), int(mo), int(d)), m.group(0)

    def txt(m):
        return _iso(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1))), m.group(0)

    spans = []
    for rx, fn in ((_DMY_NUM, num), (_DMY_TXT, txt)):
        for m in rx.finditer(text):
            spans.append((m.start(), m, fn))
    spans.sort(key=lambda x: x[0])
    for start, m, fn in spans:
        before = text[max(0, start - 28):start]
        iso, raw = fn(m)
        if _EFFECT.search(before[-24:]) and re.search(r"(w\.?e\.?f\.?|with\s+effect\s+from)\s*(?:the\s+)?$", before, re.I):
            if eff is None and eff_raw is None:
                eff, eff_raw = iso, raw
        elif re.search(r"(dated?|dt\.?|dts\.?)\s*(?:the\s+)?$", before, re.I):
            if enacted is None and iso:
                enacted = iso
        elif iso is None:
            unparsed.append(raw)
    return {"effective_from": eff, "effective_raw": eff_raw, "effective_precision": "day" if eff else None,
            "instrument_date": enacted, "unparsed_dates": unparsed}


def build_amendment(fn_text: str) -> dict:
    cls = classify_footnote(fn_text)
    auth = extract_authority(fn_text) if cls["type"] != "reference" else {"authority": None, "ibid": False, "instrument_year": None}
    dates = extract_dates(fn_text)
    enacted_on, enacted_prec = None, None
    if dates["instrument_date"]:
        enacted_on, enacted_prec = dates["instrument_date"], "day"
    elif auth["instrument_year"]:
        enacted_on, enacted_prec = str(auth["instrument_year"]), "year"
    eff = dates["effective_from"]
    retro = None
    if eff and enacted_on:
        ey = int(eff[:4])
        if enacted_prec == "day":
            retro = eff < enacted_on
        else:
            retro = True if ey < int(enacted_on) else (False if ey > int(enacted_on) else None)
    return {**cls, **auth, "enacted_on": enacted_on, "enacted_precision": enacted_prec,
            "effective_from": eff, "effective_precision": dates["effective_precision"],
            "effective_raw": dates["effective_raw"],
            "effective_source": "stated" if eff else ("stated_unparsed" if dates["effective_raw"] else "not_stated"),
            "retrospective": retro, "unparsed_dates": dates["unparsed_dates"]}


# ------------------------------------------------------------------ 6-iii: hashing
def canonical(x: str) -> str:
    """NFC -> dash artefacts to em dash -> collapse whitespace -> strip. Hash input only."""
    return re.sub(r"\s+", " ", normalize_line(unicodedata.normalize("NFC", x or ""))).strip()


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def section_hash(section_key: str, verbatim: str, footnote_texts: list[str]) -> str:
    return sha256(section_key + "\n" + canonical(verbatim) + "\n" + canonical("\n".join(footnote_texts)))


def content_hash(title: str | None, preamble_verbatim: str, section_hashes: list[tuple[str, str]], schedules: list[str]) -> str:
    parts = [canonical(title or ""), canonical(preamble_verbatim)]
    parts += [f"{k}:{h}" for k, h in section_hashes]
    parts += [canonical(s) for s in schedules]
    return sha256("\n".join(parts))
