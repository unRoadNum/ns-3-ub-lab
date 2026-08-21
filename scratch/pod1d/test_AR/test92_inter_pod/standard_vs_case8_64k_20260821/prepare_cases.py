#!/usr/bin/env python3
"""Prepare a controlled 64K standard-versus-case8 comparison."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = Path(__file__).resolve().parents[5]
SOURCE_ROOT = REPO_ROOT / "scratch/pod1d/test_AR/test90_cross_pod_72to0_128MB/cases"
PROFILE_SOURCE = (
    REPO_ROOT
    / "scratch/pod1d/test_AR/test92_inter_pod/rtp_window_backpressure_sweep_20260821/cases/window_64k"
)
SOURCES = {
    "case01_standard_64k": SOURCE_ROOT / "case01_standard",
    "case08_fault_64k": SOURCE_ROOT / "case08_NPU_L1_lane",
}
TOPOLOGY_INPUTS = ("node.csv", "topology.csv", "routing_table.csv")
WORKLOAD_INPUTS = ("traffic.csv", "traffic.original.csv")
GENERATED_INPUTS = (*TOPOLOGY_INPUTS, *WORKLOAD_INPUTS, "network_attribute.txt")
ATTRIBUTE_WRITER_ROOT = REPO_ROOT / ".codex/skills/openusim-run-experiment/scripts"
sys.path.insert(0, str(ATTRIBUTE_WRITER_ROOT))

from openusim_run_experiment.network_attribute_writer import write_network_attributes  # noqa: E402


ATTRIBUTE_LINE = re.compile(r'^(?:default|global)\s+(\S+)\s+"(.*)"$')
PROFILE_KEYS = {
    "ns3::UbTransportChannel::DefaultMaxInflightPacketSize": "65536",
    "ns3::UbTransportChannel::DefaultMaxWqeSegNum": "4096",
    "ns3::UbTransportChannel::TpOooThreshold": "131072",
}
OBSERVABILITY_CHANGES = {
    "UB_QUEUE_TRACE_ENABLE": "false",
    "UB_TP_DEBUG_ENABLE": "false",
}
EXPECTED_TOPOLOGY_DELTA = (
    "1368,1,2736,0,224Gbps,10ns",
    "1368,1,2736,0,112Gbps,10ns",
)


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
        raise ValueError("standard and case8 topology row counts differ")
    return [(a, b) for a, b in zip(left_lines, right_lines) if a != b]


def prepare_case(case_id: str, source: Path) -> dict[str, object]:
    target = PACKAGE_ROOT / "cases" / case_id
    collisions = [name for name in (*GENERATED_INPUTS, "output", "runlog") if (target / name).exists()]
    if collisions:
        raise FileExistsError(f"{case_id} has existing generated artifacts: {collisions}")

    for name in TOPOLOGY_INPUTS:
        shutil.copy2(source / name, target / name)
    for name in WORKLOAD_INPUTS:
        shutil.copy2(PROFILE_SOURCE / name, target / name)

    overrides = parse_attributes(PROFILE_SOURCE / "network_attribute.txt")
    overrides.update(OBSERVABILITY_CHANGES)
    packet_trace_value = overrides.pop("UB_PACKET_TRACE_ENABLE")
    writer_result = write_network_attributes(case_dir=target, explicit_overrides=overrides)
    attribute_path = target / "network_attribute.txt"
    attribute_text = attribute_path.read_text(encoding="utf-8")
    if "global UB_PACKET_TRACE_ENABLE" not in attribute_text:
        attribute_path.write_text(
            attribute_text + f'global UB_PACKET_TRACE_ENABLE "{packet_trace_value}"\n',
            encoding="utf-8",
        )

    return {
        "case_id": case_id,
        "source_topology_case": str(source.relative_to(REPO_ROOT)),
        "files": {
            name: {"sha256": sha256(target / name), "bytes": (target / name).stat().st_size}
            for name in GENERATED_INPUTS
        },
        "network_attribute_writer": writer_result,
    }


def validate_cases() -> dict[str, object]:
    standard = PACKAGE_ROOT / "cases/case01_standard_64k"
    fault = PACKAGE_ROOT / "cases/case08_fault_64k"
    fixed_equal = {
        name: (standard / name).read_bytes() == (fault / name).read_bytes()
        for name in ("node.csv", "routing_table.csv", *WORKLOAD_INPUTS, "network_attribute.txt")
    }
    if not all(fixed_equal.values()):
        raise ValueError(f"fixed-input mismatch: {fixed_equal}")

    deltas = topology_deltas(standard / "topology.csv", fault / "topology.csv")
    if deltas != [EXPECTED_TOPOLOGY_DELTA]:
        raise ValueError(f"unexpected topology deltas: {deltas}")

    profile_source_attributes = parse_attributes(PROFILE_SOURCE / "network_attribute.txt")
    case_attributes = parse_attributes(standard / "network_attribute.txt")
    changed_attributes = {
        key: {"from": profile_source_attributes.get(key), "to": case_attributes.get(key)}
        for key in profile_source_attributes.keys() | case_attributes.keys()
        if profile_source_attributes.get(key) != case_attributes.get(key)
    }
    expected_attribute_changes = {
        key: {"from": profile_source_attributes[key], "to": value}
        for key, value in OBSERVABILITY_CHANGES.items()
    }
    if changed_attributes != expected_attribute_changes:
        raise ValueError(f"unexpected 64K profile deltas: {changed_attributes}")
    observed_profile = {key: case_attributes[key] for key in PROFILE_KEYS}
    if observed_profile != PROFILE_KEYS:
        raise ValueError(f"64K profile mismatch: {observed_profile}")

    traffic_lines = (standard / "traffic.csv").read_text(encoding="utf-8").splitlines()
    if len(traffic_lines) != 2 or traffic_lines[1] != "0,72,0,536870912,URMA_WRITE,7,10ns,0,":
        raise ValueError(f"unexpected workload: {traffic_lines}")

    return {
        "fixed_inputs_byte_identical_between_cases": fixed_equal,
        "topology_deltas": [{"standard": a, "case8": b} for a, b in deltas],
        "profile": observed_profile,
        "observability_changes_from_prior_64k": changed_attributes,
        "workload": {
            "source": 72,
            "destination": 0,
            "data_size_bytes": 536870912,
            "op_type": "URMA_WRITE",
            "priority": 7,
        },
    }


def main() -> int:
    missing = [str(path) for path in (*SOURCES.values(), PROFILE_SOURCE) if not path.is_dir()]
    if missing:
        raise FileNotFoundError(missing)
    cases = [prepare_case(case_id, source) for case_id, source in SOURCES.items()]
    manifest = {
        "package": str(PACKAGE_ROOT.relative_to(REPO_ROOT)),
        "branch": "codex/rtp-transaction-ack-channel",
        "code_baseline": git_head(),
        "changed_variable": "1368:1<->2736:0 bandwidth: 224Gbps standard versus 112Gbps case8",
        "profile_source": str(PROFILE_SOURCE.relative_to(REPO_ROOT)),
        "cases": cases,
        "validation": validate_cases(),
    }
    (PACKAGE_ROOT / "input_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest["validation"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
