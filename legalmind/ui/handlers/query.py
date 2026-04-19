"""
LegalMind — Query Handler

Routes questions through the query agent (after orchestrator routing in app.py),
displays answers with citations. Maintains session continuity.

Context Flow:
  Orchestrator → orchestrator_context (sub_request, doc_type, etc.)
  Session → session_docs, query_history (pydantic-ai native messages)
  Combined → enriched prompt passed to query_agent
"""

from __future__ import annotations

import chainlit as cl
import structlog

from legalmind.agents.query_agent import query_agent

logger = structlog.get_logger()


async def handle_query_message(
    msg: cl.Message,
    orchestrator_context: dict | None = None,
):
    """Handle free-form questions over the knowledge graph.

    Args:
        msg: The Chainlit message from the user
        orchestrator_context: Optional dict from the orchestrator containing:
            - sub_request: The cleaned/structured version of the user's request
            - doc_type: Detected document type (if any)
            - jurisdiction: Detected jurisdiction (if any)
            - intent: The routing intent ("query")
            - confidence: Routing confidence score
    """
    deps = cl.user_session.get("deps")

    # Reuse session_id from the session
    session_id = cl.user_session.get("session_id")
    deps.session_id = session_id

    # Retrieve saved pydantic-ai message history for multi-turn continuity
    # This accumulates across turns — each call appends new messages
    query_history = cl.user_session.get("query_history") or []

    # ── Build the enriched prompt ──
    prompt_parts = []

    # 1. Session documents context
    session_docs = cl.user_session.get("session_docs") or []
    if session_docs:
        docs_context = "\n".join(
            f"- {d['filename']} (type: {d['doc_type']}, doc_id: {d['doc_id']}, "
            f"clauses: {d['clause_summary']})"
            for d in session_docs
        )
        prompt_parts.append(
            f"Documents in this session:\n{docs_context}\n"
            f"When the user refers to 'the document' or 'this document', they likely mean "
            f"the most recently uploaded one (doc_id: {session_docs[-1]['doc_id']}).\n"
            f"Use the doc_id to filter your searches when relevant."
        )

    # 2. Orchestrator context (if available — first message in a query flow)
    if orchestrator_context:
        orch_parts = []
        if orchestrator_context.get("sub_request"):
            orch_parts.append(
                f"Orchestrator interpretation: {orchestrator_context['sub_request']}"
            )
        if orchestrator_context.get("doc_type"):
            orch_parts.append(f"Detected document type: {orchestrator_context['doc_type']}")
        if orchestrator_context.get("jurisdiction"):
            orch_parts.append(f"Detected jurisdiction: {orchestrator_context['jurisdiction']}")
        if orch_parts:
            prompt_parts.append("\n".join(orch_parts))

    # 3. Conversation history summary (for context when query_history is empty)
    if not query_history:
        message_history = cl.user_session.get("message_history") or []
        if message_history:
            recent = message_history[-6:]  # Last 6 turns
            history_lines = "\n".join(f"  [{m['role']}]: {m['text']}" for m in recent)
            prompt_parts.append(f"Recent conversation:\n{history_lines}")

    # 4. The actual user message
    prompt_parts.append(f"User question: {msg.content}")

    prompt = "\n\n".join(prompt_parts)

    try:
        async with cl.Step(name="🔍 Searching Knowledge Graph", type="tool") as step:
            result = await query_agent.run(
                prompt,
                deps=deps,
                message_history=query_history,
            )
            # Accumulate message history: append new messages to existing history
            # This gives the agent multi-turn memory across consecutive queries
            updated_history = list(query_history) + list(result.new_messages())
            # Cap at last 40 messages to prevent context overflow
            if len(updated_history) > 40:
                updated_history = updated_history[-40:]
            cl.user_session.set("query_history", updated_history)
            step.output = "Search complete"

        answer = result.output
        await cl.Message(content=answer).send()

        # Save the assistant's answer to the orchestrator-level history too
        # so the orchestrator has context on the next routing decision
        _append_history = cl.user_session.get("_append_history_fn")
        if _append_history:
            _append_history("assistant", answer)
        else:
            # Fallback: directly update message_history
            history = cl.user_session.get("message_history") or []
            history.append({"role": "assistant", "text": answer[:500]})
            if len(history) > 20:
                history = history[-20:]
            cl.user_session.set("message_history", history)

    except Exception as e:
        logger.error("Query failed", error=str(e))
        await cl.Message(
            content=f"❌ **Query failed:** {e}\n\nPlease try rephrasing your question.",
        ).send()
