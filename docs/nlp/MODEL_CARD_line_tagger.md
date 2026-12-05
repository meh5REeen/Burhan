# Model card: line tagger (stage 1, clause segmentation)

## What it does
Labels each OCR line `B` (clause start), `I` (inside), `H` (heading) or `O` (noise). Rules for clause numbering and the
model's probabilities are then merged into clauses. Every input line ends up in exactly one clause or noise segment.

## Model
- Base: `FacebookAI/xlm-roberta-base`; input is the previous, current and next line.
- 9 extra line features (numbering, shape and, when line boxes exist, layout).
- Head: linear (768 + 9 to 256), GELU, dropout, linear to 4 labels.
- Training: 3 epochs, batch 32, learning rate 2e-5, class weights B 2, H 2, I 1, O 1, seed 42, mixed precision.
  Weights are saved in 16-bit floating point (`model.pt`, about 531 MB).
- Selection: best validation boundary F1 (0.959, 0.965, 0.971 by epoch), computed on the first 600 validation documents,
  so the Urdu sets are under-represented in it.
- Merge settings (`backend/modules/nlp/artifacts/thresholds.json`) are the plan's defaults. Tuned values were used for the scores below and
  gave validation F1 0.922 against 0.921 for the defaults; they were dropped because they stopped rules from splitting
  on a clear clause number (see `DECISIONS.md`). **The scores below were not re-measured with the defaults.**

## Clause-boundary F1 on test sets (no extra sentence splitting)

| Test set | Documents | Clean F1 | Noisy F1 |
|---|---|---|---|
| S-EN | 258 / 242 | 0.845 | 0.863 |
| S-MIX | 60 | 0.857 | not made |
| S-UR-a (very small) | 6 / 9 | 0.958 | 0.984 |
| S-UR-b | 131 / 119 | 0.920 | 0.929 |
| S-CUAD (labels from rules) | 15 | **0.301** | not made |

All but S-CUAD are generated documents built like the training data, so these numbers are optimistic. A text-only
version scored within 0.001 to 0.005 of the layout model on S-EN, S-MIX and S-UR-b, so layout added little there.

## Known weaknesses
- Poor agreement with the rule-made labels on long real contracts (S-CUAD); it mostly predicts **extra** boundaries.
- On real files: forms with many blank fields are split badly; two numbered clauses separated by form fields were merged;
  some headings were attached to the previous clause; Roman list markers on their own line attached to the wrong text.
- There is no hand-checked measure on real Pakistani documents.

## Intended use
A first-pass clause splitter whose output a person can check. Not for legal decisions.
