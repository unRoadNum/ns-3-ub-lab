#!/usr/bin/env python3
"""Prepare the 146-flow standard/current-CBFC/original-CBFC comparison."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = Path(__file__).resolve().parents[5]
SOURCE_PACKAGE = (
    REPO_ROOT
    / "scratch/pod1d/test_AR/test92_inter_pod/standard_vs_case8_64k_20260821/cases"
)
SOURCES = {
    "case01_standard_full_plus2_64k": SOURCE_PACKAGE / "case01_standard_64k",
    "case08_fault_full_plus2_64k": SOURCE_PACKAGE / "case08_fault_64k",
    "case08_fault_full_plus2_64k_original_cbfc": (
        SOURCE_PACKAGE / "case08_fault_64k_original_cbfc"
    ),
}
COPIED_INPUTS = ("node.csv", "topology.csv", "routing_table.csv", "network_attribute.txt")
WORKLOAD_INPUTS = ("traffic.csv", "traffic.original.csv")
GENERATED_INPUTS = (*COPIED_INPUTS, *WORKLOAD_INPUTS)
ATTRIBUTE_LINE = re.compile(r'^(?:default|global)\s+(\S+)\s+"(.*)"$')
EXPECTED_TOPOLOGY_DELTA = (
    "1368,1,2736,0,224Gbps,10ns",
    "1368,1,2736,0,112Gbps,10ns",
)
CURRENT_CBFC = {
    "ns3::UbPort::CbfcInitCreditCell": "384",
    "ns3::UbPort::CbfcCtrlCrdRtrThldCell": "160",
    "ns3::UbPort::CbfcRetCellGrainDataPacket": "4",
    "ns3::UbPort::CbfcRetCellGrainControlPacket": "32",
}
ORIGINAL_CBFC = {
    "ns3::UbPort::CbfcInitCreditCell": "6553",
    "ns3::UbPort::CbfcCtrlCrdRtrThldCell": "1024",
    "ns3::UbPort::CbfcRetCellGrainDataPacket": "4",
    "ns3::UbPort::CbfcRetCellGrainControlPacket": "32",
}
RTP_PROFILE = {
    "ns3::UbTransportChannel::DefaultMaxInflightPacketSize": "65536",
    "ns3::UbTransportChannel::DefaultMaxWqeSegNum": "4096",
    "ns3::UbTransportChannel::TpOooThreshold": "131072",
}
TRACE_PROFILE = {
    "UB_FLOW_CONTROL_TRACE_ENABLE": "true",
    "UB_TASK_TRACE_ENABLE": "true",
    "UB_QUEUE_TRACE_ENABLE": "false",
    "UB_LIFECYCLE_TRACE_LEVEL": "OFF",
    "UB_PACKET_TRACE_ENABLE": "false",
    "UB_PORT_TRACE_ENABLE": "false",
    "UB_CONGESTION_CONTROL_TRACE_ENABLE": "false",
    "UB_TP_DEBUG_ENABLE": "false",
}
TRAFFIC_HEADER = (
    "taskId",
    "sourceNode",
    "destNode",
    "dataSize(Byte)",
    "opType",
    "priority",
    "delay",
    "phaseId",
    "dependOnPhases",
)
DATA_SIZE_BYTES = 134217728


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def git_head() -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()


def parse_attributes(path: Path) -> dict[str, str]:
    attributes: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = ATTRIBUTE_LINE.match(line.strip())
        if match:
            attributes[match.group(1)] = match.group(2)
    if not attributes:
        raise ValueError(f"no attributes parsed from {path}")
    return attributes


def topology_deltas(left: Path, right: Path) -> list[tuple[str, str]]:
    left_lines = left.read_text(encoding="utf-8").splitlines()
    right_lines = right.read_text(encoding="utf-8").splitlines()
    if len(left_lines) != len(right_lines):
        raise ValueError("topology row counts differ")
    return [(a, b) for a, b in zip(left_lines, right_lines) if a != b]


def workload_rows() -> list[tuple[object, ...]]:
    rows: list[tuple[object, ...]] = []
    for front in range(72):
        back = front + 72
        for source, destination in ((front, back), (back, front)):
            rows.append(
                (
                    len(rows),
                    source,
                    destination,
                    DATA_SIZE_BYTES,
                    "URMA_WRITE",
                    7,
                    "10ns",
                    0,
                    "",
                )
            )
    rows.append((144, 144, 0, DATA_SIZE_BYTES, "URMA_WRITE", 7, "10ns", 0, ""))
    rows.append((145, 72, 144, DATA_SIZE_BYTES, "URMA_WRITE", 7, "10ns", 0, ""))
    return rows


def write_workload(path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(TRAFFIC_HEADER)
        writer.writerows(workload_rows())


def prepare_case(case_id: str, source: Path) -> dict[str, object]:
    target = PACKAGE_ROOT / "cases" / case_id
    collisions = [name for name in (*GENERATED_INPUTS, "output", "runlog") if (target / name).exists()]
    if collisions:
        raise FileExistsError(f"{case_id} has existing generated artifacts: {collisions}")
    target.mkdir(parents=True, exist_ok=True)
    for name in COPIED_INPUTS:
        shutil.copy2(source / name, target / name)
    write_workload(target / "traffic.csv")
    shutil.copy2(target / "traffic.csv", target / "traffic.original.csv")
    return {
        "case_id": case_id,
        "source_case": str(source.relative_to(REPO_ROOT)),
        "files": {
            name: {"sha256": sha256(target / name), "bytes": (target / name).stat().st_size}
            for name in GENERATED_INPUTS
        },
    }


def validate_workload(path: Path) -> dict[str, object]:
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != 146:
        raise ValueError(f"expected 146 traffic rows, got {len(rows)}")
    expected = workload_rows()
    actual = [
        (
            int(row["taskId"]),
            int(row["sourceNode"]),
            int(row["destNode"]),
            int(row["dataSize(Byte)"]),
            row["opType"],
            int(row["priority"]),
            row["delay"],
            int(row["phaseId"]),
            row["dependOnPhases"],
        )
        for row in rows
    ]
    if actual != expected:
        raise ValueError("generated workload does not match the registered 146-flow skeleton")
    return {
        "flow_count": len(rows),
        "paired_bidirectional_flow_count": 144,
        "extra_flows": ["144->0", "72->144"],
        "data_size_bytes_per_flow": DATA_SIZE_BYTES,
        "op_type": "URMA_WRITE",
        "priority": 7,
        "delay": "10ns",
        "phase_id": 0,
    }


def validate_cases() -> dict[str, object]:
    standard = PACKAGE_ROOT / "cases/case01_standard_full_plus2_64k"
    current = PACKAGE_ROOT / "cases/case08_fault_full_plus2_64k"
    original = PACKAGE_ROOT / "cases/case08_fault_full_plus2_64k_original_cbfc"

    traffic_equal = len({(case / "traffic.csv").read_bytes() for case in (standard, current, original)}) == 1
    traffic_original_equal = all(
        (case / "traffic.csv").read_bytes() == (case / "traffic.original.csv").read_bytes()
        for case in (standard, current, original)
    )
    if not traffic_equal or not traffic_original_equal:
        raise ValueError("traffic inputs differ across cases")

    standard_current_fixed = {
        name: (standard / name).read_bytes() == (current / name).read_bytes()
        for name in ("node.csv", "routing_table.csv", "network_attribute.txt")
    }
    if not all(standard_current_fixed.values()):
        raise ValueError(f"standard/current fixed-input mismatch: {standard_current_fixed}")
    deltas = topology_deltas(standard / "topology.csv", current / "topology.csv")
    if deltas != [EXPECTED_TOPOLOGY_DELTA]:
        raise ValueError(f"unexpected standard/current topology deltas: {deltas}")

    current_original_fixed = {
        name: (current / name).read_bytes() == (original / name).read_bytes()
        for name in ("node.csv", "topology.csv", "routing_table.csv", *WORKLOAD_INPUTS)
    }
    if not all(current_original_fixed.values()):
        raise ValueError(f"current/original fixed-input mismatch: {current_original_fixed}")

    standard_attrs = parse_attributes(standard / "network_attribute.txt")
    current_attrs = parse_attributes(current / "network_attribute.txt")
    original_attrs = parse_attributes(original / "network_attribute.txt")
    if standard_attrs != current_attrs:
        raise ValueError("standard and current-fault attributes differ")
    current_cbfc = {key: current_attrs[key] for key in CURRENT_CBFC}
    original_cbfc = {key: original_attrs[key] for key in ORIGINAL_CBFC}
    if current_cbfc != CURRENT_CBFC or original_cbfc != ORIGINAL_CBFC:
        raise ValueError(f"CBFC profile mismatch: current={current_cbfc}, original={original_cbfc}")
    attribute_deltas = {
        key: {"from": current_attrs.get(key), "to": original_attrs.get(key)}
        for key in current_attrs.keys() | original_attrs.keys()
        if current_attrs.get(key) != original_attrs.get(key)
    }
    expected_attribute_deltas = {
        "ns3::UbPort::CbfcInitCreditCell": {"from": "384", "to": "6553"},
        "ns3::UbPort::CbfcCtrlCrdRtrThldCell": {"from": "160", "to": "1024"},
    }
    if attribute_deltas != expected_attribute_deltas:
        raise ValueError(f"unexpected current/original attribute deltas: {attribute_deltas}")
    for case_id, attrs in (
        ("standard", standard_attrs),
        ("current", current_attrs),
        ("original", original_attrs),
    ):
        if {key: attrs[key] for key in RTP_PROFILE} != RTP_PROFILE:
            raise ValueError(f"{case_id} RTP profile mismatch")
        if {key: attrs[key] for key in TRACE_PROFILE} != TRACE_PROFILE:
            raise ValueError(f"{case_id} trace profile mismatch")

    return {
        "workload": validate_workload(standard / "traffic.csv"),
        "traffic_byte_identical_across_cases": traffic_equal,
        "traffic_original_matches_traffic": traffic_original_equal,
        "standard_current_fixed_inputs": standard_current_fixed,
        "standard_current_topology_deltas": [
            {"standard": left, "case8": right} for left, right in deltas
        ],
        "current_original_fixed_inputs": current_original_fixed,
        "current_cbfc": current_cbfc,
        "original_cbfc": original_cbfc,
        "current_original_attribute_deltas": attribute_deltas,
        "rtp_profile": RTP_PROFILE,
        "trace_profile": TRACE_PROFILE,
    }


def main() -> int:
    manifest_path = PACKAGE_ROOT / "input_manifest.json"
    if manifest_path.exists():
        raise FileExistsError(manifest_path)
    missing = [str(path) for path in SOURCES.values() if not path.is_dir()]
    if missing:
        raise FileNotFoundError(missing)
    cases = [prepare_case(case_id, source) for case_id, source in SOURCES.items()]
    manifest = {
        "package": str(PACKAGE_ROOT.relative_to(REPO_ROOT)),
        "branch": "codex/rtp-transaction-ack-channel",
        "code_baseline": git_head(),
        "case_count": 3,
        "flow_count_per_case": 146,
        "cases": cases,
        "validation": validate_cases(),
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest["validation"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
