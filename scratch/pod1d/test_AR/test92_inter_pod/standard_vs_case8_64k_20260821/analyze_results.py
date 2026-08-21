#!/usr/bin/env python3
"""Compare one 64K 72->0 flow on standard and case8 topologies."""

from __future__ import annotations

import csv
import importlib.util
import json
import statistics
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = Path(__file__).resolve().parents[5]
ANALYSIS_ROOT = PACKAGE_ROOT / "analysis"
BASE_ANALYZER_PATH = (
    REPO_ROOT
    / "scratch/pod1d/test_AR/test92_inter_pod/flow_size_pressure_duration_sweep_20260821/analyze_results.py"
)
spec = importlib.util.spec_from_file_location("flow_size_analysis_base", BASE_ANALYZER_PATH)
if spec is None or spec.loader is None:
    raise ImportError(BASE_ANALYZER_PATH)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

CASES = {
    "case01_standard_64k": {
        "role": "control",
        "link_rate_gbps": 224,
        "case_dir": PACKAGE_ROOT / "cases/case01_standard_64k",
        "log": PACKAGE_ROOT / "logs/case01_standard_64k.log",
    },
    "case08_fault_64k": {
        "role": "treatment",
        "link_rate_gbps": 112,
        "case_dir": PACKAGE_ROOT / "cases/case08_fault_64k",
        "log": PACKAGE_ROOT / "logs/case08_fault_64k.log",
    },
}
DATA_SIZE_BYTES = 536870912
EXPECTED_DATA_PACKETS = DATA_SIZE_BYTES // 4096


def jain(values: list[int]) -> float:
    total = sum(values)
    squares = sum(value * value for value in values)
    return 0.0 if squares == 0 else total * total / (len(values) * squares)


def analyze_case(
    case_id: str, config: dict[str, object]
) -> tuple[dict[str, object], list[dict[str, object]], list[dict[str, object]]]:
    case_dir = Path(config["case_dir"])
    log_path = Path(config["log"])
    runlog = case_dir / "runlog"
    tasks = base.task_metrics(case_dir)
    simulation_end_us = float(tasks["task_complete_us"]) + 0.01

    access_rows: list[dict[str, object]] = []
    for port in range(1, 25):
        cbfc = base.cbfc_metrics(runlog / f"CbfcTrace_node_1440_port_{port}.tr", simulation_end_us)
        access_rows.append(
            {
                "case_id": case_id,
                "role": config["role"],
                "link_rate_gbps": config["link_rate_gbps"],
                "port_id": port,
                **cbfc,
            }
        )
    counts = [int(row["data_packets"]) for row in access_rows]
    if sum(counts) != EXPECTED_DATA_PACKETS:
        raise ValueError(f"{case_id}: Access data packets {sum(counts)} != {EXPECTED_DATA_PACKETS}")
    other_mean = statistics.fmean(counts[1:])
    all_mean = statistics.fmean(counts)
    other_credits = [int(row["min_available_credit"]) for row in access_rows[1:]]

    stages = {
        "core_to_plane1_lower": [(node, port) for node in range(3192, 3196) for port in range(0, 9)],
        "source_lower_2760_uplinks": [(2760, port) for port in range(72, 108)],
        "source_access_1440_port1": [(1440, 1)],
        "source_access_1440_all_planes": [(1440, port) for port in range(1, 25)],
    }
    pressure_rows: list[dict[str, object]] = []
    for stage, node_ports in stages.items():
        pressure_rows.append(
            {
                "case_id": case_id,
                "role": config["role"],
                "link_rate_gbps": config["link_rate_gbps"],
                "stage": stage,
                **base.aggregate_cbfc(runlog, node_ports, simulation_end_us),
            }
        )
    stage_map = {row["stage"]: row for row in pressure_rows}
    port1 = access_rows[0]
    endpoint72 = base.cbfc_metrics(runlog / "CbfcTrace_node_72_port_0.tr", simulation_end_us)

    summary: dict[str, object] = {
        "case_id": case_id,
        "role": config["role"],
        "link_rate_gbps": config["link_rate_gbps"],
        "configured_inflight": 65536,
        "configured_wqe_segments": 4096,
        "configured_ooo": 131072,
        "data_size_bytes": DATA_SIZE_BYTES,
        **tasks,
        "access_total_data_packets": sum(counts),
        "port1_packets": counts[0],
        "port1_share_percent": counts[0] / sum(counts) * 100.0,
        "other_port_mean_packets": other_mean,
        "port1_to_other_mean_ratio": counts[0] / other_mean,
        "port1_delta_vs_other_mean_percent": (counts[0] / other_mean - 1.0) * 100.0,
        "access_packet_cv_percent": statistics.pstdev(counts) / all_mean * 100.0,
        "access_packet_jain": jain(counts),
        "port1_min_available_credit": int(port1["min_available_credit"]),
        "other_port_min_available_credit": min(other_credits),
        "port1_block_count": int(port1["block_count"]),
        "port1_blocked_total_us": float(port1["blocked_total_us"]),
        "healthy_access_blocked_port_count": sum(int(row["block_count"]) > 0 for row in access_rows[1:]),
        "access_all_blocked_port_count": sum(int(row["block_count"]) > 0 for row in access_rows),
        "access_all_block_events": sum(int(row["block_count"]) for row in access_rows),
        "core_block_events": int(stage_map["core_to_plane1_lower"]["block_events"]),
        "core_blocked_port_count": int(stage_map["core_to_plane1_lower"]["blocked_port_count"]),
        "core_max_concurrent_blocked_ports": int(
            stage_map["core_to_plane1_lower"]["max_concurrent_blocked_ports"]
        ),
        "source_lower_block_events": int(stage_map["source_lower_2760_uplinks"]["block_events"]),
        "source_lower_blocked_port_count": int(
            stage_map["source_lower_2760_uplinks"]["blocked_port_count"]
        ),
        "source_lower_max_concurrent_blocked_ports": int(
            stage_map["source_lower_2760_uplinks"]["max_concurrent_blocked_ports"]
        ),
        "endpoint72_block_events": int(endpoint72["block_count"]),
        "pressure_reached_1440_port1": bool(
            int(stage_map["core_to_plane1_lower"]["block_events"]) > 0
            and int(stage_map["source_lower_2760_uplinks"]["block_events"]) > 0
            and int(port1["block_count"]) > 0
        ),
        "network_total_block_events": base.network_block_events(runlog),
        "console_error_matches": base.error_matches(log_path),
    }
    for row in access_rows:
        row["share_percent"] = int(row["data_packets"]) / sum(counts) * 100.0
        row["delta_vs_other_mean_percent"] = int(row["data_packets"]) / other_mean * 100.0 - 100.0
    return summary, access_rows, pressure_rows


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def comparison(standard: dict[str, object], fault: dict[str, object]) -> dict[str, object]:
    fct_delta = float(fault["fct_us"]) - float(standard["fct_us"])
    fct_delta_percent = fct_delta / float(standard["fct_us"]) * 100.0
    throughput_delta = float(fault["task_throughput_gbps"]) - float(standard["task_throughput_gbps"])
    throughput_delta_percent = throughput_delta / float(standard["task_throughput_gbps"]) * 100.0
    port1_packet_delta = int(fault["port1_packets"]) - int(standard["port1_packets"])
    port1_share_delta = float(fault["port1_share_percent"]) - float(standard["port1_share_percent"])
    safe = int(standard["console_error_matches"]) == 0 and int(fault["console_error_matches"]) == 0
    fct_direction = fct_delta > 0
    share_direction = port1_share_delta < 0
    if not safe:
        classification = "inconclusive"
    elif fct_direction and share_direction:
        classification = "matched"
    elif fct_direction or share_direction:
        classification = "partially_matched"
    else:
        classification = "mismatched"
    return {
        "classification": classification,
        "fault_minus_standard_fct_us": fct_delta,
        "fault_vs_standard_fct_percent": fct_delta_percent,
        "fault_minus_standard_throughput_gbps": throughput_delta,
        "fault_vs_standard_throughput_percent": throughput_delta_percent,
        "fault_minus_standard_port1_packets": port1_packet_delta,
        "fault_minus_standard_port1_share_percentage_points": port1_share_delta,
        "fault_minus_standard_port1_ratio": float(fault["port1_to_other_mean_ratio"])
        - float(standard["port1_to_other_mean_ratio"]),
        "prediction_fct_direction_matched": fct_direction,
        "prediction_port1_share_direction_matched": share_direction,
        "safety_scan_passed": safe,
    }


def write_summary(rows: list[dict[str, object]], delta: dict[str, object]) -> None:
    lines = [
        "# test92 64K standard versus case8",
        "",
        "| case | link 1368:1-2736:0 | FCT (us) | throughput (Gbps) | port1 packets | port1 share | port1/other mean | port1 BLOCKs | healthy Access blocked | 2760 BLOCK affected/peak | status |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        status = "control" if row["role"] == "control" else delta["classification"]
        lines.append(
            "| {case_id} | {link_rate_gbps} Gbps | {fct_us:.6f} | {task_throughput_gbps:.4f} | "
            "{port1_packets} | {port1_share_percent:.6f}% | {port1_to_other_mean_ratio:.6f} | "
            "{port1_block_count} | {healthy_access_blocked_port_count} | "
            "{source_lower_blocked_port_count}/{source_lower_max_concurrent_blocked_ports} | {status} |".format(
                status=status, **row
            )
        )
    lines.extend(
        [
            "",
            "## Comparison",
            "",
            f"- Classification: `{delta['classification']}`.",
            f"- Case8 minus standard FCT: `{delta['fault_minus_standard_fct_us']:.6f} us` (`{delta['fault_vs_standard_fct_percent']:.6f}%`).",
            f"- Case8 versus standard throughput: `{delta['fault_vs_standard_throughput_percent']:.6f}%`.",
            f"- Case8 minus standard port1 packets: `{delta['fault_minus_standard_port1_packets']}`; port1 share changes by `{delta['fault_minus_standard_port1_share_percentage_points']:.6f}` percentage points.",
            "- FCT is measured from task statistics; packet assignment and CBFC state are trace-derived.",
            "- Queue, lifecycle, packet, port, congestion-control, and TP-debug traces were disabled.",
        ]
    )
    if delta["safety_scan_passed"]:
        lines.append("- Console scans found no drop, buffer-full, OOO-window, deadlock, abort, assertion, parser failure, or incomplete-task signature.")
    else:
        lines.append("- At least one case contains a safety-error signature; comparison is inconclusive.")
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
    delta = comparison(summaries[0], summaries[1])
    write_csv(ANALYSIS_ROOT / "result_summary.csv", summaries)
    write_csv(ANALYSIS_ROOT / "access_l1_per_port.csv", access_rows)
    write_csv(ANALYSIS_ROOT / "pressure_chain.csv", pressure_rows)
    write_summary(summaries, delta)
    result = {"comparison": delta, "cases": summaries}
    (ANALYSIS_ROOT / "comparison.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
