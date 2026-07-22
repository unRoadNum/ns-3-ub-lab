#!/usr/bin/env python3
"""CLI for OpenUSim theory bounds and simulation validation."""

from __future__ import annotations

import argparse
from pathlib import Path

from theory_validation import (
    TheoryConfig,
    compare_simulation,
    compute_theory,
    diagnose_theory_gap,
    load_theory_summary,
    parse_size_bytes,
    write_json,
    write_theory_report,
    write_validation_outputs,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compute pre-run theory bounds and post-run validation for one OpenUSim case."
    )
    parser.add_argument("--case-dir", required=True, help="Case directory containing CSV inputs")
    parser.add_argument(
        "--mode",
        choices=("pre", "post"),
        required=True,
        help="pre computes theory only; post compares existing theory and simulation outputs",
    )
    parser.add_argument(
        "--workload",
        default="auto",
        help="Workload family. v1 infers AllReduce-like cases from traffic/spec when possible.",
    )
    parser.add_argument(
        "--algo",
        default="auto",
        choices=("auto", "ar_ring", "ar_nhr", "ar_rhd", "unknown"),
        help="Collective algorithm, or auto to infer from experiment-spec/case name.",
    )
    parser.add_argument(
        "--metric",
        default="per-rank",
        choices=("per-rank", "aggregate", "wire"),
        help="Preferred bandwidth metric for summary reporting.",
    )
    parser.add_argument(
        "--route-mode",
        default="auto",
        choices=("auto", "fixed"),
        help=(
            "auto uses direct calculation for unique paths and linear programming for "
            "multipath; fixed rejects non-unique routes"
        ),
    )
    parser.add_argument(
        "--bytes-per-rank",
        type=parse_size_bytes,
        default=None,
        help="Optional payload override such as 1MB or 1073741824B",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Output directory. Defaults to {case_dir}/output",
    )
    return parser.parse_args()


def run() -> None:
    args = parse_args()
    case_dir = Path(args.case_dir).resolve()
    output_dir = Path(args.output_dir).resolve() if args.output_dir else case_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.mode == "pre":
        config = TheoryConfig(
            workload=args.workload,
            algo=args.algo,
            metric=args.metric,
            route_mode=args.route_mode,
            bytes_per_rank=args.bytes_per_rank,
        )
        theory = compute_theory(case_dir, config)
        write_json(output_dir / "theory_summary.json", theory)
        write_theory_report(output_dir, theory)
        print(f"Wrote {output_dir / 'theory_summary.json'}")
        print(f"Wrote {output_dir / 'theory_report.md'}")
        return

    theory = load_theory_summary(output_dir)
    validation = compare_simulation(case_dir, output_dir, theory)
    validation["automatic_diagnosis"] = diagnose_theory_gap(case_dir, theory, validation)
    write_validation_outputs(output_dir, validation)
    print(f"Wrote {output_dir / 'validation_summary.csv'}")
    print(f"Wrote {output_dir / 'validation_report.md'}")


if __name__ == "__main__":
    run()
