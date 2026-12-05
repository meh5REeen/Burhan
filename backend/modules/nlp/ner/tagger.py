"""C2: XLM-R BIO NER tagger (linear head, optional CRF)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .regex_layer import Ent

TYPES = ["PERSON", "ORG", "LOCATION", "ROLE", "ITEM", "ID", "DATE", "MONEY", "DURATION", "PERCENT"]
BIO = ["O"] + [f"{p}-{t}" for t in TYPES for p in ("B", "I")]


def build_model(name: str, crf: bool = False, n_labels: int = len(BIO), pretrained: bool = True):
    """pretrained=True (training) starts from the public base weights. False builds the same network from its
    small config file only, for loading our own saved weights, which replace every value."""
    import torch
    from torch import nn
    from transformers import AutoConfig, AutoModel

    class NerModel(nn.Module):
        def __init__(self):
            super().__init__()
            self.enc = (AutoModel.from_pretrained(name) if pretrained
                        else AutoModel.from_config(AutoConfig.from_pretrained(name)))
            self.drop = nn.Dropout(0.1)
            self.head = nn.Linear(self.enc.config.hidden_size, n_labels)
            self.crf = None
            if crf:
                from torchcrf import CRF
                self.crf = CRF(n_labels, batch_first=True)

        def emissions(self, input_ids, attention_mask):
            return self.head(self.drop(self.enc(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state))

    return NerModel()


def word_pieces(tok, words: list[str], max_len: int = 256, stride: int = 32):
    """Tokenise pre-split words; yield windows (input_ids, word_index_per_subtoken[-1 for none/continuation])."""
    ids_per = [tok(w, add_special_tokens=False)["input_ids"] or [tok.unk_token_id] for w in words]
    flat, widx = [], []
    for i, ids in enumerate(ids_per):
        flat += ids
        widx += [i] + [-1] * (len(ids) - 1)
    room = max_len - 2
    wins, s = [], 0
    while True:
        e = min(len(flat), s + room)
        wins.append(([tok.cls_token_id] + flat[s:e] + [tok.sep_token_id], [-1] + widx[s:e] + [-1], s))
        if e >= len(flat):
            break
        s = e - stride
    return wins


class NerTagger:
    def __init__(self, model, tok, device, crf: bool):
        self.model, self.tok, self.device, self.crf = model, tok, device, crf

    @classmethod
    def load(cls, path: str | Path, device: str | None = None):
        import torch
        from transformers import AutoTokenizer
        path = Path(path)
        cfg = json.loads((path / "config.json").read_text())
        dev = device or ("cuda" if torch.cuda.is_available() else "cpu")
        model = build_model(cfg["model"], cfg.get("crf", False), pretrained=False)
        model.load_state_dict(torch.load(path / "model.pt", map_location="cpu"))
        return cls(model.to(dev).eval(), AutoTokenizer.from_pretrained(cfg["model"]), dev, cfg.get("crf", False))

    def predict_words(self, words: list[str]):
        """Return per-word (label, prob) lists."""
        import torch
        n = len(words)
        probs = [None] * n
        for ids, widx, off in word_pieces(self.tok, words):
            x = torch.tensor([ids], device=self.device)
            a = torch.ones_like(x)
            with torch.no_grad():
                em = self.model.emissions(x, a)
                sm = torch.softmax(em, -1)[0].cpu()
                pos = [j for j, w in enumerate(widx) if w >= 0]
                if self.crf:
                    dec = self.model.crf.decode(em[:, pos])[0]
                    path = dict(zip(pos, dec))
                else:
                    path = dict(zip(pos, sm.argmax(-1)[pos].tolist()))
            for j, w in enumerate(widx):
                if w >= 0 and probs[w] is None:
                    lab = path[j]
                    probs[w] = (BIO[lab], float(sm[j, lab]))
        return [p or ("O", 1.0) for p in probs]

    def predict(self, text: str) -> list[Ent]:
        words = [(m.group(0), m.start(), m.end()) for m in re.finditer(r"\S+", text)]
        if not words:
            return []
        preds = self.predict_words([w[0] for w in words])
        ents, cur = [], None
        for (w, s, e), (lab, p) in zip(words, preds):
            if lab == "O":
                cur = None
                continue
            pre, typ = lab.split("-", 1)
            if pre == "B" or cur is None or cur[0] != typ:
                cur = [typ, s, e, [p]]
                ents.append(cur)
            else:
                cur[2] = e
                cur[3].append(p)
        out = []
        for typ, s, e, ps in ents:
            frag = text[s:e].rstrip("،۔.,;:)")
            out.append(Ent(typ, s, s + len(frag), frag, None, source="model", conf=sum(ps) / len(ps)))
        return out
