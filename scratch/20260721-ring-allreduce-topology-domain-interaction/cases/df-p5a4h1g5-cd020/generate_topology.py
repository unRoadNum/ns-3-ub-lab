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

METADATA_KEY = "openusim_dragonfly"


def router_id(host_num, routers_per_group, group_id, router_index):
    return host_num + group_id * routers_per_group + router_index


def peer_slot(group_id, peer_group_id):
    if group_id == peer_group_id:
        raise ValueError("global link endpoints must be in different groups")
    return peer_group_id if peer_group_id < group_id else peer_group_id - 1


def dragonfly_minimal_paths(graph, source, target):
    metadata = graph.graph[METADATA_KEY]
    p = metadata["hosts_per_router"]
    a = metadata["routers_per_group"]
    h = metadata["global_links_per_router"]
    host_num = metadata["host_num"]
    if source == target:
        return [[source]]
    source_router = host_num + source // p
    target_router = host_num + target // p
    source_group = (source_router - host_num) // a
    target_group = (target_router - host_num) // a
    path = [source, source_router]
    if source_group == target_group:
        if source_router != target_router:
            path.append(target_router)
    else:
        source_gateway = router_id(
            host_num,
            a,
            source_group,
            peer_slot(source_group, target_group) // h,
        )
        target_gateway = router_id(
            host_num,
            a,
            target_group,
            peer_slot(target_group, source_group) // h,
        )
        if source_router != source_gateway:
            path.append(source_gateway)
        path.append(target_gateway)
        if target_gateway != target_router:
            path.append(target_router)
    path.append(target)
    if len(path) != len(set(path)):
        raise ValueError(f"Dragonfly MIN path contains a loop: {path}")
    missing = [
        (left, right)
        for left, right in zip(path, path[1:])
        if not graph.has_edge(left, right)
    ]
    if missing:
        raise ValueError(f"Dragonfly MIN path uses missing links: {missing}")
    return [path]


if __name__ == "__main__":
    p = 5
    a = 4
    h = 1
    g = 5
    if g != a * h + 1:
        raise ValueError("canonical Dragonfly requires g == a*h + 1")
    host_num = p * a * g
    graph = netsim.NetworkSimulationGraph()
    graph.graph[METADATA_KEY] = {
        "hosts_per_router": p,
        "routers_per_group": a,
        "global_links_per_router": h,
        "group_num": g,
        "host_num": host_num,
    }
    graph.output_dir = str(Path(__file__).parent) + "/"
    for host_id in range(host_num):
        graph.add_netisim_host(host_id, forward_delay="1ns")
    for router_offset in range(a * g):
        graph.add_netisim_node(host_num + router_offset, forward_delay="1ns")
    for host_id in range(host_num):
        graph.add_netisim_edge(
            host_id,
            host_num + host_id // p,
            bandwidth="400Gbps",
            delay="10ns",
        )
    for group_id in range(g):
        for left in range(a):
            for right in range(left + 1, a):
                graph.add_netisim_edge(
                    router_id(host_num, a, group_id, left),
                    router_id(host_num, a, group_id, right),
                    bandwidth="400Gbps",
                    delay="10ns",
                )
    for source_group in range(g):
        for target_group in range(source_group + 1, g):
            source_index = peer_slot(source_group, target_group) // h
            target_index = peer_slot(target_group, source_group) // h
            graph.add_netisim_edge(
                router_id(host_num, a, source_group, source_index),
                router_id(host_num, a, target_group, target_index),
                bandwidth="400Gbps",
                delay="10ns",
            )
    graph.build_graph_config()
    graph.gen_compressed_route_table(
        path_finding_algo=dragonfly_minimal_paths,
        multiple_workers=4,
    )
    write_config(graph)
