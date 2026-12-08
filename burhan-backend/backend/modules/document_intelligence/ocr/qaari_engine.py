"""
Qaari 0.1 OCR Engine — Nastaliq Urdu Specialist.

Uses the Qaari-0.1-Urdu-OCR-VL-2B-Instruct model (fine-tuned Qwen2-VL)
for high-accuracy OCR on Pakistani Nastaliq script.

Benchmarks (from HuggingFace model card):
  - WER: 0.048 (vs Tesseract: 0.352, Base Qwen2-VL: 1.823)
  - CER: 0.029
  - BLEU: 0.916
  
Supported fonts: Jameel Noori Nastaleeq, AlQalam Taj, Alvi Nastaleeq,
                 Gandhara Suls, NotoNastaliqUrdu
"""

import time
import gc
import torch
from PIL import Image
from typing import Optional

from .base import BaseOCREngine, OCRResult
from .preprocessor import ImagePreprocessor, PreprocessingConfig


class QaariOCREngine(BaseOCREngine):
    """
    OCR engine using Qaari 0.1 VLM for Nastaliq Urdu text extraction.
    
    This is a Vision-Language Model that treats OCR as a visual question
    answering task — it "reads" the image and generates text, bypassing
    the entire character segmentation problem that makes traditional OCR
    fail on Nastaliq.
    """

    def __init__(
        self,
        adapter_id: str = "oddadmix/Qaari-0.1-Urdu-OCR-VL-2B-Instruct",
        base_model_id: str = "Qwen/Qwen2-VL-2B-Instruct",
        device: str = "auto",
        torch_dtype: str = "bfloat16",
        max_new_tokens: int = 2048,
        preprocessor_config: Optional[PreprocessingConfig] = None,
        max_pixels: int = 1024 * 28 * 28,
    ):
        self.adapter_id = adapter_id
        self.base_model_id = base_model_id
        # Keep model_id for backward compat in metadata
        self.model_id = f"{base_model_id}+{adapter_id}"
        self.device = device
        self.max_new_tokens = max_new_tokens
        # Qwen2-VL turns image area into visual tokens (1 token per 28x28 px).
        # Capping pixels keeps VRAM bounded on a 6 GB GPU.
        self.max_pixels = max_pixels
        # Benchmarked on real SMEDA Urdu pages (tests/benchmark_ocr.py):
        #   custom prompt + rp 1.05   -> CER 29.6%  (best)
        #   training prompt + rp 1.0  -> CER 35.8%
        #   training prompt + rp 1.05 -> CER 48.7%
        self.use_training_prompt = False
        self.repetition_penalty = 1.05
        self._model = None
        self._processor = None
        self._preprocessor = ImagePreprocessor(preprocessor_config or PreprocessingConfig())

        # Resolve torch dtype
        dtype_map = {
            "bfloat16": torch.bfloat16,
            "float16": torch.float16,
            "float32": torch.float32,
        }
        self.torch_dtype = dtype_map.get(torch_dtype, torch.bfloat16)

    def load_model(self) -> None:
        """
        Load Qaari model and processor into memory.
        
        Qaari is a LoRA adapter fine-tuned on top of Qwen2-VL-2B-Instruct.
        We load the base model first, then apply the LoRA adapter using PEFT.
        """
        if self._model is not None:
            print("[QAARI] Model already loaded")
            return

        print(f"[QAARI] Loading base model: {self.base_model_id}")
        print(f"[QAARI] LoRA adapter: {self.adapter_id}")
        print(f"[QAARI] Device: {self.device}, Dtype: {self.torch_dtype}")
        start = time.time()

        try:
            from transformers import Qwen2VLForConditionalGeneration, AutoProcessor
            from peft import PeftModel

            # Resolve device_map explicitly. "auto" lets accelerate silently
            # offload layers to disk when VRAM looks short, which crashes
            # without a traceback on Windows. The 2B model (~4.4 GB bf16)
            # fits fully on a 6 GB GPU or in system RAM.
            if self.device == "auto":
                if torch.cuda.is_available():
                    device_map = {"": "cuda:0"}
                else:
                    print("[QAARI] [WARN] CUDA not available -- loading on CPU (slow)")
                    device_map = {"": "cpu"}
            else:
                device_map = {"": self.device}

            # Step 1: Load the base Qwen2-VL-2B model
            print(f"[QAARI] Step 1/3: Loading base Qwen2-VL-2B model on {device_map['']}...")
            base_model = Qwen2VLForConditionalGeneration.from_pretrained(
                self.base_model_id,
                dtype=self.torch_dtype,
                device_map=device_map,
            )

            # Step 2: Apply the Qaari LoRA adapter
            # PeftModel.from_pretrained injects the LoRA modules correctly, but
            # the adapter checkpoint uses pre-transformers-5 Qwen2-VL key names,
            # so its weights silently fail to load. We re-load them remapped.
            print("[QAARI] Step 2/3: Applying Qaari LoRA adapter...")
            import warnings
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="Found missing adapter keys")
                self._model = PeftModel.from_pretrained(
                    base_model,
                    self.adapter_id,
                )
            self._load_adapter_weights_remapped()
            # LoRA is kept unmerged on purpose: English lines are read with the
            # adapter disabled (plain Qwen2-VL), see ocr_images(use_adapter=False).
            self._model.eval()  # Set to inference mode

            # Step 3: Load the processor (tokenizer + image processor)
            # Use the adapter's processor if available, fall back to base
            print("[QAARI] Step 3/3: Loading processor...")
            try:
                self._processor = AutoProcessor.from_pretrained(self.adapter_id)
            except Exception:
                self._processor = AutoProcessor.from_pretrained(self.base_model_id)

            elapsed = time.time() - start
            print(f"[QAARI] Model loaded in {elapsed:.1f}s")

            # Report VRAM usage if on CUDA
            if torch.cuda.is_available():
                allocated = torch.cuda.memory_allocated() / (1024**3)
                reserved = torch.cuda.memory_reserved() / (1024**3)
                print(f"[QAARI] VRAM: {allocated:.2f} GB allocated, {reserved:.2f} GB reserved")

        except Exception as e:
            self._model = None
            self._processor = None
            raise RuntimeError(f"Failed to load Qaari model: {e}") from e

    def extract_text(
        self,
        image: Image.Image,
        language_hint: str = "auto",
        preprocess: bool = True,
        custom_prompt: Optional[str] = None,
    ) -> OCRResult:
        """
        Extract text from an image using Qaari VLM.
        
        Args:
            image: PIL Image (can be RGB or grayscale)
            language_hint: "urdu", "english", "mixed", or "auto"
            preprocess: Whether to run the preprocessing pipeline
            custom_prompt: Override the default OCR prompt
            
        Returns:
            OCRResult with extracted text
        """
        if not self.is_loaded():
            self.load_model()

        start_time = time.time()

        # Ensure image is RGB (required by vision models)
        if image.mode != "RGB":
            image = image.convert("RGB")

        # Preprocessing (optional — VLMs often work fine on raw images)
        if preprocess:
            # For VLMs, we skip binarization but keep deskew, denoise, CLAHE
            preprocessed = self._preprocessor.preprocess(image)
            # Convert back to RGB for the model
            if preprocessed.mode != "RGB":
                preprocessed = preprocessed.convert("RGB")
        else:
            preprocessed = image

        # Build the prompt based on language hint
        prompt = custom_prompt or self._build_prompt(language_hint)

        # Format input for Qwen2-VL chat template
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": preprocessed, "max_pixels": self.max_pixels},
                    {"type": "text", "text": prompt},
                ],
            }
        ]

        # Process with the model
        try:
            from qwen_vl_utils import process_vision_info

            text_input = self._processor.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True
            )
            image_inputs, video_inputs = process_vision_info(messages)

            inputs = self._processor(
                text=[text_input],
                images=image_inputs,
                videos=video_inputs,
                padding=True,
                return_tensors="pt",
            ).to(self._model.device)

            # Generate
            with torch.no_grad():
                output_ids = self._model.generate(
                    **inputs,
                    max_new_tokens=self.max_new_tokens,
                    do_sample=False,  # Deterministic for OCR
                    temperature=1.0,
                )

            # Decode — strip input tokens to get only generated text
            generated_ids = output_ids[:, inputs.input_ids.shape[1]:]
            extracted_text = self._processor.batch_decode(
                generated_ids,
                skip_special_tokens=True,
                clean_up_tokenization_spaces=False,
            )[0]

        except Exception as e:
            elapsed = time.time() - start_time
            return OCRResult(
                text="",
                confidence=0.0,
                language=language_hint,
                processing_time_seconds=elapsed,
                engine="qaari-0.1",
                warnings=[f"OCR extraction failed: {str(e)}"],
            )

        elapsed = time.time() - start_time

        # Detect output language
        detected_lang = self._detect_language(extracted_text)

        return OCRResult(
            text=extracted_text.strip(),
            confidence=self._estimate_confidence(extracted_text),
            language=detected_lang,
            processing_time_seconds=elapsed,
            engine="qaari-0.1",
            metadata={
                "model_id": self.model_id,
                "prompt": prompt,
                "max_new_tokens": self.max_new_tokens,
                "preprocessed": preprocess,
            },
        )

    # Old (transformers 4.x) Qwen2-VL module paths -> new (transformers 5.x) paths
    _ADAPTER_KEY_REMAP = (
        ("base_model.model.model.layers.", "base_model.model.model.language_model.layers."),
        ("base_model.model.visual.", "base_model.model.model.visual."),
    )

    def _load_adapter_weights_remapped(self) -> None:
        """Load Qaari LoRA tensors with key names remapped to the current model layout."""
        from huggingface_hub import hf_hub_download
        from safetensors.torch import load_file
        from peft import set_peft_model_state_dict

        path = hf_hub_download(self.adapter_id, "adapter_model.safetensors")
        raw = load_file(path)

        model_keys = set(self._model.state_dict().keys())
        remapped = {}
        for key, tensor in raw.items():
            new_key = key
            # Only remap if the key does not already match (keeps working if
            # the adapter or transformers layout changes again).
            probe = key.replace(".weight", ".default.weight")
            if probe not in model_keys:
                for old, new in self._ADAPTER_KEY_REMAP:
                    if key.startswith(old):
                        new_key = new + key[len(old):]
                        break
            remapped[new_key] = tensor

        result = set_peft_model_state_dict(self._model, remapped)
        unexpected = list(getattr(result, "unexpected_keys", []) or [])
        missing_lora = [
            k for k in (getattr(result, "missing_keys", []) or []) if "lora_" in k
        ]
        if unexpected or missing_lora:
            raise RuntimeError(
                f"Qaari adapter weights did not map cleanly: "
                f"{len(missing_lora)} missing LoRA keys, {len(unexpected)} unexpected keys. "
                f"Examples: missing={missing_lora[:3]} unexpected={unexpected[:3]}"
            )
        print(f"[QAARI] LoRA weights loaded: {len(remapped)} tensors applied")

    # Prompts below were chosen by side-by-side tests on SMEDA pages:
    # "Transcribe..." was the most literal for English lines on base Qwen2-VL
    # ("What is the text..." / "OCR this line..." invite paraphrase/continuation).
    ENGLISH_LINE_PROMPT = "Transcribe the text in this image."
    SCRIPT_PROMPT = (
        "Is the text in this image written in the Latin alphabet or in Arabic/Urdu "
        "script? Answer with one word: Latin or Arabic."
    )

    def detect_urdu_script(self, images: list[Image.Image], batch_size: int = 12) -> list[bool]:
        """
        Per-image: is it Urdu/Arabic script (True) or Latin (False)?
        Uses the base model (adapter off); only 1-3 generated tokens per image.
        Unclear answers default to True (Qaari handles both scripts).
        """
        answers = self.ocr_images(
            images, batch_size=batch_size, max_new_tokens=3,
            prompt=self.SCRIPT_PROMPT, use_adapter=False, length_budget=False,
        )
        return [not a.strip().lower().startswith("latin") for a in answers]

    def ocr_images(
        self,
        images: list[Image.Image],
        language_hint: str = "mixed",
        batch_size: int = 6,
        max_new_tokens: int = 192,
        prompt: Optional[str] = None,
        use_adapter: bool = True,
        length_budget: bool = True,
    ) -> list[str]:
        """
        OCR many small images (e.g. single text lines) in batched GPU calls.

        Qaari is most accurate on line-sized crops, and batching lines of
        similar size gives a large throughput boost over one-at-a-time.

        use_adapter=False runs plain Qwen2-VL (better for English-only lines:
        the Urdu fine-tune tends to keep "writing" past the end of English text).
        Returns one string per input image, in order.
        """
        if not images:
            return []
        if not self.is_loaded():
            self.load_model()

        from contextlib import nullcontext
        from qwen_vl_utils import process_vision_info

        prompt = prompt or self._build_prompt(language_hint)
        tokenizer = self._processor.tokenizer
        tokenizer.padding_side = "left"  # required for batched generation

        # Batch crops of similar width together: less padding, faster, and the
        # per-batch token budget below stays tight.
        order = sorted(range(len(images)), key=lambda k: images[k].width)
        outputs: list[str] = [""] * len(images)
        for i in range(0, len(order), batch_size):
            idx = order[i:i + batch_size]
            chunk = [images[k] for k in idx]
            # A line of text can't need more tokens than its width allows
            # (~1 token per 6 px). Stops small crops (logos, stamps, tiny
            # fragments) from hallucinating whole paragraphs.
            budget = max_new_tokens
            if length_budget:
                budget = min(max_new_tokens, max(im.width for im in chunk) // 6 + 24)
            conversations = [
                [{
                    "role": "user",
                    "content": [
                        {"type": "image", "image": im.convert("RGB"), "max_pixels": self.max_pixels},
                        {"type": "text", "text": prompt},
                    ],
                }]
                for im in chunk
            ]
            texts = [
                self._processor.apply_chat_template(c, tokenize=False, add_generation_prompt=True)
                for c in conversations
            ]
            image_inputs, _ = process_vision_info(conversations)
            inputs = self._processor(
                text=texts, images=image_inputs, padding=True, return_tensors="pt"
            ).to(self._model.device)

            # disable_adapter() is a one-shot context manager: make one per batch
            adapter_ctx = nullcontext() if use_adapter else self._model.disable_adapter()
            with torch.no_grad(), adapter_ctx:
                output_ids = self._model.generate(
                    **inputs,
                    max_new_tokens=budget,
                    do_sample=False,
                    repetition_penalty=self.repetition_penalty,
                )
            generated = output_ids[:, inputs.input_ids.shape[1]:]
            decoded = self._processor.batch_decode(
                generated, skip_special_tokens=True, clean_up_tokenization_spaces=False
            )
            for k, t in zip(idx, decoded):
                outputs[k] = t.strip()

        return outputs

    def is_loaded(self) -> bool:
        """Check if model is loaded."""
        return self._model is not None and self._processor is not None

    def unload_model(self) -> None:
        """Unload model to free GPU/CPU memory."""
        if self._model is not None:
            del self._model
            self._model = None
        if self._processor is not None:
            del self._processor
            self._processor = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        print("[QAARI] Model unloaded, memory freed")

    # The exact prompt Qaari was fine-tuned with (from the model card). On our
    # line-level crops the task-specific prompts below scored better, so this
    # is opt-in via `use_training_prompt`.
    TRAINING_PROMPT = (
        "Below is the image of one page of a document, as well as some raw textual "
        "content that was previously extracted for it. Just return the plain text "
        "representation of this document as if you were reading it naturally. "
        "Do not hallucinate."
    )

    def _build_prompt(self, language_hint: str) -> str:
        """Build the OCR prompt (task prompt by language, or Qaari's training prompt)."""
        if self.use_training_prompt:
            return self.TRAINING_PROMPT
        prompts = {
            "urdu": (
                "Perform OCR on this image. Extract all Urdu Nastaliq text "
                "accurately, preserving the original line structure and formatting. "
                "Output only the extracted text, nothing else."
            ),
            "english": (
                "Perform OCR on this image. Extract all English text accurately, "
                "preserving the original structure and formatting. "
                "Output only the extracted text, nothing else."
            ),
            "mixed": (
                "Perform OCR on this image. This document contains both English "
                "and Urdu (Nastaliq) text. Extract ALL text in both languages "
                "accurately, preserving the original layout and reading order. "
                "Output only the extracted text, nothing else."
            ),
            "auto": (
                "Perform OCR on this image. Extract all text accurately, whether "
                "it is in English, Urdu (Nastaliq script), or both languages. "
                "Preserve the original structure and reading order. "
                "Output only the extracted text, nothing else."
            ),
        }
        return prompts.get(language_hint, prompts["auto"])

    def _detect_language(self, text: str) -> str:
        """Simple script-based language detection."""
        import re

        urdu_chars = len(re.findall(r'[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]', text))
        latin_chars = len(re.findall(r'[A-Za-z]', text))
        total = urdu_chars + latin_chars

        if total == 0:
            return "unknown"
        
        urdu_ratio = urdu_chars / total
        if urdu_ratio > 0.7:
            return "urdu"
        elif urdu_ratio < 0.3:
            return "english"
        else:
            return "mixed"

    def _estimate_confidence(self, text: str) -> float:
        """
        Heuristic confidence estimation for VLM output.
        
        VLMs don't provide per-character confidence scores like traditional OCR.
        We use proxy signals: text length, character diversity, gibberish detection.
        """
        if not text or len(text.strip()) < 10:
            return 0.1

        # Check for obvious failure modes
        import re
        
        # Repetitive character patterns (sign of hallucination)
        repeated = re.findall(r'(.)\1{5,}', text)
        if len(repeated) > 3:
            return 0.3

        # Very short output for presumably longer document
        if len(text.strip()) < 50:
            return 0.5

        # Has mix of expected character types
        has_urdu = bool(re.search(r'[\u0600-\u06FF]', text))
        has_latin = bool(re.search(r'[A-Za-z]', text))
        has_digits = bool(re.search(r'[0-9۰-۹]', text))
        has_punctuation = bool(re.search(r'[.,;:!?،۔]', text))

        score = 0.6  # Base score for non-empty text
        if has_urdu or has_latin:
            score += 0.1
        if has_digits:
            score += 0.05
        if has_punctuation:
            score += 0.05
        if len(text) > 200:
            score += 0.1

        return min(score, 1.0)
