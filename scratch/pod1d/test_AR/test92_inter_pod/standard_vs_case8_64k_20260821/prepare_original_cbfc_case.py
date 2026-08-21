#!/usr/bin/env python3
"""Add the case8 64K case with the repository-original CBFC profile."""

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
SOURCE_CASE = (
    REPO_ROOT
    / "scratch/pod1d/test_AR/test90_cross_pod_72to0_128MB/cases/case08_NPU_L1_lane"
)
PROFILE_SOURCE = (
    REPO_ROOT
    / "scratch/pod1d/test_AR/test92_inter_pod/rtp_window_backpressure_sweep_20260821/cases/window_64k"
)
CURRENT_CASE = PACKAGE_ROOT / "cases/case08_fault_64k"
TARGET_CASE = PACKAGE_ROOT / "cases/case08_fault_64k_original_cbfc"
TOPOLOGY_INPUTS = ("node.csv", "topology.csv", "routing_table.csv")
WORKLOAD_INPUTS = ("traffic.csv", "traffic.original.csv")
GENERATED_INPUTS = (*TOPOLOGY_INPUTS, *WORKLOAD_INPUTS, "network_attribute.txt")
ATTRIBUTE_WRITER_ROOT = REPO_ROOT / ".codex/skills/openusim-run-experiment/scripts"
sys.path.insert(0, str(ATTRIBUTE_WRITER_ROOT))

from openusim_run_experiment.network_attribute_writer import write_network_attributes  # noqa: E402


ATTRIBUTE_LINE = re.compile(r'^(?:default|global)\s+(\S+)\s+"(.*)"$')
ORIGINAL_CBFC = {
    "ns3::UbPort::CbfcInitCreditCell": "6553",
    "ns3::UbPort::CbfcCtrlCrdRtrThldCell": "1024",
    "ns3::UbPort::CbfcRetCellGrainDataPacket": "4",
    "ns3::UbPort::CbfcRetCellGrainControlPacket": "32",
}
EXPECTED_CURRENT_CBFC = {
    "ns3::UbPort::CbfcInitCreditCell": "384",
    "ns3::UbPort::CbfcCtrlCrdRtrThldCell": "160",
    "ns3::UbPort::CbfcRetCellGrainDataPacket": "4",
    "ns3::UbPort::CbfcRetCellGrainControlPacket": "32",
}
OBSERVABILITY_CHANGES = {
    "UB_QUEUE_TRACE_ENABLE": "false",
    "UB_TP_DEBUG_ENABLE": "false",
}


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


def prepare_case() -> dict[str, object]:
    collisions = [
        name for name in (*GENERATED_INPUTS, "output", "runlog") if (TARGET_CASE / name).exists()
    ]
    if collisions:
        raise FileExistsError(f"target has existing generated artifacts: {collisions}")
    TARGET_CASE.mkdir(parents=True, exist_ok=True)

    for name in TOPOLOGY_INPUTS:
        shutil.copy2(SOURCE_CASE / name, TARGET_CASE / name)
    for name in WORKLOAD_INPUTS:
        shutil.copy2(PROFILE_SOURCE / name, TARGET_CASE / name)

    overrides = parse_attributes(PROFILE_SOURCE / "network_attribute.txt")
    overrides.update(ORIGINAL_CBFC)
    overrides.update(OBSERVABILITY_CHANGES)
    packet_trace_value = overrides.pop("UB_PACKET_TRACE_ENABLE")
    writer_result = write_network_attributes(case_dir=TARGET_CASE, explicit_overrides=overrides)
    attribute_path = TARGET_CASE / "network_attribute.txt"
    attribute_text = attribute_path.read_text(encoding="utf-8")
    if "global UB_PACKET_TRACE_ENABLE" not in attribute_text:
        attribute_path.write_text(
            attribute_text + f'global UB_PACKET_TRACE_ENABLE "{packet_trace_value}"\n',
            encoding="utf-8",
        )

    return {
        "case_id": TARGET_CASE.name,
        "source_topology_case": str(SOURCE_CASE.relative_to(REPO_ROOT)),
        "profile_source": str(PROFILE_SOURCE.relative_to(REPO_ROOT)),
        "files": {
            name: {"sha256": sha256(TARGET_CASE / name), "bytes": (TARGET_CASE / name).stat().st_size}
            for name in GENERATED_INPUTS
        },
        "network_attribute_writer": writer_result,
    }


def validate_case() -> dict[str, object]:
    fixed_equal = {
        name: (CURRENT_CASE / name).read_bytes() == (TARGET_CASE / name).read_bytes()
        for name in (*TOPOLOGY_INPUTS, *WORKLOAD_INPUTS)
    }
    if not all(fixed_equal.values()):
        raise ValueError(f"fixed-input mismatch against current case8: {fixed_equal}")

    current = parse_attributes(CURRENT_CASE / "network_attribute.txt")
    target = parse_attributes(TARGET_CASE / "network_attribute.txt")
    current_cbfc = {key: current[key] for key in EXPECTED_CURRENT_CBFC}
    target_cbfc = {key: target[key] for key in ORIGINAL_CBFC}
    if current_cbfc != EXPECTED_CURRENT_CBFC:
        raise ValueError(f"unexpected current CBFC profile: {current_cbfc}")
    if target_cbfc != ORIGINAL_CBFC:
        raise ValueError(f"unexpected original CBFC profile: {target_cbfc}")

    changed_attributes = {
        key: {"from": current.get(key), "to": target.get(key)}
        for key in current.keys() | target.keys()
        if current.get(key) != target.get(key)
    }
    expected_changes = {
        "ns3::UbPort::CbfcInitCreditCell": {"from": "384", "to": "6553"},
        "ns3::UbPort::CbfcCtrlCrdRtrThldCell": {"from": "160", "to": "1024"},
    }
    if changed_attributes != expected_changes:
        raise ValueError(f"unexpected attribute deltas: {changed_attributes}")

    traffic_lines = (TARGET_CASE / "traffic.csv").read_text(encoding="utf-8").splitlines()
    if len(traffic_lines) != 2 or traffic_lines[1] != "0,72,0,536870912,URMA_WRITE,7,10ns,0,":
        raise ValueError(f"unexpected workload: {traffic_lines}")
    return {
        "fixed_inputs_byte_identical_to_case08_fault_64k": fixed_equal,
        "attribute_deltas_from_case08_fault_64k": changed_attributes,
        "original_cbfc_profile": target_cbfc,
        "workload": {
            "source": 72,
            "destination": 0,
            "data_size_bytes": 536870912,
            "op_type": "URMA_WRITE",
            "priority": 7,
        },
    }


def main() -> int:
    missing = [str(path) for path in (SOURCE_CASE, PROFILE_SOURCE, CURRENT_CASE) if not path.is_dir()]
    if missing:
        raise FileNotFoundError(missing)
    case = prepare_case()
    validation = validate_case()
    manifest = {
        "package": str(PACKAGE_ROOT.relative_to(REPO_ROOT)),
        "branch": "codex/rtp-transaction-ack-channel",
        "code_baseline": git_head(),
        "changed_variable": "CBFC profile: 384/160/4/32 current versus 6553/1024/4/32 original",
        "case": case,
        "validation": validation,
    }
    manifest_path = PACKAGE_ROOT / "original_cbfc_input_manifest.json"
    if manifest_path.exists():
        raise FileExistsError(manifest_path)
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(validation, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
