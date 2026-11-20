"""PostgreSQL (+ pgvector) connection helper. Settings come from POSTGRES_* environment variables;
the defaults match docker-compose.yml."""
import os

import psycopg2


def connect(autocommit: bool = False):
    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"), port=int(os.getenv("POSTGRES_PORT", "5433")),
        user=os.getenv("POSTGRES_USER", "burhan"), password=os.getenv("POSTGRES_PASSWORD", "burhan_dev"),
        dbname=os.getenv("POSTGRES_DB", "burhan"))
    conn.autocommit = autocommit
    return conn


def vector_literal(vec) -> str:
    """pgvector text form: '[0.1,0.2,...]'"""
    return "[" + ",".join(f"{float(x):.7g}" for x in vec) + "]"
