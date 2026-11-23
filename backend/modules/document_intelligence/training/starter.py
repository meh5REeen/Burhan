"""
Build the starter model description for fine-tuning: urd_naw's character set
extended with characters it lacks ('%' and a few Latin letters).

Normally `combine_lang_model` does this, but in the installed Tesseract build
(UB Mannheim 5.5.3) it crashes with STATUS_ENTRYPOINT_NOT_FOUND, as do
unicharset_extractor / set_unicharset_properties / text2image. Verified
facts that let us do it directly:
  - urd_naw's lstm-recoder is an identity map: 184 entries, each
    (self_normalized=1, length=1, code=index) -> 1660 bytes = 4 + 184*9.
  - lstm-unicharset is plain text: "<char> <props> <metrics> <script>
    <other_case> <direction> <mirror> <normed>\t# comment".
New characters copy the metrics of a similar existing character; their
classes start untrained and are learned during fine-tuning
(lstmtraining --old_traineddata maps the old output codes to the new ones).

Output: data/document_intelligence/training/starter/urd_legal.traineddata
"""

from __future__ import annotations

import shutil
import struct
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
TRAIN_DIR = ROOT / "data" / "document_intelligence" / "training"
BASE = TRAIN_DIR / "base"          # urd_naw.* unpacked with combine_tessdata -u
STARTER = TRAIN_DIR / "starter"
TESS_DIR = Path(r"C:\Program Files\Tesseract-OCR")
MODEL = "urd_legal"

# char -> (props bitmask, template char for metrics, script, direction, case partner)
# props: 1 alpha, 2 lower, 4 upper, 8 digit, 16 punct.
# direction (ICU UCharDirection): 0 L, 4 ET (European terminator), 10 ON.
NEW_CHARS = {
    "%": (16, "/", "Common", 4, None),
    "&": (16, "/", "Common", 10, None),
    "B": (5, "A", "Latin", 0, "b"),
    "J": (5, "A", "Latin", 0, "j"),
    "Q": (5, "A", "Latin", 0, "q"),
    "V": (5, "A", "Latin", 0, "v"),
    "X": (5, "A", "Latin", 0, "x"),
    "q": (3, "a", "Latin", 0, "Q"),
    "w": (3, "a", "Latin", 0, "W"),
}


def read_unicharset(path: Path) -> list[list[str]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    n = int(lines[0])
    return [ln.split("\t")[0].split(" ") for ln in lines[1:n + 1]]


def build(extra_chars: dict | None = None) -> Path:
    extra = dict(NEW_CHARS, **(extra_chars or {}))
    entries = read_unicharset(BASE / "urd_naw.lstm-unicharset")
    index = {e[0]: i for i, e in enumerate(entries)}
    to_add = [c for c in extra if c not in index]
    for c in to_add:
        index[c] = len(index)

    for c in to_add:
        props, template, script, direction, partner = extra[c]
        metrics = entries[index[template]][2]
        other = index.get(partner, index[c]) if partner else index[c]
        entries.append([c, str(props), metrics, script, str(other), str(direction), str(index[c]), c])
    # case partners of existing letters that now exist
    for c in to_add:
        partner = extra[c][4]
        if partner and partner in index and index[partner] < len(entries):
            e = entries[index[partner]]
            if e[4] == str(index[partner]):  # pointed to itself before
                e[4] = str(index[c])

    STARTER.mkdir(parents=True, exist_ok=True)
    uni = STARTER / f"{MODEL}.lstm-unicharset"
    body = "\n".join(" ".join(e) + f"\t# {e[0]}" for e in entries)
    uni.write_text(f"{len(entries)}\n{body}\n", encoding="utf-8")

    rec = bytearray(struct.pack("<i", len(entries)))
    for i in range(len(entries)):
        rec += struct.pack("<bii", 1, 1, i)
    (STARTER / f"{MODEL}.lstm-recoder").write_bytes(bytes(rec))
    shutil.copy(BASE / "urd_naw.version", STARTER / f"{MODEL}.version")
    # combine_tessdata refuses a traineddata without a network; the base model's
    # network is included (fine-tuning starts from it anyway via --continue_from).
    shutil.copy(BASE / "urd_naw.lstm", STARTER / f"{MODEL}.lstm")

    out = STARTER / f"{MODEL}.traineddata"
    out.unlink(missing_ok=True)
    proc = subprocess.run([str(TESS_DIR / "combine_tessdata.exe"), str(STARTER / f"{MODEL}.")],
                          capture_output=True, text=True)
    if not out.exists():
        raise RuntimeError(f"combine_tessdata failed: {proc.stdout}\n{proc.stderr}")
    print(f"starter: {len(entries)} characters (+{len(to_add)}: {''.join(to_add)}) -> {out}")
    return out


def charset() -> set[str]:
    """Characters the starter model can learn (for filtering training text)."""
    return {e[0] for e in read_unicharset(STARTER / f"{MODEL}.lstm-unicharset")}


if __name__ == "__main__":
    build()
