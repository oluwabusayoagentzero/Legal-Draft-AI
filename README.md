# LegalMind

> AI-Powered Legal Document Intelligence: Query · Draft · Validate

LegalMind is an intelligent legal document platform that transforms how legal professionals and businesses create, analyze, and validate legal documents. Unlike traditional RAG systems, LegalMind uses a knowledge graph approach to understand the structural relationships between clauses, parties, obligations, and regulations—ensuring legally sound, jurisdiction-aware document generation and analysis.

## 🧠 Core Mental Model

> **A legal document is not a document. It is a network of obligations, rights, definitions, and dependencies between parties, enforced by a jurisdiction—and that jurisdiction's laws change.**

LegalMind represents legal documents as interconnected graphs where:
- **Nodes** = Documents, Parties, Clauses, Legal Terms, Obligations, Rights, Regulations
- **Edges** = Relationships (REFERENCES, DEPENDS_ON, OBLIGATES, GRANTS_RIGHT_TO, CONFLICTS_WITH, etc.)

This structural understanding enables capabilities impossible with flat text retrieval.

## 🌟 Key Features

### 1. Intelligent Query & Analysis
- Semantic search over clause embeddings
- Graph traversal to resolve cross-references and dependencies
- Party-specific obligation and rights lookup
- Side-by-side document comparison

### 2. Jurisdiction-Aware Document Drafting
- Retrieves jurisdiction-specific clause templates from knowledge graph
- Automatic resolution of defined terms for consistency
- Dependency validation (never drafts clause A without required clause B)
- Mandatory web search for current regulations per clause type
- Regulatory conflict detection and resolution UI
- Playbook-based risk analysis

### 3. Regulatory Intelligence Layer (V2)
- Automatic web search on every draft for current regulations
- Jurisdiction-scoped queries to official government sources
- Regulation caching with 7-day TTL in Neo4j
- Conflict detection with severity levels (CRITICAL/HIGH/MEDIUM/LOW)
- User-guided conflict resolution (accept recommended fix, edit manually, dismiss)

### 4. Two-Form Input System
- **Lawyer Form**: Technical, clause-level intake for legal professionals
- **Business Owner Form**: Plain English, guided intake for non-lawyers
- Both forms enforce required fields and document uploads before processing
- Separate buckets for Templates (drafting sources) and Playbooks (validation rules)

### 5. Playbook System
- Customizable rule sets for risk validation
- Rule types: MUST_INCLUDE, MUST_NOT_INCLUDE, PREFERRED, NEGOTIATE
- Jurisdiction- and document-type-specific rules
- Automatic integration into drafting and validation pipelines

### 6. Streaming API
- Server-Sent Events (SSE) for real-time progress updates
- Structured responses for drafting, querying, and validation workflows
- Conflict resolution endpoints for user interaction

## 🛠️ Technology Stack

- **Language**: Python 3.12+
- **API Framework**: FastAPI with Uvicorn
- **AI Orchestration**: Pydantic AI (with OpenAI support)
- **LLM**: Anthropic Claude (via API) - primary, with OpenAI fallback
- **Knowledge Graph**: Neo4j 5.x
- **Vector Search**: PostgreSQL + pgvector
- **Document Processing**: Docling (primary), with LlamaParse and PyPDF fallbacks
- **Web Search**: HTTPX for regulatory web search
- **Document Generation**: python-docx
- **Deployment**: Docker Compose
- **Validation**: Pydantic models
- **Chat UI**: Chainlit 2.0+
- **Logging & Observability**: Structlog
- **Utilities**: Python-dotenv, python-magic

## 📁 Project Structure

```
legalmind/
├── intake/                 # Form validation and input packaging
├── ingestion/              # Document parsing and knowledge graph population
├── graph/                  # Neo4j schema, queries, and vector index
├── agents/                 # Pydantic AI agents (Orchestrator, Query, Draft, Playbook)
├── regulations/            # Regulatory web search and caching
├── playbooks/              # Default playbook rules per document type
├── api/                    # FastAPI routes and middleware
├── output/                 # Document formatting and compliance logging
├── ui/                     # Chainlit web interface
├── llm/                    # LLM router and utilities
├── evals/                  # Evaluation harnesses
├── tests/                  # Unit and integration tests
├── docker-compose.yml      # Infrastructure orchestration
├── Dockerfile              # Application containerization
├── pyproject.toml          # Project dependencies and configuration
├── README.md
├── .env.example            # Environment variables template
├── run_migrations.py       # Database migration runner
└── check_indexes.py        # Database index checker
```

## 🚀 Getting Started

### Prerequisites
- Docker and Docker Compose
- Python 3.12+ (for local development)
- API Keys:
  - ANTHROPIC_API_KEY (Claude access)
  - OPENAI_API_KEY (OpenAI access - fallback)
  - LLAMAPARSE_API_KEY (document parsing - optional, Docling is primary)
  - BRAVE_SEARCH_API_KEY (regulatory web search - optional)

### Installation

1. Clone the repository:
```bash
git clone https://github.com/oluwabusayoagentzero/Legal-Draft-AI.git
cd Legal-Draft-AI
```

2. Configure environment variables:
```bash
cp .env.example .env
# Edit .env with your API keys and database credentials
```

3. Start the infrastructure:
```bash
docker compose up -d
```

4. Install Python dependencies (for development):
```bash
pip install -e .
```

### Running the Application

#### Option 1: FastAPI Backend (REST API)
```bash
uvicorn api.main:app --reload
```
The API will be available at `http://localhost:8000`

#### Option 2: Chainlit Web Interface
```bash
chainlit run legalmind/ui/app.py -w
```
The Chainlit interface will be available at `http://localhost:8000`

#### Option 3: Run Both Together (Development)
```bash
# In terminal 1 - Start infrastructure and backend
docker compose up -d
uvicorn api.main:app --reload

# In terminal 2 - Start Chainlit frontend
chainlit run legalmind/ui/app.py -w
```

## 📚 API Endpoints

### Input Validation
- `POST /api/v1/validate-input` - Validate intake form and ingest templates/playbooks

### Document Drafting
- `POST /api/v1/draft` - Initiate document drafting (SSE stream)
- `POST /api/v1/draft/resolve-conflict` - Handle regulatory conflict resolution
- `POST /api/v1/draft/finalize` - Generate final document outputs

### Query & Analysis
- `POST /api/v1/query` - Ask questions about documents (SSE stream)
- `POST /api/v1/ingest` - Upload and process legal documents
- `POST /api/v1/playbook/check` - Validate document against playbook rules

### Regulatory Intelligence
- `GET /api/v1/regulations/{jurisdiction}/{clause_type}` - Get cached regulation

### Document Management
- `GET /api/v1/documents` - List all ingested documents
- `GET /api/v1/documents/{doc_id}` - Get document metadata
- `GET /api/v1/documents/{doc_id}/graph` - Get graph visualization data

## ⚖️ Why LegalMind?

Traditional legal tech approaches fail because they treat documents as bags of text. LegalMind understands that:

- **Clauses are interconnected** – A termination clause may reference penalties, which reference governing law
- **Meaning lives in relationships** – "Subject to Section 12.4" requires graph traversal, not vector matching
- **Drafting requires structural coherence** – Generated documents must have consistent defined terms and valid cross-references

By modeling legal documents as knowledge graphs, LegalMind provides:
- ✅ Accurate cross-reference resolution
- ✅ Party-specific obligation mapping
- ✅ Structurally valid document generation
- ✅ Defined term consistency enforcement
- ✅ Playbook-based risk analysis
- ✅ Regulatory compliance checking
- ✅ Jurisdiction-aware template selection

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## 🙏 Acknowledgments

- Built with [Pydantic AI](https://pydantic.dev)
- Powered by [Neo4j](https://neo4j.com) and [pgvector](https://github.com/pgvector/pgvector)
- Document processing via [Docling](https://github.com/docling-project/docling)
- Regulatory search via direct HTTP requests
- LLM capabilities from [Anthropic Claude](https://www.anthropic.com/claude) and [OpenAI](https://openai.com)
- Chat interface powered by [Chainlit](https://chainlit.io)

---
*LegalMind — Because legal intelligence is not retrieval, it is traversal.*