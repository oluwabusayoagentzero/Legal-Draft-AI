"""
LegalMind — Conflict Tools

Tools for detecting and managing regulatory conflicts with draft clauses.
Uses Gemini Flash Lite via OpenRouter for fast conflict detection.
"""

from __future__ import annotations

import json
from uuid import uuid4

import structlog
from pydantic import BaseModel, Field
from pydantic_ai import RunContext

from legalmind.agents.dependencies import LegalMindDeps
from legalmind.graph import queries
from legalmind.llm.router import GEMINI_FLASH_LITE_MODEL_RAW, parse_json_response

logger = structlog.get_logger()


# ============================================================
# Data Models
# ============================================================


class ConflictFinding(BaseModel):
    conflict_id: str = Field(default_factory=lambda: str(uuid4()))
    clause_text: str
    clause_type: str
    regulation_title: str
    regulation_source: str | None = None
    severity: str  # CRITICAL | HIGH | MEDIUM | LOW
    conflict_description: str
    recommended_fix: str


class ConflictReport(BaseModel):
    total_conflicts: int
    critical_count: int
    findings: list[ConflictFinding]
    can_finalize: bool  # False if any CRITICAL conflicts exist


# ============================================================
# Conflict Detection Tool
# ============================================================

CONFLICT_DETECTION_PROMPT = """You are a legal regulatory compliance analyst.

Given these draft clauses and the regulatory information found via web search,
identify any conflicts between the clause text and current regulations.

For each conflict found:
- Specify the severity: CRITICAL (violates current law), HIGH (legally risky),
  MEDIUM (deviates from best practice), LOW (minor note)
- Explain the specific conflict
- Provide a recommended compliant rewrite for the clause

Draft clauses:
{clauses_json}

Regulatory context (from web search results):
{regulations_context}

Return ONLY valid JSON:
{{
    "findings": [
        {{
            "clause_index": 0,
            "regulation_title": "...",
            "regulation_source": "...",
            "severity": "CRITICAL|HIGH|MEDIUM|LOW",
            "conflict_description": "...",
            "recommended_fix": "..."
        }}
    ]
}}

If no conflicts are found, return: {{"findings": []}}
"""


async def flag_regulatory_conflicts(
    deps: LegalMindDeps,
    draft_clauses: list[dict],
    regulations_context: str,
) -> ConflictReport:
    """
    Compare draft clauses against regulatory information found via web search.

    Args:
        draft_clauses: List of clause dicts with text, type
        regulations_context: String of regulation information from web search

    Returns:
        ConflictReport with all findings
    """
    if not draft_clauses or not regulations_context:
        return ConflictReport(
            total_conflicts=0,
            critical_count=0,
            findings=[],
            can_finalize=True,
        )

    clauses_json = json.dumps(
        [
            {"index": i, "type": c.get("type", ""), "text": c.get("text", "")}
            for i, c in enumerate(draft_clauses)
        ],
        indent=2,
    )

    prompt = CONFLICT_DETECTION_PROMPT.format(
        clauses_json=clauses_json,
        regulations_context=regulations_context,
    )

    response = await deps.openai_client.chat.completions.create(
        model=GEMINI_FLASH_LITE_MODEL_RAW,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        response_format={"type": "json_object"},
    )

    raw_json = response.choices[0].message.content
    try:
        result = parse_json_response(raw_json)
    except Exception as e:
        logger.error("Failed to parse conflict detection JSON", error=str(e))
        raise

    raw_findings = result.get("findings", [])

    findings = []
    for f in raw_findings:
        idx = f.get("clause_index", 0)
        clause = draft_clauses[idx] if idx < len(draft_clauses) else {}
        findings.append(
            ConflictFinding(
                clause_text=clause.get("text", ""),
                clause_type=clause.get("type", ""),
                regulation_title=f.get("regulation_title", ""),
                regulation_source=f.get("regulation_source"),
                severity=f.get("severity", "MEDIUM"),
                conflict_description=f.get("conflict_description", ""),
                recommended_fix=f.get("recommended_fix", ""),
            )
        )

    critical_count = sum(1 for f in findings if f.severity == "CRITICAL")

    report = ConflictReport(
        total_conflicts=len(findings),
        critical_count=critical_count,
        findings=findings,
        can_finalize=critical_count == 0,
    )

    logger.info(
        "Conflict detection complete",
        total=report.total_conflicts,
        critical=report.critical_count,
    )

    # Store conflicts in graph
    for finding in findings:
        async with deps.neo4j_session() as session:
            await session.run(
                queries.CREATE_REGULATION_CONFLICT,
                conflict_id=finding.conflict_id,
                clause_id="",  # Set when matched to actual clause
                regulation_id="",
                severity=finding.severity,
                conflict_description=finding.conflict_description,
                recommended_fix=finding.recommended_fix,
                status="pending",
            )

    return report
