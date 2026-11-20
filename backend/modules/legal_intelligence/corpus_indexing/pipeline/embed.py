"""Embeddings with BAAI/bge-m3 (dense, 1024 dimensions) for CURRENT versions only, on clean text.

CPU-only machines are slow with this model, so embedding is an explicit step (`run_phase4.py --load --embed`)
and resumable: only rows whose embedding is still NULL are processed, in small batches, committed as it goes.
max_seq_length caps tokens per section (default 512); the model supports far more, at a large CPU cost.
Sections longer than the cap are embedded on their opening text; the full text is still stored and searchable
by full-text search.
"""
from backend.database.postgresql import vector_literal

MODEL_NAME = "BAAI/bge-m3"
DIM = 1024


def embedding_text(act_title: str | None, section_no: str | None, heading: str | None, clean: str) -> str:
    """What the model reads: the Act and the section heading give the context a bare clause lacks
    ('a licence may be revoked' means little without knowing which Act). The stored text is unchanged."""
    head = " ".join(x for x in (f"Section {section_no}." if section_no else None, (heading or "").strip() or None) if x)
    return " ".join(x for x in (f"{act_title}." if act_title else None, head or None, clean) if x).strip()


class Embedder:
    def __init__(self, model_name: str = MODEL_NAME, max_seq_length: int = 512, device: str | None = None):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(model_name, device=device)
        self.model.max_seq_length = max_seq_length
        self.dim = self.model.get_sentence_embedding_dimension()
        if self.dim != DIM:
            raise RuntimeError(f"{model_name} produces {self.dim}-d vectors but the schema column is vector({DIM})")

    def encode(self, texts: list[str], batch_size: int = 8):
        return self.model.encode(texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False)


def embed_current(conn, embedder: Embedder, limit: int | None = None, batch: int = 16, commit_every: int = 8) -> int:
    cur = conn.cursor()
    cur.execute("""SELECT v.version_id, a.title, s.section_no, coalesce(v.heading, s.heading), v.text_clean
                   FROM section_versions v JOIN sections s USING (section_key) JOIN acts a ON a.act_id = s.act_id
                   WHERE v.is_current AND NOT v.chunked AND v.embedding IS NULL AND v.text_clean IS NOT NULL AND length(btrim(v.text_clean)) > 0
                   ORDER BY v.version_id""" + (f" LIMIT {int(limit)}" if limit else ""))
    todo = [(vid, embedding_text(title, no, heading, text)) for vid, title, no, heading, text in cur.fetchall()]
    # Sort by length: a batch is padded to its longest member, so mixing a short clause with a long section wastes
    # most of the compute. Similar lengths together is several times faster on CPU and changes no vector.
    todo.sort(key=lambda x: len(x[1]))
    done = 0
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        vecs = embedder.encode([t for _, t in chunk])
        for (vid, _), v in zip(chunk, vecs):
            cur.execute("UPDATE section_versions SET embedding=%s::vector WHERE version_id=%s", (vector_literal(v), vid))
        done += len(chunk)
        if (i // batch) % commit_every == 0:
            conn.commit()
    conn.commit()
    return done
