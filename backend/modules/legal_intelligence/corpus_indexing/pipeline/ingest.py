"""Stage 0: fingerprint the file and record where it came from."""
import hashlib
import re
from datetime import date
from pathlib import Path

import pymupdf

from . import config


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_pdf_date(value: str | None) -> str | None:
    """PDF 'D:20240426105107+05'00'' -> '2024-04-26'."""
    if not value:
        return None
    m = re.match(r"D:(\d{4})(\d{2})(\d{2})", value)
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
    except ValueError:
        return None


def category_of(pdf_path: Path, datasets_dir: Path) -> str:
    rel = pdf_path.resolve().relative_to(datasets_dir.resolve())
    return rel.parts[0] if len(rel.parts) > 1 else "uncategorized"


def ingest(pdf_path: Path, datasets_dir: Path = config.DATASETS_DIR) -> dict:
    meta_date_keys = ("creationDate", "modDate")
    with pymupdf.open(pdf_path) as doc:
        pdf_meta = {k: v for k, v in (doc.metadata or {}).items() if v}
        pages = len(doc)
    return {
        "file": pdf_path.name,
        "relative_path": pdf_path.resolve().relative_to(datasets_dir.resolve()).as_posix(),
        "category": category_of(pdf_path, datasets_dir),
        "file_sha256": sha256_file(pdf_path),
        "content_sha256": None,            # filled in later, after footnotes are linked (stage 6)
        "hash_spec": config.HASH_SPEC,
        "parser_version": config.PARSER_VERSION,
        "source": config.SOURCE,
        "authority": config.AUTHORITY,
        "retrieved_on": date.today().isoformat(),   # ingest date; our clock
        "pdf_creation_date": parse_pdf_date(pdf_meta.get("creationDate")),
        "pdf_mod_date": parse_pdf_date(pdf_meta.get("modDate")),
        "pdf_producer": pdf_meta.get("producer"),
        "pdf_author": pdf_meta.get("author"),
        "pages": pages,
        "size_bytes": pdf_path.stat().st_size,
        "printed_date": None,              # set in stage 3 metadata, never used as legal currency
        "printed_date_meaning": "unconfirmed",
        "current_as_of": None,
    }
