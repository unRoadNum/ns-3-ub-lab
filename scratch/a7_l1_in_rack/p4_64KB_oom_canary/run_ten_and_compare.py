#!/usr/bin/env python3
"""Run TEN=1ns for the five P4 canaries and compare ordering with UB."""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent.parent.parent
CASES_ROOT = PACKAGE_ROOT / "cases"
TEN_SCRIPT = (
    REPO_ROOT
    / ".codex"
    / "skills"
    / "openusim-theory-validate"
    / "scripts"
    / "ten_phase_model.py"
)
UB_SUMMARY = PACKAGE_ROOT / "execution-summary-attempt-02.json"
ANALYSIS_ROOT = PACKAGE_ROOT / "analysis"
WALLCLOCK_CSV = PACKAGE_ROOT / "ten_wallclock.csv"
RUN_SUMMARY = PACKAGE_ROOT / "ten_run_summary.json"
PAIRWISE_CSV = ANALYSIS_ROOT / "ten_vs_ub_pairwise.csv"
RANKING_JSON = ANALYSIS_ROOT / "ten_vs_ub_ranking_summary.json"
RANKING_REPORT = ANALYSIS_ROOT / "ten_vs_ub_ranking_report.md"

ALGORITHMS = (
    "ar_fullmesh",
    "ar_ring",
    "ar_nhr",
    "ar_nhr_oneshot",
    "ar_rhd",
)
RANK_COUNT = 288
PAYLOAD_BYTES = 64 * 1024
TIME_QUANTUM = "1ns"
CAPACITY_SLOTS = 1
RANK_MAPPING = "round-robin"
DEFAULT_TIMEOUT_SECONDS = 7200
RUN_FIELDS = (
    "run_index",
    "case_id",
    "algorithm",
    "rank_count",
    "payload_bytes",
    "time_quantum_ns",
    "capacity_slots",
    "rank_mapping",
    "ten_predicted_completion_time_ns",
    "ten_wallclock_seconds",
    "start_timestamp_utc",
    "end_timestamp_utc",
    "status",
    "return_code",
    "error_message",
    "output_dir",
    "resolved_command",
)
PAIR_FIELDS = (
    "algorithm_a",
    "algorithm_b",
    "ten_time_a_ns",
    "ten_time_b_ns",
    "ten_relation",
    "ub_time_a_us",
    "ub_time_b_us",
    "ub_relation",
    "comparable",
    "agreement",
    "status",
    "reason",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def case_id(algorithm: str) -> str:
    return f"a7_l1_in_rack_p4__{algorithm}__64KB"


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def build_command(algorithm: str) -> tuple[list[str], Path, Path]:
    current_case_dir = CASES_ROOT / case_id(algorithm)
    output_dir = current_case_dir / "output" / "ten" / "1ns"
    command = [
        sys.executable,
        str(TEN_SCRIPT),
        "--case-dir",
        str(current_case_dir),
        "--mode",
        "phase-dag",
        "--algorithm",
        algorithm,
        "--ranks",
        str(RANK_COUNT),
        "--bytes-per-rank",
        str(PAYLOAD_BYTES),
        "--time-quantum",
        TIME_QUANTUM,
        "--capacity-slots",
        str(CAPACITY_SLOTS),
        "--rank-mapping",
        RANK_MAPPING,
        "--output-dir",
        str(output_dir),
    ]
    return command, current_case_dir, output_dir


def preflight() -> None:
    kernel = Path("/proc/sys/kernel/osrelease").read_text(encoding="utf-8").lower()
    if "microsoft" not in kernel and "wsl" not in kernel:
        raise RuntimeError("this script must run inside WSL")
    if sys.version_info < (3, 12):
        raise RuntimeError("Python 3.12 or newer is required")
    if not TEN_SCRIPT.is_file():
        raise FileNotFoundError(TEN_SCRIPT)
    if not UB_SUMMARY.is_file():
        raise FileNotFoundError(UB_SUMMARY)
    required = ("experiment-spec.md", "node.csv", "topology.csv", "routing_table.csv")
    for algorithm in ALGORITHMS:
        _, current_case_dir, output_dir = build_command(algorithm)
        missing = [name for name in required if not (current_case_dir / name).is_file()]
        if missing:
            raise FileNotFoundError(f"{case_id(algorithm)}: missing {', '.join(missing)}")
        if output_dir.exists():
            raise FileExistsError(f"TEN output already exists: {output_dir}")
    for path in (WALLCLOCK_CSV, RUN_SUMMARY, PAIRWISE_CSV, RANKING_JSON, RANKING_REPORT):
        if path.exists():
            raise FileExistsError(f"refusing to overwrite existing artifact: {path}")


def terminate(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def read_ten_prediction(output_dir: Path, algorithm: str) -> float:
    required = (
        "ten_phase_model_manifest.json",
        "ten_theory_summary.json",
        "ten_phase_results.csv",
        "ten_algorithm_ranking.csv",
    )
    missing = [name for name in required if not (output_dir / name).is_file()]
    if missing:
        raise FileNotFoundError("missing TEN artifacts: " + ", ".join(missing))
    summary = json.loads((output_dir / "ten_theory_summary.json").read_text(encoding="utf-8"))
    results = [item for item in summary.get("results", []) if item.get("algorithm") == algorithm]
    if len(results) != 1:
        raise ValueError(f"TEN summary has no unique result for {algorithm}")
    result = results[0]
    if result.get("status") != "completed" or result.get("total_time_ns") is None:
        raise ValueError(str(result.get("error") or f"TEN did not complete {algorithm}"))
    return float(result["total_time_ns"])


def run_ten_case(run_index: int, algorithm: str, timeout_seconds: int) -> dict[str, Any]:
    command, _, output_dir = build_command(algorithm)
    output_dir.mkdir(parents=True, exist_ok=False)
    log_path = output_dir / "ten_run.log"
    start_timestamp = utc_now()
    start = time.perf_counter()
    last_report = start
    return_code: int | None = None
    status = "failed"
    error_message = ""
    predicted: float | None = None
    print(f"[{run_index}/5] START {case_id(algorithm)}", flush=True)
    try:
        with log_path.open("w", encoding="utf-8") as log:
            process = subprocess.Popen(
                command,
                cwd=REPO_ROOT,
                stdout=log,
                stderr=subprocess.STDOUT,
                text=True,
                start_new_session=True,
            )
            while process.poll() is None:
                now = time.perf_counter()
                elapsed = now - start
                if now - last_report >= 30:
                    print(
                        f"[{run_index}/5] RUNNING {case_id(algorithm)} wallclock={elapsed:.1f}s",
                        flush=True,
                    )
                    last_report = now
                if elapsed >= timeout_seconds:
                    status = "timeout"
                    error_message = f"TEN exceeded {timeout_seconds} seconds"
                    terminate(process)
                    break
                time.sleep(2)
            return_code = process.wait()
        if status != "timeout" and return_code == 0:
            predicted = read_ten_prediction(output_dir, algorithm)
            status = "success"
        elif status != "timeout":
            error_message = log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        error_message = str(error)

    end = time.perf_counter()
    record = {
        "run_index": run_index,
        "case_id": case_id(algorithm),
        "algorithm": algorithm,
        "rank_count": RANK_COUNT,
        "payload_bytes": PAYLOAD_BYTES,
        "time_quantum_ns": 1,
        "capacity_slots": CAPACITY_SLOTS,
        "rank_mapping": RANK_MAPPING,
        "ten_predicted_completion_time_ns": predicted,
        "ten_wallclock_seconds": end - start,
        "start_timestamp_utc": start_timestamp,
        "end_timestamp_utc": utc_now(),
        "status": status,
        "return_code": return_code,
        "error_message": error_message,
        "output_dir": str(output_dir.relative_to(REPO_ROOT)),
        "resolved_command": shlex.join(command),
    }
    write_json(output_dir / "ten_run_record.json", record)
    print(
        f"[{run_index}/5] END {case_id(algorithm)} status={status} "
        f"predicted={predicted}ns wallclock={end - start:.3f}s",
        flush=True,
    )
    return record


def read_ub_observations() -> dict[str, dict[str, Any]]:
    execution = json.loads(UB_SUMMARY.read_text(encoding="utf-8"))
    execution_by_id = {item["case_id"]: item for item in execution["records"]}
    observations: dict[str, dict[str, Any]] = {}
    for algorithm in ALGORITHMS:
        current_case_id = case_id(algorithm)
        task_stats = CASES_ROOT / current_case_id / "output" / "task_statistics.csv"
        execution_record = execution_by_id.get(current_case_id, {})
        if not task_stats.is_file():
            observations[algorithm] = {
                "time_us": None,
                "status": str(execution_record.get("status", "missing")),
                "reason": "task_statistics.csv is missing",
                "completed_tasks": 0,
            }
            continue
        completed_times: list[float] = []
        with task_stats.open("r", encoding="utf-8", newline="") as source:
            for row in csv.DictReader(source):
                value = row.get("taskCompletesTime(us)", "").strip()
                if not value:
                    observations[algorithm] = {
                        "time_us": None,
                        "status": "incomplete",
                        "reason": "at least one task has no completion time",
                        "completed_tasks": len(completed_times),
                    }
                    break
                completed_times.append(float(value))
            else:
                observations[algorithm] = {
                    "time_us": max(completed_times) if completed_times else None,
                    "status": "complete" if completed_times else "incomplete",
                    "reason": "" if completed_times else "task_statistics.csv has no task rows",
                    "completed_tasks": len(completed_times),
                }
    return observations


def relation(first: float | None, second: float | None) -> str | None:
    if first is None or second is None:
        return None
    if first == second:
        return "tie"
    return "first_faster" if first < second else "second_faster"


def ranking(values: dict[str, float | None]) -> str:
    groups: dict[float, list[str]] = defaultdict(list)
    for algorithm in ALGORITHMS:
        value = values.get(algorithm)
        if value is not None:
            groups[value].append(algorithm)
    return " < ".join(" = ".join(groups[value]) for value in sorted(groups))


def compare_rankings(records: list[dict[str, Any]]) -> dict[str, Any]:
    ten_values = {
        record["algorithm"]: record["ten_predicted_completion_time_ns"]
        if record["status"] == "success"
        else None
        for record in records
    }
    ub_observations = read_ub_observations()
    ub_values = {algorithm: ub_observations[algorithm]["time_us"] for algorithm in ALGORITHMS}
    pair_rows: list[dict[str, Any]] = []
    for algorithm_a, algorithm_b in itertools.combinations(ALGORITHMS, 2):
        ten_relation = relation(ten_values[algorithm_a], ten_values[algorithm_b])
        ub_relation = relation(ub_values[algorithm_a], ub_values[algorithm_b])
        comparable = ten_relation is not None and ub_relation is not None
        agreement = comparable and ten_relation == ub_relation
        reasons = []
        if ten_relation is None:
            reasons.append("TEN result missing")
        if ub_relation is None:
            missing = [
                algorithm
                for algorithm in (algorithm_a, algorithm_b)
                if ub_values[algorithm] is None
            ]
            reasons.append("UB completion missing for " + ", ".join(missing))
        pair_rows.append(
            {
                "algorithm_a": algorithm_a,
                "algorithm_b": algorithm_b,
                "ten_time_a_ns": ten_values[algorithm_a],
                "ten_time_b_ns": ten_values[algorithm_b],
                "ten_relation": ten_relation or "",
                "ub_time_a_us": ub_values[algorithm_a],
                "ub_time_b_us": ub_values[algorithm_b],
                "ub_relation": ub_relation or "",
                "comparable": str(comparable).lower(),
                "agreement": str(agreement).lower() if comparable else "",
                "status": "matched" if agreement else "mismatched" if comparable else "inconclusive",
                "reason": "; ".join(reasons),
            }
        )
    write_csv(PAIRWISE_CSV, PAIR_FIELDS, pair_rows)

    comparable = [row for row in pair_rows if row["status"] != "inconclusive"]
    matched = [row for row in comparable if row["status"] == "matched"]
    mismatched = [row for row in comparable if row["status"] == "mismatched"]
    inconclusive = [row for row in pair_rows if row["status"] == "inconclusive"]
    summary = {
        "schema_version": 1,
        "comparison_target": "relative algorithm ordering",
        "ten_metric": "total_time_ns from paper-ten-phase-dag at TEN=1ns",
        "ub_metric": "max(taskCompletesTime(us)) from complete task_statistics.csv",
        "tie_policy": "exact equality; ties are not broken",
        "ten_ranking": ranking(ten_values),
        "ub_completed_only_ranking": ranking(ub_values),
        "total_algorithm_count": len(ALGORITHMS),
        "total_pair_count": len(pair_rows),
        "comparable_pair_count": len(comparable),
        "matched_pair_count": len(matched),
        "mismatched_pair_count": len(mismatched),
        "inconclusive_pair_count": len(inconclusive),
        "comparable_pair_accuracy": len(matched) / len(comparable) if comparable else None,
        "strict_five_algorithm_accuracy": None if inconclusive else len(matched) / len(pair_rows),
        "full_matrix_accuracy_lower_bound": len(matched) / len(pair_rows),
        "full_matrix_accuracy_upper_bound": (len(matched) + len(inconclusive)) / len(pair_rows),
        "ten_values_ns": ten_values,
        "ub_observations": ub_observations,
        "pairwise_artifact": str(PAIRWISE_CSV.relative_to(REPO_ROOT)),
    }
    write_json(RANKING_JSON, summary)

    lines = [
        "# P4 64KB TEN vs UB Ranking",
        "",
        "TEN uses the 1ns phase-DAG prediction. UB uses `max(taskCompletesTime(us))`; wallclock is excluded from ranking.",
        "",
        "| Algorithm | TEN predicted (ns) | UB completion (us) | UB status |",
        "|---|---:|---:|---|",
    ]
    for algorithm in ALGORITHMS:
        ten_value = ten_values[algorithm]
        observation = ub_observations[algorithm]
        lines.append(
            f"| {algorithm} | {ten_value if ten_value is not None else ''} | "
            f"{observation['time_us'] if observation['time_us'] is not None else ''} | "
            f"{observation['status']} |"
        )
    lines += [
        "",
        f"- TEN ranking: `{summary['ten_ranking']}`",
        f"- UB completed-only ranking: `{summary['ub_completed_only_ranking']}`",
        f"- comparable accuracy: `{len(matched)}/{len(comparable)}` "
        f"(`{summary['comparable_pair_accuracy'] * 100:.2f}%`)" if comparable else "- comparable accuracy: unavailable",
        f"- inconclusive pairs: `{len(inconclusive)}/{len(pair_rows)}`; these involve missing UB completion metrics.",
        "- strict five-algorithm accuracy is unavailable while any pair is inconclusive.",
        "",
        "| Pair | TEN relation | UB relation | Status |",
        "|---|---|---|---|",
    ]
    for row in pair_rows:
        lines.append(
            f"| {row['algorithm_a']} vs {row['algorithm_b']} | "
            f"{row['ten_relation']} | {row['ub_relation']} | {row['status']} |"
        )
    RANKING_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout-seconds", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.timeout_seconds <= 0:
        raise SystemExit("--timeout-seconds must be positive")
    preflight()
    if args.dry_run:
        print(
            f"preflight passed: 5 cases, ranks={RANK_COUNT}, bytes={PAYLOAD_BYTES}, "
            f"TEN={TIME_QUANTUM}, capacity_slots={CAPACITY_SLOTS}, mapping={RANK_MAPPING}"
        )
        for index, algorithm in enumerate(ALGORITHMS, start=1):
            command, _, _ = build_command(algorithm)
            print(f"{index}. {shlex.join(command)}")
        return 0

    records: list[dict[str, Any]] = []
    for index, algorithm in enumerate(ALGORITHMS, start=1):
        record = run_ten_case(index, algorithm, args.timeout_seconds)
        records.append(record)
        write_csv(WALLCLOCK_CSV, RUN_FIELDS, records)
    run_summary = {
        "schema_version": 1,
        "model": "paper-ten-phase-dag",
        "rank_count": RANK_COUNT,
        "payload_bytes_per_rank": PAYLOAD_BYTES,
        "time_quantum_ns": 1,
        "capacity_slots": CAPACITY_SLOTS,
        "rank_mapping": RANK_MAPPING,
        "success_count": sum(record["status"] == "success" for record in records),
        "failure_count": sum(record["status"] != "success" for record in records),
        "total_wallclock_seconds": sum(float(record["ten_wallclock_seconds"]) for record in records),
        "records": records,
    }
    write_json(RUN_SUMMARY, run_summary)
    comparison = compare_rankings(records)
    print(
        f"TEN_END success={run_summary['success_count']}/5 "
        f"matched={comparison['matched_pair_count']}/{comparison['comparable_pair_count']} "
        f"inconclusive={comparison['inconclusive_pair_count']}",
        flush=True,
    )
    return 0 if run_summary["failure_count"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
