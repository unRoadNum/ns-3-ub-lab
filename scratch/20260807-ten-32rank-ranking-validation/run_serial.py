#!/usr/bin/env python3
"""Execute selected matrix cases serially with durable per-case records.

The script intentionally runs only the command recorded in command-manifest.yaml
and never edits matrix rows or synthesizes case inputs.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import yaml


PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]
LEDGER_PATH = PACKAGE_DIR / "run-ledger.md"
LOG_DIR = PACKAGE_DIR / "execution-logs"
RECORD_DIR = PACKAGE_DIR / "execution-records"

PAYLOADS = ["64KB", "256KB", "1MB", "4MB"]
TOPOLOGIES = ["fullmesh32", "ring32", "ndfm4x8", "clos8l4s", "dragonfly32"]
ALGORITHMS = ["ar_fullmesh", "ar_ring", "ar_nhr", "ar_nhr_oneshot", "ar_rhd"]


def now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def load_package() -> tuple[list[dict], list[str], list[str]]:
    matrix = yaml.safe_load((PACKAGE_DIR / "matrix.yaml").read_text(encoding="utf-8"))
    selection = yaml.safe_load((PACKAGE_DIR / "execution-selection.yaml").read_text(encoding="utf-8"))
    rows = matrix.get("cases", [])
    matrix_ids = [row["case_id"] for row in rows]
    run_ids = selection.get("run_case_ids", [])
    skip_ids = selection.get("skip_case_ids", [])
    if len(matrix_ids) != 100 or len(set(matrix_ids)) != 100:
        raise RuntimeError("matrix must contain exactly 100 unique case IDs")
    expected_ids = [
        f"{topology}__{algorithm}__{payload}"
        for payload in PAYLOADS
        for topology in TOPOLOGIES
        for algorithm in ALGORITHMS
    ]
    if matrix_ids != expected_ids:
        raise RuntimeError("matrix order is not payload-major, topology-major, algorithm-major")
    matrix_set = set(matrix_ids)
    if set(run_ids) - matrix_set or set(skip_ids) - matrix_set:
        raise RuntimeError("execution selection contains an unknown case ID")
    if set(run_ids) & set(skip_ids):
        raise RuntimeError("run_case_ids and skip_case_ids overlap")
    if set(run_ids) | set(skip_ids) != matrix_set:
        raise RuntimeError("execution selection does not partition the complete matrix")
    selected_in_order = [case_id for case_id in matrix_ids if case_id in set(run_ids)]
    if run_ids != selected_in_order:
        raise RuntimeError("run_case_ids order differs from the fixed matrix order")
    return rows, run_ids, skip_ids


def update_ledger_status(case_id: str, status: str) -> None:
    text = LEDGER_PATH.read_text(encoding="utf-8")
    lines = text.splitlines()
    pattern = re.compile(r"\|\s*(?:pending approval|queued|rerun queued|running|completed|failed|incomplete|"
                         r"safety stop|timeout|paused|skipped)\s*\|\s*$")
    replaced = False
    for index, line in enumerate(lines):
        if line.startswith("|") and f"`{case_id}`" in line and pattern.search(line):
            lines[index] = pattern.sub(f"| {status} |", line)
            replaced = True
            break
    if not replaced:
        raise RuntimeError(f"run-ledger row not found for {case_id}")
    LEDGER_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def inspect_outputs(case_dir: Path) -> dict:
    output_dir = case_dir / "output"
    runlog = case_dir / "runlog"
    task_path = output_dir / "task_statistics.csv"
    throughput_path = output_dir / "throughput.csv"
    traffic_path = case_dir / "traffic.csv"
    issues: list[str] = []
    if not runlog.is_dir() or not any(path.is_file() for path in runlog.rglob("*")):
        issues.append("runlog missing or empty")
    if not task_path.is_file() or task_path.stat().st_size == 0:
        issues.append("task_statistics.csv missing or empty")
    if not throughput_path.is_file() or throughput_path.stat().st_size == 0:
        issues.append("throughput.csv missing or empty")

    traffic_rows = read_csv_rows(traffic_path) if traffic_path.is_file() else []
    task_rows = read_csv_rows(task_path) if task_path.is_file() and task_path.stat().st_size else []
    throughput_rows = read_csv_rows(throughput_path) if throughput_path.is_file() and throughput_path.stat().st_size else []
    if traffic_rows and len(task_rows) != len(traffic_rows):
        issues.append(f"task row count {len(task_rows)} != traffic row count {len(traffic_rows)}")

    completion_field = "taskCompletesTime(us)"
    start_field = "taskStartTime(us)"
    if task_rows and (completion_field not in task_rows[0] or start_field not in task_rows[0]):
        issues.append("task completion timestamp columns missing")
    incomplete_tasks = [
        row.get("taskId", "")
        for row in task_rows
        if not row.get(start_field, "").strip() or not row.get(completion_field, "").strip()
    ]
    if incomplete_tasks:
        issues.append(f"{len(incomplete_tasks)} task rows lack completion timestamps")
    if not throughput_rows:
        issues.append("throughput.csv has no data rows")

    log_files = [path for path in runlog.rglob("*") if path.is_file()]
    text_files = log_files + ([task_path] if task_path.is_file() else [])
    warning_text = ""
    for path in text_files:
        try:
            warning_text += path.read_text(encoding="utf-8", errors="replace") + "\n"
        except OSError:
            continue
    deadlock_count = len(re.findall(r"potential\s+deadlock|deadlock", warning_text, flags=re.IGNORECASE))
    buffer_full_count = len(re.findall(r"buffer[ _-]*full", warning_text, flags=re.IGNORECASE))
    if deadlock_count:
        issues.append(f"Potential Deadlock/deadlock occurrences: {deadlock_count}")
    if buffer_full_count >= 3:
        issues.append(f"repeated buffer full occurrences: {buffer_full_count}")

    return {
        "runlog_file_count": len(log_files),
        "task_row_count": len(task_rows),
        "expected_task_row_count": len(traffic_rows),
        "throughput_row_count": len(throughput_rows),
        "incomplete_task_count": len(incomplete_tasks),
        "deadlock_occurrences": deadlock_count,
        "buffer_full_occurrences": buffer_full_count,
        "issues": issues,
        "status": "completed" if not issues else "incomplete",
    }


def live_safety_reason(log_path: Path, no_task_warning_threshold: int = 3) -> str | None:
    """Inspect only the recent console tail while a simulation is running."""
    try:
        with log_path.open("rb") as handle:
            handle.seek(max(0, log_path.stat().st_size - 4 * 1024 * 1024))
            text = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    deadlock_count = len(re.findall(r"potential\s+deadlock|deadlock", text, flags=re.IGNORECASE))
    no_task_count = text.lower().count("no task completed")
    buffer_full_count = len(re.findall(r"buffer[ _-]*full", text, flags=re.IGNORECASE))
    if deadlock_count:
        return f"Potential Deadlock/deadlock occurrences: {deadlock_count}"
    if no_task_count >= no_task_warning_threshold:
        return f"repeated No task completed warnings: {no_task_count}"
    if buffer_full_count >= 3:
        return f"repeated buffer full occurrences: {buffer_full_count}"
    return None


def parse_ub_wallclock(log_path: Path) -> dict[str, float | str | None]:
    """Read UB's internal config/run/trace/total wallclock summary from a log."""
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""

    def value(label: str) -> float | None:
        match = re.search(
            rf"\[summary\]\s+{re.escape(label)}\s+:\s+([0-9.]+)\s+(us|ms|s)",
            text,
        )
        if not match:
            return None
        seconds = float(match.group(1))
        unit = match.group(2)
        if unit == "ms":
            seconds /= 1_000.0
        elif unit == "us":
            seconds /= 1_000_000.0
        return seconds

    return {
        "ub_config_wallclock_seconds": value("config"),
        "ub_run_wallclock_seconds": value("run"),
        "ub_trace_wallclock_seconds": value("trace"),
        "ub_program_total_wallclock_seconds": value("total"),
        "ub_wallclock_scope": "ub-summary-fields; run excludes trace parsing",
    }


def execute_case(row: dict, timeout_seconds: int, no_task_warning_threshold: int = 3) -> dict:
    case_id = row["case_id"]
    case_dir = REPO_ROOT / row["case_dir"]
    case_rel = row["case_dir"].replace("\\", "/")
    record_path = RECORD_DIR / f"{case_id}.json"
    log_path = LOG_DIR / f"{case_id}.log"
    if record_path.exists() or log_path.exists():
        raise RuntimeError(f"existing execution record/log would be overwritten for {case_id}")
    output_paths = [case_dir / "runlog", case_dir / "output" / "task_statistics.csv", case_dir / "output" / "throughput.csv"]
    existing = [str(path.relative_to(REPO_ROOT)) for path in output_paths if path.exists()]
    if existing:
        raise RuntimeError(f"existing simulation output would be overwritten: {existing}")

    command = [
        "python3.12", "./ns3", "run", "--no-build",
        f"scratch/ub-quick-example --case-path={case_rel} --RngRun=10 --dependency-visibility-delay=0ns",
    ]
    command_text = "python3.12 ./ns3 run --no-build " + repr(command[-1])
    started = now_utc()
    started_monotonic = time.monotonic()
    update_ledger_status(case_id, "running")
    print(f"START {case_id}", flush=True)
    with log_path.open("w", encoding="utf-8") as log_handle:
        log_handle.write(f"command: {command_text}\nstarted_utc: {started}\n\n")
        log_handle.flush()
        process = subprocess.Popen(
            command,
            cwd=REPO_ROOT,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            text=True,
        )
        last_heartbeat = started_monotonic
        timed_out = False
        safety_stop_reason = None
        last_safety_scan = started_monotonic
        while process.poll() is None:
            elapsed = time.monotonic() - started_monotonic
            if elapsed >= timeout_seconds:
                process.kill()
                timed_out = True
                break
            if time.monotonic() - last_safety_scan >= 10:
                safety_stop_reason = live_safety_reason(log_path, no_task_warning_threshold)
                last_safety_scan = time.monotonic()
                if safety_stop_reason:
                    process.kill()
                    break
            if time.monotonic() - last_heartbeat >= 30:
                print(f"RUNNING {case_id} elapsed={elapsed:.0f}s", flush=True)
                last_heartbeat = time.monotonic()
            time.sleep(2)
        return_code = process.wait()
        elapsed = time.monotonic() - started_monotonic
        if safety_stop_reason:
            log_handle.write(f"\nsafety_stop_reason: {safety_stop_reason}\n")
        log_handle.write(f"return_code: {return_code}\nelapsed_seconds: {elapsed:.1f}\n")
    finished = now_utc()

    if safety_stop_reason:
        inspection = inspect_outputs(case_dir)
        result = {
            "case_id": case_id,
            "status": "safety stop",
            "command": command_text,
            "started_utc": started,
            "finished_utc": finished,
            "elapsed_seconds": round(elapsed, 1),
            "return_code": return_code,
            "log_path": str(log_path.relative_to(PACKAGE_DIR)),
            "termination": safety_stop_reason,
            "no_task_warning_threshold": no_task_warning_threshold,
            "artifacts": inspection,
        }
        update_ledger_status(case_id, "safety stop")
    elif timed_out:
        result = {
            "case_id": case_id,
            "status": "timeout",
            "command": command_text,
            "started_utc": started,
            "finished_utc": finished,
            "elapsed_seconds": round(elapsed, 1),
            "return_code": return_code,
            "log_path": str(log_path.relative_to(PACKAGE_DIR)),
            "issues": [f"timeout after {timeout_seconds}s"],
            "no_task_warning_threshold": no_task_warning_threshold,
        }
        update_ledger_status(case_id, "timeout")
    elif return_code != 0:
        result = {
            "case_id": case_id,
            "status": "failed",
            "command": command_text,
            "started_utc": started,
            "finished_utc": finished,
            "elapsed_seconds": round(elapsed, 1),
            "return_code": return_code,
            "log_path": str(log_path.relative_to(PACKAGE_DIR)),
            "issues": [f"process returned {return_code}"],
            "no_task_warning_threshold": no_task_warning_threshold,
        }
        update_ledger_status(case_id, "failed")
    else:
        inspection = inspect_outputs(case_dir)
        result = {
            "case_id": case_id,
            "status": inspection["status"],
            "command": command_text,
            "started_utc": started,
            "finished_utc": finished,
            "elapsed_seconds": round(elapsed, 1),
            "return_code": return_code,
            "log_path": str(log_path.relative_to(PACKAGE_DIR)),
            "artifacts": inspection,
            "no_task_warning_threshold": no_task_warning_threshold,
        }
        update_ledger_status(case_id, inspection["status"])
    result.update(parse_ub_wallclock(log_path))
    result["ub_case_total_wallclock_seconds"] = round(elapsed, 1)
    record_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"DONE {case_id} status={result['status']} elapsed={result['elapsed_seconds']:.1f}s", flush=True)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-index", type=int, default=0)
    parser.add_argument("--end-index", type=int, default=None)
    parser.add_argument("--timeout-seconds", type=int, default=1800)
    parser.add_argument("--no-task-warning-threshold", type=int, default=3)
    parser.add_argument(
        "--continue-on-timeout",
        action="store_true",
        help="record a timed-out case and continue with the next selected case",
    )
    args = parser.parse_args()
    rows, run_ids, _skip_ids = load_package()
    rows_by_id = {row["case_id"]: row for row in rows}
    selected = run_ids[args.start_index:args.end_index]
    if not selected:
        raise RuntimeError("selected execution slice is empty")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    RECORD_DIR.mkdir(parents=True, exist_ok=True)
    results = []
    for case_id in selected:
        try:
            result = execute_case(rows_by_id[case_id], args.timeout_seconds, args.no_task_warning_threshold)
        except Exception as error:  # noqa: BLE001
            update_ledger_status(case_id, "safety stop")
            print(f"SAFETY STOP {case_id}: {error}", flush=True)
            return 2
        results.append(result)
        if result["status"] != "completed":
            if result["status"] == "timeout" and args.continue_on_timeout:
                print(f"CONTINUE after timeout {case_id}", flush=True)
                continue
            print(f"SAFETY STOP after {case_id}: {result.get('artifacts', result.get('issues'))}", flush=True)
            return 2
    summary = {
        "start_index": args.start_index,
        "end_index": args.start_index + len(results),
        "case_count": len(results),
        "completed": sum(result["status"] == "completed" for result in results),
        "timeouts": sum(result["status"] == "timeout" for result in results),
        "failed_or_incomplete": sum(result["status"] not in {"completed", "timeout"} for result in results),
        "results": results,
        "finished_utc": now_utc(),
    }
    summary_path = PACKAGE_DIR / f"execution-summary-{args.start_index + 1:03d}-{args.start_index + len(results):03d}.json"
    summary_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: summary[key] for key in ("start_index", "end_index", "case_count", "completed", "finished_utc")}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        raise SystemExit(130)
