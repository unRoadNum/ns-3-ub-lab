#!/usr/bin/env python3
from __future__ import annotations

import csv
import sys
from itertools import combinations
from pathlib import Path

import networkx as nx

CASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = CASE_DIR.parents[3]
sys.path.insert(0, str(REPO_ROOT / "scratch/ns-3-ub-tools"))
import net_sim_builder as netsim

TOPOLOGY_ID = "dragonfly32"
HOST_NUM = 32
BANDWIDTH = "400Gbps"
DELAY = "10ns"

def add_host(graph, node_id):
    graph.add_netisim_host(node_id, allocation_delay="0ns", forward_delay="0ns", system_id=0)

def add_switch(graph, node_id):
    graph.add_netisim_node(node_id, allocation_delay="0ns", forward_delay="200ns", system_id=0)

def add_link(graph, left, right):
    graph.add_netisim_edge(left, right, bandwidth=BANDWIDTH, delay=DELAY, edge_count=1)

def dragonfly_router_id(group_id, router_index):
    return 32 + 4 * group_id + router_index

def dragonfly_base_slot(group_id, peer_group_id):
    partners = [value for value in range(8) if value != group_id]
    return (partners.index(peer_group_id) + group_id) % 7

def dragonfly_router_for_slot(group_id, slot):
    # Slots 0..6 are the seven base K8 group-pair links; slot 7 is the extra edge.
    router_index = slot // 2 if slot < 7 else 3
    return dragonfly_router_id(group_id, router_index)

def build_graph():
    graph = netsim.NetworkSimulationGraph()
    for host_id in range(HOST_NUM):
        add_host(graph, host_id)

    if TOPOLOGY_ID == "fullmesh32":
        for left, right in combinations(range(HOST_NUM), 2):
            add_link(graph, left, right)
    elif TOPOLOGY_ID == "ring32":
        for host_id in range(HOST_NUM):
            add_link(graph, host_id, (host_id + 1) % HOST_NUM)
    elif TOPOLOGY_ID == "ndfm4x8":
        for row in range(4):
            row_hosts = [8 * row + col for col in range(8)]
            for left, right in combinations(row_hosts, 2):
                add_link(graph, left, right)
        for col in range(8):
            col_hosts = [8 * row + col for row in range(4)]
            for left, right in combinations(col_hosts, 2):
                add_link(graph, left, right)
    elif TOPOLOGY_ID == "clos8l4s":
        for node_id in range(32, 44):
            add_switch(graph, node_id)
        for host_id in range(32):
            add_link(graph, host_id, 32 + host_id // 4)
        for leaf_id in range(32, 40):
            for spine_id in range(40, 44):
                add_link(graph, leaf_id, spine_id)
    elif TOPOLOGY_ID == "dragonfly32":
        for router_id in range(32, 64):
            add_switch(graph, router_id)
        for host_id in range(32):
            add_link(graph, host_id, 32 + host_id)
        for group_id in range(8):
            routers = [dragonfly_router_id(group_id, index) for index in range(4)]
            for left, right in combinations(routers, 2):
                add_link(graph, left, right)
        extra_pairs = {(0, 1), (2, 3), (4, 5), (6, 7)}
        for left_group, right_group in combinations(range(8), 2):
            left_router = dragonfly_router_for_slot(
                left_group, dragonfly_base_slot(left_group, right_group)
            )
            right_router = dragonfly_router_for_slot(
                right_group, dragonfly_base_slot(right_group, left_group)
            )
            add_link(graph, left_router, right_router)
            if (left_group, right_group) in extra_pairs:
                extra_left = dragonfly_router_for_slot(left_group, 7)
                extra_right = dragonfly_router_for_slot(right_group, 7)
                if {left_router, right_router} == {extra_left, extra_right}:
                    raise ValueError("extra Dragonfly global link overlaps its base endpoint pair")
                add_link(graph, extra_left, extra_right)
    else:
        raise ValueError(f"unsupported topology: {TOPOLOGY_ID}")

    if TOPOLOGY_ID == "dragonfly32":
        for router_id in range(32, 64):
            if graph.degree(router_id) != 6:
                raise ValueError(f"Dragonfly router {router_id} must have six physical ports")
    return graph

def choose_single_shortest_path(graph, source, target):
    if source == target:
        return [source]
    link_id_by_edge = {
        tuple(sorted((link.left_node, link.right_node))): link.link_id
        for link in graph.physical_topology.links
    }
    candidates = list(nx.all_shortest_paths(graph, source, target))
    if not candidates:
        raise nx.NetworkXNoPath(f"no path from {source} to {target}")
    def key(path):
        link_ids = tuple(
            link_id_by_edge[tuple(sorted((left, right)))]
            for left, right in zip(path, path[1:])
        )
        return (link_ids, tuple(path))
    return min(candidates, key=key)

def write_single_path_routes(graph):
    rows = []
    host_ids = list(range(HOST_NUM))
    for target in host_ids:
        for current in graph.nodes:
            if current == target:
                continue
            path = choose_single_shortest_path(graph, current, target)
            target_port = graph.get_link_ports(target, path[-2])[0]
            next_hop = path[1]
            out_port = graph.get_link_ports(current, next_hop)[0]
            metric = len(path) - 1
            rows.append((current, target, target_port, out_port, metric))

    with (CASE_DIR / "routing_table.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"])
        writer.writerows(rows)

    seen = set()
    for current, target, target_port, out_port, metric in rows:
        key = (current, target, target_port)
        if key in seen:
            raise ValueError(f"multiple deterministic routes for {key}")
        seen.add(key)
    expected = HOST_NUM * (HOST_NUM - 1)
    if len({(source, target) for source, target, *_ in rows if source < HOST_NUM}) < expected:
        raise ValueError("routing table does not cover every ordered host pair")

def main():
    graph = build_graph()
    graph.output_dir = str(CASE_DIR) + "/"
    graph.build_graph_config()
    write_single_path_routes(graph)
    graph.write_config(include_transport=False)

if __name__ == "__main__":
    main()
