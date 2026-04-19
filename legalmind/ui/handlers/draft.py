"""
LegalMind — Draft Handler

Runs the draft agent pipeline, handles regulatory conflicts via action buttons,
and delivers the final DOCX file.

Includes conflict resolution UI (Fix #3).
"""

from __future__ import annotations

import chainlit as cl
import structlog

from legalmind.agents.draft_agent import create_draft_agent, register_draft_tools, review_draft_against_template
from legalmind.agents.tools.conflict_tools import flag_regulatory_conflicts
from legalmind.intake.input_package import ValidatedInputPackage
from legalmind.output.formatter import format_draft_to_docx
from legalmind.output.compliance_log import generate_compliance_log

logger = structlog.get_logger()


async def handle_draft_message(msg: cl.Message):
    """Entry from message router — redirect to intake for guided form."""
    # Fix #8: Send a fresh prompt instead of passing the original message
    cl.user_session.set("mode", "intake")
    cl.user_session.set("intake_state", None)  # Force fresh start
    from legalmind.ui.handlers.intake import handle_intake_message

    await handle_intake_message(msg)


async def handle_draft_generation(package: ValidatedInputPackage):
    """Run the draft agent pipeline with a finalized input package."""
    deps = cl.user_session.get("deps")
    session_id = cl.user_session.get("session_id")
    deps.session_id = session_id
    deps.input_package = package

    await cl.Message(content="⚙️ Starting draft generation pipeline...").send()

    try:
        # Step 1: Setup
        async with cl.Step(name="🔧 Setting Up Draft Agent", type="tool") as step:
            agent = create_draft_agent(package.jurisdiction)
            agent = register_draft_tools(agent)
            step.output = f"Agent configured for {package.jurisdiction}"

        # Step 2: Compose draft
        async with cl.Step(name="✍️ Composing Document", type="tool") as step:
            prompt = _build_draft_prompt(package)
            result = await agent.run(prompt, deps=deps)
            draft = result.output
            step.output = f"Generated {len(draft.clauses)} clauses"

        # Step 2.5: LLM-powered review — compare draft against template
        async with cl.Step(name="🔍 Reviewing Draft Against Template", type="tool") as step:
            try:
                original_draft_dict = draft.model_dump()

                # Find template doc_id from session
                session_docs = cl.user_session.get("session_docs") or []
                template_docs = [d for d in session_docs if d.get("is_template")]
                template_doc_id = template_docs[0].get("doc_id") if template_docs else None

                # LLM review: compare draft against full template text
                reviewed_draft = await review_draft_against_template(
                    deps=deps,
                    draft_dict=original_draft_dict,
                    template_doc_id=template_doc_id,
                )

                if reviewed_draft is not None:
                    draft = reviewed_draft
                    step.output = f"Draft reviewed and corrected ({len(draft.clauses)} clauses)"
                    logger.info(
                        "LLM draft review applied",
                        parties=len(draft.parties),
                        clauses=len(draft.clauses),
                    )
                else:
                    step.output = "Review skipped (no template text available)"
            except Exception as e:
                logger.warning("Draft review failed, continuing without review", error=str(e))
                step.output = "Review skipped (non-critical)"

        # Fix #3: Conflict detection
        draft_dict = draft.model_dump()
        conflict_report = None

        async with cl.Step(name="⚖️ Checking Regulatory Compliance", type="tool") as step:
            try:
                draft_clauses = [{"type": c.clause_type, "text": c.text} for c in draft.clauses]
                conflict_report = await flag_regulatory_conflicts(
                    deps=deps,
                    draft_clauses=draft_clauses,
                    regulations_context=f"Draft for {package.jurisdiction} {package.doc_type}",
                )
                step.output = f"Found {conflict_report.total_conflicts} conflicts"
            except Exception as e:
                logger.warning("Conflict check failed, continuing", error=str(e))
                step.output = "Conflict check skipped (non-critical)"

        # Fix #3: If conflicts found, show them and ask user to resolve
        if conflict_report and conflict_report.total_conflicts > 0:
            # Store draft for later finalization
            cl.user_session.set("pending_draft", draft)
            cl.user_session.set("pending_draft_dict", draft_dict)
            cl.user_session.set("pending_package", package)
            cl.user_session.set("pending_conflict_report", conflict_report)

            findings_text = ""
            for i, f in enumerate(conflict_report.findings, 1):
                severity_icon = {
                    "CRITICAL": "🔴",
                    "HIGH": "🟠",
                    "MEDIUM": "🟡",
                    "LOW": "🟢",
                }.get(f.severity, "⚪")
                findings_text += (
                    f"\n**{i}. {severity_icon} {f.severity}** — {f.clause_type}\n"
                    f"> {f.conflict_description}\n"
                    f"> **Fix:** {f.recommended_fix}\n"
                )

            can_proceed = conflict_report.can_finalize
            actions = [
                cl.Action(
                    name="conflict_action",
                    payload={"action": "accept"},
                    label="✅ Accept & Finalize Anyway",
                ),
                cl.Action(
                    name="conflict_action",
                    payload={"action": "apply_fixes"},
                    label="🔧 Apply Recommended Fixes",
                ),
                cl.Action(
                    name="conflict_action",
                    payload={"action": "dismiss"},
                    label="❌ Dismiss & Cancel",
                ),
            ]

            warning = ""
            if not can_proceed:
                warning = (
                    "\n\n> [!CAUTION]\n"
                    "> There are **CRITICAL** conflicts. "
                    "Accepting without fixes is not recommended.\n"
                )

            await cl.Message(
                content=(
                    f"## ⚠️ Regulatory Conflicts Found\n\n"
                    f"**{conflict_report.total_conflicts}** conflict(s) detected "
                    f"({conflict_report.critical_count} critical):"
                    f"{findings_text}"
                    f"{warning}\n"
                    f"**How would you like to proceed?**"
                ),
                actions=actions,
            ).send()
            return  # Wait for user action

        # No conflicts — show preview directly
        await _preview_draft(draft, draft_dict, package, conflict_report)

    except Exception as e:
        logger.error("Draft generation failed", error=str(e))
        await cl.Message(
            content=f"❌ **Draft generation failed:** {e}\n\nPlease try again or adjust your requirements.",
        ).send()
        cl.user_session.set("mode", None)


# ============================================================
# Conflict Resolution Action Callbacks (Fix #3)
# ============================================================


@cl.action_callback("conflict_action")
async def on_conflict_action(action: cl.Action):
    """Handle user's choice for conflict resolution."""
    choice = action.payload["action"]
    draft = cl.user_session.get("pending_draft")
    draft_dict = cl.user_session.get("pending_draft_dict")
    package = cl.user_session.get("pending_package")
    conflict_report = cl.user_session.get("pending_conflict_report")

    if not draft or not package:
        await cl.Message(content="No pending draft found. Please start over.").send()
        return

    if choice == "dismiss":
        cl.user_session.set("mode", None)
        cl.user_session.set("pending_draft", None)
        cl.user_session.set("pending_package", None)
        cl.user_session.set("pending_conflict_report", None)
        await cl.Message(content="Draft cancelled. How can I help?").send()
        return

    if choice == "accept":
        await cl.Message(content="⚠️ Proceeding with existing draft despite conflicts...").send()
        await _preview_draft(draft, draft_dict, package, conflict_report)

    elif choice == "apply_fixes":
        await cl.Message(content="🔧 Applying recommended fixes and regenerating...").send()
        # Re-run draft with conflict fixes applied - EFFICIENT MODE
        try:
            deps = cl.user_session.get("deps")
            agent = create_draft_agent(package.jurisdiction)
            agent = register_draft_tools(agent)

            # Use efficient fix-only prompt (avoids re-running template search)
            prompt = _build_fix_only_prompt(package, draft, conflict_report.findings)
            result = await agent.run(prompt, deps=deps)
            new_draft = result.output

            # LLM review after fix to catch remaining gaps
            try:
                original_draft_dict = new_draft.model_dump()
                session_docs = cl.user_session.get("session_docs") or []
                template_docs = [d for d in session_docs if d.get("is_template")]
                template_doc_id = template_docs[0].get("doc_id") if template_docs else None

                reviewed_draft = await review_draft_against_template(
                    deps=deps,
                    draft_dict=original_draft_dict,
                    template_doc_id=template_doc_id,
                )

                if reviewed_draft is not None:
                    new_draft = reviewed_draft
                    logger.info("Post-fix LLM review applied", clauses=len(new_draft.clauses))
            except Exception as review_err:
                logger.warning("Post-fix review failed, continuing", error=str(review_err))

            new_draft_dict = new_draft.model_dump()

            await _preview_draft(new_draft, new_draft_dict, package, conflict_report)

        except Exception as e:
            logger.error("Re-draft failed", error=str(e))
            await cl.Message(
                content=f"❌ **Re-draft failed:** {e}\n\nFinalizing with original draft.",
            ).send()
            await _preview_draft(draft, draft_dict, package, conflict_report)

    # NOTE: Do NOT clean up pending state here — _preview_draft stores
    # the new draft in session for the preview action buttons to use.
    # Cleanup happens inside on_draft_preview_action (download path).


# ============================================================
# Preview & Finalization
# ============================================================


async def _preview_draft(draft, draft_dict, package, conflict_report):
    """Show the user a markdown preview of the drafted document and ask for next steps."""
    # Store state for finalization or revision
    cl.user_session.set("pending_draft", draft)
    cl.user_session.set("pending_draft_dict", draft_dict)
    cl.user_session.set("pending_package", package)
    cl.user_session.set("pending_conflict_report", conflict_report)

    # Build markdown preview
    preview_md = f"# {draft.title}\n\n"

    # Preamble (Bug 1 fix)
    if hasattr(draft, "preamble") and draft.preamble:
        preview_md += f"{draft.preamble}\n\n"

    # Parties
    if draft.parties:
        preview_md += "**PARTIES**\n\n"
        for party in draft.parties:
            name = party.get("name", "Unknown") if isinstance(party, dict) else str(party)
            role = party.get("role", "") if isinstance(party, dict) else ""
            entity = party.get("entity_type", "") if isinstance(party, dict) else ""
            preview_md += f"- **{name}** ({role}, {entity})\n"
        preview_md += "\n"

    # Defined Terms
    if draft.defined_terms:
        preview_md += "**DEFINITIONS**\n\n"
        for term, definition in draft.defined_terms.items():
            preview_md += f'- **"{term}"** means {definition}\n'
        preview_md += "\n"

    # Clauses
    for clause in draft.clauses:
        preview_md += f"**{clause.section_number} {clause.title}**\n\n{clause.text}\n\n"

    actions = [
        cl.Action(
            name="draft_preview_action",
            payload={"action": "download"},
            label="📥 Download DOCX",
        ),
        cl.Action(
            name="draft_preview_action",
            payload={"action": "revise"},
            label="✍️ Request Changes",
        ),
    ]

    await cl.Message(
        content=(
            f"## 📄 Draft Preview\n\n"
            f"Review the drafted text below. You can download the final Word Document to edit it yourself, "
            f"or ask me to make revisions right here.\n\n"
            f"---\n\n"
            f"{preview_md}\n"
            f"---\n"
        ),
        actions=actions,
    ).send()


@cl.action_callback("draft_preview_action")
async def on_draft_preview_action(action: cl.Action):
    """Handle user's choice after previewing the draft."""
    choice = action.payload["action"]
    draft = cl.user_session.get("pending_draft")
    draft_dict = cl.user_session.get("pending_draft_dict")
    package = cl.user_session.get("pending_package")
    conflict_report = cl.user_session.get("pending_conflict_report")

    if not draft or not package:
        await cl.Message(content="No pending draft found. Please start over.").send()
        return

    if choice == "download":
        # Generate DOCX and deliver
        await cl.Message(content="📥 Processing your document for download...").send()
        await _finalize_draft(draft, draft_dict, package, conflict_report)
        # Clear state
        cl.user_session.set("pending_draft", None)
        cl.user_session.set("pending_draft_dict", None)
        cl.user_session.set("pending_package", None)
        cl.user_session.set("pending_conflict_report", None)

    elif choice == "revise":
        # Enter revision mode
        cl.user_session.set("mode", "revising")
        await cl.Message(
            content="✍️ What changes would you like to make to the draft? (e.g. 'Change the notice period to 60 days' or 'Make the liability clause more aggressive')"
        ).send()


async def handle_revision_message(msg: cl.Message):
    """Processes user feedback on the previewed draft and updates it."""
    draft = cl.user_session.get("pending_draft")
    package = cl.user_session.get("pending_package")
    conflict_report = cl.user_session.get("pending_conflict_report")
    deps = cl.user_session.get("deps")

    if not draft or not package:
        await cl.Message(content="No pending draft found. Please start over.").send()
        cl.user_session.set("mode", None)
        return

    await cl.Message(content="⚙️ Applying your revisions...").send()

    try:
        agent = create_draft_agent(package.jurisdiction)
        agent = register_draft_tools(agent)

        prompt = (
            f"You are revising an existing drafted {package.doc_type}.\n\n"
            f"CURRENT DRAFT CONTENT (JSON):\n"
            f"{draft.model_dump_json(indent=2)}\n\n"
            f"USER REVISION REQUEST:\n"
            f"{msg.content}\n\n"
            f"Apply the user's requested changes to the current draft content. "
            f"Return the newly updated complete document."
        )

        async with cl.Step(name="✍️ Updating Document", type="tool") as step:
            result = await agent.run(prompt, deps=deps)
            new_draft = result.output
            new_draft_dict = new_draft.model_dump()
            step.output = "Revision complete. Preparing new preview."

        # Show the updated preview
        cl.user_session.set("mode", None)  # Clear revising mode
        await _preview_draft(new_draft, new_draft_dict, package, conflict_report)

    except Exception as e:
        logger.error("Draft revision failed", error=str(e))
        await cl.Message(content=f"❌ **Revision failed:** {e}\n\nPlease try again.").send()


async def _finalize_draft(draft, draft_dict, package, conflict_report):
    """Generate DOCX and compliance log, deliver to user."""
    try:
        # Format DOCX
        async with cl.Step(name="📄 Generating DOCX", type="tool") as step:
            docx_path = format_draft_to_docx(draft_dict)
            step.output = f"Saved to `{docx_path}`"

        # Compliance log
        async with cl.Step(name="📋 Generating Compliance Log", type="tool") as step:
            # Bug 2 fix: convert ConflictReport pydantic model to dict
            conflict_report_dict = (
                conflict_report.model_dump()
                if conflict_report and hasattr(conflict_report, "model_dump")
                else conflict_report
            )
            compliance_log = generate_compliance_log(
                draft_doc=draft_dict,
                conflict_report=conflict_report_dict,
                playbook_report=None,
            )
            step.output = "Compliance log generated"

        # Deliver results
        elements = []
        if docx_path:
            elements.append(
                cl.File(
                    name=f"{package.doc_type}_draft.docx",
                    path=docx_path,
                    display="inline",
                )
            )

        conflict_note = ""
        if conflict_report and conflict_report.total_conflicts > 0:
            conflict_note = (
                f"\n**Conflicts:** {conflict_report.total_conflicts} detected "
                f"({conflict_report.critical_count} critical)\n"
            )

        await cl.Message(
            content=(
                f"## ✅ Draft Complete!\n\n"
                f"**Document Type:** {package.doc_type}\n"
                f"**Jurisdiction:** {package.jurisdiction}\n"
                f"**Clauses:** {len(draft.clauses)}\n"
                f"{conflict_note}\n"
                f"Your document is ready for download. 📥"
            ),
            elements=elements,
        ).send()

    except Exception as e:
        logger.error("Draft finalization failed", error=str(e))
        await cl.Message(
            content=f"❌ **Finalization failed:** {e}",
        ).send()

    cl.user_session.set("mode", None)


# ============================================================
# Prompt Builder
# ============================================================


def _build_draft_prompt(pkg: ValidatedInputPackage) -> str:
    """Build a structured draft composition prompt with labeled context sections."""
    parties_text = "\n".join(f"  - {p.name} ({p.role}, {p.entity_type})" for p in pkg.parties)
    clauses_text = ", ".join(pkg.clause_requirements)

    eff_date = pkg.effective_date or "To be determined"
    duration = f"{pkg.duration_months} months" if pkg.duration_months else "Ongoing"

    # Check for template style in session
    style_section = ""
    session_docs = cl.user_session.get("session_docs") or []
    template_docs = [d for d in session_docs if d.get("is_template")]
    if template_docs:
        style_section = (
            f"\n## TEMPLATE REFERENCE\n"
            f"The following template documents have been uploaded to the graph and are available:\n"
        )
        for i, td in enumerate(template_docs, 1):
            doc_id = td.get("doc_id")
            fname = td.get("filename", "Unknown")
            dtype = td.get("doc_type", "Unknown")
            if doc_id:
                style_section += f"  {i}) \"{fname}\" (Type: {dtype}) -> doc_id: '{doc_id}'\n"

        style_section += (
            f"\nIf any of the above templates match the contract being drafted, "
            f"use the get_template_style_tool with its doc_id to retrieve its formatting style.\n"
            f"Match the selected template's preamble, numbering, tone, and paragraph structure.\n"
        )

    return f"""## CONTRACT SPECIFICATIONS
Document Type: {pkg.doc_type}
Jurisdiction: {pkg.jurisdiction}
Governing Law: {pkg.governing_law}
Effective Date: {eff_date}
Duration: {duration}

Parties:
{parties_text}

Required Clause Types: {clauses_text}
Risk Preference: {pkg.risk_preference}

{f"Special Instructions: {pkg.special_instructions}" if pkg.special_instructions else ""}
{style_section}
## DRAFTING INSTRUCTIONS
1. Use the get_clause_templates_tool for EACH required clause type to retrieve existing examples.
   These examples come from previously ingested documents — adapt their language and structure.
2. If a TEMPLATE REFERENCE is provided above, call get_template_style_tool to retrieve the formatting style.
   Match the template's preamble format, section numbering, recitals pattern, and legal tone.
3. Each clause MUST be 2-4 substantial paragraphs of formal, enforceable legal language.
   Include protections, contingencies, defined terms, exceptions, and remedies.
4. Use web_search_tool to check current regulations in {pkg.jurisdiction} for high-risk clauses.
5. Ensure all cross-references resolve to real sections and all defined terms are consistent.
6. Populate the 'preamble' field with introductory text including recitals (WHEREAS clauses),
   party identification, effective date context, and the operative "NOW THEREFORE" clause.
   Do NOT put this content in the clauses array — it belongs in the preamble field only.
"""


def _build_fix_only_prompt(
    pkg: ValidatedInputPackage,
    existing_draft: "DraftDocument",
    conflict_fixes: list,
) -> str:
    """Build a minimal prompt for applying conflict fixes without re-running full template search.

    This ONLY provides the existing draft with fix instructions - much faster than full regeneration.
    """
    parties_text = "\n".join(
        f"  - {p.get('name', 'Unknown')} ({p.get('role', '')}, {p.get('entity_type', '')})"
        for p in existing_draft.parties
    )

    clauses_text = "\n".join(
        f"Section {c.section_number}: {c.clause_type}\n{c.text}\n" for c in existing_draft.clauses
    )

    fix_instructions = "\n".join(f"- {f.clause_type}: {f.recommended_fix}" for f in conflict_fixes)

    return f"""## EXISTING DRAFT (DO NOT REGENERATE - JUST APPLY FIXES)
Document Type: {pkg.doc_type}
Jurisdiction: {pkg.jurisdiction}
Governing Law: {pkg.governing_law}

Parties:
{parties_text}

Current Clauses ({len(existing_draft.clauses)} total):
{clauses_text}

Preamble:
{existing_draft.preamble}

Raw Defined Terms:
{existing_draft.defined_terms}

## REQUIRED FIXES (Apply these changes to the existing draft)
MUST apply these fixes to the EXISTING draft below. Keep all other clauses unchanged.

{fix_instructions}

## FIXING INSTRUCTIONS
1. Only modify the clauses that need fixing based on the REQUIRED FIXES above
2. Keep all other clauses EXACTLY as they are in the existing draft
3. Do NOT re-search for templates - use the existing clause text as base
4. Do NOT change the preamble unless explicitly required by fixes
5. Keep section numbers SEQUENTIAL (1, 2, 3, 4...) - do not skip or duplicate numbers
6. Maintain the same formatting and tone as the existing draft
7. If a fix requires adding a new clause, add it at the end with sequential numbering

## OUTPUT REQUIREMENTS
- Return the complete revised DraftDocument with ALL clauses (not just fixed ones)
- The preamble, parties, and defined_terms should remain as in the existing draft EXCEPT where fixes require changes
- Each clause MUST have: section_number (sequential), title, clause_type, and text (2-4 paragraphs)
"""
