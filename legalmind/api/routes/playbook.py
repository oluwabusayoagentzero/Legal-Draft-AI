"""
LegalMind — Playbook Route

POST /api/v1/playbook-check
Runs playbook analysis on an uploaded document.
"""

from __future__ import annotations

import json
from uuid import uuid4

import structlog
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from legalmind.agents.playbook_agent import playbook_agent, PlaybookReport
from legalmind.api.state import get_deps
from legalmind.ingestion.parser import classify_document_type, parse_upload

logger = structlog.get_logger()
router = APIRouter(prefix="/api/v1", tags=["playbook"])


# ============================================================
# Request / Response Models
# ============================================================

class PlaybookCheckResponse(BaseModel):
    report: PlaybookReport
    status: str


# ============================================================
# Endpoint
# ============================================================

@router.post("/playbook-check")
async def run_playbook_check(
    file: UploadFile = File(...),
    playbook_id: str | None = Form(None),
):
    """
    Run playbook risk analysis on an uploaded document.

    Streams progress via SSE. Uses the specified playbook if provided,
    otherwise uses the appropriate system default.
    """
    deps = get_deps()
    session_id = str(uuid4())
    deps.session_id = session_id

    filename = file.filename or "document.pdf"
    file_content = await file.read()

    async def event_generator():
        try:
            # Step 1: Parse document
            yield {
                "event": "progress",
                "data": json.dumps({"step": "parsing", "status": "running"}),
            }

            text = await parse_upload(file_content, filename)
            doc_type = await classify_document_type(text, deps.openai_client)

            yield {
                "event": "progress",
                "data": json.dumps({
                    "step": "parsing",
                    "status": "complete",
                    "doc_type": doc_type,
                }),
            }

            # Step 2: Load playbook rules
            yield {
                "event": "progress",
                "data": json.dumps({"step": "loading_playbook", "status": "running"}),
            }

            # Query playbook rules from Neo4j
            playbook_context = ""
            if playbook_id:
                async with deps.neo4j_session() as session:
                    result = await session.run(
                        """
                        MATCH (pb:Playbook {playbook_id: $playbook_id})-[:HAS_RULE]->(pr:PlaybookRule)
                        RETURN pr
                        """,
                        playbook_id=playbook_id,
                    )
                    rules = [record.data() async for record in result]
                    playbook_context = f"Playbook rules: {json.dumps(rules)}\n"

            # Step 3: Run playbook agent
            yield {
                "event": "progress",
                "data": json.dumps({"step": "analyzing", "status": "running"}),
            }

            prompt = f"""Analyze this {doc_type} document against the playbook rules.

{playbook_context}

Document text:
{text}
"""

            result = await playbook_agent.run(prompt, deps=deps)
            report = result.output

            yield {
                "event": "report",
                "data": json.dumps({
                    "session_id": session_id,
                    "report": report.model_dump(),
                }),
            }

            yield {"event": "done", "data": json.dumps({"status": "complete"})}

        except Exception as e:
            logger.error("Playbook check failed", error=str(e))
            yield {
                "event": "error",
                "data": json.dumps({"error": str(e)}),
            }

    return EventSourceResponse(event_generator())
