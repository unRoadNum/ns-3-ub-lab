#!/usr/bin/env python3
"""Prepare isolated 50 MB DCQCN and CAQM debug cases from the contract inputs."""

from __future__ import annotations

import csv
import shutil
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
BASE_CASE_ROOT = (
    PACKAGE_ROOT
    / "cases"
    / "04-network-algorithms"
    / "transport-layer"
    / "congestion-control"
)
DEBUG_ROOT = Path(__file__).resolve().parent / "congestion-50mb"
DATA_BYTES = 50 * 1024 * 1024


def write_traffic(path: Path) -> None:
    rows = [
        [task_id, source, 4, DATA_BYTES, "URMA_WRITE", 7, "0ns", 0, ""]
        for task_id, source in enumerate(range(4))
    ]
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(
            [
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
        )
        writer.writerows(rows)


def write_spec(path: Path, algorithm: str) -> None:
    path.write_text(
        f"""# Temporary Debug Spec: congestion-50mb-{algorithm}

This is an isolated debug case and is not part of the contract matrix.

## Workload

- Clos topology: 16 hosts, 4 leaf switches, 4 spine switches.
- Hosts H0-H3 (nodes 0-3) each send 50 MB (52428800 bytes) to H4 (node 4).
- Operation type: URMA_WRITE.

## Debug Links

- Leaf1 -> H4: node 17 port 0.
- Leaf0 -> H0: node 16 port 0.
- H0 -> Leaf0: node 0 port 0.

## Evidence

- runlog/CongestionDebugTrace_node_*.tr
- runlog/QueueTrace_node_0_port_0.tr
- runlog/PortTrace_node_0_port_0.tr
- runlog/task_statistics.csv and runlog/throughput.csv when emitted by the parser
""",
        encoding="utf-8",
    )


def prepare_case(algorithm: str) -> Path:
    source_case = BASE_CASE_ROOT / f"transport-{algorithm}"
    target_case = DEBUG_ROOT / f"transport-{algorithm}"
    if target_case.exists():
        raise FileExistsError(f"refusing to overwrite existing case: {target_case}")
    target_case.mkdir(parents=True)

    for name in ("network_attribute.txt", "node.csv", "topology.csv", "routing_table.csv"):
        shutil.copy2(source_case / name, target_case / name)
    write_traffic(target_case / "traffic.csv")
    write_spec(target_case / "experiment-spec.md", algorithm)
    return target_case


def main() -> None:
    cases = [prepare_case("dcqcn"), prepare_case("caqm")]
    for case in cases:
        print(case)


if __name__ == "__main__":
    main()
