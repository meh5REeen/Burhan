"""
Correct the Urdu reference text of the OCR test set (local web page).

    python -m backend.modules.document_intelligence.tests.label_tool
    -> open http://127.0.0.1:8012

Each Urdu page shows the page image beside an OCR draft. Read the draft word by word
against the image, fix every mistake, then press "Save as checked" (Ctrl+S).
Moving to another page keeps your edits, saved as not checked.
Only checked pages are scored by the benchmark. Changes are written straight to
data/document_intelligence/testset/manifest.json (scan and photo copies of a page
take its text automatically).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from .build_testset import MANIFEST, OUT, ROOT

FONT = ROOT / "data" / "document_intelligence" / "fonts" / "Jameel Noori Nastaleeq Regular.ttf"
app = FastAPI(title="OCR test set: correct Urdu text")


def load() -> list[dict]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def save(entries: list[dict]) -> None:
    tmp = MANIFEST.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, MANIFEST)


def pages() -> list[dict]:
    return [e for e in load() if e["lang"] == "urdu" and e["condition"] == "clean"]


class Update(BaseModel):
    text: str
    verified: bool


@app.get("/api/pages")
def api_pages():
    return [{"id": e["id"], "source": e["source"], "split": e["split"], "verified": e["verified"],
             "has_draft": bool(e["text"])} for e in pages()]


@app.get("/api/pages/{pid}")
def api_page(pid: str):
    for e in pages():
        if e["id"] == pid:
            return e
    raise HTTPException(404, "No such page")


@app.put("/api/pages/{pid}")
def api_update(pid: str, u: Update):
    entries = load()
    found = False
    for e in entries:
        if e["page_id"] == pid:  # the clean page and its scan / photo copies
            e["text"], e["verified"] = u.text.strip(), u.verified
            found = True
    if not found:
        raise HTTPException(404, "No such page")
    save(entries)
    return {"ok": True}


@app.get("/img/{pid}")
def img(pid: str):
    e = api_page(pid)
    return FileResponse(OUT / e["image"])


@app.get("/font.ttf")
def font():
    return FileResponse(FONT)


PAGE = """<!doctype html><meta charset="utf-8"><title>Correct Urdu text</title>
<style>
@font-face{font-family:Nastaleeq;src:url(/font.ttf)}
*{box-sizing:border-box}body{margin:0;font:14px system-ui,sans-serif;color:#17202b;background:#f4f6f8;height:100vh;display:flex;flex-direction:column}
header{display:flex;gap:12px;align-items:center;padding:10px 16px;background:#fff;border-bottom:1px solid #dde2e8;flex-wrap:wrap}
header b{font-size:15px}select,button{font:inherit;padding:6px 10px;border-radius:6px;border:1px solid #c8cfd8;background:#fff}
button.primary{background:#0f6c74;color:#fff;border-color:#0f6c74}#status{color:#5b6675}
main{flex:1;display:grid;grid-template-columns:1fr 1fr;min-height:0}
#imgpane{overflow:auto;background:#e9ecf0;border-right:1px solid #dde2e8}#imgpane img{display:block;width:100%}
textarea{width:100%;height:100%;border:0;padding:16px 20px;resize:none;font-family:Nastaleeq,'Noto Nastaliq Urdu',serif;font-size:22px;line-height:2.1;direction:rtl;outline:none}
.tip{font-size:12px;color:#5b6675;padding:6px 16px;background:#fff8e1;border-bottom:1px solid #eedfa8}
</style>
<header><b>Correct Urdu reference text</b>
<select id="pick"></select>
<button id="prev">Previous</button><button id="next">Next</button>
<button id="zin">Zoom +</button><button id="zout">Zoom -</button>
<button id="saveDraft">Save, not checked</button><button class="primary" id="saveOk">Save as checked (Ctrl+S)</button>
<span id="status"></span></header>
<div class="tip">The text on the right is an OCR draft. Compare it with the image word by word and fix every error, including numbers.
Keep one line of text per line on the page. Leave out stamps, signatures and page numbers. Don't trust the draft: it is what we are testing.</div>
<main><div id="imgpane"><img id="img"></div><textarea id="txt" spellcheck="false"></textarea></main>
<script>
let list=[],cur=0,zoom=1,dirty=false;const fit=()=>$('img').style.width=(zoom*100)+'%';const $=id=>document.getElementById(id);
async function loadList(){list=await (await fetch('/api/pages')).json();
 $('pick').innerHTML=list.map((p,i)=>`<option value="${i}">${p.verified?'✓':'·'} ${p.source} [${p.split}]</option>`).join('');
 const done=list.filter(p=>p.verified).length;$('status').textContent=`${done} of ${list.length} checked`;}
async function show(i){if(dirty){await fetch('/api/pages/'+list[cur].id,{method:'PUT',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({text:$('txt').value,verified:false})});dirty=false;await loadList();}cur=Math.max(0,Math.min(list.length-1,i));$('pick').value=cur;
 const p=await (await fetch('/api/pages/'+list[cur].id)).json();$('txt').value=p.text;dirty=false;
 $('img').src='/img/'+p.id;fit();}
async function save(ok){const r=await fetch('/api/pages/'+list[cur].id,{method:'PUT',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({text:$('txt').value,verified:ok})});if(!r.ok){$('status').textContent='Save failed: '+r.status;return}
 dirty=false;const keep=cur;await loadList();$('status').textContent+=ok?' · saved as checked':' · saved';if(ok)show(keep+1);else $('pick').value=keep;}
$('txt').oninput=()=>dirty=true;$('pick').onchange=e=>show(+e.target.value);
$('prev').onclick=()=>show(cur-1);$('next').onclick=()=>show(cur+1);
$('zin').onclick=()=>{zoom*=1.25;fit()};$('zout').onclick=()=>{zoom=Math.max(1,zoom/1.25);fit()};
$('saveDraft').onclick=()=>save(false);$('saveOk').onclick=()=>save(true);
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key==='s'){e.preventDefault();save(true)}});
loadList().then(()=>{const i=list.findIndex(p=>!p.verified);show(i<0?0:i)});
</script>"""


@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8012")))
