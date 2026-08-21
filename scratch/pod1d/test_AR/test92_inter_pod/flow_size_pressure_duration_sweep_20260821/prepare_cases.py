#!/usr/bin/env python3
"""Prepare longer-flow treatments from the successful 128 MiB inflight-16000 case."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = Path(__file__).resolve().parents[5]
SOURCE_CASE = (
    REPO_ROOT
    / "scratch/pod1d/test_AR/test92_inter_pod/rtp_inflight_backpressure_sweep_20260821/cases/inflight_16000"
)
SOURCE_LOG = (
    REPO_ROOT
    / "scratch/pod1d/test_AR/test92_inter_pod/rtp_inflight_backpressure_sweep_20260821/logs/inflight_16000.log"
)
CASES = {
    "flow_256mib": 268435456,
    "flow_512mib": 536870912,
}
FIXED_INPUTS = ("node.csv", "topology.csv", "routing_table.csv", "network_attribute.txt")
TRAFFIC_NAMES = ("traffic.csv", "traffic.original.csv")
TRAFFIC_HEADER = [
    "taskId",
    "sourceNode",
    "destNode",
    "dataSize(Byte)",
    "opType",
    "priority",
    "delay",
    "phaseId",
    "dependOnPhases",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git_head() -> str:
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True
    ).strip()


def read_source_traffic() -> dict[str, str]:
    with (SOURCE_CASE / "traffic.csv").open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != TRAFFIC_HEADER:
            raise ValueError(f"unexpected traffic header: {reader.fieldnames}")
        rows = list(reader)
    if len(rows) != 1:
        raise ValueError(f"expected one source task, got {len(rows)}")
    row = rows[0]
    expected = {
        "taskId": "0",
        "sourceNode": "72",
        "destNode": "0",
        "dataSize(Byte)": "134217728",
        "opType": "URMA_WRITE",
        "priority": "7",
        "delay": "10ns",
        "phaseId": "0",
        "dependOnPhases": "",
    }
    if row != expected:
        raise ValueError(f"unexpected source task: {row}")
    return row


def write_traffic(path: Path, source_row: dict[str, str], data_size: int) -> None:
    row = dict(source_row)
    row["dataSize(Byte)"] = str(data_size)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=TRAFFIC_HEADER, lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)


def case_spec(case_id: str, data_size: int) -> str:
    size_mib = data_size // (1024 * 1024)
    return f"""# Experiment Spec: {case_id}

## Planning Mode

- `experiment-group`

## Goal

- Test whether a {size_mib} MiB transfer sustains core-layer CBFC pressure long enough to reach Access `1440:1`.

## Topology And Workload

- Exact case08 topology/routes; degraded `1368:1 <-> 2736:0` link is `112Gbps`.
- One `72 -> 0`, `{data_size} Byte`, `URMA_WRITE`, priority-7 task.

## Routing And Transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`; on-demand RTP; dedicated Transaction ACK channel.
- `DefaultMaxInflightPacketSize=16000`, `DefaultMaxWqeSegNum=1000`, `TpOooThreshold=16384`.

## Network Overrides

- CBFC `CbfcInitCreditCell=384`, `CbfcCtrlCrdRtrThldCell=160`; all attributes exactly match the control.

## Observability

- Task, CBFC, Queue, and focused source-node TP debug traces enabled.
- Packet, port, lifecycle, and congestion-control traces disabled.

## Execution Record

- Status: pending.
"""


def prepare_case(case_id: str, data_size: int, source_row: dict[str, str]) -> dict[str, object]:
    target = PACKAGE_ROOT / "cases" / case_id
    target.mkdir(parents=True, exist_ok=True)
    collisions = [name for name in ("output", "runlog") if (target / name).exists()]
    if collisions:
        raise FileExistsError(f"{case_id} has existing run artifacts: {collisions}")

    for name in FIXED_INPUTS:
        shutil.copy2(SOURCE_CASE / name, target / name)
    for name in TRAFFIC_NAMES:
        write_traffic(target / name, source_row, data_size)
    (target / "experiment-spec.md").write_text(
        case_spec(case_id, data_size), encoding="utf-8"
    )

    return {
        "case_id": case_id,
        "data_size_bytes": data_size,
        "files": {
            name: {"sha256": sha256(target / name), "bytes": (target / name).stat().st_size}
            for name in (*FIXED_INPUTS, *TRAFFIC_NAMES)
        },
    }


def validate_cases(source_row: dict[str, str]) -> dict[str, object]:
    case_dirs = {case_id: PACKAGE_ROOT / "cases" / case_id for case_id in CASES}
    fixed_equal_to_control: dict[str, bool] = {}
    for name in FIXED_INPUTS:
        control_payload = (SOURCE_CASE / name).read_bytes()
        fixed_equal_to_control[name] = all(
            (case_dir / name).read_bytes() == control_payload
            for case_dir in case_dirs.values()
        )
    if not all(fixed_equal_to_control.values()):
        raise ValueError(f"fixed-control mismatch: {fixed_equal_to_control}")

    traffic_checks: dict[str, object] = {}
    for case_id, data_size in CASES.items():
        case_dir = case_dirs[case_id]
        if (case_dir / "traffic.csv").read_bytes() != (case_dir / "traffic.original.csv").read_bytes():
            raise ValueError(f"{case_id}: traffic copies differ")
        with (case_dir / "traffic.csv").open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        expected = dict(source_row)
        expected["dataSize(Byte)"] = str(data_size)
        if rows != [expected]:
            raise ValueError(f"{case_id}: unexpected traffic rows {rows}")
        traffic_checks[case_id] = {"row_count": 1, "data_size_bytes": data_size}

    return {
        "fixed_inputs_byte_identical_to_control": fixed_equal_to_control,
        "traffic_only_delta": traffic_checks,
    }


def main() -> int:
    if not SOURCE_CASE.is_dir():
        raise FileNotFoundError(SOURCE_CASE)
    if not SOURCE_LOG.is_file():
        raise FileNotFoundError(SOURCE_LOG)
    source_row = read_source_traffic()
    cases = [prepare_case(case_id, size, source_row) for case_id, size in CASES.items()]
    manifest = {
        "package": str(PACKAGE_ROOT.relative_to(REPO_ROOT)),
        "source_control_case": str(SOURCE_CASE.relative_to(REPO_ROOT)),
        "source_control_log": str(SOURCE_LOG.relative_to(REPO_ROOT)),
        "branch": "codex/rtp-transaction-ack-channel",
        "code_baseline": git_head(),
        "changed_variable": "traffic.csv:dataSize(Byte)",
        "control_data_size_bytes": 134217728,
        "fixed_transport": {
            "default_max_inflight_packet_size": 16000,
            "default_max_wqe_seg_num": 1000,
            "tp_ooo_threshold": 16384,
        },
        "fixed_cbfc": {"initial_credit_cells": 384, "return_threshold_cells": 160},
        "cases": cases,
        "validation": validate_cases(source_row),
    }
    (PACKAGE_ROOT / "input_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest["validation"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
