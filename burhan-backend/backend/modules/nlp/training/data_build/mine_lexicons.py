"""Mine lexicons automatically (spec 6.2, 6.10): headings (EN from CUAD+LEDGAR, UR via NLLB) and keyword expansion.
Every YAML entry carries its source. Run on a GPU for the NLLB steps."""
from __future__ import annotations

import re
from collections import Counter

import yaml

from .common import RAW, ROOT

RES = ROOT.parent / "resources"   # backend/modules/nlp/resources (runtime lexicons)


def mine_headings_en(top=300):
    from datasets import load_from_disk
    c = Counter()
    for p in (RAW / "d3_cuad").rglob("full_contract_txt/**/*.txt"):
        for l in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            l = l.strip()
            if l and len(l.split()) <= 6 and not re.search(r"[.,;:]$", l) and re.search(r"[A-Za-z]{3}", l) \
                    and not re.match(r"^[\d\W]+$", l):
                c[re.sub(r"^\d+(\.\d+)*\.?\s*", "", l)] += 1
    entries = [{"text": t, "source": f"CUAD freq={n}"} for t, n in c.most_common(top) if n >= 3]
    names = load_from_disk(str(RAW / "d2_ledgar"))["train"].features["label"].names
    entries += [{"text": n, "source": "LEDGAR label"} for n in names]
    (RES / "headings_en.yaml").write_text(yaml.safe_dump({"entries": entries}, allow_unicode=True), encoding="utf-8")
    return entries


def mine_headings_ur(entries, tok, model):
    from .translate import translate
    en = [e["text"] for e in entries]
    ur = translate(tok, model, en, "en", "ur", bs=64, beams=2, max_new=32)
    out = [{"text": u, "source": f"NLLB translation of '{e}'"} for e, u in zip(en, ur)]
    d1 = RAW / "d1_urdu_legal_ner" / "urdu_ner.txt"
    (RES / "headings_ur.yaml").write_text(yaml.safe_dump({"entries": out}, allow_unicode=True), encoding="utf-8")
    return out


def expand_keywords(tok, model):
    """Translate English slot keywords to Urdu with NLLB; keep only terms that occur in D1."""
    from .translate import translate
    base = yaml.safe_load((RES / "keywords.yaml").read_text(encoding="utf-8"))
    d1_text = open(RAW / "d1_urdu_legal_ner" / "urdu_ner.txt", encoding="utf-8", errors="ignore").read()
    mined = {"slots": {}, "roles": {"en": [], "ur": []}, "provenance": "NLLB-1.3B translation filtered by presence in D1"}
    for slot, spec in base["slots"].items():
        ur = translate(tok, model, spec["en"], "en", "ur", bs=16, beams=4, max_new=16)
        keep = sorted({u.strip("۔ ") for u in ur if u.strip("۔ ") and u.strip("۔ ") in d1_text})
        mined["slots"][slot] = {"en": [], "ur": keep}
    roles_ur = translate(tok, model, base["roles"]["en"], "en", "ur", bs=16, beams=4, max_new=16)
    mined["roles"]["ur"] = sorted({u.strip("۔ ") for u in roles_ur if u.strip("۔ ") in d1_text})
    # D1 DESIGNATION entities -> ROLE lexicon (Urdu)
    des = Counter()
    from .parsers import iter_d1_docs
    for toks, tags in iter_d1_docs(d1 := RAW / "d1_urdu_legal_ner" / "urdu_ner.txt"):
        cur = []
        for t, g in zip(toks + [""], tags + ["O"]):
            if g == "B-DESIGNATION":
                cur = [t]
            elif g == "I-DESIGNATION" and cur:
                cur.append(t)
            else:
                if cur:
                    des[" ".join(cur)] += 1
                cur = []
    mined["roles"]["ur"] = sorted(set(mined["roles"]["ur"]) | {k for k, n in des.most_common(80) if n >= 20})
    (RES / "keywords_mined.yaml").write_text(yaml.safe_dump(mined, allow_unicode=True), encoding="utf-8")
    return mined


def main():
    entries = mine_headings_en()
    from .translate import load_model
    tok, model = load_model("facebook/nllb-200-distilled-1.3B")
    mine_headings_ur(entries, tok, model)
    expand_keywords(tok, model)
    print("mined", len(entries), "headings")


if __name__ == "__main__":
    main()
