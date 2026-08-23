from __future__ import annotations

import argparse
from bisect import bisect_right
import csv
import heapq
import importlib
import json
import math
import re
import shlex
import sys
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable


SUPPORTED_ALGORITHMS = (
    "ar_fullmesh",
    "ar_ring",
    "ar_rhd",
    "ar_nhr",
    "ar_nhr_oneshot",
)

OUTPUT_PROFILES = ("summary", "debug")
DEFAULT_OUTPUT_PROFILE = "summary"

PHASE_RESULT_FIELDS = [
    "algorithm",
    "domain_id",
    "phase_id",
    "phase_kind",
    "dependencies",
    "ready_time_ns",
    "phase_time_ns",
    "finish_time_ns",
    "action_count",
    "chunk_count",
    "logical_bytes",
    "status",
]

SUPPORTED_ROUTING_MODES = ("ub_hash_per_flow",)

ROUTING_ALGORITHM_KEY = "ns3::UbRoutingProcess::RoutingAlgorithm"
TRANSPORT_MODE_KEY = "ns3::UbApp::TransportMode"
RTP_SHORTEST_PATH_KEYS = (
    "ns3::UbApp::UseShortestPaths",
    "ns3::UbTransportChannel::UseShortestPaths",
)
RTP_PACKET_SPRAY_KEYS = (
    "ns3::UbApp::UsePacketSpray",
    "ns3::UbTransportChannel::UsePacketSpray",
)
LDST_SHORTEST_PATH_KEYS = ("ns3::UbLdstApi::UseShortestPaths",)
LDST_PACKET_SPRAY_KEYS = ("ns3::UbLdstApi::UsePacketSpray",)
URMA_OP_TYPES = {"URMA_WRITE", "URMA_READ", "URMA_WRITE_NOTIFY"}
LDST_OP_TYPES = {"MEM_STORE", "MEM_LOAD"}
UINT32_MASK = 0xFFFFFFFF
NS3_MURMUR3_SEED = 0x8BADF00D

BANDWIDTH_UNITS = {
    "bps": 1.0,
    "kbps": 1e3,
    "mbps": 1e6,
    "gbps": 1e9,
    "tbps": 1e12,
    "b/s": 1.0,
    "kb/s": 8e3,
    "mb/s": 8e6,
    "gb/s": 8e9,
    "tb/s": 8e12,
}

TIME_UNITS_TO_NS = {
    "ps": 1e-3,
    "ns": 1.0,
    "us": 1e3,
    "ms": 1e6,
    "s": 1e9,
}


def parse_quantity(value: str | int | float, units: dict[str, float], kind: str, default: str) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().strip('"').lstrip("+")
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z/]+)?", text)
    if not match:
        raise argparse.ArgumentTypeError(f"invalid {kind}: {value}")
    unit = (match.group(2) or default).lower()
    if unit not in units:
        raise argparse.ArgumentTypeError(f"unsupported {kind} unit: {unit}")
    return float(match.group(1)) * units[unit]


def parse_time_ns(value: str | int | float) -> float:
    result = parse_quantity(value, TIME_UNITS_TO_NS, "time", "ns")
    if result < 0:
        raise argparse.ArgumentTypeError("time must be non-negative")
    return result


def parse_size_bytes(value: str | int | float) -> int:
    units = {
        "b": 1,
        "byte": 1,
        "bytes": 1,
        "kb": 1024,
        "kib": 1024,
        "mb": 1024**2,
        "mib": 1024**2,
        "gb": 1024**3,
        "gib": 1024**3,
    }
    if isinstance(value, (int, float)):
        result = int(value)
    else:
        text = str(value).strip().strip('"').lstrip("+")
        match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]+)?", text)
        if not match:
            raise argparse.ArgumentTypeError(f"invalid size: {value}")
        unit = (match.group(2) or "B").lower()
        if unit not in units:
            raise argparse.ArgumentTypeError(f"unsupported size unit: {unit}")
        result = int(float(match.group(1)) * units[unit])
    if result <= 0:
        raise argparse.ArgumentTypeError("payload size must be greater than zero")
    return result


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"missing input: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return [
            {str(key).strip(): str(value).strip() for key, value in row.items()}
            for row in csv.DictReader(file)
        ]


def parse_id_range(value: str) -> tuple[int, int]:
    text = str(value).strip()
    if ".." in text:
        left, right = text.split("..", 1)
        start, end = int(left), int(right)
    else:
        start = end = int(text)
    if start < 0 or end < start:
        raise ValueError(f"invalid ID range: {value}")
    return start, end


def parse_int_list(value: str) -> tuple[int, ...]:
    if not str(value).strip():
        return ()
    return tuple(int(token) for token in str(value).split())


@dataclass(frozen=True)
class TrafficRoutingFacts:
    priority: int
    op_types: tuple[str, ...]
    task_count: int


@dataclass(frozen=True)
class CaseRoutingContext:
    routing_mode: str
    routing_mode_source: str
    priority: int
    priority_source: str
    routing_algorithm: str
    use_shortest_paths: bool
    use_packet_spray: bool
    transport_mode: str | None
    transport_port_dependent: bool
    workload_op_types: tuple[str, ...]
    traffic_task_count: int
    shortest_path_sources: tuple[str, ...]
    packet_spray_sources: tuple[str, ...]
    routing_mode_override: str | None = None
    priority_override: int | None = None


def parse_network_attributes(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise FileNotFoundError(f"missing network_attribute.txt: {path}")
    attributes: dict[str, str] = {}
    with path.open(encoding="utf-8-sig") as file:
        for row_number, raw_line in enumerate(file, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                tokens = shlex.split(line, comments=True, posix=True)
            except ValueError as error:
                raise ValueError(f"{path}:{row_number}: {error}") from error
            if not tokens:
                continue
            if len(tokens) != 3 or tokens[0] not in {"default", "global"}:
                raise ValueError(
                    f"{path}:{row_number}: expected 'default/global <key> <value>'"
                )
            key, value = tokens[1], tokens[2]
            previous = attributes.get(key)
            if previous is not None and previous != value:
                raise ValueError(
                    f"{path}:{row_number}: conflicting values for {key}: "
                    f"{previous!r} and {value!r}"
                )
            attributes[key] = value
    return attributes


def scan_traffic_routing_facts(path: Path) -> TrafficRoutingFacts:
    if not path.is_file():
        raise FileNotFoundError(f"missing traffic.csv: {path}")
    priority: int | None = None
    op_types: set[str] = set()
    task_count = 0
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        fieldnames = set(reader.fieldnames or ())
        missing = {"priority", "opType"} - fieldnames
        if missing:
            raise ValueError(f"{path}: missing columns: {', '.join(sorted(missing))}")
        for row_number, row in enumerate(reader, start=2):
            if not any(str(value or "").strip() for value in row.values()):
                continue
            priority_text = str(row.get("priority") or "").strip()
            op_type = str(row.get("opType") or "").strip().upper()
            if not priority_text:
                raise ValueError(f"{path}:{row_number}: priority is missing")
            if not op_type:
                raise ValueError(f"{path}:{row_number}: opType is missing")
            try:
                current_priority = int(priority_text)
            except ValueError as error:
                raise ValueError(
                    f"{path}:{row_number}: invalid priority {priority_text!r}"
                ) from error
            if not 0 <= current_priority <= 0xFF:
                raise ValueError(f"{path}:{row_number}: priority must be in 0..255")
            if priority is None:
                priority = current_priority
            elif current_priority != priority:
                raise ValueError(
                    f"{path}:{row_number}: mixed priorities are unsupported: "
                    f"{priority} and {current_priority}"
                )
            op_types.add(op_type)
            task_count += 1
    if priority is None or task_count == 0:
        raise ValueError(f"{path}: no traffic tasks")
    return TrafficRoutingFacts(priority, tuple(sorted(op_types)), task_count)


def parse_boolean_attribute(value: str, key: str) -> bool:
    normalized = value.strip().lower()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    raise ValueError(f"{key} must be true or false, got {value!r}")


def resolve_consistent_boolean(
    attributes: dict[str, str], keys: Iterable[str], label: str
) -> tuple[bool, tuple[str, ...]]:
    resolved = [
        (key, parse_boolean_attribute(attributes[key], key))
        for key in dict.fromkeys(keys)
        if key in attributes
    ]
    if not resolved:
        raise ValueError(f"network_attribute.txt cannot resolve {label}")
    values = {value for _, value in resolved}
    if len(values) != 1:
        details = ", ".join(f"{key}={str(value).lower()}" for key, value in resolved)
        raise ValueError(f"network_attribute.txt has conflicting {label}: {details}")
    return resolved[0][1], tuple(key for key, _ in resolved)


def parse_priority_override(value: str | int | None) -> int | None:
    if value is None or str(value).strip().lower() == "auto":
        return None
    try:
        priority = int(str(value).strip())
    except ValueError as error:
        raise ValueError("--routing-priority must be auto or an integer in 0..255") from error
    if not 0 <= priority <= 0xFF:
        raise ValueError("--routing-priority must be auto or an integer in 0..255")
    return priority


def resolve_case_routing_context(
    case_dir: Path,
    routing_mode_override: str = "auto",
    priority_override: str | int = "auto",
) -> CaseRoutingContext:
    attributes = parse_network_attributes(case_dir / "network_attribute.txt")
    traffic = scan_traffic_routing_facts(case_dir / "traffic.csv")
    routing_algorithm = attributes.get(ROUTING_ALGORITHM_KEY)
    if routing_algorithm is None:
        raise ValueError(f"network_attribute.txt is missing {ROUTING_ALGORITHM_KEY}")
    routing_algorithm = routing_algorithm.strip().upper()
    if routing_algorithm != "HASH":
        raise ValueError(f"unsupported RoutingAlgorithm={routing_algorithm}; expected HASH")

    unknown_op_types = set(traffic.op_types) - URMA_OP_TYPES - LDST_OP_TYPES
    if unknown_op_types:
        raise ValueError(
            "cannot resolve routing component for traffic opType(s): "
            + ", ".join(sorted(unknown_op_types))
        )
    uses_urma = bool(set(traffic.op_types) & URMA_OP_TYPES)
    uses_ldst = bool(set(traffic.op_types) & LDST_OP_TYPES)
    transport_mode = attributes.get(TRANSPORT_MODE_KEY)
    if uses_urma:
        if transport_mode is None:
            raise ValueError(
                "HASH transport-port dependency cannot be determined: "
                f"network_attribute.txt is missing {TRANSPORT_MODE_KEY}"
            )
        transport_mode = transport_mode.strip().upper()
        if transport_mode == "CTP":
            raise ValueError("transport-port-dependent HASH is unsupported for TransportMode=CTP")
        if transport_mode != "RTP":
            raise ValueError(
                "HASH transport-port dependency cannot be determined for "
                f"TransportMode={transport_mode}"
            )
    elif transport_mode is not None:
        transport_mode = transport_mode.strip().upper()

    shortest_keys: list[str] = []
    packet_spray_keys: list[str] = []
    if uses_urma:
        shortest_keys.extend(RTP_SHORTEST_PATH_KEYS)
        packet_spray_keys.extend(RTP_PACKET_SPRAY_KEYS)
    if uses_ldst:
        shortest_keys.extend(LDST_SHORTEST_PATH_KEYS)
        packet_spray_keys.extend(LDST_PACKET_SPRAY_KEYS)
    use_shortest_paths, shortest_sources = resolve_consistent_boolean(
        attributes, shortest_keys, "UseShortestPaths"
    )
    use_packet_spray, packet_spray_sources = resolve_consistent_boolean(
        attributes, packet_spray_keys, "UsePacketSpray"
    )
    if not use_shortest_paths:
        raise ValueError("UseShortestPaths=false is unsupported by ub_hash_per_flow")
    if use_packet_spray:
        raise ValueError("UsePacketSpray=true is unsupported by ub_hash_per_flow")

    derived_mode = "ub_hash_per_flow"
    normalized_override = routing_mode_override.strip().lower()
    if normalized_override != "auto" and normalized_override not in SUPPORTED_ROUTING_MODES:
        raise ValueError(
            "--routing-mode must be auto or one of: "
            + ", ".join(SUPPORTED_ROUTING_MODES)
        )
    if normalized_override != "auto" and normalized_override != derived_mode:
        raise ValueError(
            f"--routing-mode={normalized_override} conflicts with case-derived {derived_mode}"
        )
    resolved_priority_override = parse_priority_override(priority_override)
    if (
        resolved_priority_override is not None
        and resolved_priority_override != traffic.priority
    ):
        raise ValueError(
            f"--routing-priority={resolved_priority_override} conflicts with "
            f"traffic.csv priority={traffic.priority}"
        )

    return CaseRoutingContext(
        routing_mode=derived_mode,
        routing_mode_source="network_attribute.txt",
        priority=traffic.priority,
        priority_source="traffic.csv",
        routing_algorithm=routing_algorithm,
        use_shortest_paths=use_shortest_paths,
        use_packet_spray=use_packet_spray,
        transport_mode=transport_mode,
        transport_port_dependent=False,
        workload_op_types=traffic.op_types,
        traffic_task_count=traffic.task_count,
        shortest_path_sources=shortest_sources,
        packet_spray_sources=packet_spray_sources,
        routing_mode_override=(
            normalized_override if normalized_override != "auto" else None
        ),
        priority_override=resolved_priority_override,
    )


def rotate_left_32(value: int, shift: int) -> int:
    value &= UINT32_MASK
    return ((value << shift) | (value >> (32 - shift))) & UINT32_MASK


def fmix_32(value: int) -> int:
    value ^= value >> 16
    value = (value * 0x85EBCA6B) & UINT32_MASK
    value ^= value >> 13
    value = (value * 0xC2B2AE35) & UINT32_MASK
    value ^= value >> 16
    return value & UINT32_MASK


def ns3_hash64(data: bytes) -> int:
    """Return ns-3's default one-shot Murmur3 x86_128 first 64 bits."""
    h1 = h2 = h3 = h4 = NS3_MURMUR3_SEED
    c1, c2, c3, c4 = 0x239B961B, 0xAB0E9789, 0x38B34AE5, 0xA1E38B93
    block_count = len(data) // 16
    for index in range(block_count):
        block = data[index * 16 : (index + 1) * 16]
        k1 = int.from_bytes(block[0:4], "little")
        k2 = int.from_bytes(block[4:8], "little")
        k3 = int.from_bytes(block[8:12], "little")
        k4 = int.from_bytes(block[12:16], "little")

        k1 = (k1 * c1) & UINT32_MASK
        k1 = (rotate_left_32(k1, 15) * c2) & UINT32_MASK
        h1 ^= k1
        h1 = (rotate_left_32(h1, 19) + h2) & UINT32_MASK
        h1 = (h1 * 5 + 0x561CCD1B) & UINT32_MASK

        k2 = (k2 * c2) & UINT32_MASK
        k2 = (rotate_left_32(k2, 16) * c3) & UINT32_MASK
        h2 ^= k2
        h2 = (rotate_left_32(h2, 17) + h3) & UINT32_MASK
        h2 = (h2 * 5 + 0x0BCAA747) & UINT32_MASK

        k3 = (k3 * c3) & UINT32_MASK
        k3 = (rotate_left_32(k3, 17) * c4) & UINT32_MASK
        h3 ^= k3
        h3 = (rotate_left_32(h3, 15) + h4) & UINT32_MASK
        h3 = (h3 * 5 + 0x96CD1C35) & UINT32_MASK

        k4 = (k4 * c4) & UINT32_MASK
        k4 = (rotate_left_32(k4, 18) * c1) & UINT32_MASK
        h4 ^= k4
        h4 = (rotate_left_32(h4, 13) + h1) & UINT32_MASK
        h4 = (h4 * 5 + 0x32AC3B17) & UINT32_MASK

    tail = data[block_count * 16 :]
    tail_size = len(tail)
    k1 = k2 = k3 = k4 = 0
    if tail_size >= 15:
        k4 ^= tail[14] << 16
    if tail_size >= 14:
        k4 ^= tail[13] << 8
    if tail_size >= 13:
        k4 ^= tail[12]
        k4 = (k4 * c4) & UINT32_MASK
        k4 = (rotate_left_32(k4, 18) * c1) & UINT32_MASK
        h4 ^= k4
    if tail_size >= 12:
        k3 ^= tail[11] << 24
    if tail_size >= 11:
        k3 ^= tail[10] << 16
    if tail_size >= 10:
        k3 ^= tail[9] << 8
    if tail_size >= 9:
        k3 ^= tail[8]
        k3 = (k3 * c3) & UINT32_MASK
        k3 = (rotate_left_32(k3, 17) * c4) & UINT32_MASK
        h3 ^= k3
    if tail_size >= 8:
        k2 ^= tail[7] << 24
    if tail_size >= 7:
        k2 ^= tail[6] << 16
    if tail_size >= 6:
        k2 ^= tail[5] << 8
    if tail_size >= 5:
        k2 ^= tail[4]
        k2 = (k2 * c2) & UINT32_MASK
        k2 = (rotate_left_32(k2, 16) * c3) & UINT32_MASK
        h2 ^= k2
    if tail_size >= 4:
        k1 ^= tail[3] << 24
    if tail_size >= 3:
        k1 ^= tail[2] << 16
    if tail_size >= 2:
        k1 ^= tail[1] << 8
    if tail_size >= 1:
        k1 ^= tail[0]
        k1 = (k1 * c1) & UINT32_MASK
        k1 = (rotate_left_32(k1, 15) * c2) & UINT32_MASK
        h1 ^= k1

    length = len(data)
    h1 = (h1 ^ length) & UINT32_MASK
    h2 = (h2 ^ length) & UINT32_MASK
    h3 = (h3 ^ length) & UINT32_MASK
    h4 = (h4 ^ length) & UINT32_MASK
    h1 = (h1 + h2 + h3 + h4) & UINT32_MASK
    h2 = (h2 + h1) & UINT32_MASK
    h3 = (h3 + h1) & UINT32_MASK
    h4 = (h4 + h1) & UINT32_MASK
    h1, h2, h3, h4 = (fmix_32(value) for value in (h1, h2, h3, h4))
    h1 = (h1 + h2 + h3 + h4) & UINT32_MASK
    h2 = (h2 + h1) & UINT32_MASK
    h3 = (h3 + h1) & UINT32_MASK
    h4 = (h4 + h1) & UINT32_MASK
    return (h2 << 32) | h1


def node_id_to_ip(node_id: int, port_id: int | None = None) -> int:
    if node_id < 0:
        raise ValueError("node ID must be non-negative")
    address = (
        0x0A000000
        + (node_id // 256) * 0x00010000
        + (node_id % 256) * 0x00000100
    )
    if port_id is not None:
        if port_id < 0:
            raise ValueError("port ID must be non-negative")
        address += (port_id + 1) % 256
    return address & UINT32_MASK


def serialize_ub_hash_key(sip: int, dip: int, priority: int, salt: int) -> bytes:
    if not 0 <= priority <= 0xFF:
        raise ValueError("priority must be in 0..255")
    return (
        (sip & UINT32_MASK).to_bytes(4, "big")
        + (dip & UINT32_MASK).to_bytes(4, "big")
        + b"\x00\x00\x00\x00"
        + priority.to_bytes(1, "big")
        + (salt & UINT32_MASK).to_bytes(4, "big")
    )


def ub_flow_hash64(source_node: int, destination_node: int, priority: int, switch_node: int) -> int:
    return ns3_hash64(
        serialize_ub_hash_key(
            node_id_to_ip(source_node),
            node_id_to_ip(destination_node),
            priority,
            node_id_to_ip(switch_node),
        )
    )


@dataclass(frozen=True)
class NodeModel:
    node_id: int
    node_kind: str
    port_count: int
    forward_delay_ns: float


@dataclass(frozen=True)
class PhysicalLink:
    link_id: str
    src_node: int
    src_port: int
    dst_node: int
    dst_port: int
    bandwidth_bytes_per_second: float
    bandwidth_bits_per_second: float
    latency_ns: float
    capacity_slots: int


@dataclass
class TopologyModel:
    nodes: dict[int, NodeModel]
    links: dict[str, PhysicalLink]
    adjacency: dict[int, list[PhysicalLink]]
    port_links: dict[tuple[int, int], PhysicalLink]

    @property
    def device_nodes(self) -> list[int]:
        return sorted(node_id for node_id, node in self.nodes.items() if node.node_kind == "DEVICE")


@dataclass(frozen=True)
class RouteRule:
    source_start: int
    source_end: int
    destination_start: int
    destination_end: int
    destination_port_start: int
    destination_port_end: int
    out_ports: tuple[int, ...]
    metrics: tuple[int, ...]
    row_number: int

    def matches(self, source: int, destination: int, destination_port: int) -> bool:
        return (
            self.source_start <= source <= self.source_end
            and self.destination_start <= destination <= self.destination_end
            and self.destination_port_start <= destination_port <= self.destination_port_end
        )

    @property
    def exact(self) -> bool:
        return (
            self.source_start == self.source_end
            and self.destination_start == self.destination_end
            and self.destination_port_start == self.destination_port_end
        )


@dataclass(frozen=True)
class RouteCandidates:
    """Metric-partitioned output ports compiled from routing_table.csv."""

    shortest_ports: tuple[int, ...]
    non_shortest_ports: tuple[int, ...]


@dataclass(frozen=True)
class CompiledRouteRanges:
    """Destination ranges for one source/port lookup key."""

    starts: tuple[int, ...]
    entries: tuple[tuple[int, int, RouteCandidates], ...]

    def lookup(self, destination: int) -> RouteCandidates | None:
        index = bisect_right(self.starts, destination) - 1
        if index < 0:
            return None
        start, end, candidates = self.entries[index]
        return candidates if start <= destination <= end else None


@dataclass
class RoutePolicy:
    topology: TopologyModel
    rules: list[RouteRule] = field(default_factory=list)
    routing_context: CaseRoutingContext | None = None
    fallback_on_route_miss: bool = False
    cache: dict[tuple[Any, ...], tuple[tuple[PhysicalLink, ...], str]] = field(
        default_factory=dict
    )
    exact_rule_index: dict[tuple[int, int, int], tuple[RouteRule, ...]] = field(
        default_factory=dict, init=False, repr=False
    )
    exact_primary_index: dict[tuple[int, int], RouteCandidates] = field(
        default_factory=dict, init=False, repr=False
    )
    exact_port_index: dict[tuple[int, int, int], RouteCandidates] = field(
        default_factory=dict, init=False, repr=False
    )
    primary_range_index: dict[int, CompiledRouteRanges] = field(
        default_factory=dict, init=False, repr=False
    )
    port_range_index: dict[tuple[int, int], CompiledRouteRanges] = field(
        default_factory=dict, init=False, repr=False
    )
    route_stats: dict[str, int] = field(
        default_factory=lambda: defaultdict(int), init=False, repr=False
    )

    def __post_init__(self) -> None:
        indexed: dict[tuple[int, int, int], list[RouteRule]] = defaultdict(list)
        primary_exact_metrics: dict[
            tuple[int, int], list[tuple[int, int]]
        ] = defaultdict(list)
        port_exact_metrics: dict[
            tuple[int, int, int], list[tuple[int, int]]
        ] = defaultdict(list)
        primary_range_rows: dict[
            int, list[tuple[int, int, RouteCandidates]]
        ] = defaultdict(list)
        port_range_rows: dict[
            tuple[int, int], list[tuple[int, int, RouteCandidates]]
        ] = defaultdict(list)

        for rule in self.rules:
            if rule.exact:
                indexed[(rule.source_start, rule.destination_start, rule.destination_port_start)].append(
                    rule
                )
            source_exact = rule.source_start == rule.source_end
            destination_exact = rule.destination_start == rule.destination_end
            if source_exact and destination_exact:
                primary_key = (rule.source_start, rule.destination_start)
                primary_exact_metrics[primary_key].extend(zip(rule.out_ports, rule.metrics))
                for destination_port in range(
                    rule.destination_port_start, rule.destination_port_end + 1
                ):
                    port_exact_metrics[
                        (rule.source_start, rule.destination_start, destination_port)
                    ].extend(
                        zip(rule.out_ports, rule.metrics)
                    )
                continue

            source_ids = (
                node_id
                for node_id in self.topology.nodes
                if rule.source_start <= node_id <= rule.source_end
            )
            row_candidates = self._finalize_metric_pairs(zip(rule.out_ports, rule.metrics))
            for source in source_ids:
                entry = (
                    rule.destination_start,
                    rule.destination_end,
                    row_candidates,
                )
                primary_range_rows[source].append(entry)
                for destination_port in range(
                    rule.destination_port_start, rule.destination_port_end + 1
                ):
                    port_range_rows[(source, destination_port)].append(entry)

        self.exact_rule_index = {
            key: tuple(value) for key, value in indexed.items()
        }
        self.exact_primary_index = {
            key: self._finalize_metric_pairs(value)
            for key, value in primary_exact_metrics.items()
        }
        self.exact_port_index = {
            key: self._finalize_metric_pairs(value)
            for key, value in port_exact_metrics.items()
        }
        self.primary_range_index = self._compile_ranges(
            primary_range_rows, reject_conflicts=False
        )
        self.port_range_index = self._compile_ranges(
            port_range_rows, reject_conflicts=True
        )

    @staticmethod
    def _finalize_metric_pairs(metrics: Iterable[tuple[int, int]]) -> RouteCandidates:
        metric_groups: dict[int, set[int]] = defaultdict(set)
        for out_port, metric in metrics:
            metric_groups[metric].add(out_port)
        if not metric_groups:
            return RouteCandidates((), ())
        minimum = min(metric_groups)
        shortest = tuple(sorted(metric_groups[minimum]))
        non_shortest = tuple(
            sorted(
                {
                    port
                    for metric, ports in metric_groups.items()
                    if metric != minimum
                    for port in ports
                }
            )
        )
        return RouteCandidates(shortest, non_shortest)

    @classmethod
    def _compile_ranges(
        cls,
        raw_ranges: dict[Any, list[tuple[int, int, RouteCandidates]]],
        reject_conflicts: bool,
    ) -> dict[Any, CompiledRouteRanges]:
        compiled: dict[Any, CompiledRouteRanges] = {}
        for key, rows in raw_ranges.items():
            if reject_conflicts:
                sorted_rows = sorted(rows, key=lambda row: (row[0], row[1]))
                for index, (start, end, candidates) in enumerate(sorted_rows):
                    for other_start, other_end, other_candidates in sorted_rows[index + 1 :]:
                        if other_start > end:
                            break
                        if candidates != other_candidates:
                            raise ValueError(
                                "routing_table.csv contains conflicting overlapping route ranges "
                                f"for {key}: {start}..{end} and {other_start}..{other_end}"
                            )

            boundaries = sorted(
                {boundary for start, end, _ in rows for boundary in (start, end + 1)}
            )
            entries_list: list[tuple[int, int, RouteCandidates]] = []
            for index in range(len(boundaries) - 1):
                start = boundaries[index]
                end = boundaries[index + 1] - 1
                active = [
                    candidates
                    for row_start, row_end, candidates in rows
                    if row_start <= start <= row_end
                ]
                if not active:
                    continue
                candidates = RouteCandidates(
                    shortest_ports=tuple(
                        sorted({port for item in active for port in item.shortest_ports})
                    ),
                    non_shortest_ports=tuple(
                        sorted({port for item in active for port in item.non_shortest_ports})
                    ),
                )
                if entries_list and entries_list[-1][1] + 1 == start and entries_list[-1][2] == candidates:
                    previous_start, _, previous_candidates = entries_list[-1]
                    entries_list[-1] = (previous_start, end, previous_candidates)
                else:
                    entries_list.append((start, end, candidates))
            entries = tuple(entries_list)
            compiled[key] = CompiledRouteRanges(
                starts=tuple(start for start, _, _ in entries),
                entries=entries,
            )
        return compiled

    def _lookup_primary(
        self, source: int, destination: int
    ) -> RouteCandidates | None:
        candidates = self.exact_primary_index.get((source, destination))
        if candidates is not None:
            self.route_stats["primary_exact_hits"] += 1
            return candidates
        ranges = self.primary_range_index.get(source)
        candidates = ranges.lookup(destination) if ranges is not None else None
        if candidates is not None:
            self.route_stats["primary_range_hits"] += 1
        return candidates

    def _lookup_explicit_port(
        self, source: int, destination: int, destination_port: int
    ) -> RouteCandidates | None:
        candidates = self.exact_port_index.get((source, destination, destination_port))
        if candidates is not None:
            self.route_stats["port_exact_hits"] += 1
            return candidates
        ranges = self.port_range_index.get((source, destination_port))
        candidates = ranges.lookup(destination) if ranges is not None else None
        if candidates is not None:
            self.route_stats["port_range_hits"] += 1
        return candidates

    def _lookup_candidates(
        self, source: int, destination: int, destination_port: int | None
    ) -> RouteCandidates | None:
        if destination_port is None:
            return self._lookup_primary(source, destination)
        candidates = self._lookup_explicit_port(source, destination, destination_port)
        if candidates is not None:
            return candidates
        self.route_stats["explicit_port_primary_fallbacks"] += 1
        return self._lookup_primary(source, destination)

    def _allowed_out_ports(
        self, node_id: int, destination: int, destination_port: int | None
    ) -> tuple[int, ...] | None:
        candidates = self._lookup_candidates(node_id, destination, destination_port)
        if candidates is None:
            self.route_stats["route_lookup_misses"] += 1
            return None
        return candidates.shortest_ports

    def _explicit_path(
        self, source: int, destination: int, destination_port: int | None
    ) -> tuple[PhysicalLink, ...] | None:
        if not self.rules:
            return None
        ports = self._allowed_out_ports(source, destination, destination_port)
        if ports is None:
            return None

        direct_links = [
            link
            for port in ports
            if (link := self.topology.port_links.get((source, port))) is not None
            and link.dst_node == destination
        ]
        if direct_links:
            self.route_stats["direct_path_hits"] += 1
            return (min(direct_links, key=lambda link: link.link_id),)

        queue: list[tuple[int, tuple[str, ...], int, tuple[int, ...], tuple[str, ...]]] = [
            (0, (), source, (source,), ())
        ]
        seen: set[tuple[int, tuple[int, ...]]] = set()
        while queue:
            _, link_key, current, visited, link_ids = heapq.heappop(queue)
            if current == destination:
                return tuple(self.topology.links[link_id] for link_id in link_ids)
            state_key = (current, visited)
            if state_key in seen:
                continue
            seen.add(state_key)
            ports = self._allowed_out_ports(current, destination, destination_port)
            if ports is None:
                continue
            for port in ports:
                link = self.topology.port_links.get((current, port))
                if link is None or link.dst_node in visited:
                    continue
                next_ids = link_ids + (link.link_id,)
                heapq.heappush(
                    queue,
                    (
                        len(next_ids),
                        link_key + (link.link_id,),
                        link.dst_node,
                        visited + (link.dst_node,),
                        next_ids,
                    ),
                )
        raise ValueError(
            f"routing_table.csv has no valid physical path from {source} to {destination}"
        )

    def _shortest_path(self, source: int, destination: int) -> tuple[PhysicalLink, ...]:
        queue: deque[int] = deque([source])
        previous_node: dict[int, int | None] = {source: None}
        previous_link: dict[int, PhysicalLink] = {}
        while queue:
            current = queue.popleft()
            if current == destination:
                break
            for link in sorted(self.topology.adjacency.get(current, []), key=lambda item: item.link_id):
                if link.dst_node in previous_node:
                    continue
                previous_node[link.dst_node] = current
                previous_link[link.dst_node] = link
                queue.append(link.dst_node)
        if destination in previous_node:
            path: list[PhysicalLink] = []
            current = destination
            while previous_node[current] is not None:
                path.append(previous_link[current])
                current = previous_node[current]  # type: ignore[assignment]
            path.reverse()
            return tuple(path)
        raise ValueError(f"no physical path from {source} to {destination}")

    def _cache_key(
        self, source: int, destination: int, destination_port: int | None
    ) -> tuple[Any, ...]:
        if self.routing_context is None:
            return (source, destination, destination_port)
        return (
            source,
            destination,
            destination_port,
            self.routing_context.priority,
            self.routing_context.routing_mode,
            self.routing_context.use_shortest_paths,
            self.routing_context.use_packet_spray,
        )

    def _hash_path(
        self, source: int, destination: int, destination_port: int | None
    ) -> tuple[PhysicalLink, ...]:
        context = self.routing_context
        if context is None or context.routing_mode != "ub_hash_per_flow":
            raise RuntimeError("HASH path construction requires ub_hash_per_flow context")
        if not self.rules:
            raise ValueError("ub_hash_per_flow requires routing_table.csv")

        current = source
        in_port: int | None = None
        visited = {source}
        path: list[PhysicalLink] = []
        while current != destination:
            candidates = self._lookup_candidates(current, destination, destination_port)
            if candidates is None:
                self.route_stats["route_lookup_misses"] += 1
                raise ValueError(
                    "routing_table.csv has no route from "
                    f"{current} to {destination} for destination_port={destination_port}"
                )
            ports = (
                candidates.shortest_ports
                if context.use_shortest_paths
                else candidates.shortest_ports + candidates.non_shortest_ports
            )
            filtered_ports = tuple(
                port for port in sorted(set(ports)) if in_port is None or port != in_port
            )
            if not filtered_ports:
                raise ValueError(
                    f"no candidate output port from node {current} to {destination} "
                    f"after excluding in_port={in_port}"
                )
            missing_ports = [
                port
                for port in filtered_ports
                if (current, port) not in self.topology.port_links
            ]
            if missing_ports:
                raise ValueError(
                    f"routing_table.csv maps node {current} to missing physical port(s): "
                    + ", ".join(str(port) for port in missing_ports)
                )

            hash_value = ub_flow_hash64(
                source, destination, context.priority, current
            )
            selected_port = filtered_ports[hash_value % len(filtered_ports)]
            link = self.topology.port_links[(current, selected_port)]
            self.route_stats["hash_hop_decisions"] += 1
            self.route_stats["hash_candidate_ports_considered"] += len(filtered_ports)
            if link.dst_node in visited:
                raise ValueError(
                    f"ub_hash_per_flow selected a routing loop at node {link.dst_node} "
                    f"while routing {source}->{destination}"
                )
            path.append(link)
            visited.add(link.dst_node)
            current = link.dst_node
            in_port = link.dst_port
            if len(path) > len(self.topology.nodes):
                raise ValueError(
                    f"ub_hash_per_flow exceeded topology size while routing "
                    f"{source}->{destination}"
                )
        self.route_stats["hash_path_builds"] += 1
        return tuple(path)

    def resolve(
        self, source: int, destination: int, destination_port: int | None = None
    ) -> tuple[tuple[PhysicalLink, ...], str]:
        self.route_stats["resolve_calls"] += 1
        if source == destination:
            return (), "local"
        key = self._cache_key(source, destination, destination_port)
        if key in self.cache:
            self.route_stats["cache_hits"] += 1
            return self.cache[key]
        if (
            self.routing_context is not None
            and self.routing_context.routing_mode == "ub_hash_per_flow"
        ):
            result = (
                self._hash_path(source, destination, destination_port),
                "ub_hash_per_flow",
            )
        else:
            explicit = self._explicit_path(source, destination, destination_port)
            if explicit is not None:
                result = (explicit, "routing_table")
            else:
                self.route_stats["routing_table_misses"] += 1
                if self.rules and not self.fallback_on_route_miss:
                    raise ValueError(
                        "routing_table.csv has no route from "
                        f"{source} to {destination} for destination_port={destination_port}"
                    )
                self.route_stats["shortest_path_fallbacks"] += 1
                result = (self._shortest_path(source, destination), "min-hop")
        self.cache[key] = result
        return result

    def statistics(self) -> dict[str, int]:
        counter_names = (
            "resolve_calls",
            "cache_hits",
            "primary_exact_hits",
            "primary_range_hits",
            "port_exact_hits",
            "port_range_hits",
            "explicit_port_primary_fallbacks",
            "route_lookup_misses",
            "direct_path_hits",
            "routing_table_misses",
            "shortest_path_fallbacks",
            "hash_path_builds",
            "hash_hop_decisions",
            "hash_candidate_ports_considered",
        )
        return {
            **{name: self.route_stats.get(name, 0) for name in counter_names},
            "route_rule_count": len(self.rules),
            "exact_primary_index_size": len(self.exact_primary_index),
            "exact_port_index_size": len(self.exact_port_index),
            "primary_range_index_size": sum(
                len(ranges.entries) for ranges in self.primary_range_index.values()
            ),
            "port_range_index_size": sum(
                len(ranges.entries) for ranges in self.port_range_index.values()
            ),
            "path_cache_size": len(self.cache),
        }


def load_topology(case_dir: Path, default_capacity_slots: int = 1) -> TopologyModel:
    node_path = case_dir / "node.csv"
    topology_path = case_dir / "topology.csv"
    node_rows = read_csv(node_path)
    if not node_rows:
        raise ValueError(f"node.csv is empty: {node_path}")
    fieldnames = list(node_rows[0].keys())
    legacy_forward_is_allocation = fieldnames == [
        "nodeId",
        "nodeType",
        "portNum",
        "forwardDelay",
    ]

    nodes: dict[int, NodeModel] = {}
    for row_number, row in enumerate(node_rows, start=2):
        start, end = parse_id_range(row["nodeId"])
        kind = row["nodeType"].strip().upper()
        if kind not in {"DEVICE", "SWITCH"}:
            raise ValueError(f"{node_path}:{row_number}: unsupported nodeType {kind}")
        port_count = int(row["portNum"])
        if port_count < 0:
            raise ValueError(f"{node_path}:{row_number}: portNum must be non-negative")
        forward_text = "0ns" if legacy_forward_is_allocation else (row.get("forwardDelay") or "0ns")
        forward_delay = parse_time_ns(forward_text or "0ns")
        for node_id in range(start, end + 1):
            if node_id in nodes:
                raise ValueError(f"{node_path}:{row_number}: duplicate node {node_id}")
            nodes[node_id] = NodeModel(node_id, kind, port_count, forward_delay)

    links: dict[str, PhysicalLink] = {}
    adjacency: dict[int, list[PhysicalLink]] = defaultdict(list)
    port_links: dict[tuple[int, int], PhysicalLink] = {}
    topology_rows = read_csv(topology_path)
    if not topology_rows:
        raise ValueError(f"topology.csv is empty: {topology_path}")
    for row_number, row in enumerate(topology_rows, start=2):
        src = int(row["nodeId1"])
        src_port = int(row["portId1"])
        dst = int(row["nodeId2"])
        dst_port = int(row["portId2"])
        if src not in nodes or dst not in nodes:
            raise ValueError(f"{topology_path}:{row_number}: link endpoint is not in node.csv")
        if src_port < 0 or dst_port < 0:
            raise ValueError(f"{topology_path}:{row_number}: port IDs must be non-negative")
        if src_port >= nodes[src].port_count or dst_port >= nodes[dst].port_count:
            raise ValueError(f"{topology_path}:{row_number}: port ID exceeds node portNum")
        bandwidth_bits = parse_quantity(
            row["bandwidth"], BANDWIDTH_UNITS, "bandwidth", "bps"
        )
        if bandwidth_bits <= 0:
            raise ValueError(f"{topology_path}:{row_number}: bandwidth must be positive")
        latency = parse_time_ns(row["delay"])
        capacity_text = row.get("capacity_slots") or row.get("capacitySlots") or ""
        capacity = int(capacity_text) if capacity_text else default_capacity_slots
        if capacity <= 0:
            raise ValueError(f"{topology_path}:{row_number}: capacity_slots must be positive")

        for direction, (left, left_port, right, right_port) in enumerate(
            ((src, src_port, dst, dst_port), (dst, dst_port, src, src_port))
        ):
            link_id = f"link:{row_number - 2:08d}:{direction}"
            if (left, left_port) in port_links:
                raise ValueError(f"{topology_path}:{row_number}: duplicate physical port {left}:{left_port}")
            link = PhysicalLink(
                link_id=link_id,
                src_node=left,
                src_port=left_port,
                dst_node=right,
                dst_port=right_port,
                bandwidth_bytes_per_second=bandwidth_bits / 8.0,
                bandwidth_bits_per_second=bandwidth_bits,
                latency_ns=latency,
                capacity_slots=capacity,
            )
            links[link_id] = link
            adjacency[left].append(link)
            port_links[(left, left_port)] = link

    for node_id in nodes:
        adjacency[node_id].sort(key=lambda link: link.link_id)
    return TopologyModel(dict(nodes), dict(links), dict(adjacency), dict(port_links))


def load_route_rules(case_dir: Path) -> list[RouteRule]:
    path = case_dir / "routing_table.csv"
    if not path.is_file():
        return []
    rules: list[RouteRule] = []
    for row_number, row in enumerate(read_csv(path), start=2):
        source_start, source_end = parse_id_range(row["nodeId"])
        destination_start, destination_end = parse_id_range(row["dstNodeId"])
        port_start, port_end = parse_id_range(row["dstPortId"])
        out_ports = parse_int_list(row.get("outPorts", ""))
        metrics = parse_int_list(row.get("metrics", ""))
        if len(out_ports) != len(metrics):
            raise ValueError(f"{path}:{row_number}: outPorts and metrics lengths differ")
        rules.append(
            RouteRule(
                source_start,
                source_end,
                destination_start,
                destination_end,
                port_start,
                port_end,
                out_ports,
                metrics,
                row_number,
            )
        )
    return rules


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    logical_size: int


@dataclass(frozen=True)
class TransferAction:
    action_id: str
    phase_id: str
    source_rank: int
    destination_rank: int
    chunk_ids: tuple[str, ...]
    transfer_bytes: int
    operation: str


@dataclass(frozen=True)
class PhasePlan:
    phase_id: str
    phase_kind: str
    dependencies: tuple[str, ...]
    actions: tuple[TransferAction, ...]
    logical_step: int


@dataclass(frozen=True)
class CollectivePlan:
    algorithm_id: str
    rank_count: int
    payload_bytes_per_rank: int
    chunks: tuple[Chunk, ...]
    phases: tuple[PhasePlan, ...]
    source_files: tuple[str, ...]


def repo_root_from_script() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "scratch/ns-3-ub-tools/traffic_maker/algorithms/algos.py").is_file():
            return parent
    raise FileNotFoundError("could not locate repository root from ten_phase_model.py")


def load_algorithm_api() -> Any:
    root = repo_root_from_script()
    traffic_root = root / "scratch/ns-3-ub-tools/traffic_maker"
    if str(traffic_root) not in sys.path:
        sys.path.insert(0, str(traffic_root))
    return importlib.import_module("algorithms.algos")


def algorithm_source_files(algorithm: str, root: Path) -> dict[str, list[Path]]:
    base = root / "scratch/ns-3-ub-tools/traffic_maker/algorithms"
    common_runtime = [base / "algos.py", base / "schedule.py"]
    dependencies: list[Path] = []
    if algorithm == "ar_fullmesh":
        implementation = [base / "all_reduce/fullmesh.py"]
    elif algorithm == "ar_ring":
        implementation = [base / "all_reduce/ring.py"]
        dependencies.append(base / "all_reduce/nhr.py")
    elif algorithm == "ar_nhr":
        implementation = [base / "all_reduce/nhr.py"]
    elif algorithm == "ar_nhr_oneshot":
        implementation = [base / "all_reduce/nhr_oneshot.py"]
        dependencies.append(base / "all_reduce/nhr.py")
    elif algorithm == "ar_rhd":
        implementation = [base / "all_reduce/recursive_hd.py"]
        dependencies.append(base / "all_reduce/nhr.py")
    else:
        raise ValueError(f"unsupported algorithm: {algorithm}")
    return {
        "implementation": implementation,
        "common_runtime": common_runtime,
        "dependencies": dependencies,
    }


def source_file_manifest(algorithm: str, root: Path) -> dict[str, list[str]]:
    result: dict[str, list[str]] = {}
    for role, paths in algorithm_source_files(algorithm, root).items():
        role_files: list[str] = []
        for path in paths:
            if not path.is_file():
                raise FileNotFoundError(f"algorithm source missing: {path}")
            role_files.append(str(path.relative_to(root)).replace("\\", "/"))
        result[role] = role_files
    return result


def schedule_pairs(schedule: Any) -> list[list[tuple[int, int, int]]]:
    return [
        [
            (int(operation.rank), int(operation.send_to), int(operation.tx_bytes))
            for operation in phase.rank_ops
            if int(operation.send_to) >= 0 and int(operation.tx_bytes) > 0
        ]
        for phase in schedule.phases
    ]


def stage_operation(stage: str) -> str:
    if stage in {"ReduceScatter", "Reduce", "FoldIn"}:
        return "REDUCE"
    if stage in {"AllGather", "Broadcast", "FoldOut"}:
        return "COPY"
    raise ValueError(f"unsupported schedule stage: {stage}")


def build_collective_plan(algorithm: str, rank_count: int, payload_bytes: int) -> CollectivePlan:
    if algorithm not in SUPPORTED_ALGORITHMS:
        raise ValueError(f"unsupported algorithm: {algorithm}")
    if rank_count < 1 or payload_bytes <= 0:
        raise ValueError("rank_count must be positive and payload_bytes must be greater than zero")
    api = load_algorithm_api()
    pairs_by_phase = api.generate_logic_comm_pairs(
        algo=algorithm,
        comm_size=rank_count,
        comm_bytes=payload_bytes,
    )
    schedule = None
    if algorithm != "ar_fullmesh":
        builders = {
            "ar_ring": "build_ar_ring_schedule",
            "ar_rhd": "build_ar_rhd_schedule",
            "ar_nhr": "build_nhr_schedule",
            "ar_nhr_oneshot": "build_nhr_oneshot_schedule",
        }
        if not hasattr(api, builders[algorithm]):
            raise ValueError(f"algorithm source has no builder for {algorithm}")
        schedule = getattr(api, builders[algorithm])(rank_count, payload_bytes)
        projected = schedule_pairs(schedule)
        if projected != pairs_by_phase:
            raise ValueError(
                f"{algorithm}: schedule projection does not match generate_logic_comm_pairs()"
            )

    if algorithm == "ar_fullmesh":
        base, remainder = divmod(payload_bytes, rank_count)
        sizes = [base + (1 if index < remainder else 0) for index in range(rank_count)]
    elif algorithm == "ar_nhr_oneshot":
        sizes = [payload_bytes]
    else:
        sizes = [int(value) for value in (schedule.block_sizes or [])]
    chunk_by_index = {
        index: Chunk(f"{algorithm}:b{index}", int(size))
        for index, size in enumerate(sizes)
        if int(size) > 0
    }
    chunks = tuple(chunk_by_index.values())

    phases: list[PhasePlan] = []
    for phase_index, phase_pairs in enumerate(pairs_by_phase):
        phase_id = f"p{phase_index}"
        actions: list[TransferAction] = []
        if algorithm == "ar_fullmesh":
            for action_index, (source, destination, byte_count) in enumerate(phase_pairs):
                block_index = destination if phase_index == 0 else source
                chunk = chunk_by_index.get(block_index)
                if chunk is None:
                    raise ValueError(f"{algorithm}: missing chunk for block {block_index}")
                actions.append(
                    TransferAction(
                        f"{algorithm}:p{phase_index}:a{action_index}",
                        phase_id,
                        source,
                        destination,
                        (chunk.chunk_id,),
                        int(byte_count),
                        "REDUCE" if phase_index == 0 else "COPY",
                    )
                )
        else:
            schedule_phase = schedule.phases[phase_index]
            operation = stage_operation(schedule_phase.stage)
            pair_index = 0
            for operation_index, rank_op in enumerate(schedule_phase.rank_ops):
                if int(rank_op.send_to) < 0 or int(rank_op.tx_bytes) <= 0:
                    continue
                source = int(rank_op.rank)
                destination = int(rank_op.send_to)
                byte_count = int(rank_op.tx_bytes)
                if rank_op.tx_mapped is not None:
                    block_indices = [int(index) for index in rank_op.tx_mapped]
                elif rank_op.tx_blocks:
                    block_indices = [int(index) for index in rank_op.tx_blocks]
                elif schedule_phase.stage in {"FoldIn", "FoldOut"}:
                    block_indices = list(range(len(sizes)))
                else:
                    raise ValueError(
                        f"{algorithm}: action {operation_index} has no tx block metadata"
                    )
                selected_chunks = tuple(
                    chunk_by_index[index]
                    for index in block_indices
                    if index in chunk_by_index
                )
                if not selected_chunks:
                    raise ValueError(f"{algorithm}: action has no non-zero chunk")
                if sum(chunk.logical_size for chunk in selected_chunks) != byte_count:
                    raise ValueError(
                        f"{algorithm}: action byte count does not equal selected chunk sizes"
                    )
                receiver_ops = [
                    candidate
                    for candidate in schedule_phase.rank_ops
                    if int(candidate.rank) == destination
                    and int(candidate.recv_from) == source
                    and int(candidate.rx_bytes) == byte_count
                ]
                if len(receiver_ops) != 1:
                    raise ValueError(
                        f"{algorithm}: action {source}->{destination} has no unique matching receive"
                    )
                receiver = receiver_ops[0]
                if rank_op.tx_mapped is not None and receiver.rx_mapped is not None:
                    if tuple(rank_op.tx_mapped) != tuple(receiver.rx_mapped):
                        raise ValueError(f"{algorithm}: tx/rx mapped block metadata mismatch")
                elif rank_op.tx_blocks and receiver.rx_blocks:
                    if tuple(rank_op.tx_blocks) != tuple(receiver.rx_blocks):
                        raise ValueError(f"{algorithm}: tx/rx block metadata mismatch")
                actions.append(
                    TransferAction(
                        f"{algorithm}:p{phase_index}:a{pair_index}",
                        phase_id,
                        source,
                        destination,
                        tuple(chunk.chunk_id for chunk in selected_chunks),
                        byte_count,
                        operation,
                    )
                )
                pair_index += 1

        projection = [
            (action.source_rank, action.destination_rank, action.transfer_bytes)
            for action in actions
        ]
        if projection != [tuple(int(value) for value in pair) for pair in phase_pairs]:
            raise ValueError(f"{algorithm}: CollectivePlan projection mismatch in phase {phase_index}")
        dependencies = () if phase_index == 0 else (f"p{phase_index - 1}",)
        phase_kind = (
            "ReduceScatter" if algorithm == "ar_fullmesh" and phase_index == 0
            else "AllGather" if algorithm == "ar_fullmesh"
            else schedule.phases[phase_index].stage
        )
        phases.append(
            PhasePlan(
                phase_id=phase_id,
                phase_kind=phase_kind,
                dependencies=dependencies,
                actions=tuple(actions),
                logical_step=phase_index,
            )
        )

    plan = CollectivePlan(
        algorithm_id=algorithm,
        rank_count=rank_count,
        payload_bytes_per_rank=payload_bytes,
        chunks=chunks,
        phases=tuple(phases),
        source_files=tuple(
            str(path)
            for paths in algorithm_source_files(algorithm, repo_root_from_script()).values()
            for path in paths
        ),
    )
    validate_collective_plan(plan)
    return plan


ContributorState = dict[int, dict[str, int]]


def clone_state(state: ContributorState) -> ContributorState:
    return {
        rank: chunks.copy()
        for rank, chunks in state.items()
    }


def initial_state(plan: CollectivePlan) -> ContributorState:
    return {
        rank: {chunk.chunk_id: 1 << rank for chunk in plan.chunks}
        for rank in range(plan.rank_count)
    }


def apply_phase_state(
    state: ContributorState, phase: PhasePlan
) -> ContributorState:
    # Phase actions read the pre-phase state, while only the result needs a copy.
    before = state
    after = clone_state(state)
    for action in phase.actions:
        if action.source_rank not in before or action.destination_rank not in after:
            raise ValueError(f"{action.action_id}: invalid rank")
        for chunk_id in action.chunk_ids:
            if chunk_id not in before[action.source_rank]:
                raise ValueError(f"{action.action_id}: source does not hold {chunk_id}")
            after[action.destination_rank][chunk_id] |= before[action.source_rank][chunk_id]
    return after


def validate_collective_plan(plan: CollectivePlan) -> None:
    phase_ids = [phase.phase_id for phase in plan.phases]
    if len(set(phase_ids)) != len(phase_ids):
        raise ValueError(f"{plan.algorithm_id}: duplicate phase IDs")
    phase_set = set(phase_ids)
    for phase in plan.phases:
        if any(dependency not in phase_set for dependency in phase.dependencies):
            raise ValueError(f"{plan.algorithm_id}: phase has unknown dependency")
        for action in phase.actions:
            if action.phase_id != phase.phase_id:
                raise ValueError(f"{action.action_id}: phase ID mismatch")
            if not action.chunk_ids or action.transfer_bytes <= 0:
                raise ValueError(f"{action.action_id}: empty action")
            if action.source_rank not in range(plan.rank_count) or action.destination_rank not in range(
                plan.rank_count
            ):
                raise ValueError(f"{action.action_id}: rank outside communication domain")
            chunk_sizes = {chunk.chunk_id: chunk.logical_size for chunk in plan.chunks}
            if any(chunk_id not in chunk_sizes for chunk_id in action.chunk_ids):
                raise ValueError(f"{action.action_id}: unknown chunk")
            if sum(chunk_sizes[chunk_id] for chunk_id in action.chunk_ids) != action.transfer_bytes:
                raise ValueError(f"{action.action_id}: transfer_bytes/chunk size mismatch")

    state = initial_state(plan)
    for phase in plan.phases:
        expected = apply_phase_state(state, phase)
        state = expected
    all_ranks = (1 << plan.rank_count) - 1
    for rank in range(plan.rank_count):
        for chunk in plan.chunks:
            if state[rank][chunk.chunk_id] != all_ranks:
                raise ValueError(
                    f"{plan.algorithm_id}: final condition is unreachable for rank {rank}, "
                    f"chunk {chunk.chunk_id}: {state[rank][chunk.chunk_id]:b}"
                )


def parse_rank_nodes(value: str | None) -> list[list[int]] | None:
    if not value:
        return None
    domains: list[list[int]] = []
    for domain in value.split(";"):
        nodes = [int(token.strip()) for token in domain.split(",") if token.strip()]
        if not nodes:
            raise ValueError("--rank-nodes contains an empty domain")
        if len(set(nodes)) != len(nodes):
            raise ValueError("--rank-nodes contains duplicate nodes")
        domains.append(nodes)
    return domains


def infer_spec_value(spec_text: str, name: str) -> str | None:
    match = re.search(
        rf"\b{re.escape(name)}\b\s*[`\s]*[:=]\s*[`\"']?([^\s`,;]+)",
        spec_text,
        re.IGNORECASE,
    )
    return match.group(1).strip("`\"'") if match else None


def infer_algorithm(spec_text: str) -> str:
    values = sorted(
        set(re.findall(r"\bar_(?:fullmesh|ring|nhr_oneshot|nhr|rhd)\b", spec_text.lower()))
    )
    if len(values) != 1:
        raise ValueError("experiment-spec.md must identify exactly one supported algorithm")
    return values[0]


def infer_rank_count(spec_text: str) -> int:
    value = infer_spec_value(spec_text, "comm_domain_size")
    if value is None:
        raise ValueError("experiment-spec.md must provide comm_domain_size or use --ranks")
    result = int(value)
    if result < 1:
        raise ValueError("comm_domain_size must be at least one")
    return result


def infer_payload(spec_text: str) -> int:
    matches = re.findall(
        r"\bdata_size\b`?\s*[:=]\s*`?([0-9]+(?:\.[0-9]+)?\s*[A-Za-z]+)",
        spec_text,
        re.IGNORECASE,
    )
    if not matches:
        raise ValueError("experiment-spec.md must provide data_size or use --bytes-per-rank")
    values = [parse_size_bytes(value) for value in matches]
    if len(set(values)) != 1:
        raise ValueError("experiment-spec.md has multiple data_size values")
    return values[0]


def resolve_rank_domains(
    topology: TopologyModel,
    rank_count: int,
    spec_text: str,
    explicit: str | None,
    rank_mapping: str | None,
) -> tuple[list[list[int]], str, str]:
    explicit_domains = parse_rank_nodes(explicit)
    if explicit_domains is not None:
        if any(len(domain) != rank_count for domain in explicit_domains):
            raise ValueError("every --rank-nodes domain must contain exactly N nodes")
        flat = [node for domain in explicit_domains for node in domain]
        if len(set(flat)) != len(flat):
            raise ValueError("rank domains must not reuse a physical node")
        if any(node not in topology.nodes or topology.nodes[node].node_kind != "DEVICE" for node in flat):
            raise ValueError("--rank-nodes must reference DEVICE nodes")
        return explicit_domains, "explicit", "explicit-rank-map"

    mapping = rank_mapping or infer_spec_value(spec_text, "rank_mapping") or "linear"
    mapping = mapping.strip().lower()
    if mapping not in {"linear", "round-robin"}:
        raise ValueError(f"unsupported rank mapping: {mapping}")
    devices = topology.device_nodes
    if len(devices) % rank_count != 0:
        raise ValueError("DEVICE node count must be divisible by comm_domain_size")
    domain_count = len(devices) // rank_count
    if mapping == "linear":
        domains = [
            devices[index * rank_count : (index + 1) * rank_count]
            for index in range(domain_count)
        ]
    else:
        domains = [
            [devices[domain + index * domain_count] for index in range(rank_count)]
            for domain in range(domain_count)
        ]
    mapping_source = "cli:--rank-mapping" if rank_mapping else "experiment-spec.md/default"
    return domains, mapping_source, mapping


@dataclass
class LinkMatch:
    algorithm: str
    domain_id: int
    phase_id: str
    action_id: str
    chunk_ids: tuple[str, ...]
    link: PhysicalLink
    lane: int
    start_layer: int
    end_layer: int
    raw_link_duration_ns: float
    modeled_duration_ns: float
    forward_delay_ns: float
    forward_steps: int
    critical_path: bool = False


@dataclass
class ActionRuntime:
    action: TransferAction
    domain_id: int
    phase_id: str
    path: tuple[PhysicalLink, ...]
    path_nodes: tuple[int, ...]
    payload: dict[str, int]
    raw_link_durations_ns: tuple[float, ...]
    ten_steps: tuple[int, ...]
    modeled_link_durations_ns: tuple[float, ...]
    forward_steps: tuple[int, ...]
    forward_delays_ns: tuple[float, ...]
    unlock_score: int
    hop_index: int = 0
    ready_layer: int = 0
    start_layer: int | None = None
    finish_layer: int | None = None
    in_flight: bool = False
    matches: list[LinkMatch] = field(default_factory=list)

    def expected_remaining_layers(self) -> int:
        result = 0
        for index in range(self.hop_index, len(self.path)):
            if index > self.hop_index:
                result += self.forward_steps[index]
            result += self.ten_steps[index]
        return result


@dataclass
class PhaseRuntime:
    domain_id: int
    phase: PhasePlan
    qualified_id: str
    dependencies: tuple[str, ...]
    start_layer: int = 0
    finish_layer: int | None = None
    state_before: ContributorState | None = None
    expected_state: ContributorState | None = None
    actual_state: ContributorState | None = None
    actions: list[ActionRuntime] = field(default_factory=list)
    active: bool = False
    completed_actions: int = 0


class TenEvaluator:
    def __init__(
        self,
        plan: CollectivePlan,
        topology: TopologyModel,
        route_policy: RoutePolicy,
        rank_domains: list[list[int]],
        time_quantum_ns: float,
        max_actions: int,
    ) -> None:
        self.plan = plan
        self.topology = topology
        self.route_policy = route_policy
        self.rank_domains = rank_domains
        self.time_quantum_ns = time_quantum_ns
        self.max_actions = max_actions
        self.phase_runtimes: dict[str, PhaseRuntime] = {}
        self.domain_states = {
            domain_id: initial_state(plan) for domain_id in range(len(rank_domains))
        }
        self.link_free_layers = {
            link_id: [0] * link.capacity_slots
            for link_id, link in topology.links.items()
        }
        self.events: list[tuple[int, int, ActionRuntime, int, int, LinkMatch]] = []
        self.pending_ready_actions: list[tuple[int, int, ActionRuntime]] = []
        self.ready_actions_by_link: dict[
            str, list[tuple[tuple[Any, ...], int, ActionRuntime, int]]
        ] = defaultdict(list)
        self.ready_link_heads: list[tuple[tuple[Any, ...], int, str]] = []
        self.published_link_heads: dict[str, tuple[tuple[Any, ...], int]] = {}
        self.event_sequence = 0
        self.ready_sequence = 0
        self.matches: list[LinkMatch] = []
        self.actions: list[ActionRuntime] = []
        self.current_layer = 0
        self._build_phase_runtimes()

    def _build_phase_runtimes(self) -> None:
        total_actions = sum(len(phase.actions) for phase in self.plan.phases) * len(self.rank_domains)
        if total_actions > self.max_actions:
            raise ValueError(
                f"aggregation-required: {total_actions} phase plans exceed --max-actions={self.max_actions}"
            )
        for domain_id, mapping in enumerate(self.rank_domains):
            for phase in self.plan.phases:
                qualified_id = f"d{domain_id}:{phase.phase_id}"
                dependencies = tuple(
                    f"d{domain_id}:{dependency}" for dependency in phase.dependencies
                )
                phase_runtime = PhaseRuntime(domain_id, phase, qualified_id, dependencies)
                self.phase_runtimes[qualified_id] = phase_runtime
                for action in phase.actions:
                    source = mapping[action.source_rank]
                    destination = mapping[action.destination_rank]
                    # traffic.csv carries node destinations without an explicit
                    # destination-port hint, matching the UB primary address.
                    path, _ = self.route_policy.resolve(source, destination, None)
                    path_nodes = (source,) + tuple(link.dst_node for link in path)
                    raw_durations = tuple(
                        link.latency_ns
                        + action.transfer_bytes / link.bandwidth_bytes_per_second * 1e9
                        for link in path
                    )
                    ten_steps = tuple(
                        max(1, math.ceil(raw / self.time_quantum_ns)) for raw in raw_durations
                    )
                    modeled = tuple(steps * self.time_quantum_ns for steps in ten_steps)
                    forward_steps = tuple(
                        math.ceil(
                            self.topology.nodes[path_nodes[index]].forward_delay_ns
                            / self.time_quantum_ns
                        )
                        for index in range(len(path))
                    )
                    forward_delays = tuple(
                        self.topology.nodes[path_nodes[index]].forward_delay_ns
                        for index in range(len(path))
                    )
                    action_runtime = ActionRuntime(
                        action=action,
                        domain_id=domain_id,
                        phase_id=qualified_id,
                        path=path,
                        path_nodes=path_nodes,
                        payload={},
                        raw_link_durations_ns=raw_durations,
                        ten_steps=ten_steps,
                        modeled_link_durations_ns=modeled,
                        forward_steps=forward_steps,
                        forward_delays_ns=forward_delays,
                        unlock_score=0,
                    )
                    phase_runtime.actions.append(action_runtime)
                    self.actions.append(action_runtime)

    def _activate_ready_phases(self) -> bool:
        changed = False
        while True:
            activated = False
            for qualified_id in sorted(self.phase_runtimes):
                phase_runtime = self.phase_runtimes[qualified_id]
                if phase_runtime.active or phase_runtime.finish_layer is not None:
                    continue
                if any(
                    self.phase_runtimes[dependency].finish_layer is None
                    for dependency in phase_runtime.dependencies
                ):
                    continue
                dependency_finish = max(
                    (self.phase_runtimes[dependency].finish_layer or 0)
                    for dependency in phase_runtime.dependencies
                ) if phase_runtime.dependencies else 0
                if dependency_finish > self.current_layer:
                    continue
                phase_runtime.start_layer = dependency_finish
                phase_runtime.state_before = clone_state(self.domain_states[phase_runtime.domain_id])
                phase_runtime.expected_state = apply_phase_state(
                    phase_runtime.state_before, phase_runtime.phase
                )
                phase_runtime.actual_state = clone_state(phase_runtime.state_before)
                for action_runtime in phase_runtime.actions:
                    action = action_runtime.action
                    source_state = phase_runtime.state_before[action.source_rank]
                    action_runtime.payload = {
                        chunk_id: source_state[chunk_id]
                        for chunk_id in action.chunk_ids
                    }
                    action_runtime.unlock_score = sum(
                        (
                            action_runtime.payload[chunk_id]
                            & ~phase_runtime.state_before[action.destination_rank][chunk_id]
                        ).bit_count()
                        for chunk_id in action.chunk_ids
                    )
                    action_runtime.ready_layer = phase_runtime.start_layer
                    self._queue_pending_action(action_runtime)
                phase_runtime.state_before = None
                phase_runtime.active = True
                activated = True
                changed = True
                if not phase_runtime.actions:
                    self._complete_phase(phase_runtime, self.current_layer)
            if not activated:
                break
        return changed

    def _complete_phase(self, phase_runtime: PhaseRuntime, finish_layer: int) -> None:
        if phase_runtime.finish_layer is not None:
            return
        if phase_runtime.expected_state is None or phase_runtime.actual_state is None:
            raise RuntimeError(f"phase {phase_runtime.qualified_id} was not initialized")
        if phase_runtime.actual_state != phase_runtime.expected_state:
            raise ValueError(f"phase postcondition failed: {phase_runtime.qualified_id}")
        phase_runtime.finish_layer = finish_layer
        phase_runtime.active = False
        # The completed phase no longer needs its state snapshots. Keep its
        # actual state as the domain state and release the two validation-only
        # copies before the next phase is activated.
        self.domain_states[phase_runtime.domain_id] = phase_runtime.actual_state
        phase_runtime.state_before = None
        phase_runtime.expected_state = None
        phase_runtime.actual_state = None

    def _complete_action(self, action_runtime: ActionRuntime, finish_layer: int) -> None:
        if action_runtime.finish_layer is not None:
            return
        action_runtime.finish_layer = finish_layer
        phase_runtime = self.phase_runtimes[action_runtime.phase_id]
        if phase_runtime.actual_state is None:
            raise RuntimeError(f"phase state is missing: {phase_runtime.qualified_id}")
        destination = action_runtime.action.destination_rank
        for chunk_id, contributors in action_runtime.payload.items():
            phase_runtime.actual_state[destination][chunk_id] |= contributors
        action_runtime.payload = {}
        phase_runtime.completed_actions += 1
        if phase_runtime.completed_actions == len(phase_runtime.actions):
            self._complete_phase(phase_runtime, finish_layer)

    def _process_events(self) -> None:
        while self.events and self.events[0][0] == self.current_layer:
            _, _, action_runtime, hop_index, _, match = heapq.heappop(self.events)
            action_runtime.hop_index = hop_index + 1
            action_runtime.in_flight = False
            if action_runtime.hop_index >= len(action_runtime.path):
                self._complete_action(action_runtime, self.current_layer)
                for recorded in action_runtime.matches:
                    if recorded.end_layer == self.current_layer:
                        recorded.critical_path = True
            else:
                action_runtime.ready_layer = self.current_layer + action_runtime.forward_steps[
                    action_runtime.hop_index
                ]
                self._queue_pending_action(action_runtime)
            self._publish_ready_link(match.link.link_id)

    def _candidate_key(self, action_runtime: ActionRuntime) -> tuple[Any, ...]:
        return (
            -action_runtime.unlock_score,
            action_runtime.expected_remaining_layers(),
            len(action_runtime.path),
            action_runtime.action.action_id,
        )

    def _queue_pending_action(self, action_runtime: ActionRuntime) -> None:
        self.ready_sequence += 1
        heapq.heappush(
            self.pending_ready_actions,
            (action_runtime.ready_layer, self.ready_sequence, action_runtime),
        )

    def _promote_ready_actions(self) -> None:
        while (
            self.pending_ready_actions
            and self.pending_ready_actions[0][0] <= self.current_layer
        ):
            ready_layer, sequence, action_runtime = heapq.heappop(
                self.pending_ready_actions
            )
            if (
                action_runtime.finish_layer is not None
                or action_runtime.in_flight
                or action_runtime.ready_layer != ready_layer
                or action_runtime.hop_index >= len(action_runtime.path)
            ):
                continue
            link = action_runtime.path[action_runtime.hop_index]
            heapq.heappush(
                self.ready_actions_by_link[link.link_id],
                (
                    self._candidate_key(action_runtime),
                    sequence,
                    action_runtime,
                    action_runtime.hop_index,
                ),
            )
            self._publish_ready_link(link.link_id)

    def _publish_ready_link(self, link_id: str) -> None:
        candidates = self.ready_actions_by_link.get(link_id)
        if not candidates:
            return
        candidate_key, sequence, _, _ = candidates[0]
        head = (candidate_key, sequence)
        if self.published_link_heads.get(link_id) == head:
            return
        self.published_link_heads[link_id] = head
        heapq.heappush(self.ready_link_heads, (candidate_key, sequence, link_id))

    def _start_ready_hop(self, action_runtime: ActionRuntime) -> bool:
        """Start one ready hop using the same deterministic lane policy."""
        link = action_runtime.path[action_runtime.hop_index]
        lanes = self.link_free_layers[link.link_id]
        available = [lane for lane, free in enumerate(lanes) if free <= self.current_layer]
        if not available:
            return False
        lane = min(available)
        start_layer = self.current_layer
        end_layer = start_layer + action_runtime.ten_steps[action_runtime.hop_index]
        lanes[lane] = end_layer
        raw_duration = action_runtime.raw_link_durations_ns[action_runtime.hop_index]
        modeled_duration = action_runtime.modeled_link_durations_ns[action_runtime.hop_index]
        forward_steps = (
            action_runtime.forward_steps[action_runtime.hop_index]
            if action_runtime.hop_index > 0
            else 0
        )
        forward_delay = (
            action_runtime.forward_delays_ns[action_runtime.hop_index]
            if action_runtime.hop_index > 0
            else 0.0
        )
        match = LinkMatch(
            algorithm=self.plan.algorithm_id,
            domain_id=action_runtime.domain_id,
            phase_id=action_runtime.phase_id,
            action_id=action_runtime.action.action_id,
            chunk_ids=action_runtime.action.chunk_ids,
            link=link,
            lane=lane,
            start_layer=start_layer,
            end_layer=end_layer,
            raw_link_duration_ns=raw_duration,
            modeled_duration_ns=modeled_duration,
            forward_delay_ns=forward_delay,
            forward_steps=forward_steps,
        )
        action_runtime.matches.append(match)
        self.matches.append(match)
        action_runtime.in_flight = True
        if action_runtime.start_layer is None:
            action_runtime.start_layer = start_layer
        self.event_sequence += 1
        heapq.heappush(
            self.events,
            (
                end_layer,
                self.event_sequence,
                action_runtime,
                action_runtime.hop_index,
                lane,
                match,
            ),
        )
        return True

    def _schedule_ready_hops(self) -> bool:
        self._promote_ready_actions()
        started = False
        while self.ready_link_heads:
            candidate_key, sequence, link_id = heapq.heappop(self.ready_link_heads)
            head = (candidate_key, sequence)
            if self.published_link_heads.get(link_id) != head:
                continue
            del self.published_link_heads[link_id]
            lanes = self.link_free_layers[link_id]
            candidates = self.ready_actions_by_link[link_id]
            if not candidates:
                continue
            head_key, head_sequence, _, _ = candidates[0]
            if (head_key, head_sequence) != head:
                self._publish_ready_link(link_id)
                continue
            available = sum(free <= self.current_layer for free in lanes)
            if not available:
                continue
            _, _, action_runtime, hop_index = heapq.heappop(candidates)
            if (
                action_runtime.finish_layer is not None
                or action_runtime.in_flight
                or action_runtime.hop_index != hop_index
                or action_runtime.ready_layer > self.current_layer
            ):
                self._publish_ready_link(link_id)
                continue
            if not self._start_ready_hop(action_runtime):
                self._publish_ready_link(link_id)
                continue
            self._publish_ready_link(link_id)
            started = True
        return started

    def _next_layer(self) -> int:
        candidates: list[int] = []
        if self.events:
            candidates.append(self.events[0][0])
        if self.pending_ready_actions:
            next_ready_layer = self.pending_ready_actions[0][0]
            if next_ready_layer > self.current_layer:
                candidates.append(next_ready_layer)
        if not candidates:
            pending = [
                phase.qualified_id
                for phase in self.phase_runtimes.values()
                if phase.finish_layer is None
            ]
            raise RuntimeError(f"TEN evaluator deadlocked at layer {self.current_layer}: {pending}")
        next_layer = min(candidates)
        if next_layer <= self.current_layer:
            raise RuntimeError("TEN evaluator failed to advance time")
        return next_layer

    def evaluate(self) -> dict[str, Any]:
        if not self.plan.phases:
            return {
                "algorithm": self.plan.algorithm_id,
                "status": "completed",
                "total_time_layers": 0,
                "total_time_ns": 0.0,
                "phase_results": [],
                "matches": [],
                "actions": [],
                "critical_phase_path": [],
            }
        while any(phase.finish_layer is None for phase in self.phase_runtimes.values()):
            self._activate_ready_phases()
            self._process_events()
            self._activate_ready_phases()
            self._schedule_ready_hops()
            if all(phase.finish_layer is not None for phase in self.phase_runtimes.values()):
                break
            self.current_layer = self._next_layer()

        completed_phases = [phase for phase in self.phase_runtimes.values() if phase.finish_layer is not None]
        total_layers = max((phase.finish_layer or 0 for phase in completed_phases), default=0)
        critical = max(completed_phases, key=lambda phase: (phase.finish_layer or 0, phase.qualified_id))
        critical_path: list[str] = []
        current: PhaseRuntime | None = critical
        while current is not None:
            critical_path.append(current.qualified_id)
            parents = [self.phase_runtimes[dependency] for dependency in current.dependencies]
            current = (
                max(parents, key=lambda phase: (phase.finish_layer or 0, phase.qualified_id))
                if parents
                else None
            )
        critical_path.reverse()
        for phase_id in critical_path:
            for match in self.matches:
                if match.phase_id == phase_id:
                    match.critical_path = True
        phase_results = []
        for phase in sorted(completed_phases, key=lambda item: item.qualified_id):
            phase_results.append(
                {
                    "algorithm": self.plan.algorithm_id,
                    "domainId": phase.domain_id,
                    "phaseId": phase.qualified_id,
                    "phaseKind": phase.phase.phase_kind,
                    "dependencies": " ".join(phase.dependencies),
                    "readyTimeLayer": phase.start_layer,
                    "readyTimeNs": phase.start_layer * self.time_quantum_ns,
                    "phaseTimeLayers": (phase.finish_layer or 0) - phase.start_layer,
                    "phaseTimeNs": ((phase.finish_layer or 0) - phase.start_layer) * self.time_quantum_ns,
                    "finishTimeLayer": phase.finish_layer or 0,
                    "finishTimeNs": (phase.finish_layer or 0) * self.time_quantum_ns,
                    "actionCount": len(phase.actions),
                    "status": "completed",
                }
            )
        return {
            "algorithm": self.plan.algorithm_id,
            "status": "completed",
            "total_time_layers": total_layers,
            "total_time_ns": total_layers * self.time_quantum_ns,
            "phase_results": phase_results,
            "matches": self.matches,
            "actions": self.actions,
            "critical_phase_path": critical_path,
        }


def csv_value(value: Any) -> Any:
    if isinstance(value, (tuple, list, set)):
        return " ".join(str(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    return value


def write_rows(path: Path, fieldnames: list[str], rows: Iterable[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: csv_value(row.get(field, "")) for field in fieldnames})


def rank_completed_results(
    results: Iterable[dict[str, Any]],
    identity_key: str = "algorithm",
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    successful = sorted(
        (result for result in results if result["status"] == "completed"),
        key=lambda result: (
            result["total_time_ns"],
            result.get("algorithm", ""),
            result.get("case_id", ""),
        ),
    )
    ranks: dict[str, int] = {}
    previous_time: Any = None
    current_rank = 0
    for position, result in enumerate(successful, start=1):
        total_time = result["total_time_ns"]
        if position == 1 or total_time != previous_time:
            current_rank = position
        ranks[result[identity_key]] = current_rank
        previous_time = total_time
    return successful, ranks


def aggregate_link_results(
    result: dict[str, Any], plan: CollectivePlan
) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str], list[LinkMatch]] = defaultdict(list)
    for match in result["matches"]:
        groups[(match.phase_id, match.link.link_id, str(match.domain_id))].append(match)
    action_bytes = {
        action.action_id: action.transfer_bytes
        for phase in plan.phases
        for action in phase.actions
    }
    rows: list[dict[str, Any]] = []
    for (phase_id, resource_id, domain_id), matches in sorted(groups.items()):
        first = matches[0]
        occupied_layers = sum(match.end_layer - match.start_layer for match in matches)
        logical_bytes = sum(action_bytes[match.action_id] for match in matches)
        rows.append(
            {
                "algorithm": result["algorithm"],
                "domainId": int(domain_id),
                "phaseId": phase_id,
                "resourceId": resource_id,
                "srcNode": first.link.src_node,
                "dstNode": first.link.dst_node,
                "bandwidthBytesPerSecond": first.link.bandwidth_bytes_per_second,
                "logicalBytes": logical_bytes,
                "occupiedLayers": occupied_layers,
                "rawLinkDuration": sum(match.raw_link_duration_ns for match in matches),
                "tenSteps": sum(match.end_layer - match.start_layer for match in matches),
                "modeledDuration": sum(match.modeled_duration_ns for match in matches),
                "quantizationError": sum(
                    match.modeled_duration_ns - match.raw_link_duration_ns for match in matches
                ),
                "serializationTime": sum(
                    action_bytes[match.action_id]
                    / match.link.bandwidth_bytes_per_second
                    * 1e9
                    for match in matches
                ),
                "capacitySlots": first.link.capacity_slots,
                "forwardDelay": 0.0,
                "forwardDelaySteps": 0,
                "criticalPathContribution": sum(
                    match.modeled_duration_ns for match in matches if match.critical_path
                ),
                "bottleneck": False,
                "startLayer": min(match.start_layer for match in matches),
                "endLayer": max(match.end_layer for match in matches),
            }
        )
    for phase_id in {row["phaseId"] for row in rows}:
        phase_rows = [row for row in rows if row["phaseId"] == phase_id]
        maximum = max(row["occupiedLayers"] for row in phase_rows)
        for row in phase_rows:
            row["bottleneck"] = row["occupiedLayers"] == maximum
    return rows


def build_action_rows(
    result: dict[str, Any], plan: CollectivePlan, time_quantum_ns: float
) -> list[dict[str, Any]]:
    action_map = {action.action_id: action for action in plan.phases for action in action.actions}
    rows: list[dict[str, Any]] = []
    for runtime in sorted(result["actions"], key=lambda item: (item.domain_id, item.action.action_id)):
        if runtime.finish_layer is None or runtime.start_layer is None:
            continue
        raw = sum(runtime.raw_link_durations_ns) + sum(
            runtime.forward_delays_ns[index]
            for index in range(1, len(runtime.path))
        )
        modeled = sum(runtime.modeled_link_durations_ns) + sum(
            runtime.forward_steps[index] * time_quantum_ns
            for index in range(1, len(runtime.path))
        )
        action = action_map[runtime.action.action_id]
        rows.append(
            {
                "algorithm": result["algorithm"],
                "domainId": runtime.domain_id,
                "phaseId": runtime.phase_id,
                "actionId": action.action_id,
                "sourceRank": action.source_rank,
                "destinationRank": action.destination_rank,
                "sourceNode": runtime.path_nodes[0],
                "destinationNode": runtime.path_nodes[-1],
                "chunkIds": action.chunk_ids,
                "transferBytes": action.transfer_bytes,
                "operation": action.operation,
                "routeLinkIds": tuple(link.link_id for link in runtime.path),
                "startLayer": runtime.start_layer,
                "finishLayer": runtime.finish_layer,
                "startTimeNs": runtime.start_layer * time_quantum_ns,
                "finishTimeNs": runtime.finish_layer * time_quantum_ns,
                "rawPathDuration": raw,
                "modeledPathDuration": modeled,
                "forwardDelay": sum(runtime.forward_delays_ns[1:]),
                "forwardDelaySteps": sum(runtime.forward_steps[1:]),
                "status": "completed",
            }
        )
    return rows


def summarize_phase_metrics(result: dict[str, Any]) -> int:
    """Add compact phase metrics without materializing action/link rows."""
    phase_bytes: dict[str, int] = defaultdict(int)
    phase_chunks: dict[str, set[str]] = defaultdict(set)
    completed_action_count = 0
    for runtime in result.get("actions", []):
        if runtime.finish_layer is None or runtime.start_layer is None:
            continue
        completed_action_count += 1
        phase_bytes[runtime.phase_id] += runtime.action.transfer_bytes
        phase_chunks[runtime.phase_id].update(runtime.action.chunk_ids)

    occupied_by_link: dict[tuple[str, str, int], int] = defaultdict(int)
    for match in result.get("matches", []):
        occupied_by_link[(match.phase_id, match.link.link_id, match.domain_id)] += (
            match.end_layer - match.start_layer
        )
    maximum_by_phase: dict[str, int] = defaultdict(int)
    for (phase_id, _, _), occupied_layers in occupied_by_link.items():
        maximum_by_phase[phase_id] = max(maximum_by_phase[phase_id], occupied_layers)
    bottleneck_count_by_phase: dict[str, int] = defaultdict(int)
    for (phase_id, _, _), occupied_layers in occupied_by_link.items():
        if occupied_layers == maximum_by_phase[phase_id]:
            bottleneck_count_by_phase[phase_id] += 1

    for phase_row in result["phase_results"]:
        phase_id = phase_row["phaseId"]
        phase_row["logicalBytes"] = phase_bytes[phase_id]
        phase_row["chunkCount"] = len(phase_chunks[phase_id])
        phase_row["criticalResourceCount"] = bottleneck_count_by_phase[phase_id]
    return completed_action_count


def compact_path_distribution(results: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Return path counts and byte-load statistics without retaining path lists."""
    link_loads: dict[str, int] = defaultdict(int)
    source_destination_pairs: set[tuple[int, int]] = set()
    for result in results:
        if result.get("status") != "completed":
            continue
        for runtime in result.get("actions", []):
            if runtime.finish_layer is None or runtime.start_layer is None or not runtime.path:
                continue
            source_destination_pairs.add((runtime.path_nodes[0], runtime.path_nodes[-1]))
            for link in runtime.path:
                link_loads[link.link_id] += runtime.action.transfer_bytes

    byte_loads = list(link_loads.values())
    return {
        "used_physical_link_count": len(link_loads),
        "source_destination_pair_count": len(source_destination_pairs),
        "logical_byte_load": {
            "minimum": min(byte_loads, default=0),
            "maximum": max(byte_loads, default=0),
            "mean": sum(byte_loads) / len(byte_loads) if byte_loads else 0.0,
        },
    }


def algorithm_result_payload(
    result: dict[str, Any],
    plan: CollectivePlan,
    time_quantum_ns: float,
    output_profile: str = DEFAULT_OUTPUT_PROFILE,
) -> dict[str, Any]:
    if output_profile not in OUTPUT_PROFILES:
        raise ValueError(f"unsupported output profile: {output_profile}")
    action_rows: list[dict[str, Any]] = []
    link_rows: list[dict[str, Any]] = []
    if output_profile == "debug":
        action_rows = build_action_rows(result, plan, time_quantum_ns)
        link_rows = aggregate_link_results(result, plan)
    action_count = summarize_phase_metrics(result)
    return {
        "algorithm": result["algorithm"],
        "status": result["status"],
        "total_time_layers": result["total_time_layers"],
        "total_time_ns": result["total_time_ns"],
        "phase_count": len(result["phase_results"]),
        "action_count": action_count,
        "phase_results": result["phase_results"],
        "action_results": action_rows,
        "link_results": link_rows,
        "critical_phase_path": result["critical_phase_path"],
        "error": result.get("error"),
    }


def routing_context_manifest(context: CaseRoutingContext) -> dict[str, Any]:
    return {
        "mode": context.routing_mode,
        "mode_source": context.routing_mode_source,
        "routing_algorithm": context.routing_algorithm,
        "priority": context.priority,
        "priority_source": context.priority_source,
        "use_shortest_paths": context.use_shortest_paths,
        "use_shortest_paths_sources": context.shortest_path_sources,
        "packet_spray": context.use_packet_spray,
        "packet_spray_sources": context.packet_spray_sources,
        "transport_mode": context.transport_mode,
        "transport_port_dependent": context.transport_port_dependent,
        "workload_op_types": context.workload_op_types,
        "traffic_task_count": context.traffic_task_count,
        "routing_mode_override": context.routing_mode_override,
        "priority_override": context.priority_override,
        "primary_destination": "destination_port=None",
        "hash_algorithm": "ns3-compatible Hash64 (Murmur3 x86_128)",
        "hash_key_fields": (
            "sip",
            "dip",
            "priority",
            "local_switch_salt",
        ),
        "hash_serialization": "ns3-compatible fixed-zero transport slots",
        "candidate_order": "sorted_unique_shortest_ports",
        "routing_decision_scope": "per-switch-hop",
        "path_cache_scope": "complete-physical-path",
        "multipath": False,
        "hash_or_packet_spray": True,
    }


def compact_routing_context(context: CaseRoutingContext) -> dict[str, Any]:
    return {
        "mode": context.routing_mode,
        "routing_algorithm": context.routing_algorithm,
        "priority": context.priority,
        "use_shortest_paths": context.use_shortest_paths,
        "packet_spray": context.use_packet_spray,
        "transport_mode": context.transport_mode,
        "transport_port_dependent": context.transport_port_dependent,
        "workload_op_types": context.workload_op_types,
    }


def compact_route_statistics(statistics: dict[str, int]) -> dict[str, int]:
    keys = (
        "resolve_calls",
        "cache_hits",
        "hash_path_builds",
        "hash_hop_decisions",
        "path_cache_size",
    )
    return {key: statistics.get(key, 0) for key in keys}


def write_debug_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def path_distribution_summary(results: Iterable[dict[str, Any]]) -> dict[str, Any]:
    link_loads: dict[str, dict[str, int]] = defaultdict(
        lambda: {"action_count": 0, "logical_bytes": 0}
    )
    paths: dict[tuple[int, int], set[tuple[str, ...]]] = defaultdict(set)
    for result in results:
        if result.get("status") != "completed":
            continue
        for action in result.get("action_results", []):
            route = tuple(action["routeLinkIds"])
            paths[(action["sourceNode"], action["destinationNode"])].add(route)
            for link_id in route:
                link_loads[link_id]["action_count"] += 1
                link_loads[link_id]["logical_bytes"] += int(action["transferBytes"])

    byte_loads = [load["logical_bytes"] for load in link_loads.values()]
    source_destination_paths = [
        {
            "source_node": source,
            "destination_node": destination,
            "route_link_ids": [list(route) for route in sorted(routes)],
        }
        for (source, destination), routes in sorted(paths.items())
    ]
    return {
        "used_physical_link_count": len(link_loads),
        "source_destination_pair_count": len(source_destination_paths),
        "link_loads": [
            {"link_id": link_id, **load}
            for link_id, load in sorted(link_loads.items())
        ],
        "logical_byte_load": {
            "minimum": min(byte_loads, default=0),
            "maximum": max(byte_loads, default=0),
            "mean": sum(byte_loads) / len(byte_loads) if byte_loads else 0.0,
        },
        "source_destination_paths": source_destination_paths,
    }


def resolve_case_algorithm(args: argparse.Namespace, spec_text: str) -> str:
    if args.ten_algorithm and args.algo != "auto":
        raise ValueError("use only one of --algorithm and --algo")
    requested = args.ten_algorithm or args.algo
    inferred = None
    if spec_text:
        try:
            inferred = infer_algorithm(spec_text)
        except ValueError:
            if requested == "auto":
                raise
    if requested == "auto":
        if inferred is None:
            raise ValueError("--algo auto requires experiment-spec.md to identify one algorithm")
        return inferred
    if requested not in SUPPORTED_ALGORITHMS:
        raise ValueError(f"supported algorithms: {', '.join(SUPPORTED_ALGORITHMS)}")
    if inferred is not None and inferred != requested:
        raise ValueError(
            f"requested algorithm {requested} conflicts with experiment-spec.md algorithm {inferred}"
        )
    return requested


def _failed_result(algorithm: str, error: str) -> dict[str, Any]:
    return {
        "algorithm": algorithm,
        "status": "failed",
        "error": error,
        "total_time_layers": None,
        "total_time_ns": None,
        "phase_count": 0,
        "action_count": 0,
        "phase_results": [],
        "action_results": [],
        "link_results": [],
        "critical_phase_path": [],
    }


def _run_single_case(args: argparse.Namespace, case_dir: Path, output_dir: Path) -> dict[str, Any]:
    if args.output_profile not in OUTPUT_PROFILES:
        raise ValueError(f"unsupported output profile: {args.output_profile}")
    case_dir = case_dir.resolve()
    spec_path = case_dir / "experiment-spec.md"
    spec_text = spec_path.read_text(encoding="utf-8", errors="ignore") if spec_path.is_file() else ""
    rank_count = args.ranks if args.ranks is not None else infer_rank_count(spec_text)
    payload_bytes = args.bytes_per_rank if args.bytes_per_rank is not None else infer_payload(spec_text)
    if rank_count < 1 or payload_bytes <= 0:
        raise ValueError("rank count and payload must be positive")
    if args.time_quantum_ns <= 0:
        raise ValueError("time quantum must be greater than zero")
    if args.capacity_slots <= 0:
        raise ValueError("capacity_slots must be positive")
    routing_context = resolve_case_routing_context(
        case_dir,
        routing_mode_override=args.routing_mode,
        priority_override=args.routing_priority,
    )
    topology = load_topology(case_dir, args.capacity_slots)
    route_policy = RoutePolicy(
        topology,
        load_route_rules(case_dir),
        routing_context,
    )
    rank_domains, mapping_source, mapping_id = resolve_rank_domains(
        topology,
        rank_count,
        spec_text,
        args.rank_nodes,
        args.rank_mapping,
    )
    algorithm = resolve_case_algorithm(args, spec_text)
    algorithms = [algorithm]
    root = repo_root_from_script()
    raw_results: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    try:
        plan = build_collective_plan(algorithm, rank_count, payload_bytes)
        evaluator = TenEvaluator(
            plan,
            topology,
            route_policy,
            rank_domains,
            args.time_quantum_ns,
            args.max_actions,
        )
        raw_result = evaluator.evaluate()
        raw_results.append(raw_result)
        results.append(
            algorithm_result_payload(
                raw_result,
                plan,
                args.time_quantum_ns,
                args.output_profile,
            )
        )
    except (FileNotFoundError, RuntimeError, ValueError, KeyError, ImportError) as error:
        failures.append({"algorithm": algorithm, "error": str(error)})
        results.append(_failed_result(algorithm, str(error)))

    output_dir.mkdir(parents=True, exist_ok=True)
    route_statistics = route_policy.statistics()
    compact_paths = compact_path_distribution(raw_results)
    diagnostics_artifact = (
        "debug/ten_diagnostics.json" if args.output_profile == "debug" else None
    )
    if args.output_profile == "summary":
        stale_diagnostics = output_dir / "debug" / "ten_diagnostics.json"
        if stale_diagnostics.is_file():
            stale_diagnostics.unlink()
        try:
            (output_dir / "debug").rmdir()
        except OSError:
            pass
    manifest = {
        "schema_version": 4,
        "artifact": "ten_phase_model_manifest",
        "output_profile": args.output_profile,
        "model": "ub-hash-aware-coarse-prediction",
        "base_evaluator": "paper-ten-phase-dag",
        "algorithms": algorithms,
        "case_dir": str(case_dir),
        "rank_count": rank_count,
        "payload_bytes_per_rank": payload_bytes,
        "rank_mapping_source": mapping_source,
        "rank_mapping_id": mapping_id,
        "route_policy": compact_routing_context(routing_context),
        "route_statistics": compact_route_statistics(route_statistics),
        "path_distribution_summary": compact_paths,
        "time_quantum_ns": args.time_quantum_ns,
        "capacity_slots_default": args.capacity_slots,
        "model_policy": {
            "forward_delay_scope": "intermediate-forwarding-nodes-only",
            "forward_delay_quantization": "ceil",
            "forwarding_mode": "action-store-and-forward",
            "intermediate_buffer_model": "unbounded",
            "ten_rounding": "ceil",
        },
        "diagnostics_artifact": diagnostics_artifact,
    }
    (output_dir / "ten_phase_model_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    if args.output_profile == "debug":
        source_manifest = {
            algorithm: source_file_manifest(algorithm, root) for algorithm in algorithms
        }
        detailed_path_distribution = path_distribution_summary(results)
        detailed_manifest = {
            "schema_version": 3,
            "artifact": "ten_diagnostics_manifest",
            "model": "ub-hash-aware-coarse-prediction",
            "base_evaluator": "paper-ten-phase-dag",
            "algorithms": algorithms,
            "algorithm_source_files": source_manifest,
            "case_dir": str(case_dir),
            "topology_files": {
                "node": str(case_dir / "node.csv"),
                "topology": str(case_dir / "topology.csv"),
                "routing_table": str(case_dir / "routing_table.csv")
                if (case_dir / "routing_table.csv").is_file()
                else None,
                "network_attributes": str(case_dir / "network_attribute.txt"),
                "traffic": str(case_dir / "traffic.csv"),
            },
            "rank_count": rank_count,
            "payload_bytes_per_rank": payload_bytes,
            "rank_domains": rank_domains,
            "rank_mapping_source": mapping_source,
            "rank_mapping_id": mapping_id,
            "route_policy": routing_context_manifest(routing_context),
            "route_statistics": route_statistics,
            "path_distribution": detailed_path_distribution,
            "time_quantum_ns": args.time_quantum_ns,
            "capacity_slots_default": args.capacity_slots,
            "forward_delay_scope": "intermediate-forwarding-nodes-only",
            "forward_delay_quantization": "ceil",
            "forwarding_mode": "action-store-and-forward",
            "intermediate_buffer_model": "unbounded",
            "ten_rounding": "ceil",
            "phase_schedule_policy": [
                "max_remaining_postcondition_unlocks",
                "shorter_estimated_completion",
                "lower_physical_path_cost",
                "stable_action_id",
            ],
            "excluded_costs": [
                "UB ACK and transport completion",
                "packetization and MTU",
                "cut-through and byte-level pipeline",
                "allocationDelay",
                "traffic.csv delay unless an explicit release-offset model is added",
                "transport-port-dependent HASH",
                "packet spray and adaptive routing",
                "VOQ, flow control, switch arbitration, and dynamic queue feedback",
            ],
        }
        write_debug_json(
            output_dir / diagnostics_artifact,
            {
                "schema_version": 1,
                "artifact": "ten_diagnostics",
                "manifest": detailed_manifest,
                "algorithm_results": [
                    {
                        "algorithm": result["algorithm"],
                        "status": result["status"],
                        "total_time_layers": result["total_time_layers"],
                        "total_time_ns": result["total_time_ns"],
                        "phase_results": result["phase_results"],
                        "action_results": result["action_results"],
                        "link_results": result["link_results"],
                        "critical_phase_path": result["critical_phase_path"],
                        "error": result.get("error"),
                    }
                    for result in results
                ],
            },
        )

    summary = {
        "schema_version": 4,
        "artifact": "ten_theory_summary",
        "output_profile": args.output_profile,
        "model": "ub-hash-aware-coarse-prediction",
        "base_evaluator": "paper-ten-phase-dag",
        "case": {
            "case_id": case_dir.name,
            "topology_id": case_dir.name.split("__", 1)[0],
            "rank_count": rank_count,
            "payload_bytes": payload_bytes,
        },
        "model_parameters": {
            "time_quantum_ns": args.time_quantum_ns,
            "capacity_slots": args.capacity_slots,
        },
        "routing": compact_routing_context(routing_context),
        "structure": {
            "traffic_task_count": routing_context.traffic_task_count,
            "used_physical_link_count": compact_paths["used_physical_link_count"],
            "source_destination_pair_count": compact_paths["source_destination_pair_count"],
            "logical_byte_load": compact_paths["logical_byte_load"],
        },
        "route_statistics": compact_route_statistics(route_statistics),
        "algorithm_count": len(algorithms),
        "completed_algorithm_count": sum(result["status"] == "completed" for result in results),
        "failed_algorithm_count": len(failures),
        "diagnostics_artifact": diagnostics_artifact,
        "results": [
            {
                "algorithm": result["algorithm"],
                "status": result["status"],
                "total_time_layers": result["total_time_layers"],
                "total_time_ns": result["total_time_ns"],
                "phase_count": result["phase_count"],
                "action_count": result["action_count"],
                "critical_phase_path": result["critical_phase_path"],
                "error": result.get("error"),
            }
            for result in results
        ],
        "failures": failures,
    }
    (output_dir / "ten_theory_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    phase_rows = [
        {
            "algorithm": row["algorithm"],
            "domain_id": row["domainId"],
            "phase_id": row["phaseId"],
            "phase_kind": row["phaseKind"],
            "dependencies": row["dependencies"],
            "ready_time_ns": row["readyTimeNs"],
            "phase_time_ns": row["phaseTimeNs"],
            "finish_time_ns": row["finishTimeNs"],
            "action_count": row["actionCount"],
            "chunk_count": row.get("chunkCount", 0),
            "logical_bytes": row.get("logicalBytes", 0),
            "status": row["status"],
        }
        for result in results
        for row in result.get("phase_results", [])
    ]
    write_rows(output_dir / "ten_phase_results.csv", PHASE_RESULT_FIELDS, phase_rows)

    return {
        "case_id": case_dir.name,
        "case_dir": str(case_dir),
        "case_output_dir": str(output_dir),
        "algorithm": algorithm,
        "result": results[0],
        "failures": failures,
    }


def resolve_case_dirs(args: argparse.Namespace) -> list[Path]:
    values = args.case_dirs if args.case_dirs else ([args.case_dir] if args.case_dir else [])
    if not values:
        raise ValueError("--case-dir or --case-dirs is required for phase-dag mode")
    case_dirs = [Path(value).resolve() for value in values]
    if len(case_dirs) > 1 and len(set(case_dirs)) != len(case_dirs):
        raise ValueError("--case-dirs contains duplicate case directories")
    if args.case_dirs is not None and len(case_dirs) < 2:
        raise ValueError("--case-dirs requires at least two case directories")
    return case_dirs


def _case_algorithm_hint(args: argparse.Namespace, case_dir: Path) -> str:
    spec_path = case_dir / "experiment-spec.md"
    if spec_path.is_file():
        try:
            return infer_algorithm(spec_path.read_text(encoding="utf-8", errors="ignore"))
        except ValueError:
            pass
    if args.ten_algorithm in SUPPORTED_ALGORITHMS:
        return args.ten_algorithm
    if args.algo in SUPPORTED_ALGORITHMS:
        return args.algo
    return ""


def _write_failed_case_outputs(
    args: argparse.Namespace,
    case_dir: Path,
    output_dir: Path,
    algorithm: str,
    error: str,
) -> dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    failed = _failed_result(algorithm, error)
    summary = {
        "schema_version": 4,
        "artifact": "ten_theory_summary",
        "output_profile": args.output_profile,
        "model": "ub-hash-aware-coarse-prediction",
        "base_evaluator": "paper-ten-phase-dag",
        "case": {
            "case_id": case_dir.name,
            "topology_id": case_dir.name.split("__", 1)[0],
        },
        "algorithm": algorithm,
        "status": "failed",
        "error": error,
        "results": [failed],
    }
    (output_dir / "ten_theory_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    manifest = {
        "schema_version": 4,
        "artifact": "ten_phase_model_manifest",
        "output_profile": args.output_profile,
        "model": "ub-hash-aware-coarse-prediction",
        "base_evaluator": "paper-ten-phase-dag",
        "case_dir": str(case_dir),
        "algorithm": algorithm,
        "status": "failed",
        "error": error,
    }
    (output_dir / "ten_phase_model_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    write_rows(
        output_dir / "ten_phase_results.csv",
        PHASE_RESULT_FIELDS,
        [],
    )
    return {
        "case_id": case_dir.name,
        "case_dir": str(case_dir),
        "case_output_dir": str(output_dir),
        "algorithm": algorithm,
        "result": failed,
        "failures": [{"algorithm": algorithm, "error": error}],
    }


def _rank_group_records(records: list[dict[str, Any]]) -> dict[str, int]:
    results = [
        {**record["result"], "case_id": record["case_id"]}
        for record in records
    ]
    _, ranks = rank_completed_results(results, identity_key="case_id")
    return ranks


def write_group_ranking_outputs(
    output_dir: Path, records: list[dict[str, Any]]
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    ranks = _rank_group_records(records)
    rows = [
        {
            "case_id": record["case_id"],
            "case_dir": record["case_dir"],
            "case_output_dir": record["case_output_dir"],
            "algorithm": record["algorithm"],
            "total_time_ns": record["result"]["total_time_ns"],
            "rank": ranks.get(record["case_id"], ""),
            "status": record["result"]["status"],
            "error": record["result"].get("error", ""),
        }
        for record in records
    ]
    fields = [
        "case_id",
        "case_dir",
        "case_output_dir",
        "algorithm",
        "total_time_ns",
        "rank",
        "status",
        "error",
    ]
    write_rows(output_dir / "ten_algorithm_ranking.csv", fields, rows)
    completed_count = sum(row["status"] == "completed" for row in rows)
    failed_count = len(rows) - completed_count
    ranking_status = (
        "complete" if failed_count == 0 else "partial" if completed_count else "failed"
    )
    payload = {
        "schema_version": 1,
        "artifact": "ten_algorithm_ranking",
        "model": "ub-hash-aware-coarse-prediction",
        "base_evaluator": "paper-ten-phase-dag",
        "mode": "phase-dag",
        "ranking_status": ranking_status,
        "case_count": len(rows),
        "completed_case_count": completed_count,
        "failed_case_count": failed_count,
        "results": rows,
    }
    (output_dir / "ten_algorithm_ranking.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def run_phase_dag(
    args: argparse.Namespace,
    output_dir: Path,
    case_dirs: list[Path] | None = None,
) -> list[dict[str, Any]]:
    case_dirs = case_dirs or resolve_case_dirs(args)
    if len(case_dirs) == 1:
        record = _run_single_case(args, case_dirs[0], output_dir)
        if record["failures"]:
            raise ValueError("case evaluation failed; see ten_theory_summary.json")
        return [record]

    if args.ten_algorithm or args.algo != "auto":
        raise ValueError(
            "multi-case phase-dag requires --algo auto; each case supplies its own algorithm"
        )
    records: list[dict[str, Any]] = []
    for case_dir in case_dirs:
        case_output_dir = case_dir / "output"
        try:
            record = _run_single_case(args, case_dir, case_output_dir)
        except (
            FileNotFoundError,
            ImportError,
            KeyError,
            RuntimeError,
            ValueError,
        ) as error:
            record = _write_failed_case_outputs(
                args,
                case_dir,
                case_output_dir,
                _case_algorithm_hint(args, case_dir),
                str(error),
            )
        records.append(record)

    write_group_ranking_outputs(output_dir, records)
    if any(record["result"]["status"] != "completed" for record in records):
        raise ValueError("one or more cases failed; see ten_algorithm_ranking.csv")
    return records


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the independent paper-TEN phase-DAG AllReduce evaluator."
    )
    case_group = parser.add_mutually_exclusive_group()
    case_group.add_argument("--case-dir", help="One prepared case directory")
    case_group.add_argument(
        "--case-dirs",
        nargs="+",
        help="At least two prepared case directories for algorithm ranking",
    )
    parser.add_argument(
        "--mode",
        required=True,
        choices=("phase-dag",),
        help="Run the topology-aware TEN phase-DAG evaluator.",
    )
    parser.add_argument(
        "--algorithm",
        dest="ten_algorithm",
        help="Single-case algorithm override; do not use with --case-dirs",
    )
    parser.add_argument("--algo", default="auto", choices=("auto", *SUPPORTED_ALGORITHMS))
    parser.add_argument("--ranks", type=int)
    parser.add_argument("--bytes-per-rank", type=parse_size_bytes, dest="bytes_per_rank")
    parser.add_argument(
        "--time-quantum",
        type=parse_time_ns,
        dest="time_quantum_ns",
        default=1.0,
        help="TEN layer size; default 1ns",
    )
    parser.add_argument(
        "--capacity-slots",
        type=int,
        default=1,
        help="Default parallel lane count for each physical link",
    )
    parser.add_argument("--rank-nodes", help="Explicit domains, e.g. 0,1,2,3;4,5,6,7")
    parser.add_argument("--rank-mapping", choices=("linear", "round-robin"))
    parser.add_argument(
        "--routing-mode",
        default="auto",
        choices=("auto", *SUPPORTED_ROUTING_MODES),
        help="Resolve routing from the case, or validate an explicit mode",
    )
    parser.add_argument(
        "--routing-priority",
        default="auto",
        help="Resolve priority from traffic.csv, or validate an explicit 0..255 value",
    )
    parser.add_argument(
        "--max-actions",
        type=int,
        default=1_000_000,
        help="Fail explicitly when the unaggregated model exceeds this action count",
    )
    parser.add_argument(
        "--output-profile",
        choices=OUTPUT_PROFILES,
        default=DEFAULT_OUTPUT_PROFILE,
        help="Write compact summary output or full compressed diagnostics; default summary",
    )
    parser.add_argument(
        "--output-dir",
        help="Single-case output directory, or group output directory in multi-case mode",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.mode != "phase-dag":
        raise ValueError("ten_phase_model.py only supports --mode phase-dag")
    case_dirs = resolve_case_dirs(args)
    if len(case_dirs) > 1 and not args.output_dir:
        raise ValueError("--output-dir is required when ranking multiple cases")
    output_dir = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else case_dirs[0] / "output"
    )
    records = run_phase_dag(args, output_dir, case_dirs)
    if len(records) == 1:
        print(f"Wrote {Path(records[0]['case_output_dir']) / 'ten_theory_summary.json'}")
    else:
        print(f"Wrote {output_dir / 'ten_algorithm_ranking.csv'}")
        print(f"Wrote {output_dir / 'ten_algorithm_ranking.json'}")


if __name__ == "__main__":
    try:
        main()
    except (
        argparse.ArgumentTypeError,
        FileNotFoundError,
        ImportError,
        KeyError,
        RuntimeError,
        ValueError,
    ) as error:
        raise SystemExit(f"error: {error}") from error
