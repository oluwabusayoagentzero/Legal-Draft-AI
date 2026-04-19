"""
LegalMind — Query Route

POST /api/v1/query
Conversational Q&A over the legal knowledge graph via SSE streaming.
"""

from __future__ import annotations

import json
from uuid import uuid4

import structlog
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from legalmind.agents.orchestrator import orchestrator_agent
from legalmind.agents.query_agent import query_agent
from legalmind.api.state import get_deps

logger = structlog.get_logger()
router = APIRouter(prefix="/api/v1", tags=["query"])


# ============================================================
# Request / Response Models
# ============================================================

class QueryRequest(BaseModel):
    message: str
    doc_id: str | None = None
    session_id: str | None = None


class QueryResponse(BaseModel):
    session_id: str
    response: str
    citations: list[str] = []


# ============================================================
# Endpoint
# ============================================================

@router.post("/query")
async def query_documents(request: QueryRequest):
    """
    Query the legal knowledge graph.

    Streams the response via Server-Sent Events (SSE).
    The orchestrator first determines the intent, then the query agent
    retrieves and synthesizes an answer using hybrid graph + vector search.
    """
    deps = get_deps()
    session_id = request.session_id or str(uuid4())
    deps.session_id = session_id

    async def event_generator():
        try:
            # Step 1: Route through orchestrator
            yield {
                "event": "progress",
                "data": json.dumps({"step": "routing", "status": "running"}),
            }

            routing = await orchestrator_agent.run(
                request.message,
                deps=deps,
            )

            decision = routing.data
            yield {
                "event": "progress",
                "data": json.dumps({
                    "step": "routing",
                    "status": "complete",
                    "intent": decision.intent,
                }),
            }

            if decision.intent != "query":
                yield {
                    "event": "redirect",
                    "data": json.dumps({
                        "intent": decision.intent,
                        "message": f"This request should be handled by the {decision.intent} endpoint.",
                    }),
                }
                return

            # Step 2: Run query agent
            yield {
                "event": "progress",
                "data": json.dumps({"step": "querying", "status": "running"}),
            }

            result = await query_agent.run(
                request.message,
                deps=deps,
            )

            # Stream the response
            yield {
                "event": "answer",
                "data": json.dumps({
                    "session_id": session_id,
                    "response": result.output,
                }),
            }

            yield {"event": "done", "data": json.dumps({"status": "complete"})}

        except Exception as e:
            logger.error("Query failed", error=str(e))
            yield {
                "event": "error",
                "data": json.dumps({"error": str(e)}),
            }

    return EventSourceResponse(event_generator())
