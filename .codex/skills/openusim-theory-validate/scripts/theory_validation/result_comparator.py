from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from .bound_calculator import bandwidth_gbps
from .case_loader import parse_network_attribute, read_csv


NEAR_BOUND_ATTAINMENT = 0.9
SMALL_GAP_ATTAINMENT = 0.8
LARGE_GAP_ATTAINMENT = 0.5
HIGH_PORT_UTILIZATION = 0.8


def load_theory_summary(output_dir: Path) -> dict[str, Any]:
    path = output_dir / "theory_summary.json"
    if not path.exists():
        raise FileNotFoundError(f"theory summary missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def compare_simulation(case_dir: Path, output_dir: Path, theory: dict[str, Any]) -> dict[str, Any]:
    stats_path = output_dir / "task_statistics.csv"
    if not stats_path.exists():
        raise FileNotFoundError(f"simulation task statistics missing: {stats_path}")
    rows = read_csv(stats_path)
    if not rows:
        raise ValueError(f"simulation task statistics is empty: {stats_path}")

    start_us_values = [
        float(row["taskStartTime(us)"]) for row in rows if row.get("taskStartTime(us)")
    ]
    complete_us_values = [
        float(row["taskCompletesTime(us)"]) for row in rows if row.get("taskCompletesTime(us)")
    ]
    if not start_us_values or not complete_us_values:
        raise ValueError("task_statistics.csv lacks taskStartTime(us) or taskCompletesTime(us)")

    sim_start_us = min(start_us_values)
    sim_complete_us = max(complete_us_values)
    sim_time_ns = (sim_complete_us - sim_start_us) * 1000.0
    theory_time_ns = float(theory["theory_completion_time_lower_bound_ns"])
    completion_attainment = theory_time_ns / sim_time_ns if sim_time_ns > 0 else None

    bytes_per_rank = theory.get("bytes_per_rank")
    total_wire_bytes = theory.get("total_wire_bytes")
    rank_count = theory.get("rank_count") or 0

    sim_per_rank_gbps = bandwidth_gbps(bytes_per_rank, sim_time_ns) if bytes_per_rank else None
    sim_aggregate_gbps = (
        bandwidth_gbps(bytes_per_rank * rank_count, sim_time_ns)
        if bytes_per_rank and rank_count
        else None
    )
    sim_wire_gbps = bandwidth_gbps(total_wire_bytes, sim_time_ns) if total_wire_bytes else None

    preferred_metric = theory.get("preferred_metric", "per-rank")
    metric_pairs = {
        "per-rank": (
            theory.get("theory_per_rank_bandwidth_upper_bound_Gbps"),
            sim_per_rank_gbps,
        ),
        "aggregate": (
            theory.get("theory_aggregate_payload_bandwidth_upper_bound_Gbps"),
            sim_aggregate_gbps,
        ),
        "wire": (theory.get("theory_wire_bandwidth_upper_bound_Gbps"), sim_wire_gbps),
    }
    theory_bw, sim_bw = metric_pairs.get(preferred_metric, metric_pairs["per-rank"])
    bandwidth_attainment = sim_bw / theory_bw if theory_bw and sim_bw is not None else None

    anomaly_flags: list[str] = []
    if sim_time_ns < theory_time_ns:
        anomaly_flags.append("simulation_faster_than_theory_lower_bound")
    if completion_attainment is not None and completion_attainment < 0.5:
        anomaly_flags.append("large_gap_to_theory_bound")

    return {
        "case_dir": str(case_dir),
        "theory_source": str(output_dir / "theory_summary.json"),
        "simulation_source": str(stats_path),
        "simulation_start_us": sim_start_us,
        "simulation_complete_us": sim_complete_us,
        "simulation_completion_time_ns": sim_time_ns,
        "theory_completion_time_lower_bound_ns": theory_time_ns,
        "completion_time_attainment": completion_attainment,
        "preferred_metric": preferred_metric,
        "theory_bandwidth_upper_bound_Gbps": theory_bw,
        "simulation_bandwidth_Gbps": sim_bw,
        "bandwidth_attainment": bandwidth_attainment,
        "simulation_per_rank_bandwidth_Gbps": sim_per_rank_gbps,
        "simulation_aggregate_payload_bandwidth_Gbps": sim_aggregate_gbps,
        "simulation_wire_bandwidth_Gbps": sim_wire_gbps,
        "anomaly_flags": anomaly_flags,
    }


def classify_gap(attainment: float | None) -> str:
    if attainment is None:
        return "unavailable"
    if attainment > 1.0:
        return "simulation-faster-than-bound"
    if attainment >= NEAR_BOUND_ATTAINMENT:
        return "near-bound"
    if attainment >= SMALL_GAP_ATTAINMENT:
        return "small-gap"
    if attainment >= LARGE_GAP_ATTAINMENT:
        return "moderate-gap"
    return "large-gap"


def optional_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def optional_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def compute_phase_gaps(
    theory: dict[str, Any], task_rows: list[dict[str, str]]
) -> list[dict[str, Any]]:
    windows: dict[int, dict[str, list[float]]] = defaultdict(
        lambda: {"starts": [], "completes": []}
    )
    for row in task_rows:
        phase_id = optional_int(row.get("phaseId"))
        start_us = optional_float(row.get("taskStartTime(us)"))
        complete_us = optional_float(row.get("taskCompletesTime(us)"))
        if phase_id is None or start_us is None or complete_us is None:
            continue
        windows[phase_id]["starts"].append(start_us)
        windows[phase_id]["completes"].append(complete_us)

    theory_phases = {
        int(phase["phase_id"]): phase
        for phase in theory.get("phase_bounds", [])
        if phase.get("phase_id") is not None
    }
    results: list[dict[str, Any]] = []
    for phase_id, window in sorted(windows.items()):
        theory_phase = theory_phases.get(phase_id)
        if theory_phase is None or not window["starts"] or not window["completes"]:
            continue
        theory_time_ns = float(theory_phase.get("lower_bound_ns") or 0.0)
        simulation_time_ns = (max(window["completes"]) - min(window["starts"])) * 1000.0
        slowdown = simulation_time_ns / theory_time_ns if theory_time_ns > 0 else None
        results.append(
            {
                "phase_id": phase_id,
                "theory_time_ns": theory_time_ns,
                "simulation_time_ns": simulation_time_ns,
                "slowdown": slowdown,
                "theoretical_bottleneck": theory_phase.get("bottleneck_link"),
                "bottleneck_capacity_bps": theory_phase.get("bottleneck_link_capacity_bps"),
            }
        )
    return results


def parse_link_source(link_key: str | None) -> tuple[int, int] | None:
    if not link_key:
        return None
    match = re.fullmatch(r"(\d+):(\d+)->\d+:\d+", link_key)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def bottleneck_average_utilization(
    output_dir: Path, largest_phase: dict[str, Any] | None
) -> tuple[float | None, str | None]:
    throughput_path = output_dir / "throughput.csv"
    if not throughput_path.exists():
        return None, "throughput.csv is missing; bottleneck port utilization was not measured"
    if largest_phase is None:
        return None, "no comparable phase was available for bottleneck utilization matching"

    source = parse_link_source(largest_phase.get("theoretical_bottleneck"))
    capacity_bps = optional_float(largest_phase.get("bottleneck_capacity_bps"))
    if source is None or capacity_bps is None or capacity_bps <= 0:
        return None, "the largest-gap phase has no usable theoretical link bottleneck"

    try:
        throughput_rows = read_csv(throughput_path)
    except (OSError, UnicodeError, csv.Error) as error:
        return None, f"throughput.csv could not be read: {error}"

    measured_gbps: list[float] = []
    for row in throughput_rows:
        node_id = optional_int(row.get("nodeId"))
        port_id = optional_int(row.get("portId"))
        throughput_gbps = optional_float(row.get("throughput(Gbps)"))
        if (
            (node_id, port_id) == source
            and str(row.get("type", "")).strip().lower() == "tx"
            and throughput_gbps is not None
        ):
            measured_gbps.append(throughput_gbps)
    if not measured_gbps:
        return None, "throughput.csv has no Tx row for the theoretical bottleneck source port"
    return max(measured_gbps) / (capacity_bps / 1e9), None


def trace_evidence_gaps(case_dir: Path) -> list[str]:
    attrs_path = case_dir / "network_attribute.txt"
    attrs = parse_network_attribute(attrs_path) if attrs_path.exists() else {}
    runlog_dir = case_dir / "runlog"
    categories = (
        ("UB_QUEUE_TRACE_ENABLE", ("QueueTrace_*.tr",), "queue trace"),
        (
            "UB_FLOW_CONTROL_TRACE_ENABLE",
            ("PfcTrace_*.tr", "PfcDynamicTrace_*.tr", "CbfcTrace_*.tr"),
            "flow-control trace",
        ),
        (
            "UB_CONGESTION_CONTROL_TRACE_ENABLE",
            ("Dcqcn*Trace_*.tr", "Caqm*Trace_*.tr"),
            "congestion-control trace",
        ),
    )
    gaps: list[str] = []
    for key, patterns, label in categories:
        enabled = attrs.get(key, "false").strip().lower() == "true"
        if not enabled:
            gaps.append(f"{label} is disabled by {key}")
            continue
        present = runlog_dir.exists() and any(any(runlog_dir.glob(pattern)) for pattern in patterns)
        if not present:
            gaps.append(f"{label} is enabled but no matching trace files were found")
    return gaps


def diagnose_theory_gap(
    case_dir: Path, theory: dict[str, Any], validation: dict[str, Any]
) -> dict[str, Any]:
    output_dir = Path(validation["simulation_source"]).parent
    task_rows = read_csv(Path(validation["simulation_source"]))
    traffic_path = case_dir / "traffic.csv"
    traffic_rows = read_csv(traffic_path) if traffic_path.exists() else []

    expected_ids = {
        task_id for row in traffic_rows if (task_id := optional_int(row.get("taskId"))) is not None
    }
    if not expected_ids:
        expected_ids = {
            task_id for row in task_rows if (task_id := optional_int(row.get("taskId"))) is not None
        }
    completed_ids = {
        task_id
        for row in task_rows
        if (task_id := optional_int(row.get("taskId"))) is not None
        and optional_float(row.get("taskStartTime(us)")) is not None
        and optional_float(row.get("taskCompletesTime(us)")) is not None
    }
    expected_count = len(expected_ids)
    completed_count = len(expected_ids & completed_ids)

    phase_gaps = compute_phase_gaps(theory, task_rows)
    comparable_phase_gaps = [phase for phase in phase_gaps if phase.get("slowdown") is not None]
    largest_phase = (
        max(comparable_phase_gaps, key=lambda phase: phase["slowdown"])
        if comparable_phase_gaps
        else None
    )
    utilization, utilization_gap = bottleneck_average_utilization(output_dir, largest_phase)

    attainment = optional_float(validation.get("completion_time_attainment"))
    gap_class = classify_gap(attainment)
    missing_evidence = trace_evidence_gaps(case_dir)
    if utilization_gap:
        missing_evidence.insert(0, utilization_gap)
    if not traffic_rows:
        missing_evidence.append(
            "traffic.csv is missing; expected task completeness could not be verified"
        )

    findings: list[str] = []
    if expected_count == 0 or completed_count < expected_count:
        status = "incomplete"
        findings.append(
            f"Only {completed_count} of {expected_count} expected tasks have complete "
            "start and completion timestamps; the makespan comparison is incomplete."
        )
    elif gap_class == "simulation-faster-than-bound":
        status = "anomalous"
        findings.append(
            "The simulation completed faster than the theoretical lower bound; validate "
            "units, payload definition, routes, and model assumptions before causal analysis."
        )
    elif gap_class == "near-bound":
        status = "no-material-gap"
        findings.append(
            "The simulation is within 10% of the theoretical lower bound; no material "
            "theory-to-simulation gap was identified."
        )
    elif utilization is not None and utilization >= HIGH_PORT_UTILIZATION:
        status = "supported"
        findings.append(
            "The theoretical bottleneck source port reached "
            f"{utilization * 100:.2f}% run-average Tx utilization; link-capacity "
            "pressure is a supported contributor, not a complete root-cause proof."
        )
    else:
        status = "inconclusive"
        findings.append(
            "The largest phase gap was identified, but current summary artifacts do not "
            "support a specific performance contributor."
        )

    largest_phase_output = None
    theoretical_bottleneck = theory.get("bottleneck_resource")
    if largest_phase is not None:
        theoretical_bottleneck = largest_phase.get("theoretical_bottleneck")
        largest_phase_output = {
            key: largest_phase[key]
            for key in ("phase_id", "theory_time_ns", "simulation_time_ns", "slowdown")
        }

    return {
        "executed": True,
        "status": status,
        "gap_class": gap_class,
        "task_completion": {
            "expected": expected_count,
            "completed": completed_count,
        },
        "largest_gap_phase": largest_phase_output,
        "theoretical_bottleneck": theoretical_bottleneck,
        "bottleneck_average_utilization": utilization,
        "findings": findings,
        "missing_evidence": sorted(set(missing_evidence)),
    }
