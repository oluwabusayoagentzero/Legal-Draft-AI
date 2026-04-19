"""
LegalMind — Orchestrator Agent

Routes user requests to the appropriate specialist agent:
Query Agent, Draft Agent, or Playbook Agent.
Uses Gemini Flash Lite via OpenRouter for fast intent routing.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel
from pydantic_ai import Agent

from legalmind.agents.dependencies import LegalMindDeps
from legalmind.llm.router import GEMINI_FLASH_LITE_MODEL


# ============================================================
# Output Schema
# ============================================================


class OrchestratorDecision(BaseModel):
    """Structured routing decision from the orchestrator."""

    intent: Literal["query", "draft", "playbook_check"]
    doc_type: str | None = None  # Employment | Lease | MSA
    jurisdiction: str | None = None
    sub_request: str  # Cleaned, structured version of user request
    confidence: float = 1.0


# ============================================================
# Agent Definition
# ============================================================

orchestrator_agent = Agent(
    model=GEMINI_FLASH_LITE_MODEL,
    deps_type=LegalMindDeps,
    output_type=OrchestratorDecision,
    system_prompt="""\
You are the orchestrator for LegalMind, an AI legal document platform.
Analyze the user's request and output a structured routing decision.

Route to 'query' for: questions about documents, clause analysis,
obligation lookups, comparison questions, "what does this clause mean?",
"show me all termination clauses", "what are the employer's obligations?"

Route to 'draft' for: requests to create, write, or generate a
legal document or specific clauses. Examples: "Draft an MSA",
"Generate an employment agreement", "Write a non-compete clause".

Route to 'playbook_check' for: requests to review, audit, or
risk-check an uploaded document. Examples: "Review this contract",
"Check this lease for risks", "Is this agreement compliant?"

Always extract the document type and jurisdiction if mentioned.
If uncertain between query and draft, default to query.
""",
)
