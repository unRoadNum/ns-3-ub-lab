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
    row_num = 10
    col_num = 10
    host_num = row_num * col_num
    for host_id in range(host_num):
        graph.add_netisim_host(host_id, forward_delay="1ns")
    for row in range(row_num):
        hosts = [row * col_num + col for col in range(col_num)]
        for left in range(col_num):
            for right in range(left + 1, col_num):
                graph.add_netisim_edge(
                    hosts[left],
                    hosts[right],
                    bandwidth="400Gbps",
                    delay="10ns",
                )
    for col in range(col_num):
        hosts = [row * col_num + col for row in range(row_num)]
        for top in range(row_num):
            for bottom in range(top + 1, row_num):
                graph.add_netisim_edge(
                    hosts[top],
                    hosts[bottom],
                    bandwidth="400Gbps",
                    delay="10ns",
                )
    graph.build_graph_config()
    graph.gen_compressed_route_table(
        path_finding_algo=all_shortest_paths,
        multiple_workers=4,
    )
    write_config(graph)
