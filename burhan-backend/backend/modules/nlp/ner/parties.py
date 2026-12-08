"""Who the parties are: full names, parent / spouse, alias, address, and the role each person has in the document.

Works on the whole document (a heading such as "First party" often stands on its own line, away from the name).
Names found around a family word ("X s/o Y", "X ولد Y") have exact edges and replace overlapping tagger output."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from rapidfuzz.distance import Levenshtein

from .lexicon import keywords
from .regex_layer import Ent
from .textutil import LEFT, RIGHT, UR, words_re

PARENT = {"son": r"s/o|son\s+of|ولد|پسر", "daughter": r"d/o|daughter\s+of|بنت|دختر",
          "wife": r"w/o|wife\s+of|زوجہ", "widow": r"widow\s+of|بیوہ"}
_PARENT_RE = re.compile(LEFT + "(?:" + "|".join(f"(?P<{k}>{v})" for k, v in PARENT.items()) + ")" + RIGHT, re.I)
_LIVES_RE = re.compile(rf"{LEFT}(?:r/o|resident\s+of|residing\s+at|residents\s+of|ساکنان|ساکن|سکنہ|رہائشی|مقیم){RIGHT}", re.I)
_ALIAS_RE = re.compile(rf"{LEFT}(?:عرف|المعروف|alias|a\.?k\.?a\.?){RIGHT}\.?|(?<=\s)@(?=\s)", re.I)
_LATE = {"مرحوم", "مرحومہ", "late", "deceased"}
_TITLES = {"mr", "mrs", "ms", "miss", "mst", "dr", "m/s", "messrs", "shri", "مسمی", "مسمیٰ", "مسماۃ", "مسمات", "مسماة", "جناب",
           "محترم", "محترمہ", "منکہ", "من"}
# words that cannot be part of a name: they end it
_STOP_UR = set("""نے کو کا کی کے سے میں پر اور و یا ہے ہیں تھا تھی تھے کہ یہ وہ جو جس جسے اس ان آج مابین درمیان ساتھ بذریعہ عمر قوم ذات
    پیشہ شناختی کارڈ نمبر حامل حال ساکن سکنہ ساکنان رہائشی مقیم ولد پسر بنت دختر زوجہ بیوہ عرف قابض مالک رقبہ ہم میں تمام باقی بقایا
    فریق فریقین شریک شرکاء اول دوم دوئم سوم ثانی پہلا دوسرا مسمی مسمیٰ مسماۃ مسمات جناب منکہ بمقام بنام والی والا نام""".split())
_STOP_EN = set("""between and or of the by to from with mr mrs ms miss mst dr m/s messrs whereas that this is seller buyer vendor
    purchaser vendee landlord tenant lessor lessee employer employee first second party part""".split())
_ORD = {1: "اول|پہلا|پہلی|first|1st|one", 2: "دوم|دوئم|ثانی|دوسرا|دوسری|second|2nd|two", 3: "سوم|تیسرا|third|3rd"}
_ORD_RE = {k: re.compile(rf"{LEFT}(?:{v}){RIGHT}", re.I) for k, v in _ORD.items()}
_PARTY_WORD = re.compile(rf"{LEFT}(?:فریقین|فریق|شریک|party|parties|part|partner){RIGHT}", re.I)
_TOKEN = re.compile(r"[^\s،,؛;:۔()\[\]\"“”'‘’|]+")


@dataclass
class Member:
    name: Ent
    parent: Ent | None = None
    relation: str | None = None           # son / daughter / wife / widow
    address: Ent | None = None
    variants: list[str] = field(default_factory=list)
    begin: int = -1                       # where the text about this person starts and ends
    end: int = -1


@dataclass
class Party:
    roles: list[str] = field(default_factory=list)
    members: list[Member] = field(default_factory=list)
    order: int | None = None


def ordinal(role: str) -> int | None:
    """1 for 'first party' / 'فریق اول', 2 for 'second partner' / 'فریقین دوئم', ... ; None for other roles."""
    if not _PARTY_WORD.search(role):
        return None
    return next((k for k, rx in _ORD_RE.items() if rx.search(role)), None)


def role_key(role: str) -> str:
    return re.sub(r"\s+", " ", role).strip(" \"“”'‘’()").lower()


def _is_name_word(w: str) -> bool:
    if re.search(r"\d|_|-{2,}", w):
        return False
    if re.match(rf"[{UR}]", w):
        return w not in _STOP_UR
    return bool(re.match(r"[A-Z]", w)) and w.strip(".").lower() not in _STOP_EN


def _left_name(text: str, end: int, lo: int, limit: int = 5) -> tuple[int, int] | None:
    """Name that ends just before `end`: words going left until punctuation, a stop word or the start of the line."""
    e = end
    while e > lo and text[e - 1] in " \n،,":
        e -= 1
    if text[e:end].count("\n") > 1 or e <= lo:
        return None
    line = max(text.rfind("\n", lo, e) + 1, lo)
    toks = [(m.start(), m.end()) for m in _TOKEN.finditer(text, line, e)]
    s, n = None, 0
    for a, b in reversed(toks):
        if (s is not None and re.search(r"[^\s.]", text[b:s])) or (s is None and text[b:e].strip(" .")) or n == limit \
                or not _is_name_word(text[a:b]) or text[a:b] in _LATE:
            break
        s, n = a, n + 1
    return (s, e) if s is not None else None


def _right_name(text: str, start: int, hi: int, limit: int = 5) -> tuple[int, int] | None:
    s = start
    while s < hi and text[s] in " \n:.":
        s += 1
    for _ in range(2):                     # skip "Mr." / "late"
        m = _TOKEN.match(text, s, hi)
        if m and (m[0].strip(".").lower() in _TITLES or m[0].lower() in _LATE):
            s = m.end() + len(text[m.end():hi]) - len(text[m.end():hi].lstrip(" ."))
    e, n = None, 0
    for m in _TOKEN.finditer(text, s, min(hi, s + 90)):
        gap = text[e:m.start()] if e is not None else text[s:m.start()]
        if gap.strip(" ") or n == limit or not _is_name_word(m[0]) or m[0] in _LATE:
            break
        e, n = m.end(), n + 1
        if m[0].endswith(".") and len(m[0]) > 3 and not re.match(rf"[{UR}]", m[0]):
            e -= 1                          # full stop of the sentence, not of an initial
            break
    return (s, e) if e is not None else None


# ---------------------------------------------------------------- addresses
_ADDR_END = re.compile(
    rf"[(\[|؛;۔\"“]|\s*[,،]?\s*(?:hereinafter|holder\s+of|holding|bearing|having|through\s+(?:its|his|her)|C\.?N\.?I\.?C|and\s+Mr|allotted|"
    rf"(?<=[\s,])(?:is|are|has|have|do|does|hereby|shall|who|which)\b)|"
    rf"\s*[،,]?\s*{LEFT}(?:حامل|شناختی|جسے|جن|جو|نے|کو|ہے|ہیں|بطور|ولد|عمر|قوم|بذریعہ){RIGHT}|\.(?=\s|$)|\n", re.I)
_ADDR_ABBR = re.compile(r"(?<![A-Za-z])(?:No|St|H|Nos|Moh|Teh|Distt|Dist|Opp|Rd|Ext|Sec|P\.?O|[A-Z])\.$", re.I)


def address_at(text: str, start: int, hi: int) -> Ent | None:
    """The whole address that begins at `start`, including all its comma-separated parts."""
    s = start
    while s < hi and text[s] in " :\n-":
        s += 1
    end = min(hi, s + 180)
    for m in _ADDR_END.finditer(text, s, end):
        if m[0] == "." and _ADDR_ABBR.search(text[max(s, m.end() - 7):m.end()]):
            continue
        if m[0] == "\n":                    # a printed line may break inside an address
            before, after = text[s:m.start()].rstrip(), text[m.end():end].lstrip()
            if before.endswith((",", "،")) and not _ADDR_END.match(after) and not _PARENT_RE.search(re.split(r"[,،\n]", after)[0]) \
                    and not re.match(r"\(?\d+[.)]|[A-Z]{3,}\b", after):
                continue
        end = m.start()
        break
    frag = text[s:end].rstrip(" ,،.\n-")
    if len(frag) < 3 or not re.search(r"[^\W\d_]{2}", frag) or re.match(r"[-_]{3}", frag):
        return None
    return Ent("LOCATION", s, s + len(frag), frag, None, source="rule", conf=0.9)


_ADDR_START = (r"(?:House|Plot|Flat|Shop|Apartment|Office|Street|Block|Sector|Mohalla|Village|Chak|Gali|Bungalow)\b\.?(?=\s*(?:No\b|#|[A-Z\d]))|"
               r"(?:مکان|دکان|دوکان|پلاٹ|فلیٹ|دفتر|گلی|بلاک|سیکٹر|محلہ|چک|گاؤں|بنگلہ|کوٹھی)(?=\s)")
_ADDR_CHUNK_EN = re.compile(r"(?:(?:House|Plot|Flat|Shop|Street|Block|Sector|Phase|Mohalla|Village|Chak|Tehsil|District|Near|Opposite)\b(?:\.?\s*(?:No\b\.?|\#|[A-Z\d][\w'./-]*))*|"
                            r"[A-Z][\w'./-]*(?:\s+[A-Z0-9][\w'./-]*){0,4})$")
_POST_UR = re.compile(rf"\s+(?:(?:کی|کے|کا|میں|سے|پر|نے|کو|جو|جس|ہے|ہیں|واقع|اور|و){RIGHT})")
_NOT_PLACE = re.compile(rf"\s*(?:رقبہ|تعدادی|پیمائش|مبلغ|\d+\s*(?:کنال|مرلہ|ایکڑ|فٹ)|measuring|area)", re.I)


def loose_addresses(text: str, taken: list[tuple[int, int]]) -> list[Ent]:
    """Addresses without a 'resident of': a building / street word followed by at least one more comma-separated part."""
    out = []
    for m in re.finditer(rf"{LEFT}(?:{_ADDR_START})", text):
        s = m.start()
        if any(a <= s < b for a, b in taken) or (out and s < out[-1].end):
            continue
        urdu = bool(re.match(rf"[{UR}]", m[0]))
        line_end = text.find("\n", s)
        line_end = len(text) if line_end < 0 else line_end
        e, n = s, 0
        for c in re.finditer(r"[^,،\n]+", text[s:min(line_end, s + 160)]):
            chunk = c.group(0)
            if urdu:
                p = _POST_UR.search(chunk)
                piece = chunk[:p.start()] if p else chunk
                stop = p is not None
                ok = 0 < len(piece.split()) <= 5 and "۔" not in piece
            else:
                piece = re.split(r"\.(?=\s*$)|\s+(?:is|are|and|in|at|for|to|of|with|by|the|allotted|measuring|having|as|which|that|under|on|from)\s", chunk.rstrip())[0]
                stop = piece.strip() != chunk.strip()
                ok = bool(_ADDR_CHUNK_EN.match(piece.strip()))
            if not ok or _NOT_PLACE.match(chunk):
                break
            e, n = s + c.start() + len(piece.rstrip(" .۔")), n + 1
            if stop:
                break
        if n >= 2 and not any(s < b and a < e for a, b in taken):
            out.append(Ent("LOCATION", s, e, text[s:e], None, source="rule", conf=0.8))
    return out


# ---------------------------------------------------------------- aliases
def aliases(text: str, ents: list[Ent]) -> list[Ent]:
    """'X alias Y' as one PERSON whose value holds name and alias. A name is needed on both sides."""
    out = []
    for m in _ALIAS_RE.finditer(text):
        left = _left_name(text, m.start(), max(0, m.start() - 80), limit=3)
        r = _TOKEN.search(text, m.end(), min(len(text), m.end() + 30))
        if not left or not r or not _is_name_word(r[0]) or text[m.end():r.start()].strip():
            continue
        s, e = left[0], r.end()
        model = next((x for x in ents if x.type == "PERSON" and x.start < m.start() and x.end > m.end() - 1), None)
        if model is not None:               # the tagger knows better how far a long name or alias reaches
            extra = text[e:model.end].split()
            if extra and all(_is_name_word(w) and w not in _LATE for w in extra) and not re.match(rf"[{UR}]", extra[0]):
                e = model.end
        before = text[max(0, s - 12):s].split()
        after = text[e:e + 12].split()
        val = {"name": text[s:m.start()].strip(), "alias": text[m.end():e].strip()}
        if (before and before[-1].lower() in _LATE) or (after and after[0].strip("۔،,.").lower() in _LATE):
            val["deceased"] = True
        out.append(Ent("PERSON", s, e, text[s:e], val, source="rule", conf=0.9))
    return out


# ---------------------------------------------------------------- roles
_COLLECTIVE = {"party", "parties", "فریقین", "فریق", "شریک", "شرکاء", "company", "گواہ", "partners"}


@lru_cache(maxsize=1)
def _roles_re() -> re.Pattern:
    roles = keywords()["roles"]
    return words_re([t for lang in ("en", "ur") for t in roles[lang] if t not in _COLLECTIVE])


def _role_spans(text: str, lo: int, hi: int) -> list[re.Match]:
    return list(_roles_re().finditer(text, lo, hi))


_FILL = re.compile(r"[\s:؛()\[\]/،,.\-–\"“”'‘’]|\d|(?:and|اور|the|نمبر)(?!\w)|(?:Mr|Mrs|Ms|Miss|Mst|Dr|M/s)\b\.?|مسم[یيىٰاۃات]*|جناب|محترمہ?", re.I)


def _heading_roles(text: str, lo: int, hi: int) -> list[str]:
    """Roles standing directly before a name, with only punctuation, numbers or titles in between."""
    out, pos = [], hi
    for m in reversed(_role_spans(text, lo, hi)):
        if _FILL.sub("", text[m.end():pos]):
            break
        out.insert(0, re.sub(r"\s+", " ", m[0]))
        pos = m.start()
    return out


_DEF = re.compile(r"hereinafter|hereafter|referred\s+to\s+as|جسے\s+(?:بعد\s*ازاں|آئندہ)|of\s+the\s+(?:first|second|third|one|other)\s+part", re.I)


_DEF_STOP = re.compile(r"(?P<part>of\s+the\s+\w+\s+part(?:y)?\b)|\n\s*(?:and|whereas|now|the\s+parties)\b|\)\s*\.|\.\s*(?:\n|$)|\n\s*\d{1,2}\s*[.)]|\n\s*\n|\n\s*اور\s*\n|۔", re.I)


_OWN_TERM = re.compile(r"جسے\s+(?:بعد\s*ازاں|آئندہ)\s+(?P<ur>[^،۔\n]{2,30}?)\s+(?:کہا|لکھا|پکارا)\s+جائے|"
                       r"(?:called|referred\s+to\s+as|known\s+as)\s+(?:the\s+)?[\"“'‘]\s*(?:the\s+)?(?P<en>[A-Z][\w /-]{2,30}?)[\"”'’]", re.I)


def role_mentions(text: str, parties: list[Party]) -> list[Ent]:
    """Every place where a party's own role word is used."""
    terms = [r for p in parties for r in p.roles]
    if not terms:
        return []
    return [Ent("ROLE", m.start(), m.end(), m[0], None, source="rule", conf=0.9) for m in words_re(terms).finditer(text)]


def _following_roles(text: str, lo: int, hi: int) -> tuple[list[str], int]:
    """Roles given after the person: '(hereinafter called the "SELLER") of the FIRST PART', '... (فریق اول)'."""
    hi = min(hi, lo + 260)
    m = _DEF.search(text, lo, hi)
    if m and m.start() - lo <= 90:
        stop = _DEF_STOP.search(text, m.start(), hi)
        end = hi if not stop else stop.end() if stop["part"] else stop.start()
        found = [re.sub(r"\s+", " ", r[0]) for r in _role_spans(text, m.start(), end)]
        d = _OWN_TERM.search(text, m.start(), min(hi, end + 60))
        own = " ".join((d["ur"] or d["en"]).split()).strip(" \"“”'") if d else ""
        if own and d.start() < end and not any(role_key(own) in role_key(r) or ordinal(r) and ordinal(own) for r in found):
            found = [r for r in found if role_key(r) not in role_key(own)] + [own]
            end = max(end, d.end())
        return found, end
    # "(فریق اول)" after the address, also with an ID card number in between
    m = re.compile(r"(?:[ ،,:\d-]|حامل|شناختی|کارڈ|نمبر|CNIC|No\.?)*\(([^()\n]{2,40})\)", re.I).match(text, lo, hi)
    found = [re.sub(r"\s+", " ", r[0]) for r in _role_spans(text, m.start(1), m.end(1))] if m else []
    return found, (m.end() if found else lo)      # second value: where the text about this person ends


# ---------------------------------------------------------------- label-style forms: "Name: ... / Father's Name: ... / Address: ..."
_LABEL = re.compile(r"(?:^|\n|\|)[ \t]*(?P<label>[^\n:|]{1,45}?)[ \t]*:[ \t]*(?P<value>[^\n|]*)")
_L_PARENT = {"daughter": r"d/o", "wife": r"husband|w/o|زوجیت|شوہر|زوجہ", "son": r"father|s/o|ولدیت|والد"}
_L_SKIP = re.compile(r"witness|bank|company|firm|business|file|project|bride|گواہ|بینک|کمپنی|فرم|کاروبار", re.I)


def _form_members(text: str, taken: list[Member]) -> list[Member]:
    out: list[Member] = []
    cur: Member | None = None
    for m in _LABEL.finditer(text):
        label, vs = m["label"], m.start("value")
        low = label.lower()
        if _L_SKIP.search(low) or re.match(r"\s*\(?\d+[.)]", label):
            cur = None
            continue
        parent = next((k for k, rx in _L_PARENT.items() if re.search(rx, low)), None)
        is_name = re.search(r"(?<!\w)(?:name|نام)(?!\w)", low) is not None
        if is_name and not parent:
            span = _right_name(text, vs, m.end("value"))
            cur = None
            if span and not any(t.begin <= span[0] < t.end for t in taken):
                cur = Member(Ent("PERSON", *span, text[slice(*span)], None, source="rule", conf=0.9), begin=m.start("label"), end=span[1])
                out.append(cur)
        elif cur is not None and m.start() - cur.end > 60:
            cur = None
        elif cur is not None and parent and cur.parent is None:
            span = _right_name(text, vs, m.end("value"))
            if span:
                cur.parent, cur.relation = Ent("PERSON", *span, text[slice(*span)], None, source="rule", conf=0.9), parent
                cur.end = span[1]
        elif cur is not None and re.search(r"address|resident|residence|r/o|پتہ|رہائش|سکونت|ساکن", low) and cur.address is None:
            cur.address = address_at(text, vs, m.end("value"))
            cur.end = cur.address.end if cur.address else cur.end
        elif cur is not None:
            cur.end = m.end("value")        # CNIC, phone, caste, ...
    return out


# ---------------------------------------------------------------- putting it together
def find(text: str, ents: list[Ent], first_clause: int) -> tuple[list[Party], list[Ent]]:
    """Return (parties, new entities). `first_clause` = where numbered clause 1 starts (end of the opening section)."""
    entries: list[Member] = []
    new: list[Ent] = []
    pos = 0
    cues = list(_PARENT_RE.finditer(text))
    for i, m in enumerate(cues):
        nxt = cues[i + 1].start() if i + 1 < len(cues) else len(text)
        left, right = _left_name(text, m.start(), pos), _right_name(text, m.end(), nxt)
        if not left or not right:
            continue
        for a in (left, right):             # a name broken over two printed lines: let the tagger extend it
            x = next((x for x in ents if x.type == "PERSON" and x.start < a[1] and a[0] < x.end and "\n" in x.text), None)
            if x and all(_is_name_word(w) for w in x.text.split()):
                if a is left and x.start < left[0] and x.end <= m.start() and x.start >= pos:
                    left = (x.start, left[1])
                elif a is right and x.end > right[1] and x.start >= m.end():
                    right = (right[0], x.end)
        value = None                        # "Kashif Nawaz alias Kashi son of ..."
        al = next((a for a in _ALIAS_RE.finditer(text, max(pos, left[0] - 12), left[0]) if not text[a.end():left[0]].strip()), None)
        if al and (main := _left_name(text, al.start(), pos)):
            value = {"name": " ".join(text[slice(*main)].split()), "alias": " ".join(text[slice(*left)].split())}
            left = (main[0], left[1])
        name = Ent("PERSON", *left, text[slice(*left)], value, source="rule", conf=0.95)
        parent = Ent("PERSON", *right, text[slice(*right)], None, source="rule", conf=0.95)
        mem = Member(name, parent, next(k for k in PARENT if m[k]), begin=left[0])
        new += [name, parent]
        pos = right[1]
        live = _LIVES_RE.search(text, pos, min(nxt, pos + 130))
        if live and not re.search(r"\n\s*\n|۔", text[pos:live.start()]):
            mem.address = address_at(text, live.end(), min(len(text), live.end() + 200))
            if mem.address:
                new.append(mem.address)
                pos = mem.address.end
        mem.end = (mem.address or parent).end
        entries.append(mem)
    forms = _form_members(text, entries)
    new += [e for m in forms for e in (m.name, m.parent, m.address) if e]
    entries = sorted(entries + forms, key=lambda m: m.begin)

    parties: list[Party] = []
    end_prev, last = 0, None
    for i, mem in enumerate(entries):
        nxt = entries[i + 1].begin if i + 1 < len(entries) else len(text)
        done = mem.end
        head = _heading_roles(text, end_prev, mem.begin)
        if mem.begin < mem.name.start:      # "Tenant's Name: ..."
            head += [re.sub(r"\s+", " ", r[0]) for r in _role_spans(text, mem.begin, mem.name.start)]
        tail, after = _following_roles(text, done, nxt)
        gap_empty = not _FILL.sub("", text[end_prev:mem.begin])
        roles = list(dict.fromkeys(head + tail))
        if not roles and last is not None and gap_empty:
            last.members.append(mem)        # "(2) ..." under the same heading
        elif roles and (mem.name.start < first_clause or head or tail):
            p = _merge(parties, roles)
            p.members.append(mem)
            last = p
        elif mem.name.start < first_clause:
            last = Party([], [mem])
            parties.append(last)
        else:
            last = None
        end_prev = after if tail else done
    return parties, new


_OFFICE = re.compile(r"(?:registered\s+)?(?:office|place\s+of\s+business|shop)\s+(?:is\s+)?(?:situated\s+|located\s+)?at\b|"
                     r"(?:situated|located)\s+at\b|(?:جس\s+کا\s+)?(?:صدر\s+)?دفتر(?:\s+واقع)?", re.I)


def add_defined(text: str, parties: list[Party], defs: list[dict]) -> list[Ent]:
    """Parties named only by a definition: a company ('M/s X Ltd ... hereinafter called the "Employer"'), a person without
    a parent's name, or a blank form where only the role is printed. Returns new address entities."""
    new = []
    for d in defs:
        roles = [re.sub(r"\s+", " ", r[0]) for r in _role_spans(text, *d["span"])]
        known = {role_key(r) for p in parties for r in p.roles}
        if not roles or any(role_key(r) in k for r in roles for k in known):
            continue
        head = d["head"]
        near = head is not None and d["span"][0] - head.end <= 260 and not any(m.name is head for p in parties for m in p.members)
        p = _merge(parties, roles)
        if near:
            mem = Member(head)
            at = _OFFICE.search(text, head.end, d["span"][0])
            mem.address = address_at(text, at.end(), d["span"][0]) if at else None
            p.members.append(mem)
            new += [mem.address] if mem.address else []
    return new


def _merge(parties: list[Party], roles: list[str]) -> Party:
    order = next((o for o in map(ordinal, roles) if o), None)
    keys = {role_key(r) for r in roles}
    for p in parties:
        if (order and p.order == order) or keys & {role_key(r) for r in p.roles}:
            p.roles += [r for r in roles if role_key(r) not in {role_key(x) for x in p.roles}]
            p.order = p.order or order
            return p
    uniq = [r for i, r in enumerate(roles) if role_key(r) not in {role_key(x) for x in roles[:i]}]
    parties.append(Party(uniq, [], order))
    return parties[-1]


def known_names(text: str, parties: list[Party], found: list[Ent]) -> list[Ent]:
    """Later mentions of people already identified, also where the tagger missed them or joined them to another word."""
    out = []
    names = {" ".join(e.text.split()) for e in found if e.type == "PERSON" and not e.value} | {main_name(m) for p in parties for m in p.members}
    names = {n for n in names if len(n.split()) >= 2}
    for n in sorted(names, key=len, reverse=True):
        rx = re.compile(LEFT + r"\s+".join(map(re.escape, n.split())) + RIGHT)
        for m in rx.finditer(text):
            if not any(x.start < m.end() and m.start() < x.end for x in found + out):
                out.append(Ent("PERSON", m.start(), m.end(), m[0], None, source="rule", conf=0.85))
    return out


def main_name(m: Member) -> str:
    return m.name.value["name"] if isinstance(m.name.value, dict) and m.name.value.get("name") else " ".join(m.name.text.split())


def spelling_variants(parties: list[Party], ents: list[Ent]) -> None:
    """Note a name that differs from a party's name by one letter (often an OCR error). Nothing is corrected."""
    for p in parties:
        for mem in p.members:
            own = main_name(mem)
            for e in ents:
                other = " ".join(e.text.split())
                if e.type == "PERSON" and other != own and len(own) >= 8 and len(other.split()) == len(own.split()) \
                        and Levenshtein.distance(own, other) == 1 and other not in mem.variants:
                    mem.variants.append(other)


_ALL = re.compile(rf"{LEFT}(?:فریقین|شرکاء|parties|partners){RIGHT}$", re.I)
_ANY = re.compile(rf"{LEFT}(?:کوئی(?:\s+بھی)?|کسی|ہر|either|any|each|neither|no)\s+$", re.I)


def scope(text: str, ent: Ent) -> str | None:
    """'ALL' for 'the parties', 'ANY' for 'either party' / 'کوئی بھی فریق'."""
    if ent.type != "ROLE" or ordinal(ent.text):
        return None
    if _ANY.search(text[max(0, ent.start - 12):ent.start]) and _PARTY_WORD.search(ent.text):
        return "ANY"
    return "ALL" if _ALL.search(" ".join(ent.text.split())) else None


def party_of(ent: Ent, parties: list[Party]) -> Party | None:
    """The party an entity in the text refers to, by role word or by a member's name."""
    t = " ".join(ent.text.split())
    if ent.type == "PERSON":
        return next((p for p in parties for m in p.members
                     if t in (" ".join(m.name.text.split()), main_name(m)) or t in m.variants), None)
    o = ordinal(t)
    for p in parties:
        if (o and p.order == o) or any(role_key(x) in {role_key(r) for r in p.roles} for x in [t, *t.split("/")]):
            return p
    return None
