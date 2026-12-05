"""Build BURHAN_FINALIZE.ipynb: no training. Loads the trained models from Drive, runs both stages,
tunes thresholds, runs all evaluations and the ONNX export. The current code is embedded as a zip.
Run from the repository root:  python -m backend.modules.nlp.training.make_finalize_notebook [output_dir]
(default output: backend/modules/nlp/training/notebooks/)."""
import json
from backend.modules.nlp.training import _notebook_common as nc

cells = []
def code(t): cells.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": t.splitlines(True)})
def md(t): cells.append({"cell_type": "markdown", "metadata": {}, "source": t.splitlines(True)})

md("""# BURHAN - FINALIZE (no training)
Uses your trained models on Google Drive. Set **Runtime > Change runtime type > T4 GPU**, then **Run all**.
Use the same Google account that holds `burhan_data` and `burhan_artifacts`.
If it disconnects, just Run all again: finished sections are skipped.""")
code("# 0. unpack the code\nimport base64\nopen('/content/burhan_repo.zip','wb').write(base64.b64decode('"
     + nc.repo_zip_b64() + "'))")
code("""# 1. Drive, packages, and a check that the trained models are there
from google.colab import drive
drive.mount('/content/drive')
import os, zipfile, shutil
os.chdir('/content')
shutil.rmtree('/content/burhan', ignore_errors=True)
zipfile.ZipFile('/content/burhan_repo.zip').extractall('/content/burhan')
os.chdir('/content/burhan')
for d, name in (('backend/modules/nlp/training/data', 'data'), ('backend/modules/nlp/artifacts', 'artifacts')):   # both live on Drive
    persist = f'/content/drive/MyDrive/burhan_{name}'
    assert os.path.isdir(persist), persist + ' not found: use the Google account that holds your training files'
    if os.path.exists(d) and not os.path.islink(d): shutil.rmtree(d)
    if not os.path.islink(d): os.symlink(persist, d)
cache = '/content/drive/MyDrive/burhan_resources_v2'
if os.path.isdir(cache):
    for f in os.listdir(cache): shutil.copy(cache + '/' + f, 'backend/modules/nlp/resources/' + f)
for m in ('line_tagger', 'line_tagger_text', 'ner', 'ner_b1', 'ner_b2'):
    assert os.path.exists(f'backend/modules/nlp/artifacts/{m}/model.pt'), f'missing trained model: backend/modules/nlp/artifacts/{m}/model.pt'
print('all 5 trained models found')
# Once only: set aside results made before the rule and splitting fixes, so they are computed again.
os.makedirs('backend/modules/nlp/training/data/final', exist_ok=True)
if not os.path.exists('backend/modules/nlp/training/data/final/.fixes_v2'):
    os.makedirs('backend/modules/nlp/training/data/final_before_fixes', exist_ok=True)
    for n in ('tune', 'e2e', 'ablation_seg', 'ablation_ner', 'noise', 'errors'):
        if os.path.exists(f'backend/modules/nlp/training/data/final/{n}.json'):
            shutil.move(f'backend/modules/nlp/training/data/final/{n}.json', f'backend/modules/nlp/training/data/final_before_fixes/{n}.json')
    open('backend/modules/nlp/training/data/final/.fixes_v2', 'w').close()
    print('old results moved to backend/modules/nlp/training/data/final_before_fixes')
!pip -q install pytorch-crf==0.7.2 seqeval rapidfuzz pyyaml jsonschema nltk wtpsplit sentencepiece 'datasets<5' pytest edlib onnx onnxruntime matplotlib
!python -m pytest -q backend/modules/nlp/tests | tail -3""")
code("""# 2. Tune thresholds on validation data, then run BOTH STAGES end to end with your trained models
!python -m backend.modules.nlp.evaluation.finalize --only tune e2e""")
code("""# 3. Look at the two outputs for one document
import json, glob
f = sorted(glob.glob('backend/modules/nlp/training/data/final/stage1_segmentation/*.json'))[0]
s1 = json.load(open(f, encoding='utf-8'))
s2 = json.load(open(f.replace('stage1_segmentation', 'stage2_ner'), encoding='utf-8'))
print('STAGE 1 (clause segmentation):', len(s1['clauses']), 'clauses')
for c in s1['clauses'][:6]: print(' ', c['clause_id'], c['number'], '|', c['text'][:90].replace(chr(10), ' '))
print('\\nSTAGE 2 (NER):', len(s2['entities']), 'entities')
for e in s2['entities'][:20]: print(' ', e['type'], '|', e['text'], '|', e['value'], '|', e['source'])
print('\\nslots:', {k: v['value'] for k, v in s2['slots'].items() if v})""")
code("""# 4. All required evaluations: ablations, human-labelled sets, noise curves, error analysis (about 30-60 min)
!python -m backend.modules.nlp.evaluation.finalize --only ablation_seg ablation_ner msbd noise errors""")
code("""# 5. ONNX int8 export + CPU speed test
!python -m backend.modules.nlp.evaluation.finalize --only onnx report""")
code("""# 6. Download all results (zip is made on Colab's local disk; a copy of everything stays in burhan_data/final)
!rm -f /content/burhan_final.zip
!cd /content/burhan/backend/modules/nlp/training/data/final && zip -qr /content/burhan_final.zip .
!cd /content/burhan && zip -qr /content/burhan_final.zip backend/modules/nlp/artifacts/thresholds.json backend/modules/nlp/artifacts/*/train_log.json backend/modules/nlp/artifacts/*/config.json backend/modules/nlp/resources
!ls -la /content/burhan_final.zip backend/modules/nlp/training/data/final
from google.colab import files
files.download('/content/burhan_final.zip')""")

nb = {"cells": cells, "metadata": {"accelerator": "GPU", "kernelspec": {"name": "python3", "display_name": "Python 3"}},
      "nbformat": 4, "nbformat_minor": 5}
out = nc.output_dir() / "BURHAN_FINALIZE.ipynb"
out.write_text(json.dumps(nb), encoding="utf-8")
print(out, out.stat().st_size, "bytes; embedded files:", len(nc.zipfile.ZipFile(nc.io.BytesIO(nc.repo_zip())).namelist()))
