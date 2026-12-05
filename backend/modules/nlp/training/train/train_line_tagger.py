"""Train the XLM-R line tagger (B2 text-only / B3 with layout). Run on a GPU (Colab/Kaggle)."""
from __future__ import annotations

import argparse
import glob
import json
import random
from pathlib import Path

_NLP = Path(__file__).resolve().parents[2]   # backend/modules/nlp
_TRAIN = _NLP / "training"

import numpy as np
import torch
import yaml
from torch import nn
from transformers import AutoTokenizer, get_linear_schedule_with_warmup

from backend.modules.nlp.normalize import normalize
from backend.modules.nlp.segment import rules
from backend.modules.nlp.segment.features import LABELS, line_features
from backend.modules.nlp.segment.line_tagger import _build_model, encode_triplets, pad_batch

L2I = {l: i for i, l in enumerate(LABELS)}


def load_docs(pattern):
    docs = []
    for f in sorted(glob.glob(pattern)):
        with open(f, encoding="utf-8") as fh:
            docs += [json.loads(x) for x in fh if x.strip()]
    return docs


def doc_samples(doc, layout: bool, drop_p: float, rnd: random.Random):
    nl = [normalize(t)[0] for t in doc["lines"]]
    hits = rules.detect(nl)
    use_layout = layout and doc.get("bbox") and not (rnd.random() < drop_p)
    feats = line_features(nl, hits, doc.get("bbox") if use_layout else None, doc.get("width"), doc["lang"])
    return nl, feats


def starts(labels):
    return [i for i, y in enumerate(labels) if y in ("B", "H") and (i == 0 or labels[i - 1] != "H")]


def boundary_f1(pred, gold, tol=0):
    ps, gs = set(starts(pred)), set(starts(gold))
    tp = sum(1 for g in gs if any(abs(g - p) <= tol for p in ps))
    tpp = sum(1 for p in ps if any(abs(g - p) <= tol for g in gs))
    P, R = tpp / max(1, len(ps)), tp / max(1, len(gs))
    return 2 * P * R / max(1e-9, P + R)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(_TRAIN / "configs" / "line_tagger.yaml"))
    ap.add_argument("--data", default=str(_TRAIN / "data" / "processed" / "seg"))
    ap.add_argument("--out", default=str(_NLP / "artifacts" / "line_tagger"))
    ap.add_argument("--layout", action="store_true", help="B3: add layout features (with 30%% layout dropout)")
    ap.add_argument("--max-lines", type=int, default=150000)
    a = ap.parse_args()
    cfg = yaml.safe_load(open(a.config))["line_tagger"]
    torch.manual_seed(42); random.seed(42); np.random.seed(42)
    rnd = random.Random(42)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(cfg["model"])
    model = _build_model(cfg["model"]).to(dev)

    train = load_docs(f"{a.data}/train_*.jsonl")
    val = load_docs(f"{a.data}/val_*.jsonl")
    rnd.shuffle(train)
    # per-doc samples (seqs, feats, y)
    def prep(docs, layout, drop, cap=None):
        X, F, Y, n = [], [], [], 0
        for d in docs:
            nl, ft = doc_samples(d, layout, drop, rnd)
            seqs, pad = encode_triplets(tok, nl)
            X += seqs; F.append(ft); Y += [L2I[y] for y in d["labels"]]
            n += len(nl)
            if cap and n >= cap:
                break
        return X, np.concatenate(F), np.array(Y), pad
    Xt, Ft, Yt, pad = prep(train, a.layout, 0.3, a.max_lines)
    print("train lines", len(Xt), "label counts", np.bincount(Yt, minlength=4))
    cw = torch.tensor([cfg["class_weights"][l] for l in LABELS], dtype=torch.float, device=dev)
    lossf = nn.CrossEntropyLoss(weight=cw)
    enc_params = [p for n, p in model.named_parameters() if n.startswith("enc.")]
    head_params = [p for n, p in model.named_parameters() if not n.startswith("enc.")]
    opt = torch.optim.AdamW([{"params": enc_params, "lr": cfg["lr"]}, {"params": head_params, "lr": cfg["lr"] * 20}],
                            weight_decay=cfg["weight_decay"])
    bs = cfg["batch"]
    steps = (len(Xt) // bs + 1) * cfg["epochs"]
    sch = get_linear_schedule_with_warmup(opt, int(cfg["warmup"] * steps), steps)
    scaler = torch.cuda.amp.GradScaler(enabled=dev == "cuda")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)

    def evaluate(layout):
        model.eval(); res = []
        with torch.no_grad():
            for d in val[:600]:
                nl, ft = doc_samples(d, layout, 0.0, rnd)
                seqs, pad = encode_triplets(tok, nl)
                pred = []
                for b in range(0, len(seqs), 128):
                    x, m = pad_batch(seqs[b:b + 128], pad)
                    with torch.autocast(dev, enabled=dev == "cuda"):
                        lo = model(x.to(dev), m.to(dev), torch.tensor(ft[b:b + 128]).to(dev))
                    pred += lo.argmax(-1).tolist()
                res.append((boundary_f1([LABELS[i] for i in pred], d["labels"]),
                            boundary_f1([LABELS[i] for i in pred], d["labels"], 1)))
        model.train()
        return float(np.mean([r[0] for r in res])), float(np.mean([r[1] for r in res]))

    best = -1
    log = []
    for ep in range(cfg["epochs"]):
        order = np.random.permutation(len(Xt))
        model.train()
        for bi, b in enumerate(range(0, len(order), bs)):
            idx = order[b:b + bs]
            x, m = pad_batch([Xt[i] for i in idx], pad)
            f = torch.tensor(Ft[idx]); y = torch.tensor(Yt[idx])
            with torch.autocast(dev, enabled=dev == "cuda"):
                lo = model(x.to(dev), m.to(dev), f.to(dev))
                loss = lossf(lo.float(), y.to(dev))
            opt.zero_grad(); scaler.scale(loss).backward(); scaler.unscale_(opt)
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(opt); scaler.update(); sch.step()
            if bi % 200 == 0:
                print(f"ep{ep} step{bi} loss {loss.item():.4f}", flush=True)
        f1, f1_tol = evaluate(a.layout)
        log.append({"epoch": ep, "val_boundary_f1": f1, "val_boundary_f1_tol1": f1_tol})
        print(log[-1], flush=True)
        if f1 > best:
            best = f1
            torch.save({k: (v.half() if v.is_floating_point() else v) for k, v in model.state_dict().items()}, out / "model.pt")
            (out / "config.json").write_text(json.dumps({"model": cfg["model"], "layout": a.layout, **cfg}))
        (out / "train_log.json").write_text(json.dumps(log, indent=1))
    print("best val boundary F1", best)


if __name__ == "__main__":
    main()
