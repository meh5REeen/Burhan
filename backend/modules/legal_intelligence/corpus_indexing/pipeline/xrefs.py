"""Stage 7: rule-based cross-references. Precision first: an unresolved link is better than a wrong one.

  * Internal: "section 12", "sections 10 to 15", "sections 3 and 4", "sub-section (2) of section 5",
    "this Act", "the Schedule". Resolved only against sections this Act really contains.
  * External: "section 7 of the Income Tax Ordinance, 1979" and bare "Income Tax Ordinance, 1979".
    Resolved ONLY on an exact normalised title match (name + year) to an Act in the corpus.
    Fuzzy matches stay unresolved.
  * "section N of <external Act>" is an EXTERNAL reference even though it contains a section number.
  * The "may be superseded, verify" flag is a heuristic warning, never a legal conclusion.
Every link keeps the exact matched text and its character span so it can be audited against the source.
"""
import re

_NUM = r"\d{1,4}(?:-?[A-Z]{1,3})?"
_SEC_LIST = re.compile(
    r"\b(?P<kw>[Ss]ections?|[Ss]\.|[Ss]s\.)\s*(?P<first>" + _NUM + r")"
    r"(?P<more>(?:\s*(?:,|and|or|to|and\s+to)\s*" + _NUM + r")*)")
_SUBSEC = re.compile(r"(?P<sub>(?:sub-sections?|clauses?|paragraphs?)\s*(?:\(\s*[A-Za-z0-9]{1,4}\s*\)\s*(?:,|and|or|to)?\s*)+)\s*of\s*$", re.I)
_OF_THIS = re.compile(r"^\s*(?:,\s*)?of\s+this\s+(?:Act|Ordinance|Order|Regulation|Chapter|Part)\b", re.I)
_OF_ACT = re.compile(
    r"^\s*(?:,\s*)?of\s+(?:the\s+)?(?P<title>[A-Z][\w()'’&\-, ]{2,120}?\b(?:Act|Ordinance|Order|Regulation|Code|Rules)\b)"
    r"[,\s]*(?:\(?[A-Z]*\)?\s*)?(?P<year>1[89]\d{2}|20\d{2})\b", re.U)
_W = r"(?:[A-Z][\w()'’&\-]*|of|and|for|the|in|on|to)"           # capitalised words or small connectors
_BARE_TITLE = re.compile(
    r"(?:the\s+)?(?P<title>[A-Z][\w()'’&\-]*(?:\s+" + _W + r"){0,10}?\s+(?:Act|Ordinance|Order|Regulation|Code)),?\s*(?P<year>1[89]\d{2}|20\d{2})\b")
_THIS_ACT = re.compile(r"\bthis\s+(Act|Ordinance|Regulation)\b", re.I)
_SCHEDULE_REF = re.compile(r"\b(?:the\s+)?(?P<which>(?:First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth)\s+)?Schedule\b")
_STOP_TITLE_PREFIX = re.compile(r"^(?:the|of|in|under|by|and|or|to|see|with|a|an|any)\s+", re.I)


def norm_title(t: str) -> str:
    t = re.sub(r"\(.*?\)", " ", t)                                  # drop "(Amendment)"-style parentheses? keep words below
    t = t.lower().replace("’", "'")
    t = re.sub(r"^the\s+", "", t.strip())
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def norm_title_keep_parens(t: str) -> str:
    t = t.lower().replace("’", "'")
    t = re.sub(r"^the\s+", "", t.strip())
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def title_keys(title: str) -> set[str]:
    """Normalised lookup keys for an Act title: with and without parenthetical words, comma-free."""
    return {norm_title_keep_parens(title), norm_title(title)} - {""}


def build_title_index(acts: list[dict]) -> dict[str, str]:
    """acts = [{act_id, title}] -> {normalised title: act_id}. A key claimed by two different Acts is
    dropped, because an ambiguous title must not resolve."""
    idx: dict[str, str] = {}
    banned: set[str] = set()
    for a in acts:
        if not a.get("title"):
            continue
        for k in title_keys(a["title"]):
            if k in idx and idx[k] != a["act_id"]:
                banned.add(k)
            idx[k] = a["act_id"]
    for k in banned:
        idx.pop(k, None)
    return idx


def _expand(first: str, more: str) -> list[str]:
    nums = [first]
    parts = re.split(r"\s*(,|and\s+to|and|or|to)\s*", more.strip())
    conns = [p for p in parts[1::2]]
    vals = [p for p in parts[2::2] if p]
    prev = first
    for c, v in zip(conns, vals):
        if c == "to" and prev.isdigit() and v.isdigit() and 0 < int(v) - int(prev) <= 200:
            nums += [str(i) for i in range(int(prev) + 1, int(v) + 1)]
        else:
            nums.append(v)
        prev = v
    return [n.replace("-", "") for n in nums]


def _overlaps(span, taken) -> bool:
    return any(not (span[1] <= a or span[0] >= b) for a, b in taken)


def extract_xrefs(text: str, own_sections: set[str], title_index: dict[str, str], own_title: str | None = None,
                  has_schedule: bool = False) -> list[dict]:
    """Cross-references in one piece of CLEAN text. Pure function; no database."""
    out: list[dict] = []
    taken: list[tuple[int, int]] = []
    own_keys = title_keys(own_title) if own_title else set()

    def lead(start: int) -> int:
        pre = text[max(0, start - 90):start]
        m2 = _SUBSEC.search(pre)
        return (max(0, start - 90) + m2.start()) if m2 else start

    def add(kind, m_start, m_end, **kw):
        m_start = lead(m_start) if kind in ("external_act", "section") else m_start
        out.append({"matched_text": text[m_start:m_end], "span_start": m_start, "span_end": m_end, "target_kind": kind, **kw})
        taken.append((m_start, m_end))

    # 1. "section N of <external Act>"  /  "section N of this Act"
    for m in _SEC_LIST.finditer(text):
        tail = text[m.end():m.end() + 160]
        nums = _expand(m["first"], m["more"])
        ext = _OF_ACT.match(tail)
        if _OF_THIS.match(tail):
            end = m.end() + _OF_THIS.match(tail).end()
            _resolve_internal(out, taken, text, lead(m.start()), end, nums, own_sections)
        elif ext and not _OF_THIS.match(tail):
            title = ext["title"].strip(" ,")
            end = m.end() + ext.end()
            key_hit = _lookup(title, ext["year"], title_index)
            if key_hit and key_hit == "__self__":
                key_hit = None
            add("external_act", m.start(), end, target_key=key_hit, target_title=f"{title}, {ext['year']}", sections=nums,
                method="exact_title_year" if key_hit else "unresolved", resolved=bool(key_hit),
                superseded_warning=_superseded_hint(title, ext["year"], bool(key_hit)))
        else:
            _resolve_internal(out, taken, text, lead(m.start()), m.end(), nums, own_sections)

    # 2. bare titles of other Acts
    for m in _BARE_TITLE.finditer(text):
        if _overlaps((m.start(), m.end()), taken):
            continue
        title = re.sub(_STOP_TITLE_PREFIX, "", m["title"].strip())
        title = re.sub(_STOP_TITLE_PREFIX, "", title)
        if len(title.split()) < 2:
            continue
        key_hit = _lookup(title, m["year"], title_index)
        if own_keys and any(norm_title_keep_parens(f"{title} {m['year']}") == k or norm_title(f"{title} {m['year']}") == k for k in own_keys):
            continue                                            # the Act citing itself by its own title
        add("external_act", m.start(), m.end(), target_key=key_hit, target_title=f"{title}, {m['year']}", sections=[],
            method="exact_title_year" if key_hit else "unresolved", resolved=bool(key_hit),
            superseded_warning=_superseded_hint(title, m["year"], bool(key_hit)))

    # 3. "this Act" and the Schedule
    for m in _THIS_ACT.finditer(text):
        if not _overlaps((m.start(), m.end()), taken):
            add("this_act", m.start(), m.end(), target_key="__THIS_ACT__", sections=[], method="exact_internal", resolved=True, superseded_warning=False)
    for m in _SCHEDULE_REF.finditer(text):
        if not _overlaps((m.start(), m.end()), taken):
            add("schedule", m.start(), m.end(), target_key=(m["which"] or "").strip().upper() or "SCHEDULE", sections=[],
                method="exact_internal", resolved=has_schedule, superseded_warning=False)
    out.sort(key=lambda r: r["span_start"])
    return out


def _lookup(title: str, year: str, idx: dict[str, str]) -> str | None:
    for k in (norm_title_keep_parens(f"{title} {year}"), norm_title(f"{title} {year}")):
        if k in idx:
            return idx[k]
    return None


def _superseded_hint(title: str, year: str, resolved: bool) -> bool:
    """Heuristic only: Ordinances from the 1970s-80s are often repealed or replaced. Never a legal fact."""
    return (not resolved) and bool(re.search(r"\bOrdinance\b", title)) and int(year) <= 1985


def _resolve_internal(out, taken, text, start, end, nums, own_sections) -> None:
    found = [n for n in nums if n in own_sections]
    missing = [n for n in nums if n not in own_sections]
    method = "exact_internal" if not missing else "unresolved"
    out.append({"matched_text": text[start:end], "span_start": start, "span_end": end, "target_kind": "section",
                "target_key": found[0] if found else None, "sections": nums, "missing_sections": missing,
                "method": method, "resolved": not missing, "superseded_warning": False})
    taken.append((start, end))


def link_act(structure: dict, amend: dict, act_id: str, title_index: dict[str, str]) -> list[dict]:
    """Cross-references for every section of one Act, from the CLEAN current text."""
    own = {n for s in structure["sections"] for n in s["covers"]}
    has_sched = bool(structure["schedules"])
    out = []
    for u in amend["sections"]:
        if not u["clean"].strip():
            continue
        for r in extract_xrefs(u["clean"], own, title_index, structure.get("title"), has_sched):
            if r["target_kind"] == "external_act" and r.get("target_key") == act_id:
                r["target_kind"], r["target_key"] = "this_act", "__THIS_ACT__"     # the Act citing itself by title
            out.append({"section_key": u["section_key"], "section_no": u["section_no"], **r})
    return out
