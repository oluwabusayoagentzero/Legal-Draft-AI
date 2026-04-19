"""
LegalMind — Playbook Upload Handler (Document → Playbook)

Handles uploading PDF/DOCX files as playbooks.
Flow: Parse document → LLM extraction → Jurisdiction check → Mandatory review → Duplicate check → Save.
"""

from __future__ import annotations

import chainlit as cl
import structlog

logger = structlog.get_logger()

# Jurisdictions that trigger a user prompt when detected
_UNCERTAIN_JURISDICTIONS = {None, "", "General", "Unknown", "N/A", "Not specified"}

_JURISDICTION_OPTIONS = [
    ("🇳🇬", "Nigeria"),
    ("🇺🇸", "United States"),
    ("🇬🇧", "United Kingdom"),
    ("🇪🇺", "European Union"),
    ("🌍", "General"),
]

_RISK_ICONS = {
    "CRITICAL": "🔴",
    "HIGH": "🟠",
    "MEDIUM": "🟡",
    "LOW": "🟢",
}

_RULE_TYPE_ICONS = {
    "MUST_INCLUDE": "✅",
    "MUST_NOT_INCLUDE": "🚫",
    "PREFERRED": "💡",
    "NEGOTIATE": "⚖️",
}


async def handle_upload_playbook(file_el):
    """
    Main entry point: extract playbook rules from a PDF/DOCX file.

    Steps:
    1. Parse document + LLM extraction
    2. Jurisdiction confirmation (if uncertain)
    3. Mandatory review screen
    4. On confirm → duplicate check → save
    """
    filename = file_el.name or "uploaded_file"
    deps = cl.user_session.get("deps")

    await cl.Message(
        content=f"📋 **Extracting playbook rules from** **{filename}**...\n\n"
        "This uses an LLM to identify legal rules, clause types, and risk levels."
    ).send()

    try:
        # Step 1: Read file content and extract via LLM
        extracted_data = await _extract_playbook_from_document(file_el, deps)

        if not extracted_data:
            await cl.Message(
                content="❌ **Extraction failed.** Could not parse playbook rules from this document.",
            ).send()
            return

        rules = extracted_data.get("rules", [])
        if not rules:
            await cl.Message(
                content="⚠️ **No rules extracted.**\n\n"
                "The LLM could not identify any structured rules in this document. "
                "This may not be a suitable playbook source.\n\n"
                "Try uploading a document that contains explicit legal rules, standards, or compliance requirements.",
            ).send()
            return

        # Store extraction context for later use
        extracted_data["_source_filename"] = filename
        cl.user_session.set("pending_playbook_extraction", extracted_data)

        # Step 2: Check jurisdiction confidence
        jurisdiction = extracted_data.get("jurisdiction")
        if jurisdiction in _UNCERTAIN_JURISDICTIONS:
            await _prompt_jurisdiction_selection(extracted_data)
            return

        # Step 3: Show review screen directly
        await _show_review_screen(extracted_data)

    except Exception as e:
        logger.error("Playbook extraction failed", error=str(e), filename=filename)
        await cl.Message(
            content=f"❌ **Playbook extraction failed:** {e}\n\n"
            "Please ensure the file is a valid PDF or DOCX document.",
        ).send()


async def _extract_playbook_from_document(file_el, deps) -> dict | None:
    """Parse the document and extract playbook rules via LLM."""
    from legalmind.ingestion.playbook_parser import parse_playbook_document

    filename = file_el.name or "uploaded_file"

    async with cl.Step(name="📄 Parsing Document", type="tool") as step:
        from legalmind.ui.handlers.ingest import _read_file_content
        file_content = _read_file_content(file_el)
        step.output = f"Read {len(file_content):,} bytes"

    async with cl.Step(name="🤖 Extracting Rules via LLM", type="tool") as step:
        result = await parse_playbook_document(
            file_content=file_content,
            filename=filename,
            openai_client=deps.openai_client,
        )

        rules_count = len(result.get("rules", []))
        pb_name = result.get("playbook_name", "Unknown")
        step.output = f"Extracted **{rules_count}** rules — Playbook: {pb_name}"

    return result


async def _prompt_jurisdiction_selection(extracted_data: dict):
    """Prompt user to select jurisdiction when detection is uncertain."""
    detected = extracted_data.get("jurisdiction") or "Not detected"

    actions = [
        cl.Action(
            name="playbook_jurisdiction",
            payload={"jurisdiction": jurisdiction},
            label=f"{flag} {jurisdiction}",
        )
        for flag, jurisdiction in _JURISDICTION_OPTIONS
    ]

    await cl.Message(
        content=(
            f"🌍 **Jurisdiction Detection**\n\n"
            f"We couldn't confidently detect the jurisdiction from this document.\n"
            f"Detected value: **{detected}**\n\n"
            f"Please select the correct jurisdiction:"
        ),
        actions=actions,
    ).send()


async def _show_review_screen(extracted_data: dict):
    """Display mandatory review screen with extracted playbook data."""
    pb_name = extracted_data.get("playbook_name", "Untitled Playbook")
    doc_type = extracted_data.get("doc_type", "General")
    jurisdiction = extracted_data.get("jurisdiction", "Not specified")
    rules = extracted_data.get("rules", [])
    filename = extracted_data.get("_source_filename", "unknown")

    # Build rules table
    rules_table = _format_rules_review_table(rules)

    await cl.Message(
        content=(
            f"## 📋 Playbook Review — Mandatory Confirmation\n\n"
            f"Rules extracted from **{filename}**. Please review before saving.\n\n"
            f"---\n\n"
            f"| Field | Value |\n"
            f"|-------|-------|\n"
            f"| **Playbook Name** | {pb_name} |\n"
            f"| **Document Type** | {doc_type} |\n"
            f"| **Jurisdiction** | {jurisdiction} |\n"
            f"| **Rules Extracted** | {len(rules)} |\n\n"
            f"---\n\n"
            f"### Extracted Rules\n\n"
            f"{rules_table}\n\n"
            f"---\n\n"
            f"**⚠️ Please review the rules above.** Confirm to save this playbook to the database."
        ),
        actions=[
            cl.Action(
                name="playbook_review",
                payload={"action": "confirm"},
                label="✅ Confirm & Save",
            ),
            cl.Action(
                name="playbook_review",
                payload={"action": "cancel"},
                label="❌ Cancel",
            ),
        ],
    ).send()


def _format_rules_review_table(rules: list[dict]) -> str:
    """Format extracted rules as a markdown table for the review screen."""
    if not rules:
        return "_No rules extracted._"

    lines = [
        "| # | Type | Clause Type | Description | Risk |",
        "|---|------|-------------|-------------|------|",
    ]

    for i, rule in enumerate(rules, 1):
        rule_type = rule.get("rule_type", "PREFERRED")
        clause_type = rule.get("clause_type", "Unknown")
        description = rule.get("description", "—")
        risk_flag = rule.get("risk_flag", "MEDIUM").upper()

        type_icon = _RULE_TYPE_ICONS.get(rule_type, "📌")
        risk_icon = _RISK_ICONS.get(risk_flag, "⚪")

        # Truncate long descriptions for table readability
        desc_display = description if len(description) <= 100 else description[:97] + "..."

        lines.append(
            f"| {i} | {type_icon} {rule_type} | {clause_type} | {desc_display} | {risk_icon} {risk_flag} |"
        )

    return "\n".join(lines)


async def handle_jurisdiction_selected(jurisdiction: str):
    """Called when user selects a jurisdiction from the prompt."""
    extracted_data = cl.user_session.get("pending_playbook_extraction")
    if not extracted_data:
        await cl.Message(content="⚠️ No pending playbook extraction found.").send()
        return

    # Update jurisdiction and proceed to review
    extracted_data["jurisdiction"] = jurisdiction
    cl.user_session.set("pending_playbook_extraction", extracted_data)

    await cl.Message(
        content=f"🌍 Jurisdiction set to **{jurisdiction}**."
    ).send()

    await _show_review_screen(extracted_data)


async def handle_review_confirm():
    """Called when user confirms the playbook review — check duplicates and save."""
    extracted_data = cl.user_session.get("pending_playbook_extraction")
    if not extracted_data:
        await cl.Message(content="⚠️ No pending playbook extraction found.").send()
        return

    deps = cl.user_session.get("deps")
    filename = extracted_data.get("_source_filename", "unknown")
    pb_name = extracted_data.get("playbook_name", "Untitled Playbook")
    doc_type = extracted_data.get("doc_type", "General")
    jurisdiction = extracted_data.get("jurisdiction")
    rules = extracted_data.get("rules", [])

    # Assign rule_ids if not present
    from uuid import uuid4
    for rule in rules:
        if "rule_id" not in rule:
            rule["rule_id"] = str(uuid4())

    try:
        # Step 1: Check for duplicates
        from legalmind.ingestion.graph_writer import find_duplicate_playbook

        duplicate = await find_duplicate_playbook(
            neo4j_driver=deps.neo4j_driver,
            playbook_name=pb_name,
            doc_type=doc_type,
            jurisdiction=jurisdiction,
            database=deps.neo4j_database,
        )

        if duplicate:
            # Store for later use by the duplicate handler
            cl.user_session.set("pending_playbook_save_data", extracted_data)

            await cl.Message(
                content=(
                    f"⚠️ **A similar playbook already exists!**\n\n"
                    f"**Existing Playbook:**\n"
                    f"│ 📋 Name: **{duplicate['name']}**\n"
                    f"│ 📄 Type: {duplicate['doc_type']} | 🌍 Jurisdiction: {duplicate['jurisdiction'] or 'Not specified'}\n"
                    f"│ 📏 Version: {duplicate['version']} | 📝 Rules: {duplicate['rule_count']}\n\n"
                    f"**New Playbook (from {filename}):**\n"
                    f"│ 📋 Name: **{pb_name}**\n"
                    f"│ 📄 Type: {doc_type} | 📝 Rules: {len(rules)}\n\n"
                    f"What would you like to do?"
                ),
                actions=[
                    cl.Action(
                        name="playbook_review",
                        payload={
                            "action": "use_existing",
                            "playbook_id": duplicate["playbook_id"],
                            "name": duplicate["name"],
                        },
                        label="📋 Use Existing Playbook",
                    ),
                    cl.Action(
                        name="playbook_review",
                        payload={
                            "action": "replace",
                            "old_playbook_id": duplicate["playbook_id"],
                        },
                        label="🔄 Replace Playbook",
                    ),
                    cl.Action(
                        name="playbook_review",
                        payload={"action": "save_as_new"},
                        label="➕ Upload as New",
                    ),
                ],
            ).send()
            return

        # No duplicate → save directly
        await _save_playbook(extracted_data, deps)

    except Exception as e:
        logger.error("Playbook save failed", error=str(e))
        await cl.Message(
            content=f"❌ **Failed to save playbook:** {e}",
        ).send()
    finally:
        cl.user_session.set("pending_playbook_extraction", None)


async def handle_review_cancel():
    """Called when user cancels the playbook review."""
    cl.user_session.set("pending_playbook_extraction", None)
    cl.user_session.set("pending_playbook_save_data", None)

    await cl.Message(
        content="❌ **Playbook upload cancelled.** No data was saved."
    ).send()


async def handle_review_duplicate_action(action_payload: dict):
    """Handle duplicate resolution from the review flow."""
    choice = action_payload["action"]
    deps = cl.user_session.get("deps")
    extracted_data = cl.user_session.get("pending_playbook_save_data")

    if not extracted_data:
        await cl.Message(content="⚠️ No pending playbook data found.").send()
        return

    try:
        if choice == "use_existing":
            playbook_id = action_payload["playbook_id"]
            name = action_payload["name"]

            session_playbooks = cl.user_session.get("session_playbooks") or []
            session_playbooks.append({
                "playbook_id": playbook_id,
                "name": name,
                "source": "existing",
            })
            cl.user_session.set("session_playbooks", session_playbooks)

            await cl.Message(
                content=(
                    f"✅ **Using existing playbook:** {name}\n"
                    f"Playbook ID: `{playbook_id}`\n\n"
                    f"Upload a contract to run a playbook check against these rules."
                ),
            ).send()

        elif choice == "replace":
            old_playbook_id = action_payload["old_playbook_id"]

            from legalmind.ingestion.graph_writer import delete_playbook

            await delete_playbook(
                neo4j_driver=deps.neo4j_driver,
                playbook_id=old_playbook_id,
                database=deps.neo4j_database,
            )

            await cl.Message(
                content="🔄 **Old playbook deleted.** Saving the new version..."
            ).send()

            await _save_playbook(extracted_data, deps)

        elif choice == "save_as_new":
            await _save_playbook(extracted_data, deps)

    except Exception as e:
        logger.error("Playbook duplicate action failed", error=str(e))
        await cl.Message(
            content=f"❌ **Playbook operation failed:** {e}",
        ).send()
    finally:
        cl.user_session.set("pending_playbook_save_data", None)
        cl.user_session.set("pending_playbook_extraction", None)


async def _save_playbook(playbook_data: dict, deps):
    """Persist the playbook to Neo4j and update session."""
    from legalmind.ingestion.graph_writer import write_playbook_to_graph

    pb_name = playbook_data.get("playbook_name", playbook_data.get("name", "Untitled"))
    doc_type = playbook_data.get("doc_type", "General")
    jurisdiction = playbook_data.get("jurisdiction")
    rules = playbook_data.get("rules", [])
    filename = playbook_data.get("_source_filename", "unknown")

    async with cl.Step(name="💾 Saving to Neo4j", type="tool") as step:
        playbook_id = await write_playbook_to_graph(
            playbook_data, deps.neo4j_driver, deps.neo4j_database
        )
        step.output = f"Playbook ID: `{playbook_id}`"

    # Store in session
    session_playbooks = cl.user_session.get("session_playbooks") or []
    session_playbooks.append({
        "playbook_id": playbook_id,
        "name": pb_name,
        "doc_type": doc_type,
        "rules_count": len(rules),
        "source": "document",
    })
    cl.user_session.set("session_playbooks", session_playbooks)

    await cl.Message(
        content=(
            f"## ✅ Playbook Saved Successfully\n\n"
            f"**Source:** {filename}\n"
            f"**Name:** {pb_name}\n"
            f"**Document Type:** {doc_type}\n"
            f"**Jurisdiction:** {jurisdiction or 'Not specified'}\n"
            f"**Playbook ID:** `{playbook_id}`\n"
            f"**Rules Saved:** {len(rules)}\n\n"
            f"You can now upload a contract and run a **playbook check** against these rules."
        ),
    ).send()

    cl.user_session.set(
        "last_action",
        f"Uploaded document playbook: {pb_name} ({doc_type}), {len(rules)} rules, id={playbook_id}",
    )
