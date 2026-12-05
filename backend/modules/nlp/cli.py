"""CLI: burhan-nlp run <ocr.json> -o out.json   (or `segment`, then `ner`, to run the two stages separately)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .model_files import is_lfs_pointer

DEFAULT_MODELS = Path(__file__).resolve().parent / "artifacts"
# which trained models each command needs
NEEDS = {"run": ("line_tagger", "ner"), "segment": ("line_tagger",), "ner": ("ner",)}
HELP = {"run": "both stages: OCR JSON -> full result",
        "segment": "STAGE 1: OCR JSON -> clauses JSON",
        "ner": "STAGE 2: clauses JSON (from `segment`) -> entities/relations/slots/obligations"}


def validate(result: dict) -> None:
    import jsonschema
    schema = json.loads((Path(__file__).resolve().parent / "schema" / "output.schema.json").read_text("utf-8"))
    jsonschema.validate(result, schema)


def missing_models(models_dir: Path, cmd: str) -> list[Path]:
    paths = [models_dir / name / f for name in NEEDS[cmd] for f in ("model.pt", "config.json")]
    return [p for p in paths if not p.is_file() or is_lfs_pointer(p)]   # an LFS pointer counts as missing


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="burhan-nlp")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, text in HELP.items():
        p = sub.add_parser(name, help=text)
        p.add_argument("input")
        p.add_argument("-o", "--output")
        p.add_argument("--models-dir", help="folder holding line_tagger/ and ner/ (default: artifacts/)")
        p.add_argument("--rules-only", action="store_true",
                       help="run WITHOUT the trained models (rules and regex only; much less accurate)")
        p.add_argument("--sat-model", default="none",
                       help="optional: split very long clauses with a wtpsplit SaT model, e.g. sat-3l-sm "
                            "(default: no extra splitting)")
        if name == "run":
            p.add_argument("--no-validate", action="store_true")
    a = ap.parse_args(argv)

    models_dir = Path(a.models_dir) if a.models_dir else DEFAULT_MODELS
    if not a.rules_only:
        missing = missing_models(models_dir, a.cmd)
        if missing:   # never fall back silently: the user would think the trained models ran
            print("error: trained model files are missing:\n  " + "\n  ".join(map(str, missing))
                  + "\nThe model.pt files are Git LFS objects (a ~130 byte file is only a pointer): run `git lfs pull`."
                  "\nSee docs/nlp/README.md. (--rules-only runs without the trained models.)", file=sys.stderr)
            return 2

    from .adapters import ocr_adapter
    from .pipeline import Pipeline
    sat = None if a.sat_model == "none" else a.sat_model
    if sat:
        try:
            import wtpsplit  # noqa: F401
        except ImportError:
            print("warning: wtpsplit is not installed, using the punctuation splitter", file=sys.stderr)
    # each stage loads only the model it needs
    segmenter = "rules" if a.rules_only or "line_tagger" not in NEEDS[a.cmd] else "auto"
    ner = "regex" if a.rules_only or "ner" not in NEEDS[a.cmd] else "auto"
    pipe = Pipeline(models_dir=models_dir, use_sat_model=sat, segmenter_mode=segmenter, ner_mode=ner)
    if a.cmd == "segment":
        res = pipe.segment(ocr_adapter.load(a.input))
    elif a.cmd == "ner":
        res = pipe.extract(json.loads(Path(a.input).read_text("utf-8")))
    else:
        res = pipe.process_file(a.input)
        if not a.no_validate:
            validate(res)
    txt = json.dumps(res, ensure_ascii=False, indent=2)
    if a.output:
        Path(a.output).parent.mkdir(parents=True, exist_ok=True)
        Path(a.output).write_text(txt, encoding="utf-8")
    else:
        sys.stdout.buffer.write(txt.encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
