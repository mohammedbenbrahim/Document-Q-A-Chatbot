"""Small PostgreSQL/pgvector persistence layer."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from pgvector.psycopg import register_vector

from app.config import settings

SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY,
    filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    file_size BIGINT NOT NULL CHECK (file_size > 0),
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS documents_filename_ci_idx ON documents (LOWER(filename));
CREATE TABLE IF NOT EXISTS document_chunks (
    id BIGSERIAL PRIMARY KEY,
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    document_name TEXT NOT NULL,
    stored_name TEXT NOT NULL,
    page_number INTEGER NOT NULL CHECK (page_number > 0),
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    embedding vector(1536) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS document_chunks_embedding_idx ON document_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS document_chunks_document_idx ON document_chunks (stored_name);
CREATE INDEX IF NOT EXISTS document_chunks_document_id_idx ON document_chunks (document_id);
"""

MIGRATION_SQL = """
ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS document_id UUID;
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'document_chunks_document_id_fkey'
    ) THEN
        ALTER TABLE document_chunks
            ADD CONSTRAINT document_chunks_document_id_fkey
            FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE;
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS document_chunks_document_id_idx ON document_chunks (document_id);
"""


def _connect() -> psycopg.Connection[Any]:
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL is not configured")
    connection = psycopg.connect(settings.database_url)
    register_vector(connection)
    return connection


def initialize_database() -> None:
    with _connect() as connection:
        connection.execute(SCHEMA_SQL)
        connection.execute(MIGRATION_SQL)
        connection.commit()


def create_document(*, document_id: UUID, filename: str, stored_path: str, file_size: int) -> None:
    with _connect() as connection:
        connection.execute(
            "INSERT INTO documents (id, filename, stored_path, file_size) VALUES (%s, %s, %s, %s)",
            (document_id, filename, stored_path, file_size),
        )
        connection.commit()


def list_documents() -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT id, filename, stored_path, file_size, uploaded_at FROM documents ORDER BY uploaded_at DESC"
        ).fetchall()
    return [
        {"id": row[0], "filename": row[1], "stored_path": row[2], "file_size": row[3], "uploaded_at": row[4]}
        for row in rows
    ]


def delete_document(document_id: UUID) -> str | None:
    with _connect() as connection:
        row = connection.execute("DELETE FROM documents WHERE id = %s RETURNING stored_path", (document_id,)).fetchone()
        connection.commit()
    return row[0] if row else None


def replace_document_chunks(*, document_id: UUID, document_name: str, stored_name: str, chunks: list[dict[str, Any]]) -> None:
    with _connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM document_chunks WHERE document_id = %s", (document_id,))
            cursor.executemany(
                "INSERT INTO document_chunks (document_id, document_name, stored_name, page_number, chunk_index, content, embedding) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [(document_id, document_name, stored_name, item["page_number"], item["chunk_index"], item["content"], item["embedding"]) for item in chunks],
            )
        connection.commit()


def search_chunks(query_embedding: list[float], limit: int) -> list[dict[str, Any]]:
    with _connect() as connection:
        rows = connection.execute(
            "SELECT document_name, page_number, content, 1 - (embedding <=> %s::vector) AS similarity FROM document_chunks ORDER BY embedding <=> %s::vector LIMIT %s",
            (query_embedding, query_embedding, limit),
        ).fetchall()
    return [{"document_name": row[0], "page_number": row[1], "content": row[2], "similarity": float(row[3])} for row in rows]
