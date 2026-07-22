import sys
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).parent.parent.parent / "scratch/ns-3-ub-tools"),
)

import net_sim_builder as netsim
import networkx as nx


def all_shortest_paths(graph, source, target):
    try:
        return nx.all_shortest_paths(graph, source, target)
    except nx.NetworkXNoPath:
        return []


if __name__ == "__main__":
    graph = netsim.NetworkSimulationGraph()
    graph.output_dir = str(Path(__file__).parent) + "/"

    host_num = 128
    leaf_sw_num = 8
    spine_sw_num = 16
    hosts_per_leaf = host_num // leaf_sw_num

    for host_id in range(host_num):
        graph.add_netisim_host(host_id, forward_delay="1ns")

    for leaf_idx in range(leaf_sw_num):
        graph.add_netisim_node(host_num + leaf_idx, forward_delay="1ns")

    for spine_idx in range(spine_sw_num):
        graph.add_netisim_node(
            host_num + leaf_sw_num + spine_idx,
            forward_delay="1ns",
        )

    for host_id in range(host_num):
        leaf_id = host_num + host_id // hosts_per_leaf
        graph.add_netisim_edge(
            host_id,
            leaf_id,
            bandwidth="400Gbps",
            delay="20ns",
        )

    for leaf_idx in range(leaf_sw_num):
        for spine_idx in range(spine_sw_num):
            leaf_id = host_num + leaf_idx
            spine_id = host_num + leaf_sw_num + spine_idx
            graph.add_netisim_edge(
                leaf_id,
                spine_id,
                bandwidth="400Gbps",
                delay="20ns",
            )

    graph.build_graph_config()
    graph.gen_compressed_route_table(
        path_finding_algo=all_shortest_paths,
        multiple_workers=4,
    )
    graph.write_config(include_transport=False)
