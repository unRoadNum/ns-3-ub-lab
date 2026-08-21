#!/usr/bin/env python3
"""Analyze safety-coupled RTP window profiles against the 16K control."""

from __future__ import annotations

import csv
import importlib.util
import json
import statistics
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = Path(__file__).resolve().parents[5]
ANALYSIS_ROOT = PACKAGE_ROOT / "analysis"
PRIOR_ROOT = REPO_ROOT / "scratch/pod1d/test_AR/test92_inter_pod/flow_size_pressure_duration_sweep_20260821"
BASE_ANALYZER_PATH = PRIOR_ROOT / "analyze_results.py"
spec = importlib.util.spec_from_file_location("flow_size_analysis_base", BASE_ANALYZER_PATH)
if spec is None or spec.loader is None:
    raise ImportError(BASE_ANALYZER_PATH)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

CASES = {
    "window_16k_control": {
        "inflight": 16000,
        "wqe_segments": 1000,
        "ooo": 16384,
        "case_dir": PRIOR_ROOT / "cases/flow_512mib",
        "log": PRIOR_ROOT / "logs/flow_512mib.log",
    },
    "window_32k": {
        "inflight": 32768,
        "wqe_segments": 2048,
        "ooo": 65536,
        "case_dir": PACKAGE_ROOT / "cases/window_32k",
        "log": PACKAGE_ROOT / "logs/window_32k.log",
    },
    "window_48k": {
        "inflight": 49152,
        "wqe_segments": 3072,
        "ooo": 65536,
        "case_dir": PACKAGE_ROOT / "cases/window_48k",
        "log": PACKAGE_ROOT / "logs/window_48k.log",
    },
    "window_64k": {
        "inflight": 65536,
        "wqe_segments": 4096,
        "ooo": 131072,
        "case_dir": PACKAGE_ROOT / "cases/window_64k",
        "log": PACKAGE_ROOT / "logs/window_64k.log",
    },
}
DATA_SIZE_BYTES = 536870912
EXPECTED_DATA_PACKETS = DATA_SIZE_BYTES // 4096


def analyze_case(case_id: str, config: dict[str, object]) -> tuple[dict[str, object], list[dict[str, object]], list[dict[str, object]]]:
    case_dir = Path(config["case_dir"])
    log_path = Path(config["log"])
    runlog = case_dir / "runlog"
    tasks = base.task_metrics(case_dir)
    simulation_end_us = float(tasks["task_complete_us"]) + 0.01

    access_rows: list[dict[str, object]] = []
    for port in range(1, 25):
        cbfc = base.cbfc_metrics(runlog / f"CbfcTrace_node_1440_port_{port}.tr", simulation_end_us)
        queue = base.queue_metrics(runlog / f"QueueTrace_node_1440_port_{port}.tr")
        access_rows.append(
            {
                "case_id": case_id,
                "configured_inflight": config["inflight"],
                "configured_wqe_segments": config["wqe_segments"],
                "configured_ooo": config["ooo"],
                "port_id": port,
                **cbfc,
                **queue,
            }
        )
    counts = [int(row["data_packets"]) for row in access_rows]
    if sum(counts) != EXPECTED_DATA_PACKETS:
        raise ValueError(f"{case_id}: Access data packets {sum(counts)} != {EXPECTED_DATA_PACKETS}")
    healthy_mean = statistics.fmean(counts[1:])
    healthy_credits = [int(row["min_available_credit"]) for row in access_rows[1:]]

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
                "configured_inflight": config["inflight"],
                "configured_wqe_segments": config["wqe_segments"],
                "configured_ooo": config["ooo"],
                "stage": stage,
                **base.aggregate_cbfc(runlog, node_ports, simulation_end_us),
                **base.aggregate_queue(runlog, node_ports),
            }
        )
    stage_map = {row["stage"]: row for row in pressure_rows}
    port1 = access_rows[0]
    tp = base.tp_debug_metrics(runlog / "TpDebugTrace_node_72_tpn_0.tr")
    slow_queue = base.queue_metrics(runlog / "QueueTrace_node_2736_port_0.tr")
    summary: dict[str, object] = {
        "case_id": case_id,
        "configured_inflight": config["inflight"],
        "configured_wqe_segments": config["wqe_segments"],
        "configured_ooo": config["ooo"],
        **tasks,
        **tp,
        "slow_2736_0_max_voq_bytes": slow_queue["max_voq_bytes"],
        "core_block_events": stage_map["core_to_slow_lower"]["block_events"],
        "core_blocked_port_count": stage_map["core_to_slow_lower"]["blocked_port_count"],
        "core_max_concurrent_blocked_ports": stage_map["core_to_slow_lower"]["max_concurrent_blocked_ports"],
        "core_blocked_total_us": stage_map["core_to_slow_lower"]["blocked_total_us"],
        "core_max_single_voq_bytes": stage_map["core_to_slow_lower"]["max_single_port_voq_bytes"],
        "source_lower_block_events": stage_map["source_lower_2760_uplinks"]["block_events"],
        "source_lower_blocked_port_count": stage_map["source_lower_2760_uplinks"]["blocked_port_count"],
        "source_lower_max_concurrent_blocked_ports": stage_map["source_lower_2760_uplinks"]["max_concurrent_blocked_ports"],
        "source_lower_blocked_total_us": stage_map["source_lower_2760_uplinks"]["blocked_total_us"],
        "source_lower_max_single_voq_bytes": stage_map["source_lower_2760_uplinks"]["max_single_port_voq_bytes"],
        "port1_packets": counts[0],
        "healthy_mean_packets": healthy_mean,
        "port1_to_healthy_mean_ratio": counts[0] / healthy_mean,
        "port1_delta_vs_healthy_percent": (counts[0] / healthy_mean - 1.0) * 100.0,
        "port1_min_available_credit": port1["min_available_credit"],
        "healthy_min_available_credit": min(healthy_credits),
        "healthy_mean_min_available_credit": statistics.fmean(healthy_credits),
        "port1_block_count": port1["block_count"],
        "port1_blocked_total_us": port1["blocked_total_us"],
        "healthy_access_blocked_port_count": sum(int(row["block_count"]) > 0 for row in access_rows[1:]),
        "all_access_blocked_port_count": sum(int(row["block_count"]) > 0 for row in access_rows),
        "access_port1_max_voq_bytes": stage_map["source_access_1440_1"]["max_single_port_voq_bytes"],
        "pressure_reached_1440_port1": bool(
            int(stage_map["core_to_slow_lower"]["block_events"]) > 0
            and int(stage_map["source_lower_2760_uplinks"]["block_events"]) > 0
            and int(port1["block_count"]) > 0
        ),
        "network_total_block_events": base.network_block_events(runlog),
        "console_error_matches": base.error_matches(log_path),
    }
    for row in access_rows:
        row["delta_vs_healthy_mean_percent"] = int(row["data_packets"]) / healthy_mean * 100.0 - 100.0
    return summary, access_rows, pressure_rows


def progress_stage(row: dict[str, object]) -> str:
    if bool(row["pressure_reached_1440_port1"]):
        return "1440:1"
    if int(row["source_lower_block_events"]) > 0:
        return "2760-uplink"
    if int(row["core_block_events"]) > 0:
        return "core->2736"
    return "slow-VOQ-only"


def classify(row: dict[str, object], control: dict[str, object]) -> str:
    if int(row["console_error_matches"]) != 0:
        return "inconclusive"
    if bool(row["pressure_reached_1440_port1"]):
        if int(row["healthy_access_blocked_port_count"]) == 0 and float(row["port1_to_healthy_mean_ratio"]) <= 0.95:
            return "matched"
        return "partially_matched"
    if int(row["source_lower_max_concurrent_blocked_ports"]) > int(control["source_lower_max_concurrent_blocked_ports"]):
        return "partially_matched"
    return "mismatched"


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_summary(rows: list[dict[str, object]]) -> None:
    lines = [
        "# test92 RTP window backpressure sweep",
        "",
        "| case | profile inflight/WQE/OOO | observed inflight | FCT (us) | slow VOQ (B) | 2760 BLOCK events | 2760 affected/peak-concurrent | 2760 max VOQ (B) | 1440:1 BLOCKs | healthy Access blocked | port1 min credit | healthy min credit | port1/healthy | progress | status |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {case_id} | {configured_inflight}/{configured_wqe_segments}/{configured_ooo} | "
            "{tp_max_observed_inflight} | {fct_us:.6f} | {slow_2736_0_max_voq_bytes} | "
            "{source_lower_block_events} | {source_lower_blocked_port_count}/{source_lower_max_concurrent_blocked_ports} | "
            "{source_lower_max_single_voq_bytes} | {port1_block_count} | {healthy_access_blocked_port_count} | "
            "{port1_min_available_credit} | {healthy_min_available_credit} | {port1_to_healthy_mean_ratio:.6f} | "
            "{pressure_progress_stage} | {classification} |".format(**row)
        )
    lines.extend(["", "## Outcome", ""])
    matched = [row for row in rows[1:] if row["classification"] == "matched"]
    reached = [row for row in rows[1:] if bool(row["pressure_reached_1440_port1"])]
    if matched:
        best = min(matched, key=lambda row: int(row["configured_inflight"]))
        lines.append(
            f"- The smallest fully matched profile is `{best['configured_inflight']}/{best['configured_wqe_segments']}/{best['configured_ooo']}`: pressure reaches `1440:1` selectively and port1 share falls below 95%."
        )
    elif reached:
        lines.append("- Pressure reaches `1440:1`, but the selective AR success gate is not met.")
    else:
        lines.append("- No treatment completes the pressure chain to `1440:1`; the largest profile remains upstream.")
    for row in rows[1:]:
        lines.append(
            "- {case_id}: observed inflight {tp_max_observed_inflight}; 2760 peak concurrency {source_lower_max_concurrent_blocked_ports}/36; Access port1/healthy {port1_to_healthy_mean_ratio:.6f}; healthy Access blocked {healthy_access_blocked_port_count}; classification `{classification}`.".format(**row)
        )
    if all(int(row["console_error_matches"]) == 0 for row in rows):
        lines.append("- Console scans found no drop, buffer-full, OOO-window, deadlock, abort, assertion, or parser failure.")
    else:
        lines.append("- At least one case contains a safety-error signature and is inconclusive.")
    lines.extend(
        [
            "- Queue maxima and CBFC state are trace-derived; FCT is measured from task statistics.",
            "- Packet, port, lifecycle, and congestion-control traces were disabled.",
        ]
    )
    (ANALYSIS_ROOT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ANALYSIS_ROOT.mkdir(parents=True, exist_ok=True)
    summaries: list[dict[str, object]] = []
    access_rows: list[dict[str, object]] = []
    pressure_rows: list[dict[str, object]] = []
    for case_id, config in CASES.items():
        summary, access, pressure = analyze_case(case_id, config)
        summaries.append(summary)
        access_rows.extend(access)
        pressure_rows.extend(pressure)
    control = summaries[0]
    for row in summaries:
        row["pressure_progress_stage"] = progress_stage(row)
        row["classification"] = "control" if row is control else classify(row, control)
    write_csv(ANALYSIS_ROOT / "result_summary.csv", summaries)
    write_csv(ANALYSIS_ROOT / "access_l1_per_port.csv", access_rows)
    write_csv(ANALYSIS_ROOT / "pressure_chain.csv", pressure_rows)
    write_summary(summaries)
    result = {
        "classifications": {row["case_id"]: row["classification"] for row in summaries[1:]},
        "cases": summaries,
    }
    (ANALYSIS_ROOT / "result_summary.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
