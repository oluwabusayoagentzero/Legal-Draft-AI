"""
LegalMind — Ingest Handler

Handles document upload and ingestion into the knowledge graph.
Supports three modes: analyze & ingest, use as template, and playbook JSON import.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import chainlit as cl
import structlog
from docx import Document as DocxDocument
from pypdf import PdfReader

import asyncio

from legalmind.ingestion.extractor import extract_clauses, extract_document_style
from legalmind.ingestion.graph_writer import (
    write_document_to_graph,
    write_relationships_to_graph,
    find_duplicate_document,
)
from legalmind.ingestion.parser import classify_document_type, parse_upload
from legalmind.ingestion.relationship import detect_relationships
from legalmind.llm.router import select_extraction_model, estimate_tokens
from legalmind.ui.utils import format_clauses_table

logger = structlog.get_logger()


# ============================================================
# File Metadata Extraction (No LLM)
# ============================================================


def _read_file_content(file_el) -> bytes:
    """
    Read file content from a Chainlit file element, with fallback
    to cached bytes if the temp path has been cleaned up.
    """
    # Try the file path first
    file_path = getattr(file_el, "path", None)
    if file_path:
        try:
            with open(file_path, "rb") as f:
                return f.read()
        except (FileNotFoundError, OSError):
            pass

    # Fallback to cached bytes (set by _ensure_file_cached)
    cached = getattr(file_el, "_cached_content", None)
    if cached:
        return cached

    raise FileNotFoundError(
        f"Cannot read file '{getattr(file_el, 'name', 'unknown')}': "
        f"temp path gone and no cached content available"
    )


def _ensure_file_cached(file_el) -> None:
    """
    Eagerly read and cache file bytes on the element object.
    Call this as early as possible after receiving file elements
    so downstream code can read even after Chainlit cleans up temp files.
    """
    if hasattr(file_el, "_cached_content"):
        return
    try:
        content = _read_file_content(file_el)
        file_el._cached_content = content
    except FileNotFoundError:
        logger.warning("Could not cache file content", file=getattr(file_el, "name", "unknown"))


async def extract_file_metadata(file_el) -> dict:
    """
    Extract file metadata WITHOUT using any LLM.
    Returns: file_name, page_count, content_hash
    """
    file_name = file_el.name or "uploaded_file"

    content_hash = None
    page_count = None

    file_content = _read_file_content(file_el)
    content_hash = hashlib.sha256(file_content).hexdigest()

    suffix = Path(file_name).suffix.lower()

    if suffix == ".pdf":
        try:
            import io

            reader = PdfReader(io.BytesIO(file_content))
            page_count = len(reader.pages)
        except Exception as e:
            logger.warning("Failed to get PDF page count", error=str(e))
            page_count = None
    elif suffix == ".docx":
        try:
            import io

            doc = DocxDocument(io.BytesIO(file_content))
            page_count = len(doc.sections)
        except Exception as e:
            logger.warning("Failed to get DOCX page count", error=str(e))
            page_count = None
    elif suffix == ".doc":
        logger.info("Skipping page count for .doc file (requires conversion)", file=file_name)
        page_count = None

    return {
        "file_name": file_name,
        "page_count": page_count,
        "content_hash": content_hash,
    }


async def handle_ingest_message(msg: cl.Message):
    """Entry point from message router — ask for a file upload."""
    await cl.Message(
        content=(
            "📄 **Upload a document to analyze!**\n\n"
            "Drag & drop or click the 📎 button to upload a **PDF** or **DOCX** file.\n"
            "I'll parse it, extract clauses, detect relationships, and add it to the knowledge graph."
        ),
    ).send()


async def _ingest_file_pipeline(
    file_el,
    is_template: bool,
    deps,
    file_metadata: dict | None = None,
    on_progress=None,
) -> dict:
    """
    Pure backend ingestion pipeline — no Chainlit UI messages.
    Returns a result dict with all info needed for the summary.
    Can be safely run concurrently via asyncio.gather.

    Args:
        on_progress: Optional async callback(message: str) for streaming progress updates.
    """
    filename = file_el.name or "uploaded_file"

    async def _progress(msg: str):
        if on_progress:
            await on_progress(msg)

    if file_metadata is None:
        file_metadata = await extract_file_metadata(file_el)

    # Step 1: Parse
    await _progress(f"📖 **Parsing document** — extracting text from `{filename}`...")
    file_content = _read_file_content(file_el)
    text = await parse_upload(file_content, filename)
    await _progress(f"✅ **Parsing complete** — extracted {len(text):,} characters")

    # Select LLM model based on document length
    model = select_extraction_model(text)
    estimated_tokens = estimate_tokens(text)
    logger.info("Selecting extraction model", model=model, estimated_tokens=estimated_tokens)
    await _progress(f"🧠 **LLM model selected:** `{model}` (~{estimated_tokens:,} tokens)")

    # Step 2: Classify
    await _progress("🔍 **Classifying document type**...")
    doc_type = await classify_document_type(text, deps.openai_client, model=model)
    await _progress(f"✅ **Document classified as:** {doc_type}")

    # Step 3: Extract clauses + style (concurrently for templates)
    if is_template:
        await _progress("⚙️ **Extracting clauses and document style** (running in parallel)...")
        extraction, style_summary = await asyncio.gather(
            extract_clauses(text, doc_type, deps.openai_client, model=model),
            extract_document_style(text, deps.openai_client, model=model),
        )
    else:
        await _progress("⚙️ **Extracting clauses** — analyzing legal provisions...")
        extraction = await extract_clauses(text, doc_type, deps.openai_client, model=model)
        style_summary = None

    clauses = extraction.get("clauses", [])
    await _progress(f"✅ **Extraction complete** — found {len(clauses)} clauses")

    # Step 4: Detect relationships
    await _progress("🔗 **Detecting clause relationships**...")
    relationships = await detect_relationships(clauses, doc_type, deps.openai_client, model=model)
    await _progress(f"✅ **Relationships detected:** {len(relationships)} connections")

    # Step 5: Write to graph
    await _progress("💾 **Writing to knowledge graph** (Neo4j + pgvector)...")
    doc_id, clause_ids = await write_document_to_graph(
        extraction=extraction,
        neo4j_driver=deps.neo4j_driver,
        pg_pool=deps.pg_pool,
        openai_client=deps.openai_client,
        is_template=is_template,
        style_summary=style_summary,
        database=deps.neo4j_database,
        file_name=file_metadata.get("file_name"),
        page_count=file_metadata.get("page_count"),
        content_hash=file_metadata.get("content_hash"),
        original_text=text,
    )

    if relationships:
        await write_relationships_to_graph(
            relationships=relationships,
            clause_ids=clause_ids,
            neo4j_driver=deps.neo4j_driver,
            database=deps.neo4j_database,
        )

    await _progress("✅ **Pipeline complete!**")

    return {
        "filename": filename,
        "doc_id": doc_id,
        "doc_type": doc_type,
        "clauses": clauses,
        "relationships": relationships,
        "is_template": is_template,
    }


async def handle_ingest_file(
    file_el,
    is_template: bool = False,
    replace_doc_id: str | None = None,
    file_metadata: dict | None = None,
):
    """Handle single document ingestion with streaming UI progress updates."""
    deps = cl.user_session.get("deps")
    filename = file_el.name or "uploaded_file"
    label = "template" if is_template else "document"

    # Send initial message
    init_msg = cl.Message(content=f"📄 Starting ingestion of **{filename}** as {label}...")
    await init_msg.send()

    # Progress messages will be sent as individual messages during the pipeline
    async def send_progress(message: str):
        await cl.Message(content=message).send()

    try:
        result = await _ingest_file_pipeline(
            file_el, is_template, deps, file_metadata, on_progress=send_progress
        )
        _store_doc_in_session(result)

        clauses_table = format_clauses_table(result["clauses"])
        source_label = "Template" if is_template else "Document"
        await cl.Message(
            content=(
                f"## ✅ Ingestion Complete\n\n"
                f"**{source_label}:** {filename}\n"
                f"**Type:** {result['doc_type']}\n"
                f"**Document ID:** `{result['doc_id']}`\n"
                f"**Clauses:** {len(result['clauses'])}\n"
                f"**Relationships:** {len(result['relationships'])}\n\n"
                f"### Extracted Clauses\n{clauses_table}\n\n"
                f"You can now **ask questions** about this document or **draft** "
                f"new contracts using it as a {'template' if is_template else 'reference'}."
            ),
        ).send()

        cl.user_session.set(
            "last_action",
            f"Ingested {filename} as {label} ({result['doc_type']}), doc_id={result['doc_id']}, clauses={len(result['clauses'])}",
        )

    except Exception as e:
        logger.error("Ingestion failed", error=str(e))
        await cl.Message(
            content=f"❌ **Ingestion failed:** {e}\n\nPlease check the file format and try again.",
        ).send()


async def handle_ingest_batch(file_elements: list, is_template: bool = False):
    """
    Process multiple files concurrently via asyncio.gather.
    Shows a single combined summary at the end.
    """
    deps = cl.user_session.get("deps")
    label = "templates" if is_template else "documents"
    total = len(file_elements)
    names = [e.name or f"file_{i}" for i, e in enumerate(file_elements, 1)]

    await cl.Message(
        content=f"⚙️ Processing **{total} {label}** concurrently: {', '.join(f'**{n}**' for n in names)}..."
    ).send()

    # Run all pipelines concurrently
    tasks = [_ingest_file_pipeline(el, is_template, deps) for el in file_elements]
    raw_results = await asyncio.gather(*tasks, return_exceptions=True)

    # Separate successes from failures
    successes = []
    failures = []
    for i, res in enumerate(raw_results):
        if isinstance(res, Exception):
            failures.append((names[i], str(res)))
        else:
            successes.append(res)
            _store_doc_in_session(res)

    # Build combined summary
    source_label = "Template" if is_template else "Document"
    summary_parts = [f"## ✅ Batch Ingestion Complete ({len(successes)}/{total} succeeded)\n"]

    for res in successes:
        clauses_table = format_clauses_table(res["clauses"])
        summary_parts.append(
            f"### {res['filename']}\n"
            f"**Type:** {res['doc_type']} | **ID:** `{res['doc_id']}` | "
            f"**Clauses:** {len(res['clauses'])} | **Relationships:** {len(res['relationships'])}\n\n"
            f"{clauses_table}\n"
        )

    if failures:
        summary_parts.append("### ❌ Failed Files\n")
        for fname, err in failures:
            summary_parts.append(f"- **{fname}:** {err}\n")

    summary_parts.append(
        f"\nYou can now **ask questions** about these documents or **draft** "
        f"new contracts using them as {'templates' if is_template else 'references'}."
    )

    await cl.Message(content="\n".join(summary_parts)).send()

    cl.user_session.set("last_action", f"Batch ingested {len(successes)}/{total} files as {label}")


def _store_doc_in_session(result: dict):
    """Store a successful ingestion result in session_docs."""
    session_docs = cl.user_session.get("session_docs") or []
    clause_summary = ", ".join(
        f"{c.get('clause_type', 'Unknown')} ({c.get('risk_level', 'unknown')})"
        for c in result["clauses"]
    )
    session_docs.append(
        {
            "doc_id": result["doc_id"],
            "doc_type": result["doc_type"],
            "filename": result["filename"],
            "clauses_count": len(result["clauses"]),
            "clause_summary": clause_summary,
            "is_template": result["is_template"],
        }
    )
    cl.user_session.set("session_docs", session_docs)


async def handle_ingest_playbook(file_el):
    """Handle playbook JSON file ingestion with Neo4j persistence."""
    from legalmind.ingestion.graph_writer import write_playbook_to_graph

    filename = file_el.name or "playbook.json"

    try:
        file_bytes = _read_file_content(file_el)
        playbook_data = json.loads(file_bytes.decode("utf-8"))

        rules = playbook_data.get("rules", [])
        name = playbook_data.get("playbook_name", playbook_data.get("name", filename))
        doc_type = playbook_data.get("doc_type", "Unknown")

        # Persist to Neo4j
        deps = cl.user_session.get("deps")
        playbook_id = await write_playbook_to_graph(
            playbook_data, deps.neo4j_driver, deps.neo4j_database
        )

        # Store in session for later use
        session_playbooks = cl.user_session.get("session_playbooks") or []
        session_playbooks.append(
            {
                "playbook_id": playbook_id,
                "name": name,
                "doc_type": doc_type,
                "rules_count": len(rules),
            }
        )
        cl.user_session.set("session_playbooks", session_playbooks)

        await cl.Message(
            content=(
                f"## ✅ Playbook Imported & Saved\n\n"
                f"**Name:** {name}\n"
                f"**Document Type:** {doc_type}\n"
                f"**Playbook ID:** `{playbook_id}`\n"
                f"**Rules Loaded:** {len(rules)}\n\n"
                f"You can now upload a contract and run a **playbook check** against these rules."
            ),
        ).send()

        return playbook_id

    except json.JSONDecodeError:
        await cl.Message(
            content="❌ **Invalid JSON file.** Please check the format and try again.",
        ).send()
    except Exception as e:
        logger.error("Playbook import failed", error=str(e))
        await cl.Message(
            content=f"❌ **Playbook import failed:** {e}",
        ).send()
    return None
