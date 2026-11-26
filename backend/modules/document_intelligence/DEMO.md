# OCR Module: Demo Guide

## Start the demo

Requires Tesseract 5 with the `eng` and `urd_naw` language data
(`C:\Program Files\Tesseract-OCR`, or set `TESSERACT_CMD`). No GPU is needed
for the default engine.

```powershell
cd D:\burhan\burhan-backend
$env:PYTHONIOENCODING="utf-8"
& "D:\Cyber Job Prep\.venv\Scripts\python.exe" -W ignore -m backend.modules.document_intelligence.demo_server
```

Then open:
- http://127.0.0.1:8000: upload page (drag & drop a document)
- http://127.0.0.1:8000/docs: Swagger API docs (`POST /api/v1/documents/extract`)
- http://127.0.0.1:8000/api/v1/documents/health: engine status

CLI: `python -m backend.modules.document_intelligence.demo file.pdf [--engine tesseract|qaari|gemini]`

## How it works

```
file -> PDF page with a real text layer? -- yes --> PyMuPDF text (instant, exact)
                                         \-- no (scan / legacy-font Urdu PDF) --> render 200 DPI
     -> LINE SEGMENTATION (ocr/layout.py)
          adaptive binarisation -> remove underlines/borders/table rules
          -> measure text size from the page (all thresholds relative)
          -> deskew -> set aside logos/signatures/stamps
          -> find line bands from letter bodies -> split merged lines at valleys
          -> assign every ink shape (each dot / nuqta) to exactly one line
          -> crop each line with ONLY its own ink
     -> LINE READING (ocr/tesseract_engine.py)
          English line : Tesseract eng
          Urdu line    : Tesseract urd_naw at 16 settings, keep the most confident reading
          Mixed line   : Latin words from eng + Urdu words from urd_naw, merged in RTL order
     -> clean-up: bracket direction, Urdu Unicode normalisation, drop logo/signature marks,
        flag low-confidence lines
DOCX -> read directly from the document XML
```

Optional engines: `qaari` (local vision-language model, GPU) and `gemini`
(cloud, opt-in switch on the page; page images are sent to Google).

## Measured quality

**Line segmentation** (12 synthetic pages, 290 lines, pixel-exact ground truth;
tight line spacing, tilt, low resolution, blur/JPEG, uneven lighting, borders):
0 merged, 0 split, 0 missed lines; at least 98.9% of each crop's ink belongs to its own line.

**Text** (character error rate, punctuation and spacing ignored; Urdu model = our
fine-tuned `urd_legal`, see training/):

| Page | This pipeline | Plain Tesseract | Previous (Qaari) |
|---|---|---|---|
| English page (scanned) | **0.1%** | 0.1% | 65.6% |
| Urdu: typed contract (image, Jameel Noori) | **3.5%** | 47.0% | 26.6% |
| Urdu: SMEDA intro (legacy-font PDF) | **6.5%** | 63.5% | 27.2% |
| Urdu: SMEDA rent notice | **7.0%** | | |
| Urdu: SMEDA template with blanks | **12.5%** | | |
| Urdu: university notice (low-res scan) | **11.8%** | 73.2% | 44.2% |
| Urdu: blind test page (never used for tuning) | **10.0%** | | |

Re-measure: `python -m backend.modules.document_intelligence.tests.compare_ocr_engines --engines pipeline tesseract`

## Known limitations

- Urdu is good but not near-perfect (3.5-12.5% CER depending on the document); digits
  are now mostly right, `%` and a few letter confusions remain.
- Word spacing in Urdu output often differs from the original (words joined or split).
- The fine-tuned model is committed at `models/tessdata/urd_legal.traineddata`. At start-up
  the reader assembles its runtime folder (`data/document_intelligence/tessdata/`) from that
  file plus `eng` from the local Tesseract install; if that fails it falls back to `urd_naw`.
- Tables are read line by line; cell structure is not preserved.
- Handwriting is not supported.
