"""
LegalMind — Playbook Handler

Handles document upload for playbook-based risk analysis.
Extracts clauses structurally before sending to playbook agent (Fix #5).
"""

from __future__ import annotations

import json
from pathlib import Path

import chainlit as cl
import structlog

from legalmind.agents.playbook_agent import playbook_agent
from legalmind.ingestion.extractor import extract_clauses
from legalmind.ingestion.parser import classify_document_type, parse_upload
from legalmind.ui.utils import format_findings_table

logger = structlog.get_logger()


async def handle_playbook_message(msg: cl.Message):
    """Entry point from orchestrator — ask for file upload."""
    await cl.Message(
        content=(
            "🔍 **Upload a contract to check against playbook rules!**\n\n"
            "Drag & drop or click the 📎 button to upload a **PDF** or **DOCX** file.\n"
            "I'll analyze it against standard risk rules for the detected document type and jurisdiction."
        ),
    ).send()


async def handle_playbook_file(file_el):
    """Handle playbook file check — called after user picks action."""
    deps = cl.user_session.get("deps")
    session_id = cl.user_session.get("session_id")
    deps.session_id = session_id
    filename = file_el.name or "uploaded_file"

    await cl.Message(content=f"🔍 Running playbook risk check on **{filename}**...").send()

    try:
        # Step 1: Parse document
        async with cl.Step(name="📄 Parsing Document", type="tool") as step:
            from legalmind.ui.handlers.ingest import _read_file_content
            file_content = _read_file_content(file_el)
            text = await parse_upload(file_content, filename)
            step.output = f"Extracted {len(text):,} characters"

        # Step 2: Classify
        async with cl.Step(name="🔍 Classifying Document", type="tool") as step:
            doc_type = await classify_document_type(text, deps.openai_client)
            step.output = f"Detected: **{doc_type}**"

        # Fix #5: Extract clauses structurally before sending to agent
        async with cl.Step(name="📋 Extracting Clauses", type="tool") as step:
            extraction = await extract_clauses(text, doc_type, deps.openai_client)
            clauses = extraction.get("clauses", [])
            step.output = f"Extracted {len(clauses)} clauses"

        # Step 4: Load playbook rules (priority: session > Neo4j > default files)
        async with cl.Step(name="📚 Loading Playbook Rules", type="tool") as step:
            playbook_context, playbook_source = await _load_playbook_rules(
                doc_type, deps
            )
            step.output = f"Loaded rules from: {playbook_source}"

        # Step 5: Run playbook agent with structured clauses
        async with cl.Step(name="⚖️ Analyzing Compliance", type="tool") as step:
            # Build structured prompt with extracted clauses
            clauses_text = "\n\n".join(
                f"**Clause {i+1}: {c.get('clause_type', 'Unknown')}** "
                f"(Risk: {c.get('risk_level', 'unknown')})\n{c.get('text', '')}"
                for i, c in enumerate(clauses)
            )

            prompt = (
                f"Analyze this {doc_type} document against the following playbook rules.\n\n"
                f"**Extracted Clauses ({len(clauses)} total):**\n{clauses_text}\n\n"
                f"**Playbook Rules:**\n{playbook_context}\n\n"
                f"Check each clause against applicable rules. "
                f"Also check if any required clauses are missing."
            )
            result = await playbook_agent.run(prompt, deps=deps)
            report = result.output
            step.output = f"Found {len(report.findings)} findings"

        # Display results
        findings_list = [
            f.model_dump() if hasattr(f, "model_dump") else f
            for f in report.findings
        ]
        findings_table = format_findings_table(findings_list)

        risk_icon = {
            "LOW": "🟢", "MEDIUM": "🟡", "HIGH": "🟠", "CRITICAL": "🔴",
        }.get(report.overall_risk, "⚪")

        missing_text = ""
        if report.missing_required_clauses:
            missing_list = ", ".join(report.missing_required_clauses)
            missing_text = f"\n**⚠️ Missing Required Clauses:** {missing_list}\n"

        recommended_text = ""
        if report.recommended_additions:
            rec_list = ", ".join(report.recommended_additions)
            recommended_text = f"\n**💡 Recommended Additions:** {rec_list}\n"

        await cl.Message(
            content=(
                f"## {risk_icon} Playbook Risk Report\n\n"
                f"**Document:** {filename}\n"
                f"**Type:** {doc_type}\n"
                f"**Playbook Source:** {playbook_source}\n"
                f"**Overall Risk:** {risk_icon} {report.overall_risk}\n"
                f"**Findings:** {len(findings_list)}\n"
                f"**Clauses Analyzed:** {len(clauses)}\n"
                f"{missing_text}"
                f"{recommended_text}\n"
                f"### Findings\n{findings_table}\n\n"
                f"### Summary\n{report.summary}"
            ),
        ).send()

        # Store action context for orchestrator memory
        cl.user_session.set("last_action",
            f"Completed playbook risk check on {filename} ({doc_type}), "
            f"risk={report.overall_risk}, findings={len(findings_list)}"
        )

    except Exception as e:
        logger.error("Playbook check failed", error=str(e))
        await cl.Message(
            content=f"❌ **Playbook check failed:** {e}\n\nPlease check the file format and try again.",
        ).send()


async def _load_playbook_rules(doc_type: str, deps) -> tuple[str, str]:
    """
    Load playbook rules with priority:
    1. Active in-memory playbook (from session, uploaded but not saved)
    2. Custom playbooks saved in Neo4j matching doc_type
    3. Default playbook JSON files

    Returns:
        Tuple of (formatted_rules_text, source_description)
    """
    # Priority 1: Check session for active in-memory playbook
    active_rules = cl.user_session.get("active_playbook_rules")
    active_name = cl.user_session.get("active_playbook_name")
    if active_rules:
        rules_text = "\n".join(
            f"- [{r.get('risk_flag', 'MEDIUM').upper()}] "
            f"{r.get('clause_type', 'Unknown')}: {r.get('description', '')}"
            for r in active_rules
        )
        # Clear after use so it doesn't persist across checks
        cl.user_session.set("active_playbook_rules", None)
        cl.user_session.set("active_playbook_name", None)
        return rules_text, f"In-memory playbook: {active_name}"

    # Priority 2: Check Neo4j for custom saved playbooks
    try:
        from legalmind.graph import queries

        async with deps.neo4j_driver.session(database=deps.neo4j_database) as session:
            result = await session.run(
                queries.GET_PLAYBOOKS_BY_TYPE,
                doc_type=doc_type,
                jurisdiction=None,
            )
            records = [record async for record in result]

            if records:
                all_rules = []
                sources = []
                for rec in records:
                    pb_name = rec["name"]
                    pb_source = rec["source"]
                    rules = rec["rules"]
                    sources.append(f"{pb_name} ({pb_source})")
                    for r in rules:
                        all_rules.append(
                            f"- [{(r.get('risk_flag') or 'MEDIUM').upper()}] "
                            f"{r.get('clause_type', 'Unknown')}: {r.get('description', '')}"
                        )

                if all_rules:
                    return "\n".join(all_rules), f"Saved playbook(s): {', '.join(sources)}"
    except Exception as e:
        logger.warning("Failed to load playbooks from Neo4j, falling back to defaults", error=str(e))

    # Priority 3: Fall back to default playbook files
    rules_text = _load_default_playbook(doc_type)
    return rules_text, "Default playbook files"


def _load_default_playbook(doc_type: str) -> str:
    """Load default playbook rules for the given document type."""
    playbook_dir = Path(__file__).parent.parent.parent / "playbooks"
    patterns = [
        f"default_{doc_type.lower()}_ng.json",
        f"default_{doc_type.lower()}_us.json",
        f"default_{doc_type.lower()}_uk.json",
    ]
    for pattern in patterns:
        path = playbook_dir / pattern
        if path.exists():
            data = json.loads(path.read_text())
            rules = data.get("rules", [])
            return "\n".join(
                f"- [{r.get('risk_flag', 'MEDIUM').upper()}] "
                f"{r.get('clause_type', 'Unknown')}: {r.get('description', '')}"
                for r in rules
            )
    return "No default playbook rules found. Using general compliance checks."
