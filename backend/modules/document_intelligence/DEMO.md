# OCR Module: Demo Guide

## Start the demo

Requires Tesseract 5 with the `eng` and `urd_naw` language data
(`C:\Program Files\Tesseract-OCR`, or set `TESSERACT_CMD`).

For the most accurate engine (`surya`, recommended for Urdu) also install
llama.cpp (any recent CUDA build of `llama-server`) and point `LLAMA_CPP_BINARY` at it.
The Surya weights (~2 GB, `datalab-to/surya-ocr-2.5-gguf`) download on first use.
Without it, the page offers only the Tesseract engine (CPU, no GPU needed).

```powershell
cd D:\burhan\burhan-backend
$env:PYTHONIOENCODING="utf-8"
$env:LLAMA_CPP_BINARY="D:\burhan\tools\llama.cpp\llama-server.exe"
& "D:\Cyber Job Prep\.venv\Scripts\python.exe" -W ignore -m backend.modules.document_intelligence.demo_server
```

Then open:
- http://127.0.0.1:8000: upload page (drag & drop a document)
- http://127.0.0.1:8000/docs: Swagger API docs (`POST /api/v1/documents/extract`)
- http://127.0.0.1:8000/api/v1/documents/health: engine status

CLI: `python -m backend.modules.document_intelligence.demo file.pdf [--engine tesseract|surya|qaari|gemini]`

## How it works

```
file -> PDF page with a real text layer? -- yes --> PyMuPDF text (instant, exact)
                                         \-- no (scan / legacy-font Urdu PDF) --> render 200 DPI
     -> engine "surya" (most accurate, local GPU):
          Tesseract pipeline (below) reads the page first. No Urdu on the page (or
          language = English)? -> keep that reading: same accuracy as Surya, ~3x faster.
          Otherwise:
          Surya 2.5 (ocr/surya_engine.py): reads the whole page -> the text
          the Tesseract reading is used ONLY to check numbers
          number repair (ocr/number_repair.py): Surya scrambles numbers inside
          right-to-left text (1995-96 -> 196-1995, 2:30 -> 30:20); numbers are paired by
          the words around them and Tesseract's version is used where Surya's shows that
          reordering pattern. Every correction is listed in the result.
     -> engine "tesseract" (fast, CPU only):
        LINE SEGMENTATION (ocr/layout.py)
          adaptive binarisation -> remove underlines/borders/table rules
          -> measure text size from the page (all thresholds relative)
          -> deskew -> set aside logos/signatures/stamps
          -> find line bands from letter bodies -> split merged lines at valleys
          -> assign every ink shape (each dot / nuqta) to exactly one line
          -> crop each line with ONLY its own ink
        LINE READING (ocr/tesseract_engine.py)
          English line : Tesseract eng
          Urdu line    : fine-tuned Tesseract urd_legal at 16 settings, keep the most confident
          Mixed line   : Latin words from eng + Urdu words from urd_legal, merged in RTL order
        clean-up: bracket direction, Urdu Unicode normalisation, drop logo/signature marks,
        flag low-confidence lines
DOCX -> read directly from the document XML
```

Optional engines: `qaari` (local vision-language model, GPU; measured worse) and `gemini`
(cloud, opt-in switch on the page; page images are sent to Google).

## Measured quality

**Line segmentation** (12 synthetic pages, 290 lines, pixel-exact ground truth;
tight line spacing, tilt, low resolution, blur/JPEG, uneven lighting, borders):
0 merged, 0 split, 0 missed lines; at least 98.9% of each crop's ink belongs to its own line.

**Text** (character error rate, punctuation and spacing ignored):

| Page | **Surya + Tesseract numbers** | Tesseract pipeline | PaddleOCR-VL | Qwen3-VL-2B |
|---|---|---|---|---|
| English page (scanned) | **0.1%** | 0.1% | 0.1% | 0.1% |
| Urdu: typed contract (image) | **0.3%** | 3.5% | 28.8% | 30.4% |
| Urdu: SMEDA intro (legacy-font PDF) | **3.6%** | 6.5% | 32.1% | 32.9% |
| Urdu: SMEDA rent notice | **0.2%** | 7.0% | 36.3% | 47.3% |
| Urdu: SMEDA template with blanks | **0.6%** | 12.5% | 33.6% | 72.3% |
| Urdu: university notice (low-res scan) | **5.7%** | 11.8% | 41.9% | 41.5% |
| Urdu: blind test page (never used for tuning) | **2.2%** | 10.0% | | |

Speed on an RTX 4050 laptop (6 GB): Surya engine 10-22 s per Urdu page (+~30 s once, to
start the server), English pages 3-4 s (read by Tesseract); Tesseract engine 3-6 s per page.

Re-measure: `python -m backend.modules.document_intelligence.tests.compare_ocr_engines --engines hybrid pipeline`

### SMEDA test set (larger, held-out)

Full contract pages from the SMEDA library, each also as a scan-like copy (tilt, lower
resolution, blur, noise, JPEG, uneven light). Split by document into `dev` (may be used
while tuning) and `test` (held out). Files live in `data/document_intelligence/testset/`
(git-ignored).

```powershell
python -m backend.modules.document_intelligence.tests.build_testset --drafts   # build + Urdu OCR drafts
python -m backend.modules.document_intelligence.tests.label_tool               # correct Urdu text: http://127.0.0.1:8012
python -m backend.modules.document_intelligence.tests.compare_ocr_engines --testset --engines hybrid pipeline
```

- English: 20 pages (15 test) with reference text from the PDF text layer.
- Urdu: 32 pages (18 test). SMEDA Urdu PDFs use old fonts, so reference text is an OCR
  draft that a person corrects in `label_tool`; only corrected pages are scored.
- Your own phone photos or scans of printed pages: save as `photos/<page id>__photo.jpg`
  and re-run `build_testset`; they reuse that page's reference text.

## Known limitations

- Surya engine: needs an NVIDIA GPU (~3 GB VRAM) and llama.cpp. On a low-resolution scan
  (the university notice) a few Urdu words are still misread (5.7% CER).
- Numbers are only corrected when Tesseract read the same number cleanly; the rules are
  conservative, so a Surya number error Tesseract also got wrong stays wrong.
- Tesseract engine: 3.5-12.5% CER on Urdu; word spacing often differs from the original.
- Tables are read as text (Surya keeps rows as `a | b`); cell layout is not preserved.
- Handwriting is not supported.
