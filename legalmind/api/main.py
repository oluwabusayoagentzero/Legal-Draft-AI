"""
LegalMind — FastAPI Application Entry Point

Initializes all services on startup, tears down on shutdown.
Provides health check and SSE test endpoints.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
import httpx
import structlog
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from neo4j import AsyncGraphDatabase
from openai import AsyncOpenAI
from sse_starlette.sse import EventSourceResponse

# Load .env BEFORE importing legalmind modules — Pydantic AI agents
# instantiate the OpenAI client at import time and need OPENAI_API_KEY.
load_dotenv()

from legalmind.agents.dependencies import LegalMindDeps
from legalmind.api.middleware import LoggingMiddleware, UploadSizeMiddleware
from legalmind.api.routes.intake import router as intake_router
from legalmind.api.routes.ingest import router as ingest_router
from legalmind.api.routes.query import router as query_router
from legalmind.api.routes.draft import router as draft_router
from legalmind.api.routes.playbook import router as playbook_router
from legalmind.graph.vector_index import init_vector_store

logger = structlog.get_logger()

import legalmind.api.state as app_state


def _get_env(key: str, default: str | None = None) -> str:
    val = os.getenv(key, default)
    if val is None:
        raise RuntimeError(f"Missing required environment variable: {key}")
    return val


# ============================================================
# Neo4j Schema Migrations
# ============================================================


async def run_neo4j_migrations(driver, database: str = "neo4j") -> None:
    """Execute .cypher migration files in order."""
    migrations_dir = Path(__file__).parent.parent / "graph" / "migrations"
    if not migrations_dir.exists():
        logger.warning("No migrations directory found", path=str(migrations_dir))
        return

    migration_files = sorted(migrations_dir.glob("*.cypher"))
    async with driver.session(database=database) as session:
        for migration_file in migration_files:
            logger.info("Running migration", file=migration_file.name)
            cypher = migration_file.read_text()
            # Split by semicolons and run each statement
            for statement in cypher.split(";"):
                statement = statement.strip()
                if statement and not statement.startswith("//"):
                    try:
                        await session.run(statement)
                    except Exception as e:
                        logger.warning(
                            "Migration statement skipped",
                            file=migration_file.name,
                            error=str(e),
                        )
    logger.info("Neo4j migrations complete", count=len(migration_files))


# ============================================================
# Application Lifespan
# ============================================================


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize and tear down all services."""

    logger.info("Starting LegalMind services...")

    # Neo4j
    neo4j_uri = _get_env("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = _get_env("NEO4J_USERNAME", "neo4j")
    neo4j_password = _get_env("NEO4J_PASSWORD", "legalmind_secret")
    neo4j_database = _get_env("NEO4J_DATABASE", "neo4j")
    neo4j_driver = AsyncGraphDatabase.driver(neo4j_uri, auth=(neo4j_user, neo4j_password))
    await neo4j_driver.verify_connectivity()
    logger.info("Neo4j connected", uri=neo4j_uri, database=neo4j_database)

    # Run migrations
    await run_neo4j_migrations(neo4j_driver, database=neo4j_database)

    # PostgreSQL + pgvector
    database_url = _get_env(
        "LEGALMIND_DATABASE_URL", "postgresql://postgres:legalmind_secret@localhost:5432/legalmind"
    )
    pg_pool = await asyncpg.create_pool(database_url, min_size=2, max_size=10)
    await init_vector_store(pg_pool)
    logger.info("PostgreSQL + pgvector initialized")

    # OpenAI (via OpenRouter)
    from legalmind.llm.router import create_openai_client

    openai_client = create_openai_client()
    logger.info("OpenAI client initialized (OpenRouter)")

    # HTTP client (for general API calls)
    http_client = httpx.AsyncClient(timeout=30.0)

    # Build shared deps
    app_state.deps = LegalMindDeps(
        neo4j_driver=neo4j_driver,
        pg_pool=pg_pool,
        openai_client=openai_client,
        http_client=http_client,
        neo4j_database=neo4j_database,
    )

    logger.info("LegalMind services ready")
    yield

    # Shutdown
    logger.info("Shutting down LegalMind services...")
    await app_state.deps.close()
    app_state.deps = None
    logger.info("Shutdown complete")


# ============================================================
# FastAPI App
# ============================================================

app = FastAPI(
    title="LegalMind",
    description="AI-Powered Legal Document Intelligence: Query · Draft · Validate",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Custom middleware
max_upload_mb = int(os.getenv("MAX_UPLOAD_SIZE_MB", "50"))
app.add_middleware(UploadSizeMiddleware, max_size_mb=max_upload_mb)
app.add_middleware(LoggingMiddleware)

# Routers
app.include_router(intake_router)
app.include_router(ingest_router)
app.include_router(query_router)
app.include_router(draft_router)
app.include_router(playbook_router)


# ============================================================
# Health & Test Endpoints
# ============================================================


@app.get("/health")
async def health_check():
    """Service health check — verifies all backends are reachable."""
    status = {"status": "healthy", "services": {}}

    # Neo4j
    try:
        d = app_state.deps
        if d and d.neo4j_driver:
            await d.neo4j_driver.verify_connectivity()
            status["services"]["neo4j"] = "connected"
        else:
            status["services"]["neo4j"] = "not initialized"
    except Exception as e:
        status["services"]["neo4j"] = f"error: {e}"
        status["status"] = "degraded"

    # PostgreSQL
    try:
        if d and d.pg_pool:
            async with d.pg_pool.acquire() as conn:
                await conn.fetchval("SELECT 1")
            status["services"]["postgres"] = "connected"
        else:
            status["services"]["postgres"] = "not initialized"
    except Exception as e:
        status["services"]["postgres"] = f"error: {e}"
        status["status"] = "degraded"

    return status


@app.get("/api/v1/test-sse")
async def test_sse():
    """Test SSE streaming endpoint."""
    import asyncio

    async def event_generator():
        for i in range(5):
            yield {"event": "message", "data": f"Test message {i + 1}"}
            await asyncio.sleep(0.5)
        yield {"event": "done", "data": "Stream complete"}

    return EventSourceResponse(event_generator())
