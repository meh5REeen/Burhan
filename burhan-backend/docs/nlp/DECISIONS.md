# DECISIONS

1. **Python 3.11 venv** created because the default interpreter is 3.9 (< 3.10 required).
2. **No local GPU** -> translation, weak labelling with GLiNER and both trainings run in notebooks on Colab (spec 2.3).
3. **Partition semantics.** Clauses and noise segments tile the document by OCR line; clause `start/end` exclude the `\n` separator. Invariant = joined segment texts equal `doc_text` after removing whitespace, no overlap, in order. Sub-items (a), (i), 1.1 are separate leaf segments whose `parent_id` points to the enclosing top-level clause (the parent's own text is only its lead-in). SaT sub-sentences of a long clause: the first keeps the id, later ones have `parent_id` = that first part.
4. **Sequence check tolerance.** A top-level number that skips ahead by <= 2 is scored 0.90 (not 0.70) because OCR can eat a clause number; spec tiers otherwise unchanged. Rule-only boundary threshold is 0.90.
5. **Month fuzzy match** uses Levenshtein distance <= 1 (a transposition counts as 2).
6. **Output types** keep `CNIC` and `PHONE` as their own entity types (finer than model label `ID`).
7. **Heading lexicons** fall back to a layout heuristic (short, ALL-CAPS, no final punctuation) until `mine_lexicons.py` has produced `backend/modules/nlp/resources/headings_*.yaml`.

## Extra sentence splitting (spec B4) is off by default
Clause-boundary F1 on validation data (S-EN, S-MIX, S-UR-a, S-UR-b; 50 documents per set, 15 for S-UR-a; layout tagger):
0.924 without extra splitting, 0.817 with SaT (`sat-3l-sm`). Every set scored higher without it. The earlier test-set
ablation showed the same direction. SaT stays available with `--sat-model sat-3l-sm`. The validation sets are generated
documents.

## Rule fixes made after inspecting outputs
Made after reading model outputs on the generated end-to-end documents and on four real files (employment contract,
sale agreement, rental agreement, Urdu agreement): date and notice-period slot rules; percent sign before the number;
hyphenated and hour durations; filtering of PERSON values made only of titles/roles/form labels; MONEY and DURATION
from the tagger must contain a number; party words tagged ORG/PERSON become ROLE; address and ID relations go to the
child/spouse rather than the relative named just before; definitions without a linked entity are dropped.
These documents therefore cannot serve as an unbiased test of these rules, and NER scores computed after this change
include its effect.

## Deviations from the implementation plan
1. **N6 translation model.** The planned EasyProject NLLB checkpoint returned the English input unchanged, so
   `nllb-200-distilled-1.3B` was used, with output quality checks, early stopping and a filter on implausibly long entities.
2. **Smaller sets than planned.** S-UR-a has 254/15/15 documents (planned 4000 training documents). Translation volumes
   were reduced to fit free GPU time.
3. **Epochs.** The text-only line tagger logged 2 epochs (layout model: 3); the comparison NER models ran 3 (main: 4).
   Comparisons with them are therefore not perfectly like for like.
4. **Weights** are stored in 16-bit floating point to halve their size.
5. **Data text written during development** (closing line, title suffix, role seed list): see `DATA_CARD.md`.
6. **Regex change after viewing D1 samples:** "6,000,000 PKR روپے" and "8% فیصد" are read as single values. This raises
   D1 scores and is not independent evidence.
7. **SaT line breaks.** SaT split at every OCR line break; line breaks are now replaced by spaces before splitting.
8. **ONNX export** uses `torch.onnx.export` and `onnxruntime` dynamic int8 quantisation instead of `optimum`. The int8
   files were benchmarked only; the shipped pipeline loads the PyTorch weights.
9. **Label names corrected.** "gold" was removed from the WikiANN and InLegalNER set names: WikiANN's card says its
   annotations are machine-generated.
10. **Command line** now stops with an error when model files are missing instead of silently using rules only
    (`--rules-only` asks for that explicitly).
11. **Resources.** `headings_en.yaml`, `headings_ur.yaml` and `keywords_mined.yaml` mined on Colab are part of the code folder;
    the evaluated runs used them.

## Not done
Comparison encoders (Legal-BERT, mDeBERTa, MuRIL, GLiNER zero-shot as a baseline); value, slot and relation accuracy;
re-scoring without leaked sentences; a hand-checked test on real Pakistani documents; re-running the CPU benchmark after
the rule fixes.

## Stage 1 split settings returned to the plan's defaults
Now shipped: T_RULE 0.90, T_MODEL 0.60, T_RULE_LOW 0.60, T_MODEL_LOW 0.30, T_NOISE 0.80 (TAU unchanged at 0.5).
Previously (tuned): T_RULE 0.96, T_MODEL 0.90, T_MODEL_LOW 0.30, T_NOISE 0.80.
- **Why:** the best rule confidence for a clause number in sequence is 0.95, so T_RULE 0.96 stopped rules from ever
  splitting on a number alone. On an Urdu OCR file with one long line per clause the model gave almost no boundary
  probability and all five numbered clauses were merged into one segment.
- **Cost on validation data:** the earlier tuning run measured clause F1 0.9209 with the defaults and 0.9222 tuned.
- **Not independent:** the change was made after looking at that file.
- **Scores:** all clause scores in `RESULTS.md`, the model card and the noise and error reports were measured with the
  previous tuned values and have **not** been re-measured. NER scores on labelled sets do not use these settings.
- The tuning grid in `backend/modules/nlp/evaluation/finalize.py` no longer includes T_RULE above 0.95.

## Version 1.1.0: fuller stage 2 output, without retraining
**Why information was missing.** (1) No label or rule existed for land area, record numbers, year ranges, aliases, party
membership or shares. (2) A bug: the Urdu full stop and comma counted as letters, so phrases at the end of an Urdu sentence,
including most obligations, were never matched. (3) OCR joined words ("بابرولد"). (4) Some names fell below the confidence
cut-off or were cut by the tagger.

**What changed.**
- `ner/textutil.py`: correct word edges; joined words are separated (positions still point to the original text); sentences and
  sub-sentences.
- `ner/property_layer.py`: areas, land / building / vehicle / document numbers, mauza, year ranges, recurring dates, blank fields.
- `ner/parties.py`: full names, parent or spouse, alias, full address, and the party each person belongs to; also label-style forms
  and role words the document defines itself. These replace overlapping tagger output.
- `ner/duties.py`: duties, prohibitions, rights, exemptions, declarations and general terms with the responsible party.
- `ner/summary.py`: readable summary, built only from what was extracted.
- Stage 1: party headings before clause 1 are never noise and stay in one opening section; closing statement, signatures and
  witnesses are a section of their own.
- The trained models are unchanged.

**Evidence, and its limits.**
- Rules were developed on five filled-in documents supplied by the team and eight made-up ones, so results on those are not
  independent.
- Blind check: 50 expected facts for two further made-up documents (one English, one Urdu) were written down before the first run;
  **48 of 50** were right on that first run. The two misses were then fixed. The same assistant wrote the rules and these documents, so
  this is weaker than a test on real documents by other people.
- The benchmark scores in `RESULTS.md` were **not** re-measured. They score the tagger, regex and clean-up rules; the new party,
  property and duty rules are not part of that evaluation, and stage 1 scores predate the new section rules.
- The output format grew: new entity types, relation types, obligation fields and `summary`. Existing fields are kept.
