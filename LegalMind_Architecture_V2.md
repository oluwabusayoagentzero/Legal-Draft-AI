# LegalMind — Complete Architecture & Roadmap (V2)
> AI-Powered Legal Document Intelligence: Query · Draft · Validate
> Stack: Python · FastAPI · Pydantic AI · Neo4j · PostgreSQL + pgvector · Claude · Web Search

---

## Table of Contents

1. [What Changed in V2](#1-what-changed-in-v2)
2. [The Core Mental Model](#2-the-core-mental-model)
3. [System Overview](#3-system-overview)
4. [Validated Input System](#4-validated-input-system)
5. [Legal Knowledge Graph Schema](#5-legal-knowledge-graph-schema)
6. [Ingestion Pipeline](#6-ingestion-pipeline)
7. [Agent Architecture](#7-agent-architecture)
8. [Web Search & Regulatory Intelligence Layer](#8-web-search--regulatory-intelligence-layer)
9. [Conflict Resolution Flow](#9-conflict-resolution-flow)
10. [Playbook System](#10-playbook-system)
11. [API Design](#11-api-design)
12. [Project File Structure](#12-project-file-structure)
13. [Infrastructure & DevOps](#13-infrastructure--devops)
14. [Phased Roadmap](#14-phased-roadmap)
15. [Key Technical Risks](#15-key-technical-risks)

---

## 1. What Changed in V2

The following are the three major additions to the V1 architecture:

### Addition 1 — Web Search & Regulatory Intelligence
The Draft Agent now runs a **mandatory web search pass** on every draft before output.
It queries live legal sources (government portals, law databases) for the jurisdiction
specified in the document, checks every high-risk clause against current regulations,
and flags any conflicts for the user to resolve. This runs automatically — no trigger needed.

### Addition 2 — Validated Input System (Two-Form Model)
Two distinct intake forms now exist based on user type:
- **Lawyer / Legal Team Form** — technical, clause-level, jurisdiction-specific
- **Business Owner / Non-Legal Form** — plain English, guided, step-by-step

Both forms enforce required fields and required document attachments before the
Draft Agent can run. The UI separates **uploaded documents** into two distinct
buckets: **Templates** (clause sources for drafting) and **Playbooks** (rule sets
for risk validation). These are never mixed.

### Addition 3 — Conflict Resolution UI Layer
When web search finds a regulatory conflict with a drafted clause, the system
**flags it and pauses** — it does not auto-replace. The user sees both the
original clause and the regulation side by side, with a recommended compliant
rewrite, and makes the final decision. The draft cannot be finalized while
unresolved CRITICAL conflicts exist.

---

## 2. The Core Mental Model

> **A legal document is not a document. It is a network of obligations, rights,
> definitions, and dependencies between parties, enforced by a jurisdiction —
> and that jurisdiction's laws change.**

Three pillars hold the system together:

```
┌─────────────────┐   ┌─────────────────┐   ┌─────────────────┐
│   KNOWLEDGE     │   │   REGULATORY    │   │    VALIDATED    │
│     GRAPH       │   │  INTELLIGENCE   │   │     INPUT       │
│                 │   │                 │   │                 │
│ Relationships   │   │ Live web search │   │ Structured data │
│ between clauses │ + │ for current     │ + │ from user before│
│ obligations     │   │ laws & regs     │   │ agent runs      │
│ parties & terms │   │ per jurisdiction│   │                 │
└─────────────────┘   └─────────────────┘   └─────────────────┘
         │                    │                      │
         └────────────────────┴──────────────────────┘
                              │
                    ┌─────────▼─────────┐
                    │  STRUCTURALLY     │
                    │  VALID, LEGALLY   │
                    │  CURRENT DRAFT    │
                    └───────────────────┘
```

---

## 3. System Overview

```
┌──────────────────────────────────────────────────────────────────┐
│                        USER REQUEST                               │
│                                                                   │
│  ┌─────────────────────────┐  ┌──────────────────────────────┐  │
│  │  LAWYER INTAKE FORM     │  │  BUSINESS OWNER INTAKE FORM  │  │
│  │  (Technical)            │  │  (Plain English / Guided)    │  │
│  │  + Templates bucket     │  │  + Templates bucket          │  │
│  │  + Playbooks bucket     │  │  + Playbooks bucket          │  │
│  └────────────┬────────────┘  └──────────────┬───────────────┘  │
│               └──────────────┬───────────────┘                   │
│                     INPUT VALIDATOR                               │
│               (blocks if required fields missing)                 │
└─────────────────────────┬────────────────────────────────────────┘
                          │ Validated Input Package
                          ▼
┌─────────────────────────────────────────────────────────────────┐
│                    ORCHESTRATOR AGENT                            │
│              (Pydantic AI — Router / Planner)                   │
│         Determines: Query? Draft? Playbook Check?               │
└────────────────┬─────────────────────┬──────────────────────────┘
                 │                     │
   ┌─────────────▼──────┐   ┌──────────▼──────────────────────┐
   │   QUERY AGENT      │   │         DRAFT AGENT              │
   │                    │   │                                  │
   │  semantic_search   │   │  1. get_clause_templates         │
   │  graph_traversal   │   │  2. resolve_term_definitions     │
   │  obligation_lookup │   │  3. check_clause_dependencies    │
   │  doc_comparison    │   │  4. web_search_regulations ◄─NEW │
   └──────────┬─────────┘   │  5. flag_regulatory_conflicts    │
              │             │  6. validate_cross_references    │
              │             │  7. run_playbook_check           │
              │             └──────────────┬───────────────────┘
              │                            │
              │             ┌──────────────▼───────────────────┐
              │             │     CONFLICT RESOLUTION UI        │
              │             │  (User reviews flagged clauses)   │
              │             │  CRITICAL flags block finalization │
              │             └──────────────┬───────────────────┘
              │                            │
              └──────────────┬─────────────┘
                             │
              ┌──────────────▼──────────────┐
              │       OUTPUT FORMATTER       │
              │   DOCX + Risk Report +       │
              │   Regulatory Compliance Log  │
              └─────────────────────────────┘
```

---

## 4. Validated Input System

### The Two-Form Model

Every draft request must pass through an intake form before the Orchestrator
receives anything. The form type is selected at login based on user role.
Both forms enforce **required fields** and **required documents** — the Draft
Agent cannot be invoked until validation passes.

---

### Form A — Lawyer / Legal Team Form

Designed for users who understand legal terminology and want fine-grained control.

```
┌─────────────────────────────────────────────────────────────┐
│              LAWYER INTAKE FORM                             │
├─────────────────────────────────────────────────────────────┤
│ DOCUMENT DETAILS                                            │
│  Document Type*      [ Employment ▼ | Lease ▼ | MSA ▼ ]   │
│  Jurisdiction*       [ Nigeria / UK / US / Auto-detect ▼ ] │
│  Governing Law*      [ Lagos State / CAMA / etc. ]         │
│  Effective Date*     [ Date picker ]                        │
│  Contract Duration*  [ __ months / years ]                  │
│                                                             │
│ PARTIES                                                     │
│  Party 1 Name*       [ ________________ ]                   │
│  Party 1 Role*       [ Employer / Provider / Landlord ▼ ]  │
│  Party 1 Type*       [ Company / Individual ▼ ]            │
│  Party 2 Name*       [ ________________ ]                   │
│  Party 2 Role*       [ Employee / Client / Tenant ▼ ]      │
│  Party 2 Type*       [ Company / Individual ▼ ]            │
│  + Add Party                                               │
│                                                             │
│ CLAUSE PREFERENCES                                          │
│  Required Clauses*   [ Multi-select clause type picker ]   │
│  Risk Preference*    [ Pro-Client | Balanced | Pro-Provider]│
│  Special Instructions[ Free text — any custom requirements ]│
│                                                             │
│ DOCUMENT UPLOADS                                            │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  📁 TEMPLATES                                        │   │
│  │  Drop clause templates or reference contracts here  │   │
│  │  (These are used as drafting source material)       │   │
│  │  Accepted: PDF, DOCX                                │   │
│  │  [ + Upload Template ]                              │   │
│  └─────────────────────────────────────────────────────┘   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  📋 PLAYBOOKS                                        │   │
│  │  Drop your firm's playbook or rule set here         │   │
│  │  (These are used to risk-check the draft)           │   │
│  │  Accepted: PDF, DOCX, JSON                          │   │
│  │  [ + Upload Playbook ]                              │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  [ VALIDATE & GENERATE DRAFT ▶ ]                           │
└─────────────────────────────────────────────────────────────┘
```

**Required fields that block submission:**
- Document Type, Jurisdiction, Governing Law, Effective Date
- Minimum 2 parties with name + role + type
- At least 3 clause types selected
- Risk Preference selected

**Optional but encouraged:**
- Template uploads (system falls back to graph if none provided)
- Playbook uploads (system uses default playbook if none provided)

---

### Form B — Business Owner / Non-Legal Form

Designed for non-lawyers. Plain English labels, tooltips on every field,
progressive disclosure (shows next section only after current is complete).

```
┌─────────────────────────────────────────────────────────────┐
│         BUSINESS OWNER GUIDED FORM                          │
│         Step 1 of 4                                         │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  STEP 1 — What are you creating?                           │
│                                                             │
│  I need a contract for...                                   │
│  ┌──────────┐  ┌──────────────┐  ┌──────────────────┐     │
│  │ 👤 Hiring │  │ 🏢 Renting   │  │ 🤝 Working with  │     │
│  │ someone  │  │ a space      │  │ another business │     │
│  └──────────┘  └──────────────┘  └──────────────────┘     │
│                                                             │
│  Where is this contract based? (country/state)             │
│  [ __________________ ]  ℹ️ This determines which laws apply│
│                                                             │
│  How long should the contract last?                        │
│  [ __ ] months  /  [ __ ] years  /  [ Ongoing ▼ ]         │
│                                                             │
├─────────────────────────────────────────────────────────────┤
│  STEP 2 — Who are the parties?                             │
│                                                             │
│  Your name / company name*  [ ________________ ]           │
│  Are you a company or individual?  [ Company | Person ]    │
│                                                             │
│  The other party's name*    [ ________________ ]           │
│  Are they a company or individual?  [ Company | Person ]   │
│                                                             │
├─────────────────────────────────────────────────────────────┤
│  STEP 3 — Key details                                      │
│  (Fields change based on contract type selected in Step 1) │
│                                                             │
│  FOR HIRING:                                               │
│  Job title*           [ ________________ ]                 │
│  Salary / Pay*        [ ₦ _______ ] per [ month ▼ ]       │
│  Start date*          [ Date picker ]                      │
│  Should they sign a non-compete?  [ Yes | No ]             │
│  If yes, for how long?  [ __ months ]                      │
│  Who owns work they create on the job?  [ Company | Shared]│
│                                                             │
│  FOR RENTING:                                              │
│  Property address*    [ ________________ ]                 │
│  Monthly rent*        [ ₦ _______ ]                        │
│  Security deposit*    [ ₦ _______ ]                        │
│  Can they sublet?     [ Yes | No ]                         │
│                                                             │
│  FOR WORKING WITH ANOTHER BUSINESS:                        │
│  What service is being provided?*  [ Free text ]           │
│  Payment amount*      [ ₦ _______ ] per [ milestone ▼ ]   │
│  Who owns the IP created?  [ Client | Provider | Shared ]  │
│  Is confidentiality required?  [ Yes | No ]                │
│                                                             │
├─────────────────────────────────────────────────────────────┤
│  STEP 4 — Upload documents (optional but recommended)      │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  📁 REFERENCE DOCUMENTS / TEMPLATES                 │   │
│  │  "Have a similar contract you've used before?       │   │
│  │   Upload it here — we'll use it as a starting point"│   │
│  │  [ + Upload ]                                       │   │
│  └─────────────────────────────────────────────────────┘   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  📋 COMPANY RULES / STANDARDS                       │   │
│  │  "Does your company have contract standards or      │   │
│  │   legal requirements? Upload them here"             │   │
│  │  [ + Upload ]                                       │   │
│  └─────────────────────────────────────────────────────┘   │
│                                                             │
│  [ ◀ BACK ]                    [ GENERATE MY CONTRACT ▶ ] │
└─────────────────────────────────────────────────────────────┘
```

**Required fields that block submission:**
- Contract type selection
- Jurisdiction / location
- Both party names
- At least one key financial term (salary, rent, or payment amount)

**What happens with uploaded documents:**
- Files dropped in the **Templates / Reference Documents** bucket → ingested
  as clause sources, tagged `is_template: true`, fed to Draft Agent
- Files dropped in the **Playbooks / Company Rules** bucket → parsed as
  playbook rules, loaded into PlaybookAgent for risk validation

---

### Input Validation Rules

```python
# api/validators.py

class LawyerFormValidator(BaseModel):
    doc_type: Literal["Employment", "Lease", "MSA"]
    jurisdiction: str
    governing_law: str
    effective_date: date
    duration_months: int | None
    parties: list[Party]           # min 2 required
    required_clauses: list[str]    # min 3 required
    risk_preference: Literal["pro_client", "balanced", "pro_provider"]
    special_instructions: str | None
    template_files: list[UploadFile] | None
    playbook_files: list[UploadFile] | None

    @validator("parties")
    def must_have_two_parties(cls, v):
        if len(v) < 2:
            raise ValueError("At least 2 parties are required")
        return v

    @validator("required_clauses")
    def must_have_three_clauses(cls, v):
        if len(v) < 3:
            raise ValueError("Select at least 3 clause types")
        return v


class BusinessOwnerFormValidator(BaseModel):
    contract_intent: Literal["hiring", "renting", "business_service"]
    jurisdiction: str
    duration: DurationInput
    party_self: PartySimple
    party_other: PartySimple
    contract_details: EmploymentDetails | LeaseDetails | MSADetails
    template_files: list[UploadFile] | None
    playbook_files: list[UploadFile] | None
```

---

### Validated Input Package

Once either form passes validation, it is serialized into a **Validated Input
Package** — a single structured object passed to the Orchestrator. This is
the only thing the agents ever see. They never receive raw form data.

```python
class ValidatedInputPackage(BaseModel):
    request_id: str              # UUID for this draft session
    user_type: Literal["lawyer", "business_owner"]
    doc_type: str
    jurisdiction: str
    governing_law: str
    parties: list[Party]
    clause_requirements: list[str]
    risk_preference: str
    special_instructions: str | None
    template_doc_ids: list[str]  # IDs of ingested template docs
    playbook_ids: list[str]      # IDs of loaded playbooks
    raw_form_data: dict          # preserved for audit log
```

---

## 5. Legal Knowledge Graph Schema

### Node Types

#### `Document`
```
doc_id, type, title, effective_date, governing_law,
jurisdiction, status, source (template | playbook | uploaded | ingested),
created_at, org_id
```

#### `Party`
```
party_id, name, role, entity_type, jurisdiction
```

#### `Section`
```
section_id, title, number, parent_doc_id
```

#### `Clause`
```
clause_id, type, text, summary, risk_level,
embedding (vector), section_num, is_template (bool),
jurisdiction, source_doc_id, regulatory_checked (bool),
last_regulation_check (datetime)
```

#### `LegalTerm`
```
term, definition, scope_doc_id
```

#### `Obligation`
```
obligation_id, description, deadline, consequence
```

#### `Right`
```
right_id, description, conditions
```

#### `Jurisdiction`
```
country, state, governing_statutes, last_updated
```

#### `Regulation`  ← NEW in V2
```
regulation_id, title, jurisdiction, source_url,
effective_date, summary, full_text, last_fetched (datetime),
affects_clause_types: list[str]
```

#### `RegulationConflict`  ← NEW in V2
```
conflict_id, clause_id, regulation_id, severity,
conflict_description, recommended_fix,
status (pending | resolved_accepted | resolved_replaced | dismissed)
```

#### `Playbook`
```
playbook_id, name, doc_type, version, source (uploaded | system)
```

#### `PlaybookRule`
```
rule_id, rule_type, clause_type, condition, description, risk_flag
```

---

### Relationship Types

```cypher
// Document structure
(Document)-[:HAS_PARTY]->(Party)
(Document)-[:HAS_SECTION]->(Section)
(Document)-[:GOVERNED_BY]->(Jurisdiction)
(Document)-[:SIMILAR_TO {score: float}]->(Document)

// Section / Clause hierarchy
(Section)-[:CONTAINS_CLAUSE]->(Clause)

// Clause relationships
(Clause)-[:REFERENCES]->(Clause)
(Clause)-[:DEPENDS_ON]->(Clause)
(Clause)-[:CONFLICTS_WITH]->(Clause)
(Clause)-[:DEFINES]->(LegalTerm)
(Clause)-[:OBLIGATES {deadline: str}]->(Party)
(Clause)-[:GRANTS_RIGHT_TO]->(Party)

// Regulatory layer (NEW)
(Clause)-[:CHECKED_AGAINST]->(Regulation)
(Clause)-[:HAS_CONFLICT]->(RegulationConflict)
(RegulationConflict)-[:REFERENCES_REGULATION]->(Regulation)
(Jurisdiction)-[:HAS_REGULATION]->(Regulation)

// Playbook
(Playbook)-[:APPLIES_TO]->(Document)
(Playbook)-[:HAS_RULE]->(PlaybookRule)
(PlaybookRule)-[:TARGETS]->(Clause)
```

---

## 6. Ingestion Pipeline

The ingestion pipeline handles two categories of uploads:
**Template uploads** (from the Templates bucket) and
**Playbook uploads** (from the Playbooks bucket).
These run through different paths.

```
Raw Upload
    │
    ├─── Templates bucket ──► Template Ingestion Pipeline
    │                          Parse → Extract → Graph Write
    │                          (is_template: true on all clauses)
    │
    └─── Playbooks bucket ──► Playbook Ingestion Pipeline
                               Parse → Rule Extraction → Playbook Graph Write
```

### Template Ingestion (4 Stages)

**Stage 1 — Parse & Classify**
```
PDF/DOCX → LlamaParse → structured text
→ LLM: classify doc type → Employment | Lease | MSA
→ select extraction schema
```

**Stage 2 — Hierarchical Clause Extraction**
```
→ LLM extracts per schema:
   clause_type, text, summary, risk_level,
   parties_obligated, rights_granted, defined_terms
→ Parties, governing law, jurisdiction extracted
```

**Stage 3 — Relationship Detection**
```
→ LLM finds:
   REFERENCES edges (cross-references)
   DEPENDS_ON edges (conditional logic)
   CONFLICTS_WITH edges (contradictions)
   OBLIGATES / GRANTS_RIGHT_TO edges (party bindings)
```

**Stage 4 — Graph + Vector Write**
```
→ Neo4j: all nodes and relationship edges created
→ pgvector: clause text embedded and stored
→ is_template: true on all clause nodes
```

### Playbook Ingestion (3 Stages)

**Stage 1 — Parse**
```
PDF/DOCX/JSON → text extraction
```

**Stage 2 — Rule Extraction**
```
→ LLM extracts PlaybookRule objects:
   rule_type: MUST_INCLUDE | MUST_NOT_INCLUDE | PREFERRED | NEGOTIATE
   clause_type: what clause it targets
   condition: jurisdiction or context condition
   description: the actual rule
   risk_flag: LOW | MEDIUM | HIGH | CRITICAL
```

**Stage 3 — Playbook Graph Write**
```
→ Neo4j: Playbook node + PlaybookRule nodes created
→ Linked to relevant DocumentType and Jurisdiction nodes
→ playbook_id returned and stored in ValidatedInputPackage
```

---

## 7. Agent Architecture

### Shared Dependencies

```python
# agents/dependencies.py
@dataclass
class LegalMindDeps:
    neo4j_driver: AsyncDriver
    pg_pool: Pool
    anthropic_client: AsyncAnthropic
    http_client: AsyncClient          # for web search calls
    input_package: ValidatedInputPackage
    session_id: str
```

---

### Agent 1: Orchestrator

```python
orchestrator_agent = Agent(
    model="claude-sonnet-4-20250514",
    deps_type=LegalMindDeps,
    output_type=OrchestratorDecision,
    system_prompt="""
    You are the LegalMind orchestrator. You receive a ValidatedInputPackage
    that has already passed form validation. Your job is to:
    1. Determine the primary intent: query | draft | playbook_check
    2. Extract jurisdiction and doc_type for downstream agents
    3. Confirm template_doc_ids and playbook_ids to use
    4. Pass a clean, structured routing decision to the correct agent
    """
)
```

---

### Agent 2: Query Agent

**Tools:**
```python
@query_agent.tool
async def semantic_clause_search(ctx, query, clause_type=None, top_k=5)
# Vector similarity search over clause embeddings

@query_agent.tool
async def graph_traverse_references(ctx, clause_id, depth=3)
# Follow REFERENCES + DEPENDS_ON edges recursively

@query_agent.tool
async def find_party_obligations(ctx, party_name, doc_id=None)
# All obligations and rights for a named party

@query_agent.tool
async def get_clauses_by_type(ctx, clause_type, doc_type=None, risk_level=None)
# Retrieve all clauses of a given type from graph

@query_agent.tool
async def compare_documents(ctx, doc_id_a, doc_id_b, clause_types=None)
# Side-by-side clause comparison between two documents
```

---

### Agent 3: Draft Agent (Updated in V2)

The Draft Agent now runs **7 sequential steps**, with web search integrated as
Step 4. The pipeline is linear — each step must complete before the next begins.
Steps 4 and 5 (web search + conflict flagging) are mandatory and cannot be skipped.

```
Draft Agent Execution Pipeline
─────────────────────────────
Step 1  get_clause_templates
        ↓
Step 2  resolve_term_definitions
        ↓
Step 3  check_clause_dependencies
        ↓
Step 4  web_search_regulations        ← MANDATORY, auto-runs
        ↓
Step 5  flag_regulatory_conflicts     ← MANDATORY, outputs ConflictReport
        ↓
Step 6  validate_cross_references
        ↓
Step 7  run_playbook_check
        ↓
        OUTPUT (draft + conflict flags + playbook report)
```

**Draft Agent Tools:**

```python
@draft_agent.tool
async def get_clause_templates(
    ctx: RunContext[LegalMindDeps],
    clause_type: str,
    doc_type: str,
    jurisdiction: str,
    risk_preference: str = "balanced"
) -> list[ClauseTemplate]:
    """
    Retrieves clause templates from the graph in priority order:
    1. Uploaded template docs (from Templates bucket, this session)
    2. Org's own promoted templates (is_template: true, same jurisdiction)
    3. Org's previously ingested real docs (vector similarity)
    4. Seed/CUAD templates (fallback library)
    5. LLM composition (last resort — triggers mandatory playbook check)
    """


@draft_agent.tool
async def resolve_term_definitions(
    ctx: RunContext[LegalMindDeps],
    terms: list[str],
    doc_type: str
) -> dict[str, str]:
    """
    Pulls canonical definitions from the graph for all legal terms
    to ensure consistency across the entire draft.
    """


@draft_agent.tool
async def check_clause_dependencies(
    ctx: RunContext[LegalMindDeps],
    selected_clause_ids: list[str]
) -> DependencyCheckResult:
    """
    Traverses DEPENDS_ON edges to find any missing dependency clauses.
    Returns list of required clauses not yet in the draft.
    """


@draft_agent.tool
async def web_search_regulations(
    ctx: RunContext[LegalMindDeps],
    clause_types: list[str],
    jurisdiction: str,
    governing_law: str
) -> list[RegulationResult]:
    """
    MANDATORY — runs automatically on every draft.

    For each clause type in the draft, searches:
    - Nigeria: labour.gov.ng, cac.gov.ng, firs.gov.ng, CBN portal
    - UK: legislation.gov.uk, gov.uk/employment-tribunals
    - US: dol.gov, law.cornell.edu, irs.gov
    - Any jurisdiction: searches "{clause_type} law {jurisdiction} {current_year}"

    Returns: list of current regulations relevant to each clause type,
    with source URL, effective date, and summary.
    All results cached in Neo4j as Regulation nodes (TTL: 7 days).
    """


@draft_agent.tool
async def flag_regulatory_conflicts(
    ctx: RunContext[LegalMindDeps],
    draft_clauses: list[DraftClause],
    regulations: list[RegulationResult]
) -> ConflictReport:
    """
    MANDATORY — runs immediately after web_search_regulations.

    Compares each draft clause against retrieved regulations.
    For each conflict found:
    - Records the clause text
    - Records the regulation that conflicts
    - Assigns severity: CRITICAL | HIGH | MEDIUM | LOW
    - Generates a recommended compliant rewrite
    - Stores as RegulationConflict node in graph

    ConflictReport is passed to the frontend for user resolution.
    CRITICAL conflicts block draft finalization until resolved.
    """


@draft_agent.tool
async def validate_cross_references(
    ctx: RunContext[LegalMindDeps],
    draft_sections: dict[str, str]
) -> ValidationResult:
    """
    Scans draft for all "Section X" / "Clause Y" references.
    Verifies each resolves to a real section in the draft.
    Returns broken references with suggested fixes.
    """


@draft_agent.tool
async def run_playbook_check(
    ctx: RunContext[LegalMindDeps],
    draft_clauses: list[DraftClause],
    doc_type: str,
    jurisdiction: str,
    playbook_ids: list[str]
) -> PlaybookReport:
    """
    Checks all draft clauses against:
    1. Uploaded playbooks (from Playbooks bucket, this session)
    2. Default system playbook for this doc_type (fallback)
    Returns risk flags, missing required clauses, recommendations.
    """
```

---

### Agent 4: Playbook Agent

```python
playbook_agent = Agent(
    model="claude-sonnet-4-20250514",
    deps_type=LegalMindDeps,
    output_type=PlaybookReport,
    system_prompt="""
    You are a legal risk analyst. Given an uploaded document:
    1. Classify document type
    2. Extract all clauses
    3. Compare against the uploaded playbook (if provided) or 
       the default system playbook for this doc type
    4. Generate a risk report: CRITICAL | HIGH | MEDIUM | LOW per finding
    5. Be specific — cite clause text and regulation when flagging
    """
)
```

---

## 8. Web Search & Regulatory Intelligence Layer

### How It Works

The web search layer is not a generic search — it is a **jurisdiction-scoped,
clause-type-targeted regulatory query system**. For each clause type in the draft,
it constructs specific queries aimed at official government and legal sources.

### Query Construction Logic

```python
# agents/tools/web_search.py

REGULATORY_SOURCES = {
    "Nigeria": {
        "Employment": [
            "site:labour.gov.ng",
            "site:ilo.org Nigeria",
            "Nigerian Labour Act amendment {year}",
        ],
        "Lease": [
            "site:lands.gov.ng",
            "Lagos Tenancy Law {year}",
            "Nigeria Land Use Act amendment",
        ],
        "MSA": [
            "site:cac.gov.ng",
            "site:firs.gov.ng",
            "Nigeria Companies and Allied Matters Act {year}",
            "CBN regulations service agreements {year}",
        ],
    },
    "UK": {
        "Employment": [
            "site:legislation.gov.uk Employment Rights Act",
            "site:gov.uk/employment-tribunals",
            "UK minimum wage {year} site:gov.uk",
        ],
        "Lease": [
            "site:legislation.gov.uk Landlord Tenant Act",
            "UK commercial lease regulations {year}",
        ],
        "MSA": [
            "site:legislation.gov.uk",
            "UK contract law updates {year}",
        ],
    },
    "US": {
        "Employment": [
            "site:dol.gov",
            "site:eeoc.gov",
            "US employment law changes {year}",
        ],
        "Lease": [
            "site:hud.gov",
            "commercial lease regulations {state} {year}",
        ],
        "MSA": [
            "site:law.cornell.edu UCC",
            "US contract law MSA {year}",
        ],
    },
}


async def build_regulatory_queries(
    clause_types: list[str],
    jurisdiction: str,
    doc_type: str,
    year: int
) -> list[str]:
    """
    Builds specific regulatory search queries per clause type.
    Example output for Non-Compete + Nigeria + Employment:
    → "Nigerian Labour Act non-compete enforceability 2025"
    → "site:labour.gov.ng non-compete clause"
    → "Nigeria non-compete agreement court ruling 2024 2025"
    """
```

### Caching Strategy

Web search results are expensive and regulations don't change daily.
All fetched regulations are stored as `Regulation` nodes in Neo4j with a
7-day TTL. Before making any live web search call, the system checks the
graph for a cached regulation matching the same jurisdiction + clause type
fetched within the last 7 days.

```python
async def get_or_fetch_regulation(
    clause_type: str,
    jurisdiction: str,
    neo4j_driver: AsyncDriver,
    http_client: AsyncClient
) -> RegulationResult:
    # 1. Check Neo4j cache
    cached = await neo4j_driver.session().run(
        """
        MATCH (r:Regulation)
        WHERE r.jurisdiction = $jurisdiction
        AND $clause_type IN r.affects_clause_types
        AND r.last_fetched > datetime() - duration('P7D')
        RETURN r ORDER BY r.last_fetched DESC LIMIT 1
        """,
        jurisdiction=jurisdiction, clause_type=clause_type
    )

    if cached:
        return RegulationResult.from_node(cached)

    # 2. Cache miss — run live web search
    result = await live_web_search(clause_type, jurisdiction)

    # 3. Store in graph for future use
    await store_regulation_node(result, neo4j_driver)

    return result
```

---

## 9. Conflict Resolution Flow

When `flag_regulatory_conflicts` finds a conflict, the draft is **paused**.
The frontend receives a `ConflictReport` alongside the draft-in-progress.
The user must resolve all CRITICAL conflicts before the draft can be finalized.

### Conflict Severity Levels

| Severity | Meaning | Blocks Finalization? |
|---|---|---|
| CRITICAL | Clause directly violates current law | ✅ Yes |
| HIGH | Clause is legally risky or unenforceable | ❌ No (but flagged prominently) |
| MEDIUM | Clause deviates from current best practice | ❌ No |
| LOW | Minor regulatory note or recent guideline | ❌ No |

### Conflict Resolution UI State

For each conflict, the user sees a three-panel view:

```
┌──────────────────────────────────────────────────────────────────┐
│  ⚠️  REGULATORY CONFLICT DETECTED                  [CRITICAL]    │
├──────────────────────────────────────────────────────────────────┤
│                                                                   │
│  CLAUSE 7 — Non-Compete                                          │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ ORIGINAL DRAFT                                           │    │
│  │ "Employee agrees not to engage in any competing         │    │
│  │  business activity for a period of 3 years following    │    │
│  │  termination within Nigeria..."                         │    │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                   │
│  CONFLICTING REGULATION                                          │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ Nigerian Labour Act (2004, amended 2023), Section 11    │    │
│  │ Non-compete clauses exceeding 12 months are generally   │    │
│  │ unenforceable under Nigerian law unless the employer    │    │
│  │ demonstrates compelling legitimate business interest.   │    │
│  │ Source: labour.gov.ng  ↗                               │    │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                   │
│  RECOMMENDED FIX                                                 │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ "Employee agrees not to engage in any directly          │    │
│  │  competing business activity for a period of 12 months  │    │
│  │  following termination within Nigeria, limited to       │    │
│  │  [specific role/sector]..."                             │    │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                   │
│  [ ✅ USE RECOMMENDED FIX ]  [ ✏️ EDIT MANUALLY ]  [ ℹ️ INFO ] │
└──────────────────────────────────────────────────────────────────┘
```

### Resolution Options and What They Trigger

```python
class ConflictResolution(Enum):
    ACCEPT_RECOMMENDED = "accept_recommended"
    # → Replaces original clause with recommended_fix text
    # → Updates clause node in graph
    # → Marks RegulationConflict.status = "resolved_replaced"

    EDIT_MANUALLY = "edit_manually"
    # → Opens inline editor on the clause
    # → Re-runs flag_regulatory_conflicts on the edited text only
    # → User must confirm the edited version passes or accept remaining risk

    DISMISS = "dismiss"
    # → Only available for HIGH / MEDIUM / LOW
    # → CRITICAL conflicts cannot be dismissed
    # → Marks RegulationConflict.status = "dismissed"
    # → Adds a disclaimer note to the final document
```

---

## 10. Playbook System

### Playbook Sources (Updated in V2)

Playbooks now come from two sources, checked in order:

```
1. Uploaded playbooks (from Playbooks bucket in intake form)
   → Parsed during ingestion, stored as PlaybookRule nodes
   → These take priority over system defaults

2. System default playbooks (pre-loaded per doc_type)
   → Used when no playbook is uploaded
   → Maintained by LegalMind team
   → Versioned and updated as laws change
```

### Default Playbook Rules (Sample)

```json
// playbooks/employment_nigeria.json
{
  "playbook_id": "emp-ng-v2",
  "name": "Nigerian Employment Standard",
  "doc_type": "Employment",
  "jurisdiction": "Nigeria",
  "rules": [
    {
      "rule_id": "emp-ng-001",
      "rule_type": "MUST_INCLUDE",
      "clause_type": "Termination",
      "description": "All employment contracts must include termination notice periods per Nigerian Labour Act",
      "risk_flag": "CRITICAL"
    },
    {
      "rule_id": "emp-ng-002",
      "rule_type": "MUST_NOT_INCLUDE",
      "clause_type": "Waiver of Statutory Rights",
      "description": "Employees cannot waive rights granted by Nigerian Labour Act",
      "risk_flag": "CRITICAL"
    },
    {
      "rule_id": "emp-ng-003",
      "rule_type": "NEGOTIATE",
      "clause_type": "Non-Compete",
      "condition": "duration > 12 months",
      "description": "Non-compete beyond 12 months is legally risky in Nigeria",
      "risk_flag": "HIGH"
    }
  ]
}
```

---

## 11. API Design

### Endpoints

```
POST   /api/v1/validate-input
  Body:  LawyerForm | BusinessOwnerForm (multipart — includes file uploads)
  Logic: Validates form, ingests template and playbook uploads,
         returns ValidatedInputPackage
  Response: { request_id, template_doc_ids, playbook_ids, validation_errors? }

POST   /api/v1/draft
  Body:  { request_id: str }  (references ValidatedInputPackage)
  Response: SSE stream →
    { type: "progress", step: "get_clause_templates", status: "running" }
    { type: "progress", step: "web_search_regulations", status: "running" }
    { type: "conflicts", data: ConflictReport }       ← pauses for user input
    { type: "progress", step: "run_playbook_check", status: "running" }
    { type: "draft_complete", data: DraftDocument }

POST   /api/v1/draft/resolve-conflict
  Body:  { conflict_id, resolution: "accept_recommended"|"edit_manually"|"dismiss", edited_text? }
  Response: { updated_clause, remaining_conflicts, can_finalize: bool }

POST   /api/v1/draft/finalize
  Body:  { request_id }
  Response: { docx_url, pdf_url, risk_report_url, regulatory_compliance_log_url }

POST   /api/v1/ingest
  Body:  multipart/form-data (file, source_type: "template"|"playbook")
  Response: { doc_id, clauses_extracted, type, status }

POST   /api/v1/query
  Body:  { message, doc_id?, session_id }
  Response: SSE stream → text chunks

POST   /api/v1/playbook/check
  Body:  multipart/form-data (file, playbook_id?)
  Response: PlaybookReport JSON

GET    /api/v1/regulations/{jurisdiction}/{clause_type}
  Response: Latest cached regulation for this combination

GET    /api/v1/documents
GET    /api/v1/documents/{doc_id}
GET    /api/v1/documents/{doc_id}/graph
```

---

## 12. Project File Structure

```
legalmind/
│
├── intake/
│   ├── __init__.py
│   ├── validators.py           # LawyerFormValidator, BusinessOwnerFormValidator
│   ├── form_models.py          # Pydantic models for both form types
│   └── input_package.py        # ValidatedInputPackage builder
│
├── ingestion/
│   ├── __init__.py
│   ├── parser.py               # LlamaParse wrapper, doc classification
│   ├── extractor.py            # LLM clause + entity extraction
│   ├── relationship.py         # Cross-reference + dependency detection
│   ├── playbook_parser.py      # Playbook rule extraction  ← NEW
│   ├── graph_writer.py         # Neo4j write operations
│   └── schemas/
│       ├── employment.py
│       ├── lease.py
│       └── msa.py
│
├── graph/
│   ├── __init__.py
│   ├── schema.py               # All node/relationship dataclasses
│   ├── queries.py              # Cypher query templates
│   ├── vector_index.py         # pgvector search
│   └── migrations/
│       ├── 001_init_schema.cypher
│       └── 002_add_regulation_nodes.cypher   ← NEW
│
├── agents/
│   ├── __init__.py
│   ├── orchestrator.py
│   ├── query_agent.py
│   ├── draft_agent.py
│   ├── playbook_agent.py
│   ├── dependencies.py
│   └── tools/
│       ├── graph_tools.py      # All Neo4j-backed tools
│       ├── vector_tools.py     # pgvector search tools
│       ├── web_search.py       # Regulatory web search tools  ← NEW
│       └── conflict_tools.py   # Conflict detection + flagging  ← NEW
│
├── regulations/
│   ├── __init__.py
│   ├── cache.py                # Regulation node TTL cache logic
│   ├── sources.py              # REGULATORY_SOURCES query templates
│   └── conflict_resolver.py    # ConflictReport builder
│
├── playbooks/
│   ├── employment_nigeria.json
│   ├── employment_uk.json
│   ├── employment_us.json
│   ├── lease_nigeria.json
│   ├── lease_uk.json
│   ├── lease_us.json
│   ├── msa_nigeria.json
│   ├── msa_uk.json
│   └── msa_us.json
│
├── api/
│   ├── __init__.py
│   ├── main.py
│   ├── middleware.py
│   ├── routes/
│   │   ├── intake.py           # POST /validate-input  ← NEW
│   │   ├── ingest.py
│   │   ├── query.py
│   │   ├── draft.py            # Includes /resolve-conflict + /finalize
│   │   └── playbook.py
│   └── models.py
│
├── output/
│   ├── __init__.py
│   ├── formatter.py            # DOCX / PDF formatter
│   └── compliance_log.py       # Regulatory compliance log generator  ← NEW
│
├── evals/
│   ├── extraction_eval.py
│   ├── draft_eval.py
│   └── regulation_fetch_eval.py  ← NEW
│
├── tests/
│   ├── test_intake.py
│   ├── test_ingestion.py
│   ├── test_agents.py
│   ├── test_web_search.py
│   ├── test_conflict_resolution.py
│   └── test_api.py
│
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
├── .env.example
└── README.md
```

---

## 13. Infrastructure & DevOps

### Docker Compose Stack

```yaml
services:
  api:
    build: .
    ports: ["8000:8000"]
    environment:
      - NEO4J_URI=bolt://neo4j:7687
      - DATABASE_URL=postgresql://postgres:5432/legalmind
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
      - LLAMAPARSE_API_KEY=${LLAMAPARSE_API_KEY}
      - BRAVE_SEARCH_API_KEY=${BRAVE_SEARCH_API_KEY}
    depends_on: [neo4j, postgres]

  neo4j:
    image: neo4j:5.26-community
    ports: ["7474:7474", "7687:7687"]
    volumes: ["neo4j_data:/data"]
    environment:
      - NEO4J_AUTH=neo4j/legalmind_secret
      - NEO4J_PLUGINS=["apoc"]

  postgres:
    image: pgvector/pgvector:pg16
    ports: ["5432:5432"]
    volumes: ["pg_data:/var/lib/postgresql/data"]
    environment:
      - POSTGRES_DB=legalmind
      - POSTGRES_PASSWORD=legalmind_secret

volumes:
  neo4j_data:
  pg_data:
```

### Environment Variables

```bash
ANTHROPIC_API_KEY=sk-ant-...
LLAMAPARSE_API_KEY=llx-...
BRAVE_SEARCH_API_KEY=BSA-...      # Used for regulatory web search

NEO4J_URI=bolt://localhost:7687
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=legalmind_secret

DATABASE_URL=postgresql://postgres:legalmind_secret@localhost:5432/legalmind

REGULATION_CACHE_TTL_DAYS=7       # How long to cache regulation nodes
MAX_UPLOAD_SIZE_MB=50
LOG_LEVEL=INFO
```

---

## 14. Phased Roadmap

### Phase 1 — Foundation (Week 1)
- [ ] Docker Compose (Neo4j 5.x + pgvector + FastAPI)
- [ ] Neo4j schema: all node types including Regulation + RegulationConflict
- [ ] pgvector table initialized
- [ ] FastAPI skeleton + SSE test endpoint
- [ ] Pydantic AI dependency injection wired up

**Exit Criteria:** All services healthy. Neo4j browser shows full V2 schema.

---

### Phase 2 — Validated Input System (Week 2)
- [ ] LawyerFormValidator + BusinessOwnerFormValidator (Pydantic)
- [ ] ValidatedInputPackage builder
- [ ] Templates vs Playbooks upload bucket separation in API
- [ ] POST `/api/v1/validate-input` endpoint
- [ ] Form field error responses (per-field validation messages)
- [ ] Ingestion triggered automatically on template + playbook uploads

**Exit Criteria:** Lawyer form and business owner form both validate correctly,
block on missing required fields, and return a clean ValidatedInputPackage.

---

### Phase 3 — Ingestion Pipeline (Weeks 3–4)
- [ ] LlamaParse integration
- [ ] Clause extractor for Employment, Lease, MSA
- [ ] Relationship detector
- [ ] Playbook parser (rule extraction from uploaded playbooks)
- [ ] Graph writer (templates + playbooks)
- [ ] CUAD dataset seed loader
- [ ] Extraction eval harness (>85% accuracy target)

**Exit Criteria:** 30 contracts ingested. Playbook upload parsed into correct
PlaybookRule nodes. Extraction accuracy >85%.

---

### Phase 4 — Query Agent (Week 5)
- [ ] All 5 Query Agent tools
- [ ] Hybrid retrieval (vector + graph traversal)
- [ ] SSE streaming `/api/v1/query`
- [ ] Session memory per `session_id`
- [ ] Query eval: 20 gold-standard Q&A pairs

**Exit Criteria:** Clause Q&A with full cross-reference resolution in <5s.

---

### Phase 5 — Web Search & Regulatory Layer (Week 6)
- [ ] `web_search_regulations` tool (Brave Search API integration)
- [ ] REGULATORY_SOURCES query templates (Nigeria + UK + US)
- [ ] Regulation node caching in Neo4j (7-day TTL)
- [ ] `flag_regulatory_conflicts` tool + ConflictReport builder
- [ ] Conflict Resolution UI state (API side: POST `/resolve-conflict`)
- [ ] CRITICAL conflict blocks finalization logic
- [ ] Regulatory compliance log output

**Exit Criteria:** Draft an Employment contract → system fetches live Nigerian
Labour Act data, flags 3-year non-compete as CRITICAL, generates recommended fix.

---

### Phase 6 — Draft Agent (Weeks 7–8)
- [ ] All 7 Draft Agent tools wired up in sequence
- [ ] Template priority hierarchy (uploaded → org → CUAD → LLM)
- [ ] Clause dependency resolver
- [ ] Cross-reference validator
- [ ] DOCX output formatter
- [ ] POST `/api/v1/draft` + `/api/v1/draft/finalize` endpoints
- [ ] Draft eval: structural validity, term consistency, cross-ref integrity

**Exit Criteria:** Full draft MSA generated with web-search-validated clauses,
conflict flags surfaced, DOCX downloadable.

---

### Phase 7 — Playbook Agent (Week 9)
- [ ] Playbook Agent tools
- [ ] Uploaded playbook priority over system defaults
- [ ] Default playbooks for all 9 combinations (3 doc types × 3 jurisdictions)
- [ ] POST `/api/v1/playbook/check` endpoint
- [ ] PlaybookReport merged into final draft output

**Exit Criteria:** Upload a lease with no break clause → CRITICAL playbook flag returned.

---

### Phase 8 — Polish & Production (Week 10–11)
- [ ] Auth (JWT)
- [ ] Multi-tenant isolation (org_id on all nodes)
- [ ] Rate limiting + upload size guards
- [ ] Structured logging + Sentry
- [ ] Graph visualization endpoint
- [ ] Load testing (Locust) — target: P95 query <3s, P95 draft <20s
- [ ] API documentation

---

### Roadmap Summary

```
Week 1      │██████│ Foundation
Week 2      │██████│ Validated Input System
Weeks 3–4   │██████│ Ingestion Pipeline
Week 5      │██████│ Query Agent
Week 6      │██████│ Web Search + Regulatory Layer
Weeks 7–8   │██████│ Draft Agent (full 7-step pipeline)
Week 9      │██████│ Playbook Agent
Weeks 10–11 │██████│ Polish + Production
```

---

## 15. Key Technical Risks

### Risk 1: Extraction Quality (HIGH)
**Problem:** Misclassified clause types pollute the graph.
**Mitigation:** Extraction eval harness in Phase 3. CUAD gold standard. >85% accuracy gate before production.

### Risk 2: Regulatory Web Search Reliability (HIGH)
**Problem:** Government websites change structure, go down, or return outdated pages.
**Mitigation:** Multiple query strategies per clause type. 7-day cache means one bad fetch
doesn't break everything. Fallback: surface "regulation data unavailable" warning
in ConflictReport rather than failing silently.

### Risk 3: Conflict Resolution UX Fatigue (MEDIUM)
**Problem:** If every draft surfaces 10+ conflict flags, users ignore them (alert fatigue).
**Mitigation:** Only CRITICAL flags block finalization. HIGH/MEDIUM/LOW are collapsible.
Batch similar conflicts ("3 clauses affected by the same regulation") into one flag.

### Risk 4: Cold Start — Empty Template Graph (MEDIUM)
**Problem:** Day 1, no templates in graph.
**Mitigation:** CUAD seed dataset loaded during setup. System defaults work immediately.
Template quality improves as org ingests their own contracts.

### Risk 5: LLM Hallucination in Regulatory Fixes (HIGH)
**Problem:** The "recommended fix" generated for a conflict flag could itself be non-compliant.
**Mitigation:** Recommended fix is always shown to user — never auto-applied.
Source URL of the regulation is always surfaced. User makes the final call.

---

*LegalMind V2 — Query the graph. Search the law. Draft with confidence.*
