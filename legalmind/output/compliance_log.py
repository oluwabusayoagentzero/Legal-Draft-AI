"""
LegalMind — Compliance Log Generator

Generates a regulatory compliance log documenting what was checked,
what was flagged, and how conflicts were resolved.
"""

from __future__ import annotations

import json
from datetime import datetime


def generate_compliance_log(
    draft_doc: dict,
    conflict_report: dict | None,
    playbook_report: dict | None,
) -> dict:
    """
    Generate a regulatory compliance log for the draft.

    Args:
        draft_doc: The draft document dict
        conflict_report: ConflictReport dict (if any conflicts were found)
        playbook_report: PlaybookReport dict (if playbook check ran)

    Returns:
        Compliance log dict
    """
    log = {
        "generated_at": datetime.utcnow().isoformat(),
        "document": {
            "title": draft_doc.get("title", ""),
            "type": draft_doc.get("doc_type", ""),
            "jurisdiction": draft_doc.get("jurisdiction", ""),
            "governing_law": draft_doc.get("governing_law", ""),
        },
        "regulatory_checks": [],
        "playbook_checks": [],
        "overall_status": "compliant",
    }

    # Regulatory conflict findings
    if conflict_report:
        findings = conflict_report.get("findings", [])
        for finding in findings:
            log["regulatory_checks"].append({
                "clause_type": finding.get("clause_type", ""),
                "regulation": finding.get("regulation_title", ""),
                "source": finding.get("regulation_source", ""),
                "severity": finding.get("severity", ""),
                "description": finding.get("conflict_description", ""),
                "resolution": finding.get("status", "pending"),
            })

        if conflict_report.get("critical_count", 0) > 0:
            if not conflict_report.get("can_finalize", True):
                log["overall_status"] = "has_unresolved_critical"
            else:
                log["overall_status"] = "resolved_with_changes"

    # Playbook findings
    if playbook_report:
        for finding in playbook_report.get("findings", []):
            log["playbook_checks"].append({
                "rule_id": finding.get("rule_id", ""),
                "clause_type": finding.get("clause_type", ""),
                "risk_flag": finding.get("risk_flag", ""),
                "finding": finding.get("finding", ""),
                "recommendation": finding.get("recommendation", ""),
            })

        missing = playbook_report.get("missing_required_clauses", [])
        if missing:
            log["missing_required_clauses"] = missing
            log["overall_status"] = "incomplete"

    return log
