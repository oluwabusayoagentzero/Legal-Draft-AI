"""
LegalMind — Regulatory Sources

Allowed domains per jurisdiction for Pydantic AI's built-in WebSearchTool.
"""

from __future__ import annotations

# ============================================================
# Allowed Domains by Jurisdiction
# ============================================================

ALLOWED_DOMAINS: dict[str, list[str]] = {
    "Nigeria": [
        "labour.gov.ng",
        "cac.gov.ng",
        "firs.gov.ng",
        "ilo.org",
        "lands.gov.ng",
        "court.gov.ng",
        "nassnig.org",
    ],
    "UK": [
        "legislation.gov.uk",
        "gov.uk",
        "judiciary.uk",
    ],
    "US": [
        "dol.gov",
        "eeoc.gov",
        "law.cornell.edu",
        "hud.gov",
        "irs.gov",
        "congress.gov",
    ],
}

# Fallback for unknown jurisdictions — broad legal sources
DEFAULT_ALLOWED_DOMAINS: list[str] = [
    "law.cornell.edu",
    "ilo.org",
    "wipo.int",
    "uncitral.un.org",
]


def get_allowed_domains(jurisdiction: str) -> list[str]:
    """
    Get the list of allowed domains for regulatory web search
    based on the jurisdiction.

    Falls back to default if jurisdiction is not recognized.
    """
    # Try exact match first
    if jurisdiction in ALLOWED_DOMAINS:
        return ALLOWED_DOMAINS[jurisdiction]

    # Try case-insensitive partial match
    jurisdiction_lower = jurisdiction.lower()
    for key, domains in ALLOWED_DOMAINS.items():
        if key.lower() in jurisdiction_lower or jurisdiction_lower in key.lower():
            return domains

    return DEFAULT_ALLOWED_DOMAINS
