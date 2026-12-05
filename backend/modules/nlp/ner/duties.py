"""Who must, must not or may do what. One statement per modal verb, English and Urdu.

kind: duty | prohibition | right | exemption (not responsible for something) | declaration | term (a consequence or
general rule)."""
from __future__ import annotations

import re

from .regex_layer import Ent
from .textutil import LEFT, RIGHT, W, sentences, units

ACTORS = ("ROLE", "PERSON", "ORG")

# ---------------------------------------------------------------- English
_EN = re.compile(r"\b(?:shall|must|may|will|undertakes?\s+to|agrees?\s+to|covenants?\s+to|(?:is|are)\s+(?:required|bound|obliged|liable)\s+to|"
                 r"(?:is|are)\s+(?:not\s+)?(?:entitled|allowed|permitted|authori[sz]ed)\s+to|(?:is|are)\s+(?:solely\s+|fully\s+)?responsible\s+for|"
                 r"(?:has|have)\s+(?:no\s+|the\s+|a\s+|full\s+)right\s+to|(?:is|are)\s+(?:the\s+)?(?:sole\s+)?responsibility\s+of)\b(?:\s+(?:also|further|then|jointly|only|immediately))?(?P<neg>\s+(?:not|neither|never)\b)?", re.I)
_PASSIVE = re.compile(r"\s*(?:also\s+|further\s+|then\s+|immediately\s+)?be\s+(?:\w+ly\s+)?(?!bound|liable|responsible|required|obliged|entitled|allowed|permitted)"
                      r"(?:\w+ed|paid|borne|given|made|handed|done|kept|held|sent|sold|taken|built|put|let|returned)\b", re.I)
_TERM = re.compile(r"\s*(?:be\s+(?:deemed|subject\s+to|governed|binding|considered|treated|construed|null|void|final|settled\s+(?:by|through)\s+the\s+court)|"
                   r"stand|mean|include|come\s+into|commence|expire|remain|continue|constitute|have\s+the\s+same|terminate|"
                   r"be\s+(?:a|an|the|for|in|of|as)\s|result\b|arise|apply)", re.I)
_RIGHT = re.compile(r"\s*(?:have\s+(?:the\s+|a\s+|full\s+)?(?:right|option|power|authority)|be\s+(?:able\s+to|entitled|allowed|permitted|at\s+liberty)|reserve)", re.I)
_EXEMPT = re.compile(r"\s*be\s+(?:held\s+)?(?:responsible|liable|answerable|bound)", re.I)
_BETWEEN = re.compile(r"[\s\"”’')/,]*(?:(?:hereby|also|further|jointly|severally|both|himself|herself|and|or|thereafter|the|his|her|their|its|legal|heirs|family|servants|employees|agents|assigns|successors|each)\b[\s,]*)*", re.I)
_PRONOUN = re.compile(r"\b(?:he|she|they)\b[\s,]*(?:hereby\s+|also\s+)?$", re.I)

# ---------------------------------------------------------------- Urdu
_BE = r"(?:ہو\s?گا|ہو\s?گی|ہوں\s?گے|ہوں\s?گی|ہونگے|ہونگی|ہے|ہیں)"
_U_RIGHT = re.compile(rf"{LEFT}(?:حق|اختیار|مجاز|حقدار)(?:\s+(?:حاصل|بھی))?\s+{_BE}{RIGHT}|{LEFT}(?:سک(?:تا|تے|تی)\s+(?:ہے|ہیں)|سک(?:ے|یں)\s?(?:گا|گے|گی)){RIGHT}")
_U_DUTY = re.compile(rf"{LEFT}(?:پابند|ذمہ\s*دار|ذمہ|لازم|لازمی|ضروری)\s+(?:بھی\s+)?{_BE}{RIGHT}")
# "کا ذمہ دار خریدنے والا ہوگا": the person stands between the two words
_U_DUTY_SPLIT = re.compile(rf"{LEFT}ذمہ\s*دار\s+(?P<who>[^۔،]{{2,30}}?)\s+{_BE}{RIGHT}")
_U_DEFINE = re.compile(rf"(?:کہا|لکھا|پکارا|کہلائے)\s+(?:جائے|جائیں)")
_U_FUT = re.compile(rf"{LEFT}(?!(?:ہو|آئ|جائ|سک|رہ|پڑ)(?:ے|یں))(?:[{W}]+(?:ے|یں)\s?(?:گا|گے|گی)|[{W}]{{2,}}ینگے|[{W}]{{2,}}یگا){RIGHT}")
_U_PASSIVE = re.compile(rf"{LEFT}(?:جائے|جائیں)\s?(?:گا|گے|گی){RIGHT}|{LEFT}(?:جائیگا|جائینگے|جائیگی){RIGHT}")
_U_NEG = re.compile(rf"{LEFT}(?:نہیں|نہ|ممنوع){RIGHT}")
_MARKED = re.compile(rf"\s*(?:\([^)]*\)\s*)?(?:کو|کی|کا|کے|سے|میں|پر|نے|والی|والا|والے){RIGHT}")
_JOIN = re.compile(rf"(?:\s|،|,|اور|و|بھی|دونوں|تمام|باقی|اخراجات|یعنی|\d|%|کنال|مرلہ|روپے|and|the){{0,40}}")


_DECLARE = re.compile(r"\b(?:declares?|warrants?|confirms?|certif(?:y|ies)|acknowledges?|assures?|agrees?)\s+(?:and\s+\w+\s+)?that\b", re.I)


def _actors_before(text: str, ents: list[Ent], s: int, e: int, is_party) -> list[Ent]:
    """Urdu subject: the first person / role in the statement that carries no case word ('فریق اول کو' is not a subject)."""
    inside = [x for x in ents if x.type in ACTORS and s <= x.start and x.end <= e]
    free = [x for x in inside if not _MARKED.match(text, x.end)]
    free = [x for x in free if is_party(x)] or free      # a party, rather than somebody merely mentioned
    if not free:
        return []
    out = [free[0]]
    if re.search(r"(?:فریقین|شرکاء)$", free[0].text):     # "all parties": the names that follow are details
        return out
    for x in free[1:]:
        if re.fullmatch(_JOIN, text[out[-1].end:x.start]):
            out.append(x)
    return out


def _urdu(text, ents, s, e, is_party):
    hits = [(k, m) for k, rx in (("right", _U_RIGHT), ("duty", _U_DUTY), ("passive", _U_PASSIVE), ("future", _U_FUT))
            if (m := rx.search(text, s, e))]
    if _U_DEFINE.search(text, s, e):
        return None                         # "... will be called the Tenant"
    sp = _U_DUTY_SPLIT.search(text, s, e)
    if sp and not any(k == "duty" for k, _ in hits):
        who = [x for x in ents if x.type in ACTORS and sp.start("who") <= x.start < sp.end("who")]
        if who:
            return {"kind": "duty", "trigger": "ذمہ دار ہوگا", "t": sp.span(), "actors": who[:1], "carry": False, "action": text[s:e]}
    if not hits:
        return None
    k, m = next(((k, m) for k, m in hits if k in ("right", "duty")), min(hits, key=lambda h: h[1].start()))
    neg = bool(_U_NEG.search(text, s, m.start()))
    actors: list[Ent] = []
    # "فریق اول کو ... حق ہوگا", "فریق اول کے ذمہ ہوگا", "فریقین پر لازم ہوگا": here the marked word is the one concerned
    near = {"right": r"\s*(?:کو|کے\s+پاس)", "duty": r"\s*(?:کے(?=\s+ذمہ)|پر(?=\s+(?:لازم|ضروری))|کی(?=\s+ذمہ)|کے(?=\s+(?:مشترکہ\s+)?دستخط))",
            # "A نے رقم B کو ادا کر دی ہے جو ... واپس کی جائے گی": whoever received it gives it back
            "passive": r"\s*(?:کو\s+(?:ادا|دے|دی|جمع)|کے\s+پاس\s+جمع)" if re.compile(r"واپس").search(text, s, m.start()) else None}.get(k)
    if near:
        c = [x for x in ents if x.type in ACTORS and s <= x.start and x.end <= m.start() and re.compile(near).match(text, x.end)]
        actors = c[-1:] if c else []
    if not actors and k != "passive":
        actors = _actors_before(text, ents, s, m.start(), is_party)
    kind = {"passive": "duty", "future": "duty"}.get(k, k)
    if neg and kind == "duty":
        kind = "exemption" if k == "duty" and "ذمہ" in m[0] else "prohibition"
    elif neg and kind == "right":
        kind = "prohibition"
    if kind == "right" and not actors:
        kind = "term"                       # "the agreement may be renewed": nobody's right in particular
    return {"kind": kind, "trigger": m[0], "t": m.span(), "actors": actors, "carry": k == "future" or k == "duty",
            "action": text[s:e]}


def _english(text, ents, s, e, sent_start):
    m = _EN.search(text, s, e)
    d = _DECLARE.search(text, s, m.start() if m else e)
    if d:
        who = [x for x in ents if x.type in ACTORS and s <= x.start and x.end <= d.start()]
        return {"kind": "declaration", "trigger": d[0].lower(), "t": d.span(), "actors": who[-1:], "carry": False, "action": text[d.end():e]}
    if not m:
        return None
    verb, after = re.sub(r"\s+", " ", m[0].lower()), text[m.end():e]
    before = [x for x in ents if x.type in ACTORS and sent_start <= x.start and x.end <= m.start()]
    subj: list[Ent] = []
    if before and _BETWEEN.fullmatch(text[before[-1].end:m.start()]):
        subj = [before[-1]]
        if len(before) > 1 and re.fullmatch(r"\s*(?:and|&|,|or)\s+(?:the\s+)?", text[before[-2].end:before[-1].start], re.I):
            subj.insert(0, before[-2])
    elif before and (_PRONOUN.search(text[sent_start:m.start()])
                     or re.search(r"\band\s+$", text[sent_start:m.start()]) and not re.search(r"\w", re.sub(
                         r"^\W*(?:\d+\W+)?|\b(?:that|the|if)\b", "", text[sent_start:before[0].start], flags=re.I))):
        subj = before[:1]                   # "he shall ..."; "The Tenant is responsible for ... and must ..."
    # "A partner wishing to retire must ..."
    if not subj and before and re.fullmatch(r"\s+(?:\w+ing|who|whose)\b[^,;.]{0,50}", text[before[0].end:m.start()], re.I) \
            and re.fullmatch(r"\W*(?:\d+\W+)?(?:that\s+)?(?:a|an|any|the|every|each)?\s*", text[sent_start:before[0].start], re.I):
        subj = before[:1]
    if verb.endswith("responsibility of"):
        subj = [x for x in ents if x.type in ACTORS and m.end() <= x.start <= m.end() + 5][:1]
    neg = bool(m["neg"]) or bool(subj and re.search(r"\b(?:no|neither)\s+$", text[max(0, subj[0].start - 9):subj[0].start], re.I)) or " not " in verb or " no right" in verb
    passive = bool(_PASSIVE.match(after))
    if passive:
        by = re.compile(r"\bby\s+(?:the\s+|both\s+|either\s+)?", re.I)
        subj = [x for b in by.finditer(text, m.end(), e) for x in ents if x.type in ACTORS and x.start == b.end()][:1]
    if verb.startswith("may") or re.search(r"entitled|allowed|permitted|authori|right", verb) or _RIGHT.match(after):
        kind = "prohibition" if neg else "right"
        if verb.startswith("may") and not subj:
            return None                     # "as may be required"
    elif verb.startswith("will") and not subj and not passive or re.search(r"\bexpression\s+$", text[s:m.start()], re.I):
        return None
    elif neg and _EXEMPT.match(after):
        kind = "exemption"
    elif _TERM.match(after):
        kind = "term"
    else:
        kind = "prohibition" if neg else "duty"
    return {"kind": kind, "trigger": verb, "t": m.span(), "actors": subj, "carry": False, "action": after}


def extract(text: str, ents: list[Ent], clauses: list[tuple[str, int, int]], skip: frozenset = frozenset(),
            is_party=lambda e: True) -> list[dict]:
    """clauses: (clause_id, lo, hi). Sections in `skip` (signatures, witnesses) are left out."""
    out = []
    for cid, lo, hi in clauses:
        if cid in skip:
            continue
        last: list[Ent] = []
        for a, b in sentences(text, lo, hi):
            for s, e in units(text, a, b):
                urdu = len(re.findall(r"[؀-ۿ]", text[s:e])) > (e - s) / 3
                r = _urdu(text, ents, s, e, is_party) if urdu else _english(text, ents, s, e, a)
                if r is None:
                    continue
                if not r["actors"] and r["carry"]:
                    r["actors"] = last      # the Urdu subject is often left out when it has not changed
                last = r["actors"] or last
                ts, te = r["t"]
                dl = [x for x in ents if x.type in ("DATE", "DURATION") and s <= x.start < e]
                out.append({"clause_id": cid, "actor": r["actors"][0] if r["actors"] else None, "actors": r["actors"],
                            "trigger": " ".join(r["trigger"].split()), "kind": r["kind"],
                            "action_text": " ".join(r["action"].split()).strip(" ،,;"),
                            "text": " ".join(text[s:e].split()).strip(" ،,;"),
                            "deadline": min(dl, key=lambda x: min(abs(x.start - te), abs(x.end - ts))) if dl else None})
    return out
