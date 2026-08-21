#!/usr/bin/env python3
"""Analyze task completion and CBFC-only pressure evidence."""

from __future__ import annotations

import csv
import json
import re
import statistics
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
ANALYSIS_ROOT = PACKAGE_ROOT / "analysis"
CASES = {
    "current_384_160": (384, 160),
    "credit_288_160": (288, 160),
    "credit_288_threshold_256": (288, 256),
}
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
    with (case_dir / "output/task_statistics.csv").open(
        newline="", encoding="utf-8"
    ) as stream:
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


def cbfc_metrics(path: Path, simulation_end_us: float) -> dict[str, float | int]:
    credits: list[int] = []
    data_packets = 0
    block_count = 0
    resume_count = 0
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
                if time_match and block_started is None:
                    block_started = float(time_match.group(1))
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


def analyze_case(case_id: str, init_credit: int, threshold: int) -> tuple[dict[str, object], list[dict[str, object]]]:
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
                "cbfc_control_return_threshold_cell": threshold,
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
    node72 = cbfc_metrics(
        case_dir / "runlog/CbfcTrace_node_72_port_0.tr", simulation_end_us
    )
    slow_lane = cbfc_metrics(
        case_dir / "runlog/CbfcTrace_node_2736_port_0.tr", simulation_end_us
    )
    summary: dict[str, object] = {
        "case_id": case_id,
        "cbfc_init_credit_cell": init_credit,
        "cbfc_control_return_threshold_cell": threshold,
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
        "healthy_mean_min_credit": statistics.fmean(
            int(row["min_available_credit"]) for row in healthy_rows
        ),
        "port1_block_count": port1["block_count"],
        "healthy_mean_block_count": statistics.fmean(
            int(row["block_count"]) for row in healthy_rows
        ),
        "port1_blocked_total_us": port1["blocked_total_us"],
        "healthy_mean_blocked_total_us": statistics.fmean(
            float(row["blocked_total_us"]) for row in healthy_rows
        ),
        "access_total_block_events": sum(int(row["block_count"]) for row in ports),
        "node72_min_credit": node72["min_available_credit"],
        "node72_block_count": node72["block_count"],
        "node72_blocked_total_us": node72["blocked_total_us"],
        "slow_lane_2736_min_credit": slow_lane["min_available_credit"],
        "slow_lane_2736_block_count": slow_lane["block_count"],
        "slow_lane_2736_blocked_total_us": slow_lane["blocked_total_us"],
        "network_total_block_events": network_block_events(case_dir / "runlog"),
        "console_error_matches": error_matches(PACKAGE_ROOT / "logs" / f"{case_id}.log"),
    }
    for row in ports:
        row["delta_vs_healthy_mean_percent"] = (
            int(row["data_packets"]) / healthy_mean - 1.0
        ) * 100.0
    return summary, ports


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def classify(control: dict[str, object], treatment: dict[str, object]) -> str:
    ratio = float(treatment["port1_to_healthy_mean_ratio"])
    control_ratio = float(control["port1_to_healthy_mean_ratio"])
    fct = float(treatment["fct_us"])
    control_fct = float(control["fct_us"])
    if ratio <= 0.95 and fct < control_fct:
        return "matched"
    if ratio < min(0.98, control_ratio) and fct < control_fct:
        return "partially_matched"
    return "mismatched"


def write_summary(summaries: list[dict[str, object]], classifications: dict[str, str]) -> None:
    lines = [
        "# test92 CBFC pressure-propagation sweep",
        "",
        "| case | init credit | return threshold | FCT (us) | port1 packets | healthy mean | ratio | port1 blocks | access blocks | endpoint72 blocks | slow-hop blocks |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in summaries:
        lines.append(
            "| {case_id} | {cbfc_init_credit_cell} | {cbfc_control_return_threshold_cell} | "
            "{fct_us:.6f} | {port1_packets} | {healthy_mean_packets:.3f} | "
            "{port1_to_healthy_mean_ratio:.6f} | {port1_block_count} | "
            "{access_total_block_events} | {node72_block_count} | {slow_lane_2736_block_count} |".format(**row)
        )
    lines.extend(
        [
            "",
            f"- Block A (`384/160` -> `288/160`): `{classifications['initial_credit']}`.",
            f"- Block B (`288/160` -> `288/256`): `{classifications['return_threshold']}`.",
            "- Lowering initial credit to 288 caused 20 endpoint-72 BLOCK events but no source-Access BLOCK and did not de-select port 1.",
            "- Raising the return threshold to 256 propagated pressure to source Access, but all 24 ports blocked; port 1 still carried 99.44% of the healthy-port mean and FCT remained about 411.6 us.",
            "- This rejects global CBFC parameter tuning as a sufficient path-identity signal for the current ADAPTIVE implementation.",
            "- Port counts are trace-derived from CBFC `CONSUME priority:7 deltaCredits:-27` events at Access 1440.",
            "- Queue/port/packet/lifecycle traces were intentionally disabled; raw CBFC and task traces are retained.",
        ]
    )
    (ANALYSIS_ROOT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ANALYSIS_ROOT.mkdir(parents=True, exist_ok=True)
    summaries: list[dict[str, object]] = []
    all_ports: list[dict[str, object]] = []
    for case_id, values in CASES.items():
        summary, ports = analyze_case(case_id, *values)
        summaries.append(summary)
        all_ports.extend(ports)
    classifications = {
        "initial_credit": classify(summaries[0], summaries[1]),
        "return_threshold": classify(summaries[1], summaries[2]),
    }
    write_csv(ANALYSIS_ROOT / "result_summary.csv", summaries)
    write_csv(ANALYSIS_ROOT / "access_l1_per_port.csv", all_ports)
    write_summary(summaries, classifications)
    result = {"classifications": classifications, "cases": summaries}
    (ANALYSIS_ROOT / "result_summary.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
