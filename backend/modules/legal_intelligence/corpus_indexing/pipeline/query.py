"""Query layer over the loaded corpus.

  * Default queries use the CURRENT version (is_current), which does not depend on any date.
  * "As of date D" is date-precision aware: a version whose boundary is only a year cannot be placed
    exactly, so the answer says so and returns every version that could apply, never silently picking one.
  * Verbatim text is what the user sees. Embeddings and the keyword index use the clean text.
"""
import re
from datetime import date

from backend.database.postgresql import vector_literal


def _range(value: str | None):
    """A legal-time string -> the [start, end) day range it can mean. None -> unbounded."""
    if value is None:
        return None
    if re.fullmatch(r"\d{4}", value):
        y = int(value)
        return date(y, 1, 1), date(y + 1, 1, 1)
    d = date.fromisoformat(value[:10])
    return d, date.fromordinal(d.toordinal() + 1)


def _row(cur):
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def get_current(conn, section_key: str) -> dict | None:
    cur = conn.cursor()
    cur.execute("""SELECT v.version_id, v.section_key, s.section_no, s.heading, s.amended, a.title AS act_title, a.act_id, a.category,
                          v.text_verbatim, v.text_clean, v.valid_from, v.valid_from_precision, v.text_known
                   FROM section_versions v JOIN sections s USING (section_key) JOIN acts a ON a.act_id = s.act_id
                   WHERE v.section_key=%s AND v.is_current""", (section_key,))
    rows = _row(cur)
    return rows[0] if rows else None


def as_of(conn, section_key: str, when: str) -> dict:
    """Versions of a section that apply on `when` (ISO date or year).

    ambiguity:
      exact            - exactly one version, and its whole interval contains the date
      approximate_date - a boundary date has only year precision, so more than one version could apply
      unknown_dates    - the chain has an unknown boundary, so the date cannot be placed
    """
    cur = conn.cursor()
    cur.execute("""SELECT version_id, version_no, valid_from, valid_from_precision, valid_to, valid_to_precision, text_known, is_current,
                          text_verbatim, change_type FROM section_versions WHERE section_key=%s ORDER BY version_no""", (section_key,))
    versions = _row(cur)
    q = _range(when)
    if q is None or not versions:
        return {"versions": [], "ambiguity": "unknown_dates"}
    possible, definite, unknown = [], [], False
    for v in versions:
        lo, hi = _range(v["valid_from"]), _range(v["valid_to"])
        if v["valid_from"] is None and v["version_no"] > 1:
            unknown = True
            possible.append(v)
            continue
        start_min = lo[0] if lo else date.min                    # earliest the version could have started
        start_max = lo[1] if lo else date.min                    # latest (exclusive) it could have started
        end_min = hi[0] if hi else date.max                      # earliest it could have ended
        end_max = hi[1] if hi else date.max
        may = start_min < q[1] and q[0] < end_max                # overlaps in at least one reading of the dates
        must = start_max <= q[0] and q[1] <= end_min             # applies in every reading of the dates
        if may:
            possible.append(v)
        if must:
            definite.append(v)
    if len(possible) == 1 and len(definite) == 1 and not unknown:
        return {"versions": possible, "ambiguity": "exact"}
    return {"versions": possible, "ambiguity": "unknown_dates" if unknown else "approximate_date",
            "warning": "version boundary dates are only known to the year (or unknown); more than one version may apply"}


_QUESTION_START = frozenset("what who whom whose which when where why how can could is are was were do does did may should shall will would if "
                            "am has have".split())
RRF_K = 10                  # measured: a small k lets a strong rank-1 from either list win (scripts/eval_retrieval.py, tuning notes in MASTER_PLAN)
QUESTION_FTS_WEIGHT = 0.1   # plain-language question: meaning matters, keyword hits are only a tie-breaker
LOOKUP_FTS_WEIGHT = 1.0     # heading, quoted phrase or a few keywords: exact words matter as much as meaning


# A contract clause is a statement, not a question ("The Employee shall work 60 hours per week."), but like a question it is plain language whose
# exact words rarely appear in the law, so it must get the meaning-first weight. Five or more words with one of these verbs = a clause statement.
_CLAUSE_MODALS = frozenset("shall must may will required entitled liable obliged".split())
CLAUSE_MIN_WORDS = 5
# An "all the words" keyword match inside a text this long is coincidence (almost any set of words occurs somewhere in 5+ pages), yet it would rank
# above every real match. Such a text is only eligible in the "any word" pass. Measured on three eval sets in tests/evals notes (STATUS.md).
ALL_WORDS_MAX_CHARS = 20_000


def classify_query(query: str) -> str:
    """'question' (natural language) or 'lookup' (heading, phrase, keywords). A deliberately plain rule: a question mark, a
    leading question/auxiliary word, nine or more words, or a clause statement (five or more words with shall/must/may/... in them)
    means a question; anything else is a lookup."""
    words = re.findall(r"[A-Za-z0-9']+", query.lower())
    if "?" in query or (words and words[0] in _QUESTION_START) or len(words) >= 9:
        return "question"
    if len(words) >= CLAUSE_MIN_WORDS and any(x in _CLAUSE_MODALS for x in words):
        return "question"
    return "lookup"


# ---------------------------------------------------------------- what the caller (and so the model) is handed
RESULT_TEXT_CAP = 3000      # characters per result. Above a normal chunk (about 500 tokens, ~2,000 characters; the longest stored is ~2,200) so a good chunk is never cut
TRUNCATION_NOTE = " [truncated, see full section]"
_PROVISO_END = re.compile(r"\b(?:provided(?:\s+further)?\s+that|except|subject\s+to)[\s,:;]*$", re.I)
_SENTENCE_END = re.compile(r"[.;:!?][\"'”’)\]]*(?=\s)")


def cap_text(text: str, limit: int = RESULT_TEXT_CAP) -> str:
    """At most `limit` characters plus TRUNCATION_NOTE. A longer text is cut at the last paragraph break, else the last sentence end, else the
    last space (only when that keeps at least half the limit), and the note says it was cut. Shorter text is returned unchanged."""
    if len(text) <= limit:
        return text
    head = text[:limit]
    floor = limit // 2
    cut = head.rfind("\n")
    if cut < floor:
        ends = [m.end() for m in _SENTENCE_END.finditer(head)]
        cut = ends[-1] if ends and ends[-1] >= floor else head.rfind(" ")
    if cut < floor:
        cut = limit
    return head[:cut].rstrip() + TRUNCATION_NOTE


def _ends_with_proviso(text: str) -> bool:
    """A chunk that stops at 'provided that' / 'except' / 'subject to' has lost the words that complete the rule."""
    return bool(_PROVISO_END.search(text.rstrip()))


def _attach_returned_text(cur, rows: list[dict], qv, words: list[str]) -> list[dict]:
    """Decide the text each (already ranked and limited) result carries. Ranking is NOT touched: this only replaces `text_verbatim`.
    A section that is stored as chunks returns the ONE chunk that best matches the query (by vector when there is a query vector, else by keyword
    rank), labelled "part k of n"; a section with no chunks returns whole. The cap is applied here, once, so every caller is protected.
    Chunk text is the CLEAN text (amendment markers removed); Browse and `get_current` still return the full verbatim section."""
    if not rows:
        return rows
    vids = [r["version_id"] for r in rows]
    cur.execute("SELECT version_id, count(*) FROM section_chunks WHERE version_id = ANY(%s) GROUP BY version_id", (vids,))
    counts = dict(cur.fetchall())
    chunked = [v for v in vids if v in counts]
    best: dict[str, tuple] = {}
    if chunked and qv is not None:
        cur.execute("""SELECT DISTINCT ON (version_id) version_id, chunk_no, lead_in, body FROM section_chunks
                       WHERE version_id = ANY(%s) AND embedding IS NOT NULL ORDER BY version_id, embedding <=> %s::vector""", (chunked, qv))
        best = {v: (n, lead, body) for v, n, lead, body in cur.fetchall()}
    left = [v for v in chunked if v not in best]                  # no query vector (keyword mode) or chunks without a vector: pick by keyword rank
    if left:
        cur.execute("""SELECT DISTINCT ON (version_id) version_id, chunk_no, lead_in, body FROM section_chunks WHERE version_id = ANY(%s)
                       ORDER BY version_id, ts_rank_cd(to_tsvector('english', body), to_tsquery('english', %s), 4) DESC, chunk_no""",
                    (left, " | ".join(words)))
        best.update({v: (n, lead, body) for v, n, lead, body in cur.fetchall()})
    for r in rows:
        full = r["text_verbatim"] or ""
        where = f"§{r['section_no']}" if r["section_no"] else "(schedule)"
        label = f"{r['act_title']} {where}" + (f" - {r['heading']}" if r.get("heading") else "")
        hit = best.get(r["version_id"])
        if hit:
            n, lead, body = hit
            text = (f"[context: {lead}]\n" if lead else "") + body
            if _ends_with_proviso(body) and n < counts[r["version_id"]]:        # keep the completion of the rule that the cut separated
                cur.execute("SELECT body FROM section_chunks WHERE version_id=%s AND chunk_no=%s", (r["version_id"], n + 1))
                nxt = cur.fetchone()
                if nxt and nxt[0].strip():
                    text += f"\n[continues in part {n + 1}: {nxt[0].strip().splitlines()[0]}]"
            r.update(chunk_no=n, chunk_count=counts[r["version_id"]], label=f"{label} (part {n} of {counts[r['version_id']]})", text_kind="clean_chunk")
        else:
            text = full
            r.update(chunk_no=None, chunk_count=None, label=label, text_kind="verbatim_section")
        capped = cap_text(text)
        r.update(section_chars=len(full), truncated=capped != text, text_verbatim=capped)
    return rows


def _keyword_hits(cur, words: list[str], base: str, w: str, args: list, limit: int, signals: bool = False) -> list[dict]:
    """The keyword (full-text) candidate list, best first. `kw_rank` is recorded only when signals is on, so a normal
    search result stays the same set of keys."""
    hits: list[dict] = []
    seen: set[str] = set()
    # A word written twice adds nothing to either pass, but ts_rank_cd pays for every repeat on every matching section
    # (a long clause repeats ~30% of its words). Same rows, order and scores on every clause of the stored documents.
    words = list(dict.fromkeys(words))
    for pass_no, ts_query in enumerate((" & ".join(words), " | ".join(words))):
        cap = " AND length(v.text_clean) <= %s" if pass_no == 0 else ""                  # see ALL_WORDS_MAX_CHARS
        cur.execute(f"""{base}, ts_rank_cd(v.tsv, to_tsquery('english', %s), 4) AS score
                        FROM section_versions v JOIN sections s USING (section_key) JOIN acts a ON a.act_id=s.act_id
                        WHERE {w}{cap} AND v.tsv @@ to_tsquery('english', %s) ORDER BY s.is_schedule, score DESC LIMIT %s""",
                    [ts_query] + args + ([ALL_WORDS_MAX_CHARS] if pass_no == 0 else []) + [ts_query, limit * 3])
        for r in _row(cur):
            if r["version_id"] not in seen:
                seen.add(r["version_id"])
                hits.append(r)
                if signals:
                    r["kw_rank"] = len(hits)                                             # 1-based position in this list, after append
    return hits


def _attach_signals(cur, rows: list[dict], qv, words: list[str]) -> None:
    """Add judge signals onto rows that are already ranked and limited. Ranking, rrf and vec_score are not touched.
    A keyword-only row has no vec_score; its cosine is read here from the stored embedding (section or best chunk)."""
    if not rows:
        return
    if qv is not None:
        vids = [r["version_id"] for r in rows]
        cur.execute("""SELECT v.version_id,
                              GREATEST(COALESCE(1 - (v.embedding <=> %s::vector), -1),
                                       COALESCE((SELECT max(1 - (c.embedding <=> %s::vector)) FROM section_chunks c
                                                  WHERE c.version_id = v.version_id AND c.embedding IS NOT NULL), -1)) AS cosine
                       FROM section_versions v WHERE v.version_id = ANY(%s)""", (qv, qv, vids))
        cos = dict(cur.fetchall())
        for r in rows:
            value = cos.get(r["version_id"])
            r["cosine"] = None if value is None or value <= -1 else float(value)
    chunked = [r for r in rows if r.get("chunked")]
    if not chunked:
        return
    vids = [r["version_id"] for r in chunked]
    cosine_sql, kw_sql, params = "NULL::float8", "NULL::float8", []
    if qv is not None:
        cosine_sql = "CASE WHEN c.embedding IS NULL THEN NULL ELSE 1 - (c.embedding <=> %s::vector) END"
        params.append(qv)
    if words:
        kw_sql = "ts_rank_cd(to_tsvector('english', coalesce(c.body, '')), to_tsquery('english', %s), 4)"
        params.append(" | ".join(words))
    cur.execute(f"""SELECT c.version_id, c.chunk_no, c.lead_in, c.body, c.tokens, {cosine_sql} AS cosine, {kw_sql} AS kw_score
                    FROM section_chunks c
                    WHERE c.version_id = ANY(%s) AND c.chunk_no <= 200
                    ORDER BY c.version_id, c.chunk_no""", params + [vids])
    by_vid: dict[str, list[dict]] = {}
    for vid, chunk_no, lead_in, body, tokens, cosine, kw_score in cur.fetchall():
        by_vid.setdefault(vid, []).append({
            "chunk_no": chunk_no, "lead_in": lead_in, "body": body, "tokens": tokens,
            "cosine": None if cosine is None else float(cosine),
            "kw_score": None if kw_score is None else float(kw_score),
        })
    cur.execute("""SELECT version_id FROM section_chunks WHERE version_id = ANY(%s) AND chunk_no > 200 GROUP BY version_id""", (vids,))
    truncated = {vid for (vid,) in cur.fetchall()}
    for r in chunked:
        r["chunk_rows"] = by_vid.get(r["version_id"], [])
        r["chunks_truncated"] = r["version_id"] in truncated


# A query naming an Act and a section number ("Contract Act section 73", "section 74 of the Contract Act")
# is an exact-identity lookup, not a ranking problem: no index carries section_no (the tsvector is heading +
# body text; the embedding only has it as a weak prefix), so a numeral like "73" matches wherever it happens
# to occur in some OTHER section's body, usually a cross-reference. This bypasses both and goes straight to
# sections.section_no, normalised the same way the parser does (sections.norm_num: hyphens dropped), matched
# against the Act's own title by its distinctive words, loosely (ILIKE), so wording/comma/year differences
# between the query and the stored title don't matter. Measured 2026-11-20: fixes 5 of 6 'section_number' CSV
# rows (the sixth names an Act that is not in the corpus) with zero false hits on the 31-question set or the
# 120 long-section sentences (several of which mention "section N" as a cross-reference, not a lookup).
_ACT_STOPWORDS = frozenset("the of a an act ordinance order regulation code law this that for and see under sub".split())
_SECTION_NUM = r"\d{1,4}(?:-[A-Za-z]{1,3}|[A-Za-z]{0,3})\b"      # "73", "489-F", "19E" - never a space before the letters
_SECTION_REF = re.compile(
    rf"(?:\bsec(?:tion|\.)?\s*(?P<no1>{_SECTION_NUM}))"
    rf"|(?:\b(?P<no2>{_SECTION_NUM})\s+of\s+the\b)", re.I)
DIRECT_MATCH_RRF = 1_000_000.0      # far above any fused rrf, so a direct hit always ranks first; see RRF_K above


def _act_phrase_words(phrase: str) -> list[str]:
    words = re.findall(r"[A-Za-z]{3,}", phrase.lower())
    return [w for w in words if w not in _ACT_STOPWORDS]


def _section_number_lookup(cur, query: str, base: str, w: str, args: list, limit: int) -> list[dict]:
    """[] unless the query names a section number AND leaves at least one distinctive Act-name word; see the
    note above `_ACT_STOPWORDS`. Exact match on the normalised section number, loose (ILIKE, every word)
    match on the Act title. Ordered by `s.ordinal` (there should be at most one match; `limit` just caps it)."""
    m = _SECTION_REF.search(query)
    if not m:
        return []
    no = m["no1"] or m["no2"]
    phrase = (query[:m.start()] + " " + query[m.end():]).strip()
    phrase = re.sub(r"^\s*of\s+the\b", "", phrase, flags=re.I).strip()
    sig_words = _act_phrase_words(phrase)
    if not sig_words:
        return []
    norm_no = re.sub(r"[^0-9A-Za-z]", "", no).upper()
    act_where = " AND ".join("a.title ILIKE %s" for _ in sig_words)
    cur.execute(f"""{base}
                    FROM section_versions v JOIN sections s USING (section_key) JOIN acts a ON a.act_id=s.act_id
                    WHERE {w} AND {act_where}
                      AND regexp_replace(upper(s.section_no), '[^0-9A-Z]', '', 'g') = %s
                    ORDER BY s.ordinal LIMIT %s""",
                args + [f"%{word}%" for word in sig_words] + [norm_no, limit])
    return _row(cur)


def _vector_hits(cur, embedder, query: str, base: str, w: str, args: list, limit: int):
    """The meaning (vector) candidate list, best first, and the query vector."""
    qv = vector_literal(embedder.encode([query])[0])
    cur.execute(f"""{base}, 1 - (v.embedding <=> %s::vector) AS score
                    FROM section_versions v JOIN sections s USING (section_key) JOIN acts a ON a.act_id=s.act_id
                    WHERE {w} AND v.embedding IS NOT NULL ORDER BY v.embedding <=> %s::vector LIMIT %s""", [qv] + args + [qv, limit * 3])
    vec = _row(cur)
    # Long sections have no whole-section vector: they are represented by chunks. A section's vector score is its BEST chunk
    # (never a sum, so a long section cannot crowd out short ones). Which text is returned for it is decided afterwards (_attach_returned_text).
    cur.execute(f"""{base}, 1 - (c.embedding <=> %s::vector) AS score
                    FROM section_chunks c JOIN section_versions v ON v.version_id=c.version_id JOIN sections s ON s.section_key=v.section_key
                    JOIN acts a ON a.act_id=s.act_id
                    WHERE {w} AND c.embedding IS NOT NULL ORDER BY c.embedding <=> %s::vector LIMIT %s""", [qv] + args + [qv, limit * 6])
    best: dict[str, dict] = {r["version_id"]: r for r in vec}
    for r in _row(cur):
        if r["version_id"] not in best or r["score"] > best[r["version_id"]]["score"]:
            best[r["version_id"]] = r
    return sorted(best.values(), key=lambda r: -r["score"])[:limit * 3], qv


def _heading_hits(cur, qv, base: str, w: str, args: list, limit: int) -> list[dict]:
    """Sections whose HEADING is closest in meaning to the query, best first (section_heading_vectors, migration 009).
    Empty when the table has no rows yet."""
    cur.execute(f"""{base}, 1 - (h.embedding <=> %s::vector) AS score
                    FROM section_heading_vectors h JOIN section_versions v ON v.version_id=h.version_id
                    JOIN sections s ON s.section_key=v.section_key JOIN acts a ON a.act_id=s.act_id
                    WHERE {w} AND h.embedding IS NOT NULL ORDER BY h.embedding <=> %s::vector LIMIT %s""", [qv] + args + [qv, limit * 3])
    return _row(cur)


def fetch_sections(conn, section_keys: list[str], query: str, embedder=None) -> list[dict]:
    """The CURRENT version of each named section, in the same row shape as search(..., signals=True), in the order given.
    Used for sections chosen by rule (the clause-topic map), not by ranking: `rrf` is 0 and the caller ranks them.
    `query` (the clause) only picks the best chunk of a long section and sets `cosine`; it never filters.
    Missing, quarantined, omitted or empty sections are left out silently, so a stale key cannot break a search."""
    keys = list(dict.fromkeys(k for k in section_keys if k))
    if not keys:
        return []
    cur = conn.cursor()
    cur.execute("""SELECT v.version_id, v.section_key, s.section_no, s.heading, a.title AS act_title, a.category, a.load_status,
                          s.text_flag, v.text_verbatim, s.amended, s.act_id, s.is_schedule, s.is_omitted_stub, s.quarantined,
                          v.section_sha256, v.chunked, length(v.text_verbatim) AS verbatim_chars, a.load_notes
                   FROM section_versions v JOIN sections s USING (section_key) JOIN acts a ON a.act_id = s.act_id
                   WHERE v.is_current AND v.text_clean IS NOT NULL AND v.section_key = ANY(%s)
                     AND NOT s.quarantined AND NOT s.is_omitted_stub""", (keys,))
    found = {r["section_key"]: r for r in _row(cur)}
    rows = [{**found[k], "rrf": 0.0, "kw_score": None, "vec_score": None} for k in keys if k in found]
    words = re.findall(r"[A-Za-z0-9]{2,}", query)
    qv = vector_literal(embedder.encode([query])[0]) if (embedder is not None and rows) else None
    _attach_signals(cur, rows, qv, words)
    return _attach_returned_text(cur, rows, qv, words)


def search(conn, query: str, embedder=None, category: "str | list | tuple | None" = None, act_id: str | None = None, limit: int = 10,
           mode: str = "auto", fts_weight: float | None = None, signals: bool = False, heading_weight: float = 0.0) -> list[dict]:
    """Search over CURRENT clean text. mode='hybrid' (default): full-text rank plus vector similarity when an embedder
    is given, fused by weighted reciprocal rank; 'fts' or 'vector' use one method alone (used to measure each).
    mode='auto' (default) is 'hybrid' with the keyword weight chosen by classify_query(); 'hybrid' uses fts_weight (default 1.0).
    Each result's `text_verbatim` is what to show or send to a model, never more than RESULT_TEXT_CAP characters: the whole verbatim section when it is
    short, or, for a section stored as chunks, the single best-matching chunk (clean text) with `chunk_no`, `chunk_count` and a `label` such as
    "Act §2 - Heading (part 3 of 9)". `section_chars` is the full section's length, `text_kind` says which it is, `truncated` whether the cap cut it.
    The full verbatim section is always available from get_current() (and the Browse page).
    signals=False (the default) returns exactly the same keys as before. signals=True only adds keys: act and section
    flags, section_sha256, load_notes, a cosine for every ranked row when an embedder is given (including a keyword-only
    row, whose vec_score stays None), kw_rank / vec_rank, and chunk_rows for a chunked section.
    category may be one name or a list of names (any of them). heading_weight > 0 (and an embedder) adds a third ranked list,
    the sections whose heading is closest in meaning, fused like the others; 0 (the default) leaves the result exactly as before."""
    cur = conn.cursor()
    # Natural-language questions rarely contain every word of the answer, so there are two passes: sections that
    # contain ALL the content words come first, then sections that contain ANY of them. Stop words are dropped by
    # the 'english' configuration. Ranking uses cover density normalised by how close together the matched words
    # sit (flag 4); on the labelled question set that was the largest single gain (see scripts/eval_retrieval.py).
    # Schedules repeat common words across huge tables, so inside each pass sections rank before schedules; a schedule
    # that matches ALL the words still beats a section that matches only some.
    words = re.findall(r"[A-Za-z0-9]{2,}", query)
    if not words:
        # No Latin/digit tokens (e.g. a query entirely in Urdu script): the keyword index (tsvector, 'english'
        # config) has nothing to match on, but bge-m3 is multilingual and can still embed the query. A bare
        # 'fts' call, or no embedder, genuinely cannot search at all. Otherwise fall through to meaning search
        # alone, so the caller gets a real (if possibly weak) result and a similarity score, rather than a
        # silent [] that looks identical to "searched and found nothing".
        if embedder is None or mode == "fts":
            return []
        mode = "vector"
    if mode == "auto":
        fts_weight = QUESTION_FTS_WEIGHT if classify_query(query) == "question" else LOOKUP_FTS_WEIGHT
        mode = "hybrid"
    fts_weight = 1.0 if fts_weight is None else fts_weight
    where, args = ["v.is_current", "v.text_clean IS NOT NULL"], []
    if category and isinstance(category, (list, tuple, set)):
        where.append("a.category = ANY(%s)"); args.append(list(category))
    elif category:
        where.append("a.category=%s"); args.append(category)
    if act_id:
        where.append("a.act_id=%s"); args.append(act_id)
    w = " AND ".join(where)
    base = """SELECT v.version_id, v.section_key, s.section_no, s.heading, a.title AS act_title, a.category, a.load_status, s.text_flag, v.text_verbatim, s.amended"""
    if signals:
        base += ", s.act_id, s.is_schedule, s.is_omitted_stub, s.quarantined, v.section_sha256, v.chunked, length(v.text_verbatim) AS verbatim_chars, a.load_notes"
    fts = _keyword_hits(cur, words, base, w, args, limit, signals) if mode in ("hybrid", "fts") else []
    vec, qv = _vector_hits(cur, embedder, query, base, w, args, limit) if (embedder is not None and mode in ("hybrid", "vector")) else ([], None)
    heads: list[dict] = []
    if heading_weight > 0 and embedder is not None and mode in ("hybrid", "vector"):
        heads = _heading_hits(cur, qv if qv is not None else vector_literal(embedder.encode([query])[0]), base, w, args, limit)
    fused: dict[str, dict] = {}
    for weight, rank_list, score_key in ((fts_weight, fts, "kw_score"), (1.0, vec, "vec_score"), (heading_weight, heads, "heading_score")):
        for rank, r in enumerate(rank_list, 1):
            e = fused.setdefault(r["version_id"], {**r, "rrf": 0.0, "kw_score": None, "vec_score": None})
            e["rrf"] += weight / (RRF_K + rank)
            if score_key == "heading_score":
                if signals:
                    e["heading_rank"] = rank
                continue
            e[score_key] = r["score"]          # `score` is whichever list the row met first (keyword rank OR cosine); these two are never mixed
            if signals and score_key == "kw_score":
                e["kw_rank"] = r["kw_rank"]    # copy across: the entry may already exist from the other list
            elif signals and score_key == "vec_score":
                e["vec_rank"] = rank
    if mode == "hybrid":                       # not for a bare 'fts'/'vector' call: those measure one method alone
        for r in _section_number_lookup(cur, query, base, w, args, limit):
            e = fused.setdefault(r["version_id"], {**r, "rrf": 0.0, "kw_score": None, "vec_score": None})
            e["rrf"] = DIRECT_MATCH_RRF
    ranked = sorted(fused.values(), key=lambda r: -r["rrf"])[:limit]
    if signals:
        _attach_signals(cur, ranked, qv, words)
    return _attach_returned_text(cur, ranked, qv, words)
