import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scratch/ns-3-ub-tools"))

import net_sim_builder as netsim


DRAGONFLY_METADATA_KEY = "openusim_dragonfly"


def validate_dragonfly_parameters(
    hosts_per_router,
    routers_per_group,
    global_links_per_router,
    group_num,
):
    values = {
        "hosts_per_router": hosts_per_router,
        "routers_per_group": routers_per_group,
        "global_links_per_router": global_links_per_router,
        "group_num": group_num,
    }
    for name, value in values.items():
        if type(value) is not int or value <= 0:
            raise ValueError(f"{name} must be a positive integer")

    expected_group_num = routers_per_group * global_links_per_router + 1
    if group_num != expected_group_num:
        raise ValueError(
            "canonical-pairwise Dragonfly requires "
            "group_num == routers_per_group * global_links_per_router + 1 "
            f"(expected {expected_group_num}, got {group_num})"
        )


def dragonfly_router_id(host_num, routers_per_group, group_id, router_index):
    return host_num + group_id * routers_per_group + router_index


def dragonfly_peer_slot(group_id, peer_group_id):
    if group_id == peer_group_id:
        raise ValueError("a Dragonfly global link must connect different groups")
    return peer_group_id if peer_group_id < group_id else peer_group_id - 1


def dragonfly_minimal_paths(graph, source, target):
    metadata = graph.graph.get(DRAGONFLY_METADATA_KEY)
    if not isinstance(metadata, dict):
        raise ValueError("Dragonfly routing metadata is missing")

    hosts_per_router = metadata["hosts_per_router"]
    routers_per_group = metadata["routers_per_group"]
    global_links_per_router = metadata["global_links_per_router"]
    group_num = metadata["group_num"]
    host_num = metadata["host_num"]

    for name, node_id in (("source", source), ("target", target)):
        if type(node_id) is not int or not 0 <= node_id < host_num:
            raise ValueError(f"Dragonfly {name} must be a host ID in 0..{host_num - 1}")
    if source == target:
        return [[source]]

    source_router = host_num + source // hosts_per_router
    target_router = host_num + target // hosts_per_router
    source_group = (source_router - host_num) // routers_per_group
    target_group = (target_router - host_num) // routers_per_group

    path = [source, source_router]
    if source_group == target_group:
        if source_router != target_router:
            path.append(target_router)
    else:
        source_gateway = dragonfly_router_id(
            host_num,
            routers_per_group,
            source_group,
            dragonfly_peer_slot(source_group, target_group) // global_links_per_router,
        )
        target_gateway = dragonfly_router_id(
            host_num,
            routers_per_group,
            target_group,
            dragonfly_peer_slot(target_group, source_group) // global_links_per_router,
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

    router_limit = host_num + routers_per_group * group_num
    global_hop_count = 0
    for left, right in zip(path, path[1:]):
        if left < host_num or right < host_num:
            continue
        if not (left < router_limit and right < router_limit):
            raise ValueError(f"Dragonfly MIN path contains an unknown router: {path}")
        left_group = (left - host_num) // routers_per_group
        right_group = (right - host_num) // routers_per_group
        global_hop_count += left_group != right_group

    expected_global_hops = int(source_group != target_group)
    if global_hop_count != expected_global_hops:
        raise ValueError(
            "Dragonfly MIN path must use zero global links within a group and exactly "
            f"one across groups: {path}"
        )
    return [path]


def build_dragonfly_graph(
    hosts_per_router,
    routers_per_group,
    global_links_per_router,
    group_num,
    host_link_bandwidth="400Gbps",
    host_link_delay="10ns",
    local_link_bandwidth="400Gbps",
    local_link_delay="10ns",
    global_link_bandwidth="400Gbps",
    global_link_delay="10ns",
):
    validate_dragonfly_parameters(
        hosts_per_router,
        routers_per_group,
        global_links_per_router,
        group_num,
    )

    host_num = hosts_per_router * routers_per_group * group_num
    graph = netsim.NetworkSimulationGraph()
    graph.graph[DRAGONFLY_METADATA_KEY] = {
        "hosts_per_router": hosts_per_router,
        "routers_per_group": routers_per_group,
        "global_links_per_router": global_links_per_router,
        "group_num": group_num,
        "host_num": host_num,
    }

    for host_id in range(host_num):
        graph.add_netisim_host(host_id, forward_delay="1ns")

    router_num = routers_per_group * group_num
    for router_offset in range(router_num):
        graph.add_netisim_node(host_num + router_offset, forward_delay="1ns")

    for host_id in range(host_num):
        router_id = host_num + host_id // hosts_per_router
        graph.add_netisim_edge(
            host_id,
            router_id,
            bandwidth=host_link_bandwidth,
            delay=host_link_delay,
        )

    for group_id in range(group_num):
        for left_index in range(routers_per_group):
            for right_index in range(left_index + 1, routers_per_group):
                left_router = dragonfly_router_id(
                    host_num, routers_per_group, group_id, left_index
                )
                right_router = dragonfly_router_id(
                    host_num, routers_per_group, group_id, right_index
                )
                graph.add_netisim_edge(
                    left_router,
                    right_router,
                    bandwidth=local_link_bandwidth,
                    delay=local_link_delay,
                )

    for source_group in range(group_num):
        for dest_group in range(source_group + 1, group_num):
            source_router_index = (
                dragonfly_peer_slot(source_group, dest_group) // global_links_per_router
            )
            dest_router_index = (
                dragonfly_peer_slot(dest_group, source_group) // global_links_per_router
            )
            source_router = dragonfly_router_id(
                host_num, routers_per_group, source_group, source_router_index
            )
            dest_router = dragonfly_router_id(
                host_num, routers_per_group, dest_group, dest_router_index
            )
            graph.add_netisim_edge(
                source_router,
                dest_router,
                bandwidth=global_link_bandwidth,
                delay=global_link_delay,
            )

    return graph


if __name__ == "__main__":
    graph = build_dragonfly_graph(
        hosts_per_router=5,
        routers_per_group=4,
        global_links_per_router=1,
        group_num=5,
        host_link_bandwidth="400Gbps",
        host_link_delay="10ns",
        local_link_bandwidth="400Gbps",
        local_link_delay="10ns",
        global_link_bandwidth="400Gbps",
        global_link_delay="10ns",
    )
    graph.output_dir = str(Path(__file__).parent) + "/"
    graph.build_graph_config()
    graph.gen_compressed_route_table(
        path_finding_algo=dragonfly_minimal_paths,
        multiple_workers=4,
    )
    graph.write_config(include_transport=False)
