from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def format_number(value: Any, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def write_theory_report(output_dir: Path, theory: dict[str, Any]) -> None:
    path = output_dir / "theory_report.md"
    time_ms = theory["theory_completion_time_lower_bound_ns"] / 1e6
    lines = [
        "# Theory Bound Report",
        "",
        f"- Case: `{theory['case_dir']}`",
        f"- Workload: `{theory['workload']}`",
        f"- Algorithm: `{theory['algo']}` ({theory['support_level']})",
        f"- Model: `{theory['model']}`",
        f"- Route mode: `{theory['route_mode']}`",
        f"- Routing policy: `{json.dumps(theory.get('routing_policy', {}), sort_keys=True)}`",
        f"- Multipath phases: {theory.get('multipath_phase_count', 0)}",
        f"- SciPy used: {str(theory.get('scipy_used', False)).lower()}",
        f"- Rank count: {theory['rank_count']}",
        f"- Bytes per rank: {format_number(theory.get('bytes_per_rank'), 0)}",
        f"- Total wire bytes: {format_number(theory.get('total_wire_bytes'), 0)}",
        f"- Completion-time lower bound: {format_number(time_ms)} ms",
        "- Per-rank bandwidth upper bound: "
        f"{format_number(theory.get('theory_per_rank_bandwidth_upper_bound_Gbps'))} Gbps",
        "- Aggregate payload bandwidth upper bound: "
        f"{format_number(theory.get('theory_aggregate_payload_bandwidth_upper_bound_Gbps'))} Gbps",
        "- Wire bandwidth upper bound: "
        f"{format_number(theory.get('theory_wire_bandwidth_upper_bound_Gbps'))} Gbps",
        f"- Bottleneck phase: {theory.get('bottleneck_phase')}",
        f"- Bottleneck resource: `{theory.get('bottleneck_resource')}`",
        "",
        "## Input Coverage",
        "",
    ]
    for category, details in theory.get("input_coverage", {}).items():
        lines.append(f"- {category}: `{json.dumps(details, sort_keys=True)}`")
    algorithm_reference = theory.get("algorithm_reference", {})
    lines.extend(
        [
            "",
            "## Algorithm Reference",
            "",
            f"- Available: {str(algorithm_reference.get('available', False)).lower()}",
            f"- Role: `{algorithm_reference.get('role', 'n/a')}`",
            f"- Formula: `{algorithm_reference.get('formula', 'n/a')}`",
            "- Completion-time reference: "
            f"{format_number(algorithm_reference.get('completion_time_ns'))} ns",
            "",
            "## Assumptions",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in theory.get("assumptions", []))
    if theory.get("warnings"):
        lines.extend(["", "## Warnings", ""])
        lines.extend(f"- {item}" for item in theory["warnings"][:30])
    lines.extend(
        [
            "",
            "## Phase Bounds",
            "",
            "| Phase | Bound (ns) | Bytes | Solver | Paths | Bottleneck |",
            "|---:|---:|---:|---|---:|---|",
        ]
    )
    for phase in theory.get("phase_bounds", []):
        lines.append(
            f"| {phase['phase_id']} | {format_number(phase['lower_bound_ns'])} | "
            f"{phase['phase_bytes']} | `{phase.get('route_solver')}` | "
            f"{phase.get('candidate_path_count')} | `{phase.get('bottleneck_link')}` |"
        )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_validation_outputs(output_dir: Path, validation: dict[str, Any]) -> None:
    write_json(output_dir / "validation_summary.json", validation)
    csv_path = output_dir / "validation_summary.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["metric", "theory", "simulation", "attainment"])
        writer.writerow(
            [
                "completion_time_ns",
                validation["theory_completion_time_lower_bound_ns"],
                validation["simulation_completion_time_ns"],
                validation.get("completion_time_attainment"),
            ]
        )
        writer.writerow(
            [
                f"{validation['preferred_metric']}_bandwidth_Gbps",
                validation.get("theory_bandwidth_upper_bound_Gbps"),
                validation.get("simulation_bandwidth_Gbps"),
                validation.get("bandwidth_attainment"),
            ]
        )

    report_path = output_dir / "validation_report.md"
    lines = [
        "# Theory Validation Report",
        "",
        f"- Case: `{validation['case_dir']}`",
        "- Theory completion-time lower bound: "
        f"{format_number(validation['theory_completion_time_lower_bound_ns'])} ns",
        "- Simulation completion time: "
        f"{format_number(validation['simulation_completion_time_ns'])} ns",
        "- Completion-time attainment: "
        f"{format_ratio(validation.get('completion_time_attainment'))}",
        f"- Preferred metric: `{validation['preferred_metric']}`",
        "- Theory bandwidth upper bound: "
        f"{format_number(validation.get('theory_bandwidth_upper_bound_Gbps'))} Gbps",
        "- Simulation bandwidth: "
        f"{format_number(validation.get('simulation_bandwidth_Gbps'))} Gbps",
        f"- Bandwidth attainment: {format_ratio(validation.get('bandwidth_attainment'))}",
    ]
    if validation.get("anomaly_flags"):
        lines.extend(["", "## Anomaly Flags", ""])
        lines.extend(f"- {flag}" for flag in validation["anomaly_flags"])
    diagnosis = validation.get("automatic_diagnosis")
    if diagnosis:
        task_completion = diagnosis.get("task_completion", {})
        largest_phase = diagnosis.get("largest_gap_phase")
        lines.extend(
            [
                "",
                "## Automatic Diagnosis",
                "",
                f"- Status: `{diagnosis.get('status')}`",
                f"- Gap class: `{diagnosis.get('gap_class')}`",
                "- Completed tasks: "
                f"{task_completion.get('completed', 0)} / "
                f"{task_completion.get('expected', 0)}",
                "- Largest-gap phase: "
                f"{largest_phase.get('phase_id') if largest_phase else 'n/a'}",
                "- Theoretical bottleneck: "
                f"`{diagnosis.get('theoretical_bottleneck') or 'n/a'}`",
                "- Bottleneck average utilization: "
                f"{format_ratio(diagnosis.get('bottleneck_average_utilization'))}",
                "",
                "### Findings",
                "",
            ]
        )
        lines.extend(f"- {finding}" for finding in diagnosis.get("findings", []))
        if not diagnosis.get("findings"):
            lines.append("- None.")
        lines.extend(["", "### Missing Evidence", ""])
        lines.extend(f"- {item}" for item in diagnosis.get("missing_evidence", []))
        if not diagnosis.get("missing_evidence"):
            lines.append("- None.")
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_ratio(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.2f}%"
