"""Generate and validate the compressed routing table for the A7 topology.

The topology is 28 parallel two-tier Clos planes.  NetworkX stores one logical
edge for a parallel L1-L2 bundle, while the case topology loader preserves all
physical port IDs in ``next_hop_ports``.  The generator therefore computes the
shortest-path DAG on logical edges and emits every physical ECMP port at each
next hop.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

import networkx as nx
from tqdm import tqdm


CASE_DIR = Path(__file__).resolve().parent
TOOLS_DIR = CASE_DIR.parent / "ns-3-ub-tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from case_topology_loader import load_case_topology  # noqa: E402
from net_sim_builder import (  # noqa: E402
    check_route_table_connectivity,
    parse_id_range,
    validate_route_table_no_conflicts,
)
from case_matrix import (  # noqa: E402
    HOST_COUNT,
    L1_COUNT,
    L1_START,
    L2_COUNT,
    L2_PER_PLANE,
    L2_START,
    NPUS_PER_POD,
    PARALLEL_LINKS_PER_L1_L2,
    PLANE_COUNT,
    POD_COUNT,
    SWITCH_PORT_COUNT,
    TOTAL_NODE_COUNT,
)

ROUTE_HEADER = ["nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"]


def l1_id(pod: int, plane: int) -> int:
    return L1_START + pod * PLANE_COUNT + plane


def l2_id(plane: int, switch_offset: int) -> int:
    return L2_START + plane * L2_PER_PLANE + switch_offset


def iter_mask_bits(mask: int):
    while mask:
        lowest = mask & -mask
        yield lowest.bit_length() - 1
        mask ^= lowest


def expected_destination_port(graph, destination: int, predecessor: int) -> int:
    ports = graph.get_link_ports(destination, predecessor)
    if len(ports) != 1:
        raise ValueError(
            f"destination {destination} must have one physical port to {predecessor}, "
            f"got {ports}"
        )
    return ports[0]


def validate_a7_topology(graph) -> None:
    """Check that node.csv/topology.csv still describe the A7 script exactly."""
    if list(graph.nodes) != list(range(TOTAL_NODE_COUNT)):
        raise ValueError("case node IDs do not match the A7 dense ID layout")
    if graph.host_ids != list(range(HOST_COUNT)):
        raise ValueError("case DEVICE IDs do not match the A7 NPU ID layout")
    if graph.node_ids != list(range(L1_START, TOTAL_NODE_COUNT)):
        raise ValueError("case SWITCH IDs do not match the A7 L1/L2 ID layout")

    expected_simple_edges = HOST_COUNT * PLANE_COUNT + POD_COUNT * PLANE_COUNT * L2_PER_PLANE
    expected_physical_links = HOST_COUNT * PLANE_COUNT + (
        POD_COUNT * PLANE_COUNT * L2_PER_PLANE * PARALLEL_LINKS_PER_L1_L2
    )
    if graph.number_of_edges() != expected_simple_edges:
        raise ValueError(
            f"expected {expected_simple_edges} logical edges, got {graph.number_of_edges()}"
        )
    if len(graph.link_infos) != expected_physical_links:
        raise ValueError(
            f"expected {expected_physical_links} physical links, got {len(graph.link_infos)}"
        )

    link_kinds = Counter((bandwidth, delay) for _, _, _, _, bandwidth, delay in graph.link_infos)
    expected_link_kinds = {
        ("448Gbps", "10ns"): HOST_COUNT * PLANE_COUNT,
        ("448Gbps", "150ns"): (
            POD_COUNT * PLANE_COUNT * L2_PER_PLANE * PARALLEL_LINKS_PER_L1_L2
        ),
    }
    if link_kinds != expected_link_kinds:
        raise ValueError(f"link bandwidth/delay counts do not match A7: {link_kinds}")

    for node_id in range(HOST_COUNT):
        if graph.port_list[node_id] != (0, PLANE_COUNT):
            raise ValueError(f"NPU {node_id} must expose exactly {PLANE_COUNT} ports")
        used = {
            port
            for neighbor in graph.neighbors(node_id)
            for port in graph.get_link_ports(node_id, neighbor)
        }
        if used != set(range(PLANE_COUNT)):
            raise ValueError(f"NPU {node_id} physical ports are not 0..27: {sorted(used)}")

    for pod in range(POD_COUNT):
        pod_hosts = range(pod * NPUS_PER_POD, (pod + 1) * NPUS_PER_POD)
        for plane in range(PLANE_COUNT):
            node_id = l1_id(pod, plane)
            if graph.port_list[node_id] != (1, SWITCH_PORT_COUNT):
                raise ValueError(f"L1 {node_id} must expose {SWITCH_PORT_COUNT} ports")

            down_ports = set()
            for host_id in pod_hosts:
                ports = graph.get_link_ports(node_id, host_id)
                if len(ports) != 1:
                    raise ValueError(f"L1 {node_id} must have one downlink to NPU {host_id}")
                down_ports.add(ports[0])

            up_ports = set()
            for switch_offset in range(L2_PER_PLANE):
                peer = l2_id(plane, switch_offset)
                ports = graph.get_link_ports(node_id, peer)
                if len(ports) != PARALLEL_LINKS_PER_L1_L2:
                    raise ValueError(
                        f"L1 {node_id} must have {PARALLEL_LINKS_PER_L1_L2} links to L2 {peer}"
                    )
                up_ports.update(ports)

            if down_ports != set(range(NPUS_PER_POD)):
                raise ValueError(f"L1 {node_id} downlink ports are not 0..71")
            if up_ports != set(range(NPUS_PER_POD, SWITCH_PORT_COUNT)):
                raise ValueError(f"L1 {node_id} uplink ports are not 72..143")

    for plane in range(PLANE_COUNT):
        expected_l1s = {l1_id(pod, plane) for pod in range(POD_COUNT)}
        for switch_offset in range(L2_PER_PLANE):
            node_id = l2_id(plane, switch_offset)
            if graph.port_list[node_id] != (1, SWITCH_PORT_COUNT):
                raise ValueError(f"L2 {node_id} must expose {SWITCH_PORT_COUNT} ports")
            if set(graph.neighbors(node_id)) != expected_l1s:
                raise ValueError(f"L2 {node_id} has an unexpected set of L1 neighbors")
            used = {
                port
                for neighbor in graph.neighbors(node_id)
                for port in graph.get_link_ports(node_id, neighbor)
            }
            expected_ports = set(range(POD_COUNT * PARALLEL_LINKS_PER_L1_L2))
            if used != expected_ports:
                raise ValueError(f"L2 {node_id} uses unexpected physical ports: {sorted(used)}")


def shortest_route_signatures(graph, destination: int):
    """Yield (current, dst_port, outports, metric) for one destination NPU.

    ``reachable_masks[node]`` records which destination ingress ports can be
    reached through a shortest path from ``node``.  This keeps the destination
    port dimension exact without enumerating individual equal-cost paths.
    """
    distances = nx.single_source_shortest_path_length(graph, destination)
    if len(distances) != TOTAL_NODE_COUNT:
        raise ValueError(f"destination {destination} cannot reach every node")

    reachable_masks = {destination: 0}
    for current, distance in sorted(distances.items(), key=lambda item: item[1]):
        if current == destination:
            continue
        mask = 0
        for next_hop in graph.neighbors(current):
            if distances.get(next_hop) != distance - 1:
                continue
            if next_hop == destination:
                for port in graph.get_link_ports(destination, current):
                    mask |= 1 << port
            else:
                mask |= reachable_masks[next_hop]
        if mask == 0:
            raise ValueError(
                f"node {current} has no shortest path carrying a destination port "
                f"towards {destination}"
            )
        reachable_masks[current] = mask

    routes = defaultdict(list)
    for current, distance in distances.items():
        if current == destination:
            continue
        for next_hop in graph.neighbors(current):
            if distances.get(next_hop) != distance - 1:
                continue
            if next_hop == destination:
                mask = sum(
                    1 << port for port in graph.get_link_ports(destination, current)
                )
            else:
                mask = reachable_masks[next_hop]
            for dst_port in iter_mask_bits(mask):
                routes[(current, dst_port)].extend(
                    graph.get_link_ports(current, next_hop)
                )

    for (current, dst_port), outports in sorted(routes.items()):
        normalized = tuple(sorted(set(outports)))
        if not normalized:
            raise ValueError(f"empty route candidate for {(current, destination, dst_port)}")
        yield current, dst_port, normalized, distance_for_route(distances, current)


def distance_for_route(distances, current: int) -> int:
    """Return the remaining-hop metric used by UB routing_table.csv."""
    return distances[current]


def _format_range(start: int, end: int) -> str:
    return str(start) if start == end else f"{start}..{end}"


def generate_routing_table(graph, route_path: Path) -> int:
    """Generate range-compressed shortest routes while streaming completed runs."""
    route_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = route_path.with_name(route_path.name + ".tmp")
    active = {}
    row_count = 0

    def emit(writer, signature, start: int, end: int):
        nonlocal row_count
        node_id, dst_port, outports, metric = signature
        writer.writerow(
            [
                node_id,
                _format_range(start, end),
                dst_port,
                " ".join(str(port) for port in outports),
                " ".join(str(metric) for _ in outports),
            ]
        )
        row_count += 1

    try:
        with temporary_path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow(ROUTE_HEADER)

            for destination in tqdm(
                range(HOST_COUNT),
                desc="Generating A7 shortest routes",
                unit="dst",
            ):
                for current, dst_port, outports, metric in shortest_route_signatures(
                    graph, destination
                ):
                    signature = (current, dst_port, outports, metric)
                    state = active.get(signature)
                    if state is not None and state[1] + 1 == destination:
                        state[1] = destination
                    else:
                        if state is not None:
                            emit(writer, signature, state[0], state[1])
                        active[signature] = [destination, destination]

            for signature, (start, end) in active.items():
                emit(writer, signature, start, end)

        temporary_path.replace(route_path)
    except Exception:
        if temporary_path.exists():
            temporary_path.unlink()
        raise

    return row_count


def _merge_intervals(intervals):
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _missing_intervals(expected_start, expected_end, covered):
    missing = []
    cursor = expected_start
    for start, end in _merge_intervals(covered):
        if end < cursor:
            continue
        if start > cursor:
            missing.append((cursor, min(expected_end, start - 1)))
        cursor = max(cursor, end + 1)
        if cursor > expected_end:
            break
    if cursor <= expected_end:
        missing.append((cursor, expected_end))
    return missing


def _sample_lookups(graph):
    samples = {
        (0, 0, 0),
        (0, 1, 0),
        (0, NPUS_PER_POD - 1, PLANE_COUNT - 1),
        (0, NPUS_PER_POD, 0),
        (0, HOST_COUNT - 1, PLANE_COUNT - 1),
        (71, 0, 5),
        (NPUS_PER_POD, 0, 0),
        (L1_START, 0, 0),
        (L1_START, 100, 0),
        (L1_START, NPUS_PER_POD, 1),
        (L2_START, 0, 0),
        (L2_START, NPUS_PER_POD, 0),
        (L2_START, HOST_COUNT - 1, 0),
        (TOTAL_NODE_COUNT - 1, 0, PLANE_COUNT - 1),
        (TOTAL_NODE_COUNT - 1, HOST_COUNT - 1, 0),
    }
    return sorted(samples)


def exact_sample_route(graph, current: int, destination: int, dst_port: int):
    if current == destination:
        return None
    try:
        paths = nx.all_shortest_paths(graph, current, destination)
        outports = set()
        metric = None
        for path in paths:
            if expected_destination_port(graph, destination, path[-2]) != dst_port:
                continue
            outports.update(graph.get_link_ports(current, path[1]))
            path_metric = len(path) - 1
            if metric is None:
                metric = path_metric
            elif metric != path_metric:
                raise ValueError("NetworkX returned shortest paths with different lengths")
        if metric is None:
            return None
        return tuple(sorted(outports)), metric
    except nx.NetworkXNoPath:
        return None


def validate_routing_table(graph, route_path: Path) -> dict:
    """Validate CSV semantics, full host coverage, physical ports, and samples."""
    if not route_path.exists():
        raise FileNotFoundError(route_path)

    validate_route_table_no_conflicts(str(route_path))
    used_ports = [set() for _ in range(TOTAL_NODE_COUNT)]
    for left, left_port, right, right_port, _bandwidth, _delay in graph.link_infos:
        used_ports[left].add(left_port)
        used_ports[right].add(right_port)

    coverage = [[] for _ in range(TOTAL_NODE_COUNT)]
    indexed_rows = defaultdict(list)
    parsed_rows = []
    represented_nodes = set()
    sample_keys = _sample_lookups(graph)
    sample_matches = defaultdict(list)
    row_count = 0

    with route_path.open(newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != ROUTE_HEADER:
            raise ValueError(f"unexpected routing header: {reader.fieldnames}")
        for row_num, row in enumerate(reader, start=2):
            row_count += 1
            node_start, node_end = parse_id_range(row["nodeId"])
            dst_start, dst_end = parse_id_range(row["dstNodeId"])
            port_start, port_end = parse_id_range(row["dstPortId"])
            if not (0 <= node_start <= node_end < TOTAL_NODE_COUNT):
                raise ValueError(f"row {row_num} has an invalid node range")
            if not (0 <= dst_start <= dst_end < HOST_COUNT):
                raise ValueError(f"row {row_num} has an invalid destination range")
            if not (0 <= port_start <= port_end < PLANE_COUNT):
                raise ValueError(f"row {row_num} has an invalid destination port range")

            outports = tuple(int(value) for value in row["outPorts"].split())
            metrics = tuple(int(value) for value in row["metrics"].split())
            if not outports or len(outports) != len(metrics):
                raise ValueError(f"row {row_num} has invalid outPorts/metrics fields")
            if tuple(sorted(set(outports))) != outports:
                raise ValueError(f"row {row_num} outPorts must be sorted and unique")
            if len(set(metrics)) != 1 or metrics[0] <= 0:
                raise ValueError(f"row {row_num} must contain one positive shortest metric")

            parsed_row = (node_start, node_end, dst_start, dst_end, port_start, port_end,
                          tuple(sorted(set(outports))), metrics[0])
            row_id = len(parsed_rows)
            parsed_rows.append(parsed_row)
            for node_id in range(node_start, node_end + 1):
                represented_nodes.add(node_id)
                coverage[node_id].append((dst_start, dst_end))
                for dst_port in range(port_start, port_end + 1):
                    indexed_rows[(node_id, dst_port)].append(
                        (dst_start, dst_end, parsed_row[6], parsed_row[7], row_id)
                    )
                invalid_ports = set(outports) - used_ports[node_id]
                if invalid_ports:
                    raise ValueError(
                        f"row {row_num} uses unconnected output ports {sorted(invalid_ports)} "
                        f"on node {node_id}"
                    )

            for key in sample_keys:
                current, destination, dst_port = key
                if (
                    node_start <= current <= node_end
                    and dst_start <= destination <= dst_end
                    and port_start <= dst_port <= port_end
                ):
                    sample_matches[key].append((outports, metrics[0]))

    expected_nodes = set(range(TOTAL_NODE_COUNT))
    if represented_nodes != expected_nodes:
        missing = sorted(expected_nodes - represented_nodes)
        raise ValueError(f"routing table does not represent nodes, examples: {missing[:10]}")

    for node_id in range(TOTAL_NODE_COUNT):
        if node_id < HOST_COUNT:
            expected = _missing_intervals(0, node_id - 1, coverage[node_id]) if node_id else []
            expected += _missing_intervals(node_id + 1, HOST_COUNT - 1, coverage[node_id])
        else:
            expected = _missing_intervals(0, HOST_COUNT - 1, coverage[node_id])
        if expected:
            raise ValueError(f"node {node_id} has uncovered destination ranges: {expected[:5]}")

    for key in sample_keys:
        actual_matches = sample_matches.get(key, [])
        expected = exact_sample_route(graph, *key)
        if expected is None:
            if actual_matches:
                raise ValueError(f"sample lookup {key} should have no shortest route")
            continue
        if len(actual_matches) != 1:
            raise ValueError(
                f"sample lookup {key} matched {len(actual_matches)} compressed rows"
            )
        actual = actual_matches[0]
        if actual != expected:
            raise ValueError(f"sample lookup {key}: actual {actual}, expected {expected}")

    # Recompute every reachable lookup from the shortest-path DAG and compare it
    # with the compressed CSV. This validates route content, not just coverage.
    matched_rows = [False] * len(parsed_rows)
    lookup_count = 0
    for destination in tqdm(
        range(HOST_COUNT),
        desc="Validating A7 route semantics",
        unit="dst",
    ):
        for current, dst_port, outports, metric in shortest_route_signatures(
            graph, destination
        ):
            lookup_count += 1
            matches = [
                item
                for item in indexed_rows.get((current, dst_port), ())
                if item[0] <= destination <= item[1]
            ]
            if len(matches) != 1:
                raise ValueError(
                    f"lookup {(current, destination, dst_port)} matches {len(matches)} CSV rows"
                )
            _start, _end, actual_outports, actual_metric, row_id = matches[0]
            if actual_outports != outports or actual_metric != metric:
                raise ValueError(
                    f"lookup {(current, destination, dst_port)}: "
                    f"actual {(actual_outports, actual_metric)}, "
                    f"expected {(outports, metric)}"
                )
            matched_rows[row_id] = True

    extra_rows = [index + 2 for index, matched in enumerate(matched_rows) if not matched]
    if extra_rows:
        raise ValueError(
            "routing table contains rows that do not correspond to a shortest-path lookup; "
            f"examples: {extra_rows[:10]}"
        )

    if not check_route_table_connectivity(str(route_path)):
        raise ValueError("repository route connectivity check failed")

    return {
        "rows": row_count,
        "represented_nodes": len(represented_nodes),
        "sample_lookups": len(sample_keys),
        "validated_lookups": lookup_count,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case-dir",
        type=Path,
        default=CASE_DIR,
        help="case directory containing node.csv and topology.csv",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="only validate an existing routing_table.csv",
    )
    args = parser.parse_args()

    case_dir = args.case_dir.resolve()
    graph = load_case_topology(case_dir)
    validate_a7_topology(graph)
    route_path = case_dir / "routing_table.csv"

    if not args.validate_only:
        rows = generate_routing_table(graph, route_path)
        print(f"Generated {rows} compressed routing rows: {route_path}")

    summary = validate_routing_table(graph, route_path)
    print(
        "Routing validation passed: "
        f"rows={summary['rows']}, nodes={summary['represented_nodes']}, "
        f"samples={summary['sample_lookups']}, lookups={summary['validated_lookups']}"
    )


if __name__ == "__main__":
    main()
