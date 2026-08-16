#!/usr/bin/env python3
"""Validate all prepared case inputs without running ns-3, TEN, or UB."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import networkx as nx
import yaml

PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from generate_case_inputs import (  # noqa: E402
    ALGORITHMS,
    HOST_COUNT,
    PAYLOADS,
    TOPOLOGY_EXPECTATIONS,
    TOPOLOGY_IDS,
    expand_range,
    expected_edge_records,
    read_csv,
    router_id,
    sha256_file,
)


CHECK_NAMES = [
    "host_count",
    "rank_count",
    "communication_domain",
    "comm_domain_size",
    "rank_mapping",
    "topology_name",
    "topology_type",
    "algorithm",
    "payload_bytes",
    "host_forwardDelay",
    "switch_router_forwardDelay",
    "link_bandwidth",
    "link_propagation_delay",
    "allocationDelay",
    "edge_count",
    "phase_delay",
    "priority",
    "opType",
    "transport_channel_mode",
    "FlowControl",
    "VlScheduler",
    "RoutingAlgorithm",
    "UseShortestPaths",
    "UsePacketSpray",
    "EnableRetrans",
    "runtime_snapshot_hash",
    "network_attribute_complete",
    "output_directory_isolation",
    "trace_policy",
    "expected_traces_only_TaskTrace",
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def combined_hash(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
    return digest.hexdigest()


def parse_attributes(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split(" ", 2)
        if len(parts) != 3 or parts[0] not in {"default", "global"}:
            raise ValueError(f"invalid network_attribute line: {line}")
        values[parts[1]] = parts[2].strip('"')
    return values


def check_value(result: dict, name: str, condition: bool, detail: str = "") -> None:
    result["checks"][name] = "pass" if condition else "fail"
    if not condition:
        result["failed_fields"].append(name)
        if detail:
            result["errors"][name] = detail


def load_package() -> tuple[dict, dict, str, dict[str, str]]:
    matrix = yaml.safe_load((PACKAGE_ROOT / "matrix.yaml").read_text(encoding="utf-8"))
    manifest = yaml.safe_load((PACKAGE_ROOT / "command-manifest.yaml").read_text(encoding="utf-8"))
    snapshot_dir = PACKAGE_ROOT / "runtime_catalog_snapshot"
    snapshot_hash = (snapshot_dir / "snapshot_hash.txt").read_text(encoding="utf-8").strip()
    snapshot_attributes = parse_attributes(snapshot_dir / "network_attribute.txt")
    return matrix, manifest, snapshot_hash, snapshot_attributes


def expected_matrix_rows() -> list[tuple[str, str, str, str, int, int]]:
    rows = []
    order = 0
    for payload_label, payload_bytes in PAYLOADS:
        for topology in TOPOLOGY_IDS:
            for algorithm in ALGORITHMS:
                order += 1
                rows.append(
                    (
                        f"{topology}__{algorithm}__{payload_label}",
                        topology,
                        algorithm,
                        payload_label,
                        payload_bytes,
                        order,
                    )
                )
    return rows


def build_output_directory_index(manifest: dict) -> tuple[dict[str, set[str]], dict[str, list[str]]]:
    paths = defaultdict(list)
    for command in manifest.get("commands", []):
        case_id = command["case_id"]
        paths[command["simulation_output_dir"]].append(f"{case_id}:simulation")
        for ten_command in command.get("ten_prediction_commands", []):
            paths[ten_command["output_dir"]].append(
                f"{case_id}:TEN-{ten_command['quantum_ns']}ns"
            )
    duplicates = {path: owners for path, owners in paths.items() if len(owners) > 1}
    return {"all": set(paths), "simulation": set()}, duplicates


def read_nodes(case_dir: Path) -> dict[int, dict[str, str]]:
    nodes = {}
    for row in read_csv(case_dir / "node.csv"):
        for node_id in expand_range(row["nodeId"]):
            if node_id in nodes:
                raise ValueError(f"duplicate node {node_id}")
            nodes[node_id] = row
    return nodes


def build_graph(case_dir: Path) -> tuple[nx.Graph, dict[tuple[int, int], int], dict[tuple[int, int], int]]:
    graph = nx.Graph()
    port_neighbor = {}
    port_id_by_edge_endpoint = {}
    for link_id, row in enumerate(read_csv(case_dir / "topology.csv")):
        left = int(row["nodeId1"])
        right = int(row["nodeId2"])
        left_port = int(row["portId1"])
        right_port = int(row["portId2"])
        edge = (min(left, right), max(left, right))
        if graph.has_edge(*edge):
            raise ValueError(f"duplicate physical edge {edge}")
        graph.add_edge(*edge, link_id=link_id)
        port_neighbor[(left, left_port)] = right
        port_neighbor[(right, right_port)] = left
        port_id_by_edge_endpoint[(left, right)] = left_port
        port_id_by_edge_endpoint[(right, left)] = right_port
    return graph, port_neighbor, port_id_by_edge_endpoint


def greedy_link_id_path(graph: nx.Graph, source: int, target: int, distances: dict[int, int]) -> list[int]:
    path = [source]
    current = source
    while current != target:
        candidates = [
            neighbor
            for neighbor in graph.neighbors(current)
            if distances.get(neighbor) == distances[current] - 1
        ]
        if not candidates:
            raise ValueError(f"no deterministic shortest next hop {source}->{target}")
        current = min(
            candidates,
            key=lambda neighbor: graph.edges[current, neighbor]["link_id"],
        )
        path.append(current)
    return path


def build_route_reference(case_dir: Path, topology: str) -> dict:
    graph, port_neighbor, port_ids = build_graph(case_dir)
    distances = {
        target: nx.single_source_shortest_path_length(graph, target)
        for target in range(HOST_COUNT)
    }
    return {
        "topology": topology,
        "graph": graph,
        "port_neighbor": port_neighbor,
        "port_ids": port_ids,
        "distances": distances,
    }


def validate_route_table(case_dir: Path, topology: str, reference: dict) -> dict:
    graph = reference["graph"]
    port_neighbor = reference["port_neighbor"]
    port_ids = reference["port_ids"]
    distances = reference["distances"]
    node_count = graph.number_of_nodes()
    rows = read_csv(case_dir / "routing_table.csv")
    expected_count = HOST_COUNT * (node_count - 1)
    if len(rows) != expected_count:
        raise ValueError(f"route row count {len(rows)} != {expected_count}")
    by_pair = {}
    for row in rows:
        source = int(row["nodeId"])
        target = int(row["dstNodeId"])
        out_ports = row["outPorts"].split()
        metrics = row["metrics"].split()
        if len(out_ports) != 1 or len(metrics) != 1:
            raise ValueError(f"multiple route outputs for {source}->{target}")
        if not (0 <= target < HOST_COUNT) or source == target:
            raise ValueError(f"invalid route destination {source}->{target}")
        key = (source, target)
        if key in by_pair:
            raise ValueError(f"duplicate exposed route {key}")
        out_port = int(out_ports[0])
        neighbor = port_neighbor.get((source, out_port))
        if neighbor is None:
            raise ValueError(f"missing physical outport {source}:{out_port}")
        by_pair[key] = {
            "source": source,
            "target": target,
            "dst_port": int(row["dstPortId"]),
            "out_port": out_port,
            "neighbor": neighbor,
            "metric": int(metrics[0]),
        }
    expected_pairs = {
        (source, target)
        for target in range(HOST_COUNT)
        for source in range(node_count)
        if source != target
    }
    if set(by_pair) != expected_pairs:
        raise ValueError("route coverage is incomplete")

    route_paths = {}
    tie_break_ok = True
    shortest_ok = True
    global_hop_counts = []
    for pair, first in by_pair.items():
        source, target = pair
        current = source
        visited = set()
        path = [current]
        while current != target:
            if current in visited or len(path) > node_count + 1:
                raise ValueError(f"route loop {source}->{target}")
            visited.add(current)
            step = by_pair[(current, target)]
            current = step["neighbor"]
            path.append(current)
        route_paths[pair] = path
        if first["metric"] != len(path) - 1:
            raise ValueError(f"metric mismatch {source}->{target}")
        if first["metric"] != distances[target][source]:
            shortest_ok = False
        canonical = greedy_link_id_path(graph, source, target, distances[target])
        if path != canonical:
            tie_break_ok = False
        predecessor = path[-2]
        expected_target_port = port_ids[(target, predecessor)]
        if first["dst_port"] != expected_target_port:
            raise ValueError(f"destination port mismatch {source}->{target}")
        if topology == "dragonfly256-custom" and source < HOST_COUNT and target < HOST_COUNT:
            source_group = (source // 16)
            target_group = (target // 16)
            if source_group != target_group:
                global_hops = 0
                for left, right in zip(path, path[1:]):
                    if left >= 256 and right >= 256:
                        left_group = (left - 256) // 4
                        right_group = (right - 256) // 4
                        global_hops += left_group != right_group
                global_hop_counts.append(global_hops)
    if not shortest_ok:
        raise ValueError("route is not shortest-hop")
    if not tie_break_ok:
        raise ValueError("route is not physical-link-ID lexicographic minimum")
    global_hop_histogram = dict(sorted(Counter(global_hop_counts).items()))
    return {
        "route_row_count": len(rows),
        "route_pair_count": len(by_pair),
        "single_path": True,
        "ecmp": False,
        "multipath": False,
        "packet_spray": False,
        "shortest_hop": True,
        "link_id_lexicographic_tiebreak": True,
        "global_hops_min": min(global_hop_counts) if global_hop_counts else None,
        "global_hops_max": max(global_hop_counts) if global_hop_counts else None,
        "routes_global_hops_gt_1": sum(value > 1 for value in global_hop_counts),
        "global_hop_histogram": global_hop_histogram,
        "global_hops_policy": "diagnostic-only" if topology == "dragonfly256-custom" else None,
    }


def topology_statistics(case_dir: Path, topology: str) -> dict:
    expectation = TOPOLOGY_EXPECTATIONS[topology]
    nodes = read_nodes(case_dir)
    topology_rows = read_csv(case_dir / "topology.csv")
    edges = []
    degree = Counter()
    for row in topology_rows:
        left = int(row["nodeId1"])
        right = int(row["nodeId2"])
        edge = (min(left, right), max(left, right))
        edges.append(edge)
        degree[left] += 1
        degree[right] += 1
    expected_edges = {
        (record["left"], record["right"])
        for record in expected_edge_records(topology)
    }
    result = {
        "topology": topology,
        "status": "pass",
        "node_count": len(nodes),
        "link_count": len(edges),
        "host_count": sum(node < 256 for node in nodes),
        "host_degree_min": min(degree[node] for node in range(256)),
        "host_degree_max": max(degree[node] for node in range(256)),
        "switch_count": sum(node >= 256 for node in nodes),
        "host_leaf_links": None,
        "leaf_spine_links": None,
        "leaf_count": None,
        "spine_count": None,
        "router_count": None,
        "group_count": None,
        "routers_per_group": None,
        "hosts_per_router": None,
        "host_router_links": None,
        "local_links": None,
        "global_links": None,
        "global_degree_min": None,
        "global_degree_max": None,
        "group_pair_coverage": None,
        "duplicate_router_endpoint_pair": False,
        "canonical_dragonfly": None,
    }
    if len(edges) != len(set(edges)) or set(edges) != expected_edges:
        result["status"] = "fail"
    if topology == "clos32l8s":
        host_leaf = [edge for edge in edges if (edge[0] < 256 and 256 <= edge[1] < 288)]
        leaf_spine = [edge for edge in edges if (256 <= edge[0] < 288 and 288 <= edge[1] < 296)]
        result.update(
            {
                "host_leaf_links": len(host_leaf),
                "leaf_spine_links": len(leaf_spine),
                "leaf_count": 32,
                "spine_count": 8,
            }
        )
        if len(host_leaf) != 256 or len(leaf_spine) != 256:
            result["status"] = "fail"
    if topology == "dragonfly256-custom":
        host_router = [edge for edge in edges if edge[0] < 256 <= edge[1]]
        router_edges = [edge for edge in edges if edge[0] >= 256 and edge[1] >= 256]
        local = [edge for edge in router_edges if (edge[0] - 256) // 4 == (edge[1] - 256) // 4]
        global_edges = [edge for edge in router_edges if (edge[0] - 256) // 4 != (edge[1] - 256) // 4]
        global_degree = Counter()
        group_pairs = set()
        for left, right in global_edges:
            global_degree[left] += 1
            global_degree[right] += 1
            group_pairs.add(tuple(sorted(((left - 256) // 4, (right - 256) // 4))))
        result.update(
            {
                "router_count": 64,
                "group_count": 16,
                "routers_per_group": 4,
                "hosts_per_router": 4,
                "host_router_links": len(host_router),
                "local_links": len(local),
                "global_links": len(global_edges),
                "global_degree_min": min(global_degree.values()),
                "global_degree_max": max(global_degree.values()),
                "group_pair_coverage": len(group_pairs),
                "duplicate_router_endpoint_pair": len(router_edges) != len(set(router_edges)),
                "canonical_dragonfly": False,
            }
        )
        expected_pairs = 16 * 15 // 2
        if (
            len(host_router) != 256
            or len(local) != 96
            or len(global_edges) != 128
            or len(group_pairs) != expected_pairs
            or set(global_degree.values()) != {4}
            or result["duplicate_router_endpoint_pair"]
        ):
            result["status"] = "fail"
    if result["node_count"] != expectation["node_count"] or result["link_count"] != expectation["link_count"]:
        result["status"] = "fail"
    if result["host_degree_min"] != expectation["host_degree"] or result["host_degree_max"] != expectation["host_degree"]:
        result["status"] = "fail"
    if result["switch_count"] != len(expectation["switch_ids"]):
        result["status"] = "fail"
    return result


def validate_case(row: dict, manifest_command: dict, snapshot_hash: str, snapshot_attributes: dict[str, str], output_duplicates: dict[str, list[str]], route_reference: dict | None) -> tuple[dict, dict | None, dict]:
    case_dir = PACKAGE_ROOT / row["case_dir"]
    result = {
        "case_id": row["case_id"],
        "topology": row["topology"],
        "algorithm": row["algorithm"],
        "payload_label": row["payload_label"],
        "payload_bytes": row["payload_bytes"],
        "status": "pass",
        "failed_fields": [],
        "errors": {},
        "checks": {name: "fail" for name in CHECK_NAMES},
        "topology_structure": "fail",
        "routing_contract": "fail",
    }
    try:
        spec = (case_dir / "experiment-spec.md").read_text(encoding="utf-8")
        nodes = read_nodes(case_dir)
        topology_summary = json.loads((case_dir / "topology_summary.json").read_text(encoding="utf-8"))
        wallclock = json.loads((case_dir / "input_generation_wallclock.json").read_text(encoding="utf-8"))
        attributes = parse_attributes(case_dir / "network_attribute.txt")
        controls = row["fixed_controls"]
        check_value(result, "host_count", sum(node < 256 for node in nodes) == 256, str(len(nodes)))
        check_value(result, "rank_count", controls.get("rank_count") == 256 and "rank count: `256`" in spec)
        check_value(result, "communication_domain", controls.get("communication_domain_count") == 1 and "communication domain: `1`" in spec)
        check_value(result, "comm_domain_size", controls.get("comm_domain_size") == 256 and "domain of size `256`" in spec)
        check_value(result, "rank_mapping", controls.get("rank_mapping") == "rank i -> host i" and "rank `i` maps explicitly to host `i`" in spec)
        check_value(result, "topology_name", row["topology"] in TOPOLOGY_IDS and topology_summary.get("topology") == row["topology"])
        script_text = (case_dir / "generate_topology.py").read_text(encoding="utf-8")
        check_value(result, "topology_type", f'TOPOLOGY_ID = "{row["topology"]}"' in script_text)
        check_value(result, "algorithm", row["algorithm"] in ALGORITHMS and f"concrete algorithm: `{row['algorithm']}`" in spec and f"-a {row['algorithm']}" in manifest_command.get("preparation_commands", [""])[1])
        check_value(result, "payload_bytes", row["payload_bytes"] in (65536, 262144, 4194304, 16777216) and f"payload bytes per rank: `{row['payload_bytes']}`" in spec and f"-b {row['payload_label']}" in manifest_command.get("preparation_commands", [""])[1])
        host_rows = {node_id: row_data for node_id, row_data in nodes.items() if node_id < 256}
        switch_rows = {node_id: row_data for node_id, row_data in nodes.items() if node_id >= 256}
        check_value(result, "host_forwardDelay", all(data["forwardDelay"] == "0ns" for data in host_rows.values()))
        check_value(result, "switch_router_forwardDelay", all(data["forwardDelay"] == "200ns" for data in switch_rows.values()))
        topology_rows = read_csv(case_dir / "topology.csv")
        check_value(result, "link_bandwidth", all(data["bandwidth"] == "400Gbps" for data in topology_rows))
        check_value(result, "link_propagation_delay", all(data["delay"] == "10ns" for data in topology_rows))
        check_value(result, "allocationDelay", all(data["allocationDelay"] == "0ns" for data in nodes.values()))
        check_value(result, "edge_count", topology_summary.get("link_parameters", {}).get("edge_count") == 1 and "edge_count=1" in script_text)
        check_value(result, "phase_delay", controls.get("phase_delay") == "0ns" and "phase_delay=0ns" in spec)
        traffic_rows = read_csv(case_dir / "traffic.csv")
        check_value(result, "priority", bool(traffic_rows) and all(data["priority"] == "7" for data in traffic_rows))
        check_value(result, "opType", bool(traffic_rows) and all(data["opType"] == "URMA_WRITE" for data in traffic_rows))
        check_value(result, "transport_channel_mode", controls.get("transport_channel_mode") == "on-demand" and "transport channel mode: `on-demand`" in spec and not (case_dir / "transport_channel.csv").exists())
        check_value(result, "FlowControl", attributes.get("ns3::UbSwitch::FlowControl") == "CBFC")
        check_value(result, "VlScheduler", attributes.get("ns3::UbSwitch::VlScheduler") == "SP")
        check_value(result, "RoutingAlgorithm", attributes.get("ns3::UbRoutingProcess::RoutingAlgorithm") == "HASH")
        check_value(result, "UseShortestPaths", attributes.get("ns3::UbApp::UseShortestPaths") == "true" and attributes.get("ns3::UbTransportChannel::UseShortestPaths") == "true")
        check_value(result, "UsePacketSpray", attributes.get("ns3::UbApp::UsePacketSpray") == "false" and attributes.get("ns3::UbTransportChannel::UsePacketSpray") == "false")
        check_value(result, "EnableRetrans", attributes.get("ns3::UbTransportChannel::EnableRetrans") == "false")
        check_value(result, "runtime_snapshot_hash", wallclock.get("runtime_snapshot_hash") == snapshot_hash and topology_summary.get("runtime_snapshot_hash") == snapshot_hash and snapshot_hash == (PACKAGE_ROOT / "runtime_catalog_snapshot/snapshot_hash.txt").read_text().strip())
        check_value(result, "network_attribute_complete", attributes == snapshot_attributes and sha256_file(case_dir / "network_attribute.txt") == sha256_file(PACKAGE_ROOT / "runtime_catalog_snapshot/network_attribute.txt"))
        check_value(result, "output_directory_isolation", not output_duplicates and manifest_command.get("simulation_output_dir") == f"{row['case_dir']}/output")
        check_value(result, "trace_policy", "trace_policy=TaskTrace-only" in spec and wallclock.get("trace_policy") == "TaskTrace-only")
        check_value(result, "expected_traces_only_TaskTrace", row.get("expected_artifacts", {}).get("traces") == ["TaskTrace"] and "final retained trace: `TaskTrace` only" in spec)

        topology_result = topology_statistics(case_dir, row["topology"])
        check_value(result, "topology_structure", topology_result["status"] == "pass")
        result["topology_structure"] = "pass" if topology_result["status"] == "pass" else "fail"
        result["topology_statistics"] = topology_result
        result["topology_hash"] = wallclock.get("topology_hash")
        result["traffic_hash"] = wallclock.get("traffic_hash")
        result["routing_hash"] = wallclock.get("routing_hash")
        try:
            if route_reference is None:
                route_reference = build_route_reference(case_dir, row["topology"])
            route_result = validate_route_table(case_dir, row["topology"], route_reference)
        except Exception as error:
            result["failed_fields"].append("routing_contract")
            result["errors"]["routing_contract"] = str(error)
        else:
            result["routing_contract"] = "pass"
            result["route_summary"] = route_result
    except Exception as error:
        result["failed_fields"].append("validation_exception")
        result["errors"]["validation_exception"] = str(error)
    if result["failed_fields"] or result["topology_structure"] == "fail" or result["routing_contract"] == "fail":
        result["status"] = "fail"
    return result, route_reference, result.get("topology_statistics", {})


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_reports(results: list[dict], topology_results: dict[str, dict], snapshot_hash: str, matrix_hash: str, manifest_hash: str) -> None:
    validation_fields = [
        "case_id",
        "topology",
        "algorithm",
        "payload_label",
        "payload_bytes",
        "status",
        *[f"check_{name}" for name in CHECK_NAMES],
        "topology_structure",
        "routing_contract",
        "failed_fields",
        "error_details",
        "topology_hash",
        "traffic_hash",
        "routing_hash",
        "global_hops_min",
        "global_hops_max",
        "routes_global_hops_gt_1",
        "global_hop_histogram",
    ]
    validation_rows = []
    for result in results:
        validation_rows.append(
            {
                **{name: result.get(name, "") for name in validation_fields},
                **{
                    f"check_{name}": result.get("checks", {}).get(name, "")
                    for name in CHECK_NAMES
                },
                "failed_fields": ";".join(result.get("failed_fields", [])),
                "error_details": json.dumps(result.get("errors", {}), sort_keys=True),
                "global_hops_min": result.get("route_summary", {}).get("global_hops_min", ""),
                "global_hops_max": result.get("route_summary", {}).get("global_hops_max", ""),
                "routes_global_hops_gt_1": result.get("route_summary", {}).get("routes_global_hops_gt_1", ""),
                "global_hop_histogram": json.dumps(
                    result.get("route_summary", {}).get("global_hop_histogram", {}),
                    sort_keys=True,
                ),
            }
        )
    write_csv(PACKAGE_ROOT / "preparation_validation.csv", validation_rows, validation_fields)

    topology_fields = [
        "topology", "status", "node_count", "link_count", "host_count", "host_degree_min", "host_degree_max",
        "switch_count", "host_leaf_links", "leaf_spine_links", "leaf_count", "spine_count", "router_count",
        "group_count", "routers_per_group", "hosts_per_router", "host_router_links", "local_links", "global_links",
        "global_degree_min", "global_degree_max", "group_pair_coverage", "duplicate_router_endpoint_pair", "canonical_dragonfly",
    ]
    write_csv(PACKAGE_ROOT / "topology_statistics.csv", list(topology_results.values()), topology_fields)

    topology_validation_status = (
        "passed"
        if len(topology_results) == 5
        and all(item.get("status") == "pass" for item in topology_results.values())
        else "failed"
    )
    topology_lines = [
        "# Topology Statistics",
        "",
        f"- validation status: **{topology_validation_status}**",
        f"- topology count: `{len(topology_results)}/5`",
        "",
        "| topology | status | nodes | links | host count | host degree | switches | host-leaf | leaf-spine | leaves | spines | routers | groups | hosts/router | host-router | local | global | global degree | group pairs | duplicate endpoint | canonical |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for item in topology_results.values():
        topology_lines.append(
            f"| `{item.get('topology', '')}` | `{item.get('status', 'fail')}` | {item.get('node_count', '')} | "
            f"{item.get('link_count', '')} | {item.get('host_count', '')} | "
            f"{item.get('host_degree_min', '')}..{item.get('host_degree_max', '')} | {item.get('switch_count', '')} | "
            f"{item.get('host_leaf_links', '-') or '-'} | {item.get('leaf_spine_links', '-') or '-'} | "
            f"{item.get('leaf_count', '-') or '-'} | {item.get('spine_count', '-') or '-'} | "
            f"{item.get('router_count', '-') or '-'} | {item.get('group_count', '-') or '-'} | "
            f"{item.get('hosts_per_router', '-') or '-'} | {item.get('host_router_links', '-') or '-'} | "
            f"{item.get('local_links', '-') or '-'} | {item.get('global_links', '-') or '-'} | "
            f"{item.get('global_degree_min', '-') or '-'}..{item.get('global_degree_max', '-') or '-'} | "
            f"{item.get('group_pair_coverage', '-') or '-'} | {item.get('duplicate_router_endpoint_pair', '-') } | "
            f"{item.get('canonical_dragonfly', '-') } |"
        )
    topology_lines.extend(
        [
            "",
            "The edge-set check compares each final `topology.csv` against the deterministic expected edge set.",
            "Physical link IDs are the zero-based final `topology.csv` row indices and are used by route tie-break validation.",
        ]
    )
    (PACKAGE_ROOT / "topology_statistics.md").write_text("\n".join(topology_lines) + "\n", encoding="utf-8")

    route_diagnostics = {}
    for result in results:
        route_summary = result.get("route_summary", {})
        if route_summary:
            route_diagnostics.setdefault(result["topology"], route_summary)

    failed = [result for result in results if result["status"] != "pass"]
    summary = {
        "schema_version": 1,
        "status": "passed" if not failed and len(results) == 100 else "failed",
        "case_count": len(results),
        "passed_case_count": len(results) - len(failed),
        "failed_case_count": len(failed),
        "failed_cases": [result["case_id"] for result in failed],
        "failed_fields": {result["case_id"]: result["failed_fields"] for result in failed},
        "runtime_snapshot_hash": snapshot_hash,
        "matrix_sha256": matrix_hash,
        "command_manifest_sha256": manifest_hash,
        "ten_executed": False,
        "ub_simulation_executed": False,
        "topology_statistics": list(topology_results.values()),
        "route_diagnostics": route_diagnostics,
    }
    (PACKAGE_ROOT / "preparation_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=False) + "\n", encoding="utf-8")

    lines = [
        "# Preparation Validation",
        "",
        f"- status: **{summary['status']}**",
        f"- cases checked: `{summary['case_count']}/100`",
        f"- passed: `{summary['passed_case_count']}`",
        f"- failed: `{summary['failed_case_count']}`",
        f"- runtime snapshot hash: `{snapshot_hash}`",
        "- TEN executed: `no`",
        "- UB simulation executed: `no`",
        "",
        "## Case Results",
        "",
        "| case_id | topology | algorithm | payload | status | failed fields |",
        "|---|---|---|---:|---|---|",
    ]
    for result in results:
        lines.append(
            f"| `{result['case_id']}` | `{result['topology']}` | `{result['algorithm']}` | {result['payload_bytes']} | "
            f"`{result['status']}` | {', '.join(result['failed_fields']) or '-'} |"
        )
    lines.extend(
        [
            "",
            "## Topology Results",
            "",
            "| topology | status | nodes | links | host degree | switches | global links | global degree |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for result in topology_results.values():
        lines.append(
            f"| `{result['topology']}` | `{result['status']}` | {result['node_count']} | {result['link_count']} | "
            f"{result['host_degree_min']}..{result['host_degree_max']} | {result['switch_count']} | "
            f"{result.get('global_links', '-')} | {result.get('global_degree_min', '-')}..{result.get('global_degree_max', '-')} |"
        )
    lines.extend(
        [
            "",
            "## Route Contract",
            "- every source-destination pair must expose exactly one route",
            "- routes are shortest-hop paths selected by lexicographically smallest physical link-ID sequence",
            "- ECMP, multipath, packet spray, and algorithm-specific route variants are rejected",
            "- Dragonfly cross-group global-hop count is diagnostic only and is not a rejection condition",
            "",
            "## Global-Hop Diagnostics",
            "",
            "| topology | min global hops | max global hops | routes with >1 global hop | histogram |",
            "|---|---:|---:|---:|---|",
        ]
    )
    for topology, route_summary in route_diagnostics.items():
        lines.append(
            f"| `{topology}` | {route_summary.get('global_hops_min', '-')} | "
            f"{route_summary.get('global_hops_max', '-')} | "
            f"{route_summary.get('routes_global_hops_gt_1', '-')} | "
            f"`{json.dumps(route_summary.get('global_hop_histogram', {}), sort_keys=True)}` |"
        )
    (PACKAGE_ROOT / "preparation_validation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    matrix, manifest, snapshot_hash, snapshot_attributes = load_package()
    rows = matrix.get("cases", [])
    commands = manifest.get("commands", [])
    if len(rows) != 100 or len(commands) != 100:
        raise ValueError(f"matrix/manifest count is not 100: {len(rows)}/{len(commands)}")
    expected_rows = expected_matrix_rows()
    for row, expected in zip(rows, expected_rows):
        actual = (row["case_id"], row["topology"], row["algorithm"], row["payload_label"], row["payload_bytes"], row["matrix_order"])
        if actual != expected:
            raise ValueError(f"matrix mismatch: {actual} != {expected}")
    command_by_id = {command["case_id"]: command for command in commands}
    if len(command_by_id) != 100:
        raise ValueError("command IDs are not unique")
    _, duplicate_outputs = build_output_directory_index(manifest)
    matrix_hash = sha256_file(PACKAGE_ROOT / "matrix.yaml")
    manifest_hash = sha256_file(PACKAGE_ROOT / "command-manifest.yaml")
    results = []
    route_references = {}
    topology_results = {}
    for index, row in enumerate(rows, 1):
        print(f"[{index}/100] validating {row['case_id']}", flush=True)
        result, route_reference, topology_result = validate_case(
            row,
            command_by_id[row["case_id"]],
            snapshot_hash,
            snapshot_attributes,
            duplicate_outputs,
            route_references.get(row["topology"]),
        )
        if route_reference is not None and row["topology"] not in route_references:
            route_references[row["topology"]] = route_reference
        results.append(result)
        if topology_result:
            topology_results.setdefault(row["topology"], topology_result)
    summary = write_reports(results, topology_results, snapshot_hash, matrix_hash, manifest_hash)
    print(f"case_count={summary['case_count']}")
    print(f"passed_case_count={summary['passed_case_count']}")
    print(f"failed_case_count={summary['failed_case_count']}")
    print("ten_executed=false")
    print("ub_simulation_executed=false")
    print(f"status={summary['status']}")
    if summary["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
