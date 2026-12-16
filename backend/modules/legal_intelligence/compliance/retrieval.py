"""Turn one clause into statute candidates, and decide whether they are strong enough to judge.

The keyword weight is fixed. mode='auto' would switch that weight when the clause is short, so the judge
always passes it explicitly.
"""
import json

from backend.database.postgresql import vector_literal
from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import QUESTION_FTS_WEIGHT, fetch_sections, search
from backend.modules.legal_intelligence.compliance.config import JudgeConfig
from backend.modules.legal_intelligence.compliance.focus import focus_queries
from backend.modules.legal_intelligence.compliance.recall import categories_for, fuse
from backend.modules.legal_intelligence.compliance.topics import sections_for
from backend.modules.legal_intelligence.compliance.types import Candidate, Chunk, ClauseInput, ContractProfile

CLAUSE_FTS_WEIGHT = QUESTION_FTS_WEIGHT     # 0.1: a clause's exact words are rarely in the law


def _source_gaps(notes) -> dict | None:
    if isinstance(notes, str):
        try:
            notes = json.loads(notes)
        except json.JSONDecodeError:
            return None
    if not isinstance(notes, dict):
        return None
    gaps = notes.get("source_gaps")
    return gaps if isinstance(gaps, dict) else None


def _row_has_text(row: dict) -> bool:
    """False when the stored text is missing or blank. Search already skips NULL text_clean; this also drops an empty string."""
    if (row.get("text_verbatim") or "").strip():
        return True
    return any((c.get("body") or "").strip() for c in (row.get("chunk_rows") or []))


def _chunks(row: dict) -> tuple:
    raw = list(row.get("chunk_rows") or [])
    count = row.get("chunk_count") or len(raw)
    ranked = sorted((c for c in raw if (c.get("kw_score") or 0) > 0), key=lambda c: (-float(c["kw_score"]), c["chunk_no"]))
    ranks = {c["chunk_no"]: i for i, c in enumerate(ranked, 1)}
    return tuple(
        Chunk(chunk_no=c["chunk_no"], chunk_count=count, lead_in=c.get("lead_in"), body=c.get("body") or "",
              tokens=c.get("tokens") or 0, cosine=c.get("cosine"),
              kw_rank=c["kw_rank"] if c.get("kw_rank") is not None else ranks.get(c["chunk_no"]))
        for c in raw
    )


def _candidate(row: dict) -> Candidate:
    return Candidate(
        section_key=row["section_key"], version_id=row["version_id"], act_id=row.get("act_id") or "",
        act_title=row.get("act_title") or "", section_no=row.get("section_no"), heading=row.get("heading"),
        category=row.get("category"), is_schedule=bool(row.get("is_schedule")),
        is_omitted_stub=bool(row.get("is_omitted_stub")), text_flag=row.get("text_flag"),
        load_status=row.get("load_status"), source_gaps=_source_gaps(row.get("load_notes")),
        section_sha256=row.get("section_sha256"), section_chars=row.get("section_chars"),
        chunked=bool(row.get("chunked")), cosine=row.get("cosine"), kw_rank=row.get("kw_rank"),
        kw_score=row.get("kw_score"), rrf=row["rrf"], chunks=_chunks(row),
    )


def _run(conn, text: str, embedder, config: JudgeConfig, category) -> list[dict]:
    """One hybrid search at the clause weight. Quarantined rows and rows with no text are dropped. Sorted by rrf."""
    rows = search(conn, text, embedder=embedder, category=category, limit=config.search_limit, mode="hybrid",
                  fts_weight=CLAUSE_FTS_WEIGHT, signals=True,
                  heading_weight=config.heading_weight if config.heading_search else 0.0)
    kept = [r for r in rows if not r.get("quarantined") and _row_has_text(r)]
    kept.sort(key=lambda r: (-float(r["rrf"]), r["section_key"]))
    return kept


def _recosine(conn, rows: list[dict], embedder, text: str) -> None:
    """Set each row's `cosine` against the FULL clause. A row found only by a shortened query carries a cosine against that
    shorter text, and min_cosine / weak_cosine were chosen for full clauses."""
    if not rows or embedder is None:
        return
    qv = vector_literal(embedder.encode([text])[0])
    cur = conn.cursor()
    cur.execute("""SELECT v.version_id,
                          GREATEST(COALESCE(1 - (v.embedding <=> %s::vector), -1),
                                   COALESCE((SELECT max(1 - (c.embedding <=> %s::vector)) FROM section_chunks c
                                              WHERE c.version_id = v.version_id AND c.embedding IS NOT NULL), -1))
                   FROM section_versions v WHERE v.version_id = ANY(%s)""", (qv, qv, [r["version_id"] for r in rows]))
    cos = dict(cur.fetchall())
    for row in rows:
        value = cos.get(row["version_id"])
        row["cosine"] = None if value is None or value <= -1 else float(value)


def clause_search(conn, clause: ClauseInput, embedder, config: JudgeConfig, category: str | None = None,
                  profile: ContractProfile | None = None) -> list[Candidate]:
    """Hybrid search at the clause weight. Quarantined rows and rows with no text are dropped. Sorted by rrf.

    With every recall switch off this is one search, exactly as before. The switches add more ranked lists that are merged
    by reciprocal rank: the Acts that usually govern the contract type (boost_category), a shortened clause (focus_query),
    the sections the clause-topic map names for this clause (topic_map, topics.py), and, inside each search, the heading
    list (heading_search)."""
    primary = _run(conn, clause.text, embedder, config, category)
    lists = [primary]
    full_cosine = {row["section_key"] for row in primary}
    folders = categories_for(profile.contract_type) if (config.boost_category and profile is not None and not category) else []
    if folders:
        lists.append(_run(conn, clause.text, embedder, config, folders))
        full_cosine |= {row["section_key"] for row in lists[-1]}
    if config.focus_query:
        for text in focus_queries(clause.text):
            lists.append(_run(conn, text, embedder, config, category))
            if folders:
                lists.append(_run(conn, text, embedder, config, folders))
    weights = [1.0] * len(lists)
    if config.topic_map:
        kind = profile.contract_type if profile is not None else ""
        mapped = [r for r in fetch_sections(conn, sections_for(clause.text, contract_type=kind), clause.text, embedder) if _row_has_text(r)]
        if mapped:                                  # cosine is already against the full clause
            lists.append(mapped)
            weights.append(config.topic_weight)
            full_cosine |= {row["section_key"] for row in mapped}
    if len(lists) == 1:
        merged = primary
    else:
        merged = fuse(lists, config.search_limit, weights)
        _recosine(conn, [row for row in merged if row["section_key"] not in full_cosine], embedder, clause.text)
        merged.sort(key=lambda r: (-float(r["rrf"]), r["section_key"]))
    return [_candidate(r) for r in merged]


def decide(candidates: list[Candidate], config: JudgeConfig) -> tuple[str, float | None]:
    """('proceed' | 'weak' | 'nothing_matched', best cosine).

    No candidates, or a best cosine below config.min_cosine: nothing_matched, and the judge makes no model call.
    From min_cosine up to but not including weak_cosine: weak (still judged; every finding starts at needs_review).
    At or above weak_cosine: proceed. If every cosine is None (no embedder), weak — never nothing_matched.
    """
    if not candidates:
        return "nothing_matched", None
    known = [c.cosine for c in candidates if c.cosine is not None]
    if not known:
        return "weak", None
    best = max(known)
    if best < config.min_cosine:
        return "nothing_matched", best
    if best < config.weak_cosine:
        return "weak", best
    return "proceed", best


def _usable(candidate: Candidate) -> bool:
    if candidate.section_chars:
        return True
    return any((chunk.body or "").strip() for chunk in candidate.chunks)


def build(candidates: list[Candidate], config: JudgeConfig) -> list[Candidate]:
    """Drop an omitted stub that has no usable text. Keep top_n. Equal rrf is broken by cosine, then section_key."""
    kept = [c for c in candidates if not (c.is_omitted_stub and not _usable(c))]
    kept.sort(key=lambda c: (-c.rrf, -(c.cosine if c.cosine is not None else float("-inf")), c.section_key))
    return kept[:config.top_n]
