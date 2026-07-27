from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "scratch" / "ns-3-ub-tools"))

import net_sim_builder as netsim


HOSTS_PER_ROUTER = 2
ROUTERS_PER_GROUP = 3
GLOBAL_LINKS_PER_ROUTER = 1
GROUP_NUM = 4
HOST_NUM = HOSTS_PER_ROUTER * ROUTERS_PER_GROUP * GROUP_NUM
BANDWIDTH = "400Gbps"
LINK_DELAY = "10ns"
FORWARD_DELAY = "1ns"


def validate_parameters():
    values = (
        HOSTS_PER_ROUTER,
        ROUTERS_PER_GROUP,
        GLOBAL_LINKS_PER_ROUTER,
        GROUP_NUM,
    )
    if any(type(value) is not int or value <= 0 for value in values):
        raise ValueError("Dragonfly p, a, h, and g must be positive integers")
    expected_groups = ROUTERS_PER_GROUP * GLOBAL_LINKS_PER_ROUTER + 1
    if GROUP_NUM != expected_groups:
        raise ValueError(
            "canonical Dragonfly requires g == a * h + 1 "
            f"(expected {expected_groups}, got {GROUP_NUM})"
        )


def router_id(group_id, router_index):
    return HOST_NUM + group_id * ROUTERS_PER_GROUP + router_index


def peer_slot(group_id, peer_group_id):
    if group_id == peer_group_id:
        raise ValueError("global links must connect different groups")
    return peer_group_id if peer_group_id < group_id else peer_group_id - 1


def dragonfly_minimal_paths(graph, source, target):
    if not 0 <= source < HOST_NUM or not 0 <= target < HOST_NUM:
        raise ValueError("Dragonfly route endpoints must be host IDs")
    if source == target:
        return [[source]]

    source_router = HOST_NUM + source // HOSTS_PER_ROUTER
    target_router = HOST_NUM + target // HOSTS_PER_ROUTER
    source_group = (source_router - HOST_NUM) // ROUTERS_PER_GROUP
    target_group = (target_router - HOST_NUM) // ROUTERS_PER_GROUP

    path = [source, source_router]
    if source_group == target_group:
        if source_router != target_router:
            path.append(target_router)
    else:
        source_gateway = router_id(
            source_group,
            peer_slot(source_group, target_group) // GLOBAL_LINKS_PER_ROUTER,
        )
        target_gateway = router_id(
            target_group,
            peer_slot(target_group, source_group) // GLOBAL_LINKS_PER_ROUTER,
        )
        if source_router != source_gateway:
            path.append(source_gateway)
        path.append(target_gateway)
        if target_gateway != target_router:
            path.append(target_router)
    path.append(target)

    if len(path) != len(set(path)):
        raise ValueError(f"Dragonfly MIN path contains a loop: {path}")
    missing_edges = [
        (left, right)
        for left, right in zip(path, path[1:])
        if not graph.has_edge(left, right)
    ]
    if missing_edges:
        raise ValueError(f"Dragonfly MIN path uses missing edges: {missing_edges}")

    global_hops = 0
    for left, right in zip(path, path[1:]):
        if left < HOST_NUM or right < HOST_NUM:
            continue
        left_group = (left - HOST_NUM) // ROUTERS_PER_GROUP
        right_group = (right - HOST_NUM) // ROUTERS_PER_GROUP
        global_hops += left_group != right_group
    expected_global_hops = int(source_group != target_group)
    if global_hops != expected_global_hops:
        raise ValueError(
            "Dragonfly MIN must use zero global links within a group and exactly "
            f"one across groups: {path}"
        )
    return [path]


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
    validate_parameters()
    graph = netsim.NetworkSimulationGraph()
    graph.output_dir = str(Path(__file__).resolve().parent) + "/"

    for host_id in range(HOST_NUM):
        graph.add_netisim_host(host_id, forward_delay=FORWARD_DELAY)

    for group_id in range(GROUP_NUM):
        for router_index in range(ROUTERS_PER_GROUP):
            graph.add_netisim_node(
                router_id(group_id, router_index),
                forward_delay=FORWARD_DELAY,
            )

    for host_id in range(HOST_NUM):
        graph.add_netisim_edge(
            host_id,
            HOST_NUM + host_id // HOSTS_PER_ROUTER,
            bandwidth=BANDWIDTH,
            delay=LINK_DELAY,
        )

    for group_id in range(GROUP_NUM):
        for left_index in range(ROUTERS_PER_GROUP):
            for right_index in range(left_index + 1, ROUTERS_PER_GROUP):
                graph.add_netisim_edge(
                    router_id(group_id, left_index),
                    router_id(group_id, right_index),
                    bandwidth=BANDWIDTH,
                    delay=LINK_DELAY,
                )

    for source_group in range(GROUP_NUM):
        for target_group in range(source_group + 1, GROUP_NUM):
            source_router = router_id(
                source_group,
                peer_slot(source_group, target_group) // GLOBAL_LINKS_PER_ROUTER,
            )
            target_router = router_id(
                target_group,
                peer_slot(target_group, source_group) // GLOBAL_LINKS_PER_ROUTER,
            )
            graph.add_netisim_edge(
                source_router,
                target_router,
                bandwidth=BANDWIDTH,
                delay=LINK_DELAY,
            )

    graph.build_graph_config()
    graph.gen_compressed_route_table(
        path_finding_algo=dragonfly_minimal_paths,
        multiple_workers=4,
    )
    write_config(graph)
