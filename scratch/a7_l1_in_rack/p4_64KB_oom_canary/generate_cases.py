#!/usr/bin/env python3
"""Generate and validate the five four-Pod A7 64KB OOM canary cases."""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
A7_DIR = SCRIPT_DIR.parent
REPO_ROOT = A7_DIR.parent.parent
CASES_ROOT = SCRIPT_DIR / "cases"
TOOLS_DIR = REPO_ROOT / "scratch" / "ns-3-ub-tools"
TRAFFIC_MAKER_DIR = TOOLS_DIR / "traffic_maker"
RUN_SKILL_SCRIPTS = (
    REPO_ROOT / ".codex" / "skills" / "openusim-run-experiment" / "scripts"
)
TOPOLOGY_SOURCE = REPO_ROOT / "a7_l1_in_rack(2).py"
TRAFFIC_BUILDER = TRAFFIC_MAKER_DIR / "build_traffic.py"

# The package-local case_matrix must win over the two-Pod matrix in A7_DIR.
IMPORT_DIRS = (SCRIPT_DIR, A7_DIR, TOOLS_DIR, TRAFFIC_MAKER_DIR, RUN_SKILL_SCRIPTS)
import_paths = {str(path) for path in IMPORT_DIRS}
sys.path[:] = [path for path in sys.path if path not in import_paths]
sys.path[:0] = [str(path) for path in IMPORT_DIRS]

from algorithms.algos import generate_logic_comm_pairs  # noqa: E402
from build_traffic import generate_all_rank_table, parse_size  # noqa: E402
from case_matrix import (  # noqa: E402
    ALGORITHMS,
    HOST_COUNT,
    L1_COUNT,
    L1_START,
    L2_COUNT,
    L2_PER_PLANE,
    L2_START,
    NPUS_PER_POD,
    PARALLEL_LINKS_PER_L1_L2,
    PAYLOAD,
    PAYLOAD_BYTES,
    PHASE_DELAY_NS,
    PLANE_COUNT,
    POD_COUNT,
    RANK_MAPPING,
    SWITCH_PORT_COUNT,
    TOPOLOGY_ID,
    TOTAL_NODE_COUNT,
    case_id,
    expected_case_ids,
)
from case_topology_loader import load_case_topology  # noqa: E402
from generate_routing import (  # noqa: E402
    generate_routing_table,
    validate_a7_topology,
    validate_routing_table,
)
from openusim_run_experiment.case_checker import check_case_files  # noqa: E402
from openusim_run_experiment.network_attribute_writer import (  # noqa: E402
    observability_preset,
    write_network_attributes,
)


TOPOLOGY_FILES = ("node.csv", "topology.csv", "routing_table.csv")
CASE_REQUIRED_FILES = (
    "experiment-spec.md",
    "generate_topology.py",
    "network_attribute.txt",
    *TOPOLOGY_FILES,
    "traffic.csv",
)
TRAFFIC_HEADER = [
    "taskId",
    "sourceNodeId",
    "destNodeId",
    "dataSize(Byte)",
    "opType",
    "priority",
    "delay",
    "phaseId",
    "dependOnPhases",
]
NETWORK_OVERRIDES = {
    "ns3::UbApp::EnableMultiPath": "false",
    "ns3::UbApp::UsePacketSpray": "false",
    "ns3::UbApp::UseShortestPaths": "true",
    "ns3::UbRoutingProcess::RoutingAlgorithm": "HASH",
    "ns3::UbSwitch::FlowControl": "CBFC",
    "ns3::UbTransportChannel::EnableRetrans": "false",
    "ns3::UbTransportChannel::UsePacketSpray": "false",
    "ns3::UbTransportChannel::UseShortestPaths": "true",
}
TRACE_EXPECTED = {
    "UB_CONGESTION_CONTROL_TRACE_ENABLE": "false",
    "UB_FLOW_CONTROL_TRACE_ENABLE": "false",
    "UB_PACKET_TRACE_ENABLE": "false",
    "UB_PARSE_TRACE_ENABLE": "true",
    "UB_PORT_TRACE_ENABLE": "false",
    "UB_QUEUE_TRACE_ENABLE": "false",
    "UB_RECORD_PKT_TRACE": "false",
    "UB_TASK_TRACE_ENABLE": "true",
    "UB_TRACE_ENABLE": "true",
}


PER_CASE_TOPOLOGY_SCRIPT = '''#!/usr/bin/env python3
"""Regenerate this case's four-Pod A7 topology and routing table."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path


CASE_DIR = Path(__file__).resolve().parent
P4_ROOT = CASE_DIR.parents[1]
A7_DIR = P4_ROOT.parent
REPO_ROOT = A7_DIR.parent.parent
TOOLS_DIR = REPO_ROOT / "scratch" / "ns-3-ub-tools"
IMPORT_DIRS = (P4_ROOT, A7_DIR, TOOLS_DIR)
import_paths = {str(path) for path in IMPORT_DIRS}
sys.path[:] = [path for path in sys.path if path not in import_paths]
sys.path[:0] = [str(path) for path in IMPORT_DIRS]

from case_matrix import POD_COUNT
from generate_routing import (
    generate_routing_table,
    validate_a7_topology,
    validate_routing_table,
)


def load_topology_builder():
    source = REPO_ROOT / "a7_l1_in_rack(2).py"
    spec = importlib.util.spec_from_file_location("a7_l1_in_rack_builder", source)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load topology builder: {source}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    builder = load_topology_builder()
    graph = builder.build_topology(pod_count=POD_COUNT)
    graph.output_dir = str(CASE_DIR) + os.sep
    graph.write_config(include_transport=False)
    validate_a7_topology(graph)
    route_path = CASE_DIR / "routing_table.csv"
    rows = generate_routing_table(graph, route_path)
    summary = validate_routing_table(graph, route_path)
    print(
        f"Generated four-Pod A7 topology and {rows} route rows; "
        f"validated {summary['validated_lookups']} route lookups"
    )


if __name__ == "__main__":
    main()
'''


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_topology_builder():
    spec = importlib.util.spec_from_file_location(
        "a7_l1_in_rack_builder",
        TOPOLOGY_SOURCE,
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load topology builder: {TOPOLOGY_SOURCE}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if module.recommended_l2_per_plane(POD_COUNT) != L2_PER_PLANE:
        raise ValueError("topology source and four-Pod matrix disagree on L2 sizing")
    expected = {
        "NPUS_PER_POD": NPUS_PER_POD,
        "PLANE_COUNT": PLANE_COUNT,
        "X2_PORTS_PER_SWITCH": SWITCH_PORT_COUNT,
        "X2_LINK_BANDWIDTH": "448Gbps",
        "D_L1_DELAY": "10ns",
        "L1_L2_DELAY": "150ns",
    }
    mismatches = {
        name: (getattr(module, name, None), value)
        for name, value in expected.items()
        if getattr(module, name, None) != value
    }
    if mismatches:
        raise ValueError(f"topology source does not match the A7 contract: {mismatches}")
    return module


def generate_topology(case_dir: Path) -> dict[str, int]:
    builder = load_topology_builder()
    graph = builder.build_topology(pod_count=POD_COUNT)
    graph.output_dir = str(case_dir) + os.sep
    graph.write_config(include_transport=False)
    validate_a7_topology(graph)
    route_path = case_dir / "routing_table.csv"
    generated_rows = generate_routing_table(graph, route_path)
    route_summary = validate_routing_table(graph, route_path)
    if generated_rows != route_summary["rows"]:
        raise ValueError(
            f"generated {generated_rows} route rows but validated "
            f"{route_summary['rows']}"
        )
    return route_summary


def write_case_network_attributes(case_dir: Path) -> dict:
    trace_overrides = observability_preset("minimal")
    trace_overrides.update(
        {
            "UB_CONGESTION_CONTROL_TRACE_ENABLE": "false",
            "UB_FLOW_CONTROL_TRACE_ENABLE": "false",
        }
    )
    return write_network_attributes(
        case_dir=case_dir,
        explicit_overrides=NETWORK_OVERRIDES,
        observability_overrides=trace_overrides,
    )


def generate_traffic(
    algorithm: str,
    output_path: Path,
    temporary_root: Path,
) -> list[str]:
    generator_root = temporary_root / case_id(algorithm)
    command = [
        sys.executable,
        str(TRAFFIC_BUILDER),
        "-n",
        str(HOST_COUNT),
        "-c",
        str(HOST_COUNT),
        "-b",
        PAYLOAD,
        "-a",
        algorithm,
        "-d",
        str(PHASE_DELAY_NS),
        "--rank-mapping",
        RANK_MAPPING,
        "-o",
        str(generator_root),
    ]
    result = subprocess.run(
        command,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or "unknown error"
        raise RuntimeError(f"traffic generation failed for {algorithm}: {detail}")
    generated_files = list(generator_root.glob("*/traffic.csv"))
    if len(generated_files) != 1:
        raise ValueError(
            f"expected one generated traffic.csv for {algorithm}, found {generated_files}"
        )
    shutil.copy2(generated_files[0], output_path)
    return command


def expected_traffic_rows(algorithm: str):
    rank_tables = generate_all_rank_table(HOST_COUNT, HOST_COUNT, RANK_MAPPING)
    phases = generate_logic_comm_pairs(
        algo=algorithm,
        comm_size=HOST_COUNT,
        comm_bytes=PAYLOAD_BYTES,
        scatter_k=1,
    )
    task_id = 0
    phase_id = 0
    for rank_table in rank_tables:
        for phase_index, pairs in enumerate(phases):
            dependency = "" if phase_index == 0 else str(phase_id - 1)
            for source_rank, destination_rank, data_size in pairs:
                yield (
                    str(task_id),
                    str(rank_table[int(source_rank)]),
                    str(rank_table[int(destination_rank)]),
                    str(int(data_size)),
                    "URMA_WRITE",
                    "7",
                    f"{PHASE_DELAY_NS}ns",
                    str(phase_id),
                    dependency,
                )
                task_id += 1
            phase_id += 1


def validate_traffic(path: Path, algorithm: str) -> dict[str, int]:
    if parse_size(PAYLOAD) != PAYLOAD_BYTES:
        raise ValueError(f"payload label {PAYLOAD} does not equal {PAYLOAD_BYTES} bytes")

    participants = set()
    phase_ids = set()
    row_count = 0
    total_transfer_bytes = 0
    maximum_transfer_bytes = 0
    with path.open(newline="", encoding="utf-8") as file:
        reader = csv.reader(file)
        try:
            header = next(reader)
        except StopIteration as error:
            raise ValueError(f"empty traffic file: {path}") from error
        if header != TRAFFIC_HEADER:
            raise ValueError(f"unexpected traffic header in {path}: {header}")

        for row_number, pair in enumerate(
            itertools.zip_longest(reader, expected_traffic_rows(algorithm)),
            start=2,
        ):
            actual, expected = pair
            if actual is None:
                raise ValueError(f"{path}: missing expected row {row_number}: {expected}")
            if expected is None:
                raise ValueError(f"{path}: unexpected extra row {row_number}: {actual}")
            if tuple(actual) != expected:
                raise ValueError(
                    f"{path}: row {row_number} differs from the repository generator; "
                    f"actual={actual}, expected={expected}"
                )

            task_id_value = int(actual[0])
            source = int(actual[1])
            destination = int(actual[2])
            data_size = int(actual[3])
            phase_id = int(actual[7])
            if task_id_value != row_count:
                raise ValueError(f"{path}: non-sequential taskId at row {row_number}")
            if not 0 <= source < HOST_COUNT or not 0 <= destination < HOST_COUNT:
                raise ValueError(f"{path}: invalid endpoint at row {row_number}")
            if source == destination:
                raise ValueError(f"{path}: self-transfer at row {row_number}")
            if data_size <= 0:
                raise ValueError(f"{path}: non-positive transfer at row {row_number}")
            participants.update((source, destination))
            phase_ids.add(phase_id)
            total_transfer_bytes += data_size
            maximum_transfer_bytes = max(maximum_transfer_bytes, data_size)
            row_count += 1

    if participants != set(range(HOST_COUNT)):
        missing = sorted(set(range(HOST_COUNT)) - participants)
        raise ValueError(f"{path}: ranks missing from traffic: {missing}")
    expected_phase_ids = set(range(max(phase_ids) + 1)) if phase_ids else set()
    if phase_ids != expected_phase_ids:
        raise ValueError(f"{path}: phase IDs are not contiguous: {sorted(phase_ids)}")
    return {
        "rows": row_count,
        "phases": len(phase_ids),
        "participants": len(participants),
        "total_transfer_bytes": total_transfer_bytes,
        "maximum_transfer_bytes": maximum_transfer_bytes,
    }


def parse_network_attributes(path: Path) -> dict[str, str]:
    values = {}
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split(maxsplit=2)
        if len(parts) != 3 or parts[0] not in {"default", "global"}:
            raise ValueError(f"{path}:{line_number}: malformed attribute line")
        value = parts[2]
        if len(value) < 2 or not value.startswith('"') or not value.endswith('"'):
            raise ValueError(f"{path}:{line_number}: attribute value is not quoted")
        values[parts[1]] = value[1:-1]
    return values


def validate_network_attributes(path: Path) -> None:
    values = parse_network_attributes(path)
    expected = {**NETWORK_OVERRIDES, **TRACE_EXPECTED}
    mismatches = {
        key: (values.get(key), expected_value)
        for key, expected_value in expected.items()
        if values.get(key) != expected_value
    }
    if mismatches:
        raise ValueError(f"{path}: network attribute mismatches: {mismatches}")


def experiment_spec(algorithm: str) -> str:
    current_case_id = case_id(algorithm)
    return f"""# Experiment Spec

## Planning Mode
- `experiment-group`

## Goal
- Prepare one four-Pod A7 64KB AllReduce case for OOM canary testing.

## Topology
- family: `custom-graph`
- topology_id: `{TOPOLOGY_ID}`
- pod_count: `{POD_COUNT}`
- host_num: `{HOST_COUNT}`
- l1_count: `{L1_COUNT}`
- l2_count: `{L2_COUNT}`
- plane_count: `{PLANE_COUNT}`
- l2_per_plane: `{L2_PER_PLANE}`
- parallel_links_per_l1_l2: `{PARALLEL_LINKS_PER_L1_L2}`

## Topology Realization
- source: `a7_l1_in_rack(2).py`, called as `build_topology(pod_count=4)`
- NPU-L1 links: `448Gbps`, `10ns`
- L1-L2 links: `448Gbps`, `150ns`
- every NPU exposes one port in each of 28 independent planes

## Workload
- family: `AllReduce`
- algorithm: `{algorithm}`
- host_count: `{HOST_COUNT}`
- comm_domain_size: `{HOST_COUNT}`
- data_size: `{PAYLOAD}` (`{PAYLOAD_BYTES}` bytes per rank)
- rank_mapping: `{RANK_MAPPING}`
- phase_delay: `{PHASE_DELAY_NS}ns`
- schedule_source: `scratch/ns-3-ub-tools/traffic_maker/build_traffic.py`

## Routing Intent
- routing_algorithm: `HASH`
- use_shortest_paths: `true`
- path_source: A7 shortest-path DAG with range-compressed CSV rows

## Network Overrides
- flow_control: `CBFC`
- enable_multipath: `false`
- use_packet_spray: `false`
- enable_retransmission: `false`

## Transport Channel Mode
- `on-demand`; `transport_channel.csv` is intentionally omitted

## Observability
- TaskTrace only; packet, port, queue, flow-control, and congestion-control traces are disabled

## Startup Readiness
- repo launcher, UB tools, build artifacts, and smoke-case query input were present at preparation time

## Preparation Record
- status: `ready`
- case_path: `scratch/a7_l1_in_rack/p4_64KB_oom_canary/cases/{current_case_id}`
- required inputs: `node.csv`, `topology.csv`, `routing_table.csv`, `traffic.csv`, `network_attribute.txt`

## Execution Record
- simulation_status: `pending-user-approval`
- runtime intent: WSL, serial, one case at a time
- fixed runtime controls: `--mtp-threads=1 --dependency-visibility-delay=0ns --RngRun=10`

## Validation Notes
- topology and routing are validated against the four-Pod A7 constants
- traffic is compared row-for-row with the repository AllReduce generator
"""


def validate_matrix(cases_root: Path) -> dict:
    expected_ids = expected_case_ids()
    actual_ids = tuple(sorted(path.name for path in cases_root.iterdir() if path.is_dir()))
    if set(actual_ids) != set(expected_ids) or len(actual_ids) != len(expected_ids):
        raise ValueError(
            "case directory set mismatch: "
            f"expected={sorted(expected_ids)}, actual={list(actual_ids)}"
        )

    canonical_case = cases_root / expected_ids[0]
    canonical_graph = load_case_topology(canonical_case)
    validate_a7_topology(canonical_graph)
    route_summary = validate_routing_table(
        canonical_graph,
        canonical_case / "routing_table.csv",
    )
    canonical_hashes = {
        name: sha256_file(canonical_case / name)
        for name in (*TOPOLOGY_FILES, "network_attribute.txt", "generate_topology.py")
    }

    traffic_summaries = {}
    for algorithm in ALGORITHMS:
        current_case_id = case_id(algorithm)
        case_dir = cases_root / current_case_id
        missing = [name for name in CASE_REQUIRED_FILES if not (case_dir / name).is_file()]
        if missing:
            raise FileNotFoundError(f"{current_case_id}: missing {missing}")
        forbidden = [
            name
            for name in ("transport_channel.csv", "runlog", "output")
            if (case_dir / name).exists()
        ]
        if forbidden:
            raise ValueError(f"{current_case_id}: stale artifacts present: {forbidden}")
        check_result = check_case_files(case_dir, transport_channel_mode="on-demand")
        if check_result["status"] != "ok":
            raise ValueError(f"{current_case_id}: case-file gate failed: {check_result}")
        for name, expected_hash in canonical_hashes.items():
            if sha256_file(case_dir / name) != expected_hash:
                raise ValueError(f"{current_case_id}: {name} differs from canonical input")
        validate_network_attributes(case_dir / "network_attribute.txt")
        spec_text = (case_dir / "experiment-spec.md").read_text(encoding="utf-8")
        if f"algorithm: `{algorithm}`" not in spec_text:
            raise ValueError(f"{current_case_id}: experiment spec names the wrong algorithm")
        traffic_summaries[current_case_id] = validate_traffic(
            case_dir / "traffic.csv",
            algorithm,
        )

    return {
        "topology": TOPOLOGY_ID,
        "pod_count": POD_COUNT,
        "host_count": HOST_COUNT,
        "l1_count": L1_COUNT,
        "l2_count": L2_COUNT,
        "total_node_count": TOTAL_NODE_COUNT,
        "l2_per_plane": L2_PER_PLANE,
        "parallel_links_per_l1_l2": PARALLEL_LINKS_PER_L1_L2,
        "physical_links": len(canonical_graph.link_infos),
        "route_rows": route_summary["rows"],
        "validated_route_lookups": route_summary["validated_lookups"],
        "network_attribute_resolution": "full-catalog-snapshot",
        "case_count": len(expected_ids),
        "topology_hashes": canonical_hashes,
        "traffic": traffic_summaries,
    }


def replace_cases(staged_cases: Path) -> None:
    expected_parent = SCRIPT_DIR.resolve()
    staged_cases = staged_cases.resolve()
    target = CASES_ROOT.resolve()
    if staged_cases.parent.parent != expected_parent:
        raise ValueError(f"staged cases must be below {expected_parent}: {staged_cases}")
    if target.parent != expected_parent or target.name != "cases":
        raise ValueError(f"refusing to replace unexpected target: {target}")
    if CASES_ROOT.is_symlink():
        raise ValueError(f"refusing to replace symlink: {CASES_ROOT}")

    backup = SCRIPT_DIR / f".cases-backup-{uuid.uuid4().hex}"
    had_existing_cases = CASES_ROOT.exists()
    if had_existing_cases:
        CASES_ROOT.rename(backup)
    try:
        staged_cases.rename(CASES_ROOT)
    except Exception:
        if had_existing_cases and backup.exists() and not CASES_ROOT.exists():
            backup.rename(CASES_ROOT)
        raise
    if backup.exists():
        shutil.rmtree(backup)


def generate_matrix() -> dict:
    temporary_root = Path(
        tempfile.mkdtemp(prefix=".p4-64kb-generation-", dir=SCRIPT_DIR)
    ).resolve()
    try:
        staged_cases = temporary_root / "cases"
        topology_template = temporary_root / "topology-template"
        traffic_temporary_root = temporary_root / "traffic-generator-output"
        staged_cases.mkdir()
        topology_template.mkdir()
        traffic_temporary_root.mkdir()

        route_summary = generate_topology(topology_template)
        attribute_summary = write_case_network_attributes(topology_template)

        for algorithm in ALGORITHMS:
            current_case_id = case_id(algorithm)
            case_dir = staged_cases / current_case_id
            case_dir.mkdir()
            for name in (*TOPOLOGY_FILES, "network_attribute.txt"):
                shutil.copy2(topology_template / name, case_dir / name)
            (case_dir / "generate_topology.py").write_text(
                PER_CASE_TOPOLOGY_SCRIPT,
                encoding="utf-8",
                newline="\n",
            )
            (case_dir / "experiment-spec.md").write_text(
                experiment_spec(algorithm),
                encoding="utf-8",
                newline="\n",
            )
            generate_traffic(
                algorithm,
                case_dir / "traffic.csv",
                traffic_temporary_root,
            )

        summary = validate_matrix(staged_cases)
        summary["network_attribute_resolution"] = attribute_summary["resolution_mode"]
        summary["route_generation"] = route_summary
        replace_cases(staged_cases)
        return summary
    finally:
        if temporary_root.exists():
            shutil.rmtree(temporary_root)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="validate the current five-case directory without replacing it",
    )
    args = parser.parse_args()

    summary = validate_matrix(CASES_ROOT) if args.validate_only else generate_matrix()
    summary_path = SCRIPT_DIR / "preparation-summary.json"
    summary_path.write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
