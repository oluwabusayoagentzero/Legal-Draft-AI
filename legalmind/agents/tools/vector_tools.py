"""
LegalMind — Vector Tools

pgvector-backed semantic search for the Query and Draft agents.
"""

from __future__ import annotations

import structlog
from pydantic_ai import RunContext

from legalmind.agents.dependencies import LegalMindDeps
from legalmind.graph.vector_index import (
    generate_embedding,
    search_clauses_by_similarity,
    search_template_clauses,
)

logger = structlog.get_logger()


async def semantic_clause_search(
    ctx: RunContext[LegalMindDeps],
    query: str,
    clause_type: str | None = None,
    doc_id: str | None = None,
    top_k: int = 5,
) -> list[dict]:
    """
    Vector similarity search over all clause embeddings.
    Use for: finding clauses by meaning when you don't know the exact location.
    """
    embedding = await generate_embedding(query, ctx.deps.openai_client)

    results = await search_clauses_by_similarity(
        pool=ctx.deps.pg_pool,
        query_embedding=embedding,
        clause_type=clause_type,
        doc_id=doc_id,
        top_k=top_k,
    )

    logger.info("Semantic search", query=query[:50], results=len(results))
    return results


async def semantic_template_search(
    ctx: RunContext[LegalMindDeps],
    query: str,
    clause_type: str | None = None,
    jurisdiction: str | None = None,
    top_k: int = 5,
) -> list[dict]:
    """
    Search template clauses by semantic similarity.
    Used by the Draft Agent to find relevant clause templates.
    """
    embedding = await generate_embedding(query, ctx.deps.openai_client)

    results = await search_template_clauses(
        pool=ctx.deps.pg_pool,
        query_embedding=embedding,
        clause_type=clause_type,
        jurisdiction=jurisdiction,
        top_k=top_k,
    )

    logger.info("Template search", clause_type=clause_type, results=len(results))
    return results
