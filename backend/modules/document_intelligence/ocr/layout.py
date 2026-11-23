"""
Text-line segmentation for printed documents (Urdu Nastaliq + English).

Every OCR error downstream starts here: a crop that contains two lines,
half a line, or a slice of the neighbouring line cannot be read correctly by
any recogniser. So this module is built around *connected components*
(individual ink shapes) instead of horizontal pixel cuts:

  1. Binarise adaptively (handles uneven scan lighting).
  2. Remove rules -- horizontal AND vertical (underlines, borders, tables).
  3. Measure the text size from the page itself; every threshold below is
     relative to it, so the result does not depend on resolution.
  4. Deskew (angle that makes text rows sharpest).
  5. Separate graphics (logos, signatures, stamps) from text.
  6. Find line *cores* from letter bodies only (dots/diacritics excluded);
     split merged lines at the deepest valley of the profile.
  7. Assign every component -- including each nuqta -- to exactly one line.
     A dot between two lines goes to the line whose letters it sits on.
  8. Build each line crop from that line's components only; everything else
     is painted white, so a crop never contains a neighbour's ink.
  9. Split each line into column segments at wide gaps.

`analyze_page()` returns a PageLayout with the line crops and diagnostics;
`PageLayout.debug_image()` draws an overlay for visual checking.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image, ImageDraw


# --------------------------------------------------------------------- types
@dataclass
class TextLine:
    """One text segment (a line, or one column of a line)."""
    row: int                       # reading-order row index (top to bottom)
    segment: int                   # 0..n within the row, right-to-left
    bbox: tuple[int, int, int, int]  # (x0, y0, x1, y1) in the deskewed page
    image: Image.Image             # crop containing ONLY this line's ink
    core: tuple[int, int]          # y-range of the letter bodies
    n_components: int
    flags: list[str] = field(default_factory=list)
    mask: np.ndarray | None = field(default=None, repr=False)  # bool, bbox-sized: pixels owned by this line

    @property
    def height(self) -> int:
        return self.bbox[3] - self.bbox[1]

    @property
    def width(self) -> int:
        return self.bbox[2] - self.bbox[0]


@dataclass
class PageLayout:
    page: Image.Image              # deskewed, rule-free page (RGB)
    lines: list[TextLine]
    text_height: float             # typical letter-body height in px
    skew_degrees: float
    graphics: list[tuple[int, int, int, int]]  # logos/signatures/stamps (excluded)
    diagnostics: dict
    debug: dict | None = field(default=None, repr=False)  # internals (analyze_page(debug=True))

    def rows(self) -> list[list[TextLine]]:
        out: dict[int, list[TextLine]] = {}
        for ln in self.lines:
            out.setdefault(ln.row, []).append(ln)
        return [sorted(v, key=lambda l: l.segment) for _, v in sorted(out.items())]

    def debug_image(self) -> Image.Image:
        """Overlay: line boxes (colour per row), cores, graphics in grey."""
        img = self.page.convert("RGB").copy()
        d = ImageDraw.Draw(img)
        palette = [(220, 38, 38), (37, 99, 235), (22, 163, 74), (217, 119, 6), (147, 51, 234)]
        for ln in self.lines:
            c = palette[ln.row % len(palette)]
            d.rectangle(ln.bbox, outline=c, width=3)
            d.line((ln.bbox[0], ln.core[0], ln.bbox[2], ln.core[0]), fill=c, width=1)
            d.line((ln.bbox[0], ln.core[1], ln.bbox[2], ln.core[1]), fill=c, width=1)
            d.text((ln.bbox[2] + 4, ln.bbox[1]), f"{ln.row}.{ln.segment}", fill=c)
        for g in self.graphics:
            d.rectangle(g, outline=(120, 120, 120), width=3)
        return img


# ------------------------------------------------------------------ helpers
def _binarize(gray: np.ndarray) -> np.ndarray:
    """Ink mask (uint8 0/255). Otsu for the global level, adaptive for uneven lighting."""
    otsu_t, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    block = max(31, (min(gray.shape) // 40) | 1)
    adaptive = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                     cv2.THRESH_BINARY_INV, block, 15)
    # Require both: adaptive alone turns paper texture into ink on blank areas;
    # a slightly relaxed global bound keeps faint strokes.
    global_ink = (gray < min(255, otsu_t + 25)).astype(np.uint8) * 255
    return cv2.bitwise_and(adaptive, global_ink)


def _remove_rules(ink: np.ndarray, text_h: float) -> tuple[np.ndarray, np.ndarray]:
    """Return (ink_without_rules, rules_mask). Rules = long thin straight runs."""
    h, w = ink.shape
    # 5x text height: longer than any Nastaliq stroke (e.g. the tail of ے),
    # shorter than real underlines / borders / table lines.
    min_len = int(max(5 * text_h, 0.05 * min(h, w)))
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (min_len, 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, min_len))
    rules = cv2.bitwise_or(cv2.morphologyEx(ink, cv2.MORPH_OPEN, hk),
                           cv2.morphologyEx(ink, cv2.MORPH_OPEN, vk))
    if not rules.any():
        return ink, rules
    rules = cv2.dilate(rules, np.ones((3, 3), np.uint8))
    return cv2.bitwise_and(ink, cv2.bitwise_not(rules)), rules


def _estimate_text_height(stats: np.ndarray) -> float:
    """Typical letter-body height: median of the taller half of meaningful components."""
    heights = stats[1:, cv2.CC_STAT_HEIGHT]
    areas = stats[1:, cv2.CC_STAT_AREA]
    heights = heights[areas >= 12]
    if heights.size == 0:
        return 20.0
    upper = heights[heights >= np.percentile(heights, 50)]
    return float(np.median(upper)) if upper.size else float(np.median(heights))


def _deskew_angle(mask: np.ndarray, max_deg: float = 5.0, step: float = 0.2) -> float:
    """Angle (deg) that maximises the variance of the horizontal ink profile."""
    h, w = mask.shape
    scale = min(1.0, 1200 / max(h, w))
    small = cv2.resize(mask, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    sh, sw = small.shape
    center = (sw / 2, sh / 2)
    best, best_score = 0.0, -1.0
    for ang in np.arange(-max_deg, max_deg + 1e-9, step):
        m = cv2.getRotationMatrix2D(center, float(ang), 1.0)
        rot = cv2.warpAffine(small, m, (sw, sh), flags=cv2.INTER_NEAREST, borderValue=0)
        score = float(np.var(rot.sum(axis=1, dtype=np.float64)))
        if score > best_score:
            best, best_score = float(ang), score
    return best


def _rotate(arr: np.ndarray, angle: float, border) -> np.ndarray:
    h, w = arr.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    interp = cv2.INTER_NEAREST if arr.ndim == 2 else cv2.INTER_CUBIC
    return cv2.warpAffine(arr, m, (w, h), flags=interp, borderValue=border)


def _smooth(profile: np.ndarray, sigma: float) -> np.ndarray:
    sigma = max(1.0, sigma)
    radius = int(3 * sigma)
    x = np.arange(-radius, radius + 1)
    kernel = np.exp(-(x ** 2) / (2 * sigma ** 2))
    return np.convolve(profile, kernel / kernel.sum(), mode="same")


def _find_line_cores(body: np.ndarray, text_h: float,
                     shapes: np.ndarray | None = None) -> list[tuple[int, int]]:
    """
    Line cores = y-ranges where letter bodies are. Bands much taller than a
    normal line are split at the deepest interior valley (recursively), not
    evenly, so a cut never goes through the middle of a line.

    shapes: (top, bottom, area) of every letter body. A split is accepted only
    if few letters STRADDLE the cut: two genuinely stacked lines have almost
    every letter wholly above or below it, whereas a single short Nastaliq line
    (tall, diagonal letters) has a dip in its ink profile that a profile-only
    rule mistakes for a gap between lines.
    """
    profile = _smooth(body.sum(axis=1).astype(np.float64) / 255.0, 0.12 * text_h)
    if profile.max() <= 0:
        return []
    threshold = max(1.0, 0.06 * np.percentile(profile[profile > 0], 90))
    on = profile > threshold

    bands, start = [], None
    for y, v in enumerate(on):
        if v and start is None:
            start = y
        elif not v and start is not None:
            bands.append((start, y))
            start = None
    if start is not None:
        bands.append((start, len(on)))

    # Merge bands separated by tiny gaps (< 15% of a line): parts of one line
    merged: list[list[int]] = []
    for a, b in bands:
        if merged and a - merged[-1][1] < 0.15 * text_h:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    # Merge adjacent bands that letters run across: a short line has so little
    # ink that the threshold can dip below it mid-line, making two "bands".
    if shapes is not None and len(shapes) and len(merged) > 1:
        joined: list[list[int]] = [merged[0]]
        for a, b in merged[1:]:
            pa, pb = joined[-1]
            union = shapes[(shapes[:, 1] > pa) & (shapes[:, 0] < b)]
            across = union[(union[:, 0] < pb) & (union[:, 1] > a)]  # touches both bands
            if len(union) and across[:, 2].sum() > 0.35 * union[:, 2].sum():
                joined[-1][1] = b
            else:
                joined.append([a, b])
        merged = joined
    bands = [(a, b) for a, b in merged if b - a >= 0.3 * text_h]
    if not bands:
        return []

    typical = float(np.median([b - a for a, b in bands]))

    def split(a: int, b: int) -> list[tuple[int, int]]:
        if b - a <= 1.7 * typical:
            return [(a, b)]
        lo, hi = a + int(0.35 * typical), b - int(0.35 * typical)
        if hi <= lo:
            return [(a, b)]
        cut = lo + int(np.argmin(profile[lo:hi]))
        # Only split at a real valley (well below the band's typical density)
        if profile[cut] > 0.6 * float(np.median(profile[a:b])):
            return [(a, b)]
        if shapes is not None and len(shapes):
            inside = shapes[(shapes[:, 1] > a) & (shapes[:, 0] < b)]
            if len(inside):
                margin = 0.2 * text_h
                straddle = (inside[:, 0] < cut - margin) & (inside[:, 1] > cut + margin)
                if inside[straddle, 2].sum() > 0.35 * inside[:, 2].sum():
                    return [(a, b)]  # letters run across the "valley": one line
        return split(a, cut) + split(cut, b)

    cores = []
    for a, b in bands:
        cores.extend(split(a, b))
    return cores


def _leader_chains(ids, x0s, y0s, ws, hs, text_h: float, min_len: int = 5) -> list[int]:
    """
    Components forming a dotted/dashed leader: >= min_len small marks of
    similar size, evenly spaced, at the same height. Urdu nuqtas never form
    such chains (they sit at varying heights over irregularly spaced letters).
    """
    small = [i for i in ids if hs[i] <= 0.25 * text_h and ws[i] <= 0.6 * text_h]
    if len(small) < min_len:
        return []
    small.sort(key=lambda i: x0s[i])
    chains, cur = [], [small[0]]
    for i in small[1:]:
        p = cur[-1]
        gap = x0s[i] - (x0s[p] + ws[p])
        same_row = abs((y0s[i] + hs[i] / 2) - (y0s[p] + hs[p] / 2)) <= 0.12 * text_h
        same_size = abs(int(hs[i]) - int(hs[p])) <= max(2, 0.08 * text_h)
        if 0 <= gap <= 0.6 * text_h and same_row and same_size:
            cur.append(i)
        else:
            chains.append(cur)
            cur = [i]
    chains.append(cur)
    out: list[int] = []
    for ch in chains:
        if len(ch) < min_len:
            continue
        gaps = np.diff([x0s[i] for i in ch])
        if gaps.size and gaps.std() <= 0.35 * max(1.0, gaps.mean()):  # evenly spaced
            out.extend(int(i) for i in ch)
    return out


# ---------------------------------------------------------------------- main
def analyze_page(image: Image.Image, deskew: bool = True, debug: bool = False) -> PageLayout:
    rgb = np.asarray(image.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    ink = _binarize(gray)

    # First text-size estimate (rules distort it slightly; refined below)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    text_h = _estimate_text_height(stats)

    ink, rules = _remove_rules(ink, text_h)
    page_rgb = rgb.copy()
    page_rgb[rules > 0] = 255  # rules also removed from what the recogniser sees

    skew = 0.0
    if deskew:
        skew = _deskew_angle(ink)
        if abs(skew) >= 0.3:
            ink = _rotate(ink, skew, 0)
            page_rgb = _rotate(page_rgb, skew, (255, 255, 255))
            ink = (ink > 127).astype(np.uint8) * 255

    n, labels, stats, centroids = cv2.connectedComponentsWithStats(ink, connectivity=8)
    text_h = _estimate_text_height(stats)
    H, W = ink.shape

    x0s, y0s = stats[:, cv2.CC_STAT_LEFT], stats[:, cv2.CC_STAT_TOP]
    ws, hs, areas = stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT], stats[:, cv2.CC_STAT_AREA]

    # --- classify components -------------------------------------------
    # Leftover short rules (e.g. underline of a short heading): thin + long + solid
    thin_h = (hs <= max(3, 0.22 * text_h)) & (ws >= 2.5 * text_h)
    thin_v = (ws <= max(3, 0.22 * text_h)) & (hs >= 2.5 * text_h)
    rule_comp = (thin_h | thin_v) & (areas / np.maximum(1, ws * hs) > 0.5)
    rule_comp[0] = False
    if rule_comp.any():
        page_rgb[np.isin(labels, np.where(rule_comp)[0])] = 255
    noise = (areas < max(4, 0.004 * text_h * text_h)) | rule_comp
    # Graphics: far taller than text, or big and dense (logos, stamps, signatures, photos)
    fill = areas / np.maximum(1, ws * hs)
    graphic = (hs > 3.2 * text_h) | ((hs > 2.2 * text_h) & (ws > 6 * text_h) & (fill > 0.25))
    graphic[0] = False
    noise[0] = True  # background label
    # Letter bodies (not dots/diacritics): used to find where lines are
    body_comp = (~noise) & (~graphic) & (hs >= 0.45 * text_h)

    is_body = np.zeros(n, bool)
    is_body[body_comp] = True
    body_mask = np.where(is_body[labels], 255, 0).astype(np.uint8)

    body_ids_all = np.where(is_body)[0]
    shapes = np.stack([y0s[body_ids_all], y0s[body_ids_all] + hs[body_ids_all],
                       areas[body_ids_all]], axis=1).astype(np.float64) if body_ids_all.size else None
    cores = _find_line_cores(body_mask, text_h, shapes)
    graphics = [(int(x0s[i]), int(y0s[i]), int(x0s[i] + ws[i]), int(y0s[i] + hs[i]))
                for i in range(1, n) if graphic[i]]

    if not cores:
        return PageLayout(Image.fromarray(page_rgb), [], text_h, skew, graphics,
                          {"components": int(n - 1), "warning": "no text lines found"})

    core_arr = np.array(cores, dtype=np.float64)
    core_mid = core_arr.mean(axis=1)

    # --- assign every text component to exactly one line -----------------
    assign = np.full(n, -1, dtype=np.int64)
    flags_by_line: dict[int, set[str]] = {}
    text_ids = [i for i in range(1, n) if not noise[i] and not graphic[i]]

    # 1) bodies: line whose core overlaps the component most.
    #    A body reaching deep into TWO adjacent cores is two letters from two
    #    lines that touch (tight leading): it is cut at the boundary between
    #    the cores and each part goes to its own line.
    cut_comps: dict[int, tuple[int, int, int]] = {}  # comp -> (boundary_y, upper_core, lower_core)
    late_orphans: list[int] = []  # letter bodies far from every line
    for i in text_ids:
        if not is_body[i]:
            continue
        top, bot = y0s[i], y0s[i] + hs[i]
        overlap = np.clip(np.minimum(bot, core_arr[:, 1]) - np.maximum(top, core_arr[:, 0]), 0, None)
        if overlap.max() > 0:
            best = int(np.argmax(overlap))
            assign[i] = best
            if len(overlap) > 1:
                a, b = np.argsort(overlap)[-2:]
                upper, lower = sorted((int(a), int(b)), key=lambda k: cores[k][0])
                deep = min(overlap[upper], overlap[lower]) >= 0.25 * text_h
                adjacent = cores[upper][1] <= cores[lower][0] + 1 and lower == upper + 1
                if deep and adjacent:
                    boundary = int(round((cores[upper][1] + cores[lower][0]) / 2))
                    cut_comps[i] = (boundary, upper, lower)
                    flags_by_line.setdefault(upper, set()).add("touching_neighbour")
                    flags_by_line.setdefault(lower, set()).add("touching_neighbour")
        else:
            # No overlap with any line band: attach only if close to one;
            # a letter far from every line (e.g. text cut by the image edge)
            # becomes an orphan and gets its own line below.
            gaps = np.maximum(0, np.maximum(core_arr[:, 0] - bot, top - core_arr[:, 1]))
            if gaps.min() <= 0.6 * text_h:
                assign[i] = int(np.argmin(gaps))
            else:
                late_orphans.append(i)

    # Pixel extents of each half of a cut component
    cut_extent: dict[tuple[int, int], tuple[int, int, int, int]] = {}
    for i, (boundary, upper, lower) in cut_comps.items():
        ys, xs = np.nonzero(labels[y0s[i]:y0s[i] + hs[i], x0s[i]:x0s[i] + ws[i]] == i)
        ys = ys + y0s[i]
        xs = xs + x0s[i]
        for c, sel in ((upper, ys < boundary), (lower, ys >= boundary)):
            if sel.any():
                cut_extent[(i, c)] = (int(xs[sel].min()), int(ys[sel].min()),
                                      int(xs[sel].max()) + 1, int(ys[sel].max()) + 1)

    # 2) dots / diacritics: the line whose letters they sit directly on.
    #    Marks with no letters close above/below them are orphans (e.g. text
    #    cut by the image edge, a line of small print): they are NOT glued onto
    #    a distant line; they get their own line(s) below.
    body_ids = np.array([i for i in text_ids if is_body[i]], dtype=np.int64)
    orphans: list[int] = []
    ambiguous: list[dict] = []  # debug: features of marks within reach of 2+ lines
    reach = 1.0 * text_h

    # Dense band of each line: rows where most letter bodies are (excludes the
    # occasional tall ascender / long descender that pokes into the line gap).
    body_profile = _smooth(body_mask.sum(axis=1).astype(np.float64) / 255.0, 0.12 * text_h)
    dense = []
    for a, b in cores:
        seg = body_profile[a:b]
        if seg.size == 0 or seg.max() <= 0:
            dense.append((a, b))
            continue
        rows_ = np.where(seg >= 0.35 * seg.max())[0]
        dense.append((a + int(rows_.min()), a + int(rows_.max()) + 1))
    dense_arr = np.array(dense, dtype=np.float64)

    def band_distance(cy: float, c: int) -> float:
        a, b = dense_arr[c]
        return 0.0 if a <= cy <= b else float(min(abs(cy - a), abs(cy - b)))

    def directional_gap(i: int, c: int, above: bool) -> float:
        """
        Vertical gap from mark i to the nearest letter stroke of line c lying
        directly ABOVE it (above=True: i is a below-dot of line c) or directly
        BELOW it (above=False: i is an above-dot of line c), searched only in
        the mark's own columns (+-10% of text height). Urdu dots sit right on
        their letter, so this is the decisive geometric cue.
        """
        m = int(round(0.10 * text_h))
        cx0, cx1 = max(0, int(x0s[i]) - m), min(W, int(x0s[i] + ws[i]) + m)
        top, bot = int(y0s[i]), int(y0s[i] + hs[i])
        span = int(2.0 * text_h)
        if above:
            ry0, ry1 = max(0, top - span), top
        else:
            ry0, ry1 = bot, min(H, bot + span)
        if ry1 <= ry0:
            return np.inf
        win = labels[ry0:ry1, cx0:cx1]
        members = body_ids[(assign[body_ids] == c)
                           & (x0s[body_ids] < cx1) & (x0s[body_ids] + ws[body_ids] > cx0)
                           & (y0s[body_ids] < ry1) & (y0s[body_ids] + hs[body_ids] > ry0)]
        if members.size == 0:
            return np.inf
        rows_hit = np.where(np.isin(win, members).any(axis=1))[0]
        if rows_hit.size == 0:
            return np.inf
        return float(top - (ry0 + rows_hit.max()) if above else (ry0 + rows_hit.min()) - bot)

    def pixel_distance(i: int, c: int) -> float:
        """Smallest pixel-to-pixel distance from mark i to any letter of line c."""
        wx0 = max(0, int(x0s[i] - reach)); wx1 = min(W, int(x0s[i] + ws[i] + reach))
        wy0 = max(0, int(y0s[i] - reach)); wy1 = min(H, int(y0s[i] + hs[i] + reach))
        win = labels[wy0:wy1, wx0:wx1]
        members = body_ids[(assign[body_ids] == c)
                           & (x0s[body_ids] < wx1) & (x0s[body_ids] + ws[body_ids] > wx0)
                           & (y0s[body_ids] < wy1) & (y0s[body_ids] + hs[body_ids] > wy0)]
        if members.size == 0:
            return np.inf
        letters = np.isin(win, members)
        if not letters.any():
            return np.inf
        dist = cv2.distanceTransform((~letters).astype(np.uint8), cv2.DIST_L2, 3)
        return float(dist[win == i].min())

    for i in text_ids:
        if is_body[i]:
            continue
        cy = centroids[i][1]
        # Lines within reach of this mark (band +- reach)
        near_lines = np.where((core_arr[:, 0] - reach <= cy) & (cy <= core_arr[:, 1] + reach))[0]
        if near_lines.size == 0:
            orphans.append(i)
            continue
        inside = np.where((core_arr[:, 0] <= cy) & (cy <= core_arr[:, 1]))[0]
        if near_lines.size == 1:
            # Only one line around. Inline marks (dashes, full stops) need no letter
            # next to them; marks outside the band must sit near a letter.
            c = int(near_lines[0])
            if inside.size == 1 or pixel_distance(i, c) <= reach:
                assign[i] = c
            else:
                orphans.append(i)
            continue
        # Two (or more) lines in reach -- e.g. a dot in the gap of tight leading.
        # Score = distance to the line's centre + distance to its nearest
        # letter stroke (both in text heights, equal weight). Chosen by
        # measurement on 695 ambiguous marks with pixel ground truth
        # (tests/eval_segmentation.py data): 98.9% correct on held-out pages,
        # vs 97.8% (centre only), 96.8% (stroke only), 93.5% (dense band),
        # 92.5% (column-aligned directional gap).
        px = {int(c): pixel_distance(i, int(c)) for c in near_lines}
        usable = [c for c in px if np.isfinite(px[c])]
        if not usable:
            if inside.size >= 1:
                assign[i] = int(inside[0])  # inline mark with no letters nearby
            else:
                orphans.append(i)
            continue
        score = {c: abs(core_mid[c] - cy) / text_h + min(px[c], 3 * text_h) / text_h for c in usable}
        if debug:
            ambiguous.append({"comp": int(i), "cy": float(cy), "cands": [int(c) for c in usable],
                              "px": {int(c): px[c] for c in usable},
                              "bd": {int(c): band_distance(cy, c) for c in usable},
                              "dg": {int(c): directional_gap(i, c, above=core_mid[c] < cy) for c in usable},
                              "core_mid": {int(c): float(core_mid[c]) for c in usable}})
        assign[i] = min(usable, key=score.get)

    # 3) orphans: cluster vertically into extra lines (or drop pure specks)
    orphans.extend(late_orphans)
    if orphans:
        orphans.sort(key=lambda i: centroids[i][1])
        clusters, cur = [], [orphans[0]]
        for i in orphans[1:]:
            prev_bottom = max(y0s[j] + hs[j] for j in cur)
            if y0s[i] - prev_bottom > 0.5 * text_h:
                clusters.append(cur)
                cur = [i]
            else:
                cur.append(i)
        clusters.append(cur)
        for cl in clusters:
            # A group with a real letter body is a SHORT LINE (e.g. a centred
            # "یا" / "اور" between clauses): too little ink to register as a
            # line band, but text all the same -- never discard it.
            has_letter = any(hs[i] >= 0.45 * text_h for i in cl)
            if not has_letter and sum(areas[i] for i in cl) < 0.5 * text_h * text_h:
                continue  # a few stray specks: not text
            top_y = min(y0s[i] for i in cl)
            bottom_y = max(y0s[i] + hs[i] for i in cl)
            new_c = len(cores)
            cores.append((int(top_y), int(bottom_y)))
            for i in cl:
                assign[i] = new_c
                is_body[i] = True  # the cluster's marks are its "letters"
            # Text cut by the image edge, or marks with no letter at all, may be
            # unreadable fragments; a complete short line is ordinary text.
            cut_by_edge = top_y <= 1 or bottom_y >= H - 1
            flag = "orphan_marks" if (cut_by_edge or not has_letter) else "short_line"
            flags_by_line.setdefault(new_c, set()).add(flag)

    core_heights = [b - a for a, b in cores]
    typical_core = float(np.median(core_heights)) if core_heights else text_h
    for c, (a, b) in enumerate(cores):
        if b - a > 1.8 * typical_core:
            flags_by_line.setdefault(c, set()).add("tall_core")

    # --- build line segments -------------------------------------------
    col_gap = max(2.2 * text_h, 0.03 * W)
    pad = int(round(0.25 * text_h)) + 2
    white = np.full_like(page_rgb, 255)
    lines: list[TextLine] = []
    row_index = 0
    for c in sorted(range(len(cores)), key=lambda k: cores[k][0]):  # top to bottom
        member = [i for i in text_ids if assign[i] == c and i not in cut_comps]
        member += [i for i in cut_comps if (i, c) in cut_extent]  # halves of cut components
        if not member:
            continue

        def ext(i: int) -> tuple[int, int, int, int]:
            if i in cut_comps:
                return cut_extent[(i, c)]
            return int(x0s[i]), int(y0s[i]), int(x0s[i] + ws[i]), int(y0s[i] + hs[i])

        extents = {i: ext(i) for i in member}
        # column segments by horizontal gaps between component extents
        order = sorted(member, key=lambda i: extents[i][0])
        segments, cur, cur_x1 = [], [order[0]], extents[order[0]][2]
        for i in order[1:]:
            if extents[i][0] - cur_x1 > col_gap:
                segments.append(cur)
                cur, cur_x1 = [i], extents[i][2]
            else:
                cur.append(i)
                cur_x1 = max(cur_x1, extents[i][2])
        segments.append(cur)
        # drop segments that are only dots/specks (stray marks)
        segments = [s for s in segments if any(is_body[i] for i in s)]
        if not segments:
            continue

        segments.sort(key=lambda s: -min(extents[i][0] for i in s))  # right-to-left
        for seg_no, seg in enumerate(segments):
            x0 = max(0, min(extents[i][0] for i in seg) - pad)
            y0 = max(0, min(extents[i][1] for i in seg) - pad)
            x1 = min(W, max(extents[i][2] for i in seg) + pad)
            y1 = min(H, max(extents[i][3] for i in seg) + pad)

            sub_labels = labels[y0:y1, x0:x1]
            whole = [i for i in seg if i not in cut_comps]
            own = np.isin(sub_labels, whole)
            if len(whole) != len(seg):
                yy = np.arange(y0, y1)[:, None]
                for i in seg:
                    if i in cut_comps:
                        boundary, upper, _ = cut_comps[i]
                        side = (yy < boundary) if c == upper else (yy >= boundary)
                        own |= (sub_labels == i) & side
            seg = np.array(seg, dtype=np.int64)
            # Ownership of every pixel in the box:
            #  - binarised ink: ours if it is one of our components, else not;
            #  - faint pixels the binariser missed (anti-aliasing, a thin "(" on a
            #    blurred scan): given to whichever component is NEARER, ours or a
            #    neighbour's (a Voronoi split). Keeping only binarised pixels
            #    would erase faint real strokes; keeping all would leak the
            #    neighbouring line's faint edges into this crop.
            others = (sub_labels > 0) & ~own
            if others.any():
                d_own = cv2.distanceTransform((~own).astype(np.uint8), cv2.DIST_L2, 3)
                d_oth = cv2.distanceTransform((~others).astype(np.uint8), cv2.DIST_L2, 3)
                keep = own | (~others & (d_own <= d_oth))
            else:
                keep = np.ones_like(own)
            crop = np.where(keep[..., None], page_rgb[y0:y1, x0:x1], white[y0:y1, x0:x1])

            flags = sorted(flags_by_line.get(c, set()))
            # Dotted / dashed fill-in blanks ("........", "۔۔۔۔"): pure layout, no
            # text, but on short lines they dominate the image and readers turn
            # them into letters. Whiten them; record that a blank was there.
            leaders = _leader_chains([i for i in seg if i not in cut_comps], x0s, y0s, ws, hs, text_h)
            if leaders:
                dots = np.isin(sub_labels, leaders)
                dots = cv2.dilate(dots.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
                crop[dots] = 255
                flags = sorted(set(flags) | {"blank_field"})
            lines.append(TextLine(
                row=row_index, segment=seg_no, bbox=(x0, y0, x1, y1),
                image=Image.fromarray(crop.astype(np.uint8)),
                core=(int(cores[c][0]), int(cores[c][1])),
                n_components=int(seg.size), flags=flags,
                mask=keep,
            ))
        row_index += 1

    diagnostics = {
        "components": int(n - 1),
        "text_components": len(text_ids),
        "noise_components": int(noise[1:].sum()),
        "graphics": len(graphics),
        "line_cores": len(cores),
        "rows": row_index,
        "segments": len(lines),
        "flagged_segments": sum(1 for l in lines if l.flags),
        "text_height_px": round(text_h, 1),
        "skew_degrees": round(skew, 2),
    }
    dbg = None
    if debug:
        dbg = {"labels": labels, "stats": stats, "centroids": centroids, "assign": assign,
               "noise": noise, "graphic": graphic, "rule": rule_comp, "is_body": is_body,
               "cores": cores, "text_ids": text_ids, "ambiguous": ambiguous}
    return PageLayout(Image.fromarray(page_rgb), lines, text_h, skew, graphics, diagnostics, dbg)
