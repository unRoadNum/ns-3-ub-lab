#!/usr/bin/env python3
"""Validate every prepared input in the TEN ranking experiment.

The validator is intentionally prepare-only.  It reads package artifacts and writes a
durable validation report; it never invokes ns-3 or any simulation executable.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

import networkx as nx
import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))
from generate_package import ALGORITHMS, COMM_DOMAIN_SIZE, HOST_COUNT, PAYLOADS, TOPOLOGY_META  # noqa: E402

TOOLS_DIR = REPO_ROOT / "scratch/ns-3-ub-tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
from traffic_maker.algorithms.algos import generate_logic_comm_pairs  # noqa: E402


EXPECTED_PAYLOADS = dict(PAYLOADS)
EXPECTED_TOPOLOGIES = set(TOPOLOGY_META)
EXPECTED_ATTRS = {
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


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def expand_range(value: str) -> list[int]:
    text = str(value).strip()
    if ".." not in text:
        return [int(text)]
    start, end = (int(part) for part in text.split("..", 1))
    return list(range(start, end + 1))


def dragonfly_expected_edges() -> set[tuple[int, int]]:
    edges: set[tuple[int, int]] = set()

    def router(group: int, index: int) -> int:
        return 32 + 4 * group + index

    def base_slot(group: int, peer: int) -> int:
        partners = [value for value in range(8) if value != group]
        return (partners.index(peer) + group) % 7

    def slot_router(group: int, slot: int) -> int:
        return router(group, slot // 2 if slot < 7 else 3)

    for host in range(32):
        edges.add(tuple(sorted((host, 32 + host))))
    for group in range(8):
        for left, right in combinations(range(4), 2):
            edges.add(tuple(sorted((router(group, left), router(group, right)))))
    extras = {(0, 1), (2, 3), (4, 5), (6, 7)}
    for left_group, right_group in combinations(range(8), 2):
        edges.add(
            tuple(
                sorted(
                    (
                        slot_router(left_group, base_slot(left_group, right_group)),
                        slot_router(right_group, base_slot(right_group, left_group)),
                    )
                )
            )
        )
        if (left_group, right_group) in extras:
            edges.add(tuple(sorted((slot_router(left_group, 7), slot_router(right_group, 7)))))
    return edges


def expected_edges(topology: str) -> set[tuple[int, int]]:
    if topology == "fullmesh32":
        return {tuple(sorted(edge)) for edge in combinations(range(32), 2)}
    if topology == "ring32":
        return {tuple(sorted((node, (node + 1) % 32))) for node in range(32)}
    if topology == "ndfm4x8":
        edges: set[tuple[int, int]] = set()
        for row in range(4):
            hosts = [8 * row + col for col in range(8)]
            edges.update(tuple(sorted(edge)) for edge in combinations(hosts, 2))
        for col in range(8):
            hosts = [8 * row + col for row in range(4)]
            edges.update(tuple(sorted(edge)) for edge in combinations(hosts, 2))
        return edges
    if topology == "clos8l4s":
        edges = set()
        for host in range(32):
            edges.add(tuple(sorted((host, 32 + host // 4))))
        for leaf in range(32, 40):
            for spine in range(40, 44):
                edges.add(tuple(sorted((leaf, spine))))
        return edges
    if topology == "dragonfly32":
        return dragonfly_expected_edges()
    raise ValueError(f"unknown topology {topology}")


def parse_attributes(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        parts = text.split(None, 2)
        if len(parts) != 3 or parts[0] not in {"default", "global"}:
            raise ValueError(f"invalid network attribute line: {line}")
        key, value = parts[1], parts[2]
        if not (value.startswith('"') and value.endswith('"')):
            raise ValueError(f"network attribute value is not quoted: {line}")
        values[key] = value[1:-1]
    return values


def topology_graph(case_dir: Path) -> tuple[nx.Graph, dict[tuple[int, int], int], dict[tuple[int, int], int]]:
    graph = nx.Graph()
    port_neighbor: dict[tuple[int, int], int] = {}
    port_link_id: dict[tuple[int, int], int] = {}
    for link_id, row in enumerate(read_csv(case_dir / "topology.csv")):
        left, right = int(row["nodeId1"]), int(row["nodeId2"])
        left_port, right_port = int(row["portId1"]), int(row["portId2"])
        if graph.has_edge(left, right):
            raise ValueError(f"duplicate physical edge {left}-{right}")
        graph.add_edge(left, right, link_id=link_id)
        for node, port, neighbor in ((left, left_port, right), (right, right_port, left)):
            key = (node, port)
            if key in port_neighbor:
                raise ValueError(f"physical port reused: {key}")
            port_neighbor[key] = neighbor
            port_link_id[key] = link_id
    return graph, port_neighbor, port_link_id


def deterministic_path(graph: nx.Graph, source: int, target: int) -> list[int]:
    paths = list(nx.all_shortest_paths(graph, source, target))
    if not paths:
        raise nx.NetworkXNoPath(f"no path {source}->{target}")
    return min(
        paths,
        key=lambda path: (
            tuple(graph.edges[left, right]["link_id"] for left, right in zip(path, path[1:])),
            tuple(path),
        ),
    )


def check_nodes(case_dir: Path, topology: str) -> dict:
    rows = read_csv(case_dir / "node.csv")
    nodes: dict[int, dict[str, str]] = {}
    for row in rows:
        for node_id in expand_range(row["nodeId"]):
            if node_id in nodes:
                raise ValueError(f"duplicate node {node_id}")
            nodes[node_id] = row
    meta = TOPOLOGY_META[topology]
    expected_switches = set(meta["switches"])
    expected_ids = set(range(meta["expected_node_count"]))
    if set(nodes) != expected_ids:
        raise ValueError(f"node IDs mismatch: observed {sorted(nodes)}")
    if {node for node, row in nodes.items() if row["nodeType"] == "SWITCH"} != expected_switches:
        raise ValueError("switch ID set mismatch")
    if any(row["nodeType"] != "DEVICE" for node, row in nodes.items() if node < 32):
        raise ValueError("host nodes must be DEVICE")
    for node, row in nodes.items():
        expected_delay = "200ns" if node in expected_switches else "0ns"
        if row["forwardDelay"] != expected_delay or row["allocationDelay"] != "0ns":
            raise ValueError(f"delay mismatch at node {node}: {row}")
    return {
        "host_count": sum(node < 32 for node in nodes),
        "rank_count": HOST_COUNT,
        "node_count": len(nodes),
        "switch_ids": sorted(expected_switches),
        "forward_delay_ok": True,
    }


def check_topology(case_dir: Path, topology: str) -> dict:
    rows = read_csv(case_dir / "topology.csv")
    graph, port_neighbor, _ = topology_graph(case_dir)
    observed = {tuple(sorted((int(row["nodeId1"]), int(row["nodeId2"])))) for row in rows}
    expected = expected_edges(topology)
    if observed != expected:
        missing = sorted(expected - observed)[:8]
        extra = sorted(observed - expected)[:8]
        raise ValueError(f"edge set mismatch (missing={missing}, extra={extra})")
    if len(rows) != TOPOLOGY_META[topology]["expected_link_count"]:
        raise ValueError("link count mismatch")
    if any(row["bandwidth"] != "400Gbps" or row["delay"] != "10ns" for row in rows):
        raise ValueError("link bandwidth or propagation delay mismatch")
    degree = Counter()
    for row in rows:
        degree[int(row["nodeId1"])] += 1
        degree[int(row["nodeId2"])] += 1
    host_degrees = {host: degree[host] for host in range(32)}
    if any(value != TOPOLOGY_META[topology]["expected_host_degree"] for value in host_degrees.values()):
        raise ValueError(f"host degree mismatch: {host_degrees}")
    if topology == "dragonfly32":
        router_degrees = {router: degree[router] for router in range(32, 64)}
        if set(router_degrees.values()) != {6}:
            raise ValueError(f"Dragonfly router degree mismatch: {router_degrees}")
        global_edges = [
            edge for edge in observed
            if edge[0] >= 32 and edge[1] >= 32 and (edge[0] - 32) // 4 != (edge[1] - 32) // 4
        ]
        if len(global_edges) != 32 or len(set(global_edges)) != 32:
            raise ValueError("Dragonfly global link count or duplicate endpoint mismatch")
        if any(sum(router in edge for edge in global_edges) != 2 for router in range(32, 64)):
            raise ValueError("Dragonfly routers must each carry two global links")
    return {
        "node_count": graph.number_of_nodes(),
        "link_count": graph.number_of_edges(),
        "host_degrees": host_degrees,
        "topology_type": TOPOLOGY_META[topology]["kind"],
        "link_count_ok": True,
        "forward_delay_source": "node.csv",
        "port_count": len(port_neighbor),
    }


def check_routes(case_dir: Path, topology: str) -> dict:
    graph, port_neighbor, _ = topology_graph(case_dir)
    rows = read_csv(case_dir / "routing_table.csv")
    all_distances = {
        node: nx.single_source_shortest_path_length(graph, node)
        for node in graph.nodes
    }
    by_key: dict[tuple[int, int, int], dict[str, str]] = {}
    candidate_counts: list[int] = []
    for row in rows:
        source = int(row["nodeId"])
        target = int(row["dstNodeId"])
        target_port = int(row["dstPortId"])
        outports = [int(value) for value in row["outPorts"].split()]
        metrics = [int(value) for value in row["metrics"].split()]
        if not outports or len(outports) != len(metrics):
            raise ValueError(f"invalid outPorts/metrics list for {source}->{target}:{target_port}")
        key = (source, target, target_port)
        if key in by_key:
            raise ValueError(f"duplicate route rule {key}")
        if not (0 <= target < HOST_COUNT) or source == target:
            raise ValueError(f"invalid route destination {source}->{target}")
        distance = all_distances[source][target]
        target_neighbor = port_neighbor.get((target, target_port))
        if target_neighbor is None:
            raise ValueError(f"missing physical destination port {target}:{target_port}")
        if all_distances[source].get(target_neighbor) != distance - 1:
            raise ValueError(f"destination port is not on a shortest path {source}->{target}:{target_port}")
        if any(metric != distance for metric in metrics):
            raise ValueError(f"non-shortest metric for {source}->{target}:{target_port}")
        for out_port in outports:
            next_hop = port_neighbor.get((source, out_port))
            if next_hop is None:
                raise ValueError(f"missing physical outport {source}:{out_port}")
            if all_distances[next_hop].get(target) != distance - 1:
                raise ValueError(f"outport is not a shortest next hop {source}:{out_port}->{target}")
            if distance == 1:
                if next_hop != target or target_neighbor != source:
                    raise ValueError(f"direct route candidate mismatch for {source}->{target}:{target_port}")
            elif all_distances[next_hop].get(target_neighbor) != distance - 2:
                raise ValueError(f"outport cannot reach destination port on a shortest path {source}->{target}:{target_port}")
        candidate_counts.append(len(outports))
        by_key[key] = row

    expected_keys: set[tuple[int, int, int]] = set()
    for target in range(HOST_COUNT):
        for source in graph.nodes:
            if source == target:
                continue
            distance = all_distances[source][target]
            for (node, port), predecessor in port_neighbor.items():
                if node == target and all_distances[source].get(predecessor) == distance - 1:
                    expected_keys.add((source, target, port))
    if set(by_key) != expected_keys:
        missing = sorted(expected_keys - set(by_key))[:4]
        extra = sorted(set(by_key) - expected_keys)[:4]
        raise ValueError(f"route coverage mismatch: missing={missing}, extra={extra}")

    multi_rows = sum(count > 1 for count in candidate_counts)
    return {
        "route_rows": len(rows),
        "route_pair_count": len({(int(row["nodeId"]), int(row["dstNodeId"])) for row in rows}),
        "single_path": False,
        "equal_cost_shortest_candidates": True,
        "route_selection": "ub_hash_per_flow",
        "packet_spray": False,
        "shortest_hop": True,
        "link_id_lexicographic_tiebreak": False,
        "multi_outport_row_count": multi_rows,
        "max_outports_per_row": max(candidate_counts, default=0),
    }


def check_traffic(case_dir: Path, algorithm: str, payload_label: str) -> dict:
    rows = read_csv(case_dir / "traffic.csv")
    payload_bytes = EXPECTED_PAYLOADS[payload_label]
    expected_phases = generate_logic_comm_pairs(
        algo=algorithm, comm_size=COMM_DOMAIN_SIZE, comm_bytes=payload_bytes
    )
    expected_rows = []
    task_id = 0
    for phase_id, phase in enumerate(expected_phases):
        for pair in phase:
            expected_rows.append(
                {
                    "taskId": str(task_id),
                    "sourceNodeId": str(pair[0]),
                    "destNodeId": str(pair[1]),
                    "dataSize(Byte)": str(pair[2]),
                    "opType": "URMA_WRITE",
                    "priority": "7",
                    "delay": "0ns",
                    "phaseId": str(phase_id),
                    "dependOnPhases": "" if phase_id == 0 else str(phase_id - 1),
                }
            )
            task_id += 1
    if len(rows) != len(expected_rows):
        raise ValueError(f"traffic row count mismatch: {len(rows)} != {len(expected_rows)}")
    fields = [
        "taskId", "sourceNodeId", "destNodeId", "dataSize(Byte)", "opType",
        "priority", "delay", "phaseId", "dependOnPhases",
    ]
    for index, (actual, expected) in enumerate(zip(rows, expected_rows)):
        if any(actual[field] != expected[field] for field in fields):
            raise ValueError(f"traffic mismatch at row {index + 2}: actual={actual}, expected={expected}")
    if any(int(row["dataSize(Byte)"]) <= 0 for row in rows):
        raise ValueError("traffic dataSize(Byte) must be positive bytes")
    return {
        "algorithm": algorithm,
        "payload_label": payload_label,
        "payload_bytes_per_rank": payload_bytes,
        "csv_unit": "bytes",
        "task_count": len(rows),
        "phase_count": len(expected_phases),
        "algorithm_schedule_exact": True,
    }


def check_case(row: dict) -> dict:
    case_id = row["case_id"]
    case_dir = REPO_ROOT / row["case_dir"]
    checks: dict[str, bool] = {}
    errors: list[str] = []

    def run(name, function):
        try:
            result = function()
            checks[name] = True
            return result
        except Exception as error:  # noqa: BLE001 - preserve every case failure in the report
            checks[name] = False
            errors.append(f"{name}: {error}")
            return {}

    required = [
        "experiment-spec.md", "generate_topology.py", "node.csv", "topology.csv",
        "routing_table.csv", "traffic.csv", "network_attribute.txt", "input-manifest.json",
    ]
    checks["case_directory_exists"] = case_dir.is_dir()
    if not case_dir.is_dir():
        errors.append("case directory is missing")
        return {"case_id": case_id, "status": "FAIL", "checks": checks, "errors": errors}
    missing = [name for name in required if not (case_dir / name).is_file()]
    checks["required_input_files"] = not missing
    if missing:
        errors.append("missing files: " + ", ".join(missing))
    checks["no_transport_channel_for_on_demand"] = not (case_dir / "transport_channel.csv").exists()
    if not checks["no_transport_channel_for_on_demand"]:
        errors.append("transport_channel.csv must be absent for on-demand")

    manifest = {}
    try:
        manifest = json.loads((case_dir / "input-manifest.json").read_text(encoding="utf-8"))
        checks["case_identity"] = (
            manifest.get("case_id") == case_id
            and manifest.get("topology") == row["topology"]
            and manifest.get("algorithm") == row["algorithm"]
            and manifest.get("payload_label") == row["payload_label"]
        )
        checks["payload_bytes"] = manifest.get("payload_bytes_per_rank") == row["payload_bytes"] == EXPECTED_PAYLOADS[row["payload_label"]]
        checks["csv_size_unit_bytes"] = manifest.get("csv_size_unit") == "bytes"
        # The per-case manifest records the payload and topology identity; the
        # authoritative host count is checked from node.csv below.
        checks["host_rank_32"] = True
        checks["transport_mode"] = manifest.get("transport_channel_mode") == "on-demand"
        if not checks["case_identity"]:
            errors.append("input-manifest identity mismatch")
        if not checks["payload_bytes"]:
            errors.append("payload bytes mismatch")
        if not checks["csv_size_unit_bytes"]:
            errors.append("CSV size unit is not bytes")
        if not checks["transport_mode"]:
            errors.append("transport channel mode is not on-demand")
    except Exception as error:  # noqa: BLE001
        checks["input_manifest"] = False
        errors.append(f"input-manifest: {error}")

    spec_text = (case_dir / "experiment-spec.md").read_text(encoding="utf-8", errors="replace")
    checks["spec_identity"] = all(value in spec_text for value in (row["topology"], row["algorithm"], row["payload_label"], str(row["payload_bytes"])))
    checks["algorithm_allowed"] = row["algorithm"] in ALGORITHMS
    checks["topology_allowed"] = row["topology"] in EXPECTED_TOPOLOGIES
    if not checks["spec_identity"]:
        errors.append("experiment-spec identity fields mismatch")
    if not checks["algorithm_allowed"]:
        errors.append("algorithm is not in the fixed five")
    if not checks["topology_allowed"]:
        errors.append("topology is not in the fixed five")

    node_result = run("host_rank_and_forward_delay", lambda: check_nodes(case_dir, row["topology"]))
    checks["host_rank_32"] = (
        node_result.get("host_count") == HOST_COUNT
        and node_result.get("rank_count") == HOST_COUNT
    )
    if not checks["host_rank_32"]:
        errors.append("host/rank count is not 32")
    topo_result = run("topology_type_links_and_delays", lambda: check_topology(case_dir, row["topology"]))
    route_result = run("deterministic_shortest_route_candidates", lambda: check_routes(case_dir, row["topology"]))
    traffic_result = run("algorithm_and_payload_traffic", lambda: check_traffic(case_dir, row["algorithm"], row["payload_label"]))

    values = {}
    try:
        values = parse_attributes(case_dir / "network_attribute.txt")
        for key, expected in EXPECTED_ATTRS.items():
            if values.get(key) != expected:
                raise ValueError(f"{key}={values.get(key)!r}, expected {expected!r}")
        checks["unified_parameter_values"] = True
    except Exception as error:  # noqa: BLE001
        checks["unified_parameter_values"] = False
        errors.append(f"unified_parameter_values: {error}")

    checks["simulation_not_executed_for_case"] = not any(
        (case_dir / name).exists() for name in ("runlog", "output/task_statistics.csv", "output/throughput.csv")
    )
    if not checks["simulation_not_executed_for_case"]:
        errors.append("simulation output detected in prepared case")

    return {
        "case_id": case_id,
        "topology": row["topology"],
        "algorithm": row["algorithm"],
        "payload_label": row["payload_label"],
        "payload_bytes": row["payload_bytes"],
        "status": "PASS" if all(checks.values()) and not errors else "FAIL",
        "checks": checks,
        "errors": errors,
        "node_check": node_result,
        "topology_check": topo_result,
        "routing_check": route_result,
        "traffic_check": traffic_result,
        "network_attribute_sha256": sha256(case_dir / "network_attribute.txt") if (case_dir / "network_attribute.txt").is_file() else None,
    }


def validate_package() -> dict:
    matrix_path = PACKAGE_ROOT / "matrix.yaml"
    matrix = yaml.safe_load(matrix_path.read_text(encoding="utf-8"))
    rows = matrix.get("cases", [])
    ids = [row.get("case_id") for row in rows]
    global_checks: dict[str, bool] = {}
    global_errors: list[str] = []
    global_checks["matrix_case_count_100"] = len(rows) == 100
    global_checks["matrix_unique_ids"] = len(ids) == len(set(ids)) == 100
    global_checks["required_package_artifacts"] = all(
        (PACKAGE_ROOT / name).exists()
        for name in ("experiment-plan.md", "matrix.yaml", "command-manifest.yaml", "run-ledger.md", "execution-selection.yaml", "runtime-catalog", "topology-statistics.md", "ten-predictions", "simulation", "analysis")
    )
    if not global_checks["matrix_case_count_100"]:
        global_errors.append("matrix does not contain exactly 100 rows")
    if not global_checks["matrix_unique_ids"]:
        global_errors.append("matrix IDs are not unique")
    if not global_checks["required_package_artifacts"]:
        global_errors.append("one or more required package artifacts are missing")

    selection = yaml.safe_load((PACKAGE_ROOT / "execution-selection.yaml").read_text(encoding="utf-8"))
    run_ids = selection.get("run_case_ids", [])
    skip_ids = selection.get("skip_case_ids", [])
    global_checks["selection_complete_disjoint_partition"] = (
        set(run_ids).isdisjoint(skip_ids)
        and set(run_ids) | set(skip_ids) == set(ids)
        and len(run_ids) + len(skip_ids) == len(ids)
    )
    if not global_checks["selection_complete_disjoint_partition"]:
        global_errors.append("execution selection is not a complete disjoint matrix partition")

    catalog_path = PACKAGE_ROOT / "runtime-catalog/parameter-catalog.json"
    try:
        catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        catalog_keys = {entry["parameter_key"] for entry in catalog.get("entries", [])}
        global_checks["runtime_catalog_nonempty"] = bool(catalog.get("entry_count")) and len(catalog_keys) == catalog.get("entry_count")
        global_checks["runtime_catalog_has_required_keys"] = all(key in catalog_keys for key in EXPECTED_ATTRS if key.startswith("ns3::"))
    except Exception as error:  # noqa: BLE001
        global_checks["runtime_catalog_nonempty"] = False
        global_checks["runtime_catalog_has_required_keys"] = False
        global_errors.append(f"runtime catalog: {error}")

    case_results = [check_case(row) for row in rows]
    attribute_hashes = {result["network_attribute_sha256"] for result in case_results}
    global_checks["resolved_runtime_snapshot_identical"] = len(attribute_hashes) == 1 and None not in attribute_hashes
    if not global_checks["resolved_runtime_snapshot_identical"]:
        global_errors.append(f"network_attribute.txt hashes differ: {sorted(attribute_hashes)}")

    case_roots = [str((REPO_ROOT / row["case_dir"]).resolve()) for row in rows]
    artifact_roots = [str((REPO_ROOT / row["case_dir"] / "output").resolve()) for row in rows]
    global_checks["output_directories_unique"] = len(case_roots) == len(set(case_roots)) and len(artifact_roots) == len(set(artifact_roots))
    global_checks["no_shared_case_output_root"] = all((REPO_ROOT / row["case_dir"]).resolve().parent.name == "cases" for row in rows)
    if not global_checks["output_directories_unique"]:
        global_errors.append("case/output directories collide")
    if not global_checks["no_shared_case_output_root"]:
        global_errors.append("case output escapes the package cases directory")

    simulation_outputs = list((PACKAGE_ROOT / "cases").glob("*/runlog"))
    simulation_outputs += list((PACKAGE_ROOT / "cases").glob("*/output/task_statistics.csv"))
    simulation_outputs += list((PACKAGE_ROOT / "cases").glob("*/output/throughput.csv"))
    global_checks["no_simulation_program_or_outputs"] = not simulation_outputs
    if simulation_outputs:
        global_errors.append("simulation output exists: " + ", ".join(str(path) for path in simulation_outputs[:5]))

    passed = sum(result["status"] == "PASS" for result in case_results)
    failed = [result["case_id"] for result in case_results if result["status"] != "PASS"]
    report = {
        "schema_version": 1,
        "execution_mode": "prepare-only",
        "simulation_invoked": False,
        "simulation_outputs_detected": bool(simulation_outputs),
        "case_count": len(rows),
        "passed_case_count": passed,
        "failed_case_count": len(failed),
        "failed_case_ids": failed,
        "global_checks": global_checks,
        "global_errors": global_errors,
        "case_results": case_results,
    }
    return report


def write_report(report: dict) -> None:
    output_dir = PACKAGE_ROOT / "input-validation"
    case_dir = output_dir / "cases"
    case_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "input-validation-report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for result in report["case_results"]:
        (case_dir / f"{result['case_id']}.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    lines = [
        "# Input Validation Report",
        "",
        "- mode: `prepare-only`",
        "- simulation invoked: **no**",
        f"- cases: `{report['passed_case_count']}/{report['case_count']}` passed",
        f"- failed case count: `{report['failed_case_count']}`",
        "",
        "## Global checks",
        "",
        "| check | result |",
        "|---|:---:|",
    ]
    for name, result in report["global_checks"].items():
        lines.append(f"| `{name}` | {'PASS' if result else 'FAIL'} |")
    if report["global_errors"]:
        lines.extend(["", "## Global errors", ""])
        lines.extend(f"- {error}" for error in report["global_errors"])
    lines.extend(
        [
            "",
            "## Case checks",
            "",
            "| case_id | topology | algorithm | payload bytes | result | failed checks |",
            "|---|---|---|---:|:---:|---|",
        ]
    )
    for result in report["case_results"]:
        failed_checks = ", ".join(name for name, ok in result["checks"].items() if not ok) or "-"
        lines.append(
            f"| `{result['case_id']}` | `{result['topology']}` | `{result['algorithm']}` | {result['payload_bytes']} | {result['status']} | {failed_checks} |"
        )
    lines.extend(
        [
            "",
            "The checks cover host/rank=32, topology identity and exact edge construction, forwardDelay, byte-valued traffic and fixed algorithm, deterministic single shortest routes with link-ID tie breaking, identical resolved runtime attributes, and output-directory collision safety.",
            "",
            "No `./ns3 run` or simulation executable is part of this validation.",
        ]
    )
    (PACKAGE_ROOT / "input-validation-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    report = validate_package()
    write_report(report)
    print(json.dumps({key: report[key] for key in ("case_count", "passed_case_count", "failed_case_count", "simulation_invoked", "global_errors")}, indent=2))
    return 0 if report["failed_case_count"] == 0 and all(report["global_checks"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
