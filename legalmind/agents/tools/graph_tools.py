"""
LegalMind — Graph Tools

Neo4j-backed tool implementations for the Query and Draft agents.
"""

from __future__ import annotations

import structlog
from pydantic_ai import RunContext

from legalmind.agents.dependencies import LegalMindDeps
from legalmind.graph import queries

logger = structlog.get_logger()


async def get_document_clauses(
    ctx: RunContext[LegalMindDeps],
    doc_id: str,
) -> list[dict]:
    """
    Get all clauses directly from a document by doc_id.
    Returns list of clauses with type, summary, and text.
    """
    async with ctx.deps.neo4j_session() as session:
        result = await session.run(
            queries.GET_DOCUMENT_CLAUSES,
            doc_id=doc_id,
        )
        records = await result.data()

    if not records:
        logger.info("No clauses found for document", doc_id=doc_id)
        return []

    logger.info("Retrieved document clauses", doc_id=doc_id, count=len(records))
    return records


async def graph_traverse_references(
    ctx: RunContext[LegalMindDeps],
    clause_id: str,
    depth: int = 3,
) -> list[dict]:
    """
    Follow REFERENCES and DEPENDS_ON edges from a clause up to `depth` hops.
    Use for: getting complete context of a clause including all its dependencies.
    """
    if depth < 1:
        depth = 1
    if depth > 5:
        depth = 5

    async with ctx.deps.neo4j_session() as session:
        result = await session.run(
            queries.TRAVERSE_REFERENCES,
            clause_id=clause_id,
        )
        records = [record.data() async for record in result]

    logger.info("Traversed references", clause_id=clause_id, results=len(records))
    return records


async def find_party_obligations(
    ctx: RunContext[LegalMindDeps],
    party_name: str,
    doc_id: str | None = None,
) -> list[dict]:
    """
    Get all obligations and rights for a named party,
    optionally filtered to one document.
    """
    async with ctx.deps.neo4j_session() as session:
        # Obligations
        ob_result = await session.run(
            queries.GET_PARTY_OBLIGATIONS,
            party_name=party_name,
            doc_id=doc_id,
        )
        obligations = [record.data() async for record in ob_result]

        # Rights
        rights_result = await session.run(
            queries.GET_PARTY_RIGHTS,
            party_name=party_name,
            doc_id=doc_id,
        )
        rights = [record.data() async for record in rights_result]

    return {
        "party": party_name,
        "obligations": obligations,
        "rights": rights,
    }


async def get_clauses_by_type(
    ctx: RunContext[LegalMindDeps],
    clause_type: str,
    doc_type: str | None = None,
    risk_level: str | None = None,
) -> list[dict]:
    """
    Retrieve all clauses of a specific type from the graph.
    Use for: "Show me all indemnification clauses", "Find termination clauses in MSAs"
    """
    async with ctx.deps.neo4j_session() as session:
        result = await session.run(
            queries.GET_CLAUSES_BY_TYPE,
            clause_type=clause_type,
            doc_type=doc_type,
            risk_level=risk_level,
        )
        records = [record.data() async for record in result]

    logger.info("Clauses by type", type=clause_type, count=len(records))
    return records


async def compare_documents(
    ctx: RunContext[LegalMindDeps],
    doc_id_a: str,
    doc_id_b: str,
    clause_types: list[str] | None = None,
) -> list[dict]:
    """
    Side-by-side clause comparison between two documents.
    Use for: "How does this contract differ from our standard template?"
    """
    async with ctx.deps.neo4j_session() as session:
        result = await session.run(
            queries.DOCUMENT_SIMILARITY,
            doc_id_a=doc_id_a,
            doc_id_b=doc_id_b,
            clause_types=clause_types,
        )
        records = [record.data() async for record in result]

    return records


async def get_template_clauses(
    ctx: RunContext[LegalMindDeps],
    clause_type: str,
    jurisdiction: str | None = None,
    limit: int = 5,
) -> list[dict]:
    """
    Retrieve template clauses from the graph for drafting.
    """
    async with ctx.deps.neo4j_session() as session:
        result = await session.run(
            queries.GET_TEMPLATE_CLAUSES,
            clause_type=clause_type,
            jurisdiction=jurisdiction,
            limit=limit,
        )
        records = [record.data() async for record in result]

    return records


async def check_clause_dependencies(
    ctx: RunContext[LegalMindDeps],
    selected_clause_ids: list[str],
) -> list[dict]:
    """
    Verify that all clauses required by the selected clauses are also included.
    Returns: missing dependencies that must be added to the draft.
    """
    async with ctx.deps.neo4j_session() as session:
        result = await session.run(
            queries.CHECK_CLAUSE_DEPENDENCIES,
            selected_clause_ids=selected_clause_ids,
        )
        records = [record.data() async for record in result]

    return records


async def detect_conflicts(
    ctx: RunContext[LegalMindDeps],
    clause_ids: list[str],
) -> list[dict]:
    """
    Check if any selected clauses conflict with each other.
    """
    async with ctx.deps.neo4j_session() as session:
        result = await session.run(
            queries.DETECT_CONFLICTS,
            clause_ids=clause_ids,
        )
        records = [record.data() async for record in result]

    return records


async def get_document_style(
    ctx: RunContext[LegalMindDeps],
    doc_id: str,
) -> dict | None:
    """
    Retrieve the style summary and original text for a template document.
    Returns None if neither style_summary nor original_text exists.
    """
    async with ctx.deps.neo4j_session() as session:
        result = await session.run(
            queries.GET_DOCUMENT_STYLE,
            doc_id=doc_id,
        )
        record = await result.single()

    if record:
        import json

        style = None
        original_text = record.get("original_text")

        if record.get("style_summary"):
            try:
                style = json.loads(record["style_summary"])
            except (json.JSONDecodeError, TypeError):
                logger.warning("Failed to parse style_summary", doc_id=doc_id)

        if style or original_text:
            logger.info(
                "Retrieved document style", doc_id=doc_id, has_original_text=bool(original_text)
            )
            return {"style": style, "original_text": original_text}

    return None


async def mark_clauses_as_template(
    neo4j_driver,
    pg_pool,
    doc_id: str,
    database: str = "neo4j",
) -> int:
    """
    Mark all clauses belonging to a document as templates.

    Updates both Neo4j (is_template property) and pgvector (is_template column)
    so that template searches can find these clauses.

    Returns:
        Number of clauses updated
    """
    count = 0

    # Update Neo4j
    async with neo4j_driver.session(database=database) as session:
        result = await session.run(
            """
            MATCH (c:Clause)
            WHERE c.source_doc_id = $doc_id AND (c.is_template IS NULL OR c.is_template = false)
            SET c.is_template = true
            RETURN count(c) AS updated
            """,
            doc_id=doc_id,
        )
        record = await result.single()
        count = record["updated"] if record else 0

    # Update pgvector
    if pg_pool:
        async with pg_pool.acquire() as conn:
            await conn.execute(
                "UPDATE clause_embeddings SET is_template = TRUE WHERE doc_id = $1",
                doc_id,
            )

    logger.info("Marked clauses as template", doc_id=doc_id, updated=count)
    return count
