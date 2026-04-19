"""
LegalMind — Graph Writer

Writes extracted document data to Neo4j (nodes + relationships)
and clause embeddings to pgvector.
"""

from __future__ import annotations

from uuid import uuid4

import asyncpg
import structlog
from neo4j import AsyncDriver
from openai import AsyncOpenAI

from legalmind.graph import queries
from legalmind.graph.vector_index import generate_embedding, store_clause_embedding

logger = structlog.get_logger()


# ============================================================
# Duplicate Detection
# ============================================================


async def find_duplicate_document(
    neo4j_driver: AsyncDriver,
    file_name: str,
    page_count: int | None,
    content_hash: str,
    database: str = "neo4j",
) -> dict | None:
    """
    Check if a document already exists in the database.

    Args:
        neo4j_driver: Neo4j async driver
        file_name: Name of the uploaded file
        page_count: Number of pages in the document (optional)
        content_hash: SHA256 hash of file content
        database: Neo4j database name

    Returns:
        Dict with existing document info if found, None otherwise
    """
    async with neo4j_driver.session(database=database) as session:
        result = await session.run(
            queries.FIND_DUPLICATE_BY_FILE,
            file_name=file_name,
            page_count=page_count,
            content_hash=content_hash,
        )
        record = await result.single()
        if record:
            created_at = record["d.created_at"]
            return {
                "doc_id": record["d.doc_id"],
                "title": record["d.title"],
                "type": record["d.type"],
                "jurisdiction": record["d.jurisdiction"],
                "page_count": record["d.page_count"],
                "file_name": record["d.file_name"],
                "created_at": created_at.isoformat() if created_at else None,
                "clause_count": record["clause_count"],
                "is_template": record.get("is_template", False),
                "has_original_text": record.get("has_original_text", False),
            }
    return None


async def delete_document(
    neo4j_driver: AsyncDriver,
    pg_pool: asyncpg.Pool,
    doc_id: str,
    database: str = "neo4j",
) -> bool:
    """
    Delete a document and all its related data from Neo4j and pgvector.

    Args:
        neo4j_driver: Neo4j async driver
        pg_pool: asyncpg connection pool
        doc_id: ID of the document to delete
        database: Neo4j database name

    Returns:
        True if deleted successfully
    """
    async with neo4j_driver.session(database=database) as session:
        await session.run(queries.DELETE_DOCUMENT, doc_id=doc_id)

    async with pg_pool.acquire() as conn:
        await conn.execute("DELETE FROM clause_embeddings WHERE doc_id = $1", doc_id)

    return True


# ============================================================
# Template Document Ingestion
# ============================================================


async def write_document_to_graph(
    extraction: dict,
    neo4j_driver: AsyncDriver,
    pg_pool: asyncpg.Pool,
    openai_client: AsyncOpenAI,
    is_template: bool = False,
    style_summary: dict | None = None,
    org_id: str | None = None,
    database: str = "neo4j",
    file_name: str | None = None,
    page_count: int | None = None,
    content_hash: str | None = None,
    original_text: str | None = None,
) -> tuple[str, list[str]]:
    """
    Write a fully extracted document to Neo4j and pgvector.

    Args:
        extraction: Output of extractor.extract_clauses()
        neo4j_driver: Neo4j async driver
        pg_pool: asyncpg connection pool
        openai_client: OpenAI client for embedding generation
        is_template: Whether this document is a clause template
        org_id: Organization ID for multi-tenancy

    Returns:
        Tuple of (doc_id, clause_ids)
    """
    doc_id = str(uuid4())
    doc_type = extraction.get("doc_type", "MSA")
    jurisdiction = extraction.get("jurisdiction")

    async with neo4j_driver.session(database=database) as session:
        # 1. Create Document node
        # Serialize style_summary dict to JSON string for graph storage
        import json as _json

        style_str = _json.dumps(style_summary) if style_summary else None

        await session.run(
            queries.CREATE_DOCUMENT,
            doc_id=doc_id,
            type=doc_type,
            title=extraction.get("title", "Untitled"),
            file_name=file_name,
            page_count=page_count,
            content_hash=content_hash,
            effective_date=extraction.get("effective_date"),
            governing_law=extraction.get("governing_law"),
            jurisdiction=jurisdiction,
            status="template" if is_template else "draft",
            source="template" if is_template else "uploaded",
            org_id=org_id,
            style_summary=style_str,
            original_text=original_text,
        )
        logger.info("Document node created", doc_id=doc_id, type=doc_type)

        # 2. Create Party nodes
        party_ids = {}
        for party_data in extraction.get("parties", []):
            party_id = str(uuid4())
            party_ids[party_data["name"]] = party_id
            await session.run(
                queries.CREATE_PARTY,
                party_id=party_id,
                name=party_data["name"],
                role=party_data.get("role", "Unknown"),
                entity_type=party_data.get("entity_type", "company"),
                jurisdiction=jurisdiction,
            )
            await session.run(
                queries.LINK_DOCUMENT_PARTY,
                doc_id=doc_id,
                party_id=party_id,
            )

        # 3. Create Jurisdiction node
        if jurisdiction:
            state = extraction.get("state")
            governing_statutes = []
            if extraction.get("governing_law"):
                governing_statutes = [extraction["governing_law"]]
            await session.run(
                queries.MERGE_JURISDICTION,
                country=jurisdiction,
                state=state or "",
                governing_statutes=governing_statutes,
            )
            await session.run(
                queries.LINK_DOCUMENT_JURISDICTION,
                doc_id=doc_id,
                country=jurisdiction,
                state=state or "",
            )

        # 4. Create Section + Clause nodes
        clause_ids = []
        clauses = extraction.get("clauses", [])

        for i, clause_data in enumerate(clauses):
            section_id = str(uuid4())
            clause_id = str(uuid4())
            clause_ids.append(clause_id)
            section_num = clause_data.get("section_number", str(i + 1))

            # Section
            await session.run(
                queries.CREATE_SECTION,
                section_id=section_id,
                title=clause_data.get("clause_type", f"Section {section_num}"),
                number=section_num,
                parent_doc_id=doc_id,
            )
            await session.run(
                queries.LINK_DOCUMENT_SECTION,
                doc_id=doc_id,
                section_id=section_id,
            )

            # Clause
            await session.run(
                queries.CREATE_CLAUSE,
                clause_id=clause_id,
                type=clause_data.get("clause_type", "Unknown"),
                text=clause_data.get("text", ""),
                summary=clause_data.get("summary", ""),
                risk_level=clause_data.get("risk_level", "low"),
                section_num=section_num,
                is_template=is_template,
                jurisdiction=jurisdiction,
                source_doc_id=doc_id,
                regulatory_checked=False,
                last_regulation_check=None,
            )
            await session.run(
                queries.LINK_SECTION_CLAUSE,
                section_id=section_id,
                clause_id=clause_id,
            )

            # Party obligations / rights
            for party_name in clause_data.get("parties_obligated", []):
                if party_name in party_ids:
                    await session.run(
                        queries.LINK_CLAUSE_OBLIGATES_PARTY,
                        clause_id=clause_id,
                        party_id=party_ids[party_name],
                        deadline="",
                    )

            for party_name in clause_data.get("rights_granted", []):
                if party_name in party_ids:
                    await session.run(
                        queries.LINK_CLAUSE_GRANTS_RIGHT,
                        clause_id=clause_id,
                        party_id=party_ids[party_name],
                    )

            # Defined terms
            for term in clause_data.get("defined_terms", []):
                await session.run(
                    queries.CREATE_LEGAL_TERM,
                    term=term,
                    scope_doc_id=doc_id,
                    definition="",  # Definition extracted separately if needed
                )
                await session.run(
                    queries.LINK_CLAUSE_DEFINES_TERM,
                    clause_id=clause_id,
                    term=term,
                    scope_doc_id=doc_id,
                )

            # Generate and store embedding
            # Combine text excerpt + key provisions + summary for richer embeddings
            text_parts = []
            clause_text = clause_data.get("text", "")
            if clause_text:
                text_parts.append(clause_text)
            key_provisions = clause_data.get("key_provisions", [])
            if key_provisions:
                text_parts.append("Key provisions: " + "; ".join(key_provisions))
            clause_summary = clause_data.get("summary", "")
            if clause_summary:
                text_parts.append(clause_summary)

            embedding_text = " ".join(text_parts)
            if embedding_text.strip():
                embedding = await generate_embedding(embedding_text, openai_client)
                await store_clause_embedding(
                    pool=pg_pool,
                    clause_id=clause_id,
                    doc_id=doc_id,
                    clause_type=clause_data.get("clause_type", "Unknown"),
                    jurisdiction=jurisdiction,
                    is_template=is_template,
                    text=embedding_text,
                    summary=clause_summary,
                    embedding=embedding,
                )

    logger.info(
        "Document written to graph",
        doc_id=doc_id,
        parties=len(party_ids),
        clauses=len(clause_ids),
    )

    return doc_id, clause_ids


# ============================================================
# Relationship Writing
# ============================================================


async def write_relationships_to_graph(
    relationships: list[dict],
    clause_ids: list[str],
    neo4j_driver: AsyncDriver,
    database: str = "neo4j",
) -> int:
    """
    Write detected clause relationships to Neo4j.

    Args:
        relationships: Output of relationship.detect_relationships()
        clause_ids: Ordered list of clause_ids matching extraction order
        neo4j_driver: Neo4j async driver
        database: Neo4j database name

    Returns:
        Number of relationships created
    """
    count = 0
    skipped = 0
    async with neo4j_driver.session(database=database) as session:
        for rel in relationships:
            from_idx = rel["from_clause_index"]
            to_idx = rel["to_clause_index"]
            relation_type = rel["relation"]

            if from_idx < len(clause_ids) and to_idx < len(clause_ids):
                await session.run(
                    queries.CREATE_CLAUSE_RELATIONSHIP,
                    from_clause_id=clause_ids[from_idx],
                    to_clause_id=clause_ids[to_idx],
                    relation_type=relation_type,
                )
                count += 1
            else:
                skipped += 1
                logger.warning(
                    "Relationship index out of range",
                    from_idx=from_idx,
                    to_idx=to_idx,
                    clause_count=len(clause_ids),
                    relation=relation_type,
                )

    logger.info("Relationships written", count=count, skipped=skipped)
    return count


# ============================================================
# Playbook Writing
# ============================================================


async def write_playbook_to_graph(
    playbook_data: dict,
    neo4j_driver: AsyncDriver,
    database: str = "neo4j",
) -> str:
    """
    Write a parsed playbook and its rules to Neo4j.

    Args:
        playbook_data: Output of playbook_parser.parse_playbook()
        neo4j_driver: Neo4j async driver
        database: Neo4j database name

    Returns:
        The generated playbook_id
    """
    playbook_id = playbook_data.get("playbook_id", str(uuid4()))

    async with neo4j_driver.session(database=database) as session:
        # Create Playbook node
        await session.run(
            queries.CREATE_PLAYBOOK,
            playbook_id=playbook_id,
            name=playbook_data.get("playbook_name", playbook_data.get("name", "Custom Playbook")),
            doc_type=playbook_data.get("doc_type", "General"),
            version=playbook_data.get("version", "1.0"),
            source="uploaded",
            jurisdiction=playbook_data.get("jurisdiction"),
        )

        # Create PlaybookRule nodes
        for rule_data in playbook_data.get("rules", []):
            rule_id = rule_data.get("rule_id", str(uuid4()))
            await session.run(
                queries.CREATE_PLAYBOOK_RULE,
                rule_id=rule_id,
                rule_type=rule_data.get("rule_type", "PREFERRED"),
                clause_type=rule_data.get("clause_type", "Unknown"),
                condition=rule_data.get("condition"),
                description=rule_data.get("description", ""),
                risk_flag=rule_data.get("risk_flag", "MEDIUM"),
            )
            await session.run(
                queries.LINK_PLAYBOOK_RULE,
                playbook_id=playbook_id,
                rule_id=rule_id,
            )

    logger.info(
        "Playbook written to graph",
        playbook_id=playbook_id,
        rules=len(playbook_data.get("rules", [])),
    )

    return playbook_id


async def find_duplicate_playbook(
    neo4j_driver: AsyncDriver,
    playbook_name: str,
    doc_type: str,
    jurisdiction: str | None,
    database: str = "neo4j",
) -> dict | None:
    """
    Check if a playbook already exists in the database.

    Matches on name OR (doc_type AND jurisdiction).

    Returns:
        Dict with existing playbook info if found, None otherwise
    """
    async with neo4j_driver.session(database=database) as session:
        result = await session.run(
            queries.FIND_DUPLICATE_PLAYBOOK,
            playbook_name=playbook_name,
            doc_type=doc_type,
            jurisdiction=jurisdiction,
        )
        record = await result.single()
        if record:
            return {
                "playbook_id": record["playbook_id"],
                "name": record["name"],
                "doc_type": record["doc_type"],
                "version": record["version"],
                "source": record["source"],
                "jurisdiction": record["jurisdiction"],
                "rule_count": record["rule_count"],
            }
    return None


async def delete_playbook(
    neo4j_driver: AsyncDriver,
    playbook_id: str,
    database: str = "neo4j",
) -> bool:
    """
    Delete a playbook and all its rules from Neo4j.

    Returns:
        True if deleted successfully
    """
    async with neo4j_driver.session(database=database) as session:
        await session.run(queries.DELETE_PLAYBOOK, playbook_id=playbook_id)
    logger.info("Playbook deleted", playbook_id=playbook_id)
    return True
