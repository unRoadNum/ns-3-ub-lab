#!/usr/bin/env python3
"""Generate and validate the 20 two-Pod A7 AllReduce cases.

The script builds one canonical topology and shortest-path route table, verifies
them semantically, then copies those immutable inputs into every matrix case.
Each traffic file is generated independently through the repository's
``build_traffic.py`` entry point and compared row-for-row with its algorithm
schedule before the staged matrix replaces ``cases/`` atomically.
"""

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
REPO_ROOT = SCRIPT_DIR.parent.parent
CASES_ROOT = SCRIPT_DIR / "cases"
TOOLS_DIR = REPO_ROOT / "scratch" / "ns-3-ub-tools"
TRAFFIC_MAKER_DIR = TOOLS_DIR / "traffic_maker"
RUN_SKILL_SCRIPTS = (
    REPO_ROOT
    / ".codex"
    / "skills"
    / "openusim-run-experiment"
    / "scripts"
)
TOPOLOGY_SOURCE = REPO_ROOT / "a7_l1_in_rack(2).py"
TRAFFIC_BUILDER = TRAFFIC_MAKER_DIR / "build_traffic.py"

for import_dir in (SCRIPT_DIR, TOOLS_DIR, TRAFFIC_MAKER_DIR, RUN_SKILL_SCRIPTS):
    if str(import_dir) not in sys.path:
        sys.path.insert(0, str(import_dir))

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
    PAYLOADS,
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
LEGACY_DIRECTORY_NAMES = (
    "ar_fullmesh",
    "ar_nhr",
    "ar_nhr_oneshot",
    "ar_rhd",
    "ar_ring",
    "ub_results_mtp1",
    "__pycache__",
)
LEGACY_FILE_NAMES = (
    "ten_matrix_runner.err.log",
    "ten_matrix_runner.log",
    "ten_wallclock.csv",
    "ub_runner.stderr.log",
    "ub_runner.stdout.log",
    "ub_run_manifest.json",
    "ub_wallclock_mtp1.csv",
)


PER_CASE_TOPOLOGY_SCRIPT = '''#!/usr/bin/env python3
"""Regenerate this case's two-Pod A7 topology and routing table."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path


CASE_DIR = Path(__file__).resolve().parent
A7_DIR = CASE_DIR.parents[1]
REPO_ROOT = CASE_DIR.parents[3]
TOOLS_DIR = REPO_ROOT / "scratch" / "ns-3-ub-tools"
for import_dir in (A7_DIR, TOOLS_DIR):
    if str(import_dir) not in sys.path:
        sys.path.insert(0, str(import_dir))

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
    if module.POD_COUNT != POD_COUNT:
        raise ValueError(
            f"topology builder POD_COUNT={module.POD_COUNT}, expected {POD_COUNT}"
        )
    return module


def main():
    builder = load_topology_builder()
    graph = builder.build_topology()
    graph.output_dir = str(CASE_DIR) + os.sep
    graph.write_config(include_transport=False)
    validate_a7_topology(graph)
    route_path = CASE_DIR / "routing_table.csv"
    rows = generate_routing_table(graph, route_path)
    summary = validate_routing_table(graph, route_path)
    print(
        f"Generated two-Pod A7 topology and {rows} route rows; "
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
    expected = {
        "POD_COUNT": POD_COUNT,
        "NPUS_PER_POD": NPUS_PER_POD,
        "PLANE_COUNT": PLANE_COUNT,
        "L2_PER_PLANE": L2_PER_PLANE,
        "PARALLEL_LINKS_PER_L1_L2": PARALLEL_LINKS_PER_L1_L2,
        "NPU_COUNT": HOST_COUNT,
        "L1_START": L1_START,
        "L1_COUNT": L1_COUNT,
        "L2_START": L2_START,
        "L2_COUNT": L2_COUNT,
        "TOTAL_NODE_COUNT": TOTAL_NODE_COUNT,
        "X2_PORTS_PER_SWITCH": SWITCH_PORT_COUNT,
    }
    mismatches = {
        name: (getattr(module, name, None), value)
        for name, value in expected.items()
        if getattr(module, name, None) != value
    }
    if mismatches:
        raise ValueError(f"topology source does not match case_matrix.py: {mismatches}")
    return module


def generate_topology(case_dir: Path) -> dict[str, int]:
    builder = load_topology_builder()
    graph = builder.build_topology()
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
    payload: str,
    output_path: Path,
    temporary_root: Path,
) -> list[str]:
    generator_root = temporary_root / case_id(algorithm, payload)
    command = [
        sys.executable,
        str(TRAFFIC_BUILDER),
        "-n",
        str(HOST_COUNT),
        "-c",
        str(HOST_COUNT),
        "-b",
        payload,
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
        raise RuntimeError(
            f"traffic generation failed for {algorithm}/{payload}: {detail}"
        )
    generated_files = list(generator_root.glob("*/traffic.csv"))
    if len(generated_files) != 1:
        raise ValueError(
            f"expected one generated traffic.csv for {algorithm}/{payload}, "
            f"found {generated_files}"
        )
    shutil.copy2(generated_files[0], output_path)
    return command


def expected_traffic_rows(algorithm: str, payload_bytes: int):
    rank_tables = generate_all_rank_table(HOST_COUNT, HOST_COUNT, RANK_MAPPING)
    phases = generate_logic_comm_pairs(
        algo=algorithm,
        comm_size=HOST_COUNT,
        comm_bytes=payload_bytes,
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


def validate_traffic(path: Path, algorithm: str, payload: str, payload_bytes: int) -> dict:
    if parse_size(payload) != payload_bytes:
        raise ValueError(f"payload label {payload} does not equal {payload_bytes} bytes")

    participants = set()
    phase_ids = set()
    row_count = 0
    with path.open(newline="", encoding="utf-8") as file:
        reader = csv.reader(file)
        try:
            header = next(reader)
        except StopIteration as error:
            raise ValueError(f"empty traffic file: {path}") from error
        if header != TRAFFIC_HEADER:
            raise ValueError(f"unexpected traffic header in {path}: {header}")

        expected_rows = expected_traffic_rows(algorithm, payload_bytes)
        for row_number, pair in enumerate(
            itertools.zip_longest(reader, expected_rows),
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
    }


def parse_network_attributes(path: Path) -> dict[str, str]:
    values = {}
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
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
        for payload, payload_bytes in PAYLOADS:
            current_case_id = case_id(algorithm, payload)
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
                actual_hash = sha256_file(case_dir / name)
                if actual_hash != expected_hash:
                    raise ValueError(f"{current_case_id}: {name} differs from canonical input")
            validate_network_attributes(case_dir / "network_attribute.txt")
            traffic_summaries[current_case_id] = validate_traffic(
                case_dir / "traffic.csv",
                algorithm,
                payload,
                payload_bytes,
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
        "case_count": len(expected_ids),
        "traffic": traffic_summaries,
    }


def replace_cases(staged_cases: Path) -> None:
    if staged_cases.parent.parent != SCRIPT_DIR:
        raise ValueError(f"staged cases must be below {SCRIPT_DIR}: {staged_cases}")
    if CASES_ROOT.parent != SCRIPT_DIR or CASES_ROOT.name != "cases":
        raise ValueError(f"refusing to replace unexpected target: {CASES_ROOT}")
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


def cleanup_legacy_artifacts() -> list[str]:
    root = SCRIPT_DIR.resolve()
    removed = []
    for name in (*LEGACY_DIRECTORY_NAMES, *LEGACY_FILE_NAMES):
        target = (root / name).resolve()
        if target.parent != root:
            raise ValueError(f"legacy cleanup target escaped {root}: {target}")
        if not target.exists():
            continue
        if target.is_symlink():
            raise ValueError(f"refusing to remove legacy symlink: {target}")
        if name in LEGACY_DIRECTORY_NAMES:
            if not target.is_dir():
                raise ValueError(f"expected legacy directory: {target}")
            shutil.rmtree(target)
        else:
            if not target.is_file():
                raise ValueError(f"expected legacy file: {target}")
            target.unlink()
        removed.append(name)
    return removed


def generate_matrix() -> dict:
    temporary_root = Path(
        tempfile.mkdtemp(prefix=".p2-generation-", dir=SCRIPT_DIR)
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
        topology_hashes = {
            name: sha256_file(topology_template / name)
            for name in TOPOLOGY_FILES
        }

        for algorithm in ALGORITHMS:
            for payload, _payload_bytes in PAYLOADS:
                current_case_id = case_id(algorithm, payload)
                case_dir = staged_cases / current_case_id
                case_dir.mkdir()
                for name in (*TOPOLOGY_FILES, "network_attribute.txt"):
                    shutil.copy2(topology_template / name, case_dir / name)
                (case_dir / "generate_topology.py").write_text(
                    PER_CASE_TOPOLOGY_SCRIPT,
                    encoding="utf-8",
                    newline="\n",
                )
                generate_traffic(
                    algorithm,
                    payload,
                    case_dir / "traffic.csv",
                    traffic_temporary_root,
                )

        summary = validate_matrix(staged_cases)
        summary["topology_hashes"] = topology_hashes
        summary["network_attribute_resolution"] = attribute_summary["resolution_mode"]
        summary["route_generation"] = route_summary
        replace_cases(staged_cases)
        summary["removed_legacy_artifacts"] = cleanup_legacy_artifacts()
        return summary
    finally:
        if temporary_root.exists():
            shutil.rmtree(temporary_root)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="validate the current cases directory without replacing it",
    )
    parser.add_argument(
        "--cleanup-legacy",
        action="store_true",
        help="remove only the fixed list of legacy p4 outputs before validation",
    )
    args = parser.parse_args()

    removed = cleanup_legacy_artifacts() if args.cleanup_legacy else []
    if args.validate_only:
        summary = validate_matrix(CASES_ROOT)
    else:
        summary = generate_matrix()
    if removed:
        summary["removed_legacy_artifacts"] = removed
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
