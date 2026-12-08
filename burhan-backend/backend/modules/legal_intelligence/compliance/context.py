"""Choose the statute text the model is allowed to see for one clause.

A section that fits is handed over whole, in the printed wording. A section that does not fit is handed
over as selected chunks of the clean text, in document order, with the gaps marked. Budgets are counted
with the embedding tokenizer and then tightened by 15% plus token_margin, because the judge model
tokenizes differently.
"""
import math
import re
from dataclasses import replace

from backend.modules.legal_intelligence.compliance.config import JudgeConfig
from backend.modules.legal_intelligence.compliance.messages import NO_EXTENT
from backend.modules.legal_intelligence.compliance.types import Candidate, Chunk, ClauseInput, ContextBlock

APPLICABILITY_CAP = 600
_SENTENCE_END = re.compile(r"[.;:!?][\"'”’)\]]*(?=\s|$)")
_EXTENT_WORD = re.compile(r"extent|application|commencement", re.I)


def token_count(embedder, texts) -> list[int]:
    """Token counts from embedder.model.tokenizer, the same tokenizer the chunker uses."""
    if not texts:
        return []
    ids = embedder.model.tokenizer(list(texts), add_special_tokens=False)["input_ids"]
    return [len(x) for x in ids]


def content_cap(allowance: int, config: JudgeConfig) -> int:
    """How many tokenizer tokens may be shown inside `allowance` after the 15% and the margin."""
    room = allowance - config.token_margin
    if room <= 0:
        return 0
    return int(room / 1.15)


def _priority(chunks: list[Chunk]) -> list[int]:
    """Selection order: best, chunk 1, 2nd and 3rd best, immediate neighbours, keyword hits, then the rest."""
    by_no = {c.chunk_no: c for c in chunks}
    if not by_no:
        return []
    ranked = sorted(chunks, key=lambda c: (-(c.cosine if c.cosine is not None else -1.0), c.chunk_no))
    best = ranked[0].chunk_no
    order: list[int] = []

    def add(no: int) -> None:
        if no in by_no and no not in order:
            order.append(no)

    add(best)
    add(1)
    for c in ranked[1:3]:
        add(c.chunk_no)
    add(best - 1)
    add(best + 1)
    for no in sorted(no for no, c in by_no.items() if c.kw_rank is not None):
        add(no)
    for no in sorted(by_no):
        add(no)
    return order


def select_parts(chunks, budget: int) -> list[int]:
    """Chunk numbers that fit in `budget` (sum of chunk.tokens), returned in document order.

    A single chunk that is larger than the budget is still returned, so the caller can truncate it
    instead of showing nothing. Later chunks that do not fit are skipped.
    """
    chunks = list(chunks)
    by_no = {c.chunk_no: c for c in chunks}
    chosen: list[int] = []
    used = 0
    for no in _priority(chunks):
        cost = by_no[no].tokens or 0
        if not chosen and cost > budget:
            return [no]
        if used + cost <= budget:
            chosen.append(no)
            used += cost
    return sorted(chosen)


def render_parts(chunks, selected) -> str:
    """Selected bodies in document order. Gaps, including a gap at either end, are named."""
    by_no = {c.chunk_no: c for c in chunks}
    picked = sorted(n for n in selected if n in by_no)
    if not picked:
        return ""
    last = max(c.chunk_count for c in chunks)
    lines: list[str] = []

    def gap(start: int, end: int) -> None:
        lines.append(f"[... part(s) {start}-{end} not shown ...]")

    if picked[0] > 1:
        gap(1, picked[0] - 1)
    for i, no in enumerate(picked):
        if i and no > picked[i - 1] + 1:
            gap(picked[i - 1] + 1, no - 1)
        ch = by_no[no]
        if ch.lead_in:
            lines.append(f"[context: {ch.lead_in}]")
        lines.append(ch.body)
    if picked[-1] < last:
        gap(picked[-1] + 1, last)
    return "\n".join(lines)


def _sentence_cut(text: str) -> str:
    ends = list(_SENTENCE_END.finditer(text))
    return text[:ends[-1].end()].rstrip() if ends else ""


def _fit_text(prefix: str, body: str, suffix: str, cap: int, embedder) -> str:
    """The longest prefix of `body` that keeps prefix+body+suffix inside `cap` tokens. Sentence end preferred."""
    words = body.split()
    lo, hi, best = 0, len(words), 0
    while lo <= hi:
        mid = (lo + hi) // 2
        piece = prefix + " ".join(words[:mid]) + suffix
        if token_count(embedder, [piece])[0] <= cap:
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1
    rough = " ".join(words[:best])
    cut = _sentence_cut(rough)
    if cut and token_count(embedder, [prefix + cut + suffix])[0] <= cap:
        return cut
    return rough


def _truncate_chunk(ch: Chunk, cap: int, embedder) -> str:
    prefix = f"[context: {ch.lead_in}]\n" if ch.lead_in else ""
    suffix = "\n[truncated]"
    if token_count(embedder, [prefix + ch.body])[0] <= cap:
        return prefix + ch.body
    body = _fit_text(prefix, ch.body, suffix, cap, embedder)
    return f"{prefix}{body}{suffix}"


def _show_parts(chunks: list[Chunk], cap: int, embedder) -> tuple[str, tuple[int, ...], bool]:
    if cap <= 0 or not chunks:
        return "", (), True
    by_no = {c.chunk_no: c for c in chunks}
    total = max(c.chunk_count for c in chunks)
    chosen: list[int] = []
    for no in _priority(chunks):
        trial = chosen + [no]
        text = render_parts(chunks, trial)
        if token_count(embedder, [text])[0] <= cap:
            chosen = trial
            continue
        if not chosen:
            return _truncate_chunk(by_no[no], cap, embedder), (no,), True
    shown = render_parts(chunks, chosen)
    complete = sorted(chosen) == list(range(1, total + 1))
    return shown, tuple(sorted(chosen)), not complete


def _reserved(raw: int, config: JudgeConfig) -> int:
    """Budget units a span of `raw` tokenizer tokens occupies: 15% plus the margin, paid once."""
    return math.ceil(raw * 1.15) + config.token_margin


def _grants(cands: list[Candidate], sizes: list[int], config: JudgeConfig) -> list[int]:
    """Budget units each section may spend.

    A section asks for the reserved cost of its text, capped at per_section_tokens. Spare context budget
    goes to the highest cosine, up to the full reserved cost. When the asks do not all fit, the highest
    cosine is funded first.
    """
    n = len(cands)
    order = sorted(range(n), key=lambda i: (-(cands[i].cosine if cands[i].cosine is not None else -1.0), cands[i].section_key))
    full = [_reserved(sizes[i], config) for i in range(n)]
    desired = [min(full[i], config.per_section_tokens) for i in range(n)]
    if sum(desired) <= config.context_tokens:
        grant = desired[:]
        spare = config.context_tokens - sum(grant)
        for i in order:
            extra = min(max(full[i] - grant[i], 0), spare)
            grant[i] += extra
            spare -= extra
        return grant
    grant = [0] * n
    left = config.context_tokens
    for i in order:
        take = min(desired[i], left)
        grant[i] = take
        left -= take
    return grant


def _label(cand: Candidate) -> str:
    where = f"§{cand.section_no}" if cand.section_no else "(schedule)"
    label = f"{cand.act_title} {where}"
    if cand.heading:
        label += f" - {cand.heading}"
    return label


def _versions(conn, version_ids: list[str]) -> dict[str, tuple[str, str]]:
    if not version_ids:
        return {}
    cur = conn.cursor()
    cur.execute("""SELECT version_id, coalesce(text_verbatim, ''), coalesce(text_clean, '')
                   FROM section_versions WHERE version_id = ANY(%s)""", (version_ids,))
    return {vid: (verbatim, clean) for vid, verbatim, clean in cur.fetchall()}


def _load_chunks(conn, version_id: str) -> list[Chunk]:
    cur = conn.cursor()
    cur.execute("""SELECT chunk_no, lead_in, body, tokens, (SELECT count(*) FROM section_chunks WHERE version_id = %s)
                   FROM section_chunks WHERE version_id = %s ORDER BY chunk_no""", (version_id, version_id))
    rows = cur.fetchall()
    return [Chunk(chunk_no=no, chunk_count=total, lead_in=lead, body=body or "", tokens=tokens or 0) for no, lead, body, tokens, total in rows]


def _block(cand: Candidate, shown: str, partial: bool, parts: tuple, total: int, kind: str, embedder) -> ContextBlock:
    return ContextBlock(section_key=cand.section_key, label=_label(cand), shown_text=shown, is_partial=partial,
                        parts_shown=parts, parts_total=total, tokens=token_count(embedder, [shown])[0] if shown else 0, text_kind=kind)


def build_blocks(conn, cands: list[Candidate], embedder, config: JudgeConfig) -> list[ContextBlock]:
    """One block per candidate. Whole verbatim when it fits; otherwise selected clean parts, gaps marked."""
    if not cands:
        return []
    texts = _versions(conn, [c.version_id for c in cands])
    verbatims = [texts.get(c.version_id, ("", ""))[0] for c in cands]
    sizes = token_count(embedder, verbatims)
    grants = _grants(cands, sizes, config)
    blocks = []
    for cand, verbatim, size, grant in zip(cands, verbatims, sizes, grants):
        cap = content_cap(grant, config)
        total = 1
        if size <= cap and verbatim.strip():
            chunks = list(cand.chunks)
            total = chunks[0].chunk_count if chunks else 1
            parts = tuple(range(1, total + 1)) if chunks else (1,)
            blocks.append(_block(cand, verbatim, False, parts, total, "verbatim_section", embedder))
            continue
        chunks = list(cand.chunks) if cand.chunked and cand.chunks else (_load_chunks(conn, cand.version_id) if cand.chunked else [])
        if chunks:
            counts = token_count(embedder, [c.body for c in chunks])
            chunks = [replace(c, tokens=n) for c, n in zip(chunks, counts)]
            shown, parts, partial = _show_parts(chunks, cap, embedder)
            blocks.append(_block(cand, shown, partial, parts, chunks[0].chunk_count, "clean_parts", embedder))
            continue
        if cap <= 0 or not verbatim.strip():
            blocks.append(_block(cand, "", True, (), 1, "verbatim_section", embedder))
            continue
        suffix = "\n[truncated]"
        body = _fit_text("", verbatim, suffix, cap, embedder)
        shown = verbatim if body == verbatim else body + suffix
        blocks.append(_block(cand, shown, shown != verbatim, (1,) if shown else (), 1, "verbatim_section", embedder))
    return blocks


def matching_terms(terms: list[tuple[str, str]], clause_text: str, limit: int = 8) -> list[tuple[str, str]]:
    """Definitions whose term is a whole word in the clause. Longest first, terms under 4 characters ignored."""
    ordered = sorted(terms, key=lambda item: len(item[0]), reverse=True)
    kept = []
    for term, text in ordered:
        if len(term) < 4:
            continue
        if re.search(r"\b" + re.escape(term) + r"\b", clause_text, re.I):
            kept.append((term, text))
        if len(kept) >= limit:
            break
    return kept


def _fit_applicability(items: list[tuple[ContextBlock, int]], cap: int = APPLICABILITY_CAP) -> list[ContextBlock]:
    """Drop whole blocks until the token cap holds. Xrefs go first, then definitions, then extent."""
    kept = list(items)
    for kind in ("xref", "definitions", "extent", "note"):
        while sum(n for _, n in kept) > cap and any(b.text_kind == kind for b, _ in kept):
            idx = max(i for i, (b, _) in enumerate(kept) if b.text_kind == kind)
            kept.pop(idx)
    return [b for b, _ in kept]


def _note(act_id: str, title: str, embedder) -> tuple[ContextBlock, int]:
    block = ContextBlock(section_key=f"{act_id}:extent-note", label=title, shown_text=NO_EXTENT, is_partial=False,
                         parts_shown=(), parts_total=0, tokens=0, text_kind="note")
    n = token_count(embedder, [NO_EXTENT])[0]
    return replace(block, tokens=n), n


def _make(section_key: str, label: str, text: str, kind: str, embedder) -> tuple[ContextBlock, int]:
    n = token_count(embedder, [text])[0] if text else 0
    block = ContextBlock(section_key=section_key, label=label, shown_text=text, is_partial=False, parts_shown=(1,),
                         parts_total=1, tokens=n, text_kind=kind)
    return block, n


def applicability_blocks(conn, cands: list[Candidate], clause: ClauseInput, embedder, config: JudgeConfig | None = None) -> list[ContextBlock]:
    """At most one extent block and one definitions block per Act, plus resolved cross-references.

    The whole list is capped at 600 tokens. When it overflows, cross-references are dropped first, then
    definitions, then extent. An Act with no extent or application section contributes the fixed note instead.
    Blocks whose section is already a candidate are left out.
    """
    del config  # the cap is fixed; the argument is accepted so callers can pass the judge config
    if not cands:
        return []
    act_ids = list(dict.fromkeys(c.act_id for c in cands))
    titles = {}
    for c in cands:
        titles.setdefault(c.act_id, c.act_title)
    seen = {c.section_key for c in cands}
    cur = conn.cursor()
    cur.execute("""SELECT s.act_id, s.section_key, s.heading, s.ordinal, s.section_no, a.title, coalesce(v.text_verbatim, '')
                   FROM sections s
                   JOIN section_versions v ON v.section_key = s.section_key AND v.is_current
                   JOIN acts a ON a.act_id = s.act_id
                   WHERE s.act_id = ANY(%s) AND NOT s.quarantined AND v.text_clean IS NOT NULL
                     AND (s.heading ILIKE '%%extent%%' OR s.heading ILIKE '%%application%%'
                          OR s.heading ILIKE '%%commencement%%' OR s.ordinal = 1)
                   ORDER BY s.act_id, s.ordinal""", (act_ids,))
    extent_rows: dict[str, tuple] = {}
    for row in cur.fetchall():
        act_id, key, heading, ordinal, no, title, text = row
        titles[act_id] = title
        current = extent_rows.get(act_id)
        real = bool(_EXTENT_WORD.search(heading or ""))
        if current is None or (real and not current[0]):
            extent_rows[act_id] = (real, key, heading, no, text)
    cur.execute("""SELECT s.act_id, d.term, d.text_verbatim, d.section_key
                   FROM definitions d JOIN sections s ON s.section_key = d.section_key
                   WHERE s.act_id = ANY(%s) ORDER BY length(d.term) DESC""", (act_ids,))
    defs: dict[str, list[tuple[str, str, str]]] = {}
    for act_id, term, text, key in cur.fetchall():
        defs.setdefault(act_id, []).append((term, text, key))
    keys = [c.section_key for c in cands]
    cur.execute("""SELECT x.target_key, s.section_no, s.heading, a.title, coalesce(v.text_verbatim, '')
                   FROM xrefs x
                   JOIN sections s ON s.section_key = x.target_key
                   JOIN section_versions v ON v.section_key = s.section_key AND v.is_current
                   JOIN acts a ON a.act_id = s.act_id
                   WHERE x.section_key = ANY(%s) AND x.resolved AND x.target_kind IN ('section', 'this_act')
                     AND NOT s.quarantined AND v.text_clean IS NOT NULL""", (keys,))
    xref_rows = cur.fetchall()
    items: list[tuple[ContextBlock, int]] = []
    for act_id in act_ids:
        chosen = extent_rows.get(act_id)
        if chosen and chosen[0] and chosen[1] not in seen:
            real, key, heading, no, text = chosen
            seen.add(key)
            where = f"§{no}" if no else "(schedule)"
            items.append(_make(key, f"{titles.get(act_id, act_id)} {where} - {heading or ''}".rstrip(" -"), text, "extent", embedder))
        elif not (chosen and chosen[0]):
            items.append(_note(act_id, titles.get(act_id, act_id), embedder))
        matched = matching_terms([(t, tx) for t, tx, k in defs.get(act_id, []) if k not in seen], clause.text)
        if matched:
            body = "\n".join(f"{term}: {text}" for term, text in matched)
            items.append(_make(f"{act_id}:definitions", f"{titles.get(act_id, act_id)} — definitions", body, "definitions", embedder))
    for key, no, heading, title, text in xref_rows:
        if key in seen:
            continue
        seen.add(key)
        where = f"§{no}" if no else "(schedule)"
        items.append(_make(key, f"{title} {where} - {heading or ''}".rstrip(" -"), text, "xref", embedder))
    return _fit_applicability(items)
