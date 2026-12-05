"""
Compare Urdu/English OCR engines on the same pages with the same scoring.

    python -m backend.modules.document_intelligence.tests.compare_ocr_engines
    python -m backend.modules.document_intelligence.tests.compare_ocr_engines --engines tesseract surya

Engines:
  pipeline   our full pipeline, default engine (layout.py + Tesseract line ensemble)
  qaari      our pipeline with the Qaari reader (needs GPU)
  tesseract  plain whole-page Tesseract CLI with urd_naw+eng (baseline, no segmentation)
             env TESSERACT_CMD (default: C:\\Program Files\\Tesseract-OCR\\tesseract.exe)
             env TESSDATA_DIR  (folder containing urd_naw.traineddata; optional)
  hybrid     our pipeline with the "surya" engine: Surya 2.5 text + Tesseract number repair
             env LLAMA_CPP_BINARY (llama-server.exe; started automatically if no server runs)
  surya      Surya OCR alone, run in its own Python env (it pins its own library versions)
             env SURYA_PYTHON  (path to that env's python.exe)

Cases:
  - repo fixtures:   tests/fixtures/ground_truth.json (SMEDA PDF pages)
  - local fixtures:  data/document_intelligence/benchmark/local_ground_truth.json
                     (git-ignored: private documents stay out of the repo)
"""

import argparse
import json
import os
import subprocess
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

from PIL import Image

from .benchmark_ocr import DEFAULT_SMEDA_DIR, FIXTURES, render_clip, score

ROOT = Path(__file__).resolve().parents[4]
LOCAL_DIR = ROOT / "data" / "document_intelligence" / "benchmark"
RENDER_DIR = LOCAL_DIR / "_rendered"
SURYA_RUNNER = Path(__file__).with_name("_surya_runner.py")


# ------------------------------------------------------------------- cases
def load_cases(smeda_dir: Path, dpi: int, include_blind: bool = False) -> list[dict]:
    """Materialise every case as a PNG + reference text (blind cases only on request)."""
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    cases = []
    for c in json.loads(FIXTURES.read_text(encoding="utf-8")):
        if c.get("blind") and not include_blind:
            continue
        pdf = smeda_dir / c["pdf"]
        if not pdf.exists():
            print(f"[skip] {c['id']}: {pdf} not found")
            continue
        image, pdf_text = render_clip(pdf, c["page"], c["clip_y"], dpi)
        png = RENDER_DIR / f"{c['id']}.png"
        image.save(png)
        cases.append({"id": c["id"], "png": png,
                      "ref": pdf_text if c.get("text_from_pdf") else c["text"]})

    local = LOCAL_DIR / "local_ground_truth.json"
    if local.exists():
        for c in json.loads(local.read_text(encoding="utf-8")):
            src = LOCAL_DIR / c["image"]
            png = RENDER_DIR / f"{c['id']}.png"
            Image.open(src).convert("RGB").save(png)
            cases.append({"id": c["id"], "png": png, "ref": c["text"]})
    return cases


def load_testset(split: str, langs: list[str], conditions: list[str]) -> list[dict]:
    """Cases from the SMEDA test set (build_testset.py). Only checked reference text is scored."""
    from .build_testset import MANIFEST, OUT
    if not MANIFEST.exists():
        raise SystemExit("No test set yet: run tests.build_testset first")
    cases, unchecked = [], 0
    for e in json.loads(MANIFEST.read_text(encoding="utf-8")):
        if (split != "all" and e["split"] != split) or e["lang"] not in langs or e["condition"] not in conditions:
            continue
        if not e["verified"]:
            unchecked += 1
            continue
        cases.append({"id": e["id"], "png": OUT / e["image"], "ref": e["text"],
                      "group": f"{e['lang']} / {e['condition']}"})
    if unchecked:
        print(f"[note] {unchecked} pages skipped: their reference text is not checked yet (label_tool.py)")
    return cases


# ----------------------------------------------------------------- engines
def run_pipeline(cases: list[dict], ocr_engine: str) -> dict[str, tuple[str, float]]:
    from ..services.ocr_pipeline import DocumentOCRPipeline
    pipeline = DocumentOCRPipeline()
    pipeline.warm_up(ocr_engine)
    out = {}
    for c in cases:
        t0 = time.time()
        text = pipeline.ocr_image(Image.open(c["png"]), ocr_engine=ocr_engine).text
        out[c["id"]] = (text, time.time() - t0)
    if pipeline._qaari is not None:
        pipeline._qaari.unload_model()
    if pipeline._surya is not None:
        pipeline._surya.close()
    return out


def run_tesseract(cases: list[dict], lang: str) -> dict[str, tuple[str, float]]:
    cmd = os.environ.get("TESSERACT_CMD", r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    extra = ["--tessdata-dir", os.environ["TESSDATA_DIR"]] if os.environ.get("TESSDATA_DIR") else []
    out = {}
    for c in cases:
        t0 = time.time()
        # psm 6 = single uniform block of text; good for contract pages
        proc = subprocess.run([cmd, str(c["png"]), "stdout", "-l", lang, "--psm", "6", *extra],
                              capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != 0:
            raise RuntimeError(f"tesseract failed: {proc.stderr.strip()[:300]}")
        out[c["id"]] = (proc.stdout.strip(), time.time() - t0)
    return out


def run_surya(cases: list[dict]) -> dict[str, tuple[str, float]]:
    python = os.environ.get("SURYA_PYTHON")
    if not python:
        raise RuntimeError("Set SURYA_PYTHON to the python.exe of the Surya environment")
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    proc = subprocess.run([python, str(SURYA_RUNNER), *[str(c["png"]) for c in cases]],
                          capture_output=True, text=True, encoding="utf-8", env=env)
    if proc.returncode != 0:
        raise RuntimeError(f"surya failed: {proc.stderr.strip()[-800:]}")
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    return {c["id"]: (result[str(c["png"])]["text"], result[str(c["png"])]["seconds"]) for c in cases}


VLM_RUNNER = Path(__file__).with_name("_vlm_runner.py")


def run_vlm(cases: list[dict], model: str, mode: str) -> dict[str, tuple[str, float]]:
    """
    Hugging Face VLM OCR (paddleocr-vl, qwen3-vl) in its own env (VLM_PYTHON).
    mode "page": the whole page image; mode "lines": our layout.py line crops,
    rows rebuilt like the pipeline does.
    """
    python = os.environ.get("VLM_PYTHON")
    if not python:
        raise RuntimeError("Set VLM_PYTHON to the python.exe of the VLM environment")
    # Persistent work folder (git-ignored): the runner saves after every image,
    # so a stopped run resumes where it left off.
    work = LOCAL_DIR / "vlm_runs" / f"{model}_{mode}"
    work.mkdir(parents=True, exist_ok=True)
    images, plan = [], {}
    for c in cases:
        if mode == "page":
            images.append(str(c["png"]))
            plan[c["id"]] = [(0, 0, str(c["png"]))]
        else:
            from ..ocr.layout import analyze_page
            lay = analyze_page(Image.open(c["png"]))
            entries = []
            for k, ln in enumerate(lay.lines):
                p = work / f"{c['id']}_{k:03d}.png"
                ln.image.save(p)
                images.append(str(p))
                entries.append((ln.row, ln.segment, str(p)))
            plan[c["id"]] = entries
    manifest, out_json = work / "manifest.json", work / "out.json"
    manifest.write_text(json.dumps({"images": images,
                                    "max_new_tokens": 2048 if mode == "page" else 256}),
                        encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", HF_HUB_OFFLINE="1")
    # runner's stderr goes straight to the console so progress is visible live
    proc = subprocess.run([python, str(VLM_RUNNER), model, str(manifest), str(out_json)], env=env)
    if proc.returncode != 0 or not out_json.exists():
        raise RuntimeError(f"{model} failed (exit {proc.returncode}); partial results kept in {out_json}")
    res = json.loads(out_json.read_text(encoding="utf-8"))
    out = {}
    for cid, entries in plan.items():
        rows: dict[int, list[tuple[int, str]]] = {}
        secs = 0.0
        for row, seg, p in entries:
            rows.setdefault(row, []).append((seg, res[p]["text"].replace("\n", " ")))
            secs += res[p]["seconds"]
        if mode == "page":
            text = res[entries[0][2]]["text"]
        else:
            text = "\n".join("    ".join(t for _, t in sorted(parts)) for _, parts in sorted(rows.items()))
        out[cid] = (text, secs)
    return out


# -------------------------------------------------------------------- main
def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Compare OCR engines")
    vlm_engines = [f"{m}_{mode}" for m in ("paddleocr-vl", "qwen3-vl") for mode in ("page", "lines")]
    ap.add_argument("--engines", nargs="+", default=["pipeline", "tesseract"],
                    choices=["pipeline", "hybrid", "qaari", "tesseract", "surya", *vlm_engines])
    ap.add_argument("--smeda-dir", type=Path, default=DEFAULT_SMEDA_DIR)
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--tess-lang", default="urd_naw+eng")
    ap.add_argument("--show", action="store_true", help="Print each engine's text")
    ap.add_argument("--include-blind", action="store_true",
                    help="Also score blind test pages (final report only; never for tuning)")
    ap.add_argument("--testset", action="store_true",
                    help="Use the SMEDA test set (build_testset.py) instead of the fixture pages")
    ap.add_argument("--split", default="test", choices=["test", "dev", "all"],
                    help="Test-set split (default: test = held out; tune only on dev)")
    ap.add_argument("--lang", nargs="+", default=["urdu", "english"], choices=["urdu", "english"])
    ap.add_argument("--condition", nargs="+", default=["clean", "scan", "photo"],
                    choices=["clean", "scan", "photo"])
    args = ap.parse_args()

    if args.testset:
        cases = load_testset(args.split, args.lang, args.condition)
    else:
        cases = load_cases(args.smeda_dir, args.dpi, include_blind=args.include_blind)
    print(f"{len(cases)} cases: {', '.join(c['id'] for c in cases)}")

    runners = {
        "tesseract": lambda: run_tesseract(cases, args.tess_lang),
        "surya": lambda: run_surya(cases),
        "pipeline": lambda: run_pipeline(cases, "tesseract"),
        "qaari": lambda: run_pipeline(cases, "qaari"),
        "hybrid": lambda: run_pipeline(cases, "surya"),
    }
    for eng in vlm_engines:
        model, mode = eng.rsplit("_", 1)
        runners[eng] = (lambda m=model, md=mode: run_vlm(cases, m, md))
    results: dict[str, dict] = {}
    for name in args.engines:
        print(f"\n### running {name} ...")
        try:
            results[name] = runners[name]()
        except Exception as e:  # keep going so one broken engine doesn't hide the others
            import traceback
            print(f"[FAIL] {name}: {type(e).__name__}: {e}")
            traceback.print_exc()

    rows, dump = [], {}
    for name, res in results.items():
        for c in cases:
            text, secs = res[c["id"]]
            s = score(c["ref"], text)
            rows.append((c["id"], name, s["cer"], s["wer"], secs))
            dump.setdefault(c["id"], {})[name] = {"text": text, **s, "seconds": round(secs, 1)}
            if args.show:
                print(f"\n--- {c['id']} / {name} (CER {s['cer']:.1%}) ---\n{text}")

    print("\n" + "=" * 78)
    print(f"{'case':34} {'engine':10} {'CER':>8} {'WER':>8} {'time':>8}")
    for cid, name, cer, wer, secs in rows:
        print(f"{cid:34} {name:10} {cer:>8.1%} {wer:>8.1%} {secs:>7.1f}s")

    groups: dict[tuple[str, str], list[tuple[float, float, float]]] = {}
    gmap = {c["id"]: c.get("group", "fixtures") for c in cases}
    for cid, name, cer, wer, secs in rows:
        groups.setdefault((gmap[cid], name), []).append((cer, wer, secs))
    print("\n" + "=" * 78)
    print(f"{'group (averages)':34} {'engine':10} {'CER':>8} {'WER':>8} {'s/page':>8} {'pages':>6}")
    for (g, name), v in sorted(groups.items()):
        n = len(v)
        print(f"{g:34} {name:10} {sum(x[0] for x in v)/n:>8.1%} {sum(x[1] for x in v)/n:>8.1%} "
              f"{sum(x[2] for x in v)/n:>7.1f}s {n:>6}")

    out = LOCAL_DIR / f"compare_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(dump, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nFull outputs: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
