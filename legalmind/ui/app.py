"""
LegalMind — Chainlit Chat Application

Main entry point for the interactive chat UI.
Initializes backend services and routes messages to the appropriate handler.

Run:  chainlit run legalmind/ui/app.py --port 8001
"""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import asyncpg
import chainlit as cl
import httpx
import structlog
from dotenv import load_dotenv
from neo4j import AsyncGraphDatabase
from openai import AsyncOpenAI

# Load env before anything else
load_dotenv()

from legalmind.agents.dependencies import LegalMindDeps
from legalmind.agents.orchestrator import orchestrator_agent

logger = structlog.get_logger()

# ── Increase socket.io ping timeout to prevent disconnects during long LLM calls ──
# Chainlit's built-in socket.io server uses defaults of 25s interval / 20s timeout.
# When LLM API calls via OpenRouter take >20s, the client thinks the server is dead
# and reconnects — causing the visible "page reload". Increasing to 600s (10 min) fixes this.
try:
    from chainlit.server import sio as _sio

    _sio.ping_timeout = 600  # seconds (default: 20, was 120)
    _sio.ping_interval = 25  # seconds (default: 25, keep as-is)
    logger.info(
        "Socket.io ping timeout increased",
        ping_timeout=_sio.ping_timeout,
        ping_interval=_sio.ping_interval,
    )
except Exception as e:
    logger.warning("Could not patch socket.io ping timeout", error=str(e))

# ============================================================
# Globals
# ============================================================
_deps: LegalMindDeps | None = None

# Accepted file extensions
ACCEPTED_DOC_EXTENSIONS = {".pdf", ".docx", ".doc"}
ACCEPTED_PLAYBOOK_EXTENSIONS = {".json"}
ALL_ACCEPTED_EXTENSIONS = ACCEPTED_DOC_EXTENSIONS | ACCEPTED_PLAYBOOK_EXTENSIONS


# ============================================================
# Server Startup - Eager Backend Initialization
# ============================================================


@cl.on_app_startup
async def on_startup():
    """Initialize backend connections on server startup.

    This eliminates the cold-start delay on first user interaction.
    The server will fail to start if dependencies are unavailable.
    """
    logger.info("LegalMind server starting up...")
    try:
        deps = await get_or_create_deps()
        logger.info(
            "LegalMind backend initialized on startup",
            has_neo4j=deps.neo4j_driver is not None,
            has_pg_pool=deps.pg_pool is not None,
            has_openai=deps.openai_client is not None,
        )
    except Exception as e:
        logger.error("Failed to initialize backend on startup", error=str(e))
        raise


async def get_or_create_deps() -> LegalMindDeps:
    """Lazily initialize backend deps (once for the process)."""
    global _deps
    if _deps is not None:
        return _deps

    logger.info("Initializing LegalMind backend services...")

    # Neo4j
    neo4j_uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.getenv("NEO4J_USERNAME", "neo4j")
    neo4j_password = os.getenv("NEO4J_PASSWORD", "legalmind_secret")
    neo4j_database = os.getenv("NEO4J_DATABASE", "neo4j")
    neo4j_driver = AsyncGraphDatabase.driver(neo4j_uri, auth=(neo4j_user, neo4j_password))
    await neo4j_driver.verify_connectivity()
    logger.info("Neo4j connected", uri=neo4j_uri, database=neo4j_database)

    # PostgreSQL + pgvector
    database_url = os.getenv(
        "LEGALMIND_DATABASE_URL",
        "postgresql://postgres:legalmind_secret@localhost:5432/legalmind",
    )
    pg_pool = await asyncpg.create_pool(database_url, min_size=2, max_size=10)

    from legalmind.graph.vector_index import init_vector_store

    await init_vector_store(pg_pool)
    logger.info("PostgreSQL + pgvector initialized")

    # OpenAI (via OpenRouter)
    from legalmind.llm.router import create_openai_client

    openai_client = create_openai_client()
    logger.info("OpenAI client initialized (OpenRouter)")

    # HTTP client
    http_client = httpx.AsyncClient(timeout=30.0)

    _deps = LegalMindDeps(
        neo4j_driver=neo4j_driver,
        pg_pool=pg_pool,
        openai_client=openai_client,
        http_client=http_client,
        neo4j_database=neo4j_database,
    )
    logger.info("LegalMind backend ready")
    return _deps


# ============================================================
# Chat Lifecycle
# ============================================================


@cl.set_starters
async def starters():
    """Quick-action buttons shown when the chat starts."""
    return [
        cl.Starter(
            label="✍️ Draft a Contract",
            message="I want to draft a new legal contract.",
        ),
        cl.Starter(
            label="📄 Upload & Analyze",
            message="I want to upload and analyze a legal document.",
        ),
        cl.Starter(
            label="❓ Ask a Question",
            message="I have a question about a legal document.",
        ),
        cl.Starter(
            label="🔍 Playbook Risk Check",
            message="I want to run a playbook risk check on a contract.",
        ),
    ]


@cl.on_chat_start
async def on_chat_start():
    """Initialize session state when a new chat starts."""
    # Prevent duplicate welcome on reconnection during long LLM calls
    if cl.user_session.get("_session_initialized"):
        logger.info("Session already initialized, skipping duplicate welcome")
        return

    deps = await get_or_create_deps()

    # Fix #4: Create session_id once and reuse across messages
    session_id = str(uuid4())

    cl.user_session.set("deps", deps)
    cl.user_session.set("session_id", session_id)
    cl.user_session.set("mode", None)
    cl.user_session.set("intake_state", None)
    cl.user_session.set("session_docs", [])  # Track uploaded documents
    cl.user_session.set("session_playbooks", [])  # Track uploaded playbooks
    cl.user_session.set(
        "message_history", []
    )  # Track conversation history (text, for context prompt)
    cl.user_session.set("query_history", [])  # Native pydantic-ai history for query agent
    cl.user_session.set("intake_history", [])  # Native pydantic-ai history for intake agent
    cl.user_session.set("last_action", None)  # Track last completed action

    # Fix #10: Welcome message that explains how the app works
    await cl.Message(
        content=(
            "👋 **Welcome to LegalMind!**\n\n"
            "I'm your AI legal assistant. Here's how I work:\n\n"
            "**💬 Just type naturally** — I'll understand your intent:\n"
            '- _"Draft an employment contract for Nigeria"_ → starts a guided contract draft\n'
            '- _"What are the tenant\'s obligations?"_ → searches the knowledge graph\n'
            '- _"Check this contract for risks"_ → prompts you to upload a file\n\n'
            "**📎 Upload a file** (PDF, DOCX, DOC, or JSON):\n"
            "- I'll ask what you want to do with it — **analyze & ingest**, **run a risk check**, or **use as a template**\n"
            "- JSON files are automatically treated as **playbook rule sets**\n"
            "- ⚠️ *Tip: If you drag & drop a file, you must type something (even just a space) in the chat box to enable the Send button.*\n\n"
            "**Choose a quick action below, or just tell me what you need.**"
        ),
    ).send()

    # Mark session as initialized to prevent duplicate welcome on reconnection
    cl.user_session.set("_session_initialized", True)


def _build_orchestrator_context(user_message: str) -> str:
    """Build a context-enriched prompt for the orchestrator with session state + message history."""
    parts = []

    # Session documents
    session_docs = cl.user_session.get("session_docs") or []
    if session_docs:
        doc_lines = "\n".join(
            f"  - {d['filename']} (type: {d['doc_type']}, doc_id: {d['doc_id']})"
            for d in session_docs
        )
        parts.append(f"Documents in this session:\n{doc_lines}")

    # Last completed action
    last_action = cl.user_session.get("last_action")
    if last_action:
        parts.append(f"Last action completed: {last_action}")

    # Message history (last 10 turns)
    message_history = cl.user_session.get("message_history") or []
    if message_history:
        history_lines = "\n".join(f"  [{m['role']}]: {m['text']}" for m in message_history[-10:])
        parts.append(f"Recent conversation:\n{history_lines}")

    if parts:
        context = "\n\n".join(parts)
        return f"SESSION CONTEXT:\n{context}\n\n---\nCurrent user message: {user_message}"
    return user_message


def _append_history(role: str, text: str):
    """Append a message to the conversation history (capped at 20)."""
    history = cl.user_session.get("message_history") or []
    history.append({"role": role, "text": text[:500]})  # Truncate long messages
    if len(history) > 20:
        history = history[-20:]
    cl.user_session.set("message_history", history)


@cl.on_message
async def on_message(msg: cl.Message):
    """Route incoming messages to the appropriate handler."""
    from legalmind.ui.handlers.intake import handle_intake_message
    from legalmind.ui.handlers.ingest import handle_ingest_message
    from legalmind.ui.handlers.query import handle_query_message
    from legalmind.ui.handlers.draft import handle_draft_message
    from legalmind.ui.handlers.playbook import handle_playbook_message

    mode = cl.user_session.get("mode")

    # Track user message in history
    _append_history("user", msg.content)

    # ── File upload handling ──
    if msg.elements:
        file_elements = [e for e in msg.elements if hasattr(e, "path")]
        if file_elements:
            await _handle_file_upload(file_elements, msg)
            return

    # ── If we're in the middle of an intake flow, continue it ──
    if mode == "intake":
        return await handle_intake_message(msg)

    # ── If we're in revision mode, handle the revision request ──
    if mode == "revising":
        from legalmind.ui.handlers.draft import handle_revision_message

        return await handle_revision_message(msg)

    # ── Fix #2: Route all text through the Orchestrator Agent ──
    deps = cl.user_session.get("deps")
    session_id = cl.user_session.get("session_id")
    deps.session_id = session_id

    # Build context-enriched prompt with session state + message history
    enriched_prompt = _build_orchestrator_context(msg.content)

    try:
        async with cl.Step(name="🧭 Understanding your request...", type="tool") as step:
            routing = await orchestrator_agent.run(enriched_prompt, deps=deps)
            decision = routing.output
            step.output = f"Intent: **{decision.intent}**"

        # Build orchestrator context dict to pass downstream
        orchestrator_context = {
            "sub_request": decision.sub_request,
            "doc_type": decision.doc_type,
            "jurisdiction": decision.jurisdiction,
            "intent": decision.intent,
            "confidence": decision.confidence,
        }

        if decision.intent == "draft":
            _append_history("assistant", "Starting guided contract draft...")
            cl.user_session.set("mode", "intake")
            return await handle_intake_message(msg, orchestrator_context=orchestrator_context)

        elif decision.intent == "playbook_check":
            _append_history("assistant", "Prompting for playbook file upload...")
            cl.user_session.set("mode", "playbook")
            return await handle_playbook_message(msg)

        else:  # "query" (default)
            cl.user_session.set("mode", "query")
            return await handle_query_message(msg, orchestrator_context=orchestrator_context)

    except Exception as e:
        logger.error("Routing failed, falling back to query", error=str(e))
        cl.user_session.set("mode", "query")
        return await handle_query_message(msg)


# ============================================================
# File Upload Disambiguation (Fix #1)
# ============================================================


async def _handle_file_upload(file_elements: list, msg: cl.Message):
    """Handle uploaded files — supports single or batch uploads."""
    # Immediate acknowledgment so the user gets instant feedback
    count = len(file_elements)
    if count == 1:
        name = file_elements[0].name or "uploaded_file"
        await cl.Message(content=f"📤 Received **{name}**. Processing...").send()
    else:
        names = [e.name or "file" for e in file_elements]
        file_list = ", ".join(f"**{n}**" for n in names)
        await cl.Message(content=f"📤 Received {count} files: {file_list}").send()

    # Separate JSON files (auto-route to playbook) from document files
    json_files = []
    doc_files = []
    rejected = []

    for el in file_elements:
        name = el.name or "uploaded_file"
        ext = Path(name).suffix.lower()
        if ext in ACCEPTED_PLAYBOOK_EXTENSIONS:
            json_files.append(el)
        elif ext in ACCEPTED_DOC_EXTENSIONS:
            doc_files.append(el)
        else:
            rejected.append(name)

    # Report any rejected files
    if rejected:
        await cl.Message(
            content=f"❌ Unsupported file(s) skipped: {', '.join(rejected)}\nI accept: **PDF**, **DOCX**, **DOC** (contracts) and **JSON** (playbook rules)."
        ).send()

    # Handle JSON files with duplicate detection
    if json_files:
        import json
        from legalmind.ingestion.graph_writer import find_duplicate_playbook

        deps = cl.user_session.get("deps")

        for jf in json_files:
            jname = jf.name or "playbook.json"

            try:
                with open(jf.path, "r") as f:
                    playbook_data = json.load(f)
            except json.JSONDecodeError:
                await cl.Message(
                    content=f"❌ **{jname}** is not valid JSON. Please check the format.",
                ).send()
                continue

            pb_name = playbook_data.get("playbook_name", playbook_data.get("name", jname))
            pb_doc_type = playbook_data.get("doc_type", "General")
            pb_jurisdiction = playbook_data.get("jurisdiction")
            rules = playbook_data.get("rules", [])

            duplicate = await find_duplicate_playbook(
                neo4j_driver=deps.neo4j_driver,
                playbook_name=pb_name,
                doc_type=pb_doc_type,
                jurisdiction=pb_jurisdiction,
                database=deps.neo4j_database,
            )

            # Store the JSON file element for later use
            cl.user_session.set("pending_playbook_file", jf)
            cl.user_session.set("pending_playbook_data", playbook_data)

            if duplicate:
                await cl.Message(
                    content=(
                        f"⚠️ **Playbook already exists!**\n\n"
                        f"**Existing Playbook:**\n"
                        f"│ 📋 Name: **{duplicate['name']}**\n"
                        f"│ 📄 Type: {duplicate['doc_type']} | 🌍 Jurisdiction: {duplicate['jurisdiction'] or 'Not specified'}\n"
                        f"│ 📏 Version: {duplicate['version']} | 📝 Rules: {duplicate['rule_count']}\n\n"
                        f"**Uploaded Playbook:**\n"
                        f"│ 📋 Name: **{pb_name}**\n"
                        f"│ 📄 Type: {pb_doc_type} | 📝 Rules: {len(rules)}\n\n"
                        f"What would you like to do?"
                    ),
                    actions=[
                        cl.Action(
                            name="playbook_action",
                            payload={
                                "action": "use_existing_playbook",
                                "playbook_id": duplicate["playbook_id"],
                                "name": duplicate["name"],
                            },
                            label="📋 Use Existing Playbook",
                        ),
                        cl.Action(
                            name="playbook_action",
                            payload={
                                "action": "replace_playbook",
                                "old_playbook_id": duplicate["playbook_id"],
                            },
                            label="🔄 Replace Playbook",
                        ),
                        cl.Action(
                            name="playbook_action",
                            payload={"action": "upload_new_playbook"},
                            label="➕ Upload as New",
                        ),
                    ],
                ).send()
            else:
                await cl.Message(
                    content=(
                        f"📋 **Playbook detected:** **{pb_name}**\n"
                        f"Type: {pb_doc_type} | Rules: {len(rules)}\n\n"
                        f"What would you like to do?"
                    ),
                    actions=[
                        cl.Action(
                            name="playbook_action",
                            payload={"action": "ingest_playbook"},
                            label="📋 Ingest as Playbook",
                        ),
                        cl.Action(
                            name="playbook_action",
                            payload={"action": "run_playbook_check"},
                            label="🔍 Run Playbook Check",
                        ),
                    ],
                ).send()

    # For document files, check for duplicates first
    if doc_files:
        deps = cl.user_session.get("deps")
        from legalmind.ui.handlers.ingest import (
            extract_file_metadata,
            find_duplicate_document,
            _ensure_file_cached,
        )

        # Eagerly cache file bytes before Chainlit cleans up temp paths
        for f in doc_files:
            _ensure_file_cached(f)

        # Store pending files BEFORE duplicate check so they're available
        # for replace/upload_new actions (which run after early return)
        cl.user_session.set("pending_files", doc_files)

        duplicates = []
        for doc_file in doc_files:
            metadata = await extract_file_metadata(doc_file)
            duplicate = await find_duplicate_document(
                neo4j_driver=deps.neo4j_driver,
                file_name=metadata["file_name"],
                page_count=metadata["page_count"],
                content_hash=metadata["content_hash"],
                database=deps.neo4j_database,
            )

            if duplicate:
                duplicates.append(
                    {
                        "file_element": doc_file,
                        "metadata": metadata,
                        "duplicate": duplicate,
                    }
                )

        if duplicates:
            if len(duplicates) == 1:
                dup = duplicates[0]
                dup_info = dup["duplicate"]
                created_date = dup_info.get("created_at", "Unknown")
                clause_count = dup_info.get("clause_count", 0)
                is_template = dup_info.get("is_template", False)
                has_original_text = dup_info.get("has_original_text", False)

                template_badge = ""
                if is_template:
                    original_text_status = (
                        "✅ Original text available"
                        if has_original_text
                        else "⚠️ Original text missing (will re-ingest)"
                    )
                    template_badge = f"\n│ 🏷️ **Status: Template** | {original_text_status}\n"

                await cl.Message(
                    content=(
                        f"⚠️ **Document already exists in database!**\n\n"
                        f"**Existing Document:**\n"
                        f"│ 📄 Title: **{dup_info['title']}**\n"
                        f"│ 📋 Type: {dup_info['type']} | 🌍 Jurisdiction: {dup_info['jurisdiction'] or 'Not specified'}\n"
                        f"│ 📁 Filename: {dup_info['file_name']} | 📄 Pages: {dup_info['page_count'] or 'Unknown'}\n"
                        f"│ 📅 Uploaded: {created_date} | 🔤 Clauses: {clause_count}"
                        f"{template_badge}\n\n"
                        f"What would you like to do?"
                    ),
                    actions=[
                        cl.Action(
                            name="duplicate_action",
                            payload={
                                "action": "use_existing",
                                "doc_id": dup_info["doc_id"],
                                "file_name": dup["metadata"]["file_name"],
                                "is_template": is_template,
                            },
                            label="📄 Use for Querying",
                        ),
                        cl.Action(
                            name="duplicate_action",
                            payload={
                                "action": "use_as_template",
                                "doc_id": dup_info["doc_id"],
                                "file_name": dup["metadata"]["file_name"],
                                "has_original_text": has_original_text,
                            },
                            label="✍️ Use as Template",
                        ),
                        cl.Action(
                            name="duplicate_action",
                            payload={
                                "action": "view_template",
                                "doc_id": dup_info["doc_id"],
                                "file_name": dup["metadata"]["file_name"],
                            },
                            label="🔍 View Template Details",
                        ),
                        cl.Action(
                            name="duplicate_action",
                            payload={
                                "action": "replace",
                                "replace_doc_id": dup_info["doc_id"],
                                "file_name": dup["metadata"]["file_name"],
                                "metadata": dup["metadata"],
                            },
                            label="🔄 Replace",
                        ),
                        cl.Action(
                            name="duplicate_action",
                            payload={
                                "action": "upload_new",
                                "file_name": dup["metadata"]["file_name"],
                                "metadata": dup["metadata"],
                            },
                            label="➕ Upload as New",
                        ),
                    ],
                ).send()
            else:
                duplicate_list = "\n".join(
                    f"│ **{d['duplicate']['title']}** ({d['duplicate']['type']}) - {d['duplicate'].get('clause_count', 0)} clauses"
                    + (" 🏷️ Template" if d["duplicate"].get("is_template") else "")
                    for d in duplicates
                )
                await cl.Message(
                    content=(
                        f"⚠️ **{len(duplicates)} documents already exist in database!**\n\n"
                        f"{duplicate_list}\n\n"
                        f"What would you like to do?"
                    ),
                    actions=[
                        cl.Action(
                            name="duplicate_action",
                            payload={
                                "action": "query_all",
                                "duplicates": [
                                    {
                                        "doc_id": d["duplicate"]["doc_id"],
                                        "file_name": d["metadata"]["file_name"],
                                        "is_template": d["duplicate"].get("is_template", False),
                                    }
                                    for d in duplicates
                                ],
                            },
                            label="🔍 Query All",
                        ),
                        cl.Action(
                            name="duplicate_action",
                            payload={
                                "action": "template_all",
                                "duplicates": [
                                    {
                                        "doc_id": d["duplicate"]["doc_id"],
                                        "file_name": d["metadata"]["file_name"],
                                        "has_original_text": d["duplicate"].get(
                                            "has_original_text", False
                                        ),
                                    }
                                    for d in duplicates
                                ],
                            },
                            label="✍️ Use All as Templates",
                        ),
                        cl.Action(
                            name="duplicate_action",
                            payload={
                                "action": "replace_all",
                                "duplicates": [
                                    {
                                        "replace_doc_id": d["duplicate"]["doc_id"],
                                        "file_name": d["metadata"]["file_name"],
                                        "metadata": d["metadata"],
                                    }
                                    for d in duplicates
                                ],
                            },
                            label="🔄 Replace All",
                        ),
                        cl.Action(
                            name="duplicate_action",
                            payload={
                                "action": "upload_all_new",
                                "duplicates": [
                                    {
                                        "file_name": d["metadata"]["file_name"],
                                        "metadata": d["metadata"],
                                    }
                                    for d in duplicates
                                ],
                            },
                            label="➕ Upload All as New",
                        ),
                    ],
                ).send()
            return

        names = [e.name or "file" for e in doc_files]
        if len(names) == 1:
            label = f"📄 What would you like to do with **{names[0]}**?"
        else:
            file_list = "\n".join(f"  - {n}" for n in names)
            label = f"📄 What would you like to do with these {len(names)} documents?\n{file_list}"

        await cl.Message(
            content=label,
            actions=[
                cl.Action(
                    name="file_action", payload={"action": "ingest"}, label="📄 Analyze & Ingest"
                ),
                cl.Action(
                    name="file_action",
                    payload={"action": "playbook"},
                    label="🔍 Run Playbook Check",
                ),
                cl.Action(
                    name="file_action", payload={"action": "template"}, label="✍️ Use as Template"
                ),
                cl.Action(
                    name="file_action",
                    payload={"action": "upload_playbook"},
                    label="📋 Upload as Playbook",
                ),
            ],
        ).send()


@cl.action_callback("file_action")
async def on_file_action(action: cl.Action):
    """Handle the user's choice for what to do with uploaded file(s)."""
    pending_files = cl.user_session.get("pending_files") or []
    if not pending_files:
        await cl.Message(content="No files pending. Please upload a file first.").send()
        return

    choice = action.payload["action"]
    total = len(pending_files)

    if choice == "ingest":
        if total == 1:
            from legalmind.ui.handlers.ingest import handle_ingest_file

            await handle_ingest_file(pending_files[0], is_template=False)
        else:
            from legalmind.ui.handlers.ingest import handle_ingest_batch

            await handle_ingest_batch(pending_files, is_template=False)

    elif choice == "template":
        if total == 1:
            from legalmind.ui.handlers.ingest import handle_ingest_file

            await handle_ingest_file(pending_files[0], is_template=True)
        else:
            from legalmind.ui.handlers.ingest import handle_ingest_batch

            await handle_ingest_batch(pending_files, is_template=True)

    elif choice == "playbook":
        for file_el in pending_files:
            from legalmind.ui.handlers.playbook import handle_playbook_file

            await handle_playbook_file(file_el)

    elif choice == "upload_playbook":
        from legalmind.ui.handlers.playbook_upload import handle_upload_playbook

        for file_el in pending_files:
            await handle_upload_playbook(file_el)

    # Clean up
    cl.user_session.set("pending_files", None)
    cl.user_session.set("mode", None)


@cl.action_callback("duplicate_action")
async def on_duplicate_action(action: cl.Action):
    """Handle user's choice when a duplicate document is found."""
    choice = action.payload["action"]
    deps = cl.user_session.get("deps")

    if choice == "use_existing":
        doc_id = action.payload["doc_id"]
        file_name = action.payload["file_name"]
        is_template = action.payload.get("is_template", False)

        from legalmind.graph.queries import GET_DOCUMENT_STYLE

        async with deps.neo4j_driver.session(database=deps.neo4j_database) as session:
            result = await session.run(GET_DOCUMENT_STYLE, doc_id=doc_id)
            record = await result.single()
            doc_title = record["title"] if record else "Unknown"
            doc_type = record["doc_type"] if record else "Unknown"
            clause_count = record["clause_count"] if record else 0
            original_text = record.get("original_text")

        template_note = ""
        if is_template:
            template_note = f"\n│ 🏷️ **Note:** This document was originally uploaded as a template and can still be used for drafting."

        await cl.Message(
            content=(
                f"✅ **Using existing document**\n\n"
                f"Document: **{doc_title}** ({doc_type})\n"
                f"Document ID: `{doc_id}`\n"
                f"Clauses: {clause_count}"
                f"{template_note}\n\n"
                f"You can now ask questions about this document. What would you like to know?"
            )
        ).send()

        session_docs = cl.user_session.get("session_docs") or []
        session_docs.append(
            {
                "filename": file_name,
                "doc_id": doc_id,
                "doc_type": doc_type,
                "clause_summary": f"{clause_count} clauses",
                "is_template": is_template,
            }
        )
        cl.user_session.set("session_docs", session_docs)
        cl.user_session.set("mode", "query")
        cl.user_session.set("last_action", f"Using existing document: {doc_id}")

    elif choice == "use_as_template":
        doc_id = action.payload["doc_id"]
        file_name = action.payload["file_name"]

        from legalmind.graph.queries import GET_DOCUMENT_STYLE

        async with deps.neo4j_driver.session(database=deps.neo4j_database) as session:
            result = await session.run(GET_DOCUMENT_STYLE, doc_id=doc_id)
            record = await result.single()
            doc_title = record["title"] if record else "Unknown"
            doc_type = record["doc_type"] if record else "Unknown"
            clause_count = record["clause_count"] if record else 0
            original_text = record.get("original_text")

        needs_reingest = not original_text

        if needs_reingest:
            await cl.Message(
                content=f"🔄 **Re-ingesting template to store original text...**\n\n"
                f"This is needed to enable placeholder-based drafting with this template."
            ).send()

            pending_file = None
            for f in cl.user_session.get("pending_files") or []:
                if (f.name or "") == file_name:
                    pending_file = f
                    break

            if pending_file:
                from legalmind.ui.handlers.ingest import extract_file_metadata

                metadata = await extract_file_metadata(pending_file)

                from legalmind.ingestion.graph_writer import delete_document

                await delete_document(
                    neo4j_driver=deps.neo4j_driver,
                    pg_pool=deps.pg_pool,
                    doc_id=doc_id,
                    database=deps.neo4j_database,
                )

                from legalmind.ui.handlers.ingest import handle_ingest_file

                new_doc_id = await handle_ingest_file(
                    pending_file, is_template=True, file_metadata=metadata
                )
                doc_id = new_doc_id.get("doc_id", doc_id)
            else:
                await cl.Message(
                    content="⚠️ Could not find the original file to re-ingest. "
                    "Proceeding without original text - drafting may not use placeholders."
                ).send()

        # Bug 3b fix: Mark existing clauses as templates in both Neo4j + pgvector
        # This ensures template search queries find these clauses even if
        # the document was originally ingested via "Analyze & Ingest" (is_template=false)
        if not needs_reingest:
            from legalmind.agents.tools.graph_tools import mark_clauses_as_template

            updated = await mark_clauses_as_template(
                neo4j_driver=deps.neo4j_driver,
                pg_pool=deps.pg_pool,
                doc_id=doc_id,
                database=deps.neo4j_database,
            )
            if updated > 0:
                await cl.Message(
                    content=f"✅ Marked **{updated}** clauses as template for search."
                ).send()

        session_docs = cl.user_session.get("session_docs") or []
        session_docs.append(
            {
                "filename": file_name,
                "doc_id": doc_id,
                "doc_type": doc_type,
                "clause_summary": f"{clause_count} clauses",
                "is_template": True,
            }
        )
        cl.user_session.set("session_docs", session_docs)

        original_status = (
            "✅ Original text available"
            if original_text or needs_reingest
            else "⚠️ Original text not available"
        )

        await cl.Message(
            content=(
                f"✍️ **Using as template for drafting**\n\n"
                f"Template: **{doc_title}** ({doc_type})\n"
                f"Document ID: `{doc_id}`\n"
                f"Clauses: {clause_count}\n"
                f"│ {original_status}\n\n"
                f"Starting guided draft with this template..."
            )
        ).send()

        cl.user_session.set("mode", "intake")
        cl.user_session.set("last_action", f"Using as template: {doc_id}")

    elif choice == "view_template":
        doc_id = action.payload["doc_id"]
        file_name = action.payload["file_name"]

        from legalmind.graph.queries import GET_DOCUMENT_STYLE

        async with deps.neo4j_driver.session(database=deps.neo4j_database) as session:
            result = await session.run(GET_DOCUMENT_STYLE, doc_id=doc_id)
            record = await result.single()
            doc_title = record["title"] if record else "Unknown"
            doc_type = record["doc_type"] if record else "Unknown"
            clause_count = record["clause_count"] if record else 0
            style_summary = record.get("style_summary")
            original_text = record.get("original_text")

        original_text_status = "✅ Stored" if original_text else "❌ Not stored"
        style_status = "✅ Available" if style_summary else "❌ Not available"

        content = (
            f"🔍 **Template Details**\n\n"
            f"│ 📄 Title: **{doc_title}**\n"
            f"│ 📋 Type: {doc_type}\n"
            f"│ 📁 Filename: {file_name}\n"
            f"│ 🔤 Clauses: {clause_count}\n\n"
            f"**Storage Status:**\n"
            f"│ 🏷️ Is Template: ✅ Yes\n"
            f"│ 📝 Original Text: {original_text_status}\n"
            f"│ 🎨 Style Summary: {style_status}\n\n"
        )

        if original_text:
            content += (
                f"**Original Text Preview:**\n"
                f"> {original_text[:500]}...\n\n"
                f"_Full original text is available for the draft agent to use as reference._\n\n"
            )

        if style_summary:
            content += f"**Style Summary:**\n> {style_summary[:300]}...\n\n"

        content += (
            f"**Actions:**\n"
            f"- Use this template for drafting → Select **'Use as Template'**\n"
            f"- Query this document → Select **'Use for Querying'**\n"
        )

        await cl.Message(content=content).send()

    elif choice == "replace":
        replace_doc_id = action.payload["replace_doc_id"]
        file_name = action.payload["file_name"]
        metadata = action.payload["metadata"]

        from legalmind.ingestion.graph_writer import delete_document

        await delete_document(
            neo4j_driver=deps.neo4j_driver,
            pg_pool=deps.pg_pool,
            doc_id=replace_doc_id,
            database=deps.neo4j_database,
        )

        await cl.Message(
            content=f"🔄 **Replacing document**\n\nOld version deleted. Now re-ingesting **{file_name}**..."
        ).send()

        from legalmind.ui.handlers.ingest import handle_ingest_file

        pending_file = next(
            (
                f
                for f in cl.user_session.get("pending_files") or []
                if (f.name or "file") == file_name
            ),
            None,
        )
        if pending_file:
            await handle_ingest_file(pending_file, is_template=False, file_metadata=metadata)
        else:
            await cl.Message(
                content=(
                    "⚠️ **Could not find the uploaded file to re-ingest.**\n\n"
                    f"The old document was removed — please upload **{file_name}** again."
                )
            ).send()

    elif choice == "upload_new":
        file_name = action.payload["file_name"]
        metadata = action.payload["metadata"]

        await cl.Message(
            content=f"➕ **Uploading as new**\n\nSaving **{file_name}** as a new document..."
        ).send()

        from legalmind.ui.handlers.ingest import handle_ingest_file

        pending_file = next(
            (
                f
                for f in cl.user_session.get("pending_files") or []
                if (f.name or "file") == file_name
            ),
            None,
        )
        if pending_file:
            await handle_ingest_file(pending_file, is_template=False, file_metadata=metadata)
        else:
            await cl.Message(
                content=(
                    "⚠️ **Could not find the uploaded file to ingest.**\n\n"
                    f"Please upload **{file_name}** again."
                )
            ).send()

    elif choice == "query_all":
        duplicates = action.payload["duplicates"]
        from legalmind.graph.queries import GET_DOCUMENT_STYLE

        session_docs = cl.user_session.get("session_docs") or []
        docs_info = []

        async with deps.neo4j_driver.session(database=deps.neo4j_database) as session:
            for dup in duplicates:
                result = await session.run(GET_DOCUMENT_STYLE, doc_id=dup["doc_id"])
                record = await result.single()
                if record:
                    doc_title = record["title"] or "Unknown"
                    doc_type = record["doc_type"] or "Unknown"
                    clause_count = record["clause_count"] or 0
                    is_template = dup.get("is_template", False)

                    session_docs.append(
                        {
                            "filename": dup["file_name"],
                            "doc_id": dup["doc_id"],
                            "doc_type": doc_type,
                            "clause_summary": f"{clause_count} clauses",
                            "is_template": is_template,
                        }
                    )
                    docs_info.append(f"│ • {doc_title} ({doc_type})")

        cl.user_session.set("session_docs", session_docs)
        cl.user_session.set("mode", "query")

        await cl.Message(
            content=(
                f"🔍 **Querying {len(duplicates)} documents**\n\n" + "\n".join(docs_info) + "\n\n"
                f"You can now ask questions about these documents. What would you like to know?"
            )
        ).send()

    elif choice == "template_all":
        duplicates = action.payload["duplicates"]
        from legalmind.graph.queries import GET_DOCUMENT_STYLE

        session_docs = cl.user_session.get("session_docs") or []
        docs_info = []

        async with deps.neo4j_driver.session(database=deps.neo4j_database) as session:
            for dup in duplicates:
                result = await session.run(GET_DOCUMENT_STYLE, doc_id=dup["doc_id"])
                record = await result.single()
                if record:
                    doc_title = record["title"] or "Unknown"
                    doc_type = record["doc_type"] or "Unknown"
                    clause_count = record["clause_count"] or 0
                    original_text = record.get("original_text")

                    needs_reingest = not original_text

                    if needs_reingest:
                        pending_file = next(
                            (
                                f
                                for f in cl.user_session.get("pending_files") or []
                                if (f.name or "") == dup["file_name"]
                            ),
                            None,
                        )
                        if pending_file:
                            from legalmind.ui.handlers.ingest import extract_file_metadata
                            from legalmind.ingestion.graph_writer import delete_document
                            from legalmind.ui.handlers.ingest import handle_ingest_file

                            metadata = await extract_file_metadata(pending_file)
                            await delete_document(
                                neo4j_driver=deps.neo4j_driver,
                                pg_pool=deps.pg_pool,
                                doc_id=dup["doc_id"],
                                database=deps.neo4j_database,
                            )
                            new_doc = await handle_ingest_file(
                                pending_file, is_template=True, file_metadata=metadata
                            )
                            dup["doc_id"] = new_doc.get("doc_id", dup["doc_id"])

                    session_docs.append(
                        {
                            "filename": dup["file_name"],
                            "doc_id": dup["doc_id"],
                            "doc_type": doc_type,
                            "clause_summary": f"{clause_count} clauses",
                            "is_template": True,
                        }
                    )
                    docs_info.append(f"│ • {doc_title} ({doc_type})")

        cl.user_session.set("session_docs", session_docs)
        cl.user_session.set("mode", "intake")

        await cl.Message(
            content=(
                f"✍️ **Using {len(duplicates)} documents as templates**\n\n"
                + "\n".join(docs_info)
                + "\n\n"
                f"Starting guided draft with these templates..."
            )
        ).send()

    elif choice == "replace_all":
        duplicates = action.payload["duplicates"]

        from legalmind.ingestion.graph_writer import delete_document

        for dup in duplicates:
            await delete_document(
                neo4j_driver=deps.neo4j_driver,
                pg_pool=deps.pg_pool,
                doc_id=dup["replace_doc_id"],
                database=deps.neo4j_database,
            )

        await cl.Message(
            content=f"🔄 **Replacing all documents**\n\nOld versions deleted. Now re-ingesting {len(duplicates)} files..."
        ).send()

        from legalmind.ui.handlers.ingest import handle_ingest_file

        for dup in duplicates:
            pending_file = next(
                (
                    f
                    for f in cl.user_session.get("pending_files") or []
                    if (f.name or "file") == dup["file_name"]
                ),
                None,
            )
            if pending_file:
                await handle_ingest_file(
                    pending_file, is_template=False, file_metadata=dup["metadata"]
                )
            else:
                await cl.Message(
                    content=(
                        f"⚠️ **Could not find uploaded file for re-ingestion:** {dup['file_name']}\n\n"
                        f"The old document was removed — please upload this file again."
                    )
                ).send()

    elif choice == "upload_all_new":
        duplicates = action.payload["duplicates"]

        await cl.Message(
            content=f"➕ **Uploading all as new**\n\nSaving {len(duplicates)} files as new documents..."
        ).send()

        from legalmind.ui.handlers.ingest import handle_ingest_file

        for dup in duplicates:
            pending_file = next(
                (
                    f
                    for f in cl.user_session.get("pending_files") or []
                    if (f.name or "file") == dup["file_name"]
                ),
                None,
            )
            if pending_file:
                await handle_ingest_file(
                    pending_file, is_template=False, file_metadata=dup["metadata"]
                )
            else:
                await cl.Message(
                    content=(
                        f"⚠️ **Could not find uploaded file to ingest:** {dup['file_name']}\n\n"
                        f"Please upload this file again."
                    )
                ).send()

    cl.user_session.set("pending_files", None)


@cl.action_callback("playbook_action")
async def on_playbook_action(action: cl.Action):
    """Handle user's choice for playbook file actions."""
    choice = action.payload["action"]
    deps = cl.user_session.get("deps")

    pending_file = cl.user_session.get("pending_playbook_file")
    pending_data = cl.user_session.get("pending_playbook_data")

    if choice == "ingest_playbook":
        if pending_file:
            from legalmind.ui.handlers.ingest import handle_ingest_playbook

            await handle_ingest_playbook(pending_file)

    elif choice == "run_playbook_check":
        if pending_data:
            rules = pending_data.get("rules", [])
            pb_name = pending_data.get("playbook_name", pending_data.get("name", "Custom"))

            # Store rules in session for use in playbook check
            cl.user_session.set("active_playbook_rules", rules)
            cl.user_session.set("active_playbook_name", pb_name)

            await cl.Message(
                content=(
                    f"📋 **Playbook loaded in memory:** {pb_name} ({len(rules)} rules)\n\n"
                    f"Now upload a **contract** (PDF/DOCX) and select **Run Playbook Check** "
                    f"to analyze it against these rules."
                ),
            ).send()
            cl.user_session.set("mode", "playbook")

    elif choice == "use_existing_playbook":
        playbook_id = action.payload["playbook_id"]
        name = action.payload["name"]

        # Store the existing playbook reference in session
        session_playbooks = cl.user_session.get("session_playbooks") or []
        session_playbooks.append(
            {
                "playbook_id": playbook_id,
                "name": name,
                "source": "existing",
            }
        )
        cl.user_session.set("session_playbooks", session_playbooks)

        await cl.Message(
            content=(
                f"✅ **Using existing playbook:** {name}\n"
                f"Playbook ID: `{playbook_id}`\n\n"
                f"Upload a contract to run a playbook check against these rules."
            ),
        ).send()

    elif choice == "replace_playbook":
        old_playbook_id = action.payload["old_playbook_id"]

        from legalmind.ingestion.graph_writer import delete_playbook

        await delete_playbook(
            neo4j_driver=deps.neo4j_driver,
            playbook_id=old_playbook_id,
            database=deps.neo4j_database,
        )

        await cl.Message(
            content="🔄 **Old playbook deleted.** Now saving the new version..."
        ).send()

        if pending_file:
            from legalmind.ui.handlers.ingest import handle_ingest_playbook

            await handle_ingest_playbook(pending_file)

    elif choice == "upload_new_playbook":
        if pending_file:
            from legalmind.ui.handlers.ingest import handle_ingest_playbook

            await handle_ingest_playbook(pending_file)

    # Clean up pending playbook state
    cl.user_session.set("pending_playbook_file", None)
    cl.user_session.set("pending_playbook_data", None)


@cl.action_callback("playbook_jurisdiction")
async def on_playbook_jurisdiction(action: cl.Action):
    """Handle user's jurisdiction selection for document playbook upload."""
    jurisdiction = action.payload["jurisdiction"]

    from legalmind.ui.handlers.playbook_upload import handle_jurisdiction_selected

    await handle_jurisdiction_selected(jurisdiction)


@cl.action_callback("playbook_review")
async def on_playbook_review(action: cl.Action):
    """Handle playbook review actions (confirm, cancel, duplicate resolution)."""
    choice = action.payload["action"]

    from legalmind.ui.handlers.playbook_upload import (
        handle_review_confirm,
        handle_review_cancel,
        handle_review_duplicate_action,
    )

    if choice == "confirm":
        await handle_review_confirm()
    elif choice == "cancel":
        await handle_review_cancel()
    elif choice in ("use_existing", "replace", "save_as_new"):
        await handle_review_duplicate_action(action.payload)
