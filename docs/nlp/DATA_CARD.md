# Data card

**Read this first.** No Pakistani legal document in this project was labelled by hand by the team. Much of the training and
test data is **synthetic or machine-made**. Scores on it say little about real documents.

## Source datasets

| ID | Dataset | Language | Used for | What is known about it |
|---|---|---|---|---|
| D1 | `cheemasohail/Urdu-Legal_ner_corpora` | Urdu | NER training and test (N1), S-UR-a | **Synthetic**: its authors built it from templates and entity dictionaries with Python scripts; their card says 15% was checked by experts. Card licence CC BY 4.0, and the card also mentions academic / non-commercial use. |
| D2 | LEDGAR (`coastalcph/lex_glue`, config `ledgar`) | English | S-EN, S-UR-b, N4 | Contract provisions with category labels. |
| D3 | CUAD (`theatticusproject/cuad`) | English | S-CUAD, N4 | Real commercial contracts. No clause-boundary labels were used from it. |
| D4 | WikiANN Urdu (`unimelb-nlp/wikiann`, `ur`) | Urdu | NER training (N2) and test | Wikipedia sentences, not legal text. The dataset card lists the annotations as **machine-generated**. The project plan called its test split human-labelled; that could not be confirmed. |
| D5 | InLegalNER (`opennyaiorg/InLegalNER`) | English (Indian) | NER training (N3) and test | Annotated Indian court judgment text ([paper](https://arxiv.org/abs/2211.03442)). Access is gated. The annotation method was not independently checked. Only the first annotator's labels are read. |
| D6 | MultiLegalSBD (`rcds/MultiLegalSBD`) | English part | Sentence-splitter test only | Annotated legal sentences ([paper](https://arxiv.org/abs/2305.01211)). The annotation method and dataset licence were not checked. Not used for training. |

Licences of D2 to D6 should be checked again before any commercial use.

## Models used to make data
- **NLLB-200 distilled 1.3B** (`facebook/nllb-200-distilled-1.3B`, non-commercial licence): LEDGAR English to Urdu
  (S-UR-b); N5 (D1 Urdu to English); N6 (InLegalNER and N4 English to Urdu); Urdu forms of lexicon terms.
- **GLiNER** (`urchade/gliner_multi-v2.1`): one of the weak labellers for N4.

## Clause segmentation sets (documents)

| Set | How it was made | Train | Val | Test |
|---|---|---|---|---|
| S-EN | 8 to 30 LEDGAR provisions per generated agreement | 8000 | 500 | 500 |
| S-UR-a | D1 documents regrouped into clauses | 254 | 15 | 15 |
| S-UR-b | Same recipe on NLLB-translated LEDGAR | 4000 | 250 | 250 |
| S-MIX | Halves of S-EN and S-UR-a documents combined | 1000 | 60 | 60 |
| S-CUAD | Real CUAD contracts; **labels come from this project's own rules** | 66 | 14 | 15 |

Labels (`B` clause start, `I` inside, `H` heading, `O` noise) are known because code built the documents (except S-CUAD).
Code also generated line boxes (layout), numbering styles, page lines, repeated headers, stamp strings and, for about half
of the generated documents, character-level OCR-like errors (1% to 10% of characters).

## NER sets

| Set | How it was made | Planned share of the training mix |
|---|---|---|
| N1 | D1 sentences, labels mapped to this project's types | 30% |
| N2 | WikiANN Urdu; amounts, dates etc. added by regex where unlabelled | 15% |
| N3 | InLegalNER; same regex additions | 15% |
| N4 | CUAD and LEDGAR sentences, labelled by regex, role list and GLiNER (29,991 kept of 30,073; 82 conflicts dropped) | 10% |
| N5 | D1 translated to English with label projection | 10% |
| N6 | InLegalNER and N4 translated to Urdu with label projection | 10% |
| N7 | Existing sentences with names swapped for other values; IDs, dates, amounts, durations and percentages **randomly generated** (train 60,000, val 3,000, test 3,000) | 10% |

OCR-like noise was added to 30% of NER training sentences. Translated rows with implausibly long entities were removed.

## Text and word lists written during development (with AI assistance)
These are not copied from a dataset. The project plan did not allow AI-written training text, so they must be disclosed.

| Item | Where it goes | Planned instead |
|---|---|---|
| Closing line "IN WITNESS WHEREOF the parties have signed this Agreement." | S-EN documents (and S-MIX through them) | Signature lines and party names copied from CUAD. Party names are missing. |
| Word "AGREEMENT" appended to generated titles | S-EN titles | A title made from the LEDGAR category label |
| Starting list of role words in `backend/modules/nlp/resources/keywords.yaml` | Weak labels for N4, and the rule-based role tagger | Roles mined from CUAD definitions and D1 |
| Page lines, stamp words, numbering formats | Generated documents | Specified by the plan |
| Date, notice, filter and post-processing word lists in the code | Running pipeline only (not training) | Partly from the plan; extended after reading outputs |

Replacing the first three needs a data rebuild and retraining. This has not been done.

## Leakage
- Exact sentence matches between the **mixed** NER training file and the mixed validation file: **487**; and the mixed
  test file: **455**. The plan required zero. The effect on each individual test set has not been measured.
- N7 entity-value pools showed no recorded overlap between train and test.
- S-UR-b validation and test documents are drawn from the **same 10% pool** of translated provisions. Thresholds and
  the splitter setting were chosen on validation data, so S-UR-b test is not fully independent.
- D1 test sentence patterns were removed from D1 train and validation.

## Never used
No document uploaded by a user was used for training. Four documents supplied by the team were used after training to
find and fix rule errors, so they are not an independent test.
