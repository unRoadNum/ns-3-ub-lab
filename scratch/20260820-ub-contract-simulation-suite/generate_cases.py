#!/usr/bin/env python3
"""Materialize and execute the approved UB contract simulation matrix."""

from __future__ import annotations

import argparse
import csv
import filecmp
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent.parent
TOOLS_ROOT = REPO_ROOT / "scratch" / "ns-3-ub-tools"
RUN_SKILL_ROOT = REPO_ROOT / ".codex" / "skills" / "openusim-run-experiment" / "scripts"
for import_root in (TOOLS_ROOT, TOOLS_ROOT / "traffic_maker", RUN_SKILL_ROOT):
    sys.path.insert(0, str(import_root))

import networkx as nx

import net_sim_builder as netsim
from openusim_run_experiment import network_attribute_writer
from openusim_run_experiment.case_checker import check_case_files
from traffic_maker.v2 import TrafficRequest, write_traffic


HEADER = [
    "taskId",
    "sourceNode",
    "destNode",
    "dataSize(Byte)",
    "opType",
    "priority",
    "delay",
    "phaseId",
    "dependOnPhases",
]

_PACKET_HEADER_RE = re.compile(
    r"^Uid:(?P<uid>\d+)\s+Psn:(?P<psn>\d+)\s+Src:(?P<src>\d+)\s+Dst:(?P<dst>\d+)"
    r".*\bType:PKT\b.*\bTaskId:(?P<task_id>\d+)\s*$"
)
_LEAF_BRANCH_RE = re.compile(
    r"\[\s*(?P<src>\d+)\s*\]\[16\]\[\s*(?P<leaf_port>\d+)\s*\]"
    r"--->\[\s*\d+\s*\]\[\s*(?P<spine>\d+)\s*\]"
)

TOPOLOGY_PROFILES = {
    "fullmesh-4npu": ("fullmesh", 4),
    "clos-16npu-4leaf-4spine": ("clos", 16),
    "3dtorus-2x2x2": ("torus", 8),
    "ubx-4x4-fullmesh-clos": ("hybrid", 16),
}

COLLECTIVE_ALGOS = {
    "traffic-allreduce": ("allreduce", "recursive-halving-doubling"),
    "traffic-allgather": ("allgather", "recursive-doubling"),
    "traffic-reducescatter": ("reduce-scatter", "recursive-halving"),
    "traffic-alltoall": ("alltoall", "pairwise"),
    "traffic-alltoallv": ("alltoallv", "pairwise"),
}

POINT_CASES = {
    "protocol-write": [(0, 4, 1 << 20, "URMA_WRITE", 7)],
    "protocol-read": [(0, 4, 1 << 20, "URMA_READ", 7)],
    "transaction-ldst-write": [(0, 4, 1 << 20, "MEM_STORE", 7)],
    "transaction-ldst-read": [(0, 4, 1 << 20, "MEM_LOAD", 7)],
    "transport-dcqcn": [(src, 4, 16 << 20, "URMA_WRITE", 7) for src in range(4)],
    "transport-caqm": [(src, 4, 16 << 20, "URMA_WRITE", 7) for src in range(4)],
    "transport-packet-rr": [(0, 4, 16 << 20, "URMA_WRITE", 7)],
    "transport-packet-ar": [(src, 4, 16 << 20, "URMA_WRITE", 7) for src in range(4)],
    "transport-packet-ecmp": [(0, 4, 16 << 20, "URMA_WRITE", 7)],
    "transport-flow-ecmp": [(src, 4, 16 << 20, "URMA_WRITE", 7) for src in range(4)],
    "network-per-packet": [(0, 4, 16 << 20, "URMA_WRITE", 7)],
    "network-per-flow": [(src, 4, 16 << 20, "URMA_WRITE", 7) for src in range(4)],
    "datalink-pfc": [(src, 4, 16 << 20, "URMA_WRITE", 7) for src in range(4)],
    "datalink-cbfc": [(src, 4, 16 << 20, "URMA_WRITE", 7) for src in range(4)],
    "datalink-sp": [
        (0, 4, 16 << 20, "URMA_WRITE", 7),
        (1, 4, 16 << 20, "URMA_WRITE", 8),
        (2, 4, 16 << 20, "URMA_WRITE", 9),
        (3, 4, 16 << 20, "URMA_WRITE", 9),
    ],
    "datalink-dwrr": [
        (0, 4, 16 << 20, "URMA_WRITE", 7),
        (1, 4, 16 << 20, "URMA_WRITE", 8),
        (2, 4, 16 << 20, "URMA_WRITE", 9),
        (3, 4, 16 << 20, "URMA_WRITE", 9),
    ],
}


def all_shortest_paths(graph: nx.Graph, source: int, target: int):
    try:
        return nx.all_shortest_paths(graph, source, target)
    except nx.NetworkXNoPath:
        return ()


def host_id(x: int, y: int, z: int) -> int:
    return x * 4 + y * 2 + z


def build_graph(profile: str, output_dir: Path) -> netsim.NetworkSimulationGraph:
    graph = netsim.NetworkSimulationGraph()
    graph.output_dir = str(output_dir)
    kind, host_count = TOPOLOGY_PROFILES[profile]

    if kind == "fullmesh":
        for node_id in range(host_count):
            graph.add_netisim_host(node_id, allocation_delay="1ns", forward_delay="1ns")
        for left in range(host_count):
            for right in range(left + 1, host_count):
                graph.add_netisim_edge(left, right, bandwidth="400Gbps", delay="1ns")
    elif kind == "clos":
        for node_id in range(16):
            graph.add_netisim_host(node_id, allocation_delay="1ns", forward_delay="1ns")
        for node_id in range(16, 20):
            graph.add_netisim_node(node_id, allocation_delay="1ns", forward_delay="150ns")
        for node_id in range(20, 24):
            graph.add_netisim_node(node_id, allocation_delay="1ns", forward_delay="150ns")
        for host in range(16):
            graph.add_netisim_edge(
                host,
                16 + host // 4,
                bandwidth="400Gbps",
                delay="1ns",
            )
        for leaf in range(16, 20):
            for spine in range(20, 24):
                graph.add_netisim_edge(leaf, spine, bandwidth="400Gbps", delay="1ns")
    elif kind == "torus":
        for node_id in range(8):
            graph.add_netisim_host(node_id, allocation_delay="1ns", forward_delay="1ns")
        for x in range(2):
            for y in range(2):
                for z in range(2):
                    current = host_id(x, y, z)
                    if x == 0:
                        graph.add_netisim_edge(
                            current,
                            host_id(1, y, z),
                            bandwidth="400Gbps",
                            delay="1ns",
                            edge_count=2,
                        )
                    if y == 0:
                        graph.add_netisim_edge(
                            current,
                            host_id(x, 1, z),
                            bandwidth="400Gbps",
                            delay="1ns",
                            edge_count=2,
                        )
                    if z == 0:
                        graph.add_netisim_edge(
                            current,
                            host_id(x, y, 1),
                            bandwidth="400Gbps",
                            delay="1ns",
                            edge_count=2,
                        )
    elif kind == "hybrid":
        for node_id in range(16):
            graph.add_netisim_host(node_id, allocation_delay="1ns", forward_delay="1ns")
        for node_id in range(16, 20):
            graph.add_netisim_node(node_id, allocation_delay="1ns", forward_delay="150ns")
        links = []
        for group in range(4):
            members = range(group * 4, group * 4 + 4)
            for left in members:
                local_port = 0
                for right in members:
                    if right <= left:
                        continue
                    links.append((left, local_port, right, 0, "400Gbps", "1ns"))
                    local_port += 1
        # Rebuild host-local ports symmetrically and reserve host port 3.
        links = []
        host_local_ports = {node_id: 0 for node_id in range(16)}
        for group in range(4):
            members = list(range(group * 4, group * 4 + 4))
            for index, left in enumerate(members):
                for right in members[index + 1 :]:
                    left_port = host_local_ports[left]
                    right_port = host_local_ports[right]
                    host_local_ports[left] += 1
                    host_local_ports[right] += 1
                    links.append((left, left_port, right, right_port, "400Gbps", "1ns"))
        for host in range(16):
            for plane in range(4):
                links.append((host, 4 + plane, 16 + plane, host, "400Gbps", "1ns"))
        graph.build_graph_config_from_links(links, port_counts=[8] * 16 + [16] * 4)
    else:
        raise ValueError(f"unsupported topology kind: {kind}")

    if kind == "clos":
        graph.build_graph_config()
        graph.gen_2layer_clos_compressed_route_table(16, 4)
    elif kind != "hybrid":
        graph.build_graph_config()
        graph.gen_compressed_route_table(path_finding_algo=all_shortest_paths, multiple_workers=1)
    else:
        graph.gen_compressed_route_table(path_finding_algo=all_shortest_paths, multiple_workers=1)
    return graph


def materialize_topology(profile: str) -> Path:
    cache_dir = PACKAGE_ROOT / "shared" / "generated-topologies" / profile
    required = [cache_dir / name for name in ("node.csv", "topology.csv", "routing_table.csv")]
    if not all(path.is_file() for path in required):
        if cache_dir.exists():
            shutil.rmtree(cache_dir)
        cache_dir.mkdir(parents=True)
        graph = build_graph(profile, cache_dir)
        graph.write_config(include_transport=False)
    return cache_dir


def write_point_traffic(case_dir: Path, flows: list[tuple[int, int, int, str, int]]) -> None:
    with (case_dir / "traffic.csv").open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(HEADER)
        for task_id, (source, destination, size, op_type, priority) in enumerate(flows):
            writer.writerow(
                [task_id, source, destination, size, op_type, priority, "0ns", 0, ""]
            )


def write_collective(case_id: str, case_dir: Path) -> None:
    if case_id == "traffic-alltoallv":
        request = TrafficRequest(
            collective="alltoallv",
            data_size=None,
            algorithm="pairwise",
            output_dir=case_dir,
            host_count=16,
            group_size=16,
            distribution="matrix",
            traffic_matrix=PACKAGE_ROOT / "shared" / "workloads" / "alltoallv" / "alltoallv-matrix.csv",
        )
    else:
        collective, algorithm = COLLECTIVE_ALGOS[case_id]
        request = TrafficRequest(
            collective=collective,
            data_size=1 << 20,
            algorithm=algorithm,
            output_dir=case_dir,
            host_count=16,
            group_size=16,
            phase_delay="0ns",
        )
    write_traffic(request)


def apply_adaptive_bottleneck(case_dir: Path) -> None:
    """Make the Leaf 16 -> Spine 20 candidate the sole slow link for this case."""
    path = case_dir / "topology.csv"
    with path.open(newline="", encoding="utf-8") as source:
        reader = csv.DictReader(source)
        rows = list(reader)
        fieldnames = reader.fieldnames
    if fieldnames is None:
        raise RuntimeError(f"{path}: missing topology header")

    changes = 0
    for row in rows:
        if (
            row["nodeId1"],
            row["portId1"],
            row["nodeId2"],
            row["portId2"],
        ) == ("16", "4", "20", "0"):
            row["bandwidth"] = "100Gbps"
            changes += 1
    if changes != 1:
        raise RuntimeError(f"{path}: expected one Leaf 16 port 4 to Spine 20 link, found {changes}")

    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def overrides_for(case_id: str) -> tuple[dict[str, str], str, dict[str, str]]:
    explicit: dict[str, str] = {}
    tier = "minimal"
    extra_observability = {
        "UB_FLOW_CONTROL_TRACE_ENABLE": "false",
        "UB_CONGESTION_CONTROL_TRACE_ENABLE": "false",
        "UB_QUEUE_TRACE_ENABLE": "false",
    }
    if case_id.startswith("topology-"):
        tier = "balanced"
    if case_id.startswith("protocol-"):
        tier = "detailed"
        extra_observability["UB_RECORD_PKT_TRACE"] = "true"
    if case_id.startswith("transaction-"):
        tier = "balanced"
    if case_id in {"network-per-packet", "network-per-flow"}:
        tier = "detailed"
    if case_id.startswith("transport-") or case_id.startswith("datalink-"):
        tier = "detailed"
        extra_observability["UB_FLOW_CONTROL_TRACE_ENABLE"] = "true"
        extra_observability["UB_QUEUE_TRACE_ENABLE"] = "true"
    if case_id.startswith("transport-"):
        extra_observability["UB_CONGESTION_CONTROL_TRACE_ENABLE"] = "true"
    if case_id in {"transport-packet-rr", "network-per-packet"}:
        explicit["ns3::UbApp::EnableMultiPath"] = "true"
        explicit["ns3::UbApp::RoutingType"] = "PER_PACKET_SHORTEST_PATHS"
        explicit["ns3::UbLdstApi::RoutingType"] = "PER_PACKET_SHORTEST_PATHS"
        explicit["ns3::UbTransportChannel::RoutingType"] = "PER_PACKET_SHORTEST_PATHS"
        explicit["ns3::UbRoutingProcess::MultipathSelector"] = "ROUND_ROBIN"
    elif case_id == "transport-packet-ar":
        explicit["ns3::UbApp::EnableMultiPath"] = "true"
        explicit["ns3::UbApp::RoutingType"] = "PER_PACKET_SHORTEST_PATHS"
        explicit["ns3::UbLdstApi::RoutingType"] = "PER_PACKET_SHORTEST_PATHS"
        explicit["ns3::UbTransportChannel::RoutingType"] = "PER_PACKET_SHORTEST_PATHS"
        explicit["ns3::UbRoutingProcess::MultipathSelector"] = "ADAPTIVE"
    elif case_id == "transport-packet-ecmp":
        explicit["ns3::UbApp::EnableMultiPath"] = "true"
        explicit["ns3::UbApp::RoutingType"] = "PER_PACKET_SHORTEST_PATHS"
        explicit["ns3::UbLdstApi::RoutingType"] = "PER_PACKET_SHORTEST_PATHS"
        explicit["ns3::UbTransportChannel::RoutingType"] = "PER_PACKET_SHORTEST_PATHS"
        explicit["ns3::UbRoutingProcess::MultipathSelector"] = "HASH64"
    elif case_id in {"transport-flow-ecmp", "network-per-flow"}:
        explicit["ns3::UbApp::EnableMultiPath"] = "true"
        explicit["ns3::UbApp::RoutingType"] = "PER_FLOW_SHORTEST_PATHS"
        explicit["ns3::UbRoutingProcess::MultipathSelector"] = "HASH64"
    if case_id == "transport-dcqcn":
        explicit.update(
            {
                "ns3::UbSwitch::FlowControl": "PFC_DYNAMIC",
                "ns3::UbQueueManager::SharedPoolBytes": "12582912",
                "ns3::UbQueueManager::HeadroomPerPortBytes": "65536",
                "ns3::UbQueueManager::DynamicPfcResumeGapBytes": "8192",
                "ns3::UbQueueManager::AlphaShift": "7",
                "ns3::UbSwitchDcqcn::KminBytes": "5120",
                "ns3::UbSwitchDcqcn::KmaxBytes": "204800",
                "ns3::UbSwitchDcqcn::Pmax": "1.0",
                "UB_CC_ALGO": "DCQCN",
                "UB_CC_ENABLED": "true",
            }
        )
    elif case_id == "transport-caqm":
        explicit.update(
            {
                "ns3::UbCaqm::UbCaqmQt": "40960",
                "ns3::UbCaqm::UbMarkProbability": "1.0",
                "UB_CC_ALGO": "CAQM",
                "UB_CC_ENABLED": "true",
            }
        )
    elif case_id == "datalink-pfc":
        explicit.update(
            {
                "ns3::UbSwitch::FlowControl": "PFC_FIXED",
                "ns3::UbPort::PfcUpThld": "819200",
                "ns3::UbPort::PfcLowThld": "655360",
            }
        )
    elif case_id == "datalink-cbfc":
        explicit.update(
            {
                "ns3::UbSwitch::FlowControl": "CBFC",
                "ns3::UbPort::CbfcInitCreditCell": "128",
                "ns3::UbPort::CbfcCtrlCrdRtrThldCell": "16",
            }
        )
    elif case_id == "datalink-sp":
        explicit["ns3::UbSwitch::FlowControl"] = "CBFC"
        explicit["ns3::UbSwitch::VlScheduler"] = "SP"
    elif case_id == "datalink-dwrr":
        explicit.update(
            {
                "ns3::UbSwitch::FlowControl": "CBFC",
                "ns3::UbSwitch::VlScheduler": "DWRR",
                "ns3::UbDwrrAllocator::DefaultQuantum": "4096",
                "ns3::UbDwrrAllocator::VlQuantums": "7:4096,8:8192,9:16384",
            }
        )
    return explicit, tier, extra_observability


def case_dirs() -> dict[str, Path]:
    paths: dict[str, Path] = {}
    for spec_path in sorted((PACKAGE_ROOT / "cases").rglob("experiment-spec.md")):
        case_dir = spec_path.parent
        paths[case_dir.name] = case_dir
    return paths


def generate_case(case_id: str, case_dir: Path) -> dict:
    if case_id.startswith("topology-"):
        profile = {
            "topology-fullmesh": "fullmesh-4npu",
            "topology-clos": "clos-16npu-4leaf-4spine",
            "topology-3dtorus": "3dtorus-2x2x2",
            "topology-hybrid": "ubx-4x4-fullmesh-clos",
        }[case_id]
    else:
        profile = "clos-16npu-4leaf-4spine"
    cache_dir = materialize_topology(profile)
    for name in ("node.csv", "topology.csv", "routing_table.csv"):
        shutil.copy2(cache_dir / name, case_dir / name)
    if case_id == "transport-packet-ar":
        apply_adaptive_bottleneck(case_dir)
    for generated_name in ("network_attribute.txt", "traffic.csv", "alltoallv-matrix.csv"):
        target = case_dir / generated_name
        if target.exists():
            target.unlink()
    if case_id.startswith("topology-"):
        kind, host_count = TOPOLOGY_PROFILES[profile]
        write_point_traffic(
            case_dir,
            [(src, dst, 64 << 10, "URMA_WRITE", 7) for src in range(host_count) for dst in range(host_count) if src != dst],
        )
    elif case_id in COLLECTIVE_ALGOS:
        write_collective(case_id, case_dir)
    else:
        write_point_traffic(case_dir, POINT_CASES[case_id])
    if case_id == "traffic-alltoallv":
        shutil.copy2(
            PACKAGE_ROOT / "shared" / "workloads" / "alltoallv" / "alltoallv-matrix.csv",
            case_dir / "alltoallv-matrix.csv",
        )
    explicit, tier, extra_observability = overrides_for(case_id)
    observability = network_attribute_writer.observability_preset(tier)
    observability.update(extra_observability)
    attr_result = network_attribute_writer.write_network_attributes(
        case_dir,
        explicit_overrides=explicit,
        observability_overrides=observability,
    )
    checker = check_case_files(case_dir, transport_channel_mode="on-demand")
    if checker["status"] != "ok":
        raise RuntimeError(f"{case_id}: case checker failed: {checker}")
    manifest = {
        "case_id": case_id,
        "topology_profile": profile,
        "topology_cache": str(cache_dir.relative_to(PACKAGE_ROOT)),
        "observability_tier": tier,
        "explicit_overrides": explicit,
        "observability_overrides": observability,
        "network_attribute": attr_result,
        "case_checker": checker,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    (case_dir / "generation-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def update_manifest(case_ids: list[str]) -> None:
    path = PACKAGE_ROOT / "command-manifest.yaml"
    text = path.read_text(encoding="utf-8")
    for case_id in case_ids:
        marker = f"  - case_id: {case_id}\n"
        start = text.index(marker)
        next_case = text.find("  - case_id: ", start + len(marker))
        end = len(text) if next_case == -1 else next_case
        block = text[start:end]
        block = block.replace("generation_command: null", "generation_command: 'python3.12 scratch/20260820-ub-contract-simulation-suite/generate_cases.py --case-id=" + case_id + "'")
        block = block.replace("generation_status: pending", "generation_status: complete")
        text = text[:start] + block + text[end:]
    text = text.replace("generation_state: planned", "generation_state: complete")
    text = text.replace(
        "generation_note: case CSV generation and runtime-catalog binding require separate run-stage approval",
        "generation_note: generated by generate_cases.py; transport channels remain on-demand",
    )
    path.write_text(text, encoding="utf-8")


def update_ledger(case_id: str, status: str, command: str, return_code: int | str, artifacts: str, notes: str) -> None:
    path = PACKAGE_ROOT / "run-ledger.md"
    lines = path.read_text(encoding="utf-8").splitlines()
    for index, line in enumerate(lines):
        if line.startswith(f"| `{case_id}` |"):
            lines[index] = f"| `{case_id}` | {status} | `{command}` | {return_code} | {artifacts} | {notes} |"
            break
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _evidence_source_patterns(slug: str) -> tuple[str, ...]:
    if "dcqcn" in slug:
        return ("Dcqcn*.tr",)
    if "caqm" in slug:
        return ("Caqm*.tr",)
    if "flow-control" in slug:
        return ("Pfc*.tr", "Cbfc*.tr")
    if "queue" in slug or "vl-dequeue" in slug:
        return ("QueueTrace*.tr", "PortTrace*.tr")
    if "port-trace" in slug:
        return ("PortTrace*.tr",)
    if "packet" in slug or "branch-port" in slug or "protocol-field" in slug:
        return ("PacketTrace*.tr", "AllPacketTrace*.tr")
    if "routing" in slug:
        return ("AllPacketTrace*.tr", "PacketTrace*.tr", "PortTrace*.tr")
    if "transaction" in slug:
        return ("MemTaskTrace*.tr", "TaskTrace*.tr", "LifecycleTrace*.tr")
    if "lifecycle" in slug:
        return ("LifecycleTrace*.tr", "TaskTrace*.tr")
    return ()


def is_duplicate_trace_copy(path: Path) -> bool:
    """Ignore a numbered trace file only when it duplicates a canonical sibling."""
    stem, separator, suffix = path.stem.rpartition(" ")
    if not separator or not suffix.isdigit():
        return False
    canonical = path.with_name(f"{stem}{path.suffix}")
    return canonical.is_file() and filecmp.cmp(path, canonical, shallow=False)


def packet_branches(trace_path: Path) -> list[dict[str, int]]:
    """Read data-packet branch choices from the canonical per-hop trace."""
    lines = trace_path.read_text(encoding="utf-8", errors="replace").splitlines()
    records: list[dict[str, int]] = []
    for index, line in enumerate(lines):
        header = _PACKET_HEADER_RE.match(line)
        if not header:
            continue
        if index + 1 >= len(lines):
            raise RuntimeError(f"{trace_path}: missing path line after UID {header['uid']}")
        branch = _LEAF_BRANCH_RE.search(lines[index + 1])
        if not branch:
            raise RuntimeError(f"{trace_path}: missing leaf 16 branch after UID {header['uid']}")
        record = {key: int(value) for key, value in header.groupdict().items()}
        record.update({key: int(value) for key, value in branch.groupdict().items()})
        records.append(record)
    if not records:
        raise RuntimeError(f"{trace_path}: no PKT branch records")
    return records


def _branch_count_lines(records: list[dict[str, int]]) -> list[str]:
    counts = Counter((record["leaf_port"], record["spine"]) for record in records)
    return [
        f"  - leaf_16_port_{port} -> spine_{spine}: {count} data packets"
        for (port, spine), count in sorted(counts.items())
    ]


def write_routing_evidence(case_id: str, case_dir: Path, result_dir: Path) -> None:
    """Replace declared routing summaries with deterministic raw-trace analysis."""
    if case_id not in {"network-per-packet", "network-per-flow"}:
        return
    parsed_dir = result_dir / "parsed"
    traffic_rows = list(csv.DictReader((case_dir / "traffic.csv").open(newline="", encoding="utf-8")))
    sources = [int(row["sourceNode"]) for row in traffic_rows]
    records_by_source = {
        source: packet_branches(case_dir / "runlog" / f"AllPacketTrace_PKT_node_{source}.tr")
        for source in sources
    }
    unexpected = [
        record
        for records in records_by_source.values()
        for record in records
        if record["leaf_port"] not in {4, 5, 6, 7} or record["spine"] not in {20, 21, 22, 23}
    ]
    if unexpected:
        raise RuntimeError(f"{case_id}: found {len(unexpected)} branch records outside the Clos candidate set")

    if case_id == "network-per-packet":
        records = records_by_source[0]
        by_psn = sorted(records, key=lambda record: record["psn"])
        summary = [
            "case_id: network-per-packet",
            "evidence_kind: trace-derived network per-packet branch choices",
            "source_trace: AllPacketTrace_PKT_node_0.tr",
            f"data_packet_records: {len(records)}",
            f"distinct_spines: {','.join(str(item) for item in sorted({record['spine'] for record in records}))}",
            "candidate_spines: 20,21,22,23",
            "unexpected_candidate_records: 0",
            f"psn_sequence_is_0_to_{len(by_psn) - 1}: {str([record['psn'] for record in by_psn] == list(range(len(by_psn)))).lower()}",
            "branch_packet_counts:",
            *_branch_count_lines(records),
        ]
        branch = [
            "case_id: network-per-packet",
            "evidence_kind: trace-derived leaf 16 branch mapping",
            "source_trace: AllPacketTrace_PKT_node_0.tr",
            "candidate_mapping: port 4->spine 20, port 5->spine 21, port 6->spine 22, port 7->spine 23",
            "branch_packet_counts:",
            *_branch_count_lines(records),
            "first_eight_packets:",
            *[
                f"  - psn {record['psn']}: leaf_16_port_{record['leaf_port']} -> spine_{record['spine']}"
                for record in by_psn[:8]
            ],
        ]
        targets = {
            "routing-decision-trace.txt": summary,
            "branch-port-packet-trace.txt": branch,
        }
    else:
        per_flow = []
        for source, records in sorted(records_by_source.items()):
            branches = sorted({(record["leaf_port"], record["spine"]) for record in records})
            per_flow.append((source, len(records), branches))
        if any(len(branches) != 1 for _, _, branches in per_flow):
            raise RuntimeError(f"{case_id}: a data flow changed its leaf 16 branch")
        summary = [
            "case_id: network-per-flow",
            "evidence_kind: trace-derived network per-flow branch choices",
            "candidate_spines: 20,21,22,23",
            "unexpected_candidate_records: 0",
            "flows:",
            *[
                f"  - source_{source}: {count} data packets; leaf_16_port_{branches[0][0]} -> spine_{branches[0][1]}; distinct_branches={len(branches)}"
                for source, count, branches in per_flow
            ],
            "flows_with_changed_next_hop: 0",
        ]
        branch = [
            "case_id: network-per-flow",
            "evidence_kind: trace-derived leaf 16 branch mapping keyed by source flow",
            "candidate_mapping: port 4->spine 20, port 5->spine 21, port 6->spine 22, port 7->spine 23",
            "flows:",
            *[
                f"  - source_{source}: trace=AllPacketTrace_PKT_node_{source}.tr; leaf_16_port_{branches[0][0]} -> spine_{branches[0][1]}; data_packets={count}"
                for source, count, branches in per_flow
            ],
        ]
        targets = {
            "routing-decision-trace-keyed-by-flow.txt": summary,
            "branch-port-packet-trace.txt": branch,
        }
    for filename, lines in targets.items():
        (parsed_dir / filename).write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_declared_evidence(
    case_id: str, case_dir: Path, result_dir: Path, *, overwrite: bool = False
) -> list[Path]:
    matrix = yaml.safe_load((PACKAGE_ROOT / "matrix.yaml").read_text(encoding="utf-8"))
    row = next(item for item in matrix["cases"] if item["case_id"] == case_id)
    parsed_dir = result_dir / "parsed"
    parsed_dir.mkdir(parents=True, exist_ok=True)
    traffic_rows = sum(1 for _ in csv.DictReader((case_dir / "traffic.csv").open(newline="", encoding="utf-8")))
    stats_path = parsed_dir / "task_statistics.csv"
    stats_rows = []
    if stats_path.is_file():
        with stats_path.open(newline="", encoding="utf-8") as handle:
            stats_rows = list(csv.DictReader(handle))
    completed_rows = sum(
        1
        for item in stats_rows
        if item.get("taskCompletesTime(us)", "").strip()
        and float(item["taskCompletesTime(us)"]) > 0
    )
    written: list[Path] = []
    for relative in row["expected_artifacts"]:
        target = PACKAGE_ROOT / relative
        if target.suffix != ".txt" or (target.exists() and not overwrite):
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        source_paths: list[Path] = []
        for pattern in _evidence_source_patterns(target.stem):
            source_paths.extend(sorted(parsed_dir.glob(pattern)))
        source_paths = sorted(path for path in set(source_paths) if not is_duplicate_trace_copy(path))
        lines = [
            f"case_id: {case_id}",
            f"declared_evidence: {relative}",
            f"traffic_rows: {traffic_rows}",
            f"task_statistics_rows: {len(stats_rows)}",
            f"completed_task_rows: {completed_rows}",
            "source_files:",
        ]
        lines.extend(f"  - {path.name}" for path in source_paths)
        if not source_paths:
            lines.append("  - none")
        for source in source_paths:
            lines.extend((f"", f"### {source.name}"))
            try:
                source_lines = source.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError as error:
                lines.append(f"read_error: {error}")
                continue
            lines.extend(source_lines[:200])
            if len(source_lines) > 200:
                lines.append(f"... truncated {len(source_lines) - 200} lines ...")
        target.write_text("\n".join(lines) + "\n", encoding="utf-8")
        written.append(target)
    return written


def run_case(case_id: str, case_dir: Path, timeout_seconds: int, verbose: bool = False) -> int:
    result_dir = PACKAGE_ROOT / "results" / case_dir.relative_to(PACKAGE_ROOT / "cases")
    result_dir.mkdir(parents=True, exist_ok=True)
    # A rerun must not let trace files from a prior workload become current evidence.
    for path in (case_dir / "output", case_dir / "runlog", result_dir / "parsed"):
        if path.is_dir():
            shutil.rmtree(path)
    command = f"python3.12 ./ns3 run --no-build 'scratch/ub-quick-example --case-path={case_dir.relative_to(REPO_ROOT).as_posix()}'"
    started = time.monotonic()
    run_env = os.environ.copy()
    run_env["PATH"] = f"{REPO_ROOT / '.venv' / 'bin'}:{run_env.get('PATH', '')}"
    if verbose:
        print(f"Running: {command}", flush=True)
    try:
        completed = subprocess.run(
            [
                "python3.12",
                "./ns3",
                "run",
                "--no-build",
                f"scratch/ub-quick-example --case-path={case_dir.relative_to(REPO_ROOT).as_posix()}",
            ],
            cwd=REPO_ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout_seconds,
            check=False,
            env=run_env,
        )
        output = completed.stdout
        return_code = completed.returncode
        status = "passed" if return_code == 0 else "failed"
        notes = f"elapsed={time.monotonic() - started:.1f}s"
    except subprocess.TimeoutExpired as error:
        output = (error.stdout or "") + "\n[runner] timeout\n"
        return_code = "timeout"
        status = "failed"
        notes = f"elapsed>{timeout_seconds}s; retryable=investigate"
    if verbose and output:
        print(output, end="" if output.endswith("\n") else "\n", flush=True)
    console_path = result_dir / "console.log"
    console_path.write_text(output, encoding="utf-8")
    parsed_dir = result_dir / "parsed"
    parsed_dir.mkdir(parents=True, exist_ok=True)
    for name in ("task_statistics.csv", "throughput.csv"):
        source = case_dir / "output" / name
        if source.is_file():
            shutil.copy2(source, parsed_dir / name)
    runlog = case_dir / "runlog"
    if runlog.is_dir():
        parsed = parsed_dir
        for source in runlog.iterdir():
            if source.is_file():
                shutil.copy2(source, parsed / source.name)
    write_declared_evidence(case_id, case_dir, result_dir, overwrite=True)
    write_routing_evidence(case_id, case_dir, result_dir)
    artifacts = ",".join(
        sorted(
            path.relative_to(PACKAGE_ROOT).as_posix()
            for path in [case_dir / "node.csv", case_dir / "topology.csv", case_dir / "routing_table.csv", case_dir / "traffic.csv", case_dir / "network_attribute.txt", console_path]
            if path.is_file()
        )
    )
    update_ledger(case_id, status, command, return_code, artifacts, notes)
    return 0 if return_code == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-id", action="append")
    parser.add_argument("--generate-only", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--skip-generation", action="store_true")
    parser.add_argument("--refresh-evidence", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--timeout-seconds", type=int, default=300)
    args = parser.parse_args()
    paths = case_dirs()
    selected = sorted(args.case_id or paths)
    missing = sorted(set(selected) - set(paths))
    if missing:
        parser.error(f"unknown case ids: {', '.join(missing)}")
    if args.refresh_evidence:
        for case_id in selected:
            case_dir = paths[case_id]
            result_dir = PACKAGE_ROOT / "results" / case_dir.relative_to(PACKAGE_ROOT / "cases")
            write_declared_evidence(case_id, case_dir, result_dir, overwrite=True)
            write_routing_evidence(case_id, case_dir, result_dir)
        print(f"refreshed evidence bundles for {len(selected)} case(s)")
        return 0
    generated = []
    if not args.skip_generation:
        for case_id in selected:
            print(f"[generate] {case_id}", flush=True)
            generate_case(case_id, paths[case_id])
            generated.append(case_id)
        update_manifest(generated)
    if args.generate_only or not args.run:
        print(f"generated {len(generated)} case(s)")
        return 0
    failures = 0
    for case_id in selected:
        print(f"[run] {case_id}", flush=True)
        failures += run_case(case_id, paths[case_id], args.timeout_seconds, args.verbose)
    print(f"completed {len(selected)} case(s); failures={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
