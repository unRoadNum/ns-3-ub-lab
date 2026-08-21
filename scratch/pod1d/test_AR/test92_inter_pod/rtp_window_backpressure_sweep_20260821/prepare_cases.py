#!/usr/bin/env python3
"""Prepare safety-coupled RTP pressure-window treatments from the 512 MiB case."""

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
    / "scratch/pod1d/test_AR/test92_inter_pod/flow_size_pressure_duration_sweep_20260821/cases/flow_512mib"
)
PROFILES = {
    "window_32k": {"inflight": 32768, "wqe_segments": 2048, "ooo": 65536},
    "window_48k": {"inflight": 49152, "wqe_segments": 3072, "ooo": 65536},
    "window_64k": {"inflight": 65536, "wqe_segments": 4096, "ooo": 131072},
}
COPIED_INPUTS = ("node.csv", "topology.csv", "routing_table.csv", "traffic.csv", "traffic.original.csv")
ATTRIBUTE_WRITER_ROOT = REPO_ROOT / ".codex/skills/openusim-run-experiment/scripts"
sys.path.insert(0, str(ATTRIBUTE_WRITER_ROOT))

from openusim_run_experiment.network_attribute_writer import write_network_attributes  # noqa: E402


ATTRIBUTE_LINE = re.compile(r'^(?:default|global)\s+(\S+)\s+"(.*)"$')
WINDOW_KEYS = {
    "ns3::UbTransportChannel::DefaultMaxInflightPacketSize",
    "ns3::UbTransportChannel::DefaultMaxWqeSegNum",
    "ns3::UbTransportChannel::TpOooThreshold",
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


def spec_text(case_id: str, profile: dict[str, int]) -> str:
    return f"""# Experiment Spec: {case_id}

## Planning Mode

- `experiment-group`, interaction treatment.

## Goal

- Test whether RTP profile `({profile['inflight']}, {profile['wqe_segments']}, {profile['ooo']})` pushes selective case08 CBFC pressure to Access `1440:1`.

## Topology And Workload

- Exact case08 topology/routes and one `72 -> 0`, 512 MiB, priority-7 URMA_WRITE task.

## Routing And Transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand RTP, dedicated Transaction ACK channel.
- `DefaultMaxInflightPacketSize={profile['inflight']}`.
- `DefaultMaxWqeSegNum={profile['wqe_segments']}`.
- `TpOooThreshold={profile['ooo']}`; `SelectiveAckBitmapBits=0` remains automatic.

## Network Overrides

- CBFC `384/160`; all non-window settings exactly match the 16K control.

## Observability

- Task, CBFC, Queue, and focused source TP debug enabled.
- Packet, port, lifecycle, and congestion-control traces disabled.

## Execution Record

- Status: pending.
"""


def prepare_case(case_id: str, profile: dict[str, int]) -> dict[str, object]:
    target = PACKAGE_ROOT / "cases" / case_id
    target.mkdir(parents=True, exist_ok=True)
    collisions = [name for name in ("output", "runlog") if (target / name).exists()]
    if collisions:
        raise FileExistsError(f"{case_id} has existing run artifacts: {collisions}")
    for name in COPIED_INPUTS:
        shutil.copy2(SOURCE_CASE / name, target / name)

    overrides = parse_attributes(SOURCE_CASE / "network_attribute.txt")
    overrides.update(
        {
            "ns3::UbTransportChannel::DefaultMaxInflightPacketSize": str(profile["inflight"]),
            "ns3::UbTransportChannel::DefaultMaxWqeSegNum": str(profile["wqe_segments"]),
            "ns3::UbTransportChannel::TpOooThreshold": str(profile["ooo"]),
        }
    )
    packet_trace_value = overrides.pop("UB_PACKET_TRACE_ENABLE")
    writer_result = write_network_attributes(case_dir=target, explicit_overrides=overrides)
    attribute_path = target / "network_attribute.txt"
    attribute_text = attribute_path.read_text(encoding="utf-8")
    if "global UB_PACKET_TRACE_ENABLE" not in attribute_text:
        attribute_path.write_text(
            attribute_text + f'global UB_PACKET_TRACE_ENABLE "{packet_trace_value}"\n',
            encoding="utf-8",
        )
    (target / "experiment-spec.md").write_text(spec_text(case_id, profile), encoding="utf-8")
    return {
        "case_id": case_id,
        **profile,
        "files": {
            name: {"sha256": sha256(target / name), "bytes": (target / name).stat().st_size}
            for name in (*COPIED_INPUTS, "network_attribute.txt")
        },
        "network_attribute_writer": writer_result,
    }


def validate_cases() -> dict[str, object]:
    case_dirs = {case_id: PACKAGE_ROOT / "cases" / case_id for case_id in PROFILES}
    fixed_equal: dict[str, bool] = {}
    for name in COPIED_INPUTS:
        source_payload = (SOURCE_CASE / name).read_bytes()
        fixed_equal[name] = all((case_dir / name).read_bytes() == source_payload for case_dir in case_dirs.values())
    if not all(fixed_equal.values()):
        raise ValueError(f"fixed-input mismatch: {fixed_equal}")

    source_attributes = parse_attributes(SOURCE_CASE / "network_attribute.txt")
    unexpected: dict[str, list[str]] = {}
    observed: dict[str, dict[str, int]] = {}
    for case_id, case_dir in case_dirs.items():
        attributes = parse_attributes(case_dir / "network_attribute.txt")
        unexpected[case_id] = sorted(
            key
            for key in source_attributes.keys() | attributes.keys()
            if source_attributes.get(key) != attributes.get(key) and key not in WINDOW_KEYS
        )
        observed[case_id] = {
            "inflight": int(attributes["ns3::UbTransportChannel::DefaultMaxInflightPacketSize"]),
            "wqe_segments": int(attributes["ns3::UbTransportChannel::DefaultMaxWqeSegNum"]),
            "ooo": int(attributes["ns3::UbTransportChannel::TpOooThreshold"]),
        }
        if observed[case_id] != PROFILES[case_id]:
            raise ValueError(f"{case_id}: profile mismatch {observed[case_id]}")
        if observed[case_id]["ooo"] < observed[case_id]["inflight"]:
            raise ValueError(f"{case_id}: OOO window below inflight")
    if any(unexpected.values()):
        raise ValueError(f"unexpected attribute deltas: {unexpected}")
    return {"fixed_inputs_byte_identical_to_control": fixed_equal, "unexpected_attribute_deltas": unexpected, "profiles": observed}


def main() -> int:
    if not SOURCE_CASE.is_dir():
        raise FileNotFoundError(SOURCE_CASE)
    cases = [prepare_case(case_id, profile) for case_id, profile in PROFILES.items()]
    manifest = {
        "package": str(PACKAGE_ROOT.relative_to(REPO_ROOT)),
        "source_control_case": str(SOURCE_CASE.relative_to(REPO_ROOT)),
        "branch": "codex/rtp-transaction-ack-channel",
        "code_baseline": git_head(),
        "changed_variable": "safety-coupled RTP pressure-window interaction profile",
        "control_profile": {"inflight": 16000, "wqe_segments": 1000, "ooo": 16384},
        "fixed_workload": {"source": 72, "destination": 0, "data_size_bytes": 536870912, "op_type": "URMA_WRITE", "priority": 7},
        "fixed_cbfc": {"initial_credit_cells": 384, "pending_return_threshold_cells": 160},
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
