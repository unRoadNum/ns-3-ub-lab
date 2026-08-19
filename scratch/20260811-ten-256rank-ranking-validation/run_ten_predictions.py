#!/usr/bin/env python3
"""Execute and freeze the prepared 256-rank TEN prediction experiment.

This runner is deliberately package-local.  It reads the matrix and the
manifest, resolves only their relative paths for the current WSL checkout,
and never invokes the ns-3 launcher or a simulation command.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import itertools
import json
import math
import shlex
import shutil
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent.parent
MATRIX_PATH = PACKAGE_ROOT / "matrix.yaml"
MANIFEST_PATH = PACKAGE_ROOT / "command-manifest.yaml"
SELECTION_PATH = PACKAGE_ROOT / "execution-selection.yaml"
SNAPSHOT_HASH_PATH = PACKAGE_ROOT / "runtime_catalog_snapshot" / "snapshot_hash.txt"
QUANTA_NS = (1, 10, 100)
ALGORITHMS = (
    "ar_fullmesh",
    "ar_ring",
    "ar_nhr",
    "ar_nhr_oneshot",
    "ar_rhd",
)
REQUIRED_TEN_ARTIFACTS = (
    "ten_phase_model_manifest.json",
    "ten_theory_summary.json",
    "ten_phase_results.csv",
    "ten_algorithm_ranking.csv",
)
TEN_OUTPUT_ROOT = PACKAGE_ROOT / "ten_predictions"

RUN_FIELDS = [
    "run_index",
    "matrix_order",
    "case_id",
    "block_id",
    "topology",
    "algorithm",
    "payload_bytes",
    "time_quantum_ns",
    "ten_predicted_completion_time_ns",
    "ten_wallclock_seconds",
    "start_timestamp_utc",
    "end_timestamp_utc",
    "status",
    "error_message",
    "input_snapshot_hash",
    "topology_hash",
    "route_hash",
    "traffic_hash",
    "output_dir",
    "manifest_command",
    "resolved_command",
    "return_code",
]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=False) + "\n",
        encoding="utf-8",
    )


def write_csv(path: Path, fieldnames: list[str], rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as file:
        value = yaml.safe_load(file)
    if not isinstance(value, dict):
        raise ValueError(f"expected YAML mapping: {path}")
    return value


def case_ids_in_matrix(matrix: dict[str, Any]) -> list[str]:
    rows = matrix.get("cases")
    if not isinstance(rows, list):
        raise ValueError("matrix.yaml must contain a cases list")
    ordered = [str(row["case_id"]) for row in rows]
    if len(ordered) != 100:
        raise ValueError(f"matrix case count is {len(ordered)}, expected 100")
    if len(set(ordered)) != len(ordered):
        raise ValueError("matrix contains duplicate case IDs")
    orders = [int(row["matrix_order"]) for row in rows]
    if orders != list(range(1, 101)):
        raise ValueError("matrix_order is not the exact 1..100 sequence")
    return ordered


def ensure_execution_selection(case_ids: list[str]) -> dict[str, Any]:
    """Materialize the explicit all-run partition approved by the user."""
    if SELECTION_PATH.is_file():
        selection = load_yaml(SELECTION_PATH)
    else:
        selection = {
            "schema_version": 1,
            "package_root": "scratch/20260811-ten-256rank-ranking-validation",
            "selection_mode": "run_all_ten_predictions",
            "run_case_ids": case_ids,
            "skip_case_ids": [],
            "run_case_count": 100,
            "skip_case_count": 0,
            "ten_time_quantums_ns": list(QUANTA_NS),
            "ub_simulation_authorized": False,
            "created_at_utc": utc_now(),
        }
        write_yaml(SELECTION_PATH, selection)

    run_ids = selection.get("run_case_ids")
    skip_ids = selection.get("skip_case_ids")
    if not isinstance(run_ids, list) or not isinstance(skip_ids, list):
        raise ValueError("execution-selection.yaml must contain run_case_ids and skip_case_ids")
    if run_ids != case_ids:
        raise ValueError("execution-selection.yaml run_case_ids must exactly match matrix order")
    if skip_ids:
        raise ValueError("this approved TEN execution requires an empty skip_case_ids list")
    if set(run_ids) & set(skip_ids) or set(run_ids) | set(skip_ids) != set(case_ids):
        raise ValueError("execution-selection.yaml is not a complete matrix partition")
    if selection.get("ub_simulation_authorized") is not False:
        raise ValueError("UB simulation must remain unauthorized in the TEN stage")
    return selection


def write_yaml(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=False),
        encoding="utf-8",
    )


def load_input_hashes(case_dir: Path, expected_snapshot_hash: str) -> dict[str, str]:
    metadata_path = case_dir / "input_generation_wallclock.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    actual_snapshot = str(metadata.get("runtime_snapshot_hash", ""))
    if actual_snapshot != expected_snapshot_hash:
        raise ValueError(
            f"{case_dir.name}: runtime snapshot hash mismatch "
            f"({actual_snapshot} != {expected_snapshot_hash})"
        )
    hashes = {
        "input_snapshot_hash": actual_snapshot,
        "topology_hash": str(metadata.get("topology_hash", "")),
        "route_hash": str(metadata.get("routing_hash", "")),
        "traffic_hash": str(metadata.get("traffic_hash", "")),
    }
    missing = [key for key, value in hashes.items() if not value]
    if missing:
        raise ValueError(f"{case_dir.name}: missing input hashes: {', '.join(missing)}")
    return hashes


def validate_preflight(
    matrix: dict[str, Any],
    manifest: dict[str, Any],
    selection: dict[str, Any],
    allow_overwrite: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], str]:
    rows = matrix["cases"]
    manifest_commands = manifest.get("commands")
    if not isinstance(manifest_commands, list) or len(manifest_commands) != 100:
        raise ValueError("command manifest must contain exactly 100 case commands")
    if int(manifest.get("ten_prediction_command_count", -1)) != 300:
        raise ValueError("command manifest must declare 300 TEN prediction commands")
    matrix_ids = [str(row["case_id"]) for row in rows]
    manifest_ids = [str(row["case_id"]) for row in manifest_commands]
    if manifest_ids != matrix_ids:
        raise ValueError("manifest case order does not exactly match matrix order")

    expected_snapshot_hash = SNAPSHOT_HASH_PATH.read_text(encoding="utf-8").strip()
    matrix_snapshot_hash = str(matrix["runtime_snapshot"]["snapshot_hash"])
    if expected_snapshot_hash != matrix_snapshot_hash:
        raise ValueError("matrix and runtime catalog snapshot hashes differ")

    case_by_id = {str(row["case_id"]): row for row in rows}
    command_by_id: dict[str, dict[str, Any]] = {}
    output_paths: set[Path] = set()
    for command_entry in manifest_commands:
        case_id = str(command_entry["case_id"])
        case_dir = PACKAGE_ROOT / str(command_entry["case_dir"])
        if not case_dir.is_dir():
            raise ValueError(f"missing prepared case directory: {case_dir}")
        load_input_hashes(case_dir, expected_snapshot_hash)
        ten_commands = command_entry.get("ten_prediction_commands")
        if not isinstance(ten_commands, list) or len(ten_commands) != 3:
            raise ValueError(f"{case_id}: manifest must contain 3 TEN commands")
        seen_quantums: list[int] = []
        for ten_command in ten_commands:
            quantum = int(ten_command["quantum_ns"])
            if quantum not in QUANTA_NS:
                raise ValueError(f"{case_id}: unsupported TEN quantum {quantum}")
            seen_quantums.append(quantum)
            command_text = str(ten_command["command"])
            lowered = command_text.lower()
            if "ns3" in lowered or "simulation_command" in lowered or "--case-path" in lowered:
                raise ValueError(f"{case_id}: TEN command contains a forbidden simulation token")
            output_dir = PACKAGE_ROOT / str(ten_command["output_dir"])
            if output_dir in output_paths:
                raise ValueError(f"duplicate TEN output directory: {output_dir}")
            output_paths.add(output_dir)
            try:
                output_dir.resolve().relative_to(TEN_OUTPUT_ROOT.resolve())
            except ValueError as error:
                raise ValueError(f"TEN output is outside the package TEN root: {output_dir}") from error
            if output_dir.exists() and any(output_dir.iterdir()) and not allow_overwrite:
                raise ValueError(f"refusing to overwrite non-empty TEN output: {output_dir}")
        if seen_quantums != list(QUANTA_NS):
            raise ValueError(f"{case_id}: TEN quantum order must be 1, 10, 100")
        command_by_id[case_id] = command_entry

    if selection["run_case_ids"] != matrix_ids or selection["skip_case_ids"]:
        raise ValueError("selection is not the approved complete all-run partition")
    if len(output_paths) != 300:
        raise ValueError(f"TEN output directory count is {len(output_paths)}, expected 300")
    return rows, command_by_id, expected_snapshot_hash


def resolve_manifest_command(
    command_text: str, case_dir: Path, output_dir: Path
) -> list[str]:
    tokens = shlex.split(command_text)
    if not tokens or tokens[0] != "python3.12":
        raise ValueError(f"TEN command must start with python3.12: {command_text}")
    resolved: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if index == 1 and token.startswith(".codex/"):
            token = str(REPO_ROOT / token)
        elif token == "--case-dir":
            resolved.append(token)
            index += 1
            if index >= len(tokens):
                raise ValueError("--case-dir has no value")
            resolved.append(str(case_dir))
            index += 1
            continue
        elif token == "--output-dir":
            resolved.append(token)
            index += 1
            if index >= len(tokens):
                raise ValueError("--output-dir has no value")
            resolved.append(str(output_dir))
            index += 1
            continue
        resolved.append(token)
        index += 1
    if any("ns3" in token.lower() or "simulation" in token.lower() for token in resolved):
        raise ValueError(f"resolved TEN command contains a forbidden token: {resolved}")
    return resolved


def read_prediction(output_dir: Path, algorithm: str, quantum: int) -> tuple[float | None, str, str]:
    summary_path = output_dir / "ten_theory_summary.json"
    if not summary_path.is_file():
        return None, "failed", "missing ten_theory_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary_quantum = summary.get("time_quantum_ns")
    if summary_quantum is None:
        summary_quantum = (summary.get("model_parameters") or {}).get("time_quantum_ns")
    if float(summary_quantum if summary_quantum is not None else -1) != float(quantum):
        return None, "failed", "TEN summary quantum does not match manifest"
    results = summary.get("results") or []
    matching = [result for result in results if result.get("algorithm") == algorithm]
    if len(matching) != 1:
        return None, "failed", "TEN summary does not contain exactly one requested algorithm"
    result = matching[0]
    status = str(result.get("status", "failed"))
    predicted = result.get("total_time_ns")
    if status != "completed" or predicted is None:
        return None, status, str(result.get("error") or "TEN evaluator returned no completion time")
    return float(predicted), "success", ""


def validate_output_files(output_dir: Path) -> str:
    missing = [name for name in REQUIRED_TEN_ARTIFACTS if not (output_dir / name).is_file()]
    return ", ".join(missing)


def manifest_record(
    run_index: int,
    matrix_row: dict[str, Any],
    command_entry: dict[str, Any],
    ten_command: dict[str, Any],
    expected_snapshot_hash: str,
) -> dict[str, Any]:
    case_id = str(matrix_row["case_id"])
    case_dir = PACKAGE_ROOT / str(command_entry["case_dir"])
    output_dir = PACKAGE_ROOT / str(ten_command["output_dir"])
    hashes = load_input_hashes(case_dir, expected_snapshot_hash)
    return {
        "run_index": run_index,
        "matrix_order": int(matrix_row["matrix_order"]),
        "case_id": case_id,
        "block_id": str(matrix_row["block_id"]),
        "topology": str(matrix_row["topology"]),
        "algorithm": str(matrix_row["algorithm"]),
        "payload_bytes": int(matrix_row["payload_bytes"]),
        "time_quantum_ns": int(ten_command["quantum_ns"]),
        "ten_predicted_completion_time_ns": None,
        "ten_wallclock_seconds": None,
        "start_timestamp_utc": "",
        "end_timestamp_utc": "",
        "status": "pending",
        "error_message": "",
        **hashes,
        "output_dir": str(output_dir.relative_to(PACKAGE_ROOT)).replace("\\", "/"),
        "manifest_command": str(ten_command["command"]),
        "resolved_command": "",
        "return_code": None,
    }


def write_aggregate_files(records: list[dict[str, Any]]) -> None:
    for quantum in QUANTA_NS:
        write_csv(
            PACKAGE_ROOT / f"ten_predictions_{quantum}ns.csv",
            RUN_FIELDS,
            (record for record in records if int(record["time_quantum_ns"]) == quantum),
        )
    write_csv(PACKAGE_ROOT / "ten_wallclock.csv", RUN_FIELDS, records)
    write_csv(
        PACKAGE_ROOT / "ten_prediction_status.csv",
        [
            "run_index",
            "matrix_order",
            "case_id",
            "block_id",
            "topology",
            "algorithm",
            "payload_bytes",
            "time_quantum_ns",
            "status",
            "error_message",
            "ten_predicted_completion_time_ns",
            "ten_wallclock_seconds",
            "start_timestamp_utc",
            "end_timestamp_utc",
            "input_snapshot_hash",
            "topology_hash",
            "route_hash",
            "output_dir",
        ],
        records,
    )


def run_one(
    run_index: int,
    matrix_row: dict[str, Any],
    command_entry: dict[str, Any],
    ten_command: dict[str, Any],
    expected_snapshot_hash: str,
    rerun: bool = False,
) -> dict[str, Any]:
    record = manifest_record(
        run_index, matrix_row, command_entry, ten_command, expected_snapshot_hash
    )
    case_dir = PACKAGE_ROOT / str(command_entry["case_dir"])
    output_dir = PACKAGE_ROOT / str(ten_command["output_dir"])
    if rerun and output_dir.exists():
        try:
            output_dir.resolve().relative_to(TEN_OUTPUT_ROOT.resolve())
        except ValueError as error:
            raise ValueError(f"refusing to clear TEN output outside package root: {output_dir}") from error
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    command = resolve_manifest_command(str(ten_command["command"]), case_dir, output_dir)
    record["resolved_command"] = shlex.join(command)
    start_timestamp = utc_now()
    start_ns = time.perf_counter_ns()
    completed: subprocess.CompletedProcess[str] | None = None
    error_message = ""
    status = "failed"
    predicted: float | None = None
    try:
        completed = subprocess.run(
            command,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        missing = validate_output_files(output_dir) if completed.returncode == 0 else ""
        if completed.returncode != 0:
            error_message = (completed.stderr or completed.stdout or "TEN command failed").strip()
        elif missing:
            error_message = f"missing TEN artifacts: {missing}"
        else:
            predicted, status, error_message = read_prediction(
                output_dir, str(matrix_row["algorithm"]), int(ten_command["quantum_ns"])
            )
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
    record.update(
        {
            "ten_predicted_completion_time_ns": predicted,
            "ten_wallclock_seconds": (end_ns - start_ns) / 1_000_000_000,
            "start_timestamp_utc": start_timestamp,
            "end_timestamp_utc": end_timestamp,
            "status": status,
            "error_message": error_message,
            "return_code": completed.returncode if completed is not None else None,
        }
    )
    write_json(output_dir / "ten_run_record.json", record)
    return record


def relation(first: float | None, second: float | None) -> str | None:
    if first is None or second is None:
        return None
    if first < second:
        return "first_faster"
    if first > second:
        return "second_faster"
    return "tie"


def ranking_rows_for_block(
    block_id: str, block_records: list[dict[str, Any]], quantum: int
) -> list[dict[str, Any]]:
    records = {
        str(record["algorithm"]): record
        for record in block_records
        if int(record["time_quantum_ns"]) == quantum
    }
    valid = [
        record
        for record in records.values()
        if record["status"] == "success"
        and record["ten_predicted_completion_time_ns"] is not None
    ]
    valid.sort(key=lambda record: (float(record["ten_predicted_completion_time_ns"]), str(record["algorithm"])))
    value_to_group: dict[float, int] = {}
    next_group = 1
    for record in valid:
        value = float(record["ten_predicted_completion_time_ns"])
        if value not in value_to_group:
            value_to_group[value] = next_group
            next_group += 1
    rows = []
    for ordinal, record in enumerate(valid, start=1):
        value = float(record["ten_predicted_completion_time_ns"])
        rows.append(
            {
                "block_id": block_id,
                "time_quantum_ns": quantum,
                "rank": value_to_group[value],
                "order": ordinal,
                "algorithm": record["algorithm"],
                "predicted_completion_time_ns": value,
                "tie_group": value_to_group[value],
                "status": record["status"],
            }
        )
    for algorithm in ALGORITHMS:
        if algorithm not in {row["algorithm"] for row in rows}:
            record = records.get(algorithm)
            rows.append(
                {
                    "block_id": block_id,
                    "time_quantum_ns": quantum,
                    "rank": "",
                    "order": "",
                    "algorithm": algorithm,
                    "predicted_completion_time_ns": "",
                    "tie_group": "",
                    "status": record["status"] if record else "inconclusive",
                }
            )
    return rows


def analyze_block(block_id: str, block_records: list[dict[str, Any]], analysis_root: Path) -> dict[str, Any]:
    block_root = analysis_root / "ten_blocks" / block_id
    block_root.mkdir(parents=True, exist_ok=True)
    ranking_by_quantum: dict[int, list[dict[str, Any]]] = {}
    for quantum in QUANTA_NS:
        rows = ranking_rows_for_block(block_id, block_records, quantum)
        ranking_by_quantum[quantum] = rows
        write_csv(
            block_root / f"ranking_{quantum}ns.csv",
            [
                "block_id",
                "time_quantum_ns",
                "rank",
                "order",
                "algorithm",
                "predicted_completion_time_ns",
                "tie_group",
                "status",
            ],
            rows,
        )

    by_quantum_algorithm = {
        quantum: {
            row["algorithm"]: row
            for row in ranking_by_quantum[quantum]
            if row["status"] == "success"
        }
        for quantum in QUANTA_NS
    }
    tie_rows = []
    for quantum in QUANTA_NS:
        groups: dict[float, list[str]] = defaultdict(list)
        for row in ranking_by_quantum[quantum]:
            if row["status"] == "success":
                groups[float(row["predicted_completion_time_ns"])].append(str(row["algorithm"]))
        for group_id, (value, algorithms) in enumerate(sorted(groups.items()), start=1):
            if len(algorithms) > 1:
                tie_rows.append(
                    {
                        "block_id": block_id,
                        "time_quantum_ns": quantum,
                        "tie_group": group_id,
                        "predicted_completion_time_ns": value,
                        "algorithms": ",".join(sorted(algorithms)),
                        "size": len(algorithms),
                    }
                )
    write_csv(
        block_root / "tie_groups.csv",
        ["block_id", "time_quantum_ns", "tie_group", "predicted_completion_time_ns", "algorithms", "size"],
        tie_rows,
    )

    pair_rows = []
    stability_rows = []
    potential_tie_rows = []
    for algorithm_a, algorithm_b in itertools.combinations(ALGORITHMS, 2):
        values = {
            quantum: (
                float(by_quantum_algorithm[quantum][algorithm_a]["predicted_completion_time_ns"])
                if algorithm_a in by_quantum_algorithm[quantum]
                else None,
                float(by_quantum_algorithm[quantum][algorithm_b]["predicted_completion_time_ns"])
                if algorithm_b in by_quantum_algorithm[quantum]
                else None,
            )
            for quantum in QUANTA_NS
        }
        r1, r10, r100 = (relation(*values[quantum]) for quantum in QUANTA_NS)
        pair_status = "success" if all(value is not None for pair in values.values() for value in pair) else "inconclusive"
        for first_quantum, second_quantum, first_relation, second_relation in (
            (1, 10, r1, r10),
            (1, 100, r1, r100),
        ):
            agreement = (
                "true"
                if pair_status == "success" and first_relation == second_relation
                else "false"
                if pair_status == "success"
                else ""
            )
            pair_rows.append(
                {
                    "block_id": block_id,
                    "algorithm_a": algorithm_a,
                    "algorithm_b": algorithm_b,
                    "comparison": f"{first_quantum}ns_vs_{second_quantum}ns",
                    "relation_first": first_relation or "",
                    "relation_second": second_relation or "",
                    "agreement": agreement,
                    "status": pair_status,
                }
            )
        all_three_stable = (
            "true"
            if pair_status == "success" and r1 == r10 == r100
            else "false"
            if pair_status == "success"
            else ""
        )
        stability_rows.append(
            {
                "block_id": block_id,
                "algorithm_a": algorithm_a,
                "algorithm_b": algorithm_b,
                "relation_1ns": r1 or "",
                "relation_10ns": r10 or "",
                "relation_100ns": r100 or "",
                "all_three_stable": all_three_stable,
                "status": pair_status,
            }
        )
        if any(relation_value == "tie" for relation_value in (r1, r10, r100)):
            potential_tie_rows.append(
                {
                    "block_id": block_id,
                    "algorithm_a": algorithm_a,
                    "algorithm_b": algorithm_b,
                    "relations": f"1ns={r1 or 'missing'};10ns={r10 or 'missing'};100ns={r100 or 'missing'}",
                    "reason": "at least one quantum has exact equal predicted completion time",
                    "status": pair_status,
                }
            )
    write_csv(
        block_root / "pairwise_agreement.csv",
        [
            "block_id",
            "algorithm_a",
            "algorithm_b",
            "comparison",
            "relation_first",
            "relation_second",
            "agreement",
            "status",
        ],
        pair_rows,
    )
    write_csv(
        block_root / "all_three_stability.csv",
        [
            "block_id",
            "algorithm_a",
            "algorithm_b",
            "relation_1ns",
            "relation_10ns",
            "relation_100ns",
            "all_three_stable",
            "status",
        ],
        stability_rows,
    )
    write_csv(
        block_root / "potential_ties.csv",
        ["block_id", "algorithm_a", "algorithm_b", "relations", "reason", "status"],
        potential_tie_rows,
    )

    wallclock_rows = []
    for quantum in QUANTA_NS:
        selected = [
            float(record["ten_wallclock_seconds"])
            for record in block_records
            if int(record["time_quantum_ns"]) == quantum
            and record["ten_wallclock_seconds"] is not None
        ]
        statuses = [
            record["status"]
            for record in block_records
            if int(record["time_quantum_ns"]) == quantum
        ]
        row = {
            "block_id": block_id,
            "time_quantum_ns": quantum,
            "run_count": len(statuses),
            "success_count": statuses.count("success"),
            "failed_count": statuses.count("failed"),
            "total_wallclock_seconds": sum(selected),
            "mean_wallclock_seconds": statistics.mean(selected) if selected else "",
            "median_wallclock_seconds": statistics.median(selected) if selected else "",
            "min_wallclock_seconds": min(selected) if selected else "",
            "max_wallclock_seconds": max(selected) if selected else "",
        }
        wallclock_rows.append(row)
    write_csv(
        block_root / "wallclock_summary.csv",
        [
            "block_id",
            "time_quantum_ns",
            "run_count",
            "success_count",
            "failed_count",
            "total_wallclock_seconds",
            "mean_wallclock_seconds",
            "median_wallclock_seconds",
            "min_wallclock_seconds",
            "max_wallclock_seconds",
        ],
        wallclock_rows,
    )

    valid_pairs = [row for row in stability_rows if row["status"] == "success"]
    return {
        "block_id": block_id,
        "status": "success" if len(valid_pairs) == 10 else "inconclusive",
        "pair_count": 10,
        "valid_pair_count": len(valid_pairs),
        "all_three_stable_pair_count": sum(
            row["all_three_stable"] == "true" for row in valid_pairs
        ),
        "potential_tie_pair_count": len(potential_tie_rows),
        "wallclock": wallclock_rows,
    }


def analyze_results(records: list[dict[str, Any]]) -> dict[str, Any]:
    analysis_root = PACKAGE_ROOT / "analysis"
    analysis_root.mkdir(parents=True, exist_ok=True)
    by_block: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_block[str(record["block_id"])].append(record)

    matrix = load_yaml(MATRIX_PATH)
    expected_blocks: list[str] = []
    for row in matrix["cases"]:
        block_id = str(row["block_id"])
        if block_id not in expected_blocks:
            expected_blocks.append(block_id)
    if len(expected_blocks) != 20:
        raise ValueError(f"matrix block count is {len(expected_blocks)}, expected 20")

    block_summaries = []
    pairwise_rows = []
    stability_rows = []
    potential_tie_rows = []
    wallclock_rows = []
    for block_id in expected_blocks:
        block_summary = analyze_block(block_id, by_block.get(block_id, []), analysis_root)
        block_summaries.append(block_summary)
        block_root = analysis_root / "ten_blocks" / block_id
        for filename, target in (
            ("pairwise_agreement.csv", pairwise_rows),
            ("all_three_stability.csv", stability_rows),
            ("potential_ties.csv", potential_tie_rows),
            ("wallclock_summary.csv", wallclock_rows),
        ):
            with (block_root / filename).open("r", encoding="utf-8", newline="") as file:
                target.extend(csv.DictReader(file))

    write_csv(
        analysis_root / "ten_block_summary.csv",
        [
            "block_id",
            "status",
            "pair_count",
            "valid_pair_count",
            "all_three_stable_pair_count",
            "potential_tie_pair_count",
        ],
        block_summaries,
    )
    write_csv(
        analysis_root / "ten_pairwise_agreement.csv",
        [
            "block_id",
            "algorithm_a",
            "algorithm_b",
            "comparison",
            "relation_first",
            "relation_second",
            "agreement",
            "status",
        ],
        pairwise_rows,
    )
    write_csv(
        analysis_root / "ten_all_three_stability.csv",
        [
            "block_id",
            "algorithm_a",
            "algorithm_b",
            "relation_1ns",
            "relation_10ns",
            "relation_100ns",
            "all_three_stable",
            "status",
        ],
        stability_rows,
    )
    write_csv(
        analysis_root / "ten_potential_ties.csv",
        ["block_id", "algorithm_a", "algorithm_b", "relations", "reason", "status"],
        potential_tie_rows,
    )
    write_csv(
        analysis_root / "ten_wallclock_summary.csv",
        [
            "block_id",
            "time_quantum_ns",
            "run_count",
            "success_count",
            "failed_count",
            "total_wallclock_seconds",
            "mean_wallclock_seconds",
            "median_wallclock_seconds",
            "min_wallclock_seconds",
            "max_wallclock_seconds",
        ],
        wallclock_rows,
    )
    report_lines = [
        "# TEN Prediction Analysis",
        "",
        "This report is generated from the frozen per-run TEN records.",
        "",
        "- rankings are ascending by predicted completion time",
        "- exact equal completion times are tie groups; no arbitrary tie-break is applied",
        "- pairwise agreement compares the relation (`first_faster`, `second_faster`, or `tie`) between quantums",
        "- a potential tie means at least one of the three quantums has exact equal predicted completion time",
        "- an incomplete pair remains `inconclusive` and is not counted as agreement",
        "",
        f"- blocks: {len(block_summaries)}",
        f"- pairwise rows: {len(pairwise_rows)}",
        f"- all-three pair rows: {len(stability_rows)}",
        f"- potential ties: {len(potential_tie_rows)}",
    ]
    (analysis_root / "ten_analysis_report.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    return {
        "block_count": len(block_summaries),
        "block_summaries": block_summaries,
        "pairwise_row_count": len(pairwise_rows),
        "all_three_stability_row_count": len(stability_rows),
        "potential_tie_row_count": len(potential_tie_rows),
    }


def update_run_ledger(records: list[dict[str, Any]], started_at: str, finished_at: str) -> None:
    ledger_path = PACKAGE_ROOT / "run-ledger.md"
    lines = ledger_path.read_text(encoding="utf-8").splitlines()
    by_case_quantum = {
        (str(record["case_id"]), int(record["time_quantum_ns"])): str(record["status"])
        for record in records
    }
    updated = []
    for line in lines:
        if line.startswith("| ") and "`" in line and line.count("|") >= 11:
            parts = line.split("|")
            case_id = parts[2].strip().strip("`")
            if case_id in {str(record["case_id"]) for record in records}:
                parts[8] = f" {by_case_quantum.get((case_id, 1), 'inconclusive')} "
                parts[9] = f" {by_case_quantum.get((case_id, 10), 'inconclusive')} "
                parts[10] = f" {by_case_quantum.get((case_id, 100), 'inconclusive')} "
                line = "|".join(parts)
        updated.append(line)
    failed = [record for record in records if record["status"] != "success"]
    execution_section = [
        "## TEN Prediction Execution",
        "",
        f"- started_at_utc: `{started_at}`",
        f"- finished_at_utc: `{finished_at}`",
        f"- attempted runs: {len(records)} / 300",
        f"- successful runs: {sum(record['status'] == 'success' for record in records)}",
        f"- failed runs: {len(failed)}",
        "- TEN results are frozen before any UB simulation; no `./ns3 run` command was executed",
        "- output records: `ten_predictions_1ns.csv`, `ten_predictions_10ns.csv`, `ten_predictions_100ns.csv`, `ten_wallclock.csv`, `ten_prediction_status.csv`",
    ]
    if failed:
        execution_section.extend(["", "### TEN Failures", ""])
        for record in failed:
            execution_section.append(
                f"- `{record['case_id']}` / {record['time_quantum_ns']}ns: "
                f"{record['error_message'] or record['status']}"
            )
    try:
        execution_index = updated.index("## TEN Prediction Execution")
    except ValueError:
        updated.extend(["", *execution_section])
    else:
        updated = updated[:execution_index] + execution_section
    ledger_path.write_text("\n".join(updated) + "\n", encoding="utf-8")


def freeze_results(
    records: list[dict[str, Any]],
    analysis_summary: dict[str, Any],
    started_at: str,
    finished_at: str,
    expected_snapshot_hash: str,
) -> None:
    output_files = [
        PACKAGE_ROOT / "ten_predictions_1ns.csv",
        PACKAGE_ROOT / "ten_predictions_10ns.csv",
        PACKAGE_ROOT / "ten_predictions_100ns.csv",
        PACKAGE_ROOT / "ten_wallclock.csv",
        PACKAGE_ROOT / "ten_prediction_status.csv",
        PACKAGE_ROOT / "analysis" / "ten_block_summary.csv",
        PACKAGE_ROOT / "analysis" / "ten_pairwise_agreement.csv",
        PACKAGE_ROOT / "analysis" / "ten_all_three_stability.csv",
        PACKAGE_ROOT / "analysis" / "ten_potential_ties.csv",
        PACKAGE_ROOT / "analysis" / "ten_wallclock_summary.csv",
    ]
    freeze = {
        "schema_version": 1,
        "status": "frozen" if all(record["status"] == "success" for record in records) else "frozen_with_failures",
        "frozen_at_utc": finished_at,
        "execution_started_at_utc": started_at,
        "execution_finished_at_utc": finished_at,
        "case_count": len({record["case_id"] for record in records}),
        "ten_run_count": len(records),
        "expected_ten_run_count": 300,
        "successful_run_count": sum(record["status"] == "success" for record in records),
        "failed_run_count": sum(record["status"] != "success" for record in records),
        "time_quantums_ns": list(QUANTA_NS),
        "algorithms": list(ALGORITHMS),
        "runtime_snapshot_hash": expected_snapshot_hash,
        "matrix_sha256": sha256_file(MATRIX_PATH),
        "command_manifest_sha256": sha256_file(MANIFEST_PATH),
        "simulation_executed": False,
        "ten_model_parameters": {
            "capacity_slots": 1,
            "forwarding_mode": "action-store-and-forward",
            "intermediate_buffer_model": "unbounded",
            "matching": "deterministic",
            "critical_path": "phase-DAG",
            "rank_mapping": "explicit linear rank i -> host i",
            "routing": "explicit path first; otherwise min-hop; lexicographic physical link-ID sequence",
            "excluded_ub_behaviors": ["ACK", "CNP", "PFC", "CBFC", "retransmission", "congestion control"],
        },
        "analysis": analysis_summary,
        "output_sha256": {
            str(path.relative_to(PACKAGE_ROOT)).replace("\\", "/"): sha256_file(path)
            for path in output_files
            if path.is_file()
        },
    }
    write_json(PACKAGE_ROOT / "ten_prediction_freeze.json", freeze)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="validate the matrix, manifest, selection, and empty output targets without running TEN",
    )
    parser.add_argument(
        "--rerun",
        action="store_true",
        help="clear each manifest TEN output directory immediately before its per-case run",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    matrix = load_yaml(MATRIX_PATH)
    manifest = load_yaml(MANIFEST_PATH)
    case_ids = case_ids_in_matrix(matrix)
    selection = ensure_execution_selection(case_ids)
    rows, command_by_id, expected_snapshot_hash = validate_preflight(
        matrix, manifest, selection, allow_overwrite=args.rerun
    )
    print("TEN preflight passed: 100 cases, 300 commands, 300 unique output directories", flush=True)
    if args.dry_run:
        return 0

    records: list[dict[str, Any]] = []
    started_at = utc_now()
    run_index = 0
    try:
        for matrix_row in rows:
            case_id = str(matrix_row["case_id"])
            command_entry = command_by_id[case_id]
            for ten_command in command_entry["ten_prediction_commands"]:
                run_index += 1
                record = run_one(
                    run_index,
                    matrix_row,
                    command_entry,
                    ten_command,
                    expected_snapshot_hash,
                    rerun=args.rerun,
                )
                records.append(record)
                write_aggregate_files(records)
                predicted = record["ten_predicted_completion_time_ns"]
                print(
                    f"[{run_index:03d}/300] {case_id} q={record['time_quantum_ns']}ns "
                    f"status={record['status']} predicted={predicted} "
                    f"wallclock={record['ten_wallclock_seconds']:.3f}s",
                    flush=True,
                )
    except KeyboardInterrupt:
        finished_at = utc_now()
        write_aggregate_files(records)
        print(f"Interrupted after {len(records)} TEN runs; no freeze was written", file=sys.stderr)
        return 130

    finished_at = utc_now()
    if len(records) != 300:
        raise RuntimeError(f"TEN run count is {len(records)}, expected 300")
    analysis_summary = analyze_results(records)
    update_run_ledger(records, started_at, finished_at)
    freeze_results(records, analysis_summary, started_at, finished_at, expected_snapshot_hash)
    print(
        f"TEN prediction stage complete: {sum(record['status'] == 'success' for record in records)}/300 successful; "
        "UB simulation was not executed; TEN results frozen",
        flush=True,
    )
    return 0 if all(record["status"] == "success" for record in records) else 2


if __name__ == "__main__":
    raise SystemExit(main())
