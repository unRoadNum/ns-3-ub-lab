#!/usr/bin/env python3
"""Prepare all 100 case inputs without running ns-3 or TEN.

The script owns input preparation only. It invokes the topology builder and
traffic generator, validates their files, materializes the shared resolved
network attributes, and records per-case hashes and wallclock metadata.
"""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from collections import Counter
from datetime import datetime, timezone
from itertools import combinations
from pathlib import Path

import networkx as nx
import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
MATRIX_PATH = PACKAGE_ROOT / "matrix.yaml"
MANIFEST_PATH = PACKAGE_ROOT / "command-manifest.yaml"
SNAPSHOT_DIR = PACKAGE_ROOT / "runtime_catalog_snapshot"
TRAFFIC_TOOL = REPO_ROOT / "scratch/ns-3-ub-tools/traffic_maker/build_traffic.py"
TRAFFIC_CACHE_DIR = PACKAGE_ROOT / ".traffic-cache"
RUNNER_SCRIPTS = REPO_ROOT / ".codex/skills/openusim-run-experiment/scripts"
if str(RUNNER_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(RUNNER_SCRIPTS))

from openusim_run_experiment.case_checker import check_case_files  # noqa: E402


INPUT_GENERATOR_VERSION = "input-generation-v1"
TOPOLOGY_SCRIPT_VERSION = "deterministic-topology-generator-v2"
HOST_COUNT = 256
RANK_COUNT = 256
REQUIRED_CASE_INPUTS = (
    "node.csv",
    "topology.csv",
    "routing_table.csv",
    "traffic.csv",
    "network_attribute.txt",
)
TOPOLOGY_IDS = [
    "fullmesh256",
    "ring256",
    "ndfm16x16",
    "clos32l8s",
    "dragonfly256-custom",
]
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

TOPOLOGY_EXPECTATIONS = {
    "fullmesh256": {
        "node_count": 256,
        "link_count": 32_640,
        "host_degree": 255,
        "switch_ids": set(),
    },
    "ring256": {
        "node_count": 256,
        "link_count": 256,
        "host_degree": 2,
        "switch_ids": set(),
    },
    "ndfm16x16": {
        "node_count": 256,
        "link_count": 3_840,
        "host_degree": 30,
        "switch_ids": set(),
    },
    "clos32l8s": {
        "node_count": 296,
        "link_count": 512,
        "host_degree": 1,
        "switch_ids": set(range(256, 296)),
    },
    "dragonfly256-custom": {
        "node_count": 320,
        "link_count": 480,
        "host_degree": 1,
        "switch_ids": set(range(256, 320)),
    },
}

TOPOLOGY_SCRIPT_TEMPLATE = r'''#!/usr/bin/env python3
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
HOST_NUM = 256
BANDWIDTH = "400Gbps"
DELAY = "10ns"


def add_host(graph, node_id):
    graph.add_netisim_host(node_id, allocation_delay="0ns", forward_delay="0ns", system_id=0)


def add_switch(graph, node_id):
    graph.add_netisim_node(node_id, allocation_delay="0ns", forward_delay="200ns", system_id=0)


def add_link(graph, left, right):
    graph.add_netisim_edge(left, right, bandwidth=BANDWIDTH, delay=DELAY, edge_count=1)


def router_id(group_id, router_index):
    return 256 + 4 * group_id + router_index


def dragonfly_global_endpoint(group_id, peer_group_id):
    peers = [value for value in range(16) if value != group_id]
    return router_id(group_id, peers.index(peer_group_id) % 4)


def build_graph():
    graph = netsim.NetworkSimulationGraph()
    for host_id in range(HOST_NUM):
        add_host(graph, host_id)

    if TOPOLOGY_ID == "fullmesh256":
        for left, right in combinations(range(HOST_NUM), 2):
            add_link(graph, left, right)
    elif TOPOLOGY_ID == "ring256":
        for host_id in range(HOST_NUM):
            add_link(graph, host_id, (host_id + 1) % HOST_NUM)
    elif TOPOLOGY_ID == "ndfm16x16":
        for row in range(16):
            row_hosts = [16 * row + col for col in range(16)]
            for left, right in combinations(row_hosts, 2):
                add_link(graph, left, right)
        for col in range(16):
            col_hosts = [16 * row + col for row in range(16)]
            for left, right in combinations(col_hosts, 2):
                add_link(graph, left, right)
    elif TOPOLOGY_ID == "clos32l8s":
        for switch_id in range(256, 296):
            add_switch(graph, switch_id)
        for host_id in range(HOST_NUM):
            add_link(graph, host_id, 256 + host_id // 8)
        for leaf_id in range(256, 288):
            for spine_id in range(288, 296):
                add_link(graph, leaf_id, spine_id)
    elif TOPOLOGY_ID == "dragonfly256-custom":
        for router in range(256, 320):
            add_switch(graph, router)
        for host_id in range(HOST_NUM):
            add_link(graph, host_id, router_id(host_id // 16, (host_id % 16) // 4))
        for group_id in range(16):
            routers = [router_id(group_id, index) for index in range(4)]
            for left, right in combinations(routers, 2):
                add_link(graph, left, right)
        extra_pairs = {(0, 1), (2, 3), (4, 5), (6, 7), (8, 9), (10, 11), (12, 13), (14, 15)}
        for left_group, right_group in combinations(range(16), 2):
            add_link(
                graph,
                dragonfly_global_endpoint(left_group, right_group),
                dragonfly_global_endpoint(right_group, left_group),
            )
            if (left_group, right_group) in extra_pairs:
                left_router = router_id(left_group, 3)
                right_router = router_id(right_group, 3)
                if left_router == right_router:
                    raise ValueError("extra global link has identical endpoints")
                if {left_router, right_router} == {
                    dragonfly_global_endpoint(left_group, right_group),
                    dragonfly_global_endpoint(right_group, left_group),
                }:
                    raise ValueError("extra global link overlaps its base endpoint pair")
                add_link(graph, left_router, right_router)
    else:
        raise ValueError(f"unsupported topology: {TOPOLOGY_ID}")
    return graph


def write_shortest_candidate_routes(graph):
    # Distance maps expose every first-hop candidate that can reach each
    # destination port on a shortest path without enumerating all paths.
    all_distances = {
        node: nx.single_source_shortest_path_length(graph, node)
        for node in graph.nodes
    }
    rows = []
    for target in range(HOST_NUM):
        target_distances = all_distances[target]
        for current in sorted(graph.nodes):
            if current == target:
                continue
            distance = target_distances[current]
            source_distances = all_distances[current]
            if distance == 1:
                out_ports = sorted(graph.get_link_ports(current, target))
                for target_port in sorted(graph.get_link_ports(target, current)):
                    rows.append(
                        (
                            current,
                            target,
                            target_port,
                            " ".join(str(port) for port in out_ports),
                            " ".join(str(distance) for _ in out_ports),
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
                out_ports = sorted(
                    out_port
                    for next_hop, out_port in first_hops
                    if all_distances[next_hop].get(predecessor) == distance - 2
                )
                if not out_ports:
                    raise ValueError(
                        f"no shortest candidate for {current}->{target} via dstPortId {target_port}"
                    )
                rows.append(
                    (
                        current,
                        target,
                        target_port,
                        " ".join(str(port) for port in out_ports),
                        " ".join(str(distance) for _ in out_ports),
                    )
                )

    with (CASE_DIR / "routing_table.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"])
        writer.writerows(rows)

    seen = set()
    for source, target, target_port, _, _ in rows:
        key = (source, target, target_port)
        if key in seen:
            raise ValueError(f"duplicate route rule {key}")
        seen.add(key)
    expected_pairs = HOST_NUM * (len(graph.nodes) - 1)
    if len({(source, target) for source, target, *_ in rows}) != expected_pairs:
        raise ValueError("routing table does not cover every ordered source-destination pair")


def main():
    graph = build_graph()
    graph.output_dir = str(CASE_DIR) + "/"
    graph.build_graph_config()
    write_shortest_candidate_routes(graph)
    graph.write_config(include_transport=False)
    print(f"topology={TOPOLOGY_ID}")
    print(f"nodes={len(graph.nodes)}")
    print(f"links={len(graph.physical_topology.links)}")
    print("route_policy=all-equal-cost-shortest-candidates; ub_hash_per_flow")
    print("transport_channel_mode=on-demand")


if __name__ == "__main__":
    main()
'''


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def combined_hash(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def expand_range(value: str) -> list[int]:
    if ".." not in value:
        return [int(value)]
    start, end = (int(part) for part in value.split("..", 1))
    return list(range(start, end + 1))


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def router_id(group_id: int, router_index: int) -> int:
    return 256 + 4 * group_id + router_index


def expected_edge_records(topology_id: str) -> list[dict]:
    records = []

    def add(left: int, right: int, kind: str, **extra):
        records.append(
            {
                "left": min(left, right),
                "right": max(left, right),
                "kind": kind,
                **extra,
            }
        )

    if topology_id == "fullmesh256":
        for left, right in combinations(range(256), 2):
            add(left, right, "host-host")
    elif topology_id == "ring256":
        for host_id in range(256):
            add(host_id, (host_id + 1) % 256, "host-host")
    elif topology_id == "ndfm16x16":
        for row in range(16):
            for left, right in combinations([16 * row + col for col in range(16)], 2):
                add(left, right, "row-host-host", row=row)
        for col in range(16):
            for left, right in combinations([16 * row + col for row in range(16)], 2):
                add(left, right, "column-host-host", col=col)
    elif topology_id == "clos32l8s":
        for host_id in range(256):
            add(host_id, 256 + host_id // 8, "host-leaf")
        for leaf_id in range(256, 288):
            for spine_id in range(288, 296):
                add(leaf_id, spine_id, "leaf-spine")
    elif topology_id == "dragonfly256-custom":
        for host_id in range(256):
            add(
                host_id,
                router_id(host_id // 16, (host_id % 16) // 4),
                "host-router",
                group=host_id // 16,
            )
        for group_id in range(16):
            for left_index, right_index in combinations(range(4), 2):
                add(
                    router_id(group_id, left_index),
                    router_id(group_id, right_index),
                    "local-router",
                    group=group_id,
                )
        extra_pairs = {(0, 1), (2, 3), (4, 5), (6, 7), (8, 9), (10, 11), (12, 13), (14, 15)}
        for left_group, right_group in combinations(range(16), 2):
            left_peers = [value for value in range(16) if value != left_group]
            right_peers = [value for value in range(16) if value != right_group]
            left_router = router_id(left_group, left_peers.index(right_group) % 4)
            right_router = router_id(right_group, right_peers.index(left_group) % 4)
            add(
                left_router,
                right_router,
                "global-base",
                group_pair=[left_group, right_group],
                endpoint_rule="peer-index-mod-4",
            )
            if (left_group, right_group) in extra_pairs:
                extra_left = router_id(left_group, 3)
                extra_right = router_id(right_group, 3)
                if {extra_left, extra_right} == {left_router, right_router}:
                    raise ValueError("extra edge overlaps base endpoint pair")
                add(
                    extra_left,
                    extra_right,
                    "global-extra",
                    group_pair=[left_group, right_group],
                    endpoint_rule="local-index-3",
                )
    else:
        raise ValueError(f"unknown topology {topology_id}")
    return records


def topology_switches(topology_id: str) -> set[int]:
    return TOPOLOGY_EXPECTATIONS[topology_id]["switch_ids"]


def validate_nodes_and_topology(case_dir: Path, topology_id: str) -> dict:
    expected = TOPOLOGY_EXPECTATIONS[topology_id]
    node_rows = read_csv(case_dir / "node.csv")
    nodes = {}
    for row in node_rows:
        for node_id in expand_range(row["nodeId"]):
            if node_id in nodes:
                raise ValueError(f"duplicate node {node_id}")
            nodes[node_id] = row
    expected_ids = set(range(expected["node_count"]))
    if set(nodes) != expected_ids:
        raise ValueError(f"node IDs mismatch for {topology_id}")
    switch_ids = topology_switches(topology_id)
    observed_switches = {node_id for node_id, row in nodes.items() if row["nodeType"] == "SWITCH"}
    if observed_switches != switch_ids:
        raise ValueError(f"switch IDs mismatch for {topology_id}: {observed_switches}")
    for node_id, row in nodes.items():
        expected_type = "SWITCH" if node_id in switch_ids else "DEVICE"
        expected_forward = "200ns" if node_id in switch_ids else "0ns"
        if row["nodeType"] != expected_type:
            raise ValueError(f"node type mismatch at {node_id}: {row}")
        if row["forwardDelay"] != expected_forward or row["allocationDelay"] != "0ns":
            raise ValueError(f"node delay mismatch at {node_id}: {row}")

    topology_rows = read_csv(case_dir / "topology.csv")
    expected_records = expected_edge_records(topology_id)
    expected_edges = [(record["left"], record["right"]) for record in expected_records]
    observed_edges = [
        (min(int(row["nodeId1"]), int(row["nodeId2"])), max(int(row["nodeId1"]), int(row["nodeId2"])))
        for row in topology_rows
    ]
    if len(topology_rows) != expected["link_count"]:
        raise ValueError(f"link count mismatch for {topology_id}")
    if len(set(observed_edges)) != len(observed_edges):
        raise ValueError(f"duplicate physical edge for {topology_id}")
    if set(observed_edges) != set(expected_edges):
        raise ValueError(f"edge set mismatch for {topology_id}")
    if any(row["bandwidth"] != "400Gbps" or row["delay"] != "10ns" for row in topology_rows):
        raise ValueError(f"bandwidth or propagation delay mismatch for {topology_id}")

    degree = Counter()
    for left, right in observed_edges:
        degree[left] += 1
        degree[right] += 1
    host_degrees = {host: degree[host] for host in range(HOST_COUNT)}
    if set(host_degrees.values()) != {expected["host_degree"]}:
        raise ValueError(f"host degree mismatch for {topology_id}")

    summary = {
        "topology": topology_id,
        "status": "generated_and_validated",
        "node_count": len(nodes),
        "link_count": len(topology_rows),
        "host_count": HOST_COUNT,
        "host_degree_min": min(host_degrees.values()),
        "host_degree_max": max(host_degrees.values()),
        "switch_ids": sorted(switch_ids),
        "forward_delay": {"hosts": "0ns", "switches_routers": "200ns"},
        "link_parameters": {"bandwidth": "400Gbps", "delay": "10ns", "edge_count": 1},
        "physical_link_id_definition": "zero-based topology.csv row order",
        "physical_link_creation_order": (
            "topology script insertion order is fixed; physical link IDs are recorded "
            "from final topology.csv zero-based row order"
        ),
        "route_policy": {
            "single_path": False,
            "equal_cost_shortest_candidates": True,
            "route_selection": "ub_hash_per_flow",
            "packet_spray": False,
            "shortest_path": True,
            "tie_break": "UB normalized port order followed by deterministic per-flow HASH",
            "algorithm_independent": True,
            "dragonfly_route_mode": "deterministic minimal route",
        },
    }
    if topology_id == "dragonfly256-custom":
        edge_to_id = {edge: index for index, edge in enumerate(observed_edges)}
        global_records = []
        global_degree = Counter()
        for record in expected_records:
            if record["kind"] not in {"global-base", "global-extra"}:
                continue
            edge = (record["left"], record["right"])
            physical_id = edge_to_id[edge]
            global_records.append({**record, "physical_link_id": physical_id})
            global_degree[record["left"]] += 1
            global_degree[record["right"]] += 1
        if len(global_records) != 128 or len({item["physical_link_id"] for item in global_records}) != 128:
            raise ValueError("Dragonfly global physical link record mismatch")
        if set(global_degree.values()) != {4}:
            raise ValueError(f"Dragonfly global degree mismatch: {global_degree}")
        router_degrees = {router: degree[router] for router in range(256, 320)}
        if set(router_degrees.values()) != {11}:
            raise ValueError(f"Dragonfly router degree mismatch: {router_degrees}")
        summary.update(
            {
                "canonical_dragonfly": False,
                "custom_graph": True,
                "router_count": 64,
                "groups": 16,
                "routers_per_group": 4,
                "hosts_per_router": 4,
                "host_router_links": 256,
                "local_router_links": 96,
                "global_router_links": 128,
                "global_degree_per_router": 4,
                "router_degree": 11,
                "global_endpoint_rule": {
                    "peer_list": "ascending group IDs excluding self",
                    "base_endpoint": "peer index mod 4",
                    "extra_endpoint": "local router index 3",
                    "extra_pairs": [[0, 1], [2, 3], [4, 5], [6, 7], [8, 9], [10, 11], [12, 13], [14, 15]],
                    "overlap_check": True,
                },
                "global_link_records": global_records,
            }
        )
    return summary


def validate_routes(case_dir: Path, topology_id: str, node_count: int) -> dict:
    topology_rows = read_csv(case_dir / "topology.csv")
    port_neighbor = {}
    graph = nx.Graph()
    for link_id, row in enumerate(topology_rows):
        left = int(row["nodeId1"])
        right = int(row["nodeId2"])
        left_port = int(row["portId1"])
        right_port = int(row["portId2"])
        edge = (min(left, right), max(left, right))
        graph.add_edge(*edge, link_id=link_id)
        port_neighbor[(left, left_port)] = right
        port_neighbor[(right, right_port)] = left

    route_rows = read_csv(case_dir / "routing_table.csv")
    all_distances = {
        node: nx.single_source_shortest_path_length(graph, node)
        for node in graph.nodes
    }
    by_key = {}
    candidate_counts = []
    for row in route_rows:
        source = int(row["nodeId"])
        target = int(row["dstNodeId"])
        target_port = int(row["dstPortId"])
        out_ports = [int(value) for value in row["outPorts"].split()]
        metrics = [int(value) for value in row["metrics"].split()]
        if not out_ports or len(out_ports) != len(metrics):
            raise ValueError(f"invalid outPorts/metrics list for {source}->{target}:{target_port}")
        if not (0 <= target < HOST_COUNT) or source == target:
            raise ValueError(f"invalid route pair {source}->{target}")
        key = (source, target, target_port)
        if key in by_key:
            raise ValueError(f"duplicate route rule {key}")
        distance = all_distances[source][target]
        target_neighbor = port_neighbor.get((target, target_port))
        if target_neighbor is None:
            raise ValueError(f"missing physical destination port {target}:{target_port}")
        if all_distances[source].get(target_neighbor) != distance - 1:
            raise ValueError(f"destination port is not on a shortest path {source}->{target}:{target_port}")
        if any(metric != distance for metric in metrics):
            raise ValueError(f"non-shortest metric for {source}->{target}:{target_port}")
        for out_port in out_ports:
            next_hop = port_neighbor.get((source, out_port))
            if next_hop is None:
                raise ValueError(f"route outport has no physical neighbor: {source}:{out_port}")
            if all_distances[next_hop].get(target) != distance - 1:
                raise ValueError(f"outport is not a shortest next hop {source}:{out_port}->{target}")
            if distance == 1:
                if next_hop != target or target_neighbor != source:
                    raise ValueError(f"direct route candidate mismatch for {source}->{target}:{target_port}")
            elif all_distances[next_hop].get(target_neighbor) != distance - 2:
                raise ValueError(f"outport cannot reach destination port on a shortest path {source}->{target}:{target_port}")
        by_key[key] = row
        candidate_counts.append(len(out_ports))

    ports_by_node = {}
    for (node, port), predecessor in port_neighbor.items():
        ports_by_node.setdefault(node, []).append((port, predecessor))
    expected_keys = set()
    for target in range(HOST_COUNT):
        for source in graph.nodes:
            if source == target:
                continue
            distance = all_distances[source][target]
            for port, predecessor in ports_by_node.get(target, []):
                if all_distances[source].get(predecessor) == distance - 1:
                    expected_keys.add((source, target, port))
    if set(by_key) != expected_keys:
        missing = sorted(expected_keys - set(by_key))[:4]
        extra = sorted(set(by_key) - expected_keys)[:4]
        raise ValueError(f"route coverage mismatch for {topology_id}: missing={missing}, extra={extra}")

    return {
        "route_row_count": len(route_rows),
        "route_pair_count": len({(int(row["nodeId"]), int(row["dstNodeId"])) for row in route_rows}),
        "single_path": False,
        "equal_cost_shortest_candidates": True,
        "route_selection": "ub_hash_per_flow",
        "packet_spray": False,
        "route_coverage": "all physical nodes to all distinct host destinations",
        "metric_validation": True,
        "multi_outport_row_count": sum(count > 1 for count in candidate_counts),
        "max_outports_per_row": max(candidate_counts, default=0),
        "route_hash": sha256_file(case_dir / "routing_table.csv"),
    }


def validate_traffic(case_dir: Path, algorithm: str, payload_label: str, payload_bytes: int) -> dict:
    rows = read_csv(case_dir / "traffic.csv")
    if not rows:
        raise ValueError("traffic.csv is empty")
    expected_fields = {
        "taskId",
        "sourceNodeId",
        "destNodeId",
        "dataSize(Byte)",
        "opType",
        "priority",
        "delay",
        "phaseId",
        "dependOnPhases",
    }
    if set(rows[0]) != expected_fields:
        raise ValueError(f"traffic header mismatch: {rows[0].keys()}")
    source_nodes = set()
    dest_nodes = set()
    for row in rows:
        source = int(row["sourceNodeId"])
        dest = int(row["destNodeId"])
        if not (0 <= source < HOST_COUNT and 0 <= dest < HOST_COUNT and source != dest):
            raise ValueError(f"invalid traffic endpoint {source}->{dest}")
        if int(row["dataSize(Byte)"]) <= 0:
            raise ValueError("traffic data size must be positive")
        if row["opType"] != "URMA_WRITE" or row["priority"] != "7" or row["delay"] != "0ns":
            raise ValueError(f"traffic fixed control mismatch: {row}")
        int(row["phaseId"])
        source_nodes.add(source)
        dest_nodes.add(dest)
    return {
        "algorithm": algorithm,
        "payload_label": payload_label,
        "payload_bytes_per_rank": payload_bytes,
        "task_count": len(rows),
        "source_host_count": len(source_nodes),
        "destination_host_count": len(dest_nodes),
        "csv_size_unit": "bytes; algorithm chunks may be smaller than per-rank payload",
        "traffic_hash": sha256_file(case_dir / "traffic.csv"),
    }


def run_process(command: list[str], cwd: Path) -> tuple[int, str, str, float]:
    start = time.perf_counter()
    result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)
    elapsed = time.perf_counter() - start
    return result.returncode, result.stdout, result.stderr, elapsed


def write_topology_script(case_dir: Path, topology_id: str) -> str:
    content = TOPOLOGY_SCRIPT_TEMPLATE.replace("__TOPOLOGY_ID__", topology_id)
    write_text(case_dir / "generate_topology.py", content)
    return sha256_file(case_dir / "generate_topology.py")


def materialize_topology(case_dir: Path, source_case: Path | None) -> tuple[str, str, list[str]]:
    if source_case is None:
        script_hash = sha256_file(case_dir / "generate_topology.py")
        command = [sys.executable, str(case_dir / "generate_topology.py")]
        return_code, stdout, stderr, elapsed = run_process(command, REPO_ROOT)
        if return_code != 0:
            raise RuntimeError(f"topology generation failed for {case_dir.name}: {stderr[-4000:]}")
        return "direct", case_dir.name, [
            f"topology_command={' '.join(command)}",
            f"topology_elapsed_seconds={elapsed:.6f}",
            "topology_stdout:",
            stdout.rstrip(),
            "topology_stderr:",
            stderr.rstrip(),
            f"topology_script_sha256={script_hash}",
        ]

    script_hash = sha256_file(case_dir / "generate_topology.py")
    for name in ("node.csv", "topology.csv", "routing_table.csv"):
        shutil.copy2(source_case / name, case_dir / name)
    return "template-copy", source_case.name, [
        f"topology_template_source_case={source_case.name}",
        f"topology_script_sha256={script_hash}",
        "topology_files_copied=node.csv,topology.csv,routing_table.csv",
    ]


def generate_traffic(case_dir: Path, row: dict) -> list[str]:
    cache_path = TRAFFIC_CACHE_DIR / f"{row['algorithm']}__{row['payload_label']}" / "traffic.csv"
    if cache_path.is_file():
        shutil.copy2(cache_path, case_dir / "traffic.csv")
        return [
            f"traffic_cache_hit={cache_path.relative_to(PACKAGE_ROOT).as_posix()}",
            "traffic_generation_reused_across_topologies=true",
        ]
    command = [
        sys.executable,
        str(TRAFFIC_TOOL),
        "-n",
        str(HOST_COUNT),
        "-c",
        str(RANK_COUNT),
        "-b",
        row["payload_label"],
        "-a",
        row["algorithm"],
        "-d",
        "0",
        "-o",
        "TRAFFIC_TEMP_DIR",
        "--rank-mapping",
        "linear",
    ]
    with tempfile.TemporaryDirectory(prefix="traffic-generation-", dir=case_dir) as temp_dir:
        command[command.index("TRAFFIC_TEMP_DIR")] = temp_dir
        return_code, stdout, stderr, elapsed = run_process(command, REPO_ROOT)
        if return_code != 0:
            raise RuntimeError(f"traffic generation failed for {case_dir.name}: {stderr[-4000:]}")
        generated = list(Path(temp_dir).rglob("traffic.csv"))
        if len(generated) != 1:
            raise RuntimeError(f"expected one generated traffic.csv, got {generated}")
        shutil.copy2(generated[0], case_dir / "traffic.csv")
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(generated[0], cache_path)
    return [
        f"traffic_command={' '.join(command)}",
        f"traffic_elapsed_seconds={elapsed:.6f}",
        "traffic_stdout:",
        stdout.rstrip(),
        "traffic_stderr:",
        stderr.rstrip(),
    ]


def update_spec(case_dir: Path, row: dict, record: dict) -> None:
    spec_path = case_dir / "experiment-spec.md"
    original = spec_path.read_text(encoding="utf-8")
    original = original.replace(
        "- route source: one explicit deterministic shortest-hop path per source-destination\n"
        "- equal-hop tie: lexicographically smallest physical link-ID sequence\n"
        "- no ECMP, multipath, packet spray, or algorithm-specific route optimization",
        "- route source: all equal-cost shortest candidates are exposed per destination port\n"
        "- route selection: deterministic per-flow HASH over the normalized shortest candidate set\n"
        "- no packet spray, non-shortest routes, or algorithm-specific route optimization",
    )
    original = original.replace(
        "- explicit rank mapping and deterministic single-path routing",
        "- explicit rank mapping and per-flow HASH over equal-cost shortest route candidates",
    )
    marker = "\n## Input Generation Record\n"
    if marker in original:
        original = original.split(marker, 1)[0].rstrip() + "\n"
    block = f"""
## Input Generation Record
- status: `generated_and_validated`
- input generation started: `{record['started_at_utc']}`
- input generation finished: `{record['finished_at_utc']}`
- input generation wallclock seconds: `{record['elapsed_seconds']:.6f}`
- input generator version: `{INPUT_GENERATOR_VERSION}`
- topology script version: `{TOPOLOGY_SCRIPT_VERSION}`
- topology generation mode: `{record['topology_generation_mode']}`
- topology template source case: `{record['topology_template_source_case']}`
- runtime snapshot hash: `{record['runtime_snapshot_hash']}`
- topology hash: `{record['topology_hash']}`
- traffic hash: `{record['traffic_hash']}`
- routing hash: `{record['routing_hash']}`
- network attribute hash: `{record['network_attribute_hash']}`
- trace_policy=TaskTrace-only
- final retained trace: `TaskTrace` only
- retained summary files: `task_statistics.csv`, `throughput.csv`
- other traces are not final artifacts: `PortTrace`, `PacketTrace`, and all other optional traces
- transport_channel_mode: `on-demand`
- UB simulation executed: `no`
- TEN prediction executed: `no`
"""
    write_text(spec_path, original.rstrip() + "\n" + block)


def write_case_metadata(case_dir: Path, row: dict, topology_summary: dict, traffic_summary: dict, route_summary: dict, record: dict) -> None:
    topology_summary = dict(topology_summary)
    topology_summary.update(
        {
            "case_id": row["case_id"],
            "algorithm": row["algorithm"],
            "payload_label": row["payload_label"],
            "payload_bytes_per_rank": row["payload_bytes"],
            "topology_generation_mode": record["topology_generation_mode"],
            "topology_template_source_case": record["topology_template_source_case"],
            "topology_hash": record["topology_hash"],
            "routing_hash": record["routing_hash"],
            "traffic_hash": record["traffic_hash"],
            "runtime_snapshot_hash": record["runtime_snapshot_hash"],
            "input_generator_version": INPUT_GENERATOR_VERSION,
            "topology_script_version": TOPOLOGY_SCRIPT_VERSION,
            "traffic_summary": traffic_summary,
            "route_summary": route_summary,
        }
    )
    write_text(case_dir / "topology_summary.json", json.dumps(topology_summary, indent=2, sort_keys=False))
    write_text(case_dir / "input_generation_wallclock.json", json.dumps(record, indent=2, sort_keys=False))


def prepare_case(row: dict, topology_sources: dict[str, Path], snapshot_hash: str) -> dict:
    case_dir = PACKAGE_ROOT / row["case_dir"]
    case_dir.mkdir(parents=True, exist_ok=True)
    start_wall = time.perf_counter()
    started_at = utc_now()
    log_lines = [
        f"case_id={row['case_id']}",
        f"started_at_utc={started_at}",
        f"input_generator_version={INPUT_GENERATOR_VERSION}",
        f"topology_script_version={TOPOLOGY_SCRIPT_VERSION}",
        "ns3_run_invoked=false",
        "ten_prediction_invoked=false",
    ]
    try:
        script_hash = write_topology_script(case_dir, row["topology"])
        source_case = topology_sources.get(row["topology"])
        if source_case is None:
            topology_sources[row["topology"]] = case_dir
        topology_mode, source_case_name, topology_log = materialize_topology(case_dir, source_case)
        log_lines.extend(topology_log)
        if source_case is None:
            topology_summary = validate_nodes_and_topology(case_dir, row["topology"])
            route_summary = validate_routes(case_dir, row["topology"], topology_summary["node_count"])
        else:
            topology_summary = validate_nodes_and_topology(case_dir, row["topology"])
            route_summary = validate_routes(case_dir, row["topology"], topology_summary["node_count"])
        log_lines.append(f"topology_validation=passed:{row['topology']}")
        log_lines.append(f"route_validation=passed:{row['topology']}")

        traffic_log = generate_traffic(case_dir, row)
        log_lines.extend(traffic_log)
        traffic_summary = validate_traffic(case_dir, row["algorithm"], row["payload_label"], row["payload_bytes"])
        log_lines.append("traffic_validation=passed")

        snapshot_network = SNAPSHOT_DIR / "network_attribute.txt"
        target_network = case_dir / "network_attribute.txt"
        shutil.copy2(snapshot_network, target_network)
        network_hash = sha256_file(target_network)
        expected_network_hash = sha256_file(snapshot_network)
        if network_hash != expected_network_hash:
            raise ValueError("network_attribute hash differs from shared snapshot")
        log_lines.append(f"network_attribute_snapshot_hash={expected_network_hash}")

        checker = check_case_files(case_dir, transport_channel_mode="on-demand")
        if checker.get("status") != "ok":
            raise ValueError(f"case checker failed: {checker}")
        log_lines.append("case_file_checker=passed")

        topology_hash = combined_hash([case_dir / "node.csv", case_dir / "topology.csv"])
        routing_hash = sha256_file(case_dir / "routing_table.csv")
        traffic_hash = sha256_file(case_dir / "traffic.csv")
        finished_at = utc_now()
        elapsed = time.perf_counter() - start_wall
        record = {
            "schema_version": 1,
            "case_id": row["case_id"],
            "status": "generated_and_validated",
            "started_at_utc": started_at,
            "finished_at_utc": finished_at,
            "elapsed_seconds": elapsed,
            "input_generator_version": INPUT_GENERATOR_VERSION,
            "topology_script_version": TOPOLOGY_SCRIPT_VERSION,
            "topology_script_sha256": script_hash,
            "topology_generation_mode": topology_mode,
            "topology_template_source_case": source_case_name,
            "runtime_snapshot_hash": snapshot_hash,
            "network_attribute_hash": network_hash,
            "topology_hash": topology_hash,
            "traffic_hash": traffic_hash,
            "routing_hash": routing_hash,
            "transport_channel_mode": "on-demand",
            "trace_policy": "TaskTrace-only",
            "retained_traces": ["TaskTrace"],
            "retained_summaries": ["task_statistics.csv", "throughput.csv"],
            "discarded_final_traces": ["PortTrace", "PacketTrace", "all_other_optional_traces"],
            "ub_simulation_executed": False,
            "ten_prediction_executed": False,
        }
        write_case_metadata(case_dir, row, topology_summary, traffic_summary, route_summary, record)
        update_spec(case_dir, row, record)
        log_lines.extend(
            [
                f"topology_hash={topology_hash}",
                f"traffic_hash={traffic_hash}",
                f"routing_hash={routing_hash}",
                f"input_generation_wallclock_seconds={elapsed:.6f}",
                f"finished_at_utc={finished_at}",
                "status=generated_and_validated",
            ]
        )
        write_text(case_dir / "input_generation.log", "\n".join(log_lines))
        return record
    except Exception as error:
        finished_at = utc_now()
        elapsed = time.perf_counter() - start_wall
        log_lines.extend(
            [
                f"finished_at_utc={finished_at}",
                f"input_generation_wallclock_seconds={elapsed:.6f}",
                "status=failed",
                f"error={error}",
                traceback.format_exc(),
            ]
        )
        write_text(case_dir / "input_generation.log", "\n".join(log_lines))
        raise


def update_run_ledger(records: list[dict]) -> None:
    path = PACKAGE_ROOT / "run-ledger.md"
    text = path.read_text(encoding="utf-8")
    by_case = {record["case_id"]: record for record in records}
    lines = []
    for line in text.splitlines():
        if line.startswith("| ") and " | `" in line and " | " in line:
            for case_id, record in by_case.items():
                if f"`{case_id}`" in line:
                    parts = line.split("|")
                    # Empty leading/trailing cells are retained by split.
                    if len(parts) >= 12:
                        parts[7] = " generated_and_validated "
                        parts[8] = " pending "
                        parts[9] = " pending "
                        parts[10] = " pending "
                        parts[11] = " pending approval "
                        line = "|".join(parts)
                    break
        lines.append(line)
    if "## Input Generation Completion" not in text:
        lines.extend(
            [
                "",
                "## Input Generation Completion",
                f"- generated and validated: `{len(records)}/100` cases",
                "- no `./ns3 run` command was executed",
                "- no TEN prediction was executed",
                "- all case inputs use the shared runtime snapshot hash recorded in each case record",
                "- next stage: stage 4 approval and execution selection",
            ]
        )
    write_text(path, "\n".join(lines))


def update_experiment_plan(records: list[dict]) -> None:
    path = PACKAGE_ROOT / "experiment-plan.md"
    text = path.read_text(encoding="utf-8")
    if "## Input Generation Status" in text:
        text = text.split("\n## Input Generation Status\n", 1)[0].rstrip()
    text += f"""

## Input Generation Status
- case inputs generated and validated: `{len(records)}/100`
- per-case files: `experiment-spec.md`, `generate_topology.py`, `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`, `topology_summary.json`, `input_generation.log`, `input_generation_wallclock.json`
- trace_policy in every case spec: `TaskTrace-only`
- final retained trace: `TaskTrace` only
- final retained summaries: `task_statistics.csv`, `throughput.csv`
- other traces are not final artifacts
- UB simulation executed: `no`
- TEN prediction executed: `no`
- next handoff: stage 4 requires explicit approval
"""
    write_text(path, text)


def verify_matrix_and_manifest() -> tuple[list[dict], dict, str, str]:
    matrix_text = MATRIX_PATH.read_bytes()
    manifest_text = MANIFEST_PATH.read_bytes()
    matrix = yaml.safe_load(matrix_text)
    manifest = yaml.safe_load(manifest_text)
    rows = matrix.get("cases", [])
    commands = manifest.get("commands", [])
    if len(rows) != 100 or len(commands) != 100:
        raise ValueError(f"matrix/manifest count mismatch: {len(rows)}/{len(commands)}")
    expected = []
    order = 0
    for payload_label, payload_bytes in PAYLOADS:
        for topology in TOPOLOGY_IDS:
            for algorithm in ALGORITHMS:
                order += 1
                expected.append((f"{topology}__{algorithm}__{payload_label}", topology, algorithm, payload_label, payload_bytes, order))
    for row, wanted in zip(rows, expected):
        actual = (row["case_id"], row["topology"], row["algorithm"], row["payload_label"], row["payload_bytes"], row["matrix_order"])
        if actual != wanted:
            raise ValueError(f"matrix row mismatch: {actual} != {wanted}")
        if row["role"] != "sweep" or row["changed_variable"] != "algorithm":
            raise ValueError(f"matrix role/change mismatch: {row['case_id']}")
    if [command["case_id"] for command in commands] != [row["case_id"] for row in rows]:
        raise ValueError("manifest case order differs from matrix")
    if len({row["case_id"] for row in rows}) != 100:
        raise ValueError("matrix case IDs are not unique")
    if len({command["case_id"] for command in commands}) != 100:
        raise ValueError("manifest case IDs are not unique")
    return rows, manifest, sha256_bytes(matrix_text), sha256_bytes(manifest_text)


def main() -> None:
    rows, manifest, matrix_hash_before, manifest_hash_before = verify_matrix_and_manifest()
    snapshot_hash = (SNAPSHOT_DIR / "snapshot_hash.txt").read_text(encoding="utf-8").strip()
    topology_sources: dict[str, Path] = {}
    records = []
    total_start = utc_now()
    total_wall_start = time.perf_counter()

    for index, row in enumerate(rows, 1):
        print(f"[{index}/100] preparing {row['case_id']}", flush=True)
        records.append(prepare_case(row, topology_sources, snapshot_hash))

    update_run_ledger(records)
    update_experiment_plan(records)
    matrix_hash_after = sha256_file(MATRIX_PATH)
    manifest_hash_after = sha256_file(MANIFEST_PATH)
    if matrix_hash_after != matrix_hash_before or manifest_hash_after != manifest_hash_before:
        raise AssertionError("matrix.yaml or command-manifest.yaml changed during input generation")

    total_finished = utc_now()
    total_elapsed = time.perf_counter() - total_wall_start
    generation_manifest = {
        "schema_version": 1,
        "status": "generated_and_validated",
        "started_at_utc": total_start,
        "finished_at_utc": total_finished,
        "elapsed_seconds": total_elapsed,
        "input_generator_version": INPUT_GENERATOR_VERSION,
        "topology_script_version": TOPOLOGY_SCRIPT_VERSION,
        "case_count": len(records),
        "matrix_hash": matrix_hash_after,
        "command_manifest_hash": manifest_hash_after,
        "runtime_snapshot_hash": snapshot_hash,
        "ub_simulation_executed": False,
        "ten_prediction_executed": False,
        "cases": records,
    }
    write_text(
        PACKAGE_ROOT / "input_generation_manifest.json",
        json.dumps(generation_manifest, indent=2, sort_keys=False),
    )
    print(f"generated_cases={len(records)}")
    print(f"total_elapsed_seconds={total_elapsed:.6f}")
    print(f"runtime_snapshot_hash={snapshot_hash}")
    print("ns3_run_invoked=false")
    print("ten_prediction_invoked=false")


if __name__ == "__main__":
    main()
