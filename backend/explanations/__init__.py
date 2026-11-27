"""Plain-language, evidence-based explanations of detected anomalies.

See backend/explanations/README.md. Main entry points:
build_context, explain, explain_many.
"""

from .explain import CONTRACT_COLUMNS, Explanation, explain, explain_many
from .references import EvidenceContext, build_context

__all__ = ["build_context", "explain", "explain_many", "Explanation", "EvidenceContext", "CONTRACT_COLUMNS"]
