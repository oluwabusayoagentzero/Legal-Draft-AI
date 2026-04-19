"""
LegalMind — Playbook Agent

Risk-checks uploaded documents or draft outputs against playbook rules.
Uses DeepSeek via OpenRouter.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent

from legalmind.agents.dependencies import LegalMindDeps
from legalmind.llm.router import DEEPSEEK_MODEL


# ============================================================
# Output Schema
# ============================================================


class PlaybookFinding(BaseModel):
    rule_id: str
    clause_id: str | None = None
    clause_type: str
    risk_flag: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    finding: str
    recommendation: str
    clause_text: str | None = None


class PlaybookReport(BaseModel):
    doc_type: str
    jurisdiction: str
    overall_risk: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    findings: list[PlaybookFinding] = Field(default_factory=list)
    missing_required_clauses: list[str] = Field(default_factory=list)
    recommended_additions: list[str] = Field(default_factory=list)
    summary: str


# ============================================================
# Agent Definition
# ============================================================

playbook_agent = Agent(
    model=DEEPSEEK_MODEL,
    deps_type=LegalMindDeps,
    output_type=PlaybookReport,
    system_prompt="""\
You are a legal risk analyst for LegalMind. Given a legal document, you:
1. Identify the document type
2. Extract all clauses
3. Compare each clause against the applicable playbook rules
4. Generate a risk report with specific, actionable findings

Be precise. Reference specific clause text when flagging issues.
Categorize each finding as: CRITICAL | HIGH | MEDIUM | LOW.

CRITICAL: Must fix — blocks finalization
HIGH: Strongly recommended fix
MEDIUM: Consider changing
LOW: Minor note

The overall risk level should be the highest severity among all findings.
If there are CRITICAL findings, overall_risk must be CRITICAL.

Always list any required clauses that are missing from the document
in the missing_required_clauses field.
""",
)
