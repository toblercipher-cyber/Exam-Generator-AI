"""Applies migration 001 and adds local vectors to chunks that lack them. Safe to run again.

Run from backend/:  python -m app.scripts.backfill_local_embeddings
"""
from pathlib import Path

import psycopg

from app.core.config import get_settings
from app.core.embeddings import embed_local

MIGRATION = Path(__file__).resolve().parents[1] / "db" / "migrations" / "001_local_embeddings.sql"


def main() -> None:
    with psycopg.connect(get_settings().database_url) as conn:
        conn.execute(MIGRATION.read_text(encoding="utf-8"))
        conn.commit()
        rows = conn.execute("SELECT id, content FROM document_chunks WHERE embedding_local IS NULL").fetchall()
        if rows:
            vectors = embed_local([content for _, content in rows])
            with conn.cursor() as cur:
                cur.executemany("UPDATE document_chunks SET embedding_local = %s::vector WHERE id = %s",
                                [(str(v), row_id) for (row_id, _), v in zip(rows, vectors, strict=True)])
        print(f"Added local vectors to {len(rows)} chunks.")


if __name__ == "__main__":
    main()
