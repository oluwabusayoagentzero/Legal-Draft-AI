"""
LegalMind — pgvector Index & Search

Handles PostgreSQL + pgvector table setup and clause embedding search.
Uses Qwen3-Embedding-8B via OpenRouter (padded to 1536 dims for compatibility).
"""

from __future__ import annotations

import asyncpg
from openai import AsyncOpenAI

from legalmind.llm.router import (
    EMBEDDING_MODEL_RAW,
    EMBEDDING_DIMENSIONS,
    pad_embedding,
)


# ============================================================
# Table Setup
# ============================================================

INIT_PGVECTOR = """
CREATE EXTENSION IF NOT EXISTS vector;
"""

CREATE_CLAUSE_EMBEDDINGS_TABLE = """
CREATE TABLE IF NOT EXISTS clause_embeddings (
    clause_id   TEXT PRIMARY KEY,
    doc_id      TEXT,
    clause_type TEXT,
    jurisdiction TEXT,
    is_template BOOLEAN DEFAULT FALSE,
    text        TEXT NOT NULL,
    summary     TEXT,
    embedding   vector(1536) NOT NULL,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);
"""

CREATE_EMBEDDING_INDEX = """
CREATE INDEX IF NOT EXISTS clause_embedding_idx
ON clause_embeddings
USING ivfflat (embedding vector_cosine_ops)
WITH (lists = 100);
"""

CREATE_CLAUSE_TYPE_INDEX = """
CREATE INDEX IF NOT EXISTS clause_type_idx
ON clause_embeddings (clause_type);
"""

CREATE_DOC_ID_INDEX = """
CREATE INDEX IF NOT EXISTS clause_doc_id_idx
ON clause_embeddings (doc_id);
"""


async def init_vector_store(pool: asyncpg.Pool) -> None:
    """Initialize pgvector extension and clause embeddings table."""
    async with pool.acquire() as conn:
        await conn.execute(INIT_PGVECTOR)
        await conn.execute(CREATE_CLAUSE_EMBEDDINGS_TABLE)
        await conn.execute(CREATE_EMBEDDING_INDEX)
        await conn.execute(CREATE_CLAUSE_TYPE_INDEX)
        await conn.execute(CREATE_DOC_ID_INDEX)


# ============================================================
# Embedding Generation
# ============================================================


async def generate_embedding(
    text: str,
    openai_client: AsyncOpenAI,
) -> list[float]:
    """Generate an embedding vector for the given text (padded to 1536 dims)."""
    response = await openai_client.embeddings.create(
        model=EMBEDDING_MODEL_RAW,
        input=text,
    )
    raw_embedding = response.data[0].embedding
    return pad_embedding(raw_embedding)


async def generate_embeddings_batch(
    texts: list[str],
    openai_client: AsyncOpenAI,
) -> list[list[float]]:
    """Generate embeddings for a batch of texts (padded to 1536 dims)."""
    response = await openai_client.embeddings.create(
        model=EMBEDDING_MODEL_RAW,
        input=texts,
    )
    raw_embeddings = [item.embedding for item in response.data]
    return [pad_embedding(emb) for emb in raw_embeddings]


# ============================================================
# Storage
# ============================================================

INSERT_CLAUSE_EMBEDDING = """
INSERT INTO clause_embeddings (clause_id, doc_id, clause_type, jurisdiction, is_template, text, summary, embedding)
VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
ON CONFLICT (clause_id) DO UPDATE SET
    embedding = EXCLUDED.embedding,
    text = EXCLUDED.text,
    summary = EXCLUDED.summary;
"""


async def store_clause_embedding(
    pool: asyncpg.Pool,
    clause_id: str,
    doc_id: str,
    clause_type: str,
    jurisdiction: str | None,
    is_template: bool,
    text: str,
    summary: str,
    embedding: list[float],
) -> None:
    """Store a clause embedding in pgvector."""
    async with pool.acquire() as conn:
        await conn.execute(
            INSERT_CLAUSE_EMBEDDING,
            clause_id,
            doc_id,
            clause_type,
            jurisdiction,
            is_template,
            text,
            summary,
            str(embedding),  # pgvector accepts string representation
        )


# ============================================================
# Similarity Search
# ============================================================

VECTOR_SEARCH = """
SELECT
    clause_id,
    doc_id,
    clause_type,
    jurisdiction,
    is_template,
    text,
    summary,
    1 - (embedding <=> $1::vector) AS similarity
FROM clause_embeddings
WHERE ($2::text IS NULL OR clause_type = $2)
AND ($3::text IS NULL OR doc_id = $3)
ORDER BY embedding <=> $1::vector
LIMIT $4;
"""


async def search_clauses_by_similarity(
    pool: asyncpg.Pool,
    query_embedding: list[float],
    clause_type: str | None = None,
    doc_id: str | None = None,
    top_k: int = 5,
) -> list[dict]:
    """Search clause embeddings by vector similarity."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            VECTOR_SEARCH,
            str(query_embedding),
            clause_type,
            doc_id,
            top_k,
        )
        return [dict(row) for row in rows]


TEMPLATE_SEARCH = """
SELECT
    clause_id,
    doc_id,
    clause_type,
    jurisdiction,
    text,
    summary,
    1 - (embedding <=> $1::vector) AS similarity
FROM clause_embeddings
WHERE is_template = TRUE
AND ($2::text IS NULL OR clause_type = $2)
AND ($3::text IS NULL OR jurisdiction IS NULL OR jurisdiction = $3)
ORDER BY embedding <=> $1::vector
LIMIT $4;
"""


async def search_template_clauses(
    pool: asyncpg.Pool,
    query_embedding: list[float],
    clause_type: str | None = None,
    jurisdiction: str | None = None,
    top_k: int = 5,
) -> list[dict]:
    """Search template clauses by vector similarity."""
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            TEMPLATE_SEARCH,
            str(query_embedding),
            clause_type,
            jurisdiction,
            top_k,
        )
        return [dict(row) for row in rows]
