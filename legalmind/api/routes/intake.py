"""
LegalMind — Intake Route

POST /api/v1/validate-input
Accepts either intake form, validates, and returns a ValidatedInputPackage.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from pydantic import BaseModel

from legalmind.intake.form_models import BusinessOwnerFormInput, LawyerFormInput
from legalmind.intake.input_package import (
    ValidatedInputPackage,
    build_from_business_owner_form,
    build_from_lawyer_form,
)
from legalmind.intake.validators import (
    validate_business_owner_form,
    validate_lawyer_form,
)

router = APIRouter(prefix="/api/v1", tags=["intake"])


# ============================================================
# Request / Response Models
# ============================================================

class ValidateInputRequest(BaseModel):
    """Wrapper that carries either form type."""
    form_type: Literal["lawyer", "business_owner"]
    lawyer_form: LawyerFormInput | None = None
    business_owner_form: BusinessOwnerFormInput | None = None


class ValidateInputResponse(BaseModel):
    """Response after successful validation."""
    request_id: str
    doc_type: str
    jurisdiction: str
    template_doc_ids: list[str]
    playbook_ids: list[str]
    package: ValidatedInputPackage


class ValidationErrorResponse(BaseModel):
    """Response when validation fails."""
    errors: list[str]


# ============================================================
# Endpoint
# ============================================================

@router.post(
    "/validate-input",
    response_model=ValidateInputResponse,
    responses={422: {"model": ValidationErrorResponse}},
)
async def validate_input(request: ValidateInputRequest):
    """
    Validate an intake form and return a ValidatedInputPackage.

    This endpoint:
    1. Validates all required fields per form type
    2. Builds the canonical ValidatedInputPackage
    3. Returns it for use in subsequent /draft or /query calls

    Template and playbook file uploads are handled separately via /api/v1/ingest
    and their resulting doc_ids are passed in the form's template_doc_ids / playbook_ids.
    """

    if request.form_type == "lawyer":
        if request.lawyer_form is None:
            raise HTTPException(
                status_code=422,
                detail={"errors": ["lawyer_form is required when form_type is 'lawyer'"]},
            )
        errors = validate_lawyer_form(request.lawyer_form)
        if errors:
            raise HTTPException(status_code=422, detail={"errors": errors})

        package = build_from_lawyer_form(request.lawyer_form)

    elif request.form_type == "business_owner":
        if request.business_owner_form is None:
            raise HTTPException(
                status_code=422,
                detail={"errors": ["business_owner_form is required when form_type is 'business_owner'"]},
            )
        errors = validate_business_owner_form(request.business_owner_form)
        if errors:
            raise HTTPException(status_code=422, detail={"errors": errors})

        package = build_from_business_owner_form(request.business_owner_form)

    else:
        raise HTTPException(
            status_code=422,
            detail={"errors": [f"Invalid form_type: {request.form_type}"]},
        )

    return ValidateInputResponse(
        request_id=package.request_id,
        doc_type=package.doc_type,
        jurisdiction=package.jurisdiction,
        template_doc_ids=package.template_doc_ids,
        playbook_ids=package.playbook_ids,
        package=package,
    )
