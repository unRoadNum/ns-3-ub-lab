#!/usr/bin/env python3
"""Run the 20 prepared A7 cases through the independent TEN phase-DAG model."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from case_matrix import (
    ALGORITHMS,
    PAYLOADS,
    RANK_COUNT,
    RANK_MAPPING,
    TOPOLOGY_ID,
    case_id,
)


SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
CASES_ROOT = SCRIPT_DIR / "cases"
TEN_SCRIPT = REPO_ROOT / ".codex" / "skills" / "openusim-theory-validate" / "scripts" / "ten_phase_model.py"
WALLCLOCK_PATH = SCRIPT_DIR / "ten_wallclock.csv"
TIME_QUANTUM = "1ns"
CAPACITY_SLOTS = 1
POLL_INTERVAL_SECONDS = 0.05
OUTPUT_PROFILES = ("summary", "debug")
OUTPUT_PROFILE = os.environ.get("TEN_OUTPUT_PROFILE", "summary")
FIELDS = [
    "matrix_order",
    "case_id",
    "algorithm",
    "payload_bytes",
    "predicted_time_ns",
    "wallclock_seconds",
    "start_timestamp_utc",
    "end_timestamp_utc",
    "status",
    "error_message",
    "return_code",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def safe_print(message: str) -> None:
    try:
        print(message, flush=True)
    except OSError:
        # A detached runner may outlive the shell that launched it.
        pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def input_hashes(case_dir: Path) -> dict[str, str]:
    file_names = ("node.csv", "topology.csv", "routing_table.csv", "traffic.csv", "network_attribute.txt")
    hashes = {name: sha256_file(case_dir / name) for name in file_names}
    bundle = hashlib.sha256()
    for name in file_names:
        bundle.update(name.encode("utf-8"))
        bundle.update(hashes[name].encode("ascii"))
    return {
        "input_snapshot_hash": bundle.hexdigest(),
        "topology_hash": hashes["topology.csv"],
        "route_hash": hashes["routing_table.csv"],
        "traffic_hash": hashes["traffic.csv"],
    }


def write_records(records: list[dict[str, object]]) -> None:
    with WALLCLOCK_PATH.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        for record in records:
            writer.writerow(
                {
                    "matrix_order": record["matrix_order"],
                    "case_id": record["case_id"],
                    "algorithm": record["algorithm"],
                    "payload_bytes": record["payload_bytes"],
                    "predicted_time_ns": record["ten_predicted_completion_time_ns"],
                    "wallclock_seconds": record["ten_wallclock_seconds"],
                    "start_timestamp_utc": record["start_timestamp_utc"],
                    "end_timestamp_utc": record["end_timestamp_utc"],
                    "status": record["status"],
                    "error_message": record["error_message"],
                    "return_code": record["return_code"],
                }
            )


def run_case(run_index: int, matrix_order: int, algorithm: str, payload_name: str, payload_bytes: int) -> dict[str, object]:
    current_case_id = case_id(algorithm, payload_name)
    case_dir = CASES_ROOT / current_case_id
    output_dir = case_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / "ten_run.log"
    hashes = input_hashes(case_dir)
    relative_script = TEN_SCRIPT.relative_to(REPO_ROOT).as_posix()
    relative_output = output_dir.relative_to(SCRIPT_DIR).as_posix()
    args = [
        "--case-dir",
        str(case_dir),
        "--mode",
        "phase-dag",
        "--algorithm",
        algorithm,
        "--ranks",
        str(RANK_COUNT),
        "--bytes-per-rank",
        payload_name,
        "--time-quantum",
        TIME_QUANTUM,
        "--capacity-slots",
        str(CAPACITY_SLOTS),
        "--rank-mapping",
        RANK_MAPPING,
        "--output-profile",
        OUTPUT_PROFILE,
    ]
    manifest_command = "python " + shlex.join([relative_script, *args])
    command = [sys.executable, str(TEN_SCRIPT), *args]
    resolved_command = shlex.join(command)
    start_timestamp = utc_now()
    start_ns = time.perf_counter_ns()
    safe_print(f"[{run_index:02d}/20] START {current_case_id}")

    return_code: int | None = None
    error_message = ""
    status = "failed"
    predicted: float | None = None
    last_notice_ns = start_ns
    try:
        with log_path.open("w", encoding="utf-8") as log_file:
            process = subprocess.Popen(
                command,
                cwd=REPO_ROOT,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                text=True,
            )
            while True:
                return_code = process.poll()
                now_ns = time.perf_counter_ns()
                if return_code is not None:
                    break
                if now_ns - last_notice_ns >= 30_000_000_000:
                    elapsed = (now_ns - start_ns) / 1_000_000_000
                    safe_print(
                        f"[{run_index:02d}/20] RUNNING {current_case_id} "
                        f"wallclock={elapsed:.1f}s"
                    )
                    last_notice_ns = now_ns
                time.sleep(POLL_INTERVAL_SECONDS)

        if return_code == 0:
            summary_path = output_dir / "ten_theory_summary.json"
            required = (
                "ten_phase_model_manifest.json",
                "ten_theory_summary.json",
                "ten_phase_results.csv",
                "ten_algorithm_ranking.csv",
            )
            missing = [name for name in required if not (output_dir / name).is_file()]
            if missing:
                error_message = "missing TEN artifacts: " + ", ".join(missing)
            elif not summary_path.is_file():
                error_message = "missing ten_theory_summary.json"
            else:
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
                results = [result for result in summary.get("results", []) if result.get("algorithm") == algorithm]
                if len(results) != 1:
                    error_message = "TEN summary does not contain exactly one requested algorithm"
                elif results[0].get("status") != "completed":
                    error_message = str(results[0].get("error") or "TEN evaluator did not complete")
                else:
                    predicted = float(results[0]["total_time_ns"])
                    status = "success"
        if return_code != 0 and not error_message:
            log_text = log_path.read_text(encoding="utf-8", errors="replace").strip()
            error_message = log_text[-2000:] if log_text else "TEN command failed"
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as error:
        error_message = str(error)
    end_ns = time.perf_counter_ns()
    end_timestamp = utc_now()
    wallclock_seconds = (end_ns - start_ns) / 1_000_000_000
    record = {
        "run_index": run_index,
        "matrix_order": matrix_order,
        "case_id": current_case_id,
        "block_id": f"{TOPOLOGY_ID}__{payload_name}",
        "topology": TOPOLOGY_ID,
        "algorithm": algorithm,
        "payload_bytes": payload_bytes,
        "time_quantum_ns": 1,
        "ten_predicted_completion_time_ns": predicted,
        "ten_wallclock_seconds": wallclock_seconds,
        "start_timestamp_utc": start_timestamp,
        "end_timestamp_utc": end_timestamp,
        "status": status,
        "error_message": error_message,
        **hashes,
        "output_dir": relative_output,
        "manifest_command": manifest_command,
        "resolved_command": resolved_command,
        "return_code": return_code,
        "output_profile": OUTPUT_PROFILE,
    }
    (output_dir / "ten_run_record.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    safe_print(
        f"[{run_index:02d}/20] END {current_case_id} status={status} "
        f"predicted={predicted}ns wallclock={wallclock_seconds:.3f}s"
    )
    return record


def main() -> int:
    if OUTPUT_PROFILE not in OUTPUT_PROFILES:
        raise ValueError(
            f"TEN_OUTPUT_PROFILE must be one of {', '.join(OUTPUT_PROFILES)}; "
            f"got {OUTPUT_PROFILE!r}"
        )
    records: list[dict[str, object]] = []
    matrix_order = 0
    started_at = utc_now()
    for algorithm in ALGORITHMS:
        for payload_name, payload_bytes in PAYLOADS:
            matrix_order += 1
            record = run_case(matrix_order, matrix_order, algorithm, payload_name, payload_bytes)
            records.append(record)
            write_records(records)
    finished_at = utc_now()
    write_records(records)
    success_count = sum(record["status"] == "success" for record in records)
    safe_print(f"TEN matrix complete: {success_count}/20 successful")
    safe_print(f"started_at_utc={started_at}")
    safe_print(f"finished_at_utc={finished_at}")
    return 0 if success_count == len(records) else 2


if __name__ == "__main__":
    raise SystemExit(main())
