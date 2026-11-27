#!/usr/bin/env python3
"""Generate Ascend 950 topology CSVs using the repository's UB graph writer.

Each compute node contains 16 NPUs, split into two independent 8-NPU meshes.
For 32, 64, 96 or 128 NPUs, all NPUs connect to the same eight L1 switches.
For 512 NPUs, each of four 128-NPU pods has eight L1 switches. Every L1
connects to all 128 L2 switches. IDs run consecutively through NPUs, L1
switches and L2 switches, in that order.

The default link rate assumes 112 GB/s bidirectional aggregate per link,
equivalent to 56 GB/s or 448 Gbps in each direction. All link types use this
rate. From the A5 comparison case, NPU-to-L1 links use 500 ns, L1-to-L2
links use 5000 ns, node allocation uses 0 ns and node forwarding uses 500 ns.
The direct 8P Mesh link delay is a provisional 10 ns.

Example:
    python3 generate_topology.py --npu-count 512

Outputs are node.csv, topology.csv and routing_table.csv. Shortest paths use
direct links within each mesh, one L1 within a pod and L1-L2-L1 across pods.
Traffic and network parameters are supplied separately when running a case.
"""

import argparse
from collections import defaultdict
import csv
from itertools import combinations
import math
from pathlib import Path
import sys


SCRIPT_DIR = Path(__file__).resolve().parent
TOOLS_DIR = SCRIPT_DIR.parent / "ns-3-ub-tools"
SUPPORTED_NPU_COUNTS = (32, 64, 96, 128, 512)
NPUS_PER_POD = 128
L1_SWITCHES_PER_POD = 8
L2_SWITCH_COUNT = 128
sys.path.insert(0, str(TOOLS_DIR))

from net_sim_builder import NetworkSimulationGraph, check_route_table_connectivity
from route_split import build_shortest_route_lookups_for_destination


def build_topology(npu_count=32, bandwidth_gbps=448, mesh_delay_ns=10,
                   uplink_delay_ns=500, allocation_delay_ns=0, forward_delay_ns=500,
                   *, l2_delay_ns=5000):
    """Return the graph without creating files; rates are per direction."""
    if type(npu_count) is not int or npu_count not in SUPPORTED_NPU_COUNTS:
        raise ValueError(f"npu_count must be one of {SUPPORTED_NPU_COUNTS}")
    if not math.isfinite(bandwidth_gbps) or bandwidth_gbps <= 0:
        raise ValueError("bandwidth_gbps must be finite and positive")
    for name, value in (
        ("mesh_delay_ns", mesh_delay_ns),
        ("uplink_delay_ns", uplink_delay_ns),
        ("l2_delay_ns", l2_delay_ns),
        ("allocation_delay_ns", allocation_delay_ns),
        ("forward_delay_ns", forward_delay_ns),
    ):
        if not math.isfinite(value) or value < 0:
            raise ValueError(f"{name} must be finite and nonnegative")

    graph = NetworkSimulationGraph()
    node_delays = {
        "allocation_delay": f"{allocation_delay_ns:g}ns",
        "forward_delay": f"{forward_delay_ns:g}ns",
    }
    for npu_id in range(npu_count):
        graph.add_netisim_host(npu_id, **node_delays)
    pod_starts = range(0, npu_count, NPUS_PER_POD)
    l1_switches = range(npu_count, npu_count + len(pod_starts) * L1_SWITCHES_PER_POD)
    l2_count = L2_SWITCH_COUNT if len(pod_starts) > 1 else 0
    l2_switches = range(l1_switches.stop, l1_switches.stop + l2_count)
    for switch_id in range(l1_switches.start, l2_switches.stop):
        graph.add_netisim_node(switch_id, **node_delays)

    bandwidth = f"{bandwidth_gbps:g}Gbps"
    for mesh_start in range(0, npu_count, 8):
        for source, destination in combinations(range(mesh_start, mesh_start + 8), 2):
            graph.add_netisim_edge(source, destination, bandwidth=bandwidth,
                                   delay=f"{mesh_delay_ns:g}ns", edge_count=1)
    for pod_index, pod_start in enumerate(pod_starts):
        pod_l1_start = l1_switches.start + pod_index * L1_SWITCHES_PER_POD
        for npu_id in range(pod_start, min(pod_start + NPUS_PER_POD, npu_count)):
            for switch_id in range(pod_l1_start, pod_l1_start + L1_SWITCHES_PER_POD):
                graph.add_netisim_edge(npu_id, switch_id, bandwidth=bandwidth,
                                       delay=f"{uplink_delay_ns:g}ns", edge_count=1)
    for l1_switch in l1_switches:
        for l2_switch in l2_switches:
            graph.add_netisim_edge(l1_switch, l2_switch, bandwidth=bandwidth,
                                   delay=f"{l2_delay_ns:g}ns", edge_count=1)
    return graph


def write_shortest_routes(graph, output_dir):
    """Compress shortest next hops by source and destination ranges."""
    destination_ranges = defaultdict(list)
    for destination in graph.host_ids:
        # The destination DAG retains every eligible next hop without expanding
        # all combinations of L1, L2 and destination L1 into end-to-end paths.
        lookups = build_shortest_route_lookups_for_destination(graph, destination)
        for source, _, dest_port, out_ports, metrics in graph.compressed_route_rows(lookups):
            ranges = destination_ranges[source, dest_port, out_ports, metrics]
            if ranges and ranges[-1][1] + 1 == destination:
                ranges[-1] = (ranges[-1][0], destination)
            else:
                ranges.append((destination, destination))

    output_dir.mkdir(parents=True, exist_ok=True)
    route_path = output_dir / "routing_table.csv"
    with route_path.open("w", encoding="utf-8", newline="") as route_file:
        writer = csv.writer(route_file, lineterminator="\n")
        writer.writerow(("nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"))
        for (source, dest_port, out_ports, metrics), ranges in destination_ranges.items():
            for first, last in ranges:
                dest_nodes = str(first) if first == last else f"{first}..{last}"
                writer.writerow((source, dest_nodes, dest_port, out_ports, metrics))
    if not check_route_table_connectivity(route_path):
        raise ValueError(f"incomplete shortest-path routing table: {route_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--npu-count", type=int, choices=SUPPORTED_NPU_COUNTS, default=32)
    parser.add_argument("--output-dir", type=Path,
                        help="Default: <script directory>/<N>npu")
    parser.add_argument("--bandwidth-gbps", type=float, default=448,
                        help="Per-direction rate for all link types; default 448 Gbps "
                             "corresponds to 112 GB/s bidirectional aggregate")
    parser.add_argument("--mesh-delay-ns", type=float, default=10)
    parser.add_argument("--uplink-delay-ns", type=float, default=500)
    parser.add_argument("--l2-delay-ns", type=float, default=5000,
                        help="L1-to-L2 link delay in ns (512 NPU topology)")
    parser.add_argument("--allocation-delay-ns", type=float, default=0)
    parser.add_argument("--forward-delay-ns", type=float, default=500)
    args = parser.parse_args()
    try:
        graph = build_topology(args.npu_count, args.bandwidth_gbps, args.mesh_delay_ns,
                               args.uplink_delay_ns, args.allocation_delay_ns,
                               args.forward_delay_ns, l2_delay_ns=args.l2_delay_ns)
    except ValueError as error:
        parser.error(str(error))

    output_dir = (args.output_dir or SCRIPT_DIR / f"{args.npu_count}npu").expanduser().resolve()
    graph.output_dir = str(output_dir)
    graph.build_graph_config()
    if args.npu_count > NPUS_PER_POD:
        write_shortest_routes(graph, output_dir)
    else:
        graph.gen_compressed_route_table(multiple_workers=1)
    graph.write_config(include_transport=False)
    print(f"NPUs={args.npu_count}, compute_nodes={args.npu_count // 16}, "
          f"meshes={args.npu_count // 8}, switches={graph.get_node_num()}, "
          f"links={graph.number_of_edges()}")
    print(f"Per-direction bandwidth={args.bandwidth_gbps:g} Gbps; "
          f"bidirectional aggregate={args.bandwidth_gbps / 4:g} GB/s")


if __name__ == "__main__":
    main()
