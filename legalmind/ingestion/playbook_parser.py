"""
LegalMind — Playbook Parser

Extracts PlaybookRule objects from uploaded playbook files (PDF, DOCX, JSON).
"""

from __future__ import annotations

import structlog
from openai import AsyncOpenAI

from legalmind.ingestion.parser import parse_upload
from legalmind.llm.router import DEEPSEEK_MODEL, parse_json_response

logger = structlog.get_logger()

PLAYBOOK_EXTRACTION_PROMPT = """You are a legal playbook parser. Given the following document
containing legal rules, standards, or requirements, extract each rule as a structured object.

For each rule, determine:
- rule_type: MUST_INCLUDE | MUST_NOT_INCLUDE | PREFERRED | NEGOTIATE
  - MUST_INCLUDE: mandatory clause or term
  - MUST_NOT_INCLUDE: prohibited clause or term
  - PREFERRED: recommended best practice
  - NEGOTIATE: flag for negotiation/review
- clause_type: which type of clause this rule targets
  (e.g., "Termination", "Non-Compete", "IP Ownership", "Limitation of Liability")
- condition: any condition that scopes this rule (e.g., "if jurisdiction == Nigeria")
  or null if it always applies
- description: the actual rule text / requirement
- risk_flag: LOW | MEDIUM | HIGH | CRITICAL

Return ONLY valid JSON:
{{
    "playbook_name": "...",
    "doc_type": "Employment|Lease|MSA|General",
    "jurisdiction": "...",
    "rules": [
        {{
            "rule_type": "MUST_INCLUDE",
            "clause_type": "...",
            "condition": null,
            "description": "...",
            "risk_flag": "HIGH"
        }}
    ]
}}

Document text:
{text}
"""


async def parse_playbook_json(content: bytes) -> dict:
    """Parse a JSON playbook file directly."""
    return json.loads(content)


async def parse_playbook_document(
    file_content: bytes,
    filename: str,
    openai_client: AsyncOpenAI,
    model: str | None = None,
) -> dict:
    """
    Parse a PDF or DOCX playbook using Docling + LLM extraction.

    Args:
        file_content: File bytes
        filename: Original filename
        openai_client: AsyncOpenAI client
        model: LLM model to use (defaults to DeepSeek)
    """
    model = model or DEEPSEEK_MODEL

    # Parse the document
    text = await parse_upload(file_content, filename)

    # Extract rules via LLM
    response = await openai_client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": PLAYBOOK_EXTRACTION_PROMPT.format(text=text)}],
        temperature=0,
        response_format={"type": "json_object"},
    )

    raw_json = response.choices[0].message.content
    try:
        result = parse_json_response(raw_json)
    except Exception as e:
        logger.error("Failed to parse playbook JSON", error=str(e))
        raise

    logger.info(
        "Playbook parsed",
        name=result.get("playbook_name"),
        rules_count=len(result.get("rules", [])),
        model=model,
    )

    return result


async def parse_playbook(
    file_content: bytes,
    filename: str,
    openai_client: AsyncOpenAI,
) -> dict:
    """
    Route playbook parsing based on file type.
    JSON files are parsed directly; PDF/DOCX go through Docling + LLM.
    """
    if filename.lower().endswith(".json"):
        return await parse_playbook_json(file_content)
    else:
        return await parse_playbook_document(file_content, filename, openai_client)
