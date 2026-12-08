"""
Line reader built on Tesseract (local, CPU, cannot invent text).

Measured on identical line crops from ocr/layout.py
(tests/compare_line_readers.py and the experiments behind it):

  English lines   Tesseract `eng`                                   CER  0.2%
  Urdu lines      Tesseract `urd_naw` (Nastaliq fine-tune), run at
                  8 text sizes x 2 page-segmentation modes; per line
                  the reading with the highest mean word confidence  CER 10-18%
                  (best single fixed setting: 18-20%; Qaari: 46-53% raw)

Why an ensemble: Tesseract is very sensitive to text size -- the same page
swings from 18% to 77% CER between sizes, and the best size differs per
line. Its own word confidences pick the good reading reliably, so no
per-document tuning is needed. (Mixing in the standard `urd` model made it
worse: confidences are not comparable across models.)

Routing per line (no neural model needed):
  english  every word read confidently by `eng`, Latin script
  mixed    an Urdu line containing confidently-read Latin words
           (e.g. "(PURPOSE OF THE DOCUMENT) دستاویز کا مقصد"): Latin words
           from `eng`, the rest from `urd_naw`, merged by position
  urdu     everything else

Requires the Tesseract program with `eng` and `urd_naw` traineddata.
    env TESSERACT_CMD  (default: C:\\Program Files\\Tesseract-OCR\\tesseract.exe or `tesseract` on PATH)
"""

from __future__ import annotations

import csv
import io
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

URDU_SIZES = (22, 26, 30, 34, 40, 46, 52, 60)   # target letter-body height (px)
URDU_PSMS = (7, 13)                             # single line / raw line
ENGLISH_SIZE, ENGLISH_PSM = 30, 7
PAD = 16

_LATIN = re.compile(r"[A-Za-z]")
_ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
_LATIN_WORD = re.compile(r"^[(\[\"']?[A-Za-z][A-Za-z0-9.&\-'/]*[)\].,:;\"']*$")
# Tesseract's right-to-left output mirrors brackets: "(انتظامی بلاک)" comes back
# as ")انتظامی بلاک(" -- consistently, on every Urdu line we measured.
_UNMIRROR = str.maketrans("()[]{}<>", ")(][}{><")


@dataclass
class Word:
    text: str
    conf: float
    x0: float  # in original crop coordinates
    x1: float
    ltr: bool = False


@dataclass
class LineReading:
    text: str
    confidence: float        # mean word confidence 0-100 (-1: nothing read)
    script: str              # "urdu" | "english" | "mixed"
    setting: str             # which size/psm/model produced it
    words: list[Word] = field(default_factory=list, repr=False)


def find_tesseract() -> str | None:
    cmd = os.environ.get("TESSERACT_CMD")
    if cmd and Path(cmd).exists():
        return cmd
    default = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if default.exists():
        return str(default)
    return shutil.which("tesseract")


def _mean(words: list[Word]) -> float:
    return sum(w.conf for w in words) / len(words) if words else -1.0


def _compose_bidi(words: list[Word]) -> str:
    """Right-to-left by position; runs of LTR words (English/numbers) stay left-to-right."""
    words = sorted(words, key=lambda w: -(w.x0 + w.x1) / 2)
    out, run = [], []
    for w in words:
        if w.ltr:
            run.append(w)
            continue
        if run:
            out.extend(reversed(run))
            run = []
        out.append(w)
    out.extend(reversed(run))
    return " ".join(w.text for w in out)


PROJECT_TESSDATA = Path(__file__).resolve().parents[4] / "data" / "document_intelligence" / "tessdata"
REPO_MODELS = Path(__file__).resolve().parents[1] / "models" / "tessdata"   # committed models
FINE_TUNED_MODEL = "urd_legal"
LANGUAGES = ("auto", "english", "urdu")


def _prepare_project_tessdata(cmd: str) -> bool:
    """
    Tesseract reads every language from ONE folder, so the runtime folder
    (git-ignored data/.../tessdata) is assembled from the fine-tuned model
    committed in the repo plus `eng` from the local Tesseract install.
    Returns True if the folder is ready with the fine-tuned model.
    """
    repo_model = REPO_MODELS / f"{FINE_TUNED_MODEL}.traineddata"
    if not repo_model.exists():
        return (PROJECT_TESSDATA / f"{FINE_TUNED_MODEL}.traineddata").exists() and \
            (PROJECT_TESSDATA / "eng.traineddata").exists()
    PROJECT_TESSDATA.mkdir(parents=True, exist_ok=True)
    target = PROJECT_TESSDATA / repo_model.name
    if not target.exists() or target.stat().st_size != repo_model.stat().st_size \
            or target.stat().st_mtime < repo_model.stat().st_mtime:
        shutil.copy2(repo_model, target)
    eng = PROJECT_TESSDATA / "eng.traineddata"
    if not eng.exists():
        src = next((d / "eng.traineddata" for d in system_tessdata_dirs(cmd) if (d / "eng.traineddata").exists()), None)
        if src is None:
            return False
        shutil.copy2(src, eng)
    return True


_LANG_DIR = re.compile(r'"([^"]+)"')


def system_tessdata_dirs(cmd: str) -> list[Path]:
    """Folders where this Tesseract install may keep its own language files, most likely first.
    Windows puts them next to the program; Linux packages use /usr/share/tesseract-ocr/<version>/tessdata,
    which Tesseract itself reports in the first line of `--list-langs`."""
    dirs: list[Path] = []
    try:
        out = subprocess.run([cmd, "--list-langs"], capture_output=True, text=True, encoding="utf-8", timeout=30)
        m = _LANG_DIR.search((out.stdout + out.stderr).splitlines()[0] if (out.stdout + out.stderr).strip() else "")
        if m:
            dirs.append(Path(m.group(1)))
    except (OSError, subprocess.SubprocessError):
        pass
    prefix = os.environ.get("TESSDATA_PREFIX")
    if prefix:
        dirs += [Path(prefix), Path(prefix) / "tessdata"]
    dirs.append(Path(cmd).resolve().parent / "tessdata")
    for base in (Path("/usr/share/tesseract-ocr"), Path("/usr/local/share/tesseract-ocr")):
        if base.is_dir():
            dirs += sorted(base.glob("*/tessdata"), reverse=True)
    dirs += [Path("/usr/share/tessdata"), Path("/usr/local/share/tessdata"), Path("/opt/homebrew/share/tessdata")]
    seen, out_dirs = set(), []
    for d in dirs:
        if str(d) not in seen:
            seen.add(str(d))
            out_dirs.append(d)
    return out_dirs


class TesseractLineReader:
    """
    urdu_model / tessdata_dir: which Urdu model to use and where to find it
    (env OCR_URDU_MODEL, OCR_TESSDATA_DIR).

    Default: the fine-tuned `urd_legal` model (training/, committed under
    models/tessdata/), else `urd_naw` from Tesseract's own tessdata.
    Measured (6 real Urdu pages, incl. one blind page): average CER 8.6% vs 10.9%
    for urd_naw; biggest gain on Jameel-Noori-typed contracts with numbers
    (9.7% -> 3.5%); tie on the blind page.
    """

    def __init__(self, cmd: str | None = None, workers: int | None = None,
                 urdu_model: str | None = None, tessdata_dir: str | None = None):
        self.cmd = cmd or find_tesseract()
        if not self.cmd:
            raise RuntimeError("Tesseract not found. Install it or set TESSERACT_CMD.")
        # Several Tesseract processes run at once (one per size/mode of the Urdu ensemble). Left alone, each also
        # starts a thread per core, so 4 processes fight over the CPU. OCR_TESSERACT_THREADS caps the threads of each
        # process (OMP_THREAD_LIMIT; empty = Tesseract's own choice); OCR_TESSERACT_WORKERS sets how many processes.
        # Neither changes what is read: the same lines come out, only the scheduling differs.
        env_workers = os.environ.get("OCR_TESSERACT_WORKERS", "").strip()
        self.workers = workers or (int(env_workers) if env_workers else max(2, min(8, (os.cpu_count() or 4) // 2)))
        self.threads = os.environ.get("OCR_TESSERACT_THREADS", "1").strip()
        urdu_model = urdu_model or os.environ.get("OCR_URDU_MODEL")
        tessdata_dir = tessdata_dir or os.environ.get("OCR_TESSDATA_DIR")
        if not urdu_model:
            if not tessdata_dir and _prepare_project_tessdata(self.cmd):
                urdu_model, tessdata_dir = FINE_TUNED_MODEL, str(PROJECT_TESSDATA)
            else:
                urdu_model = "urd_naw"
        self.urdu_model = urdu_model
        self.tessdata_dir = tessdata_dir or None
        langs = self.available_languages()
        missing = [lg for lg in ("eng", self.urdu_model) if lg not in langs]
        if missing:
            raise RuntimeError(f"Tesseract language data missing: {missing} (have: {sorted(langs)})")

    def _base_cmd(self) -> list[str]:
        return [self.cmd] + (["--tessdata-dir", self.tessdata_dir] if self.tessdata_dir else [])

    def _env(self) -> dict | None:
        return {**os.environ, "OMP_THREAD_LIMIT": self.threads} if self.threads else None

    def available_languages(self) -> set[str]:
        out = subprocess.run(self._base_cmd() + ["--list-langs"], capture_output=True, text=True, encoding="utf-8")
        return {ln.strip() for ln in (out.stdout + out.stderr).splitlines()[1:] if ln.strip()}

    # ------------------------------------------------------------- internals
    @staticmethod
    def _prep(img: Image.Image, text_h: float, target: float) -> tuple[Image.Image, float]:
        s = target / max(1.0, text_h)
        if abs(s - 1) > 0.03:
            img = img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.LANCZOS)
        else:
            s = 1.0
        out = Image.new("RGB", (img.width + 2 * PAD, img.height + 2 * PAD), "white")
        out.paste(img.convert("RGB"), (PAD, PAD))
        return out, s

    def _run(self, crops: list[Image.Image], text_h: float, lang: str, size: float, psm: int) -> list[list[Word]]:
        """One Tesseract process for all crops at one setting; words per crop (crop coordinates)."""
        if not crops:
            return []
        prepped = [self._prep(c, text_h, size) for c in crops]
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for k, (im, _) in enumerate(prepped):
                p = Path(tmp) / f"l{k:04d}.png"
                im.save(p)
                paths.append(str(p))
            lst = Path(tmp) / "list.txt"
            lst.write_text("\n".join(paths), encoding="utf-8", newline="\n")  # LF: Tesseract splits on \n
            # Tesseract very occasionally crashes on a batch that succeeds when re-run
            # (seen once in a 32-page run, not reproducible), so try once more before failing.
            for _attempt in range(2):
                proc = subprocess.run(self._base_cmd() + [str(lst), "stdout", "-l", lang, "--psm", str(psm),
                                       # setting, not the "tsv" config name: config files are looked up in
                                       # the tessdata folder, and a project tessdata folder has no configs/
                                       "-c", "tessedit_create_tsv=1"],
                                      capture_output=True, text=True, encoding="utf-8", env=self._env())
                if proc.returncode == 0:
                    break
        if proc.returncode != 0:
            err = "\n".join(l for l in proc.stderr.splitlines() if not l.startswith("Page "))
            raise RuntimeError(f"tesseract failed (exit {proc.returncode}): {err.strip()[-500:]}")
        per: list[list[Word]] = [[] for _ in crops]
        for r in csv.DictReader(io.StringIO(proc.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
            if r.get("level") != "5" or not (r.get("text") or "").strip():
                continue
            k = int(r["page_num"]) - 1
            if not 0 <= k < len(per):
                continue
            s = prepped[k][1]
            x0 = (int(r["left"]) - PAD) / s
            per[k].append(Word(r["text"].strip(), float(r["conf"]), x0, x0 + int(r["width"]) / s))
        return per

    # ---------------------------------------------------------------- public
    def read_lines(self, crops: list[Image.Image], text_height: float,
                   language: str = "auto") -> list[LineReading]:
        """
        language: "auto"    route each line (English / Urdu / mixed) by confidence
                  "english" every line read with `eng` (no Urdu model)
                  "urdu"    every line read with the Urdu model; confidently read
                            English words inside Urdu lines are still kept
        """
        if language not in LANGUAGES:
            raise ValueError(f"language must be one of {LANGUAGES}, got {language!r}")
        n = len(crops)
        eng = self._run(crops, text_height, "eng", ENGLISH_SIZE, ENGLISH_PSM)
        if language == "english":
            return [LineReading(" ".join(w.text for w in words), _mean(words), "english",
                                f"eng/h{ENGLISH_SIZE}/psm{ENGLISH_PSM}", words) for words in eng]

        # 1) clearly English lines: confidently read, Latin script, and no
        #    "number" that is far too wide for its digits -- that is how the
        #    English model misreads an Urdu word ("4" spanning a whole word).
        #    (Justified text can give a couple of low-confidence words; allowed.)
        english = set()
        for k, words in enumerate(eng if language == "auto" else []):
            text = " ".join(w.text for w in words)
            latin = len(_LATIN.findall(text))
            letters = latin + len(_ARABIC.findall(text))
            low = sum(1 for w in words if w.conf < 50)
            too_wide = any(not _LATIN.search(w.text) and
                           (w.x1 - w.x0) / max(1, len(w.text)) > 1.5 * text_height for w in words)
            if (words and latin >= 2 and latin / max(1, letters) >= 0.9 and _mean(words) >= 80
                    and low <= 0.25 * len(words) and not too_wide):
                english.add(k)

        # 2) Urdu ensemble for the rest: 8 sizes x 2 modes, keep best mean confidence
        rest = [k for k in range(n) if k not in english]
        best: dict[int, tuple[float, list[Word], str]] = {k: (-1.0, [], "") for k in rest}
        if rest:
            sub = [crops[k] for k in rest]
            jobs = [(h, psm) for h in URDU_SIZES for psm in URDU_PSMS]

            def work(job):
                h, psm = job
                return job, self._run(sub, text_height, self.urdu_model, h, psm)

            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                for (h, psm), per in pool.map(work, jobs):
                    for j, k in enumerate(rest):
                        conf = _mean(per[j])
                        if conf > best[k][0]:
                            best[k] = (conf, per[j], f"{self.urdu_model}/h{h}/psm{psm}")
            for k in rest:
                for w in best[k][1]:
                    w.text = w.text.translate(_UNMIRROR)

        readings: list[LineReading] = []
        for k in range(n):
            if k in english:
                words = eng[k]
                readings.append(LineReading(" ".join(w.text for w in words), _mean(words), "english",
                                            f"eng/h{ENGLISH_SIZE}/psm{ENGLISH_PSM}", words))
                continue
            conf, uwords, setting = best[k]
            # 3) mixed line: splice confidently-read Latin words from `eng`
            latin_words = [w for w in eng[k] if _LATIN_WORD.match(w.text)
                           and len(_LATIN.findall(w.text)) >= 2 and w.conf >= 85]
            if latin_words:
                keep = [u for u in uwords if not any(
                    min(u.x1, e.x1) - max(u.x0, e.x0) > 0.4 * min(u.x1 - u.x0, e.x1 - e.x0) for e in latin_words)]
                merged = keep + [Word(e.text, e.conf, e.x0, e.x1, ltr=True) for e in latin_words]
                readings.append(LineReading(_compose_bidi(merged), _mean(merged), "mixed",
                                            setting + "+eng", merged))
            else:
                readings.append(LineReading(" ".join(w.text for w in uwords), conf, "urdu", setting, uwords))
        return readings
