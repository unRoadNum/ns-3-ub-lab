#!/usr/bin/env python3
"""Compare 64K 72->0 standard, current-CBFC case8, and original-CBFC case8 runs."""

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
        "cbfc_init_credit": 384,
        "cbfc_return_threshold": 160,
        "case_dir": PACKAGE_ROOT / "cases/case01_standard_64k",
        "log": PACKAGE_ROOT / "logs/case01_standard_64k.log",
    },
    "case08_fault_64k": {
        "role": "treatment",
        "link_rate_gbps": 112,
        "cbfc_init_credit": 384,
        "cbfc_return_threshold": 160,
        "case_dir": PACKAGE_ROOT / "cases/case08_fault_64k",
        "log": PACKAGE_ROOT / "logs/case08_fault_64k.log",
    },
    "case08_fault_64k_original_cbfc": {
        "role": "interaction_treatment",
        "link_rate_gbps": 112,
        "cbfc_init_credit": 6553,
        "cbfc_return_threshold": 1024,
        "case_dir": PACKAGE_ROOT / "cases/case08_fault_64k_original_cbfc",
        "log": PACKAGE_ROOT / "logs/case08_fault_64k_original_cbfc.log",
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
        "cbfc_init_credit": config["cbfc_init_credit"],
        "cbfc_return_threshold": config["cbfc_return_threshold"],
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


def pair_comparison(
    reference: dict[str, object], candidate: dict[str, object]
) -> dict[str, object]:
    fct_delta = float(candidate["fct_us"]) - float(reference["fct_us"])
    fct_delta_percent = fct_delta / float(reference["fct_us"]) * 100.0
    throughput_delta = float(candidate["task_throughput_gbps"]) - float(
        reference["task_throughput_gbps"]
    )
    throughput_delta_percent = throughput_delta / float(reference["task_throughput_gbps"]) * 100.0
    port1_packet_delta = int(candidate["port1_packets"]) - int(reference["port1_packets"])
    port1_share_delta = float(candidate["port1_share_percent"]) - float(
        reference["port1_share_percent"]
    )
    safe = (
        int(reference["console_error_matches"]) == 0
        and int(candidate["console_error_matches"]) == 0
    )
    return {
        "reference": reference["case_id"],
        "candidate": candidate["case_id"],
        "candidate_minus_reference_fct_us": fct_delta,
        "candidate_vs_reference_fct_percent": fct_delta_percent,
        "candidate_minus_reference_throughput_gbps": throughput_delta,
        "candidate_vs_reference_throughput_percent": throughput_delta_percent,
        "candidate_minus_reference_port1_packets": port1_packet_delta,
        "candidate_minus_reference_port1_share_percentage_points": port1_share_delta,
        "candidate_minus_reference_port1_ratio": float(candidate["port1_to_other_mean_ratio"])
        - float(reference["port1_to_other_mean_ratio"]),
        "safety_scan_passed": safe,
    }


def classify_predictions(
    standard: dict[str, object], current: dict[str, object], original: dict[str, object]
) -> dict[str, object]:
    current_safe = (
        int(standard["console_error_matches"]) == 0
        and int(current["console_error_matches"]) == 0
    )
    current_fct_direction = float(current["fct_us"]) > float(standard["fct_us"])
    current_share_direction = float(current["port1_share_percent"]) < float(
        standard["port1_share_percent"]
    )
    if not current_safe:
        current_classification = "inconclusive"
    elif current_fct_direction and current_share_direction:
        current_classification = "matched"
    elif current_fct_direction or current_share_direction:
        current_classification = "partially_matched"
    else:
        current_classification = "mismatched"

    original_safe = (
        int(current["console_error_matches"]) == 0
        and int(original["console_error_matches"]) == 0
    )
    original_fct_not_better = float(original["fct_us"]) >= float(current["fct_us"])
    original_share_higher = float(original["port1_share_percent"]) > float(
        current["port1_share_percent"]
    )
    original_pressure_weaker = int(original["port1_block_count"]) < int(
        current["port1_block_count"]
    )
    matched_count = sum(
        (original_fct_not_better, original_share_higher, original_pressure_weaker)
    )
    if not original_safe:
        original_classification = "inconclusive"
    elif matched_count == 3:
        original_classification = "matched"
    elif matched_count > 0:
        original_classification = "partially_matched"
    else:
        original_classification = "mismatched"
    return {
        "current_case8_vs_standard": {
            "classification": current_classification,
            "fct_direction_matched": current_fct_direction,
            "port1_share_direction_matched": current_share_direction,
        },
        "original_cbfc_vs_current_case8": {
            "classification": original_classification,
            "fct_not_better_matched": original_fct_not_better,
            "port1_share_higher_matched": original_share_higher,
            "port1_pressure_weaker_matched": original_pressure_weaker,
        },
    }


def write_summary(
    rows: list[dict[str, object]], comparisons: dict[str, dict[str, object]], predictions: dict[str, object]
) -> None:
    lines = [
        "# test92 64K standard/current-CBFC/original-CBFC comparison",
        "",
        "| case | link 1368:1-2736:0 | CBFC init/threshold | FCT (us) | throughput (Gbps) | port1 packets | port1 share | port1/other mean | port1 BLOCKs | pressure reached 1440:1 | 2760 BLOCK affected/peak |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: |",
    ]
    for row in rows:
        lines.append(
            "| {case_id} | {link_rate_gbps} Gbps | {cbfc_init_credit}/{cbfc_return_threshold} | "
            "{fct_us:.6f} | {task_throughput_gbps:.4f} | "
            "{port1_packets} | {port1_share_percent:.6f}% | {port1_to_other_mean_ratio:.6f} | "
            "{port1_block_count} | {pressure_reached_1440_port1} | "
            "{source_lower_blocked_port_count}/{source_lower_max_concurrent_blocked_ports} |".format(**row)
        )
    current_delta = comparisons["current_case8_vs_standard"]
    original_standard_delta = comparisons["original_cbfc_vs_standard"]
    original_current_delta = comparisons["original_cbfc_vs_current_case8"]
    lines.extend(
        [
            "",
            "## Current CBFC case8 versus standard",
            "",
            f"- Classification: `{predictions['current_case8_vs_standard']['classification']}`.",
            f"- FCT delta: `{current_delta['candidate_minus_reference_fct_us']:.6f} us` (`{current_delta['candidate_vs_reference_fct_percent']:.6f}%`).",
            f"- Throughput delta: `{current_delta['candidate_vs_reference_throughput_percent']:.6f}%`.",
            f"- Port1 packet delta: `{current_delta['candidate_minus_reference_port1_packets']}`; share delta `{current_delta['candidate_minus_reference_port1_share_percentage_points']:.6f}` percentage points.",
            "",
            "## Original CBFC comparisons",
            "",
            f"- Prediction classification versus current case8: `{predictions['original_cbfc_vs_current_case8']['classification']}`.",
            f"- Versus current case8, FCT delta: `{original_current_delta['candidate_minus_reference_fct_us']:.6f} us` (`{original_current_delta['candidate_vs_reference_fct_percent']:.6f}%`).",
            f"- Versus current case8, throughput delta: `{original_current_delta['candidate_vs_reference_throughput_percent']:.6f}%`.",
            f"- Versus current case8, port1 packet delta: `{original_current_delta['candidate_minus_reference_port1_packets']}`; share delta `{original_current_delta['candidate_minus_reference_port1_share_percentage_points']:.6f}` percentage points.",
            f"- Versus standard, FCT delta: `{original_standard_delta['candidate_minus_reference_fct_us']:.6f} us` (`{original_standard_delta['candidate_vs_reference_fct_percent']:.6f}%`).",
            "",
            "## Evidence scope",
            "",
            "- FCT is measured from task statistics; packet assignment and CBFC state are trace-derived.",
            "- Queue, lifecycle, packet, port, congestion-control, and TP-debug traces were disabled.",
        ]
    )
    if all(delta["safety_scan_passed"] for delta in comparisons.values()):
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
    comparisons = {
        "current_case8_vs_standard": pair_comparison(summaries[0], summaries[1]),
        "original_cbfc_vs_standard": pair_comparison(summaries[0], summaries[2]),
        "original_cbfc_vs_current_case8": pair_comparison(summaries[1], summaries[2]),
    }
    predictions = classify_predictions(summaries[0], summaries[1], summaries[2])
    write_csv(ANALYSIS_ROOT / "result_summary.csv", summaries)
    write_csv(ANALYSIS_ROOT / "access_l1_per_port.csv", access_rows)
    write_csv(ANALYSIS_ROOT / "pressure_chain.csv", pressure_rows)
    write_summary(summaries, comparisons, predictions)
    result = {"comparisons": comparisons, "predictions": predictions, "cases": summaries}
    (ANALYSIS_ROOT / "comparison.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
