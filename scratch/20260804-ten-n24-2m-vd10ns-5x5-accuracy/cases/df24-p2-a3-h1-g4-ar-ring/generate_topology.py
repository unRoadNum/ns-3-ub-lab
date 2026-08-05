#!/usr/bin/env python3
from __future__ import annotations

import sys
from itertools import combinations
from pathlib import Path

import networkx as nx


REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO_ROOT / "scratch/ns-3-ub-tools"))

import net_sim_builder as netsim


HOST_NUM = 24
LINK_BANDWIDTH = "400Gbps"
LINK_DELAY = "10ns"


def all_shortest_paths(graph, source, target):
    try:
        return sorted(nx.all_shortest_paths(graph, source, target))
    except nx.NetworkXNoPath:
        return []


def add_host(graph, node_id):
    graph.add_netisim_host(
        node_id,
        allocation_delay="0ns",
        forward_delay="0ns",
        system_id=0,
    )


def add_switch(graph, node_id):
    graph.add_netisim_node(
        node_id,
        allocation_delay="0ns",
        forward_delay="0ns",
        system_id=0,
    )


def add_link(graph, left, right):
    graph.add_netisim_edge(
        left,
        right,
        bandwidth=LINK_BANDWIDTH,
        delay=LINK_DELAY,
        edge_count=1,
    )


def dragonfly_router_id(group_id, router_index):
    return HOST_NUM + group_id * 3 + router_index


def dragonfly_peer_slot(group_id, peer_group_id):
    if group_id == peer_group_id:
        raise ValueError("Dragonfly global links require distinct groups")
    return peer_group_id if peer_group_id < group_id else peer_group_id - 1


def dragonfly_minimal_paths(graph, source, target):
    if source == target:
        return [[source]]

    source_router = HOST_NUM + source // 2
    target_router = HOST_NUM + target // 2
    source_group = (source_router - HOST_NUM) // 3
    target_group = (target_router - HOST_NUM) // 3

    path = [source, source_router]
    if source_group == target_group:
        if source_router != target_router:
            path.append(target_router)
    else:
        source_gateway = dragonfly_router_id(
            source_group, dragonfly_peer_slot(source_group, target_group)
        )
        target_gateway = dragonfly_router_id(
            target_group, dragonfly_peer_slot(target_group, source_group)
        )
        if source_router != source_gateway:
            path.append(source_gateway)
        path.append(target_gateway)
        if target_gateway != target_router:
            path.append(target_router)
    path.append(target)

    if len(path) != len(set(path)):
        raise ValueError(f"Dragonfly MIN path contains a loop: {path}")
    if any(not graph.has_edge(left, right) for left, right in zip(path, path[1:])):
        raise ValueError(f"Dragonfly MIN path uses a missing edge: {path}")
    return [path]


def build_graph():
    graph = netsim.NetworkSimulationGraph()
    for host_id in range(HOST_NUM):
        add_host(graph, host_id)

    for node_id in range(HOST_NUM, HOST_NUM + 12):
        add_switch(graph, node_id)
    for host_id in range(HOST_NUM):
        add_link(graph, host_id, HOST_NUM + host_id // 2)
    for group_id in range(4):
        routers = [dragonfly_router_id(group_id, index) for index in range(3)]
        for left, right in combinations(routers, 2):
            add_link(graph, left, right)
    for source_group, dest_group in combinations(range(4), 2):
        source_router = dragonfly_router_id(
            source_group, dragonfly_peer_slot(source_group, dest_group)
        )
        dest_router = dragonfly_router_id(
            dest_group, dragonfly_peer_slot(dest_group, source_group)
        )
        add_link(graph, source_router, dest_router)
    return graph, dragonfly_minimal_paths



def select_single_transport_endpoints(graph):
    for node_id1, node_id2 in combinations(range(HOST_NUM), 2):
        candidates = sorted(
            set(graph.route_dict4tp[(node_id1, node_id2)]),
            key=lambda item: (item[1], item[0], item[2]),
        )
        if not candidates:
            raise ValueError(f"No TP route candidates for {node_id1}->{node_id2}")
        graph.route_dict4tp[(node_id1, node_id2)] = [candidates[0]]


def main():
    graph, path_finder = build_graph()
    graph.output_dir = str(Path(__file__).resolve().parent) + "/"
    graph.build_graph_config()
    graph.gen_route_table(
        write_file=True,
        host_router=True,
        path_finding_algo=path_finder,
        multiple_workers=1,
    )
    select_single_transport_endpoints(graph)
    graph.config_transport_channel([7])
    graph.write_config(include_transport=True)


if __name__ == "__main__":
    main()

