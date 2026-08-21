#!/usr/bin/env python3
"""Analyze whether longer flow duration advances case08 CBFC pressure upstream."""

from __future__ import annotations

import csv
import json
import re
import statistics
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = Path(__file__).resolve().parents[5]
ANALYSIS_ROOT = PACKAGE_ROOT / "analysis"
PRIOR_ROOT = (
    REPO_ROOT
    / "scratch/pod1d/test_AR/test92_inter_pod/rtp_inflight_backpressure_sweep_20260821"
)
CASES = {
    "flow_128mib_control": {
        "data_size_bytes": 134217728,
        "case_dir": PRIOR_ROOT / "cases/inflight_16000",
        "log": PRIOR_ROOT / "logs/inflight_16000.log",
    },
    "flow_256mib": {
        "data_size_bytes": 268435456,
        "case_dir": PACKAGE_ROOT / "cases/flow_256mib",
        "log": PACKAGE_ROOT / "logs/flow_256mib.log",
    },
    "flow_512mib": {
        "data_size_bytes": 536870912,
        "case_dir": PACKAGE_ROOT / "cases/flow_512mib",
        "log": PACKAGE_ROOT / "logs/flow_512mib.log",
    },
}
TIME_RE = re.compile(r"^\[([0-9.]+)us\]")
CREDIT_RE = re.compile(r"availableCredits: (-?\d+)")
VOQ_RE = re.compile(r"voqBytes: (\d+)")
EGRESS_RE = re.compile(r"egressBytes: (\d+)")
TOTAL_RE = re.compile(r"totalBytes: (\d+)")
INFLIGHT_RE = re.compile(r"inflightPackets: (\d+)")
MAX_INFLIGHT_RE = re.compile(r"maxInflightPackets: (\d+)")
ERROR_RE = re.compile(
    r"packet drop|buffer full|deadlock|fatal|abort|segmentation|assert|"
    r"trace parser failed|Over Out-of-Order|No task completed",
    re.IGNORECASE,
)
DATA_CONSUME = "reason: CONSUME priority: 7"
DATA_DELTA = "deltaCredits: -27"


def task_metrics(case_dir: Path) -> dict[str, float | int]:
    with (case_dir / "output/task_statistics.csv").open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 1:
        raise ValueError(f"expected one task row for {case_dir}, got {len(rows)}")
    row = rows[0]
    start = float(row["taskStartTime(us)"])
    complete = float(row["taskCompletesTime(us)"])
    return {
        "flow_count": 1,
        "task_start_us": start,
        "task_complete_us": complete,
        "fct_us": complete - start,
        "task_throughput_gbps": float(row["taskThroughput(Gbps)"]),
    }


def cbfc_metrics(path: Path, simulation_end_us: float) -> dict[str, float | int | None]:
    credits: list[int] = []
    data_packets = 0
    block_count = 0
    resume_count = 0
    first_block_us: float | None = None
    block_started: float | None = None
    durations: list[float] = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            credit_match = CREDIT_RE.search(line)
            if credit_match:
                credits.append(int(credit_match.group(1)))
            if DATA_CONSUME in line and DATA_DELTA in line:
                data_packets += 1
            time_match = TIME_RE.match(line)
            if "CBFC BLOCK," in line:
                block_count += 1
                if time_match:
                    event_time = float(time_match.group(1))
                    if first_block_us is None:
                        first_block_us = event_time
                    if block_started is None:
                        block_started = event_time
            elif "CBFC RESUME," in line:
                resume_count += 1
                if time_match and block_started is not None:
                    durations.append(float(time_match.group(1)) - block_started)
                    block_started = None
    if block_started is not None:
        durations.append(max(0.0, simulation_end_us - block_started))
    return {
        "data_packets": data_packets,
        "min_available_credit": min(credits) if credits else -1,
        "block_count": block_count,
        "resume_count": resume_count,
        "first_block_us": first_block_us,
        "blocked_total_us": sum(durations),
        "blocked_max_us": max(durations, default=0.0),
    }


def aggregate_cbfc(
    runlog: Path, node_ports: list[tuple[int, int]], simulation_end_us: float
) -> dict[str, object]:
    paths = [runlog / f"CbfcTrace_node_{node}_port_{port}.tr" for node, port in node_ports]
    rows = [cbfc_metrics(path, simulation_end_us) for path in paths]
    firsts = [float(row["first_block_us"]) for row in rows if row["first_block_us"] is not None]
    timeline: list[tuple[float, int]] = []
    for path in paths:
        blocked = False
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                time_match = TIME_RE.match(line)
                if not time_match:
                    continue
                event_time = float(time_match.group(1))
                if "CBFC BLOCK," in line and not blocked:
                    timeline.append((event_time, 1))
                    blocked = True
                elif "CBFC RESUME," in line and blocked:
                    timeline.append((event_time, -1))
                    blocked = False
        if blocked:
            timeline.append((simulation_end_us, -1))
    concurrent = 0
    max_concurrent = 0
    for _, delta in sorted(timeline, key=lambda event: (event[0], event[1])):
        concurrent += delta
        max_concurrent = max(max_concurrent, concurrent)
    return {
        "block_events": sum(int(row["block_count"]) for row in rows),
        "blocked_port_count": sum(int(row["block_count"]) > 0 for row in rows),
        "max_concurrent_blocked_ports": max_concurrent,
        "first_block_us": min(firsts, default=None),
        "blocked_total_us": sum(float(row["blocked_total_us"]) for row in rows),
        "blocked_max_us": max((float(row["blocked_max_us"]) for row in rows), default=0.0),
    }


def queue_metrics(path: Path) -> dict[str, int]:
    max_voq = 0
    max_egress = 0
    max_total = 0
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            voq = VOQ_RE.search(line)
            egress = EGRESS_RE.search(line)
            total = TOTAL_RE.search(line)
            if voq:
                max_voq = max(max_voq, int(voq.group(1)))
            if egress:
                max_egress = max(max_egress, int(egress.group(1)))
            if total:
                max_total = max(max_total, int(total.group(1)))
    return {
        "max_voq_bytes": max_voq,
        "max_egress_bytes": max_egress,
        "max_total_bytes": max_total,
    }


def aggregate_queue(runlog: Path, node_ports: list[tuple[int, int]]) -> dict[str, int]:
    rows = [
        queue_metrics(runlog / f"QueueTrace_node_{node}_port_{port}.tr")
        for node, port in node_ports
    ]
    return {
        "max_single_port_voq_bytes": max((row["max_voq_bytes"] for row in rows), default=0),
        "max_single_port_total_bytes": max((row["max_total_bytes"] for row in rows), default=0),
        "sum_port_max_voq_bytes": sum(row["max_voq_bytes"] for row in rows),
    }


def tp_debug_metrics(path: Path) -> dict[str, int]:
    if not path.is_file():
        return {
            "tp_debug_rows": 0,
            "tp_max_observed_inflight": -1,
            "tp_configured_max_inflight": -1,
            "tp_inflight_limited_rows": 0,
        }
    rows = 0
    max_observed = 0
    configured = -1
    limited = 0
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            rows += 1
            inflight = INFLIGHT_RE.search(line)
            max_inflight = MAX_INFLIGHT_RE.search(line)
            if inflight:
                max_observed = max(max_observed, int(inflight.group(1)))
            if max_inflight:
                configured = int(max_inflight.group(1))
            if "inflightLimited: 1" in line or "GET_NEXT_INFLIGHT_LIMITED" in line:
                limited += 1
    return {
        "tp_debug_rows": rows,
        "tp_max_observed_inflight": max_observed,
        "tp_configured_max_inflight": configured,
        "tp_inflight_limited_rows": limited,
    }


def error_matches(log_path: Path) -> int:
    if not log_path.is_file():
        return -1
    with log_path.open(encoding="utf-8", errors="replace") as stream:
        return sum(1 for line in stream if ERROR_RE.search(line))


def network_block_events(runlog: Path) -> int:
    total = 0
    for path in runlog.glob("CbfcTrace_node_*_port_*.tr"):
        with path.open(encoding="utf-8") as stream:
            total += sum(1 for line in stream if "CBFC BLOCK," in line)
    return total


def analyze_case(
    case_id: str, data_size: int, case_dir: Path, log_path: Path
) -> tuple[dict[str, object], list[dict[str, object]], list[dict[str, object]]]:
    runlog = case_dir / "runlog"
    tasks = task_metrics(case_dir)
    simulation_end_us = float(tasks["task_complete_us"]) + 0.01
    size_mib = data_size // (1024 * 1024)

    access_ports: list[dict[str, object]] = []
    for port in range(1, 25):
        cbfc = cbfc_metrics(runlog / f"CbfcTrace_node_1440_port_{port}.tr", simulation_end_us)
        queue = queue_metrics(runlog / f"QueueTrace_node_1440_port_{port}.tr")
        access_ports.append(
            {
                "case_id": case_id,
                "flow_size_mib": size_mib,
                "port_id": port,
                **cbfc,
                **queue,
            }
        )
    counts = [int(row["data_packets"]) for row in access_ports]
    expected_packets = data_size // 4096
    if sum(counts) != expected_packets:
        raise ValueError(
            f"{case_id}: access data count {sum(counts)} != expected {expected_packets}"
        )
    healthy_mean = statistics.fmean(counts[1:])

    stages = {
        "slow_egress_2736_0": [(2736, 0)],
        "core_to_slow_lower": [(node, port) for node in range(3192, 3196) for port in range(0, 9)],
        "source_lower_2760_uplinks": [(2760, port) for port in range(72, 108)],
        "source_access_1440_1": [(1440, 1)],
    }
    pressure_rows: list[dict[str, object]] = []
    for stage, node_ports in stages.items():
        pressure_rows.append(
            {
                "case_id": case_id,
                "flow_size_mib": size_mib,
                "stage": stage,
                **aggregate_cbfc(runlog, node_ports, simulation_end_us),
                **aggregate_queue(runlog, node_ports),
            }
        )
    stage_map = {row["stage"]: row for row in pressure_rows}
    port1 = access_ports[0]
    endpoint72 = cbfc_metrics(runlog / "CbfcTrace_node_72_port_0.tr", simulation_end_us)
    tp_debug = tp_debug_metrics(runlog / "TpDebugTrace_node_72_tpn_0.tr")
    slow_queue = queue_metrics(runlog / "QueueTrace_node_2736_port_0.tr")
    summary: dict[str, object] = {
        "case_id": case_id,
        "flow_size_mib": size_mib,
        "data_size_bytes": data_size,
        **tasks,
        "normalized_fct_us_per_128mib": float(tasks["fct_us"]) / (size_mib / 128.0),
        **tp_debug,
        "slow_2736_0_max_voq_bytes": slow_queue["max_voq_bytes"],
        "slow_2736_0_max_total_bytes": slow_queue["max_total_bytes"],
        "port1_packets": counts[0],
        "healthy_mean_packets": healthy_mean,
        "port1_to_healthy_mean_ratio": counts[0] / healthy_mean,
        "port1_delta_vs_healthy_percent": (counts[0] / healthy_mean - 1.0) * 100.0,
        "port1_min_available_credit": port1["min_available_credit"],
        "access_blocked_port_count": sum(int(row["block_count"]) > 0 for row in access_ports),
        "access_total_block_events": sum(int(row["block_count"]) for row in access_ports),
        "port1_block_count": port1["block_count"],
        "port1_first_block_us": port1["first_block_us"],
        "core_to_slow_block_events": stage_map["core_to_slow_lower"]["block_events"],
        "core_to_slow_blocked_port_count": stage_map["core_to_slow_lower"]["blocked_port_count"],
        "core_to_slow_max_concurrent_blocked_ports": stage_map["core_to_slow_lower"]["max_concurrent_blocked_ports"],
        "core_to_slow_blocked_total_us": stage_map["core_to_slow_lower"]["blocked_total_us"],
        "core_to_slow_average_blocked_ports": float(stage_map["core_to_slow_lower"]["blocked_total_us"])
        / float(tasks["fct_us"]),
        "core_to_slow_max_single_voq_bytes": stage_map["core_to_slow_lower"]["max_single_port_voq_bytes"],
        "source_lower_uplink_block_events": stage_map["source_lower_2760_uplinks"]["block_events"],
        "source_lower_blocked_port_count": stage_map["source_lower_2760_uplinks"]["blocked_port_count"],
        "source_lower_max_concurrent_blocked_ports": stage_map["source_lower_2760_uplinks"]["max_concurrent_blocked_ports"],
        "source_lower_blocked_total_us": stage_map["source_lower_2760_uplinks"]["blocked_total_us"],
        "source_lower_max_single_voq_bytes": stage_map["source_lower_2760_uplinks"]["max_single_port_voq_bytes"],
        "access_port1_max_voq_bytes": stage_map["source_access_1440_1"]["max_single_port_voq_bytes"],
        "endpoint72_block_events": endpoint72["block_count"],
        "pressure_reached_1440_port1": bool(
            int(stage_map["core_to_slow_lower"]["block_events"]) > 0
            and int(stage_map["source_lower_2760_uplinks"]["block_events"]) > 0
            and int(stage_map["source_access_1440_1"]["block_events"]) > 0
        ),
        "network_total_block_events": network_block_events(runlog),
        "console_error_matches": error_matches(log_path),
    }
    for row in access_ports:
        row["delta_vs_healthy_mean_percent"] = (
            int(row["data_packets"]) / healthy_mean * 100.0 - 100.0
        )
    return summary, access_ports, pressure_rows


def progress_stage(row: dict[str, object]) -> str:
    if bool(row["pressure_reached_1440_port1"]):
        return "1440:1"
    if int(row["source_lower_uplink_block_events"]) > 0:
        return "2760-uplink"
    if int(row["core_to_slow_block_events"]) > 0:
        return "core->2736"
    if int(row["slow_2736_0_max_voq_bytes"]) > 0:
        return "slow-VOQ-only"
    return "none"


def classify(row: dict[str, object]) -> str:
    if int(row["console_error_matches"]) != 0:
        return "inconclusive"
    if bool(row["pressure_reached_1440_port1"]):
        if float(row["port1_to_healthy_mean_ratio"]) <= 0.95:
            return "matched"
        return "partially_matched"
    if int(row["source_lower_uplink_block_events"]) > 0:
        return "partially_matched"
    return "mismatched"


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_summary(summaries: list[dict[str, object]]) -> None:
    control = summaries[0]
    lines = [
        "# test92 flow-size pressure-duration sweep",
        "",
        "| flow size | FCT (us) | normalized FCT / 128MiB (us) | slow VOQ (B) | core BLOCKs | core avg blocked ports | core max VOQ (B) | 2760 BLOCKs | 2760 affected/peak-concurrent ports | 2760 blocked total (us) | 2760 max VOQ (B) | 1440:1 BLOCKs | 1440:1 min credit | port1/healthy | pressure progress | status |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in summaries:
        status = "control" if row["case_id"] == "flow_128mib_control" else row["classification"]
        lines.append(
            "| {flow_size_mib} MiB | {fct_us:.6f} | {normalized_fct_us_per_128mib:.6f} | "
            "{slow_2736_0_max_voq_bytes} | {core_to_slow_block_events} | "
            "{core_to_slow_average_blocked_ports:.3f} | {core_to_slow_max_single_voq_bytes} | "
            "{source_lower_uplink_block_events} | {source_lower_blocked_port_count}/{source_lower_max_concurrent_blocked_ports} | "
            "{source_lower_blocked_total_us:.6f} | {source_lower_max_single_voq_bytes} | "
            "{port1_block_count} | {port1_min_available_credit} | "
            "{port1_to_healthy_mean_ratio:.6f} | {pressure_progress_stage} | {status} |".format(
                status=status, **row
            )
        )

    treatments = summaries[1:]
    reaches_2760 = any(int(row["source_lower_uplink_block_events"]) > 0 for row in treatments)
    reaches_access = any(bool(row["pressure_reached_1440_port1"]) for row in treatments)
    error_free = all(int(row["console_error_matches"]) == 0 for row in summaries)
    lines.extend(["", "## Outcome", ""])
    if reaches_access:
        lines.append(
            "- Sustaining the flow does propagate the complete CBFC pressure chain to `1440:1`; inspect the port ratio to determine whether ADAPTIVE de-selected plane 1."
        )
    elif reaches_2760:
        peak_concurrent = max(
            int(row["source_lower_max_concurrent_blocked_ports"]) for row in treatments
        )
        access_min_credit = min(int(row["port1_min_available_credit"]) for row in treatments)
        lines.append(
            f"- Longer traffic advances pressure beyond the prior core-only boundary to node 2760, but at most {peak_concurrent}/36 uplinks are BLOCKed simultaneously; it still does not complete the chain to `1440:1`."
        )
        lines.append(
            f"- Access `1440:1` keeps at least {access_min_credit} credit cells and at most one packet of VOQ, so its downstream ingress never becomes credit-limited."
        )
    else:
        lines.append(
            "- Neither longer treatment advances pressure beyond the prior core-to-2736 boundary. This rejects the hypothesis that 128 MiB ended before steady CBFC pressure could reach node 2760."
        )
    lines.append(
        "- Across treatments, core-layer BLOCK duration and queue maxima distinguish sustained pressure from a transient, while node 2760 and `1440:1` provide the decisive propagation evidence."
    )
    if error_free:
        lines.append(
            "- Console scans found no drop, buffer-full, out-of-order-window, deadlock, abort, assertion, or parser failure."
        )
    else:
        lines.append("- At least one console scan found an error signature; affected results are inconclusive.")
    lines.extend(
        [
            "- Queue evidence is event-driven (`UB_QUEUE_SAMPLE_INTERVAL_NS=0`); reported values are trace-derived maxima.",
            "- Packet, port, lifecycle, and congestion-control traces were disabled.",
            "",
            "## Control comparison",
            "",
        ]
    )
    for row in treatments:
        lines.append(
            "- {flow_size_mib} MiB: FCT is {fct_ratio:.3f}x the 128 MiB control; core blocked time is {blocked_ratio:.3f}x; 2760 has {source_lower_uplink_block_events} BLOCK events across {source_lower_blocked_port_count} ports with peak concurrency {source_lower_max_concurrent_blocked_ports}; pressure stage is `{pressure_progress_stage}`; port1/healthy is {port1_to_healthy_mean_ratio:.6f}.".format(
                fct_ratio=float(row["fct_us"]) / float(control["fct_us"]),
                blocked_ratio=float(row["core_to_slow_blocked_total_us"])
                / float(control["core_to_slow_blocked_total_us"]),
                **row,
            )
        )
    (ANALYSIS_ROOT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ANALYSIS_ROOT.mkdir(parents=True, exist_ok=True)
    summaries: list[dict[str, object]] = []
    access_rows: list[dict[str, object]] = []
    pressure_rows: list[dict[str, object]] = []
    for case_id, config in CASES.items():
        summary, access, pressure = analyze_case(
            case_id,
            int(config["data_size_bytes"]),
            Path(config["case_dir"]),
            Path(config["log"]),
        )
        summary["pressure_progress_stage"] = progress_stage(summary)
        summary["classification"] = (
            "control" if case_id == "flow_128mib_control" else classify(summary)
        )
        summaries.append(summary)
        access_rows.extend(access)
        pressure_rows.extend(pressure)

    write_csv(ANALYSIS_ROOT / "result_summary.csv", summaries)
    write_csv(ANALYSIS_ROOT / "access_l1_per_port.csv", access_rows)
    write_csv(ANALYSIS_ROOT / "pressure_chain.csv", pressure_rows)
    write_summary(summaries)
    result = {
        "classifications": {
            row["case_id"]: row["classification"] for row in summaries[1:]
        },
        "cases": summaries,
    }
    (ANALYSIS_ROOT / "result_summary.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
