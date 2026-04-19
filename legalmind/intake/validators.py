"""
LegalMind — Form Validators

Validation logic for Lawyer and Business Owner intake forms.
Enforces required fields, minimum counts, and data consistency.
"""

from __future__ import annotations

from legalmind.graph.schema import CLAUSE_TYPES, DocType
from legalmind.intake.form_models import (
    BusinessOwnerFormInput,
    LawyerFormInput,
)


class ValidationError(Exception):
    """Validation failure with per-field error messages."""

    def __init__(self, errors: dict[str, str]):
        self.errors = errors
        super().__init__(f"Validation failed: {errors}")


# ============================================================
# Intent → DocType Mapping
# ============================================================

INTENT_TO_DOC_TYPE: dict[str, DocType] = {
    "hiring": DocType.EMPLOYMENT,
    "renting": DocType.LEASE,
    "business_service": DocType.MSA,
}


# ============================================================
# Lawyer Form Validation
# ============================================================

def validate_lawyer_form(form: LawyerFormInput) -> list[str]:
    """
    Validate the lawyer form and return a list of error messages.
    Returns empty list if valid.
    """
    errors: list[str] = []

    # Document type must be valid
    if form.doc_type not in [dt.value for dt in DocType]:
        errors.append(f"Invalid document type: {form.doc_type}")

    # Jurisdiction required
    if not form.jurisdiction or not form.jurisdiction.strip():
        errors.append("Jurisdiction is required")

    # Governing law required
    if not form.governing_law or not form.governing_law.strip():
        errors.append("Governing law is required")

    # Parties: minimum 2, each must have name + role + entity_type
    if len(form.parties) < 2:
        errors.append("At least 2 parties are required")
    else:
        for i, party in enumerate(form.parties):
            if not party.name.strip():
                errors.append(f"Party {i + 1}: name is required")
            if not party.role.strip():
                errors.append(f"Party {i + 1}: role is required")

    # Clauses: minimum 3, must be valid for the doc type
    if len(form.required_clauses) < 3:
        errors.append("Select at least 3 clause types")
    else:
        valid_types = CLAUSE_TYPES.get(DocType(form.doc_type), [])
        for clause in form.required_clauses:
            if clause not in valid_types:
                errors.append(
                    f"Invalid clause type '{clause}' for {form.doc_type}. "
                    f"Valid types: {', '.join(valid_types)}"
                )

    return errors


# ============================================================
# Business Owner Form Validation
# ============================================================

def validate_business_owner_form(form: BusinessOwnerFormInput) -> list[str]:
    """
    Validate the business owner form and return a list of error messages.
    Returns empty list if valid.
    """
    errors: list[str] = []

    # Jurisdiction required
    if not form.jurisdiction or not form.jurisdiction.strip():
        errors.append("Location / jurisdiction is required")

    # Both party names required
    if not form.party_self.name.strip():
        errors.append("Your name / company name is required")
    if not form.party_other.name.strip():
        errors.append("The other party's name is required")

    # Contract-specific details must be present and have financial terms
    if form.contract_intent == "hiring":
        if form.employment_details is None:
            errors.append("Employment details are required for a hiring contract")
        else:
            if not form.employment_details.job_title.strip():
                errors.append("Job title is required")
            if form.employment_details.salary_amount <= 0:
                errors.append("Salary must be greater than 0")
    elif form.contract_intent == "renting":
        if form.lease_details is None:
            errors.append("Lease details are required for a rental contract")
        else:
            if not form.lease_details.property_address.strip():
                errors.append("Property address is required")
            if form.lease_details.monthly_rent <= 0:
                errors.append("Monthly rent must be greater than 0")
    elif form.contract_intent == "business_service":
        if form.msa_details is None:
            errors.append("Service details are required for a business service contract")
        else:
            if not form.msa_details.service_description.strip():
                errors.append("Service description is required")
            if form.msa_details.payment_amount <= 0:
                errors.append("Payment amount must be greater than 0")

    return errors
