"""Reusable theory-bound calculation and validation APIs."""

from .bound_calculator import (
    SUPPORTED_ALGOS,
    bandwidth_gbps,
    compute_critical_path,
    compute_theory,
    compute_theory_from_traffic,
)
from .case_loader import (
    load_theory_context,
    parse_routes,
    parse_size_bytes,
)
from .data_models import TheoryConfig, TheoryContext
from .report_writer import write_json, write_theory_report, write_validation_outputs
from .result_comparator import (
    classify_gap,
    compare_simulation,
    diagnose_theory_gap,
    load_theory_summary,
)

__all__ = [
    "SUPPORTED_ALGOS",
    "TheoryConfig",
    "TheoryContext",
    "bandwidth_gbps",
    "classify_gap",
    "compare_simulation",
    "compute_critical_path",
    "compute_theory",
    "compute_theory_from_traffic",
    "diagnose_theory_gap",
    "load_theory_context",
    "load_theory_summary",
    "parse_routes",
    "parse_size_bytes",
    "write_json",
    "write_theory_report",
    "write_validation_outputs",
]
