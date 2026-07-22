from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

from .data_models import (
    DirectedLink,
    NodeRule,
    NodeTable,
    RouteRule,
    RouteTable,
    RoutingPolicy,
    TheoryContext,
    Transfer,
)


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

SIZE_UNITS_TO_BYTES = {
    "b": 1,
    "byte": 1,
    "bytes": 1,
    "kb": 1024,
    "mb": 1024**2,
    "gb": 1024**3,
    "tb": 1024**4,
}


def parse_size_bytes(value: str | int | float | None) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if not text:
        return None
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]*)", text)
    if not match:
        raise argparse.ArgumentTypeError(f"invalid size value: {value}")
    number = float(match.group(1))
    unit = (match.group(2) or "B").lower()
    if unit not in SIZE_UNITS_TO_BYTES:
        raise argparse.ArgumentTypeError(f"unsupported size unit: {unit}")
    return int(number * SIZE_UNITS_TO_BYTES[unit])


def parse_bandwidth_bps(value: str | int | float) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().strip('"').lstrip("+")
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z/]+)", text)
    if not match:
        raise ValueError(f"invalid bandwidth value: {value}")
    number = float(match.group(1))
    unit = match.group(2).lower()
    if unit not in BANDWIDTH_UNITS:
        raise ValueError(f"unsupported bandwidth unit: {unit}")
    return number * BANDWIDTH_UNITS[unit]


def parse_time_ns(value: str | int | float | None) -> float:
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().strip('"').lstrip("+")
    if not text:
        return 0.0
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*([A-Za-z]+)", text)
    if not match:
        raise ValueError(f"invalid time value: {value}")
    number = float(match.group(1))
    unit = match.group(2).lower()
    if unit not in TIME_UNITS_TO_NS:
        raise ValueError(f"unsupported time unit: {unit}")
    return number * TIME_UNITS_TO_NS[unit]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def required_file(case_dir: Path, name: str) -> Path:
    path = case_dir / name
    if not path.exists():
        raise FileNotFoundError(f"required case file missing: {path}")
    return path


def parse_network_attribute(path: Path) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(maxsplit=2)
        if len(parts) < 3:
            continue
        _, key, value = parts
        attrs[key] = value.strip().strip('"')
    return attrs


def parse_bool(value: str | bool | None, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().strip('"').lower()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    raise ValueError(f"invalid boolean value: {value}")


def parse_routing_policy(attrs: dict[str, str]) -> RoutingPolicy:
    return RoutingPolicy(
        use_shortest_paths=parse_bool(attrs.get("ns3::UbApp::UseShortestPaths"), True),
        routing_algorithm=attrs.get("ns3::UbRoutingProcess::RoutingAlgorithm", "HASH").upper(),
        use_packet_spray=parse_bool(attrs.get("ns3::UbApp::UsePacketSpray"), False),
        enable_multipath=parse_bool(attrs.get("ns3::UbApp::EnableMultiPath"), False),
    )


def parse_topology(path: Path) -> dict[tuple[int, int], DirectedLink]:
    links: dict[tuple[int, int], DirectedLink] = {}
    for row in read_csv(path):
        node1 = int(row["nodeId1"])
        port1 = int(row["portId1"])
        node2 = int(row["nodeId2"])
        port2 = int(row["portId2"])
        bandwidth = parse_bandwidth_bps(row["bandwidth"])
        delay_ns = parse_time_ns(row.get("delay", "0ns"))

        forward = DirectedLink(node1, port1, node2, port2, bandwidth, delay_ns)
        reverse = DirectedLink(node2, port2, node1, port1, bandwidth, delay_ns)
        links[(node1, port1)] = forward
        links[(node2, port2)] = reverse
    return links


def parse_nodes(path: Path | None, attrs: dict[str, str]) -> NodeTable:
    default_forward = parse_time_ns(attrs.get("ns3::UbSwitch::InPortProcessingDelay", "0ns"))
    default_allocation = parse_time_ns(attrs.get("ns3::UbSwitchAllocator::AllocationTime", "0ns"))
    if path is None or not path.exists():
        return NodeTable([], default_forward, default_allocation, False)

    rows = read_csv(path)
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        fieldnames = csv.DictReader(file).fieldnames or []
    legacy_forward_is_allocation = fieldnames == [
        "nodeId",
        "nodeType",
        "portNum",
        "forwardDelay",
    ]
    rules: list[NodeRule] = []
    for row in rows:
        if not row or not row.get("nodeId"):
            continue
        node_start, node_end = parse_id_range(row["nodeId"])
        forward_text = (row.get("forwardDelay") or "").strip()
        allocation_text = (row.get("allocationDelay") or "").strip()
        if legacy_forward_is_allocation:
            allocation_text = forward_text
            forward_text = ""
        rules.append(
            NodeRule(
                node_start=node_start,
                node_end=node_end,
                node_type=(row.get("nodeType") or "").strip(),
                forward_delay_ns=(parse_time_ns(forward_text) if forward_text else None),
                allocation_delay_ns=(parse_time_ns(allocation_text) if allocation_text else None),
            )
        )
    return NodeTable(rules, default_forward, default_allocation, True)


def parse_id_range(value: str | int) -> tuple[int, int]:
    text = str(value).strip().strip('"')
    if not text:
        raise ValueError("empty route node range")
    if ".." not in text:
        number = int(text)
        return number, number
    start_text, end_text = [part.strip() for part in text.split("..", 1)]
    if not start_text or not end_text:
        raise ValueError(f"invalid route node range: {value}")
    start = int(start_text)
    end = int(end_text)
    if start > end:
        raise ValueError(f"invalid descending route node range: {value}")
    return start, end


def parse_routes(path: Path) -> RouteTable:
    rules: list[RouteRule] = []
    for row in read_csv(path):
        node_start, node_end = parse_id_range(row["nodeId"])
        dest_start, dest_end = parse_id_range(row["dstNodeId"])
        dst_port_id = int(row.get("dstPortId") or 0)
        out_ports = parse_int_list(row.get("outPorts", ""))
        metrics = parse_int_list(row.get("metrics", ""))
        if out_ports:
            if len(out_ports) != len(metrics):
                raise ValueError(
                    "routing_table.csv outPorts/metrics length mismatch for "
                    f"nodeId={row['nodeId']} dstNodeId={row['dstNodeId']}"
                )
            rules.append(
                RouteRule(
                    node_start=node_start,
                    node_end=node_end,
                    dest_start=dest_start,
                    dest_end=dest_end,
                    dst_port_id=dst_port_id,
                    out_ports=tuple(out_ports),
                    metrics=tuple(metrics),
                )
            )
    return RouteTable(rules)


def parse_int_list(value: str | None) -> list[int]:
    if value is None:
        return []
    text = str(value).strip().strip('"')
    if not text or text == "-1":
        return []
    return [int(part) for part in re.split(r"\s+", text) if part]


def parse_deps(value: str | None) -> tuple[int, ...]:
    return tuple(item for item in parse_int_list(value) if item >= 0)


def require_first_present(row: dict[str, str], names: tuple[str, ...]) -> str:
    for name in names:
        if name in row and row[name] not in (None, ""):
            return row[name]
    raise KeyError("missing required CSV column; expected one of: " + ", ".join(names))


def parse_traffic(path: Path) -> list[Transfer]:
    transfers: list[Transfer] = []
    for row in read_csv(path):
        if not row or not row.get("taskId"):
            continue
        transfers.append(
            Transfer(
                task_id=int(row["taskId"]),
                source=int(require_first_present(row, ("sourceNode", "sourceNodeId"))),
                dest=int(require_first_present(row, ("destNode", "destNodeId"))),
                bytes=int(
                    float(require_first_present(row, ("dataSize(Byte)", "dataSize", "bytes")))
                ),
                phase_id=int(row.get("phaseId") or 0),
                deps=parse_deps(row.get("dependOnPhases")),
                delay_ns=parse_time_ns(row.get("delay", "0ns")),
            )
        )
    return transfers


def infer_algo(case_dir: Path, requested: str, traffic_path: Path | None = None) -> str:
    if requested != "auto":
        return requested
    candidates = [case_dir.name.lower()]
    spec = case_dir / "experiment-spec.md"
    if spec.exists():
        candidates.append(spec.read_text(encoding="utf-8", errors="ignore").lower())
    traffic = traffic_path or case_dir / "traffic.csv"
    if traffic.exists():
        candidates.append(traffic.read_text(encoding="utf-8", errors="ignore")[:4096].lower())
    haystack = "\n".join(candidates)
    for algo in ("ar_ring", "ar_nhr", "ar_rhd"):
        if algo in haystack:
            return algo
    return "unknown"


def load_theory_context(case_dir: Path) -> TheoryContext:
    required_file(case_dir, "network_attribute.txt")
    topology_path = required_file(case_dir, "topology.csv")
    routing_path = required_file(case_dir, "routing_table.csv")

    attrs = parse_network_attribute(case_dir / "network_attribute.txt")
    links_by_port = parse_topology(topology_path)
    return TheoryContext(
        case_dir=case_dir,
        attrs=attrs,
        links_by_port=links_by_port,
        routes=parse_routes(routing_path),
        nodes=parse_nodes(case_dir / "node.csv", attrs),
        routing_policy=parse_routing_policy(attrs),
    )
