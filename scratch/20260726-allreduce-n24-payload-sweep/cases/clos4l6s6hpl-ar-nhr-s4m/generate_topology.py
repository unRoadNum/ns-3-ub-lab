from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "scratch" / "ns-3-ub-tools"))

import net_sim_builder as netsim

import networkx as nx


HOST_NUM = 24
LEAF_NUM = 4
SPINE_NUM = 6
HOSTS_PER_LEAF = 6
BANDWIDTH = "400Gbps"
LINK_DELAY = "10ns"
FORWARD_DELAY = "1ns"


def all_shortest_paths(graph, source, target):
    try:
        return nx.all_shortest_paths(graph, source, target)
    except nx.NetworkXNoPath:
        return []


def write_config(graph):
    graph.write_config(include_transport=False)
    node_path = Path(graph.output_dir) / "node.csv"
    lines = node_path.read_text(encoding="utf-8").splitlines()
    legacy_header = "nodeId,nodeType,portNum,forwardDelay"
    current_header = f"{legacy_header},allocationDelay"
    if not lines:
        raise ValueError(f"empty node.csv: {node_path}")
    if lines[0] == legacy_header:
        lines = [current_header, *(f"{line}," for line in lines[1:])]
        node_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    elif lines[0] != current_header:
        raise ValueError(f"unsupported node.csv schema: {lines[0]}")


if __name__ == "__main__":
    graph = netsim.NetworkSimulationGraph()
    graph.output_dir = str(Path(__file__).resolve().parent) + "/"

    for host_id in range(HOST_NUM):
        graph.add_netisim_host(host_id, forward_delay=FORWARD_DELAY)

    for leaf_index in range(LEAF_NUM):
        graph.add_netisim_node(HOST_NUM + leaf_index, forward_delay=FORWARD_DELAY)

    for spine_index in range(SPINE_NUM):
        graph.add_netisim_node(
            HOST_NUM + LEAF_NUM + spine_index,
            forward_delay=FORWARD_DELAY,
        )

    for host_id in range(HOST_NUM):
        leaf_id = HOST_NUM + host_id // HOSTS_PER_LEAF
        graph.add_netisim_edge(
            host_id,
            leaf_id,
            bandwidth=BANDWIDTH,
            delay=LINK_DELAY,
        )

    for leaf_index in range(LEAF_NUM):
        leaf_id = HOST_NUM + leaf_index
        for spine_index in range(SPINE_NUM):
            spine_id = HOST_NUM + LEAF_NUM + spine_index
            graph.add_netisim_edge(
                leaf_id,
                spine_id,
                bandwidth=BANDWIDTH,
                delay=LINK_DELAY,
            )

    graph.build_graph_config()
    graph.gen_compressed_route_table(
        path_finding_algo=all_shortest_paths,
        multiple_workers=4,
    )
    write_config(graph)
