"""
Phase 1 Validation: Qaari OCR Test Script

This script validates that the Qaari 0.1 OCR engine works correctly
on your hardware (RTX 4050, 6GB VRAM) with real Pakistani documents.

Usage:
    # Test with a single image:
    python -m backend.modules.document_intelligence.tests.test_qaari_ocr --image path/to/urdu_doc.png
    
    # Test with all images in a directory:
    python -m backend.modules.document_intelligence.tests.test_qaari_ocr --dir path/to/test_docs/
    
    # Quick smoke test (generates a synthetic Urdu text image):
    python -m backend.modules.document_intelligence.tests.test_qaari_ocr --smoke-test

    # Test without preprocessing:
    python -m backend.modules.document_intelligence.tests.test_qaari_ocr --image doc.png --no-preprocess
"""

import argparse
import sys
import os
import time
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# Fix Windows console encoding -- force UTF-8 output
if sys.platform == "win32":
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent.parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))


def create_synthetic_urdu_image() -> tuple[Image.Image, str]:
    """
    Create a synthetic test image with Urdu text.
    
    Uses a basic font -- for proper Nastaliq testing, you need real
    scanned documents. This is just a connectivity smoke test.
    """
    width, height = 800, 400
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)

    # Try to use a Nastaliq font if available, otherwise use default
    text_lines = [
        "بسم اللہ الرحمن الرحیم",
        "یہ ایک آزمائشی دستاویز ہے",
        "معاہدہ نمبر: ۱۲۳۴۵",
        "فریق اول: احمد علی",
        "فریق دوم: محمد خان",
        "This is a bilingual test document",
        "Contract Date: 15 March 2024",
    ]

    nastaliq_fonts = [
        "C:/Windows/Fonts/Jameel Noori Nastaleeq.ttf",
        "C:/Windows/Fonts/NotoNastaliqUrdu-Regular.ttf",
        "C:/Windows/Fonts/UrduNastaliqUnicode.ttf",
        "C:/Windows/Fonts/arial.ttf",  # Fallback
    ]

    font = None
    for font_path in nastaliq_fonts:
        try:
            font = ImageFont.truetype(font_path, 24)
            print(f"[TEST] Using font: {font_path}")
            break
        except (OSError, IOError):
            continue

    if font is None:
        font = ImageFont.load_default()
        print("[TEST] WARNING: No Nastaliq font found, using default font")

    y_offset = 30
    for line in text_lines:
        draw.text((50, y_offset), line, fill="black", font=font)
        y_offset += 45

    expected_text = "\n".join(text_lines)
    return img, expected_text


def test_model_loading():
    """Test 1: Can the model load on this hardware?"""
    print("\n" + "=" * 60)
    print("TEST 1: Model Loading")
    print("=" * 60)

    from backend.modules.document_intelligence.ocr.qaari_engine import QaariOCREngine

    engine = QaariOCREngine(device="auto", torch_dtype="bfloat16")

    start = time.time()
    try:
        engine.load_model()
        elapsed = time.time() - start
        print(f"  [PASS] Model loaded successfully in {elapsed:.1f}s")

        import torch
        if torch.cuda.is_available():
            allocated = torch.cuda.memory_allocated() / (1024**3)
            total = torch.cuda.get_device_properties(0).total_memory / (1024**3)
            print(f"  [PASS] VRAM usage: {allocated:.2f} GB / {total:.1f} GB")
            if allocated < total * 0.9:
                print(f"  [PASS] VRAM headroom OK ({total - allocated:.2f} GB free)")
            else:
                print(f"  [WARN] VRAM tight! Only {total - allocated:.2f} GB free")

        return engine
    except Exception as e:
        elapsed = time.time() - start
        print(f"  [FAIL] Model loading FAILED after {elapsed:.1f}s")
        print(f"  Error: {e}")
        import traceback
        traceback.print_exc()
        return None


def test_smoke(engine) -> bool:
    """Test 2: Basic OCR on synthetic image."""
    print("\n" + "=" * 60)
    print("TEST 2: Smoke Test (Synthetic Image)")
    print("=" * 60)

    img, expected = create_synthetic_urdu_image()
    img_path = PROJECT_ROOT / "data" / "document_intelligence" / "test_synthetic.png"
    img_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(img_path))
    print(f"  Saved synthetic test image to: {img_path}")

    result = engine.extract_text(img, language_hint="mixed", preprocess=False)

    print(f"\n  --- OCR Output ---")
    print(f"  {result.text[:500]}")
    print(f"  --- End Output ---\n")
    print(f"  Language detected: {result.language}")
    print(f"  Confidence: {result.confidence:.2f}")
    print(f"  Processing time: {result.processing_time_seconds:.2f}s")
    print(f"  Engine: {result.engine}")

    if result.warnings:
        for w in result.warnings:
            print(f"  [WARN] Warning: {w}")

    if result.text.strip():
        print(f"  [PASS] OCR produced output ({len(result.text)} chars)")
        return True
    else:
        print(f"  [FAIL] OCR produced empty output")
        return False


def test_real_document(engine, image_path: str, preprocess: bool = True) -> dict:
    """Test 3: OCR on a real document image."""
    print("\n" + "=" * 60)
    print(f"TEST 3: Real Document -- {Path(image_path).name}")
    print("=" * 60)

    try:
        img = Image.open(image_path)
        print(f"  Image size: {img.size}, Mode: {img.mode}")
        print(f"  DPI: {img.info.get('dpi', 'unknown')}")
    except Exception as e:
        print(f"  [FAIL] Cannot open image: {e}")
        return {"status": "error", "error": str(e)}

    # Test with and without preprocessing
    results = {}

    for pp_label, pp_enabled in [("with_preprocess", preprocess), ("raw", False)]:
        if pp_label == "raw" and not preprocess:
            continue  # Already tested without preprocessing

        print(f"\n  --- {pp_label} ---")
        result = engine.extract_text(img, language_hint="auto", preprocess=pp_enabled)

        print(f"  Language: {result.language}")
        print(f"  Confidence: {result.confidence:.2f}")
        print(f"  Time: {result.processing_time_seconds:.2f}s")
        print(f"  Output length: {len(result.text)} chars")

        # Print first 800 chars of output
        print(f"\n  --- OCR Output (first 800 chars) ---")
        print(f"  {result.text[:800]}")
        print(f"  --- End Output ---")

        if result.is_low_confidence:
            print(f"  [WARN] LOW CONFIDENCE -- may need manual review")

        results[pp_label] = {
            "text": result.text,
            "confidence": result.confidence,
            "language": result.language,
            "time": result.processing_time_seconds,
            "char_count": len(result.text),
            "warnings": result.warnings,
        }

    return results


def test_directory(engine, dir_path: str, preprocess: bool = True):
    """Test all images in a directory."""
    print("\n" + "=" * 60)
    print(f"BATCH TEST: All images in {dir_path}")
    print("=" * 60)

    extensions = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}
    image_files = [
        f for f in Path(dir_path).iterdir()
        if f.suffix.lower() in extensions
    ]

    if not image_files:
        print(f"  [FAIL] No image files found in {dir_path}")
        return

    print(f"  Found {len(image_files)} image(s)")

    all_results = {}
    total_time = 0

    for img_file in sorted(image_files):
        result = test_real_document(engine, str(img_file), preprocess)
        all_results[img_file.name] = result
        if "with_preprocess" in result:
            total_time += result["with_preprocess"]["time"]
        elif "raw" in result:
            total_time += result["raw"]["time"]

    # Summary
    print("\n" + "=" * 60)
    print("BATCH SUMMARY")
    print("=" * 60)
    for name, result in all_results.items():
        if isinstance(result, dict) and "status" not in result:
            key = "with_preprocess" if "with_preprocess" in result else "raw"
            r = result.get(key, {})
            print(f"  {name}: {r.get('char_count', 0)} chars, "
                  f"conf={r.get('confidence', 0):.2f}, "
                  f"lang={r.get('language', '?')}, "
                  f"time={r.get('time', 0):.2f}s")
        else:
            print(f"  {name}: ERROR -- {result.get('error', 'unknown')}")
    
    print(f"\n  Total processing time: {total_time:.1f}s")
    print(f"  Average per document: {total_time / len(image_files):.1f}s")

    # Save results
    results_path = PROJECT_ROOT / "data" / "document_intelligence" / "ocr_test_results.json"
    with open(str(results_path), "w", encoding="utf-8") as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2)
    print(f"  Results saved to: {results_path}")


def main():
    parser = argparse.ArgumentParser(description="Qaari OCR Validation Test")
    parser.add_argument("--image", type=str, help="Path to a single test image")
    parser.add_argument("--dir", type=str, help="Path to directory of test images")
    parser.add_argument("--smoke-test", action="store_true", help="Run smoke test with synthetic image")
    parser.add_argument("--no-preprocess", action="store_true", help="Skip image preprocessing")
    args = parser.parse_args()

    if not args.image and not args.dir and not args.smoke_test:
        # Default: run smoke test
        args.smoke_test = True

    print("=" * 60)
    print("  QAARI OCR -- Phase 1 Validation")
    print("  Hardware: NVIDIA RTX 4050 (6GB VRAM)")
    print("  Model: Qaari-0.1-Urdu-OCR-VL-2B-Instruct")
    print("=" * 60)

    # Step 1: Load the model
    engine = test_model_loading()
    if engine is None:
        print("\n[FAIL] PHASE 1 FAILED: Cannot load model on this hardware")
        print("   Fallback options:")
        print("   1. Try UTRNet (classical Nastaliq OCR, lighter)")
        print("   2. Try Qwen2.5-VL-7B quantized via Ollama")
        print("   3. Reduce batch size or use CPU offloading")
        sys.exit(1)

    preprocess = not args.no_preprocess

    # Step 2: Smoke test
    if args.smoke_test:
        success = test_smoke(engine)
        if not success:
            print("\n[WARN] Smoke test produced empty output -- model may need different prompting")

    # Step 3: Real document test
    if args.image:
        test_real_document(engine, args.image, preprocess)

    # Step 4: Batch test
    if args.dir:
        test_directory(engine, args.dir, preprocess)

    # Cleanup
    print("\n[CLEANUP] Unloading model...")
    engine.unload_model()

    print("\n" + "=" * 60)
    print("  Phase 1 Validation Complete")
    print("  Next steps:")
    print("  1. Review the OCR output quality above")
    print("  2. If good -> proceed to Phase 2")
    print("  3. If poor -> try UTRNet or adjust preprocessing")
    print("=" * 60)


if __name__ == "__main__":
    main()
