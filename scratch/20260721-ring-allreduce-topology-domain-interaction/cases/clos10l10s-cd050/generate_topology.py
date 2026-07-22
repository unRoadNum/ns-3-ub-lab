import csv
import sys
from pathlib import Path


def find_repo_root():
    start = Path(__file__).resolve().parent
    for candidate in (start, *start.parents):
        if (candidate / "scratch/ns-3-ub-tools/net_sim_builder.py").is_file():
            return candidate
    raise RuntimeError("cannot locate ns-3-ub repo root")


REPO_ROOT = find_repo_root()
sys.path.insert(0, str(REPO_ROOT / "scratch/ns-3-ub-tools"))

import net_sim_builder as netsim
import networkx as nx



def write_config(graph):
    graph.write_config(include_transport=False)
    node_path = Path(graph.output_dir) / "node.csv"
    with node_path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        fieldnames = reader.fieldnames or []
        rows = list(reader)
    legacy = ["nodeId", "nodeType", "portNum", "forwardDelay"]
    current = legacy + ["allocationDelay"]
    if fieldnames == legacy:
        for row in rows:
            row["allocationDelay"] = ""
        with node_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=current, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    elif fieldnames != current:
        raise ValueError(f"unsupported node.csv schema: {fieldnames}")

def all_shortest_paths(graph, source, target):
    try:
        return nx.all_shortest_paths(graph, source, target)
    except nx.NetworkXNoPath:
        return []


if __name__ == "__main__":
    graph = netsim.NetworkSimulationGraph()
    graph.output_dir = str(Path(__file__).parent) + "/"
    host_num = 100
    leaf_sw_num = 10
    spine_sw_num = 10
    hosts_per_leaf = host_num // leaf_sw_num
    for host_id in range(host_num):
        graph.add_netisim_host(host_id, forward_delay="1ns")
    for leaf_index in range(leaf_sw_num):
        graph.add_netisim_node(host_num + leaf_index, forward_delay="1ns")
    for spine_index in range(spine_sw_num):
        graph.add_netisim_node(
            host_num + leaf_sw_num + spine_index,
            forward_delay="1ns",
        )
    for host_id in range(host_num):
        leaf_id = host_num + host_id // hosts_per_leaf
        graph.add_netisim_edge(
            host_id,
            leaf_id,
            bandwidth="400Gbps",
            delay="10ns",
        )
    for leaf_index in range(leaf_sw_num):
        for spine_index in range(spine_sw_num):
            graph.add_netisim_edge(
                host_num + leaf_index,
                host_num + leaf_sw_num + spine_index,
                bandwidth="400Gbps",
                delay="10ns",
            )
    graph.build_graph_config()
    graph.gen_compressed_route_table(
        path_finding_algo=all_shortest_paths,
        multiple_workers=4,
    )
    write_config(graph)
