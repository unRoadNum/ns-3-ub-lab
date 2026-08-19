#!/usr/bin/env python3
"""Generate the controlled 32-rank TEN-vs-UB ranking experiment package.

This script owns package generation only.  It prepares topology/traffic inputs and
freezes the TEN predictions; it never invokes ``./ns3 run``.
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path
from textwrap import dedent

import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
TOOLS_DIR = REPO_ROOT / "scratch/ns-3-ub-tools"
TRAFFIC_TOOL = TOOLS_DIR / "traffic_maker/build_traffic.py"
TEN_TOOL = REPO_ROOT / ".codex/skills/openusim-theory-validate/scripts/ten_phase_model.py"
TEN_WALLCLOCK_TOOL = PACKAGE_ROOT / "measure_ten_wallclock.py"
ATTRIBUTE_SCRIPT_DIR = REPO_ROOT / ".codex/skills/openusim-run-experiment/scripts"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
if str(ATTRIBUTE_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(ATTRIBUTE_SCRIPT_DIR))

from openusim_run_experiment.case_checker import check_case_files  # noqa: E402
from openusim_run_experiment.network_attribute_writer import (  # noqa: E402
    observability_preset,
    write_network_attributes,
)


HOST_COUNT = 32
RANK_COUNT = 32
DOMAIN_COUNT = 1
COMM_DOMAIN_SIZE = 32
RANK_MAPPING = "linear"
ALGORITHMS = ["ar_fullmesh", "ar_ring", "ar_nhr", "ar_nhr_oneshot", "ar_rhd"]
PAYLOADS = [
    ("64KB", 65_536),
    ("256KB", 262_144),
    ("1MB", 1_048_576),
    ("4MB", 4_194_304),
]
TOPOLOGY_ORDER = ["fullmesh32", "ring32", "ndfm4x8", "clos8l4s", "dragonfly32"]

COMMON_NETWORK = {
    "link_bandwidth": "400Gbps",
    "link_propagation_delay": "10ns",
    "host_forward_delay": "0ns",
    "host_allocation_delay": "0ns",
    "switch_router_forward_delay": "200ns",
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
}

TEN_CONFIG = {
    "time_quantum_ns": 1,
    "convergence_quantum_ns": 0.5,
    "fallback_quantum_ns": 0.25,
    "capacity_slots": 1,
    "forwarding_mode": "action-store-and-forward",
    "intermediate_buffer_model": "unbounded",
    "matching": "deterministic",
    "critical_path": "phase-DAG",
    "rank_mapping": "explicit rank i -> host i",
    "routing_policy": [
        "explicit path first",
        "shortest hop path otherwise",
        "all equal-hop shortest candidates are exposed in routing_table.csv",
        "per-flow HASH selects one candidate at each switch hop; no packet spray",
    ],
    "excluded_ub_behaviors": ["ACK", "CNP", "PFC", "CBFC", "retransmission", "congestion control"],
}

TOPOLOGY_META = {
    "fullmesh32": {
        "display_name": "FullMesh-32",
        "kind": "fullmesh",
        "hosts": list(range(32)),
        "switches": [],
        "expected_node_count": 32,
        "expected_link_count": 496,
        "expected_host_degree": 31,
        "expected_switch_forward_delay": None,
        "canonical_dragonfly": None,
        "summary": "32 hosts; every host pair has one direct link; no switches.",
    },
    "ring32": {
        "display_name": "Ring-32",
        "kind": "ring",
        "hosts": list(range(32)),
        "switches": [],
        "expected_node_count": 32,
        "expected_link_count": 32,
        "expected_host_degree": 2,
        "expected_switch_forward_delay": None,
        "canonical_dragonfly": None,
        "summary": "32 hosts; link i--((i+1) mod 32); no switches.",
    },
    "ndfm4x8": {
        "display_name": "ND-FullMesh-4x8",
        "kind": "ndfm4x8",
        "hosts": list(range(32)),
        "switches": [],
        "expected_node_count": 32,
        "expected_link_count": 160,
        "expected_host_degree": 10,
        "expected_switch_forward_delay": None,
        "canonical_dragonfly": None,
        "summary": "host_id=8*row+col; row K8 plus column K4; 112+48=160 links.",
    },
    "clos8l4s": {
        "display_name": "Clos-8Leaf-4Spine",
        "kind": "clos8l4s",
        "hosts": list(range(32)),
        "switches": list(range(32, 44)),
        "expected_node_count": 44,
        "expected_link_count": 64,
        "expected_host_degree": 1,
        "expected_switch_forward_delay": "200ns",
        "canonical_dragonfly": None,
        "summary": "32 hosts, leaves 32..39, spines 40..43; 32 host-leaf + 32 leaf-spine links.",
    },
    "dragonfly32": {
        "display_name": "Dragonfly-32",
        "kind": "dragonfly32",
        "hosts": list(range(32)),
        "switches": list(range(32, 64)),
        "expected_node_count": 64,
        "expected_link_count": 112,
        "expected_host_degree": 1,
        "expected_switch_forward_delay": "200ns",
        "canonical_dragonfly": False,
        "summary": "Custom Dragonfly-like 32-rank realization; 8 groups x 4 routers; not canonical Dragonfly.",
    },
}


TOPOLOGY_SCRIPT = dedent(
    r'''
    #!/usr/bin/env python3
    from __future__ import annotations

    import csv
    import sys
    from itertools import combinations
    from pathlib import Path

    import networkx as nx

    CASE_DIR = Path(__file__).resolve().parent
    REPO_ROOT = CASE_DIR.parents[3]
    sys.path.insert(0, str(REPO_ROOT / "scratch/ns-3-ub-tools"))
    import net_sim_builder as netsim

    TOPOLOGY_ID = "__TOPOLOGY_ID__"
    HOST_NUM = 32
    BANDWIDTH = "400Gbps"
    DELAY = "10ns"

    def add_host(graph, node_id):
        graph.add_netisim_host(node_id, allocation_delay="0ns", forward_delay="0ns", system_id=0)

    def add_switch(graph, node_id):
        graph.add_netisim_node(node_id, allocation_delay="0ns", forward_delay="200ns", system_id=0)

    def add_link(graph, left, right):
        graph.add_netisim_edge(left, right, bandwidth=BANDWIDTH, delay=DELAY, edge_count=1)

    def dragonfly_router_id(group_id, router_index):
        return 32 + 4 * group_id + router_index

    def dragonfly_base_slot(group_id, peer_group_id):
        partners = [value for value in range(8) if value != group_id]
        return (partners.index(peer_group_id) + group_id) % 7

    def dragonfly_router_for_slot(group_id, slot):
        # Slots 0..6 are the seven base K8 group-pair links; slot 7 is the extra edge.
        router_index = slot // 2 if slot < 7 else 3
        return dragonfly_router_id(group_id, router_index)

    def build_graph():
        graph = netsim.NetworkSimulationGraph()
        for host_id in range(HOST_NUM):
            add_host(graph, host_id)

        if TOPOLOGY_ID == "fullmesh32":
            for left, right in combinations(range(HOST_NUM), 2):
                add_link(graph, left, right)
        elif TOPOLOGY_ID == "ring32":
            for host_id in range(HOST_NUM):
                add_link(graph, host_id, (host_id + 1) % HOST_NUM)
        elif TOPOLOGY_ID == "ndfm4x8":
            for row in range(4):
                row_hosts = [8 * row + col for col in range(8)]
                for left, right in combinations(row_hosts, 2):
                    add_link(graph, left, right)
            for col in range(8):
                col_hosts = [8 * row + col for row in range(4)]
                for left, right in combinations(col_hosts, 2):
                    add_link(graph, left, right)
        elif TOPOLOGY_ID == "clos8l4s":
            for node_id in range(32, 44):
                add_switch(graph, node_id)
            for host_id in range(32):
                add_link(graph, host_id, 32 + host_id // 4)
            for leaf_id in range(32, 40):
                for spine_id in range(40, 44):
                    add_link(graph, leaf_id, spine_id)
        elif TOPOLOGY_ID == "dragonfly32":
            for router_id in range(32, 64):
                add_switch(graph, router_id)
            for host_id in range(32):
                add_link(graph, host_id, 32 + host_id)
            for group_id in range(8):
                routers = [dragonfly_router_id(group_id, index) for index in range(4)]
                for left, right in combinations(routers, 2):
                    add_link(graph, left, right)
            extra_pairs = {(0, 1), (2, 3), (4, 5), (6, 7)}
            for left_group, right_group in combinations(range(8), 2):
                left_router = dragonfly_router_for_slot(
                    left_group, dragonfly_base_slot(left_group, right_group)
                )
                right_router = dragonfly_router_for_slot(
                    right_group, dragonfly_base_slot(right_group, left_group)
                )
                add_link(graph, left_router, right_router)
                if (left_group, right_group) in extra_pairs:
                    extra_left = dragonfly_router_for_slot(left_group, 7)
                    extra_right = dragonfly_router_for_slot(right_group, 7)
                    if {left_router, right_router} == {extra_left, extra_right}:
                        raise ValueError("extra Dragonfly global link overlaps its base endpoint pair")
                    add_link(graph, extra_left, extra_right)
        else:
            raise ValueError(f"unsupported topology: {TOPOLOGY_ID}")

        if TOPOLOGY_ID == "dragonfly32":
            for router_id in range(32, 64):
                if graph.degree(router_id) != 6:
                    raise ValueError(f"Dragonfly router {router_id} must have six physical ports")
        return graph

    def write_shortest_candidate_routes(graph):
        # Build the complete shortest-distance matrix once.  This exposes every
        # first-hop candidate that can still reach the requested destination port
        # on a shortest path, without enumerating exponentially many paths.
        all_distances = {
            node: nx.single_source_shortest_path_length(graph, node)
            for node in graph.nodes
        }
        rows = []
        host_ids = list(range(HOST_NUM))
        for target in host_ids:
            target_distances = all_distances[target]
            for current in sorted(graph.nodes):
                if current == target:
                    continue
                distance = target_distances[current]
                source_distances = all_distances[current]
                if distance == 1:
                    predecessor_ports = {
                        port
                        for port in graph.get_link_ports(target, current)
                    }
                    candidate_ports = sorted(
                        port for port in graph.get_link_ports(current, target)
                    )
                    for target_port in sorted(predecessor_ports):
                        rows.append(
                            (
                                current,
                                target,
                                target_port,
                                " ".join(str(port) for port in candidate_ports),
                                " ".join(str(distance) for _ in candidate_ports),
                            )
                        )
                    continue

                target_predecessors = []
                for predecessor in graph.neighbors(target):
                    if source_distances.get(predecessor) != distance - 1:
                        continue
                    for target_port in graph.get_link_ports(target, predecessor):
                        target_predecessors.append((predecessor, target_port))

                first_hops = [
                    (next_hop, out_port)
                    for next_hop in graph.neighbors(current)
                    if target_distances.get(next_hop) == distance - 1
                    for out_port in graph.get_link_ports(current, next_hop)
                ]
                for predecessor, target_port in sorted(target_predecessors, key=lambda item: item[1]):
                    candidate_ports = sorted(
                        out_port
                        for next_hop, out_port in first_hops
                        if all_distances[next_hop].get(predecessor) == distance - 2
                    )
                    if not candidate_ports:
                        raise ValueError(
                            f"no shortest candidate for {current}->{target} via dstPortId {target_port}"
                        )
                    rows.append(
                        (
                            current,
                            target,
                            target_port,
                            " ".join(str(port) for port in candidate_ports),
                            " ".join(str(distance) for _ in candidate_ports),
                        )
                    )

        with (CASE_DIR / "routing_table.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"])
            writer.writerows(rows)

        seen = set()
        for current, target, target_port, out_ports, metrics in rows:
            key = (current, target, target_port)
            if key in seen:
                raise ValueError(f"duplicate route rule for {key}")
            seen.add(key)
        expected = HOST_NUM * (len(graph.nodes) - 1)
        if len({(source, target) for source, target, *_ in rows}) < expected:
            raise ValueError("routing table does not cover every ordered host pair")

    def main():
        graph = build_graph()
        graph.output_dir = str(CASE_DIR) + "/"
        graph.build_graph_config()
        write_shortest_candidate_routes(graph)
        graph.write_config(include_transport=False)

    if __name__ == "__main__":
        main()
    '''
).strip() + "\n"


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def write_yaml(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(value, sort_keys=False, allow_unicode=False, width=120), encoding="utf-8"
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def expand_range(value: str) -> list[int]:
    text = str(value).strip()
    if ".." not in text:
        return [int(text)]
    start, end = (int(part) for part in text.split("..", 1))
    return list(range(start, end + 1))


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def observed_topology_stats(case_dir: Path, topology_id: str) -> dict:
    node_rows = read_csv(case_dir / "node.csv")
    topology_rows = read_csv(case_dir / "topology.csv")
    route_rows = read_csv(case_dir / "routing_table.csv")
    node_types: Counter[str] = Counter()
    node_ids: list[int] = []
    for row in node_rows:
        ids = expand_range(row["nodeId"])
        node_ids.extend(ids)
        node_types[row["nodeType"]] += len(ids)
    degrees: Counter[int] = Counter()
    unique_edges: set[tuple[int, int]] = set()
    for row in topology_rows:
        left, right = int(row["nodeId1"]), int(row["nodeId2"])
        edge = tuple(sorted((left, right)))
        if edge in unique_edges:
            raise ValueError(f"duplicate physical edge in {case_dir}: {edge}")
        unique_edges.add(edge)
        degrees[left] += 1
        degrees[right] += 1
    host_degrees = {str(host): degrees[host] for host in range(HOST_COUNT)}
    route_keys = {(int(row["nodeId"]), int(row["dstNodeId"]), int(row["dstPortId"])) for row in route_rows}
    return {
        "topology": topology_id,
        "node_count_observed": len(node_ids),
        "node_type_counts_observed": dict(node_types),
        "link_count_observed": len(topology_rows),
        "unique_link_count_observed": len(unique_edges),
        "host_degree_min": min(host_degrees.values()),
        "host_degree_max": max(host_degrees.values()),
        "host_degrees": host_degrees,
        "routing_row_count": len(route_rows),
        "routing_key_count": len(route_keys),
        "expected": {
            "node_count": TOPOLOGY_META[topology_id]["expected_node_count"],
            "link_count": TOPOLOGY_META[topology_id]["expected_link_count"],
            "host_degree": TOPOLOGY_META[topology_id]["expected_host_degree"],
        },
        "counts_match": (
            len(node_ids) == TOPOLOGY_META[topology_id]["expected_node_count"]
            and len(topology_rows) == TOPOLOGY_META[topology_id]["expected_link_count"]
            and len(unique_edges) == len(topology_rows)
            and min(host_degrees.values()) == TOPOLOGY_META[topology_id]["expected_host_degree"]
            and max(host_degrees.values()) == TOPOLOGY_META[topology_id]["expected_host_degree"]
        ),
    }


def write_case_spec(case_dir: Path, topology_id: str, algorithm: str, payload_label: str, payload_bytes: int, *, final: bool = False, input_hashes: dict | None = None) -> None:
    meta = TOPOLOGY_META[topology_id]
    hash_text = ""
    if input_hashes:
        hash_text = "\n".join(f"- `{name}`: `{value}`" for name, value in input_hashes.items())
    status = "prepared and TEN predictions frozen" if final else "generation in progress"
    content = f"""# Case {case_dir.name}

- schema_version: 1
- planning_mode: `experiment-group`
- comparison_mode: `absolute-sweep`
- role: `sweep` (no baseline/treatment)
- case_id: `{case_dir.name}`
- topology: `{topology_id}` ({meta['display_name']})
- algorithm case label: `{algorithm}`
- payload label: `{payload_label}`
- payload bytes per rank: `{payload_bytes}` bytes
- rank count: `{RANK_COUNT}`; host count: `{HOST_COUNT}`
- communication domains: `{DOMAIN_COUNT}`; `comm_domain_size`: `{COMM_DOMAIN_SIZE}`
- rank mapping: `rank i -> host i`, explicit linear mapping

## Claim and metric

This case belongs to the `{topology_id} x {payload_label}` block.  The primary claim is
pairwise algorithm-ordering agreement: TEN and Unified Bus are compared only within this
topology and payload block.  One block contains 10 unordered algorithm pairs; absolute
completion times are diagnostic and are not the accuracy target.

## Topology

{meta['summary']}

- expected nodes: `{meta['expected_node_count']}`
- expected physical links: `{meta['expected_link_count']}`
- expected host degree: `{meta['expected_host_degree']}`
- switch/router forward delay: `{meta['expected_switch_forward_delay'] or 'none'}`
- `canonical_dragonfly`: `{str(meta['canonical_dragonfly']).lower() if meta['canonical_dragonfly'] is not None else 'not_applicable'}`
- route policy: all equal-cost shortest candidates are exposed; UB/TEN use deterministic per-flow HASH selection without packet spray

## Unified Bus controls

- bandwidth: `400Gbps`; link propagation: `10ns`; host forward/allocation: `0ns`
- switch/router forward: `200ns`; `edge_count=1`; phase delay: `0ns`; priority: `7`
- `opType=URMA_WRITE`; transport channel mode: `on-demand` (no `transport_channel.csv`)
- `FlowControl=CBFC`; `VlScheduler=SP`; `RoutingAlgorithm=HASH`
- `UseShortestPaths=true`; `UsePacketSpray=false`; `EnableRetrans=false`
- equal-cost shortest candidates are exposed for HASH; no packet spray, non-shortest routes, or algorithm-specific route optimization
- CBFC is a simulator-only lossless backpressure choice; TEN does not model CBFC, ACK, CNP, PFC, retransmission, or congestion control.
- all other runtime attributes come from the generated current runtime catalog snapshot.

## TEN controls

- main `time_quantum=1ns`; convergence check `0.5ns`; fallback `0.25ns` only if ordering changes
- `capacity_slots=1`; forwarding `action-store-and-forward`; intermediate buffers `unbounded`
- deterministic matching and phase-DAG critical-path calculation
- algorithm-level chunk model; explicit rank mapping; per-flow HASH over equal-cost shortest candidates
- predictions are frozen before any simulation; no fitting against simulator results

## Artifact contract

- inputs: `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`
- TEN outputs: `output/ten/1ns/` and `output/ten/0.5ns/`
- simulation output: `output/` (`runlog/`, `task_statistics.csv`, `throughput.csv` after an approved run)
- analysis output: `output/analysis/`

## Preparation status

- status: **{status}**
- simulation executed: **no**
- generated_at_utc: `{now_utc()}`

## Input hashes

{hash_text or '- pending finalization'}
"""
    write_text(case_dir / "experiment-spec.md", content)


def build_case_rows() -> list[dict]:
    rows = []
    order = 1
    for payload_label, payload_bytes in PAYLOADS:
        for topology_id in TOPOLOGY_ORDER:
            for algorithm in ALGORITHMS:
                case_id = f"{topology_id}__{algorithm}__{payload_label}"
                rows.append(
                    {
                        "case_id": case_id,
                        "canonical_order": order,
                        "block_id": f"{topology_id}__{payload_label}",
                        "topology": topology_id,
                        "algorithm": algorithm,
                        "payload_label": payload_label,
                        "payload_bytes": payload_bytes,
                        "role": "sweep",
                        "canary": payload_label == "64KB",
                        "case_dir": f"scratch/{PACKAGE_ROOT.name}/cases/{case_id}",
                        "topology_summary": TOPOLOGY_META[topology_id]["summary"],
                        "expected_artifacts": [
                            "generate_topology.py", "node.csv", "topology.csv", "routing_table.csv",
                            "traffic.csv", "network_attribute.txt",
                            "output/ten/1ns/ten_algorithm_ranking.csv",
                            "output/ten/0.5ns/ten_algorithm_ranking.csv",
                            "output/task_statistics.csv", "output/throughput.csv", "output/runlog/",
                            "output/analysis/",
                        ],
                    }
                )
                order += 1
    if len(rows) != 100 or len({row["case_id"] for row in rows}) != 100:
        raise AssertionError("case matrix must contain exactly 100 unique IDs")
    return rows


def experiment_plan_document(rows: list[dict]) -> dict:
    return {
        "schema_version": 1,
        "package_root": f"scratch/{PACKAGE_ROOT.name}",
        "planning_mode": "experiment-group",
        "comparison_mode": "absolute-sweep",
        "baseline": None,
        "claim": "For every topology x payload block, TEN pairwise AllReduce algorithm ordering agrees with Unified Bus ordering.",
        "primary_metric": "pairwise ordering agreement within the same topology and payload block",
        "secondary_metrics": ["matched_pairs_of_10", "full_block_pass", "TEN 1ns vs 0.5ns stability"],
        "case_count": 100,
        "block_count": 20,
        "pairwise_comparisons_per_block": 10,
        "total_pairwise_comparisons": 200,
        "execution_order": "payload-major-then-topology-then-algorithm",
        "checkpoint_policy": {
            "name": "pause_after_64KB_canary",
            "canary_case_count": 25,
            "canary_definition": "all five algorithms on all five topologies at 64KB",
            "pause_condition": "inspect prepared inputs, TEN stability, drops/retransmissions and initial pairwise facts before remaining 75 simulations",
        },
        "fixed_controls": {
            "rank_count": RANK_COUNT,
            "host_count": HOST_COUNT,
            "communication_domain_count": DOMAIN_COUNT,
            "comm_domain_size": COMM_DOMAIN_SIZE,
            "rank_mapping": "rank i -> host i",
            **COMMON_NETWORK,
            "protocol_model_boundary": "TEN excludes UB protocol feedback and congestion behavior; simulator uses CBFC with retransmission disabled.",
        },
        "algorithms": ALGORITHMS,
        "payloads": [{"label": label, "bytes_per_rank": value} for label, value in PAYLOADS],
        "topologies": TOPOLOGY_META,
        "ten": TEN_CONFIG,
        "prediction_contract": {
            "frozen_before_simulation": True,
            "no_parameter_fitting": True,
            "ties": "exact equal modeled totalTime is relation=tie; no tolerance post-processing",
            "unstable_block": "if 1ns/0.5ns ordering changes, run 0.25ns; persistent change is TEN-unstable/inconclusive",
        },
        "falsification_signal": "Any block with matched_pairs < 10, or persistent TEN instability, falsifies the corresponding ordering claim.",
        "evidence_plan": [
            "topology counts and deterministic route coverage",
            "traffic byte units and phase DAG inputs",
            "resolved runtime catalog snapshot shared by all cases",
            "TEN ranking and pairwise files at 1ns and convergence quantum",
            "TEN evaluator process wall-clock records for every case and quantum",
            "Unified Bus task timing, throughput and runlog evidence",
        ],
        "simulation_approval": "pending separate explicit approval after TEN/preparation review",
    }


def command_manifest(rows: list[dict]) -> dict:
    commands = []
    for row in rows:
        commands.append(
            {
                "case_id": row["case_id"],
                "canonical_order": row["canonical_order"],
                "case_dir": row["case_dir"],
                "block_id": row["block_id"],
                "topology": row["topology"],
                "algorithm": row["algorithm"],
                "payload": row["payload_label"],
                "canary": row["canary"],
            }
        )
    return {
        "schema_version": 1,
        "package_root": f"scratch/{PACKAGE_ROOT.name}",
        "source_matrix": "matrix.yaml",
        "selection_path": "execution-selection.yaml",
        "parallelism": 1,
        "execution_order": "payload-major-then-topology-then-algorithm",
        "prepare_only": True,
        "simulation_requires_separate_explicit_approval": True,
        "checkpoint_policy": "pause_for_user_after_first_25_64KB_cases",
        "command_templates": {
            "prepare_topology": {
                "phase": "prepare-only",
                "command": "python3.12 {case_dir}/generate_topology.py",
                "expected": ["node.csv", "topology.csv", "routing_table.csv"],
                "forbidden": ["./ns3 run", "write-outside-package"],
            },
            "prepare_traffic": {
                "phase": "prepare-only",
                "command": "python3.12 scratch/ns-3-ub-tools/traffic_maker/build_traffic.py -n 32 -c 32 -b {payload_label} -a {algorithm} -d 0 -o {case_dir}/_traffic_generation --rank-mapping linear",
                "expected": ["traffic.csv"],
                "data_size_unit": "bytes in CSV; label is display-only",
            },
            "prepare_attributes": {
                "phase": "prepare-only",
                "command": "network_attribute_writer.write_network_attributes(case_dir, explicit_overrides, balanced_observability)",
                "expected": ["network_attribute.txt"],
                "catalog": "runtime-catalog/parameter-catalog.json",
            },
            "validate_case": {
                "phase": "prepare-only",
                "command": "case_checker.check_case_files(case_dir, transport_channel_mode='on-demand') plus exact topology/route/traffic checks",
                "expected": ["status=ok"],
            },
            "ten_main": {
                "phase": "ten-pre",
                "command": "python3.12 .codex/skills/openusim-theory-validate/scripts/ten_phase_model.py --case-dir {case_dir} --mode phase-dag --algorithm {algorithm} --ranks 32 --bytes-per-rank {payload_bytes} --time-quantum 1 --capacity-slots 1 --rank-nodes 0,1,...,31 --output-dir {case_dir}/output/ten/1ns",
                "expected": ["output/ten/1ns/ten_algorithm_ranking.csv"],
                "frozen_before_simulation": True,
                "scope": "one independent evaluator process per algorithm case",
            },
            "ten_convergence": {
                "phase": "ten-pre",
                "command": "python3.12 .codex/skills/openusim-theory-validate/scripts/ten_phase_model.py --case-dir {case_dir} --mode phase-dag --algorithm {algorithm} --ranks 32 --bytes-per-rank {payload_bytes} --time-quantum 0.5 --capacity-slots 1 --rank-nodes 0,1,...,31 --output-dir {case_dir}/output/ten/0.5ns",
                "expected": ["output/ten/0.5ns/ten_algorithm_ranking.csv"],
                "scope": "one independent evaluator process per algorithm case",
            },
            "ten_wallclock": {
                "phase": "ten-pre",
                "command": "python3.12 scratch/20260807-ten-32rank-ranking-validation/measure_ten_wallclock.py",
                "expected": [
                    "analysis/ten-wallclock/ten_wallclock_records.csv",
                    "analysis/ten-wallclock/ten_wallclock_manifest.json",
                    "analysis/ten-wallclock/wallclock_comparison.csv",
                ],
                "scope": "one evaluator process invocation per algorithm case and quantum",
                "simulation_invoked": False,
            },
            "simulate": {
                "phase": "run",
                "command": "python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path={case_dir} --RngRun=10 --dependency-visibility-delay=0ns'",
                "expected": ["output/task_statistics.csv", "output/throughput.csv", "runlog/"],
                "forbidden_until": "separate explicit simulation approval",
            },
            "analyze": {
                "phase": "analysis",
                "command": "analysis-stage after selected simulation cases complete",
                "expected": ["output/analysis/"],
            },
        },
        "commands": commands,
    }


def write_matrix_and_plan(rows: list[dict]) -> None:
    plan = experiment_plan_document(rows)
    write_text(PACKAGE_ROOT / "experiment-plan.md", render_plan_markdown(plan))
    matrix = {
        "schema_version": 1,
        "planning_mode": "experiment-group",
        "comparison_mode": "absolute-sweep",
        "baseline": None,
        "case_count": len(rows),
        "block_count": 20,
        "execution_order": "payload-major-then-topology-then-algorithm",
        "fixed_controls": plan["fixed_controls"],
        "algorithms": ALGORITHMS,
        "payloads": plan["payloads"],
        "topologies": TOPOLOGY_META,
        "prediction_contract": plan["prediction_contract"],
        "checkpoint_policy": plan["checkpoint_policy"],
        "cases": rows,
    }
    write_yaml(PACKAGE_ROOT / "matrix.yaml", matrix)
    write_yaml(PACKAGE_ROOT / "command-manifest.yaml", command_manifest(rows))


def render_plan_markdown(plan: dict) -> str:
    lines = [
        f"# TEN 32-Rank AllReduce Ranking Validation",
        "",
        f"- package: `{plan['package_root']}`",
        "- planning mode: `experiment-group`",
        "- comparison mode: `absolute-sweep`; no baseline/treatment",
        f"- case count: **{plan['case_count']}** = 5 topologies x 5 algorithms x 4 payloads",
        f"- block count: **{plan['block_count']}** topology x payload blocks",
        f"- primary metric: **{plan['primary_metric']}**",
        "- absolute completion time is diagnostic only; the claim is relative algorithm ordering.",
        "",
        "## Bound experiment",
        "",
        "- ranks/hosts: 32/32; one communication domain of size 32; rank i maps to host i.",
        "- payloads are per-rank bytes: 64KB=65536, 256KB=262144, 1MB=1048576, 4MB=4194304.",
        "- algorithms: `ar_fullmesh`, `ar_ring`, `ar_nhr`, `ar_nhr_oneshot`, `ar_rhd`.",
        "- all algorithm pairs are compared only inside the same topology and payload block.",
        "",
        "## Topology contract",
        "",
        "| topology | exact realization | nodes | links | host degree |",
        "|---|---|---:|---:|---:|",
    ]
    for topology_id in TOPOLOGY_ORDER:
        meta = TOPOLOGY_META[topology_id]
        lines.append(
            f"| `{topology_id}` | {meta['summary']} | {meta['expected_node_count']} | {meta['expected_link_count']} | {meta['expected_host_degree']} |"
        )
    lines.extend(
        [
            "",
            "`dragonfly32` is explicitly a custom Dragonfly-like realization with `canonical_dragonfly=false`; it is not claimed to be canonical Dragonfly.",
            "",
            "## Unified Bus controls",
            "",
            "- 400Gbps links, 10ns propagation, 0ns host forward/allocation, 200ns switch/router forward, edge_count=1.",
            "- phase_delay=0ns, priority=7, URMA_WRITE, transport channel mode=on-demand.",
            "- FlowControl=CBFC, VlScheduler=SP, RoutingAlgorithm=HASH, UseShortestPaths=true, UsePacketSpray=false, EnableRetrans=false.",
            "- topology files expose all equal-cost shortest candidates per destination port; UB/TEN use per-flow HASH, with no packet spray or algorithm-specific route optimization.",
            "- CBFC prevents avoidable synchronized-burst loss in UB; TEN excludes ACK/CNP/PFC/CBFC/retransmission/congestion behavior and this is a declared model boundary.",
            "- all remaining attributes are resolved from the current runtime catalog snapshot, shared by every case.",
            "",
            "## TEN model and validation",
            "",
            "- 1ns is the primary quantum; every case also runs 0.5ns convergence. If pairwise ordering changes, 0.25ns is permitted; persistent changes mark the block TEN-unstable/inconclusive.",
            "- capacity_slots=1, action-store-and-forward, unbounded intermediate buffers, deterministic matching, phase-DAG critical path, explicit rank mapping and algorithm-level chunks.",
            "- TEN is fully frozen before any simulation and is never fitted against simulation results.",
            "- each block has 10 unordered pairs; block pass requires 10/10 agreement. Aggregate evidence is 20 blocks / 200 pair comparisons.",
            "",
            "## Checkpoint",
            "",
            "The first 25 cases are the complete 64KB canary (five algorithms on each topology). After TEN and preparation checks, simulation pauses for explicit review of input completeness, TEN stability, drops and retransmissions. The remaining 75 cases are not executed until the checkpoint is approved.",
            "",
            "## Artifact contract",
            "",
            "- package files: `experiment-plan.md`, `matrix.yaml`, `command-manifest.yaml`, `run-ledger.md`, `execution-selection.yaml`.",
            "- per case: `experiment-spec.md`, `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`, TEN directories, simulation directory, analysis directory.",
            "- package TEN wall-clock evidence: `analysis/ten-wallclock/ten_wallclock_records.csv`, `ten_case_wallclock_records.csv`, `ten_wallclock_manifest.json`, `wallclock_comparison.csv`; these are independent case-invocation process wall-clock measurements, not modeled completion time.",
            "- `transport_channel.csv` is intentionally absent because the fixed transport channel mode is on-demand.",
            "- simulation is pending a separate explicit approval; generation and TEN prediction do not invoke `./ns3 run`.",
            "",
            "## Scientific boundary",
            "",
            "This experiment tests relative algorithm ordering under a fixed topology/data-volume pair. It does not assert absolute TEN completion-time accuracy. A mismatch can reflect the declared TEN-vs-UB protocol boundary and must be analyzed with trace evidence rather than hidden or fitted away.",
        ]
    )
    return "\n".join(lines) + "\n"


def write_run_ledger(rows: list[dict], topology_stats: dict, ten_status: dict) -> None:
    lines = [
        "# Run Ledger",
        "",
        f"- package: `scratch/{PACKAGE_ROOT.name}`",
        "- matrix authority: `matrix.yaml` (100 rows, unchanged by Run/Theory)",
        "- execution source: `command-manifest.yaml` filtered by `execution-selection.yaml`",
        "- current stage: prepared inputs + TEN predictions; no Unified Bus simulation executed",
        "- selection status: planned for all cases, simulation approval still pending",
        "- checkpoint: pause after the first 25 canonical cases (64KB canary)",
        "- TEN wall-clock policy: every TEN generation records 1ns and 0.5ns evaluator process time under `analysis/ten-wallclock/`; this measurement does not invoke Unified Bus.",
        "",
        "## Preparation evidence",
        "",
        "- every case uses a newly generated case-local topology script.",
        "- every topology was checked against exact node/link/degree counts; see `topology-statistics.md` and `topology-statistics.json`.",
        "- every case uses the same resolved runtime catalog snapshot under `runtime-catalog/`.",
        "- traffic CSV payload field is bytes; display labels are not used as numeric units.",
        "",
        "## Case status",
        "",
        "| order | case_id | block | topology | algorithm | payload_bytes | canary | preparation | TEN 1ns | TEN 0.5ns | simulation |",
        "|---:|---|---|---|---|---:|:---:|---|---|---|---|",
    ]
    for row in rows:
        status = ten_status.get(row["case_id"], {})
        lines.append(
            f"| {row['canonical_order']} | `{row['case_id']}` | `{row['block_id']}` | `{row['topology']}` | `{row['algorithm']}` | {row['payload_bytes']} | {'yes' if row['canary'] else 'no'} | ready | {status.get('1ns', 'pending')} | {status.get('0.5ns', 'pending')} | pending approval |"
        )
    lines.extend(
        [
            "",
            "## Durable stop conditions",
            "",
            "- any missing input, route coverage error, unsupported runtime override, TEN failure, packet drop without retransmission, or output collision remains visible and blocks the affected case.",
            "- after the canary, continue only after explicit user review; no automatic ranking/pruning or TEN parameter fitting is allowed.",
        ]
    )
    write_text(PACKAGE_ROOT / "run-ledger.md", "\n".join(lines))


def write_selection(rows: list[dict]) -> None:
    # This file records the planned complete partition requested for the package.  It is not
    # an execution approval; Run remains gated by the separate simulation approval in the plan.
    write_yaml(
        PACKAGE_ROOT / "execution-selection.yaml",
        {
            "schema_version": 1,
            "source": "planned-complete-partition",
            "selection_status": "pending-separate-simulation-approval",
            "checkpoint_policy": "pause_after_64KB_canary",
            "run_case_ids": [row["case_id"] for row in rows],
            "skip_case_ids": [],
        },
    )


def write_topology_summary(stats_by_topology: dict[str, dict]) -> None:
    write_yaml(PACKAGE_ROOT / "topology-statistics.json", stats_by_topology)
    lines = [
        "# Topology Statistics",
        "",
        "These are observed from the generated CSV inputs and compared with the exact requested construction.",
        "",
        "| topology | nodes | links | host degree | route rows | counts_match | canonical_dragonfly |",
        "|---|---:|---:|---:|---:|:---:|:---:|",
    ]
    for topology_id in TOPOLOGY_ORDER:
        stats = stats_by_topology[topology_id]
        canonical = TOPOLOGY_META[topology_id]["canonical_dragonfly"]
        canonical_text = "false" if canonical is False else "n/a"
        lines.append(
            f"| `{topology_id}` | {stats['node_count_observed']} | {stats['link_count_observed']} | {stats['host_degree_min']}..{stats['host_degree_max']} | {stats['routing_row_count']} | {'yes' if stats['counts_match'] else 'NO'} | {canonical_text} |"
        )
    lines.extend(
        [
            "",
            "- `fullmesh32`: 496 links, degree 31, no switch forward delay.",
            "- `ring32`: 32 links, degree 2, no switch forward delay.",
            "- `ndfm4x8`: 112 row links + 48 column links = 160, degree 10.",
            "- `clos8l4s`: 32 host-leaf + 32 leaf-spine = 64; leaves 32..39, spines 40..43, 200ns switch forward delay.",
            "- `dragonfly32`: 32 host-router + 48 local + 32 global = 112; every router has 6 ports; custom Dragonfly-like, canonical_dragonfly=false.",
        ]
    )
    write_text(PACKAGE_ROOT / "topology-statistics.md", "\n".join(lines))


def run_ten_wallclock_measurement() -> None:
    """Repeat the frozen TEN block calls and persist process wall-clock records."""
    result = subprocess.run(
        [sys.executable, str(TEN_WALLCLOCK_TOOL)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        details = (result.stdout + "\n" + result.stderr).strip()
        raise RuntimeError(
            f"TEN wall-clock measurement failed (rc={result.returncode}): {details[-4000:]}"
        )
    if result.stdout:
        print(result.stdout.rstrip(), flush=True)


def write_runtime_catalog_snapshot() -> None:
    source = REPO_ROOT / ".openusim/project/parameter-catalog.json"
    if not source.is_file():
        raise FileNotFoundError(source)
    target = PACKAGE_ROOT / "runtime-catalog/parameter-catalog.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)
    catalog = json.loads(source.read_text(encoding="utf-8"))
    resolved = {
        "snapshot_schema_version": 1,
        "source": str(source.relative_to(REPO_ROOT)).replace("\\", "/"),
        "source_sha256": sha256(source),
        "captured_at_utc": now_utc(),
        "entry_count": catalog.get("entry_count"),
        "extractor_version": catalog.get("extractor_version"),
        "shared_by_all_cases": True,
        "explicit_overrides": {
            "ns3::UbApp::TransportMode": "RTP",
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
        },
        "observability": "balanced",
    }
    write_yaml(PACKAGE_ROOT / "runtime-catalog/resolved-runtime-catalog.yaml", resolved)


def generate_traffic(case_dir: Path, row: dict) -> None:
    temp_root = case_dir / "_traffic_generation"
    if temp_root.exists():
        shutil.rmtree(temp_root)
    command = [
        sys.executable,
        str(TRAFFIC_TOOL),
        "-n", str(HOST_COUNT),
        "-c", str(COMM_DOMAIN_SIZE),
        "-b", row["payload_label"],
        "-a", row["algorithm"],
        "-d", "0",
        "-o", str(temp_root),
        "--rank-mapping", RANK_MAPPING,
    ]
    result = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"traffic generation failed for {row['case_id']}: {result.stderr[-2000:]}")
    generated = list(temp_root.rglob("traffic.csv"))
    if len(generated) != 1:
        raise RuntimeError(f"expected exactly one generated traffic.csv for {row['case_id']}, got {generated}")
    shutil.copy2(generated[0], case_dir / "traffic.csv")
    shutil.rmtree(temp_root)


def generate_attributes(case_dir: Path) -> None:
    explicit = {
        "ns3::UbApp::TransportMode": "RTP",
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
    write_network_attributes(case_dir, explicit_overrides=explicit, observability_overrides=observability_preset("balanced"))


def write_input_manifest(case_dir: Path, row: dict, stats: dict) -> dict:
    names = ["generate_topology.py", "node.csv", "topology.csv", "routing_table.csv", "traffic.csv", "network_attribute.txt"]
    hashes = {name: sha256(case_dir / name) for name in names}
    data = {
        "case_id": row["case_id"],
        "topology": row["topology"],
        "algorithm": row["algorithm"],
        "payload_label": row["payload_label"],
        "payload_bytes_per_rank": row["payload_bytes"],
        "csv_size_unit": "bytes",
        "transport_channel_mode": "on-demand",
        "input_files": hashes,
        "topology_statistics": stats,
        "runtime_catalog_snapshot": "runtime-catalog/parameter-catalog.json",
        "simulation_executed": False,
    }
    (case_dir / "input-manifest.json").write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return hashes


def run_ten(case_dir: Path, row: dict) -> dict[str, str]:
    """Run the selected algorithm independently for each reporting quantum.

    The case directory is the unit of execution and wall-clock measurement.  The
    block-level ranking is reconstructed later by ``aggregate_ten`` from the five
    independent case outputs.
    """
    status: dict[str, str] = {}
    rank_nodes = ",".join(str(value) for value in range(RANK_COUNT))
    ten_root = case_dir / "output/ten"
    if ten_root.exists():
        shutil.rmtree(ten_root)
    for quantum, label in ((1.0, "1ns"), (0.5, "0.5ns")):
        output_dir = case_dir / "output/ten" / label
        output_dir.mkdir(parents=True, exist_ok=True)
        command = [
            sys.executable,
            str(TEN_TOOL),
            "--case-dir", str(case_dir),
            "--mode", "phase-dag",
            "--algorithm", row["algorithm"],
            "--ranks", str(RANK_COUNT),
            "--bytes-per-rank", str(row["payload_bytes"]),
            "--time-quantum", str(quantum),
            "--capacity-slots", "1",
            "--rank-nodes", rank_nodes,
            "--rank-mapping", RANK_MAPPING,
            "--output-dir", str(output_dir),
        ]
        started_utc = now_utc()
        started = time.perf_counter()
        result = subprocess.run(command, cwd=REPO_ROOT, capture_output=True, text=True, check=False)
        elapsed = time.perf_counter() - started
        finished_utc = now_utc()
        (output_dir / "ten_command.stdout.log").write_text(result.stdout, encoding="utf-8")
        (output_dir / "ten_command.stderr.log").write_text(result.stderr, encoding="utf-8")
        ranking_path = output_dir / "ten_algorithm_ranking.csv"
        measured = read_ten_ranking(case_dir, label)
        ranking_ok = set(measured) == {row["algorithm"]}
        ranking_hash = sha256(ranking_path) if ranking_path.is_file() else ""
        run_status = "success" if result.returncode == 0 and ranking_ok else f"failed(rc={result.returncode})"
        record = {
            "case_id": row["case_id"],
            "block_id": row["block_id"],
            "topology": row["topology"],
            "algorithm": row["algorithm"],
            "payload_label": row["payload_label"],
            "payload_bytes": row["payload_bytes"],
            "time_quantum_ns": quantum,
            "time_quantum_label": label,
            "evaluation_scope": "case-invocation-independent-algorithm",
            "status": run_status,
            "return_code": result.returncode,
            "elapsed_seconds": round(elapsed, 6),
            "started_utc": started_utc,
            "finished_utc": finished_utc,
            "ranking_sha256": ranking_hash,
            "command": subprocess.list2cmdline(command),
        }
        (output_dir / "ten_wallclock_record.json").write_text(
            json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        if result.returncode == 0 and ranking_ok:
            status[label] = "success"
        else:
            status[label] = run_status
    return status


def read_ten_ranking(case_dir: Path, label: str) -> dict[str, float]:
    path = case_dir / "output/ten" / label / "ten_algorithm_ranking.csv"
    if not path.is_file():
        return {}
    values = {}
    with path.open("r", encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("status") not in {"success", "completed"}:
                continue
            time_field = "total_time_ns" if "total_time_ns" in row else "totalTime"
            values[row["algorithm"]] = float(row[time_field])
    return values


def pair_relations(values: dict[str, float]) -> dict[tuple[str, str], str]:
    relations = {}
    for left, right in combinations(ALGORITHMS, 2):
        if left not in values or right not in values:
            relations[(left, right)] = "inconclusive"
        elif values[left] == values[right]:
            relations[(left, right)] = "tie"
        else:
            relations[(left, right)] = left if values[left] < values[right] else right
    return relations


def aggregate_ten(rows: list[dict]) -> tuple[dict[str, dict], dict[str, dict]]:
    block_rows: dict[str, dict] = {}
    case_status: dict[str, dict] = {}
    for row in rows:
        case_dir = REPO_ROOT / row["case_dir"]
        values_1ns = read_ten_ranking(case_dir, "1ns")
        values_half = read_ten_ranking(case_dir, "0.5ns")
        algorithm = row["algorithm"]
        case_ok_1ns = set(values_1ns) == {algorithm}
        case_ok_half = set(values_half) == {algorithm}
        case_status[row["case_id"]] = {
            "1ns": "success" if case_ok_1ns else "failed",
            "0.5ns": "success" if case_ok_half else "failed",
        }
        block_id = row["block_id"]
        block = block_rows.setdefault(
            block_id,
            {
                "topology": row["topology"],
                "payload_label": row["payload_label"],
                "payload_bytes": row["payload_bytes"],
                "values_1ns": {},
                "values_0_5ns": {},
            },
        )
        if case_ok_1ns:
            block["values_1ns"][algorithm] = values_1ns[algorithm]
        if case_ok_half:
            block["values_0_5ns"][algorithm] = values_half[algorithm]

    root = PACKAGE_ROOT / "ten-predictions"
    root.mkdir(parents=True, exist_ok=True)
    summary_rows = []
    ranking_rows = []
    pair_rows = []
    for block_id in [f"{topology}__{payload}" for payload, _ in PAYLOADS for topology in TOPOLOGY_ORDER]:
        block = block_rows[block_id]
        rel_1 = pair_relations(block["values_1ns"])
        rel_half = pair_relations(block["values_0_5ns"])
        stable = rel_1 == rel_half and "inconclusive" not in rel_1.values()
        matched = 0
        for pair, relation in rel_1.items():
            convergence_relation = rel_half[pair]
            if relation == convergence_relation and relation != "inconclusive":
                matched += 1
            pair_rows.append(
                {
                    "block_id": block_id,
                    "topology": block["topology"],
                    "payload_label": block["payload_label"],
                    "payload_bytes": block["payload_bytes"],
                    "left_algorithm": pair[0],
                    "right_algorithm": pair[1],
                    "relation_1ns": relation,
                    "relation_0_5ns": convergence_relation,
                    "stable": stable,
                }
            )
        for algorithm in ALGORITHMS:
            ranking_rows.append(
                {
                    "block_id": block_id,
                    "topology": block["topology"],
                    "payload_label": block["payload_label"],
                    "payload_bytes": block["payload_bytes"],
                    "algorithm": algorithm,
                    "total_time_1ns": block["values_1ns"].get(algorithm, ""),
                    "total_time_0_5ns": block["values_0_5ns"].get(algorithm, ""),
                }
            )
        summary_rows.append(
            {
                "block_id": block_id,
                "topology": block["topology"],
                "payload_label": block["payload_label"],
                "payload_bytes": block["payload_bytes"],
                "pair_count": 10,
                "matched_pairs_1ns_vs_0_5ns": matched,
                "ten_ordering_stable": stable,
                "status": "stable" if stable else "TEN-unstable/inconclusive",
            }
        )

    def write_csv(path: Path, rows_to_write: list[dict]) -> None:
        if not rows_to_write:
            return
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows_to_write[0]))
            writer.writeheader()
            writer.writerows(rows_to_write)

    write_csv(root / "ten_block_summary.csv", summary_rows)
    write_csv(root / "ten_block_pairwise_comparisons.csv", pair_rows)
    write_csv(root / "ten_block_algorithm_rankings.csv", ranking_rows)
    (root / "ten_aggregate_manifest.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "frozen_before_simulation": True,
                "main_quantum_ns": 1,
                "convergence_quantum_ns": 0.5,
                "fallback_quantum_ns": 0.25,
                "evaluation_scope": "one independent TEN process per case and quantum",
                "block_count": len(summary_rows),
                "pair_count": len(pair_rows),
                "case_count": len(rows),
                "algorithm_order": ALGORITHMS,
                "status_counts": dict(Counter(row["status"] for row in summary_rows)),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return block_rows, case_status


def main() -> None:
    rows = build_case_rows()
    write_matrix_and_plan(rows)
    write_runtime_catalog_snapshot()
    topology_stats: dict[str, dict] = {}
    ten_status: dict[str, dict] = {}

    for index, row in enumerate(rows, start=1):
        case_dir = REPO_ROOT / row["case_dir"]
        required_inputs = [
            case_dir / name
            for name in ("generate_topology.py", "node.csv", "topology.csv", "routing_table.csv", "traffic.csv", "network_attribute.txt", "input-manifest.json")
        ]
        if all(path.is_file() for path in required_inputs):
            stats = observed_topology_stats(case_dir, row["topology"])
            topology_stats.setdefault(row["topology"], stats)
            ten_status[row["case_id"]] = run_ten(case_dir, row)
            print(f"[{index:03d}/100] existing inputs reused; TEN case evaluated: {row['case_id']}", flush=True)
            continue
        case_dir.mkdir(parents=True, exist_ok=True)
        (case_dir / "output/ten/1ns").mkdir(parents=True, exist_ok=True)
        (case_dir / "output/ten/0.5ns").mkdir(parents=True, exist_ok=True)
        (case_dir / "output/analysis").mkdir(parents=True, exist_ok=True)
        (case_dir / "output/simulation").mkdir(parents=True, exist_ok=True)
        write_text(case_dir / "output/simulation/README.md", "Simulation is pending separate approval; ns-3 writes runtime traces to this case's output/ and runlog/.\n")
        write_text(case_dir / "output/analysis/README.md", "Analysis is pending completed simulation outputs.\n")
        write_case_spec(case_dir, row["topology"], row["algorithm"], row["payload_label"], row["payload_bytes"])
        write_text(case_dir / "generate_topology.py", TOPOLOGY_SCRIPT.replace("__TOPOLOGY_ID__", row["topology"]))
        subprocess.run([sys.executable, str(case_dir / "generate_topology.py")], cwd=REPO_ROOT, check=True)
        generate_traffic(case_dir, row)
        generate_attributes(case_dir)
        checked = check_case_files(case_dir, transport_channel_mode="on-demand")
        if checked.get("status") != "ok":
            raise RuntimeError(f"case file check failed for {row['case_id']}: {checked}")
        stats = observed_topology_stats(case_dir, row["topology"])
        if not stats["counts_match"]:
            raise RuntimeError(f"topology count check failed for {row['case_id']}: {stats}")
        topology_stats.setdefault(row["topology"], stats)
        hashes = write_input_manifest(case_dir, row, stats)
        write_case_spec(
            case_dir,
            row["topology"],
            row["algorithm"],
            row["payload_label"],
            row["payload_bytes"],
            final=True,
            input_hashes=hashes,
        )
        ten_status[row["case_id"]] = run_ten(case_dir, row)
        print(f"[{index:03d}/100] prepared and TEN evaluated: {row['case_id']}", flush=True)

    write_topology_summary(topology_stats)
    _, aggregate_case_status = aggregate_ten(rows)
    run_ten_wallclock_measurement()
    write_selection(rows)
    write_run_ledger(rows, topology_stats, aggregate_case_status)
    write_text(PACKAGE_ROOT / "analysis/README.md", "Analysis outputs will be populated only after approved Unified Bus runs. Primary output is pairwise ordering agreement within each topology x payload block.\n")
    write_text(PACKAGE_ROOT / "simulation/README.md", "Simulation output root. Case runtime traces remain under cases/<case-id>/output/ and runlog/. Simulation is pending separate explicit approval.\n")
    print(f"Generated package: {PACKAGE_ROOT}")
    print("Cases: 100; TEN predictions: independent 1ns + 0.5ns invocation per case; ns-3 run: not invoked")


if __name__ == "__main__":
    main()
