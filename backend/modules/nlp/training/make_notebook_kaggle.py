"""Generate burhan_kaggle.ipynb: the same pipeline for a Kaggle GPU notebook (no Google Drive).
Run from the repository root:  python -m backend.modules.nlp.training.make_notebook_kaggle [output_dir]
(default output: backend/modules/nlp/training/notebooks/). The notebook embeds a zip of backend/modules/nlp.
Everything lives in /kaggle/working (kept as notebook output). Translation / weak-label stages checkpoint to disk."""
import json
from backend.modules.nlp.training import _notebook_common as nc

cells = []
def md(t): cells.append({"cell_type": "markdown", "metadata": {}, "source": t.splitlines(True)})
def code(t): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": t.splitlines(True)})

zb = nc.repo_zip_b64()
code("import base64\nopen('/kaggle/working/burhan_repo.zip','wb').write(base64.b64decode('" + zb + "'))")
md("# BURHAN clause segmentation + NER (Kaggle GPU). Turn Internet ON and pick a GPU in the notebook settings.")
code("""import os, zipfile, shutil
os.chdir('/kaggle/working')
if not os.path.exists('/kaggle/working/burhan'):
    zipfile.ZipFile('/kaggle/working/burhan_repo.zip').extractall('/kaggle/working/burhan')
os.chdir('/kaggle/working/burhan')
for d in ('backend/modules/nlp/training/data/raw', 'backend/modules/nlp/training/data/processed', 'backend/modules/nlp/training/data/ocr_inputs', 'backend/modules/nlp/artifacts'): os.makedirs(d, exist_ok=True)
!nvidia-smi | head -15
!pip -q install pytorch-crf==0.7.2 seqeval edlib rapidfuzz pyyaml jsonschema nltk gliner wtpsplit sentencepiece 'datasets<5' pytest
!python -m pytest -q backend/modules/nlp/tests | tail -3""")
code("""# 1. DOWNLOAD public datasets
!test -d backend/modules/nlp/training/data/raw/d1_urdu_legal_ner || python -m backend.modules.nlp.training.data_build.download d1
!test -d backend/modules/nlp/training/data/raw/d2_ledgar || python -m backend.modules.nlp.training.data_build.download d2
!test -d backend/modules/nlp/training/data/raw/d4_wikiann_ur || python -m backend.modules.nlp.training.data_build.download d4
!test -d backend/modules/nlp/training/data/raw/d3_cuad || python -m backend.modules.nlp.training.data_build.download d3
!test -d backend/modules/nlp/training/data/raw/d6_multilegalsbd || python -m backend.modules.nlp.training.data_build.download d6
!find backend/modules/nlp/training/data/raw/d3_cuad -name '*.txt' | head -3""")
code("""# 2. Parse D1 / WikiANN (D5 InLegalNER is gated: skipped unless access is granted)
!test -f backend/modules/nlp/training/data/processed/ner/n1_train.jsonl || python -m backend.modules.nlp.training.data_build.parsers d1
!test -f backend/modules/nlp/training/data/processed/ner/n2_train.jsonl || python -m backend.modules.nlp.training.data_build.parsers d4
!python -m backend.modules.nlp.training.data_build.download d5 && python -m backend.modules.nlp.training.data_build.parsers d5 || echo D5-skipped""")
code("""# 3. Mine lexicons (NLLB)
!test -f backend/modules/nlp/resources/headings_ur.yaml || python -m backend.modules.nlp.training.data_build.mine_lexicons || echo mine-failed""")
code("""# 4. Weak labels N4 (GLiNER), checkpointed every 500 sentences
!test -f backend/modules/nlp/training/data/processed/ner/n4_train.jsonl || python -m backend.modules.nlp.training.data_build.weak_label || echo weak-failed""")
code("""# 5. Translation jobs (checkpointed every 100 sentences; finished jobs are skipped)
!test -f backend/modules/nlp/training/data/processed/translated/ledgar_ur.jsonl || python -m backend.modules.nlp.training.data_build.translate ledgar --limit 6000
!test -f backend/modules/nlp/training/data/processed/ner/n5_train.jsonl || python -m backend.modules.nlp.training.data_build.translate n5 --limit 25000
!test -f backend/modules/nlp/training/data/processed/ner/n6_train.jsonl || python -m backend.modules.nlp.training.data_build.translate n6 --limit 8000""")
code("""# 6. Segmentation sets + mention replacement + final NER mix + mock OCR
!python -m backend.modules.nlp.training.data_build.build_seg
!python -m backend.modules.nlp.training.data_build.mention_replace
!python -m backend.modules.nlp.training.data_build.build_ner
!python -m backend.modules.nlp.training.data_build.make_mock_ocr""")
code("""# 7. Baseline B0
!python -m backend.modules.nlp.evaluation.seg_eval --segmenter rules --out backend/modules/nlp/training/data/results_seg_B0.json
!python -m backend.modules.nlp.evaluation.ner_eval --out backend/modules/nlp/training/data/results_ner_B0.json""")
code("""# 8. SMOKE TEST of both training scripts on tiny data (fails fast if there is a bug)
!python -m backend.modules.nlp.training.train.train_line_tagger --out backend/modules/nlp/artifacts/smoke_lt --max-lines 300
!python -m backend.modules.nlp.training.train.train_ner --out backend/modules/nlp/artifacts/smoke_ner --epochs 1 --max-train 200
!python -m backend.modules.nlp.training.train.train_ner --out backend/modules/nlp/artifacts/smoke_ner_crf --crf --epochs 1 --max-train 200""")
code("""# 9. Line tagger: B2 (text) then B3 (layout)
!test -f backend/modules/nlp/artifacts/line_tagger_text/model.pt || python -m backend.modules.nlp.training.train.train_line_tagger --out backend/modules/nlp/artifacts/line_tagger_text --max-lines 80000
!test -f backend/modules/nlp/artifacts/line_tagger/model.pt || python -m backend.modules.nlp.training.train.train_line_tagger --out backend/modules/nlp/artifacts/line_tagger --layout --max-lines 80000""")
code("""# 10. NER: B1 English-only, B2 +Urdu, B3 full + CRF
!test -f backend/modules/nlp/artifacts/ner_b1/model.pt || python -m backend.modules.nlp.training.train.train_ner --out backend/modules/nlp/artifacts/ner_b1 --train-files backend/modules/nlp/training/data/processed/ner/n4_train.jsonl --val-files backend/modules/nlp/training/data/processed/ner/n4_val.jsonl --epochs 3 --max-train 30000
!test -f backend/modules/nlp/artifacts/ner_b2/model.pt || python -m backend.modules.nlp.training.train.train_ner --out backend/modules/nlp/artifacts/ner_b2 --train-files backend/modules/nlp/training/data/processed/ner/n1_train.jsonl backend/modules/nlp/training/data/processed/ner/n2_train.jsonl --val-files backend/modules/nlp/training/data/processed/ner/n2_val.jsonl --epochs 3 --max-train 30000
!test -f backend/modules/nlp/artifacts/ner/model.pt || python -m backend.modules.nlp.training.train.train_ner --out backend/modules/nlp/artifacts/ner --crf --max-train 60000""")
code("""# 11. Evaluate
!python -m backend.modules.nlp.evaluation.seg_eval --models-dir backend/modules/nlp/artifacts --out backend/modules/nlp/training/data/results_seg_B3.json
!python -m backend.modules.nlp.evaluation.ner_eval --models-dir backend/modules/nlp/artifacts --out backend/modules/nlp/training/data/results_ner_B3.json""")
code("""# 12. Package everything that matters (outputs stay in /kaggle/working)
!rm -rf backend/modules/nlp/artifacts/smoke_*
!zip -qr /kaggle/working/burhan_outputs.zip backend/modules/nlp/artifacts backend/modules/nlp/training/data/results_*.json backend/modules/nlp/resources/*.yaml backend/modules/nlp/training/data/ocr_inputs backend/modules/nlp/training/data/processed/ner/*stats.json backend/modules/nlp/training/data/processed/ner/leakage_report.json backend/modules/nlp/training/data/processed/seg/stats.json""")
nb = {"cells": cells, "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
                                    "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
(nc.output_dir() / "burhan_kaggle.ipynb").write_text(json.dumps(nb))
