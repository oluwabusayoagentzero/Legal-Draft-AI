"""
LegalMind — LLM-Based Clause Extractor

Uses OpenAI-compatible LLM with structured JSON output to extract
clauses, parties, terms, and obligations from parsed document text.
"""

from __future__ import annotations

import structlog
from openai import AsyncOpenAI

from legalmind.graph.schema import CLAUSE_TYPES, DocType
from legalmind.llm.router import DEEPSEEK_MODEL, parse_json_response, resilient_completion

logger = structlog.get_logger()

# ============================================================
# Extraction Prompt
# ============================================================

EXTRACTION_PROMPT = """You are a legal document analyst. Given the following {doc_type} contract,
extract all clauses with the following information per clause:
- clause_type: one of {valid_clause_types}
- text: a representative excerpt of the clause (first 2-3 sentences that capture the core obligation or right — NOT the full verbatim text)
- summary: one sentence summary
- risk_level: low | medium | high
- section_number: the section/clause number if identifiable
- parties_obligated: list of party names who have obligations under this clause
- rights_granted: list of party names who receive rights under this clause
- defined_terms: any terms defined within this clause (e.g. "Confidential Information")
- key_provisions: list of 3-5 bullet points capturing the essential obligations, conditions, or restrictions in the clause

Also extract:
- All parties (name, role, entity_type as "company" or "individual")
- Governing law and jurisdiction
- Effective date
- Document title

IMPORTANT: Keep clause text SHORT (2-3 sentences max). Use key_provisions for detailed coverage.

Return ONLY valid JSON matching this exact structure:
{{
    "doc_type": "{doc_type}",
    "title": "...",
    "effective_date": "YYYY-MM-DD or null",
    "governing_law": "...",
    "jurisdiction": "...",
    "parties": [
        {{"name": "...", "role": "...", "entity_type": "company|individual"}}
    ],
    "clauses": [
        {{
            "clause_type": "...",
            "text": "...",
            "summary": "...",
            "risk_level": "low|medium|high",
            "section_number": "...",
            "parties_obligated": ["..."],
            "rights_granted": ["..."],
            "defined_terms": ["..."],
            "key_provisions": ["...", "...", "..."]
        }}
    ]
}}

Document text:
{text}
"""


# ============================================================
# Extractor
# ============================================================


async def extract_clauses(
    text: str,
    doc_type: str,
    openai_client: AsyncOpenAI,
    model: str | None = None,
) -> dict:
    """
    Extract all clauses, parties, and metadata from a parsed document.

    Args:
        text: The parsed document text (markdown from Docling)
        doc_type: The classified document type (Employment, Lease, MSA)
        openai_client: AsyncOpenAI client instance
        model: LLM model to use (defaults to DeepSeek)

    Returns:
        Parsed extraction result as a dict
    """
    model = model or DEEPSEEK_MODEL
    # Gracefully handle custom doc types not in the DocType enum
    try:
        valid_types = CLAUSE_TYPES.get(DocType(doc_type), [])
    except ValueError:
        # Custom doc type — let the LLM determine clause types freely
        valid_types = []

    valid_types_str = (
        ", ".join(valid_types) if valid_types else "any appropriate clause types for this document"
    )

    prompt = EXTRACTION_PROMPT.format(
        doc_type=doc_type,
        valid_clause_types=valid_types_str,
        text=text,
    )

    logger.info("Running clause extraction", doc_type=doc_type, model=model)

    response = await resilient_completion(
        openai_client,
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        max_tokens=8192,
        response_format={"type": "json_object"},
    )

    raw_json = response.choices[0].message.content

    # Handle JSON parsing errors from invalid characters in document
    try:
        result = parse_json_response(raw_json)
    except Exception as e:
        logger.error("Failed to parse extraction JSON", error=str(e))
        raise

    # Normalize clause types to canonical Title Case for consistent graph matching
    from legalmind.graph.schema import normalize_clause_type
    for clause in result.get("clauses", []):
        if clause.get("clause_type"):
            clause["clause_type"] = normalize_clause_type(clause["clause_type"])

    logger.info(
        "Extraction complete",
        doc_type=doc_type,
        parties=len(result.get("parties", [])),
        clauses=len(result.get("clauses", [])),
    )

    return result


# ============================================================
# Document Style Extraction (for templates)
# ============================================================

STYLE_EXTRACTION_PROMPT = """\
You are a legal document structure analyst. Your job is to produce a detailed
structural blueprint of the given legal document so that another agent can
draft a NEW document in exactly the same format.

Analyze the ENTIRE document and return a JSON object with THREE top-level keys:

1. "document_structure" — an ORDERED list of every major section/clause,
   each with these fields:
   - "section_number": the heading number as written (e.g. "1", "1.1", "ARTICLE I", "CLAUSE 1")
   - "heading_title": the exact heading text (e.g. "DEFINITIONS", "SCOPE OF SERVICES")
   - "numbering_format": how sub-items are numbered in this section (e.g. "1(a), 1(b)" or "i, ii, iii" or "none")
   - "has_subsections": true/false — whether this section has lettered or numbered sub-clauses
   - "paragraph_count": approximate number of paragraphs in this section (integer)
   - "content_summary": one-sentence summary of what this section covers
   - "has_definitions": true/false — whether this section defines terms

2. "formatting_conventions" — a single object with:
   - "preamble_format": Exact style of the document opening (include placeholders like [DATE], [PARTY_A])
   - "numbering_style": Overall numbering convention used for sections (e.g. "1.1, 1.2" or "Article I")
   - "recitals_pattern": Recitals style if present (e.g. "WHEREAS...NOW THEREFORE") or "none"
   - "paragraph_style": How clause content is structured ("dense formal paragraphs" / "numbered sub-points" / "mixed")
   - "tone": Legal writing style ("formal/archaic" / "plain English" / "Nigerian legal formal" etc.)
   - "signature_block": How the signature section is formatted
   - "average_clause_length": Approximate paragraph count per clause (e.g. "2-3 paragraphs")
   - "indentation_style": How content is indented ("flush left" / "indented sub-clauses" / "hanging indent")
   - "definitions_location": Where defined terms appear ("standalone definitions section" / "inline" / "both")

3. "language_patterns" — a single object with:
   - "defined_terms_style": How defined terms are formatted (e.g. "bold with quotes: 'Agreement'" or "caps: AGREEMENT")
   - "cross_reference_format": How internal references work (e.g. "pursuant to Section 3.1" or "as defined in Clause 1")
   - "placeholder_format": How blanks/variables appear (e.g. "________" or "[PARTY NAME]" or "{{variable}}")
   - "party_reference_style": How parties are referred to after definition (e.g. "hereinafter 'the Lessor'" or "('Company')")
   - "obligation_language": Common phrases used for obligations (e.g. "shall" / "agrees to" / "undertakes to")

Return ONLY valid JSON. Do NOT include any markdown formatting, code fences, or commentary.

Document text:
{text}
"""


async def extract_document_style(
    text: str,
    openai_client: AsyncOpenAI,
    model: str | None = None,
) -> dict:
    """
    Extract the formatting, structural blueprint, and language patterns
    of a legal document. Used during template ingestion so the Draft Agent
    can replicate the exact style when generating new contracts.

    Args:
        text: The parsed document text (markdown from Docling)
        openai_client: AsyncOpenAI client instance
        model: LLM model to use (defaults to DeepSeek)

    Returns:
        Dict with three keys: document_structure, formatting_conventions, language_patterns
    """
    model = model or DEEPSEEK_MODEL

    # Use up to ~8000 chars to capture the full section structure
    # (most legal docs have all headings visible within this range)
    truncated = text[:8000]

    prompt = STYLE_EXTRACTION_PROMPT.format(text=truncated)

    logger.info("Extracting document style for template", model=model)

    response = await resilient_completion(
        openai_client,
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        response_format={"type": "json_object"},
    )

    raw_json = response.choices[0].message.content
    try:
        result = parse_json_response(raw_json)
    except Exception as e:
        logger.error("Failed to parse style extraction JSON", error=str(e))
        raise

    logger.info(
        "Document style extracted",
        sections=len(result.get("document_structure", [])),
        keys=list(result.keys()),
    )
    return result
