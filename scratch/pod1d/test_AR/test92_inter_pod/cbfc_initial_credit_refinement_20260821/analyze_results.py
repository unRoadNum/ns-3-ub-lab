#!/usr/bin/env python3
"""Analyze the fixed-threshold initial-credit refinement sweep."""

from __future__ import annotations

import csv
import json
import re
import statistics
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
ANALYSIS_ROOT = PACKAGE_ROOT / "analysis"
CONTROL_RESULT = PACKAGE_ROOT.parent / "cbfc_pressure_sweep_20260821/analysis/result_summary.json"
CASES = {
    "credit_256_160": 256,
    "credit_240_160": 240,
    "credit_240_160_repeat2": 240,
    "credit_224_160": 224,
    "credit_208_160": 208,
    "credit_192_160": 192,
}
RETURN_THRESHOLD = 160
PORT_COUNT = 24
TIME_RE = re.compile(r"^\[([0-9.]+)us\]")
CREDIT_RE = re.compile(r"availableCredits: (-?\d+)")
ERROR_RE = re.compile(
    r"packet drop|buffer full|deadlock|fatal|abort|segmentation|assert|trace parser failed",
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
        "operator_completion_us": complete - start,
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


def aggregate_block_events(runlog: Path, node_ports: list[tuple[int, int]]) -> int:
    total = 0
    for node_id, port_id in node_ports:
        metrics = cbfc_metrics(
            runlog / f"CbfcTrace_node_{node_id}_port_{port_id}.tr", 0.0
        )
        total += int(metrics["block_count"])
    return total


def analyze_case(case_id: str, init_credit: int) -> tuple[dict[str, object], list[dict[str, object]]]:
    case_dir = PACKAGE_ROOT / "cases" / case_id
    tasks = task_metrics(case_dir)
    simulation_end_us = float(tasks["operator_completion_us"]) + 0.01
    ports: list[dict[str, object]] = []
    for port in range(1, PORT_COUNT + 1):
        metrics = cbfc_metrics(
            case_dir / "runlog" / f"CbfcTrace_node_1440_port_{port}.tr",
            simulation_end_us,
        )
        ports.append(
            {
                "case_id": case_id,
                "cbfc_init_credit_cell": init_credit,
                "cbfc_control_return_threshold_cell": RETURN_THRESHOLD,
                "access_node": 1440,
                "port_id": port,
                **metrics,
            }
        )

    counts = [int(row["data_packets"]) for row in ports]
    if sum(counts) != 32768:
        raise ValueError(f"{case_id}: CBFC-derived data count {sum(counts)} != 32768")
    healthy_counts = counts[1:]
    healthy_mean = statistics.fmean(healthy_counts)
    mean_packets = statistics.fmean(counts)
    port1 = ports[0]
    healthy_rows = ports[1:]
    node72 = cbfc_metrics(case_dir / "runlog/CbfcTrace_node_72_port_0.tr", simulation_end_us)
    slow_lane = cbfc_metrics(case_dir / "runlog/CbfcTrace_node_2736_port_0.tr", simulation_end_us)
    source_lower_uplinks = [(2760, port) for port in range(72, 108)]
    core_to_slow_lower = [
        (node, port) for node in range(3192, 3196) for port in range(0, 9)
    ]
    access_first_blocks = [
        float(row["first_block_us"])
        for row in ports
        if row["first_block_us"] is not None
    ]
    summary: dict[str, object] = {
        "case_id": case_id,
        "cbfc_init_credit_cell": init_credit,
        "cbfc_control_return_threshold_cell": RETURN_THRESHOLD,
        **tasks,
        "total_data_packets": sum(counts),
        "all24_mean_packets": mean_packets,
        "all24_min_packets": min(counts),
        "all24_max_packets": max(counts),
        "all24_cv_percent": statistics.pstdev(counts) / mean_packets * 100.0,
        "port1_packets": counts[0],
        "healthy_mean_packets": healthy_mean,
        "port1_to_healthy_mean_ratio": counts[0] / healthy_mean,
        "port1_delta_vs_healthy_percent": (counts[0] / healthy_mean - 1.0) * 100.0,
        "port1_min_credit": port1["min_available_credit"],
        "port1_block_count": port1["block_count"],
        "port1_first_block_us": port1["first_block_us"],
        "port1_blocked_total_us": port1["blocked_total_us"],
        "healthy_mean_min_credit": statistics.fmean(int(row["min_available_credit"]) for row in healthy_rows),
        "healthy_mean_block_count": statistics.fmean(int(row["block_count"]) for row in healthy_rows),
        "healthy_mean_blocked_total_us": statistics.fmean(
            float(row["blocked_total_us"]) for row in healthy_rows
        ),
        "healthy_blocked_port_count": sum(int(row["block_count"]) > 0 for row in healthy_rows),
        "access_blocked_port_count": sum(int(row["block_count"]) > 0 for row in ports),
        "access_first_block_min_us": min(access_first_blocks, default=None),
        "access_first_block_max_us": max(access_first_blocks, default=None),
        "access_total_block_events": sum(int(row["block_count"]) for row in ports),
        "node72_min_credit": node72["min_available_credit"],
        "node72_block_count": node72["block_count"],
        "node72_first_block_us": node72["first_block_us"],
        "node72_blocked_total_us": node72["blocked_total_us"],
        "slow_lane_2736_min_credit": slow_lane["min_available_credit"],
        "slow_lane_2736_block_count": slow_lane["block_count"],
        "slow_lane_2736_first_block_us": slow_lane["first_block_us"],
        "slow_lane_2736_blocked_total_us": slow_lane["blocked_total_us"],
        "core_to_slow_lower_block_events": aggregate_block_events(
            case_dir / "runlog", core_to_slow_lower
        ),
        "source_lower_2760_uplink_block_events": aggregate_block_events(
            case_dir / "runlog", source_lower_uplinks
        ),
        "network_total_block_events": network_block_events(case_dir / "runlog"),
        "console_error_matches": error_matches(PACKAGE_ROOT / "logs" / f"{case_id}.log"),
    }
    for row in ports:
        row["delta_vs_healthy_mean_percent"] = (
            int(row["data_packets"]) / healthy_mean - 1.0
        ) * 100.0
    return summary, ports


def historical_controls() -> list[dict[str, object]]:
    payload = json.loads(CONTROL_RESULT.read_text(encoding="utf-8"))
    wanted = {"current_384_160", "credit_288_160"}
    return [row for row in payload["cases"] if row["case_id"] in wanted]


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def classify(control: dict[str, object], treatment: dict[str, object]) -> str:
    ratio = float(treatment["port1_to_healthy_mean_ratio"])
    fct = float(treatment["fct_us"])
    control_fct = float(control["fct_us"])
    if ratio <= 0.95 and fct < control_fct:
        return "matched"
    if ratio < 0.98 and fct < control_fct:
        return "partially_matched"
    if fct < control_fct:
        return "timing_improved_mechanism_mismatched"
    return "mismatched"


def format_optional(value: object, digits: int = 6) -> str:
    return "-" if value is None else f"{float(value):.{digits}f}"


def write_summary(controls: list[dict[str, object]], treatments: list[dict[str, object]], classifications: dict[str, str]) -> None:
    rows = sorted([*controls, *treatments], key=lambda row: int(row["cbfc_init_credit_cell"]), reverse=True)
    lines = [
        "# test92 CBFC initial-credit refinement",
        "",
        "| case | initial credit | FCT (us) | vs 384/160 | port1 packets | healthy mean | ratio | port1 blocks | blocked access ports | access blocks | core->2736 blocks | 2760 uplink blocks | endpoint72 blocks | slow-hop blocks |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        lines.append(
            "| {case_id} | {cbfc_init_credit_cell} | {fct_us:.6f} | {fct_delta:+.3f}% | {port1_packets} | "
            "{healthy_mean_packets:.3f} | {port1_to_healthy_mean_ratio:.6f} | "
            "{port1_block_count} | {blocked_ports} | {access_total_block_events} | "
            "{core_blocks} | {source_lower_blocks} | {node72_block_count} | {slow_lane_2736_block_count} |".format(
                blocked_ports=row.get("access_blocked_port_count", "n/a"),
                core_blocks=row.get("core_to_slow_lower_block_events", "n/a"),
                source_lower_blocks=row.get("source_lower_2760_uplink_block_events", "n/a"),
                fct_delta=(float(row["fct_us"]) / float(controls[0]["fct_us"]) - 1.0) * 100.0,
                **row,
            )
        )
    lines.extend(["", "## Classification", ""])
    for case_id, status in classifications.items():
        row = next(row for row in treatments if row["case_id"] == case_id)
        lines.append(
            f"- `{case_id}`: `{status}`; port1 ratio `{float(row['port1_to_healthy_mean_ratio']):.6f}`, "
            f"FCT `{float(row['fct_us']):.6f} us`, port1 first block `{format_optional(row['port1_first_block_us'])} us`."
        )
    lines.extend(
        [
            "",
            "## Outcome",
            "",
            "- `240/160` is the timing optimum in this sweep and reproduces exactly in a standalone second run: 401.432752 us, 1.761% below the 384/160 control.",
            "- The requested backpressure mechanism is still falsified: at 240, source Access port 1 never BLOCKs and source lower node 2760 has zero core-facing BLOCKs; the one Access BLOCK occurs on another port.",
            "- At 224 and 208 all 24 source-Access ports BLOCK, so the tighter window produces global throttling rather than slow-plane-selective pressure.",
            "- At 192 the endpoint is blocked for 186.968 us, port1 receives 2.499% more packets than the healthy mean, and FCT becomes 3.576% worse than control.",
            "",
            "- Port counts are derived from CBFC `CONSUME priority:7 deltaCredits:-27` events at Access 1440.",
            "- `core->2736` aggregates core nodes 3192..3195 ports 0..8; `2760 uplink` aggregates source lower node 2760 ports 72..107.",
            "- Queue/port/packet/lifecycle traces were intentionally disabled; raw Task and CBFC traces are retained.",
        ]
    )
    (ANALYSIS_ROOT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ANALYSIS_ROOT.mkdir(parents=True, exist_ok=True)
    treatments: list[dict[str, object]] = []
    all_ports: list[dict[str, object]] = []
    for case_id, init_credit in CASES.items():
        summary, ports = analyze_case(case_id, init_credit)
        treatments.append(summary)
        all_ports.extend(ports)
    controls = historical_controls()
    control = next(row for row in controls if row["case_id"] == "current_384_160")
    classifications = {row["case_id"]: classify(control, row) for row in treatments}
    write_csv(ANALYSIS_ROOT / "result_summary.csv", treatments)
    write_csv(ANALYSIS_ROOT / "access_l1_per_port.csv", all_ports)
    write_summary(controls, treatments, classifications)
    result = {
        "historical_controls": controls,
        "classifications": classifications,
        "treatments": treatments,
    }
    (ANALYSIS_ROOT / "result_summary.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
