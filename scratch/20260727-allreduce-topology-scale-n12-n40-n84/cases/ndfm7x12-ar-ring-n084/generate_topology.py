from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "scratch" / "ns-3-ub-tools"))

import net_sim_builder as netsim

BANDWIDTH = "400Gbps"
LINK_DELAY = "10ns"
FORWARD_DELAY = "1ns"


def write_case_config(graph):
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

import networkx as nx

HOST_NUM = 84


def all_shortest_paths(graph, source, target):
    try:
        return nx.all_shortest_paths(graph, source, target)
    except nx.NetworkXNoPath:
        return []

ROW_NUM = 7
COL_NUM = 12


if __name__ == "__main__":
    if ROW_NUM * COL_NUM != HOST_NUM:
        raise ValueError("ROW_NUM * COL_NUM must equal HOST_NUM")

    graph = netsim.NetworkSimulationGraph()
    graph.output_dir = str(Path(__file__).resolve().parent) + "/"

    for host_id in range(HOST_NUM):
        graph.add_netisim_host(host_id, forward_delay=FORWARD_DELAY)

    for row in range(ROW_NUM):
        row_hosts = [row * COL_NUM + col for col in range(COL_NUM)]
        for left_index in range(COL_NUM):
            for right_index in range(left_index + 1, COL_NUM):
                graph.add_netisim_edge(
                    row_hosts[left_index],
                    row_hosts[right_index],
                    bandwidth=BANDWIDTH,
                    delay=LINK_DELAY,
                )

    for col in range(COL_NUM):
        col_hosts = [row * COL_NUM + col for row in range(ROW_NUM)]
        for top_index in range(ROW_NUM):
            for bottom_index in range(top_index + 1, ROW_NUM):
                graph.add_netisim_edge(
                    col_hosts[top_index],
                    col_hosts[bottom_index],
                    bandwidth=BANDWIDTH,
                    delay=LINK_DELAY,
                )

    graph.build_graph_config()
    graph.gen_compressed_route_table(
        path_finding_algo=all_shortest_paths,
        multiple_workers=4,
    )
    write_case_config(graph)
