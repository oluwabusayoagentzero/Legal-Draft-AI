"""
LegalMind — Lease Contract Extraction Schema
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ExtractedParty(BaseModel):
    name: str
    role: str  # Landlord | Tenant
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


class LeaseExtraction(BaseModel):
    """Complete extraction result for a Lease / Real Estate contract."""
    doc_type: str = "Lease"
    title: str
    effective_date: str | None = None
    governing_law: str | None = None
    jurisdiction: str | None = None

    parties: list[ExtractedParty]
    clauses: list[ExtractedClause]

    # Lease-specific fields
    property_address: str | None = None
    monthly_rent: str | None = None
    security_deposit: str | None = None
    lease_duration: str | None = None
    renewal_terms: str | None = None
