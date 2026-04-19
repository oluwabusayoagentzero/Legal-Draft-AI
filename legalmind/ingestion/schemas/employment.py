"""
LegalMind — Employment Contract Extraction Schema

Pydantic models defining the expected extraction output
for Employment contracts.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ExtractedParty(BaseModel):
    name: str
    role: str  # Employer | Employee
    entity_type: str  # company | individual


class ExtractedClause(BaseModel):
    clause_type: str
    text: str
    summary: str
    risk_level: str = "low"  # low | medium | high
    section_number: str | None = None
    parties_obligated: list[str] = Field(default_factory=list)
    rights_granted: list[str] = Field(default_factory=list)
    defined_terms: list[str] = Field(default_factory=list)


class EmploymentExtraction(BaseModel):
    """Complete extraction result for an Employment contract."""
    doc_type: str = "Employment"
    title: str
    effective_date: str | None = None
    governing_law: str | None = None
    jurisdiction: str | None = None

    parties: list[ExtractedParty]
    clauses: list[ExtractedClause]

    # Employment-specific fields
    compensation_amount: str | None = None
    compensation_period: str | None = None
    probation_period: str | None = None
    notice_period: str | None = None
    non_compete_duration: str | None = None

    class Config:
        json_schema_extra = {
            "example": {
                "doc_type": "Employment",
                "title": "Employment Agreement",
                "effective_date": "2025-01-15",
                "governing_law": "Laws of Lagos State, Nigeria",
                "jurisdiction": "Nigeria",
                "parties": [
                    {"name": "Acme Corp", "role": "Employer", "entity_type": "company"},
                    {"name": "John Doe", "role": "Employee", "entity_type": "individual"},
                ],
                "clauses": [
                    {
                        "clause_type": "Compensation",
                        "text": "The Employee shall receive...",
                        "summary": "Monthly salary of NGN 500,000",
                        "risk_level": "low",
                        "parties_obligated": ["Employer"],
                        "rights_granted": ["Employee"],
                    }
                ],
            }
        }
