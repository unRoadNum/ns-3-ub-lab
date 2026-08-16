#!/usr/bin/env python3
"""Compare frozen TEN predictions with MTP=1 UB results and TEN wallclock."""

from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from itertools import combinations
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = ROOT / "analysis"
CASES = ROOT / "cases"
MTP1_ROOT = ROOT / "simulation" / "ub-run-results-mtp1"
MTP8_ROOT = ROOT / "simulation" / "ub-run-results-mtp8"
PAIRWISE_SOURCE = ANALYSIS / "ten_vs_ub_pairwise.csv"
WALLCLOCK_SOURCE = ANALYSIS / "wallclock_comparison.csv"
MATRIX_SOURCE = ROOT / "matrix.yaml"
QUANTA = (1, 10, 100)
ALGORITHMS = (
    "ar_fullmesh",
    "ar_ring",
    "ar_nhr",
    "ar_nhr_oneshot",
    "ar_rhd",
)

PAIRWISE_OUTPUT = ANALYSIS / "ten_vs_mtp1_pairwise.csv"
BLOCK_OUTPUT = ANALYSIS / "thread_accuracy_comparison.csv"
ACCURACY_OUTPUT = ANALYSIS / "thread_accuracy_comparison.md"
WALLCLOCK_OUTPUT = ANALYSIS / "ten_vs_mtp1_wallclock.csv"
WALLCLOCK_SUMMARY = ANALYSIS / "ten_vs_mtp1_wallclock_summary.md"


def number(value: object) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def fmt(value: float | None, digits: int = 6) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def relation(first: float | None, second: float | None) -> str | None:
    if first is None or second is None:
        return None
    if first == second:
        return "tie"
    return "first_faster" if first < second else "second_faster"


def load_statuses(root: Path) -> dict[str, dict]:
    statuses: dict[str, dict] = {}
    for path in root.glob("*/status.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        statuses[record["case_id"]] = record
    return statuses


def completion_from_task_statistics(case_id: str) -> float | None:
    path = CASES / case_id / "output" / "task_statistics.csv"
    if not path.is_file():
        return None
    maximum: float | None = None
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            value = number(row.get("taskCompletesTime(us)"))
            if value is None:
                continue
            maximum = value if maximum is None else max(maximum, value)
    return maximum


def ranking(values: dict[str, float | None]) -> tuple[str, str]:
    grouped: dict[float, list[str]] = defaultdict(list)
    for algorithm in ALGORITHMS:
        value = values.get(algorithm)
        if value is not None:
            grouped[value].append(algorithm)
    parts: list[str] = []
    ties: list[str] = []
    for value in sorted(grouped):
        group = grouped[value]
        parts.append(" = ".join(group))
        if len(group) > 1:
            ties.append(" = ".join(group))
    return " < ".join(parts), " | ".join(ties)


def aggregate(values: list[float]) -> tuple[float | None, float | None, float | None]:
    if not values:
        return None, None, None
    return statistics.mean(values), statistics.median(values), max(values)


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    matrix = yaml.safe_load(MATRIX_SOURCE.read_text(encoding="utf-8"))
    matrix_rows = matrix["cases"]
    statuses = load_statuses(MTP1_ROOT)
    mtp8_statuses = load_statuses(MTP8_ROOT)

    case_to_block: dict[str, str] = {}
    block_cases: dict[str, list[str]] = defaultdict(list)
    for row in matrix_rows:
        case_to_block[row["case_id"]] = row["block_id"]
        block_cases[row["block_id"]].append(row["case_id"])

    completion_by_case = {
        case_id: (
            completion_from_task_statistics(case_id)
            if statuses.get(case_id, {}).get("status") == "success"
            else None
        )
        for case_id in case_to_block
    }
    completion_by_block: dict[str, dict[str, float | None]] = defaultdict(dict)
    for case_id, block_id in case_to_block.items():
        algorithm = case_id.split("__")[1]
        completion_by_block[block_id][algorithm] = completion_by_case[case_id]

    source_rows = list(csv.DictReader(PAIRWISE_SOURCE.open(newline="", encoding="utf-8")))
    pairwise_rows: list[dict] = []
    for source in source_rows:
        block_id = source["block_id"]
        values = completion_by_block[block_id]
        mtp1_relation = relation(values.get(source["algorithm_a"]), values.get(source["algorithm_b"]))
        comparable = mtp1_relation is not None
        pairwise_rows.append(
            {
                **source,
                "mtp1_relation": mtp1_relation or "",
                "mtp1_comparable": str(comparable).lower(),
                "mtp1_agreement": (
                    str(source["ten_relation"] == mtp1_relation).lower()
                    if comparable
                    else ""
                ),
                "mtp1_block_status": (
                    "complete"
                    if all(statuses.get(case_id, {}).get("status") == "success" for case_id in block_cases[block_id])
                    else "incomplete"
                ),
                "mtp1_algorithm_a_completion_time_us": fmt(values.get(source["algorithm_a"])),
                "mtp1_algorithm_b_completion_time_us": fmt(values.get(source["algorithm_b"])),
            }
        )
    write_csv(PAIRWISE_OUTPUT, pairwise_rows)

    block_rows: list[dict] = []
    block_order = list(dict.fromkeys(row["block_id"] for row in matrix_rows))
    for block_id in block_order:
        block_source = [row for row in pairwise_rows if row["block_id"] == block_id]
        topology = block_source[0]["topology"]
        payload = block_source[0]["payload_label"]
        values = completion_by_block[block_id]
        mtp1_ranking, mtp1_ties = ranking(values)
        block_status = block_source[0]["mtp1_block_status"]
        for quantum in QUANTA:
            quantum_rows = [row for row in block_source if int(row["time_quantum_ns"]) == quantum]
            comparable8 = [row for row in quantum_rows if row["comparable"] == "true"]
            comparable1 = [row for row in quantum_rows if row["mtp1_comparable"] == "true"]
            matched8 = [row for row in comparable8 if row["agreement"] == "true"]
            matched1 = [row for row in comparable1 if row["mtp1_agreement"] == "true"]
            block_rows.append(
                {
                    "block_id": block_id,
                    "topology": topology,
                    "payload_label": payload,
                    "time_quantum_ns": quantum,
                    "mtp1_block_status": block_status,
                    "mtp1_measured_case_count": sum(value is not None for value in values.values()),
                    "mtp1_measured_ranking": mtp1_ranking,
                    "mtp1_tie_groups": mtp1_ties,
                    "mtp8_comparable_pair_count": len(comparable8),
                    "mtp8_matched_pair_count": len(matched8),
                    "mtp8_pairwise_accuracy": fmt(len(matched8) / len(comparable8) if comparable8 else None),
                    "mtp1_comparable_pair_count": len(comparable1),
                    "mtp1_matched_pair_count": len(matched1),
                    "mtp1_pairwise_accuracy": fmt(len(matched1) / len(comparable1) if comparable1 else None),
                    "mtp1_minus_mtp8_matched_pair_count": len(matched1) - len(matched8),
                }
            )
    write_csv(BLOCK_OUTPUT, block_rows)

    accuracy_lines = [
        "# TEN Accuracy Under MTP=1 and MTP=8 UB",
        "",
        "TEN predictions are the frozen prediction artifacts; only the UB observation profile changes.",
        "MTP=8 is the archived primary UB run (`mtp_threads=8`, `dependency_visibility_delay=10ns`).",
        "MTP=1 is the single-thread rerun (`mtp_threads=1`, `dependency_visibility_delay=0ns`).",
        "Because the dependency-visibility setting differs, this is a profile comparison, not a pure thread-count causal test.",
        "",
        "## Coverage",
        "",
        f"- Matrix cases: `{len(matrix_rows)}`",
        f"- Blocks: `{len(block_cases)}`",
        f"- MTP=8 successful cases: `{sum(mtp8_statuses.get(case_id, {}).get('status') == 'success' for case_id in case_to_block)}`",
        f"- MTP=1 successful cases: `{sum(statuses.get(case_id, {}).get('status') == 'success' for case_id in case_to_block)}`",
        "- Both profiles have the same four timeout case IDs; those cases remain visible and contribute no completion metric.",
        "",
        "## Strict Pairwise Accuracy",
        "",
        "A pair is comparable only when both UB cases in that block have a measured completion time. Exact equal times remain ties.",
        "",
        "| TEN quantum | MTP=8 matched/comparable | MTP=8 accuracy | MTP=1 matched/comparable | MTP=1 accuracy | accuracy delta (pp) |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for quantum in QUANTA:
        quantum_rows = [row for row in pairwise_rows if int(row["time_quantum_ns"]) == quantum]
        c8 = [row for row in quantum_rows if row["comparable"] == "true"]
        c1 = [row for row in quantum_rows if row["mtp1_comparable"] == "true"]
        m8 = [row for row in c8 if row["agreement"] == "true"]
        m1 = [row for row in c1 if row["mtp1_agreement"] == "true"]
        a8 = len(m8) / len(c8) if c8 else None
        a1 = len(m1) / len(c1) if c1 else None
        delta = (a1 - a8) * 100 if a1 is not None and a8 is not None else None
        accuracy_lines.append(
            f"| {quantum}ns | {len(m8)}/{len(c8)} | {fmt(a8, 4)} | {len(m1)}/{len(c1)} | {fmt(a1, 4)} | {fmt(delta, 2)} |"
        )
    accuracy_lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "- The denominator is pairwise comparable count, not 200 or 300 prediction rows.",
            "- The same frozen TEN relation is compared with each UB profile; no TEN parameter or tie policy is changed.",
            "- A difference between MTP=1 and MTP=8 accuracy can arise from the runtime profile, scheduling, trace-observed completion, or the different dependency visibility delay; it is not evidence that MTP changes TEN itself.",
            "- Timeout blocks are incomplete. Their completed algorithms can still form comparable pairs, but no ranking involving a missing algorithm is invented.",
            "",
            "The per-block/per-quantum records are in `analysis/thread_accuracy_comparison.csv`; the pair-level audit is in `analysis/ten_vs_mtp1_pairwise.csv`.",
        ]
    )
    ACCURACY_OUTPUT.write_text("\n".join(accuracy_lines) + "\n", encoding="utf-8")

    wallclock_source = {
        row["case_id"]: row
        for row in csv.DictReader(WALLCLOCK_SOURCE.open(newline="", encoding="utf-8"))
    }
    wallclock_rows: list[dict] = []
    for index, matrix_row in enumerate(matrix_rows, start=1):
        case_id = matrix_row["case_id"]
        source = wallclock_source.get(case_id, {})
        status = statuses.get(case_id, {})
        mtp1_ub = number(status.get("ub_run_wallclock_seconds"))
        output = {
            "matrix_order": index,
            "case_id": case_id,
            "topology": matrix_row.get("topology", case_id.split("__")[0]),
            "payload_label": matrix_row.get("payload_label", case_id.split("__")[-1]),
            "mtp1_status": status.get("status", "missing"),
            "mtp1_ub_run_wallclock_seconds": fmt(mtp1_ub),
        }
        for quantum, field in ((1, "ten_1ns_wallclock_seconds"), (10, "ten_10ns_wallclock_seconds"), (100, "ten_100ns_wallclock_seconds")):
            ten_value = number(source.get(field))
            output[f"ten_{quantum}ns_wallclock_seconds"] = fmt(ten_value)
            output[f"ten_{quantum}ns_minus_mtp1_ub_seconds"] = fmt(ten_value - mtp1_ub if ten_value is not None and mtp1_ub is not None else None)
            output[f"mtp1_ub_div_ten_{quantum}ns_wallclock"] = fmt(mtp1_ub / ten_value if ten_value not in (None, 0) and mtp1_ub is not None else None)
            output[f"ten_{quantum}ns_paired"] = str(ten_value is not None and mtp1_ub is not None).lower()
        wallclock_rows.append(output)
    write_csv(WALLCLOCK_OUTPUT, wallclock_rows)

    wall_lines = [
        "# TEN Wallclock vs Single-Thread UB",
        "",
        "TEN wallclock is the elapsed time of the TEN prediction process for one case and quantum.",
        "UB wallclock is `ub_run_wallclock_seconds`, the elapsed UB simulation run reported by the UB program; it excludes build and input generation.",
        "The UB comparison uses the MTP=1 profile (`mtp_threads=1`, `dependency_visibility_delay=0ns`).",
        "",
        "## Paired Results",
        "",
        "Only cases with a successful TEN prediction and successful MTP=1 UB run are included in the numeric summaries. The four MTP=1 timeout cases remain in the CSV with blank UB wallclock.",
        "",
        "| quantum | paired cases | TEN mean (s) | TEN median (s) | UB mean (s) | UB median (s) | UB/TEN median | UB/TEN mean |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for quantum in QUANTA:
        ten_col = f"ten_{quantum}ns_wallclock_seconds"
        values = [row for row in wallclock_rows if row[f"ten_{quantum}ns_paired"] == "true"]
        ten_values = [float(row[ten_col]) for row in values]
        ub_values = [float(row["mtp1_ub_run_wallclock_seconds"]) for row in values]
        ratios = [float(row[f"mtp1_ub_div_ten_{quantum}ns_wallclock"]) for row in values]
        ten_mean, ten_median, _ = aggregate(ten_values)
        ub_mean, ub_median, _ = aggregate(ub_values)
        ratio_mean, ratio_median, _ = aggregate(ratios)
        wall_lines.append(
            f"| {quantum}ns | {len(values)} | {fmt(ten_mean)} | {fmt(ten_median)} | {fmt(ub_mean)} | {fmt(ub_median)} | {fmt(ratio_median)}x | {fmt(ratio_mean)}x |"
        )
    wall_lines.extend(
        [
            "",
            "## Interpretation",
            "",
            "- The ratios describe process elapsed time, not simulated network completion time.",
            "- TEN quantum changes can alter model work and therefore TEN process wallclock; they do not turn the value into a predicted network completion time.",
            "- The MTP=1 and MTP=8 runs used different dependency-visibility settings, so this comparison should be reported as two runtime profiles rather than a pure thread-only speedup claim.",
            "",
            "The case-level values are in `analysis/ten_vs_mtp1_wallclock.csv`.",
        ]
    )
    WALLCLOCK_SUMMARY.write_text("\n".join(wall_lines) + "\n", encoding="utf-8")

    print(f"wrote {PAIRWISE_OUTPUT} ({len(pairwise_rows)} rows)")
    print(f"wrote {BLOCK_OUTPUT} ({len(block_rows)} rows)")
    print(f"wrote {WALLCLOCK_OUTPUT} ({len(wallclock_rows)} rows)")


if __name__ == "__main__":
    main()
