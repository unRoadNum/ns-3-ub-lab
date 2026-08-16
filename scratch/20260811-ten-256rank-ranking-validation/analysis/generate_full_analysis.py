from __future__ import annotations

import csv
import itertools
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
ANALYSIS_ROOT = PACKAGE_ROOT / "analysis"
MATRIX_PATH = PACKAGE_ROOT / "matrix.yaml"
SELECTION_PATH = PACKAGE_ROOT / "execution-selection.yaml"
ALGORITHMS = [
    "ar_fullmesh",
    "ar_ring",
    "ar_nhr",
    "ar_nhr_oneshot",
    "ar_rhd",
]
QUANTA = [1, 10, 100]


def write_csv(path: Path, fields: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def fmt(value: float | int | None) -> str:
    if value is None:
        return ""
    number = float(value)
    if number.is_integer():
        return str(int(number))
    return format(number, ".12g")


def relation(first: float | None, second: float | None) -> str | None:
    if first is None or second is None:
        return None
    if first == second:
        return "tie"
    return "first_faster" if first < second else "second_faster"


def tie_groups(values: dict[str, float | None]) -> list[list[str]]:
    grouped: dict[float, list[str]] = defaultdict(list)
    for algorithm in ALGORITHMS:
        value = values.get(algorithm)
        if value is not None:
            grouped[value].append(algorithm)
    return [grouped[value] for value in sorted(grouped) if len(grouped[value]) > 1]


def ranking(values: dict[str, float | None]) -> str:
    groups: dict[float, list[str]] = defaultdict(list)
    for algorithm in ALGORITHMS:
        value = values.get(algorithm)
        if value is not None:
            groups[value].append(algorithm)
    ordered = []
    for value in sorted(groups):
        ordered.append(" = ".join(groups[value]))
    return " < ".join(ordered)


def tie_text(values: dict[str, float | None]) -> str:
    return " | ".join(" = ".join(group) for group in tie_groups(values))


def load_status(case_id: str) -> dict[str, Any]:
    path = PACKAGE_ROOT / "simulation" / "ub-run-results-mtp8" / case_id / "status.json"
    if not path.is_file():
        return {
            "case_id": case_id,
            "status": "incomplete",
            "return_code": None,
            "ub_run_wallclock_seconds": None,
            "timeout_reason": "status.json missing",
        }
    return json.loads(path.read_text(encoding="utf-8"))


def load_task_metric(case_id: str, status: str) -> tuple[float | None, bool, int]:
    # Prefer the immutable MTP8 snapshot so later MTP1 reruns cannot change
    # the measured ranking or completion-time evidence.
    archive_path = (
        PACKAGE_ROOT
        / "simulation"
        / "mtp8-evidence"
        / "cases"
        / case_id
        / "output"
        / "task_statistics.csv"
    )
    path = archive_path if archive_path.is_file() else (
        PACKAGE_ROOT / "cases" / case_id / "output" / "task_statistics.csv"
    )
    if status != "success" or not path.is_file():
        return None, False, 0
    rows = read_csv(path)
    values: list[float] = []
    for row in rows:
        raw = row.get("taskCompletesTime(us)", "")
        if raw is None or raw == "":
            return None, False, len(rows)
        try:
            values.append(float(raw))
        except ValueError:
            return None, False, len(rows)
    if not values:
        return None, False, 0
    return max(values), True, len(rows)


def load_input_wallclock(case_id: str) -> float | None:
    path = PACKAGE_ROOT / "cases" / case_id / "input_generation_wallclock.json"
    if not path.is_file():
        return None
    try:
        return float(json.loads(path.read_text(encoding="utf-8"))["elapsed_seconds"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None


def trace_inventory(case_id: str) -> dict[str, Any]:
    archive_case = PACKAGE_ROOT / "simulation" / "mtp8-evidence" / "cases" / case_id
    archive_runlog = (
        archive_case / "runlog"
    )
    archive_output = (
        archive_case / "output"
    )
    if archive_case.is_dir():
        # The MTP8 archive is authoritative. An absent archive runlog means
        # TaskTrace was intentionally not retained; never fall back to a
        # later run's shared case directory.
        runlog = archive_runlog
        output = archive_output
    else:
        runlog = PACKAGE_ROOT / "cases" / case_id / "runlog"
        output = PACKAGE_ROOT / "cases" / case_id / "output"
    files = [item for item in runlog.iterdir() if item.is_file()] if runlog.is_dir() else []
    task_files = [item for item in files if item.name.startswith("TaskTrace_")]
    other_files = [item for item in files if item not in task_files]
    task_present = any(item.stat().st_size > 0 for item in task_files)
    other_present = bool(other_files)
    return {
        "TaskTrace_present": str(task_present).lower(),
        "task_statistics_present": str(
            (output / "task_statistics.csv").is_file()
        ).lower(),
        "throughput_present": str(
            (output / "throughput.csv").is_file()
        ).lower(),
        "other_trace_present": str(other_present).lower(),
        "temporary_trace_cleaned": str(not other_present).lower(),
        "cleanup_status": "artifact-cleanup-failed" if other_present else "clean",
        "tasktrace_file_count": len(task_files),
        "other_file_names": ";".join(sorted(item.name for item in other_files)),
    }


def load_ten() -> dict[int, dict[str, dict[str, Any]]]:
    result: dict[int, dict[str, dict[str, Any]]] = {}
    for quantum in QUANTA:
        rows = read_csv(PACKAGE_ROOT / f"ten_predictions_{quantum}ns.csv")
        result[quantum] = {}
        for row in rows:
            result[quantum][row["case_id"]] = row
    return result


def load_selection() -> tuple[set[str], set[str]]:
    if not SELECTION_PATH.is_file():
        return set(), set()
    data = yaml.safe_load(SELECTION_PATH.read_text(encoding="utf-8")) or {}
    return set(data.get("run_case_ids", [])), set(data.get("skip_case_ids", []))


def pairwise_for_values(
    values_a: dict[str, float | None], values_b: dict[str, float | None]
) -> list[dict[str, Any]]:
    rows = []
    for algorithm_a, algorithm_b in itertools.combinations(ALGORITHMS, 2):
        first = values_a.get(algorithm_a)
        second = values_a.get(algorithm_b)
        ub_first = values_b.get(algorithm_a)
        ub_second = values_b.get(algorithm_b)
        ten_relation = relation(first, second)
        ub_relation = relation(ub_first, ub_second)
        comparable = ten_relation is not None and ub_relation is not None
        rows.append(
            {
                "algorithm_a": algorithm_a,
                "algorithm_b": algorithm_b,
                "ten_relation": ten_relation or "",
                "ub_relation": ub_relation or "",
                "comparable": str(comparable).lower(),
                "agreement": (
                    str(ten_relation == ub_relation).lower() if comparable else ""
                ),
            }
        )
    return rows


def main() -> None:
    matrix = yaml.safe_load(MATRIX_PATH.read_text(encoding="utf-8"))
    matrix_rows = sorted(matrix["cases"], key=lambda row: int(row["matrix_order"]))
    ten = load_ten()
    run_ids, skip_ids = load_selection()
    case_info: dict[str, dict[str, Any]] = {}
    case_status_rows = []
    failure_rows = []
    trace_rows = []
    wallclock_rows = []

    for matrix_row in matrix_rows:
        case_id = str(matrix_row["case_id"])
        status_record = load_status(case_id)
        original_status = str(status_record.get("status", "incomplete"))
        if case_id in skip_ids:
            effective_status = "skipped"
        elif original_status == "success":
            effective_status = "success"
        else:
            effective_status = original_status
        metric, metric_available, task_count = load_task_metric(case_id, original_status)
        if effective_status == "success" and not metric_available:
            effective_status = "incomplete"
        ten_records = {q: ten[q].get(case_id, {}) for q in QUANTA}
        ten_values = {
            q: (
                float(ten_records[q]["ten_predicted_completion_time_ns"])
                if ten_records[q].get("status") == "success"
                and ten_records[q].get("ten_predicted_completion_time_ns") not in (None, "")
                else None
            )
            for q in QUANTA
        }
        input_wc = load_input_wallclock(case_id)
        trace = trace_inventory(case_id)
        info = {
            "matrix_order": int(matrix_row["matrix_order"]),
            "case_id": case_id,
            "block_id": str(matrix_row["block_id"]),
            "topology": str(matrix_row["topology"]),
            "algorithm": str(matrix_row["algorithm"]),
            "payload_label": str(matrix_row["payload_label"]),
            "payload_bytes": int(matrix_row["payload_bytes"]),
            "status": effective_status,
            "original_status": original_status,
            "return_code": status_record.get("return_code"),
            "timeout_reason": status_record.get("timeout_reason", ""),
            "ub_wallclock": status_record.get("ub_run_wallclock_seconds"),
            "ub_metric": metric,
            "metric_available": metric_available,
            "task_count": task_count,
            "input_wallclock": input_wc,
            "ten_values": ten_values,
            "ten_records": ten_records,
            "trace": trace,
            "start_time": status_record.get("start_time", ""),
            "end_time": status_record.get("end_time", ""),
        }
        case_info[case_id] = info

        case_status_rows.append(
            {
                "matrix_order": info["matrix_order"],
                "case_id": case_id,
                "block_id": info["block_id"],
                "topology": info["topology"],
                "algorithm": info["algorithm"],
                "payload_label": info["payload_label"],
                "payload_bytes": info["payload_bytes"],
                "status": info["status"],
                "original_status": info["original_status"],
                "return_code": info["return_code"],
                "ub_completion_time_us": fmt(info["ub_metric"]),
                "completion_metric_available": str(info["metric_available"]).lower(),
                "task_count": info["task_count"],
                "ten_1ns_status": info["ten_records"][1].get("status", "missing"),
                "ten_10ns_status": info["ten_records"][10].get("status", "missing"),
                "ten_100ns_status": info["ten_records"][100].get("status", "missing"),
                "timeout_reason": info["timeout_reason"],
            }
        )
        failure_rows.append(
            {
                "matrix_order": info["matrix_order"],
                "case_id": case_id,
                "block_id": info["block_id"],
                "topology": info["topology"],
                "algorithm": info["algorithm"],
                "payload_label": info["payload_label"],
                "status": info["status"],
                "original_status": info["original_status"],
                "classification": "none" if info["status"] == "success" else f"{info['status']}/inconclusive",
                "return_code": info["return_code"],
                "timeout_reason": info["timeout_reason"],
                "ub_run_wallclock_seconds": info["ub_wallclock"],
                "completion_metric_available": str(info["metric_available"]).lower(),
                "evidence_path": str(
                    (PACKAGE_ROOT / "simulation" / "ub-run-results-mtp8" / case_id).relative_to(PACKAGE_ROOT)
                ).replace("\\", "/"),
            }
        )
        trace_rows.append(
            {
                "case_id": case_id,
                **trace,
            }
        )
        wallclock = {}
        for q in QUANTA:
            record = info["ten_records"][q]
            wallclock[f"ten_{q}ns_wallclock_seconds"] = record.get("ten_wallclock_seconds", "")
            wallclock[f"ten_{q}ns_status"] = record.get("status", "missing")
        wallclock_rows.append(
            {
                "matrix_order": info["matrix_order"],
                "case_id": case_id,
                "ten_1ns_wallclock_seconds": wallclock["ten_1ns_wallclock_seconds"],
                "ten_10ns_wallclock_seconds": wallclock["ten_10ns_wallclock_seconds"],
                "ten_100ns_wallclock_seconds": wallclock["ten_100ns_wallclock_seconds"],
                "ub_wallclock_seconds": info["ub_wallclock"] if info["status"] == "success" else "",
                "input_generation_wallclock_seconds": info["input_wallclock"] or "",
                "build_wallclock_seconds": "",
                "build_wallclock_status": "not_recorded_excluded",
                "start_time": info["start_time"],
                "end_time": info["end_time"],
                "return_code": info["return_code"],
                "status": info["status"],
                "ten_1ns_status": wallclock["ten_1ns_status"],
                "ten_10ns_status": wallclock["ten_10ns_status"],
                "ten_100ns_status": wallclock["ten_100ns_status"],
            }
        )

    blocks: list[str] = []
    for row in matrix_rows:
        block_id = str(row["block_id"])
        if block_id not in blocks:
            blocks.append(block_id)

    ranking_rows = []
    stability_rows = []
    pairwise_rows = []
    strict_rows = []
    mismatch_rows: list[dict[str, Any]] = []
    inconclusive_rows: list[dict[str, Any]] = []
    tie_inventory: list[str] = []
    aggregate = {
        q: {"comparable": 0, "matched": 0} for q in QUANTA
    }

    for block_id in blocks:
        block_cases = [case_info[row["case_id"]] for row in matrix_rows if str(row["block_id"]) == block_id]
        representative = block_cases[0]
        ten_values = {
            q: {
                algorithm: next(
                    (
                        info["ten_values"][q]
                        for info in block_cases
                        if info["algorithm"] == algorithm
                    ),
                    None,
                )
                for algorithm in ALGORITHMS
            }
            for q in QUANTA
        }
        ub_values = {
            algorithm: next(
                (info["ub_metric"] for info in block_cases if info["algorithm"] == algorithm and info["metric_available"]),
                None,
            )
            for algorithm in ALGORITHMS
        }
        ub_case_statuses = ";".join(f"{info['algorithm']}={info['status']}" for info in block_cases)
        block_ub_complete = all(value is not None for value in ub_values.values())

        stability: dict[str, Any] = {}
        for left, right, label in [(1, 10, "1ns_10ns"), (1, 100, "1ns_100ns")]:
            pairs = [
                (relation(ten_values[left].get(a), ten_values[left].get(b)), relation(ten_values[right].get(a), ten_values[right].get(b)))
                for a, b in itertools.combinations(ALGORITHMS, 2)
            ]
            matched = sum(a == b for a, b in pairs if a is not None and b is not None)
            comparable = sum(a is not None and b is not None for a, b in pairs)
            stability[label] = {
                "comparable": comparable,
                "matched": matched,
                "accuracy": fmt(matched / comparable if comparable else None),
                "stable": str(comparable == 10 and matched == comparable).lower(),
            }
        all_three = []
        for a, b in itertools.combinations(ALGORITHMS, 2):
            values = [relation(ten_values[q].get(a), ten_values[q].get(b)) for q in QUANTA]
            all_three.append(values)
        all_three_matched = sum(len(set(values)) == 1 for values in all_three if all(value is not None for value in values))
        all_three_comparable = sum(all(value is not None for value in values) for values in all_three)

        pair_metrics = {}
        for q in QUANTA:
            rows = pairwise_for_values(ten_values[q], ub_values)
            for pair in rows:
                comparable = pair["comparable"] == "true"
                if comparable:
                    aggregate[q]["comparable"] += 1
                    if pair["agreement"] == "true":
                        aggregate[q]["matched"] += 1
                row = {
                    "block_id": block_id,
                    "topology": representative["topology"],
                    "payload_label": representative["payload_label"],
                    "payload_bytes": representative["payload_bytes"],
                    "time_quantum_ns": q,
                    "comparison": f"TEN_{q}ns_vs_UB",
                    **pair,
                    "ub_block_status": "complete" if block_ub_complete else "incomplete",
                    "status": "matched" if comparable and pair["agreement"] == "true" else "mismatched" if comparable else "inconclusive",
                }
                pairwise_rows.append(row)
                if row["status"] == "mismatched":
                    mismatch_rows.append(row)
                elif row["status"] == "inconclusive":
                    inconclusive_rows.append(row)
            comparable = sum(r["comparable"] == "true" for r in rows)
            matched = sum(r["agreement"] == "true" for r in rows)
            pair_metrics[q] = {
                "comparable": comparable,
                "matched": matched,
                "accuracy": fmt(matched / comparable if comparable else None),
            }

        rank_strings = {}
        tie_strings = {}
        for q in QUANTA:
            rank_strings[q] = ranking(ten_values[q])
            tie_strings[q] = tie_text(ten_values[q])
            if tie_strings[q]:
                tie_inventory.append(f"{block_id} TEN {q}ns: {tie_strings[q]}")
        ub_rank = ranking(ub_values)
        ub_ties = tie_text(ub_values)
        if ub_ties:
            tie_inventory.append(f"{block_id} UB: {ub_ties}")
        if not block_ub_complete:
            ub_rank = ""
            ub_ties = ""

        ranking_row = {
            "block_id": block_id,
            "topology": representative["topology"],
            "payload_label": representative["payload_label"],
            "payload_bytes": representative["payload_bytes"],
            "ten_1ns_ranking": rank_strings[1],
            "ten_1ns_tie_groups": tie_strings[1],
            "ten_10ns_ranking": rank_strings[10],
            "ten_10ns_tie_groups": tie_strings[10],
            "ten_100ns_ranking": rank_strings[100],
            "ten_100ns_tie_groups": tie_strings[100],
            "ub_status": "complete" if block_ub_complete else "incomplete",
            "ub_case_statuses": ub_case_statuses,
            "ub_measured_case_count": sum(value is not None for value in ub_values.values()),
            "ub_measured_ranking": ub_rank,
            "ub_tie_groups": ub_ties,
            "ten_1ns_comparable_pair_count": pair_metrics[1]["comparable"],
            "ten_1ns_matched_pair_count": pair_metrics[1]["matched"],
            "ten_1ns_pairwise_accuracy": pair_metrics[1]["accuracy"],
            "ten_10ns_comparable_pair_count": pair_metrics[10]["comparable"],
            "ten_10ns_matched_pair_count": pair_metrics[10]["matched"],
            "ten_10ns_pairwise_accuracy": pair_metrics[10]["accuracy"],
            "ten_100ns_comparable_pair_count": pair_metrics[100]["comparable"],
            "ten_100ns_matched_pair_count": pair_metrics[100]["matched"],
            "ten_100ns_pairwise_accuracy": pair_metrics[100]["accuracy"],
            "ten_1ns_10ns_stable": stability["1ns_10ns"]["stable"],
            "ten_1ns_100ns_stable": stability["1ns_100ns"]["stable"],
            "ten_all_three_stable": str(all_three_comparable == 10 and all_three_matched == 10).lower(),
            "potential_tie_groups": " | ".join(filter(None, [tie_strings[1], tie_strings[10], tie_strings[100], ub_ties])),
        }
        ranking_rows.append(ranking_row)
        strict_rows.append(
            {
                "block_id": block_id,
                "topology": representative["topology"],
                "payload_label": representative["payload_label"],
                "payload_bytes": representative["payload_bytes"],
                "view": "strict_measured",
                "ub_status": ranking_row["ub_status"],
                "ub_case_statuses": ub_case_statuses,
                "ub_measured_case_count": ranking_row["ub_measured_case_count"],
                "ub_measured_ranking": ub_rank,
                "ten_1ns_ranking": rank_strings[1],
                "ten_10ns_ranking": rank_strings[10],
                "ten_100ns_ranking": rank_strings[100],
                "ten_1ns_pairwise_accuracy": pair_metrics[1]["accuracy"],
                "ten_10ns_pairwise_accuracy": pair_metrics[10]["accuracy"],
                "ten_100ns_pairwise_accuracy": pair_metrics[100]["accuracy"],
                "comparison_status": "measured" if block_ub_complete else "inconclusive",
            }
        )
        stability_rows.append(
            {
                "block_id": block_id,
                "topology": representative["topology"],
                "payload_label": representative["payload_label"],
                "payload_bytes": representative["payload_bytes"],
                "ten_1ns_ranking": rank_strings[1],
                "ten_10ns_ranking": rank_strings[10],
                "ten_100ns_ranking": rank_strings[100],
                "ten_1ns_tie_groups": tie_strings[1],
                "ten_10ns_tie_groups": tie_strings[10],
                "ten_100ns_tie_groups": tie_strings[100],
                "pair_count": 10,
                "one_ns_vs_ten_ns_comparable_pair_count": stability["1ns_10ns"]["comparable"],
                "one_ns_vs_ten_ns_matched_pair_count": stability["1ns_10ns"]["matched"],
                "one_ns_vs_ten_ns_pairwise_accuracy": stability["1ns_10ns"]["accuracy"],
                "one_ns_vs_ten_ns_stable": stability["1ns_10ns"]["stable"],
                "one_ns_vs_hundred_ns_comparable_pair_count": stability["1ns_100ns"]["comparable"],
                "one_ns_vs_hundred_ns_matched_pair_count": stability["1ns_100ns"]["matched"],
                "one_ns_vs_hundred_ns_pairwise_accuracy": stability["1ns_100ns"]["accuracy"],
                "one_ns_vs_hundred_ns_stable": stability["1ns_100ns"]["stable"],
                "all_three_comparable_pair_count": all_three_comparable,
                "all_three_matched_pair_count": all_three_matched,
                "all_three_pairwise_accuracy": fmt(all_three_matched / all_three_comparable if all_three_comparable else None),
                "all_three_stable": str(all_three_comparable == 10 and all_three_matched == 10).lower(),
            }
        )

    write_csv(
        ANALYSIS_ROOT / "ranking_comparison.csv",
        list(ranking_rows[0].keys()),
        ranking_rows,
    )
    write_csv(ANALYSIS_ROOT / "ten_vs_ub_pairwise.csv", list(pairwise_rows[0].keys()), pairwise_rows)
    write_csv(ANALYSIS_ROOT / "ten_stability.csv", list(stability_rows[0].keys()), stability_rows)
    write_csv(ANALYSIS_ROOT / "strict_measured_view.csv", list(strict_rows[0].keys()), strict_rows)
    write_csv(
        ANALYSIS_ROOT / "case_status.csv",
        list(case_status_rows[0].keys()),
        case_status_rows,
    )
    write_csv(
        ANALYSIS_ROOT / "failure_inventory.csv",
        list(failure_rows[0].keys()),
        failure_rows,
    )
    write_csv(
        ANALYSIS_ROOT / "trace_inventory.csv",
        list(trace_rows[0].keys()),
        trace_rows,
    )
    write_csv(
        ANALYSIS_ROOT / "wallclock_comparison.csv",
        list(wallclock_rows[0].keys()),
        wallclock_rows,
    )

    measured_blocks = sum(row["ub_status"] == "complete" for row in ranking_rows)
    total_cases = len(matrix_rows)
    ten_counts = {q: len(ten[q]) for q in QUANTA}
    status_counts: dict[str, int] = defaultdict(int)
    for info in case_info.values():
        status_counts[info["status"]] += 1
    summary_lines = [
        "# 256-Rank TEN vs UB Ranking Analysis",
        "",
        "This is an absolute-sweep comparison at the topology x payload block level. The target is relative algorithm ordering, not absolute completion-time accuracy.",
        "",
        "## Scope and Status",
        "",
        f"- UB matrix cases: {total_cases} (required: 100)",
        f"- TEN prediction records: {sum(ten_counts.values())} (required: 300; 100 cases x 1ns, 10ns, 100ns)",
        f"- topology x payload blocks: {len(blocks)}",
        f"- blocks with all five measurable UB algorithms: {measured_blocks}/{len(blocks)}",
        f"- case status counts: {dict(sorted(status_counts.items()))}",
        "- TEN 1ns is the primary result; TEN 10ns and 100ns are sensitivity results.",
        "",
        "## Pairwise Agreement",
        "",
        "The denominator is the number of comparable algorithm pairs. A pair is comparable only when both UB cases have a measured completion metric. Exact equal times are ties; no tie is broken.",
        "",
    ]
    for q in QUANTA:
        comparable = aggregate[q]["comparable"]
        matched = aggregate[q]["matched"]
        accuracy = matched / comparable if comparable else None
        summary_lines.append(f"- TEN {q}ns vs UB: {matched}/{comparable} matched pairs ({fmt(accuracy * 100 if accuracy is not None else None)}%).")
    summary_lines += [
        "",
        "## TEN Stability",
        "",
        f"- 1ns vs 10ns stable blocks: {sum(row['one_ns_vs_ten_ns_stable'] == 'true' for row in stability_rows)}/{len(stability_rows)}.",
        f"- 1ns vs 100ns stable blocks: {sum(row['one_ns_vs_hundred_ns_stable'] == 'true' for row in stability_rows)}/{len(stability_rows)}.",
        f"- all-three stable blocks: {sum(row['all_three_stable'] == 'true' for row in stability_rows)}/{len(stability_rows)}.",
        "",
        "## Mismatches and Incomparable Pairs",
        "",
        f"- non-inconclusive TEN-vs-UB mismatched pair rows: {len(mismatch_rows)}",
        f"- inconclusive pair rows caused by missing UB completion metrics: {len(inconclusive_rows)}",
    ]
    if mismatch_rows:
        summary_lines.append("")
        summary_lines.append("Mismatch inventory:")
        for row in mismatch_rows:
            summary_lines.append(
                f"- {row['block_id']} {row['comparison']} {row['algorithm_a']} vs {row['algorithm_b']}: TEN={row['ten_relation']}, UB={row['ub_relation']}"
            )
    if inconclusive_rows:
        summary_lines.append("")
        summary_lines.append("Incomparable pair inventory:")
        for row in inconclusive_rows:
            summary_lines.append(
                f"- {row['block_id']} {row['comparison']} {row['algorithm_a']} vs {row['algorithm_b']}"
            )
    summary_lines += [
        "",
        "## Tie Policy and Tie Inventory",
        "",
        "Tie policy is exact equality of the measured or modeled completion-time values. Ties are retained as tie groups and are never changed using the UB ranking.",
    ]
    summary_lines.extend(f"- {item}" for item in tie_inventory)
    if not tie_inventory:
        summary_lines.append("- No exact tie groups were observed.")
    non_success = [info for info in case_info.values() if info["status"] != "success"]
    summary_lines += [
        "",
        "## Non-success Case Inventory",
        "",
        f"- failed={status_counts.get('failed', 0)}, skipped={status_counts.get('skipped', 0)}, timeout={status_counts.get('timeout', 0)}, incomplete={status_counts.get('incomplete', 0)}.",
    ]
    if non_success:
        summary_lines.extend(
            f"- {info['case_id']}: status={info['status']}; return_code={info['return_code']}; reason={info['timeout_reason'] or 'not recorded'}"
            for info in sorted(non_success, key=lambda item: item["matrix_order"])
        )
    else:
        summary_lines.append("- none")
    summary_lines += [
        "",
        "## Timing Boundaries",
        "",
        "- TEN wallclock is the per-process prediction command duration from process start through TEN output completion, separately recorded for 1ns, 10ns, and 100ns.",
        "- UB wallclock is the simulator process run duration recorded by the runner; timeout cases have no valid UB wallclock measurement. Trace parsing is outside the one-hour simulation watchdog budget.",
        "- Input generation wallclock is recorded separately and excluded from TEN and UB run wallclock.",
        "- Build wallclock is not recorded in this package; the UB commands used --no-build, so build time is excluded rather than substituted into a case measurement.",
        "- Wallclock is process execution time, not TEN theoretical completion time, UB simulated time, network completion time, or an algorithm-complexity proof.",
        "",
        "## Evidence and Model Boundary",
        "",
        "- Final trace evidence is TaskTrace only. PortTrace, PacketTrace, and other traces are not used as final evidence.",
        "- task_statistics.csv and throughput.csv are retained parsed summaries. throughput.csv is present for the selected contract but has no port rows when PortTrace is disabled.",
        "- TEN does not model ACK, CNP, PFC, CBFC, retransmission, or congestion-control behavior; UB uses FlowControl=CBFC.",
        "- Dragonfly-256 is a custom Dragonfly-like realization with canonical_dragonfly=false; it is not canonical Dragonfly-256.",
        "- Failed, skipped, timeout, and incomplete cases remain visible in case_status.csv and failure_inventory.csv; timeout cases are not turned into slow completion measurements.",
        "- No detailed-trace rerun was used in this analysis; trace_inventory.csv records the final TaskTrace-only cleanup state.",
        "",
        "## Generated Artifacts",
        "",
        "- ranking_comparison.csv / ranking_comparison.md",
        "- ten_vs_ub_pairwise.csv",
        "- ten_stability.csv",
        "- wallclock_comparison.csv",
        "- strict_measured_view.csv",
        "- failure_inventory.csv",
        "- case_status.csv",
        "- trace_inventory.csv",
    ]
    (ANALYSIS_ROOT / "summary.md").write_text("\n".join(summary_lines) + "\n", encoding="utf-8")

    markdown = [
        "# Ranking Comparison",
        "",
        "Strict measured view: UB ranking is shown only when all five UB cases in the block completed and produced a completion metric. Timeout and incomplete cases remain visible with blank UB ranking.",
        "",
        "| block | TEN 1ns | TEN 10ns | TEN 100ns | UB measured | UB status | 1ns vs UB | 10ns vs UB | 100ns vs UB |",
        "|---|---|---|---|---|---|---:|---:|---:|",
    ]
    for row in ranking_rows:
        markdown.append(
            f"| {row['block_id']} | {row['ten_1ns_ranking']} | {row['ten_10ns_ranking']} | {row['ten_100ns_ranking']} | {row['ub_measured_ranking']} | {row['ub_status']} | {row['ten_1ns_matched_pair_count']}/{row['ten_1ns_comparable_pair_count']} ({row['ten_1ns_pairwise_accuracy']}) | {row['ten_10ns_matched_pair_count']}/{row['ten_10ns_comparable_pair_count']} ({row['ten_10ns_pairwise_accuracy']}) | {row['ten_100ns_matched_pair_count']}/{row['ten_100ns_comparable_pair_count']} ({row['ten_100ns_pairwise_accuracy']}) |"
        )
    markdown += [
        "",
        "Tie groups are represented with `=` inside a ranking. Exact equality is the only tie condition; algorithms inside a tie group are displayed in the predeclared algorithm order and are not ranked against one another.",
        "",
        "See `ten_vs_ub_pairwise.csv` for every pair and `strict_measured_view.csv` for the block-level strict view.",
    ]
    (ANALYSIS_ROOT / "ranking_comparison.md").write_text("\n".join(markdown) + "\n", encoding="utf-8")

    print(json.dumps({
        "ub_case_count": total_cases,
        "ten_prediction_counts": ten_counts,
        "status_counts": dict(sorted(status_counts.items())),
        "block_count": len(blocks),
        "measured_blocks": measured_blocks,
        "pairwise": {
            str(q): {
                "comparable": aggregate[q]["comparable"],
                "matched": aggregate[q]["matched"],
                "accuracy": aggregate[q]["matched"] / aggregate[q]["comparable"] if aggregate[q]["comparable"] else None,
            }
            for q in QUANTA
        },
        "mismatch_rows": len(mismatch_rows),
        "inconclusive_rows": len(inconclusive_rows),
    }, indent=2))


if __name__ == "__main__":
    main()
