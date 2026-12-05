# Defence notes

Answers use only what was measured. Several claims in the implementation plan turned out not to hold; they are corrected
here. Read `DATA_CARD.md` and `RESULTS.md` first.

## Design decisions

| Decision | Reason | What was measured here |
|---|---|---|
| XLM-RoBERTa base, not Legal-BERT | Legal-BERT is trained on English legal text and is not suited to Urdu; XLM-R covers Urdu and English. Base size fits a free GPU. | Legal-BERT was **not** run on this data. |
| Rules plus a line tagger | Rules handle clear numbering; the model handles unnumbered or damaged text. | Rules only: S-EN 0.430, S-MIX 0.555, S-UR-b 0.408. With tagger: 0.845, 0.857, 0.920. On S-CUAD rules score higher (0.671 vs 0.301), but its labels come from the rules. |
| Layout features | Spacing and indent can mark clause starts. | Little gain over text only (S-EN 0.845 vs 0.839; S-MIX 0.857 vs 0.861). Training layout was synthetic. |
| Lines are only grouped | Segmentation cannot delete or rewrite text. | The no-text-lost check passed on 24 of 24 end-to-end files (20 generated, 4 real). |
| SaT splitting off by default | It lowered clause F1. | Validation: 0.924 without, 0.817 with. On MultiLegalSBD (sentences, not clauses) SaT scored 0.904 vs 0.708 for punctuation. |
| Regex for fixed formats | Predictable and gives converted values. | Value accuracy was not measured. |
| CRF head | Prevents invalid tag sequences. | No with/without CRF experiment was run in isolation. |
| Training data from mixed sources | There is no labelled Pakistani contract corpus. | NER micro F1, English-only vs final: WikiANN-ur 0.336 to 0.868; InLegalNER 0.851 to 0.849; N7 0.734 to 0.897. |
| Local models | Documents do not leave the machine. First use downloads the public base model once. | See the speed numbers below. |

## Likely questions

**Is your data real?** Only partly. CUAD, LEDGAR, WikiANN and InLegalNER are text from real sources. D1 is synthetic by its
authors. Much data was generated, translated or labelled by code and models. A few strings and a role seed list were
written during development with AI assistance.

**Are your test sets gold standard?** Do not claim that. WikiANN's labels are listed as machine-generated. InLegalNER and
MultiLegalSBD publish annotated data whose annotation method was not checked here. There is no hand-checked Pakistani set.

**How accurate is it?** There is no single accuracy figure. NER micro F1 is 0.868 on WikiANN-ur and 0.849 on InLegalNER.
Clause F1 is 0.845 to 0.958 on generated clean sets and 0.301 on S-CUAD. On four real files there is no answer key; we
saw useful results and also clear errors.

**Is there data leakage?** Yes, some: 487 and 455 exact sentences shared between mixed NER training and validation /
test files, and S-UR-b validation and test share source clauses. The plan's zero-overlap target was not met.

**Did you tune on test data?** The splitter choice used validation data. Stage 1 now uses the plan's default split
settings; this was changed after one Urdu file was split wrongly, and clause scores were not re-measured afterwards. But rules were changed after
reading outputs on end-to-end documents and four real files, so those files are not independent tests.

**What happens with bad OCR?** With 20% added character errors, NER micro F1 fell from 0.851 to 0.744 (WikiANN-ur), 0.860
to 0.750 (InLegalNER) and 0.898 to 0.820 (N7). Clause F1 stayed nearly flat, which may only mean the noise misses the
cues the model uses. Real OCR errors were not measured.

**Why did N4 get worse after your last change?** Clean-up rules drop money and durations without a number and names made
only of titles or roles. N4 F1 fell from 0.813 to 0.774. We kept the rules because they removed clear errors on real
files; the removed N4 cases were not inspected.

**Is it fast?** On 2 CPU cores, with only 3 timed documents and before the last rule fixes, the median was 63 s per
document with PyTorch and 39 s with int8 ONNX. The shipped pipeline uses PyTorch. A GPU is much faster but was not timed.

**Can it be used commercially?** Not without a licence review: NLLB is non-commercial, the D1 card mentions
academic / non-commercial use, and other licences were not rechecked.

**Why not a hosted large language model?** The project keeps documents on its own machine. No comparison was run.

## Limitations to state
No hand-checked Pakistani contract test set; synthetic and machine-made data; leakage; weak results on long real
contracts and on blank forms; unreliable obligations and sparse English relations; value, slot and relation quality not
measured; planned comparison encoders not trained; Roman Urdu and handwriting out of scope.
