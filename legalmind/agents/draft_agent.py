"""
LegalMind — Draft Agent

Generates complete, structurally valid legal documents using
a 7-step pipeline with regulatory compliance and playbook checks.

Uses DeepSeek via OpenRouter.
"""

from __future__ import annotations

from pydantic import BaseModel, Field
from pydantic_ai import Agent

from legalmind.agents.dependencies import LegalMindDeps
from legalmind.agents.tools.graph_tools import (
    check_clause_dependencies,
    get_template_clauses,
    get_clauses_by_type,
    get_document_style,
)
from legalmind.agents.tools.vector_tools import semantic_template_search, semantic_clause_search
from legalmind.regulations.sources import get_allowed_domains
from legalmind.llm.router import DEEPSEEK_MODEL


# ============================================================
# Output Schema
# ============================================================


class DraftClause(BaseModel):
    clause_type: str
    section_number: str
    title: str
    text: str
    source: str = "template"  # template | composed | llm
    risk_level: str = "low"


class DraftDocument(BaseModel):
    title: str
    doc_type: str
    jurisdiction: str
    governing_law: str
    preamble: str = ""  # Introductory text, recitals, WHEREAS clauses
    parties: list[dict]
    clauses: list[DraftClause] = Field(default_factory=list)
    defined_terms: dict[str, str] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


# ============================================================
# Draft Agent Factory
# ============================================================


def create_draft_agent(jurisdiction: str) -> Agent:
    """
    Create a Draft Agent with WebSearchTool scoped to the
    appropriate jurisdiction's allowed domains.
    """
    allowed_domains = get_allowed_domains(jurisdiction)

    return Agent(
        model=DEEPSEEK_MODEL,
        deps_type=LegalMindDeps,
        output_type=DraftDocument,
        system_prompt="""\
You are a senior legal document composer for LegalMind. You draft professional,
jurisdiction-aware legal documents by retrieving clause templates from
the knowledge graph and composing them into structurally coherent documents.

Your pipeline:
1. If a TEMPLATE STYLE is provided, study it first — match its formatting throughout
2. If ORIGINAL TEMPLATE TEXT is provided, study it for language patterns, structure, and placeholders
3. Retrieve clause templates from the knowledge graph for each required clause type
4. Resolve all defined terms for consistency
5. Check clause dependencies — never include clause A without its dependency B
6. Search current regulations for the jurisdiction (via web search)
7. Validate all cross-references within the draft

CONTEXT YOU RECEIVE:
The prompt will contain structured context sections. Here is what each one means:
- TEMPLATE STYLE: A structural blueprint from a previously uploaded template containing:
  * document_structure: Ordered list of sections with heading titles, numbering formats,
    sub-section patterns, paragraph counts, and content summaries.
    → REPLICATE this exact section order, numbering convention, and heading style.
  * formatting_conventions: Preamble format, numbering style, recitals, tone, etc.
    → MATCH the preamble opening, signature block, indentation, and definitions placement.
  * language_patterns: Defined term formatting, cross-reference style, placeholder format,
    party reference style, and obligation language (e.g. "shall" vs "agrees to").
    → USE the same language patterns throughout the drafted document.
- ORIGINAL TEMPLATE TEXT: The full original text of the uploaded template document.
  Use this as REFERENCE for drafting — match the language style, structure, 
  placeholder formats (e.g., "Date: ________"), sub-section patterns (1(a), 1(b)),
  and overall contract language.
- TEMPLATE CLAUSE EXAMPLES: Actual clause texts from previously ingested documents.
  Use these as the basis for drafting — adapt them, never copy verbatim.
- WEB SEARCH RESULTS: Current regulations from the target jurisdiction.
  Cross-check your clauses against these for compliance.

DRAFTING RULES:
- Each clause MUST be 2-4 substantial paragraphs of formal legal language
- Include standard protections, contingencies, defined terms, and exceptions
- Never produce summary-level or bullet-point clauses
- Every clause should read like it belongs in a signed, enforceable contract
- If template clauses are retrieved, adapt their language and structure
- IF A TEMPLATE STYLE BLUEPRINT IS PROVIDED:
  - Follow the document_structure section order exactly
  - Use the same numbering_format for each section (e.g., "1(a), 1(b)")
  - Reproduce the heading_title naming convention (e.g., all caps, title case)
  - Match the paragraph_count per section as closely as possible
  - If a section has_subsections in the blueprint, generate sub-clauses
  - Use the defined_terms_style from language_patterns (e.g., bold with quotes)
  - Use the obligation_language from language_patterns (e.g., "shall" vs "agrees to")
  - Use the cross_reference_format (e.g., "pursuant to Clause X" vs "as per Section X")
  - Use the placeholder_format (e.g., "________" vs "[VARIABLE]")
- IF ORIGINAL TEMPLATE TEXT is provided, use its language patterns and structure as reference:
  - Match the formal/legal tone and phrasing
  - Use similar placeholder formats (e.g., "_______________" for blanks)
  - Include similar sub-section structures (1(a), 1(b), etc.)
  - Reference similar definitions and "hereinafter" language
- ALWAYS retrieve templates before composing clause text
- Resolve all defined terms for consistency across the entire draft
- Use web search to find current regulations for high-risk clauses
- Ensure all cross-references resolve to real sections in the document
- Populate the 'preamble' field with the document's full introductory text.
  Include recitals (WHEREAS clauses), party identification narrative, effective date
  context, and any operative "NOW THEREFORE" transition clause. Do NOT put this
  text inside the clauses array — it belongs exclusively in the preamble field.
""",
    )


# ============================================================
# Tool Registration (on agent instance)
# ============================================================


def register_draft_tools(agent: Agent) -> Agent:
    """Register all draft-specific tools on the agent."""

    @agent.tool
    async def get_clause_templates_tool(
        ctx,
        clause_type: str,
        doc_type: str,
        jurisdiction: str | None = None,
    ) -> list[dict]:
        """
        Retrieve clause templates from the knowledge graph.
        Use this FIRST before composing any clause text.
        Searches templates, then standard documents, using both graph and vector indexes.
        """
        import asyncio
        import structlog

        log = structlog.get_logger()

        # Normalize clause type for consistent graph matching
        from legalmind.graph.schema import normalize_clause_type

        clause_type = normalize_clause_type(clause_type)

        # Phase 1: Try formal templates — graph + vector concurrently
        graph_templates, vec_templates = await asyncio.gather(
            get_template_clauses(ctx, clause_type, jurisdiction),
            semantic_template_search(
                ctx, f"{clause_type} clause template", clause_type, jurisdiction
            ),
        )

        if graph_templates:
            log.info(
                "Found formal templates in graph",
                clause_type=clause_type,
                count=len(graph_templates),
            )
            return graph_templates
        if vec_templates:
            log.info(
                "Found formal templates via vector search",
                clause_type=clause_type,
                count=len(vec_templates),
            )
            return vec_templates

        # Phase 2: Fall back to standard clauses — graph + vector concurrently
        log.info("No formal templates. Searching standard documents.", clause_type=clause_type)
        graph_standard, vec_standard = await asyncio.gather(
            get_clauses_by_type(ctx, clause_type, doc_type),
            semantic_clause_search(
                ctx, f"{clause_type} clause for {doc_type}", clause_type=clause_type, top_k=3
            ),
        )

        if graph_standard:
            log.info(
                "Found standard clauses in graph",
                clause_type=clause_type,
                count=len(graph_standard),
            )
            return graph_standard[:3]
        if vec_standard:
            log.info(
                "Found standard clauses via vector search",
                clause_type=clause_type,
                count=len(vec_standard),
            )
            return vec_standard

        log.warning("No clause examples found in knowledge graph", clause_type=clause_type)
        return [
            {
                "note": f"No existing examples of '{clause_type}' found. Construct from scratch using standard legal principles for {jurisdiction or 'the target jurisdiction'}."
            }
        ]

    @agent.tool
    async def get_template_style_tool(
        ctx,
        doc_id: str,
    ) -> dict:
        """
        Retrieve the formatting style blueprint and original text of a template document.
        Returns a detailed structural blueprint (document_structure, formatting_conventions,
        language_patterns) and the full original document text for reference.
        Use this to match the template's formatting and language in your draft.

        Returns:
            - style: Structural blueprint with document_structure, formatting_conventions, language_patterns
            - original_text: Full original document text from the template
        """
        import json as json_mod

        result = await get_document_style(ctx, doc_id)
        if not result:
            return {
                "note": "No style summary available for this document. Use standard professional legal formatting."
            }

        output = {}

        # Format the style blueprint clearly for the LLM
        if result.get("style"):
            style = result["style"]
            output["style"] = style

            # Build a readable section blueprint summary
            sections = style.get("document_structure", [])
            if sections:
                blueprint_lines = []
                for s in sections:
                    line = f"  {s.get('section_number', '?')}. {s.get('heading_title', '?')}"
                    line += f" — {s.get('content_summary', '')}"
                    if s.get("has_subsections"):
                        line += f" [sub-items: {s.get('numbering_format', 'unknown')}]"
                    line += f" ({s.get('paragraph_count', '?')} paragraphs)"
                    blueprint_lines.append(line)
                output["section_blueprint_summary"] = "\n".join(blueprint_lines)

        if result.get("original_text"):
            output["original_text"] = result["original_text"]

        return output

    @agent.tool
    async def resolve_term_definitions_tool(
        ctx,
        terms: list[str],
        doc_type: str,
    ) -> dict:
        """
        Get canonical definitions for legal terms to ensure
        consistency across the entire draft.
        """
        definitions = {}
        for term in terms:
            results = await semantic_template_search(ctx, f"definition of {term}", top_k=1)
            if results:
                definitions[term] = results[0].get("text", "")
        return definitions

    @agent.tool
    async def check_dependencies_tool(
        ctx,
        selected_clause_ids: list[str],
    ) -> list[dict]:
        """
        Check if all required dependency clauses are included in the draft.
        Returns missing dependencies that must be added.
        """
        return await check_clause_dependencies(ctx, selected_clause_ids)

    @agent.tool
    async def web_search_tool(
        ctx,
        query: str | None = None,
        queries: list[str] | None = None,
    ) -> list[dict]:
        """
        Search the web for current regulations and laws.
        Returns the top 4 results from the past 1 year for the document's jurisdiction.

        Supports two modes:
        - Single query: Pass a single query string
        - Multiple queries (PARALLEL): Pass a list of queries for concurrent execution

        When multiple queries are provided, they run in PARALLEL for ~40-50% speed gain.
        """
        import asyncio
        import structlog

        log = structlog.get_logger()

        # Get jurisdiction from the dependencies if available
        pkg = getattr(ctx.deps, "input_package", None)
        jurisdiction = getattr(pkg, "jurisdiction", "global") if pkg else "global"

        # Map common jurisdictions to DDG regions for localized search
        region_map = {
            "nigeria": "ng-en",
            "united kingdom": "uk-en",
            "uk": "uk-en",
            "united states": "us-en",
            "us": "us-en",
            "usa": "us-en",
            "ghana": "gh-en",
            "south africa": "za-en",
            "canada": "ca-en",
            "australia": "au-en",
            "india": "in-en",
        }
        region = region_map.get(jurisdiction.lower().strip(), "wt-wt")

        async def _run_single_search(q: str) -> list[dict]:
            """Run a single DuckDuckGo search."""
            try:
                from ddgs import DDGS

                results = await asyncio.to_thread(
                    DDGS().text, q, region=region, timelimit="y", max_results=4
                )
                return results if results else [{"note": "No results found"}]
            except ImportError:
                from duckduckgo_search import DDGS

                results = await asyncio.to_thread(
                    DDGS().text, q, region=region, timelimit="y", max_results=4
                )
                return results if results else [{"note": "No results found"}]
            except Exception as e:
                log.warning("DuckDuckGo search failed", query=q, error=str(e))
                return [{"error": f"Search failed: {e}"}]

        # Handle multiple queries in parallel
        if queries:
            log.info(
                "Running parallel duckduckgo searches", count=len(queries), queries=queries[:3]
            )
            results_list = await asyncio.gather(*[_run_single_search(q) for q in queries])
            # Flatten results into a single list
            combined = []
            for r in results_list:
                combined.extend(r)
            return combined

        # Single query mode (original behavior)
        if not query:
            return [{"error": "No query provided"}]

        log.info("Running duckduckgo search", query=query, region=region)
        return await _run_single_search(query)

    return agent


# ============================================================
# LLM-Powered Draft Review (standalone, callable from handlers)
# ============================================================

REVIEW_SYSTEM_PROMPT = """\
You are a meticulous legal document reviewer for LegalMind. Your task is to
compare a generated draft against the ORIGINAL TEMPLATE document and produce
a corrected version of the draft.

YOUR REVIEW MUST:

1. PRESERVE ALL CREDENTIALS — keep the draft's party names, roles, entity types,
   jurisdiction, governing law, defined terms, and specific contract details
   EXACTLY as they are. These are user-provided inputs and must NOT change.

2. FIX STRUCTURAL GAPS — compare the draft's section structure against the template.
   If the template has sections/clauses that the draft is missing, ADD them with
   appropriate legal language matching the template's style and tone.

3. FIX NUMERICAL ERRORS — ensure all section numbers are sequential (1, 2, 3, 4...),
   all cross-references point to valid sections, and all monetary values, dates,
   and percentages are consistent throughout the document.

4. FIX FORMATTING — match the template's heading style, numbering convention
   (e.g. "1(a), 1(b)" vs "1.1, 1.2"), preamble format, and overall document structure.

5. PRESERVE CLAUSE CONTENT — do NOT rewrite clause text that is already correct.
   Only modify clauses that have structural issues, missing content, or errors.

6. ENSURE COMPLETENESS — every clause must have substantive legal text (2-4 paragraphs).
   Flag any placeholder or skeleton clauses by filling them with proper legal language.

OUTPUT: Return the corrected DraftDocument with all fixes applied.
"""


async def review_draft_against_template(
    deps: LegalMindDeps,
    draft_dict: dict,
    template_doc_id: str | None = None,
) -> DraftDocument | None:
    """
    LLM-powered review that compares a generated draft against the original
    template document text. Catches missing sections, numbering errors,
    and structural gaps while preserving all user-provided credentials.

    Args:
        deps: LegalMindDeps with neo4j_session, input_package, etc.
        draft_dict: The generated draft as a dict (from model_dump())
        template_doc_id: Neo4j doc_id of the template to compare against

    Returns:
        Corrected DraftDocument, or None if review could not be performed
    """
    import json
    import structlog

    log = structlog.get_logger()

    # 1. Fetch the full template text from Neo4j
    template_text = None
    if template_doc_id:
        try:
            async with deps.neo4j_session() as session:
                from legalmind.graph.queries import GET_DOCUMENT_STYLE

                result = await session.run(GET_DOCUMENT_STYLE, doc_id=template_doc_id)
                record = await result.single()
                if record:
                    template_text = record.get("original_text")
                    if template_text:
                        log.info(
                            "Template text retrieved for review",
                            doc_id=template_doc_id,
                            text_length=len(template_text),
                        )
                    else:
                        log.warning("No original_text stored for template", doc_id=template_doc_id)
        except Exception as e:
            log.warning("Failed to fetch template text for review", error=str(e))

    if not template_text:
        log.info("No template text available, skipping LLM review")
        return None

    # 2. Build the review prompt
    draft_json_str = json.dumps(draft_dict, indent=2, default=str)

    review_prompt = f"""## ORIGINAL TEMPLATE DOCUMENT (REFERENCE)
Compare the draft against this template to find missing sections, structural
gaps, and formatting inconsistencies:

{template_text}

---

## GENERATED DRAFT (TO REVIEW AND CORRECT)
This is the draft that was generated. Review it against the template above.
Fix any issues but PRESERVE all party details, jurisdiction, governing law,
and defined terms exactly as they are in the draft.

{draft_json_str}

---

## REVIEW INSTRUCTIONS
1. Compare the draft's section structure against the template section-by-section
2. Identify any sections present in the template but missing from the draft
3. Add missing sections with appropriate legal language matching the template's style
4. Fix any non-sequential section numbering (must be 1, 2, 3, 4...)
5. Fix any broken cross-references between sections
6. Ensure each clause has substantive legal text (2-4 paragraphs minimum)
7. DO NOT change: party names, roles, entity types, jurisdiction, governing law, or defined terms
8. Match the template's formatting conventions (heading style, numbering format, tone)

Return the complete corrected document.
"""

    # 3. Create a review agent and run it
    review_agent = Agent(
        model=DEEPSEEK_MODEL,
        deps_type=LegalMindDeps,
        output_type=DraftDocument,
        system_prompt=REVIEW_SYSTEM_PROMPT,
    )

    try:
        result = await review_agent.run(review_prompt, deps=deps)
        reviewed_draft = result.output

        log.info(
            "LLM draft review complete",
            original_clauses=len(draft_dict.get("clauses", [])),
            reviewed_clauses=len(reviewed_draft.clauses),
            parties=len(reviewed_draft.parties),
        )

        return reviewed_draft

    except Exception as e:
        log.error("LLM draft review failed", error=str(e))
        return None
