#!/usr/bin/env python3
"""Generate the planning-only 256-rank TEN-vs-UB experiment package.

This script writes package metadata, per-case specifications, and the shared
runtime snapshot. It deliberately does not generate topology/traffic CSVs,
run TEN, build ns-3, or invoke a Unified Bus simulation.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
CATALOG_SOURCE = REPO_ROOT / ".openusim/project/parameter-catalog.json"
RUNNER_SCRIPTS = REPO_ROOT / ".codex/skills/openusim-run-experiment/scripts"
if str(RUNNER_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(RUNNER_SCRIPTS))

from openusim_run_experiment import network_attribute_writer  # noqa: E402


ALGORITHMS = [
    "ar_fullmesh",
    "ar_ring",
    "ar_nhr",
    "ar_nhr_oneshot",
    "ar_rhd",
]
PAYLOADS = [
    ("64KB", 65_536),
    ("256KB", 262_144),
    ("4MB", 4_194_304),
    ("16MB", 16_777_216),
]
TIME_QUANTA_NS = [1, 10, 100]

TOPOLOGIES = {
    "fullmesh256": {
        "display_name": "FullMesh-256",
        "summary": "256 hosts; every host pair has one direct link; no switches.",
        "realization": {
            "hosts": "0..255",
            "links": "all unordered host pairs",
            "link_count": 32_640,
            "host_degree": 255,
            "switches": 0,
            "node_count": 256,
        },
    },
    "ring256": {
        "display_name": "Ring-256",
        "summary": "256 hosts; host i connects to host ((i+1) mod 256); no switches.",
        "realization": {
            "hosts": "0..255",
            "links": "i -- ((i+1) mod 256)",
            "link_count": 256,
            "host_degree": 2,
            "switches": 0,
            "node_count": 256,
        },
    },
    "ndfm16x16": {
        "display_name": "ND-FullMesh-16x16",
        "summary": "host_id=16*row+col; each row and each column is fully connected.",
        "realization": {
            "hosts": "0..255",
            "host_id": "16*row+col, row=0..15, col=0..15",
            "row_links": 16 * (16 * 15 // 2),
            "column_links": 16 * (16 * 15 // 2),
            "link_count": 3_840,
            "host_degree": 30,
            "switches": 0,
            "node_count": 256,
        },
    },
    "clos32l8s": {
        "display_name": "Clos-32Leaf-8Spine",
        "summary": "256 hosts, 32 leaves, and 8 spines; each leaf has 8 hosts and all 8 spines.",
        "realization": {
            "hosts": "0..255",
            "leaf_switches": "256..287",
            "spine_switches": "288..295",
            "leaf(host_i)": "256+floor(i/8)",
            "host_leaf_links": 256,
            "leaf_spine_links": 256,
            "link_count": 512,
            "node_count": 296,
            "leaf_host_degree": 8,
            "leaf_spine_degree": 8,
        },
    },
    "dragonfly256-custom": {
        "display_name": "Dragonfly-256 custom",
        "summary": "Custom Dragonfly-like realization; 16 groups x 4 routers; not canonical Dragonfly-256.",
        "realization": {
            "hosts": "0..255",
            "routers": "256..319",
            "groups": 16,
            "routers_per_group": 4,
            "hosts_per_router": 4,
            "host_router_links": 256,
            "local_router_links": 96,
            "global_router_links": 128,
            "link_count": 480,
            "node_count": 320,
            "display_name": "Dragonfly-256 custom",
            "canonical_dragonfly": False,
            "custom_graph": True,
            "global_rule": (
                "one base link for every group pair (C(16,2)=120), plus extra pairs "
                "(0,1),(2,3),...,(14,15); total 128"
            ),
            "base_slot": "(index of peer among groups except group + group) mod 15",
            "slot_router": (
                "base slots 0..14 map four at a time to router indexes 0..2; "
                "remaining base slots and extra slot 15 map to router index 3"
            ),
            "router_degree": 11,
        },
    },
}

NETWORK_OVERRIDES = {
    "ns3::UbApp::UseShortestPaths": "true",
    "ns3::UbApp::UsePacketSpray": "false",
    "ns3::UbRoutingProcess::RoutingAlgorithm": "HASH",
    "ns3::UbSwitch::FlowControl": "CBFC",
    "ns3::UbSwitch::VlScheduler": "SP",
    "ns3::UbTransportChannel::UseShortestPaths": "true",
    "ns3::UbTransportChannel::UsePacketSpray": "false",
    "ns3::UbTransportChannel::EnableRetrans": "false",
    "UB_CC_ENABLED": "false",
    "UB_FAULT_ENABLE": "false",
}

TRACE_POLICY = {
    "retained_traces": ["TaskTrace"],
    "discarded_traces": ["PortTrace", "PacketTrace", "all_other_optional_traces"],
    "temporary_trace_cleanup": True,
}

COMMON_FIXED_CONTROLS = {
    "rank_count": 256,
    "host_count": 256,
    "communication_domain_count": 1,
    "comm_domain_size": 256,
    "rank_mapping": "rank i -> host i",
    "link_bandwidth": "400Gbps",
    "link_propagation_delay": "10ns",
    "host_forward_delay": "0ns",
    "host_allocation_delay": "0ns",
    "switch_router_forward_delay": "200ns",
    "allocation_delay": "0ns",
    "edge_count": 1,
    "phase_delay": "0ns",
    "priority": 7,
    "op_type": "URMA_WRITE",
    "transport_channel_mode": "on-demand",
    "flow_control": "CBFC",
    "vl_scheduler": "SP",
    "routing_algorithm": "HASH",
    "use_shortest_paths": True,
    "use_packet_spray": False,
    "enable_retrans": False,
    "observability": "balanced",
    "trace_policy": TRACE_POLICY,
    "ten_capacity_slots": 1,
    "ten_forwarding_mode": "action-store-and-forward",
    "ten_intermediate_buffer_model": "unbounded",
    "ten_matching": "deterministic",
    "ten_critical_path": "phase-DAG",
    "ten_routing": "deterministic per-flow HASH over equal-cost shortest candidates",
    "ten_excluded_ub_behaviors": [
        "ACK",
        "CNP",
        "PFC",
        "CBFC",
        "retransmission",
        "congestion control",
    ],
}

PREDICTION = (
    "Within each topology x payload block, the TEN relation for this algorithm "
    "will agree with the corresponding Unified Bus relation; exact equality is a tie."
)
REASON = (
    "The topology, payload, rank mapping, deterministic route contract, and network "
    "controls are shared within the block; only the concrete AllReduce algorithm changes."
)
FALSIFICATION = (
    "A non-tie TEN-vs-UB pairwise relation mismatch in a completed case falsifies the "
    "agreement prediction for that pair; missing or incomplete output is inconclusive."
)


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def write_yaml(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(value, sort_keys=False, allow_unicode=False, width=120),
        encoding="utf-8",
    )


def expected_artifacts() -> dict[str, list[str]]:
    return {
        "traces": ["TaskTrace"],
        "summaries": ["task_statistics.csv", "throughput.csv", "case_summary.json"],
        "logs": ["run.log"],
        "timing": ["wallclock.json"],
    }


def checkpoint_ids(payload_label: str) -> list[str]:
    ids = ["C1_prepare", "C2_ten"]
    ids.append("C3_64KB_canary" if payload_label == "64KB" else "C4_payload_wave")
    ids.append("C5_analysis")
    return ids


def topology_summary(topology_id: str) -> str:
    meta = TOPOLOGIES[topology_id]
    realization = meta["realization"]
    return (
        f"{meta['summary']} nodes={realization['node_count']}; "
        f"links={realization['link_count']}; "
        f"canonical_dragonfly={realization.get('canonical_dragonfly', 'n/a')}"
    )


def case_rows() -> list[dict]:
    rows = []
    order = 0
    for payload_label, payload_bytes in PAYLOADS:
        for topology_id, topology in TOPOLOGIES.items():
            for algorithm in ALGORITHMS:
                order += 1
                case_id = f"{topology_id}__{algorithm}__{payload_label}"
                controls = dict(COMMON_FIXED_CONTROLS)
                controls.update(
                    {
                        "topology": topology_id,
                        "payload_label": payload_label,
                        "payload_bytes": payload_bytes,
                        "concrete_algorithm": algorithm,
                    }
                )
                rows.append(
                    {
                        "case_id": case_id,
                        "matrix_order": order,
                        "display_name": f"{topology['display_name']} / {algorithm} / {payload_label}",
                        "topology": topology_id,
                        "topology_summary": topology_summary(topology_id),
                        "block_id": f"{topology_id}__{payload_label}",
                        "role": "sweep",
                        "payload_label": payload_label,
                        "payload_bytes": payload_bytes,
                        "algorithm": algorithm,
                        "changed_variable": "algorithm",
                        "fixed_controls": controls,
                        "prediction": PREDICTION,
                        "reason": REASON,
                        "falsification_signal": FALSIFICATION,
                        "expected_artifacts": expected_artifacts(),
                        "checkpoint_ids": checkpoint_ids(payload_label),
                        "parallel_group": "serial_case_execution",
                        "case_dir": f"cases/{case_id}",
                    }
                )
    return rows


def render_case_spec(row: dict, snapshot_hash: str) -> str:
    topology = TOPOLOGIES[row["topology"]]
    realization = topology["realization"]
    dragonfly_note = ""
    if row["topology"] == "dragonfly256-custom":
        dragonfly_note = """
 - this is a custom Dragonfly-like realization; it is not canonical Dragonfly-256
 - `canonical_dragonfly=false`; `custom_graph=true`
 - global links: one link for every group pair plus extra pairs (0,1), (2,3), ..., (14,15)
 - router mapping: `router_id=256+4*group+index`; each router has 4 global links
 - cross-group global-hop count is diagnostic only; it is not a route rejection condition
"""
    return f"""# Experiment Spec

## Planning Mode
- `experiment-group`
- `comparison_mode=absolute-sweep`
- `role=sweep`
- `case_id={row['case_id']}`
- `matrix_order={row['matrix_order']}`

## Goal
- Validate relative AllReduce algorithm ordering between TEN and Unified Bus for the `{row['block_id']}` block.
- Absolute completion time is diagnostic; it is not the accuracy target.

## Topology
- topology: `{row['topology']}` ({topology['display_name']})
- topology summary: {topology['summary']}
- node count: `{realization['node_count']}`
- physical link count: `{realization['link_count']}`
{dragonfly_note}

## Workload
- workload family: AllReduce
- concrete algorithm: `{row['algorithm']}`
- payload bytes per rank: `{row['payload_bytes']}` (`{row['payload_label']}`)
- rank count: `256`; host count: `256`
- communication domain: `1` domain of size `256`
- rank mapping: rank `i` maps explicitly to host `i`
- traffic operation: `URMA_WRITE`
- algorithm and payload are the changed variables inside the topology x payload block.

## Routing Intent
- Unified Bus routing algorithm: `HASH`
- `UseShortestPaths=true`; `UsePacketSpray=false`
- route source: all equal-cost shortest candidates are exposed per destination port
- route selection: deterministic per-flow HASH over the normalized shortest candidate set
- no packet spray, non-shortest routes, or algorithm-specific route optimization

## Network Controls
- bandwidth: `400Gbps`; link propagation: `10ns`
- host forward/allocation delay: `0ns`
- switch/router forward delay: `200ns`
- `allocationDelay=0ns`; `edge_count=1`; `phase_delay=0ns`; priority `7`
- `FlowControl=CBFC`; `VlScheduler=SP`; `EnableRetrans=false`
- transport channel mode: `on-demand`; no `transport_channel.csv`
- all resolved attributes come from the shared snapshot `{snapshot_hash}`

## Observability
- selected tier: `balanced`
- retained trace: `TaskTrace`
- discarded final traces: `PortTrace`, `PacketTrace`, and all other optional traces
- temporary trace cleanup: `true`
- retained summaries: `task_statistics.csv`, `throughput.csv`, `case_summary.json`
- retained log: `run.log`

## TEN Model
- prediction quantums: `1ns`, `10ns`, `100ns`
- `1ns` is the primary result; `10ns` and `100ns` are sensitivity results
- no `0.5ns` prediction
- `capacity_slots=1`; forwarding=`action-store-and-forward`
- intermediate buffer model=`unbounded`
- deterministic matching and phase-DAG critical-path calculation
- explicit rank mapping and per-flow HASH over equal-cost shortest route candidates
- algorithm-level chunk modeling
- TEN excludes ACK, CNP, PFC, CBFC, retransmission, and congestion-control behavior

## Metrics And Evidence
- TEN algorithm metric: modeled `totalTime` and its algorithm relation within the block
- UB algorithm metric: `max(taskCompletesTime(us))` from `task_statistics.csv`
- pairwise relation has three states: less-than, greater-than, or exact tie
- one block has `C(5,2)=10` unordered algorithm pairs
- wallclock comparison records TEN prediction command time versus UB simulation command time
- wallclock excludes package generation and post-run analysis

## Prediction And Falsification
- prediction: {row['prediction']}
- reason: {row['reason']}
- falsification signal: {row['falsification_signal']}

## Checkpoints
- checkpoint IDs: {', '.join(row['checkpoint_ids'])}
- 64KB is the first complete 25-case canary; later payload waves require the checkpoint decision
- safety stops override continuation: repeated no-task completion, incomplete output, output collision, or another declared safety failure

## Artifact Contract
- planned case inputs: `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`
- shared runtime source: `runtime_catalog_snapshot/parameter-catalog.json`
- shared resolved attributes: `runtime_catalog_snapshot/network_attribute.txt`
- planned TEN outputs: `ten_predictions/1ns/`, `ten_predictions/10ns/`, `ten_predictions/100ns/`
- planned simulation outputs: `simulation/` and case-local `output/`
- planned analysis outputs: `analysis/`
- planned wallclock outputs: `wallclock/`

## Pre-Run Theory
- `pre_run_theory=pending-user-decision`
- theory approval, if selected, covers preparation and theory calculation only; it does not authorize `./ns3 run`

## Execution Record
- preparation status: `planned; not started`
- TEN status: `pending; not started`
- simulation status: `pending separate approval`
- no UB simulation has been executed for this package

## Validation Notes
- matrix role is `sweep`; no baseline or treatment is defined
- this case must use the shared runtime catalog and snapshot hash recorded by the package root
- missing, failed, or incomplete outputs remain visible and produce `inconclusive` analysis status
"""


def build_matrix(rows: list[dict], snapshot_hash: str) -> dict:
    return {
        "schema_version": 1,
        "planning_mode": "experiment-group",
        "comparison_mode": "absolute-sweep",
        "baseline": None,
        "case_count": 100,
        "ub_simulation_case_count": 100,
        "block_count": 20,
        "pairwise_comparisons_per_block": 10,
        "total_pairwise_comparisons": 200,
        "ten_prediction_count": 300,
        "ten_prediction_definition": "100 cases x 3 time quantums (1ns, 10ns, 100ns)",
        "ten_time_quantums_ns": TIME_QUANTA_NS,
        "execution_order": "payload-major-then-topology-then-algorithm",
        "fixed_controls": COMMON_FIXED_CONTROLS,
        "algorithms": ALGORITHMS,
        "payloads": [
            {"label": label, "bytes_per_rank": size} for label, size in PAYLOADS
        ],
        "topologies": TOPOLOGIES,
        "runtime_snapshot": {
            "catalog": "runtime_catalog_snapshot/parameter-catalog.json",
            "network_attribute": "runtime_catalog_snapshot/network_attribute.txt",
            "snapshot_hash": snapshot_hash,
            "shared_by_all_cases": True,
        },
        "trace_policy": TRACE_POLICY,
        "prediction_contract": {
            "frozen_before_simulation": True,
            "no_parameter_fitting": True,
            "tie_policy": "exact equality is a third relation; no arbitrary tie break",
            "failed_or_incomplete": "inconclusive; keep the row visible",
        },
        "checkpoint_policy": {
            "name": "pause_after_64KB_canary",
            "canary_case_count": 25,
            "canary_definition": "all five algorithms on all five topologies at 64KB",
            "manual_approval_gate": True,
            "pause_condition": "review preparation, TEN outputs, traces, and safety before later payload waves",
            "safety_stop": "repeated no-task completion, incomplete output, output collision, or another declared safety issue",
        },
        "pre_run_theory": "pending-user-decision",
        "cases": rows,
    }


def build_manifest(rows: list[dict], snapshot_hash: str) -> dict:
    commands = []
    for row in rows:
        case_dir = row["case_dir"]
        ten_commands = []
        for quantum in TIME_QUANTA_NS:
            label = f"{quantum}ns"
            ten_commands.append(
                {
                    "quantum_ns": quantum,
                    "role": "primary" if quantum == 1 else "sensitivity",
                    "output_dir": f"ten_predictions/{label}/{row['case_id']}",
                    "command": (
                        "python3.12 .codex/skills/openusim-theory-validate/scripts/ten_phase_model.py "
                        f"--case-dir {case_dir} --mode phase-dag --algorithm {row['algorithm']} "
                        f"--ranks 256 --bytes-per-rank {row['payload_bytes']} --time-quantum {quantum} "
                        "--capacity-slots 1 --rank-mapping linear --output-profile summary "
                        f"--output-dir ten_predictions/{label}/{row['case_id']}"
                    ),
                }
            )
        commands.append(
            {
                "case_id": row["case_id"],
                "matrix_order": row["matrix_order"],
                "phase": "case-command",
                "cwd": ".",
                "case_dir": case_dir,
                "changed_variable": "algorithm",
                "shared_runtime_snapshot_hash": snapshot_hash,
                "preparation_commands": [
                    f"python3.12 {case_dir}/generate_topology.py",
                    (
                        "python3.12 scratch/ns-3-ub-tools/traffic_maker/build_traffic.py "
                        f"-n 256 -c 256 -b {row['payload_label']} -a {row['algorithm']} "
                        f"-d 0 -o {case_dir}/_traffic_generation --rank-mapping linear"
                    ),
                    f"materialize network_attribute.txt from runtime_catalog_snapshot into {case_dir}",
                ],
                "ten_prediction_commands": ten_commands,
                "simulation_command": (
                    "python3.12 ./ns3 run --no-build "
                    f"'scratch/ub-quick-example --case-path={case_dir} --RngRun=10 "
                    "--dependency-visibility-delay=10ns'"
                ),
                "simulation_output_dir": f"{case_dir}/output",
                "expected_artifacts": row["expected_artifacts"],
                "transport_channel_mode": "on-demand",
                "status": "planned; not executed in stage 2",
            }
        )
    return {
        "schema_version": 1,
        "planning_mode": "experiment-group",
        "package_root": "scratch/20260811-ten-256rank-ranking-validation",
        "matrix_authority": "matrix.yaml",
        "command_count": len(commands),
        "ten_prediction_command_count": len(commands) * len(TIME_QUANTA_NS),
        "ub_simulation_command_count": len(commands),
        "execution_mode": "not executed; requires stage 4 approval",
        "trace_policy": TRACE_POLICY,
        "runtime_snapshot": "runtime_catalog_snapshot/",
        "commands": commands,
    }


def build_plan(snapshot_hash: str) -> str:
    topology_lines = []
    for topology_id, meta in TOPOLOGIES.items():
        realization = meta["realization"]
        topology_lines.append(
            f"| `{topology_id}` | {meta['display_name']} | {realization['node_count']} | "
            f"{realization['link_count']} | {meta['summary']} |"
        )
    algorithm_lines = "\n".join(f"{index}. `{name}`" for index, name in enumerate(ALGORITHMS, 1))
    payload_lines = "\n".join(
        f"{index}. `{label}` = `{size}` bytes" for index, (label, size) in enumerate(PAYLOADS, 1)
    )
    return f"""# Experiment Plan

## Planning Mode
- `experiment-group`
- `comparison_mode=absolute-sweep`
- baseline: none; every matrix row has `role=sweep`
- package root: `scratch/20260811-ten-256rank-ranking-validation`

## Claim
For every topology x payload block, the TEN ordering of the five AllReduce algorithms should agree with the
Unified Bus ordering under the same topology, payload, rank mapping, network controls, and deterministic route
contract. The experiment targets relative ordering, not absolute TEN completion-time accuracy.

## Scope And Counts
- topology count: `5`
- algorithm count: `5`
- payload count: `4`
- UB simulation case count: `100`
- TEN logical prediction count: `300 = 100 cases x 3 quantums`
- time quantums: `1ns` primary, `10ns` and `100ns` sensitivity
- `0.5ns` is not executed or planned
- topology x payload blocks: `20`
- pairwise comparisons per block: `10`
- theoretical total pairwise comparisons: `200`

## Topologies

| id | display name | nodes | links | realization |
|---|---|---:|---:|---|
{chr(10).join(topology_lines)}

`dragonfly256-custom` is a custom Dragonfly-like realization. It has 16 groups x 4 routers, 4 hosts per
router, 256 host-router links, 96 local-router links, and 128 global-router links. It is explicitly
`canonical_dragonfly=false` and `custom_graph=true`; it must not be described as canonical Dragonfly-256.
The global graph uses one base link per group pair plus extra pairs `(0,1), (2,3), ..., (14,15)`.

## Algorithms

{algorithm_lines}

## Payloads

{payload_lines}

## Fixed Controls
- rank_count: `256`; host_count: `256`
- one communication domain; comm_domain_size=`256`
- rank `i` maps to host `i`
- link bandwidth=`400Gbps`; link propagation=`10ns`
- host forwardDelay/allocationDelay=`0ns`
- switch/router forwardDelay=`200ns`
- allocationDelay=`0ns`; edge_count=`1`; phase_delay=`0ns`; priority=`7`
- traffic opType=`URMA_WRITE`; transport channel mode=`on-demand`
- FlowControl=`CBFC`; VlScheduler=`SP`; RoutingAlgorithm=`HASH`
- UseShortestPaths=`true`; UsePacketSpray=`false`; EnableRetrans=`false`
- no baseline/treatment; no hidden matrix rows; no algorithm-specific route optimization

## Routing Contract
- all equal-cost shortest candidates are exposed per destination port
- UB and TEN use deterministic per-flow HASH over the normalized shortest candidate set
- no packet spray, non-shortest routes, or algorithm-specific route optimization
- Dragonfly cross-group global-hop count is diagnostic only and is not a route rejection condition
- topology files and TEN use the same multi-candidate shortest-route contract

## TEN Model
- `capacity_slots=1`
- forwarding mode=`action-store-and-forward`
- intermediate buffers=`unbounded`
- deterministic matching
- phase-DAG critical-path calculation
- explicit rank mapping and algorithm-level chunk modeling
- TEN excludes ACK, CNP, PFC, CBFC, retransmission, and congestion-control behavior
- predictions are frozen before simulation and never fitted to UB results

## Trace Policy
```yaml
trace_policy:
  retained_traces:
    - TaskTrace
  discarded_traces:
    - PortTrace
    - PacketTrace
    - all_other_optional_traces
  temporary_trace_cleanup: true
```

The selected observability tier is `balanced`. Optional traces may be produced temporarily for parser support,
then are removed before final retention. The final evidence set is `TaskTrace`, `task_statistics.csv`,
`throughput.csv`, `run.log`, `case_summary.json`, and `wallclock.json`.

## Prediction And Falsification
- prediction: within every topology x payload block, TEN and UB have the same pairwise relation for each algorithm pair; exact equality is a tie
- reason: topology, payload, rank mapping, route contract, and network controls are fixed inside each block; only the algorithm changes
- falsification: a completed non-tie pairwise relation mismatch; failed or incomplete cases remain `inconclusive`
- absolute completion time is diagnostic only and must not be used to fit TEN parameters

## Metrics And Wallclock
- TEN ranking metric: modeled `totalTime` per algorithm
- UB ranking metric: `max(taskCompletesTime(us))` from `task_statistics.csv`
- pairwise relation: less-than, greater-than, or exact tie
- TEN wallclock: each per-case per-quantum prediction command from process start through output completion
- UB wallclock: each `./ns3 run --no-build` case command from process start through exit
- both wallclock measures exclude package generation and post-run analysis
- all wallclock records are WSL wallclock records and remain separate from simulated time

## Checkpoint Policy
- `C1_prepare`: validate package and case-input generation contract
- `C2_ten`: verify all 300 planned prediction records are present and stable by quantum
- `C3_64KB_canary`: first 25 cases, all algorithms on all topologies at 64KB
- `C4_payload_wave`: later 256KB, 4MB, and 16MB waves after checkpoint approval
- `C5_analysis`: preserve failed, skipped, paused, negative, and inconclusive rows
- manual approval gate: pause after the complete 64KB canary
- safety stops override continuation: repeated no-task completion, incomplete output, output collision, or another declared safety failure

## Runtime Catalog Snapshot
- source: `.openusim/project/parameter-catalog.json`
- resolved catalog: `runtime_catalog_snapshot/parameter-catalog.json`
- resolved attributes: `runtime_catalog_snapshot/network_attribute.txt`
- snapshot hash: `{snapshot_hash}`
- all 100 cases must use this same snapshot and record the same hash
- the snapshot was queried from WSL using `./ns3 run --no-build` metadata flags only

## Artifact Contract
- shared package files: `experiment-plan.md`, `matrix.yaml`, `command-manifest.yaml`, `run-ledger.md`
- shared snapshot: `runtime_catalog_snapshot/`
- planned topology facts: `topology_statistics/`
- planned TEN roots: `ten_predictions/1ns/`, `ten_predictions/10ns/`, `ten_predictions/100ns/`
- planned simulation root: `simulation/`
- planned analysis root: `analysis/`
- planned wallclock root: `wallclock/`
- per-case planned inputs: `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`
- no `transport_channel.csv` because the transport channel mode is `on-demand`
- no `execution-selection.yaml` exists until the user chooses the stage 4 execution partition

## Pre-Run Theory
- `pre_run_theory=pending-user-decision`
- if enabled later, theory preparation/calculation is separate from and does not authorize UB simulation

## Current Status
- planning package generation: complete
- UB simulation: not executed
- TEN prediction: not executed
- next handoff: stage 4 requires explicit user approval
"""


def build_ledger(rows: list[dict], snapshot_hash: str) -> str:
    lines = [
        "# Run Ledger",
        "",
        "- package: `scratch/20260811-ten-256rank-ranking-validation`",
        "- repo root: `D:/Project/ns-3-ub` / WSL path `/mnt/d/Project/ns-3-ub`",
        "- planning mode: `experiment-group`",
        "- matrix authority: `matrix.yaml` (100 rows; unchanged by Run/Theory)",
        "- command authority: `command-manifest.yaml` (100 case commands; 300 nested TEN prediction commands)",
        f"- shared runtime snapshot hash: `{snapshot_hash}`",
        "- observability: `balanced`; final retained traces are TaskTrace only",
        "- pre_run_theory: `pending-user-decision`",
        "- simulation status: `not started; waiting for stage 4 approval`",
        "- checkpoint: pause after the first 25 cases at 64KB",
        "",
        "## Status Semantics",
        "- `planned`: package row exists but preparation has not started",
        "- `ready`: case inputs pass preparation validation",
        "- `success`: requested stage completed with required artifacts",
        "- `failed`: explicit error; row remains visible",
        "- `skipped`: explicit user selection; row remains visible",
        "- `inconclusive`: missing or incomplete evidence prevents a ranking decision",
        "",
        "## Case Status",
        "",
        "| order | case_id | block | topology | algorithm | payload_bytes | preparation | TEN 1ns | TEN 10ns | TEN 100ns | simulation |",
        "|---:|---|---|---|---|---:|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['matrix_order']} | `{row['case_id']}` | `{row['block_id']}` | "
            f"`{row['topology']}` | `{row['algorithm']}` | {row['payload_bytes']} | "
            "planned | pending | pending | pending | pending approval |"
        )
    lines.extend(
        [
            "",
            "## Durable Rules",
            "- matrix rows and manifest commands are never deleted, merged, hidden, or pruned by theory results",
            "- no UB simulation command has run in stage 2",
            "- no TEN prediction command has run in stage 2",
            "- a failed or incomplete case is retained and cannot silently contribute a ranking relation",
            "- no output directory may be shared by two case IDs or by two TEN quantums",
        ]
    )
    return "\n".join(lines) + "\n"


def write_topology_statistics() -> None:
    rows = []
    for topology_id, meta in TOPOLOGIES.items():
        realization = meta["realization"]
        rows.append(
            {
                "topology": topology_id,
                "display_name": meta["display_name"],
                "status": "planned_from_user_contract",
                "node_count": realization["node_count"],
                "link_count": realization["link_count"],
                "host_degree": realization.get("host_degree"),
                "summary": meta["summary"],
                "realization": realization,
            }
        )
    write_text(
        PACKAGE_ROOT / "topology_statistics/topology_statistics.json",
        json.dumps(rows, indent=2, sort_keys=False),
    )
    lines = [
        "# Planned Topology Statistics",
        "",
        "These are planning-contract counts. They are not yet generated CSV observations.",
        "",
        "| topology | nodes | links | host degree | status |",
        "|---|---:|---:|---:|---|",
    ]
    for row in rows:
        lines.append(
            f"| `{row['topology']}` | {row['node_count']} | {row['link_count']} | "
            f"{row.get('host_degree', 'n/a')} | `{row['status']}` |"
        )
    write_text(PACKAGE_ROOT / "topology_statistics/topology_statistics.md", "\n".join(lines))


def write_runtime_snapshot() -> str:
    if not CATALOG_SOURCE.is_file():
        raise FileNotFoundError(CATALOG_SOURCE)
    snapshot_dir = PACKAGE_ROOT / "runtime_catalog_snapshot"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    catalog_target = snapshot_dir / "parameter-catalog.json"
    shutil.copy2(CATALOG_SOURCE, catalog_target)

    catalog = json.loads(catalog_target.read_text(encoding="utf-8"))
    type_ids = sorted(
        {
            entry["parameter_key"].rsplit("::", 1)[0]
            for entry in catalog.get("entries", [])
            if entry.get("kind") == "AddAttribute" and "::" in entry["parameter_key"]
        }
    )
    write_text(snapshot_dir / "type-ids.txt", "\n".join(type_ids))
    write_text(
        snapshot_dir / "query-manifest.json",
        json.dumps(
            {
                "type_id_query": "python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=scratch/2nodes_single-tp --PrintTypeIds'",
                "component_attribute_query": "python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=scratch/2nodes_single-tp --ClassName=<type_id>'",
                "unified_bus_global_query": "python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path=scratch/2nodes_single-tp --PrintUbGlobals'",
                "parser": "openusim_run_experiment.network_attribute_writer",
                "extractor_version": catalog.get("extractor_version"),
                "type_id_count": len(type_ids),
                "catalog_entry_count": catalog.get("entry_count"),
                "add_attribute_count": sum(
                    1 for entry in catalog.get("entries", []) if entry.get("kind") == "AddAttribute"
                ),
                "global_value_count": sum(
                    1 for entry in catalog.get("entries", []) if entry.get("kind") == "GlobalValue"
                ),
                "query_mode": "WSL metadata-only no-build",
            },
            indent=2,
        ),
    )

    network_attribute_writer.write_network_attributes(
        snapshot_dir,
        explicit_overrides=NETWORK_OVERRIDES,
        observability_overrides=network_attribute_writer.observability_preset("balanced"),
    )
    network_attribute_path = snapshot_dir / "network_attribute.txt"
    catalog_hash = sha256(catalog_target)
    network_attribute_hash = sha256(network_attribute_path)
    combined = hashlib.sha256(
        catalog_target.read_bytes() + b"\n" + network_attribute_path.read_bytes()
    ).hexdigest()
    resolved_values = {}
    for line in network_attribute_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        _, key, value = line.split(" ", 2)
        resolved_values[key] = value.strip('"')
    write_text(snapshot_dir / "snapshot_hash.txt", combined)
    write_text(
        snapshot_dir / "snapshot-manifest.json",
        json.dumps(
            {
                "snapshot_schema_version": 1,
                "created_at_utc": utc_now(),
                "catalog": "parameter-catalog.json",
                "network_attribute": "network_attribute.txt",
                "catalog_sha256": catalog_hash,
                "network_attribute_sha256": network_attribute_hash,
                "snapshot_sha256": combined,
                "catalog_entry_count": catalog.get("entry_count"),
                "shared_by_all_cases": True,
                "explicit_overrides": NETWORK_OVERRIDES,
                "observability": "balanced",
                "trace_policy": TRACE_POLICY,
                "resolved_values": resolved_values,
            },
            indent=2,
            sort_keys=True,
        ),
    )
    write_yaml(
        snapshot_dir / "resolved-runtime-catalog.yaml",
        {
            "snapshot_schema_version": 1,
            "catalog_source": str(CATALOG_SOURCE.relative_to(REPO_ROOT)).replace("\\", "/"),
            "catalog_sha256": catalog_hash,
            "network_attribute_sha256": network_attribute_hash,
            "snapshot_sha256": combined,
            "catalog_entry_count": catalog.get("entry_count"),
            "shared_by_all_cases": True,
            "explicit_overrides": NETWORK_OVERRIDES,
            "observability": "balanced",
            "trace_policy": TRACE_POLICY,
            "resolved_values": resolved_values,
        },
    )
    return combined


def write_shared_readmes() -> None:
    readmes = {
        "ten_predictions/1ns/README.md": "Primary TEN prediction output root; no predictions executed in stage 2.\n",
        "ten_predictions/10ns/README.md": "TEN sensitivity prediction output root; no predictions executed in stage 2.\n",
        "ten_predictions/100ns/README.md": "TEN sensitivity prediction output root; no predictions executed in stage 2.\n",
        "simulation/README.md": "UB simulation output root; simulation is pending stage 4 approval.\n",
        "analysis/README.md": "Prediction-vs-actual analysis output root; analysis is pending simulation evidence.\n",
        "wallclock/README.md": "WSL wallclock output root for TEN prediction and UB simulation commands.\n",
        "cases/README.md": "Per-case experiment specs are planned here; case CSV generation is deferred to the approved preparation stage.\n",
    }
    for relative, content in readmes.items():
        write_text(PACKAGE_ROOT / relative, content)


def main() -> None:
    if PACKAGE_ROOT.name != "20260811-ten-256rank-ranking-validation":
        raise ValueError(f"unexpected package root: {PACKAGE_ROOT}")
    if not CATALOG_SOURCE.is_file():
        raise FileNotFoundError(CATALOG_SOURCE)

    snapshot_hash = write_runtime_snapshot()
    rows = case_rows()
    if len(rows) != 100:
        raise AssertionError(f"expected 100 matrix rows, got {len(rows)}")
    if len({row["case_id"] for row in rows}) != 100:
        raise AssertionError("case IDs are not unique")

    for row in rows:
        case_dir = PACKAGE_ROOT / row["case_dir"]
        case_dir.mkdir(parents=True, exist_ok=True)
        write_text(
            case_dir / "experiment-spec.md",
            render_case_spec(row, snapshot_hash),
        )

    matrix = build_matrix(rows, snapshot_hash)
    manifest = build_manifest(rows, snapshot_hash)
    if len(manifest["commands"]) != 100:
        raise AssertionError("command count is not exactly 100")
    if manifest["ten_prediction_command_count"] != 300:
        raise AssertionError("TEN prediction command count is not exactly 300")

    write_yaml(PACKAGE_ROOT / "matrix.yaml", matrix)
    write_yaml(PACKAGE_ROOT / "command-manifest.yaml", manifest)
    write_text(PACKAGE_ROOT / "experiment-plan.md", build_plan(snapshot_hash))
    write_text(PACKAGE_ROOT / "run-ledger.md", build_ledger(rows, snapshot_hash))
    write_topology_statistics()
    write_shared_readmes()

    forbidden_names = {
        "traffic.csv",
        "topology.csv",
        "routing_table.csv",
        "transport_channel.csv",
    }
    forbidden = [
        path.relative_to(PACKAGE_ROOT).as_posix()
        for path in PACKAGE_ROOT.rglob("*")
        if path.is_file() and path.name in forbidden_names
    ]
    if forbidden:
        raise AssertionError(f"planning package contains forbidden generated inputs: {forbidden}")

    print(f"package={PACKAGE_ROOT}")
    print(f"matrix_rows={len(rows)}")
    print(f"case_specs={len(list((PACKAGE_ROOT / 'cases').glob('*/experiment-spec.md')))}")
    print(f"commands={len(manifest['commands'])}")
    print(f"ten_prediction_commands={manifest['ten_prediction_command_count']}")
    print(f"snapshot_sha256={snapshot_hash}")
    print("ub_simulation=not executed")
    print("ten_prediction=not executed")


if __name__ == "__main__":
    main()
