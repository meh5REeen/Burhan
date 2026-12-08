"""NER evaluation on gold/held-out sets with seqeval (spec 10.1-10.2).

Systems: 'regex' (B0: regex + role lexicon only) or 'model' (trained tagger + regex override).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

_NLP = Path(__file__).resolve().parents[1]   # backend/modules/nlp
_TRAIN = _NLP / "training"

from seqeval.metrics import classification_report, f1_score

from backend.modules.nlp.ner import lexicon, regex_layer, resolve
from backend.modules.nlp.ner.regex_layer import Ent
from backend.modules.nlp.normalize import normalize
from backend.modules.nlp.training.data_build.common import bio_from_spans, detok

TYPE_FOR = {"CNIC": "ID", "PERCENT": "PERCENT", "MONEY": "MONEY", "DATE": "DATE", "DURATION": "DURATION"}


def read(p):
    return [json.loads(x) for x in open(p, encoding="utf-8") if x.strip()]


def predict_tags(row, tagger=None):
    text, offs = detok(row["tokens"])
    n, _ = normalize(text)
    if len(n) != len(text):
        n = text
    rx = regex_layer.extract(n)
    model = tagger.predict(n) if tagger else []
    rule = lexicon.find_roles(n) if not tagger else []
    ents = resolve.resolve(rx, model, rule)
    spans = []
    for e in ents:
        typ = TYPE_FOR.get(e.type, e.type)
        if typ == "PHONE":
            continue
        idx = [i for i, (a, b) in enumerate(offs) if a < e.end and e.start < b]
        if idx:
            spans.append((idx[0], idx[-1] + 1, typ))
    spans.sort()
    clean, last = [], -1
    for s in spans:
        if s[0] >= last:
            clean.append(s); last = s[1]
    return bio_from_spans(len(row["tokens"]), clean)


def evaluate(rows, tagger=None, restrict=None):
    gold, pred = [], []
    for r in rows:
        p = predict_tags(r, tagger)
        g = r["tags"]
        if restrict:  # evaluate only the types the gold set annotates
            keep = lambda t: t if t == "O" or t[2:] in restrict else "O"
            g, p = [keep(t) for t in g], [keep(t) for t in p]
        gold.append(g); pred.append(p)
    return {"micro_f1": f1_score(gold, pred, average="micro"), "macro_f1": f1_score(gold, pred, average="macro"),
            "report": classification_report(gold, pred, output_dict=True, zero_division=0)}


SETS = {  # name -> (file, restrict-to-types or None)
    "WikiANN-ur test (machine-labelled)": ("n2_test.jsonl", {"PERSON", "ORG", "LOCATION"}),
    "InLegalNER test": ("n3_test.jsonl", {"PERSON", "ORG", "LOCATION", "DATE"}),
    "D1 held-out (optimistic)": ("n1_test.jsonl", None),
    "N7 held-out (unseen values)": ("n7_test.jsonl", None),
    "N4 weak held-out": ("n4_test.jsonl", None),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(_NLP / "training" / "data" / "processed" / "ner"))
    ap.add_argument("--models-dir", default=None, help="folder with ner/ model; omit for regex-only B0")
    ap.add_argument("--out", default=str(_NLP / "evaluation" / "results_ner.json"))
    a = ap.parse_args()
    tagger = None
    if a.models_dir:
        from backend.modules.nlp.ner.tagger import NerTagger
        tagger = NerTagger.load(Path(a.models_dir) / "ner")
    res = {}
    for name, (f, restrict) in SETS.items():
        p = Path(a.data) / f
        if p.exists():
            res[name] = evaluate(read(p), tagger, restrict)
            print(name, round(res[name]["micro_f1"], 4), round(res[name]["macro_f1"], 4))
    Path(a.out).write_text(json.dumps(res, indent=1, default=float))


if __name__ == "__main__":
    main()
