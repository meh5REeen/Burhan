"""
Build the text-line corpus for fine-tuning.

Sources
  1. Urdu legal corpus (cheemasohail/Urdu-Legal_ner_corpora, first 20 MB):
     one token per line with an entity tag; tokens are re-joined into
     sentences and cut into realistic contract-line lengths.
  2. Number-dense lines generated from templates -- the patterns the base
     model gets wrong today: (1)  1.  50%  -/4,000  505 تا 510  1995-96
     2:30  CNICs, phone numbers, Latin abbreviations inside Urdu lines.

Held out: any line sharing a 4-word sequence with the evaluation references
(tests/fixtures + data/.../local_ground_truth.json) is dropped, so evaluation
pages never leak into training.

Output: data/document_intelligence/training/corpus/lines.txt
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
TRAIN_DIR = ROOT / "data" / "document_intelligence" / "training"
CORPUS_IN = TRAIN_DIR / "corpus" / "urdu_legal_head.txt"
OUT = TRAIN_DIR / "corpus" / "lines.txt"
EVAL_GT = [
    Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "ground_truth.json",
    ROOT / "data" / "document_intelligence" / "benchmark" / "local_ground_truth.json",
]

_ARABIC = re.compile(r"[؀-ۿ]")
_TAGGED = re.compile(r"^(?P<tok>.+?)\s+(?P<tag>[BIO](?:-[A-Z_]+)?)\s*$")


def legal_sentences(path: Path) -> list[list[str]]:
    """Re-join tagged tokens into sentences (split at ۔ / ؟ / : headings)."""
    sentences, cur = [], []
    with path.open(encoding="utf-8", errors="ignore") as fh:
        for raw in fh:
            raw = raw.strip()
            if not raw:
                if cur:
                    sentences.append(cur)
                    cur = []
                continue
            m = _TAGGED.match(raw)
            tok = (m.group("tok") if m else raw).strip()
            if not tok or "�" in tok:
                continue
            cur.append(tok)
            if tok.endswith(("۔", "؟")) or len(cur) > 60:
                sentences.append(cur)
                cur = []
    if cur:
        sentences.append(cur)
    return sentences


def to_lines(sentences: list[list[str]], rng: random.Random) -> list[str]:
    """Cut sentences into line-length chunks (6-16 words), like wrapped contract text."""
    lines = []
    for sent in sentences:
        words = " ".join(sent).split()
        i = 0
        while i < len(words):
            n = rng.randint(6, 16)
            chunk = words[i:i + n]
            i += n
            if len(chunk) >= 3 and _ARABIC.search(" ".join(chunk)):
                lines.append(" ".join(chunk))
    return lines


URDU_MONTHS = ["جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"]
NOUNS = ["کنال", "مرلہ", "ایکڑ", "روپے", "سال", "ماہ", "دن", "فیصد", "گز", "فٹ"]
LABELS = ["کھیوٹ نمبر", "کھتونی نمبر", "خسرہ نمبر", "پلاٹ نمبر", "مکان نمبر", "دفعہ", "شق", "مقدمہ نمبر",
          "چیک نمبر", "رجسٹری نمبر", "انتقال نمبر", "شناختی کارڈ نمبر", "فون نمبر", "گلی نمبر"]
FILLERS = ["یہ کہ", "فریق اول", "فریق دوئم", "فریقین", "کرایہ دار", "مالک مکان", "مبلغ", "بتاریخ", "بمطابق",
           "بذریعہ", "کے تحت", "کی رقم", "ادا کرے گا۔", "کے پاس ہے۔", "پر مشتمل ہے۔", "کے حوالے سے", "مورخہ",
           "سے لے کر", "تک", "اور", "میں سے", "کی بابت", "واجب الادا", "ہوگی۔", "کرینگے۔"]
LATIN = ["N.T.N", "P.E.C", "C-6", "CNIC", "PKR", "Rs.", "(Repair & Maintenance)", "(Landlord)", "(Tenant)",
         "(HBL)", "(Contract Act)", "LDA", "WAPDA", "FBR", "(Pvt) Ltd.", "Plot No.", "E-1", "ATT-006/2024"]


def number_lines(rng: random.Random, n: int) -> list[str]:
    def num():
        kind = rng.random()
        if kind < 0.18:
            return str(rng.randint(1, 99))
        if kind < 0.32:
            return str(rng.randint(100, 9999))
        if kind < 0.40:
            return f"{rng.randint(1, 999):,}".replace(",", ",") + f",{rng.randint(0, 999):03d}"
        if kind < 0.48:
            return f"{rng.randint(1, 99)}%"
        if kind < 0.55:
            return f"-/{rng.randint(1, 999)},{rng.randint(0, 999):03d}"
        if kind < 0.62:
            return f"{rng.randint(1, 999)} تا {rng.randint(1000, 1999)}"
        if kind < 0.68:
            y = rng.randint(1950, 2030)
            return f"{y}-{str(y + 1)[2:]}"
        if kind < 0.74:
            return f"{rng.randint(1, 12)}:{rng.choice(['00', '15', '30', '45'])}"
        if kind < 0.80:
            return f"{rng.randint(10000, 99999)}-{rng.randint(1000000, 9999999)}-{rng.randint(0, 9)}"
        if kind < 0.85:
            return f"0{rng.randint(21, 99)}-{rng.randint(1000000, 99999999)}"
        if kind < 0.92:
            return f"{rng.randint(1, 28)} {rng.choice(URDU_MONTHS)}، {rng.randint(1990, 2030)}"
        return f"({rng.randint(1, 20)})"

    out = []
    for _ in range(n):
        parts = []
        if rng.random() < 0.35:
            parts.append(rng.choice([f"{rng.randint(1, 30)}.", f"({rng.randint(1, 12)})"]))
        for _ in range(rng.randint(3, 6)):
            r = rng.random()
            if r < 0.30:
                parts.append(rng.choice(LABELS) + " " + num())
            elif r < 0.45:
                parts.append(num() + " " + rng.choice(NOUNS))
            elif r < 0.55:
                parts.append(rng.choice(LATIN))
            else:
                parts.append(rng.choice(FILLERS))
        out.append(" ".join(parts))
    return out


INSTRUCTIONS = ["(تاریخ درج کریں)", "(رقم لکھیں)", "(ولدیت)", "(شناختی کارڈ نمبر)", "(مکمل پتہ)",
                "(کمپنی کا نام)", "(جائیداد کی تفصیل)", "(مدت درج کریں)", "(شہر)", "(دستخط)",
                "(گواہ نمبر 1)", "(تفصیل درج کریں)", "(فون نمبر)", "(بینک کا نام)", "(عہدہ درج کریں)"]
SHORT = ["یا", "اور", "نیز", "بنام", "منجانب", "گواہان", "دستخط", "تصدیق", "مورخہ", "بحق", "بمقابلہ",
         "شق اول", "شق دوم", "نوٹ", "ضمیمہ", "تاریخ", "مقام", "فریق اول", "فریق دوم", "گواہ", "شکریہ", "منظور"]


def template_lines(rng: random.Random, legal: list[str], n: int) -> list[str]:
    """
    Fill-in-the-blank template lines: dotted leaders / underscores next to text
    and bracketed instructions -- ubiquitous in Pakistani contract templates,
    absent from the legal corpus. Generic vocabulary (not copied from the
    evaluation pages).
    """
    out = []
    for _ in range(n):
        words = rng.choice(legal).split()
        parts = []
        for w in words[: rng.randint(3, 9)]:
            parts.append(w)
            r = rng.random()
            if r < 0.22:
                parts.append("." * rng.randint(5, 22))
            elif r < 0.30:
                parts.append("_" * rng.randint(5, 16))
            elif r < 0.45:
                parts.append(rng.choice(INSTRUCTIONS))
        out.append(" ".join(parts))
    return out


def short_lines(rng: random.Random, legal: list[str], n: int) -> list[str]:
    """One- and two-word lines (connectives, headings, labels) -- every corpus line had >= 3 words."""
    out = []
    for _ in range(n):
        if rng.random() < 0.6:
            out.append(rng.choice(SHORT))
        else:
            w = rng.choice(legal).split()
            k = rng.randint(1, 2)
            i = rng.randint(0, max(0, len(w) - k))
            out.append(" ".join(w[i:i + k]))
    return out


def eval_ngrams(n: int = 4) -> set[tuple[str, ...]]:
    grams = set()
    for p in EVAL_GT:
        if not p.exists():
            continue
        for case in json.loads(p.read_text(encoding="utf-8")):
            words = case.get("text", "").split()
            grams.update(tuple(words[i:i + n]) for i in range(len(words) - n + 1))
    return grams


def build_extra(n_template: int = 4000, n_short: int = 2000, seed: int = 23) -> int:
    """Run-3 additions: template (fill-in) lines + short lines -> corpus/lines_extra.txt."""
    rng = random.Random(seed)
    legal = to_lines(legal_sentences(CORPUS_IN), rng)
    held = eval_ngrams()
    def leaks(line: str) -> bool:
        w = line.split()
        return any(tuple(w[i:i + 4]) in held for i in range(len(w) - 3))
    extra = [l for l in template_lines(rng, legal, n_template) + short_lines(rng, legal, n_short) if not leaks(l)]
    rng.shuffle(extra)
    out = OUT.with_name("lines_extra.txt")
    out.write_text("\n".join(extra) + "\n", encoding="utf-8")
    print(f"extra lines: {len(extra)} -> {out}")
    return 0


def main(n_number_lines: int = 12000, seed: int = 7) -> int:
    rng = random.Random(seed)
    sentences = legal_sentences(CORPUS_IN)
    lines = to_lines(sentences, rng)
    lines = list(dict.fromkeys(lines))  # dedupe, keep order
    print(f"legal corpus: {len(sentences)} sentences -> {len(lines)} unique lines")
    nums = number_lines(rng, n_number_lines)
    print(f"number-dense lines: {len(nums)}")

    held = eval_ngrams()
    def leaks(line: str) -> bool:
        w = line.split()
        return any(tuple(w[i:i + 4]) in held for i in range(len(w) - 3))
    all_lines = [l for l in lines + nums if not leaks(l)]
    print(f"dropped {len(lines) + len(nums) - len(all_lines)} lines overlapping evaluation text")

    rng.shuffle(all_lines)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(all_lines) + "\n", encoding="utf-8")
    chars = sorted(set("".join(all_lines)))
    print(f"wrote {len(all_lines)} lines, {len(chars)} distinct characters -> {OUT}")
    return 0


if __name__ == "__main__":
    import sys
    raise SystemExit(build_extra() if "--extra" in sys.argv else main())
