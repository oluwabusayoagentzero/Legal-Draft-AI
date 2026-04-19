"""
LegalMind — Graph Schema Models

Pydantic models representing all Neo4j node types and their properties.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from pydantic import BaseModel, Field
from uuid import uuid4


# ============================================================
# Enums
# ============================================================

class DocType(str, Enum):
    EMPLOYMENT = "Employment"
    LEASE = "Lease"
    MSA = "MSA"


class DocStatus(str, Enum):
    DRAFT = "draft"
    EXECUTED = "executed"
    TEMPLATE = "template"


class DocSource(str, Enum):
    TEMPLATE = "template"
    PLAYBOOK = "playbook"
    UPLOADED = "uploaded"
    INGESTED = "ingested"


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class EntityType(str, Enum):
    COMPANY = "company"
    INDIVIDUAL = "individual"


class RuleType(str, Enum):
    MUST_INCLUDE = "MUST_INCLUDE"
    MUST_NOT_INCLUDE = "MUST_NOT_INCLUDE"
    PREFERRED = "PREFERRED"
    NEGOTIATE = "NEGOTIATE"


class ConflictStatus(str, Enum):
    PENDING = "pending"
    RESOLVED_ACCEPTED = "resolved_accepted"
    RESOLVED_REPLACED = "resolved_replaced"
    DISMISSED = "dismissed"


class PlaybookSource(str, Enum):
    UPLOADED = "uploaded"
    SYSTEM = "system"


# ============================================================
# Node Models
# ============================================================

class Document(BaseModel):
    doc_id: str = Field(default_factory=lambda: str(uuid4()))
    type: str  # Flexible — any legal document type (Employment, Lease, MSA, NDA, etc.)
    title: str
    effective_date: date | None = None
    governing_law: str | None = None
    jurisdiction: str | None = None
    status: DocStatus = DocStatus.DRAFT
    source: DocSource = DocSource.UPLOADED
    created_at: datetime = Field(default_factory=datetime.utcnow)
    org_id: str | None = None


class Party(BaseModel):
    party_id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    role: str  # Employer, Employee, Landlord, Tenant, Provider, Client
    entity_type: EntityType
    jurisdiction: str | None = None


class Section(BaseModel):
    section_id: str = Field(default_factory=lambda: str(uuid4()))
    title: str
    number: str  # e.g. "3", "3.1"
    parent_doc_id: str


class Clause(BaseModel):
    clause_id: str = Field(default_factory=lambda: str(uuid4()))
    type: str  # Flexible string — see CLAUSE_TYPES below
    text: str
    summary: str
    risk_level: RiskLevel = RiskLevel.LOW
    section_num: str | None = None
    is_template: bool = False
    jurisdiction: str | None = None
    source_doc_id: str | None = None
    regulatory_checked: bool = False
    last_regulation_check: datetime | None = None


class LegalTerm(BaseModel):
    term: str  # e.g. "Confidential Information"
    definition: str
    scope_doc_id: str  # doc_id where defined


class Obligation(BaseModel):
    obligation_id: str = Field(default_factory=lambda: str(uuid4()))
    description: str
    deadline: str | None = None
    consequence: str | None = None


class Right(BaseModel):
    right_id: str = Field(default_factory=lambda: str(uuid4()))
    description: str
    conditions: str | None = None


class Jurisdiction(BaseModel):
    country: str
    state: str | None = None
    governing_statutes: list[str] = Field(default_factory=list)
    last_updated: datetime | None = None


class Regulation(BaseModel):
    regulation_id: str = Field(default_factory=lambda: str(uuid4()))
    title: str
    jurisdiction: str
    source_url: str | None = None
    effective_date: date | None = None
    summary: str
    full_text: str | None = None
    last_fetched: datetime = Field(default_factory=datetime.utcnow)
    affects_clause_types: list[str] = Field(default_factory=list)


class RegulationConflict(BaseModel):
    conflict_id: str = Field(default_factory=lambda: str(uuid4()))
    clause_id: str
    regulation_id: str
    severity: Severity
    conflict_description: str
    recommended_fix: str | None = None
    status: ConflictStatus = ConflictStatus.PENDING


class Playbook(BaseModel):
    playbook_id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    doc_type: str  # Flexible — any legal document type
    version: str = "1.0"
    source: PlaybookSource = PlaybookSource.SYSTEM
    jurisdiction: str | None = None


class PlaybookRule(BaseModel):
    rule_id: str = Field(default_factory=lambda: str(uuid4()))
    rule_type: RuleType
    clause_type: str
    condition: str | None = None
    description: str
    risk_flag: Severity = Severity.MEDIUM


# ============================================================
# Clause Type Vocabulary
# ============================================================

CLAUSE_TYPES = {
    DocType.EMPLOYMENT: [
        "Compensation", "Termination", "Non-Compete", "IP Assignment",
        "Probation", "Benefits", "Confidentiality", "Governing Law",
        "Dispute Resolution", "Force Majeure",
    ],
    DocType.LEASE: [
        "Rent & Payment", "Lease Duration", "Security Deposit", "Maintenance",
        "Subletting", "Break Clause", "Renewal Options", "Early Termination",
        "Insurance", "Governing Law",
    ],
    DocType.MSA: [
        "Payment Terms", "Service Scope (SOW)", "IP Ownership",
        "Indemnification", "Limitation of Liability", "Confidentiality (NDA)",
        "SLA & Penalties", "Dispute Resolution", "Force Majeure",
        "Governing Law",
    ],
}


# ============================================================
# Relationship Types (string constants for Cypher queries)
# ============================================================

class Rel:
    """Neo4j relationship type constants."""
    HAS_PARTY = "HAS_PARTY"
    HAS_SECTION = "HAS_SECTION"
    GOVERNED_BY = "GOVERNED_BY"
    SIMILAR_TO = "SIMILAR_TO"
    CONTAINS_CLAUSE = "CONTAINS_CLAUSE"
    REFERENCES = "REFERENCES"
    DEPENDS_ON = "DEPENDS_ON"
    CONFLICTS_WITH = "CONFLICTS_WITH"
    DEFINES = "DEFINES"
    OBLIGATES = "OBLIGATES"
    GRANTS_RIGHT_TO = "GRANTS_RIGHT_TO"
    BORNE_BY = "BORNE_BY"
    HELD_BY = "HELD_BY"
    CHECKED_AGAINST = "CHECKED_AGAINST"
    HAS_CONFLICT = "HAS_CONFLICT"
    REFERENCES_REGULATION = "REFERENCES_REGULATION"
    HAS_REGULATION = "HAS_REGULATION"
    APPLIES_TO = "APPLIES_TO"
    HAS_RULE = "HAS_RULE"
    TARGETS = "TARGETS"


def normalize_clause_type(clause_type: str) -> str:
    """
    Normalize a clause type string to a canonical Title Case form.

    Converts underscores/hyphens to spaces, collapses whitespace, and
    applies title case. Ensures 'payment_terms', 'payment-terms', and
    'Payment Terms' all normalize to 'Payment Terms'.
    """
    if not clause_type:
        return clause_type
    normalized = clause_type.replace("_", " ").replace("-", " ")
    normalized = " ".join(normalized.split())
    normalized = normalized.title()
    return normalized
