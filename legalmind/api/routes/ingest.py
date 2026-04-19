"""
LegalMind — Ingest Route

POST /api/v1/ingest
Accepts document uploads for template or playbook ingestion.
Runs the full ingestion pipeline: parse → extract → detect relationships → write to graph.
"""

from __future__ import annotations

from typing import Literal

import structlog
from fastapi import APIRouter, HTTPException, UploadFile, File, Form

from legalmind.api.state import get_deps
from legalmind.ingestion.extractor import extract_clauses
from legalmind.ingestion.graph_writer import (
    write_document_to_graph,
    write_playbook_to_graph,
    write_relationships_to_graph,
)
from legalmind.ingestion.parser import classify_document_type, parse_upload
from legalmind.ingestion.playbook_parser import parse_playbook
from legalmind.ingestion.relationship import detect_relationships

logger = structlog.get_logger()
router = APIRouter(prefix="/api/v1", tags=["ingestion"])


# ============================================================
# Response Models
# ============================================================

from pydantic import BaseModel


class IngestResponse(BaseModel):
    doc_id: str
    doc_type: str
    source_type: str
    clauses_extracted: int
    relationships_detected: int
    status: str


class PlaybookIngestResponse(BaseModel):
    playbook_id: str
    playbook_name: str
    rules_count: int
    status: str


# ============================================================
# Endpoints
# ============================================================

@router.post("/ingest", response_model=IngestResponse | PlaybookIngestResponse)
async def ingest_document(
    file: UploadFile = File(...),
    source_type: Literal["template", "playbook"] = Form("template"),
):
    """
    Ingest a document file into the LegalMind knowledge graph.

    - **template**: Runs full pipeline (parse → extract → relationships → graph + vectors)
    - **playbook**: Parses playbook rules and writes to graph

    Accepted formats: PDF, DOCX (and JSON for playbooks).
    """
    deps = get_deps()

    # Validate file type
    filename = file.filename or "unknown.pdf"
    valid_extensions = {".pdf", ".docx"}
    if source_type == "playbook":
        valid_extensions.add(".json")

    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in valid_extensions:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {ext}. Accepted: {', '.join(valid_extensions)}",
        )

    file_content = await file.read()

    if source_type == "playbook":
        return await _ingest_playbook(file_content, filename, deps)
    else:
        return await _ingest_template(file_content, filename, deps)


async def _ingest_template(file_content: bytes, filename: str, deps) -> IngestResponse:
    """Full template ingestion pipeline."""
    logger.info("Starting template ingestion", filename=filename)

    # Stage 1: Parse & Classify
    text = await parse_upload(file_content, filename)
    doc_type = await classify_document_type(text, deps.openai_client)

    # Stage 2: Extract clauses
    extraction = await extract_clauses(text, doc_type, deps.openai_client)

    # Stage 3: Detect relationships
    clauses = extraction.get("clauses", [])
    relationships = await detect_relationships(clauses, doc_type, deps.openai_client)

    # Stage 4: Write to graph + vectors
    doc_id, clause_ids = await write_document_to_graph(
        extraction=extraction,
        neo4j_driver=deps.neo4j_driver,
        pg_pool=deps.pg_pool,
        openai_client=deps.openai_client,
        is_template=True,
    )

    # Write relationships
    if relationships:
        await write_relationships_to_graph(
            relationships=relationships,
            clause_ids=clause_ids,
            neo4j_driver=deps.neo4j_driver,
        )

    logger.info(
        "Template ingestion complete",
        doc_id=doc_id,
        clauses=len(clauses),
        relationships=len(relationships),
    )

    return IngestResponse(
        doc_id=doc_id,
        doc_type=doc_type,
        source_type="template",
        clauses_extracted=len(clauses),
        relationships_detected=len(relationships),
        status="ingested",
    )


async def _ingest_playbook(file_content: bytes, filename: str, deps) -> PlaybookIngestResponse:
    """Playbook ingestion pipeline."""
    logger.info("Starting playbook ingestion", filename=filename)

    playbook_data = await parse_playbook(file_content, filename, deps.openai_client)
    playbook_id = await write_playbook_to_graph(playbook_data, deps.neo4j_driver)

    return PlaybookIngestResponse(
        playbook_id=playbook_id,
        playbook_name=playbook_data.get("playbook_name", playbook_data.get("name", "Custom")),
        rules_count=len(playbook_data.get("rules", [])),
        status="ingested",
    )
