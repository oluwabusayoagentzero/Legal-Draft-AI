"""
LegalMind — Intake Handler (Chat-Guided Form)

Walks the user through building a ValidatedInputPackage step by step,
then hands off to the draft handler.

Steps: doc_type → jurisdiction → effective_date → duration →
       parties → clauses → risk_preference → special_instructions → confirm
"""

from __future__ import annotations

from datetime import date, datetime

import chainlit as cl
import structlog

from legalmind.intake.form_models import LawyerFormInput, PartyInput
from legalmind.intake.input_package import build_from_lawyer_form

logger = structlog.get_logger()

# The intake steps in order (Fix #6: added effective_date + duration)
INTAKE_STEPS = [
    "doc_type",
    "jurisdiction",
    "effective_date",
    "duration",
    "parties",
    "clauses",
    "risk_preference",
    "special_instructions",
    "confirm",
]


async def handle_intake_message(
    msg: cl.Message,
    orchestrator_context: dict | None = None,
):
    """
    Handle intake form messages using the conversational LLM agent.
    Gathers all fields for LawyerFormInput naturally, answering questions along the way.

    Args:
        msg: The Chainlit message from the user
        orchestrator_context: Optional dict from the orchestrator containing:
            - sub_request: Cleaned version of the user's request
            - doc_type: Detected document type (if any)
            - jurisdiction: Detected jurisdiction (if any)
    """
    from legalmind.agents.intake_agent import intake_agent

    deps = cl.user_session.get("deps")
    message_history = cl.user_session.get("intake_history", [])

    # If this is the very first intake message, we initialize state
    state = cl.user_session.get("intake_state")
    if state is None:
        cl.user_session.set("intake_state", {"started": True})
        
        # Kick off the conversation with the first user prompt or a default
        initial_prompt = msg.content if msg.content else "I want to draft a new contract."
        
        # Build a rich system context from the orchestrator's analysis
        context_parts = [
            f"[SYSTEM: The user just requested to draft a document.",
            f"Their opening message is: '{initial_prompt}'.",
        ]

        # Inject orchestrator-extracted fields so the agent doesn't re-ask
        if orchestrator_context:
            if orchestrator_context.get("doc_type"):
                context_parts.append(
                    f"The orchestrator detected doc_type='{orchestrator_context['doc_type']}' — "
                    f"do NOT ask the user for this, it's already known."
                )
            if orchestrator_context.get("jurisdiction"):
                context_parts.append(
                    f"The orchestrator detected jurisdiction='{orchestrator_context['jurisdiction']}' — "
                    f"do NOT ask the user for this, it's already known."
                )
            if orchestrator_context.get("sub_request"):
                context_parts.append(
                    f"Orchestrator's interpretation: {orchestrator_context['sub_request']}"
                )

        context_parts.append("Start gathering the remaining required fields.]")
        initial_prompt = " ".join(context_parts)
        
        await cl.Message(content="⚙️ Starting draft assistant...").send()
    else:
        initial_prompt = msg.content

    try:
        # Run the conversational agent
        async with cl.Step(name="🧭 Legal Assistant", type="tool") as step:
            result = await intake_agent.run(
                initial_prompt, 
                deps=deps, 
                message_history=message_history
            )
            
            # Save the new history
            cl.user_session.set("intake_history", result.new_messages())
            step.output = "Processed"

        # Check what the agent returned (either a conversational string or the final form)
        if isinstance(result.output, str):
            # Agent needs more info or is just chatting
            await cl.Message(content=result.output).send()
            return
            
        else:
            # Agent successfully collected all LawyerFormInput fields!
            package = build_from_lawyer_form(result.output, cl.user_session.get("session_docs"))
            
            # Transition to the draft confirmation step
            cl.user_session.set("pending_package", package)
            cl.user_session.set("mode", "draft_confirm")
            
            # Show summary
            await _show_draft_summary(package)

    except Exception as e:
        logger.error("Intake agent failed", error=str(e))
        await cl.Message(
            content=f"❌ **Error:** {e}\n\nPlease try rephrasing or type 'restart' to begin again.",
        ).send()

async def _show_draft_summary(package):
    """Displays the gathered details and asks for final confirmation before drafting."""
    parties_text = "\n".join(
        f"- **{p.name}** ({p.role}, {p.entity_type})" for p in package.parties
    )
    clauses_text = ", ".join(package.clause_requirements)
    
    eff_date = package.effective_date or "To be determined"
    duration = f"{package.duration_months} months" if package.duration_months else "Ongoing"

    summary = (
        f"## 📋 Draft Summary\n\n"
        f"**Document Type:** {package.doc_type}\n"
        f"**Jurisdiction:** {package.jurisdiction}\n"
        f"**Governing Law:** {package.governing_law}\n"
        f"**Effective Date:** {eff_date}\n"
        f"**Duration:** {duration}\n\n"
        f"**Parties:**\n{parties_text}\n\n"
        f"**Clauses:** {clauses_text}\n"
        f"**Risk Preference:** {package.risk_preference.replace('_', ' ').title()}\n"
    )

    if package.special_instructions:
        summary += f"\n**Special Instructions:** {package.special_instructions}\n"

    summary += "\n**Does this look correct?**"

    actions = [
        cl.Action(
            name="draft_confirm",
            payload={"action": "confirm"},
            label="✅ Confirm & Draft",
        ),
        cl.Action(
            name="draft_confirm",
            payload={"action": "edit"},
            label="✍️ I need to change something",
        ),
        cl.Action(
            name="draft_confirm",
            payload={"action": "cancel"},
            label="❌ Cancel",
        ),
    ]

    await cl.Message(content=summary, actions=actions).send()

@cl.action_callback("draft_confirm")
async def on_draft_confirm(action: cl.Action):
    """Handle the user's confirmation of the draft summary."""
    choice = action.payload["action"]
    package = cl.user_session.get("pending_package")

    if not package:
        await cl.Message(content="No pending draft found. Please start over.").send()
        cl.user_session.set("mode", None)
        return

    if choice == "cancel":
        cl.user_session.set("mode", None)
        cl.user_session.set("intake_state", None)
        cl.user_session.set("intake_history", [])
        await cl.Message(content="Draft cancelled. How can I help?").send()
        return

    if choice == "edit":
        # Put them back into intake mode so they can tell the agent what to fix
        cl.user_session.set("mode", "intake")
        await cl.Message(content="What would you like to change? (e.g. 'Change the duration to 12 months')").send()
        return

    if choice == "confirm":
        # Launch the actual draft generation pipeline
        cl.user_session.set("mode", "drafting")
        from legalmind.ui.handlers.draft import handle_draft_generation
        await handle_draft_generation(package)


# ============================================================
# Action Callbacks
# ============================================================

# The following action callbacks are no longer needed as the intake agent handles the flow
# @cl.action_callback("doc_type")
# async def on_doc_type(action: cl.Action):
#     state = cl.user_session.get("intake_state")
#     if state is None:
#         return
#     state["data"]["doc_type"] = action.payload["value"]
#     state["step"] = "jurisdiction"
#     cl.user_session.set("intake_state", state)
#     await cl.Message(content=f"Selected: **{action.payload['value']}** ✅").send()
#     await _ask_jurisdiction()


# @cl.action_callback("risk_pref")
# async def on_risk_pref(action: cl.Action):
#     state = cl.user_session.get("intake_state")
#     if state is None:
#         return
#     state["data"]["risk_preference"] = action.payload["value"]
#     state["step"] = "special_instructions"
#     cl.user_session.set("intake_state", state)
#     labels = {"pro_client": "🛡️ Pro-Client", "balanced": "⚖️ Balanced", "pro_provider": "🚀 Pro-Provider"}
#     await cl.Message(content=f"Risk preference: **{labels[action.payload['value']]}** ✅").send()
#     await cl.Message(
#         content=(
#             "Any **special instructions**? "
#             "(e.g., specific salary, property address)\n\n"
#             "Type your instructions, or say **none** to skip."
#         ),
#     ).send()


# @cl.action_callback("confirm_draft")
# async def on_confirm_draft(action: cl.Action):
#     state = cl.user_session.get("intake_state")
#     if state is None:
#         return
#     await _finalize_intake(state["data"])


# ============================================================
# Helpers
# ============================================================

# The following helper functions are no longer needed as the intake agent handles the flow
# async def _ask_jurisdiction():
#     await cl.Message(
#         content=(
#             "**Which jurisdiction?**\n\n"
#             "Examples: Nigeria, United Kingdom, United States, Ghana, South Africa"
#         ),
#     ).send()


# async def _ask_effective_date():
#     """Fix #6: Ask for effective date."""
#     await cl.Message(
#         content=(
#             "**When should the contract take effect?**\n\n"
#             "Enter a date (e.g. **2025-04-01** or **15/04/2025**), or type **today**."
#         ),
#     ).send()


# async def _ask_duration():
#     """Fix #6: Ask for contract duration."""
#     await cl.Message(
#         content=(
#             "**How long should the contract last?**\n\n"
#             "Enter a number of months (e.g. **12**, **24**), or type **ongoing** for indefinite."
#         ),
#     ).send()


# async def _ask_parties(doc_type: str):
#     role_hints = {
#         "Employment": "e.g., `Acme Corp | Employer | company` and `John Doe | Employee | individual`",
#         "Lease": "e.g., `Property Ltd | Landlord | company` and `Jane Smith | Tenant | individual`",
#         "MSA": "e.g., `Tech Corp | Provider | company` and `Client Inc | Client | company`",
#     }
#     hint = role_hints.get(doc_type, "")
#     await cl.Message(
#         content=(
#             f"**Who are the parties?** (at least 2)\n\n"
#             f"Enter one per line: `Name | Role | company or individual`\n\n{hint}"
#         ),
#     ).send()


# async def _ask_clauses(doc_type: str):
#     defaults = _default_clauses(doc_type)
#     clause_list = ", ".join(defaults)
#     await cl.Message(
#         content=(
#             f"**Which clause types should be included?**\n\n"
#             f"Default for {doc_type}: {clause_list}\n\n"
#             f"Type **default** to use these, or list your own (comma-separated)."
#         ),
#     ).send()


# Universal default clauses for any document type not in the known list
UNIVERSAL_DEFAULT_CLAUSES = [
    "Scope & Definitions", "Obligations of Parties", "Payment Terms",
    "Term & Duration", "Termination", "Confidentiality",
    "Liability & Indemnification", "Dispute Resolution", "Governing Law",
    "General Provisions",
]


def _default_clauses(doc_type: str) -> list[str]:
    defaults = {
        "Employment": [
            "Compensation", "Termination", "Non-Compete",
            "Confidentiality", "IP Assignment", "Governing Law",
        ],
        "Lease": [
            "Rent & Payment", "Lease Duration", "Security Deposit",
            "Maintenance", "Termination", "Governing Law",
        ],
        "MSA": [
            "Service Scope (SOW)", "Payment Terms", "IP Ownership",
            "Confidentiality (NDA)", "Limitation of Liability", "Governing Law",
        ],
    }
    return defaults.get(doc_type, UNIVERSAL_DEFAULT_CLAUSES)


def _parse_parties(text: str, doc_type: str) -> list[PartyInput]:
    """Parse party lines like 'Name | Role | company'."""
    parties = []
    for line in text.strip().split("\n"):
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 3:
            entity = "company" if "company" in parts[2].lower() else "individual"
            parties.append(PartyInput(name=parts[0], role=parts[1], entity_type=entity))
        elif len(parts) == 2:
            parties.append(PartyInput(name=parts[0], role=parts[1], entity_type="company"))
    return parties if len(parties) >= 2 else []

