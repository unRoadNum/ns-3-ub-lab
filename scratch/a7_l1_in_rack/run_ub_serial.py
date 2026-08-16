#!/usr/bin/env python3
"""Run the 20 A7 cases serially with a single UB/MTP thread.

Cases with a strong timeout signal from the existing 256-rank reference run
are deliberately scheduled after the lower-risk cases.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from case_matrix import ALGORITHMS, PAYLOADS, TOPOLOGY_ID, case_id


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
CASE_ROOT = SCRIPT_DIR / "cases"
RESULT_ROOT = SCRIPT_DIR / "ub_results_mtp1"
WALLCLOCK_PATH = SCRIPT_DIR / "ub_wallclock_mtp1.csv"
MANIFEST_PATH = SCRIPT_DIR / "ub_run_manifest.json"
NS3_PATH = REPO_ROOT / "ns3"
UB_BINARY_PATH = REPO_ROOT / "build" / "scratch" / "ns3.44-ub-quick-example"
TRACE_PARSER_PATH = REPO_ROOT / "scratch" / "ns-3-ub-tools" / "trace_analysis" / "parse_trace.py"
# These are conservative risk candidates, not guaranteed outcomes. The current
# p2 TEN=1ns results put fullmesh/16MB and fullmesh/4MB at the top of the
# modeled completion-time range; an analogous ring256 NHR/16MB case also
# timed out in the existing UB reference run. RHD/16MB has a high TEN estimate
# but completed in the analogous reference run, so it remains a watch case.
PREDICTED_TIMEOUT_CASES = (
    case_id("ar_fullmesh", "16MB"),
    case_id("ar_fullmesh", "4MB"),
    case_id("ar_nhr", "16MB"),
)
PREDICTED_TIMEOUT_BASIS = (
    "Current p2 TEN=1ns predictions and the existing ring256 UB reference "
    "timeout for ar_nhr/16MB indicate a conservative high-risk tail. The "
    "three cases are moved last; this is an execution-order hint, not a "
    "guarantee that they will time out."
)
MTP_THREADS = 1
DEPENDENCY_VISIBILITY_DELAY = "0ns"
RNG_RUN = 10
DEFAULT_TIMEOUT_SECONDS = 7200
FIELDS = [
    "run_index",
    "matrix_order",
    "case_id",
    "algorithm",
    "payload",
    "payload_bytes",
    "timeout_risk",
    "risk_basis",
    "mtp_threads",
    "dependency_visibility_delay",
    "rng_run",
    "timeout_seconds",
    "ub_run_wallclock_seconds",
    "case_total_wallclock_seconds",
    "start_timestamp_utc",
    "end_timestamp_utc",
    "status",
    "return_code",
    "simulation_finished_marker",
    "task_statistics_present",
    "result_dir",
    "console_log",
    "stderr_log",
    "progress_warning_log",
    "command",
    "error_message",
]
TIME_RE = re.compile(r"\[summary\]\s+(run|total)\s*:\s*([0-9]+(?:\.[0-9]+)?)\s+(us|ms|s)")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def safe_print(message: str) -> None:
    try:
        print(message, flush=True)
    except OSError:
        pass


def time_to_seconds(value: float, unit: str) -> float:
    return value / 1_000_000 if unit == "us" else value / 1_000 if unit == "ms" else value


def read_summary_times(console_log: Path) -> dict[str, float]:
    values: dict[str, float] = {}
    if not console_log.is_file():
        return values
    text = console_log.read_text(encoding="utf-8", errors="replace")
    for match in TIME_RE.finditer(text):
        values[match.group(1)] = time_to_seconds(float(match.group(2)), match.group(3))
    return values


def terminate_process_tree(process: subprocess.Popen[bytes], grace_seconds: int = 30) -> None:
    if process.poll() is not None:
        return
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        deadline = time.monotonic() + grace_seconds
        while process.poll() is None and time.monotonic() < deadline:
            time.sleep(1)
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    else:
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    try:
        process.wait(timeout=grace_seconds)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def filter_runtime_output(
    stdout_pipe: object,
    console_log: Path,
    warning_log: Path,
    errors: list[str],
) -> None:
    warning_written = False

    def write_line(output_file: object, raw_line: bytes) -> None:
        nonlocal warning_written
        text = raw_line.decode("utf-8", errors="replace")
        if "Simulation time progress:" in text:
            if "WARNING" in text and not warning_written:
                warning_log.write_text(text + "\n", encoding="utf-8")
                warning_written = True
            return
        output_file.write(text + "\n")
        output_file.flush()

    try:
        with console_log.open("w", encoding="utf-8", newline="") as output_file:
            buffer = b""
            while True:
                chunk = os.read(stdout_pipe.fileno(), 64 * 1024)
                if not chunk:
                    break
                buffer += chunk.replace(b"\r", b"\n")
                lines = buffer.split(b"\n")
                buffer = lines.pop()
                for raw_line in lines:
                    write_line(output_file, raw_line)
            if buffer:
                write_line(output_file, buffer)
    except OSError as error:
        errors.append(str(error))


def write_records(records: list[dict[str, object]]) -> None:
    WALLCLOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with WALLCLOCK_PATH.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_case_command(case_id: str) -> list[str]:
    case_rel = f"scratch/a7_l1_in_rack/cases/{case_id}"
    app_args = (
        f"scratch/ub-quick-example --case-path={case_rel} "
        f"--mtp-threads={MTP_THREADS} "
        f"--dependency-visibility-delay={DEPENDENCY_VISIBILITY_DELAY} "
        f"--RngRun={RNG_RUN}"
    )
    return [sys.executable, str(NS3_PATH), "run", "--no-build", app_args]


def preflight_runtime() -> None:
    if os.name != "posix":
        raise RuntimeError("run_ub_serial.py must be executed inside WSL")
    os_release = Path("/proc/sys/kernel/osrelease")
    kernel_text = os_release.read_text(encoding="utf-8", errors="replace").lower()
    if "microsoft" not in kernel_text and "wsl" not in kernel_text:
        raise RuntimeError("run_ub_serial.py requires a WSL kernel")
    if sys.version_info < (3, 12):
        raise RuntimeError(f"Python 3.12 or newer is required, found {sys.version.split()[0]}")
    if shutil.which("python3") is None:
        raise RuntimeError("python3 is required for UB trace parsing")
    if not NS3_PATH.is_file():
        raise FileNotFoundError(f"missing ns3 launcher: {NS3_PATH}")
    if not UB_BINARY_PATH.is_file() or not os.access(UB_BINARY_PATH, os.X_OK):
        raise FileNotFoundError(f"missing executable release UB binary: {UB_BINARY_PATH}")
    if not TRACE_PARSER_PATH.is_file():
        raise FileNotFoundError(f"missing UB trace parser: {TRACE_PARSER_PATH}")


def validate_trace_configuration(case_id: str, case_dir: Path) -> None:
    expected = {
        "UB_TRACE_ENABLE": "true",
        "UB_TASK_TRACE_ENABLE": "true",
        "UB_PACKET_TRACE_ENABLE": "false",
        "UB_PORT_TRACE_ENABLE": "false",
        "UB_QUEUE_TRACE_ENABLE": "false",
        "UB_PARSE_TRACE_ENABLE": "true",
        "UB_RECORD_PKT_TRACE": "false",
    }
    actual: dict[str, str] = {}
    for line in (case_dir / "network_attribute.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "global" and parts[1] in expected:
            actual[parts[1]] = parts[2].strip('"')
    if actual != expected:
        raise ValueError(f"{case_id}: trace configuration mismatch: {actual}")


def preflight_case_inputs() -> list[tuple[str, str, int]]:
    preflight_runtime()
    required = ("node.csv", "topology.csv", "routing_table.csv", "traffic.csv", "network_attribute.txt")
    cases: list[tuple[str, str, int]] = []
    for algorithm in ALGORITHMS:
        for payload, payload_bytes in PAYLOADS:
            current_case_id = case_id(algorithm, payload)
            case_dir = CASE_ROOT / current_case_id
            if not case_dir.is_dir():
                raise FileNotFoundError(f"missing case directory: {case_dir}")
            missing = [name for name in required if not (case_dir / name).is_file()]
            if missing:
                raise FileNotFoundError(
                    f"{current_case_id}: missing {', '.join(missing)}"
                )
            empty = [name for name in required if (case_dir / name).stat().st_size == 0]
            if empty:
                raise ValueError(
                    f"{current_case_id}: empty input files: {', '.join(empty)}"
                )
            validate_trace_configuration(current_case_id, case_dir)
            cases.append((current_case_id, payload, payload_bytes))
    return cases


def timeout_risk(case_id: str) -> tuple[str, str]:
    if case_id in PREDICTED_TIMEOUT_CASES:
        return "predicted-timeout", PREDICTED_TIMEOUT_BASIS
    return "lower-risk", ""


def order_cases(cases: list[tuple[str, str, int]]) -> list[tuple[str, str, int]]:
    case_ids = [case_id for case_id, _, _ in cases]
    available = set(case_ids)
    expected = set(PREDICTED_TIMEOUT_CASES)
    missing = expected - available
    if missing:
        raise ValueError(
            "predicted timeout cases are missing from the prepared matrix: "
            + ", ".join(sorted(missing))
        )
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("duplicate case IDs in prepared matrix")
    lower_risk = [case for case in cases if case[0] not in expected]
    high_risk = [
        case
        for case_id in PREDICTED_TIMEOUT_CASES
        for case in cases
        if case[0] == case_id
    ]
    return lower_risk + high_risk


def run_case(
    run_index: int,
    matrix_order: int,
    case_id: str,
    payload: str,
    payload_bytes: int,
    timeout_seconds: int,
) -> dict[str, object]:
    result_dir = RESULT_ROOT / case_id
    result_dir.mkdir(parents=True, exist_ok=True)
    console_log = result_dir / "console.log"
    stderr_log = result_dir / "stderr.log"
    warning_log = result_dir / "progress-warning-sample.log"
    command = build_case_command(case_id)
    command_text = shlex.join(command)
    (result_dir / "command.txt").write_text(command_text + "\n", encoding="utf-8")
    start_timestamp = utc_now()
    start_ns = time.perf_counter_ns()
    timed_out = False
    return_code: int | None = None
    process: subprocess.Popen[bytes] | None = None
    reader_errors: list[str] = []
    reader_thread: threading.Thread | None = None
    risk, risk_basis = timeout_risk(case_id)
    safe_print(
        f"[{run_index:02d}/20] START {case_id} "
        f"risk={risk} mtp_threads={MTP_THREADS} timeout={timeout_seconds}s"
    )
    try:
        with stderr_log.open("wb") as stderr_file:
            process = subprocess.Popen(
                command,
                cwd=REPO_ROOT,
                stdout=subprocess.PIPE,
                stderr=stderr_file,
                start_new_session=(os.name == "posix"),
            )
            if process.stdout is None:
                raise OSError("failed to open UB stdout pipe")
            reader_thread = threading.Thread(
                target=filter_runtime_output,
                args=(process.stdout, console_log, warning_log, reader_errors),
                name=f"ub-output-{run_index}",
            )
            reader_thread.start()
            last_notice_ns = start_ns
            while process.poll() is None:
                now_ns = time.perf_counter_ns()
                elapsed = (now_ns - start_ns) / 1_000_000_000
                if now_ns - last_notice_ns >= 30_000_000_000:
                    log_size = console_log.stat().st_size if console_log.exists() else 0
                    safe_print(
                        f"[{run_index:02d}/20] RUNNING {case_id} "
                        f"wallclock={elapsed:.1f}s console_bytes={log_size}"
                    )
                    last_notice_ns = now_ns
                if elapsed >= timeout_seconds:
                    timed_out = True
                    safe_print(
                        f"[{run_index:02d}/20] TIMEOUT {case_id}; terminating process tree",
                    )
                    terminate_process_tree(process)
                    break
                time.sleep(5)
            return_code = process.wait()
            reader_thread.join(timeout=30)
            if reader_thread.is_alive():
                reader_errors.append("stdout filter did not exit within 30 seconds")
    except OSError as error:
        error_message = str(error)
    else:
        error_message = ""

    end_ns = time.perf_counter_ns()
    end_timestamp = utc_now()
    total_wallclock = (end_ns - start_ns) / 1_000_000_000
    summary_times = read_summary_times(console_log)
    log_text = console_log.read_text(encoding="utf-8", errors="replace") if console_log.is_file() else ""
    finished_marker = "[run] Simulation finished." in log_text
    task_statistics = (CASE_ROOT / case_id / "output" / "task_statistics.csv").is_file()
    if timed_out:
        status = "timeout"
    elif return_code != 0:
        status = "failed"
        if not error_message:
            error_message = (stderr_log.read_text(encoding="utf-8", errors="replace") or log_text)[-4000:]
    elif "run" not in summary_times or not finished_marker:
        status = "incomplete"
        error_message = "missing UB completion marker or [summary] run"
    elif not task_statistics:
        status = "incomplete"
        error_message = "missing output/task_statistics.csv"
    elif reader_errors:
        status = "incomplete"
        error_message = "; ".join(reader_errors)
    else:
        status = "success"

    record: dict[str, object] = {
        "run_index": run_index,
        "matrix_order": matrix_order,
        "case_id": case_id,
        "algorithm": case_id.split("__")[1],
        "payload": payload,
        "payload_bytes": payload_bytes,
        "timeout_risk": risk,
        "risk_basis": risk_basis,
        "mtp_threads": MTP_THREADS,
        "dependency_visibility_delay": DEPENDENCY_VISIBILITY_DELAY,
        "rng_run": RNG_RUN,
        "timeout_seconds": timeout_seconds,
        "ub_run_wallclock_seconds": summary_times.get("run"),
        "case_total_wallclock_seconds": total_wallclock,
        "start_timestamp_utc": start_timestamp,
        "end_timestamp_utc": end_timestamp,
        "status": status,
        "return_code": return_code,
        "simulation_finished_marker": finished_marker,
        "task_statistics_present": task_statistics,
        "result_dir": str(result_dir.relative_to(SCRIPT_DIR)).replace("\\", "/"),
        "console_log": str(console_log.relative_to(SCRIPT_DIR)).replace("\\", "/"),
        "stderr_log": str(stderr_log.relative_to(SCRIPT_DIR)).replace("\\", "/"),
        "progress_warning_log": str(warning_log.relative_to(SCRIPT_DIR)).replace("\\", "/"),
        "command": command_text,
        "error_message": error_message,
    }
    write_json(result_dir / "status.json", record)
    safe_print(
        f"[{run_index:02d}/20] END {case_id} status={status} "
        f"risk={risk} "
        f"ub_run={summary_times.get('run')}s total_wallclock={total_wallclock:.3f}s "
        f"return_code={return_code}"
    )
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout-seconds", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.timeout_seconds <= 0:
        raise SystemExit("--timeout-seconds must be positive")
    matrix_cases = preflight_case_inputs()
    cases = order_cases(matrix_cases)
    matrix_order = {case_id: index for index, (case_id, _, _) in enumerate(matrix_cases, start=1)}
    if args.dry_run:
        first_command = shlex.join(build_case_command(cases[0][0]))
        last_command = shlex.join(build_case_command(cases[-1][0]))
        safe_print(
            f"UB preflight passed: {len(cases)} cases, mtp_threads={MTP_THREADS}, "
            f"timeout={args.timeout_seconds}s, execution=serial"
        )
        safe_print("predicted_timeout_cases=" + ", ".join(PREDICTED_TIMEOUT_CASES))
        safe_print("execution_order=" + ", ".join(case_id for case_id, _, _ in cases))
        safe_print(f"first_command={first_command}")
        safe_print(f"last_command={last_command}")
        return 0
    RESULT_ROOT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": 1,
        "topology": TOPOLOGY_ID,
        "case_count": len(cases),
        "algorithms": list(ALGORITHMS),
        "payloads": [{"name": name, "bytes": value} for name, value in PAYLOADS],
        "case_order_policy": "matrix order with predicted timeout candidates moved to the end",
        "predicted_timeout_cases": list(PREDICTED_TIMEOUT_CASES),
        "predicted_timeout_basis": PREDICTED_TIMEOUT_BASIS,
        "mtp_threads": MTP_THREADS,
        "dependency_visibility_delay": DEPENDENCY_VISIBILITY_DELAY,
        "rng_run": RNG_RUN,
        "timeout_seconds": args.timeout_seconds,
        "execution_mode": "serial",
        "command_runner": str(Path(__file__).relative_to(REPO_ROOT)).replace("\\", "/"),
        "simulation_executed": False,
        "created_at_utc": utc_now(),
        "cases": [case_id for case_id, _, _ in cases],
        "matrix_cases": [case_id for case_id, _, _ in matrix_cases],
    }
    write_json(MANIFEST_PATH, manifest)
    records: list[dict[str, object]] = []
    for run_index, (case_id, payload, payload_bytes) in enumerate(cases, start=1):
        record = run_case(
            run_index,
            matrix_order[case_id],
            case_id,
            payload,
            payload_bytes,
            args.timeout_seconds,
        )
        records.append(record)
        write_records(records)
    manifest["simulation_executed"] = True
    manifest["finished_at_utc"] = utc_now()
    write_json(MANIFEST_PATH, manifest)
    success_count = sum(record["status"] == "success" for record in records)
    timeout_count = sum(record["status"] == "timeout" for record in records)
    safe_print(
        f"UB matrix complete: {success_count}/20 successful, "
        f"{timeout_count} timeout, {len(records) - success_count - timeout_count} other failures"
    )
    return 0 if success_count == len(records) else 2


if __name__ == "__main__":
    raise SystemExit(main())
