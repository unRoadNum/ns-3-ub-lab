from __future__ import annotations

import argparse
from bisect import bisect_right
import csv
import heapq
import importlib
import json
import math
import os
import re
import shlex
import sys
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable


MTU_BYTES = 4 * 1024
DEFAULT_TIME_STEP_NS = 1.0
DEFAULT_MAX_LAYERS = 10_000_000
DEFAULT_ENDPOINT_INJECTION_SEED = 0
MODEL_NAME = "ten_theory_bound_ranker"
MODEL_VERSION = 2
COMPLETION_MODEL = "data_plus_ideal_transaction_ack"
# RTP GenDataPacket: carrier + MA + TA + TP + UDP + IPv4 + network + datalink.
ACK_PACKET_BYTES = 1 + 16 + 8 + 16 + 8 + 20 + 6 + 4
ADVANCEMENT_MODEL = "packed_stream_event_boundary"
QUEUE_MODEL = "one_ready_index_per_physical_output_port"
SWITCH_QUEUE_MODEL = "coarse_aggregate"
SCHEDULER_MODEL = "ready_mtu_rr_cycle_batch"
ENDPOINT_INJECTION_POLICY = "stable_hash_initial_endpoint_order"


SUPPORTED_ALGORITHMS = (
    "ar_fullmesh",
    "ar_ring",
    "ar_rhd",
    "ar_nhr",
    "ar_nhr_oneshot",
)

DEFAULT_ENDPOINT_SELECTION_SEED = 0
ENDPOINT_SELECTION_POLICY = "stable_flow_hash"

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
    priority: int
    routing_algorithm: str
    use_shortest_paths: bool
    use_packet_spray: bool
    transport_mode: str | None
    endpoint_port_encoded_in_ip: bool
    hash_includes_transport_ports: bool
    workload_op_types: tuple[str, ...]
    traffic_task_count: int
    endpoint_selection_seed: int = DEFAULT_ENDPOINT_SELECTION_SEED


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
) -> bool:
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
    return resolved[0][1]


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


def parse_nonnegative_int(value: str | int) -> int:
    try:
        result = int(str(value).strip())
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"invalid non-negative integer: {value}") from error
    if result < 0:
        raise argparse.ArgumentTypeError("value must be non-negative")
    return result


def resolve_case_routing_context(
    case_dir: Path,
    routing_mode_override: str = "auto",
    priority_override: str | int = "auto",
    endpoint_selection_seed: int = DEFAULT_ENDPOINT_SELECTION_SEED,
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
    use_shortest_paths = resolve_consistent_boolean(
        attributes, shortest_keys, "UseShortestPaths"
    )
    use_packet_spray = resolve_consistent_boolean(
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
        priority=traffic.priority,
        routing_algorithm=routing_algorithm,
        use_shortest_paths=use_shortest_paths,
        use_packet_spray=use_packet_spray,
        transport_mode=transport_mode,
        endpoint_port_encoded_in_ip=bool(uses_urma or uses_ldst),
        hash_includes_transport_ports=False,
        workload_op_types=traffic.op_types,
        traffic_task_count=traffic.task_count,
        endpoint_selection_seed=parse_nonnegative_int(endpoint_selection_seed),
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


def stable_flow_hash(*parts: Any) -> int:
    """Hash a structured flow identity without process-dependent hash randomization."""
    encoded = b"\x1f".join(str(part).encode("utf-8") for part in parts)
    return ns3_hash64(encoded)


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


def serialize_hash_key(
    sip: int,
    dip: int,
    transport_source_port: int,
    transport_destination_port: int,
    priority: int,
    salt: int,
) -> bytes:
    if not 0 <= transport_source_port <= 0xFFFF:
        raise ValueError("transport source port must be in 0..65535")
    if not 0 <= transport_destination_port <= 0xFFFF:
        raise ValueError("transport destination port must be in 0..65535")
    if not 0 <= priority <= 0xFF:
        raise ValueError("priority must be in 0..255")
    return (
        (sip & UINT32_MASK).to_bytes(4, "big")
        + (dip & UINT32_MASK).to_bytes(4, "big")
        + transport_source_port.to_bytes(2, "big")
        + transport_destination_port.to_bytes(2, "big")
        + priority.to_bytes(1, "big")
        + (salt & UINT32_MASK).to_bytes(4, "big")
    )


def flow_hash64(route_key: RouteKey, switch_node: int) -> int:
    transport_source_port = (
        route_key.transport_source_port
        if route_key.hash_includes_transport_ports
        else 0
    )
    transport_destination_port = (
        route_key.transport_destination_port
        if route_key.hash_includes_transport_ports
        else 0
    )
    source_ip = (
        node_id_to_ip(route_key.source_node, route_key.source_endpoint_port)
        if route_key.endpoint_port_encoded_in_ip
        else node_id_to_ip(route_key.source_node)
    )
    destination_ip = (
        node_id_to_ip(route_key.destination_node, route_key.destination_endpoint_port)
        if route_key.endpoint_port_encoded_in_ip
        else node_id_to_ip(route_key.destination_node)
    )
    return ns3_hash64(
        serialize_hash_key(
            source_ip,
            destination_ip,
            transport_source_port,
            transport_destination_port,
            route_key.priority,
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
class EndpointPortPair:
    source_port: int
    destination_port: int


@dataclass(frozen=True)
class RouteKey:
    source_node: int
    destination_node: int
    source_endpoint_port: int
    destination_endpoint_port: int
    endpoint_port_encoded_in_ip: bool
    priority: int
    use_shortest_paths: bool
    use_packet_spray: bool
    hash_includes_transport_ports: bool
    transport_source_port: int = 0
    transport_destination_port: int = 0


class EndpointPortResolver:
    """Resolve unambiguous physical endpoint ports from the prepared topology."""

    def __init__(self, topology: TopologyModel) -> None:
        self.topology = topology
        self.cache: dict[tuple[int, int], EndpointPortPair] = {}

    @staticmethod
    def _validate_explicit_port(
        topology: TopologyModel, node_id: int, port_id: int, label: str
    ) -> int:
        node = topology.nodes.get(node_id)
        if node is None:
            raise ValueError(f"{label} endpoint node {node_id} is missing from topology")
        if port_id < 0 or port_id >= node.port_count:
            raise ValueError(
                f"{label} endpoint port {node_id}:{port_id} exceeds node portNum"
            )
        if (node_id, port_id) not in topology.port_links:
            raise ValueError(
                f"{label} endpoint port {node_id}:{port_id} has no physical link"
            )
        return port_id

    def _infer_source_port(self, node_id: int) -> int:
        ports = sorted(
            {
                link.src_port
                for link in self.topology.adjacency.get(node_id, ())
                if link.src_node == node_id
            }
        )
        if len(ports) != 1:
            raise ValueError(
                f"source endpoint port for node {node_id} is ambiguous; "
                "provide an explicit port because topology exposes "
                f"{ports or 'no connected ports'}"
            )
        return ports[0]

    def _infer_destination_port(self, node_id: int) -> int:
        ports = sorted(
            {
                link.dst_port
                for link in self.topology.links.values()
                if link.dst_node == node_id
            }
        )
        if len(ports) != 1:
            raise ValueError(
                f"destination endpoint port for node {node_id} is ambiguous; "
                "provide an explicit port because topology exposes "
                f"{ports or 'no connected ports'}"
            )
        return ports[0]

    def _infer_direct_ports(
        self, source_node: int, destination_node: int
    ) -> EndpointPortPair | None:
        direct_links = sorted(
            (
                link
                for link in self.topology.adjacency.get(source_node, ())
                if link.src_node == source_node and link.dst_node == destination_node
            ),
            key=lambda link: link.link_id,
        )
        if not direct_links:
            return None
        endpoint_pairs = {(link.src_port, link.dst_port) for link in direct_links}
        if len(endpoint_pairs) != 1:
            raise ValueError(
                f"endpoint ports for direct pair {source_node}->{destination_node} are ambiguous; "
                f"topology exposes {sorted(endpoint_pairs)}"
            )
        source_port, destination_port = next(iter(endpoint_pairs))
        return EndpointPortPair(source_port, destination_port)

    def resolve(
        self,
        source_node: int,
        destination_node: int,
        source_port: int | None = None,
        destination_port: int | None = None,
    ) -> EndpointPortPair:
        if source_port is None and destination_port is None:
            key = (source_node, destination_node)
            cached = self.cache.get(key)
            if cached is not None:
                return cached

        direct_ports = None
        if source_port is None or destination_port is None:
            direct_ports = self._infer_direct_ports(source_node, destination_node)

        resolved = EndpointPortPair(
            source_port=(
                direct_ports.source_port
                if source_port is None and direct_ports is not None
                else self._infer_source_port(source_node)
                if source_port is None
                else self._validate_explicit_port(
                    self.topology, source_node, source_port, "source"
                )
            ),
            destination_port=(
                direct_ports.destination_port
                if destination_port is None and direct_ports is not None
                else self._infer_destination_port(destination_node)
                if destination_port is None
                else self._validate_explicit_port(
                    self.topology, destination_node, destination_port, "destination"
                )
            ),
        )
        if source_port is None and destination_port is None:
            self.cache[(source_node, destination_node)] = resolved
        return resolved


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
    endpoint_selection_case_id: str = ""
    endpoint_port_resolver: EndpointPortResolver = field(init=False, repr=False)
    cache: dict[tuple[Any, ...], tuple[tuple[PhysicalLink, ...], str]] = field(
        default_factory=dict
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
    endpoint_candidate_cache: dict[tuple[int, int], tuple[EndpointPortPair, ...]] = field(
        default_factory=dict, init=False, repr=False
    )

    def __post_init__(self) -> None:
        self.endpoint_port_resolver = EndpointPortResolver(self.topology)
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

    def build_route_key(
        self,
        source: int,
        destination: int,
        source_port: int | None = None,
        destination_port: int | None = None,
        flow_key: str | None = None,
    ) -> RouteKey:
        context = self.routing_context
        if context is None:
            raise RuntimeError("HASH route key construction requires routing context")
        try:
            endpoint_ports = self.endpoint_port_resolver.resolve(
                source,
                destination,
                source_port,
                destination_port,
            )
        except ValueError:
            if source_port is not None or destination_port is not None:
                raise
            endpoint_candidates = self._infer_route_endpoint_pairs(source, destination)
            if len(endpoint_candidates) == 1:
                endpoint_ports = endpoint_candidates[0]
            else:
                selection_key = flow_key or f"{source}->{destination}"
                selection_value = stable_flow_hash(
                    self.endpoint_selection_case_id or "<case>",
                    selection_key,
                    source,
                    destination,
                    context.priority,
                    context.endpoint_selection_seed,
                )
                endpoint_ports = endpoint_candidates[selection_value % len(endpoint_candidates)]
                self.route_stats["route_endpoint_stable_selections"] += 1
                self.route_stats["endpoint_candidate_pairs_considered"] += len(
                    endpoint_candidates
                )
        return RouteKey(
            source_node=source,
            destination_node=destination,
            source_endpoint_port=endpoint_ports.source_port,
            destination_endpoint_port=endpoint_ports.destination_port,
            endpoint_port_encoded_in_ip=context.endpoint_port_encoded_in_ip,
            priority=context.priority,
            use_shortest_paths=context.use_shortest_paths,
            use_packet_spray=context.use_packet_spray,
            hash_includes_transport_ports=context.hash_includes_transport_ports,
        )

    def _infer_route_endpoint_pairs(
        self, source: int, destination: int
    ) -> tuple[EndpointPortPair, ...]:
        """Enumerate legal shortest endpoint pairs when input omits a mapping."""
        cached = self.endpoint_candidate_cache.get((source, destination))
        if cached is not None:
            return cached
        destination_node = self.topology.nodes.get(destination)
        if destination_node is None:
            raise ValueError(f"destination endpoint node {destination} is missing from topology")

        pairs: set[tuple[int, int]] = set()
        for destination_port in range(destination_node.port_count):
            candidates = self._lookup_explicit_port(source, destination, destination_port)
            if candidates is None:
                continue
            for source_port in candidates.shortest_ports:
                source_link = self.topology.port_links.get((source, source_port))
                destination_link = self.topology.port_links.get((destination, destination_port))
                if source_link is not None and destination_link is not None:
                    pairs.add((source_port, destination_port))
        if not pairs:
            raise ValueError(
                f"cannot infer endpoint ports for {source}->{destination}: "
                "routing_table.csv has no explicit shortest endpoint pair"
            )
        result = tuple(
            EndpointPortPair(source_port, destination_port)
            for source_port, destination_port in sorted(pairs, key=lambda pair: (pair[1], pair[0]))
        )
        self.endpoint_candidate_cache[(source, destination)] = result
        self.route_stats["endpoint_candidate_sets_built"] += 1
        return result

    def _cache_key(
        self,
        source: int,
        destination: int,
        destination_port: int | None,
        source_port: int | None,
    ) -> tuple[Any, ...]:
        if self.routing_context is None:
            return (source, destination, source_port, destination_port)
        return (
            source,
            destination,
            source_port,
            destination_port,
            self.routing_context.priority,
            self.routing_context.routing_mode,
            self.routing_context.use_shortest_paths,
            self.routing_context.use_packet_spray,
            self.routing_context.endpoint_port_encoded_in_ip,
            self.routing_context.hash_includes_transport_ports,
        )

    def _hash_path(self, route_key: RouteKey) -> tuple[PhysicalLink, ...]:
        context = self.routing_context
        if context is None or context.routing_mode != "ub_hash_per_flow":
            raise RuntimeError("HASH path construction requires ub_hash_per_flow context")
        if not self.rules:
            raise ValueError("ub_hash_per_flow requires routing_table.csv")

        current = route_key.source_node
        in_port: int | None = None
        visited = {route_key.source_node}
        path: list[PhysicalLink] = []
        while current != route_key.destination_node:
            candidates = self._lookup_candidates(
                current,
                route_key.destination_node,
                route_key.destination_endpoint_port,
            )
            if candidates is None:
                self.route_stats["route_lookup_misses"] += 1
                raise ValueError(
                    "routing_table.csv has no route from "
                    f"{current} to {route_key.destination_node} for "
                    f"destination_port={route_key.destination_endpoint_port}"
                )
            ports = (
                candidates.shortest_ports
                if route_key.use_shortest_paths
                else candidates.shortest_ports + candidates.non_shortest_ports
            )
            filtered_ports = tuple(
                port for port in sorted(set(ports)) if in_port is None or port != in_port
            )
            if not filtered_ports:
                raise ValueError(
                    f"no candidate output port from node {current} to "
                    f"{route_key.destination_node} "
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

            if current == route_key.source_node:
                if route_key.source_endpoint_port not in filtered_ports:
                    raise ValueError(
                        f"route key source port {route_key.source_endpoint_port} is not a "
                        f"shortest candidate from node {current} to {route_key.destination_node}"
                    )
                selected_port = route_key.source_endpoint_port
            else:
                hash_value = flow_hash64(route_key, current)
                selected_port = filtered_ports[hash_value % len(filtered_ports)]
            link = self.topology.port_links[(current, selected_port)]
            self.route_stats["hash_hop_decisions"] += 1
            self.route_stats["hash_candidate_ports_considered"] += len(filtered_ports)
            if link.dst_node in visited:
                raise ValueError(
                    f"ub_hash_per_flow selected a routing loop at node {link.dst_node} "
                    f"while routing {route_key.source_node}->{route_key.destination_node}"
                )
            path.append(link)
            visited.add(link.dst_node)
            current = link.dst_node
            in_port = link.dst_port
            if len(path) > len(self.topology.nodes):
                raise ValueError(
                    f"ub_hash_per_flow exceeded topology size while routing "
                    f"{route_key.source_node}->{route_key.destination_node}"
                )
        self.route_stats["hash_path_builds"] += 1
        return tuple(path)

    def resolve(
        self,
        source: int,
        destination: int,
        destination_port: int | None = None,
        source_port: int | None = None,
        flow_key: str | None = None,
    ) -> tuple[tuple[PhysicalLink, ...], str]:
        self.route_stats["resolve_calls"] += 1
        if source == destination:
            return (), "local"
        route_key = None
        if (
            self.routing_context is not None
            and self.routing_context.routing_mode == "ub_hash_per_flow"
        ):
            route_key = self.build_route_key(
                source,
                destination,
                source_port,
                destination_port,
                flow_key,
            )
        key = self._cache_key(
            source,
            destination,
            route_key.destination_endpoint_port if route_key else destination_port,
            route_key.source_endpoint_port if route_key else source_port,
        )
        if key in self.cache:
            self.route_stats["cache_hits"] += 1
            return self.cache[key]
        if route_key is not None:
            result = (
                self._hash_path(route_key),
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
            "route_endpoint_canonicalizations",
            "endpoint_candidate_sets_built",
            "endpoint_candidate_pairs_considered",
            "route_endpoint_stable_selections",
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


@dataclass(frozen=True)
class PhasePlan:
    phase_id: str
    dependencies: tuple[str, ...]
    actions: tuple[TransferAction, ...]


@dataclass(frozen=True)
class CollectivePlan:
    algorithm_id: str
    rank_count: int
    payload_bytes_per_rank: int
    chunks: tuple[Chunk, ...]
    phases: tuple[PhasePlan, ...]


def repo_root_from_script() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "scratch/ns-3-ub-tools/traffic_maker/algorithms/algos.py").is_file():
            return parent
    raise FileNotFoundError("could not locate repository root from the packed TEN script")


def load_algorithm_api() -> Any:
    root = repo_root_from_script()
    traffic_root = root / "scratch/ns-3-ub-tools/traffic_maker"
    if str(traffic_root) not in sys.path:
        sys.path.insert(0, str(traffic_root))
    return importlib.import_module("algorithms.algos")


def schedule_pairs(schedule: Any) -> list[list[tuple[int, int, int]]]:
    return [
        [
            (int(operation.rank), int(operation.send_to), int(operation.tx_bytes))
            for operation in phase.rank_ops
            if int(operation.send_to) >= 0 and int(operation.tx_bytes) > 0
        ]
        for phase in schedule.phases
    ]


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
                    )
                )
        else:
            schedule_phase = schedule.phases[phase_index]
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
        phases.append(
            PhasePlan(
                phase_id=phase_id,
                dependencies=dependencies,
                actions=tuple(actions),
            )
        )

    plan = CollectivePlan(
        algorithm_id=algorithm,
        rank_count=rank_count,
        payload_bytes_per_rank=payload_bytes,
        chunks=chunks,
        phases=tuple(phases),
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


def parse_positive_int(value: str) -> int:
    try:
        result = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"invalid integer: {value}") from error
    if result <= 0:
        raise argparse.ArgumentTypeError("value must be positive")
    return result


def ceil_layer(time_ns: float, time_step_ns: float) -> int:
    ratio = time_ns / time_step_ns
    nearest = round(ratio)
    if abs(ratio - nearest) <= 1e-12:
        return max(0, int(nearest))
    return max(0, int(math.ceil(ratio)))


@dataclass(frozen=True, slots=True)
class FragmentLayout:
    total_bytes: int
    mtu_bytes: int

    @property
    def count(self) -> int:
        return (self.total_bytes + self.mtu_bytes - 1) // self.mtu_bytes

    def size(self, sequence: int) -> int:
        if sequence < 0 or sequence >= self.count:
            raise IndexError(f"fragment sequence outside layout: {sequence}")
        return min(self.mtu_bytes, self.total_bytes - sequence * self.mtu_bytes)


@dataclass(slots=True)
class StreamSegment:
    """A run of consecutive MTUs with an arithmetic ready-time progression."""

    first_sequence: int
    count: int
    first_ready_ns: float
    period_ns: float
    release_layer: int
    unit_bytes: int
    hop_index: int = 0

    @property
    def last_sequence(self) -> int:
        return self.first_sequence + self.count - 1

    def ready_layer(self, offset: int, time_step_ns: float) -> int:
        if offset < 0 or offset >= self.count:
            raise IndexError(f"segment offset outside range: {offset}")
        nominal = self.first_ready_ns + offset * self.period_ns
        return max(self.release_layer, ceil_layer(nominal, time_step_ns))


@dataclass(slots=True)
class StreamFlow:
    segments: deque[StreamSegment] = field(default_factory=deque)

    @property
    def head(self) -> StreamSegment | None:
        return self.segments[0] if self.segments else None

    def enqueue(self, segment: StreamSegment) -> None:
        if segment.count <= 0:
            return
        tail = self.segments[-1] if self.segments else None
        if (
            tail is not None
            and tail.last_sequence + 1 == segment.first_sequence
            and tail.unit_bytes == segment.unit_bytes
            and abs(
                tail.first_ready_ns + tail.count * tail.period_ns
                - segment.first_ready_ns
            )
            <= 1e-9
            and abs(tail.period_ns - segment.period_ns) <= 1e-9
            and tail.release_layer == segment.release_layer
            and tail.hop_index == segment.hop_index
        ):
            tail.count += segment.count
        else:
            self.segments.append(segment)

    def ready_layer(self, time_step_ns: float) -> int | None:
        head = self.head
        return head.ready_layer(0, time_step_ns) if head is not None else None

    def pop_batch(
        self, count: int
    ) -> tuple[int, float, int, int]:
        if count <= 0:
            raise ValueError("batch count must be positive")
        head = self.head
        if head is None or count > head.count:
            raise ValueError("batch exceeds the flow head segment")
        first_sequence = head.first_sequence
        first_ready_ns = head.first_ready_ns
        unit_bytes = head.unit_bytes
        hop_index = head.hop_index
        head.first_sequence += count
        head.first_ready_ns += count * head.period_ns
        head.count -= count
        if head.count == 0:
            self.segments.popleft()
        return first_sequence, first_ready_ns, unit_bytes, hop_index


class PackedOutputQueue:
    """One physical-output aggregate with priority SP and ready-flow RR."""

    def __init__(self) -> None:
        self.flows: dict[str, StreamFlow] = {}
        self.flow_priorities: dict[str, int] = {}
        self.priority_flow_counts: dict[int, int] = defaultdict(int)
        self.priority_order: list[int] = []
        self.ready_by_priority: dict[int, deque[str]] = defaultdict(deque)
        self.ready_members: set[str] = set()
        self.head_versions: dict[str, int] = {}
        self.head_ready_layers: dict[str, int | None] = {}
        self.future_ready_heaps: dict[int, list[tuple[int, int, str, int]]] = (
            defaultdict(list)
        )
        self.ready_sequence = 0
        self._current_layer = 0
        self.total_queued_bytes = 0
        self.total_queued_fragments = 0

    def flow(self, action_id: str, priority: int) -> StreamFlow:
        result = self.flows.get(action_id)
        if result is None:
            result = StreamFlow()
            self.flows[action_id] = result
            self.flow_priorities[action_id] = priority
            self.priority_flow_counts[priority] += 1
            self.ready_by_priority.setdefault(priority, deque())
            self.future_ready_heaps.setdefault(priority, [])
            if priority not in self.priority_order:
                self.priority_order.append(priority)
                self.priority_order.sort()
        elif self.flow_priorities[action_id] != priority:
            raise ValueError(
                f"flow {action_id} changed priority from "
                f"{self.flow_priorities[action_id]} to {priority}"
            )
        return result

    def _mark_ready(self, action_id: str) -> None:
        if action_id in self.ready_members:
            return
        priority = self.flow_priorities[action_id]
        self.ready_by_priority[priority].append(action_id)
        self.ready_members.add(action_id)

    def _clean_future_heap(self, priority: int) -> None:
        heap = self.future_ready_heaps[priority]
        while heap:
            ready_layer, _, action_id, version = heap[0]
            if version != self.head_versions.get(action_id):
                heapq.heappop(heap)
                continue
            current_ready = self.head_ready_layers.get(action_id)
            if current_ready != ready_layer:
                heapq.heappop(heap)
                continue
            break

    def _maybe_compact_future_heap(self, priority: int) -> None:
        """Bound lazy-invalidated heap growth while keeping indexing sparse."""
        heap = self.future_ready_heaps[priority]
        flow_count = self.priority_flow_counts[priority]
        if len(heap) <= max(64, 2 * flow_count + 32):
            return
        rebuilt: list[tuple[int, int, str, int]] = []
        for action_id, flow in self.flows.items():
            if self.flow_priorities[action_id] != priority:
                continue
            ready_layer = self.head_ready_layers.get(action_id)
            if ready_layer is None or ready_layer <= self._current_layer:
                continue
            rebuilt.append(
                (
                    ready_layer,
                    self.ready_sequence,
                    action_id,
                    self.head_versions.get(action_id, 0),
                )
            )
            self.ready_sequence += 1
        heap[:] = rebuilt
        heapq.heapify(heap)

    def _index_head(
        self,
        action_id: str,
        current_layer: int,
        time_step_ns: float,
    ) -> None:
        self._current_layer = current_layer
        version = self.head_versions.get(action_id, 0) + 1
        self.head_versions[action_id] = version
        flow = self.flows[action_id]
        self.ready_members.discard(action_id)
        ready_layer = flow.ready_layer(time_step_ns)
        self.head_ready_layers[action_id] = ready_layer
        if ready_layer is None:
            return
        if ready_layer <= current_layer:
            self._mark_ready(action_id)
            return
        heapq.heappush(
            self.future_ready_heaps[self.flow_priorities[action_id]],
            (ready_layer, self.ready_sequence, action_id, version),
        )
        self.ready_sequence += 1
        self._maybe_compact_future_heap(self.flow_priorities[action_id])

    def _promote_ready(self, layer: int) -> None:
        self._current_layer = layer
        for priority in self.priority_order:
            heap = self.future_ready_heaps[priority]
            while heap:
                ready_layer, _, action_id, version = heap[0]
                if version != self.head_versions.get(action_id):
                    heapq.heappop(heap)
                    continue
                current_ready = self.head_ready_layers.get(action_id)
                if current_ready != ready_layer:
                    heapq.heappop(heap)
                    continue
                if ready_layer > layer:
                    break
                heapq.heappop(heap)
                self._mark_ready(action_id)

    def enqueue(
        self,
        action_id: str,
        segment: StreamSegment,
        priority: int,
        current_layer: int,
        time_step_ns: float,
    ) -> None:
        if not 0 <= priority <= 0xFF:
            raise ValueError("priority must be in 0..255")
        target = self.flow(action_id, priority)
        was_empty = target.head is None
        target.enqueue(segment)
        self.total_queued_bytes += segment.count * segment.unit_bytes
        self.total_queued_fragments += segment.count
        if was_empty:
            self._index_head(action_id, current_layer, time_step_ns)

    def next_ready_layer(self, current_layer: int) -> int | None:
        self._current_layer = current_layer
        self._promote_ready(current_layer)
        if self.ready_members:
            return current_layer
        values: list[int] = []
        for priority in self.priority_order:
            self._clean_future_heap(priority)
            heap = self.future_ready_heaps[priority]
            if heap:
                values.append(heap[0][0])
        return min(values) if values else None

    def ready_pattern(self, layer: int) -> tuple[int, list[str]] | None:
        self._current_layer = layer
        self._promote_ready(layer)
        for priority in self.priority_order:
            ready_queue = self.ready_by_priority[priority]
            if not ready_queue:
                continue
            selected: list[str] = []
            queued_ids = list(ready_queue)
            ready_queue.clear()
            for action_id in queued_ids:
                if (
                    action_id in self.ready_members
                    and self.flows[action_id].head is not None
                    and (self.head_ready_layers.get(action_id) or 0) <= layer
                ):
                    self.ready_members.discard(action_id)
                    selected.append(action_id)
            if selected:
                return priority, selected
        return None

    def next_higher_urgency_layer(
        self, layer: int, selected_priority: int
    ) -> int | None:
        """Find only a strictly higher-priority arrival boundary.

        Same-priority arrivals join the next RR cycle; they do not interrupt a
        cycle that has already been selected from the ready set.
        """
        self._current_layer = layer
        for priority in self.priority_order:
            if priority < selected_priority:
                self._clean_future_heap(priority)
        candidates = [
            self.future_ready_heaps[priority][0][0]
            for priority in self.priority_order
            if priority < selected_priority
            and self.future_ready_heaps[priority]
            and self.future_ready_heaps[priority][0][0] > layer
        ]
        return min(candidates) if candidates else None

    def pop_batch(
        self,
        action_id: str,
        count: int,
        current_layer: int,
        time_step_ns: float,
    ) -> tuple[int, float, int, int]:
        flow = self.flows[action_id]
        first_sequence, first_ready, unit, hop_index = flow.pop_batch(count)
        self.total_queued_bytes -= count * unit
        self.total_queued_fragments -= count
        self._index_head(action_id, current_layer, time_step_ns)
        return first_sequence, first_ready, unit, hop_index

    def restore_ready(
        self,
        action_ids: list[str],
        current_layer: int,
        time_step_ns: float,
    ) -> None:
        for action_id in action_ids:
            self._index_head(action_id, current_layer, time_step_ns)

    @property
    def queued_bytes(self) -> int:
        return self.total_queued_bytes

    @property
    def queued_fragment_count(self) -> int:
        return self.total_queued_fragments


@dataclass(slots=True)
class PackedActionRuntime:
    qualified_action_id: str
    domain_id: int
    phase_id: str
    action: Any
    path: tuple[Any, ...]
    layout: FragmentLayout
    priority: int
    payload: dict[str, int] = field(default_factory=dict)
    endpoint_injection_key: tuple[int, str] | None = None
    start_layer: int | None = None
    finish_layer: int | None = None
    delivered_bytes: int = 0
    delivered_fragments: int = 0
    queue_wait_ns: float = 0.0
    ack_delay_ns: float = 0.0
    data_finish_ns: float = 0.0


@dataclass(slots=True)
class PackedPhaseRuntime:
    domain_id: int
    phase: Any
    qualified_id: str
    dependencies: tuple[str, ...]
    actions: list[PackedActionRuntime] = field(default_factory=list)
    start_layer: int = 0
    finish_layer: int | None = None
    state_before: Any = None
    expected_state: Any = None
    actual_state: Any = None
    active: bool = False
    completed_actions: int = 0


@dataclass(slots=True)
class PackedLinkState:
    link: Any
    output_queue: PackedOutputQueue = field(default_factory=PackedOutputQueue)
    available_ns: float = 0.0
    next_event_layer: int | None = None
    event_version: int = 0
    max_queue_bytes: int = 0
    max_queue_fragment_count: int = 0


class PackedStreamEvaluator:
    """MTU-accurate scheduling with run-length encoded packet streams."""

    def __init__(
        self,
        plan: Any,
        topology: Any,
        route_policy: Any,
        rank_domains: list[list[int]],
        time_step_ns: float,
        mtu_bytes: int = MTU_BYTES,
        max_actions: int = 1_000_000,
        max_layers: int = DEFAULT_MAX_LAYERS,
        endpoint_injection_seed: int = DEFAULT_ENDPOINT_INJECTION_SEED,
    ) -> None:
        if time_step_ns <= 0:
            raise ValueError("time step must be greater than zero")
        if mtu_bytes <= 0:
            raise ValueError("MTU must be positive")
        if max_layers <= 0:
            raise ValueError("max layers must be positive")
        if endpoint_injection_seed < 0:
            raise ValueError("endpoint injection seed must be non-negative")
        capacity_values = {link.capacity_slots for link in topology.links.values()}
        if any(value != 1 for value in capacity_values):
            raise ValueError(
                "packed stream evaluator currently requires capacity_slots=1"
            )

        self.plan = plan
        self.topology = topology
        self.route_policy = route_policy
        self.rank_domains = rank_domains
        self.time_step_ns = float(time_step_ns)
        self.mtu_bytes = mtu_bytes
        self.max_layers = max_layers
        self.endpoint_injection_seed = int(endpoint_injection_seed)
        self.default_priority = int(
            getattr(getattr(route_policy, "routing_context", None), "priority", 7)
        )
        self.current_layer = 0
        self.phase_runtimes: dict[str, PackedPhaseRuntime] = {}
        self.actions: dict[str, PackedActionRuntime] = {}
        self._route_template_cache: dict[tuple[str, ...], tuple[Any, ...]] = {}
        self._ack_delay_cache: dict[tuple[str, ...], float] = {}
        self.links: dict[str, PackedLinkState] = {
            link_id: PackedLinkState(link)
            for link_id, link in topology.links.items()
        }
        self.link_event_heap: list[tuple[int, str, int]] = []
        self.domain_states = {
            domain_id: initial_state(plan)
            for domain_id in range(len(rank_domains))
        }
        self.stats: dict[str, int] = defaultdict(int)
        self.phase_state_valid = True
        self.deadlocked = False
        self.max_layers_exceeded = False
        self.traffic_task_count = 0
        self._build_runtimes(max_actions)

    def _intern_path(self, path: Any) -> tuple[Any, ...]:
        """Share immutable route tuples across actions with the same path."""
        path_tuple = tuple(path)
        key = tuple(link.link_id for link in path_tuple)
        cached = self._route_template_cache.get(key)
        if cached is not None:
            return cached
        self._route_template_cache[key] = path_tuple
        return path_tuple

    def _build_runtimes(self, max_actions: int) -> None:
        action_count = sum(len(phase.actions) for phase in self.plan.phases) * len(
            self.rank_domains
        )
        if action_count > max_actions:
            raise ValueError(
                f"aggregation-required: {action_count} actions exceed "
                f"--max-actions={max_actions}"
            )
        for domain_id, mapping in enumerate(self.rank_domains):
            for phase in self.plan.phases:
                qualified_phase_id = f"d{domain_id}:{phase.phase_id}"
                dependencies = tuple(
                    f"d{domain_id}:{dependency}" for dependency in phase.dependencies
                )
                phase_runtime = PackedPhaseRuntime(
                    domain_id, phase, qualified_phase_id, dependencies
                )
                self.phase_runtimes[qualified_phase_id] = phase_runtime
                for action in phase.actions:
                    source_node = mapping[action.source_rank]
                    destination_node = mapping[action.destination_rank]
                    qualified_action_id = f"d{domain_id}:{action.action_id}"
                    path, _ = self.route_policy.resolve(
                        source_node,
                        destination_node,
                        flow_key=qualified_action_id,
                    )
                    path = self._intern_path(path)
                    endpoint_injection_key = None
                    if (
                        path
                        and self.topology.nodes[source_node].node_kind == "DEVICE"
                    ):
                        endpoint_injection_key = (
                            stable_flow_hash(
                                "ten-endpoint-injection",
                                qualified_phase_id,
                                source_node,
                                path[0].src_port,
                                destination_node,
                                qualified_action_id,
                                self.endpoint_injection_seed,
                            ),
                            qualified_action_id,
                        )
                    runtime = PackedActionRuntime(
                        qualified_action_id,
                        domain_id,
                        qualified_phase_id,
                        action,
                        path,
                        FragmentLayout(action.transfer_bytes, self.mtu_bytes),
                        self.default_priority,
                        endpoint_injection_key=endpoint_injection_key,
                        ack_delay_ns=self._ack_return_delay_ns(path),
                    )
                    phase_runtime.actions.append(runtime)
                    self.actions[qualified_action_id] = runtime

    def _ack_return_delay_ns(self, forward_path: tuple[Any, ...]) -> float:
        if not forward_path:
            return 0.0
        reverse_path, _ = self.route_policy.resolve(
            forward_path[-1].dst_node,
            forward_path[0].src_node,
            source_port=forward_path[-1].dst_port,
            destination_port=forward_path[0].src_port,
        )
        if not reverse_path:
            raise ValueError("missing return path for transaction ACK")
        key = tuple(link.link_id for link in reverse_path)
        if key not in self._ack_delay_cache:
            self._ack_delay_cache[key] = sum(
                link.latency_ns
                + ACK_PACKET_BYTES / link.bandwidth_bytes_per_second * 1e9
                for link in reverse_path
            ) + sum(
                self.topology.nodes[link.dst_node].forward_delay_ns
                for link in reverse_path[:-1]
            )
        return self._ack_delay_cache[key]

    def _phase_activation_order(
        self, phase_runtime: PackedPhaseRuntime
    ) -> list[PackedActionRuntime]:
        ordered = list(phase_runtime.actions)
        indices_by_link: dict[str, list[int]] = defaultdict(list)
        for index, action in enumerate(ordered):
            if action.endpoint_injection_key is not None:
                indices_by_link[action.path[0].link_id].append(index)
        for indices in indices_by_link.values():
            actions = sorted(
                (ordered[index] for index in indices),
                key=lambda item: item.endpoint_injection_key,
            )
            for index, action in zip(indices, actions):
                ordered[index] = action
        return ordered

    def _activate_ready_phases(self) -> None:
        changed = True
        while changed:
            changed = False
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
                    (
                        self.phase_runtimes[dependency].finish_layer or 0
                        for dependency in phase_runtime.dependencies
                    ),
                    default=0,
                )
                if dependency_finish > self.current_layer:
                    continue

                phase_runtime.start_layer = dependency_finish
                phase_runtime.state_before = clone_state(
                    self.domain_states[phase_runtime.domain_id]
                )
                phase_runtime.expected_state = apply_phase_state(
                    phase_runtime.state_before, phase_runtime.phase
                )
                phase_runtime.actual_state = clone_state(
                    phase_runtime.state_before
                )
                phase_runtime.active = True
                changed = True
                for action_runtime in self._phase_activation_order(phase_runtime):
                    action = action_runtime.action
                    action_runtime.payload = {
                        chunk_id: phase_runtime.state_before[action.source_rank][chunk_id]
                        for chunk_id in action.chunk_ids
                    }
                    action_runtime.start_layer = None
                    action_runtime.finish_layer = None
                    action_runtime.delivered_bytes = 0
                    action_runtime.delivered_fragments = 0
                    action_runtime.data_finish_ns = 0.0
                    if not action_runtime.path:
                        action_runtime.start_layer = phase_runtime.start_layer
                        action_runtime.delivered_bytes = action_runtime.layout.total_bytes
                        action_runtime.delivered_fragments = action_runtime.layout.count
                        self._complete_action(
                            action_runtime, phase_runtime.start_layer
                        )
                        continue
                    self._enqueue_initial_action(
                        action_runtime, phase_runtime.start_layer
                    )
                phase_runtime.state_before = None
                if not phase_runtime.actions:
                    self._complete_phase(phase_runtime, phase_runtime.start_layer)

    def _complete_phase(
        self, phase_runtime: PackedPhaseRuntime, finish_layer: int
    ) -> None:
        if phase_runtime.finish_layer is not None:
            return
        if (
            phase_runtime.expected_state is None
            or phase_runtime.actual_state is None
        ):
            raise RuntimeError(f"phase {phase_runtime.qualified_id} was not initialized")
        if phase_runtime.actual_state != phase_runtime.expected_state:
            self.phase_state_valid = False
            raise ValueError(f"phase postcondition failed: {phase_runtime.qualified_id}")
        phase_runtime.finish_layer = finish_layer
        phase_runtime.active = False
        self.domain_states[phase_runtime.domain_id] = phase_runtime.actual_state
        phase_runtime.state_before = None
        phase_runtime.expected_state = None
        phase_runtime.actual_state = None

    def _complete_action(
        self, action_runtime: PackedActionRuntime, finish_layer: int
    ) -> None:
        if action_runtime.finish_layer is not None:
            return
        if (
            action_runtime.delivered_fragments != action_runtime.layout.count
            or action_runtime.delivered_bytes != action_runtime.layout.total_bytes
        ):
            raise RuntimeError(
                f"action {action_runtime.qualified_action_id} completed with "
                f"{action_runtime.delivered_bytes}/{action_runtime.layout.total_bytes} bytes"
            )
        action_runtime.finish_layer = finish_layer
        phase_runtime = self.phase_runtimes[action_runtime.phase_id]
        if phase_runtime.actual_state is None:
            raise RuntimeError(f"phase state is missing: {phase_runtime.qualified_id}")
        destination = action_runtime.action.destination_rank
        for chunk_id, contributors in action_runtime.payload.items():
            phase_runtime.actual_state[destination][chunk_id] |= contributors
        action_runtime.payload.clear()
        phase_runtime.completed_actions += 1
        if phase_runtime.completed_actions == len(phase_runtime.actions):
            finish = max(
                action.finish_layer or finish_layer
                for action in phase_runtime.actions
            )
            self._complete_phase(phase_runtime, finish)

    def _enqueue_initial_action(
        self, action_runtime: PackedActionRuntime, start_layer: int
    ) -> None:
        total = action_runtime.layout.total_bytes
        full_count, tail = divmod(total, self.mtu_bytes)
        ready_ns = start_layer * self.time_step_ns
        if full_count:
            self._enqueue_stream(
                action_runtime,
                action_runtime.path[0].link_id,
                StreamSegment(
                    0,
                    full_count,
                    ready_ns,
                    0.0,
                    start_layer,
                    self.mtu_bytes,
                    hop_index=0,
                ),
            )
        if tail:
            self._enqueue_stream(
                action_runtime,
                action_runtime.path[0].link_id,
                StreamSegment(
                    full_count,
                    1,
                    ready_ns,
                    0.0,
                    start_layer,
                    tail,
                    hop_index=0,
                ),
            )

    def _enqueue_stream(
        self,
        action_runtime: PackedActionRuntime,
        link_id: str,
        segment: StreamSegment,
        wake: bool = True,
    ) -> None:
        state = self.links[link_id]
        state.output_queue.enqueue(
            action_runtime.qualified_action_id,
            segment,
            action_runtime.priority,
            self.current_layer,
            self.time_step_ns,
        )
        state.max_queue_bytes = max(
            state.max_queue_bytes, state.output_queue.queued_bytes
        )
        state.max_queue_fragment_count = max(
            state.max_queue_fragment_count,
            state.output_queue.queued_fragment_count,
        )
        if wake:
            self._wake_link(link_id)

    def _schedule_link(self, link_id: str, event_layer: int | None) -> None:
        state = self.links[link_id]
        if event_layer is None:
            if state.next_event_layer is not None:
                state.event_version += 1
                state.next_event_layer = None
            return
        if (
            state.next_event_layer is not None
            and state.next_event_layer <= event_layer
        ):
            return
        state.event_version += 1
        state.next_event_layer = event_layer
        heapq.heappush(
            self.link_event_heap,
            (event_layer, link_id, state.event_version),
        )

    def _wake_link(self, link_id: str) -> None:
        state = self.links[link_id]
        ready_layer = state.output_queue.next_ready_layer(
            self.current_layer
        )
        if ready_layer is None:
            self._schedule_link(link_id, None)
            return
        busy_layer = ceil_layer(state.available_ns, self.time_step_ns)
        self._schedule_link(
            link_id,
            max(self.current_layer, ready_layer, busy_layer),
        )

    def _peek_link_event(self) -> int | None:
        while self.link_event_heap:
            event_layer, link_id, version = self.link_event_heap[0]
            state = self.links[link_id]
            if (
                version != state.event_version
                or state.next_event_layer != event_layer
            ):
                heapq.heappop(self.link_event_heap)
                continue
            return event_layer
        return None

    def _pop_due_links(self, layer: int) -> list[str]:
        result: list[str] = []
        while self.link_event_heap:
            event_layer, link_id, version = self.link_event_heap[0]
            state = self.links[link_id]
            if (
                version != state.event_version
                or state.next_event_layer != event_layer
            ):
                heapq.heappop(self.link_event_heap)
                continue
            if event_layer > layer:
                break
            heapq.heappop(self.link_event_heap)
            state.next_event_layer = None
            result.append(link_id)
        return result

    def _next_event_layer(self) -> int | None:
        link_layer = self._peek_link_event()
        phase_layers = [
            phase.finish_layer
            for phase in self.phase_runtimes.values()
            if phase.finish_layer is not None
            and phase.finish_layer > self.current_layer
        ]
        if not phase_layers:
            return link_layer
        phase_layer = min(phase_layers)
        if link_layer is None:
            return phase_layer
        return min(link_layer, phase_layer)

    def _all_phases_completed(self) -> bool:
        return all(
            phase.finish_layer is not None
            for phase in self.phase_runtimes.values()
        )

    def _max_ready_repeats(
        self,
        segment: StreamSegment,
        position: int,
        pattern_length: int,
        start_ns: float,
        mtu_time_ns: float,
        limit: int,
    ) -> int:
        if limit <= 0:
            return 0
        if limit == 1:
            service_start = start_ns + position * mtu_time_ns
            ready_ns = segment.ready_layer(0, self.time_step_ns) * self.time_step_ns
            return int(ready_ns <= service_start + 1e-9)
        if segment.period_ns == 0.0:
            service_start = start_ns + position * mtu_time_ns
            ready_ns = segment.ready_layer(0, self.time_step_ns) * self.time_step_ns
            return limit if ready_ns <= service_start + 1e-9 else 0
        low = 0
        high = limit
        while low < high:
            candidate = (low + high + 1) // 2
            offset = candidate - 1
            service_start = start_ns + (
                offset * pattern_length + position
            ) * mtu_time_ns
            ready_ns = (
                segment.ready_layer(offset, self.time_step_ns)
                * self.time_step_ns
            )
            if ready_ns <= service_start + 1e-9:
                low = candidate
            else:
                high = candidate - 1
        return low

    def _max_repeats_before_ready_boundary(
        self,
        future_layer: int | None,
        start_ns: float,
        pattern_length: int,
        mtu_time_ns: float,
    ) -> int | None:
        slots_before = self._slots_before_ready_boundary(
            future_layer, start_ns, mtu_time_ns
        )
        if slots_before is None:
            return None
        last_position = pattern_length - 1
        if slots_before <= last_position:
            return 0
        return (slots_before - 1 - last_position) // pattern_length + 1

    def _slots_before_ready_boundary(
        self,
        future_layer: int | None,
        start_ns: float,
        mtu_time_ns: float,
    ) -> int | None:
        if future_layer is None:
            return None
        future_ns = future_layer * self.time_step_ns
        return max(
            0,
            int(math.ceil((future_ns - start_ns) / mtu_time_ns - 1e-12)),
        )

    def _service_link(self, link_id: str, layer: int) -> None:
        state = self.links[link_id]
        queue = state.output_queue
        self.stats["active_link_scans"] += 1
        pattern_info = queue.ready_pattern(layer)
        if pattern_info is None:
            self._wake_link(link_id)
            return

        priority, pattern = pattern_info
        start_ns = max(layer * self.time_step_ns, state.available_ns)
        link = state.link
        rate_bytes_per_ns = link.bandwidth_bytes_per_second / 1e9
        if rate_bytes_per_ns <= 0:
            raise ValueError(f"link {link.link_id} has non-positive bandwidth")
        unit_sizes = {
            queue.flows[action_id].head.unit_bytes
            for action_id in pattern
            if queue.flows[action_id].head is not None
        }
        first_head = queue.flows[pattern[0]].head
        if first_head is None:
            raise RuntimeError(f"ready flow {pattern[0]} has no queue head")
        first_unit_time_ns = first_head.unit_bytes / rate_bytes_per_ns

        if len(unit_sizes) != 1:
            queue.restore_ready(
                pattern[1:], layer, self.time_step_ns
            )
            state.available_ns = self._service_single(
                state,
                layer,
                start_ns,
                pattern[0],
                first_unit_time_ns,
            )
        else:
            mtu_time_ns = first_unit_time_ns
            pattern_length = len(pattern)
            repeats = min(
                queue.flows[action_id].head.count
                for action_id in pattern
                if queue.flows[action_id].head is not None
            )
            if repeats > 1:
                for position, action_id in enumerate(pattern):
                    segment = queue.flows[action_id].head
                    if segment is None:
                        repeats = 0
                        break
                    repeats = min(
                        repeats,
                        self._max_ready_repeats(
                            segment,
                            position,
                            pattern_length,
                            start_ns,
                            mtu_time_ns,
                            repeats,
                        ),
                    )
            future_layer = queue.next_higher_urgency_layer(layer, priority)
            boundary_repeats = self._max_repeats_before_ready_boundary(
                future_layer,
                start_ns,
                pattern_length,
                mtu_time_ns,
            )
            partial_slots = 0
            if boundary_repeats is not None:
                if boundary_repeats < repeats:
                    slots_before = self._slots_before_ready_boundary(
                        future_layer, start_ns, mtu_time_ns
                    )
                    repeats = boundary_repeats
                    if slots_before is not None:
                        partial_slots = min(
                            pattern_length - 1,
                            max(
                                0,
                                slots_before - repeats * pattern_length,
                            ),
                        )
                else:
                    repeats = min(repeats, boundary_repeats)

            if repeats <= 0 and partial_slots <= 0:
                queue.restore_ready(
                    pattern[1:], layer, self.time_step_ns
                )
                state.available_ns = self._service_single(
                    state,
                    layer,
                    start_ns,
                    pattern[0],
                    mtu_time_ns,
                )
            else:
                if partial_slots:
                    self.stats["partial_cycle_batches"] += 1
                state.available_ns = self._service_batch(
                    state,
                    layer,
                    start_ns,
                    pattern,
                    repeats,
                    mtu_time_ns,
                    partial_slots,
                )

        state.max_queue_bytes = max(
            state.max_queue_bytes, queue.queued_bytes
        )
        state.max_queue_fragment_count = max(
            state.max_queue_fragment_count,
            queue.queued_fragment_count,
        )
        self._wake_link(link_id)

    def _service_single(
        self,
        state: PackedLinkState,
        layer: int,
        start_ns: float,
        action_id: str,
        mtu_time_ns: float,
    ) -> float:
        queue = state.output_queue
        first_sequence, first_ready, unit_bytes, hop_index = queue.pop_batch(
            action_id, 1, layer, self.time_step_ns
        )
        self.stats["service_batch_count"] += 1
        self.stats["logical_mtu_transmissions"] += 1
        self._emit_service_run(
            state,
            layer,
            start_ns,
            action_id,
            first_sequence,
            first_ready,
            1,
            1,
            0,
            mtu_time_ns,
            unit_bytes,
            hop_index,
        )
        return start_ns + mtu_time_ns

    def _service_batch(
        self,
        state: PackedLinkState,
        layer: int,
        start_ns: float,
        pattern: list[str],
        repeats: int,
        mtu_time_ns: float,
        partial_slots: int = 0,
    ) -> float:
        queue = state.output_queue
        pattern_length = len(pattern)
        if not 0 <= partial_slots < pattern_length:
            raise ValueError("partial cycle must be a non-empty pattern prefix")
        if partial_slots:
            queue.restore_ready(
                pattern[partial_slots:], layer, self.time_step_ns
            )
        transmitted_slots = repeats * pattern_length + partial_slots
        self.stats["service_batch_count"] += 1
        self.stats["packed_cycle_count"] += repeats
        self.stats["logical_mtu_transmissions"] += transmitted_slots
        touched_links: set[str] = set()
        self.stats["cross_flow_batch_count"] += int(len(pattern) > 1)
        for position, action_id in enumerate(pattern):
            count = repeats + (1 if position < partial_slots else 0)
            if count <= 0:
                continue
            first_sequence, first_ready, unit_bytes, hop_index = queue.pop_batch(
                action_id, count, layer, self.time_step_ns
            )
            next_link_id = self._emit_service_run(
                state,
                layer,
                start_ns,
                action_id,
                first_sequence,
                first_ready,
                count,
                pattern_length,
                position,
                mtu_time_ns,
                unit_bytes,
                hop_index,
                wake=False,
            )
            if next_link_id is not None:
                self.stats["bulk_downstream_enqueue_count"] += 1
                touched_links.add(next_link_id)
        for next_link_id in sorted(touched_links):
            self._wake_link(next_link_id)
        return start_ns + transmitted_slots * mtu_time_ns

    def _emit_service_run(
        self,
        state: PackedLinkState,
        layer: int,
        start_ns: float,
        action_id: str,
        first_sequence: int,
        first_ready_ns: float,
        repeats: int,
        pattern_length: int,
        position: int,
        mtu_time_ns: float,
        unit_bytes: int,
        hop_index: int,
        wake: bool = True,
    ) -> str | None:
        link = state.link
        action_runtime = self.actions[action_id]
        action_runtime.start_layer = (
            layer
            if action_runtime.start_layer is None
            else action_runtime.start_layer
        )
        action_runtime.queue_wait_ns += max(
            0.0, start_ns - first_ready_ns
        )
        first_finish_ns = start_ns + (position + 1) * mtu_time_ns
        period_ns = pattern_length * mtu_time_ns
        self.stats["fragment_hop_events"] += repeats
        self.stats["serialized_bytes"] += repeats * unit_bytes
        next_hop = hop_index + 1
        if next_hop < len(action_runtime.path):
            arrival_ns = first_finish_ns + link.latency_ns
            arrival_ns += self.topology.nodes[link.dst_node].forward_delay_ns
            release_layer = max(
                layer + 1,
                ceil_layer(arrival_ns, self.time_step_ns),
            )
            next_link_id = action_runtime.path[next_hop].link_id
            self._enqueue_stream(
                action_runtime,
                next_link_id,
                StreamSegment(
                    first_sequence,
                    repeats,
                    arrival_ns,
                    period_ns,
                    release_layer,
                    unit_bytes,
                    hop_index=next_hop,
                ),
                wake=wake,
            )
            return next_link_id

        last_slot = (repeats - 1) * pattern_length + position + 1
        last_finish_ns = start_ns + last_slot * mtu_time_ns
        last_arrival_ns = last_finish_ns + link.latency_ns
        action_runtime.data_finish_ns = max(
            action_runtime.data_finish_ns, last_arrival_ns
        )
        action_runtime.delivered_fragments += repeats
        action_runtime.delivered_bytes += repeats * unit_bytes
        if (
            action_runtime.delivered_fragments
            > action_runtime.layout.count
            or action_runtime.delivered_bytes
            > action_runtime.layout.total_bytes
        ):
            raise RuntimeError(
                f"action {action_id} received too many packed fragments"
            )
        if action_runtime.delivered_fragments == action_runtime.layout.count:
            finish_layer = max(
                layer + 1,
                ceil_layer(
                    action_runtime.data_finish_ns + action_runtime.ack_delay_ns,
                    self.time_step_ns,
                ),
            )
            self._complete_action(action_runtime, finish_layer)
        return None

    def _phase_critical_path(self) -> list[str]:
        completed = [
            phase
            for phase in self.phase_runtimes.values()
            if phase.finish_layer is not None
        ]
        if not completed:
            return []
        current = max(
            completed,
            key=lambda phase: (phase.finish_layer or 0, phase.qualified_id),
        )
        result: list[str] = []
        while current is not None:
            result.append(current.qualified_id)
            parents = [
                self.phase_runtimes[item] for item in current.dependencies
            ]
            current = (
                max(
                    parents,
                    key=lambda phase: (
                        phase.finish_layer or 0,
                        phase.qualified_id,
                    ),
                )
                if parents
                else None
            )
        result.reverse()
        return result

    def _critical_timing(self, critical_path: list[str]) -> dict[str, Any]:
        if not critical_path:
            return {
                "critical_phase_path": [],
                "critical_phase_id": None,
                "critical_path_hops": 0,
                "critical_path_serialization_ns": 0.0,
                "critical_path_propagation_ns": 0.0,
                "critical_path_forward_delay_ns": 0.0,
                "critical_path_queue_wait_ns": 0.0,
            }
        phase = self.phase_runtimes[critical_path[-1]]
        selected = max(
            (
                action
                for action in phase.actions
                if action.finish_layer is not None
            ),
            key=lambda action: (
                action.finish_layer or 0,
                action.qualified_action_id,
            ),
            default=None,
        )
        if selected is None:
            return {
                "critical_phase_path": critical_path,
                "critical_phase_id": phase.qualified_id,
                "critical_path_hops": 0,
                "critical_path_serialization_ns": 0.0,
                "critical_path_propagation_ns": 0.0,
                "critical_path_forward_delay_ns": 0.0,
                "critical_path_queue_wait_ns": 0.0,
            }
        serialization_ns = sum(
            selected.action.transfer_bytes
            / link.bandwidth_bytes_per_second
            * 1e9
            for link in selected.path
        )
        propagation_ns = sum(link.latency_ns for link in selected.path)
        forward_ns = sum(
            self.topology.nodes[link.dst_node].forward_delay_ns
            for link in selected.path[:-1]
        )
        return {
            "critical_phase_path": critical_path,
            "critical_phase_id": phase.qualified_id,
            "critical_path_hops": len(selected.path),
            "critical_path_serialization_ns": serialization_ns,
            "critical_path_propagation_ns": propagation_ns,
            "critical_path_forward_delay_ns": forward_ns,
            "critical_path_queue_wait_ns": selected.queue_wait_ns,
        }

    def _structure(self) -> dict[str, Any]:
        link_loads: dict[str, int] = defaultdict(int)
        pairs: set[tuple[int, int]] = set()
        logical_bytes_total = 0
        serialized_bytes_total = 0
        fragment_hop_transitions = 0
        for action in self.actions.values():
            logical_bytes_total += action.action.transfer_bytes
            fragment_hop_transitions += action.layout.count * len(action.path)
            serialized_bytes_total += action.action.transfer_bytes * len(
                action.path
            )
            if action.path:
                pairs.add(
                    (action.path[0].src_node, action.path[-1].dst_node)
                )
            for link in action.path:
                link_loads[link.link_id] += action.action.transfer_bytes
        loads = list(link_loads.values())
        return {
            "traffic_task_count": self.traffic_task_count,
            "used_physical_link_count": len(link_loads),
            "source_destination_pair_count": len(pairs),
            "fragment_hop_transitions": fragment_hop_transitions,
            "logical_bytes_total": logical_bytes_total,
            "serialized_bytes_total": serialized_bytes_total,
            "path_logical_byte_load": {
                "minimum": min(loads, default=0),
                "maximum": max(loads, default=0),
                "mean": sum(loads) / len(loads) if loads else 0.0,
            },
        }

    def evaluate(self) -> dict[str, Any]:
        wallclock_start = time.perf_counter()
        first_layer = True
        while True:
            self._activate_ready_phases()
            if self._all_phases_completed():
                break
            layer = 0 if first_layer else self._next_event_layer()
            first_layer = False
            if layer is None:
                self.deadlocked = True
                break
            if layer < self.current_layer:
                layer = self.current_layer
            if layer >= self.max_layers:
                self.current_layer = layer
                self.max_layers_exceeded = True
                break
            self.current_layer = layer
            self.stats["event_layers_processed"] += 1
            self._activate_ready_phases()
            if self._all_phases_completed():
                break
            due_links = self._pop_due_links(layer)
            for link_id in sorted(due_links):
                self._service_link(link_id, layer)
            if self._all_phases_completed():
                break
            if not due_links and self._next_event_layer() is None:
                self.deadlocked = True
                break

        if any(
            phase.finish_layer is not None and phase.finish_layer >= self.max_layers
            for phase in self.phase_runtimes.values()
        ):
            self.max_layers_exceeded = True
        complete = self._all_phases_completed() and not self.max_layers_exceeded
        critical_path = self._phase_critical_path() if complete else []
        total_layers = (
            max(
                (phase.finish_layer or 0 for phase in self.phase_runtimes.values()),
                default=0,
            )
            if complete
            else None
        )
        missing = sum(
            action.layout.count - action.delivered_fragments
            for action in self.actions.values()
        )
        warnings: list[str] = []
        if self.max_layers_exceeded:
            warnings.append(
                f"max_layers={self.max_layers} reached before completion"
            )
        if self.deadlocked:
            warnings.append(f"deadlocked at layer {self.current_layer}")
        elapsed_ms = (time.perf_counter() - wallclock_start) * 1000.0
        structure = self._structure()
        critical_timing = self._critical_timing(critical_path)
        validation = {
            "plan_valid": True,
            "route_valid": True,
            "bytes_conserved": complete
            and all(
                action.delivered_bytes == action.layout.total_bytes
                for action in self.actions.values()
            ),
            "phase_state_valid": self.phase_state_valid,
            "deadlocked": self.deadlocked,
            "duplicate_fragment_count": 0,
            "missing_fragment_count": missing,
        }
        return {
            "status": "completed" if complete else "incomplete",
            "total_time_layers": total_layers,
            "total_time_ns": (
                total_layers * self.time_step_ns
                if total_layers is not None
                else None
            ),
            "structure": structure,
            "timing": critical_timing,
            "validation": validation,
            "runtime": {
                "time_layers_scanned": self.current_layer,
                "active_link_scans": self.stats["active_link_scans"],
                "event_layers_processed": self.stats["event_layers_processed"],
                "lane_transition_events": self.stats["service_batch_count"],
                "fragment_hop_events": self.stats["fragment_hop_events"],
                "service_batch_count": self.stats["service_batch_count"],
                "partial_cycle_batches": self.stats["partial_cycle_batches"],
                "packed_cycle_count": self.stats["packed_cycle_count"],
                "cross_flow_batch_count": self.stats["cross_flow_batch_count"],
                "bulk_downstream_enqueue_count": self.stats[
                    "bulk_downstream_enqueue_count"
                ],
                "logical_mtu_transmissions": self.stats[
                    "logical_mtu_transmissions"
                ],
                "serialized_bytes": self.stats["serialized_bytes"],
                "wallclock_ms": elapsed_ms,
            },
            "action_count_total": len(self.actions),
            "action_count_completed": sum(
                action.finish_layer is not None
                for action in self.actions.values()
            ),
            "fragment_count_total": sum(
                action.layout.count for action in self.actions.values()
            ),
            "fragment_count_completed": sum(
                action.delivered_fragments for action in self.actions.values()
            ),
            "warnings": warnings,
            "error": None,
        }


def compact_routing(context: Any) -> dict[str, Any]:
    return {
        "mode": context.routing_mode,
        "routing_algorithm": context.routing_algorithm,
        "priority": context.priority,
        "use_shortest_paths": context.use_shortest_paths,
        "packet_spray": context.use_packet_spray,
        "transport_mode": context.transport_mode,
        "endpoint_port_encoded_in_ip": context.endpoint_port_encoded_in_ip,
        "hash_includes_transport_ports": context.hash_includes_transport_ports,
        "endpoint_selection_policy": getattr(
            context,
            "endpoint_selection_policy",
            ENDPOINT_SELECTION_POLICY,
        ),
        "endpoint_selection_seed": context.endpoint_selection_seed,
        "workload_op_types": list(context.workload_op_types),
    }


def compact_route_stats(route_policy: Any) -> dict[str, int]:
    raw = route_policy.statistics()
    keys = (
        "resolve_calls",
        "cache_hits",
        "hash_path_builds",
        "hash_hop_decisions",
        "path_cache_size",
        "route_endpoint_canonicalizations",
        "endpoint_candidate_sets_built",
        "endpoint_candidate_pairs_considered",
        "route_endpoint_stable_selections",
    )
    return {key: raw.get(key, 0) for key in keys}


def make_summary(
    case_dir: Path,
    plan: Any | None,
    context: Any | None,
    rank_domains: list[list[int]] | None,
    evaluator: PackedStreamEvaluator | None,
    result: dict[str, Any] | None,
    algorithm: str,
    error: str | None = None,
) -> dict[str, Any]:
    if result is not None and evaluator is not None:
        structure = result["structure"]
        timing = result["timing"]
        validation = result["validation"]
        runtime = result["runtime"]
        action_total = result["action_count_total"]
        action_completed = result["action_count_completed"]
        fragment_total = result["fragment_count_total"]
        fragment_completed = result["fragment_count_completed"]
        status = result["status"]
        warnings = result["warnings"]
        total_time_ns = result["total_time_ns"]
        total_time_layers = result["total_time_layers"]
    else:
        structure = {
            "traffic_task_count": 0,
            "used_physical_link_count": 0,
            "source_destination_pair_count": 0,
            "fragment_hop_transitions": 0,
            "logical_bytes_total": 0,
            "serialized_bytes_total": 0,
            "path_logical_byte_load": {
                "minimum": 0,
                "maximum": 0,
                "mean": 0.0,
            },
        }
        timing = {
            "critical_phase_path": [],
            "critical_phase_id": None,
            "critical_path_hops": 0,
            "critical_path_serialization_ns": 0.0,
            "critical_path_propagation_ns": 0.0,
            "critical_path_forward_delay_ns": 0.0,
            "critical_path_queue_wait_ns": 0.0,
        }
        validation = {
            "plan_valid": False,
            "route_valid": False,
            "bytes_conserved": False,
            "phase_state_valid": False,
            "deadlocked": False,
            "duplicate_fragment_count": 0,
            "missing_fragment_count": 0,
        }
        runtime = {
            "time_layers_scanned": 0,
            "active_link_scans": 0,
            "event_layers_processed": 0,
            "lane_transition_events": 0,
            "fragment_hop_events": 0,
            "service_batch_count": 0,
            "partial_cycle_batches": 0,
            "packed_cycle_count": 0,
            "cross_flow_batch_count": 0,
            "bulk_downstream_enqueue_count": 0,
            "logical_mtu_transmissions": 0,
            "serialized_bytes": 0,
            "wallclock_ms": 0.0,
        }
        action_total = 0
        action_completed = 0
        fragment_total = 0
        fragment_completed = 0
        status = "failed"
        warnings: list[str] = []
        total_time_ns = None
        total_time_layers = None

    if context is not None:
        structure["traffic_task_count"] = context.traffic_task_count
    rank_count = plan.rank_count if plan is not None else None
    payload_bytes = (
        plan.payload_bytes_per_rank if plan is not None else None
    )
    domain_count = len(rank_domains or [])
    route_stats = compact_route_stats(evaluator.route_policy) if evaluator else {}
    capacity_slots = None
    if evaluator is not None:
        values = {
            link.capacity_slots for link in evaluator.topology.links.values()
        }
        capacity_slots = next(iter(values)) if len(values) == 1 else sorted(values)

    return {
        "schema_version": 1,
        "artifact": "ten_summary",
        "model": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "status": status,
        "case": {
            "case_id": case_dir.name,
            "topology_id": case_dir.name.split("__", 1)[0],
            "rank_count": rank_count,
            "domain_count": domain_count,
            "payload_bytes_per_rank": payload_bytes,
        },
        "algorithm": {
            "id": algorithm,
            "phase_count_total": len(plan.phases) * domain_count if plan else 0,
            "action_count_total": action_total,
            "action_count_completed": action_completed,
            "fragment_count_total": fragment_total,
            "fragment_count_completed": fragment_completed,
        },
        "model_parameters": {
            "completion_model": COMPLETION_MODEL,
            "ack_packet_bytes": ACK_PACKET_BYTES,
            "ack_queueing": False,
            "mtu_bytes": evaluator.mtu_bytes if evaluator else MTU_BYTES,
            "time_step_ns": evaluator.time_step_ns if evaluator else None,
            "advancement_model": ADVANCEMENT_MODEL,
            "stream_representation": "periodic_mtu_segment",
            "switch_queue_model": SWITCH_QUEUE_MODEL,
            "endpoint_injection_policy": ENDPOINT_INJECTION_POLICY,
            "endpoint_injection_seed": (
                evaluator.endpoint_injection_seed
                if evaluator
                else DEFAULT_ENDPOINT_INJECTION_SEED
            ),
            "capacity_slots": capacity_slots,
            "forwarding_model": "mtu_store_and_forward",
            "propagation_model": "separate_from_serialization",
            "queue_model": QUEUE_MODEL,
            "scheduler": SCHEDULER_MODEL,
            "switch_port_queueing": True,
            "buffer_model": "unbounded",
        },
        "routing": compact_routing(context) if context else {},
        "structure": structure,
        "route_statistics": route_stats,
        "timing": {
            **timing,
            "total_time_ns": total_time_ns,
            "total_time_layers": total_time_layers,
        },
        "validation": validation,
        "runtime": runtime,
        "error": error,
        "warnings": warnings,
    }


def infer_case_inputs(
    args: argparse.Namespace, case_dir: Path
) -> tuple[int, int, str]:
    spec_path = case_dir / "experiment-spec.md"
    spec_text = (
        spec_path.read_text(encoding="utf-8", errors="ignore")
        if spec_path.is_file()
        else ""
    )
    ranks = (
        args.ranks
        if args.ranks is not None
        else infer_rank_count(spec_text)
    )
    payload = (
        args.bytes_per_rank
        if args.bytes_per_rank is not None
        else infer_payload(spec_text)
    )
    algorithm = args.algorithm_override or args.algo
    if algorithm == "auto":
        algorithm = infer_algorithm(spec_text)
    return ranks, payload, algorithm


def run_case(
    args: argparse.Namespace, case_dir: Path, output_dir: Path
) -> dict[str, Any]:
    case_dir = case_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    plan = None
    context = None
    rank_domains = None
    evaluator = None
    algorithm = args.algorithm_override or args.algo
    try:
        ranks, payload, algorithm = infer_case_inputs(args, case_dir)
        if ranks < 1 or payload <= 0:
            raise ValueError("rank count and payload must be positive")
        context = resolve_case_routing_context(
            case_dir,
            routing_mode_override=args.routing_mode,
            priority_override=args.routing_priority,
            endpoint_selection_seed=args.endpoint_selection_seed,
        )
        if context.transport_mode != "RTP" or context.workload_op_types != ("URMA_WRITE",):
            raise ValueError("ideal transaction ACK requires RTP + URMA_WRITE")
        topology = load_topology(case_dir, args.capacity_slots)
        route_policy = RoutePolicy(
            topology,
            load_route_rules(case_dir),
            context,
            endpoint_selection_case_id=case_dir.name,
        )
        spec_text = (
            (case_dir / "experiment-spec.md").read_text(
                encoding="utf-8", errors="ignore"
            )
            if (case_dir / "experiment-spec.md").is_file()
            else ""
        )
        rank_domains, _, _ = resolve_rank_domains(
            topology,
            ranks,
            spec_text,
            args.rank_nodes,
            args.rank_mapping,
        )
        plan = build_collective_plan(algorithm, ranks, payload)
        evaluator = PackedStreamEvaluator(
            plan,
            topology,
            route_policy,
            rank_domains,
            args.time_step_ns,
            args.mtu_bytes,
            args.max_actions,
            args.max_layers,
            args.endpoint_injection_seed,
        )
        evaluator.traffic_task_count = context.traffic_task_count
        result = evaluator.evaluate()
        summary = make_summary(
            case_dir,
            plan,
            context,
            rank_domains,
            evaluator,
            result,
            algorithm,
        )
    except (
        FileNotFoundError,
        ImportError,
        KeyError,
        RuntimeError,
        ValueError,
    ) as caught:
        summary = make_summary(
            case_dir,
            plan,
            context,
            rank_domains,
            evaluator,
            None,
            algorithm,
            str(caught),
        )
    summary_path = output_dir / "ten_summary.json"
    summary_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return {
        "case_id": case_dir.name,
        "case_dir": str(case_dir),
        "summary_path": summary_path.resolve(),
        "summary": summary,
    }


def resolve_case_dirs(args: argparse.Namespace) -> list[Path]:
    values = (
        args.case_dirs
        if args.case_dirs
        else ([args.case_dir] if args.case_dir else [])
    )
    if not values:
        raise ValueError("--case-dir or --case-dirs is required")
    paths = [Path(value).resolve() for value in values]
    if len(paths) > 1 and len(set(paths)) != len(paths):
        raise ValueError("case directories must be unique")
    if args.case_dirs is not None and len(paths) < 2:
        raise ValueError("--case-dirs requires at least two directories")
    return paths


def write_group_ranking(
    args: argparse.Namespace,
    output_dir: Path,
    records: list[dict[str, Any]],
) -> None:
    if any(
        record["summary"].get("model_version") != MODEL_VERSION
        or record["summary"].get("model_parameters", {}).get("completion_model")
        != COMPLETION_MODEL
        for record in records
    ):
        raise ValueError("cannot rank mixed completion models or model versions")
    completed = [
        record
        for record in records
        if record["summary"].get("status") == "completed"
        and record["summary"].get("timing", {}).get("total_time_ns")
        is not None
    ]
    completed.sort(
        key=lambda record: (
            record["summary"]["timing"]["total_time_ns"],
            record["case_id"],
        )
    )
    ranks: dict[str, int] = {}
    previous = None
    current_rank = 0
    for position, record in enumerate(completed, start=1):
        value = record["summary"]["timing"]["total_time_ns"]
        if position == 1 or value != previous:
            current_rank = position
        ranks[record["case_id"]] = current_rank
        previous = value

    rows = []
    for record in records:
        summary = record["summary"]
        rows.append(
            {
                "rank": ranks.get(record["case_id"]),
                "case_id": record["case_id"],
                "topology_id": summary.get("case", {}).get("topology_id"),
                "algorithm": summary.get("algorithm", {}).get("id"),
                "rank_count": summary.get("case", {}).get("rank_count"),
                "payload_bytes_per_rank": summary.get("case", {}).get(
                    "payload_bytes_per_rank"
                ),
                "total_time_ns": summary.get("timing", {}).get(
                    "total_time_ns"
                ),
                "total_time_layers": summary.get("timing", {}).get(
                    "total_time_layers"
                ),
                "status": summary.get("status"),
                "summary_path": os.path.relpath(
                    record["summary_path"], output_dir.resolve()
                ).replace("\\", "/"),
                "error": summary.get("error"),
            }
        )
    payload = {
        "schema_version": 1,
        "artifact": "group_ranking",
        "model": MODEL_NAME,
        "model_version": MODEL_VERSION,
        "ranking_status": (
            "complete"
            if len(completed) == len(records)
            else "partial"
            if completed
            else "failed"
        ),
        "group": {
            "group_id": args.group_id or output_dir.name,
            "selection_group": args.selection_group,
            "ranking_dimension": "allreduce_algorithm",
            "ranking_metric": "total_time_ns",
            "ranking_order": "ascending",
            "tie_policy": "same_time_same_rank",
        },
        "comparison_contract": {
            "completion_model": COMPLETION_MODEL,
            "ack_packet_bytes": ACK_PACKET_BYTES,
            "ack_queueing": False,
            "mtu_bytes": args.mtu_bytes,
            "time_step_ns": args.time_step_ns,
            "advancement_model": ADVANCEMENT_MODEL,
            "stream_representation": "periodic_mtu_segment",
            "switch_queue_model": SWITCH_QUEUE_MODEL,
            "scheduler": SCHEDULER_MODEL,
            "endpoint_injection_seed": args.endpoint_injection_seed,
        },
        "counts": {
            "case_count": len(records),
            "completed_case_count": len(completed),
            "failed_case_count": len(records) - len(completed),
        },
        "results": rows,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "group_ranking.json"
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {path}")
    if payload["ranking_status"] != "complete":
        raise SystemExit(f"group ranking status: {payload['ranking_status']}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the MTU-aware TEN theory-bound ranking evaluator."
    )
    case_group = parser.add_mutually_exclusive_group()
    case_group.add_argument("--case-dir", help="One prepared case directory")
    case_group.add_argument(
        "--case-dirs", nargs="+", help="At least two prepared case directories"
    )
    parser.add_argument("--mode", choices=("phase-dag",), default="phase-dag")
    parser.add_argument("--algorithm", dest="algorithm_override")
    parser.add_argument(
        "--algo", default="auto", choices=("auto", *SUPPORTED_ALGORITHMS)
    )
    parser.add_argument("--ranks", type=int)
    parser.add_argument(
        "--bytes-per-rank",
        type=parse_size_bytes,
        dest="bytes_per_rank",
    )
    parser.add_argument(
        "--mtu-bytes",
        type=parse_positive_int,
        default=MTU_BYTES,
    )
    parser.add_argument(
        "--time-step-ns",
        type=parse_time_ns,
        default=DEFAULT_TIME_STEP_NS,
    )
    parser.add_argument("--capacity-slots", type=parse_positive_int, default=1)
    parser.add_argument("--rank-nodes")
    parser.add_argument("--rank-mapping", choices=("linear", "round-robin"))
    parser.add_argument(
        "--routing-mode",
        default="auto",
        choices=("auto", "ub_hash_per_flow"),
    )
    parser.add_argument("--routing-priority", default="auto")
    parser.add_argument(
        "--endpoint-selection-seed",
        type=parse_nonnegative_int,
        default=DEFAULT_ENDPOINT_SELECTION_SEED,
    )
    parser.add_argument(
        "--endpoint-injection-seed",
        type=parse_nonnegative_int,
        default=DEFAULT_ENDPOINT_INJECTION_SEED,
    )
    parser.add_argument("--max-actions", type=parse_positive_int, default=1_000_000)
    parser.add_argument(
        "--max-layers", type=parse_positive_int, default=DEFAULT_MAX_LAYERS
    )
    parser.add_argument("--group-id")
    parser.add_argument(
        "--selection-group", default="allreduce_algorithm_candidates"
    )
    parser.add_argument("--output-dir")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.mode != "phase-dag":
        raise ValueError("only phase-dag mode is supported")
    case_dirs = resolve_case_dirs(args)
    if len(case_dirs) > 1 and not args.output_dir:
        raise ValueError("--output-dir is required for group ranking")

    if len(case_dirs) == 1:
        output_dir = (
            Path(args.output_dir).resolve()
            if args.output_dir
            else case_dirs[0] / "output"
        )
        record = run_case(args, case_dirs[0], output_dir)
        print(f"Wrote {record['summary_path']}")
        if record["summary"]["status"] != "completed":
            raise SystemExit(
                f"case status: {record['summary']['status']}: "
                f"{record['summary'].get('error')}"
            )
        return

    output_dir = Path(args.output_dir).resolve()
    records = [
        run_case(args, case_dir, output_dir / case_dir.name)
        for case_dir in case_dirs
    ]
    write_group_ranking(args, output_dir, records)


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
