"""
Helper for compare_ocr_engines.py: runs a Hugging Face vision-language OCR
model in its own Python environment (they pin their own library versions).

    <vlm python> _vlm_runner.py <model> <manifest.json> <out.json>

model:     paddleocr-vl | qwen3-vl
manifest:  {"images": ["a.png", "b.png", ...]}     (pages or line crops)
out:       {"a.png": {"text": ..., "seconds": ...}, ...}
"""

import json
import sys
import time

import torch
from PIL import Image

MODELS = {
    "paddleocr-vl": "PaddlePaddle/PaddleOCR-VL",
    "qwen3-vl": "Qwen/Qwen3-VL-2B-Instruct",
}
PROMPTS = {
    "paddleocr-vl": "OCR:",
    "qwen3-vl": ("Transcribe all text in this image exactly as written, in reading order. "
                 "The text may be Urdu (Nastaliq script), English, or both. Do not translate, "
                 "summarise or explain. Output only the text, one printed line per line."),
}
MAX_SIDE = 1400  # caps visual tokens so a full page fits in 6 GB of VRAM


def load(name):
    repo = MODELS[name]
    from transformers import AutoProcessor
    if name == "paddleocr-vl":
        from transformers import AutoModelForCausalLM
        model = AutoModelForCausalLM.from_pretrained(repo, trust_remote_code=True, torch_dtype=torch.bfloat16)
        model = model.to("cuda").eval()
        processor = AutoProcessor.from_pretrained(repo, trust_remote_code=True)
    else:
        from accelerate import init_empty_weights
        from accelerate.utils import set_module_tensor_to_device
        from huggingface_hub import hf_hub_download
        from safetensors import safe_open
        from transformers import AutoConfig, Qwen3VLForConditionalGeneration
        # Stream the weights to the GPU one tensor at a time. On Windows every
        # GPU allocation is also charged to system commit (RAM + page file);
        # transformers' loader holds the whole 4 GB file in RAM while filling
        # the GPU, so with a small page file it dies (access violation or OOM
        # with GPU memory still free). Streaming keeps ~1 tensor in RAM.
        with init_empty_weights():
            model = Qwen3VLForConditionalGeneration._from_config(
                AutoConfig.from_pretrained(repo), torch_dtype=torch.bfloat16)
        names = set(model.state_dict().keys())
        with safe_open(hf_hub_download(repo, "model.safetensors"), framework="pt") as fh:
            for k in fh.keys():
                # checkpoint keys "model.X" may map to the same name or a renamed one
                target = k if k in names else k.replace("model.", "model.language_model.", 1)
                if target not in names:
                    raise KeyError(f"unexpected weight {k}")
                set_module_tensor_to_device(model, target, "cuda",
                                            value=fh.get_tensor(k).to(torch.bfloat16))
                names.discard(target)
        model.tie_weights()
        names = {n for n in names if not n.startswith("lm_head")}
        if names:
            raise KeyError(f"weights missing from checkpoint: {sorted(names)[:5]}")
        model = model.to("cuda").eval()  # moves the non-weight buffers (rotary tables)
        processor = AutoProcessor.from_pretrained(repo)
    return model, processor


def read(name, model, processor, image: Image.Image, max_new_tokens: int = 2048) -> str:
    if max(image.size) > MAX_SIDE:
        image = image.copy()
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    messages = [{"role": "user", "content": [{"type": "image", "image": image},
                                             {"type": "text", "text": PROMPTS[name]}]}]
    inputs = processor.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                           return_dict=True, return_tensors="pt").to("cuda")
    with torch.no_grad():
        out = model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False,
                             repetition_penalty=1.05)  # VLMs loop on dense text without it
    gen = out[:, inputs["input_ids"].shape[1]:]
    return processor.batch_decode(gen, skip_special_tokens=True)[0].strip()


def main():
    """
    Resumable: results are written to out.json after EVERY image, and images
    already in out.json are skipped, so a stopped run continues where it left off.
    manifest may set "max_new_tokens" (default 2048; use ~256 for line crops).
    """
    import os
    name, manifest, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
    spec = json.loads(open(manifest, encoding="utf-8").read())
    images, max_tokens = spec["images"], int(spec.get("max_new_tokens", 2048))
    out = json.load(open(out_path, encoding="utf-8")) if os.path.exists(out_path) else {}
    todo = [p for p in images if p not in out]
    print(f"[{name}] {len(images) - len(todo)} done already, {len(todo)} to go "
          f"(max_new_tokens={max_tokens})", file=sys.stderr, flush=True)
    if not todo:
        return
    model, processor = load(name)
    for k, path in enumerate(todo):
        t0 = time.time()
        try:
            text = read(name, model, processor, Image.open(path).convert("RGB"), max_tokens)
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            text = ""
            print(f"[{name}] OOM on {path}", file=sys.stderr, flush=True)
        out[path] = {"text": text, "seconds": time.time() - t0}
        tmp = out_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False)
        os.replace(tmp, out_path)  # atomic: a kill never leaves a half-written file
        print(f"[{name}] {k + 1}/{len(todo)} {out[path]['seconds']:.1f}s {len(text)} chars",
              file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
