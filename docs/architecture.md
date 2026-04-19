# LegalMind — Architecture & User Flow

## System Overview

LegalMind is an AI-powered legal document intelligence platform that uses a **Neo4j knowledge graph** for structural relationships, **pgvector** for semantic search, and **4 specialized Pydantic AI agents** orchestrated by a router.

```
┌─────────────────────────────────────────────────────────────┐
│                     Chainlit Chat UI                        │
│         (or FastAPI REST API at /api/v1/*)                  │
└────────────────────┬────────────────────────────────────────┘
                     │
         ┌───────────▼───────────┐
         │  Orchestrator Agent   │  Routes to specialist
         │   (GPT-4o Router)     │
         └───┬───────┬───────┬───┘
             │       │       │
     ┌───────▼──┐ ┌──▼─────┐ ┌▼──────────┐
     │  Query   │ │ Draft  │ │ Playbook  │
     │  Agent   │ │ Agent  │ │   Agent   │
     └────┬─────┘ └──┬─────┘ └─────┬─────┘
          │          │              │
    ┌─────▼──────────▼──────────────▼─────┐
    │            Tool Layer               │
    │  Graph Tools │ Vector Tools │ Web   │
    └──────┬───────────┬──────────────────┘
           │           │
    ┌──────▼───┐ ┌─────▼──────┐
    │  Neo4j   │ │  pgvector  │
    │  Graph   │ │ (Postgres) │
    └──────────┘ └────────────┘
```

---

## Agents

### 1. Orchestrator Agent

**File:** `legalmind/agents/orchestrator.py`

The entry point for all user requests. Classifies intent and routes to the correct specialist.

| Output Field   | Description                                    |
|----------------|------------------------------------------------|
| `intent`       | `query` \| `draft` \| `playbook_check`         |
| `doc_type`     | Employment \| Lease \| MSA (if detected)       |
| `jurisdiction` | Extracted from user message                    |
| `sub_request`  | Cleaned version of the user request            |
| `confidence`   | 0.0–1.0 routing confidence                     |

**Routing Rules:**
- _"What does this clause mean?"_ → `query`
- _"Draft an MSA for Nigeria"_ → `draft`
- _"Check this lease for risks"_ → `playbook_check`

---

### 2. Query Agent

**File:** `legalmind/agents/query_agent.py`

Retrieval-focused agent for Q&A over the knowledge graph. Uses **hybrid retrieval**: vector similarity + graph traversal.

**Tools:**

| Tool | Source | Purpose |
|------|--------|---------|
| `semantic_clause_search` | pgvector | Find clauses by meaning |
| `graph_traverse_references` | Neo4j | Follow REFERENCES/DEPENDS_ON edges |
| `find_party_obligations` | Neo4j | Get obligations + rights for a party |
| `get_clauses_by_type` | Neo4j | Retrieve all clauses of a type |
| `compare_documents` | Neo4j | Side-by-side clause comparison |

**Strategy:**
1. Semantic search → find relevant clauses
2. Graph traversal → follow cross-references for context
3. Synthesize answer with clause ID citations

---

### 3. Draft Agent

**File:** `legalmind/agents/draft_agent.py`

Generates complete legal documents following a **7-step pipeline**:

```
1. Retrieve clause templates (graph)
2. Resolve defined terms (vector search)
3. Check clause dependencies (graph)
4. Search current regulations (web search)
5. Flag regulatory conflicts
6. Validate cross-references
7. Run playbook check
```

**Tools:**

| Tool | Source | Purpose |
|------|--------|---------|
| `get_clause_templates_tool` | Neo4j + pgvector | Retrieve template clauses |
| `resolve_term_definitions_tool` | pgvector | Canonical term definitions |
| `check_dependencies_tool` | Neo4j | Find missing required clauses |
| `WebSearchTool` | OpenAI (built-in) | Search current regulations |

**Output:** `DraftDocument` with title, parties, clauses, defined terms, and notes.

**Regulatory Compliance:** The agent uses `WebSearchTool` scoped to jurisdiction-specific legal domains (e.g., `legislation.gov.uk` for UK, `lawsofnigeria.placng.org` for Nigeria). Conflicts between draft clauses and regulations are flagged via `conflict_tools.py`.

---

### 4. Playbook Agent

**File:** `legalmind/agents/playbook_agent.py`

Risk-checks documents against playbook rules. Produces a `PlaybookReport`:

| Output Field | Description |
|-------------|-------------|
| `overall_risk` | LOW \| MEDIUM \| HIGH \| CRITICAL |
| `findings` | List of `PlaybookFinding` with severity and recommendation |
| `missing_required_clauses` | Clauses that should exist but don't |
| `recommended_additions` | Suggested additions |
| `summary` | Human-readable risk summary |

**Severity Scale:**
- **CRITICAL** — Must fix, blocks finalization
- **HIGH** — Strongly recommended fix
- **MEDIUM** — Consider changing
- **LOW** — Minor note

---

## User Flows

### Flow 1: Upload & Analyze (Ingestion)

```
User uploads PDF/DOCX
        │
        ▼
  ┌─ Parse Document (Docling) ──────────────────┐
  │  Extract text from PDF/DOCX                  │
  └──────────────┬───────────────────────────────┘
                 ▼
  ┌─ Classify Document (GPT-4o) ────────────────┐
  │  Determine: Employment | Lease | MSA         │
  └──────────────┬───────────────────────────────┘
                 ▼
  ┌─ Extract Clauses (GPT-4o) ──────────────────┐
  │  Extract structured clauses with types,      │
  │  risk levels, and summaries                  │
  └──────────────┬───────────────────────────────┘
                 ▼
  ┌─ Detect Relationships (GPT-4o) ─────────────┐
  │  Find REFERENCES, DEPENDS_ON, CONFLICTS_WITH │
  │  between extracted clauses                   │
  └──────────────┬───────────────────────────────┘
                 ▼
  ┌─ Write to Knowledge Graph ──────────────────┐
  │  Neo4j: Document → Sections → Clauses       │
  │         Parties, Obligations, Rights         │
  │  pgvector: Clause embeddings for search      │
  └──────────────────────────────────────────────┘
```

### Flow 2: Draft a Contract

```
User selects "Draft" via chat
        │
        ▼
  ┌─ Guided Intake (7 steps) ───────────────────┐
  │  doc_type → jurisdiction → parties →         │
  │  clauses → risk_preference → instructions    │
  │  → confirm                                   │
  └──────────────┬───────────────────────────────┘
                 ▼
  ┌─ Build ValidatedInputPackage ───────────────┐
  │  Canonical object consumed by all agents     │
  └──────────────┬───────────────────────────────┘
                 ▼
  ┌─ Draft Agent Pipeline ──────────────────────┐
  │  1. Retrieve templates from graph            │
  │  2. Resolve term definitions                 │
  │  3. Check clause dependencies                │
  │  4. Web search current regulations           │
  │  5. Flag regulatory conflicts                │
  │  6. Validate cross-references                │
  │  7. Compose final DraftDocument              │
  └──────────────┬───────────────────────────────┘
                 ▼
  ┌─ Output ────────────────────────────────────┐
  │  • DOCX file for download                   │
  │  • Compliance log (JSON)                    │
  │  • Conflict report (if any)                 │
  └─────────────────────────────────────────────┘
```

### Flow 3: Ask a Question (Query)

```
User asks: "What are the employer's obligations?"
        │
        ▼
  ┌─ Orchestrator ──────────────────────────────┐
  │  intent: "query"                             │
  └──────────────┬───────────────────────────────┘
                 ▼
  ┌─ Query Agent ───────────────────────────────┐
  │  1. semantic_clause_search("obligations")    │
  │  2. graph_traverse_references(clause_id)     │
  │  3. find_party_obligations("employer")       │
  │  4. Synthesize answer with citations         │
  └──────────────┬───────────────────────────────┘
                 ▼
  Answer with clause IDs and doc references
```

### Flow 4: Playbook Risk Check

```
User uploads contract + selects "Playbook Check"
        │
        ▼
  ┌─ Parse & Classify ─────────────────────────┐
  │  Same as ingestion steps 1-2                 │
  └──────────────┬───────────────────────────────┘
                 ▼
  ┌─ Load Playbook Rules ──────────────────────┐
  │  JSON files in legalmind/playbooks/          │
  │  Rules per doc_type × jurisdiction           │
  └──────────────┬───────────────────────────────┘
                 ▼
  ┌─ Playbook Agent ────────────────────────────┐
  │  Compare each clause against rules           │
  │  Flag missing required clauses               │
  │  Generate risk report                        │
  └──────────────┬───────────────────────────────┘
                 ▼
  PlaybookReport with severity-coded findings
```

---

## Shared Dependencies

All agents share a single `LegalMindDeps` object containing:

```python
@dataclass
class LegalMindDeps:
    neo4j_driver     # Neo4j async driver
    pg_pool          # asyncpg connection pool (pgvector)
    openai_client    # AsyncOpenAI client
    http_client      # httpx.AsyncClient
    neo4j_database   # Database name (e.g., "legalmind")
    session_id       # Current chat session
    input_package    # ValidatedInputPackage (for draft flow)
```

---

## Supported Document Types

| Type | Clause Types |
|------|-------------|
| **Employment** | Compensation, Termination, Non-Compete, IP Assignment, Probation, Benefits, Confidentiality, Governing Law, Dispute Resolution, Force Majeure |
| **Lease** | Rent & Payment, Lease Duration, Security Deposit, Maintenance, Subletting, Break Clause, Renewal Options, Early Termination, Insurance, Governing Law |
| **MSA** | Payment Terms, Service Scope (SOW), IP Ownership, Indemnification, Limitation of Liability, Confidentiality (NDA), SLA & Penalties, Dispute Resolution, Force Majeure, Governing Law |
