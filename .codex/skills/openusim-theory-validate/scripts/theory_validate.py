#!/usr/bin/env python3
"""Formula-only AllReduce theory bounds and simulation comparison."""

from __future__ import annotations

import argparse
import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


BANDWIDTH_UNITS = {
    "bps": 1.0,
    "kbps": 1e3,
    "mbps": 1e6,
    "gbps": 1e9,
    "tbps": 1e12,
    "b/s": 1.0,
    "kb/s": 8e3,
    "mb/s": 8e6,
    "gb/s": 8e9,
    "tb/s": 8e12,
}

TIME_UNITS_TO_NS = {
    "ps": 1e-3,
    "ns": 1.0,
    "us": 1e3,
    "ms": 1e6,
    "s": 1e9,
}

SIZE_UNITS_TO_BYTES = {
    "b": 1,
    "byte": 1,
    "bytes": 1,
    "kb": 1024,
    "kib": 1024,
    "mb": 1024**2,
    "mib": 1024**2,
    "gb": 1024**3,
    "gib": 1024**3,
    "tb": 1024**4,
    "tib": 1024**4,
}

SUPPORTED_ALGORITHMS = ("ar_fullmesh", "ar_ring", "ar_nhr", "ar_nhr_oneshot", "ar_rhd")


@dataclass(frozen=True)
class FormulaInputs:
    algorithm: str
    rank_count: int
    bytes_per_rank: int
    alpha_ns: float
    beta_bytes_per_second: float
    sources: dict[str, str]


@dataclass(frozen=True)
class FormulaTerms:
    effective_variant: str
    sequential_rounds: int
    communication_volume_bytes_per_rank: float
    critical_path_transfer_bytes: float
    symbolic_formula: str
    details: dict[str, int]


def parse_quantity(
    value: str | int | float,
    units: dict[str, float],
    kind: str,
    default_unit: str,
) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().strip('"').lstrip("+")
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z/]*)", text)
    if not match:
        raise argparse.ArgumentTypeError(f"invalid {kind}: {value}")
    number = float(match.group(1))
    unit = (match.group(2) or default_unit).lower()
    if unit not in units:
        raise argparse.ArgumentTypeError(f"unsupported {kind} unit: {unit}")
    return number * units[unit]


def parse_size_bytes(value: str | int | float) -> int:
    if isinstance(value, (int, float)):
        size = int(value)
    else:
        text = str(value).strip().strip('"').lstrip("+")
        match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]*)", text)
        if not match:
            raise argparse.ArgumentTypeError(f"invalid size value: {value}")
        number = float(match.group(1))
        unit = (match.group(2) or "B").lower()
        if unit not in SIZE_UNITS_TO_BYTES:
            raise argparse.ArgumentTypeError(f"unsupported size unit: {unit}")
        size = int(number * SIZE_UNITS_TO_BYTES[unit])
    if size <= 0:
        raise argparse.ArgumentTypeError("bytes per rank must be greater than zero")
    return size


def parse_bandwidth_bps(value: str | int | float) -> float:
    bandwidth = parse_quantity(value, BANDWIDTH_UNITS, "bandwidth", "bps")
    if bandwidth <= 0:
        raise argparse.ArgumentTypeError("bandwidth must be greater than zero")
    return bandwidth


def parse_time_ns(value: str | int | float) -> float:
    latency = parse_quantity(value, TIME_UNITS_TO_NS, "latency", "ns")
    if latency < 0:
        raise argparse.ArgumentTypeError("latency must be non-negative")
    return latency


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def unique_value(values: list[Any], description: str, override_name: str) -> Any:
    unique = []
    for value in values:
        if value not in unique:
            unique.append(value)
    if not unique:
        raise ValueError(f"no {description} values were found")
    if len(unique) != 1:
        rendered = ", ".join(str(value) for value in unique[:8])
        raise ValueError(
            f"multiple {description} values were found ({rendered}); "
            f"the formula model requires one scalar value, so pass {override_name} explicitly"
        )
    return unique[0]


def read_experiment_spec(case_dir: Path) -> str:
    path = case_dir / "experiment-spec.md"
    if not path.is_file():
        raise FileNotFoundError(
            f"formula input source missing: {path}; provide the missing CLI overrides"
        )
    return path.read_text(encoding="utf-8", errors="ignore")


def infer_algorithm(spec_text: str) -> str:
    algorithms = sorted(
        set(re.findall(r"\bar_(?:fullmesh|ring|nhr_oneshot|nhr|rhd)\b", spec_text.lower()))
    )
    if len(algorithms) != 1:
        raise ValueError(
            "experiment-spec.md must identify exactly one of ar_fullmesh, ar_ring, ar_nhr, "
            "ar_nhr_oneshot, or ar_rhd; pass --algo explicitly"
        )
    return algorithms[0]


def infer_rank_count(spec_text: str) -> int:
    matches = re.findall(r"\bcomm_domain_size\b`?\s*[:=]\s*`?([0-9]+)", spec_text, re.IGNORECASE)
    values = [int(value) for value in matches]
    rank_count = unique_value(values, "comm_domain_size", "--ranks")
    if rank_count < 1:
        raise ValueError("comm_domain_size must be at least one")
    return rank_count


def infer_bytes_per_rank(spec_text: str) -> int:
    matches = re.findall(
        r"\bdata_size\b`?\s*[:=]\s*`?([0-9]+(?:\.[0-9]+)?\s*[A-Za-z]+)",
        spec_text,
        re.IGNORECASE,
    )
    values = [parse_size_bytes(value) for value in matches]
    return unique_value(values, "per-rank data_size", "--bytes-per-rank")


def read_topology_scalars(
    case_dir: Path, *, need_bandwidth: bool, need_latency: bool
) -> tuple[float | None, float | None]:
    path = case_dir / "topology.csv"
    if not path.is_file():
        raise FileNotFoundError(
            f"formula input source missing: {path}; provide --bandwidth and --latency"
        )
    rows = read_csv(path)
    if not rows:
        raise ValueError(f"topology.csv is empty: {path}")
    bandwidth = None
    latency = None
    if need_bandwidth:
        bandwidths = [parse_bandwidth_bps(row["bandwidth"]) for row in rows]
        bandwidth = unique_value(bandwidths, "topology.csv bandwidth", "--bandwidth")
    if need_latency:
        latencies = [parse_time_ns(row["delay"]) for row in rows]
        latency = unique_value(latencies, "topology.csv delay", "--latency")
    return bandwidth, latency


def resolve_formula_inputs(
    case_dir: Path | None,
    *,
    algorithm: str,
    rank_count: int | None,
    bytes_per_rank: int | None,
    bandwidth_bps: float | None,
    latency_ns: float | None,
) -> FormulaInputs:
    needs_spec = algorithm == "auto" or rank_count is None or bytes_per_rank is None
    spec_text = read_experiment_spec(case_dir) if needs_spec and case_dir else ""
    sources: dict[str, str] = {}

    if algorithm == "auto":
        if case_dir is None:
            raise ValueError("--algo is required when --case-dir is not provided")
        algorithm = infer_algorithm(spec_text)
        sources["algorithm"] = "experiment-spec.md"
    else:
        sources["algorithm"] = "cli:--algo"

    if rank_count is None:
        if case_dir is None:
            raise ValueError("--ranks is required when --case-dir is not provided")
        rank_count = infer_rank_count(spec_text)
        sources["rank_count"] = "experiment-spec.md:comm_domain_size"
    else:
        sources["rank_count"] = "cli:--ranks"

    if bytes_per_rank is None:
        if case_dir is None:
            raise ValueError("--bytes-per-rank is required when --case-dir is not provided")
        bytes_per_rank = infer_bytes_per_rank(spec_text)
        sources["bytes_per_rank"] = "experiment-spec.md:data_size"
    else:
        sources["bytes_per_rank"] = "cli:--bytes-per-rank"

    topology_bandwidth = None
    topology_latency = None
    if bandwidth_bps is None or latency_ns is None:
        if case_dir is None:
            missing = "--bandwidth" if bandwidth_bps is None else "--latency"
            raise ValueError(f"{missing} is required when --case-dir is not provided")
        topology_bandwidth, topology_latency = read_topology_scalars(
            case_dir,
            need_bandwidth=bandwidth_bps is None,
            need_latency=latency_ns is None,
        )

    if bandwidth_bps is None:
        bandwidth_bps = topology_bandwidth
        sources["beta_bytes_per_second"] = "topology.csv:uniform bandwidth (converted from bit/s)"
    else:
        sources["beta_bytes_per_second"] = "cli:--bandwidth"

    if latency_ns is None:
        latency_ns = topology_latency
        sources["alpha_ns"] = "topology.csv:uniform delay (static-latency proxy)"
    else:
        sources["alpha_ns"] = "cli:--latency"

    if algorithm not in SUPPORTED_ALGORITHMS:
        raise ValueError(f"unsupported AllReduce algorithm: {algorithm}")
    if rank_count < 1:
        raise ValueError("rank count must be at least one")
    if bytes_per_rank <= 0:
        raise ValueError("bytes per rank must be greater than zero")
    if bandwidth_bps is None or bandwidth_bps <= 0:
        raise ValueError("bandwidth must be greater than zero")
    if latency_ns is None or latency_ns < 0:
        raise ValueError("latency must be non-negative")

    return FormulaInputs(
        algorithm=algorithm,
        rank_count=rank_count,
        bytes_per_rank=bytes_per_rank,
        alpha_ns=latency_ns,
        beta_bytes_per_second=bandwidth_bps / 8,
        sources=sources,
    )


def is_power_of_two(value: int) -> bool:
    return value > 0 and value & (value - 1) == 0


def formula_terms(algorithm: str, rank_count: int, bytes_per_rank: int) -> FormulaTerms:
    if rank_count < 1:
        raise ValueError("rank count must be at least one")
    if bytes_per_rank <= 0:
        raise ValueError("bytes per rank must be greater than zero")
    if rank_count == 1:
        return FormulaTerms(
            effective_variant="single_rank_noop",
            sequential_rounds=0,
            communication_volume_bytes_per_rank=0.0,
            critical_path_transfer_bytes=0.0,
            symbolic_formula="T = 0",
            details={},
        )

    if algorithm == "ar_ring":
        return FormulaTerms(
            effective_variant="ring",
            sequential_rounds=2 * (rank_count - 1),
            communication_volume_bytes_per_rank=(
                2 * (rank_count - 1) * bytes_per_rank / rank_count
            ),
            critical_path_transfer_bytes=(
                2 * (rank_count - 1) * bytes_per_rank / rank_count
            ),
            symbolic_formula="T = 2(N-1)alpha + 2((N-1)/N)(S/beta)",
            details={},
        )

    if algorithm == "ar_rhd":
        exponent = rank_count.bit_length() - 1
        if is_power_of_two(rank_count):
            return FormulaTerms(
                effective_variant="halving_doubling_power_of_two",
                sequential_rounds=2 * exponent,
                communication_volume_bytes_per_rank=(
                    2 * (rank_count - 1) * bytes_per_rank / rank_count
                ),
                critical_path_transfer_bytes=(
                    2 * (rank_count - 1) * bytes_per_rank / rank_count
                ),
                symbolic_formula=("T = 2(log2 N)alpha + 2((N-1)/N)(S/beta)"),
                details={"log2_rank_count": exponent},
            )
        return FormulaTerms(
            effective_variant="recursive_halving_doubling_non_power_of_two",
            sequential_rounds=2 + 2 * exponent,
            communication_volume_bytes_per_rank=(2 * (2 - 1 / (2**exponent)) * bytes_per_rank),
            critical_path_transfer_bytes=(2 * (2 - 1 / (2**exponent)) * bytes_per_rank),
            symbolic_formula=("T = (2+2*floor(log2 N))alpha + " "2(2-1/2^floor(log2 N))(S/beta)"),
            details={"floor_log2_rank_count": exponent},
        )

    if algorithm == "ar_nhr":
        step_count = (rank_count - 1).bit_length()
        return FormulaTerms(
            effective_variant="nonuniform_hierarchical_ring",
            sequential_rounds=2 * step_count,
            communication_volume_bytes_per_rank=(
                2 * (rank_count - 1) * bytes_per_rank / rank_count
            ),
            critical_path_transfer_bytes=(
                2 * (rank_count - 1) * bytes_per_rank / rank_count
            ),
            symbolic_formula=("T = 2ceil(log2(N))alpha + 2((N-1)/N)(S/beta)"),
            details={"ceil_log2_rank_count": step_count},
        )

    if algorithm == "ar_nhr_oneshot":
        step_count = (rank_count - 1).bit_length()
        return FormulaTerms(
            effective_variant="nhr_oneshot_binomial_tree",
            sequential_rounds=2 * step_count,
            communication_volume_bytes_per_rank=2 * step_count * bytes_per_rank,
            critical_path_transfer_bytes=2 * step_count * bytes_per_rank,
            symbolic_formula="T = 2ceil(log2(N))alpha + 2ceil(log2(N))(S/beta)",
            details={"ceil_log2_rank_count": step_count},
        )

    if algorithm == "ar_fullmesh":
        return FormulaTerms(
            effective_variant="mesh_reduce_scatter_allgather",
            sequential_rounds=2,
            communication_volume_bytes_per_rank=(
                2 * (rank_count - 1) * bytes_per_rank / rank_count
            ),
            critical_path_transfer_bytes=2 * bytes_per_rank / rank_count,
            symbolic_formula="T = 2alpha + 2(S/N)/beta",
            details={},
        )

    raise ValueError(f"unsupported AllReduce algorithm: {algorithm}")


def bandwidth_gbps(bytes_count: int, time_ns: float) -> float | None:
    if time_ns <= 0:
        return None
    return bytes_count * 8 / time_ns


def compute_theory(inputs: FormulaInputs, case_dir: Path | None = None) -> dict[str, Any]:
    terms = formula_terms(inputs.algorithm, inputs.rank_count, inputs.bytes_per_rank)
    startup_component_ns = terms.sequential_rounds * inputs.alpha_ns
    transfer_seconds = terms.critical_path_transfer_bytes / inputs.beta_bytes_per_second
    transfer_component_ns = transfer_seconds * 1e9
    total_ns = startup_component_ns + transfer_component_ns

    return {
        "schema_version": 3,
        "case_dir": str(case_dir) if case_dir else None,
        "model": "formula-only-allreduce",
        "cost_model": "alpha-beta",
        "model_scope": "one communication domain; concurrent equal domains do not multiply time",
        "algorithm": inputs.algorithm,
        "effective_variant": terms.effective_variant,
        "rank_count": inputs.rank_count,
        "bytes_per_rank": inputs.bytes_per_rank,
        "alpha_ns": inputs.alpha_ns,
        "beta_bytes_per_second": inputs.beta_bytes_per_second,
        "parameter_sources": inputs.sources,
        "formula": terms.symbolic_formula,
        "formula_terms": {
            "sequential_rounds": terms.sequential_rounds,
            "communication_volume_bytes_per_rank": terms.communication_volume_bytes_per_rank,
            **terms.details,
        },
        "startup_component_ns": startup_component_ns,
        "transfer_component_ns": transfer_component_ns,
        "theory_completion_time_lower_bound_ns": total_ns,
        "theory_per_rank_bandwidth_upper_bound_Gbps": bandwidth_gbps(
            inputs.bytes_per_rank, total_ns
        ),
        "input_coverage": {
            "algorithm_configuration": ["algorithm", "comm_domain_size", "data_size"],
            "hardware_configuration": ["scalar startup latency alpha", "scalar bandwidth beta"],
            "network_traffic": "not parsed; S is the per-rank AllReduce payload",
            "network_topology": (
                "not modeled; topology.csv supplies uniform alpha and beta proxies only"
            ),
        },
        "assumptions": [
            "S is bytes per rank before AllReduce.",
            "Beta is a scalar Byte/s bandwidth available to each modeled exchange.",
            "Alpha is a scalar per-step startup latency; topology.csv delay is only a static-latency proxy.",
            "Reduction compute, protocol overhead, queueing, flow control, and congestion are ignored.",
            "Routing, hop count, multipath, and physical-link contention are not modeled.",
            "Multiple equal communication domains are assumed concurrent; domain_count is not a multiplier.",
        ],
    }


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def format_number(value: Any, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def write_theory_report(output_dir: Path, theory: dict[str, Any]) -> None:
    lines = [
        "# AllReduce Formula Theory Report",
        "",
        f"- Case: `{theory.get('case_dir') or 'direct-input'}`",
        f"- Algorithm: `{theory['algorithm']}`",
        f"- Effective variant: `{theory['effective_variant']}`",
        f"- Model: `{theory['model']}`",
        f"- Cost model: `{theory['cost_model']}`",
        f"- Formula: `{theory['formula']}`",
        f"- N (ranks in one communication domain): {theory['rank_count']}",
        f"- S (bytes per rank): {theory['bytes_per_rank']}",
        f"- Alpha (ns per step): {format_number(theory['alpha_ns'])}",
        "- Beta (Byte/s): " f"{format_number(theory['beta_bytes_per_second'], 0)}",
        "- Sequential communication rounds: "
        f"{theory['formula_terms']['sequential_rounds']}",
        "- Per-rank aggregate communication volume (Byte/rank): "
        f"{format_number(theory['formula_terms']['communication_volume_bytes_per_rank'])}",
        "- Startup component: " f"{format_number(theory['startup_component_ns'])} ns",
        "- Transfer component: " f"{format_number(theory['transfer_component_ns'])} ns",
        "- Completion-time lower bound: "
        f"{format_number(theory['theory_completion_time_lower_bound_ns'])} ns",
        "- Per-rank bandwidth upper bound: "
        f"{format_number(theory['theory_per_rank_bandwidth_upper_bound_Gbps'])} Gbps",
        "",
        "## Parameter Sources",
        "",
    ]
    for name, source in theory["parameter_sources"].items():
        lines.append(f"- {name}: `{source}`")
    lines.extend(["", "## Assumptions", ""])
    lines.extend(f"- {item}" for item in theory["assumptions"])
    (output_dir / "theory_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_theory_summary(output_dir: Path) -> dict[str, Any]:
    path = output_dir / "theory_summary.json"
    if not path.is_file():
        raise FileNotFoundError(f"theory summary missing: {path}")
    theory = json.loads(path.read_text(encoding="utf-8"))
    if theory.get("model") != "formula-only-allreduce":
        raise ValueError("theory_summary.json was not produced by the formula-only model")
    schema_version = theory.get("schema_version")
    if schema_version != 3:
        raise ValueError(
            "theory_summary.json must use schema version 3; " "rerun --mode pre to regenerate it"
        )
    return theory


def classify_gap(attainment: float | None) -> str:
    if attainment is None:
        return "unavailable"
    if attainment > 1.0:
        return "simulation-faster-than-bound"
    if attainment >= 0.9:
        return "near-bound"
    if attainment >= 0.8:
        return "small-gap"
    if attainment >= 0.5:
        return "moderate-gap"
    return "large-gap"


def compare_simulation(case_dir: Path, output_dir: Path, theory: dict[str, Any]) -> dict[str, Any]:
    stats_path = output_dir / "task_statistics.csv"
    if not stats_path.is_file():
        raise FileNotFoundError(f"simulation task statistics missing: {stats_path}")
    rows = read_csv(stats_path)
    if not rows:
        raise ValueError(f"simulation task statistics is empty: {stats_path}")

    completed_rows = [
        row
        for row in rows
        if row.get("taskStartTime(us)") not in (None, "")
        and row.get("taskCompletesTime(us)") not in (None, "")
    ]
    if not completed_rows:
        raise ValueError("task_statistics.csv contains no completed task timing")

    start_us = min(float(row["taskStartTime(us)"]) for row in completed_rows)
    complete_us = max(float(row["taskCompletesTime(us)"]) for row in completed_rows)
    simulation_time_ns = (complete_us - start_us) * 1000.0
    if simulation_time_ns <= 0:
        raise ValueError("simulation completion time must be greater than zero")

    theory_time_ns = float(theory["theory_completion_time_lower_bound_ns"])
    completion_attainment = theory_time_ns / simulation_time_ns
    bytes_per_rank = int(theory["bytes_per_rank"])
    theory_bandwidth = theory.get("theory_per_rank_bandwidth_upper_bound_Gbps")
    simulation_bandwidth = bandwidth_gbps(bytes_per_rank, simulation_time_ns)
    bandwidth_attainment = (
        simulation_bandwidth / theory_bandwidth
        if theory_bandwidth and simulation_bandwidth is not None
        else None
    )

    anomaly_flags = []
    if simulation_time_ns < theory_time_ns:
        anomaly_flags.append("simulation_faster_than_theory_lower_bound")
    if completion_attainment < 0.5:
        anomaly_flags.append("large_gap_to_theory_bound")

    validation = {
        "schema_version": 2,
        "case_dir": str(case_dir),
        "theory_source": str(output_dir / "theory_summary.json"),
        "simulation_source": str(stats_path),
        "expected_task_count": len(rows),
        "completed_task_count": len(completed_rows),
        "simulation_start_us": start_us,
        "simulation_complete_us": complete_us,
        "simulation_completion_time_ns": simulation_time_ns,
        "theory_completion_time_lower_bound_ns": theory_time_ns,
        "completion_time_attainment": completion_attainment,
        "theory_per_rank_bandwidth_upper_bound_Gbps": theory_bandwidth,
        "simulation_per_rank_bandwidth_Gbps": simulation_bandwidth,
        "bandwidth_attainment": bandwidth_attainment,
        "anomaly_flags": anomaly_flags,
    }
    validation["automatic_diagnosis"] = diagnose_formula_gap(validation)
    return validation


def diagnose_formula_gap(validation: dict[str, Any]) -> dict[str, Any]:
    attainment = validation.get("completion_time_attainment")
    gap_class = classify_gap(attainment)
    completed = validation["completed_task_count"]
    expected = validation["expected_task_count"]
    missing_evidence = [
        "The formula-only model does not identify a topology, route, phase, link, or port bottleneck."
    ]

    if completed < expected:
        status = "incomplete"
        findings = [f"Only {completed} of {expected} tasks have complete timing records."]
    elif attainment is not None and attainment > 1.0:
        status = "anomalous"
        findings = [
            "The simulation is faster than the formula result; check N/S/alpha/beta and timing units."
        ]
    elif attainment is not None and attainment >= 0.9:
        status = "no-material-gap"
        findings = ["The simulation completion time is within 10% of the formula bound."]
    else:
        status = "gap-observed"
        findings = [
            "A theory-to-simulation gap exists, but this formula model cannot attribute its cause."
        ]

    return {
        "executed": True,
        "status": status,
        "gap_class": gap_class,
        "findings": findings,
        "missing_evidence": missing_evidence,
    }


def format_ratio(value: Any) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.2f}%"


def write_validation_outputs(output_dir: Path, validation: dict[str, Any]) -> None:
    write_json(output_dir / "validation_summary.json", validation)
    with (output_dir / "validation_summary.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["metric", "theory", "simulation", "attainment"])
        writer.writerow(
            [
                "completion_time_ns",
                validation["theory_completion_time_lower_bound_ns"],
                validation["simulation_completion_time_ns"],
                validation["completion_time_attainment"],
            ]
        )
        writer.writerow(
            [
                "per_rank_bandwidth_Gbps",
                validation["theory_per_rank_bandwidth_upper_bound_Gbps"],
                validation["simulation_per_rank_bandwidth_Gbps"],
                validation["bandwidth_attainment"],
            ]
        )

    diagnosis = validation["automatic_diagnosis"]
    lines = [
        "# Theory Validation Report",
        "",
        f"- Case: `{validation['case_dir']}`",
        "- Theory completion-time lower bound: "
        f"{format_number(validation['theory_completion_time_lower_bound_ns'])} ns",
        "- Simulation completion time: "
        f"{format_number(validation['simulation_completion_time_ns'])} ns",
        f"- Completion-time attainment: {format_ratio(validation['completion_time_attainment'])}",
        "- Theory per-rank bandwidth upper bound: "
        f"{format_number(validation['theory_per_rank_bandwidth_upper_bound_Gbps'])} Gbps",
        "- Simulation per-rank bandwidth: "
        f"{format_number(validation['simulation_per_rank_bandwidth_Gbps'])} Gbps",
        f"- Bandwidth attainment: {format_ratio(validation['bandwidth_attainment'])}",
        f"- Completed tasks: {validation['completed_task_count']} / {validation['expected_task_count']}",
        "",
        "## Automatic Formula-Gap Check",
        "",
        f"- Status: `{diagnosis['status']}`",
        f"- Gap class: `{diagnosis['gap_class']}`",
        "",
        "### Findings",
        "",
    ]
    lines.extend(f"- {item}" for item in diagnosis["findings"])
    lines.extend(["", "### Missing Evidence", ""])
    lines.extend(f"- {item}" for item in diagnosis["missing_evidence"])
    if validation["anomaly_flags"]:
        lines.extend(["", "## Anomaly Flags", ""])
        lines.extend(f"- {item}" for item in validation["anomaly_flags"])
    (output_dir / "validation_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Compute formula-only AllReduce theory bounds from (algorithm, N, S, B, L) "
            "or compare them with one OpenUSim case."
        )
    )
    parser.add_argument("--case-dir", help="Case directory used to infer missing inputs")
    parser.add_argument(
        "--mode",
        choices=("pre", "post"),
        required=True,
        help="pre computes theory; post compares existing theory with task_statistics.csv",
    )
    parser.add_argument(
        "--algo",
        "--algorithm",
        dest="algo",
        default="auto",
        choices=("auto", *SUPPORTED_ALGORITHMS),
        help="AllReduce algorithm; auto reads experiment-spec.md",
    )
    parser.add_argument("--ranks", type=int, help="N: ranks in one communication domain")
    parser.add_argument(
        "--bytes-per-rank",
        type=parse_size_bytes,
        help="S: AllReduce payload per rank, for example 32MB",
    )
    parser.add_argument(
        "--bandwidth",
        type=parse_bandwidth_bps,
        help=(
            "beta input: scalar bandwidth, for example 400Gbps or 50GB/s; "
            "normalized internally to Byte/s"
        ),
    )
    parser.add_argument(
        "--latency",
        type=parse_time_ns,
        help="alpha input: scalar per-step startup latency, for example 10ns",
    )
    parser.add_argument(
        "--output-dir",
        help="Output directory; defaults to {case_dir}/output",
    )
    return parser.parse_args()


def run() -> None:
    args = parse_args()
    case_dir = Path(args.case_dir).resolve() if args.case_dir else None
    if args.output_dir:
        output_dir = Path(args.output_dir).resolve()
    elif case_dir:
        output_dir = case_dir / "output"
    else:
        raise ValueError("--output-dir is required when --case-dir is not provided")

    if args.mode == "pre":
        inputs = resolve_formula_inputs(
            case_dir,
            algorithm=args.algo,
            rank_count=args.ranks,
            bytes_per_rank=args.bytes_per_rank,
            bandwidth_bps=args.bandwidth,
            latency_ns=args.latency,
        )
        theory = compute_theory(inputs, case_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        write_json(output_dir / "theory_summary.json", theory)
        write_theory_report(output_dir, theory)
        print(f"Wrote {output_dir / 'theory_summary.json'}")
        print(f"Wrote {output_dir / 'theory_report.md'}")
        return

    if case_dir is None:
        raise ValueError("--case-dir is required for post mode")
    theory = load_theory_summary(output_dir)
    validation = compare_simulation(case_dir, output_dir, theory)
    write_validation_outputs(output_dir, validation)
    print(f"Wrote {output_dir / 'validation_summary.json'}")
    print(f"Wrote {output_dir / 'validation_summary.csv'}")
    print(f"Wrote {output_dir / 'validation_report.md'}")


if __name__ == "__main__":
    try:
        run()
    except (argparse.ArgumentTypeError, FileNotFoundError, ValueError) as error:
        raise SystemExit(f"error: {error}") from error
