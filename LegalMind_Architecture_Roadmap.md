# LegalMind — Complete Architecture & Roadmap
> AI-Powered Legal Document Intelligence: Query · Draft · Validate
> Stack: Python · FastAPI · Pydantic AI · Neo4j · PostgreSQL + pgvector · Claude

---

## Table of Contents

1. [The Problem](#1-the-problem)
2. [The Core Mental Model](#2-the-core-mental-model)
3. [Why We Use a Knowledge Graph](#3-why-we-use-a-knowledge-graph)
4. [System Overview](#4-system-overview)
5. [Legal Knowledge Graph Schema](#5-legal-knowledge-graph-schema)
6. [Ingestion Pipeline](#6-ingestion-pipeline)
7. [Agent Architecture](#7-agent-architecture)
8. [Playbook System](#8-playbook-system)
9. [API Design](#9-api-design)
10. [Project File Structure](#10-project-file-structure)
11. [Infrastructure & DevOps](#11-infrastructure--devops)
12. [Phased Roadmap](#12-phased-roadmap)
13. [Key Technical Risks](#13-key-technical-risks)
14. [Competitive Positioning](#14-competitive-positioning)

---

## 1. The Problem

### Why Traditional RAG Fails Legal Documents

Traditional RAG (Retrieval-Augmented Generation) treats legal documents as flat bags of text chunks. It retrieves semantically similar chunks and hands them to an LLM to synthesize an answer. This breaks down in the legal domain for three fundamental reasons:

**1. Clauses are interconnected, not independent**
A termination clause may reference a penalty clause, which references a force majeure clause, which references the governing law section. Semantic search retrieves the termination clause but misses the entire dependency chain that gives it meaning.

**2. Meaning lives in relationships, not proximity**
"Subject to Section 12.4" cannot be resolved by a vector search. The reference must be *traversed*, not *matched*.

**3. Drafting requires structural coherence**
Generating a new legal document from text chunks produces inconsistent defined terms, broken cross-references, and clause conflicts. A correct draft must emerge from a structured understanding of what each clause does and who it binds.

### Target Document Types (MVP)
- **Employment Contracts** — Compensation, Non-Compete, IP Assignment, Termination, Benefits
- **Lease / Real Estate Agreements** — Rent, Duration, Deposit, Maintenance, Subletting, Break Clause
- **Service Agreements / MSAs** — SOW, Payment Terms, IP Ownership, Indemnity, SLA, Confidentiality

---

## 2. The Core Mental Model

> **A legal document is not a document. It is a network of obligations, rights, definitions, and dependencies between parties, enforced by a jurisdiction.**

Every clause is a **node**. Every cross-reference, obligation, and party relationship is an **edge**. The LLM never drafts from scratch — it always **traverses the graph first**, then composes.

This single principle separates LegalMind from every RAG-over-PDF product on the market.

---

## 3. Why We Use a Knowledge Graph

| Capability | Traditional RAG | LegalMind (KG + RAG) |
|---|---|---|
| Find a clause by meaning | ✅ Vector similarity | ✅ Vector similarity |
| Resolve cross-references | ❌ Not possible | ✅ Graph traversal |
| Understand who is obligated | ❌ Implicit in text | ✅ Explicit edge: OBLIGATES → Party |
| Detect clause conflicts | ❌ Not possible | ✅ CONFLICTS_WITH edge |
| Draft structurally valid docs | ❌ Produces hallucinated structure | ✅ Graph-guided composition |
| Validate defined terms | ❌ Not possible | ✅ DEFINES edges + term resolution |
| Risk-flag against a playbook | ❌ Not possible | ✅ Playbook rule engine on graph |

---

## 4. System Overview

```
┌─────────────────────────────────────────────────────────────┐
│                        USER REQUEST                          │
│     "Draft an MSA for a SaaS company in Lagos, Nigeria"     │
└────────────────────────────┬────────────────────────────────┘
                             │
┌────────────────────────────▼────────────────────────────────┐
│                   ORCHESTRATOR AGENT                         │
│              (Pydantic AI — Router / Planner)                │
│         Determines: Query? Draft? Playbook Check?            │
└──────────────────┬─────────────────────┬────────────────────┘
                   │                     │
   ┌───────────────▼───┐     ┌───────────▼──────────────┐
   │   QUERY AGENT     │     │      DRAFT AGENT          │
   │  (Retrieval +     │     │  (Composer + Validator)   │
   │   Analysis)       │     │                           │
   └──┬──────────┬─────┘     └───────────┬──────────────┘
      │          │                       │
      ▼          ▼                       ▼
   Neo4j      pgVector         PLAYBOOK AGENT
   Graph      (Semantic)       (Risk Checker)
   (Cypher    Search           Rule Engine
   Traversal)
      │          │                       │
      └──────────┴───────────────────────┘
                             │
              ┌──────────────▼──────────────┐
              │       OUTPUT FORMATTER       │
              │   Structured DOCX / JSON     │
              │   + Risk Report              │
              └─────────────────────────────┘
```

### The Three Use Case Flows

**Flow A — Query & Analysis**
```
User Question → Orchestrator → Query Agent
  → semantic_clause_search (pgvector)
  → graph_traverse_references (Neo4j Cypher)
  → find_party_obligations
  → Synthesized Answer (streamed via SSE)
```

**Flow B — Document Drafting**
```
Draft Request → Orchestrator → Draft Agent
  → get_clause_templates (graph retrieval by type + jurisdiction)
  → resolve_term_definitions
  → check_clause_dependencies
  → validate_cross_references
  → run_playbook_check
  → Structured Document (DOCX output)
```

**Flow C — Playbook / Risk Check**
```
Upload Document → Orchestrator → Playbook Agent
  → classify_document_type
  → extract_clauses_from_upload
  → compare_against_playbook_rules
  → Risk Report with flagged clauses
```

---

## 5. Legal Knowledge Graph Schema

### Node Types

#### `Document`
```
Properties:
  doc_id          : str (UUID)
  type            : str  # "Employment" | "Lease" | "MSA"
  title           : str
  effective_date  : date
  governing_law   : str
  jurisdiction    : str
  status          : str  # "draft" | "executed" | "template"
  created_at      : datetime
```

#### `Party`
```
Properties:
  party_id    : str (UUID)
  name        : str
  role        : str  # "Employer" | "Employee" | "Landlord" | "Tenant" | "Provider" | "Client"
  entity_type : str  # "company" | "individual"
```

#### `Section`
```
Properties:
  section_id  : str
  title       : str
  number      : str  # e.g. "3", "3.1"
  parent_doc  : str  # doc_id
```

#### `Clause`
```
Properties:
  clause_id   : str (UUID)
  type        : str  # see Clause Types below
  text        : str  # full clause text
  summary     : str  # LLM-generated one-liner
  risk_level  : str  # "low" | "medium" | "high"
  embedding   : list[float]  # pgvector stored here
  section_num : str
  is_template : bool
```

**Clause Types by Document:**

| Employment | Lease / Real Estate | MSA / Service Agreement |
|---|---|---|
| Compensation | Rent & Payment | Payment Terms |
| Termination | Lease Duration | Service Scope (SOW) |
| Non-Compete | Security Deposit | IP Ownership |
| IP Assignment | Maintenance | Indemnification |
| Probation | Subletting | Limitation of Liability |
| Benefits | Break Clause | Confidentiality (NDA) |
| Confidentiality | Renewal Options | SLA & Penalties |
| Governing Law | Early Termination | Dispute Resolution |
| Dispute Resolution | Insurance | Force Majeure |
| Force Majeure | Governing Law | Governing Law |

#### `LegalTerm`
```
Properties:
  term        : str  # e.g. "Confidential Information"
  definition  : str
  scope_doc   : str  # doc_id where defined
```

#### `Obligation`
```
Properties:
  obligation_id : str
  description   : str
  deadline      : str  # optional
  consequence   : str  # what happens if breached
```

#### `Right`
```
Properties:
  right_id    : str
  description : str
  conditions  : str  # when the right can be exercised
```

#### `Jurisdiction`
```
Properties:
  country             : str
  state               : str
  governing_statutes  : list[str]
```

#### `Playbook`
```
Properties:
  playbook_id : str
  name        : str
  doc_type    : str  # "Employment" | "Lease" | "MSA"
  version     : str
```

#### `PlaybookRule`
```
Properties:
  rule_id     : str
  rule_type   : str  # "MUST_INCLUDE" | "MUST_NOT_INCLUDE" | "PREFERRED" | "NEGOTIATE"
  clause_type : str  # which clause type this targets
  condition   : str  # e.g. "if jurisdiction == Nigeria"
  description : str  # the actual rule
  risk_flag   : str  # "LOW" | "MEDIUM" | "HIGH"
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

// Clause relationships (the core of the graph)
(Clause)-[:REFERENCES]->(Clause)          // "subject to Section 12..."
(Clause)-[:DEPENDS_ON]->(Clause)          // conditional logic chains
(Clause)-[:CONFLICTS_WITH]->(Clause)      // contradiction detection
(Clause)-[:DEFINES]->(LegalTerm)          // defined terms

// Party obligations and rights
(Clause)-[:OBLIGATES {deadline: str}]->(Party)
(Clause)-[:GRANTS_RIGHT_TO]->(Party)
(Obligation)-[:BORNE_BY]->(Party)
(Right)-[:HELD_BY]->(Party)

// Playbook
(Playbook)-[:APPLIES_TO]->(Document)  // or DocumentType string
(Playbook)-[:HAS_RULE]->(PlaybookRule)
(PlaybookRule)-[:TARGETS]->(Clause)   // flags specific clauses
```

---

### Key Cypher Query Examples

**Resolve full clause context (recursive reference traversal):**
```cypher
MATCH (c:Clause {clause_id: $id})-[:REFERENCES*1..5]->(ref:Clause)
RETURN c, ref
```

**Get all obligations for a party:**
```cypher
MATCH (c:Clause)-[:OBLIGATES]->(p:Party {name: $party_name})
OPTIONAL MATCH (c)-[:DEPENDS_ON]->(cond:Clause)
RETURN c.text, c.type, c.risk_level, cond.text AS condition
```

**Find all clauses of a type across templates:**
```cypher
MATCH (c:Clause {type: $clause_type, is_template: true})
WHERE c.risk_level IN $acceptable_risk_levels
RETURN c
ORDER BY c.risk_level ASC
```

**Detect clause conflicts in a draft:**
```cypher
MATCH (c1:Clause)-[:CONFLICTS_WITH]->(c2:Clause)
WHERE c1.clause_id IN $draft_clause_ids
AND c2.clause_id IN $draft_clause_ids
RETURN c1.type, c1.summary, c2.type, c2.summary
```

---

## 6. Ingestion Pipeline

The ingestion pipeline is where raw legal documents become structured knowledge. It runs in 4 sequential stages.

```
Raw Document (PDF / DOCX)
         │
         ▼
┌─────────────────────┐
│  Stage 1: Parse &   │
│  Classify           │  → LlamaParse → Document type detection
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Stage 2: Hierarch- │
│  ical Extraction    │  → LLM extracts clauses, parties, terms
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Stage 3: Relation- │
│  ship Detection     │  → Cross-refs, obligations, dependencies
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Stage 4: Graph +   │
│  Vector Write       │  → Neo4j nodes/edges + pgvector embeddings
└─────────────────────┘
```

### Stage 1 — Parse & Classify

```python
# parser.py
async def parse_and_classify(file: UploadFile) -> ParsedDocument:
    # 1. Convert to structured text preserving hierarchy
    raw_text = await llamaparse(file)  # preserves headers, lists, tables

    # 2. Classify document type
    doc_type = await classify_document_type(raw_text)
    # → "Employment" | "Lease" | "MSA"

    # 3. Select extraction schema based on type
    schema = EXTRACTION_SCHEMAS[doc_type]

    return ParsedDocument(text=raw_text, doc_type=doc_type, schema=schema)
```

**Critical implementation note:** LlamaParse is used over PyPDF because it preserves the document hierarchy — section headers, numbered lists, and tables — which is essential for building the Section → Clause hierarchy in Neo4j.

### Stage 2 — Hierarchical Extraction

The LLM is prompted to extract structured data matching the document type's schema:

```python
# extractor.py
EXTRACTION_PROMPT = """
You are a legal document analyst. Given the following {doc_type} contract,
extract all clauses with the following information per clause:
- clause_type: one of {valid_clause_types}
- text: the full verbatim clause text
- summary: one sentence summary
- risk_level: low | medium | high
- parties_obligated: list of party names
- rights_granted: list of party names
- defined_terms: any terms defined within this clause

Also extract:
- All parties (name, role, entity_type)
- Governing law and jurisdiction
- Effective date

Return as valid JSON matching this schema: {schema}
"""
```

### Stage 3 — Relationship Detection

A second LLM pass specifically for relationship extraction:

```python
# relationship.py
RELATIONSHIP_PROMPT = """
Given these extracted clauses from a {doc_type} contract:
{clauses_json}

Identify ALL relationships between clauses:
1. REFERENCES: Where clause A says "subject to", "as defined in", "per Section X"
2. DEPENDS_ON: Where clause A only activates if condition in clause B is met
3. CONFLICTS_WITH: Where clause A and clause B cannot logically coexist

Return as JSON array:
[
  {"from_clause_id": "...", "relation": "REFERENCES", "to_clause_id": "..."},
  ...
]
"""
```

### Stage 4 — Graph + Vector Write

```python
# graph_writer.py
async def write_to_graph(extracted: ExtractedDocument):
    async with neo4j_driver.session() as session:
        # Create Document node
        await session.run(CREATE_DOCUMENT_QUERY, **doc_props)

        # Create Party nodes and HAS_PARTY edges
        for party in extracted.parties:
            await session.run(CREATE_PARTY_QUERY, **party)

        # Create Section and Clause nodes
        for clause in extracted.clauses:
            embedding = await embed(clause.text)  # pgvector
            await session.run(CREATE_CLAUSE_QUERY, embedding=embedding, **clause)

        # Create all relationship edges
        for rel in extracted.relationships:
            await session.run(CREATE_RELATIONSHIP_QUERY, **rel)

        # Create SIMILAR_TO edges (cosine similarity between documents)
        await update_document_similarity(extracted.doc_id)
```

---

## 7. Agent Architecture

We use **three specialized Pydantic AI agents** coordinated by an orchestrator, all sharing a common dependency injection layer.

### Shared Dependencies

```python
# agents/dependencies.py
from dataclasses import dataclass
from neo4j import AsyncDriver
from asyncpg import Pool

@dataclass
class LegalMindDeps:
    neo4j_driver: AsyncDriver
    pg_pool: Pool
    anthropic_client: AsyncAnthropic
    doc_type_context: str | None = None  # set by orchestrator per request
```

---

### Agent 1: Orchestrator

```python
# agents/orchestrator.py
from pydantic_ai import Agent
from pydantic import BaseModel

class OrchestratorDecision(BaseModel):
    intent: Literal["query", "draft", "playbook_check"]
    doc_type: str | None        # Employment | Lease | MSA
    jurisdiction: str | None
    sub_request: str            # cleaned, structured version of user request
    confidence: float

orchestrator_agent = Agent(
    model="claude-sonnet-4-20250514",
    deps_type=LegalMindDeps,
    output_type=OrchestratorDecision,
    system_prompt="""
    You are the orchestrator for LegalMind, an AI legal document platform.
    Analyze the user's request and output a structured routing decision.
    
    Route to 'query' for: questions about documents, clause analysis, 
    obligation lookups, comparison questions.
    
    Route to 'draft' for: requests to create, write, or generate a 
    legal document or specific clauses.
    
    Route to 'playbook_check' for: requests to review, audit, or 
    risk-check an uploaded document.
    """
)
```

---

### Agent 2: Query Agent

```python
# agents/query_agent.py
query_agent = Agent(
    model="claude-sonnet-4-20250514",
    deps_type=LegalMindDeps,
    system_prompt="""
    You are a legal document analyst with access to a knowledge graph of 
    legal contracts. Use your tools to retrieve precise, relationship-aware 
    answers. Always resolve cross-references before answering. 
    Cite specific clause IDs in your response.
    """
)
```

**Query Agent Tools:**

```python
@query_agent.tool
async def semantic_clause_search(
    ctx: RunContext[LegalMindDeps],
    query: str,
    clause_type: str | None = None,
    top_k: int = 5
) -> list[ClauseResult]:
    """
    Vector similarity search over all clause embeddings.
    Use for: finding clauses by meaning when you don't know the exact location.
    """
    embedding = await embed(query)
    results = await ctx.deps.pg_pool.fetch(
        VECTOR_SEARCH_QUERY,
        embedding, clause_type, top_k
    )
    return [ClauseResult(**r) for r in results]


@query_agent.tool
async def graph_traverse_references(
    ctx: RunContext[LegalMindDeps],
    clause_id: str,
    depth: int = 3
) -> list[ClauseResult]:
    """
    Follow REFERENCES and DEPENDS_ON edges from a clause up to `depth` hops.
    Use for: getting complete context of a clause including all its dependencies.
    """
    result = await ctx.deps.neo4j_driver.session().run(
        """
        MATCH (c:Clause {clause_id: $id})-[:REFERENCES|DEPENDS_ON*1..$depth]->(ref:Clause)
        RETURN ref
        """,
        id=clause_id, depth=depth
    )
    return parse_clause_results(result)


@query_agent.tool
async def find_party_obligations(
    ctx: RunContext[LegalMindDeps],
    party_name: str,
    doc_id: str | None = None
) -> list[ObligationResult]:
    """
    Get all obligations and rights for a named party, optionally filtered to one document.
    Use for: "What are the Employer's obligations?", "What can the Tenant do?"
    """


@query_agent.tool
async def get_clauses_by_type(
    ctx: RunContext[LegalMindDeps],
    clause_type: str,
    doc_type: str | None = None,
    risk_level: str | None = None
) -> list[ClauseResult]:
    """
    Retrieve all clauses of a specific type from the graph.
    Use for: "Show me all indemnification clauses", "Find termination clauses in MSAs"
    """


@query_agent.tool
async def compare_documents(
    ctx: RunContext[LegalMindDeps],
    doc_id_a: str,
    doc_id_b: str,
    clause_types: list[str] | None = None
) -> ComparisonResult:
    """
    Side-by-side clause comparison between two documents.
    Use for: "How does this contract differ from our standard template?"
    """
```

---

### Agent 3: Draft Agent

```python
# agents/draft_agent.py
draft_agent = Agent(
    model="claude-sonnet-4-20250514",
    deps_type=LegalMindDeps,
    output_type=DraftDocument,
    system_prompt="""
    You are a legal document composer. You draft precise, jurisdiction-aware 
    legal documents by retrieving clause templates from the knowledge graph 
    and composing them into structurally coherent documents.
    
    ALWAYS:
    1. Retrieve templates before composing
    2. Resolve all defined terms for consistency
    3. Check clause dependencies — never include clause A without its dependency B
    4. Validate no cross-references are broken
    5. Run playbook check before finalizing
    
    NEVER hallucinate clause text. Always ground in retrieved templates.
    """
)
```

**Draft Agent Tools:**

```python
@draft_agent.tool
async def get_clause_templates(
    ctx: RunContext[LegalMindDeps],
    clause_type: str,
    doc_type: str,
    jurisdiction: str,
    risk_preference: str = "balanced"  # "pro_client" | "balanced" | "pro_provider"
) -> list[ClauseTemplate]:
    """
    Retrieve best-matching clause templates from the graph for the given type,
    document type, and jurisdiction. Returns multiple options ranked by fit.
    """


@draft_agent.tool
async def resolve_term_definitions(
    ctx: RunContext[LegalMindDeps],
    terms: list[str],
    doc_type: str
) -> dict[str, str]:
    """
    Get canonical definitions for legal terms to ensure consistency across the draft.
    """


@draft_agent.tool
async def check_clause_dependencies(
    ctx: RunContext[LegalMindDeps],
    selected_clause_ids: list[str]
) -> DependencyCheckResult:
    """
    Verify that all clauses required by the selected clauses are also included.
    Returns: missing dependencies that must be added to the draft.
    """


@draft_agent.tool
async def validate_cross_references(
    ctx: RunContext[LegalMindDeps],
    draft_sections: dict[str, str]
) -> ValidationResult:
    """
    Scan the composed draft for any "Section X" or "Clause Y" references
    and verify they resolve to real sections in the draft.
    Returns: list of broken references with suggested fixes.
    """


@draft_agent.tool
async def run_playbook_check(
    ctx: RunContext[LegalMindDeps],
    draft_clauses: list[DraftClause],
    doc_type: str,
    jurisdiction: str
) -> PlaybookReport:
    """
    Check all draft clauses against the active playbook rules.
    Returns: risk flags, missing required clauses, and recommended changes.
    """
```

---

### Agent 4: Playbook Agent

```python
# agents/playbook_agent.py
playbook_agent = Agent(
    model="claude-sonnet-4-20250514",
    deps_type=LegalMindDeps,
    output_type=PlaybookReport,
    system_prompt="""
    You are a legal risk analyst. Given a legal document, you:
    1. Identify the document type
    2. Extract all clauses
    3. Compare each clause against the applicable playbook rules
    4. Generate a risk report with specific, actionable findings
    
    Be precise. Reference specific clause text when flagging issues.
    Categorize each finding as: CRITICAL | HIGH | MEDIUM | LOW.
    """
)
```

---

## 8. Playbook System

The playbook system is what makes LegalMind an enterprise legal intelligence tool rather than a smart search engine.

### Playbook Data Model

```json
// playbooks/msa.json (example)
{
  "playbook_id": "msa-v1",
  "name": "Standard MSA Playbook",
  "doc_type": "MSA",
  "version": "1.0",
  "rules": [
    {
      "rule_id": "msa-001",
      "rule_type": "MUST_INCLUDE",
      "clause_type": "Limitation of Liability",
      "condition": null,
      "description": "Every MSA must include a Limitation of Liability clause",
      "risk_flag": "HIGH"
    },
    {
      "rule_id": "msa-002",
      "rule_type": "MUST_NOT_INCLUDE",
      "clause_type": "Unlimited Liability",
      "condition": null,
      "description": "MSAs must not expose provider to unlimited liability",
      "risk_flag": "CRITICAL"
    },
    {
      "rule_id": "msa-003",
      "rule_type": "NEGOTIATE",
      "clause_type": "IP Ownership",
      "condition": "if client_requests_full_ip_assignment",
      "description": "Full IP assignment to client is non-standard. Negotiate for license-only.",
      "risk_flag": "HIGH"
    },
    {
      "rule_id": "msa-004",
      "rule_type": "PREFERRED",
      "clause_type": "Dispute Resolution",
      "condition": "if jurisdiction == Nigeria",
      "description": "Prefer Lagos Multi-Door Courthouse arbitration for Nigerian jurisdiction",
      "risk_flag": "LOW"
    }
  ]
}
```

### Playbook Report Structure

```python
class PlaybookReport(BaseModel):
    doc_id: str
    doc_type: str
    jurisdiction: str
    overall_risk: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    findings: list[PlaybookFinding]
    missing_required_clauses: list[str]
    recommended_additions: list[str]
    summary: str  # LLM-generated executive summary

class PlaybookFinding(BaseModel):
    rule_id: str
    clause_id: str | None
    clause_type: str
    risk_flag: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    finding: str       # what's wrong
    recommendation: str  # how to fix it
    clause_text: str | None  # the offending text
```

---

## 9. API Design

All endpoints stream responses via Server-Sent Events (SSE), identical to the base repo pattern.

### Endpoints

```
POST /api/v1/ingest
  Body: multipart/form-data (file: PDF|DOCX)
  Response: { doc_id, doc_type, clauses_extracted, parties, status }

POST /api/v1/query
  Body: { message, doc_id?, session_id }
  Response: SSE stream → text chunks

POST /api/v1/draft
  Body: {
    doc_type: "Employment" | "Lease" | "MSA",
    jurisdiction: str,
    parties: [{ name, role }],
    requirements: str,       # free text: "include IP assignment, 2yr non-compete"
    risk_preference: str,    # "pro_client" | "balanced" | "pro_provider"
    session_id: str
  }
  Response: SSE stream → structured document chunks + DOCX download link

POST /api/v1/playbook/check
  Body: multipart/form-data (file: PDF|DOCX, playbook_id?: str)
  Response: PlaybookReport JSON

GET  /api/v1/playbook/{doc_type}
  Response: Active playbook rules for document type

POST /api/v1/playbook/{doc_type}/rules
  Body: PlaybookRule
  Response: Updated playbook

GET  /api/v1/documents
  Response: List of all ingested documents

GET  /api/v1/documents/{doc_id}
  Response: Document metadata + clause summary

GET  /api/v1/documents/{doc_id}/graph
  Response: Graph visualization data (nodes + edges) for frontend
```

---

## 10. Project File Structure

```
legalmind/
│
├── ingestion/
│   ├── __init__.py
│   ├── parser.py               # LlamaParse wrapper, doc classification
│   ├── extractor.py            # LLM-based clause + entity extraction
│   ├── relationship.py         # Cross-reference + dependency detection
│   ├── graph_writer.py         # Neo4j write operations
│   └── schemas/
│       ├── employment.py       # Pydantic extraction schema
│       ├── lease.py
│       └── msa.py
│
├── graph/
│   ├── __init__.py
│   ├── schema.py               # Node/relationship dataclasses
│   ├── queries.py              # All Cypher query templates
│   ├── vector_index.py         # pgvector setup and search
│   └── migrations/
│       └── 001_init_schema.cypher
│
├── agents/
│   ├── __init__.py
│   ├── orchestrator.py         # Router agent
│   ├── query_agent.py          # Retrieval agent + tools
│   ├── draft_agent.py          # Drafting agent + tools
│   ├── playbook_agent.py       # Risk analysis agent + tools
│   └── dependencies.py         # Shared Pydantic AI DI
│
├── playbooks/
│   ├── employment.json
│   ├── lease.json
│   └── msa.json
│
├── api/
│   ├── __init__.py
│   ├── main.py                 # FastAPI app entry point
│   ├── middleware.py           # Auth, CORS, logging
│   ├── routes/
│   │   ├── ingest.py
│   │   ├── query.py
│   │   ├── draft.py
│   │   └── playbook.py
│   └── models.py               # Request/response Pydantic models
│
├── output/
│   ├── __init__.py
│   └── formatter.py            # Converts agent output → DOCX/PDF
│
├── evals/
│   ├── README.md
│   ├── gold_standard/          # Annotated contracts for eval
│   │   ├── employment/
│   │   ├── lease/
│   │   └── msa/
│   ├── extraction_eval.py      # Tests extraction accuracy vs gold standard
│   └── draft_eval.py           # Tests draft quality metrics
│
├── tests/
│   ├── test_ingestion.py
│   ├── test_agents.py
│   ├── test_graph_queries.py
│   └── test_api.py
│
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
├── .env.example
└── README.md
```

---

## 11. Infrastructure & DevOps

### Docker Compose Stack

```yaml
# docker-compose.yml
services:
  api:
    build: .
    ports: ["8000:8000"]
    environment:
      - NEO4J_URI=bolt://neo4j:7687
      - DATABASE_URL=postgresql://postgres:5432/legalmind
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
    depends_on: [neo4j, postgres]

  neo4j:
    image: neo4j:5.26-community
    ports: ["7474:7474", "7687:7687"]
    volumes: ["neo4j_data:/data"]
    environment:
      - NEO4J_AUTH=neo4j/legalmind_secret
      - NEO4J_PLUGINS=["apoc"]  # APOC needed for graph algorithms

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
# .env.example
ANTHROPIC_API_KEY=sk-ant-...
LLAMAPARSE_API_KEY=llx-...

NEO4J_URI=bolt://localhost:7687
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=legalmind_secret

DATABASE_URL=postgresql://postgres:legalmind_secret@localhost:5432/legalmind

# Optional
SENTRY_DSN=
LOG_LEVEL=INFO
MAX_UPLOAD_SIZE_MB=50
```

---

## 12. Phased Roadmap

### Phase 1 — Foundation (Week 1)
**Goal:** Running infrastructure, empty but correct data model

- [ ] Docker Compose setup (Neo4j 5.x + pgvector + FastAPI)
- [ ] Neo4j schema initialized (indexes, constraints, node types)
- [ ] pgvector table created with correct dimensions (1536 for `text-embedding-3-small`)
- [ ] FastAPI skeleton with health check and SSE test endpoint
- [ ] Shared Pydantic AI dependency injection wired up
- [ ] `.env` + secrets management

**Exit Criteria:** `docker compose up` → all services healthy. Neo4j browser shows schema.

---

### Phase 2 — Ingestion Pipeline (Weeks 2–3)
**Goal:** Ingest real contracts, inspect populated graph

- [ ] LlamaParse integration (or fallback: pdfplumber + docx2txt)
- [ ] Document classifier (Employment / Lease / MSA)
- [ ] Extraction schemas (Pydantic models) for all 3 doc types
- [ ] LLM-based clause extractor with structured output
- [ ] Relationship detector (cross-references, obligations)
- [ ] Neo4j graph writer
- [ ] pgvector embedding writer
- [ ] CUAD dataset loader for test ingestion (10 docs per type)
- [ ] **Extraction eval harness** against gold-standard annotations

**Exit Criteria:** 30 contracts ingested. Graph shows correct clause nodes, party edges, and cross-reference relationships. Extraction accuracy >85% on CUAD sample.

---

### Phase 3 — Query Agent (Week 4)
**Goal:** Working conversational Q&A over the knowledge graph

- [ ] All 4 Query Agent tools implemented and tested
- [ ] Hybrid retrieval: vector search + graph traversal combined
- [ ] SSE streaming endpoint `/api/v1/query`
- [ ] Session memory (conversation history per `session_id`)
- [ ] Citation of clause IDs in responses
- [ ] Query eval: 20 gold-standard Q&A pairs across doc types

**Exit Criteria:** "What are the Employer's obligations in the contract?" returns accurate, cited, traversal-backed answer in <5s.

---

### Phase 4 — Draft Agent (Weeks 5–6)
**Goal:** Generate a complete, structurally valid legal document

- [ ] All 5 Draft Agent tools implemented
- [ ] Template-to-draft composition logic
- [ ] Defined term consistency enforcement
- [ ] Cross-reference validator
- [ ] DOCX output formatter (python-docx)
- [ ] POST `/api/v1/draft` endpoint with SSE streaming
- [ ] Draft eval: structural validity, defined term consistency, cross-reference integrity

**Exit Criteria:** "Draft an MSA for a Lagos SaaS company, 12-month term, payment NET30" → produces a downloadable, structurally valid DOCX with no broken references.

---

### Phase 5 — Playbook System (Week 7)
**Goal:** Risk-flag uploaded documents against playbook rules

- [ ] Playbook JSON schema + loader
- [ ] Initial playbooks for Employment, Lease, MSA
- [ ] Playbook Agent implemented
- [ ] POST `/api/v1/playbook/check` endpoint
- [ ] Playbook CRUD API (GET/POST rules)
- [ ] Risk report output format
- [ ] Draft Agent integrates playbook check as final validation step

**Exit Criteria:** Upload an MSA missing a Limitation of Liability clause → system returns CRITICAL risk flag with specific recommendation.

---

### Phase 6 — Polish & Production (Weeks 8–9)
**Goal:** Production-ready, multi-tenant, observable system

- [ ] Authentication (API key or JWT)
- [ ] Multi-tenant document isolation (org_id on all nodes)
- [ ] Rate limiting and upload size validation
- [ ] Structured logging (structlog) + Sentry error tracking
- [ ] Graph visualization data endpoint (for frontend)
- [ ] Performance optimization (Neo4j query profiling, embedding cache)
- [ ] API documentation (auto-generated via FastAPI)
- [ ] Load testing (Locust)

**Exit Criteria:** System handles 50 concurrent users, P95 query latency <3s, P95 draft latency <15s.

---

### Roadmap Summary

```
Week 1    │██████████│ Foundation (infra + schema)
Week 2–3  │██████████│ Ingestion Pipeline + Evals
Week 4    │██████████│ Query Agent
Week 5–6  │██████████│ Draft Agent
Week 7    │██████████│ Playbook System
Week 8–9  │██████████│ Polish + Production Hardening
```

---

## 13. Key Technical Risks

### Risk 1: Extraction Quality (HIGH)
**Problem:** If the LLM misidentifies a clause type or misses a cross-reference during ingestion, the graph is polluted and all downstream queries and drafts suffer.

**Mitigation:**
- Build the extraction eval harness in Phase 2 *before* trusting the graph with production data
- Use the CUAD (Contract Understanding Atticus Dataset) as gold-standard for employment and MSA contracts
- Human review UI for flagging incorrect extractions (backlog item)
- Confidence scores on all extracted relationships; low-confidence edges are flagged in the graph

### Risk 2: Graph Schema Rigidity (MEDIUM)
**Problem:** New document types or jurisdictions may require graph schema changes that break existing data.

**Mitigation:**
- Use Cypher schema migrations (numbered, versioned)
- Keep `clause_type` as a flexible string + maintain a controlled vocabulary in code
- Neo4j APOC library for schema evolution queries

### Risk 3: Hallucination in Drafting (HIGH)
**Problem:** The draft agent may generate clause text that sounds correct but introduces obligations not present in any template.

**Mitigation:**
- All draft output must be grounded in retrieved clause templates (tool call required before any composition)
- Draft eval checks for "orphan text" (sentences not traceable to a retrieved clause)
- Playbook check runs as a mandatory final step, not optional

### Risk 4: Cross-Reference Resolution Cycles (MEDIUM)
**Problem:** Clause A → references Clause B → references Clause A → infinite traversal loop.

**Mitigation:**
- Max depth limit on all graph traversal queries (default `depth=5`)
- APOC cycle detection run during ingestion; circular references stored as `REFERENCES` edges with `is_circular: true` property

---

## 14. Competitive Positioning

| Feature | Generic RAG Chatbot | LegalMind |
|---|---|---|
| Clause Q&A | ✅ | ✅ |
| Cross-reference resolution | ❌ | ✅ |
| Obligation mapping per party | ❌ | ✅ |
| Structurally valid document drafting | ❌ | ✅ |
| Defined term consistency | ❌ | ✅ |
| Playbook risk analysis | ❌ | ✅ |
| Multi-document comparison | ❌ | ✅ |
| Graph visualization of contract | ❌ | ✅ |
| Jurisdiction-aware templates | ❌ | ✅ |
| Streaming API | ✅ | ✅ |

---

*LegalMind — Built on the principle that legal intelligence is not retrieval, it is traversal.*
