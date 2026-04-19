"""
LegalMind — Validated Input Package Builder

Transforms either form type into the canonical ValidatedInputPackage
that all agents consume.
"""

from __future__ import annotations

from datetime import date
from uuid import uuid4

from pydantic import BaseModel, Field

from legalmind.graph.schema import CLAUSE_TYPES, DocType
from legalmind.intake.form_models import (
    BusinessOwnerFormInput,
    LawyerFormInput,
    PartyInput,
)
from legalmind.intake.validators import INTENT_TO_DOC_TYPE


# ============================================================
# Canonical Input Package
# ============================================================

class ValidatedInputPackage(BaseModel):
    """The single structured object all agents receive. Never raw form data."""

    request_id: str = Field(default_factory=lambda: str(uuid4()))
    user_type: str  # "lawyer" | "business_owner"
    doc_type: str  # "Employment" | "Lease" | "MSA"
    jurisdiction: str
    governing_law: str
    effective_date: date | None = None
    duration_months: int | None = None
    parties: list[PartyInput]
    clause_requirements: list[str]
    risk_preference: str  # "pro_client" | "balanced" | "pro_provider"
    special_instructions: str | None = None
    template_doc_ids: list[str] = Field(default_factory=list)
    playbook_ids: list[str] = Field(default_factory=list)
    raw_form_data: dict = Field(default_factory=dict)  # Preserved for audit


# ============================================================
# Builder Functions
# ============================================================

def build_from_lawyer_form(form: LawyerFormInput, session_docs: list[dict] = None) -> ValidatedInputPackage:
    """Transform a validated lawyer form into a ValidatedInputPackage."""
    
    template_ids = []
    playbook_ids = []
    if session_docs:
        template_ids = [d["doc_id"] for d in session_docs if d.get("is_template")]
        # Note: playbooks aren't stored in session_docs in this app version, but keeping for future
        
    return ValidatedInputPackage(
        user_type="lawyer",
        doc_type=form.doc_type,
        jurisdiction=form.jurisdiction,
        governing_law=form.governing_law,
        effective_date=form.effective_date,
        duration_months=form.duration_months,
        parties=form.parties,
        clause_requirements=form.required_clauses,
        risk_preference=form.risk_preference,
        special_instructions=form.special_instructions,
        template_doc_ids=template_ids,
        playbook_ids=playbook_ids,
        raw_form_data=form.model_dump(),
    )


def build_from_business_owner_form(form: BusinessOwnerFormInput) -> ValidatedInputPackage:
    """Transform a validated business owner form into a ValidatedInputPackage."""
    doc_type = INTENT_TO_DOC_TYPE[form.contract_intent]

    # Map simplified parties to full PartyInput
    role_map = {
        "hiring": ("Employer", "Employee"),
        "renting": ("Landlord", "Tenant"),
        "business_service": ("Provider", "Client"),
    }
    self_role, other_role = role_map[form.contract_intent]

    parties = [
        PartyInput(
            name=form.party_self.name,
            role=self_role,
            entity_type="company" if form.party_self.is_company else "individual",
        ),
        PartyInput(
            name=form.party_other.name,
            role=other_role,
            entity_type="company" if form.party_other.is_company else "individual",
        ),
    ]

    # Determine governing law from jurisdiction (sensible default)
    governing_law = f"Laws of {form.jurisdiction}"

    # Duration conversion
    duration_months = None
    if form.duration.unit == "months" and form.duration.value:
        duration_months = form.duration.value
    elif form.duration.unit == "years" and form.duration.value:
        duration_months = form.duration.value * 12

    # Map business-owner inputs to clause requirements
    clause_requirements = _infer_clause_requirements(form, doc_type)

    # Effective date from contract-specific details
    effective_date = None
    if form.employment_details and form.employment_details.start_date:
        effective_date = form.employment_details.start_date

    # Risk preference: business owners default to balanced
    risk_preference = "balanced"

    # Special instructions from contract details
    special_instructions = _build_special_instructions(form)

    return ValidatedInputPackage(
        user_type="business_owner",
        doc_type=doc_type.value,
        jurisdiction=form.jurisdiction,
        governing_law=governing_law,
        effective_date=effective_date,
        duration_months=duration_months,
        parties=parties,
        clause_requirements=clause_requirements,
        risk_preference=risk_preference,
        special_instructions=special_instructions,
        template_doc_ids=form.template_doc_ids,
        playbook_ids=form.playbook_ids,
        raw_form_data=form.model_dump(),
    )


# ============================================================
# Helpers
# ============================================================

def _infer_clause_requirements(
    form: BusinessOwnerFormInput,
    doc_type: DocType,
) -> list[str]:
    """
    Infer which clause types to include based on business owner answers.
    Always includes core clauses; adds optional ones based on form input.
    """
    # Start with clauses that are always required
    base_clauses = ["Governing Law", "Dispute Resolution"]

    if doc_type == DocType.EMPLOYMENT:
        required = ["Compensation", "Termination"]
        if form.employment_details:
            if form.employment_details.include_non_compete:
                required.append("Non-Compete")
            if form.employment_details.ip_ownership:
                required.append("IP Assignment")
        return base_clauses + required

    elif doc_type == DocType.LEASE:
        required = ["Rent & Payment", "Lease Duration", "Security Deposit"]
        if form.lease_details and form.lease_details.can_sublet:
            required.append("Subletting")
        return base_clauses + required

    elif doc_type == DocType.MSA:
        required = ["Payment Terms", "Service Scope (SOW)", "Limitation of Liability"]
        if form.msa_details:
            if form.msa_details.ip_ownership:
                required.append("IP Ownership")
            if form.msa_details.requires_confidentiality:
                required.append("Confidentiality (NDA)")
        return base_clauses + required

    # Fallback: return all clause types for the doc type
    return base_clauses + CLAUSE_TYPES.get(doc_type, [])


def _build_special_instructions(form: BusinessOwnerFormInput) -> str | None:
    """Build special instructions from business-owner-specific details."""
    instructions: list[str] = []

    if form.employment_details:
        d = form.employment_details
        instructions.append(f"Job title: {d.job_title}")
        instructions.append(f"Salary: {d.salary_currency} {d.salary_amount:,.2f} per {d.salary_period}")
        if d.include_non_compete and d.non_compete_months:
            instructions.append(f"Non-compete period: {d.non_compete_months} months")
        instructions.append(f"IP ownership: {d.ip_ownership}")

    elif form.lease_details:
        d = form.lease_details
        instructions.append(f"Property: {d.property_address}")
        instructions.append(f"Rent: {d.rent_currency} {d.monthly_rent:,.2f}/month")
        instructions.append(f"Security deposit: {d.rent_currency} {d.security_deposit:,.2f}")
        instructions.append(f"Subletting: {'allowed' if d.can_sublet else 'not allowed'}")

    elif form.msa_details:
        d = form.msa_details
        instructions.append(f"Service: {d.service_description}")
        instructions.append(f"Payment: {d.payment_currency} {d.payment_amount:,.2f} ({d.payment_schedule})")
        instructions.append(f"IP ownership: {d.ip_ownership}")
        instructions.append(f"Confidentiality: {'required' if d.requires_confidentiality else 'not required'}")

    return "; ".join(instructions) if instructions else None
