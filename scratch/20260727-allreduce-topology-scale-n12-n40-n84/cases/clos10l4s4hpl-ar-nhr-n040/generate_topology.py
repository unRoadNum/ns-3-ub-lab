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

HOST_NUM = 40
LEAF_SW_NUM = 10
SPINE_SW_NUM = 4
HOSTS_PER_LEAF = 4


if __name__ == "__main__":
    if HOST_NUM % LEAF_SW_NUM != 0:
        raise ValueError("HOST_NUM must be divisible by LEAF_SW_NUM")
    if HOST_NUM // LEAF_SW_NUM != SPINE_SW_NUM:
        raise ValueError("SPINE_SW_NUM must equal HOST_NUM // LEAF_SW_NUM")
    if HOST_NUM // LEAF_SW_NUM != HOSTS_PER_LEAF:
        raise ValueError("HOSTS_PER_LEAF mismatch")

    graph = netsim.NetworkSimulationGraph()
    graph.output_dir = str(Path(__file__).resolve().parent) + "/"

    for host_id in range(HOST_NUM):
        graph.add_netisim_host(host_id, forward_delay=FORWARD_DELAY)

    for leaf_index in range(LEAF_SW_NUM):
        graph.add_netisim_node(HOST_NUM + leaf_index, forward_delay=FORWARD_DELAY)

    for spine_index in range(SPINE_SW_NUM):
        graph.add_netisim_node(
            HOST_NUM + LEAF_SW_NUM + spine_index,
            forward_delay=FORWARD_DELAY,
        )

    for host_id in range(HOST_NUM):
        leaf_id = HOST_NUM + host_id // HOSTS_PER_LEAF
        graph.add_netisim_edge(host_id, leaf_id, bandwidth=BANDWIDTH, delay=LINK_DELAY)

    for leaf_index in range(LEAF_SW_NUM):
        leaf_id = HOST_NUM + leaf_index
        for spine_index in range(SPINE_SW_NUM):
            spine_id = HOST_NUM + LEAF_SW_NUM + spine_index
            graph.add_netisim_edge(
                leaf_id,
                spine_id,
                bandwidth=BANDWIDTH,
                delay=LINK_DELAY,
            )

    graph.build_graph_config()
    graph.gen_2layer_clos_compressed_route_table(HOST_NUM, LEAF_SW_NUM)
    write_case_config(graph)
