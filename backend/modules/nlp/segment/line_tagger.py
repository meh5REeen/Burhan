"""B2: XLM-R line tagger with extra features. Labels per OCR line: B / I / H / O."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .features import FEAT_DIM, LABELS, line_features

MAXPART = 64


def _build_model(name: str, n_feat: int = FEAT_DIM, hidden: int = 256, pretrained: bool = True):
    import torch
    from torch import nn
    from transformers import AutoConfig, AutoModel

    class LineModel(nn.Module):
        def __init__(self):
            super().__init__()
            self.enc = (AutoModel.from_pretrained(name) if pretrained   # training starts from the base weights
                        else AutoModel.from_config(AutoConfig.from_pretrained(name)))
            d = self.enc.config.hidden_size
            self.mlp = nn.Sequential(nn.Linear(d + n_feat, hidden), nn.GELU(), nn.Dropout(0.1), nn.Linear(hidden, 4))

        def forward(self, input_ids, attention_mask, feats):
            h = self.enc(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state[:, 0]
            return self.mlp(torch.cat([h, feats], dim=-1))

    return LineModel()


def encode_triplets(tok, lines: list[str], idxs=None, max_part=MAXPART):
    """<s> prev </s> cur </s> next </s> for each line index."""
    idxs = range(len(lines)) if idxs is None else idxs
    cls, sep, pad = tok.cls_token_id, tok.sep_token_id, tok.pad_token_id
    cache = {}

    def ids(i):
        if i < 0 or i >= len(lines):
            return []
        if i not in cache:
            cache[i] = tok(lines[i], add_special_tokens=False, truncation=True, max_length=max_part)["input_ids"]
        return cache[i]

    seqs = [[cls] + ids(i - 1) + [sep] + ids(i) + [sep] + ids(i + 1) + [sep] for i in idxs]
    return seqs, pad


def pad_batch(seqs, pad):
    import torch
    m = max(len(s) for s in seqs)
    x = torch.full((len(seqs), m), pad, dtype=torch.long)
    a = torch.zeros((len(seqs), m), dtype=torch.long)
    for i, s in enumerate(seqs):
        x[i, :len(s)] = torch.tensor(s)
        a[i, :len(s)] = 1
    return x, a


class LineTagger:
    def __init__(self, model, tok, device, use_layout: bool = True):
        self.model, self.tok, self.device = model, tok, device
        self.use_layout = use_layout   # a text-only model must never see layout features it was not trained on

    @classmethod
    def load(cls, path: str | Path, device: str | None = None):
        import torch
        from transformers import AutoTokenizer
        path = Path(path)
        cfg = json.loads((path / "config.json").read_text())
        dev = device or ("cuda" if torch.cuda.is_available() else "cpu")
        model = _build_model(cfg["model"], pretrained=False)   # model.pt replaces every weight
        model.load_state_dict(torch.load(path / "model.pt", map_location="cpu"))
        return cls(model.to(dev).eval(), AutoTokenizer.from_pretrained(cfg["model"]), dev, cfg.get("layout", True))

    def predict(self, doc, nlines: list[str], hits) -> list[dict]:
        import torch
        bboxes = [l.bbox for l in doc.lines] if doc.has_layout and self.use_layout else None
        width = doc.lines[0].page_width if doc.has_layout else None
        feats = line_features(nlines, hits, bboxes, width, doc.lang)
        seqs, pad = encode_triplets(self.tok, nlines)
        out = []
        with torch.no_grad():
            for b in range(0, len(seqs), 64):
                x, a = pad_batch(seqs[b:b + 64], pad)
                f = torch.tensor(feats[b:b + 64])
                p = torch.softmax(self.model(x.to(self.device), a.to(self.device), f.to(self.device)), -1).cpu().numpy()
                out += [dict(zip(LABELS, row.tolist())) for row in p]
        return out
