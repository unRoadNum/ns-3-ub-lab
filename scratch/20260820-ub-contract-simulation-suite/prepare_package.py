#!/usr/bin/env python3
"""Generate the planning artifacts for the UB contract simulation suite."""

from __future__ import annotations

import argparse
import re
import shutil
from dataclasses import dataclass
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent.parent
CASE_ROOT = PACKAGE_ROOT / "cases"
RESULT_ROOT = PACKAGE_ROOT / "results"


@dataclass(frozen=True)
class Case:
    case_id: str
    category: str
    block_id: str
    contract_point: str
    topology: str
    traffic: str
    configuration: tuple[str, ...]
    must_observe: tuple[str, ...]
    must_not_observe: tuple[str, ...]
    evidence: tuple[str, ...]


CASES = (
    Case(
        "topology-fullmesh",
        "01-topology",
        "topology",
        "FullMesh connectivity",
        "fullmesh-4npu",
        "tiny directed AllToAll across all 4 NPUs",
        ("4 hosts", "400Gbps links", "1ns link delay"),
        ("all 12 directed host pairs complete", "each host pair uses its direct link"),
        ("unreachable host pair", "unexpected transit host"),
        ("task_statistics.csv", "port trace", "case topology inventory"),
    ),
    Case(
        "topology-clos",
        "01-topology",
        "topology",
        "Clos connectivity",
        "clos-16npu-4leaf-4spine",
        "tiny directed AllToAll across all 16 NPUs",
        ("16 hosts", "4 leaf switches", "4 spine switches", "4 hosts per leaf"),
        ("all 240 directed host pairs complete", "cross-leaf traffic traverses leaf-spine-leaf"),
        ("unreachable host pair", "traffic completion failure"),
        ("task_statistics.csv", "port trace", "case topology inventory"),
    ),
    Case(
        "topology-3dtorus",
        "01-topology",
        "topology",
        "3D Torus connectivity",
        "3dtorus-2x2x2",
        "tiny directed AllToAll across all 8 NPUs",
        ("2 x 2 x 2 hosts", "wraparound links in X, Y, and Z"),
        ("all 56 directed host pairs complete", "X/Y/Z neighbor and wraparound links are present"),
        ("unreachable host pair", "missing dimension link"),
        ("task_statistics.csv", "port trace", "case topology inventory"),
    ),
    Case(
        "topology-hybrid",
        "01-topology",
        "topology",
        "FullMesh plus Clos hybrid connectivity",
        "ubx-4x4-fullmesh-clos",
        "tiny directed AllToAll across all 16 NPUs",
        (
            "4 groups with 4 hosts per group",
            "group-local 4-host FullMesh",
            "4 L1 planes connecting every host",
            "no L2 or 5808 layer",
        ),
        (
            "all 240 directed host pairs complete",
            "same-group traffic uses a direct host link",
            "cross-group traffic uses one of four two-hop L1 paths",
        ),
        ("host FullMesh used as cross-group transit", "L2 or 5808 node present"),
        ("task_statistics.csv", "port trace", "case topology inventory"),
    ),
    Case(
        "traffic-allreduce",
        "02-traffic",
        "collective",
        "AllReduce traffic completion",
        "clos-16npu-4leaf-4spine",
        "16-rank AllReduce, 1MiB logical input per rank",
        ("algorithm=recursive-halving-doubling",),
        ("all planned phases complete", "all generated transfers complete", "phase dependencies are respected"),
        ("failed transfer", "phase starts before its declared dependency"),
        ("traffic.csv", "task_statistics.csv", "collective validator output"),
    ),
    Case(
        "traffic-allgather",
        "02-traffic",
        "collective",
        "AllGather traffic completion",
        "clos-16npu-4leaf-4spine",
        "16-rank AllGather, 1MiB logical input per rank",
        ("algorithm=recursive-doubling",),
        ("all planned phases complete", "all generated transfers complete", "phase dependencies are respected"),
        ("failed transfer", "phase starts before its declared dependency"),
        ("traffic.csv", "task_statistics.csv", "collective validator output"),
    ),
    Case(
        "traffic-reducescatter",
        "02-traffic",
        "collective",
        "ReduceScatter traffic completion",
        "clos-16npu-4leaf-4spine",
        "16-rank ReduceScatter, 1MiB logical input per rank",
        ("algorithm=recursive-halving",),
        ("all planned phases complete", "all generated transfers complete", "phase dependencies are respected"),
        ("failed transfer", "phase starts before its declared dependency"),
        ("traffic.csv", "task_statistics.csv", "collective validator output"),
    ),
    Case(
        "traffic-alltoall",
        "02-traffic",
        "collective",
        "AllToAll traffic completion",
        "clos-16npu-4leaf-4spine",
        "16-rank AllToAll, 1MiB logical input per rank",
        ("algorithm=pairwise",),
        ("all 240 remote directed rank pairs complete", "completed bytes match generated traffic.csv"),
        ("missing remote rank pair", "completed byte mismatch"),
        ("traffic.csv", "task_statistics.csv", "collective validator output"),
    ),
    Case(
        "traffic-alltoallv",
        "02-traffic",
        "collective",
        "AllToAllV traffic completion",
        "clos-16npu-4leaf-4spine",
        "16-rank pairwise AllToAllV with a fixed nonuniform byte matrix",
        ("algorithm=pairwise", "distribution=fixed-matrix", "matrix seed is not used"),
        ("every nonzero matrix entry completes", "completed bytes match each matrix entry"),
        ("transfer for a zero matrix entry", "completed byte mismatch"),
        ("alltoallv-matrix.csv", "traffic.csv", "task_statistics.csv"),
    ),
    Case(
        "protocol-write",
        "03-protocol",
        "protocol",
        "WRITE protocol behavior and encoded header stack",
        "clos-16npu-4leaf-4spine",
        "one 1MiB URMA_WRITE from NPU 0 to NPU 4",
        ("source=0", "destination=4", "priority=7"),
        ("WRITE completes", "runlog records opType:URMA_WRITE", "captured packet headers decode at each implemented UB layer", "header identities remain consistent"),
        ("header decode failure", "request identity changes between layers"),
        ("packet/header trace", "task_statistics.csv", "protocol field summary"),
    ),
    Case(
        "protocol-read",
        "03-protocol",
        "protocol",
        "READ request/response behavior and encoded header stacks",
        "clos-16npu-4leaf-4spine",
        "one 1MiB URMA_READ from NPU 0 to NPU 4",
        ("source=0", "destination=4", "priority=7"),
        ("READ request and response both appear", "runlog records opType:URMA_READ", "READ completes", "request and response identities correlate"),
        ("response without request", "header decode failure"),
        ("packet/header trace", "task_statistics.csv", "protocol field summary"),
    ),
    Case(
        "transaction-ldst-write",
        "04-network-algorithms/transaction-layer",
        "transaction",
        "LDST MEM_STORE transaction semantics (URMA write intent)",
        "clos-16npu-4leaf-4spine",
        "one 1MiB MEM_STORE from NPU 0 to NPU 4",
        ("opType=MEM_STORE", "priority=7"),
        ("the LDST write transaction completes", "the planned byte count reaches NPU 4"),
        ("unexpected response-data transaction", "incomplete transaction"),
        ("task_statistics.csv", "transaction trace", "lifecycle summary"),
    ),
    Case(
        "transaction-ldst-read",
        "04-network-algorithms/transaction-layer",
        "transaction",
        "LDST MEM_LOAD transaction semantics (URMA read intent)",
        "clos-16npu-4leaf-4spine",
        "one 1MiB MEM_LOAD from NPU 0 to NPU 4",
        ("opType=MEM_LOAD", "priority=7"),
        ("the request reaches NPU 4", "response data returns to NPU 0", "the LDST read completes"),
        ("response without request", "incomplete transaction"),
        ("task_statistics.csv", "transaction trace", "lifecycle summary"),
    ),
    Case(
        "transport-dcqcn",
        "04-network-algorithms/transport-layer/congestion-control",
        "congestion-control",
        "DCQCN feedback loop",
        "clos-16npu-4leaf-4spine",
        "four concurrent 16MiB flows from NPUs 0..3 to NPU 4",
        (
            "congestion-control=DCQCN",
            "priorities=7,7,7,7",
            "KminBytes=5120",
            "KmaxBytes=204800",
            "Pmax=1.0",
        ),
        (
            "at least one DCQCN MARK event occurs",
            "at least one DCQCN CNP feedback event occurs after a MARK",
            "at least one DCQCN SENDER rate-decrease event occurs after CNP feedback",
            "at least one later DCQCN SENDER recovery or rate-increase event occurs",
            "all four flows complete",
        ),
        ("CNP without marking", "flow remains incomplete"),
        ("DCQCN trace", "queue trace", "task_statistics.csv"),
    ),
    Case(
        "transport-caqm",
        "04-network-algorithms/transport-layer/congestion-control",
        "congestion-control",
        "CAQM feedback loop",
        "clos-16npu-4leaf-4spine",
        "four concurrent 16MiB flows from NPUs 0..3 to NPU 4",
        (
            "congestion-control=CAQM",
            "priorities=7,7,7,7",
            "UbCaqmQt=40960 bytes",
            "UbMarkProbability=1.0",
        ),
        (
            "at least one CAQM ACK feedback event occurs",
            "at least one CAQM SENDER response occurs after ACK feedback",
            "all four flows complete",
        ),
        ("sender response without feedback", "flow remains incomplete"),
        ("CAQM trace", "queue trace", "task_statistics.csv"),
    ),
    Case(
        "transport-packet-rr",
        "04-network-algorithms/transport-layer/load-balancing",
        "load-balancing",
        "Per-packet round-robin load balancing",
        "clos-16npu-4leaf-4spine",
        "one 16MiB flow from NPU 0 to NPU 4",
        ("RoutingType=PER_PACKET_SHORTEST_PATHS", "MultipathSelector=ROUND_ROBIN"),
        ("all four equal-cost spine paths carry packets", "candidate selection cycles in round-robin order", "flow completes"),
        ("non-shortest path selected",),
        ("branch-port packet trace", "task_statistics.csv"),
    ),
    Case(
        "transport-packet-ar",
        "04-network-algorithms/transport-layer/load-balancing",
        "load-balancing",
        "Per-packet adaptive load balancing",
        "clos-16npu-4leaf-4spine",
        "four concurrent 16MiB flows from NPUs 0..3 to NPU 4",
        ("RoutingType=PER_PACKET_SHORTEST_PATHS", "MultipathSelector=ADAPTIVE"),
        (
            "at least one routing decision observes unequal candidate queue loads",
            "every unequal-load decision selects a candidate with the minimum observed queue load",
            "all flows complete",
        ),
        ("non-candidate output port selected",),
        ("routing selection trace", "queue trace", "task_statistics.csv"),
    ),
    Case(
        "transport-packet-ecmp",
        "04-network-algorithms/transport-layer/load-balancing",
        "load-balancing",
        "Per-packet ECMP over equal-cost shortest paths",
        "clos-16npu-4leaf-4spine",
        "one 16MiB flow from NPU 0 to NPU 4",
        ("RoutingType=PER_PACKET_SHORTEST_PATHS", "MultipathSelector=HASH64"),
        ("one flow uses at least two equal-cost spine paths", "flow completes"),
        ("non-shortest path selected",),
        ("branch-port packet trace", "task_statistics.csv"),
    ),
    Case(
        "transport-flow-ecmp",
        "04-network-algorithms/transport-layer/load-balancing",
        "load-balancing",
        "Per-flow ECMP over equal-cost shortest paths",
        "clos-16npu-4leaf-4spine",
        "four concurrent 16MiB flows from NPUs 0..3 to NPU 4",
        ("RoutingType=PER_FLOW_SHORTEST_PATHS", "MultipathSelector=HASH64"),
        ("each flow keeps one spine path", "the four flows collectively use at least two spine paths", "all flows complete"),
        ("one flow changes spine path", "non-shortest path selected"),
        ("branch-port packet trace keyed by flow", "task_statistics.csv"),
    ),
    Case(
        "network-per-packet",
        "04-network-algorithms/network-layer/routing",
        "routing",
        "Network-layer per-packet routing behavior",
        "clos-16npu-4leaf-4spine",
        "one 16MiB flow from NPU 0 to NPU 4",
        ("RoutingType=PER_PACKET_SHORTEST_PATHS", "MultipathSelector=ROUND_ROBIN"),
        ("packets from the same flow can use different next hops", "every selected next hop belongs to the route candidate set"),
        ("next hop outside the candidate set",),
        ("routing decision trace", "branch-port packet trace"),
    ),
    Case(
        "network-per-flow",
        "04-network-algorithms/network-layer/routing",
        "routing",
        "Network-layer per-flow routing behavior",
        "clos-16npu-4leaf-4spine",
        "four concurrent 16MiB flows from NPUs 0..3 to NPU 4",
        ("RoutingType=PER_FLOW_SHORTEST_PATHS", "MultipathSelector=HASH64"),
        ("all packets in one flow keep the same next hop", "every selected next hop belongs to the route candidate set"),
        ("one flow changes next hop", "next hop outside the candidate set"),
        ("routing decision trace keyed by flow", "branch-port packet trace"),
    ),
    Case(
        "datalink-pfc",
        "04-network-algorithms/data-link-layer/flow-control",
        "flow-control",
        "PFC pause and resume behavior",
        "clos-16npu-4leaf-4spine",
        "four concurrent 16MiB flows from NPUs 0..3 to NPU 4",
        ("FlowControl=PFC_FIXED", "PfcUpThld=819200 bytes", "PfcLowThld=655360 bytes", "priorities=7,7,7,7"),
        ("PAUSE is emitted after the configured threshold", "affected transmission pauses", "RESUME is emitted after recovery", "all flows complete"),
        ("RESUME before PAUSE", "unrelated priority paused"),
        ("flow-control trace", "queue trace", "task_statistics.csv"),
    ),
    Case(
        "datalink-cbfc",
        "04-network-algorithms/data-link-layer/flow-control",
        "flow-control",
        "CBFC credit consume, block, return, and resume behavior",
        "clos-16npu-4leaf-4spine",
        "four concurrent 16MiB flows from NPUs 0..3 to NPU 4",
        (
            "FlowControl=CBFC",
            "priorities=7,7,7,7",
            "CbfcFlitLenByte=20",
            "CbfcFlitsPerCell=8",
            "CbfcInitCreditCell=32",
            "CbfcRetCellGrainDataPacket=4",
            "CbfcRetCellGrainControlPacket=32",
            "CbfcCtrlCrdRtrThldCell=16",
        ),
        ("credit is consumed", "sending blocks when credit is insufficient", "credit returns", "sending resumes and all flows complete"),
        ("credit becomes negative", "send proceeds without sufficient credit"),
        ("flow-control trace", "queue trace", "task_statistics.csv"),
    ),
    Case(
        "datalink-sp",
        "04-network-algorithms/data-link-layer/packet-arbitration",
        "arbitration",
        "Strict-priority VL arbitration",
        "clos-16npu-4leaf-4spine",
        "four concurrent 16MiB flows: 0->4 priority 7, 1->4 priority 8, 2->4 priority 9, 3->4 priority 9",
        ("VlScheduler=SP", "priorities=7,8,9,9"),
        ("priority 7 is served before priority 8 under common backlog", "priority 8 is served before priority 9", "all four flows eventually complete"),
        ("lower-priority service while a higher-priority eligible queue is continuously backlogged",),
        ("per-VL dequeue trace", "queue trace", "task_statistics.csv"),
    ),
    Case(
        "datalink-dwrr",
        "04-network-algorithms/data-link-layer/packet-arbitration",
        "arbitration",
        "DWRR weighted VL arbitration",
        "clos-16npu-4leaf-4spine",
        "four concurrent 16MiB flows: 0->4 priority 7, 1->4 priority 8, 2->4 priority 9, 3->4 priority 9",
        ("VlScheduler=DWRR", "VlQuantums=7:4096,8:8192,9:16384", "priorities=7,8,9,9"),
        (
            "VLs 7, 8, and 9 all make progress",
            "from the first instant all three VLs are backlogged until the first becomes empty, normalized service ratios are within 20 percent of 1:2:4",
            "both priority-9 flows complete",
        ),
        ("eligible VL starvation", "service order behaves as strict priority"),
        ("per-VL dequeue trace", "queue trace", "task_statistics.csv"),
    ),
)


def yaml_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def yaml_list(values: tuple[str, ...], indent: int = 2) -> str:
    prefix = " " * indent
    if not values:
        return f"{prefix}[]"
    return "\n".join(f"{prefix}- {yaml_quote(value)}" for value in values)


def case_dir(case: Case) -> Path:
    return CASE_ROOT / case.category / case.case_id


def result_dir(case: Case) -> Path:
    return RESULT_ROOT / case.category / case.case_id


def relative(path: Path) -> str:
    return path.relative_to(PACKAGE_ROOT).as_posix()


def evidence_path(case: Case, evidence: str) -> str:
    if evidence == "traffic.csv":
        return relative(case_dir(case) / "traffic.csv")
    if evidence == "alltoallv-matrix.csv":
        return "shared/workloads/alltoallv/alltoallv-matrix.csv"
    if evidence.endswith(".csv"):
        return relative(result_dir(case) / "parsed" / evidence)
    slug = re.sub(r"[^a-z0-9]+", "-", evidence.lower()).strip("-")
    return relative(result_dir(case) / "parsed" / f"{slug}.txt")


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def render_spec(case: Case) -> str:
    config = "\n".join(f"  - {item}" for item in case.configuration)
    observed = "\n".join(f"  - {item}" for item in case.must_observe)
    forbidden = "\n".join(f"  - {item}" for item in case.must_not_observe)
    evidence = "\n".join(f"  - {item}" for item in case.evidence)
    operation_note = (
        "The LDST path uses `MEM_STORE`; the active parser maps it to the LDST store transaction."
        if case.case_id == "transaction-ldst-write"
        else "The LDST path uses `MEM_LOAD`; the active parser maps it to the LDST load transaction."
        if case.case_id == "transaction-ldst-read"
        else "Operation type is `URMA_WRITE` unless the case explicitly states `URMA_READ`."
    )
    return f"""# Experiment Spec: {case.case_id}

## Goal

Validate the contract point: {case.contract_point}.

## Topology

- profile: `{case.topology}`
- link bandwidth: `400Gbps`
- link delay: `1ns`
- host forward delay: `1ns`
- switch forward delay: `150ns`

## Routing Intent

- Use only the routes declared by the selected topology profile.
- Use shortest-path candidates unless this case explicitly tests another candidate scope.

## Workload

- {case.traffic}
- Ordinary functional transfers use `1MiB`; congestion and arbitration transfers use `16MiB`.
- {operation_note}

## Network Configuration

{config}
- Resolve every runtime attribute name and enum value against the generated parameter catalog before case generation.

## Transport Channel Mode

- `on-demand`

## Observability

- Enable only the traces named in Expected Evidence.
- Preserve the exact simulator command, return code, console log, and artifact inventory.

## Expected Evidence

Must observe:
{observed}

Must not observe:
{forbidden}

Evidence sources:
{evidence}

## Pass Condition

The case passes only when every `must observe` item is supported by its named evidence source, no
`must not observe` item occurs, the simulator exits successfully, and all planned traffic completes.

## Execution State

- status: `planned`
- generation: not run
- simulation: not run
"""


def render_expected(case: Case) -> str:
    evidence_contract = "\n".join(
        f"  - name: {yaml_quote(item)}\n    path: {evidence_path(case, item)}"
        for item in case.evidence
    )
    return f"""case_id: {case.case_id}
contract_point: {yaml_quote(case.contract_point)}
must_observe:
{yaml_list(case.must_observe)}
must_not_observe:
{yaml_list(case.must_not_observe)}
evidence_contract:
{evidence_contract}
pass_condition: {yaml_quote('all required observations are evidenced, no forbidden observation occurs, and all planned traffic completes')}
status: planned
"""


def render_matrix() -> str:
    rows = ["version: 1", "cases:"]
    for case in CASES:
        rows.extend(
            (
                f"  - case_id: {case.case_id}",
                f"    block_id: {case.block_id}",
                "    role: single",
                f"    case_dir: {relative(case_dir(case))}",
                f"    result_dir: {relative(result_dir(case))}",
                f"    changed_variable: {yaml_quote(case.contract_point)}",
                f"    topology: {case.topology}",
                f"    traffic: {yaml_quote(case.traffic)}",
                "    fixed_controls:",
                "      - link bandwidth 400Gbps",
                "      - link delay 1ns",
                "      - host forward delay 1ns",
                "      - switch forward delay 150ns",
                "      - on-demand transport channels",
                f"    prediction: {yaml_quote('; '.join(case.must_observe))}",
                f"    reason: {yaml_quote('the selected case directly activates the contracted behavior')}",
                f"    falsification_signal: {yaml_quote('; '.join(case.must_not_observe))}",
                "    metric_checks:",
                *[f"      - {yaml_quote(item)}" for item in case.evidence],
                "    expected_artifacts:",
                f"      - {relative(result_dir(case) / 'expected-result.yaml')}",
                f"      - {relative(result_dir(case) / 'console.log')}",
                *[f"      - {evidence_path(case, item)}" for item in case.evidence],
                "    parallel_group: null",
                "    checkpoint_ids: []",
            )
        )
    return "\n".join(rows)


def render_coverage() -> str:
    lines = ["version: 1", "contract_items:"]
    for index, case in enumerate(CASES, start=1):
        lines.extend(
            (
                f"  - contract_id: UB-CONTRACT-{index:02d}",
                f"    contract_point: {yaml_quote(case.contract_point)}",
                f"    primary_case: {case.case_id}",
                f"    spec: {relative(case_dir(case) / 'experiment-spec.md')}",
                f"    expected_result: {relative(result_dir(case) / 'expected-result.yaml')}",
            )
        )
    return "\n".join(lines)


def render_manifest() -> str:
    lines = [
        "version: 1",
        "package_root: scratch/20260820-ub-contract-simulation-suite",
        f"repo_root: {REPO_ROOT}",
        "generation_state: planned",
        "generation_note: case CSV generation and runtime-catalog binding require separate run-stage approval",
        "cases:",
    ]
    for case in CASES:
        path = f"scratch/20260820-ub-contract-simulation-suite/{relative(case_dir(case))}"
        run_command = (
            "python3.12 ./ns3 run --no-build "
            f"'scratch/ub-quick-example --case-path={path}'"
        )
        lines.extend(
            (
                f"  - case_id: {case.case_id}",
                "    generation_command: null",
                "    generation_status: pending",
                f"    generation_spec: {relative(case_dir(case) / 'experiment-spec.md')}",
                f"    run_command: {yaml_quote(run_command)}",
                f"    console_log: {relative(result_dir(case) / 'console.log')}",
            )
        )
    return "\n".join(lines)


def render_ledger() -> str:
    rows = [
        "# Run Ledger",
        "",
        "- package: `scratch/20260820-ub-contract-simulation-suite`",
        "- branch: `codex/ub-contract-simulation-suite-clean`",
        "- baseline: `origin/next@e9a67cb7b7ff496fbd3e3944aca39596a6c2c7f0`",
        "- checkpoint policy: `continue_full_matrix` after generation approval; safety and repeated failures stop execution",
        "- current state: planning artifacts only; repository is not configured or built in this worktree",
        "",
        "| Case | Status | Command | Return code | Artifacts | Notes |",
        "|---|---|---|---:|---|---|",
    ]
    rows.extend(f"| `{case.case_id}` | pending | not run | - | expected result only | - |" for case in CASES)
    return "\n".join(rows)


README = """# UB Contract Simulation Suite

This package contains 25 small, contract-traceable OpenUSim cases. It separates topology,
collective traffic, protocol behavior, and network algorithms by UB protocol layer.

The planning package does not contain generated case CSVs and does not claim simulation success.
Case generation and execution are later stages recorded in `command-manifest.yaml` and
`run-ledger.md`.

## Layout

```text
experiment-plan.md
contract-coverage.yaml
matrix.yaml
command-manifest.yaml
run-ledger.md
shared/
cases/
results/
```

Every contract item has exactly one primary case in `contract-coverage.yaml`. Reused topology and
traffic definitions live under `shared/`; reuse does not remove the per-case specification or its
expected result.
"""


PLAN = """# UB Contract Simulation Suite Plan

## Claim

Each contracted topology, collective, protocol behavior, and network algorithm can be exercised by
one bounded OpenUSim case whose traffic completes and whose defining behavior is observable.

## Simulator Boundary

Evidence is produced by the ns-3 UnifiedBus model on GitHub `origin/next` at
`38ec479e41cafd6bc83c0b7bfbf02f2fc62c3052`. Results are simulation evidence, not hardware
measurements.

## Package Scope

- 4 topology cases
- 5 collective traffic cases
- 2 protocol cases
- 2 transaction-layer cases
- 6 transport-layer cases
- 2 network-layer routing cases
- 4 data-link-layer cases

Total: 25 cases.

## Shared Controls

- standard Clos: 16 hosts, 4 leaves, 4 spines, 4 hosts per leaf
- link bandwidth: 400Gbps
- link delay: 1ns
- host forward delay: 1ns
- switch forward delay: 150ns
- transport channel mode: on-demand
- functional transfer size: 1MiB
- congestion and arbitration transfer size: 16MiB
- one execution per case in the first package; no seed or scale sweep

## Predictions And Falsification

Predictions and falsification signals are recorded before execution in each case specification and
in `matrix.yaml`. A case passes only when its required observations are present in the named
artifacts, its forbidden observations are absent, and all planned traffic completes.

## Evidence Plan

Use simulator task statistics for completion, packet/port traces for paths, queue traces for load and
backpressure, algorithm traces for congestion and flow control, and per-VL dequeue evidence for
arbitration. Do not use per-port throughput alone as proof of end-to-end completion.

## Checkpoint Policy

`continue_full_matrix` after case generation and explicit execution approval. Stop on unsafe output
collisions, repeated structural generation failure, or a failure that invalidates later cases.

## Artifact Contract

Planning owns the 25-case matrix, predictions, expected-result files, paths, and run command
templates. Run stage may generate the declared CSV inputs and execute the manifest, but may not add
cases or rewrite expected results after observing outputs.
"""


TOPOLOGIES = {
    "fullmesh-4npu": """name: fullmesh-4npu
status: planned
hosts: 0..3
links: every unordered host pair
physical_link_count: 6
route_rule: direct host-to-host only
""",
    "clos-16npu-4leaf-4spine": """name: clos-16npu-4leaf-4spine
status: planned
hosts: 0..15
leaves: 16..19
spines: 20..23
host_leaf_rule: host i connects to leaf 16 + floor(i / 4)
leaf_spine_rule: every leaf connects to every spine
physical_link_count: 32
same_leaf_route: host-leaf-host
cross_leaf_route: host-source_leaf-one_spine-destination_leaf-host
""",
    "3dtorus-2x2x2": """name: 3dtorus-2x2x2
status: planned
hosts: 0..7
coordinate_to_id: id = x * 4 + y * 2 + z
dimensions: [2, 2, 2]
link_rule: each host has plus and minus directional links in X, Y, and Z
parallel_link_rule: plus and minus wrap links are parallel when a dimension has size 2
physical_link_count: 24
route_rule: minimum wraparound dimension-order routes
""",
    "ubx-4x4-fullmesh-clos": """name: ubx-4x4-fullmesh-clos
status: planned
hosts: 0..15
groups: 4
hosts_per_group: 4
l1_switches: 16..19
same_group_links: complete graph within each consecutive four-host group
host_l1_rule: every host connects to every L1 switch
host_ports: local peers on 0..2, port 3 reserved, L1 planes on 4..7
l1_port_rule: L1 port N connects to host N
physical_link_count: 88
same_group_route: direct host-to-host only
cross_group_route: host-one_L1-host
forbidden_transit: group-local host links cannot carry cross-group traffic
""",
}


WORKLOADS = {
    "allreduce": "16 ranks; 1MiB logical input per rank; recursive-halving-doubling.",
    "allgather": "16 ranks; 1MiB logical input per rank; recursive-doubling.",
    "reducescatter": "16 ranks; 1MiB logical input per rank; recursive-halving.",
    "alltoall": "16 ranks; 1MiB logical input per rank; pairwise schedule.",
    "alltoallv": "16 ranks; pairwise schedule; fixed nonuniform 16 x 16 byte matrix with a zero diagonal.",
}


def generate(force: bool) -> None:
    generated_roots = (CASE_ROOT, RESULT_ROOT, PACKAGE_ROOT / "shared")
    if force:
        for root in generated_roots:
            if root.exists():
                shutil.rmtree(root)
    elif any(root.exists() for root in generated_roots):
        raise SystemExit("generated directories already exist; rerun with --force to replace them")

    write(PACKAGE_ROOT / "README.md", README)
    write(PACKAGE_ROOT / "experiment-plan.md", PLAN)
    write(PACKAGE_ROOT / "matrix.yaml", render_matrix())
    write(PACKAGE_ROOT / "contract-coverage.yaml", render_coverage())
    write(PACKAGE_ROOT / "command-manifest.yaml", render_manifest())
    write(PACKAGE_ROOT / "run-ledger.md", render_ledger())

    for name, topology_spec in TOPOLOGIES.items():
        write(
            PACKAGE_ROOT / "shared" / "topologies" / name / "topology-spec.yaml",
            topology_spec,
        )
    for name, description in WORKLOADS.items():
        write(
            PACKAGE_ROOT / "shared" / "workloads" / name / "workload-spec.yaml",
            f"name: {name}\ndescription: {yaml_quote(description)}\nstatus: planned\n",
        )
    matrix_rows = []
    for source in range(16):
        matrix_rows.append(
            [0 if source == destination else (((source * 16 + destination) % 4) + 1) * 65536
             for destination in range(16)]
        )
    write(
        PACKAGE_ROOT / "shared" / "workloads" / "alltoallv" / "alltoallv-matrix.csv",
        "\n".join(",".join(str(value) for value in row) for row in matrix_rows),
    )
    write(
        PACKAGE_ROOT / "shared" / "workloads" / "alltoallv" / "matrix-contract.yaml",
        "size: 16\ndiagonal: zero\ndistribution: fixed-nonuniform\nvalues: alltoallv-matrix.csv\noff_diagonal_formula: '(((source * 16 + destination) mod 4) + 1) * 65536 bytes'\n",
    )
    write(
        PACKAGE_ROOT / "shared" / "network-attributes" / "README.md",
        "# Network Attributes\n\nRun stage must generate a full runtime-catalog snapshot for each case and apply only the overrides declared in its experiment spec.\n",
    )

    for case in CASES:
        write(case_dir(case) / "experiment-spec.md", render_spec(case))
        write(result_dir(case) / "expected-result.yaml", render_expected(case))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="replace generated planning directories")
    args = parser.parse_args()
    generate(args.force)
    print(f"generated {len(CASES)} cases under {PACKAGE_ROOT}")


if __name__ == "__main__":
    main()
