from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


@dataclass(frozen=True)
class DirectedLink:
    src_node: int
    src_port: int
    dst_node: int
    dst_port: int
    bandwidth_bps: float
    delay_ns: float

    @property
    def key(self) -> str:
        return f"{self.src_node}:{self.src_port}->{self.dst_node}:{self.dst_port}"


@dataclass(frozen=True)
class Transfer:
    task_id: int
    source: int
    dest: int
    bytes: int
    phase_id: int
    deps: tuple[int, ...]
    delay_ns: float


@dataclass(frozen=True)
class RouteRule:
    node_start: int
    node_end: int
    dest_start: int
    dest_end: int
    dst_port_id: int
    out_ports: tuple[int, ...]
    metrics: tuple[int, ...]

    @property
    def is_exact(self) -> bool:
        return self.node_start == self.node_end and self.dest_start == self.dest_end

    def matches(self, node: int, dest: int, dst_port_id: int) -> bool:
        return (
            self.node_start <= node <= self.node_end
            and self.dest_start <= dest <= self.dest_end
            and self.dst_port_id == dst_port_id
        )


class RouteTable:
    def __init__(self, rules: Iterable[RouteRule]):
        self._exact: dict[tuple[int, int, int], list[RouteRule]] = defaultdict(list)
        self._range: list[RouteRule] = []
        self._row_count = 0
        self._range_rule_count = 0
        for rule in rules:
            self._row_count += 1
            if rule.is_exact:
                self._exact[(rule.node_start, rule.dest_start, rule.dst_port_id)].append(rule)
            else:
                self._range.append(rule)
                self._range_rule_count += 1

    def _matching_rules(self, node: int, dest: int, dst_port_id: int) -> list[RouteRule]:
        exact = self._exact.get((node, dest, dst_port_id))
        if exact:
            return exact
        return [rule for rule in self._range if rule.matches(node, dest, dst_port_id)]

    def has_route(self, node: int, dest: int, dst_port_id: int = 0) -> bool:
        return bool(self._matching_rules(node, dest, dst_port_id))

    def destination_ports(self, node: int, dest: int) -> list[int]:
        ports = {
            dst_port_id
            for exact_node, exact_dest, dst_port_id in self._exact
            if exact_node == node and exact_dest == dest
        }
        ports.update(
            rule.dst_port_id
            for rule in self._range
            if rule.node_start <= node <= rule.node_end
            and rule.dest_start <= dest <= rule.dest_end
        )
        return sorted(ports)

    def lookup(self, node: int, dest: int, dst_port_id: int = 0) -> list[list[int]]:
        return [list(rule.out_ports) for rule in self._matching_rules(node, dest, dst_port_id)]

    def candidates(
        self,
        node: int,
        dest: int,
        dst_port_id: int = 0,
        *,
        shortest_only: bool,
        excluded_port: int | None = None,
    ) -> list[int]:
        metric_by_port: dict[int, int] = {}
        for rule in self._matching_rules(node, dest, dst_port_id):
            for out_port, metric in zip(rule.out_ports, rule.metrics):
                previous = metric_by_port.get(out_port)
                if previous is not None and previous != metric:
                    raise ValueError(
                        f"routing_table.csv assigns multiple metrics to {node}:{out_port} "
                        f"for destination {dest}"
                    )
                metric_by_port[out_port] = metric
        if shortest_only and metric_by_port:
            minimum_metric = min(metric_by_port.values())
            metric_by_port = {
                port: metric for port, metric in metric_by_port.items() if metric == minimum_metric
            }
        return [
            port
            for port in sorted(metric_by_port)
            if excluded_port is None or port != excluded_port
        ]

    def stats(self) -> dict[str, Any]:
        return {
            "route_row_count": self._row_count,
            "route_exact_row_count": self._row_count - self._range_rule_count,
            "route_range_row_count": self._range_rule_count,
            "route_compressed_ranges_present": self._range_rule_count > 0,
        }


@dataclass(frozen=True)
class NodeRule:
    node_start: int
    node_end: int
    node_type: str
    forward_delay_ns: float | None
    allocation_delay_ns: float | None

    def matches(self, node: int) -> bool:
        return self.node_start <= node <= self.node_end


class NodeTable:
    def __init__(
        self,
        rules: Iterable[NodeRule],
        default_forward_delay_ns: float,
        default_allocation_delay_ns: float,
        source_present: bool,
    ):
        self._rules = list(rules)
        self.default_forward_delay_ns = default_forward_delay_ns
        self.default_allocation_delay_ns = default_allocation_delay_ns
        self.source_present = source_present

    def switch_delay_ns(self, node: int) -> float:
        for rule in self._rules:
            if rule.matches(node):
                forward = (
                    rule.forward_delay_ns
                    if rule.forward_delay_ns is not None
                    else self.default_forward_delay_ns
                )
                allocation = (
                    rule.allocation_delay_ns
                    if rule.allocation_delay_ns is not None
                    else self.default_allocation_delay_ns
                )
                return forward + allocation
        return self.default_forward_delay_ns + self.default_allocation_delay_ns

    def stats(self) -> dict[str, Any]:
        return {
            "node_csv_present": self.source_present,
            "node_rule_count": len(self._rules),
            "default_switch_forward_delay_ns": self.default_forward_delay_ns,
            "default_switch_allocation_delay_ns": self.default_allocation_delay_ns,
        }


@dataclass(frozen=True)
class RoutingPolicy:
    use_shortest_paths: bool
    routing_algorithm: str
    use_packet_spray: bool
    enable_multipath: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "use_shortest_paths": self.use_shortest_paths,
            "routing_algorithm": self.routing_algorithm,
            "use_packet_spray": self.use_packet_spray,
            "enable_multipath": self.enable_multipath,
        }


@dataclass(frozen=True)
class TheoryContext:
    case_dir: Path
    attrs: dict[str, str]
    links_by_port: dict[tuple[int, int], DirectedLink]
    routes: RouteTable
    nodes: NodeTable
    routing_policy: RoutingPolicy

    @property
    def directed_link_count(self) -> int:
        return len(self.links_by_port)


@dataclass(frozen=True)
class TheoryConfig:
    workload: str = "auto"
    algo: str = "auto"
    metric: str = "per-rank"
    route_mode: str = "auto"
    bytes_per_rank: int | None = None
