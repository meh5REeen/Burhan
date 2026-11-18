# OCR Module: Demo Guide

## Start the demo (takes about 30 s to load the model)

Close Chrome/Zen first, or most of their tabs: loading the model needs ~4.5 GB of free RAM.

```powershell
cd D:\burhan\burhan-backend
$env:PYTHONIOENCODING="utf-8"; $env:HF_HUB_OFFLINE="1"
& "D:\Cyber Job Prep\.venv\Scripts\python.exe" -W ignore -m backend.modules.document_intelligence.demo_server
```

Wait for `Uvicorn running on http://127.0.0.1:8000`, then open:
- http://127.0.0.1:8000: upload page (drag & drop a document)
- http://127.0.0.1:8000/docs: Swagger API docs (`POST /api/v1/documents/extract`)

## Suggested demo flow (about 5 minutes)

1. **English digital PDF**: any file in `smeda_contracts/Employment/`.
   Instant (~0.03 s per page). The badge shows **Digital text**: no OCR is needed when the PDF has real text.
2. **Urdu SMEDA PDF**: e.g. `smeda_contracts/کاروبار کا تحفظ/Non Compete Agreement - Urdu.pdf`, max pages = 2–3.
   - The point to make: these PDFs use legacy (InPage-style) Urdu fonts, so normal PDF text
     extraction returns junk (`!"#$` and control characters). Our pipeline **detects that** and
     sends the page to OCR (badge **OCR (Qaari)**). Expect ~15–30 s per page.
3. **Photo/scan**: a phone photo or screenshot of a contract (PNG/JPG). Mixed English + Urdu is supported.
4. Show **Download .json**: per-page text, method, language and timing, ready for the next modules (NER, risk flags, RAG).

## Numbers to quote (measured on real SMEDA pages, RTX 4050 6 GB)

| | Result |
|---|---|
| English digital PDF | exact text, ~0.03 s per page |
| English scanned page (OCR) | CER 18.4%, WER 22.8% |
| Urdu Nastaliq (OCR) | CER 26.7% (hand-transcribed reference) |
| Clean rendered English + Urdu image | near-exact |
| GPU memory | 4.1 GB of 6 GB |

Re-measure: `python -m backend.modules.document_intelligence.tests.benchmark_ocr --show`

## How it works

```
file -> PDF page has a real text layer? -- yes --> PyMuPDF text (instant)
                                        \-- no (scan / legacy Urdu font) --> render 200 DPI
     -> split into text lines (projection profile; columns split at wide gaps)
     -> per line: "Latin or Arabic script?" (base Qwen2-VL, 1 token)
          Urdu/mixed -> Qaari (Qwen2-VL-2B + Urdu Nastaliq LoRA), batched
          English    -> base Qwen2-VL with the LoRA switched off
     -> clean-up: loop removal, length cap per line, Urdu Unicode normalisation
DOCX -> read directly from the document XML
```

## Honest limitations (good to mention as next steps)

- Urdu accuracy (~27% CER) is readable but not production-grade. Next steps: fine-tune on Pakistani
  legal documents, or try a larger vision-language model (Qwen2.5-VL-7B, quantized).
- A mixed line that is mostly English can lose its Urdu part (it gets routed to the English reader).
- ~15–30 s per Urdu page on a laptop GPU; one document at a time.
- Tables, stamps and handwriting have not been tuned yet.
