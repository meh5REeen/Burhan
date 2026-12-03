"""Generate notebooks/burhan_kaggle.ipynb: the same pipeline for a Kaggle GPU notebook (no Google Drive).
Everything lives in /kaggle/working (kept as notebook output). Translation / weak-label stages checkpoint to disk."""
import base64
import json
from pathlib import Path

cells = []
def md(t): cells.append({"cell_type": "markdown", "metadata": {}, "source": t.splitlines(True)})
def code(t): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": t.splitlines(True)})

zb = base64.b64encode(open("burhan_repo.zip", "rb").read()).decode()
code("import base64\nopen('/kaggle/working/burhan_repo.zip','wb').write(base64.b64decode('" + zb + "'))")
md("# BURHAN clause segmentation + NER (Kaggle GPU). Turn Internet ON and pick a GPU in the notebook settings.")
code("""import os, zipfile, shutil
os.chdir('/kaggle/working')
if not os.path.exists('/kaggle/working/burhan'):
    zipfile.ZipFile('/kaggle/working/burhan_repo.zip').extractall('/kaggle/working/burhan')
os.chdir('/kaggle/working/burhan')
for d in ('data/raw', 'data/processed', 'data/ocr_inputs', 'artifacts'): os.makedirs(d, exist_ok=True)
!nvidia-smi | head -15
!pip -q install pytorch-crf==0.7.2 seqeval edlib rapidfuzz pyyaml jsonschema nltk gliner wtpsplit sentencepiece 'datasets<5' pytest
!python -m pytest -q tests | tail -3""")
code("""# 1. DOWNLOAD public datasets
!test -d data/raw/d1_urdu_legal_ner || python -m data_build.download d1
!test -d data/raw/d2_ledgar || python -m data_build.download d2
!test -d data/raw/d4_wikiann_ur || python -m data_build.download d4
!test -d data/raw/d3_cuad || python -m data_build.download d3
!test -d data/raw/d6_multilegalsbd || python -m data_build.download d6
!find data/raw/d3_cuad -name '*.txt' | head -3""")
code("""# 2. Parse D1 / WikiANN (D5 InLegalNER is gated: skipped unless access is granted)
!test -f data/processed/ner/n1_train.jsonl || python -m data_build.parsers d1
!test -f data/processed/ner/n2_train.jsonl || python -m data_build.parsers d4
!python -m data_build.download d5 && python -m data_build.parsers d5 || echo D5-skipped""")
code("""# 3. Mine lexicons (NLLB)
!test -f resources/headings_ur.yaml || python -m data_build.mine_lexicons || echo mine-failed""")
code("""# 4. Weak labels N4 (GLiNER), checkpointed every 500 sentences
!test -f data/processed/ner/n4_train.jsonl || python -m data_build.weak_label || echo weak-failed""")
code("""# 5. Translation jobs (checkpointed every 100 sentences; finished jobs are skipped)
!test -f data/processed/translated/ledgar_ur.jsonl || python -m data_build.translate ledgar --limit 6000
!test -f data/processed/ner/n5_train.jsonl || python -m data_build.translate n5 --limit 25000
!test -f data/processed/ner/n6_train.jsonl || python -m data_build.translate n6 --limit 8000""")
code("""# 6. Segmentation sets + mention replacement + final NER mix + mock OCR
!python -m data_build.build_seg
!python -m data_build.mention_replace
!python -m data_build.build_ner
!python -m data_build.make_mock_ocr""")
code("""# 7. Baseline B0
!python -m eval.seg_eval --segmenter rules --out docs/results_seg_B0.json
!python -m eval.ner_eval --out docs/results_ner_B0.json""")
code("""# 8. SMOKE TEST of both training scripts on tiny data (fails fast if there is a bug)
!python -m train.train_line_tagger --out artifacts/smoke_lt --max-lines 300
!python -m train.train_ner --out artifacts/smoke_ner --epochs 1 --max-train 200
!python -m train.train_ner --out artifacts/smoke_ner_crf --crf --epochs 1 --max-train 200""")
code("""# 9. Line tagger: B2 (text) then B3 (layout)
!test -f artifacts/line_tagger_text/model.pt || python -m train.train_line_tagger --out artifacts/line_tagger_text --max-lines 80000
!test -f artifacts/line_tagger/model.pt || python -m train.train_line_tagger --out artifacts/line_tagger --layout --max-lines 80000""")
code("""# 10. NER: B1 English-only, B2 +Urdu, B3 full + CRF
!test -f artifacts/ner_b1/model.pt || python -m train.train_ner --out artifacts/ner_b1 --train-files data/processed/ner/n4_train.jsonl --val-files data/processed/ner/n4_val.jsonl --epochs 3 --max-train 30000
!test -f artifacts/ner_b2/model.pt || python -m train.train_ner --out artifacts/ner_b2 --train-files data/processed/ner/n1_train.jsonl data/processed/ner/n2_train.jsonl --val-files data/processed/ner/n2_val.jsonl --epochs 3 --max-train 30000
!test -f artifacts/ner/model.pt || python -m train.train_ner --out artifacts/ner --crf --max-train 60000""")
code("""# 11. Evaluate
!python -m eval.seg_eval --models-dir artifacts --out docs/results_seg_B3.json
!python -m eval.ner_eval --models-dir artifacts --out docs/results_ner_B3.json""")
code("""# 12. Package everything that matters (outputs stay in /kaggle/working)
!rm -rf artifacts/smoke_*
!zip -qr /kaggle/working/burhan_outputs.zip artifacts docs/results_*.json resources/*.yaml data/ocr_inputs data/processed/ner/*stats.json data/processed/ner/leakage_report.json data/processed/seg/stats.json""")
nb = {"cells": cells, "metadata": {"kernelspec": {"name": "python3", "display_name": "Python 3", "language": "python"},
                                    "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
Path("notebooks/burhan_kaggle.ipynb").write_text(json.dumps(nb))
