"""Readable summary of one document, built only from the extracted entities and the text. Nothing here is guessed:
a value that is missing or blank in the document stays missing and is listed under `blank_fields`."""
from __future__ import annotations

import re

from . import property_layer
from .parties import Party, main_name, party_of, scope
from .postrules import date_role, is_notice_period
from .regex_layer import Ent
from .textutil import LEFT, RIGHT, sentences, units, words_re

_PURPOSE = {   # what an amount is for. Checked in the same sentence; the nearest phrase wins, then the longer one.
    "penalty": ["double the earnest money", "penalty", "fine", "liquidated damages", "جرمانہ", "ہرجانہ", "دگنا", "دوگنا", "دگنا بیعانہ", "دوگنا بیعانہ", "ڈبل بیعانہ"],
    "earnest_money": ["earnest money", "bayana", "token money", "بیعانہ", "زر بیعانہ"],
    "balance": ["balance amount", "remaining balance", "remaining amount", "balance", "بقایا رقم", "باقی رقم", "بقیہ رقم", "بقایا"],
    "total_price": ["total sale consideration", "sale consideration", "total consideration", "consideration money", "total sum",
                    "sale price", "total price", "purchase price", "contract price", "price", "کل قیمت", "زر ثمن", "قیمت فروخت", "قیمت", "زر بدل"],
    "security_deposit": ["security deposit", "security", "deposit", "زر ضمانت", "سیکیورٹی"],
    "advance": ["advance payment", "advance", "ایڈوانس", "پیشگی"],
    "rent": ["monthly rent", "rent", "lease money", "کرایہ", "ٹھیکہ", "زر ٹھیکہ"],
    "capital": ["total capital", "capital", "investment", "کل سرمایہ", "سرمایہ"],
    "salary": ["salary", "wages", "remuneration", "honorarium", "allowance", "تنخواہ", "اجرت", "اعزازیہ", "معاوضہ"],
    "loan": ["loan", "قرض", "قرضہ"], "instalment": ["instalment", "installment", "قسط"],
}
_PURPOSE_RE = {k: words_re(v) for k, v in _PURPOSE.items()}
_SALE = re.compile(rf"\b(?:sell|sold|purchase[ds]?|buy|bought)\b|{LEFT}(?:فروخت|خرید|بیع){RIGHT}", re.I)
_MONTHLY = re.compile(r"per\s+month|monthly|p\.m\.|ماہوار|ماہانہ|فی\s+ماہ", re.I)
_YEARLY = re.compile(r"per\s+(?:annum|year)|yearly|annual|سالانہ", re.I)
_OF = {"profit_and_loss": ["profit and loss", "profits and losses", "منافع و نقصان", "نفع و نقصان", "نفع نقصان"], "profit": ["profit", "profits", "منافع"],
       "loss": ["loss", "losses", "نقصان"], "expenses": ["expenses", "costs", "cost", "اخراجات", "خرچہ"],
       "capital": ["capital", "سرمایہ"], "land": ["land", "plot", "property", "رقبہ", "زمین", "اراضی", "جائیداد"]}
_OF_RE = {k: words_re(v) for k, v in _OF.items()}
_TERM_CUE = re.compile(rf"{LEFT}(?:مدت|میعاد|term|period|duration|tenure){RIGHT}", re.I)
_FOR = re.compile(r"\bfor\s+(?:a\s+)?(?:period\s+of\s+|term\s+of\s+)?$", re.I)
_WITHIN = re.compile(r"within\s*(?:a\s+period\s+of\s+)?$", re.I)


# "profit is shared in proportion to the capital": capital is only the yardstick here
_RATIO_AFTER = re.compile(r"\s*(?:کے\s+(?:تناسب|مطابق|لحاظ)|contribution)")
_RATIO_BEFORE = re.compile(r"(?:proportion|ratio|according)\s+(?:to|of)\s+(?:the\s+|their\s+)?$", re.I)


def _sentence_of(text: str, e: Ent, lo: int, hi: int) -> tuple[int, int]:
    return next(((a, b) for a, b in sentences(text, lo, hi) if a <= e.start < b), (lo, hi))


def _nearest(rx: dict, text: str, e: Ent, lo: int, hi: int, before_first: bool = False) -> str | None:
    best = None
    for name, r in rx.items():
        for m in r.finditer(text, lo, hi):
            if m.start() < e.end and e.start < m.end() or _RATIO_AFTER.match(text, m.end()) or _RATIO_BEFORE.search(text[max(lo, m.start() - 30):m.start()]):
                continue
            after = m.start() >= e.end
            d = m.start() - e.end if after else e.start - m.end()
            key = (d + (40 if after and before_first else 0), -(m.end() - m.start()))
            if best is None or key < best[0]:
                best = (key, name)
    return best[1] if best else None


# ---------------------------------------------------------------- shares
_A = re.compile(r"\s*(?:(?:اخراجات|حصہ|رقبہ|زمین|منافع|share|shares|to|for|by|the|belongs?|goes|shall|go|be)(?!\w)\s*)*", re.I)
_B = re.compile(r"\s*(?:(?:کی|کا|کے|حصہ|مبلغ|:|-|=|shall|will|contributes?|invests?|holds?|owns?|have|has|get|receives?|of|a|an|the|share|is)(?!\w)\s*)*[:=-]?\s*", re.I)


def shares(text: str, ents: list[Ent], parties: list[Party], clauses) -> list[dict]:
    """Which party (or person) a percentage, land area or capital amount belongs to."""
    out = []
    for cid, lo, hi in clauses:
        inside = [e for e in ents if lo <= e.start < hi]
        who = [e for e in inside if e.type in ("ROLE", "PERSON") and party_of(e, parties)
               and not re.match(r"['’]s?\b", text[e.end:e.end + 2])]
        for q in [e for e in inside if e.type in ("PERCENT", "AREA", "MONEY") and e.value is not None]:
            after = next((w for w in who if w.start >= q.end and _A.fullmatch(text[q.end:w.start])), None)
            before = next((w for w in reversed(who) if w.end <= q.start and _B.fullmatch(text[w.end:q.start])), None)
            if q.type == "AREA" and after and re.search(r"\bto\b", text[q.end:after.start]):
                after = None                # "measuring 10 Marla to the Buyer" is a sale, not a share
            if q.type == "MONEY":
                s, e = _sentence_of(text, q, lo, hi)
                if not before or _nearest(_PURPOSE_RE, text, q, s, e) not in ("capital", None) \
                        or not _PURPOSE_RE["capital"].search(text, s, e):
                    continue
                first = before
            else:
                first = after or before
            if not first:
                continue
            group = [first]
            if first is after:              # "50% ... second parties A and B"
                for w in who:
                    if w.start >= group[-1].end and re.fullmatch(r"\s*(?:اور|و|and|،|,)?\s*", text[group[-1].end:w.start]):
                        group.append(w)
            s, e = _sentence_of(text, q, lo, hi)
            us, ue = next(((a, b) for a, b in units(text, s, e) if a <= q.start < b), (s, e))
            of = "land" if q.type == "AREA" else "capital" if q.type == "MONEY" else \
                _nearest(_OF_RE, text, q, us, ue, True) or _nearest(_OF_RE, text, q, s, e, True)
            out.append({"quantity": q, "holders": group, "of": of, "clause_id": cid})
    return out


# ---------------------------------------------------------------- the summary itself
def _txt(e: Ent | None) -> str | None:
    return None if e is None else " ".join(e.text.split())


def _val(e: Ent):
    if e.type == "PERCENT":
        return {"percent": e.value}
    if e.type == "MONEY":
        return {"amount": e.value, "currency": "PKR"}
    return e.value


# clause number (with a heading before it) and the opening "That" / "یہ کہ"
_LEAD = re.compile(r"^(?:(?:[A-Z][A-Z ,&/'’-]{3,}\s+)?\d{1,3}\s*[.۔)]\s*)?(?:(?:یہ\s+کہ|[Tt]hat|[Aa]nd\s+that)\s+)?")


def _title(text: str, hi: int) -> str | None:
    for line in text[:hi].split("\n"):
        if re.search(r"[^\W\d_]{3}", line) and not re.match(r"\s*(?:page\b|صفحہ|https?:|www\.)", line, re.I):
            return " ".join(line.split()) if len(line.split()) <= 10 else None
    return None


_PLACE_EN = re.compile(r"\b(?:made|executed|entered|signed)\b[^.\n]{0,60}?\bat\s+$", re.I)


def build(text: str, ents: list[Ent], rels: list[dict], parties: list[Party], duties: list[dict], share_list: list[dict],
          clauses: list[tuple[str, int, int]], first_clause: int, closing: frozenset) -> dict:
    ids = {p_i: f"P{p_i + 1}" for p_i in range(len(parties))}
    pid = lambda e: next((ids[i] for i, p in enumerate(parties) if party_of(e, parties) is p), None) or scope(text, e)
    clause_of = lambda pos: next((c for c, lo, hi in clauses if lo <= pos < hi), None)
    bounds = {c: (lo, hi) for c, lo, hi in clauses}
    body = [e for e in ents if e.clause_id not in closing]

    cnic = {id(r["head"]): r["tail"] for r in rels if r["type"] == "HAS_ID"}
    out_parties = []
    for i, p in enumerate(parties):
        out_parties.append({"party_id": ids[i], "roles": p.roles, "members": [{
            "name": main_name(m), "alias": (m.name.value or {}).get("alias") if isinstance(m.name.value, dict) else None,
            "relation": m.relation and {"son": "son of", "daughter": "daughter of", "wife": "wife of", "widow": "widow of"}[m.relation],
            "parent_or_spouse": _txt(m.parent), "address": _txt(m.address),
            "cnic": next((cnic[id(e)].value for e in ents if id(e) in cnic and e.text == m.name.text), None),
            "other_spellings": m.variants} for m in p.members]})
    inside = {" ".join(x.split()) for p in parties for m in p.members
              for x in [m.name.text, main_name(m), m.parent.text if m.parent else "", *m.variants]}
    others: dict[str, dict] = {}
    for e in body:
        if e.type != "PERSON" or _txt(e) in inside:
            continue
        v = e.value if isinstance(e.value, dict) else {}
        o = others.setdefault(v.get("name") or _txt(e), {"name": v.get("name") or _txt(e), "alias": None, "deceased": False, "clause_ids": []})
        o["alias"] = o["alias"] or v.get("alias")
        o["deceased"] = o["deceased"] or bool(v.get("deceased"))
        if e.clause_id not in o["clause_ids"]:
            o["clause_ids"].append(e.clause_id)

    def context(e: Ent) -> str:
        lo, hi = bounds[e.clause_id]
        a, b = _sentence_of(text, e, lo, hi)
        return _LEAD.sub("", " ".join(text[a:b].split()))

    # ---- money
    money = []
    for e in body:
        if e.type != "MONEY" or e.value is None:
            continue
        if money and money[-1]["amount"] == e.value and money[-1]["clause_id"] == e.clause_id and e.start - money[-1]["_end"] <= 4:
            money[-1]["_end"] = e.end        # the same amount repeated in words
            continue
        lo, hi = bounds[e.clause_id]
        a, b = _sentence_of(text, e, lo, hi)
        near = text[max(a, e.start - 25):min(b, e.end + 25)]
        purpose = _nearest(_PURPOSE_RE, text, e, a, b)
        if purpose is None and _SALE.search(text, a, b):
            purpose = "total_price"
        money.append({"amount": e.value, "currency": "PKR", "purpose": purpose,
                      "frequency": "monthly" if _MONTHLY.search(near) else "yearly" if _YEARLY.search(near) else None,
                      "text": _txt(e), "context": context(e), "clause_id": e.clause_id, "_end": e.end})
    for m in money:
        m.pop("_end")

    # ---- dates and periods
    dates, agreement = [], None
    for e in body:
        if e.type not in ("DATE", "PERIOD") or e.value is None:
            continue
        lo, hi = bounds[e.clause_id]
        if e.type == "PERIOD":
            meaning = "year_range"
        elif str(e.value).startswith("--"):
            meaning = "every_month" if str(e.value).startswith("---") else "every_year"
        elif agreement is None and e.start < first_clause:
            agreement, meaning = e.value, "agreement_date"
        else:
            meaning = (date_role(text, e, lo, hi) or "").replace("_date", "") or None
            meaning = {"start": "start", "end": "end"}.get(meaning)
            b4 = text[max(lo, e.start - 30):e.start]
            if meaning is None and re.search(r"up\s*to\s+(?:the\s+)?$", b4, re.I):
                meaning = "up_to"
            elif meaning is None and re.search(r"(?:on\s+or\s+before|not\s+later\s+than|\bby|latest\s+by|\bdue\s+on|payable\s+on)\s+$", b4, re.I) \
                    or meaning is None and re.match(r"ء?\s*تک(?!\w)", text[e.end:]):
                meaning = "deadline"
            elif meaning is None and e.value == agreement:
                meaning = "agreement_date"
        dates.append({"date": e.value, "meaning": meaning, "text": _txt(e), "context": context(e), "clause_id": e.clause_id})
    durations = []
    for e in body:
        if e.type != "DURATION" or e.value is None:
            continue
        lo, hi = bounds[e.clause_id]
        a, b = _sentence_of(text, e, lo, hi)
        meaning = "notice_period" if is_notice_period(text, e, lo, hi) else \
            "deadline" if _WITHIN.search(text[a:e.start]) or re.match(r"\s*کے\s+اندر", text[e.end:b]) else \
            "term" if _TERM_CUE.search(text, max(a, e.start - 60), min(b, e.end + 30)) or _FOR.search(text[a:e.start]) \
            or re.match(r"\s*(?:کے\s+لی[ےۓ]|کیلئے|کے\s+لئے)", text[e.end:b]) else None
        durations.append({**e.value, "meaning": meaning, "text": _txt(e), "context": context(e), "clause_id": e.clause_id})

    # ---- property
    homes = {id(m.address) for p in parties for m in p.members if m.address}
    homes |= {id(e) for e in ents if e.type == "LOCATION" and any(m.begin <= e.start < m.end for p in parties for m in p.members)}
    home_txt = {_txt(m.address) for p in parties for m in p.members if m.address}
    props = {"identifiers": [], "areas": [], "locations": [], "details": []}

    def add(lst, item, key):
        if all(any(x[k] != item[k] for k in key) for x in lst):
            lst.append(item)

    for e in body:
        if e.type == "ID" and isinstance(e.value, dict):
            add(props["identifiers"], {**e.value, "text": _txt(e), "clause_id": e.clause_id}, ("kind", "number"))
        elif e.type == "AREA":
            total = bool(re.search(rf"{LEFT}(?:کل|total)\s+(?:رقبہ\s+)?(?:area\s+(?:is|of)\s+)?$", text[max(0, e.start - 18):e.start], re.I))
            old = next((x for x in props["areas"] if x["area"] == e.value), None)
            if old is None:
                props["areas"].append({"area": e.value, "text": _txt(e), "is_total": total, "context": context(e), "clause_ids": [e.clause_id]})
            else:
                old["is_total"] |= total
                old["clause_ids"] += [] if e.clause_id in old["clause_ids"] else [e.clause_id]
        elif e.type == "LOCATION" and e.start >= first_clause or e.type == "LOCATION" and id(e) not in homes and _txt(e) not in home_txt \
                and any(x.type in ("AREA", "ID") and x.clause_id == e.clause_id for x in body):
            if isinstance(e.value, dict) and e.value.get("kind") == "mauza" or re.search(r"[,،]", e.text):
                add(props["locations"], {"location": _txt(e), "clause_id": e.clause_id}, ("location",))
                for x in property_layer.identifiers(e.text):
                    add(props["identifiers"], {**x.value, "text": x.text, "clause_id": e.clause_id}, ("kind", "number"))
    # "Label: value" lines, such as the details of a vehicle
    for cid, lo, hi in clauses:
        if cid in closing:
            continue
        for m in re.finditer(r"(?:^|\||\n)[ \t]*([^\W\d_][^:|\n]{1,40}?)[ \t]*:[ \t]*([^|\n]+)", text[lo:hi]):
            label, value = " ".join(m[1].split()), " ".join(m[2].split())
            s = lo + m.start(2)
            if re.search(r"cnic|address|name|father|husband|phone|mobile|caste|نام|ولدیت|پتہ|شناختی|تاریخ|date|زوجیت", label, re.I):
                continue                    # about a person, not about the property
            if len(label.split()) > 4 or len(value.split()) > 8 or not re.search(r"\w", value) or re.search(r"[-_]{3}", value) \
                    or any(e.type in ("PERSON", "ROLE") and lo + m.start(1) <= e.start < s + len(m[2]) for e in ents):
                continue
            add(props["details"], {"label": label, "value": value, "clause_id": cid}, ("label", "value"))

    # ---- shares, duties
    seen, out_shares = set(), []
    for s in share_list:
        hold = [{"party_id": pid(h), "text": _txt(h)} for h in s["holders"]]
        key = (str(_val(s["quantity"])), tuple(sorted({h["party_id"] for h in hold})), s["of"])
        if key not in seen:
            seen.add(key)
            out_shares.append({"of": s["of"], "quantity": _val(s["quantity"]), "holders": hold, "clause_id": s["clause_id"]})
    duty = [{"kind": d["kind"], "who": [{"party_id": pid(a), "text": _txt(a)} for a in d["actors"]], "statement": d["text"],
             "deadline": _txt(d["deadline"]), "clause_id": d["clause_id"]} for d in duties]
    for d in duty:
        d["statement"] = _LEAD.sub("", d["statement"])

    place = next((e for e in ents if e.type == "LOCATION" and e.start < first_clause and id(e) not in homes
                  and (_PLACE_EN.search(text[max(0, e.start - 90):e.start]) or re.match(r"\s*میں(?!\w)", text[e.end:]))), None)
    child = {id(r["head"]): r["tail"] for r in rels if r["type"] in ("CHILD_OF", "SPOUSE_OF")}
    relatives = {id(x) for x in child.values()}
    witnesses = [{"name": _txt(e), "parent_or_spouse": _txt(child.get(id(e)))} for e in ents
                 if e.type == "PERSON" and e.clause_id in closing and id(e) not in relatives and _txt(e) not in inside
                 and re.search(r"witness|گواہ", text[max(0, e.start - 60):e.start], re.I)]
    return {"witnesses": witnesses, "title": _title(text, max(first_clause, 1)), "agreement_date": agreement, "place": _txt(place),
            "parties": out_parties, "other_persons": list(others.values()),
            "organisations": sorted({re.sub(r"['’]s$", "", _txt(e)).strip("\"“”") for e in body if e.type == "ORG"}),
            "property": props, "money": money, "shares": out_shares, "dates": dates, "durations": durations,
            "obligations": [d for d in duty if d["kind"] in ("duty", "prohibition")],
            "other_terms": [d for d in duty if d["kind"] not in ("duty", "prohibition")],
            "blank_fields": [{"field": f, "clause_id": clause_of(pos)} for f, pos in property_layer.blanks(text, 0, len(text))]}
