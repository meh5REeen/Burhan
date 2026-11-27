"""
Helper for compare_ocr_engines.py: runs Surya OCR (surya-ocr >= 0.24, the
Surya 2.5 vision-language model) and prints one JSON line:
    {image_path: {"text": ..., "seconds": ...}}

    <python with surya-ocr> _surya_runner.py img1.png img2.png ...

Surya 0.24 needs an inference server. On Windows use the llama.cpp backend:
    SURYA_INFERENCE_BACKEND=llamacpp
    LLAMA_CPP_BINARY=D:\\burhan\\tools\\llama.cpp\\llama-server.exe
(the GGUF weights datalab-to/surya-ocr-2.5-gguf are fetched from the HF cache).
"""

import json
import re
import sys
import time

from PIL import Image


def html_to_text(html: str) -> str:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html or "", "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    text = soup.get_text("\n")
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def main():
    from surya.inference import SuryaInferenceManager
    from surya.recognition import RecognitionPredictor

    manager = SuryaInferenceManager()
    rec = RecognitionPredictor(manager)
    out = {}
    for path in sys.argv[1:]:
        image = Image.open(path).convert("RGB")
        t0 = time.time()
        page = rec([image], full_page=True)[0]
        blocks = sorted((b for b in page.blocks if not b.skipped), key=lambda b: b.reading_order)
        text = "\n".join(t for t in (html_to_text(b.html) for b in blocks) if t)
        out[path] = {"text": text, "seconds": time.time() - t0}
        print(f"[surya] {path}: {len(text)} chars in {out[path]['seconds']:.1f}s", file=sys.stderr, flush=True)
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
