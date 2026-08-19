#!/usr/bin/env python3
"""Aggregate independent TEN case wall-clock records and historical UB fields.

Package generation executes one TEN process for the algorithm belonging to each
case, at both the 1ns primary quantum and the 0.5ns convergence quantum.  Each
case-local ``ten_wallclock_record.json`` is collected here without invoking TEN
again.  The script also parses historical UB summary logs when that field exists.
"""

from __future__ import annotations

import csv
import json
import re
import shutil
from pathlib import Path

import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
MATRIX_PATH = PACKAGE_ROOT / "matrix.yaml"
QUANTA = ((1.0, "1ns"), (0.5, "0.5ns"))
SUMMARY_UNIT_TO_SECONDS = {"s": 1.0, "ms": 1e-3, "us": 1e-6}


def load_cases() -> list[dict]:
    matrix = yaml.safe_load(MATRIX_PATH.read_text(encoding="utf-8"))
    cases = matrix.get("cases", [])
    if len(cases) != 100 or len({row["case_id"] for row in cases}) != 100:
        raise ValueError("matrix.yaml must contain exactly 100 unique cases")
    return cases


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


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def run() -> None:
    cases = load_cases()
    output_root = PACKAGE_ROOT / "analysis/ten-wallclock"
    logs_root = output_root / "logs"
    output_root.mkdir(parents=True, exist_ok=True)
    if logs_root.exists():
        shutil.rmtree(logs_root)
    logs_root.mkdir(parents=True, exist_ok=True)

    records: list[dict] = []
    for row in cases:
        case_dir = REPO_ROOT / row["case_dir"]
        for _, quantum_label in QUANTA:
            record_path = case_dir / "output/ten" / quantum_label / "ten_wallclock_record.json"
            if record_path.is_file():
                record = json.loads(record_path.read_text(encoding="utf-8"))
            else:
                record = {
                    "status": "missing_record",
                    "return_code": "",
                    "elapsed_seconds": "",
                    "started_utc": "",
                    "finished_utc": "",
                    "ranking_sha256": "",
                    "command": "",
                }
            record.update(
                {
                    "case_id": row["case_id"],
                    "block_id": row["block_id"],
                    "topology": row["topology"],
                    "algorithm": row["algorithm"],
                    "payload_label": row["payload_label"],
                    "payload_bytes": row["payload_bytes"],
                    "time_quantum_label": quantum_label,
                    "evaluation_scope": "case-invocation-independent-algorithm",
                }
            )
            source_stdout = case_dir / "output/ten" / quantum_label / "ten_command.stdout.log"
            source_stderr = case_dir / "output/ten" / quantum_label / "ten_command.stderr.log"
            log_stem = f"{row['case_id']}__{quantum_label}"
            if source_stdout.is_file():
                shutil.copy2(source_stdout, logs_root / f"{log_stem}.stdout.log")
            if source_stderr.is_file():
                shutil.copy2(source_stderr, logs_root / f"{log_stem}.stderr.log")
            records.append(record)
            print(
                f"{row['case_id']} {quantum_label}: {record['status']} "
                f"{record.get('elapsed_seconds', '')}s",
                flush=True,
            )

    csv_path = output_root / "ten_wallclock_records.csv"
    write_csv(csv_path, records)
    case_csv_path = output_root / "ten_case_wallclock_records.csv"
    write_csv(case_csv_path, records)
    approved_reruns = load_approved_reruns()
    elapsed_values = [
        float(row["elapsed_seconds"])
        for row in records
        if str(row.get("status", "")).startswith("success")
    ]
    status_counts = {
        status: sum(1 for row in records if row.get("status") == status)
        for status in sorted({row.get("status", "") for row in records})
    }
    manifest = {
        "schema_version": 2,
        "measurement": "TEN program wall-clock only",
        "simulation_invoked": False,
        "measurement_scope": "one independent invocation per algorithm case and time quantum",
        "case_count": len(cases),
        "block_count": len({row["block_id"] for row in cases}),
        "record_count": len(records),
        "quantum_labels": [label for _, label in QUANTA],
        "approved_rerun_count": len(approved_reruns),
        "approved_rerun_case_ids": sorted(approved_reruns),
        "status_counts": status_counts,
        "elapsed_seconds": {
            "total": round(sum(elapsed_values), 6),
            "mean": round(sum(elapsed_values) / len(elapsed_values), 6) if elapsed_values else None,
            "minimum": min(elapsed_values) if elapsed_values else None,
            "maximum": max(elapsed_values) if elapsed_values else None,
        },
        "records_csv": str(csv_path.relative_to(PACKAGE_ROOT)).replace("\\", "/"),
        "case_records_csv": str(case_csv_path.relative_to(PACKAGE_ROOT)).replace("\\", "/"),
        "logs_directory": str(logs_root.relative_to(PACKAGE_ROOT)).replace("\\", "/"),
        "note": (
            "These are host execution times for the TEN evaluator, not TEN total_time_ns "
            "and not UB task completion time. The 32-rank primary quantum is 1ns and the "
            "0.5ns run is the convergence wall-clock check. Each record is one independent "
            "case invocation and includes process startup, input loading, route construction, "
            "and that case's single algorithm evaluation."
        ),
    }
    (output_root / "ten_wallclock_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    ub_by_case = {}
    for path in sorted((PACKAGE_ROOT / "execution-records").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        ub_by_case[data["case_id"]] = data
    case_records = {(row["case_id"], row["time_quantum_label"]): row for row in records}
    wallclock_rows = []
    for row in cases:
        ten_records = {
            label: case_records[(row["case_id"], label)]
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
                "ten_wallclock_1ns_seconds": ten_records["1ns"].get("elapsed_seconds", ""),
                "ten_wallclock_0_5ns_seconds": ten_records["0.5ns"].get("elapsed_seconds", ""),
                "ten_wallclock_scope": "case-invocation-independent-algorithm",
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
    print(f"Wrote {case_csv_path}")
    print(f"Wrote {output_root / 'ten_wallclock_manifest.json'}")
    print(f"Wrote {output_root / 'wallclock_comparison.csv'}")


if __name__ == "__main__":
    run()
