"""
LegalMind — Chainlit UI Utilities

Shared helpers for step visualization and formatting.
"""

from __future__ import annotations

import chainlit as cl


async def progress_step(name: str, status: str = "running"):
    """Send a simple progress step message."""
    icon = {
        "running": "⏳",
        "complete": "✅",
        "error": "❌",
    }.get(status, "⏳")

    await cl.Message(
        content=f"{icon} **{name}**",
        author="system",
    ).send()


def format_clauses_table(clauses: list[dict]) -> str:
    """Format a list of clauses as a markdown table."""
    if not clauses:
        return "_No clauses found._"

    lines = ["| # | Type | Risk Level |", "|---|------|------------|"]
    for i, clause in enumerate(clauses, 1):
        clause_type = clause.get("clause_type", "Unknown")
        risk = clause.get("risk_level", "—")
        lines.append(f"| {i} | {clause_type} | {risk} |")
    return "\n".join(lines)


def format_findings_table(findings: list[dict]) -> str:
    """Format playbook findings as a markdown table."""
    if not findings:
        return "✅ **No issues found!** The document passes all playbook checks."

    lines = [
        "| # | Rule | Severity | Finding |",
        "|---|------|----------|---------|",
    ]
    for i, f in enumerate(findings, 1):
        severity_icon = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(
            f.get("severity", "").lower(), "⚪"
        )
        lines.append(
            f"| {i} | {f.get('rule_name', '—')} | {severity_icon} {f.get('severity', '—')} | {f.get('finding', '—')} |"
        )
    return "\n".join(lines)
