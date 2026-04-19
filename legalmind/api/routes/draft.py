"""
LegalMind — Draft Route

POST /api/v1/draft
Generates a complete legal document using the Draft Agent pipeline.
"""

from __future__ import annotations

import json
from uuid import uuid4

import structlog
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from legalmind.agents.draft_agent import create_draft_agent, register_draft_tools
from legalmind.agents.tools.conflict_tools import ConflictReport, flag_regulatory_conflicts
from legalmind.api.state import get_deps
from legalmind.intake.input_package import ValidatedInputPackage
from legalmind.output.compliance_log import generate_compliance_log
from legalmind.output.formatter import format_draft_to_docx

logger = structlog.get_logger()
router = APIRouter(prefix="/api/v1", tags=["draft"])


# ============================================================
# Request / Response Models
# ============================================================

class DraftRequest(BaseModel):
    input_package: ValidatedInputPackage


class DraftStreamEvent(BaseModel):
    step: str
    status: str
    data: dict | None = None


# ============================================================
# Endpoint
# ============================================================

@router.post("/draft")
async def draft_document(request: DraftRequest):
    """
    Generate a legal document draft from a ValidatedInputPackage.

    Streams progress events via SSE, including regulatory conflict
    alerts that may require user review.
    """
    deps = get_deps()
    pkg = request.input_package
    deps.session_id = pkg.request_id
    deps.input_package = pkg

    async def event_generator():
        try:
            # Step 1: Create jurisdiction-scoped draft agent
            yield {
                "event": "progress",
                "data": json.dumps({"step": "setup", "status": "running"}),
            }

            agent = create_draft_agent(pkg.jurisdiction)
            agent = register_draft_tools(agent)

            # Step 2: Run draft agent
            yield {
                "event": "progress",
                "data": json.dumps({"step": "composing", "status": "running"}),
            }

            prompt = _build_draft_prompt(pkg)
            result = await agent.run(prompt, deps=deps)
            draft = result.output

            yield {
                "event": "progress",
                "data": json.dumps({
                    "step": "composing",
                    "status": "complete",
                    "clauses": len(draft.clauses),
                }),
            }

            # Step 3: Regulatory conflict check
            conflict_report = None
            yield {
                "event": "progress",
                "data": json.dumps({"step": "compliance", "status": "running"}),
            }

            try:
                draft_clauses = [
                    {"type": c.clause_type, "text": c.text}
                    for c in draft.clauses
                ]
                conflict_report = await flag_regulatory_conflicts(
                    deps=deps,
                    draft_clauses=draft_clauses,
                    regulations_context=f"Draft for {pkg.jurisdiction} {pkg.doc_type}",
                )
                yield {
                    "event": "progress",
                    "data": json.dumps({
                        "step": "compliance",
                        "status": "complete",
                        "conflicts": conflict_report.total_conflicts,
                        "critical": conflict_report.critical_count,
                    }),
                }
            except Exception as e:
                logger.warning("Conflict check failed in API route", error=str(e))
                yield {
                    "event": "progress",
                    "data": json.dumps({"step": "compliance", "status": "skipped"}),
                }

            # Step 4: Generate DOCX
            yield {
                "event": "progress",
                "data": json.dumps({"step": "formatting", "status": "running"}),
            }

            draft_dict = draft.model_dump()
            docx_path = format_draft_to_docx(draft_dict)

            # Step 5: Generate compliance log
            conflict_report_dict = (
                conflict_report.model_dump() if conflict_report and hasattr(conflict_report, 'model_dump') else conflict_report
            )
            compliance_log = generate_compliance_log(
                draft_doc=draft_dict,
                conflict_report=conflict_report_dict,
                playbook_report=None,
            )

            yield {
                "event": "draft_complete",
                "data": json.dumps({
                    "status": "complete",
                    "doc_type": draft.doc_type,
                    "clauses": len(draft.clauses),
                    "docx_path": docx_path,
                    "compliance_log": compliance_log,
                    "draft": draft_dict,
                }),
            }

            yield {"event": "done", "data": json.dumps({"status": "complete"})}

        except Exception as e:
            logger.error("Draft generation failed", error=str(e))
            yield {
                "event": "error",
                "data": json.dumps({"error": str(e)}),
            }

    return EventSourceResponse(event_generator())


@router.get("/draft/{file_path:path}/download")
async def download_draft(file_path: str):
    """Download a generated DOCX draft file."""
    from pathlib import Path

    path = Path(file_path)
    if not path.exists() or not path.suffix == ".docx":
        raise HTTPException(status_code=404, detail="Draft file not found")

    return FileResponse(
        path=str(path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=path.name,
    )


# ============================================================
# Helpers
# ============================================================

def _build_draft_prompt(pkg: ValidatedInputPackage) -> str:
    """Build the draft composition prompt from the input package."""
    parties_text = "\n".join(
        f"  - {p.name} ({p.role}, {p.entity_type})" for p in pkg.parties
    )
    clauses_text = ", ".join(pkg.clause_requirements)

    return f"""Draft a {pkg.doc_type} contract with these specifications:

Jurisdiction: {pkg.jurisdiction}
Governing Law: {pkg.governing_law}
Effective Date: {pkg.effective_date or 'To be determined'}
Duration: {f'{pkg.duration_months} months' if pkg.duration_months else 'Ongoing'}

Parties:
{parties_text}

Required Clause Types: {clauses_text}
Risk Preference: {pkg.risk_preference}

{f'Special Instructions: {pkg.special_instructions}' if pkg.special_instructions else ''}

Use the get_clause_templates_tool to retrieve templates for each clause type.
Use web search to check current regulations in {pkg.jurisdiction} for high-risk clauses.
Ensure all cross-references are valid and all defined terms are consistent.
"""
