"""Everything that needs the trained models (run on a GPU runtime, after training).

Each section writes data/final/<section>.json and is skipped if that file exists, so a disconnect only repeats
the section that was running. `python -m backend.modules.nlp.evaluation.finalize` runs all sections; `--only e2e report` runs some.
Test sets are only used for reporting. Thresholds are tuned on validation files only.
"""
from __future__ import annotations

import argparse
import bisect
import copy
import glob
import itertools
import json
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
import traceback
from collections import Counter
from pathlib import Path

import numpy as np

from backend.modules.nlp.adapters import ocr_adapter
from backend.modules.nlp.cli import validate
from backend.modules.nlp.ner import regex_layer, resolve
from backend.modules.nlp.normalize import normalize
from backend.modules.nlp.pipeline import Pipeline, apply_thresholds
from backend.modules.nlp.segment import merge, rules, sat_fallback
from backend.modules.nlp.segment.line_tagger import LineTagger
from backend.modules.nlp.training.data_build.build_seg import layout
from backend.modules.nlp.training.data_build.common import detok, spans_from_bio
from backend.modules.nlp.training.data_build.noise import noisy_lines, noisy_tokens
from backend.modules.nlp.evaluation import ner_eval
from backend.modules.nlp.evaluation.seg_eval import gold_starts, pk_wd, pred_starts, prf, to_ocr

_NLP = Path(__file__).resolve().parents[1]
ART = _NLP / "artifacts"
_TRAIN_DATA = _NLP / "training" / "data"   # generated training data, never committed
SEG = _TRAIN_DATA / "processed" / "seg"
NER = _TRAIN_DATA / "processed" / "ner"
OUT = _TRAIN_DATA / "final"
RAW = _TRAIN_DATA / "raw"
OCR_IN = _TRAIN_DATA / "ocr_inputs"   # mock/ is written by data_build.make_mock_ocr; real/ is supplied by hand
THR = ART / "thresholds.json"
SAT = "sat-3l-sm"


def read(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def sample(rows, n, seed=42):
    return rows if len(rows) <= n else random.Random(seed).sample(rows, n)


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=float), encoding="utf-8")


def check_sat():
    """Fail loudly if SaT cannot run: sat_fallback.split() would otherwise silently use the punctuation splitter."""
    sat_fallback._get_sat(SAT).split("This is one sentence. This is another one.", threshold=0.5)


def seg_sets(split, per_set=None):
    """{'S-EN': docs, ...} for one split."""
    out = {}
    for f in sorted(glob.glob(str(SEG / f"{split}_*.jsonl"))):
        docs = read(f)
        out[Path(f).stem.replace(f"{split}_", "")] = sample(docs, per_set) if per_set else docs
    return out


# ---------------------------------------------------------------- segmentation helpers
def line_inputs(tagger, d):
    doc = ocr_adapter.from_dict(to_ocr(d))
    nt, _ = normalize(doc.doc_text)
    nlines = nt.split("\n")
    hits = rules.detect(nlines)
    probs = tagger.predict(doc, nlines, hits) if tagger else None
    return nlines, hits, probs


def score(pred, gold, n):
    P, R, F = prf(pred, gold)
    try:
        pk, wd = pk_wd(pred, gold, n)
    except Exception:
        pk = wd = float("nan")
    return {"precision": P, "recall": R, "f1": F, "f1_tol1": prf(pred, gold, 1)[2], "pk": pk, "windowdiff": wd}


def mean_scores(rows):
    return {k: float(np.nanmean([r[k] for r in rows])) for k in rows[0]} | {"n_docs": len(rows)}


def sat_starts(pipe, d):
    """Line indices where a clause starts after the whole pipeline (including the SaT fallback)."""
    res = pipe.segment(to_ocr(d))
    starts, pos = [], 0
    for line in d["lines"]:
        starts.append(pos)
        pos += len(line) + 1
    return {bisect.bisect_right(starts, c["start"]) - 1 for c in res["clauses"]}


# ---------------------------------------------------------------- 1. threshold tuning (validation only)
def tune():
    tagger = LineTagger.load(ART / "line_tagger")
    cache = {}
    for name, docs in seg_sets("val", 100).items():
        if name == "S-CUAD":          # its labels come from the rules themselves, so tuning on it would favour rules
            continue
        cache[name] = [(line_inputs(tagger, d), gold_starts(d["labels"])) for d in docs]
        print("cached", name, len(cache[name]), flush=True)

    def seg_value():
        per = {n: float(np.mean([prf(pred_starts(merge.build_segments(li[0], li[1], li[2])), g)[2] for li, g in rows]))
               for n, rows in cache.items()}
        return float(np.mean(list(per.values()))), per

    apply_thresholds()
    base, base_per = seg_value()
    best, best_vals = base, {}
    grid = itertools.product([0.90, 0.95], [0.4, 0.5, 0.6, 0.7, 0.8, 0.9], [0.30, 0.50], [0.8, 0.95])
    for t_rule, t_model, t_low, t_noise in grid:
        vals = {"T_RULE": t_rule, "T_MODEL": t_model, "T_MODEL_LOW": min(t_low, t_model), "T_NOISE": t_noise}
        apply_thresholds(values=vals)
        v, _ = seg_value()
        if v > best + 1e-4:
            best, best_vals = v, vals
    apply_thresholds(values=best_vals)
    _, best_per = seg_value()
    print(f"merge thresholds: default {base:.4f} -> tuned {best:.4f} {best_vals}", flush=True)

    # tau: model confidence cut-off for PERSON / ORG / LOCATION / ROLE / ITEM
    from backend.modules.nlp.ner.tagger import NerTagger
    ner = NerTagger.load(ART / "ner")
    rows = sample(read(NER / "mix_val.jsonl"), 1500)
    preds = {}
    for r in rows:
        text, _ = detok(r["tokens"])
        n, _m = normalize(text)
        n = n if len(n) == len(text) else text
        preds[n] = ner.predict(n)

    class Cached:
        def predict(self, text):
            return copy.deepcopy(preds[text])

    taus = {}
    for tau in (0.0, 0.3, 0.5, 0.7, 0.85):
        apply_thresholds(values={**best_vals, "TAU": tau})
        taus[tau] = ner_eval.evaluate(rows, Cached())["micro_f1"]
        print("tau", tau, round(taus[tau], 4), flush=True)
    tau = max(taus, key=taus.get)
    vals = {**best_vals, "TAU": tau}
    dump(THR, vals)
    return {"chosen": vals, "seg_val_f1_default": base, "seg_val_f1_tuned": best, "per_set_default": base_per,
            "per_set_tuned": best_per, "ner_val_micro_f1_by_tau": taus}


# ---------------------------------------------------------------- 2. segmentation ablation (test)
def ablation_seg():
    check_sat()
    tests = seg_sets("test")
    systems = {"B0 rules": (None, False), "B1 rules + SaT": (None, True),
               "B2 line tagger (text)": ("line_tagger_text", False), "B3 line tagger (layout)": ("line_tagger", False),
               "B3 + SaT": ("line_tagger", True)}
    res = {}
    for sysname, (model, use_sat) in systems.items():
        pipe = Pipeline(models_dir=ART, segmenter_mode="rules", ner_mode="regex", use_sat_model=SAT if use_sat else None)
        if model:
            pipe.line_tagger = LineTagger.load(ART / model)
            apply_thresholds(THR)
        else:
            apply_thresholds()
        res[sysname] = {}
        for name, docs in tests.items():
            for tag in ("clean", "noisy"):
                sel = [d for d in docs if bool(d.get("noisy")) == (tag == "noisy")]
                if not sel:
                    continue
                rows = []
                for d in sel:
                    nlines = normalize("\n".join(d["lines"]))[0].split("\n")
                    if use_sat:
                        pred = sat_starts(pipe, d)
                    else:
                        pred = pred_starts(pipe.segment_only(to_ocr(d))[0])
                    rows.append(score(pred, gold_starts(d["labels"]), len(nlines)))
                res[sysname][f"{name}/{tag}"] = mean_scores(rows)
        print(sysname, {k: round(v["f1"], 3) for k, v in res[sysname].items()}, flush=True)
    apply_thresholds()
    return res


# ---------------------------------------------------------------- 3. NER ablation (test)
def ablation_ner():
    from backend.modules.nlp.ner.tagger import NerTagger
    res = {}
    for sysname, model in (("B0 regex + lexicon", None), ("B1 English only", "ner_b1"),
                           ("B2 + Urdu data", "ner_b2"), ("B3 full mix + CRF", "ner")):
        if model and not (ART / model / "model.pt").exists():
            continue
        tagger = NerTagger.load(ART / model) if model else None
        apply_thresholds(THR if model else None)
        res[sysname] = {}
        for name, (f, restrict) in ner_eval.SETS.items():
            if (NER / f).exists():
                res[sysname][name] = ner_eval.evaluate(read(NER / f), tagger, restrict)
                print(sysname, "|", name, round(res[sysname][name]["micro_f1"], 4), flush=True)
        del tagger
    apply_thresholds()
    return res


# ---------------------------------------------------------------- 4. MultiLegalSBD (human gold, English)
def msbd():
    from backend.modules.nlp.training.data_build.parsers import iter_multilegalsbd
    files = sorted(glob.glob(str(RAW / "d6_multilegalsbd" / "**" / "*.jsonl.xz"), recursive=True))
    if not files:
        return {"skipped": "D6 files not found"}
    docs = []
    for f in files:
        docs += list(itertools.islice(iter_multilegalsbd(Path(f)), 60))
    docs = sample([(t[:20000], [s for s, _ in sp if s < 20000]) for t, sp in docs if sp], 60)
    res = {"n_docs": len(docs)}
    check_sat()
    for name, model in (("punctuation splitter", None), (SAT, SAT)):
        rows = []
        for text, gold in docs:
            pred = [a + len(text[a:b]) - len(text[a:b].lstrip()) for a, b in sat_fallback.split(text, model)]
            tp_g = sum(1 for g in gold if any(abs(g - p) <= 3 for p in pred))
            tp_p = sum(1 for p in pred if any(abs(g - p) <= 3 for g in gold))
            P, R = tp_p / max(1, len(pred)), tp_g / max(1, len(gold))
            rows.append({"precision": P, "recall": R, "f1": 2 * P * R / max(1e-9, P + R)})
        res[name] = {k: float(np.mean([r[k] for r in rows])) for k in rows[0]}
        print(name, res[name], flush=True)
    return res


# ---------------------------------------------------------------- 5. noise curves
def noise():
    from backend.modules.nlp.ner.tagger import NerTagger
    levels = [0.0, 0.02, 0.05, 0.10, 0.20]
    pipe = Pipeline(models_dir=ART, ner_mode="regex")
    res = {"levels": levels, "segmentation": {}, "ner": {}}
    for name, docs in seg_sets("test").items():
        if name not in ("S-EN", "S-UR-b", "S-MIX"):
            continue
        clean = sample([d for d in docs if not d.get("noisy")], 60)
        res["segmentation"][name] = []
        for cer in levels:
            r, vals = random.Random(42), []
            for d in clean:
                if cer:
                    lines, labels = noisy_lines(d["lines"], d["labels"], cer, r)
                    d = dict(d, lines=lines, labels=labels,
                             bbox=layout(labels, lines, "ur" if d["lang"] == "ur" else "en", r))
                pred = pred_starts(pipe.segment_only(to_ocr(d))[0])
                vals.append(prf(pred, gold_starts(d["labels"]))[2])
            res["segmentation"][name].append(float(np.mean(vals)))
        print("seg", name, [round(v, 3) for v in res["segmentation"][name]], flush=True)
    tagger = NerTagger.load(ART / "ner")
    apply_thresholds(THR)
    for name in ("WikiANN-ur test (machine-labelled)", "InLegalNER test", "N7 held-out (unseen values)"):
        f, restrict = ner_eval.SETS[name]
        rows = sample(read(NER / f), 800)
        res["ner"][name] = []
        for cer in levels:
            r = random.Random(42)
            noisy = rows if not cer else []
            if cer:
                for x in rows:
                    t, g = noisy_tokens(x["tokens"], x["tags"], cer, r)
                    if t:
                        noisy.append(dict(x, tokens=t, tags=g))
            res["ner"][name].append(ner_eval.evaluate(noisy, tagger, restrict)["micro_f1"])
        print("ner", name, [round(v, 3) for v in res["ner"][name]], flush=True)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        for key, title in (("segmentation", "Clause boundary F1"), ("ner", "NER micro F1")):
            plt.figure(figsize=(7, 4.5))
            for name, ys in res[key].items():
                plt.plot([100 * x for x in levels], ys, marker="o", label=name)
            plt.xlabel("character error rate (%)"); plt.ylabel(title); plt.ylim(0, 1); plt.grid(alpha=.3); plt.legend()
            plt.tight_layout(); plt.savefig(OUT / f"noise_{key}.png", dpi=150); plt.close()
    except ImportError:
        print("matplotlib missing: no plots")
    apply_thresholds()
    return res


# ---------------------------------------------------------------- 6. error analysis (50 per stage)
def errors():
    from backend.modules.nlp.ner.tagger import NerTagger
    pipe = Pipeline(models_dir=ART, ner_mode="regex")
    seg_err = []
    for name, docs in seg_sets("test", 80).items():
        for d in docs:
            segs, nlines = pipe.segment_only(to_ocr(d))
            gold, pred = gold_starts(d["labels"]), pred_starts(segs)
            hits = rules.detect(nlines)
            for i in sorted(gold ^ pred):
                near = any(abs(i - j) == 1 for j in (pred if i in gold else gold))
                seg_err.append({"set": name, "noisy": bool(d.get("noisy")),
                                "error": ("missed" if i in gold else "extra") + (" (off by one line)" if near else ""),
                                "line_kind": hits[i].kind, "line": d["lines"][i][:110]})
    tagger = NerTagger.load(ART / "ner")
    apply_thresholds(THR)
    ner_err = []
    for name in ("WikiANN-ur test (machine-labelled)", "InLegalNER test", "N7 held-out (unseen values)"):
        f, restrict = ner_eval.SETS[name]
        for r in sample(read(NER / f), 600):
            keep = (lambda t: t if t == "O" or not restrict or t[2:] in restrict else "O")
            g = {(s, e, t) for s, e, t in spans_from_bio([keep(t) for t in r["tags"]])}
            p = {(s, e, t) for s, e, t in spans_from_bio([keep(t) for t in ner_eval.predict_tags(r, tagger)])}
            script = ocr_adapter.detect_lang(" ".join(r["tokens"]))
            for kind, wrong, other in (("gold", g - p, p), ("pred", p - g, g)):
                for s, e, t in sorted(wrong):
                    over = [o for o in other if o[0] < e and s < o[1]]
                    if kind == "gold":
                        cat = "missed" if not over else ("wrong type" if any(o[:2] == (s, e) for o in over)
                                                         else "wrong span boundary")
                    elif over:
                        continue            # already counted from the gold side
                    else:
                        cat = "spurious"
                    ner_err.append({"set": name, "script": script, "type": t, "error": cat,
                                    "span": " ".join(r["tokens"][s:e])[:80]})
    apply_thresholds()
    out = {}
    for stage, errs in (("segmentation", seg_err), ("ner", ner_err)):
        pick = sample(errs, 50)
        keys = ("set", "error", "noisy", "line_kind") if stage == "segmentation" else ("set", "error", "type", "script")
        out[stage] = {"total_errors": len(errs), "sampled": pick,
                      "counts": {k: dict(Counter(str(x[k]) for x in pick)) for k in keys}}
    return out


# ---------------------------------------------------------------- 7. both stages end to end
def label_free(res):
    cnic_ok = all(len(re.sub(r"\D", "", e["text"])) == 13 for e in res["entities"] if e["type"] == "CNIC")
    money_ok = all((e["value"] or {}).get("amount", 1) > 0 for e in res["entities"] if e["type"] == "MONEY")
    return {"cnic_13_digits": cnic_ok, "amounts_positive": money_ok, "clauses_3_to_80": 3 <= len(res["clauses"]) <= 80}


def invariant(doc, res):
    segs = sorted(res["clauses"] + res["noise_segments"], key=lambda s: s["start"])
    ok = re.sub(r"\s+", "", "".join(s["text"] for s in segs)) == re.sub(r"\s+", "", doc.doc_text)
    ok &= all(a["end"] <= b["start"] for a, b in zip(segs, segs[1:]))
    ok &= all(doc.doc_text[s["start"]:s["end"]] == s["text"] for s in segs)
    ok &= all(doc.doc_text[e["start"]:e["end"]] == e["text"] for e in res.get("entities", []))
    return bool(ok)


def e2e():
    from backend.modules.nlp.training.data_build.make_mock_ocr import main as make_mock
    make_mock()
    files = sorted(glob.glob(str(OCR_IN / "mock" / "*.json"))) + sorted(glob.glob(str(OCR_IN / "real" / "*.json")))
    assert files, "no OCR JSON files found"
    pipe = Pipeline(models_dir=ART)   # shipped setting: no extra sentence splitting
    assert pipe.line_tagger is not None and pipe.ner_tagger is not None, "trained models were not loaded"
    docs, types = [], Counter()
    for f in files:
        rec = {"file": Path(f).name, "real": "/real/" in f.replace("\\", "/")}
        try:
            doc = ocr_adapter.load(f)
            s1 = pipe.segment(doc)
            s2 = pipe.extract(json.loads(json.dumps(s1, ensure_ascii=False)))   # stage 2 reads only stage 1's JSON
            dump(OUT / "stage1_segmentation" / Path(f).name, s1)
            dump(OUT / "stage2_ner" / Path(f).name, s2)
            validate(s2)
            rec |= {"ok": True, "invariant": invariant(doc, s2), "clauses": len(s2["clauses"]),
                    "entities": len(s2["entities"]), "relations": len(s2["relations"]),
                    "obligations": len(s2["obligations"])} | label_free(s2)
            types.update(e["type"] for e in s2["entities"])
        except Exception as ex:
            rec |= {"ok": False, "problem": f"{type(ex).__name__}: {ex}"[:400]}
        docs.append(rec)
    # the real command line, exactly as a user would run the two stages
    cli = {}
    a, b = OUT / "cli_stage1.json", OUT / "cli_stage2.json"
    for stage, args in (("segment", [files[0], "-o", str(a)]), ("ner", [str(a), "-o", str(b)])):
        p = subprocess.run([sys.executable, "-m", "backend.modules.nlp.cli", stage, *args, "--models-dir", str(ART)],
                           capture_output=True, text=True)
        cli[stage] = {"exit_code": p.returncode, "stderr_tail": p.stderr[-600:]}
    summary = {"files": len(docs), "schema_valid": sum(d["ok"] for d in docs),
               "invariant_pass": sum(d.get("invariant", False) for d in docs),
               "real_files": sum(d["real"] for d in docs), "entity_types": dict(types), "cli": cli}
    print(json.dumps(summary, indent=1), flush=True)
    apply_thresholds()
    return {"summary": summary, "documents": docs}


# ---------------------------------------------------------------- 8. ONNX int8 + CPU latency
def onnx():
    import torch
    from onnxruntime import InferenceSession, SessionOptions
    from onnxruntime.quantization import QuantType, quantize_dynamic

    from backend.modules.nlp.ner.tagger import NerTagger

    class Emit(torch.nn.Module):
        def __init__(self, m, feats):
            super().__init__(); self.m, self.feats = m, feats

        def forward(self, input_ids, attention_mask, feats=None):
            return self.m(input_ids, attention_mask, feats) if self.feats else self.m.emissions(input_ids, attention_mask)

    res = {}
    lt = LineTagger.load(ART / "line_tagger", device="cpu")
    ner = NerTagger.load(ART / "ner", device="cpu")
    sessions = {}
    for name, model, feats in (("line_tagger", lt.model, True), ("ner", ner.model, False)):
        tmp = Path(tempfile.gettempdir()) / "onnx" / name
        tmp.mkdir(parents=True, exist_ok=True)
        args = [torch.ones((2, 16), dtype=torch.long), torch.ones((2, 16), dtype=torch.long)]
        names = ["input_ids", "attention_mask"]
        axes = {n: {0: "batch", 1: "seq"} for n in names} | {"logits": ({0: "batch"} if feats else {0: "batch", 1: "seq"})}
        if feats:
            args.append(torch.zeros((2, 9)))
            names.append("feats")
            axes["feats"] = {0: "batch"}
        fp32 = tmp / "model.onnx"
        torch.onnx.export(Emit(model.eval(), feats), tuple(args), str(fp32), input_names=names, output_names=["logits"],
                          dynamic_axes=axes, opset_version=17, dynamo=False)
        int8 = ART / name / "model.int8.onnx"
        quantize_dynamic(str(fp32), str(int8), weight_type=QuantType.QInt8)
        sessions[name] = InferenceSession(str(int8), SessionOptions(), providers=["CPUExecutionProvider"])
        res[name] = {"int8_size_mb": round(int8.stat().st_size / 1e6, 1)}
        print(name, res[name], flush=True)

    def run(name, **kw):
        return torch.from_numpy(sessions[name].run(None, {k: v.cpu().numpy() for k, v in kw.items()})[0])

    class OrtLine:
        def __call__(self, input_ids, attention_mask, feats):
            return run("line_tagger", input_ids=input_ids, attention_mask=attention_mask, feats=feats)

    class OrtNer:
        def __init__(self, crf):
            self.crf = crf

        def emissions(self, input_ids, attention_mask):
            return run("ner", input_ids=input_ids, attention_mask=attention_mask)

    # Kept small on purpose: everything below runs twice on Colab's CPU. S-CUAD is left out (full-length contracts).
    files = sorted(glob.glob(str(OCR_IN / "mock" / "*.json")))[:3]
    rows = sample(read(NER / "n7_test.jsonl"), 50)
    seg_docs = [d for k, v in seg_sets("test", 2).items() if k != "S-CUAD" for d in v]
    torch_lt, torch_ner = lt.model, ner.model
    for label in ("fp32 torch", "int8 onnx"):
        if label == "int8 onnx":
            lt.model, ner.model = OrtLine(), OrtNer(torch_ner.crf)
        pipe = Pipeline(models_dir=ART, segmenter_mode="rules", ner_mode="regex")
        pipe.line_tagger, pipe.ner_tagger = lt, ner
        apply_thresholds(THR)
        times = []
        for i, f in enumerate(files, 1):
            t = time.perf_counter()
            pipe.process(ocr_adapter.load(f))
            times.append(time.perf_counter() - t)
            print(f"{label}: timed document {i}/{len(files)} in {times[-1]:.0f}s", flush=True)
        scores = []
        for i, d in enumerate(seg_docs, 1):
            scores.append(prf(pred_starts(pipe.segment_only(to_ocr(d))[0]), gold_starts(d["labels"]))[2])
            print(f"{label}: segmentation accuracy {i}/{len(seg_docs)}", flush=True)
        print(f"{label}: NER accuracy on {len(rows)} rows ...", flush=True)
        res[label] = {"median_seconds_per_document": round(statistics.median(times), 2),
                      "max_seconds_per_document": round(max(times), 2), "documents_timed": len(times),
                      "seg_boundary_f1_subset": float(np.mean(scores)), "seg_subset_docs": len(seg_docs),
                      "ner_micro_f1_n7_subset": ner_eval.evaluate(rows, ner)["micro_f1"], "ner_subset_rows": len(rows)}
        print(label, res[label], flush=True)
    lt.model, ner.model = torch_lt, torch_ner
    import os
    res["cpu_cores"] = os.cpu_count()
    apply_thresholds()
    return res


# ---------------------------------------------------------------- report
def report():
    def load(n):
        p = OUT / f"{n}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    md = ["# BURHAN results (generated by eval/finalize.py)", "",
          "Generated test sets are built from the same recipes as the training data, so their scores are optimistic.",
          "S-CUAD labels come from the rule splitter itself (weak labels), so it is not an independent measure.",
          "Noise uses the same generator as training augmentation.", ""]
    if (e := load("e2e")):
        s = e["summary"]
        md += ["## Both stages end to end", f"- OCR files: {s['files']} (real: {s['real_files']})",
               f"- Schema-valid output: {s['schema_valid']}/{s['files']}",
               f"- No-text-lost check passed: {s['invariant_pass']}/{s['files']}",
               f"- Command line exit codes: segment {s['cli']['segment']['exit_code']}, ner {s['cli']['ner']['exit_code']}", ""]
    if (t := load("tune")):
        md += ["## Tuned thresholds (validation only)", f"`{t['chosen']}`",
               f"Segmentation validation F1: default {t['seg_val_f1_default']:.4f}, tuned {t['seg_val_f1_tuned']:.4f}", ""]
    if (a := load("ablation_seg")):
        cols = list(next(iter(a.values())))
        for metric in ("f1", "f1_tol1", "pk", "windowdiff"):
            md += [f"## Segmentation ablation: {metric}", "| System | " + " | ".join(cols) + " |",
                   "|---" * (len(cols) + 1) + "|"]
            md += [f"| {s} | " + " | ".join(f"{v[c][metric]:.3f}" if c in v else "-" for c in cols) + " |"
                   for s, v in a.items()] + [""]
    if (a := load("ablation_ner")):
        cols = list(next(iter(a.values())))
        for metric in ("micro_f1", "macro_f1"):
            md += [f"## NER ablation: {metric}", "| System | " + " | ".join(cols) + " |", "|---" * (len(cols) + 1) + "|"]
            md += [f"| {s} | " + " | ".join(f"{v[c][metric]:.3f}" if c in v else "-" for c in cols) + " |"
                   for s, v in a.items()] + [""]
        if "B3 full mix + CRF" in a:
            md += ["## NER per type (B3)"]
            for setname, v in a["B3 full mix + CRF"].items():
                md += [f"### {setname}", "| Type | P | R | F1 | n |", "|---|---|---|---|---|"]
                md += [f"| {k} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1-score']:.3f} | {int(m['support'])} |"
                       for k, m in v["report"].items() if "avg" not in k and m["support"]] + [""]
    if (m := load("msbd")) and "skipped" not in m:
        md += ["## MultiLegalSBD (published sentence labels, English)", "| Splitter | P | R | F1 |", "|---|---|---|---|"]
        md += [f"| {k} | {v['precision']:.3f} | {v['recall']:.3f} | {v['f1']:.3f} |"
               for k, v in m.items() if k != "n_docs"] + [""]
    if (n := load("noise")):
        for key in ("segmentation", "ner"):
            md += [f"## Noise robustness: {key}", "| Set | " + " | ".join(f"{int(100 * x)}%" for x in n["levels"]) + " |",
                   "|---" * (len(n["levels"]) + 1) + "|"]
            md += [f"| {k} | " + " | ".join(f"{y:.3f}" for y in v) + " |" for k, v in n[key].items()] + [""]
    if (o := load("onnx")):
        md += ["## ONNX int8 and CPU latency", "```json", json.dumps(o, indent=1), "```", ""]
    (OUT / "RESULTS.md").write_text("\n".join(md), encoding="utf-8")
    if (er := load("errors")):
        out = ["# Error analysis (50 sampled errors per stage, categorised automatically)", ""]
        for stage, v in er.items():
            out += [f"## {stage}: {v['total_errors']} errors found, {len(v['sampled'])} sampled"]
            out += [f"- by {k}: {c}" for k, c in v["counts"].items()] + [""]
            out += ["```json"] + [json.dumps(x, ensure_ascii=False) for x in v["sampled"]] + ["```", ""]
        (OUT / "ERROR_ANALYSIS.md").write_text("\n".join(out), encoding="utf-8")
    return None


SECTIONS = {"tune": tune, "e2e": e2e, "ablation_seg": ablation_seg, "ablation_ner": ablation_ner, "msbd": msbd,
            "noise": noise, "errors": errors, "onnx": onnx}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", choices=[*SECTIONS, "report"])
    ap.add_argument("--redo", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    failed = []
    for name, fn in SECTIONS.items():
        if a.only is not None and name not in a.only:
            continue
        path = OUT / f"{name}.json"
        if path.exists() and not a.redo:
            print(f"== {name}: already done, skipping", flush=True)
            continue
        print(f"== {name}", flush=True)
        try:
            dump(path, fn())
        except Exception:       # one broken section must not hide the others; it is reported at the end
            traceback.print_exc()
            failed.append(name)
        finally:
            apply_thresholds()
    report()
    print("FINISHED. failed sections:", failed or "none", flush=True)


if __name__ == "__main__":
    main()
