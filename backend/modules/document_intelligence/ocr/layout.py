"""
Lightweight text-line segmentation for printed documents.

Qaari (Qwen2-VL + LoRA) reads short line images far more accurately than
whole pages: on full A4 pages it loses track and starts repeating itself.
We split each page into text lines with a horizontal projection profile
(rows that contain ink), which works well for printed contracts.

Nastaliq-specific details:
  - Dots (nuqtas) and diacritics float above/below the baseline, leaving
    small blank gaps inside a single line. We bridge gaps < `merge_gap_px`.
  - Table borders put a little ink in every row. We require a minimum ink
    density per row (relative to page width) so borders don't glue lines.
"""

from dataclasses import dataclass

import numpy as np
from PIL import Image


@dataclass
class LineBox:
    """A detected text line (pixel coordinates in the page image)."""
    left: int
    top: int
    right: int
    bottom: int
    row: int = 0  # boxes split from the same text row share a row index

    @property
    def height(self) -> int:
        return self.bottom - self.top

    @property
    def width(self) -> int:
        return self.right - self.left

    def crop(self, page: Image.Image, pad: int = 8) -> Image.Image:
        return page.crop((
            max(0, self.left - pad),
            max(0, self.top - pad),
            min(page.width, self.right + pad),
            min(page.height, self.bottom + pad),
        ))


def segment_lines(
    page: Image.Image,
    ink_threshold: int = 160,
    min_row_ink_ratio: float = 0.004,
    merge_gap_px: int = 6,
    min_line_height_px: int = 12,
    max_line_height_ratio: float = 2.2,
    column_gap_ratio: float = 1.5,
) -> list[LineBox]:
    """
    Split a page image into text-line boxes, top to bottom.

    Lines much taller than the median (e.g. paragraphs printed with tight
    leading, stamps, logos) are split evenly into line-height slices so
    the OCR model always sees roughly one line at a time.
    """
    gray = np.asarray(page.convert("L"))
    ink = gray < ink_threshold
    h, w = ink.shape

    row_ink = ink.sum(axis=1)
    has_ink = row_ink > max(3, int(w * min_row_ink_ratio))

    # Group ink rows into bands, bridging small gaps (nuqtas, diacritics)
    bands: list[tuple[int, int]] = []
    start, gap = None, 0
    for y in range(h):
        if has_ink[y]:
            if start is None:
                start = y
            gap = 0
        elif start is not None:
            gap += 1
            if gap > merge_gap_px:
                bands.append((start, y - gap + 1))
                start, gap = None, 0
    if start is not None:
        bands.append((start, h))

    bands = [(a, b) for a, b in bands if b - a >= min_line_height_px]
    if not bands:
        return []

    median_h = float(np.median([b - a for a, b in bands]))

    # Gutters between columns (address blocks, header left/right text) are
    # much wider than word gaps; split there so each crop is one text run.
    column_gap_px = max(40, int(column_gap_ratio * median_h))

    boxes: list[LineBox] = []
    row = 0
    for a, b in bands:
        height = b - a
        # Split over-tall bands into ~median-height slices
        n_slices = 1
        if height > max_line_height_ratio * median_h:
            n_slices = max(1, round(height / median_h))
        step = height / n_slices
        for i in range(n_slices):
            top = int(a + i * step)
            bottom = int(a + (i + 1) * step)
            segments = _split_columns(ink[top:bottom], column_gap_px)
            for left, right in segments:
                boxes.append(LineBox(left, top, right, bottom, row=row))
            if segments:
                row += 1

    return boxes


def _split_columns(band: np.ndarray, gap_px: int) -> list[tuple[int, int]]:
    """
    Split a line band at wide blank vertical gaps.
    Segments are returned right-to-left (Urdu reading order).
    """
    cols = np.where(band.any(axis=0))[0]
    if cols.size == 0:
        return []
    segments = []
    seg_start = prev = int(cols[0])
    for c in cols[1:]:
        c = int(c)
        if c - prev > gap_px:
            segments.append((seg_start, prev + 1))
            seg_start = c
        prev = c
    segments.append((seg_start, prev + 1))
    # Drop specks (stray dots, table border fragments)
    segments = [s for s in segments if s[1] - s[0] >= 6]
    return list(reversed(segments))
