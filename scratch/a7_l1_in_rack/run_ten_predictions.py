#!/usr/bin/env python3
"""Run TEN=1ns theory predictions for the 20 two-Pod A7 cases."""

from __future__ import annotations

import csv
import json
import os
import shlex
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PACKAGE_ROOT = Path(__file__).resolve().parent
CASES_ROOT = PACKAGE_ROOT / "cases"
REPO_ROOT = PACKAGE_ROOT.parent.parent
TEN_SCRIPT = (
    REPO_ROOT
    / ".codex"
    / "skills"
    / "openusim-theory-validate"
    / "scripts"
    / "ten_phase_model.py"
)

ALGORITHMS = (
    "ar_fullmesh",
    "ar_ring",
    "ar_nhr",
    "ar_nhr_oneshot",
    "ar_rhd",
)
PAYLOADS = (
    ("64KB", 64 * 1024),
    ("256KB", 256 * 1024),
    ("4MB", 4 * 1024 * 1024),
    ("16MB", 16 * 1024 * 1024),
)
RANK_COUNT = 144
TIME_QUANTUM = "1ns"
CAPACITY_SLOTS = 1
RANK_MAPPING = "round-robin"
CASE_TIMEOUT_SECONDS = 2 * 60 * 60
OUTPUT_PROFILES = ("summary", "debug")
OUTPUT_PROFILE = os.environ.get("TEN_OUTPUT_PROFILE", "summary")

RUN_FIELDS = [
    "run_index",
    "case_id",
    "algorithm",
    "payload_label",
    "payload_bytes",
    "predicted_time_ns",
    "wallclock_seconds",
    "status",
    "error_message",
    "return_code",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=RUN_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "run_index": row["run_index"],
                    "case_id": row["case_id"],
                    "algorithm": row["algorithm"],
                    "payload_label": row["payload_label"],
                    "payload_bytes": row["payload_bytes"],
                    "predicted_time_ns": row["predicted_completion_time_ns"],
                    "wallclock_seconds": row["wallclock_seconds"],
                    "status": row["status"],
                    "error_message": row["error_message"],
                    "return_code": row["return_code"],
                }
            )


def case_id(algorithm: str, payload_label: str) -> str:
    return f"a7_l1_in_rack_p2__{algorithm}__{payload_label}"


def read_prediction(output_dir: Path, algorithm: str) -> tuple[float, str, str]:
    summary_path = output_dir / "ten_theory_summary.json"
    if not summary_path.is_file():
        raise FileNotFoundError(f"missing TEN summary: {summary_path}")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    results = [item for item in summary.get("results", []) if item.get("algorithm") == algorithm]
    if len(results) != 1:
        raise ValueError(f"TEN summary has no unique result for {algorithm}")
    result = results[0]
    status = str(result.get("status", "failed"))
    if status != "completed":
        raise ValueError(str(result.get("error") or f"TEN status is {status}"))
    predicted = result.get("total_time_ns")
    if predicted is None:
        raise ValueError("TEN result has no total_time_ns")
    return float(predicted), "success", ""


def run_case(
    run_index: int,
    algorithm: str,
    payload_label: str,
    payload_bytes: int,
) -> dict[str, Any]:
    current_case_id = case_id(algorithm, payload_label)
    case_dir = CASES_ROOT / current_case_id
    output_dir = case_dir / "output"
    required = (case_dir / "node.csv", case_dir / "topology.csv", case_dir / "routing_table.csv")
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"{current_case_id}: missing input files: {', '.join(missing)}")

    output_dir.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        str(TEN_SCRIPT),
        "--case-dir",
        str(case_dir),
        "--mode",
        "phase-dag",
        "--algorithm",
        algorithm,
        "--ranks",
        str(RANK_COUNT),
        "--bytes-per-rank",
        str(payload_bytes),
        "--time-quantum",
        TIME_QUANTUM,
        "--capacity-slots",
        str(CAPACITY_SLOTS),
        "--rank-mapping",
        RANK_MAPPING,
        "--output-profile",
        OUTPUT_PROFILE,
        "--output-dir",
        str(output_dir),
    ]
    resolved_command = shlex.join(command)
    start_timestamp = utc_now()
    start_ns = time.perf_counter_ns()
    completed: subprocess.CompletedProcess[str] | None = None
    status = "failed"
    error_message = ""
    predicted: float | None = None
    try:
        completed = subprocess.run(
            command,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=CASE_TIMEOUT_SECONDS,
        )
        if completed.returncode != 0:
            error_message = (completed.stderr or completed.stdout or "TEN command failed").strip()
        else:
            predicted, status, error_message = read_prediction(output_dir, algorithm)
    except subprocess.TimeoutExpired:
        status = "timeout"
        error_message = f"TEN command exceeded {CASE_TIMEOUT_SECONDS} seconds"
    except (OSError, ValueError, json.JSONDecodeError) as error:
        error_message = str(error)
    finally:
        end_ns = time.perf_counter_ns()
        end_timestamp = utc_now()

    stdout = completed.stdout if completed is not None else ""
    stderr = completed.stderr if completed is not None else ""
    (output_dir / "ten_run.log").write_text(
        "[stdout]\n" + stdout + "\n[stderr]\n" + stderr + "\n",
        encoding="utf-8",
    )
    record = {
        "run_index": run_index,
        "case_id": current_case_id,
        "algorithm": algorithm,
        "payload_label": payload_label,
        "payload_bytes": payload_bytes,
        "rank_count": RANK_COUNT,
        "time_quantum_ns": 1,
        "predicted_completion_time_ns": predicted,
        "wallclock_seconds": (end_ns - start_ns) / 1_000_000_000,
        "start_timestamp_utc": start_timestamp,
        "end_timestamp_utc": end_timestamp,
        "status": status,
        "error_message": error_message,
        "return_code": completed.returncode if completed is not None else None,
        "output_dir": str(output_dir),
        "resolved_command": resolved_command,
        "output_profile": OUTPUT_PROFILE,
    }
    (output_dir / "ten_run_record.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return record


def main() -> int:
    if not TEN_SCRIPT.is_file():
        raise FileNotFoundError(f"TEN script not found: {TEN_SCRIPT}")
    if OUTPUT_PROFILE not in OUTPUT_PROFILES:
        raise ValueError(
            f"TEN_OUTPUT_PROFILE must be one of {', '.join(OUTPUT_PROFILES)}; "
            f"got {OUTPUT_PROFILE!r}"
        )

    records: list[dict[str, Any]] = []
    run_index = 0
    for algorithm in ALGORITHMS:
        for payload_label, payload_bytes in PAYLOADS:
            run_index += 1
            current_case_id = case_id(algorithm, payload_label)
            try:
                record = run_case(run_index, algorithm, payload_label, payload_bytes)
            except (FileNotFoundError, ValueError) as error:
                now = utc_now()
                record = {
                    "run_index": run_index,
                    "case_id": current_case_id,
                    "algorithm": algorithm,
                    "payload_label": payload_label,
                    "payload_bytes": payload_bytes,
                    "rank_count": RANK_COUNT,
                    "time_quantum_ns": 1,
                    "predicted_completion_time_ns": None,
                    "wallclock_seconds": 0.0,
                    "start_timestamp_utc": now,
                    "end_timestamp_utc": now,
                    "status": "failed",
                    "error_message": str(error),
                    "return_code": None,
                    "output_dir": str(CASES_ROOT / current_case_id / "output"),
                    "resolved_command": "",
                    "output_profile": OUTPUT_PROFILE,
                }
            records.append(record)
            write_csv(PACKAGE_ROOT / "ten_wallclock.csv", records)
            write_csv(PACKAGE_ROOT / "ten_prediction_status.csv", records)
            print(
                f"[{run_index:02d}/20] {current_case_id} "
                f"status={record['status']} predicted={record['predicted_completion_time_ns']} "
                f"wallclock={record['wallclock_seconds']:.3f}s",
                flush=True,
            )

    summary = {
        "schema_version": 1,
        "model": "paper-ten-phase-dag",
        "rank_count": RANK_COUNT,
        "time_quantum_ns": 1,
        "capacity_slots": CAPACITY_SLOTS,
        "rank_mapping": RANK_MAPPING,
        "case_count": len(records),
        "success_count": sum(record["status"] == "success" for record in records),
        "failure_count": sum(record["status"] != "success" for record in records),
        "total_wallclock_seconds": sum(float(record["wallclock_seconds"]) for record in records),
        "records": records,
    }
    (PACKAGE_ROOT / "ten_run_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return 0 if summary["failure_count"] == 0 else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (FileNotFoundError, ValueError) as error:
        raise SystemExit(f"error: {error}")
