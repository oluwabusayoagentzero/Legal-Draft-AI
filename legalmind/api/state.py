"""
LegalMind — Application State

Shared state module to avoid circular imports between main.py and routes.
"""

from __future__ import annotations

from legalmind.agents.dependencies import LegalMindDeps

# Global deps — populated at startup by main.py lifespan
deps: LegalMindDeps | None = None


def get_deps() -> LegalMindDeps:
    """Get the global dependencies instance. Raises if not initialized."""
    if deps is None:
        raise RuntimeError("LegalMind services not initialized")
    return deps
