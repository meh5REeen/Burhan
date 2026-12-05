"""Public values the clause judge passes between its steps. Every type is frozen."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ClauseInput:
    """One contract clause. quantities items are {"raw", "value", "unit", "per"}."""
    clause_id: str
    text: str
    heading: str | None = None
    quantities: tuple = ()


@dataclass(frozen=True)
class ContractProfile:
    contract_type: str
    parties: tuple = ()
    jurisdiction: str | None = None
    summary: str | None = None


@dataclass(frozen=True)
class Chunk:
    chunk_no: int
    chunk_count: int
    lead_in: str | None
    body: str
    tokens: int
    cosine: float | None = None
    kw_rank: int | None = None


@dataclass(frozen=True)
class Candidate:
    section_key: str
    version_id: str
    act_id: str
    act_title: str
    section_no: str | None
    heading: str | None
    category: str | None
    is_schedule: bool
    is_omitted_stub: bool
    text_flag: str | None
    load_status: str | None
    source_gaps: dict | None
    section_sha256: str | None
    section_chars: int | None
    chunked: bool
    cosine: float | None
    kw_rank: int | None
    kw_score: float | None
    rrf: float
    chunks: tuple = ()


@dataclass(frozen=True)
class ContextBlock:
    section_key: str
    label: str
    shown_text: str
    is_partial: bool
    parts_shown: tuple
    parts_total: int
    tokens: int
    text_kind: str


@dataclass(frozen=True)
class Finding:
    """quote, section_key, verdict, explanation come from the model. The rest is filled by verification."""
    quote: str
    section_key: str
    verdict: str
    explanation: str
    quote_verified: bool = False
    quote_location: str = "unverified"
    verbatim_quote: str | None = None
    downgraded_from: str | None = None
    warnings: tuple = ()


@dataclass(frozen=True)
class ClauseResult:
    clause_id: str
    overall: str
    status_message: str
    findings: tuple
    candidates_shown: tuple
    best_cosine: float | None
    provider: str
    model: str
    prompt_version: str
    llm_called: bool
    cached: bool
    error: str | None = None
    latency_ms: int | None = None
