#!/usr/bin/env python3
"""Analyze RTP inflight-driven queue buildup and CBFC pressure propagation."""

from __future__ import annotations

import csv
import json
import re
import statistics
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
ANALYSIS_ROOT = PACKAGE_ROOT / "analysis"
CASES = {
    "inflight_1000": 1000,
    "inflight_4000": 4000,
    "inflight_8000": 8000,
    "inflight_16000": 16000,
}
TIME_RE = re.compile(r"^\[([0-9.]+)us\]")
CREDIT_RE = re.compile(r"availableCredits: (-?\d+)")
VOQ_RE = re.compile(r"voqBytes: (\d+)")
EGRESS_RE = re.compile(r"egressBytes: (\d+)")
TOTAL_RE = re.compile(r"totalBytes: (\d+)")
INFLIGHT_RE = re.compile(r"inflightPackets: (\d+)")
MAX_INFLIGHT_RE = re.compile(r"maxInflightPackets: (\d+)")
ERROR_RE = re.compile(
    r"packet drop|buffer full|deadlock|fatal|abort|segmentation|assert|trace parser failed|Over Out-of-Order|No task completed",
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


def aggregate_cbfc(runlog: Path, node_ports: list[tuple[int, int]], simulation_end_us: float) -> dict[str, object]:
    rows = [
        cbfc_metrics(runlog / f"CbfcTrace_node_{node}_port_{port}.tr", simulation_end_us)
        for node, port in node_ports
    ]
    firsts = [float(row["first_block_us"]) for row in rows if row["first_block_us"] is not None]
    return {
        "block_events": sum(int(row["block_count"]) for row in rows),
        "blocked_port_count": sum(int(row["block_count"]) > 0 for row in rows),
        "first_block_us": min(firsts, default=None),
        "blocked_total_us": sum(float(row["blocked_total_us"]) for row in rows),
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
    return {"max_voq_bytes": max_voq, "max_egress_bytes": max_egress, "max_total_bytes": max_total}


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
        return {"tp_debug_rows": 0, "tp_max_observed_inflight": -1, "tp_configured_max_inflight": -1, "tp_inflight_limited_rows": 0}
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


def analyze_case(case_id: str, configured_inflight: int) -> tuple[dict[str, object], list[dict[str, object]], list[dict[str, object]]]:
    case_dir = PACKAGE_ROOT / "cases" / case_id
    runlog = case_dir / "runlog"
    tasks = task_metrics(case_dir)
    simulation_end_us = float(tasks["fct_us"]) + 0.01

    access_ports: list[dict[str, object]] = []
    for port in range(1, 25):
        cbfc = cbfc_metrics(runlog / f"CbfcTrace_node_1440_port_{port}.tr", simulation_end_us)
        queue = queue_metrics(runlog / f"QueueTrace_node_1440_port_{port}.tr")
        access_ports.append(
            {
                "case_id": case_id,
                "configured_inflight": configured_inflight,
                "port_id": port,
                **cbfc,
                **queue,
            }
        )
    counts = [int(row["data_packets"]) for row in access_ports]
    if sum(counts) != 32768:
        raise ValueError(f"{case_id}: access data count {sum(counts)} != 32768")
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
                "configured_inflight": configured_inflight,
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
        "configured_inflight": configured_inflight,
        **tasks,
        **tp_debug,
        "slow_2736_0_max_voq_bytes": slow_queue["max_voq_bytes"],
        "slow_2736_0_max_total_bytes": slow_queue["max_total_bytes"],
        "port1_packets": counts[0],
        "healthy_mean_packets": healthy_mean,
        "port1_to_healthy_mean_ratio": counts[0] / healthy_mean,
        "port1_delta_vs_healthy_percent": (counts[0] / healthy_mean - 1.0) * 100.0,
        "access_blocked_port_count": sum(int(row["block_count"]) > 0 for row in access_ports),
        "access_total_block_events": sum(int(row["block_count"]) for row in access_ports),
        "port1_block_count": port1["block_count"],
        "port1_first_block_us": port1["first_block_us"],
        "slow_egress_block_events": stage_map["slow_egress_2736_0"]["block_events"],
        "core_to_slow_block_events": stage_map["core_to_slow_lower"]["block_events"],
        "source_lower_uplink_block_events": stage_map["source_lower_2760_uplinks"]["block_events"],
        "endpoint72_block_events": endpoint72["block_count"],
        "pressure_reached_1440_port1": bool(
            int(stage_map["core_to_slow_lower"]["block_events"]) > 0
            and int(stage_map["source_lower_2760_uplinks"]["block_events"]) > 0
            and int(stage_map["source_access_1440_1"]["block_events"]) > 0
        ),
        "network_total_block_events": network_block_events(runlog),
        "console_error_matches": error_matches(PACKAGE_ROOT / "logs" / f"{case_id}.log"),
    }
    for row in access_ports:
        row["delta_vs_healthy_mean_percent"] = int(row["data_packets"]) / healthy_mean * 100.0 - 100.0
    return summary, access_ports, pressure_rows


def classify(control: dict[str, object], treatment: dict[str, object]) -> str:
    if int(treatment["console_error_matches"]) != 0:
        return "inconclusive"
    if bool(treatment["pressure_reached_1440_port1"]):
        if float(treatment["port1_to_healthy_mean_ratio"]) <= 0.95 and float(treatment["fct_us"]) < float(control["fct_us"]):
            return "matched"
        return "partially_matched"
    if (
        int(treatment["core_to_slow_block_events"]) > 0
        or int(treatment["slow_2736_0_max_voq_bytes"])
        > int(control["slow_2736_0_max_voq_bytes"])
    ):
        return "partially_matched"
    return "mismatched"


def progress_stage(row: dict[str, object], control: dict[str, object]) -> str:
    if bool(row["pressure_reached_1440_port1"]):
        return "1440:1"
    if int(row["source_lower_uplink_block_events"]) > 0:
        return "2760-uplink"
    if int(row["core_to_slow_block_events"]) > 0:
        return "core->2736"
    if int(row["slow_2736_0_max_voq_bytes"]) > int(control["slow_2736_0_max_voq_bytes"]):
        return "slow-VOQ-only"
    return "none"


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_summary(summaries: list[dict[str, object]], classifications: dict[str, str]) -> None:
    control_fct = float(summaries[0]["fct_us"])
    control = summaries[0]
    lines = [
        "# test92 RTP inflight backpressure sweep",
        "",
        "| case | inflight | observed max | FCT (us) | vs control | slow VOQ (B) | core blocks | 2760 uplink blocks | 1440:1 blocks | blocked Access ports | port1/healthy | pressure progress | status |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in summaries:
        status = "control" if row["case_id"] == "inflight_1000" else classifications[row["case_id"]]
        lines.append(
            "| {case_id} | {configured_inflight} | {tp_max_observed_inflight} | {fct_us:.6f} | {delta:+.3f}% | "
            "{slow_2736_0_max_voq_bytes} | {core_to_slow_block_events} | "
            "{source_lower_uplink_block_events} | {port1_block_count} | {access_blocked_port_count} | "
            "{port1_to_healthy_mean_ratio:.6f} | {progress} | {status} |".format(
                delta=(float(row["fct_us"]) / control_fct - 1.0) * 100.0,
                status=status,
                progress=progress_stage(row, control),
                **row,
            )
        )
    lines.extend(
        [
            "",
            "## Outcome",
            "",
            "- Increasing inflight works as intended at the transport and queue layers: observed inflight reaches 1000/4000/8000 and 15998, while slow-plane VOQ rises from 129394 B to 1728098 B.",
            "- At 8000, CBFC reaches 12 of the 36 core-to-2736 ports (18 BLOCK events). At 16000, all 36 ports block (134 events).",
            "- Pressure stops there: node 2760's 36 core-facing uplinks have zero BLOCK, and Access 1440:1 has zero BLOCK in every case.",
            "- At 16000, the maximum VOQ on one core-to-2736 port is 25044 B, while node 2760 uplinks and 1440:1 remain at 4174 B; the fanout never builds the next upstream queue deeply enough to exhaust credit.",
            "- Consequently ADAPTIVE receives no persistent local signal at 1440:1; at inflight 16000, port1 still carries 99.975% of the healthy-port mean.",
            "- The final claim is rejected for inflight-only tuning. The 16000 case has no inflight-limit events and peaks at 15998 because the fixed 1000-WQE queue and 64KiB segments provide about 16000 4KiB data packets of runway.",
            "",
            "- `pressure_reached_1440_port1` requires BLOCK evidence at core-to-2736, source-lower uplink, and Access 1440:1 stages; the half-rate output itself may build VOQ without exhausting its downstream ingress credit.",
            "- Queue evidence is event-driven (`UB_QUEUE_SAMPLE_INTERVAL_NS=0`); reported values are trace-derived maxima.",
            "- Packet, port, lifecycle, and congestion-control traces were disabled.",
        ]
    )
    (ANALYSIS_ROOT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ANALYSIS_ROOT.mkdir(parents=True, exist_ok=True)
    summaries: list[dict[str, object]] = []
    access_rows: list[dict[str, object]] = []
    pressure_rows: list[dict[str, object]] = []
    for case_id, inflight in CASES.items():
        summary, access, pressure = analyze_case(case_id, inflight)
        summaries.append(summary)
        access_rows.extend(access)
        pressure_rows.extend(pressure)
    control = summaries[0]
    for row in summaries:
        row["pressure_progress_stage"] = progress_stage(row, control)
    classifications = {
        row["case_id"]: classify(control, row)
        for row in summaries[1:]
    }
    write_csv(ANALYSIS_ROOT / "result_summary.csv", summaries)
    write_csv(ANALYSIS_ROOT / "access_l1_per_port.csv", access_rows)
    write_csv(ANALYSIS_ROOT / "pressure_chain.csv", pressure_rows)
    write_summary(summaries, classifications)
    result = {"classifications": classifications, "cases": summaries}
    (ANALYSIS_ROOT / "result_summary.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
