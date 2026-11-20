"""Structure-aware chunking for sections that are too long for one embedding (the model reads at most 512 tokens).

Only LONG sections are touched. Short sections keep their single whole-section vector exactly as before.

How a long section is cut (in this order, stopping as soon as every piece fits):
  1. Sub-clause structure. Legal text is already laid out in lines that start with (1), (2) ... then (a), (b) ... (i), (ii) ...
     The section is cut at the highest level that has two or more such lines; a piece that is still too long is cut again at the
     next level down.
  2. Sentences. A piece with no more structure is cut between sentences.
  3. Words. A single sentence longer than the limit (a table row, a long list) is cut into even word groups.
Then neighbouring small pieces are packed together until a chunk is full, so no chunk is a useless fragment.

What each chunk is given so it makes sense on its own:
  * the same prefix the whole-section vector uses: "<Act title>. Section <no>. <heading>"
  * a LEAD-IN: the line above the item ("A person is guilty if,--" above (a), (b), (c)), or, after a sentence cut, the previous sentence.
The lead-in is context for the model only. It is stored apart from the body, and the bodies of a section's chunks, in order,
reproduce the section's text exactly (nothing dropped, nothing repeated). A hit on any chunk returns the WHOLE verbatim section.
"""
import re

LIMIT = 500          # max tokens in one embedding input (the model reads 512, two are special tokens; the rest is margin)
LEAD_CAP = 60        # max tokens of lead-in per chunk
SAFE_MAX = 510       # hard ceiling checked after building
LEVELS = [re.compile(r"^\(\d+[A-Za-z]?\)"), re.compile(r"^\(([a-z]{1,3}|[A-Z]{1,2})\)")]
_SENT = re.compile(r"(?<=[.;:])\s+|\n+")


def _trim_words(text: str, count, cap: int) -> str:
    """Cut text to at most `cap` tokens on a word boundary, keeping its END: the last words are the ones that lead into the
    items ("... such rules may,—"), so those are the words worth carrying. A cut text starts with an ellipsis."""
    words = text.split()
    cut = False
    while words and count([" ".join(words)])[0] > cap:
        words = words[len(words) - max(1, int(len(words) * 0.8)):] if len(words) > 1 else []
        cut = True
    return ("… " if cut and words else "") + " ".join(words)


def _structure(lines: list[str], level: int):
    """The first level >= `level` with two or more marker lines. Returns (level, marker line indexes) or None."""
    for lv in range(level, len(LEVELS)):
        idx = [i for i, ln in enumerate(lines) if LEVELS[lv].match(ln.lstrip())]
        if len(idx) >= 2:
            return lv, idx
    return None


def _pieces(text: str, level: int, lead: str, count, budget: int) -> list[tuple[str, str]]:
    """(body, lead) pieces following the sub-clause structure; oversize pieces are left for the sentence/word cut."""
    lines = text.split("\n")
    found = _structure(lines, level)
    if found is None:
        return [(text, lead)]
    lv, idx = found
    out: list[tuple[str, str]] = []
    head = "\n".join(lines[: idx[0]]).strip()
    child_lead = _trim_words(head, count, LEAD_CAP) if head else lead
    if head:
        out.append((head, lead))
    bounds = idx + [len(lines)]
    for a, b in zip(bounds, bounds[1:]):
        seg = "\n".join(lines[a:b]).strip()
        if not seg:
            continue
        if count([seg])[0] <= budget:
            out.append((seg, child_lead))
        else:
            out += _pieces(seg, lv + 1, child_lead, count, budget)
    return out


def _window(text: str, lead: str, count, budget: int) -> list[tuple[str, str]]:
    """Sentence groups (then even word groups for one huge sentence). The lead-in of each later group is the previous sentence."""
    sents = [s.strip() for s in _SENT.split(text) if s.strip()]
    expanded: list[str] = []
    for s in sents:
        n = count([s])[0]
        if n <= budget:
            expanded.append(s)
            continue
        words = s.split()
        parts = -(-n // max(budget - 10, 20))
        size = -(-len(words) // parts)
        expanded += [" ".join(words[i:i + size]) for i in range(0, len(words), size)]
    out, cur, cur_n, cur_lead = [], [], 0, lead
    counts = count(expanded) if expanded else []
    for s, n in zip(expanded, counts):
        if cur and cur_n + n > budget:
            out.append(("\n".join(cur), cur_lead))
            cur_lead = _trim_words(cur[-1], count, LEAD_CAP)
            cur, cur_n = [], 0
        cur.append(s)
        cur_n += n
    if cur:
        out.append(("\n".join(cur), cur_lead))
    return out


def split_section(text: str, count, prefix_tokens: int, limit: int = LIMIT, min_body: int = 60) -> list[dict]:
    """Cut one long section into chunks. `count(list_of_str) -> list_of_token_counts` (the real tokenizer, or a fake in tests).
    Each chunk: {chunk_no, body, lead_in, method ('structure' or 'window'), tokens (of body)}."""
    text = text.strip()
    budget = max(limit - prefix_tokens - LEAD_CAP, 120)
    pieces: list[tuple[str, str, str]] = []                      # body, lead, method
    for body, lead in _pieces(text, 0, "", count, budget):
        if count([body])[0] <= budget:
            pieces.append((body, lead, "structure"))
        else:
            pieces += [(b, ld, "window") for b, ld in _window(body, lead, count, budget)]
    sizes = count([p[0] for p in pieces])
    chunks: list[dict] = []
    cur: list[tuple[str, str, str, int]] = []
    cur_n = 0
    for (body, lead, method), n in zip(pieces, sizes):
        if cur and cur_n + n > budget:
            chunks.append(cur)
            cur, cur_n = [], 0
        cur.append((body, lead, method, n))
        cur_n += n
    if cur:
        chunks.append(cur)
    if len(chunks) > 1:                                          # a too-small last chunk joins the one before it when it fits
        tail_n = sum(p[3] for p in chunks[-1])
        if tail_n < min_body and sum(p[3] for p in chunks[-2]) + tail_n <= budget:
            chunks[-2] += chunks.pop()
    out = []
    for i, group in enumerate(chunks, 1):
        out.append({"chunk_no": i, "body": "\n".join(p[0] for p in group), "lead_in": group[0][1] or None,
                    "method": "window" if any(p[2] == "window" for p in group) else "structure", "tokens": sum(p[3] for p in group)})
    return out


def chunk_embedding_text(prefix: str, chunk: dict) -> str:
    """What the model reads for a chunk: prefix, then the lead-in, then the chunk text."""
    return " ".join(x for x in (prefix, chunk.get("lead_in"), chunk["body"]) if x).strip()


def is_lossless(text: str, chunks: list[dict]) -> bool:
    """The chunk bodies, in order, are exactly the section's words: nothing dropped, repeated or reordered."""
    return " ".join(text.split()) == " ".join(" ".join(c["body"] for c in chunks).split())


# ---------------- database jobs ----------------
def chunk_long_sections(conn, embedder, limit_rows: int | None = None) -> dict:
    """Find current, searchable sections whose embedding text is longer than LIMIT tokens; replace their (truncated) whole-section
    vector by chunks. Safe to repeat: sections already chunked are skipped; chunks of superseded versions are removed."""
    from .embed import embedding_text
    tok = embedder.model.tokenizer

    def count(texts):
        return [len(x) for x in tok(texts, add_special_tokens=False)["input_ids"]] if texts else []

    cur = conn.cursor()
    cur.execute("""DELETE FROM section_chunks c USING section_versions v WHERE c.version_id = v.version_id AND NOT v.is_current""")
    cur.execute("""SELECT v.version_id, v.section_key, a.title, s.section_no, coalesce(v.heading, s.heading), v.text_clean
                   FROM section_versions v JOIN sections s USING (section_key) JOIN acts a ON a.act_id = s.act_id
                   WHERE v.is_current AND NOT v.chunked AND NOT s.quarantined AND v.text_clean IS NOT NULL AND length(btrim(v.text_clean)) > 0
                   ORDER BY v.version_id""" + (f" LIMIT {int(limit_rows)}" if limit_rows else ""))
    rows = cur.fetchall()
    full = count([embedding_text(t, n, h, c) for _, _, t, n, h, c in rows])
    stats = {"checked": len(rows), "chunked_sections": 0, "chunks": 0, "structure_chunks": 0, "window_chunks": 0, "not_lossless": [], "over_limit": 0}
    for (vid, key, title, no, heading, clean), ntok in zip(rows, full):
        if ntok <= LIMIT:
            continue
        prefix = embedding_text(title, no, heading, "")
        chunks = split_section(clean, count, count([prefix])[0])
        if not is_lossless(clean, chunks):
            stats["not_lossless"].append(vid)                  # never store a chunking that loses text
            continue
        texts = [chunk_embedding_text(prefix, c) for c in chunks]
        stats["over_limit"] += sum(1 for n in count(texts) if n > SAFE_MAX)
        for c in chunks:
            cur.execute("""INSERT INTO section_chunks (chunk_id,version_id,section_key,chunk_no,lead_in,body,method,tokens) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                           ON CONFLICT (chunk_id) DO NOTHING""", (f"{vid}:c{c['chunk_no']}", vid, key, c["chunk_no"], c["lead_in"], c["body"], c["method"], c["tokens"]))
            stats["structure_chunks" if c["method"] == "structure" else "window_chunks"] += 1
        cur.execute("UPDATE section_versions SET chunked = true, embedding = NULL WHERE version_id = %s", (vid,))
        stats["chunked_sections"] += 1
        stats["chunks"] += len(chunks)
    conn.commit()
    return stats


def embed_chunks(conn, embedder, batch: int = 32, commit_every: int = 2, limit: int | None = None) -> int:
    """Embed every chunk that has no vector yet, with the same model and settings as whole sections."""
    from backend.database.postgresql import vector_literal
    from .embed import embedding_text
    cur = conn.cursor()
    cur.execute("""SELECT c.chunk_id, a.title, s.section_no, coalesce(v.heading, s.heading), c.lead_in, c.body
                   FROM section_chunks c JOIN section_versions v ON v.version_id = c.version_id JOIN sections s ON s.section_key = c.section_key
                   JOIN acts a ON a.act_id = s.act_id WHERE c.embedding IS NULL AND v.is_current""" + (f" LIMIT {int(limit)}" if limit else ""))
    todo = [(cid, chunk_embedding_text(embedding_text(t, n, h, ""), {"lead_in": lead, "body": body})) for cid, t, n, h, lead, body in cur.fetchall()]
    todo.sort(key=lambda x: len(x[1]))
    done = 0
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        for (cid, _), v in zip(chunk, embedder.encode([t for _, t in chunk])):
            cur.execute("UPDATE section_chunks SET embedding=%s::vector WHERE chunk_id=%s", (vector_literal(v), cid))
        done += len(chunk)
        if (i // batch) % commit_every == 0:
            conn.commit()
    conn.commit()
    return done


def embed_everything(conn, embedder) -> dict:
    """Chunk the long sections, embed whole short sections, embed the chunks. One call for a full (re-)embedding."""
    from .embed import embed_current
    stats = chunk_long_sections(conn, embedder)
    n_sections = embed_current(conn, embedder, limit=400, batch=32, commit_every=2)
    total = n_sections
    while n_sections:
        n_sections = embed_current(conn, embedder, limit=400, batch=32, commit_every=2)
        total += n_sections
    return {**stats, "sections_embedded": total, "chunks_embedded": embed_chunks(conn, embedder)}
