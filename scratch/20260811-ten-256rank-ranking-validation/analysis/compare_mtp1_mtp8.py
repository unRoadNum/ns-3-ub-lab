#!/usr/bin/env python3
"""Compare single-thread and MTP=8 UB wallclock and simulated completion time."""

from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = ROOT / "analysis"
MTP8_ROOT = ROOT / "simulation" / "ub-run-results-mtp8"
MTP1_ROOT = ROOT / "simulation" / "ub-run-results-mtp1"
MTP8_METRICS = ROOT / "simulation" / "mtp8-evidence" / "case_completion_metrics.csv"
MTP1_CASES = ROOT / "cases"
OUTPUT_CSV = ANALYSIS / "mtp1_vs_mtp8_case_comparison.csv"
OUTPUT_MD = ANALYSIS / "mtp1_vs_mtp8_summary.md"


def number(value: object) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def completion_from_task_statistics(case_id: str) -> float | None:
    path = MTP1_CASES / case_id / "output" / "task_statistics.csv"
    if not path.exists():
        return None
    maximum = None
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            value = number(row.get("taskCompletesTime(us)"))
            if value is not None and (maximum is None or value > maximum):
                maximum = value
    return maximum


def load_statuses(root: Path) -> dict[str, dict]:
    statuses = {}
    for path in root.glob("*/status.json"):
        record = load_json(path)
        statuses[record["case_id"]] = record
    return statuses


def fmt(value: float | None, digits: int = 6) -> str:
    return "" if value is None else f"{value:.{digits}f}"


def aggregate(values: list[float]) -> tuple[float | None, float | None, float | None]:
    if not values:
        return None, None, None
    return statistics.mean(values), statistics.median(values), max(values)


def main() -> None:
    matrix = yaml.safe_load((ROOT / "matrix.yaml").read_text(encoding="utf-8"))
    matrix_rows = matrix["cases"]
    mtp8_statuses = load_statuses(MTP8_ROOT)
    mtp1_statuses = load_statuses(MTP1_ROOT)

    mtp8_metrics = {
        row["case_id"]: row
        for row in csv.DictReader(MTP8_METRICS.open(newline="", encoding="utf-8-sig"))
    }

    rows = []
    for order, matrix_row in enumerate(matrix_rows, start=1):
        case_id = matrix_row["case_id"]
        topology, algorithm, payload = case_id.split("__")
        mtp8 = mtp8_statuses.get(case_id, {})
        mtp1 = mtp1_statuses.get(case_id, {})
        metric8 = mtp8_metrics.get(case_id, {})
        mtp8_completion = number(metric8.get("ub_simulation_completion_time_us"))
        mtp1_completion = (
            completion_from_task_statistics(case_id)
            if mtp1.get("status") == "success"
            else None
        )
        mtp8_wallclock = number(mtp8.get("ub_run_wallclock_seconds"))
        mtp1_wallclock = number(mtp1.get("ub_run_wallclock_seconds"))
        mtp8_total = number(mtp8.get("case_total_wallclock_seconds"))
        mtp1_total = number(mtp1.get("case_total_wallclock_seconds"))
        both_success = mtp8.get("status") == "success" and mtp1.get("status") == "success"
        wallclock_delta = (
            mtp1_wallclock - mtp8_wallclock
            if mtp1_wallclock is not None and mtp8_wallclock is not None
            else None
        )
        wallclock_ratio = (
            mtp1_wallclock / mtp8_wallclock
            if mtp1_wallclock is not None and mtp8_wallclock not in (None, 0)
            else None
        )
        total_delta = (
            mtp1_total - mtp8_total
            if mtp1_total is not None and mtp8_total is not None
            else None
        )
        simulation_delta = (
            mtp1_completion - mtp8_completion
            if mtp1_completion is not None and mtp8_completion is not None
            else None
        )
        simulation_ratio = (
            mtp1_completion / mtp8_completion
            if mtp1_completion is not None and mtp8_completion not in (None, 0)
            else None
        )
        rows.append(
            {
                "matrix_order": order,
                "case_id": case_id,
                "topology": topology,
                "algorithm": algorithm,
                "payload": payload,
                "mtp8_status": mtp8.get("status", "missing"),
                "mtp1_status": mtp1.get("status", "missing"),
                "mtp8_dependency_visibility_delay": metric8.get(
                    "dependency_visibility_delay", "10ns"
                ),
                "mtp1_dependency_visibility_delay": mtp1.get(
                    "dependency_visibility_delay", "0ns"
                ),
                "mtp8_ub_run_wallclock_seconds": fmt(mtp8_wallclock),
                "mtp1_ub_run_wallclock_seconds": fmt(mtp1_wallclock),
                "mtp1_minus_mtp8_ub_run_wallclock_seconds": fmt(wallclock_delta),
                "mtp1_div_mtp8_ub_run_wallclock": fmt(wallclock_ratio),
                "mtp8_case_total_wallclock_seconds": fmt(mtp8_total),
                "mtp1_case_total_wallclock_seconds": fmt(mtp1_total),
                "mtp1_minus_mtp8_case_total_wallclock_seconds": fmt(total_delta),
                "mtp8_simulation_completion_time_us": fmt(mtp8_completion),
                "mtp1_simulation_completion_time_us": fmt(mtp1_completion),
                "mtp1_minus_mtp8_simulation_completion_time_us": fmt(simulation_delta),
                "mtp1_div_mtp8_simulation_completion_time": fmt(simulation_ratio),
                "paired_success": str(both_success).lower(),
                "simulation_time_evidence": (
                    "both task_statistics/archived metric"
                    if mtp1_completion is not None and mtp8_completion is not None
                    else "not comparable"
                ),
            }
        )

    fieldnames = list(rows[0].keys())
    with OUTPUT_CSV.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    paired = [row for row in rows if row["paired_success"] == "true"]
    timeout_both = [
        row
        for row in rows
        if row["mtp8_status"] == "timeout" and row["mtp1_status"] == "timeout"
    ]

    def floats(column: str, subset: list[dict] = paired) -> list[float]:
        return [float(row[column]) for row in subset if row[column] != ""]

    wall_values = floats("mtp1_minus_mtp8_ub_run_wallclock_seconds")
    wall_ratio_values = floats("mtp1_div_mtp8_ub_run_wallclock")
    sim_values = floats("mtp1_minus_mtp8_simulation_completion_time_us")
    sim_ratio_values = floats("mtp1_div_mtp8_simulation_completion_time")

    lines = [
        "# MTP=1 vs MTP=8 UB Timing Comparison",
        "",
        "This comparison pairs the same 100 matrix case IDs from the archived MTP=8 run and the MTP=1 run.",
        "Only cases successful in both runs are used for numeric paired summaries; timeout cases remain visible.",
        "",
        "## Measurement Boundaries",
        "",
        "- `UB run wallclock` is `ub_run_wallclock_seconds` reported by the UB program.",
        "- `case total wallclock` is the runner's total process duration and is reported separately.",
        "- `simulation completion time` is the maximum `taskCompletesTime(us)` from TaskTrace-derived `task_statistics.csv`.",
        "- MTP=8 used `mtp_threads=8`, `dependency_visibility_delay=10ns`; MTP=1 used `mtp_threads=1`, `dependency_visibility_delay=0ns`.",
        "- Therefore this is a runtime-profile comparison, not a pure thread-count causal experiment.",
        "- Build time and input-generation time are excluded from both UB run wallclock values.",
        "",
        "## Coverage",
        "",
        f"- Matrix cases: `{len(rows)}`",
        f"- Both successful and numerically paired: `{len(paired)}`",
        f"- Both timeout: `{len(timeout_both)}`",
        f"- MTP=8 status counts: `{dict(sorted((k, sum(r['mtp8_status'] == k for r in rows)) for k in {r['mtp8_status'] for r in rows}))}`",
        f"- MTP=1 status counts: `{dict(sorted((k, sum(r['mtp1_status'] == k for r in rows)) for k in {r['mtp1_status'] for r in rows}))}`",
        "",
        "## Paired Overall Difference",
        "",
        "| metric | mean | median | maximum | interpretation |",
        "|---|---:|---:|---:|---|",
        "| MTP=1 - MTP=8 UB run wallclock (s) | pending | pending | pending | positive means single-thread took longer |",
    ]
    # Render aggregate values explicitly to avoid ambiguous tuple formatting.
    def metric_line(label: str, values: list[float], unit: str, interpretation: str) -> str:
        mean, median, maximum = aggregate(values)
        return f"| {label} | {fmt(mean)} | {fmt(median)} | {fmt(maximum)} | {interpretation} |"

    lines[-1] = metric_line(
        "MTP=1 - MTP=8 UB run wallclock (s)",
        wall_values,
        "s",
        "positive means single-thread took longer",
    )
    lines.extend(
        [
            metric_line(
                "MTP=1 / MTP=8 UB run wallclock", wall_ratio_values, "x", ">1 means single-thread slower"
            ),
            metric_line(
                "MTP=1 - MTP=8 simulation completion time (us)",
                sim_values,
                "us",
                "positive means larger simulated completion time in MTP=1",
            ),
            metric_line(
                "MTP=1 / MTP=8 simulation completion time",
                sim_ratio_values,
                "x",
                ">1 means larger simulated completion time in MTP=1",
            ),
            "",
            "## By Topology",
            "",
            "| topology | paired cases | mean run delta (s) | median run ratio | mean simulation delta (us) | median simulation ratio |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )

    for topology in sorted({row["topology"] for row in rows}):
        subset = [row for row in paired if row["topology"] == topology]
        run_delta = floats("mtp1_minus_mtp8_ub_run_wallclock_seconds", subset)
        run_ratio = floats("mtp1_div_mtp8_ub_run_wallclock", subset)
        sim_delta = floats("mtp1_minus_mtp8_simulation_completion_time_us", subset)
        sim_ratio = floats("mtp1_div_mtp8_simulation_completion_time", subset)
        lines.append(
            f"| {topology} | {len(subset)} | {fmt(aggregate(run_delta)[0])} | {fmt(aggregate(run_ratio)[1])} | {fmt(aggregate(sim_delta)[0])} | {fmt(aggregate(sim_ratio)[1])} |"
        )

    lines.extend(
        [
            "",
            "## By Payload",
            "",
            "| payload | paired cases | mean run delta (s) | median run ratio | mean simulation delta (us) | median simulation ratio |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    payload_order = {"64KB": 0, "256KB": 1, "4MB": 2, "16MB": 3}
    for payload in sorted({row["payload"] for row in rows}, key=lambda value: payload_order.get(value, 99)):
        subset = [row for row in paired if row["payload"] == payload]
        run_delta = floats("mtp1_minus_mtp8_ub_run_wallclock_seconds", subset)
        run_ratio = floats("mtp1_div_mtp8_ub_run_wallclock", subset)
        sim_delta = floats("mtp1_minus_mtp8_simulation_completion_time_us", subset)
        sim_ratio = floats("mtp1_div_mtp8_simulation_completion_time", subset)
        lines.append(
            f"| {payload} | {len(subset)} | {fmt(aggregate(run_delta)[0])} | {fmt(aggregate(run_ratio)[1])} | {fmt(aggregate(sim_delta)[0])} | {fmt(aggregate(sim_ratio)[1])} |"
        )

    lines.extend(
        [
            "",
            "## Timeout Cases",
            "",
            "The following four cases timed out in both profiles and are excluded from numeric completion-time comparison:",
            "",
        ]
    )
    lines.extend(f"- `{row['case_id']}`" for row in timeout_both)
    lines.extend(
        [
            "",
            "The full per-case values, including status and missing values for timeout cases, are in `mtp1_vs_mtp8_case_comparison.csv`.",
        ]
    )
    OUTPUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {OUTPUT_CSV}")
    print(f"wrote {OUTPUT_MD}")
    print(f"paired_success={len(paired)} both_timeout={len(timeout_both)}")
    print(f"run_delta_mean={aggregate(wall_values)[0]} run_ratio_median={aggregate(wall_ratio_values)[1]}")
    print(f"sim_delta_mean={aggregate(sim_values)[0]} sim_ratio_median={aggregate(sim_ratio_values)[1]}")


if __name__ == "__main__":
    main()
