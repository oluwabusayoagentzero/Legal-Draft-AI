"""
LegalMind — MSA / Service Agreement Extraction Schema
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ExtractedParty(BaseModel):
    name: str
    role: str  # Provider | Client
    entity_type: str  # company | individual


class ExtractedClause(BaseModel):
    clause_type: str
    text: str
    summary: str
    risk_level: str = "low"
    section_number: str | None = None
    parties_obligated: list[str] = Field(default_factory=list)
    rights_granted: list[str] = Field(default_factory=list)
    defined_terms: list[str] = Field(default_factory=list)


class MSAExtraction(BaseModel):
    """Complete extraction result for an MSA / Service Agreement."""
    doc_type: str = "MSA"
    title: str
    effective_date: str | None = None
    governing_law: str | None = None
    jurisdiction: str | None = None

    parties: list[ExtractedParty]
    clauses: list[ExtractedClause]

    # MSA-specific fields
    service_description: str | None = None
    payment_terms: str | None = None
    ip_ownership: str | None = None
    sla_terms: str | None = None
    liability_cap: str | None = None
