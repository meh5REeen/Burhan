"""Train the XLM-R NER tagger (linear head or +CRF). Run on a GPU (Colab/Kaggle)."""
from __future__ import annotations

import argparse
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

from backend.modules.nlp.ner.tagger import BIO, build_model, word_pieces

L2I = {l: i for i, l in enumerate(BIO)}


def read(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def encode(tok, row, max_len=256):
    wins = word_pieces(tok, row["tokens"], max_len)
    out = []
    for ids, widx, _ in wins:
        lab = [-100] * len(ids)
        seen = set()
        for j, w in enumerate(widx):
            if w >= 0 and w not in seen:
                seen.add(w)
                lab[j] = L2I.get(row["tags"][w], 0)
        out.append((ids, lab))
    return out


def collate(batch, pad):
    m = max(len(i) for i, _ in batch)
    x = torch.full((len(batch), m), pad, dtype=torch.long)
    y = torch.full((len(batch), m), -100, dtype=torch.long)
    a = torch.zeros((len(batch), m), dtype=torch.long)
    for k, (i, l) in enumerate(batch):
        x[k, :len(i)] = torch.tensor(i); y[k, :len(l)] = torch.tensor(l); a[k, :len(i)] = 1
    return x, a, y


def crf_loss(model, em, y):
    """CRF over first-subtoken positions only (compacted so the mask is contiguous)."""
    B = em.size(0)
    cnt = (y != -100).sum(1)
    L = int(cnt.max())
    em_c = em.new_zeros((B, L, em.size(-1)))
    y_c = y.new_zeros((B, L))
    mask = torch.zeros((B, L), dtype=torch.bool, device=em.device)
    for b in range(B):
        pos = (y[b] != -100).nonzero().squeeze(-1)
        n = len(pos)
        em_c[b, :n] = em[b, pos]; y_c[b, :n] = y[b, pos]; mask[b, :n] = True
    return -model.crf(em_c, y_c, mask=mask, reduction="mean")


def evaluate(model, tok, rows, dev, crf):
    from seqeval.metrics import f1_score
    model.eval(); gold, pred = [], []
    with torch.no_grad():
        for r in rows:
            g = r["tags"]; p = ["O"] * len(g)
            for ids, widx, _ in word_pieces(tok, r["tokens"]):
                x = torch.tensor([ids], device=dev)
                em = model.emissions(x, torch.ones_like(x))
                pos = [j for j, w in enumerate(widx) if w >= 0]
                path = model.crf.decode(em[:, pos])[0] if crf else em.argmax(-1)[0, pos].tolist()
                for j, lab in zip(pos, path):
                    if p[widx[j]] == "O":
                        p[widx[j]] = BIO[lab]
            gold.append(g); pred.append(p)
    model.train()
    return f1_score(gold, pred, average="macro"), f1_score(gold, pred, average="micro")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(_TRAIN / "configs" / "ner.yaml"))
    ap.add_argument("--data", default=str(_TRAIN / "data" / "processed" / "ner"))
    ap.add_argument("--train-files", nargs="*", default=None, help="override training jsonl files (ablations)")
    ap.add_argument("--val-files", nargs="*", default=None)
    ap.add_argument("--crf", action="store_true")
    ap.add_argument("--out", default=str(_NLP / "artifacts" / "ner"))
    ap.add_argument("--model", default=None)
    ap.add_argument("--epochs", type=int, default=None)
    ap.add_argument("--max-train", type=int, default=None)
    a = ap.parse_args()
    cfg = yaml.safe_load(open(a.config))["ner"]
    if a.model: cfg["model"] = a.model
    if a.epochs: cfg["epochs"] = a.epochs
    torch.manual_seed(42); random.seed(42); np.random.seed(42)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(cfg["model"])
    model = build_model(cfg["model"], a.crf).to(dev)
    tr = [r for f in (a.train_files or [f"{a.data}/mix_train.jsonl"]) for r in read(f)]
    va = [r for f in (a.val_files or [f"{a.data}/mix_val.jsonl"]) for r in read(f)][:3000]
    random.Random(42).shuffle(tr)
    tr = tr[: a.max_train] if a.max_train else tr
    data = [e for r in tr for e in encode(tok, r, cfg["max_len"])]
    print("train examples", len(data), "val", len(va))
    enc = [p for n, p in model.named_parameters() if n.startswith("enc.")]
    head = [p for n, p in model.named_parameters() if not n.startswith("enc.")]
    opt = torch.optim.AdamW([{"params": enc, "lr": cfg["lr_encoder"]}, {"params": head, "lr": cfg["lr_head"]}], weight_decay=0.01)
    bs, acc = cfg["batch"], cfg["grad_accum"]
    steps = (len(data) // (bs * acc) + 1) * cfg["epochs"]
    sch = get_linear_schedule_with_warmup(opt, int(cfg["warmup"] * steps), steps)
    scaler = torch.cuda.amp.GradScaler(enabled=dev == "cuda")
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    best, log = -1, []
    for ep in range(cfg["epochs"]):
        order = np.random.permutation(len(data))
        for bi, b in enumerate(range(0, len(order), bs)):
            x, m, y = collate([data[i] for i in order[b:b + bs]], tok.pad_token_id)
            x, m, y = x.to(dev), m.to(dev), y.to(dev)
            with torch.autocast(dev, enabled=dev == "cuda"):
                em = model.emissions(x, m)
            if a.crf:
                loss = crf_loss(model, em.float(), y)
            else:
                loss = nn.functional.cross_entropy(em.float().view(-1, em.size(-1)), y.view(-1), ignore_index=-100)
            scaler.scale(loss / acc).backward()
            if (bi + 1) % acc == 0:
                scaler.unscale_(opt); nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(opt); scaler.update(); opt.zero_grad(); sch.step()
            if bi % 300 == 0:
                print(f"ep{ep} step{bi} loss {loss.item():.4f}", flush=True)
        macro, micro = evaluate(model, tok, va, dev, a.crf)
        log.append({"epoch": ep, "val_macro_f1": macro, "val_micro_f1": micro}); print(log[-1], flush=True)
        if macro > best:
            best = macro
            torch.save({k: (v.half() if v.is_floating_point() else v) for k, v in model.state_dict().items()}, out / "model.pt")
            (out / "config.json").write_text(json.dumps({**cfg, "crf": a.crf}))
        (out / "train_log.json").write_text(json.dumps(log, indent=1))


if __name__ == "__main__":
    main()
