"""
LegalMind — Relationship Detector

Second LLM pass to identify relationships between extracted clauses:
REFERENCES, DEPENDS_ON, CONFLICTS_WITH.
"""

from __future__ import annotations

import json

import structlog
from openai import AsyncOpenAI

from legalmind.llm.router import DEEPSEEK_MODEL, parse_json_response, resilient_completion

logger = structlog.get_logger()

RELATIONSHIP_PROMPT = """You are a legal relationship analyst. Given these extracted clauses
from a {doc_type} contract, identify ALL relationships between them:

1. REFERENCES: Where clause A says "subject to", "as defined in", "per Section X",
   "in accordance with", or otherwise refers to clause B.
2. DEPENDS_ON: Where clause A only activates if condition in clause B is met.
   This is a logical dependency, not just a textual reference.
3. CONFLICTS_WITH: Where clause A and clause B cannot logically coexist or contradict each other.

Clauses:
{clauses_json}

Return ONLY valid JSON array:
[
    {{
        "from_clause_index": 0,
        "relation": "REFERENCES",
        "to_clause_index": 1,
        "reason": "Clause 0 references the defined term in Clause 1"
    }}
]

If no relationships are found, return an empty array: []
"""


async def detect_relationships(
    clauses: list[dict],
    doc_type: str,
    openai_client: AsyncOpenAI,
    model: str | None = None,
) -> list[dict]:
    """
    Detect inter-clause relationships using a second LLM pass.

    Args:
        clauses: List of extracted clause dicts (from extractor.py)
        doc_type: Document type (Employment, Lease, MSA)
        openai_client: AsyncOpenAI client
        model: LLM model to use (defaults to DeepSeek)

    Returns:
        List of relationship dicts with from_clause_index, relation, to_clause_index, reason
    """
    model = model or DEEPSEEK_MODEL

    if len(clauses) < 2:
        return []

    # Build a simplified view of clauses for the prompt
    clauses_summary = []
    for i, clause in enumerate(clauses):
        clauses_summary.append(
            {
                "index": i,
                "clause_type": clause.get("clause_type", "Unknown"),
                "summary": clause.get("summary", ""),
                "section_number": clause.get("section_number"),
                "text_preview": clause.get("text", "")[:300],
            }
        )

    prompt = RELATIONSHIP_PROMPT.format(
        doc_type=doc_type,
        clauses_json=json.dumps(clauses_summary, indent=2),
    )

    logger.info("Detecting clause relationships", clause_count=len(clauses), model=model)

    response = await resilient_completion(
        openai_client,
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        response_format={"type": "json_object"},
    )

    raw = response.choices[0].message.content
    # Parse JSON with error handling for malformed content
    try:
        parsed = parse_json_response(raw)
    except Exception as e:
        logger.error("Failed to parse relationships JSON", error=str(e))
        parsed = {}

    if isinstance(parsed, dict):
        relationships = parsed.get("relationships", parsed.get("data", []))
    else:
        relationships = parsed

    # Validate indices
    max_index = len(clauses) - 1
    valid_relations = {"REFERENCES", "DEPENDS_ON", "CONFLICTS_WITH"}
    validated = []
    for rel in relationships:
        from_idx = rel.get("from_clause_index")
        to_idx = rel.get("to_clause_index")
        relation = rel.get("relation")
        if (
            isinstance(from_idx, int)
            and isinstance(to_idx, int)
            and 0 <= from_idx <= max_index
            and 0 <= to_idx <= max_index
            and from_idx != to_idx
            and relation in valid_relations
        ):
            validated.append(rel)
        else:
            logger.warning("Skipping invalid relationship", rel=rel)

    logger.info("Relationships detected", count=len(validated))
    return validated
