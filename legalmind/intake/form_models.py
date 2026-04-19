"""
LegalMind — Intake Form Models

Pydantic models for Lawyer and Business Owner intake form fields.
"""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


# ============================================================
# Shared Sub-Models
# ============================================================

class PartyInput(BaseModel):
    """Party details as submitted by the lawyer form."""
    name: str
    role: str  # Employer, Employee, Landlord, Tenant, Provider, Client
    entity_type: Literal["company", "individual"]


class PartySimple(BaseModel):
    """Simplified party for business owner form."""
    name: str
    is_company: bool  # True = company, False = individual


class DurationInput(BaseModel):
    """Contract duration specification."""
    value: int | None = None
    unit: Literal["months", "years", "ongoing"] = "months"


# ============================================================
# Contract Detail Models (Business Owner Form — Step 3)
# ============================================================

class EmploymentDetails(BaseModel):
    """Business owner form — hiring details."""
    job_title: str
    salary_amount: float
    salary_period: Literal["month", "year", "hour"] = "month"
    salary_currency: str = "NGN"
    start_date: date
    include_non_compete: bool = False
    non_compete_months: int | None = None
    ip_ownership: Literal["company", "shared"] = "company"


class LeaseDetails(BaseModel):
    """Business owner form — renting details."""
    property_address: str
    monthly_rent: float
    rent_currency: str = "NGN"
    security_deposit: float
    can_sublet: bool = False


class MSADetails(BaseModel):
    """Business owner form — working with another business."""
    service_description: str
    payment_amount: float
    payment_currency: str = "NGN"
    payment_schedule: Literal["milestone", "monthly", "quarterly", "on_completion"] = "monthly"
    ip_ownership: Literal["client", "provider", "shared"] = "provider"
    requires_confidentiality: bool = True


# ============================================================
# Lawyer Intake Form
# ============================================================

class LawyerFormInput(BaseModel):
    """Full lawyer / legal team intake form."""
    doc_type: str  # Any legal document type (Employment, Lease, MSA, NDA, etc.)
    jurisdiction: str
    governing_law: str
    effective_date: date
    duration_months: int | None = None

    parties: list[PartyInput] = Field(min_length=2)
    required_clauses: list[str] = Field(min_length=1)
    risk_preference: Literal["pro_client", "balanced", "pro_provider"]
    special_instructions: str | None = None

    # File references (populated after upload processing)
    template_doc_ids: list[str] = Field(default_factory=list)
    playbook_ids: list[str] = Field(default_factory=list)


# ============================================================
# Business Owner Intake Form
# ============================================================

class BusinessOwnerFormInput(BaseModel):
    """Guided business owner intake form."""
    contract_intent: Literal["hiring", "renting", "business_service"]
    jurisdiction: str
    duration: DurationInput

    party_self: PartySimple
    party_other: PartySimple

    # One of these will be populated based on contract_intent
    employment_details: EmploymentDetails | None = None
    lease_details: LeaseDetails | None = None
    msa_details: MSADetails | None = None

    # File references (populated after upload processing)
    template_doc_ids: list[str] = Field(default_factory=list)
    playbook_ids: list[str] = Field(default_factory=list)
