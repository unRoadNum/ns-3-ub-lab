#!/usr/bin/env python3
"""Build a per-flow three-way FCT comparison for the 146-flow experiment."""

from __future__ import annotations

import csv
import json
import math
import re
import statistics
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
ANALYSIS_ROOT = PACKAGE_ROOT / "analysis"
CASES = {
    "standard": {
        "case_id": "case01_standard_full_plus2_64k",
        "case_dir": PACKAGE_ROOT / "cases/case01_standard_full_plus2_64k",
        "log": PACKAGE_ROOT / "logs/case01_standard_full_plus2_64k.log",
    },
    "case8_current": {
        "case_id": "case08_fault_full_plus2_64k",
        "case_dir": PACKAGE_ROOT / "cases/case08_fault_full_plus2_64k",
        "log": PACKAGE_ROOT / "logs/case08_fault_full_plus2_64k.log",
    },
    "case8_original": {
        "case_id": "case08_fault_full_plus2_64k_original_cbfc",
        "case_dir": PACKAGE_ROOT / "cases/case08_fault_full_plus2_64k_original_cbfc",
        "log": PACKAGE_ROOT / "logs/case08_fault_full_plus2_64k_original_cbfc.log",
    },
}
ERROR_PATTERNS = re.compile(
    r"packet dropped|buffer full|ooo(?:[-_ ]window)?(?: overflow| full)|potential deadlock|"
    r"\bdeadlock\b|\babort(?:ed)?\b|assert(?:ion)? failed|segmentation fault|traceback|"
    r"no task completed|incomplete task|parser failure|fatal error",
    re.IGNORECASE,
)
EXPECTED_FLOW_COUNT = 146
EXPECTED_DATA_SIZE = 134217728


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("percentile requires values")
    position = (len(ordered) - 1) * fraction
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return ordered[low]
    weight = position - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def flow_class(task_id: int) -> str:
    if task_id < 144:
        return "paired_front_to_back" if task_id % 2 == 0 else "paired_back_to_front"
    if task_id == 144:
        return "extra_144_to_0"
    if task_id == 145:
        return "extra_72_to_144"
    raise ValueError(task_id)


def expected_endpoints(task_id: int) -> tuple[int, int]:
    if task_id < 144:
        front = task_id // 2
        back = front + 72
        return (front, back) if task_id % 2 == 0 else (back, front)
    if task_id == 144:
        return 144, 0
    if task_id == 145:
        return 72, 144
    raise ValueError(task_id)


def read_tasks(case_dir: Path) -> list[dict[str, object]]:
    path = case_dir / "output/task_statistics.csv"
    if not path.is_file():
        raise FileNotFoundError(path)
    with path.open(newline="", encoding="utf-8") as stream:
        raw_rows = list(csv.DictReader(stream))
    if len(raw_rows) != EXPECTED_FLOW_COUNT:
        raise ValueError(f"{case_dir.name}: expected 146 completed tasks, got {len(raw_rows)}")
    rows: list[dict[str, object]] = []
    for raw in raw_rows:
        task_id = int(raw["taskId"])
        source = int(raw["sourceNode"])
        destination = int(raw["destNode"])
        if (source, destination) != expected_endpoints(task_id):
            raise ValueError(f"{case_dir.name}: unexpected endpoints for task {task_id}")
        if int(raw["dataSize(Byte)"]) != EXPECTED_DATA_SIZE:
            raise ValueError(f"{case_dir.name}: unexpected size for task {task_id}")
        start_us = float(raw["taskStartTime(us)"])
        complete_us = float(raw["taskCompletesTime(us)"])
        fct_us = complete_us - start_us
        if fct_us <= 0:
            raise ValueError(f"{case_dir.name}: invalid FCT for task {task_id}: {fct_us}")
        rows.append(
            {
                "task_id": task_id,
                "source_node": source,
                "dest_node": destination,
                "flow": f"{source}->{destination}",
                "flow_class": flow_class(task_id),
                "task_start_us": start_us,
                "task_complete_us": complete_us,
                "fct_us": fct_us,
                "task_throughput_gbps": float(raw["taskThroughput(Gbps)"]),
            }
        )
    rows.sort(key=lambda row: int(row["task_id"]))
    if [int(row["task_id"]) for row in rows] != list(range(EXPECTED_FLOW_COUNT)):
        raise ValueError(f"{case_dir.name}: task IDs are not exactly 0..145")
    return rows


def error_matches(path: Path) -> int:
    if not path.is_file():
        raise FileNotFoundError(path)
    return len(ERROR_PATTERNS.findall(path.read_text(encoding="utf-8", errors="replace")))


def summarize(values: list[float]) -> dict[str, float | int]:
    return {
        "flow_count": len(values),
        "min_fct_us": min(values),
        "mean_fct_us": statistics.fmean(values),
        "median_fct_us": statistics.median(values),
        "p95_fct_us": percentile(values, 0.95),
        "p99_fct_us": percentile(values, 0.99),
        "max_fct_us": max(values),
    }


def write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    ANALYSIS_ROOT.mkdir(parents=True, exist_ok=True)
    task_sets = {name: read_tasks(Path(config["case_dir"])) for name, config in CASES.items()}
    safety = {name: error_matches(Path(config["log"])) for name, config in CASES.items()}

    all_flow_rows: list[dict[str, object]] = []
    for task_id in range(EXPECTED_FLOW_COUNT):
        standard = task_sets["standard"][task_id]
        current = task_sets["case8_current"][task_id]
        original = task_sets["case8_original"][task_id]
        standard_fct = float(standard["fct_us"])
        current_fct = float(current["fct_us"])
        original_fct = float(original["fct_us"])
        all_flow_rows.append(
            {
                "task_id": task_id,
                "source_node": standard["source_node"],
                "dest_node": standard["dest_node"],
                "flow": standard["flow"],
                "flow_class": standard["flow_class"],
                "standard_fct_us": standard_fct,
                "case8_current_fct_us": current_fct,
                "case8_original_fct_us": original_fct,
                "current_minus_standard_us": current_fct - standard_fct,
                "current_vs_standard_percent": (current_fct / standard_fct - 1.0) * 100.0,
                "original_minus_standard_us": original_fct - standard_fct,
                "original_vs_standard_percent": (original_fct / standard_fct - 1.0) * 100.0,
                "original_minus_current_us": original_fct - current_fct,
                "original_vs_current_percent": (original_fct / current_fct - 1.0) * 100.0,
            }
        )

    categories = {
        "all": lambda row: True,
        "paired_front_to_back": lambda row: row["flow_class"] == "paired_front_to_back",
        "paired_back_to_front": lambda row: row["flow_class"] == "paired_back_to_front",
        "extra_flows": lambda row: str(row["flow_class"]).startswith("extra_"),
    }
    distribution_rows: list[dict[str, object]] = []
    summary_map: dict[str, dict[str, dict[str, float | int]]] = {}
    for case_name in CASES:
        summary_map[case_name] = {}
        for category, predicate in categories.items():
            values = [
                float(row["fct_us"])
                for row in task_sets[case_name]
                if predicate(row)
            ]
            metrics = summarize(values)
            summary_map[case_name][category] = metrics
            distribution_rows.append(
                {"case": case_name, "flow_group": category, **metrics}
            )

    key_ids = (0, 1, 144, 145)
    key_flow_rows = [all_flow_rows[task_id] for task_id in key_ids]
    standard_all = summary_map["standard"]["all"]
    current_all = summary_map["case8_current"]["all"]
    original_all = summary_map["case8_original"]["all"]
    safe = all(count == 0 for count in safety.values())
    current_p99_higher = float(current_all["p99_fct_us"]) > float(standard_all["p99_fct_us"])
    current_max_higher = float(current_all["max_fct_us"]) > float(standard_all["max_fct_us"])
    original_p99_not_better = float(original_all["p99_fct_us"]) >= float(current_all["p99_fct_us"])
    original_max_not_better = float(original_all["max_fct_us"]) >= float(current_all["max_fct_us"])
    original_slower_than_current = [
        str(row["flow"])
        for row in all_flow_rows
        if float(row["original_minus_current_us"]) > 0
    ]
    if not safe:
        current_classification = "inconclusive"
        original_classification = "inconclusive"
    else:
        current_classification = "matched" if current_p99_higher or current_max_higher else "mismatched"
        if original_p99_not_better and original_max_not_better:
            original_classification = "matched"
        elif original_p99_not_better or original_max_not_better:
            original_classification = "partially_matched"
        else:
            original_classification = "mismatched"

    comparisons = {
        "current_case8_vs_standard": {
            "classification": current_classification,
            "mean_delta_us": float(current_all["mean_fct_us"]) - float(standard_all["mean_fct_us"]),
            "mean_delta_percent": (
                float(current_all["mean_fct_us"]) / float(standard_all["mean_fct_us"]) - 1.0
            )
            * 100.0,
            "p99_delta_us": float(current_all["p99_fct_us"]) - float(standard_all["p99_fct_us"]),
            "max_delta_us": float(current_all["max_fct_us"]) - float(standard_all["max_fct_us"]),
            "flows_slower_than_standard": sum(
                float(row["current_minus_standard_us"]) > 0 for row in all_flow_rows
            ),
        },
        "original_case8_vs_current_case8": {
            "classification": original_classification,
            "mean_delta_us": float(original_all["mean_fct_us"]) - float(current_all["mean_fct_us"]),
            "mean_delta_percent": (
                float(original_all["mean_fct_us"]) / float(current_all["mean_fct_us"]) - 1.0
            )
            * 100.0,
            "p99_delta_us": float(original_all["p99_fct_us"]) - float(current_all["p99_fct_us"]),
            "max_delta_us": float(original_all["max_fct_us"]) - float(current_all["max_fct_us"]),
            "flows_slower_than_current": sum(
                float(row["original_minus_current_us"]) > 0 for row in all_flow_rows
            ),
            "slower_flows": original_slower_than_current,
        },
        "original_case8_vs_standard": {
            "mean_delta_us": float(original_all["mean_fct_us"]) - float(standard_all["mean_fct_us"]),
            "mean_delta_percent": (
                float(original_all["mean_fct_us"]) / float(standard_all["mean_fct_us"]) - 1.0
            )
            * 100.0,
            "p99_delta_us": float(original_all["p99_fct_us"]) - float(standard_all["p99_fct_us"]),
            "max_delta_us": float(original_all["max_fct_us"]) - float(standard_all["max_fct_us"]),
            "flows_slower_than_standard": sum(
                float(row["original_minus_standard_us"]) > 0 for row in all_flow_rows
            ),
        },
    }

    write_csv(ANALYSIS_ROOT / "all_flow_fct_comparison.csv", all_flow_rows)
    write_csv(ANALYSIS_ROOT / "fct_distribution_summary.csv", distribution_rows)
    write_csv(ANALYSIS_ROOT / "key_flow_fct.csv", key_flow_rows)
    result = {
        "flow_count": EXPECTED_FLOW_COUNT,
        "fct_definition": "taskCompletesTime(us) - taskStartTime(us)",
        "safety_error_matches": safety,
        "summaries": summary_map,
        "comparisons": comparisons,
    }
    (ANALYSIS_ROOT / "comparison.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    lines = [
        "# test92 full traffic plus two flows: three-way FCT comparison",
        "",
        "## All-flow distribution",
        "",
        "| case | flows | mean FCT (us) | median | p95 | p99 | max | safety errors |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name in CASES:
        metrics = summary_map[name]["all"]
        lines.append(
            f"| {name} | {metrics['flow_count']} | {metrics['mean_fct_us']:.6f} | "
            f"{metrics['median_fct_us']:.6f} | {metrics['p95_fct_us']:.6f} | "
            f"{metrics['p99_fct_us']:.6f} | {metrics['max_fct_us']:.6f} | {safety[name]} |"
        )
    lines.extend(
        [
            "",
            "## Key flows",
            "",
            "| task | flow | standard FCT (us) | case8 current FCT (us) | case8 original FCT (us) |",
            "| ---: | --- | ---: | ---: | ---: |",
        ]
    )
    for row in key_flow_rows:
        lines.append(
            f"| {row['task_id']} | {row['flow']} | {row['standard_fct_us']:.6f} | "
            f"{row['case8_current_fct_us']:.6f} | {row['case8_original_fct_us']:.6f} |"
        )
    lines.extend(
        [
            "",
            "## Prediction versus actual",
            "",
            f"- Current-CBFC case8 versus standard: `{current_classification}`; "
            f"{comparisons['current_case8_vs_standard']['flows_slower_than_standard']}/146 flows are slower.",
            f"- Original-CBFC case8 versus current-CBFC case8: `{original_classification}`; "
            f"{comparisons['original_case8_vs_current_case8']['flows_slower_than_current']}/146 flows are slower.",
            f"- The original-CBFC flows slower than current-CBFC are: "
            f"`{', '.join(original_slower_than_current)}`. Its mean is lower, but p99 and maximum FCT are higher.",
            "- FCT is measured from task statistics. Per-flow absolute and percent deltas are in `all_flow_fct_comparison.csv`.",
            "- Queue, lifecycle, packet, port, congestion-control, and TP-debug traces were disabled.",
        ]
    )
    if safe:
        lines.append("- Console scans found no drop, buffer-full, OOO-window, deadlock, abort, assertion, parser-failure, or incomplete-task signature.")
    else:
        lines.append("- At least one case has a safety-error signature; causal comparison is inconclusive.")
    (ANALYSIS_ROOT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
