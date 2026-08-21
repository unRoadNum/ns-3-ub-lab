#!/usr/bin/env python3
"""Prepare a focused CBFC pressure-propagation sweep from test90 case08."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = Path(__file__).resolve().parents[5]
SOURCE_CASE = (
    REPO_ROOT
    / "scratch/pod1d/test_AR/test90_cross_pod_72to0_128MB/cases/case08_NPU_L1_lane"
)
CASES = {
    "current_384_160": (384, 160),
    "credit_288_160": (288, 160),
    "credit_288_threshold_256": (288, 256),
}
COPIED_INPUTS = (
    "node.csv",
    "topology.csv",
    "routing_table.csv",
    "traffic.csv",
    "traffic.original.csv",
)
ATTRIBUTE_WRITER_ROOT = REPO_ROOT / ".codex/skills/openusim-run-experiment/scripts"
sys.path.insert(0, str(ATTRIBUTE_WRITER_ROOT))

from openusim_run_experiment.network_attribute_writer import (  # noqa: E402
    write_network_attributes,
)


ATTRIBUTE_LINE = re.compile(r'^(?:default|global)\s+(\S+)\s+"(.*)"$')


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def source_overrides(path: Path) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = ATTRIBUTE_LINE.match(line.strip())
        if match:
            overrides[match.group(1)] = match.group(2)
    if not overrides:
        raise ValueError(f"no network overrides parsed from {path}")
    return overrides


def prepare_case(case_id: str, init_credit: int, return_threshold: int) -> dict[str, object]:
    target = PACKAGE_ROOT / "cases" / case_id
    target.mkdir(parents=True, exist_ok=True)
    collisions = [name for name in ("output", "runlog") if (target / name).exists()]
    if collisions:
        raise FileExistsError(f"{case_id} has existing run artifacts: {collisions}")

    for name in COPIED_INPUTS:
        shutil.copy2(SOURCE_CASE / name, target / name)

    explicit = source_overrides(SOURCE_CASE / "network_attribute.txt")
    explicit.update(
        {
            "ns3::UbPort::CbfcInitCreditCell": str(init_credit),
            "ns3::UbPort::CbfcCtrlCrdRtrThldCell": str(return_threshold),
            "UB_TRACE_PRESET": "custom",
            "UB_LIFECYCLE_TRACE_LEVEL": "OFF",
            "UB_TRACE_ENABLE": "true",
            "UB_TASK_TRACE_ENABLE": "true",
            "UB_PACKET_TRACE_ENABLE": "false",
            "UB_PORT_TRACE_ENABLE": "false",
            "UB_QUEUE_TRACE_ENABLE": "false",
            "UB_FLOW_CONTROL_TRACE_ENABLE": "true",
            "UB_CONGESTION_CONTROL_TRACE_ENABLE": "false",
            "UB_RECORD_PKT_TRACE": "false",
            "UB_PARSE_TRACE_ENABLE": "true",
        }
    )
    # The runtime exposes this global, but the current catalog parser can omit
    # it after an empty lifecycle default. Validate/render the remaining full
    # snapshot first, then pin the supported switch explicitly below.
    packet_trace_value = explicit.pop("UB_PACKET_TRACE_ENABLE")
    writer_result = write_network_attributes(case_dir=target, explicit_overrides=explicit)
    attribute_path = target / "network_attribute.txt"
    attribute_text = attribute_path.read_text(encoding="utf-8")
    if "global UB_PACKET_TRACE_ENABLE" not in attribute_text:
        attribute_path.write_text(
            attribute_text + f'global UB_PACKET_TRACE_ENABLE "{packet_trace_value}"\n',
            encoding="utf-8",
        )

    spec = f"""# Experiment Spec: {case_id}

## Goal

- Test source-Access pressure propagation for one cross-Pod `72 -> 0` 128 MiB flow on case08.

## Topology and workload

- Exact case08 CSV topology and routes; degraded link `1368:1 <-> 2736:0` is `112Gbps`.
- One `72 -> 0`, `134217728 Byte`, `URMA_WRITE`, priority 7 task.

## Routing and transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`; on-demand RTP transport channels.
- Dedicated RTP Transaction ACK transport is supplied by the current build.

## Network overrides

- `CbfcInitCreditCell={init_credit}`.
- `CbfcCtrlCrdRtrThldCell={return_threshold}`.
- Other network and transport settings are copied from the source case.

## Observability

- Task and CBFC flow-control traces enabled; queue, port, packet, per-hop, congestion-control, and lifecycle traces disabled.

## Execution Record

- Status: pending.
"""
    (target / "experiment-spec.md").write_text(spec, encoding="utf-8")

    return {
        "case_id": case_id,
        "cbfc_init_credit_cell": init_credit,
        "cbfc_control_return_threshold_cell": return_threshold,
        "files": {
            name: {
                "sha256": sha256(target / name),
                "bytes": (target / name).stat().st_size,
            }
            for name in (*COPIED_INPUTS, "network_attribute.txt")
        },
        "network_attribute_writer": writer_result,
    }


def validate_cases() -> dict[str, object]:
    case_dirs = {case_id: PACKAGE_ROOT / "cases" / case_id for case_id in CASES}
    fixed_equal: dict[str, bool] = {}
    for name in COPIED_INPUTS:
        payloads = {case_dir.joinpath(name).read_bytes() for case_dir in case_dirs.values()}
        fixed_equal[name] = len(payloads) == 1
    if not all(fixed_equal.values()):
        raise ValueError(f"fixed-control mismatch: {fixed_equal}")

    parsed = {
        case_id: source_overrides(case_dir / "network_attribute.txt")
        for case_id, case_dir in case_dirs.items()
    }
    allowed = {
        "ns3::UbPort::CbfcInitCreditCell",
        "ns3::UbPort::CbfcCtrlCrdRtrThldCell",
    }
    baseline = parsed["current_384_160"]
    unexpected: dict[str, list[str]] = {}
    for case_id, attributes in parsed.items():
        unexpected[case_id] = sorted(
            key
            for key in baseline.keys() | attributes.keys()
            if baseline.get(key) != attributes.get(key) and key not in allowed
        )
    if any(unexpected.values()):
        raise ValueError(f"unexpected attribute deltas: {unexpected}")
    return {"fixed_inputs_identical": fixed_equal, "unexpected_attribute_deltas": unexpected}


def main() -> int:
    if not SOURCE_CASE.is_dir():
        raise FileNotFoundError(SOURCE_CASE)
    cases = [prepare_case(case_id, *values) for case_id, values in CASES.items()]
    manifest = {
        "package": str(PACKAGE_ROOT.relative_to(REPO_ROOT)),
        "source_case": str(SOURCE_CASE.relative_to(REPO_ROOT)),
        "branch": "codex/rtp-transaction-ack-channel",
        "code_baseline": "12da1fe",
        "workload": {
            "source_node": 72,
            "destination_node": 0,
            "data_size_bytes": 134217728,
            "op_type": "URMA_WRITE",
            "priority": 7,
        },
        "cases": cases,
        "validation": validate_cases(),
    }
    (PACKAGE_ROOT / "input_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(manifest["validation"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
