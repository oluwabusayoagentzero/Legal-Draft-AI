"""
LegalMind — Shared Agent Dependencies

Dependency injection container for all Pydantic AI agents.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import asyncpg
import httpx
from neo4j import AsyncDriver
from openai import AsyncOpenAI


@dataclass
class LegalMindDeps:
    """Shared dependencies injected into all Pydantic AI agents."""

    neo4j_driver: AsyncDriver
    pg_pool: asyncpg.Pool
    openai_client: AsyncOpenAI
    http_client: httpx.AsyncClient
    neo4j_database: str = "neo4j"  # Target database name

    # Set per-request by the orchestrator
    session_id: str = ""
    input_package: object | None = None  # ValidatedInputPackage, imported later to avoid circular

    def neo4j_session(self):
        """Create a Neo4j session targeting the configured database."""
        return self.neo4j_driver.session(database=self.neo4j_database)

    async def close(self) -> None:
        """Gracefully close all connections."""
        await self.neo4j_driver.close()
        await self.pg_pool.close()
        await self.http_client.aclose()

