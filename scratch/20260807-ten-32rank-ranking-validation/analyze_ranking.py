#!/usr/bin/env python3
"""Build prediction-vs-actual AllReduce ordering evidence from completed cases."""

from __future__ import annotations

import csv
import itertools
import json
from collections import OrderedDict
from pathlib import Path

import yaml


PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]
ANALYSIS_DIR = PACKAGE_DIR / "analysis"
CASE_ROOT = PACKAGE_DIR / "cases"
ALGORITHMS = ["ar_fullmesh", "ar_ring", "ar_nhr", "ar_nhr_oneshot", "ar_rhd"]
PAYLOAD_ORDER = ["64KB", "256KB", "1MB", "4MB"]
TOPOLOGY_ORDER = ["fullmesh32", "ring32", "ndfm4x8", "clos8l4s", "dragonfly32"]


def csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def relation(left: float, right: float) -> int:
    return -1 if left < right else 1 if left > right else 0


def grouped_order(values: dict[str, float], ordered_algorithms: list[str]) -> str:
    groups: list[list[str]] = []
    for algorithm in sorted(ordered_algorithms, key=lambda name: values[name]):
        if groups and values[groups[-1][0]] == values[algorithm]:
            groups[-1].append(algorithm)
        else:
            groups.append([algorithm])
    return " < ".join("=".join(group) for group in groups)


def tie_groups(values: dict[str, float]) -> list[list[str]]:
    groups: dict[float, list[str]] = {}
    for algorithm, value in values.items():
        groups.setdefault(value, []).append(algorithm)
    return [sorted(group) for group in groups.values() if len(group) > 1]


def load_inputs() -> tuple[list[dict], dict[str, str], dict[tuple[str, str], dict[str, dict]]]:
    matrix = yaml.safe_load((PACKAGE_DIR / "matrix.yaml").read_text(encoding="utf-8"))
    selection = yaml.safe_load((PACKAGE_DIR / "execution-selection.yaml").read_text(encoding="utf-8"))
    skip_ids = set(selection.get("skip_case_ids", []))
    ten_rows = csv_rows(PACKAGE_DIR / "ten-predictions/ten_block_algorithm_rankings.csv")
    ten: dict[tuple[str, str], dict[str, dict]] = {}
    for row in ten_rows:
        ten.setdefault((row["topology"], row["payload_label"]), {})[row["algorithm"]] = row
    case_status: dict[str, str] = {}
    for row in matrix["cases"]:
        case_id = row["case_id"]
        if case_id in skip_ids:
            case_status[case_id] = "skipped"
            continue
        record_path = PACKAGE_DIR / "execution-records" / f"{case_id}.json"
        if not record_path.is_file():
            case_status[case_id] = "missing-execution-record"
        else:
            record = json.loads(record_path.read_text(encoding="utf-8"))
            case_status[case_id] = record.get("status", "unknown")
    return matrix["cases"], case_status, ten


def case_measurement(row: dict, status: str) -> dict:
    case_id = row["case_id"]
    case_dir = REPO_ROOT / row["case_dir"]
    task_path = case_dir / "output/task_statistics.csv"
    traffic_path = case_dir / "traffic.csv"
    if status != "completed" or not task_path.is_file():
        return {
            "case_id": case_id,
            "execution_status": status,
            "metric": None,
            "metric_unit": "us",
            "metric_source": "task_statistics.csv:max(taskCompletesTime(us))",
            "task_count": None,
            "expected_task_count": len(csv_rows(traffic_path)) if traffic_path.is_file() else None,
            "complete": False,
            "reason": "simulation result unavailable for this case",
        }
    tasks = csv_rows(task_path)
    complete_values = [
        float(task["taskCompletesTime(us)"])
        for task in tasks
        if task.get("taskCompletesTime(us)", "").strip()
    ]
    expected = len(csv_rows(traffic_path)) if traffic_path.is_file() else None
    complete = bool(complete_values) and len(tasks) == expected and len(complete_values) == len(tasks)
    return {
        "case_id": case_id,
        "execution_status": status,
        "metric": max(complete_values) if complete else None,
        "metric_unit": "us",
        "metric_source": "task_statistics.csv:max(taskCompletesTime(us))",
        "task_count": len(tasks),
        "expected_task_count": expected,
        "complete": complete,
        "reason": None if complete else "task rows or completion timestamps incomplete",
    }


def compare_block(topology: str, payload: str, rows: list[dict], statuses: dict[str, str], ten: dict) -> dict:
    block_ten = ten[(topology, payload)]
    ten_values = {algorithm: float(block_ten[algorithm]["total_time_1ns"]) for algorithm in ALGORITHMS}
    measurements = {}
    for row in rows:
        measurements[row["algorithm"]] = case_measurement(row, statuses[row["case_id"]])
    actual_values = {
        algorithm: measurements[algorithm]["metric"]
        for algorithm in ALGORITHMS
        if measurements[algorithm]["complete"]
    }
    comparable_pairs = 0
    matched_pairs = 0
    mismatched_pairs = 0
    pairwise = []
    for left, right in itertools.combinations(ALGORITHMS, 2):
        actual_relation = None
        match = None
        if left in actual_values and right in actual_values:
            actual_relation = relation(actual_values[left], actual_values[right])
            ten_relation = relation(ten_values[left], ten_values[right])
            match = actual_relation == ten_relation
            comparable_pairs += 1
            matched_pairs += int(match)
            mismatched_pairs += int(not match)
        else:
            ten_relation = relation(ten_values[left], ten_values[right])
        pairwise.append({
            "left": left,
            "right": right,
            "ten_relation_1ns": ten_relation,
            "actual_relation": actual_relation,
            "match": match,
        })
    all_complete = len(actual_values) == len(ALGORITHMS)
    if not all_complete:
        status = "inconclusive"
    elif mismatched_pairs:
        status = "mismatched"
    else:
        status = "matched"
    return {
        "block_id": f"{topology}__{payload}",
        "topology": topology,
        "payload_label": payload,
        "payload_bytes": int(rows[0]["payload_bytes"]),
        "status": status,
        "ten_order_1ns": grouped_order(ten_values, ALGORITHMS),
        "ten_tie_groups": tie_groups(ten_values),
        "actual_order": grouped_order(actual_values, list(actual_values)) if all_complete else None,
        "actual_tie_groups": tie_groups(actual_values),
        "actual_metric": "max taskCompletesTime(us)",
        "actual_metric_unit": "us",
        "comparable_pairs": comparable_pairs,
        "matched_pairs": matched_pairs,
        "mismatched_pairs": mismatched_pairs,
        "pairwise": pairwise,
        "cases": measurements,
    }


def write_outputs(rows: list[dict], statuses: dict[str, str], ten: dict) -> list[dict]:
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    blocks: list[dict] = []
    by_block: dict[tuple[str, str], list[dict]] = OrderedDict()
    for row in rows:
        by_block.setdefault((row["topology"], row["payload_label"]), []).append(row)
    for payload in PAYLOAD_ORDER:
        for topology in TOPOLOGY_ORDER:
            blocks.append(compare_block(topology, payload, by_block[(topology, payload)], statuses, ten))

    summary_rows = []
    for block in blocks:
        summary_rows.append({
            "block_id": block["block_id"],
            "topology": block["topology"],
            "payload_label": block["payload_label"],
            "payload_bytes": block["payload_bytes"],
            "status": block["status"],
            "ten_order_1ns": block["ten_order_1ns"],
            "actual_order": block["actual_order"] or "",
            "ten_tie_groups": json.dumps(block["ten_tie_groups"], separators=(",", ":")),
            "actual_tie_groups": json.dumps(block["actual_tie_groups"], separators=(",", ":")),
            "comparable_pairs": block["comparable_pairs"],
            "matched_pairs": block["matched_pairs"],
            "mismatched_pairs": block["mismatched_pairs"],
        })
    with (ANALYSIS_DIR / "ranking_comparison.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary_rows[0]))
        writer.writeheader()
        writer.writerows(summary_rows)
    (ANALYSIS_DIR / "ranking_comparison.json").write_text(json.dumps(blocks, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    for row in rows:
        status = statuses[row["case_id"]]
        measurement = case_measurement(row, status)
        case_analysis = REPO_ROOT / row["case_dir"] / "output/analysis"
        case_analysis.mkdir(parents=True, exist_ok=True)
        (case_analysis / "ranking_metrics.json").write_text(json.dumps(measurement, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    counts = {}
    for block in blocks:
        counts[block["status"]] = counts.get(block["status"], 0) + 1
    report = [
        "# Ranking Comparison Analysis",
        "",
        "- comparison mode: `absolute-sweep`",
        "- TEN metric: 1ns phase-DAG prediction; 0.5ns convergence is recorded in `ten-predictions/ten_block_summary.csv`",
        "- actual metric: `max(taskCompletesTime(us))` from `task_statistics.csv`",
        "- pairwise tie handling: exact equality is a third relation; it is not forced into an arbitrary order",
        f"- block status counts: `{json.dumps(counts, sort_keys=True)}`",
        "",
        "| block | status | TEN order (1ns) | actual order | matched pairs | mismatched pairs |",
        "|---|---|---|---|---:|---:|",
    ]
    for block in blocks:
        report.append(
            f"| `{block['block_id']}` | **{block['status']}** | `{block['ten_order_1ns']}` | "
            f"`{block['actual_order'] or 'unavailable'}` | {block['matched_pairs']}/{block['comparable_pairs']} | "
            f"{block['mismatched_pairs']} |"
        )
    report.extend([
        "",
        "`inconclusive` means at least one matrix case has no complete measured task result; it is not treated as a match or mismatch.",
        "Absolute completion time is reported as evidence for ordering only, not as a claim of TEN absolute-time accuracy.",
    ])
    (ANALYSIS_DIR / "ranking_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    return blocks


def main() -> int:
    rows, statuses, ten = load_inputs()
    blocks = write_outputs(rows, statuses, ten)
    print(json.dumps({
        "case_count": len(rows),
        "completed_cases": sum(status == "completed" for status in statuses.values()),
        "skipped_cases": sum(status == "skipped" for status in statuses.values()),
        "block_status_counts": {status: sum(block["status"] == status for block in blocks) for status in {block["status"] for block in blocks}},
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
