# Complete analysis: clause segmentation and NER

## 1. What was built
```
OCR JSON  ->  Stage 1: clause segmentation  ->  clauses JSON  ->  Stage 2: NER  ->  final JSON
```
For English, Urdu and mixed legal documents. OCR itself is not part of these stages. Both stages are **hybrid**:
a trained model plus rules. The code and documents were written with an AI coding assistant (Claude); training and
evaluation ran on Google Colab.

## 2. Data

### 2.1 Source datasets
Sizes marked "published" come from the project plan or the dataset's page and are not the amount necessarily used.

| Dataset | Size | Language | Used for | Note |
|---|---|---|---|---|
| Urdu Legal NER (D1) | 117,500 documents (published); code takes up to 25,000 | Urdu | NER, S-UR-a | **Synthetic** by its authors; they report experts checked 15% |
| LEDGAR | 80,000 provisions: 60,000 / 10,000 / 10,000, 100 topic labels | English | S-EN, S-UR-b, N4 | Separate provisions, no clause-start or entity labels |
| CUAD | about 510 contracts (published) | English | S-CUAD, N4 | Real contracts |
| WikiANN Urdu | about 20,000 / 1,000 / 1,000 sentences (published) | Urdu | NER | Wikipedia; labels listed as machine-generated |
| InLegalNER | about 16,600 rows (published) | English | NER | Indian court text; published annotations |
| MultiLegalSBD | over 130,000 sentences, 6 languages (published); 60 English documents used | English | Sentence-splitter test only | Not training data |

### 2.2 Tools used to make more data
NLLB-200 distilled 1.3B (translation), GLiNER multi (automatic labels), and this project's own code (document
generation, noise, value replacement, rules).

### 2.3 Stage 1 data (documents)
| Set | Train | Validation | Test | How it was made | Where the answers come from |
|---|---|---|---|---|---|
| S-EN | 8,000 | 500 | 500 | 8 to 30 LEDGAR provisions joined | Code recorded each start |
| S-UR-a | 254 | 15 | 15 | D1 sentences grouped (1 to 3 = one clause) | Code |
| S-UR-b | 4,000 | 250 | 250 | Translated LEDGAR provisions joined | Code |
| S-MIX | 1,000 | 60 | 60 | Halves of S-EN and S-UR-a | Code |
| S-CUAD | 66 | 14 | 15 | Real contracts | **This project's rules** |
| **Total** | **13,320** | **839** | **840** | | |

### 2.4 Stage 2 data
| Set | What it is | Planned share of training mix | Size |
|---|---|---|---|
| N1 | D1 sentences | 30% | not recorded |
| N2 | WikiANN Urdu | 15% | about 20,000 (published) |
| N3 | InLegalNER | 15% | not recorded |
| N4 | CUAD and LEDGAR, labelled by rules, role list and GLiNER | 10% | 29,991 kept |
| N5 | D1 translated to English | 10% | 3,729 of 3,751 at an earlier recorded stage; final not confirmed |
| N6 | InLegalNER and N4 translated to Urdu | 10% | not recorded |
| N7 | Names and values replaced by code | 10% | 60,000 / 3,000 / 3,000 |

The total final NER training size is not recorded.

## 3. Training
| | Line tagger (stage 1) | NER tagger (stage 2) |
|---|---|---|
| Base model | XLM-RoBERTa base | XLM-RoBERTa base |
| Output | B, I, H, O for each line, with 9 line features | BIO entity tags, with a CRF layer |
| Settings | 3 epochs, batch 32, lr 2e-5, seed 42 | 4 epochs, batch 16 (x2), lr 3e-5 / head 1e-3, seed 42 |
| Best validation score | boundary F1 0.971 | macro F1 0.932 |
| Weights | about 531 MB | about 530 MB |

Three comparison models were also trained (text-only line tagger; English-only NER; NER with Urdu data added).

## 4. How each stage works
**Stage 1:** normalise text; rules find numbering and headings; the model scores each line; both are merged. Every line
ends up in a clause or a noise section.

**Stage 2:** regex finds CNIC, phone, money, date, duration and percent; the model finds names, organisations,
locations, roles and items; a role list adds roles; clean-up rules remove clear errors; rules build relations, slots and
obligations.

## 5. Results (F1, not accuracy)

### 5.1 Stage 1, clause starts
Measured with the **earlier tuned split settings** (see section 7).

| System | S-EN | S-MIX | S-UR-a | S-UR-b | S-CUAD |
|---|---|---|---|---|---|
| Rules only | 0.430 | 0.555 | 0.800 | 0.408 | 0.671 |
| Rules + SaT splitter | 0.462 | 0.554 | 0.773 | 0.546 | 0.467 |
| Line tagger, text only | 0.839 | 0.861 | 0.926 | 0.916 | 0.338 |
| **Line tagger with layout** | **0.845** | **0.857** | **0.958** | **0.920** | **0.301** |
| Line tagger + SaT | 0.639 | 0.730 | 0.902 | 0.829 | 0.388 |

**Reading it:** the model is far better than rules on generated documents; layout adds little; extra SaT splitting
hurts; on real long contracts the model is poor, although those answers were themselves made by rules.

### 5.2 Stage 2, micro F1
| System | WikiANN-ur | InLegalNER | D1 | N7 | N4 |
|---|---|---|---|---|---|
| Rules and lists only | 0.000 | 0.176 | 0.394 | 0.411 | 0.437 |
| English-only model | 0.336 | 0.851 | 0.768 | 0.734 | 0.786 |
| + Urdu data | 0.880 | 0.419 | 0.938 | 0.705 | 0.250 |
| **Final model** | **0.868** | **0.849** | **0.936** | **0.897** | **0.774** |

Final model by type: WikiANN-ur LOCATION 0.885, ORG 0.861, PERSON 0.860. InLegalNER PERSON 0.914, ORG 0.804,
LOCATION 0.727, DATE 0.709. D1 is weak on DURATION (0.09), ROLE (0.30) and PERCENT (0.46).
Full tables: `RESULTS.md`.

**Reading it:** the final model is the best all-round choice, not the best on every set. After the clean-up rules, N4
fell from 0.813 to 0.774, mainly because fewer MONEY, PERSON and DURATION labels were matched.

### 5.3 Other tests
| Test | Result |
|---|---|
| MultiLegalSBD sentence splitting | SaT 0.904, punctuation rules 0.708 (does not test the trained models) |
| Noise 0% to 20%, NER | WikiANN-ur 0.851 to 0.744; InLegalNER 0.860 to 0.750; N7 0.898 to 0.820 |
| Noise 0% to 20%, clauses | Nearly flat; this does not prove robustness to real OCR errors |
| CPU speed, very small sample, before later fixes | median 63 s per document (original), 39 s (int8) |
| Code tests | 95 passed at the last run; they do not test the trained models' quality |

## 6. End-to-end and real files
- Colab: 20 mock files and 4 real files; all 24 matched the output format and kept all input text.
- This PC: the 4 real files gave the same checked results as Colab (with the earlier split settings).
- Real files have **no answer key**, so no accuracy is known for them.

After restoring the default split settings, both stages were rerun on this PC:

| File | Clauses before -> after | Entities before -> after |
|---|---|---|
| Employment contract | 50 -> 50 | 106 -> 106 |
| Sale agreement and forms | 72 -> 86 | 78 -> 82 |
| Rental agreement | 18 -> 19 | 46 -> 46 |
| Urdu agreement | 5 -> 6 | 49 -> 48 |
| Urdu photo file (page-text format) | 1 -> 6 | 50 -> 48 |

All passed the format, position and no-text-lost checks. Whether the added splits are all correct has not been checked.

## 7. Problems found and fixes
| Problem | Fix |
|---|---|
| Colab limits and disconnects | Progress saved to Drive and resumed |
| Planned translation model copied English | Different NLLB model plus quality checks |
| SaT cut sentences at line breaks, and lowered scores | Fixed, then turned off by default |
| Wrong start/end dates and notice periods | Stricter rules |
| Titles and blank fields tagged as people or money | Filters |
| Missed two-month notice, hours, `%50` | Regex extended |
| Addresses linked to the father | Linked to the person described |
| Second OCR format gave an empty result | Reader accepts both; empty input is now an error |
| Five numbered clauses merged into one | Split settings returned to defaults. The model still missed those starts; rules split them |

| Missing Urdu and English details: areas, record numbers, aliases, parties, shares, obligations | Version 1.1.0 rules and `summary` (see `DECISIONS.md`); no retraining |

## 8. Honest assessment
Sections 5 and 6 describe version 1.0.0. Version 1.1.0 changes stage 2 output and the opening and closing sections of stage 1;
benchmark scores were not re-measured.

**Strengths:** a complete two-stage pipeline that runs locally; handles English and Urdu; never drops input text; many
roles, names and organisations are found; results can be traced to positions in the input.

**Weaknesses:** rule-based parties and obligations can miss unusual wording; OCR errors stay; forms split badly; poor clause
score on real long contracts.

**Validity of the scores:**
- No hand-checked Pakistani test set exists, so real-world accuracy is unknown.
- Much data is synthetic, translated or automatically labelled.
- 487 (validation) and 455 (test) exact sentences are shared with the mixed NER training file.
- S-UR-b validation and test share one pool of source clauses.
- Rules and split settings were changed after looking at outputs.
- Some text and a role list written with AI help are in the training data (`DATA_CARD.md`).

**Not done:** comparison encoders from the plan (Legal-BERT, mDeBERTa, MuRIL, GLiNER baseline); accuracy of converted
values, slots and relations; re-scoring stage 1 with the new settings; a test on a second computer.

## 9. Next steps
1. Get new, filled-in real documents and agree correct answers, then measure.
2. Re-run the stage 1 tests with the current settings.
3. Remove shared sentences and development-written text, then retrain.
4. Improve forms and obligations.
