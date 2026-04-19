"""
LegalMind — Conflict Resolver

Models and logic for conflict resolution flows:
accept_recommended, edit_manually, dismiss.
"""

from __future__ import annotations

from enum import Enum

import structlog
from neo4j import AsyncDriver

from legalmind.graph import queries

logger = structlog.get_logger()


class ConflictResolution(str, Enum):
    ACCEPT_RECOMMENDED = "accept_recommended"
    EDIT_MANUALLY = "edit_manually"
    DISMISS = "dismiss"


async def resolve_conflict(
    conflict_id: str,
    resolution: ConflictResolution,
    edited_text: str | None,
    neo4j_driver: AsyncDriver,
    database: str = "neo4j",
) -> dict:
    """
    Resolve a regulatory conflict.

    Args:
        conflict_id: The conflict to resolve
        resolution: The resolution type
        edited_text: New clause text (only for EDIT_MANUALLY)
        neo4j_driver: Neo4j driver
        database: Neo4j database name

    Returns:
        Updated conflict status
    """
    status_map = {
        ConflictResolution.ACCEPT_RECOMMENDED: "resolved_replaced",
        ConflictResolution.EDIT_MANUALLY: "resolved_replaced",
        ConflictResolution.DISMISS: "dismissed",
    }

    new_status = status_map[resolution]

    async with neo4j_driver.session(database=database) as session:
        await session.run(
            queries.UPDATE_CONFLICT_STATUS,
            conflict_id=conflict_id,
            status=new_status,
        )

    logger.info(
        "Conflict resolved",
        conflict_id=conflict_id,
        resolution=resolution.value,
    )

    return {
        "conflict_id": conflict_id,
        "status": new_status,
        "edited_text": edited_text if resolution == ConflictResolution.EDIT_MANUALLY else None,
    }
