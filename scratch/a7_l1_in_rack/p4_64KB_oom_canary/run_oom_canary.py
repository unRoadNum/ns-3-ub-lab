#!/usr/bin/env python3
"""Run the selected four-Pod A7 OOM canaries serially inside WSL."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent.parent.parent
MATRIX_PATH = PACKAGE_ROOT / "matrix.yaml"
MANIFEST_PATH = PACKAGE_ROOT / "command-manifest.yaml"
SELECTION_PATH = PACKAGE_ROOT / "execution-selection.yaml"
ATTEMPT_ROOT = PACKAGE_ROOT / "execution-attempts"
SUMMARY_JSON = PACKAGE_ROOT / "execution-summary.json"
SUMMARY_CSV = PACKAGE_ROOT / "execution-summary.csv"
REQUIRED_INPUTS = (
    "experiment-spec.md",
    "node.csv",
    "topology.csv",
    "routing_table.csv",
    "traffic.csv",
    "network_attribute.txt",
)
DEFAULT_TIMEOUT_SECONDS = 7200
DEFAULT_SAMPLE_SECONDS = 1.0
DEFAULT_REPORT_SECONDS = 10.0
DEFAULT_MIN_HEADROOM_MIB = 768
DEFAULT_GUARD_SAMPLES = 3
RECOVERY_HEADROOM_MIB = 1536
OOM_SCORE_ADJ = 500
OOM_RE = re.compile(
    r"out of memory|oom-kill|oom_reaper|killed process|memory cgroup out of memory",
    re.IGNORECASE,
)
USERSPACE_OOM_RE = re.compile(
    r"std::bad_alloc|cannot allocate memory|out of memory|memory allocation failed",
    re.IGNORECASE,
)
SUMMARY_TIME_RE = re.compile(
    r"\[summary\]\s+(run|total)\s*:\s*([0-9]+(?:\.[0-9]+)?)\s+(us|ms|s)"
)
TIME_MAX_RSS_RE = re.compile(r"Maximum resident set size \(kbytes\):\s*(\d+)")
SUMMARY_FIELDS = (
    "run_index",
    "case_id",
    "status",
    "failure_category",
    "return_code",
    "start_timestamp_utc",
    "end_timestamp_utc",
    "wallclock_seconds",
    "ub_run_wallclock_seconds",
    "peak_process_rss_kib",
    "time_v_max_rss_kib",
    "min_mem_available_kib",
    "min_swap_free_kib",
    "min_headroom_kib",
    "oom_evidence",
    "memory_guard_triggered",
    "timeout_seconds",
    "simulation_finished_marker",
    "task_statistics_present",
    "tasktrace_file_count",
    "tasktrace_bytes",
    "command",
    "attempt_dir",
    "failure",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def safe_print(message: str) -> None:
    print(message, flush=True)


def read_yaml(path: Path) -> dict[str, Any]:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected a YAML mapping: {path}")
    return value


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_summaries(
    records: list[dict[str, Any]], summary_json: Path, summary_csv: Path
) -> None:
    write_json(
        summary_json,
        {
            "schema_version": 1,
            "updated_at_utc": utc_now(),
            "case_count": len(records),
            "records": records,
        },
    )
    with summary_csv.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=SUMMARY_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)


def time_to_seconds(value: float, unit: str) -> float:
    if unit == "us":
        return value / 1_000_000
    if unit == "ms":
        return value / 1_000
    return value


def parse_ub_summary_time(console_log: Path) -> float | None:
    if not console_log.is_file():
        return None
    text = console_log.read_text(encoding="utf-8", errors="replace")
    values: dict[str, float] = {}
    for match in SUMMARY_TIME_RE.finditer(text):
        values[match.group(1)] = time_to_seconds(float(match.group(2)), match.group(3))
    return values.get("run")


def parse_time_max_rss(time_log: Path) -> int | None:
    if not time_log.is_file():
        return None
    match = TIME_MAX_RSS_RE.search(time_log.read_text(encoding="utf-8", errors="replace"))
    return int(match.group(1)) if match else None


def read_meminfo() -> dict[str, int]:
    values: dict[str, int] = {}
    for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        key, raw_value = line.split(":", maxsplit=1)
        if key in {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}:
            values[key] = int(raw_value.strip().split()[0])
    return values


def process_group_usage(pgid: int) -> tuple[int, int]:
    rss_kib = 0
    process_count = 0
    page_kib = os.sysconf("SC_PAGE_SIZE") // 1024
    for proc_dir in Path("/proc").iterdir():
        if not proc_dir.name.isdigit():
            continue
        try:
            stat_text = (proc_dir / "stat").read_text(encoding="ascii")
            fields = stat_text[stat_text.rfind(")") + 2 :].split()
            if int(fields[2]) != pgid:
                continue
            statm = (proc_dir / "statm").read_text(encoding="ascii").split()
            rss_kib += int(statm[1]) * page_kib
            process_count += 1
        except (FileNotFoundError, PermissionError, ProcessLookupError, ValueError, IndexError):
            continue
    return rss_kib, process_count


def tasktrace_state(case_dir: Path) -> tuple[int, int]:
    runlog = case_dir / "runlog"
    if not runlog.is_dir():
        return 0, 0
    paths = list(runlog.glob("TaskTrace_node_*.tr"))
    total_bytes = 0
    for path in paths:
        try:
            total_bytes += path.stat().st_size
        except FileNotFoundError:
            pass
    return len(paths), total_bytes


def dmesg_snapshot() -> tuple[str, str]:
    result = subprocess.run(
        ["dmesg", "--ctime"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        return "", result.stderr.strip() or f"dmesg exited {result.returncode}"
    return result.stdout, ""


def new_dmesg_lines(before: str, after: str) -> str:
    if before and after.startswith(before):
        return after[len(before) :]
    before_lines = set(before.splitlines())
    return "\n".join(line for line in after.splitlines() if line not in before_lines)


def terminate_process_group(process: subprocess.Popen[bytes], grace_seconds: int = 15) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + grace_seconds
    while process.poll() is None and time.monotonic() < deadline:
        time.sleep(0.25)
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def filter_stdout(stdout_pipe: Any, console_log: Path, progress_log: Path) -> None:
    progress_sample_written = False

    def emit(output: Any, raw_line: bytes) -> None:
        nonlocal progress_sample_written
        decoded = raw_line.decode("utf-8", errors="replace")
        if "Simulation time progress:" in decoded:
            if not progress_sample_written:
                progress_log.write_text(decoded + "\n", encoding="utf-8")
                progress_sample_written = True
            return
        output.write(decoded + "\n")
        output.flush()

    with console_log.open("w", encoding="utf-8", newline="") as output:
        buffer = b""
        while True:
            chunk = os.read(stdout_pipe.fileno(), 64 * 1024)
            if not chunk:
                break
            buffer += chunk.replace(b"\r", b"\n")
            lines = buffer.split(b"\n")
            buffer = lines.pop()
            for line in lines:
                emit(output, line)
        if buffer:
            emit(output, buffer)


def preflight() -> list[dict[str, Any]]:
    kernel = Path("/proc/sys/kernel/osrelease").read_text(encoding="utf-8").lower()
    if "microsoft" not in kernel and "wsl" not in kernel:
        raise RuntimeError("this runner must execute inside WSL")
    if sys.version_info < (3, 12):
        raise RuntimeError(f"Python 3.12 or newer is required, found {sys.version.split()[0]}")
    if not (REPO_ROOT / "ns3").is_file():
        raise FileNotFoundError(f"missing ns3 launcher: {REPO_ROOT / 'ns3'}")
    binary = REPO_ROOT / "build" / "scratch" / "ns3.44-ub-quick-example"
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise FileNotFoundError(f"missing executable UB runner: {binary}")
    for executable in ("/usr/bin/time", "/bin/bash"):
        if not Path(executable).is_file():
            raise FileNotFoundError(executable)

    matrix = read_yaml(MATRIX_PATH)
    manifest = read_yaml(MANIFEST_PATH)
    selection = read_yaml(SELECTION_PATH)
    matrix_cases = matrix.get("cases")
    commands = manifest.get("commands")
    if not isinstance(matrix_cases, list) or not isinstance(commands, list):
        raise ValueError("matrix cases and manifest commands must be lists")

    matrix_ids = [row.get("case_id") for row in matrix_cases]
    run_ids = selection.get("run_case_ids")
    skip_ids = selection.get("skip_case_ids")
    if not isinstance(run_ids, list) or not isinstance(skip_ids, list):
        raise ValueError("execution selection lists are missing")
    if len(matrix_ids) != len(set(matrix_ids)) or len(run_ids) != len(set(run_ids)):
        raise ValueError("duplicate case ID in matrix or execution selection")
    if set(run_ids) & set(skip_ids):
        raise ValueError("run_case_ids and skip_case_ids overlap")
    if set(run_ids) | set(skip_ids) != set(matrix_ids):
        raise ValueError("execution selection does not partition the complete matrix")

    command_by_id: dict[str, dict[str, Any]] = {}
    for row in commands:
        if row.get("phase") != "run":
            continue
        case_id = row.get("case_id")
        if case_id in command_by_id:
            raise ValueError(f"duplicate run command for {case_id}")
        command_by_id[case_id] = row

    selected: list[dict[str, Any]] = []
    for case_id in run_ids:
        row = command_by_id.get(case_id)
        if row is None:
            raise ValueError(f"missing manifest run command for {case_id}")
        command = row.get("command")
        if not isinstance(command, str) or not command.startswith("python3.12 ./ns3 run --no-build "):
            raise ValueError(f"unexpected manifest command for {case_id}: {command}")
        matrix_row = next(item for item in matrix_cases if item.get("case_id") == case_id)
        case_dir = REPO_ROOT / str(matrix_row["case_dir"])
        missing = [name for name in REQUIRED_INPUTS if not (case_dir / name).is_file()]
        empty = [
            name
            for name in REQUIRED_INPUTS
            if (case_dir / name).is_file() and (case_dir / name).stat().st_size == 0
        ]
        if missing or empty:
            raise ValueError(f"{case_id}: missing={missing}, empty={empty}")
        if str(matrix_row["case_dir"]) not in command:
            raise ValueError(f"{case_id}: manifest command does not reference its case directory")
        if (case_dir / "runlog").exists() or (case_dir / "output").exists():
            raise FileExistsError(f"{case_id}: runlog/output already exists; refusing overwrite")
        selected.append(
            {
                "case_id": case_id,
                "case_dir": case_dir,
                "command": command,
                "output_dir": row.get("output_dir"),
            }
        )
    return selected


def classify_result(
    *,
    return_code: int,
    kill_reason: str | None,
    console_text: str,
    stderr_text: str,
    kernel_oom_text: str,
    task_statistics_present: bool,
) -> tuple[str, str, bool, str]:
    combined = console_text + "\n" + stderr_text
    finished = "[run] Simulation finished." in console_text
    if kernel_oom_text or kill_reason == "kernel_oom":
        return "oom", "kernel_oom", True, kernel_oom_text.strip()
    if USERSPACE_OOM_RE.search(combined):
        match = USERSPACE_OOM_RE.search(combined)
        return "oom", "userspace_allocation_failure", True, match.group(0) if match else ""
    if kill_reason == "memory_guard":
        return (
            "memory_guard",
            "imminent_memory_exhaustion",
            False,
            "sustained WSL MemAvailable + SwapFree below the configured safety threshold",
        )
    if kill_reason == "timeout":
        return "timeout", "timeout", False, "per-case timeout reached"
    if return_code != 0:
        return "failed", "nonzero_exit", False, (stderr_text or console_text)[-4000:]
    if not finished:
        return "incomplete", "missing_completion_marker", False, "missing simulation-finished marker"
    if not task_statistics_present:
        return "incomplete", "missing_task_statistics", False, "missing output/task_statistics.csv"
    return "success", "none", False, ""


def run_case(
    run_index: int,
    case_count: int,
    selected: dict[str, Any],
    args: argparse.Namespace,
    attempt_root: Path,
) -> dict[str, Any]:
    case_id = selected["case_id"]
    case_dir: Path = selected["case_dir"]
    command = selected["command"]
    attempt_dir = attempt_root / case_id
    attempt_dir.mkdir(parents=True, exist_ok=False)
    console_log = attempt_dir / "console.log"
    stderr_log = attempt_dir / "stderr.log"
    progress_log = attempt_dir / "progress-sample.log"
    memory_log = attempt_dir / "memory.csv"
    time_log = attempt_dir / "time-v.txt"
    status_path = attempt_dir / "status.json"
    dmesg_before_path = attempt_dir / "dmesg-before.log"
    dmesg_after_path = attempt_dir / "dmesg-after.log"
    kernel_oom_path = attempt_dir / "kernel-oom.log"
    (attempt_dir / "command.txt").write_text(command + "\n", encoding="utf-8")

    dmesg_before, dmesg_error = dmesg_snapshot()
    dmesg_before_path.write_text(dmesg_before, encoding="utf-8")
    start_timestamp = utc_now()
    start_time = time.monotonic()
    initial_mem = read_meminfo()
    running_record = {
        "case_id": case_id,
        "status": "running",
        "start_timestamp_utc": start_timestamp,
        "command": command,
        "timeout_seconds": args.timeout_seconds,
        "initial_meminfo_kib": initial_mem,
        "dmesg_available": not bool(dmesg_error),
        "dmesg_error": dmesg_error,
    }
    write_json(status_path, running_record)

    wrapper_script = (
        f"echo {OOM_SCORE_ADJ} > /proc/self/oom_score_adj; "
        'exec /usr/bin/time -v -o "$1" -- bash -lc "$2"'
    )
    wrapper = ["/bin/bash", "-c", wrapper_script, "oom-canary", str(time_log), command]
    safe_print(
        f"[{run_index}/{case_count}] START {case_id} "
        f"timeout={args.timeout_seconds}s headroom_guard={args.min_headroom_mib}MiB"
    )

    peak_rss_kib = 0
    min_mem_available_kib = initial_mem["MemAvailable"]
    min_swap_free_kib = initial_mem["SwapFree"]
    min_headroom_kib = initial_mem["MemAvailable"] + initial_mem["SwapFree"]
    low_headroom_samples = 0
    kill_reason: str | None = None
    last_report = start_time
    last_dmesg_check = start_time
    observed_kernel_oom = ""
    trace_count = 0
    trace_bytes = 0

    with stderr_log.open("wb") as stderr_output, memory_log.open(
        "w", encoding="utf-8", newline=""
    ) as memory_output:
        writer = csv.DictWriter(
            memory_output,
            fieldnames=(
                "timestamp_utc",
                "elapsed_seconds",
                "process_group_rss_kib",
                "process_count",
                "mem_available_kib",
                "swap_free_kib",
                "headroom_kib",
                "tasktrace_file_count",
                "tasktrace_bytes",
            ),
        )
        writer.writeheader()
        process = subprocess.Popen(
            wrapper,
            cwd=REPO_ROOT,
            stdout=subprocess.PIPE,
            stderr=stderr_output,
            start_new_session=True,
        )
        if process.stdout is None:
            raise RuntimeError("failed to open simulator stdout")
        reader = threading.Thread(
            target=filter_stdout,
            args=(process.stdout, console_log, progress_log),
            name=f"stdout-{case_id}",
        )
        reader.start()

        while process.poll() is None:
            now = time.monotonic()
            elapsed = now - start_time
            rss_kib, process_count = process_group_usage(process.pid)
            meminfo = read_meminfo()
            mem_available_kib = meminfo["MemAvailable"]
            swap_free_kib = meminfo["SwapFree"]
            headroom_kib = mem_available_kib + swap_free_kib
            peak_rss_kib = max(peak_rss_kib, rss_kib)
            min_mem_available_kib = min(min_mem_available_kib, mem_available_kib)
            min_swap_free_kib = min(min_swap_free_kib, swap_free_kib)
            min_headroom_kib = min(min_headroom_kib, headroom_kib)

            if now - last_report >= args.report_seconds:
                trace_count, trace_bytes = tasktrace_state(case_dir)
                safe_print(
                    f"[{run_index}/{case_count}] RUNNING {case_id} elapsed={elapsed:.1f}s "
                    f"rss={rss_kib / 1024:.1f}MiB peak={peak_rss_kib / 1024:.1f}MiB "
                    f"available={mem_available_kib / 1024:.1f}MiB "
                    f"swap_free={swap_free_kib / 1024:.1f}MiB "
                    f"tasktrace={trace_count}/{trace_bytes}B"
                )
                last_report = now

            writer.writerow(
                {
                    "timestamp_utc": utc_now(),
                    "elapsed_seconds": f"{elapsed:.6f}",
                    "process_group_rss_kib": rss_kib,
                    "process_count": process_count,
                    "mem_available_kib": mem_available_kib,
                    "swap_free_kib": swap_free_kib,
                    "headroom_kib": headroom_kib,
                    "tasktrace_file_count": trace_count,
                    "tasktrace_bytes": trace_bytes,
                }
            )
            memory_output.flush()

            if headroom_kib < args.min_headroom_mib * 1024:
                low_headroom_samples += 1
            else:
                low_headroom_samples = 0

            if now - last_dmesg_check >= 3.0 and not dmesg_error:
                current_dmesg, current_error = dmesg_snapshot()
                if current_error:
                    dmesg_error = current_error
                else:
                    delta = new_dmesg_lines(dmesg_before, current_dmesg)
                    matches = "\n".join(line for line in delta.splitlines() if OOM_RE.search(line))
                    if matches:
                        observed_kernel_oom = matches
                        kill_reason = "kernel_oom"
                        safe_print(f"[{run_index}/{case_count}] OOM {case_id}; terminating process group")
                        terminate_process_group(process)
                        break
                last_dmesg_check = now

            if low_headroom_samples >= args.guard_samples:
                kill_reason = "memory_guard"
                safe_print(
                    f"[{run_index}/{case_count}] MEMORY_GUARD {case_id}; "
                    f"headroom={headroom_kib / 1024:.1f}MiB for "
                    f"{low_headroom_samples} samples, terminating process group"
                )
                terminate_process_group(process)
                break

            if elapsed >= args.timeout_seconds:
                kill_reason = "timeout"
                safe_print(f"[{run_index}/{case_count}] TIMEOUT {case_id}; terminating process group")
                terminate_process_group(process)
                break
            time.sleep(args.sample_seconds)

        return_code = process.wait()
        reader.join(timeout=30)
        if reader.is_alive():
            terminate_process_group(process)
            raise RuntimeError(f"stdout reader did not terminate for {case_id}")

    end_time = time.monotonic()
    end_timestamp = utc_now()
    dmesg_after, dmesg_after_error = dmesg_snapshot()
    dmesg_after_path.write_text(dmesg_after, encoding="utf-8")
    if not observed_kernel_oom and not dmesg_error and not dmesg_after_error:
        delta = new_dmesg_lines(dmesg_before, dmesg_after)
        observed_kernel_oom = "\n".join(
            line for line in delta.splitlines() if OOM_RE.search(line)
        )
    kernel_oom_path.write_text(observed_kernel_oom, encoding="utf-8")

    trace_count, trace_bytes = tasktrace_state(case_dir)
    console_text = console_log.read_text(encoding="utf-8", errors="replace")
    stderr_text = stderr_log.read_text(encoding="utf-8", errors="replace")
    task_statistics_present = (case_dir / "output" / "task_statistics.csv").is_file()
    status, category, oom_evidence, failure = classify_result(
        return_code=return_code,
        kill_reason=kill_reason,
        console_text=console_text,
        stderr_text=stderr_text,
        kernel_oom_text=observed_kernel_oom,
        task_statistics_present=task_statistics_present,
    )
    time_v_rss = parse_time_max_rss(time_log)
    peak_rss_kib = max(peak_rss_kib, time_v_rss or 0)
    record = {
        "run_index": run_index,
        "case_id": case_id,
        "status": status,
        "failure_category": category,
        "return_code": return_code,
        "start_timestamp_utc": start_timestamp,
        "end_timestamp_utc": end_timestamp,
        "wallclock_seconds": round(end_time - start_time, 6),
        "ub_run_wallclock_seconds": parse_ub_summary_time(console_log),
        "peak_process_rss_kib": peak_rss_kib,
        "time_v_max_rss_kib": time_v_rss,
        "min_mem_available_kib": min_mem_available_kib,
        "min_swap_free_kib": min_swap_free_kib,
        "min_headroom_kib": min_headroom_kib,
        "oom_evidence": oom_evidence,
        "memory_guard_triggered": kill_reason == "memory_guard",
        "timeout_seconds": args.timeout_seconds,
        "simulation_finished_marker": "[run] Simulation finished." in console_text,
        "task_statistics_present": task_statistics_present,
        "tasktrace_file_count": trace_count,
        "tasktrace_bytes": trace_bytes,
        "command": command,
        "attempt_dir": str(attempt_dir.relative_to(REPO_ROOT)),
        "failure": failure,
        "dmesg_error": dmesg_error or dmesg_after_error,
    }
    write_json(status_path, record)
    safe_print(
        f"[{run_index}/{case_count}] END {case_id} status={status} "
        f"wallclock={record['wallclock_seconds']:.3f}s "
        f"peak_rss={peak_rss_kib / 1024:.1f}MiB return_code={return_code}"
    )
    return record


def wait_for_memory_recovery(timeout_seconds: int = 60) -> bool:
    deadline = time.monotonic() + timeout_seconds
    target_kib = RECOVERY_HEADROOM_MIB * 1024
    while time.monotonic() < deadline:
        meminfo = read_meminfo()
        headroom_kib = meminfo["MemAvailable"] + meminfo["SwapFree"]
        if headroom_kib >= target_kib:
            return True
        time.sleep(2)
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout-seconds", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--sample-seconds", type=float, default=DEFAULT_SAMPLE_SECONDS)
    parser.add_argument("--report-seconds", type=float, default=DEFAULT_REPORT_SECONDS)
    parser.add_argument("--min-headroom-mib", type=int, default=DEFAULT_MIN_HEADROOM_MIB)
    parser.add_argument("--guard-samples", type=int, default=DEFAULT_GUARD_SAMPLES)
    parser.add_argument("--attempt-label")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if min(
        args.timeout_seconds,
        args.sample_seconds,
        args.report_seconds,
        args.min_headroom_mib,
        args.guard_samples,
    ) <= 0:
        raise SystemExit("all numeric options must be positive")

    if args.attempt_label and not re.fullmatch(r"[A-Za-z0-9._-]+", args.attempt_label):
        raise SystemExit("--attempt-label may contain only letters, digits, dot, underscore, and dash")

    selected = preflight()
    meminfo = read_meminfo()
    if args.dry_run:
        safe_print(
            f"preflight passed: {len(selected)} cases, serial WSL execution, "
            f"timeout={args.timeout_seconds}s, headroom_guard={args.min_headroom_mib}MiB"
        )
        safe_print(
            f"WSL memory: total={meminfo['MemTotal'] / 1024:.1f}MiB, "
            f"available={meminfo['MemAvailable'] / 1024:.1f}MiB, "
            f"swap_free={meminfo['SwapFree'] / 1024:.1f}MiB"
        )
        for index, item in enumerate(selected, start=1):
            safe_print(f"{index}. {item['case_id']}: {item['command']}")
        return 0

    if args.attempt_label:
        attempt_root = ATTEMPT_ROOT / args.attempt_label
        summary_json = PACKAGE_ROOT / f"execution-summary-{args.attempt_label}.json"
        summary_csv = PACKAGE_ROOT / f"execution-summary-{args.attempt_label}.csv"
    else:
        attempt_root = ATTEMPT_ROOT
        summary_json = SUMMARY_JSON
        summary_csv = SUMMARY_CSV

    if attempt_root.exists() or summary_json.exists() or summary_csv.exists():
        raise FileExistsError("execution artifacts already exist; refusing to overwrite them")

    records: list[dict[str, Any]] = []
    for index, item in enumerate(selected, start=1):
        record = run_case(index, len(selected), item, args, attempt_root)
        records.append(record)
        write_summaries(records, summary_json, summary_csv)
        if index < len(selected) and not wait_for_memory_recovery():
            safe_print("SAFETY_STOP WSL memory did not recover; remaining cases were not started")
            break

    success_count = sum(record["status"] == "success" for record in records)
    oom_count = sum(record["status"] == "oom" for record in records)
    guard_count = sum(record["status"] == "memory_guard" for record in records)
    safe_print(
        f"MATRIX_END executed={len(records)}/{len(selected)} success={success_count} "
        f"oom={oom_count} memory_guard={guard_count}"
    )
    return 0 if success_count == len(selected) else 2


if __name__ == "__main__":
    raise SystemExit(main())
