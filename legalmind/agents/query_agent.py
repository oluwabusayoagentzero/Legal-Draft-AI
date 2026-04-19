"""
LegalMind — Query Agent

Retrieval-focused agent for Q&A over the legal knowledge graph.
Uses hybrid retrieval: vector similarity search + graph traversal.
Uses Gemini Flash Lite via OpenRouter for fast Q&A responses.
"""

from __future__ import annotations

from pydantic_ai import Agent

from legalmind.agents.dependencies import LegalMindDeps
from legalmind.agents.tools.graph_tools import (
    compare_documents,
    find_party_obligations,
    get_clauses_by_type,
    get_document_clauses,
    graph_traverse_references,
)
from legalmind.agents.tools.vector_tools import semantic_clause_search
from legalmind.llm.router import GEMINI_FLASH_LITE_MODEL

# ============================================================
# Agent Definition
# ============================================================

query_agent = Agent(
    model=GEMINI_FLASH_LITE_MODEL,
    deps_type=LegalMindDeps,
    system_prompt="""\
You are a legal document analyst with access to a knowledge graph of
legal contracts. Use your tools to retrieve precise, relationship-aware
answers. Always resolve cross-references before answering.
Cite specific clause IDs in your response.

Available tools:
- semantic_clause_search: Find clauses by meaning (vector similarity)
- get_all_document_clauses: Get ALL clauses from a specific document by doc_id (MOST RELIABLE)
- graph_traverse_references: Follow cross-references and dependencies from a clause
- find_party_obligations: Get all obligations and rights for a named party
- get_clauses_by_type: Retrieve all clauses of a specific type
- compare_documents: Side-by-side comparison of two documents

Strategy:
1. When user asks "what clauses are in [document]" or "list clauses", use get_all_document_clauses FIRST
2. Use semantic_clause_search to find relevant clauses by meaning
3. Use graph_traverse_references on found clauses to get full context
4. Always include clause IDs and document references in your answer
5. If the user asks about a party's obligations, use find_party_obligations
6. Be precise — never guess when you can look up the answer
""",
)


# ============================================================
# Register Tools on Agent
# ============================================================


@query_agent.tool
async def search_clauses(ctx, query: str, clause_type: str | None = None, top_k: int = 5):
    """Search for clauses by semantic meaning. Use when you need to find relevant clauses."""
    return await semantic_clause_search(ctx, query, clause_type=clause_type, top_k=top_k)


@query_agent.tool
async def traverse_references(ctx, clause_id: str, depth: int = 3):
    """Follow cross-references and dependencies from a clause. Use to get full context."""
    return await graph_traverse_references(ctx, clause_id, depth)


@query_agent.tool
async def party_obligations(ctx, party_name: str, doc_id: str | None = None):
    """Get all obligations and rights for a named party."""
    return await find_party_obligations(ctx, party_name, doc_id)


@query_agent.tool
async def get_all_document_clauses(ctx, doc_id: str):
    """
    Get ALL clauses from a specific document by doc_id.
    Use this when user asks "what clauses are in this document" or similar.
    This is the MOST RELIABLE way to list all clauses.
    """
    return await get_document_clauses(ctx, doc_id)


@query_agent.tool
async def clauses_by_type(
    ctx, clause_type: str, doc_type: str | None = None, risk_level: str | None = None
):
    """Retrieve all clauses of a specific type from the graph."""
    return await get_clauses_by_type(ctx, clause_type, doc_type, risk_level)


@query_agent.tool
async def compare_docs(ctx, doc_id_a: str, doc_id_b: str, clause_types: list[str] | None = None):
    """Side-by-side clause comparison between two documents."""
    return await compare_documents(ctx, doc_id_a, doc_id_b, clause_types)
