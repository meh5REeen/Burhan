# Release check: trained models run from this folder

Run on a Windows 11 PC, CPU only (no GPU), in a new virtual environment installed from `requirements.txt` plus pytest.
Installed versions included Python 3.11, torch 2.15.0 (CPU) and transformers 5.24.1. Hugging Face downloads were
**blocked** during the model run (`HF_HUB_OFFLINE=1`); the XLM-R configuration and tokenizer files were already cached.
The base model weights were not needed.

Four real documents were run through the command line: `segment`, then `ner` on its output. Each result was compared
with the output of the earlier Colab GPU run.

| Document | Clauses (here / Colab) | Entities (here / Colab) | Time: stage 1 / stage 2 |
|---|---|---|---|
| Employment contract | 50 / 50 | 106 / 106 | 65 s / 40 s |
| Sale agreement and forms | 72 / 72 | 78 / 78 | 66 s / 40 s |
| Rental agreement | 18 / 18 | 46 / 46 | 39 s / 35 s |
| Urdu agreement | 5 / 5 | 49 / 49 | 48 s / 37 s |

For all four documents:
- clause boundaries and numbers, and noise segment boundaries, were identical;
- every entity matched in type, position, value and source (confidence scores were not compared);
- relations and slot values were identical;
- the number of obligations was the same (their contents were not compared).

The `run` command on `examples/sample_ocr.json` (now `backend/modules/nlp/examples/sample_ocr.json`) (both stages, with schema check) took 60 s and produced 3 clauses and
11 entities, with notice period 2 months and rent PKR 50,000. In it, "5th day" is wrongly tagged as a DATE.

Each time includes loading the model in a new process.

**What this does and does not show:** the released folder behaves like the evaluated Colab setup. It does **not** show
that the outputs are correct; there is no answer key for these documents. It was one computer, not a second machine
with a fresh download of the repository.
