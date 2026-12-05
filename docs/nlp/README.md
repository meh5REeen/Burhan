> **Where this lives in the repository.** This document was written for the standalone `burhan-nlp` project and was
> moved here with the code. The code is the package `backend.modules.nlp` in `backend/modules/nlp/`; all commands below
> are run **from the repository root**. Old standalone path -> path now:
>
> | Standalone | Now (under `backend/modules/nlp/` unless noted) |
> |---|---|
> | `burhan_nlp/` | the module root (`pipeline.py`, `cli.py`, `segment/`, `ner/`, `adapters/`, `service.py`) |
> | `artifacts/`, `resources/`, `schema/`, `examples/` | `artifacts/`, `resources/`, `schema/`, `examples/` |
> | `data_build/`, `train/`, `configs/`, `notebooks/`, `scripts/make_*notebook*.py` | `training/data_build/`, `training/train/`, `training/configs/`, `training/notebooks/`, `training/make_*notebook*.py` |
> | `eval/` | `evaluation/` |
> | `tests/` | `tests/` |
> | `docs/` | `docs/nlp/` (repository root) |
> | `requirements.txt`, `pyproject.toml`, `burhan-nlp` command | `requirements.txt`, `requirements-optional.txt`, `training/requirements-training.txt`; `python -m backend.modules.nlp.cli` |
>
> Generated training data goes to `backend/modules/nlp/training/data/` (not committed; see `.gitignore`).

# BURHAN: Clause Segmentation and Named Entity Recognition

A two-stage pipeline for Pakistani legal documents written in English, Urdu, or both.

1. **Stage 1, clause segmentation.** Takes OCR output and returns numbered clauses.
2. **Stage 2, named entity recognition (NER).** Takes the clauses and returns people, roles, dates, amounts, property details, relations, obligations, and a readable document summary.

Both stages combine trained XLM-RoBERTa models with rule-based components. Processing runs entirely on the local machine, and every output position refers back to the original OCR text.

> **Status: first working version.** The output must be checked by a person. The system has not been measured on hand-checked Pakistani documents and must not be used for legal decisions. See [Known limitations](#known-limitations).

---

## Contents

- [Pipeline](#pipeline)
- [Installation](#installation)
- [Usage](#usage)
- [Using the library from Python](#using-the-library-from-python)
- [Input format](#input-format)
- [Output format](#output-format)
- [Results](#results)
- [Known limitations](#known-limitations)
- [Testing](#testing)
- [Repository layout](#repository-layout)
- [Documentation](#documentation)
- [Retraining](#retraining)
- [Licence and data](#licence-and-data)

---

## Pipeline

```mermaid
flowchart LR
    A[OCR JSON] --> B[Normalise text]
    B --> C[Numbering rules]
    C --> D[Line tagger model]
    D --> E[Merge into clauses]
    E -->|stage 1 JSON| F[Regex + NER model + role list]
    F --> G[Clean-up and conflict rules]
    G --> H[Entities, relations, slots, obligations, summary]
```

**Stage 1 (`backend/modules/nlp/segment/`)**
1. Normalise the text, keeping a map back to the original character positions.
2. Detect numbering and headings with rules, checking that numbers follow in sequence (`rules.py`).
3. Score each line as a clause start, clause body, heading, or noise, using XLM-RoBERTa with nine line and layout features (`line_tagger.py`).
4. Merge the two signals with fixed thresholds into a partition of all lines (`merge.py`).

**Stage 2 (`backend/modules/nlp/ner/`)**
1. Regular expressions find CNIC, phone, money, date, duration, and percent values, and convert Urdu and English number words to numbers (`regex_layer.py`).
2. XLM-RoBERTa with a CRF layer tags names, roles, and other entities (`tagger.py`).
3. A role list adds legal roles. Conflicts are resolved in favour of regular expressions for fixed formats (`resolve.py`).
4. Clean-up rules remove clearly wrong model output (`filters.py`).
5. Rules build parties, addresses, property details, relations, slots, obligations, and the summary (`parties.py`, `property_layer.py`, `duties.py`, `postrules.py`, `summary.py`).

---

## Installation

Requires **Python 3.10 or newer** and **Git LFS**. The two trained model files are stored with Git LFS.

**1. Get the code and models**

The code is part of the Burhan backend repository. Install Git LFS before cloning (the two trained model files are stored with it):

```powershell
git lfs install
git clone <repository-url> burhan-backend
cd burhan-backend
```

The files `backend/modules/nlp/artifacts/line_tagger/model.pt` and `backend/modules/nlp/artifacts/ner/model.pt` should each be about 531 MB. If either is a small text file (a Git LFS pointer), run `git lfs pull`. The code detects a pointer file and stops with an error that says so, instead of failing inside PyTorch.

**2. Create a virtual environment and install the packages**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
```

Install PyTorch first if you want the CPU-only build (see the comment at the end of `requirements-dev.txt`).

On Linux or macOS, use `python3 -m venv .venv` and `.venv/bin/python`.

The NLP packages are split by purpose (the standalone project had one file for everything):

| File | Contents |
|---|---|
| `backend/modules/nlp/requirements.txt` | What is needed to run the two stages. Pulled in by the root `requirements-dev.txt`. |
| `backend/modules/nlp/requirements-optional.txt` | `wtpsplit`, only for the optional `--sat-model` splitting |
| `backend/modules/nlp/training/requirements-training.txt` | Training, data building and evaluation packages (not needed to run the backend) |

**3. First run**

The first run needs internet access to fetch the small configuration and tokenizer files of the public base model `FacebookAI/xlm-roberta-base` (about 15 MB). They are then cached. The base model's weights are not needed, because `model.pt` contains all the weights. A GPU is used if one is present; otherwise the models run on the CPU.

---

## Usage

Stage 2 reads only the output of stage 1.

**Run stage 1**
```powershell
.\.venv\Scripts\python -m backend.modules.nlp.cli segment backend\modules\nlp\examples\sample_ocr.json -o out\clauses.json
```

**Run stage 2**
```powershell
.\.venv\Scripts\python -m backend.modules.nlp.cli ner out\clauses.json -o out\entities.json
```

**Run both stages in one command** (the output is also checked against the schema)
```powershell
.\.venv\Scripts\python -m backend.modules.nlp.cli run backend\modules\nlp\examples\sample_ocr.json -o out\result.json
```

| Option | Meaning |
|---|---|
| `--models-dir <folder>` | Load models from another folder (default: `backend/modules/nlp/artifacts/`) |
| `--rules-only` | Run without the trained models. Much less accurate. |
| `--sat-model sat-3l-sm` | Extra sentence splitting (needs `pip install wtpsplit`). Off by default because it lowered clause scores. |

Without `--rules-only`, the command stops with an error if a model file is missing.

---

## Using the library from Python

```python
from backend.modules.nlp.pipeline import Pipeline

pipe = Pipeline()                             # default models_dir = backend/modules/nlp/artifacts; load once, reuse for every document
assert pipe.line_tagger and pipe.ner_tagger   # the class falls back to rules if a model is missing

doc = {"doc_id": "A", "pages": [{"lines": [{"text": "1. Rent is due monthly."}]}]}
stage1 = pipe.segment(doc)
stage2 = pipe.extract(stage1)                 # or pipe.process(doc) to run both
```

Inside the backend, use `backend.modules.nlp.service` instead: it keeps one lazily created `Pipeline` per process and accepts the
output of the OCR module (`DocumentResult` or its dict) as well as the format below.

```python
from backend.modules.nlp.service import process_document, segment_document, extract_entities
result = process_document(ocr_result)         # ocr_result: DocumentResult, its to_dict(), or the JSON below
```

---

## Input format

```json
{"doc_id": "Lease1", "source": "ocr",
 "pages": [{"page_no": 1, "width": 2550, "height": 3300,
            "lines": [{"text": "1. The Tenant shall ...", "bbox": [300, 307, 2138, 357], "lang": "en"}]}]}
```

- Only `pages[].lines[].text` is required. Lines must be in reading order.
- A second format is also accepted: each page has a single `text` string, with one printed line per newline and no `lines` field. It carries no layout information, so the layout features are not used.
- A file with no text stops with an error.
- `bbox` is `[left, top, right, bottom]`. Layout features are used only when every line has a `bbox` and its page has a `width`.
- Extra fields are ignored.
- If your OCR output has a different structure, change only `backend/modules/nlp/adapters/ocr_adapter.py`. It already accepts the output of the backend OCR module (`from_document_result`, which reads each page's `page_number` and `text`).

---

## Output format

The full schema is in [`backend/modules/nlp/schema/output.schema.json`](../../backend/modules/nlp/schema/output.schema.json).

| Stage | Main fields |
|---|---|
| 1 | `doc_id`, `lang`, `doc_text`, `clauses[]` (`clause_id`, `parent_id`, `number`, `heading`, `text`, `start`, `end`, `line_ids`, `lang`, `seg_source`, `seg_conf`), `noise_segments[]` |
| 2 | `clauses[]`, `noise_segments[]`, `entities[]` (`ent_id`, `clause_id`, `type`, `text`, `start`, `end`, `value`, `source`, `conf`), `relations[]`, `slots`, `obligations[]`, `summary` |

**Entity types:** PERSON, ORG, LOCATION, ROLE, ITEM, ID, CNIC, PHONE, DATE, MONEY, DURATION, PERCENT, AREA, PERIOD.

- **AREA** holds a measurement, for example `{"amount": 6, "unit": "kanal"}`.
- **PERIOD** holds a year range, for example `1995-96`.
- **ID** says what kind of identifier it is: `{"kind": "khewat", "number": "187"}`. Other kinds include plot, house, shop, khasra, and registration.
- **PERSON** with an alias holds `{"name": ..., "alias": ..., "deceased": true}`.
- **Dates without a year** follow ISO 8601: `---10` means the 10th of every month, and `--06-30` means 30 June each year.
- **Relations:** CHILD_OF, SPOUSE_OF, RESIDES_AT, HAS_ID, DEFINED_AS, HAS_ROLE, HAS_ALIAS, HAS_SHARE.
- **Obligations** have a `kind` (`duty` or `prohibition`), `actor` or `actors`, the full `text`, and a deadline where one is stated.
- **`summary`** is the easiest section to read. It contains:
  - `parties[]`: `party_id` (P1, P2, ...), `roles`, and `members` (name, alias, parent or spouse, address, CNIC, other spellings found).
  - In `obligations`, `other_terms`, and `shares`, `party_id` identifies who is meant. `ALL` means all parties, `ANY` means either party, and `null` means the document does not say.
  - `blank_fields`: the fields left empty in the document.
- **Slots** are `notice_period`, `salary`, `rent`, `deposit`, `start_date`, and `end_date`.
- **Offsets:** `start` and `end` count characters in the original line texts, joined with `\n`.
- **No text is dropped:** clauses and noise segments together cover the whole input. Check noise segments as well, because a real line can be marked as noise by mistake.
- `value` is `null` for names, and for amounts or dates that could not be converted.

---

## Results

These are F1 scores, not accuracy. Full details are in [docs/RESULTS.md](RESULTS.md).

| Stage | Test set | F1 | About the test set |
|---|---|---|---|
| 1 | S-EN / S-MIX / S-UR-b (clean) | 0.845 / 0.857 / 0.920 | Generated documents, so optimistic |
| 1 | S-UR-a (clean) | 0.958 | Generated; only 6 documents |
| 1 | S-CUAD | **0.301** | Real long contracts; answers made by rules |
| 2 | WikiANN-ur (micro F1) | 0.868 | Wikipedia text; labels are machine-generated |
| 2 | InLegalNER (micro F1) | 0.849 | Indian court text; published annotations |

These scores were measured before version 1.1.0. The property, party, and obligation rules added in 1.1.0 were not part of that evaluation.

---

## Known limitations

- Forms with many blank fields are split badly. Some clauses are merged, and some headings stay attached to the previous clause.
- Names, organisations, and locations can be wrong or missing. Urdu names can be cut short.
- Parties, property, shares, and obligations are found by rules for common English and Urdu wording. Unusual wording can be missed, and an obligation can name nobody or the wrong party.
- OCR spelling mistakes are not corrected. A name that differs by one letter is listed under `other_spellings`.
- Slots follow fixed wording rules and can be missed or wrong.
- Much of the training and test data is synthetic or machine-made, and some sentences appear in both training and test data. See [docs/DATA_CARD.md](DATA_CARD.md).
- On a CPU-only PC, each stage took 35 to 66 seconds per document in the release check ([docs/RELEASE_CHECK.md](RELEASE_CHECK.md)).
- Some training resources have non-commercial licences. Review all licences before any commercial use.

---

## Testing

```powershell
.\.venv\Scripts\python -m pytest backend/modules/nlp/tests
```

Run from the repository root with `python -m pytest` (a bare `pytest` cannot import `backend`). The tests cover rules, parsers, clause merging, the command line, the OCR-output adapter and service layer, and ten made-up whole documents. They do **not** load the trained models.

---

## Repository layout

| Path | Contents |
|---|---|
| `backend/modules/nlp/` (`pipeline.py`, `cli.py`, `normalize.py`, `segment/`, `ner/`, `adapters/`) | The product: both stages, command line, and OCR adapter |
| `backend/modules/nlp/service.py`, `model_files.py` | Entry point for the rest of the backend (one shared pipeline), and the check that detects Git LFS pointer files |
| `backend/modules/nlp/artifacts/` | Trained models (Git LFS), their settings, training logs, and the split and confidence settings |
| `backend/modules/nlp/resources/` | Role, keyword, and heading word lists |
| `backend/modules/nlp/schema/` | Output JSON schema |
| `backend/modules/nlp/examples/` | A made-up input to try |
| `backend/modules/nlp/tests/` | Automated tests and made-up test documents (`tests/data/`) |
| `backend/modules/nlp/training/data_build/` | Downloading, converting, translating, and generating training data |
| `backend/modules/nlp/training/train/`, `training/configs/` | Training code for both models, and its settings |
| `backend/modules/nlp/evaluation/` | Evaluation, comparisons, noise tests, error analysis, and ONNX export |
| `backend/modules/nlp/training/notebooks/`, `training/make_*notebook*.py` | Colab / Kaggle notebooks and the scripts that generate them |
| `backend/modules/nlp/training/data/` | Generated training and evaluation data (created by the scripts, not committed) |
| `docs/nlp/` | Project report and other documents (this folder) |

**`sample_run/`** (a folder you create in `backend/modules/nlp/` if you want to keep real OCR test runs; it does not exist in the repository) contains three folders:
- `input_ocr/`: the OCR input files.
- `stage1_output/`: the clause files from stage 1, named `<document>.clauses.json`.
- `stage2_output/`: the entity files from stage 2, named `<document>.entities.json`.

The folder is excluded from Git because it contains real names. See the NLP block in the root `.gitignore`.

---

## Documentation

| Document | What it covers |
|---|---|
| [Project report](PROJECT_REPORT.md) | What was built, how, what went wrong, and what remains |
| [Results](RESULTS.md) | All measured numbers |
| [Release check](RELEASE_CHECK.md) | The trained models run from this folder, compared with Colab |
| [Data card](DATA_CARD.md) | Where the data came from and what is synthetic |
| [Line tagger card](MODEL_CARD_line_tagger.md), [NER card](MODEL_CARD_ner.md) | Each model |
| [Decisions](DECISIONS.md) | Design choices and deviations from the plan |
| [Error analysis](ERROR_ANALYSIS.md) | Sampled errors |
| [Defence notes](DEFENCE.md) | Likely questions and answers |

---

## Retraining

Retraining is not needed to use the project. Training ran on a Colab T4 GPU, with data kept on Google Drive.

- `backend/modules/nlp/training/notebooks/burhan_colab.ipynb` (generated by `training/make_notebook.py`) builds the data and trains the models. It contains the code as it was at training time.
- `backend/modules/nlp/training/notebooks/burhan_kaggle.ipynb` (generated by `training/make_notebook_kaggle.py`) runs the same pipeline on Kaggle.
- `backend/modules/nlp/training/notebooks/BURHAN_FINALIZE.ipynb` (generated by `training/make_finalize_notebook.py`) evaluates the trained models.

**The three notebooks currently in `training/notebooks/` are stale.** Each embeds a zip of the old standalone project (`burhan_nlp/`, `eval/`, `train/`, `data_build/` at the top level), and their commands use those old paths, so they will not work against the code as it is organised here. They have been kept unchanged as a record of what was run. The generators were updated to the new layout and were checked by regenerating the notebooks into a temporary folder: same cells, same commands, only the paths differ. To get working notebooks, run from the repository root:

```powershell
.\.venv\Scripts\python -m backend.modules.nlp.training.make_notebook
.\.venv\Scripts\python -m backend.modules.nlp.training.make_notebook_kaggle
.\.venv\Scripts\python -m backend.modules.nlp.training.make_finalize_notebook
```

Each accepts an optional output folder as its argument (default: `training/notebooks/`, which overwrites the stale ones). The regenerated notebooks have not been run on Colab or Kaggle.

Training and evaluation packages are listed in `backend/modules/nlp/training/requirements-training.txt`. Evaluation scripts read and write under `backend/modules/nlp/training/data/`, for example `python -m backend.modules.nlp.evaluation.finalize --only tune e2e`.

---

## Licence and data

Training and test data come from public datasets, and some of it was created by code in this project. The licence of each source dataset applies to the data taken from it. See [docs/DATA_CARD.md](DATA_CARD.md) before any reuse.

The code and documents were written with AI assistance. Training and evaluation were run on Google Colab.
