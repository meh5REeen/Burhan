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

**Stage 1 (`burhan_nlp/segment/`)**
1. Normalise the text, keeping a map back to the original character positions.
2. Detect numbering and headings with rules, checking that numbers follow in sequence (`rules.py`).
3. Score each line as a clause start, clause body, heading, or noise, using XLM-RoBERTa with nine line and layout features (`line_tagger.py`).
4. Merge the two signals with fixed thresholds into a partition of all lines (`merge.py`).

**Stage 2 (`burhan_nlp/ner/`)**
1. Regular expressions find CNIC, phone, money, date, duration, and percent values, and convert Urdu and English number words to numbers (`regex_layer.py`).
2. XLM-RoBERTa with a CRF layer tags names, roles, and other entities (`tagger.py`).
3. A role list adds legal roles. Conflicts are resolved in favour of regular expressions for fixed formats (`resolve.py`).
4. Clean-up rules remove clearly wrong model output (`filters.py`).
5. Rules build parties, addresses, property details, relations, slots, obligations, and the summary (`parties.py`, `property_layer.py`, `duties.py`, `postrules.py`, `summary.py`).

---

## Installation

Requires **Python 3.10 or newer** and **Git LFS**. The two trained model files are stored with Git LFS.

**1. Get the code and models**

```powershell
git lfs install
git clone <repository-url> burhan-nlp
cd burhan-nlp
```

The files `artifacts/line_tagger/model.pt` and `artifacts/ner/model.pt` should each be about 531 MB. If either is a small text file, run `git lfs pull`.

**2. Create a virtual environment and install the packages**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

On Linux or macOS, use `python3 -m venv .venv` and `.venv/bin/python`.

`requirements.txt` is the only requirements file. It lists the packages needed to run the stages, and also the packages for training, data building, and tests.

**3. First run**

The first run needs internet access to fetch the small configuration and tokenizer files of the public base model `FacebookAI/xlm-roberta-base` (about 15 MB). They are then cached. The base model's weights are not needed, because `model.pt` contains all the weights. A GPU is used if one is present; otherwise the models run on the CPU.

---

## Usage

Stage 2 reads only the output of stage 1.

**Run stage 1**
```powershell
.\.venv\Scripts\python -m burhan_nlp.cli segment examples\sample_ocr.json -o out\clauses.json
```

**Run stage 2**
```powershell
.\.venv\Scripts\python -m burhan_nlp.cli ner out\clauses.json -o out\entities.json
```

**Run both stages in one command** (the output is also checked against the schema)
```powershell
.\.venv\Scripts\python -m burhan_nlp.cli run examples\sample_ocr.json -o out\result.json
```

| Option | Meaning |
|---|---|
| `--models-dir <folder>` | Load models from another folder (default: `artifacts/`) |
| `--rules-only` | Run without the trained models. Much less accurate. |
| `--sat-model sat-3l-sm` | Extra sentence splitting (needs `pip install wtpsplit`). Off by default because it lowered clause scores. |

Without `--rules-only`, the command stops with an error if a model file is missing.

---

## Using the library from Python

```python
from burhan_nlp.pipeline import Pipeline

pipe = Pipeline(models_dir="artifacts")       # load once, reuse for every document
assert pipe.line_tagger and pipe.ner_tagger   # the class falls back to rules if a model is missing

doc = {"doc_id": "A", "pages": [{"lines": [{"text": "1. Rent is due monthly."}]}]}
stage1 = pipe.segment(doc)
stage2 = pipe.extract(stage1)                 # or pipe.process(doc) to run both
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
- If your OCR output has a different structure, change only `burhan_nlp/adapters/ocr_adapter.py`.

---

## Output format

The full schema is in [`schema/output.schema.json`](schema/output.schema.json).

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

These are F1 scores, not accuracy. Full details are in [docs/RESULTS.md](docs/RESULTS.md).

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
- Much of the training and test data is synthetic or machine-made, and some sentences appear in both training and test data. See [docs/DATA_CARD.md](docs/DATA_CARD.md).
- On a CPU-only PC, each stage took 35 to 66 seconds per document in the release check ([docs/RELEASE_CHECK.md](docs/RELEASE_CHECK.md)).
- Some training resources have non-commercial licences. Review all licences before any commercial use.

---

## Testing

```powershell
.\.venv\Scripts\python -m pytest -q
```

The tests cover rules, parsers, clause merging, the command line, and ten made-up whole documents. They do **not** load the trained models.

---

## Repository layout

| Path | Contents |
|---|---|
| `burhan_nlp/` | The product: both stages, command line, and OCR adapter |
| `artifacts/` | Trained models (Git LFS), their settings, training logs, and the split and confidence settings |
| `resources/` | Role, keyword, and heading word lists |
| `schema/` | Output JSON schema |
| `examples/` | A made-up input to try |
| `sample_run/` | Real OCR test inputs and their outputs. See below. |
| `tests/` | Automated tests and made-up test documents |
| `data_build/` | Downloading, converting, translating, and generating training data |
| `train/`, `configs/` | Training code for both models, and its settings |
| `eval/` | Evaluation, comparisons, noise tests, error analysis, and ONNX export |
| `scripts/`, `notebooks/` | Colab notebooks and the scripts that generate them |
| `docs/` | Project report and other documents |

**`sample_run/`** contains three folders:
- `input_ocr/`: the OCR input files.
- `stage1_output/`: the clause files from stage 1, named `<document>.clauses.json`.
- `stage2_output/`: the entity files from stage 2, named `<document>.entities.json`.

The folder is excluded from Git by default because it contains real names. See `.gitignore`.

---

## Documentation

| Document | What it covers |
|---|---|
| [Project report](docs/PROJECT_REPORT.md) | What was built, how, what went wrong, and what remains |
| [Results](docs/RESULTS.md) | All measured numbers |
| [Release check](docs/RELEASE_CHECK.md) | The trained models run from this folder, compared with Colab |
| [Data card](docs/DATA_CARD.md) | Where the data came from and what is synthetic |
| [Line tagger card](docs/MODEL_CARD_line_tagger.md), [NER card](docs/MODEL_CARD_ner.md) | Each model |
| [Decisions](docs/DECISIONS.md) | Design choices and deviations from the plan |
| [Error analysis](docs/ERROR_ANALYSIS.md) | Sampled errors |
| [Defence notes](docs/DEFENCE.md) | Likely questions and answers |

---

## Retraining

Retraining is not needed to use the project. Training ran on a Colab T4 GPU, with data kept on Google Drive.

- `notebooks/burhan_colab.ipynb` (generated by `scripts/make_notebook.py`) builds the data and trains the models. It contains the code as it was at training time. The script expects a zip of the repository named `burhan_repo.zip` in the project folder.
- `notebooks/BURHAN_FINALIZE.ipynb` (generated by `scripts/make_finalize_notebook.py`) evaluates the trained models.

All packages, including those for training, are listed in `requirements.txt`.

---

## Licence and data

Training and test data come from public datasets, and some of it was created by code in this project. The licence of each source dataset applies to the data taken from it. See [docs/DATA_CARD.md](docs/DATA_CARD.md) before any reuse.

The code and documents were written with AI assistance. Training and evaluation were run on Google Colab.
