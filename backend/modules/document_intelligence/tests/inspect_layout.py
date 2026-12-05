"""
Visual + numeric check of line segmentation.

    python -m backend.modules.document_intelligence.tests.inspect_layout [image ...]

With no arguments, runs on every benchmark page in data/document_intelligence/benchmark/_rendered.
Writes <name>_layout.png overlays and <name>_lines/ (every line crop) next to the images,
and prints the diagnostics.
"""

import sys
from pathlib import Path

from PIL import Image

from ..ocr.layout import analyze_page

ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DIR = ROOT / "data" / "document_intelligence" / "benchmark" / "_rendered"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    paths = [Path(p) for p in sys.argv[1:]] or sorted(
        p for p in DEFAULT_DIR.glob("*.png") if not p.stem.endswith("_layout"))
    out_dir = DEFAULT_DIR / "_layout_check"
    out_dir.mkdir(parents=True, exist_ok=True)
    for p in paths:
        layout = analyze_page(Image.open(p))
        print(f"\n{p.name}: {layout.diagnostics}")
        for ln in layout.lines:
            if ln.flags:
                print(f"   row {ln.row}.{ln.segment} bbox={ln.bbox} flags={ln.flags}")
        dbg = layout.debug_image()
        dbg.thumbnail((1100, 1500))
        dbg.save(out_dir / f"{p.stem}_layout.png")
        crops = out_dir / f"{p.stem}_lines"
        crops.mkdir(exist_ok=True)
        for f in crops.glob("*.png"):
            f.unlink()
        for ln in layout.lines:
            ln.image.save(crops / f"r{ln.row:02d}_s{ln.segment}.png")
    print(f"\nOverlays and crops: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
