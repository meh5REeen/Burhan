"""Can search find text that sits in the LATE part of a long section (the part a 512-token embedding never saw)?

  python scripts/eval_long_sections.py --build        pick the test queries once and save them (data/long_section_eval.json)
  python scripts/eval_long_sections.py                run them in every mode and print the scores

How the test is made: for ~120 random long sections, take one sentence from AFTER the first ~500 tokens, 8-35 words, and use it as
the query. The right answer is the section it came from. A query copied word for word is the EASY case (it is not how a person
asks), so a high score here proves "the model can now see the late text", not "answers are good". The same saved queries are used
before and after a change, so the two runs are comparable.
"""
import argparse
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
from backend.database.postgresql import connect  # noqa: E402

SET = ROOT / "data" / "long_section_eval.json"
CUTOFF_TOKENS = 500


def build(n: int = 120) -> None:
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained("BAAI/bge-m3")
    cur = connect().cursor()
    cur.execute("""SELECT v.section_key, v.text_clean FROM section_versions v JOIN sections s USING (section_key)
                   WHERE v.is_current AND NOT s.quarantined AND v.text_clean IS NOT NULL AND length(v.text_clean) > 2200 ORDER BY v.section_key""")
    rows = cur.fetchall()
    rnd = random.Random(7)
    rnd.shuffle(rows)
    items = []
    for key, text in rows:
        enc = tok(text, return_offsets_mapping=True, add_special_tokens=False)
        if len(enc["input_ids"]) <= CUTOFF_TOKENS + 60:
            continue
        cut = enc["offset_mapping"][CUTOFF_TOKENS][0]
        late = text[cut:]
        sents = [s.strip() for s in re.split(r"(?<=[.;:])\s+|\n", late) if 8 <= len(s.split()) <= 35 and not re.fullmatch(r"[\d\W]+", s)]
        if not sents:
            continue
        items.append({"section_key": key, "q": rnd.choice(sents)})
        if len(items) >= n:
            break
    SET.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"saved {len(items)} queries to {SET}")


def run() -> None:
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.embed import Embedder
    from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import search
    items = json.loads(SET.read_text(encoding="utf-8"))
    conn, emb = connect(), Embedder()
    for mode in ("fts", "vector", "auto"):
        ranks = []
        for it in items:
            rows = search(conn, it["q"], emb, limit=10, mode=mode)
            ranks.append(next((i for i, r in enumerate(rows, 1) if r["section_key"] == it["section_key"]), None))
        n = len(ranks)
        print(f"{mode:7} r@1={sum(1 for r in ranks if r == 1)/n:.2f}  r@3={sum(1 for r in ranks if r and r <= 3)/n:.2f}  "
              f"r@10={sum(1 for r in ranks if r)/n:.2f}  mrr={sum(1/r for r in ranks if r)/n:.3f}   ({n} queries)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    a = ap.parse_args()
    build() if a.build else run()
