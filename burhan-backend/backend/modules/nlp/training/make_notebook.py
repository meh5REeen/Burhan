"""Generate burhan_colab.ipynb (data build + training + evaluation on a Colab T4).
Run from the repository root:  python -m backend.modules.nlp.training.make_notebook [output_dir]
(default output: backend/modules/nlp/training/notebooks/). The notebook embeds a zip of backend/modules/nlp.
Everything under training/data/ and artifacts/ lives on Google Drive so a runtime disconnect only loses the running stage."""
import json
from backend.modules.nlp.training import _notebook_common as nc

cells = []
def md(t): cells.append({"cell_type": "markdown", "metadata": {}, "source": t.splitlines(True)})
def code(t): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": t.splitlines(True)})

zb = nc.repo_zip_b64()
code("import base64\nopen('/content/burhan_repo.zip','wb').write(base64.b64decode('" + zb + "'))")
md("# BURHAN clause segmentation + NER (Colab T4) - CONTINUATION notebook\nAlready saved on Drive and skipped: downloads, parsed D1/WikiANN, mined lexicons, LEDGAR->Urdu translation (ledgar_ur.jsonl), Urdu->English translation (n5_train.jsonl).\nStill to do: weak labels (N4, saved in chunks), English->Urdu translation (N6, saved every 100 sentences), mention replacement, NER mix, training, evaluation.\nIf Colab disconnects: open the notebook and Run all again; it resumes from the last saved chunk.")
code("""from google.colab import drive
drive.mount('/content/drive')
import os, zipfile, shutil
os.chdir('/content')
shutil.rmtree('/content/burhan', ignore_errors=True)
zipfile.ZipFile('/content/burhan_repo.zip').extractall('/content/burhan')
os.chdir('/content/burhan')
for d, name in (('backend/modules/nlp/training/data', 'data'), ('backend/modules/nlp/artifacts', 'artifacts')):   # both live on Drive
    persist = f'/content/drive/MyDrive/burhan_{name}'
    os.makedirs(persist, exist_ok=True)
    if os.path.exists(d) and not os.path.islink(d): shutil.rmtree(d)
    os.symlink(persist, d)
import glob
if not os.path.exists('backend/modules/nlp/training/data/.v3'):   # v3: weak-label token bug fixed -> drop everything derived from the broken N4 once
    for pat in ('n4_*', 'n6_train.jsonl*', 'n7_*', 'mix_*', 'leakage_report.json'):
        for f in glob.glob('backend/modules/nlp/training/data/processed/ner/' + pat): os.remove(f)
    open('backend/modules/nlp/training/data/.v3', 'w').write('1')
os.makedirs('backend/modules/nlp/training/data/ocr_inputs', exist_ok=True)
# lexicons mined on an earlier run are kept on Drive too
os.makedirs('/content/drive/MyDrive/burhan_resources_v2', exist_ok=True)
!nvidia-smi | head -15
!pip -q install pytorch-crf==0.7.2 seqeval edlib rapidfuzz pyyaml jsonschema nltk gliner wtpsplit sentencepiece 'datasets<5' pytest
!python -m pytest -q backend/modules/nlp/tests | tail -3""")
code("""# 0. What is already on Drive (these are skipped below)
!ls -la backend/modules/nlp/training/data/processed/translated backend/modules/nlp/training/data/processed/ner | head -40
!ls -la backend/modules/nlp/artifacts | head""")
code("""# 1. DOWNLOAD public datasets
!test -d backend/modules/nlp/training/data/raw/d1_urdu_legal_ner || python -m backend.modules.nlp.training.data_build.download d1
!test -d backend/modules/nlp/training/data/raw/d2_ledgar || python -m backend.modules.nlp.training.data_build.download d2
!test -d backend/modules/nlp/training/data/raw/d4_wikiann_ur || python -m backend.modules.nlp.training.data_build.download d4
!test -d backend/modules/nlp/training/data/raw/d3_cuad || python -m backend.modules.nlp.training.data_build.download d3
!test -d backend/modules/nlp/training/data/raw/d6_multilegalsbd || python -m backend.modules.nlp.training.data_build.download d6
!find backend/modules/nlp/training/data/raw/d3_cuad | head -15""")
code("""# 2. Parse D1 / WikiANN
!test -f backend/modules/nlp/training/data/processed/ner/n1_train.jsonl || python -m backend.modules.nlp.training.data_build.parsers d1
!test -f backend/modules/nlp/training/data/processed/ner/n2_train.jsonl || python -m backend.modules.nlp.training.data_build.parsers d4
!test -f backend/modules/nlp/training/data/processed/ner/n3_train.jsonl || python -m backend.modules.nlp.training.data_build.download d5 && python -m backend.modules.nlp.training.data_build.parsers d5 || echo D5-skipped""")
code("""# 3. Mine lexicons (NLLB) - cached on Drive
import shutil, os
cache = '/content/drive/MyDrive/burhan_resources_v2'
if os.path.exists(cache + '/headings_ur.yaml'):
    for f in os.listdir(cache): shutil.copy(cache + '/' + f, 'backend/modules/nlp/resources/' + f)
else:
    !python -m backend.modules.nlp.training.data_build.mine_lexicons || echo mine-failed
    for f in ('headings_en.yaml', 'headings_ur.yaml', 'keywords_mined.yaml'):
        if os.path.exists('backend/modules/nlp/resources/' + f): shutil.copy('backend/modules/nlp/resources/' + f, cache)""")
code("""# 4. Weak labels N4 (GLiNER)
!test -f backend/modules/nlp/training/data/processed/ner/n4_train.jsonl || python -m backend.modules.nlp.training.data_build.weak_label || echo weak-failed""")
code("""# 5. Translation jobs (each skipped when finished)
!test -f backend/modules/nlp/training/data/processed/translated/ledgar_ur.jsonl || python -m backend.modules.nlp.training.data_build.translate ledgar --limit 12000
!test -f backend/modules/nlp/training/data/processed/ner/n5_train.jsonl || python -m backend.modules.nlp.training.data_build.translate n5 --limit 25000
!python -m backend.modules.nlp.training.data_build.translate n6 --limit 12000""")
code("""# 6. Segmentation sets + mention replacement + final NER mix + mock OCR
!python -m backend.modules.nlp.training.data_build.build_seg
!python -m backend.modules.nlp.training.data_build.mention_replace
!python -m backend.modules.nlp.training.data_build.build_ner
!python -m backend.modules.nlp.training.data_build.make_mock_ocr""")
code("""# 7. Baseline B0
!python -m backend.modules.nlp.evaluation.seg_eval --segmenter rules --out backend/modules/nlp/training/data/results_seg_B0.json
!python -m backend.modules.nlp.evaluation.ner_eval --out backend/modules/nlp/training/data/results_ner_B0.json""")
code("""# 8. Line tagger: B2 (text) then B3 (layout)
!test -f backend/modules/nlp/artifacts/line_tagger_text/model.pt || python -m backend.modules.nlp.training.train.train_line_tagger --out backend/modules/nlp/artifacts/line_tagger_text --max-lines 120000
!test -f backend/modules/nlp/artifacts/line_tagger/model.pt || python -m backend.modules.nlp.training.train.train_line_tagger --out backend/modules/nlp/artifacts/line_tagger --layout --max-lines 120000""")
code("""# 9. NER: B1 English-only, B2 +Urdu, B3 full + CRF
!test -f backend/modules/nlp/artifacts/ner_b1/model.pt || python -m backend.modules.nlp.training.train.train_ner --out backend/modules/nlp/artifacts/ner_b1 --train-files backend/modules/nlp/training/data/processed/ner/n3_train.jsonl backend/modules/nlp/training/data/processed/ner/n4_train.jsonl --val-files backend/modules/nlp/training/data/processed/ner/n3_val.jsonl --epochs 3 --max-train 40000
!test -f backend/modules/nlp/artifacts/ner_b2/model.pt || python -m backend.modules.nlp.training.train.train_ner --out backend/modules/nlp/artifacts/ner_b2 --train-files backend/modules/nlp/training/data/processed/ner/n1_train.jsonl backend/modules/nlp/training/data/processed/ner/n2_train.jsonl --val-files backend/modules/nlp/training/data/processed/ner/n2_val.jsonl --epochs 3 --max-train 40000
!test -f backend/modules/nlp/artifacts/ner/model.pt || python -m backend.modules.nlp.training.train.train_ner --out backend/modules/nlp/artifacts/ner --crf --max-train 80000""")
code("""# 10. Evaluate
!python -m backend.modules.nlp.evaluation.seg_eval --models-dir backend/modules/nlp/artifacts --out backend/modules/nlp/training/data/results_seg_B3.json
!python -m backend.modules.nlp.evaluation.ner_eval --models-dir backend/modules/nlp/artifacts --out backend/modules/nlp/training/data/results_ner_B3.json""")
code("""# 11. Everything is already on Drive (burhan_data, burhan_artifacts). Optional browser download of the results:
!cd /content/burhan/backend/modules/nlp/training/data && zip -qr /content/burhan/burhan_results.zip results_*.json processed/ner/leakage_report.json processed/ner/*stats.json processed/seg/stats.json
from google.colab import files
files.download('/content/burhan/burhan_results.zip')""")
nb = {"cells": cells, "metadata": {"accelerator": "GPU", "kernelspec": {"name": "python3", "display_name": "Python 3"}},
      "nbformat": 4, "nbformat_minor": 5}
(nc.output_dir() / "burhan_colab.ipynb").write_text(json.dumps(nb))
