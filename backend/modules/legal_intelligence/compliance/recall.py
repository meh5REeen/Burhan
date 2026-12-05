"""Recall helpers for clause retrieval: which Acts usually govern a contract type, and how to merge several ranked lists.

The category list is a BOOST, never a filter. Folders are only where the PDF was saved (the Electronic Transactions
Ordinance sits under 'Rent Laws'), so a filter would hide laws that apply. The search runs once without the list and
once inside it; a section that ranks well in both rises.
"""
from backend.modules.legal_intelligence.corpus_indexing.pipeline.query import RRF_K

# contract type keyword -> dataset folders. Civil Laws holds the Contract Act, so every type includes it.
_COMMON = ("Civil Laws",)
_TYPES = (
    (("employ", "service", "labour", "labor", "work", "job", "consult"), ("Labour Laws", "Service Laws")),
    (("lease", "rent", "tenan", "landlord"), ("Rent Laws", "LandProperty Laws")),
    (("sale", "purchase", "property", "land"), ("LandProperty Laws", "Land Reform Laws")),
    (("partner", "company", "shareholder", "joint venture"), ("Companies Laws",)),
    (("loan", "bank", "finance", "credit", "guarantee"), ("BankingFinancial Laws",)),
)


def categories_for(contract_type: str | None) -> list[str]:
    """Folders to boost for this contract type. [] when the type is empty (nothing to boost)."""
    text = (contract_type or "").strip().lower()
    if not text:
        return []
    out = list(_COMMON)
    for words, folders in _TYPES:
        if any(word in text for word in words):
            out.extend(folder for folder in folders if folder not in out)
    return out


def fuse(lists: list[list[dict]], limit: int, weights: list[float] | None = None) -> list[dict]:
    """Reciprocal-rank fusion of ranked row lists (same K as search). A row keeps the dict from the first list that has it;
    its `rrf` becomes the fused score. Ties break on section_key so the order is deterministic."""
    weights = weights or [1.0] * len(lists)
    rows: dict[str, dict] = {}
    score: dict[str, float] = {}
    for weight, ranked in zip(weights, lists):
        for rank, row in enumerate(ranked, 1):
            key = row["section_key"]
            rows.setdefault(key, row)
            score[key] = score.get(key, 0.0) + weight / (RRF_K + rank)
    ordered = sorted(rows, key=lambda key: (-score[key], key))[:limit]
    out = []
    for key in ordered:
        row = dict(rows[key])
        row["rrf"] = score[key]
        out.append(row)
    return out
