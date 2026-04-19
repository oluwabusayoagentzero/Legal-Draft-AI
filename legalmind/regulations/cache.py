"""
LegalMind — Regulation Cache

Caches fetched regulations as Neo4j nodes with a configurable TTL.
Before making any live web search, the system checks the cache.
"""

from __future__ import annotations

import os
from uuid import uuid4

import structlog
from neo4j import AsyncDriver

from legalmind.graph import queries

logger = structlog.get_logger()

CACHE_TTL_DAYS = int(os.getenv("REGULATION_CACHE_TTL_DAYS", "7"))


async def get_cached_regulation(
    clause_type: str,
    jurisdiction: str,
    neo4j_driver: AsyncDriver,
    database: str = "neo4j",
) -> dict | None:
    """
    Check Neo4j for a cached regulation matching the given
    jurisdiction + clause type, fetched within the TTL.

    Returns the regulation dict if found, None otherwise.
    """
    async with neo4j_driver.session(database=database) as session:
        result = await session.run(
            queries.GET_CACHED_REGULATION,
            jurisdiction=jurisdiction,
            clause_type=clause_type,
            ttl_days=str(CACHE_TTL_DAYS),
        )
        record = await result.single()

    if record:
        logger.info(
            "Regulation cache hit",
            clause_type=clause_type,
            jurisdiction=jurisdiction,
        )
        return dict(record["r"])

    logger.info(
        "Regulation cache miss",
        clause_type=clause_type,
        jurisdiction=jurisdiction,
    )
    return None


async def store_regulation(
    regulation_data: dict,
    neo4j_driver: AsyncDriver,
    database: str = "neo4j",
) -> str:
    """
    Store a fetched regulation as a Regulation node in Neo4j.

    Args:
        regulation_data: Dict with title, jurisdiction, source_url,
                        effective_date, summary, full_text, affects_clause_types

    Returns:
        The regulation_id
    """
    regulation_id = regulation_data.get("regulation_id", str(uuid4()))

    async with neo4j_driver.session(database=database) as session:
        await session.run(
            queries.CREATE_REGULATION,
            regulation_id=regulation_id,
            title=regulation_data.get("title", "Unknown Regulation"),
            jurisdiction=regulation_data.get("jurisdiction", ""),
            source_url=regulation_data.get("source_url"),
            effective_date=regulation_data.get("effective_date"),
            summary=regulation_data.get("summary", ""),
            full_text=regulation_data.get("full_text"),
            affects_clause_types=regulation_data.get("affects_clause_types", []),
        )

        # Link to jurisdiction
        jurisdiction = regulation_data.get("jurisdiction")
        if jurisdiction:
            await session.run(
                queries.LINK_JURISDICTION_REGULATION,
                country=jurisdiction,
                regulation_id=regulation_id,
            )

    logger.info("Regulation stored", regulation_id=regulation_id)
    return regulation_id
