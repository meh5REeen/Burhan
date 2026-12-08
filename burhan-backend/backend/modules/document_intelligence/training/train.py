"""
Fine-tune urd_naw with lstmtraining, evaluate, export.

    python -m backend.modules.document_intelligence.training.train baseline
    python -m backend.modules.document_intelligence.training.train train --iterations 6000
    python -m backend.modules.document_intelligence.training.train export
    python -m backend.modules.document_intelligence.training.train eval --model <checkpoint or .traineddata>

Fine-tuning starts from urd_naw's network (--continue_from) and maps its
output layer onto the extended character set of the starter traineddata
(--old_traineddata), so the 9 new characters are learned while everything
the model already knows is kept.

The exported model goes to data/document_intelligence/tessdata/urd_legal.traineddata;
the pipeline uses it when OCR_URDU_MODEL=urd_legal (default stays urd_naw until
the new model is measured better on real pages).
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
TRAIN_DIR = ROOT / "data" / "document_intelligence" / "training"
BASE = TRAIN_DIR / "base"
STARTER = TRAIN_DIR / "starter" / "urd_legal.traineddata"
CKPT_DIR = TRAIN_DIR / "checkpoints"
TESSDATA = ROOT / "data" / "document_intelligence" / "tessdata"
TESS_DIR = Path(r"C:\Program Files\Tesseract-OCR")


def _run(cmd: list[str], log: Path | None = None) -> str:
    print(">", " ".join(str(c) for c in cmd), flush=True)
    proc = subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace")
    out = []
    fh = log.open("a", encoding="utf-8") if log else None
    for line in proc.stdout:
        out.append(line)
        if fh:
            fh.write(line)
            fh.flush()
        # progress lines from lstmtraining
        if "At iteration" in line or "Eval Char error" in line or "New best" in line or "ERROR" in line.upper():
            print("  " + line.rstrip(), flush=True)
    proc.wait()
    if fh:
        fh.close()
    if proc.returncode != 0:
        raise RuntimeError(f"command failed ({proc.returncode}): {''.join(out[-20:])}")
    return "".join(out)


def baseline() -> None:
    """Score the untouched urd_naw on the generated eval lines."""
    evaluate(BASE / "urd_naw.traineddata")


def train(iterations: int, learning_rate: float | None) -> None:
    CKPT_DIR.mkdir(parents=True, exist_ok=True)
    checkpoint = CKPT_DIR / "urd_legal_checkpoint"
    start = checkpoint if checkpoint.exists() else BASE / "urd_naw.lstm"
    cmd = [TESS_DIR / "lstmtraining.exe",
           "--continue_from", start,
           "--traineddata", STARTER,
           "--model_output", CKPT_DIR / "urd_legal",
           "--train_listfile", TRAIN_DIR / "list.train",
           "--eval_listfile", TRAIN_DIR / "list.eval",
           "--max_iterations", str(iterations),
           "--target_error_rate", "0.005",
           "--debug_interval", "0"]
    if start == BASE / "urd_naw.lstm":
        cmd += ["--old_traineddata", BASE / "urd_naw.traineddata"]
    if learning_rate:
        cmd += ["--learning_rate", str(learning_rate)]
    _run(cmd, log=CKPT_DIR / "train.log")


def export(checkpoint: Path | None = None) -> Path:
    checkpoint = checkpoint or (CKPT_DIR / "urd_legal_checkpoint")
    TESSDATA.mkdir(parents=True, exist_ok=True)
    out = TESSDATA / "urd_legal.traineddata"
    _run([TESS_DIR / "lstmtraining.exe", "--stop_training", "--continue_from", checkpoint,
          "--traineddata", STARTER, "--model_output", out])
    for lang in ("eng", "osd", "urd_naw"):  # the pipeline needs these next to it
        src = TESS_DIR / "tessdata" / f"{lang}.traineddata"
        if src.exists() and not (TESSDATA / src.name).exists():
            shutil.copy(src, TESSDATA / src.name)
    print(f"exported -> {out}")
    return out


def evaluate(model: Path) -> None:
    args = [TESS_DIR / "lstmeval.exe", "--model", model, "--eval_listfile", TRAIN_DIR / "list.eval"]
    if model.suffix != ".traineddata":
        args += ["--traineddata", STARTER]
    out = _run(args)
    m = (re.findall(r"BCER eval=([\d.]+), BWER eval=([\d.]+)", out)
         or re.findall(r"Char error rate=([\d.]+), Word error rate=([\d.]+)", out))
    print(f"eval lines: char error {m[-1][0]}%, word error {m[-1][1]}%" if m else out[-800:])


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("baseline")
    t = sub.add_parser("train")
    t.add_argument("--iterations", type=int, default=6000)
    t.add_argument("--learning-rate", type=float, default=None)
    e = sub.add_parser("export")
    e.add_argument("--checkpoint", type=Path, default=None)
    v = sub.add_parser("eval")
    v.add_argument("--model", type=Path, required=True)
    a = ap.parse_args()
    if a.cmd == "baseline":
        baseline()
    elif a.cmd == "train":
        train(a.iterations, a.learning_rate)
    elif a.cmd == "export":
        export(a.checkpoint)
    else:
        evaluate(a.model)
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
