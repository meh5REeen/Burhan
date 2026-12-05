"""
    python -m backend.modules.document_intelligence.tests.measure_scan_robustness

Surya engine: how much does the output change when the page is scan-like instead of clean?
Compares each scan page's output with the clean page's draft (both unverified)."""
import json, sys, time

from PIL import Image
from ..services.ocr_pipeline import DocumentOCRPipeline
from .benchmark_ocr import score
from .build_testset import MANIFEST, OUT

m = json.loads(MANIFEST.read_text(encoding="utf-8"))
clean = {e["page_id"]: e for e in m if e["lang"] == "urdu" and e["condition"] == "clean"}
scans = [e for e in m if e["lang"] == "urdu" and e["condition"] == "scan"]
pipe = DocumentOCRPipeline(); pipe.warm_up("surya")
out = []
for e in scans:
    t = time.time()
    text = pipe.ocr_image(Image.open(OUT / e["image"]), ocr_engine="surya").text
    s = score(clean[e["page_id"]]["text"], text)
    out.append({"id": e["id"], "split": e["split"], **s, "seconds": round(time.time() - t, 1)})
    print(e["id"], s, flush=True)
pipe._surya.close()
json.dump(out, open(OUT / "robustness_surya.json", "w", encoding="utf-8"), indent=1)
n = len(out)
print("AVG change CER", sum(o["cer"] for o in out) / n, "WER", sum(o["wer"] for o in out) / n,
      "s/page", sum(o["seconds"] for o in out) / n, "n", n)
