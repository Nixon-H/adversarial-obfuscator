"""
dependency_graph/__init__.py

Purpose:
Exports DependencyGraphValidator for use by the meta-assurance pipeline.

Architectural Role:
Package init for the Dependency Graph Validation feature (F188).

Security Relevance:
Circular dependencies can mask security boundary violations.
"""

from scripts.dependency_graph.validator import (  # noqa: F401
    DependencyGraphValidator,
    DependencyReport,
)

__all__ = ["DependencyGraphValidator", "DependencyReport"]
