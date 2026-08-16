#!/usr/bin/env python3
"""Measure TEN and historical UB wall-clock fields without invoking ns-3.

TEN is evaluated once per topology x payload block during package generation and
then copied to the five algorithm cases.  This script repeats those 20 block
evaluations at the 1ns and 0.5ns reporting quanta, writes timing/audit
artifacts, and parses the UB summary log when that historical field exists.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
TEN_TOOL = REPO_ROOT / ".codex/skills/openusim-theory-validate/scripts/ten_phase_model.py"
MATRIX_PATH = PACKAGE_ROOT / "matrix.yaml"
ALGORITHMS = (
    "ar_fullmesh",
    "ar_ring",
    "ar_nhr",
    "ar_nhr_oneshot",
    "ar_rhd",
)
TOPOLOGY_ORDER = ("fullmesh32", "ring32", "ndfm4x8", "clos8l4s", "dragonfly32")
PAYLOAD_ORDER = ("64KB", "256KB", "1MB", "4MB")
QUANTA = ((1.0, "1ns"), (0.5, "0.5ns"))
FROZEN_PREDICTION_COLUMNS = {
    "1ns": "total_time_1ns",
    "0.5ns": "total_time_0_5ns",
}
SUMMARY_UNIT_TO_SECONDS = {"s": 1.0, "ms": 1e-3, "us": 1e-6}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_cases() -> list[dict]:
    matrix = yaml.safe_load(MATRIX_PATH.read_text(encoding="utf-8"))
    cases = matrix.get("cases", [])
    if len(cases) != 100 or len({row["case_id"] for row in cases}) != 100:
        raise ValueError("matrix.yaml must contain exactly 100 unique cases")
    return cases


def ordered_blocks(cases: list[dict]) -> list[dict]:
    by_block: dict[str, list[dict]] = {}
    for row in cases:
        by_block.setdefault(row["block_id"], []).append(row)
    expected = [
        f"{topology}__{payload}"
        for payload in PAYLOAD_ORDER
        for topology in TOPOLOGY_ORDER
    ]
    if list(by_block) != expected:
        raise ValueError(f"matrix block order differs from the fixed order: {list(by_block)}")
    blocks: list[dict] = []
    for block_id in expected:
        rows = by_block[block_id]
        if [row["algorithm"] for row in rows] != list(ALGORITHMS):
            raise ValueError(f"algorithm order differs for {block_id}")
        blocks.append(
            {
                "block_id": block_id,
                "topology": rows[0]["topology"],
                "payload_label": rows[0]["payload_label"],
                "payload_bytes": rows[0]["payload_bytes"],
                "source_case_id": rows[0]["case_id"],
                "source_case_dir": REPO_ROOT / rows[0]["case_dir"],
                "case_ids": [row["case_id"] for row in rows],
            }
        )
    return blocks


def frozen_values(block_id: str, quantum_label: str) -> dict[str, float] | None:
    key = FROZEN_PREDICTION_COLUMNS.get(quantum_label)
    if key is None:
        return None
    prediction_path = PACKAGE_ROOT / "ten-predictions/ten_block_algorithm_rankings.csv"
    values: dict[str, float] = {}
    with prediction_path.open("r", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["block_id"] != block_id:
                continue
            values[row["algorithm"]] = float(row[key])
    if set(values) != set(ALGORITHMS):
        raise ValueError(f"missing frozen prediction values for {block_id} {quantum_label}")
    return values


def summary_metric(log_path: Path, label: str) -> float | None:
    """Read one [summary] wall-clock metric, normalizing s/ms/us to seconds."""
    if not log_path.is_file():
        return None
    with log_path.open("r", encoding="utf-8", errors="replace") as stream:
        text = stream.read()
    match = re.search(
        rf"(?m)^\[[^\]]+\]\s+\[summary\]\s+{re.escape(label)}\s*:\s*"
        rf"([0-9]+(?:\.[0-9]+)?)\s+(s|ms|us)\s*$",
        text,
    )
    if not match:
        return None
    return float(match.group(1)) * SUMMARY_UNIT_TO_SECONDS[match.group(2)]


def historical_ub_metrics(record: dict) -> dict[str, float | None]:
    log_path = PACKAGE_ROOT / record.get("log_path", "")
    return {
        "config": summary_metric(log_path, "config"),
        "run": summary_metric(log_path, "run"),
        "trace": summary_metric(log_path, "trace"),
        "total": summary_metric(log_path, "total"),
    }


def load_approved_reruns() -> dict[str, dict]:
    """Load isolated reruns that repair invalid historical wall-clock fields."""
    reruns: dict[str, dict] = {}
    for path in sorted((PACKAGE_ROOT / "execution-attempts").glob("*/*/attempt-record.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("status") == "completed" and data.get("case_id"):
            reruns[data["case_id"]] = data
    return reruns


def measured_values(path: Path) -> dict[str, float]:
    values: dict[str, float] = {}
    with (path / "ten_algorithm_ranking.csv").open("r", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("status") in {"success", "completed"}:
                values[row["algorithm"]] = float(row["totalTime"])
    return values


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def run() -> None:
    cases = load_cases()
    blocks = ordered_blocks(cases)
    output_root = PACKAGE_ROOT / "analysis/ten-wallclock"
    logs_root = output_root / "logs"
    output_root.mkdir(parents=True, exist_ok=True)
    logs_root.mkdir(parents=True, exist_ok=True)

    records: list[dict] = []
    temp_root = Path(tempfile.mkdtemp(prefix="ten-wallclock-", dir=output_root))
    try:
        for block in blocks:
            case_dir = block["source_case_dir"]
            if not case_dir.is_dir():
                raise FileNotFoundError(case_dir)
            rank_nodes = ",".join(str(value) for value in range(32))
            for quantum, quantum_label in QUANTA:
                temp_output = temp_root / block["block_id"] / quantum_label
                temp_output.mkdir(parents=True, exist_ok=True)
                command = [
                    sys.executable,
                    str(TEN_TOOL),
                    "--case-dir",
                    str(case_dir),
                    "--mode",
                    "phase-dag",
                    "--algorithms",
                    "all",
                    "--ranks",
                    "32",
                    "--bytes-per-rank",
                    str(block["payload_bytes"]),
                    "--time-quantum",
                    str(quantum),
                    "--capacity-slots",
                    "1",
                    "--rank-nodes",
                    rank_nodes,
                    "--rank-mapping",
                    "linear",
                    "--output-dir",
                    str(temp_output),
                ]
                started_utc = utc_now()
                started = time.perf_counter()
                result = subprocess.run(
                    command,
                    cwd=REPO_ROOT,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                elapsed = time.perf_counter() - started
                finished_utc = utc_now()
                log_stem = f"{block['block_id']}__{quantum_label}"
                (logs_root / f"{log_stem}.stdout.log").write_text(result.stdout, encoding="utf-8")
                (logs_root / f"{log_stem}.stderr.log").write_text(result.stderr, encoding="utf-8")

                measured = {}
                frozen_match: bool | str = ""
                output_hash = ""
                status = "failed"
                if result.returncode == 0 and (temp_output / "ten_algorithm_ranking.csv").is_file():
                    measured = measured_values(temp_output)
                    frozen = frozen_values(block["block_id"], quantum_label)
                    frozen_match = "" if frozen is None else measured == frozen
                    output_hash = sha256(temp_output / "ten_algorithm_ranking.csv")
                    if frozen is None:
                        status = "completed_unfrozen_quantum"
                    else:
                        status = "completed" if frozen_match else "completed_output_mismatch"
                records.append(
                    {
                        "block_id": block["block_id"],
                        "topology": block["topology"],
                        "payload_label": block["payload_label"],
                        "payload_bytes": block["payload_bytes"],
                        "source_case_id": block["source_case_id"],
                        "case_ids": ";".join(block["case_ids"]),
                        "time_quantum_ns": quantum,
                        "time_quantum_label": quantum_label,
                        "status": status,
                        "return_code": result.returncode,
                        "elapsed_seconds": round(elapsed, 6),
                        "started_utc": started_utc,
                        "finished_utc": finished_utc,
                        "frozen_prediction_match": frozen_match,
                        "ranking_sha256": output_hash,
                        "command": subprocess.list2cmdline(command),
                    }
                )
                print(
                    f"{block['block_id']} {quantum_label}: {status} {elapsed:.3f}s",
                    flush=True,
                )
    finally:
        shutil.rmtree(temp_root, ignore_errors=False)

    csv_path = output_root / "ten_wallclock_records.csv"
    write_csv(csv_path, records)
    approved_reruns = load_approved_reruns()
    elapsed_values = [
        float(row["elapsed_seconds"])
        for row in records
        if row["status"].startswith("completed")
    ]
    manifest = {
        "schema_version": 1,
        "measurement": "TEN program wall-clock only",
        "simulation_invoked": False,
        "measurement_scope": "one invocation per topology x payload block and time quantum",
        "block_count": len(blocks),
        "record_count": len(records),
        "quantum_labels": [label for _, label in QUANTA],
        "approved_rerun_count": len(approved_reruns),
        "approved_rerun_case_ids": sorted(approved_reruns),
        "status_counts": {
            status: sum(1 for row in records if row["status"] == status)
            for status in sorted({row["status"] for row in records})
        },
        "elapsed_seconds": {
            "total": round(sum(elapsed_values), 6),
            "mean": round(sum(elapsed_values) / len(elapsed_values), 6) if elapsed_values else None,
            "minimum": min(elapsed_values) if elapsed_values else None,
            "maximum": max(elapsed_values) if elapsed_values else None,
        },
        "records_csv": str(csv_path.relative_to(PACKAGE_ROOT)).replace("\\", "/"),
        "logs_directory": str(logs_root.relative_to(PACKAGE_ROOT)).replace("\\", "/"),
        "frozen_prediction_source": "ten-predictions/ten_block_algorithm_rankings.csv",
        "frozen_prediction_check": {
            "checked_quantum_labels": [
                label for _, label in QUANTA if label in FROZEN_PREDICTION_COLUMNS
            ],
            "unfrozen_quantum_labels": [
                label for _, label in QUANTA if label not in FROZEN_PREDICTION_COLUMNS
            ],
        },
        "note": (
            "These are host execution times for the TEN evaluator, not TEN total_time_ns "
            "and not UB task completion time. The 32-rank primary quantum is 1ns and the "
            "0.5ns run is the convergence wall-clock check; both are present in the frozen "
            "prediction CSV."
        ),
    }
    (output_root / "ten_wallclock_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    ub_by_case = {}
    for path in sorted((PACKAGE_ROOT / "execution-records").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        ub_by_case[data["case_id"]] = data
    block_records = {(row["block_id"], row["time_quantum_label"]): row for row in records}
    wallclock_rows = []
    for row in cases:
        ten_records = {
            label: block_records[(row["block_id"], label)]
            for _, label in QUANTA
        }
        ub = ub_by_case.get(row["case_id"], {})
        rerun = approved_reruns.get(row["case_id"])
        if rerun:
            ub_metrics = {
                "config": float(rerun["config_wallclock_seconds"]),
                "run": float(rerun["ub_run_wallclock_seconds"]),
                "trace": float(rerun["ub_trace_wallclock_seconds"]),
                "total": float(rerun["ub_program_total_wallclock_seconds"]),
            }
            ub_run_status = "measured_from_approved_rerun"
            ub_run_source = rerun.get("attempt_id", "approved_rerun")
            ub_program_total = ub_metrics["total"]
        else:
            ub_metrics = (
                historical_ub_metrics(ub)
                if ub
                else {key: None for key in ("config", "run", "trace", "total")}
            )
            ub_run_status = (
                "measured_from_summary_log" if ub_metrics["run"] is not None else "not_recorded_historical"
            )
            ub_run_source = "historical_summary_log" if ub_metrics["run"] is not None else ""
            ub_program_total = ub_metrics["total"]
        ub_run = ub_metrics["run"]
        ub_case_total = ub.get("elapsed_seconds", "")
        wallclock_rows.append(
            {
                "case_id": row["case_id"],
                "topology": row["topology"],
                "algorithm": row["algorithm"],
                "payload_label": row["payload_label"],
                "payload_bytes": row["payload_bytes"],
                "ten_wallclock_1ns_seconds": ten_records["1ns"]["elapsed_seconds"],
                "ten_wallclock_0_5ns_seconds": ten_records["0.5ns"]["elapsed_seconds"],
                "ten_wallclock_scope": "block-invocation-shared-by-five-algorithm-cases",
                "ub_run_wallclock_seconds": round(ub_run, 6) if ub_run is not None else "",
                "ub_run_wallclock_status": ub_run_status,
                "ub_run_wallclock_source": ub_run_source,
                "ub_run_wallclock_scope": "ns-3-run-summary-only",
                "ub_config_wallclock_seconds": (
                    round(ub_metrics["config"], 6) if ub_metrics["config"] is not None else ""
                ),
                "ub_trace_wallclock_seconds": (
                    round(ub_metrics["trace"], 6) if ub_metrics["trace"] is not None else ""
                ),
                "ub_program_total_wallclock_seconds": (
                    round(ub_program_total, 6) if ub_program_total is not None else ""
                ),
                "ub_rerun_attempt_id": rerun.get("attempt_id", "") if rerun else "",
                "ub_case_total_wallclock_seconds": ub_case_total,
                "ub_case_total_wallclock_status": ub.get("status", "skipped_or_not_completed"),
                "ub_case_total_wallclock_scope": "serial-runner-case-invocation-includes-config-run-trace",
                # Compatibility aliases for consumers of the pre-alignment CSV.
                "ub_wallclock_seconds": ub_case_total,
                "ub_wallclock_status": ub.get("status", "skipped_or_not_completed"),
                "ub_started_utc": ub.get("started_utc", ""),
                "ub_finished_utc": ub.get("finished_utc", ""),
                "ub_wallclock_scope": "case-invocation-includes-config-run-trace",
            }
        )
    write_csv(output_root / "wallclock_comparison.csv", wallclock_rows)
    print(f"Wrote {csv_path}")
    print(f"Wrote {output_root / 'ten_wallclock_manifest.json'}")
    print(f"Wrote {output_root / 'wallclock_comparison.csv'}")


if __name__ == "__main__":
    run()
