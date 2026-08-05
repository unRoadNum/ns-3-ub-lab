#!/usr/bin/env python3
"""Coarse sparse-event TEN timing model for prepared OpenUSim RTP cases."""

from __future__ import annotations

import argparse
import csv
import hashlib
import heapq
import json
import re
import shlex
import struct
from collections import deque
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import IntEnum
from fractions import Fraction
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = 2
DEFAULT_SEGMENT_SIZE_BYTES = 4 * 1024
ACK_WIRE_BYTES = 79
ACK_GENERATION_DELAY_NS = 0
ARBITRATION_UB_SP_RR = "ub-sp-rr"
DEFAULT_ARBITRATION = ARBITRATION_UB_SP_RR
ARBITRATION_POLICIES = (ARBITRATION_UB_SP_RR,)
UINT32_MASK = 0xFFFFFFFF
MURMUR3_SEED = 0x8BADF00D

REQUIRED_CASE_FILES = (
    "node.csv",
    "topology.csv",
    "routing_table.csv",
    "traffic.csv",
    "network_attribute.txt",
)
TRANSPORT_CHANNEL_FILE = "transport_channel.csv"
TRANSPORT_CHANNEL_FIELDS = (
    "nodeId1",
    "portId1",
    "tpn1",
    "nodeId2",
    "portId2",
    "tpn2",
    "priority",
    "metric",
)

DEFAULT_ATTRIBUTES = {
    "ns3::UbApp::TransportMode": "RTP",
    "ns3::UbApp::EnableMultiPath": "false",
    "ns3::UbApp::UseShortestPaths": "true",
    "ns3::UbTransportChannel::UsePacketSpray": "false",
    "ns3::UbTransportChannel::UseShortestPaths": "true",
    "ns3::UbRoutingProcess::RoutingAlgorithm": "HASH",
}

class TenError(Exception):
    """Base error carrying a stable machine-readable code."""

    code = "ten-error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code

    def __str__(self) -> str:
        return f"[{self.code}] {super().__str__()}"


class TenInputError(TenError):
    code = "invalid-input"

    def __init__(self, path: Path, line_number: int | None, message: str) -> None:
        location = str(path)
        if line_number is not None:
            location += f":{line_number}"
        super().__init__(f"{location}: {message}")


class TenUnsupportedConfigurationError(TenError):
    def __init__(
        self,
        *,
        code: str,
        attribute: str,
        actual_value: Any,
        source: str,
    ) -> None:
        super().__init__(
            f"{attribute}={actual_value!r} from {source} is not supported by TEN V1",
            code=code,
        )


class RouteNotFoundError(TenError):
    code = "route-not-found"


class InvalidRoutePortError(TenError):
    code = "invalid-route-port"


class RouteLoopError(TenError):
    code = "route-loop"


class AmbiguousEndpointRouteError(TenError):
    code = "ambiguous-endpoint-route"


class InvalidTransportChannelError(TenInputError):
    code = "invalid-transport-channel"


class MissingExplicitTransportError(TenError):
    code = "missing-explicit-transport"


class AmbiguousExplicitTransportError(TenError):
    code = "ambiguous-explicit-transport"


class TenInvariantError(TenError):
    code = "ten-invariant-error"


class SpRrConfigurationError(TenError):
    code = "sp-rr-configuration-error"


@dataclass(frozen=True)
class NodeRecord:
    node_id: int
    node_type: str
    port_count: int
    forward_delay: str
    allocation_delay: str
    system_id: int


@dataclass(frozen=True)
class PhysicalLink:
    row_number: int
    node1: int
    port1: int
    node2: int
    port2: int
    bandwidth_bytes_per_second: Fraction
    propagation_delay_ns: int


@dataclass(frozen=True)
class TransportConnection:
    row_number: int
    node1: int
    port1: int
    tpn1: int
    node2: int
    port2: int
    tpn2: int
    priority: int
    metric: int


class TransportChannelTable:
    def __init__(self, path: Path, connections: list[TransportConnection]) -> None:
        self.path = path
        self.connections = connections
        self._by_local_peer_priority: dict[
            tuple[int, int, int], list[TransportConnection]
        ] = {}
        for connection in connections:
            self._by_local_peer_priority.setdefault(
                (connection.node1, connection.node2, connection.priority), []
            ).append(connection)
            self._by_local_peer_priority.setdefault(
                (connection.node2, connection.node1, connection.priority), []
            ).append(connection)

    def lookup(
        self,
        local_node_id: int,
        peer_node_id: int,
        priority: int,
    ) -> tuple[TransportConnection, ...]:
        return tuple(
            self._by_local_peer_priority.get(
                (local_node_id, peer_node_id, priority),
                (),
            )
        )


@dataclass(order=True)
class HopRequest:
    priority: int
    ready_ns: int
    enqueue_sequence: int
    segment_id: int = field(compare=False)
    link_id: int = field(compare=False)
    hop_index: int = field(compare=False)
    ingress_queue_slot: int | None = field(default=None, compare=False)


@dataclass
class LinkResource:
    link_id: int
    src_node_id: int
    src_port_id: int
    dst_node_id: int
    dst_port_id: int
    bandwidth_bytes_per_second: Fraction
    propagation_delay_ns: int
    next_available_ns: int = 0
    rr_voq_slot_count: int = 0
    rr_local_tp_slots_by_priority: dict[int, dict[int, int]] = field(default_factory=dict)
    rr_waiting_requests: dict[int, dict[int, deque[HopRequest]]] = field(
        default_factory=dict
    )
    rr_cursor_by_priority: dict[int, int] = field(default_factory=dict)
    rr_phase_seeded_priorities: set[int] = field(default_factory=set)
    rr_queued_request_count: int = 0
    transmitted_bytes: int = 0
    busy_time_ns: int = 0
    data_transmitted_bytes: int = 0
    data_busy_time_ns: int = 0
    ack_transmitted_bytes: int = 0
    ack_busy_time_ns: int = 0
    first_use_ns: int | None = None
    last_use_ns: int | None = None
    max_queue_depth: int = 0

    def rr_slot_count(self, priority: int) -> int:
        return self.rr_voq_slot_count + len(
            self.rr_local_tp_slots_by_priority.get(priority, {})
        )

    def register_local_tp(self, priority: int, tpn: int) -> None:
        slots = self.rr_local_tp_slots_by_priority.setdefault(priority, {})
        if tpn in slots:
            raise TenInvariantError(
                f"link {self.link_id} registered local TPN {tpn} more than once"
            )
        slots[tpn] = self.rr_voq_slot_count + len(slots)

    def local_tp_slot(self, priority: int, tpn: int) -> int:
        try:
            return self.rr_local_tp_slots_by_priority[priority][tpn]
        except KeyError as error:
            raise SpRrConfigurationError(
                f"link {self.link_id} has no preloaded local TP slot for "
                f"priority={priority}, tpn={tpn}"
            ) from error

    def enqueue_request(self, request: HopRequest, arbitration_policy: str) -> None:
        if arbitration_policy != ARBITRATION_UB_SP_RR:
            raise TenInvariantError(f"unknown arbitration policy: {arbitration_policy}")
        slot = request.ingress_queue_slot
        if slot is None:
            raise TenInvariantError("SP/RR request has no ingress queue slot")
        slot_count = self.rr_slot_count(request.priority)
        if not 0 <= slot < slot_count:
            raise TenInvariantError(
                f"link {self.link_id} request uses invalid ingress queue slot "
                f"{slot} for priority {request.priority} with {slot_count} slots"
            )
        queues = self.rr_waiting_requests.setdefault(request.priority, {})
        queues.setdefault(slot, deque()).append(request)
        self.rr_queued_request_count += 1
        queue_depth = self.rr_queued_request_count
        self.max_queue_depth = max(self.max_queue_depth, queue_depth)

    def has_waiting_request(self, arbitration_policy: str) -> bool:
        if arbitration_policy != ARBITRATION_UB_SP_RR:
            raise TenInvariantError(f"unknown arbitration policy: {arbitration_policy}")
        return self.rr_queued_request_count > 0

    def dequeue_request(self, arbitration_policy: str) -> HopRequest:
        if arbitration_policy != ARBITRATION_UB_SP_RR:
            raise TenInvariantError(f"unknown arbitration policy: {arbitration_policy}")
        if self.rr_queued_request_count <= 0:
            raise TenInvariantError(f"link {self.link_id} SP/RR queue is empty")

        for priority in sorted(self.rr_waiting_requests):
            queues = self.rr_waiting_requests[priority]
            if not any(queues.values()):
                continue
            slot_count = self.rr_slot_count(priority)
            if slot_count <= 0:
                raise TenInvariantError(
                    f"link {self.link_id} priority {priority} has no ingress queue slots"
                )
            if priority not in self.rr_phase_seeded_priorities:
                self.rr_cursor_by_priority[priority] = (
                    self.src_node_id + self.src_port_id
                ) % slot_count
                self.rr_phase_seeded_priorities.add(priority)
            else:
                self.rr_cursor_by_priority[priority] %= slot_count

            cursor = self.rr_cursor_by_priority[priority]
            for offset in range(slot_count):
                slot = (cursor + offset) % slot_count
                queue = queues.get(slot)
                if not queue:
                    continue
                request = queue.popleft()
                self.rr_cursor_by_priority[priority] = (slot + 1) % slot_count
                self.rr_queued_request_count -= 1
                return request

        raise TenInvariantError(
            f"link {self.link_id} SP/RR queue depth disagrees with its subqueues"
        )


@dataclass(frozen=True)
class LinkIndexes:
    by_id: dict[int, LinkResource]
    by_output_port: dict[tuple[int, int], LinkResource]


@dataclass(frozen=True)
class IdRange:
    start: int
    end: int

    def contains(self, value: int) -> bool:
        return self.start <= value <= self.end


@dataclass(frozen=True)
class RouteCandidate:
    out_port: int
    metric: int


@dataclass(frozen=True)
class RouteRow:
    line_number: int
    node_ids: IdRange
    destination_nodes: IdRange
    destination_ports: IdRange
    candidates: tuple[RouteCandidate, ...]

    @property
    def is_exact(self) -> bool:
        return (
            self.node_ids.start == self.node_ids.end
            and self.destination_nodes.start == self.destination_nodes.end
            and self.destination_ports.start == self.destination_ports.end
        )

    def matches(self, node_id: int, destination_node_id: int, destination_port_id: int) -> bool:
        return (
            self.node_ids.contains(node_id)
            and self.destination_nodes.contains(destination_node_id)
            and self.destination_ports.contains(destination_port_id)
        )


class RouteTable:
    def __init__(self, path: Path, rows: list[RouteRow]) -> None:
        self.path = path
        self.rows = rows
        self._exact: dict[tuple[int, int, int], list[RouteRow]] = {}
        self._ranges: list[RouteRow] = []
        for row in rows:
            if row.is_exact:
                key = (
                    row.node_ids.start,
                    row.destination_nodes.start,
                    row.destination_ports.start,
                )
                self._exact.setdefault(key, []).append(row)
            else:
                self._ranges.append(row)

    @staticmethod
    def _merge(rows: list[RouteRow], path: Path) -> tuple[RouteCandidate, ...]:
        by_port: dict[int, int] = {}
        if len(rows) > 1:
            normalized = {
                tuple((item.out_port, item.metric) for item in row.candidates) for row in rows
            }
            if len(normalized) > 1 and not all(row.is_exact for row in rows):
                lines = ", ".join(str(row.line_number) for row in rows)
                raise TenInputError(path, None, f"conflicting compressed route rows: {lines}")
        for row in rows:
            for candidate in row.candidates:
                previous = by_port.get(candidate.out_port)
                if previous is None or candidate.metric < previous:
                    by_port[candidate.out_port] = candidate.metric
        return tuple(
            RouteCandidate(out_port=port, metric=metric)
            for port, metric in sorted(by_port.items(), key=lambda item: (item[1], item[0]))
        )

    def lookup(
        self,
        node_id: int,
        destination_node_id: int,
        destination_port_id: int,
    ) -> tuple[RouteCandidate, ...]:
        key = (node_id, destination_node_id, destination_port_id)
        exact = self._exact.get(key)
        if exact:
            return self._merge(exact, self.path)
        matching = [
            row
            for row in self._ranges
            if row.matches(node_id, destination_node_id, destination_port_id)
        ]
        return self._merge(matching, self.path) if matching else ()


@dataclass(frozen=True)
class NetworkAttributeRecord:
    kind: str
    name: str
    raw_value: str
    line_number: int


@dataclass(frozen=True)
class ResolvedAttribute:
    value: str
    source: str


@dataclass
class NetworkAttributes:
    path: Path
    defaults_by_qualified_name: dict[str, str]
    globals_by_name: dict[str, str]
    records: list[NetworkAttributeRecord]
    default_line_numbers: dict[str, int]
    global_line_numbers: dict[str, int]

    def get_default(self, qualified_name: str) -> ResolvedAttribute:
        if qualified_name in self.defaults_by_qualified_name:
            line = self.default_line_numbers[qualified_name]
            return ResolvedAttribute(
                self.defaults_by_qualified_name[qualified_name],
                f"{self.path}:{line}",
            )
        if qualified_name not in DEFAULT_ATTRIBUTES:
            raise TenInputError(
                self.path,
                None,
                f"no TEN V1 default is recorded for {qualified_name}",
            )
        return ResolvedAttribute(DEFAULT_ATTRIBUTES[qualified_name], "ten-v1-recorded-ns3-default")

    def get_default_bool(self, qualified_name: str) -> tuple[bool, str]:
        resolved = self.get_default(qualified_name)
        normalized = resolved.value.strip().lower()
        if normalized not in {"true", "false"}:
            raise TenInputError(
                self.path,
                self.default_line_numbers.get(qualified_name),
                f"{qualified_name} must be true or false, got {resolved.value!r}",
            )
        return normalized == "true", resolved.source

    def get_default_enum(self, qualified_name: str) -> tuple[str, str]:
        resolved = self.get_default(qualified_name)
        return resolved.value.strip().upper(), resolved.source


@dataclass(frozen=True)
class EndpointConnection:
    source_node_id: int
    source_port_id: int
    destination_node_id: int
    destination_port_id: int
    metric: int
    source_tpn: int | None = None
    destination_tpn: int | None = None


class Direction(IntEnum):
    FORWARD = 0
    REVERSE = 1


@dataclass(frozen=True)
class RouteFlow:
    task_id: int
    source_node_id: int
    source_port_id: int
    destination_node_id: int
    destination_port_id: int
    priority: int
    direction: Direction


@dataclass(frozen=True)
class ResolvedEndpointRoute:
    endpoint: EndpointConnection
    route_link_ids: tuple[int, ...]


@dataclass
class AlgorithmMessage:
    task_id: int
    source_node_id: int
    destination_node_id: int
    payload_bytes: int
    op_type: str
    priority: int
    delay_ns: int
    phase_id: int
    dependency_phase_ids: tuple[int, ...]
    source_port_id: int | None = None
    destination_port_id: int | None = None
    source_tpn: int | None = None
    destination_tpn: int | None = None
    forward_route_link_ids: tuple[int, ...] = ()
    reverse_route_link_ids: tuple[int, ...] = ()
    data_segment_ids: list[int] = field(default_factory=list)
    remaining_data_segment_count: int = 0
    ack_segment_id: int | None = None
    start_ns: int | None = None
    payload_complete_ns: int | None = None
    ack_ready_ns: int | None = None
    transport_complete_ns: int | None = None
    visibility_delay_ns: int = 0
    completion_visible_ns: int | None = None
    forward_serialization_ns: int = 0
    forward_propagation_ns: int = 0
    forward_queueing_ns: int = 0
    reverse_ack_serialization_ns: int = 0
    reverse_ack_propagation_ns: int = 0
    reverse_ack_queueing_ns: int = 0


@dataclass
class PhaseState:
    phase_id: int
    task_ids: tuple[int, ...]
    dependency_phase_ids: tuple[int, ...]
    successor_phase_ids: tuple[int, ...] = ()
    remaining_dependency_count: int = 0
    remaining_task_count: int = 0
    unlocked: bool = False
    completed: bool = False
    unlock_ns: int | None = None
    completion_visible_ns: int | None = None


class SegmentKind(IntEnum):
    DATA = 0
    TRANSACTION_ACK = 1


class SegmentState(IntEnum):
    CREATED = 0
    QUEUED = 1
    IN_FLIGHT = 2
    COMPLETED = 3


@dataclass
class TenSegment:
    segment_id: int
    task_id: int
    segment_kind: SegmentKind
    payload_bytes: int
    wire_bytes: int
    route_link_ids: tuple[int, ...]
    segment_index: int
    next_hop_index: int = 0
    source_release_ns: int | None = None
    ready_ns: int | None = None
    destination_arrival_ns: int | None = None
    state: SegmentState = SegmentState.CREATED


@dataclass(frozen=True)
class VisibilityResolution:
    delay_ns: int
    source: str
    runtime_mode: str


@dataclass
class TenCase:
    case_dir: Path
    nodes: dict[int, NodeRecord]
    physical_links: list[PhysicalLink]
    route_table: RouteTable
    tasks: dict[int, AlgorithmMessage]
    network_attributes: NetworkAttributes
    transport_channels: TransportChannelTable | None
    experiment_spec_text: str


@dataclass(frozen=True)
class PathConfiguration:
    transport_mode: str
    transport_mode_source: str
    app_enable_multi_path: bool
    app_enable_multi_path_source: str
    app_use_shortest_paths: bool
    app_use_shortest_paths_source: str
    rtp_packet_spray_enabled: bool
    rtp_packet_spray_source: str
    transport_use_shortest_paths: bool
    transport_use_shortest_paths_source: str
    routing_algorithm: str
    routing_algorithm_source: str


@dataclass(frozen=True)
class TenSimulationResult:
    model_start_ns: int
    model_transport_finish_ns: int
    model_visible_finish_ns: int
    ten_modeled_completion_time_ns: int
    ten_visible_completion_time_ns: int
    tasks: dict[int, AlgorithmMessage]
    links: dict[int, LinkResource]
    segments: dict[int, TenSegment]
    phases: dict[int, PhaseState]


class EventType(IntEnum):
    SEGMENT_ARRIVE = 0
    PAYLOAD_COMPLETE = 1
    ACK_READY = 2
    TRANSPORT_COMPLETE = 3
    TASK_VISIBLE = 4
    PHASE_COMPLETE = 5
    PHASE_UNLOCK = 6
    SEGMENT_READY = 7
    LINK_AVAILABLE = 8


@dataclass(order=True)
class Event:
    timestamp_ns: int
    event_order: int
    sequence: int
    event_type: EventType = field(compare=False)
    object_id: int = field(compare=False)


def _decimal_fraction(value: str, kind: str) -> Fraction:
    try:
        return Fraction(Decimal(value))
    except (InvalidOperation, ValueError) as error:
        raise argparse.ArgumentTypeError(f"invalid {kind}: {value}") from error


def ceil_fraction(value: Fraction) -> int:
    return -(-value.numerator // value.denominator)


def parse_time_ns(value: str | int | float) -> int:
    text = str(value).strip().strip('"')
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*(ps|ns|us|ms|s)?", text, re.IGNORECASE)
    if not match:
        raise argparse.ArgumentTypeError(f"invalid time value: {value}")
    factors = {
        "ps": Fraction(1, 1000),
        "ns": Fraction(1),
        "us": Fraction(1000),
        "ms": Fraction(1_000_000),
        "s": Fraction(1_000_000_000),
    }
    amount = _decimal_fraction(match.group(1), "time")
    unit = (match.group(2) or "ns").lower()
    return ceil_fraction(amount * factors[unit])


def parse_size_bytes(value: str | int) -> int:
    if isinstance(value, int):
        size = value
    else:
        text = str(value).strip().strip('"')
        match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([KMGT]?i?[bB]|bytes?)?", text)
        if not match:
            raise argparse.ArgumentTypeError(f"invalid byte size: {value}")
        amount = _decimal_fraction(match.group(1), "byte size")
        unit = (match.group(2) or "B").lower()
        factors = {
            "b": 1,
            "byte": 1,
            "bytes": 1,
            "kb": 1024,
            "kib": 1024,
            "mb": 1024**2,
            "mib": 1024**2,
            "gb": 1024**3,
            "gib": 1024**3,
            "tb": 1024**4,
            "tib": 1024**4,
        }
        raw_size = amount * factors[unit]
        if raw_size.denominator != 1:
            raise argparse.ArgumentTypeError(f"byte size must resolve to an integer: {value}")
        size = raw_size.numerator
    if size <= 0:
        raise argparse.ArgumentTypeError("byte size must be greater than zero")
    return size


def parse_segment_size(value: str) -> int | None:
    if value.strip().lower() == "none":
        return None
    return parse_size_bytes(value)


def parse_bandwidth_bytes_per_second(value: str) -> Fraction:
    text = str(value).strip().strip('"')
    match = re.fullmatch(
        r"([0-9]+(?:\.[0-9]+)?)\s*([KMGT]?)([bB])(?:ps|/s)",
        text,
        re.IGNORECASE if text[-3:].lower() == "bps" and "B" not in text[-3:] else 0,
    )
    if not match:
        # Preserve b/B while accepting conventional mixed-case prefixes.
        match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([kKmMgGtT]?)([bB])(?:ps|/s)", text)
    if not match:
        raise argparse.ArgumentTypeError(f"invalid bandwidth: {value}")
    amount = _decimal_fraction(match.group(1), "bandwidth")
    prefix = match.group(2).upper()
    bit_or_byte = match.group(3)
    factor = {"": 1, "K": 1000, "M": 1000**2, "G": 1000**3, "T": 1000**4}[prefix]
    bytes_per_second = amount * factor
    if bit_or_byte == "b":
        bytes_per_second /= 8
    if bytes_per_second <= 0:
        raise argparse.ArgumentTypeError("bandwidth must be greater than zero")
    return bytes_per_second


def parse_id_range(value: str, *, path: Path, line_number: int, field_name: str) -> IdRange:
    text = value.strip()
    match = re.fullmatch(r"([0-9]+)(?:\.\.([0-9]+))?", text)
    if not match:
        raise TenInputError(path, line_number, f"invalid {field_name} range: {value!r}")
    start = int(match.group(1))
    end = int(match.group(2) or start)
    if start > end:
        raise TenInputError(path, line_number, f"{field_name} range start exceeds end")
    return IdRange(start, end)


def read_csv_rows(
    path: Path,
    *,
    skipinitialspace: bool = False,
) -> tuple[list[str], list[tuple[int, dict[str, str]]]]:
    if not path.is_file():
        raise FileNotFoundError(f"required TEN input is missing: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, skipinitialspace=skipinitialspace)
        if reader.fieldnames is None:
            raise TenInputError(path, 1, "missing CSV header")
        rows = [(line, dict(row)) for line, row in enumerate(reader, start=2)]
    return list(reader.fieldnames), rows


def require_fields(path: Path, fieldnames: Iterable[str], required: Iterable[str]) -> None:
    missing = [name for name in required if name not in fieldnames]
    if missing:
        raise TenInputError(path, 1, f"missing CSV columns: {', '.join(missing)}")


def load_nodes(path: Path) -> dict[int, NodeRecord]:
    fieldnames, rows = read_csv_rows(path)
    require_fields(path, fieldnames, ("nodeId", "nodeType", "portNum"))
    nodes: dict[int, NodeRecord] = {}
    for line_number, row in rows:
        node_range = parse_id_range(
            row["nodeId"], path=path, line_number=line_number, field_name="nodeId"
        )
        node_type = row["nodeType"].strip().upper()
        if node_type not in {"DEVICE", "SWITCH"}:
            raise TenInputError(path, line_number, f"unsupported nodeType: {node_type!r}")
        try:
            port_count = int(row["portNum"])
            system_id = int(row.get("systemId", "") or 0)
        except ValueError as error:
            raise TenInputError(path, line_number, "portNum/systemId must be integers") from error
        if port_count <= 0:
            raise TenInputError(path, line_number, "portNum must be greater than zero")
        for node_id in range(node_range.start, node_range.end + 1):
            if node_id in nodes:
                raise TenInputError(path, line_number, f"duplicate node ID {node_id}")
            nodes[node_id] = NodeRecord(
                node_id=node_id,
                node_type=node_type,
                port_count=port_count,
                forward_delay=(row.get("forwardDelay") or "").strip(),
                allocation_delay=(row.get("allocationDelay") or "").strip(),
                system_id=system_id,
            )
    if not nodes:
        raise TenInputError(path, None, "node.csv contains no nodes")
    if sorted(nodes) != list(range(len(nodes))):
        raise TenInputError(path, None, "node IDs must form a dense 0..N-1 range")
    return nodes


def load_physical_links(path: Path, nodes: dict[int, NodeRecord]) -> list[PhysicalLink]:
    fieldnames, rows = read_csv_rows(path)
    require_fields(
        path,
        fieldnames,
        ("nodeId1", "portId1", "nodeId2", "portId2", "bandwidth", "delay"),
    )
    links: list[PhysicalLink] = []
    used_ports: set[tuple[int, int]] = set()
    for line_number, row in rows:
        try:
            node1 = int(row["nodeId1"])
            port1 = int(row["portId1"])
            node2 = int(row["nodeId2"])
            port2 = int(row["portId2"])
            bandwidth = parse_bandwidth_bytes_per_second(row["bandwidth"])
            delay = parse_time_ns(row["delay"])
        except (ValueError, argparse.ArgumentTypeError) as error:
            raise TenInputError(path, line_number, str(error)) from error
        if node1 == node2:
            raise TenInputError(path, line_number, "self-linked physical nodes are not supported")
        for node_id, port_id, field_name in (
            (node1, port1, "nodeId1/portId1"),
            (node2, port2, "nodeId2/portId2"),
        ):
            if node_id not in nodes:
                raise TenInputError(
                    path,
                    line_number,
                    f"{field_name} references unknown node {node_id}",
                )
            if not 0 <= port_id < nodes[node_id].port_count:
                raise TenInputError(
                    path,
                    line_number,
                    f"port {port_id} is outside node {node_id} port range",
                )
            key = (node_id, port_id)
            if key in used_ports:
                raise TenInputError(path, line_number, f"node {node_id} port {port_id} is reused")
            used_ports.add(key)
        links.append(
            PhysicalLink(
                row_number=line_number,
                node1=node1,
                port1=port1,
                node2=node2,
                port2=port2,
                bandwidth_bytes_per_second=bandwidth,
                propagation_delay_ns=delay,
            )
        )
    if not links:
        raise TenInputError(path, None, "topology.csv contains no links")
    return links


def load_transport_channels(
    path: Path,
    nodes: dict[int, NodeRecord],
) -> TransportChannelTable:
    fieldnames, rows = read_csv_rows(path, skipinitialspace=True)
    missing = [name for name in TRANSPORT_CHANNEL_FIELDS if name not in fieldnames]
    if missing:
        raise InvalidTransportChannelError(
            path,
            1,
            f"missing CSV columns: {', '.join(missing)}",
        )

    connections: list[TransportConnection] = []
    local_tpn_rows: dict[tuple[int, int], int] = {}
    for line_number, row in rows:
        first_value = (row.get("nodeId1") or "").strip()
        if not first_value or first_value.startswith("#"):
            continue
        values: dict[str, int] = {}
        for field_name in TRANSPORT_CHANNEL_FIELDS:
            raw_value = (row.get(field_name) or "").strip()
            try:
                value = int(raw_value)
            except ValueError as error:
                raise InvalidTransportChannelError(
                    path,
                    line_number,
                    f"{field_name} must be a non-negative integer, got {raw_value!r}",
                ) from error
            if value < 0:
                raise InvalidTransportChannelError(
                    path,
                    line_number,
                    f"{field_name} must be non-negative, got {value}",
                )
            values[field_name] = value

        node1 = values["nodeId1"]
        port1 = values["portId1"]
        tpn1 = values["tpn1"]
        node2 = values["nodeId2"]
        port2 = values["portId2"]
        tpn2 = values["tpn2"]
        if node1 == node2:
            raise InvalidTransportChannelError(
                path,
                line_number,
                "transport endpoints must be different nodes",
            )
        for node_id, port_id, tpn, label in (
            (node1, port1, tpn1, "nodeId1/portId1/tpn1"),
            (node2, port2, tpn2, "nodeId2/portId2/tpn2"),
        ):
            if node_id not in nodes:
                raise InvalidTransportChannelError(
                    path,
                    line_number,
                    f"{label} references unknown node {node_id}",
                )
            if not 0 <= port_id < nodes[node_id].port_count:
                raise InvalidTransportChannelError(
                    path,
                    line_number,
                    f"port {port_id} is outside node {node_id} port range",
                )
            local_tpn_key = (node_id, tpn)
            previous_row = local_tpn_rows.get(local_tpn_key)
            if previous_row is not None:
                raise InvalidTransportChannelError(
                    path,
                    line_number,
                    f"node {node_id} TPN {tpn} is already defined at line {previous_row}",
                )
            local_tpn_rows[local_tpn_key] = line_number

        connections.append(
            TransportConnection(
                row_number=line_number,
                node1=node1,
                port1=port1,
                tpn1=tpn1,
                node2=node2,
                port2=port2,
                tpn2=tpn2,
                priority=values["priority"],
                metric=values["metric"],
            )
        )
    return TransportChannelTable(path, connections)


def load_route_table(path: Path) -> RouteTable:
    fieldnames, rows = read_csv_rows(path)
    require_fields(
        path,
        fieldnames,
        ("nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"),
    )
    route_rows: list[RouteRow] = []
    for line_number, row in rows:
        node_ids = parse_id_range(
            row["nodeId"], path=path, line_number=line_number, field_name="nodeId"
        )
        destination_nodes = parse_id_range(
            row["dstNodeId"], path=path, line_number=line_number, field_name="dstNodeId"
        )
        destination_ports = parse_id_range(
            row["dstPortId"], path=path, line_number=line_number, field_name="dstPortId"
        )
        try:
            out_ports = [int(item) for item in row["outPorts"].split()]
            metrics = [int(item) for item in row["metrics"].split()]
        except ValueError as error:
            raise TenInputError(
                path,
                line_number,
                "outPorts/metrics must contain integers",
            ) from error
        if not out_ports or len(out_ports) != len(metrics):
            raise TenInputError(
                path,
                line_number,
                "outPorts and metrics must be non-empty and have equal lengths",
            )
        if any(port < 0 for port in out_ports) or any(metric < 0 for metric in metrics):
            raise TenInputError(path, line_number, "route ports and metrics must be non-negative")
        by_port: dict[int, int] = {}
        for out_port, metric in zip(out_ports, metrics):
            previous = by_port.get(out_port)
            if previous is None or metric < previous:
                by_port[out_port] = metric
        candidates = tuple(
            RouteCandidate(out_port=port, metric=metric)
            for port, metric in sorted(by_port.items(), key=lambda item: (item[1], item[0]))
        )
        route_rows.append(
            RouteRow(
                line_number=line_number,
                node_ids=node_ids,
                destination_nodes=destination_nodes,
                destination_ports=destination_ports,
                candidates=candidates,
            )
        )
    if not route_rows:
        raise TenInputError(path, None, "routing_table.csv contains no routes")
    return RouteTable(path, route_rows)


def normalize_task_endpoints(row: dict[str, str], path: Path, line_number: int) -> tuple[int, int]:
    source = row.get("sourceNodeId")
    if source in (None, ""):
        source = row.get("sourceNode")
    destination = row.get("destNodeId")
    if destination in (None, ""):
        destination = row.get("destNode")
    if source in (None, "") or destination in (None, ""):
        raise TenInputError(path, line_number, "missing source/destination node column")
    try:
        return int(source), int(destination)
    except ValueError as error:
        raise TenInputError(
            path,
            line_number,
            "source/destination nodes must be integers",
        ) from error


def load_tasks(path: Path, nodes: dict[int, NodeRecord]) -> dict[int, AlgorithmMessage]:
    fieldnames, rows = read_csv_rows(path)
    require_fields(
        path,
        fieldnames,
        ("taskId", "dataSize(Byte)", "opType", "priority", "delay", "phaseId", "dependOnPhases"),
    )
    tasks: dict[int, AlgorithmMessage] = {}
    for line_number, row in rows:
        source, destination = normalize_task_endpoints(row, path, line_number)
        try:
            task_id = int(row["taskId"])
            payload_bytes = int(row["dataSize(Byte)"])
            priority = int(row["priority"])
            delay_ns = parse_time_ns(row["delay"])
            phase_id = int(row["phaseId"])
            dependencies = tuple(
                dict.fromkeys(int(item) for item in row["dependOnPhases"].split())
            )
        except (ValueError, argparse.ArgumentTypeError) as error:
            raise TenInputError(path, line_number, str(error)) from error
        if task_id in tasks:
            raise TenInputError(path, line_number, f"duplicate taskId {task_id}")
        if source not in nodes or destination not in nodes:
            raise TenInputError(path, line_number, "task endpoint references an unknown node")
        if nodes[source].node_type != "DEVICE" or nodes[destination].node_type != "DEVICE":
            raise TenInputError(path, line_number, "task endpoints must both be DEVICE nodes")
        if source == destination:
            raise TenInputError(path, line_number, "source and destination must differ")
        if payload_bytes <= 0:
            raise TenInputError(path, line_number, "dataSize(Byte) must be greater than zero")
        if row["opType"].strip() != "URMA_WRITE":
            raise TenUnsupportedConfigurationError(
                code="unsupported-op-type",
                attribute="traffic.csv:opType",
                actual_value=row["opType"].strip(),
                source=f"{path}:{line_number}",
            )
        if not 1 <= priority <= 255:
            raise TenInputError(path, line_number, "URMA data priority must be in 1..255")
        if phase_id in dependencies:
            raise TenInputError(path, line_number, "a phase cannot depend on itself")
        tasks[task_id] = AlgorithmMessage(
            task_id=task_id,
            source_node_id=source,
            destination_node_id=destination,
            payload_bytes=payload_bytes,
            op_type="URMA_WRITE",
            priority=priority,
            delay_ns=delay_ns,
            phase_id=phase_id,
            dependency_phase_ids=dependencies,
        )
    if not tasks:
        raise TenInputError(path, None, "traffic.csv contains no tasks")
    expected_ids = list(range(len(tasks)))
    if sorted(tasks) != expected_ids:
        raise TenInputError(path, None, "task IDs must form a dense 0..M-1 range")
    return tasks


def load_network_attributes(path: Path) -> NetworkAttributes:
    if not path.is_file():
        raise FileNotFoundError(f"required TEN input is missing: {path}")
    defaults: dict[str, str] = {}
    globals_: dict[str, str] = {}
    default_lines: dict[str, int] = {}
    global_lines: dict[str, int] = {}
    records: list[NetworkAttributeRecord] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8-sig").splitlines(), start=1
    ):
        try:
            tokens = shlex.split(line, comments=True)
        except ValueError as error:
            raise TenInputError(path, line_number, str(error)) from error
        if not tokens:
            continue
        if len(tokens) != 3:
            raise TenInputError(
                path,
                line_number,
                "expected: <default|global> <name> <value>",
            )
        kind, name, raw_value = tokens
        if kind == "default":
            if not name.startswith("ns3::"):
                raise TenInputError(
                    path,
                    line_number,
                    "default attribute must use a qualified ns3 name",
                )
            defaults[name] = raw_value
            default_lines[name] = line_number
        elif kind == "global":
            globals_[name] = raw_value
            global_lines[name] = line_number
        else:
            raise TenInputError(
                path,
                line_number,
                f"unsupported network attribute directive: {kind}",
            )
        records.append(NetworkAttributeRecord(kind, name, raw_value, line_number))
    return NetworkAttributes(
        path=path,
        defaults_by_qualified_name=defaults,
        globals_by_name=globals_,
        records=records,
        default_line_numbers=default_lines,
        global_line_numbers=global_lines,
    )


def load_case_files(case_dir: Path) -> TenCase:
    if not case_dir.is_dir():
        raise FileNotFoundError(f"TEN case directory does not exist: {case_dir}")
    for name in REQUIRED_CASE_FILES:
        if not (case_dir / name).is_file():
            raise FileNotFoundError(f"required TEN input is missing: {case_dir / name}")
    nodes = load_nodes(case_dir / "node.csv")
    links = load_physical_links(case_dir / "topology.csv", nodes)
    transport_path = case_dir / TRANSPORT_CHANNEL_FILE
    spec_path = case_dir / "experiment-spec.md"
    return TenCase(
        case_dir=case_dir,
        nodes=nodes,
        physical_links=links,
        route_table=load_route_table(case_dir / "routing_table.csv"),
        tasks=load_tasks(case_dir / "traffic.csv", nodes),
        network_attributes=load_network_attributes(case_dir / "network_attribute.txt"),
        transport_channels=(
            load_transport_channels(transport_path, nodes)
            if transport_path.is_file()
            else None
        ),
        experiment_spec_text=(
            spec_path.read_text(encoding="utf-8", errors="ignore") if spec_path.is_file() else ""
        ),
    )


def validate_path_configuration(attributes: NetworkAttributes) -> PathConfiguration:
    transport_mode, transport_source = attributes.get_default_enum("ns3::UbApp::TransportMode")
    if transport_mode != "RTP":
        raise TenUnsupportedConfigurationError(
            code="unsupported-transport-mode",
            attribute="ns3::UbApp::TransportMode",
            actual_value=transport_mode,
            source=transport_source,
        )
    multi_path, multi_path_source = attributes.get_default_bool("ns3::UbApp::EnableMultiPath")
    if multi_path:
        raise TenUnsupportedConfigurationError(
            code="unsupported-app-multipath",
            attribute="ns3::UbApp::EnableMultiPath",
            actual_value=True,
            source=multi_path_source,
        )
    packet_spray, packet_spray_source = attributes.get_default_bool(
        "ns3::UbTransportChannel::UsePacketSpray"
    )
    if packet_spray:
        raise TenUnsupportedConfigurationError(
            code="unsupported-rtp-packet-spray",
            attribute="ns3::UbTransportChannel::UsePacketSpray",
            actual_value=True,
            source=packet_spray_source,
        )
    routing_algorithm, routing_source = attributes.get_default_enum(
        "ns3::UbRoutingProcess::RoutingAlgorithm"
    )
    if routing_algorithm != "HASH":
        raise TenUnsupportedConfigurationError(
            code="unsupported-routing-algorithm",
            attribute="ns3::UbRoutingProcess::RoutingAlgorithm",
            actual_value=routing_algorithm,
            source=routing_source,
        )
    app_shortest, app_shortest_source = attributes.get_default_bool(
        "ns3::UbApp::UseShortestPaths"
    )
    transport_shortest, transport_shortest_source = attributes.get_default_bool(
        "ns3::UbTransportChannel::UseShortestPaths"
    )
    if not transport_shortest:
        raise TenUnsupportedConfigurationError(
            code="unsupported-non-shortest-routing",
            attribute="ns3::UbTransportChannel::UseShortestPaths",
            actual_value=False,
            source=transport_shortest_source,
        )
    return PathConfiguration(
        transport_mode=transport_mode,
        transport_mode_source=transport_source,
        app_enable_multi_path=multi_path,
        app_enable_multi_path_source=multi_path_source,
        app_use_shortest_paths=app_shortest,
        app_use_shortest_paths_source=app_shortest_source,
        rtp_packet_spray_enabled=packet_spray,
        rtp_packet_spray_source=packet_spray_source,
        transport_use_shortest_paths=transport_shortest,
        transport_use_shortest_paths_source=transport_shortest_source,
        routing_algorithm=routing_algorithm,
        routing_algorithm_source=routing_source,
    )


def build_directed_link_resources(case: TenCase) -> LinkIndexes:
    by_id: dict[int, LinkResource] = {}
    by_output_port: dict[tuple[int, int], LinkResource] = {}
    next_link_id = 0
    for physical in case.physical_links:
        for src_node, src_port, dst_node, dst_port in (
            (physical.node1, physical.port1, physical.node2, physical.port2),
            (physical.node2, physical.port2, physical.node1, physical.port1),
        ):
            key = (src_node, src_port)
            if key in by_output_port:
                raise TenInputError(
                    case.case_dir / "topology.csv",
                    physical.row_number,
                    f"duplicate directed output port {key}",
                )
            resource = LinkResource(
                link_id=next_link_id,
                src_node_id=src_node,
                src_port_id=src_port,
                dst_node_id=dst_node,
                dst_port_id=dst_port,
                bandwidth_bytes_per_second=physical.bandwidth_bytes_per_second,
                propagation_delay_ns=physical.propagation_delay_ns,
                rr_voq_slot_count=case.nodes[src_node].port_count,
            )
            by_id[next_link_id] = resource
            by_output_port[key] = resource
            next_link_id += 1
    return LinkIndexes(by_id=by_id, by_output_port=by_output_port)


def configure_ub_sp_rr_links(case: TenCase, links: LinkIndexes) -> None:
    table = case.transport_channels
    if table is None:
        raise SpRrConfigurationError(
            "ub-sp-rr requires transport_channel.csv so local TP slot order is explicit"
        )
    for connection in table.connections:
        for node_id, port_id, tpn in (
            (connection.node1, connection.port1, connection.tpn1),
            (connection.node2, connection.port2, connection.tpn2),
        ):
            link = links.by_output_port.get((node_id, port_id))
            if link is None:
                raise InvalidTransportChannelError(
                    table.path,
                    connection.row_number,
                    f"node {node_id} port {port_id} is not a physical output port",
                )
            link.register_local_tp(connection.priority, tpn)


def build_phase_dag(tasks: dict[int, AlgorithmMessage]) -> dict[int, PhaseState]:
    task_ids_by_phase: dict[int, list[int]] = {}
    dependencies_by_phase: dict[int, tuple[int, ...]] = {}
    for task in tasks.values():
        task_ids_by_phase.setdefault(task.phase_id, []).append(task.task_id)
        previous = dependencies_by_phase.setdefault(task.phase_id, task.dependency_phase_ids)
        if previous != task.dependency_phase_ids:
            raise TenError(
                f"phase {task.phase_id} has inconsistent dependOnPhases values",
                code="invalid-phase-dag",
            )
    phase_ids = set(task_ids_by_phase)
    for phase_id, dependencies in dependencies_by_phase.items():
        missing = [dependency for dependency in dependencies if dependency not in phase_ids]
        if missing:
            raise TenError(
                f"phase {phase_id} references unknown dependency phases {missing}",
                code="invalid-phase-dag",
            )
    successors: dict[int, list[int]] = {phase_id: [] for phase_id in phase_ids}
    indegree = {phase_id: len(dependencies_by_phase[phase_id]) for phase_id in phase_ids}
    for phase_id, dependencies in dependencies_by_phase.items():
        for dependency in dependencies:
            successors[dependency].append(phase_id)
    queue = sorted(phase_id for phase_id, degree in indegree.items() if degree == 0)
    visited: list[int] = []
    while queue:
        phase_id = queue.pop(0)
        visited.append(phase_id)
        for successor in sorted(successors[phase_id]):
            indegree[successor] -= 1
            if indegree[successor] == 0:
                queue.append(successor)
                queue.sort()
    if len(visited) != len(phase_ids):
        raise TenError("phase dependencies contain a cycle", code="invalid-phase-dag")
    return {
        phase_id: PhaseState(
            phase_id=phase_id,
            task_ids=tuple(sorted(task_ids_by_phase[phase_id])),
            dependency_phase_ids=dependencies_by_phase[phase_id],
            successor_phase_ids=tuple(sorted(successors[phase_id])),
            remaining_dependency_count=len(dependencies_by_phase[phase_id]),
            remaining_task_count=len(task_ids_by_phase[phase_id]),
        )
        for phase_id in sorted(phase_ids)
    }


def node_id_to_ip(node_id: int, port_id: int | None = None) -> int:
    value = 0x0A000000 + ((node_id // 256) * 0x00010000) + ((node_id % 256) * 0x100)
    if port_id is not None:
        value += (port_id + 1) % 256
    return value & UINT32_MASK


def _rotl32(value: int, count: int) -> int:
    value &= UINT32_MASK
    return ((value << count) | (value >> (32 - count))) & UINT32_MASK


def _fmix32(value: int) -> int:
    value ^= value >> 16
    value = (value * 0x85EBCA6B) & UINT32_MASK
    value ^= value >> 13
    value = (value * 0xC2B2AE35) & UINT32_MASK
    value ^= value >> 16
    return value & UINT32_MASK


def ns3_hash64(data: bytes) -> int:
    """Return ns-3's default Murmur3 x86-128 first 64 bits."""

    c1, c2, c3, c4 = 0x239B961B, 0xAB0E9789, 0x38B34AE5, 0xA1E38B93
    h1 = h2 = h3 = h4 = MURMUR3_SEED
    block_count = len(data) // 16
    for index in range(block_count):
        k1, k2, k3, k4 = struct.unpack_from("<IIII", data, index * 16)
        k1 = (k1 * c1) & UINT32_MASK
        k1 = (_rotl32(k1, 15) * c2) & UINT32_MASK
        h1 ^= k1
        h1 = (_rotl32(h1, 19) + h2) & UINT32_MASK
        h1 = (h1 * 5 + 0x561CCD1B) & UINT32_MASK

        k2 = (k2 * c2) & UINT32_MASK
        k2 = (_rotl32(k2, 16) * c3) & UINT32_MASK
        h2 ^= k2
        h2 = (_rotl32(h2, 17) + h3) & UINT32_MASK
        h2 = (h2 * 5 + 0x0BCAA747) & UINT32_MASK

        k3 = (k3 * c3) & UINT32_MASK
        k3 = (_rotl32(k3, 17) * c4) & UINT32_MASK
        h3 ^= k3
        h3 = (_rotl32(h3, 15) + h4) & UINT32_MASK
        h3 = (h3 * 5 + 0x96CD1C35) & UINT32_MASK

        k4 = (k4 * c4) & UINT32_MASK
        k4 = (_rotl32(k4, 18) * c1) & UINT32_MASK
        h4 ^= k4
        h4 = (_rotl32(h4, 13) + h1) & UINT32_MASK
        h4 = (h4 * 5 + 0x32AC3B17) & UINT32_MASK

    tail = data[block_count * 16 :]
    k1 = k2 = k3 = k4 = 0
    if len(tail) >= 15:
        k4 ^= tail[14] << 16
    if len(tail) >= 14:
        k4 ^= tail[13] << 8
    if len(tail) >= 13:
        k4 ^= tail[12]
        k4 = (k4 * c4) & UINT32_MASK
        k4 = (_rotl32(k4, 18) * c1) & UINT32_MASK
        h4 ^= k4
    if len(tail) >= 12:
        k3 ^= tail[11] << 24
    if len(tail) >= 11:
        k3 ^= tail[10] << 16
    if len(tail) >= 10:
        k3 ^= tail[9] << 8
    if len(tail) >= 9:
        k3 ^= tail[8]
        k3 = (k3 * c3) & UINT32_MASK
        k3 = (_rotl32(k3, 17) * c4) & UINT32_MASK
        h3 ^= k3
    if len(tail) >= 8:
        k2 ^= tail[7] << 24
    if len(tail) >= 7:
        k2 ^= tail[6] << 16
    if len(tail) >= 6:
        k2 ^= tail[5] << 8
    if len(tail) >= 5:
        k2 ^= tail[4]
        k2 = (k2 * c2) & UINT32_MASK
        k2 = (_rotl32(k2, 16) * c3) & UINT32_MASK
        h2 ^= k2
    if len(tail) >= 4:
        k1 ^= tail[3] << 24
    if len(tail) >= 3:
        k1 ^= tail[2] << 16
    if len(tail) >= 2:
        k1 ^= tail[1] << 8
    if len(tail) >= 1:
        k1 ^= tail[0]
        k1 = (k1 * c1) & UINT32_MASK
        k1 = (_rotl32(k1, 15) * c2) & UINT32_MASK
        h1 ^= k1

    length = len(data)
    h1 ^= length
    h2 ^= length
    h3 ^= length
    h4 ^= length
    h1 = (h1 + h2 + h3 + h4) & UINT32_MASK
    h2 = (h2 + h1) & UINT32_MASK
    h3 = (h3 + h1) & UINT32_MASK
    h4 = (h4 + h1) & UINT32_MASK
    h1, h2, h3, h4 = map(_fmix32, (h1, h2, h3, h4))
    h1 = (h1 + h2 + h3 + h4) & UINT32_MASK
    h2 = (h2 + h1) & UINT32_MASK
    return (h2 << 32) | h1


def calculate_route_hash(flow: RouteFlow, current_node_id: int) -> int:
    # URMA/RTP per-flow routing leaves UDP transport ports out of the hash.
    data = struct.pack(
        ">IIHHBI",
        node_id_to_ip(flow.source_node_id, flow.source_port_id),
        node_id_to_ip(flow.destination_node_id, flow.destination_port_id),
        0,
        0,
        flow.priority,
        node_id_to_ip(current_node_id),
    )
    return ns3_hash64(data)


def select_intermediate_out_port(
    flow: RouteFlow,
    current_node_id: int,
    incoming_port_id: int,
    candidates: tuple[RouteCandidate, ...],
) -> int:
    if not candidates:
        raise RouteNotFoundError(
            f"task {flow.task_id}: no route candidates at node {current_node_id}"
        )
    shortest_metric = min(candidate.metric for candidate in candidates)
    ports = sorted(
        {
            candidate.out_port
            for candidate in candidates
            if candidate.metric == shortest_metric and candidate.out_port != incoming_port_id
        }
    )
    if not ports:
        raise RouteNotFoundError(
            f"task {flow.task_id}: no shortest route remains after excluding incoming port "
            f"{incoming_port_id} at node {current_node_id}"
        )
    if len(ports) == 1:
        return ports[0]
    return ports[calculate_route_hash(flow, current_node_id) % len(ports)]


def resolve_route(flow: RouteFlow, route_table: RouteTable, links: LinkIndexes) -> tuple[int, ...]:
    first_link = links.by_output_port.get((flow.source_node_id, flow.source_port_id))
    if first_link is None:
        raise InvalidRoutePortError(
            f"task {flow.task_id}: node {flow.source_node_id} source port "
            f"{flow.source_port_id} has no directed physical link"
        )
    route_link_ids = [first_link.link_id]
    visited_nodes = {flow.source_node_id}
    current_node = first_link.dst_node_id
    incoming_port = first_link.dst_port_id
    while current_node != flow.destination_node_id:
        if current_node in visited_nodes:
            raise RouteLoopError(f"task {flow.task_id}: route loops at node {current_node}")
        visited_nodes.add(current_node)
        candidates = route_table.lookup(
            current_node,
            flow.destination_node_id,
            flow.destination_port_id,
        )
        out_port = select_intermediate_out_port(
            flow,
            current_node,
            incoming_port,
            candidates,
        )
        link = links.by_output_port.get((current_node, out_port))
        if link is None:
            raise InvalidRoutePortError(
                f"task {flow.task_id}: route selects missing node {current_node} port {out_port}"
            )
        route_link_ids.append(link.link_id)
        current_node = link.dst_node_id
        incoming_port = link.dst_port_id
    last_link = links.by_id[route_link_ids[-1]]
    if last_link.dst_port_id != flow.destination_port_id:
        raise InvalidRoutePortError(
            f"task {flow.task_id}: route reaches destination node {flow.destination_node_id} "
            f"through port {last_link.dst_port_id}, expected {flow.destination_port_id}"
        )
    return tuple(route_link_ids)


def build_endpoint_candidates(
    task: AlgorithmMessage,
    case: TenCase,
    app_use_shortest_paths: bool,
) -> list[EndpointConnection]:
    candidates: list[EndpointConnection] = []
    destination_node = case.nodes[task.destination_node_id]
    for destination_port in range(destination_node.port_count):
        route_entries = case.route_table.lookup(
            task.source_node_id,
            task.destination_node_id,
            destination_port,
        )
        if not route_entries:
            continue
        minimum = min(entry.metric for entry in route_entries)
        shortest = [entry for entry in route_entries if entry.metric == minimum]
        other = [entry for entry in route_entries if entry.metric != minimum]
        # ReserveNewTpConnections uses shortest entries unless non-shortest mode
        # has an explicit other-route set for this destination port.
        selected = shortest if app_use_shortest_paths or not other else other
        for entry in selected:
            candidates.append(
                EndpointConnection(
                    source_node_id=task.source_node_id,
                    source_port_id=entry.out_port,
                    destination_node_id=task.destination_node_id,
                    destination_port_id=destination_port,
                    metric=entry.metric,
                )
            )
    unique: dict[tuple[int, int, int, int], EndpointConnection] = {}
    for endpoint in candidates:
        key = (
            endpoint.source_node_id,
            endpoint.source_port_id,
            endpoint.destination_node_id,
            endpoint.destination_port_id,
        )
        previous = unique.get(key)
        if previous is None or endpoint.metric < previous.metric:
            unique[key] = endpoint
    return list(unique.values())


def build_explicit_endpoint(task: AlgorithmMessage, case: TenCase) -> EndpointConnection:
    table = case.transport_channels
    if table is None:
        raise TenInvariantError("explicit endpoint lookup requires transport_channel.csv")
    matches = table.lookup(
        task.source_node_id,
        task.destination_node_id,
        task.priority,
    )
    if not matches:
        raise MissingExplicitTransportError(
            f"task {task.task_id}: {table.path} has no connection for "
            f"source={task.source_node_id}, destination={task.destination_node_id}, "
            f"priority={task.priority}"
        )
    if len(matches) != 1:
        rendered = [
            {
                "line": connection.row_number,
                "node1": connection.node1,
                "port1": connection.port1,
                "node2": connection.node2,
                "port2": connection.port2,
                "metric": connection.metric,
            }
            for connection in matches[:8]
        ]
        raise AmbiguousExplicitTransportError(
            f"task {task.task_id}: {table.path} defines {len(matches)} connections for "
            f"source={task.source_node_id}, destination={task.destination_node_id}, "
            f"priority={task.priority}: {rendered}"
        )

    connection = matches[0]
    if connection.node1 == task.source_node_id:
        source_port = connection.port1
        destination_port = connection.port2
        source_tpn = connection.tpn1
        destination_tpn = connection.tpn2
    else:
        source_port = connection.port2
        destination_port = connection.port1
        source_tpn = connection.tpn2
        destination_tpn = connection.tpn1
    return EndpointConnection(
        source_node_id=task.source_node_id,
        source_port_id=source_port,
        destination_node_id=task.destination_node_id,
        destination_port_id=destination_port,
        metric=connection.metric,
        source_tpn=source_tpn,
        destination_tpn=destination_tpn,
    )


def resolve_task_routes(
    task: AlgorithmMessage,
    case: TenCase,
    links: LinkIndexes,
    configuration: PathConfiguration,
) -> None:
    resolved: list[ResolvedEndpointRoute] = []
    endpoints = (
        [build_explicit_endpoint(task, case)]
        if case.transport_channels is not None
        else build_endpoint_candidates(
            task,
            case,
            configuration.app_use_shortest_paths,
        )
    )
    for endpoint in endpoints:
        flow = RouteFlow(
            task_id=task.task_id,
            source_node_id=endpoint.source_node_id,
            source_port_id=endpoint.source_port_id,
            destination_node_id=endpoint.destination_node_id,
            destination_port_id=endpoint.destination_port_id,
            priority=task.priority,
            direction=Direction.FORWARD,
        )
        try:
            route = resolve_route(flow, case.route_table, links)
        except RouteNotFoundError:
            continue
        resolved.append(ResolvedEndpointRoute(endpoint, route))
    deduplicated: dict[
        tuple[int, int, int, int, tuple[int, ...]], ResolvedEndpointRoute
    ] = {}
    for item in resolved:
        key = (
            item.endpoint.source_node_id,
            item.endpoint.source_port_id,
            item.endpoint.destination_node_id,
            item.endpoint.destination_port_id,
            item.route_link_ids,
        )
        deduplicated[key] = item
    resolved = list(deduplicated.values())
    if not resolved:
        raise RouteNotFoundError(
            f"task {task.task_id}: no complete endpoint route from "
            f"{task.source_node_id} to {task.destination_node_id}"
        )
    if len(resolved) != 1:
        rendered = [
            {
                "source_port": item.endpoint.source_port_id,
                "destination_port": item.endpoint.destination_port_id,
                "route": item.route_link_ids,
            }
            for item in resolved[:8]
        ]
        raise AmbiguousEndpointRouteError(
            f"task {task.task_id}: strict endpoint selection found {len(resolved)} routes: "
            f"{rendered}"
        )
    forward = resolved[0]
    task.source_port_id = forward.endpoint.source_port_id
    task.destination_port_id = forward.endpoint.destination_port_id
    task.source_tpn = forward.endpoint.source_tpn
    task.destination_tpn = forward.endpoint.destination_tpn
    task.forward_route_link_ids = forward.route_link_ids
    ack_flow = RouteFlow(
        task_id=task.task_id,
        source_node_id=task.destination_node_id,
        source_port_id=task.destination_port_id,
        destination_node_id=task.source_node_id,
        destination_port_id=task.source_port_id,
        priority=task.priority,
        direction=Direction.REVERSE,
    )
    task.reverse_route_link_ids = resolve_route(ack_flow, case.route_table, links)


def resolve_all_task_routes(
    case: TenCase,
    links: LinkIndexes,
    configuration: PathConfiguration,
) -> None:
    for task_id in sorted(case.tasks):
        resolve_task_routes(case.tasks[task_id], case, links, configuration)


def split_tasks_into_segments(
    tasks: dict[int, AlgorithmMessage], segment_size_bytes: int | None
) -> dict[int, TenSegment]:
    segments: dict[int, TenSegment] = {}
    next_segment_id = 0
    for task_id in sorted(tasks):
        task = tasks[task_id]
        remaining = task.payload_bytes
        segment_index = 0
        while remaining > 0:
            payload = (
                remaining
                if segment_size_bytes is None
                else min(remaining, segment_size_bytes)
            )
            segment = TenSegment(
                segment_id=next_segment_id,
                task_id=task.task_id,
                segment_kind=SegmentKind.DATA,
                payload_bytes=payload,
                wire_bytes=payload,
                route_link_ids=task.forward_route_link_ids,
                segment_index=segment_index,
            )
            segments[next_segment_id] = segment
            task.data_segment_ids.append(next_segment_id)
            next_segment_id += 1
            segment_index += 1
            remaining -= payload
        task.remaining_data_segment_count = len(task.data_segment_ids)
    return segments


def _infer_spec_quantity(spec_text: str, key: str) -> str | None:
    matches = re.findall(
        rf"\b{re.escape(key)}\b`?\s*[:=]\s*`?([0-9]+(?:\.[0-9]+)?\s*(?:ps|ns|us|ms|s))",
        spec_text,
        re.IGNORECASE,
    )
    unique = list(dict.fromkeys(value.replace(" ", "") for value in matches))
    if len(unique) > 1:
        raise TenError(
            f"experiment-spec.md contains multiple {key} values: {unique}",
            code="ambiguous-runtime-metadata",
        )
    return unique[0] if unique else None


def resolve_dependency_visibility_delay(
    case: TenCase,
    explicit_delay_ns: int | None,
    requested_runtime_mode: str,
) -> VisibilityResolution:
    has_dependencies = any(task.dependency_phase_ids for task in case.tasks.values())
    runtime_mode = requested_runtime_mode
    if runtime_mode == "auto":
        mtp_match = re.search(r"\bmtp_threads\b`?\s*[:=]\s*`?([0-9]+)", case.experiment_spec_text)
        runtime_mode = "mtp" if mtp_match and int(mtp_match.group(1)) > 1 else "single"
    if explicit_delay_ns is not None:
        return VisibilityResolution(
            explicit_delay_ns,
            "cli:--dependency-visibility-delay",
            runtime_mode,
        )
    spec_delay = _infer_spec_quantity(case.experiment_spec_text, "dependency_visibility_delay")
    if spec_delay is not None:
        return VisibilityResolution(
            parse_time_ns(spec_delay),
            "experiment-spec.md:dependency_visibility_delay",
            runtime_mode,
        )
    if not has_dependencies:
        return VisibilityResolution(0, "zero-no-dependencies", runtime_mode)
    candidates: list[int] = []
    if runtime_mode == "mtp":
        candidates.extend(
            link.propagation_delay_ns
            for link in case.physical_links
            if link.propagation_delay_ns > 0
        )
    elif runtime_mode == "mpi":
        candidates.extend(
            link.propagation_delay_ns
            for link in case.physical_links
            if case.nodes[link.node1].system_id != case.nodes[link.node2].system_id
        )
    if candidates:
        return VisibilityResolution(
            min(candidates),
            "runtime-inferred:min-eligible-link-delay",
            runtime_mode,
        )
    raise TenError(
        "traffic.csv has phase dependencies but dependency visibility delay cannot be resolved; "
        "pass --dependency-visibility-delay",
        code="unresolved-dependency-visibility-delay",
    )


class TenScheduler:
    def __init__(
        self,
        *,
        links: dict[int, LinkResource],
        tasks: dict[int, AlgorithmMessage],
        phases: dict[int, PhaseState],
        segments: dict[int, TenSegment],
        visibility_delay_ns: int,
        arbitration_policy: str,
    ) -> None:
        self.links = links
        self.tasks = tasks
        self.phases = phases
        self.segments = segments
        self.visibility_delay_ns = visibility_delay_ns
        self.arbitration_policy = arbitration_policy
        self.event_queue: list[Event] = []
        self.in_flight_hop_by_segment: dict[int, int] = {}
        self._event_sequence = 0
        self._enqueue_sequence = 0
        self._next_segment_id = max(segments, default=-1) + 1
        for task in tasks.values():
            task.visibility_delay_ns = visibility_delay_ns

    def resolve_ingress_queue_slot(
        self,
        segment: TenSegment,
        task: AlgorithmMessage,
        link: LinkResource,
    ) -> int | None:
        if self.arbitration_policy != ARBITRATION_UB_SP_RR:
            raise TenInvariantError(f"unknown arbitration policy: {self.arbitration_policy}")

        if segment.next_hop_index == 0:
            tpn = (
                task.source_tpn
                if segment.segment_kind == SegmentKind.DATA
                else task.destination_tpn
            )
            if tpn is None:
                raise SpRrConfigurationError(
                    f"task {task.task_id} has no explicit local TPN for "
                    f"{segment.segment_kind.name.lower()} scheduling"
                )
            return link.local_tp_slot(task.priority, tpn)

        previous_link_id = segment.route_link_ids[segment.next_hop_index - 1]
        previous_link = self.links[previous_link_id]
        if previous_link.dst_node_id != link.src_node_id:
            raise TenInvariantError(
                f"segment {segment.segment_id} route is discontinuous between links "
                f"{previous_link_id} and {link.link_id}"
            )
        ingress_port = previous_link.dst_port_id
        if not 0 <= ingress_port < link.rr_voq_slot_count:
            raise TenInvariantError(
                f"segment {segment.segment_id} reaches link {link.link_id} through invalid "
                f"ingress port {ingress_port}"
            )
        return ingress_port

    def push_event(self, timestamp_ns: int, event_type: EventType, object_id: int) -> None:
        if timestamp_ns < 0:
            raise TenInvariantError("cannot schedule an event at a negative time")
        heapq.heappush(
            self.event_queue,
            Event(timestamp_ns, int(event_type), self._event_sequence, event_type, object_id),
        )
        self._event_sequence += 1

    def initialize_event_queue(self) -> None:
        for phase in self.phases.values():
            if phase.remaining_dependency_count == 0:
                self.push_event(0, EventType.PHASE_UNLOCK, phase.phase_id)

    def handle_phase_unlock(self, event: Event) -> None:
        phase = self.phases[event.object_id]
        if phase.unlocked:
            raise TenInvariantError(f"phase {phase.phase_id} unlocked twice")
        phase.unlocked = True
        phase.unlock_ns = event.timestamp_ns
        for task_id in phase.task_ids:
            task = self.tasks[task_id]
            task.start_ns = event.timestamp_ns + task.delay_ns
            for segment_id in task.data_segment_ids:
                segment = self.segments[segment_id]
                segment.source_release_ns = task.start_ns
                self.push_event(task.start_ns, EventType.SEGMENT_READY, segment.segment_id)

    def handle_segment_ready(self, event: Event, affected_links: set[int]) -> None:
        segment = self.segments[event.object_id]
        if segment.state not in {SegmentState.CREATED, SegmentState.IN_FLIGHT}:
            raise TenInvariantError(
                f"segment {segment.segment_id} cannot become ready from state {segment.state.name}"
            )
        if not 0 <= segment.next_hop_index < len(segment.route_link_ids):
            raise TenInvariantError(f"segment {segment.segment_id} has invalid next hop")
        link_id = segment.route_link_ids[segment.next_hop_index]
        task = self.tasks[segment.task_id]
        link = self.links[link_id]
        request = HopRequest(
            priority=task.priority,
            ready_ns=event.timestamp_ns,
            enqueue_sequence=self._enqueue_sequence,
            segment_id=segment.segment_id,
            link_id=link_id,
            hop_index=segment.next_hop_index,
            ingress_queue_slot=self.resolve_ingress_queue_slot(segment, task, link),
        )
        self._enqueue_sequence += 1
        link.enqueue_request(request, self.arbitration_policy)
        segment.ready_ns = event.timestamp_ns
        segment.state = SegmentState.QUEUED
        affected_links.add(link_id)

    def arbitrate_link(self, link_id: int, current_time_ns: int) -> None:
        link = self.links[link_id]
        if link.next_available_ns > current_time_ns or not link.has_waiting_request(
            self.arbitration_policy
        ):
            return
        request = link.dequeue_request(self.arbitration_policy)
        segment = self.segments[request.segment_id]
        if segment.state != SegmentState.QUEUED or request.hop_index != segment.next_hop_index:
            raise TenInvariantError(f"segment {segment.segment_id} queue state is inconsistent")
        start_ns = max(current_time_ns, request.ready_ns, link.next_available_ns)
        serialization_ns = ceil_fraction(
            Fraction(segment.wire_bytes * 1_000_000_000, 1)
            / link.bandwidth_bytes_per_second
        )
        if serialization_ns <= 0:
            raise TenInvariantError("non-empty segment has non-positive serialization time")
        tx_end_ns = start_ns + serialization_ns
        arrival_ns = tx_end_ns + link.propagation_delay_ns
        queueing_ns = start_ns - request.ready_ns
        task = self.tasks[segment.task_id]
        if segment.segment_kind == SegmentKind.DATA:
            task.forward_queueing_ns += queueing_ns
            task.forward_serialization_ns += serialization_ns
            task.forward_propagation_ns += link.propagation_delay_ns
            link.data_transmitted_bytes += segment.wire_bytes
            link.data_busy_time_ns += serialization_ns
        else:
            task.reverse_ack_queueing_ns += queueing_ns
            task.reverse_ack_serialization_ns += serialization_ns
            task.reverse_ack_propagation_ns += link.propagation_delay_ns
            link.ack_transmitted_bytes += segment.wire_bytes
            link.ack_busy_time_ns += serialization_ns
        link.next_available_ns = tx_end_ns
        link.transmitted_bytes += segment.wire_bytes
        link.busy_time_ns += serialization_ns
        link.first_use_ns = (
            start_ns if link.first_use_ns is None else min(link.first_use_ns, start_ns)
        )
        link.last_use_ns = (
            tx_end_ns if link.last_use_ns is None else max(link.last_use_ns, tx_end_ns)
        )
        segment.state = SegmentState.IN_FLIGHT
        self.in_flight_hop_by_segment[segment.segment_id] = request.hop_index
        self.push_event(tx_end_ns, EventType.LINK_AVAILABLE, link.link_id)
        self.push_event(arrival_ns, EventType.SEGMENT_ARRIVE, segment.segment_id)

    def handle_segment_arrive(self, event: Event) -> None:
        segment = self.segments[event.object_id]
        hop_index = self.in_flight_hop_by_segment.pop(segment.segment_id, None)
        if hop_index is None or hop_index != segment.next_hop_index:
            raise TenInvariantError(f"segment {segment.segment_id} hop index mismatch")
        if hop_index == len(segment.route_link_ids) - 1:
            segment.destination_arrival_ns = event.timestamp_ns
            segment.state = SegmentState.COMPLETED
            self.complete_segment(segment, event.timestamp_ns)
            return
        segment.next_hop_index += 1
        self.push_event(event.timestamp_ns, EventType.SEGMENT_READY, segment.segment_id)

    def complete_segment(self, segment: TenSegment, timestamp_ns: int) -> None:
        task = self.tasks[segment.task_id]
        if segment.segment_kind == SegmentKind.DATA:
            task.remaining_data_segment_count -= 1
            if task.remaining_data_segment_count < 0:
                raise TenInvariantError(f"task {task.task_id} data segment count underflow")
            if task.remaining_data_segment_count == 0:
                self.push_event(timestamp_ns, EventType.PAYLOAD_COMPLETE, task.task_id)
            return
        self.push_event(timestamp_ns, EventType.TRANSPORT_COMPLETE, task.task_id)

    def handle_payload_complete(self, event: Event) -> None:
        task = self.tasks[event.object_id]
        if task.payload_complete_ns is not None:
            raise TenInvariantError(f"task {task.task_id} payload completed twice")
        task.payload_complete_ns = event.timestamp_ns
        ack = TenSegment(
            segment_id=self._next_segment_id,
            task_id=task.task_id,
            segment_kind=SegmentKind.TRANSACTION_ACK,
            payload_bytes=0,
            wire_bytes=ACK_WIRE_BYTES,
            route_link_ids=task.reverse_route_link_ids,
            segment_index=0,
        )
        self._next_segment_id += 1
        self.segments[ack.segment_id] = ack
        task.ack_segment_id = ack.segment_id
        task.ack_ready_ns = event.timestamp_ns + ACK_GENERATION_DELAY_NS
        ack.source_release_ns = task.ack_ready_ns
        self.push_event(task.ack_ready_ns, EventType.ACK_READY, ack.segment_id)

    def handle_transport_complete(self, event: Event) -> None:
        task = self.tasks[event.object_id]
        if task.transport_complete_ns is not None:
            raise TenInvariantError(f"task {task.task_id} completed twice")
        task.transport_complete_ns = event.timestamp_ns
        self.push_event(
            event.timestamp_ns + task.visibility_delay_ns,
            EventType.TASK_VISIBLE,
            task.task_id,
        )

    def handle_task_visible(self, event: Event) -> None:
        task = self.tasks[event.object_id]
        if task.completion_visible_ns is not None:
            raise TenInvariantError(f"task {task.task_id} became visible twice")
        task.completion_visible_ns = event.timestamp_ns
        phase = self.phases[task.phase_id]
        phase.remaining_task_count -= 1
        if phase.remaining_task_count < 0:
            raise TenInvariantError(f"phase {phase.phase_id} task count underflow")
        if phase.remaining_task_count == 0:
            self.push_event(event.timestamp_ns, EventType.PHASE_COMPLETE, phase.phase_id)

    def handle_phase_complete(self, event: Event) -> None:
        phase = self.phases[event.object_id]
        if phase.completed:
            raise TenInvariantError(f"phase {phase.phase_id} completed twice")
        phase.completed = True
        phase.completion_visible_ns = event.timestamp_ns
        for successor_id in phase.successor_phase_ids:
            successor = self.phases[successor_id]
            successor.remaining_dependency_count -= 1
            if successor.remaining_dependency_count < 0:
                raise TenInvariantError(f"phase {successor_id} dependency count underflow")
            if successor.remaining_dependency_count == 0:
                self.push_event(event.timestamp_ns, EventType.PHASE_UNLOCK, successor_id)

    def assert_all_work_completed(self) -> None:
        if self.in_flight_hop_by_segment:
            raise TenInvariantError("event queue drained with segments still in flight")
        for link in self.links.values():
            if link.has_waiting_request(self.arbitration_policy):
                raise TenInvariantError(f"link {link.link_id} retains queued segments")
            if link.busy_time_ns != link.data_busy_time_ns + link.ack_busy_time_ns:
                raise TenInvariantError(f"link {link.link_id} busy-time accounting mismatch")
        for task in self.tasks.values():
            if (
                task.remaining_data_segment_count != 0
                or task.transport_complete_ns is None
                or task.completion_visible_ns is None
                or task.ack_segment_id is None
            ):
                raise TenInvariantError(f"task {task.task_id} did not complete")
            payload_sum = sum(self.segments[item].payload_bytes for item in task.data_segment_ids)
            if payload_sum != task.payload_bytes:
                raise TenInvariantError(f"task {task.task_id} payload segmentation mismatch")
        if not all(phase.completed for phase in self.phases.values()):
            raise TenInvariantError("one or more phases did not complete")

    def build_result(self) -> TenSimulationResult:
        starts = [task.start_ns for task in self.tasks.values()]
        finishes = [task.transport_complete_ns for task in self.tasks.values()]
        visible_finishes = [task.completion_visible_ns for task in self.tasks.values()]
        if any(value is None for value in starts + finishes + visible_finishes):
            raise TenInvariantError("completion result contains unresolved task times")
        model_start = min(int(value) for value in starts if value is not None)
        model_finish = max(int(value) for value in finishes if value is not None)
        visible_finish = max(int(value) for value in visible_finishes if value is not None)
        return TenSimulationResult(
            model_start_ns=model_start,
            model_transport_finish_ns=model_finish,
            model_visible_finish_ns=visible_finish,
            ten_modeled_completion_time_ns=model_finish - model_start,
            ten_visible_completion_time_ns=visible_finish - model_start,
            tasks=self.tasks,
            links=self.links,
            segments=self.segments,
            phases=self.phases,
        )

    def run(self) -> TenSimulationResult:
        self.initialize_event_queue()
        while self.event_queue:
            current_time_ns = self.event_queue[0].timestamp_ns
            affected_links: set[int] = set()
            while self.event_queue and self.event_queue[0].timestamp_ns == current_time_ns:
                event = heapq.heappop(self.event_queue)
                if event.event_type == EventType.SEGMENT_ARRIVE:
                    self.handle_segment_arrive(event)
                elif event.event_type == EventType.PAYLOAD_COMPLETE:
                    self.handle_payload_complete(event)
                elif event.event_type == EventType.ACK_READY:
                    self.push_event(event.timestamp_ns, EventType.SEGMENT_READY, event.object_id)
                elif event.event_type == EventType.TRANSPORT_COMPLETE:
                    self.handle_transport_complete(event)
                elif event.event_type == EventType.TASK_VISIBLE:
                    self.handle_task_visible(event)
                elif event.event_type == EventType.PHASE_COMPLETE:
                    self.handle_phase_complete(event)
                elif event.event_type == EventType.PHASE_UNLOCK:
                    self.handle_phase_unlock(event)
                elif event.event_type == EventType.SEGMENT_READY:
                    self.handle_segment_ready(event, affected_links)
                elif event.event_type == EventType.LINK_AVAILABLE:
                    affected_links.add(event.object_id)
                else:
                    raise TenInvariantError(f"unknown event type: {event.event_type}")
            for link_id in sorted(affected_links):
                self.arbitrate_link(link_id, current_time_ns)
        self.assert_all_work_completed()
        return self.build_result()


def fraction_to_json_number(value: Fraction) -> int | float:
    return value.numerator if value.denominator == 1 else float(value)


def input_digest_sha256(case_dir: Path) -> str:
    file_hashes: list[tuple[str, str]] = []
    for name in (*REQUIRED_CASE_FILES, TRANSPORT_CHANNEL_FILE, "experiment-spec.md"):
        path = case_dir / name
        if path.is_file():
            file_hashes.append((name, hashlib.sha256(path.read_bytes()).hexdigest()))
    canonical_hashes = json.dumps(file_hashes, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(canonical_hashes).hexdigest()


def build_summary(
    case: TenCase,
    configuration: PathConfiguration,
    visibility: VisibilityResolution,
    segment_size_bytes: int | None,
    arbitration_policy: str,
    result: TenSimulationResult,
) -> dict[str, Any]:
    explicit_transport = case.transport_channels is not None
    return {
        "schema_version": SCHEMA_VERSION,
        "model": "sparse-event-ten",
        "case_path": str(case.case_dir),
        "segment_size_bytes": segment_size_bytes,
        "arbitration_policy": arbitration_policy,
        "routing_algorithm": configuration.routing_algorithm,
        "transport_channel_mode": (
            "explicit-single-tp" if explicit_transport else "on-demand-inferred"
        ),
        "data_wire_size_model": "payload-only",
        "ack_model": "rtp-aggregate-final-ack",
        "ack_wire_bytes": ACK_WIRE_BYTES,
        "visibility_delay_ns": visibility.delay_ns,
        "task_count": len(result.tasks),
        "phase_count": len(result.phases),
        "ten_modeled_completion_time_ns": result.ten_modeled_completion_time_ns,
        "ten_visible_completion_time_ns": result.ten_visible_completion_time_ns,
        "input_digest_sha256": input_digest_sha256(case.case_dir),
    }


TASK_STATS_FIELDS = (
    "taskId",
    "phaseId",
    "sourceNode",
    "sourcePort",
    "destNode",
    "destPort",
    "payloadBytes",
    "dataSegmentCount",
    "ackCount",
    "ackWireBytes",
    "startNs",
    "payloadCompleteNs",
    "ackReadyNs",
    "transportCompleteNs",
    "visibilityDelayNs",
    "completionVisibleNs",
    "forwardSerializationNs",
    "forwardPropagationNs",
    "forwardQueueingNs",
    "reverseAckSerializationNs",
    "reverseAckPropagationNs",
    "reverseAckQueueingNs",
)

LINK_STATS_FIELDS = (
    "linkId",
    "srcNode",
    "srcPort",
    "dstNode",
    "dstPort",
    "bandwidthBytesPerSecond",
    "transmittedBytes",
    "dataTransmittedBytes",
    "ackTransmittedBytes",
    "busyTimeNs",
    "dataBusyTimeNs",
    "ackBusyTimeNs",
    "firstUseNs",
    "lastUseNs",
    "utilization",
    "maxQueueDepth",
)


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_task_stats(path: Path, result: TenSimulationResult) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=TASK_STATS_FIELDS)
        writer.writeheader()
        for task_id in sorted(result.tasks):
            task = result.tasks[task_id]
            writer.writerow(
                {
                    "taskId": task.task_id,
                    "phaseId": task.phase_id,
                    "sourceNode": task.source_node_id,
                    "sourcePort": task.source_port_id,
                    "destNode": task.destination_node_id,
                    "destPort": task.destination_port_id,
                    "payloadBytes": task.payload_bytes,
                    "dataSegmentCount": len(task.data_segment_ids),
                    "ackCount": 1,
                    "ackWireBytes": ACK_WIRE_BYTES,
                    "startNs": task.start_ns,
                    "payloadCompleteNs": task.payload_complete_ns,
                    "ackReadyNs": task.ack_ready_ns,
                    "transportCompleteNs": task.transport_complete_ns,
                    "visibilityDelayNs": task.visibility_delay_ns,
                    "completionVisibleNs": task.completion_visible_ns,
                    "forwardSerializationNs": task.forward_serialization_ns,
                    "forwardPropagationNs": task.forward_propagation_ns,
                    "forwardQueueingNs": task.forward_queueing_ns,
                    "reverseAckSerializationNs": task.reverse_ack_serialization_ns,
                    "reverseAckPropagationNs": task.reverse_ack_propagation_ns,
                    "reverseAckQueueingNs": task.reverse_ack_queueing_ns,
                }
            )


def write_link_stats(path: Path, result: TenSimulationResult) -> None:
    window = result.ten_modeled_completion_time_ns
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=LINK_STATS_FIELDS)
        writer.writeheader()
        for link_id in sorted(result.links):
            link = result.links[link_id]
            writer.writerow(
                {
                    "linkId": link.link_id,
                    "srcNode": link.src_node_id,
                    "srcPort": link.src_port_id,
                    "dstNode": link.dst_node_id,
                    "dstPort": link.dst_port_id,
                    "bandwidthBytesPerSecond": fraction_to_json_number(
                        link.bandwidth_bytes_per_second
                    ),
                    "transmittedBytes": link.transmitted_bytes,
                    "dataTransmittedBytes": link.data_transmitted_bytes,
                    "ackTransmittedBytes": link.ack_transmitted_bytes,
                    "busyTimeNs": link.busy_time_ns,
                    "dataBusyTimeNs": link.data_busy_time_ns,
                    "ackBusyTimeNs": link.ack_busy_time_ns,
                    "firstUseNs": "" if link.first_use_ns is None else link.first_use_ns,
                    "lastUseNs": "" if link.last_use_ns is None else link.last_use_ns,
                    "utilization": 0.0 if window == 0 else link.busy_time_ns / window,
                    "maxQueueDepth": link.max_queue_depth,
                }
            )


def write_output_artifacts(
    output_dir: Path,
    summary: dict[str, Any],
    result: TenSimulationResult,
) -> tuple[Path, Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = output_dir / "ten_theory_summary.json"
    task_path = output_dir / "ten_task_stats.csv"
    link_path = output_dir / "ten_link_stats.csv"
    write_json(summary_path, summary)
    write_task_stats(task_path, result)
    write_link_stats(link_path, result)
    return summary_path, task_path, link_path


def calculate_ten(
    case_dir: Path,
    *,
    segment_size_bytes: int | None = DEFAULT_SEGMENT_SIZE_BYTES,
    dependency_visibility_delay_ns: int | None = None,
    runtime_mode: str = "auto",
    arbitration_policy: str = DEFAULT_ARBITRATION,
) -> tuple[dict[str, Any], TenSimulationResult]:
    if arbitration_policy not in ARBITRATION_POLICIES:
        raise TenError(
            f"unsupported arbitration policy: {arbitration_policy}",
            code="invalid-arbitration-policy",
        )
    case = load_case_files(case_dir)
    configuration = validate_path_configuration(case.network_attributes)
    visibility = resolve_dependency_visibility_delay(
        case,
        dependency_visibility_delay_ns,
        runtime_mode,
    )
    links = build_directed_link_resources(case)
    configure_ub_sp_rr_links(case, links)
    phases = build_phase_dag(case.tasks)
    resolve_all_task_routes(case, links, configuration)
    segments = split_tasks_into_segments(case.tasks, segment_size_bytes)
    result = TenScheduler(
        links=links.by_id,
        tasks=case.tasks,
        phases=phases,
        segments=segments,
        visibility_delay_ns=visibility.delay_ns,
        arbitration_policy=arbitration_policy,
    ).run()
    summary = build_summary(
        case,
        configuration,
        visibility,
        segment_size_bytes,
        arbitration_policy,
        result,
    )
    return summary, result


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compute a coarse sparse-event TEN timing model for one prepared OpenUSim case."
    )
    parser.add_argument("--case-dir", required=True, help="Prepared OpenUSim case directory")
    parser.add_argument(
        "--mode",
        choices=("pre",),
        default="pre",
        help="TEN V1 only supports pre-run calculation",
    )
    parser.add_argument(
        "--segment-size",
        type=parse_segment_size,
        default=DEFAULT_SEGMENT_SIZE_BYTES,
        help="Coarse network segment size; defaults to 4KiB, or none",
    )
    parser.add_argument(
        "--dependency-visibility-delay",
        type=parse_time_ns,
        help="Explicit task-completion visibility delay",
    )
    parser.add_argument(
        "--runtime-mode",
        choices=("auto", "single", "mtp", "mpi"),
        default="auto",
        help="Runtime mode used only for visibility-delay inference",
    )
    parser.add_argument(
        "--strict-routing",
        action="store_true",
        default=True,
        help="Compatibility flag; TEN V1 routing is always strict",
    )
    parser.add_argument(
        "--output-dir",
        help="Output directory; defaults to <case-dir>/output",
    )
    return parser.parse_args(argv)


def run(argv: list[str] | None = None) -> tuple[Path, Path, Path]:
    args = parse_args(argv)
    case_dir = Path(args.case_dir).resolve()
    output_dir = Path(args.output_dir).resolve() if args.output_dir else case_dir / "output"
    summary, result = calculate_ten(
        case_dir,
        segment_size_bytes=args.segment_size,
        dependency_visibility_delay_ns=args.dependency_visibility_delay,
        runtime_mode=args.runtime_mode,
    )
    paths = write_output_artifacts(output_dir, summary, result)
    for path in paths:
        print(f"Wrote {path}")
    return paths


def main() -> int:
    try:
        run()
        return 0
    except (TenError, FileNotFoundError, OSError, ValueError) as error:
        print(f"error: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
