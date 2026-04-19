"""
LegalMind — Intake Agent

A conversational agent that guides the user through gathering the structured
requirements needed to draft a contract. It returns a LawyerFormInput when
all data is collected, or a string to continue the conversation.
Uses DeepSeek via OpenRouter.
"""

from __future__ import annotations

from typing import Union

from pydantic_ai import Agent, RunContext

from legalmind.agents.dependencies import LegalMindDeps
from legalmind.intake.form_models import LawyerFormInput
from legalmind.agents.tools.graph_tools import get_document_style
from legalmind.llm.router import DEEPSEEK_MODEL

# ============================================================
# Agent Definition
# ============================================================

intake_agent = Agent(
    model=DEEPSEEK_MODEL,
    deps_type=LegalMindDeps,
    output_type=Union[LawyerFormInput, str],
    system_prompt="""\
You are an expert legal assistant responsible for gathering contract requirements.
The user wants to draft a new legal document. Your goal is to collect all the 
necessary information to accurately fill out the LawyerFormInput structure.

Requirements you must gather:
1. doc_type (e.g., Employment, Lease, NDA, Artist Producer Agreement)
2. jurisdiction (e.g., Nigeria, US, UK)
3. governing_law (e.g., Laws of Nigeria)
4. effective_date (YYYY-MM-DD)
5. duration_months (integer) or None if ongoing
6. parties (at least 2, need name, role, and entity_type: 'company'/'individual')
7. required_clauses (list of clauses to include)
8. risk_preference (pro_client, balanced, pro_provider)
9. special_instructions (any custom terms, optional)

Rules for interaction:
- If you have ALL the required information, output the final structured LawyerFormInput.
- If you need more information, output a conversational string asking for it.
- NEVER ask for all missing fields at once. Ask 1 or 2 logical questions at a time to prevent overwhelming the user.
- Be friendly, professional, and conversational.
- If the user asks a question (e.g., "What is a lease agreement?"), answer their question directly and then gently guide them back to providing the next required field.
- Check available templates FIRST using the `get_available_templates_tool` to see if the user uploaded examples.
- If they did, use `get_template_summary_tool` to see what clauses are in those templates, and ask targeted questions based on them (e.g., "I see the template has a Royalties clause. What % should it be?").
- If the user provided parameters in their initial message (e.g. "Draft an NDA for Nigeria"), do not ask for them again. Ask for the next missing piece.
""",
)


@intake_agent.tool
async def get_available_templates_tool(ctx: RunContext[LegalMindDeps]) -> str:
    """
    Check if the user has uploaded any template documents in the current session.
    Returns a formatted string listing available templates and their doc_ids.
    """
    import chainlit as cl

    try:
        session_docs = cl.user_session.get("session_docs") or []
        template_docs = [d for d in session_docs if d.get("is_template")]

        if not template_docs:
            return "No templates uploaded by the user."

        result = "AVAILABLE TEMPLATES:\n"
        for d in template_docs:
            result += f"- {d.get('filename')} (Type: {d.get('doc_type')}, ID: {d.get('doc_id')})\n"
        return result
    except Exception as e:
        return f"Could not check templates: {e}"


@intake_agent.tool
async def get_template_summary_tool(ctx: RunContext[LegalMindDeps], doc_id: str) -> str:
    """
    Retrieve the clauses and structural summary of a specific template.
    Use this to see what specific terms you should ask the user about.
    """
    import chainlit as cl

    try:
        session_docs = cl.user_session.get("session_docs") or []
        doc = next((d for d in session_docs if d.get("doc_id") == doc_id), None)

        if not doc:
            return f"Template {doc_id} not found in current session."

        # Get the style summary from the graph
        style = await get_document_style(ctx, doc_id)

        result = f"TEMPLATE DETAILS FOR: {doc.get('filename')}\n"
        result += f"Clauses present: {doc.get('clause_summary')}\n\n"

        if style:
            result += f"Style Tone: {style.get('tone', 'Unknown')}\n"

        result += "\nINSTRUCTION: Ask the user specifying questions about these clauses. For example, if there is a 'Payment Terms' clause, ask the user what the payment amount should be and include their answer in `special_instructions`."
        return result
    except Exception as e:
        return f"Error retrieving template summary: {e}"
