# LegalMind — Knowledge Graph Schema

## Overview

LegalMind uses a **Neo4j property graph** to model legal documents, their structure, and relationships. Clause text is also stored as **pgvector embeddings** in PostgreSQL for semantic search.

---

## Node Types

```mermaid
graph TD
    subgraph Core
        DOC["📄 Document"]
        SEC["📑 Section"]
        CLS["📋 Clause"]
        PTY["👤 Party"]
    end

    subgraph Legal Concepts
        TRM["📖 LegalTerm"]
        OBL["⚖️ Obligation"]
        RGT["🛡️ Right"]
    end

    subgraph Regulatory
        JUR["🌍 Jurisdiction"]
        REG["📜 Regulation"]
        CON["⚠️ RegulationConflict"]
    end

    subgraph Playbook
        PBK["📚 Playbook"]
        RUL["📏 PlaybookRule"]
    end

    DOC -->|HAS_SECTION| SEC
    DOC -->|HAS_PARTY| PTY
    DOC -->|GOVERNED_BY| JUR
    SEC -->|CONTAINS_CLAUSE| CLS
    CLS -->|REFERENCES| CLS
    CLS -->|DEPENDS_ON| CLS
    CLS -->|CONFLICTS_WITH| CLS
    CLS -->|DEFINES| TRM
    CLS -->|OBLIGATES| OBL
    CLS -->|GRANTS_RIGHT_TO| RGT
    OBL -->|BORNE_BY| PTY
    RGT -->|HELD_BY| PTY
    CLS -->|HAS_CONFLICT| CON
    CON -->|REFERENCES_REGULATION| REG
    JUR -->|HAS_REGULATION| REG
    PBK -->|HAS_RULE| RUL
    RUL -->|TARGETS| CLS
end
```

---

## Node Properties

### Document
| Property | Type | Description |
|----------|------|-------------|
| `doc_id` | string (UUID) | Unique identifier |
| `type` | enum | Employment \| Lease \| MSA |
| `title` | string | Document title |
| `effective_date` | date | When the document takes effect |
| `governing_law` | string | e.g., "Laws of Nigeria" |
| `jurisdiction` | string | e.g., "Nigeria" |
| `status` | enum | draft \| executed \| template |
| `source` | enum | template \| playbook \| uploaded \| ingested |

### Party
| Property | Type | Description |
|----------|------|-------------|
| `party_id` | string (UUID) | Unique identifier |
| `name` | string | e.g., "Acme Corp" |
| `role` | string | Employer \| Employee \| Landlord \| Tenant \| Provider \| Client |
| `entity_type` | enum | company \| individual |

### Clause
| Property | Type | Description |
|----------|------|-------------|
| `clause_id` | string (UUID) | Unique identifier |
| `type` | string | e.g., "Compensation", "Termination" |
| `text` | string | Full clause text |
| `summary` | string | AI-generated summary |
| `risk_level` | enum | low \| medium \| high |
| `is_template` | boolean | Whether this is a reusable template |
| `jurisdiction` | string | Applicable jurisdiction |

### Regulation
| Property | Type | Description |
|----------|------|-------------|
| `regulation_id` | string (UUID) | Unique identifier |
| `title` | string | Regulation title |
| `jurisdiction` | string | Applicable jurisdiction |
| `source_url` | string | Where it was found |
| `summary` | string | AI-generated summary |
| `affects_clause_types` | string[] | Which clause types it affects |

### PlaybookRule
| Property | Type | Description |
|----------|------|-------------|
| `rule_id` | string (UUID) | Unique identifier |
| `rule_type` | enum | MUST_INCLUDE \| MUST_NOT_INCLUDE \| PREFERRED \| NEGOTIATE |
| `clause_type` | string | Which clause type this rule applies to |
| `description` | string | What the rule checks for |
| `risk_flag` | enum | LOW \| MEDIUM \| HIGH \| CRITICAL |

---

## Relationships

| Relationship | From | To | Description |
|-------------|------|-----|-------------|
| `HAS_PARTY` | Document | Party | Document involves this party |
| `HAS_SECTION` | Document | Section | Document contains this section |
| `GOVERNED_BY` | Document | Jurisdiction | Applicable jurisdiction |
| `CONTAINS_CLAUSE` | Section | Clause | Section contains this clause |
| `REFERENCES` | Clause | Clause | Cross-reference between clauses |
| `DEPENDS_ON` | Clause | Clause | Clause A requires clause B |
| `CONFLICTS_WITH` | Clause | Clause | Contradictory clauses |
| `DEFINES` | Clause | LegalTerm | Clause defines a legal term |
| `OBLIGATES` | Clause | Obligation | Clause creates an obligation |
| `GRANTS_RIGHT_TO` | Clause | Right | Clause grants a right |
| `BORNE_BY` | Obligation | Party | Party bears this obligation |
| `HELD_BY` | Right | Party | Party holds this right |
| `HAS_CONFLICT` | Clause | RegulationConflict | Clause has a regulatory conflict |
| `REFERENCES_REGULATION` | RegulationConflict | Regulation | Conflict references this regulation |
| `HAS_REGULATION` | Jurisdiction | Regulation | Jurisdiction has this regulation |
| `HAS_RULE` | Playbook | PlaybookRule | Playbook contains this rule |
| `TARGETS` | PlaybookRule | Clause | Rule applies to this clause type |

---

## Vector Index (pgvector)

Clause text embeddings are stored in PostgreSQL using pgvector for semantic search.

**Table:** `clause_embeddings`

| Column | Type | Description |
|--------|------|-------------|
| `id` | serial | Primary key |
| `clause_id` | text | References Neo4j clause_id |
| `doc_id` | text | Parent document ID |
| `clause_type` | text | Clause type for filtering |
| `is_template` | boolean | Template clause flag |
| `jurisdiction` | text | For jurisdiction filtering |
| `embedding` | vector(1536) | OpenAI text-embedding-3-small |
| `text` | text | Original clause text |

**Search Operations:**
- `semantic_clause_search` — Find similar clauses across all documents
- `semantic_template_search` — Find template clauses for drafting (filtered by `is_template=true`)

---

## Example Graph Traversal

```cypher
-- Find all obligations for "Acme Corp" in employment contracts
MATCH (d:Document {type: "Employment"})-[:HAS_PARTY]->(p:Party {name: "Acme Corp"})
MATCH (d)-[:HAS_SECTION]->(s:Section)-[:CONTAINS_CLAUSE]->(c:Clause)
MATCH (c)-[:OBLIGATES]->(o:Obligation)-[:BORNE_BY]->(p)
RETURN c.type, o.description, o.deadline, o.consequence

-- Follow cross-references from a clause
MATCH path = (c:Clause {clause_id: $clause_id})-[:REFERENCES|DEPENDS_ON*1..3]->(related)
RETURN related.clause_id, related.type, related.text

-- Find regulatory conflicts for a jurisdiction
MATCH (j:Jurisdiction {country: "Nigeria"})-[:HAS_REGULATION]->(r:Regulation)
MATCH (c:Clause)-[:HAS_CONFLICT]->(conf:RegulationConflict)-[:REFERENCES_REGULATION]->(r)
RETURN c.type, conf.severity, conf.conflict_description, conf.recommended_fix
```
