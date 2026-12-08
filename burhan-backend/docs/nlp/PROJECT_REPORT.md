# Project report: clause segmentation and NER stages

## 1. Goal
Build two stages of the BURHAN system for Pakistani legal documents in English, Urdu and mixed text:
OCR JSON to clauses (stage 1), and clauses to structured information (stage 2). Requirements from the implementation
plan: public data only with no hand labelling, local models, no text lost, and positions that map back to the OCR text.
OCR, retrieval, risk analysis and chat belong to other parts of the system.

**Use of AI assistance:** the code, notebooks and documents in this repository were written with an AI coding assistant
(Claude). Training and evaluation were run on Google Colab. The `DATA_CARD.md` lists the text and word lists written this
way that affect the training data.

## 2. What was delivered
- A Python package, `backend.modules.nlp` (`backend/modules/nlp/`; it was `burhan_nlp` in the standalone project), with a command line (`segment`, `ner`, `run`) and a Python API.
- Two trained models: a line tagger for clause segmentation and an NER tagger.
- Data-building, training and evaluation code, and Colab notebooks.
- Automated tests and documentation.

## 3. How the system works

### Stage 1: clause segmentation (`backend/modules/nlp/segment/`)
1. Normalise the text, keeping a map back to the original positions.
2. Detect numbering and headings with rules, and check that numbers follow in sequence (`rules.py`).
3. Score each line as clause start, inside, heading or noise with XLM-RoBERTa plus 9 line and layout features
   (`line_tagger.py`).
4. Combine both with fixed thresholds, giving a partition of all lines (`merge.py`). Tuned thresholds were tried and then
   dropped (see `DECISIONS.md`).

### Stage 2: NER (`backend/modules/nlp/ner/`)
1. Regex finds CNIC, phone, money, date, duration and percent, and converts Urdu and English number words to values.
2. XLM-RoBERTa with a CRF tags names, roles and other entities (`tagger.py`).
3. A role list adds legal roles. Conflicts are resolved, with regex preferred for fixed formats (`resolve.py`).
4. Clean-up rules remove clearly wrong model output (`filters.py`).
5. Rules build parties, addresses, property details, relations, slots and obligations (`parties.py`, `property_layer.py`,
   `duties.py`, `postrules.py`) and a readable summary (`summary.py`).

## 4. Data
No Pakistani annotated contract corpus was available, so data came from public datasets (Urdu Legal NER, LEDGAR, CUAD,
WikiANN Urdu, InLegalNER, MultiLegalSBD) plus data made by code: generated documents, NLLB translations with label
projection, automatic labels (rules, role list, GLiNER) and value-replacement copies. **Much of it is synthetic or
machine-made.** Sizes, sources and caveats are in `DATA_CARD.md`.

## 5. Training
| Model | Settings | Best validation score |
|---|---|---|
| Line tagger | XLM-R base, 3 epochs, batch 32 | Boundary F1 0.971 |
| NER | XLM-R base + CRF, 4 epochs, batch 16 x 2 | Macro F1 0.932 |

Three further models were trained only for comparisons (a text-only line tagger and two smaller NER setups). They are not
needed to run the system and are not in this repository. Validation scores are optimistic because the validation data is
built like the training data and partly overlaps it.

## 6. Work log
| Phase | Work done |
|---|---|
| 1. Baseline | Normalisation, OCR adapter, rules, regex and number parsers, post-rules, pipeline, schema, first tests |
| 2. Data | Downloaders and parsers, document generator, noise, translation with quality checks, automatic labels, value replacement |
| 3. Training | Trained both models and the comparison models on a Colab GPU, with progress saved to Drive |
| 4. Evaluation | Threshold tuning, end-to-end runs, comparisons, noise tests, error sampling, int8 ONNX export |
| 5. Real files | Ran four supplied documents through the trained models and read the outputs |
| 6. Fixes | Splitting setting and rule fixes, then a full re-evaluation |
| 7. Release | Command-line safety check, more tests, documents, repository clean-up |

## 7. Problems found and how they were handled
| Problem | Fix |
|---|---|
| Local machine had no GPU and slow downloads | Data work and training moved to Colab |
| Colab disconnects and usage limits lost progress | Long jobs save partial results to Drive and resume |
| A label bug in the automatic labelling step stored positions instead of words | Fixed and the affected data rebuilt |
| The planned translation model copied English instead of translating | Replaced with NLLB distilled 1.3B and quality checks |
| The sentence splitter (SaT) cut clauses at every OCR line break | Line breaks are joined before splitting |
| SaT still lowered clause F1 (validation 0.924 without, 0.817 with) | Extra splitting turned off by default |
| Delivery rules and unrelated dates were read as notice periods and start/end dates | Stricter cue rules; one date can no longer be both |
| Titles, form labels and blank fields were tagged as people or money | Filters added |
| Missed two-month notice, hour durations and `%50` | Regex extended |
| Urdu addresses were linked to the father | Linked to the person described |
| Without models the command silently used rules only | It now stops with an error |

## 8. Results
Full tables are in `RESULTS.md`.

| Stage | Test | F1 |
|---|---|---|
| Segmentation | Generated clean sets | 0.845 to 0.958 (rules alone 0.43 to 0.80) |
| Segmentation | S-CUAD, real contracts with rule-made answers | 0.301 |
| NER | WikiANN-ur (machine-generated labels) | 0.868 |
| NER | InLegalNER | 0.849 |

- On 24 end-to-end files (20 generated, 4 real) in Colab, all outputs matched the schema and passed the no-text-lost check.
- On the four real files the fixes removed clear errors, but errors remain. There is no answer key for these files.
- After the clean-up rules, N4 F1 fell from 0.813 to 0.774. The other NER sets changed by less than 0.001.

## 9. Testing
95 automated tests cover the rules, parsers, merging, command line and ten made-up whole documents; line coverage of
the package (then `burhan_nlp`) was 87% when measured. They do not load the trained models. `RELEASE_CHECK.md` records the run of the real models from this folder.

## 10. What is not done
- No hand-checked test on real Pakistani documents.
- The plan's comparison encoders (Legal-BERT, mDeBERTa, MuRIL, GLiNER baseline) were not trained or run.
- Accuracy of converted values, slots and relations was not measured.
- The plan required no shared sentences between training and test data; 487 (validation) and 455 (test) exact matches
  remain in the mixed NER files.
- Some text written during development is in the training data (see `DATA_CARD.md`).
- The CPU speed test was not repeated after the last rule fixes, and the int8 models are not used by the pipeline.

## 11. Suggested next steps
1. Collect filled-in real documents and agree correct answers, so real performance can be measured.
2. Improve splitting of forms and the obligation rules.
3. Rebuild the data without shared sentences and without the development-written strings, then retrain.
