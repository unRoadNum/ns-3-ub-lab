from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
MATRIX_PATH = PACKAGE_ROOT / "matrix.yaml"
TOOLS_ROOT = REPO_ROOT / "scratch" / "ns-3-ub-tools"
TRAFFIC_BUILDER = TOOLS_ROOT / "traffic_maker" / "build_traffic.py"
RUN_HELPERS = REPO_ROOT / ".codex" / "skills" / "openusim-run-experiment" / "scripts"

sys.path.insert(0, str(RUN_HELPERS))

from openusim_run_experiment import case_checker  # noqa: E402
from openusim_run_experiment import network_attribute_writer as attribute_writer  # noqa: E402


INPUT_NAMES = (
    "node.csv",
    "topology.csv",
    "routing_table.csv",
    "traffic.csv",
    "network_attribute.txt",
)
PUBLISHED_NAMES = ("generate_topology.py",) + INPUT_NAMES


def _script_preamble(include_networkx: bool = True) -> str:
    networkx_import = "import networkx as nx\n" if include_networkx else ""
    return textwrap.dedent(
        f"""
        import csv
        import sys
        from pathlib import Path


        def find_repo_root():
            start = Path(__file__).resolve().parent
            for candidate in (start, *start.parents):
                if (candidate / "scratch/ns-3-ub-tools/net_sim_builder.py").is_file():
                    return candidate
            raise RuntimeError("cannot locate ns-3-ub repo root")


        REPO_ROOT = find_repo_root()
        sys.path.insert(0, str(REPO_ROOT / "scratch/ns-3-ub-tools"))

        import net_sim_builder as netsim
        {networkx_import}


        def write_config(graph):
            graph.write_config(include_transport=False)
            node_path = Path(graph.output_dir) / "node.csv"
            with node_path.open(newline="", encoding="utf-8") as stream:
                reader = csv.DictReader(stream)
                fieldnames = reader.fieldnames or []
                rows = list(reader)
            legacy = ["nodeId", "nodeType", "portNum", "forwardDelay"]
            current = legacy + ["allocationDelay"]
            if fieldnames == legacy:
                for row in rows:
                    row["allocationDelay"] = ""
                with node_path.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=current, lineterminator="\\n")
                    writer.writeheader()
                    writer.writerows(rows)
            elif fieldnames != current:
                raise ValueError(f"unsupported node.csv schema: {{fieldnames}}")
        """
    ).lstrip()


def _shortest_path_helper() -> str:
    return textwrap.dedent(
        """
        def all_shortest_paths(graph, source, target):
            try:
                return nx.all_shortest_paths(graph, source, target)
            except nx.NetworkXNoPath:
                return []
        """
    )


def ring_script() -> str:
    return _script_preamble() + _shortest_path_helper() + textwrap.dedent(
        """

        if __name__ == "__main__":
            graph = netsim.NetworkSimulationGraph()
            graph.output_dir = str(Path(__file__).parent) + "/"
            host_num = 100
            for host_id in range(host_num):
                graph.add_netisim_host(host_id, forward_delay="1ns")
            for host_id in range(host_num):
                graph.add_netisim_edge(
                    host_id,
                    (host_id + 1) % host_num,
                    bandwidth="400Gbps",
                    delay="10ns",
                )
            graph.build_graph_config()
            graph.gen_compressed_route_table(
                path_finding_algo=all_shortest_paths,
                multiple_workers=4,
            )
            write_config(graph)
        """
    )


def fullmesh_script() -> str:
    return _script_preamble() + _shortest_path_helper() + textwrap.dedent(
        """

        if __name__ == "__main__":
            graph = netsim.NetworkSimulationGraph()
            graph.output_dir = str(Path(__file__).parent) + "/"
            host_num = 100
            for host_id in range(host_num):
                graph.add_netisim_host(host_id, forward_delay="1ns")
            for left in range(host_num):
                for right in range(left + 1, host_num):
                    graph.add_netisim_edge(
                        left,
                        right,
                        bandwidth="400Gbps",
                        delay="10ns",
                    )
            graph.build_graph_config()
            graph.gen_compressed_route_table(
                path_finding_algo=all_shortest_paths,
                multiple_workers=4,
            )
            write_config(graph)
        """
    )


def two_dimensional_fullmesh_script() -> str:
    return _script_preamble() + _shortest_path_helper() + textwrap.dedent(
        """

        if __name__ == "__main__":
            graph = netsim.NetworkSimulationGraph()
            graph.output_dir = str(Path(__file__).parent) + "/"
            row_num = 10
            col_num = 10
            host_num = row_num * col_num
            for host_id in range(host_num):
                graph.add_netisim_host(host_id, forward_delay="1ns")
            for row in range(row_num):
                hosts = [row * col_num + col for col in range(col_num)]
                for left in range(col_num):
                    for right in range(left + 1, col_num):
                        graph.add_netisim_edge(
                            hosts[left],
                            hosts[right],
                            bandwidth="400Gbps",
                            delay="10ns",
                        )
            for col in range(col_num):
                hosts = [row * col_num + col for row in range(row_num)]
                for top in range(row_num):
                    for bottom in range(top + 1, row_num):
                        graph.add_netisim_edge(
                            hosts[top],
                            hosts[bottom],
                            bandwidth="400Gbps",
                            delay="10ns",
                        )
            graph.build_graph_config()
            graph.gen_compressed_route_table(
                path_finding_algo=all_shortest_paths,
                multiple_workers=4,
            )
            write_config(graph)
        """
    )


def clos_script() -> str:
    return _script_preamble() + _shortest_path_helper() + textwrap.dedent(
        """

        if __name__ == "__main__":
            graph = netsim.NetworkSimulationGraph()
            graph.output_dir = str(Path(__file__).parent) + "/"
            host_num = 100
            leaf_sw_num = 10
            spine_sw_num = 10
            hosts_per_leaf = host_num // leaf_sw_num
            for host_id in range(host_num):
                graph.add_netisim_host(host_id, forward_delay="1ns")
            for leaf_index in range(leaf_sw_num):
                graph.add_netisim_node(host_num + leaf_index, forward_delay="1ns")
            for spine_index in range(spine_sw_num):
                graph.add_netisim_node(
                    host_num + leaf_sw_num + spine_index,
                    forward_delay="1ns",
                )
            for host_id in range(host_num):
                leaf_id = host_num + host_id // hosts_per_leaf
                graph.add_netisim_edge(
                    host_id,
                    leaf_id,
                    bandwidth="400Gbps",
                    delay="10ns",
                )
            for leaf_index in range(leaf_sw_num):
                for spine_index in range(spine_sw_num):
                    graph.add_netisim_edge(
                        host_num + leaf_index,
                        host_num + leaf_sw_num + spine_index,
                        bandwidth="400Gbps",
                        delay="10ns",
                    )
            graph.build_graph_config()
            graph.gen_compressed_route_table(
                path_finding_algo=all_shortest_paths,
                multiple_workers=4,
            )
            write_config(graph)
        """
    )


def dragonfly_script() -> str:
    return _script_preamble(include_networkx=False) + textwrap.dedent(
        """
        METADATA_KEY = "openusim_dragonfly"


        def router_id(host_num, routers_per_group, group_id, router_index):
            return host_num + group_id * routers_per_group + router_index


        def peer_slot(group_id, peer_group_id):
            if group_id == peer_group_id:
                raise ValueError("global link endpoints must be in different groups")
            return peer_group_id if peer_group_id < group_id else peer_group_id - 1


        def dragonfly_minimal_paths(graph, source, target):
            metadata = graph.graph[METADATA_KEY]
            p = metadata["hosts_per_router"]
            a = metadata["routers_per_group"]
            h = metadata["global_links_per_router"]
            host_num = metadata["host_num"]
            if source == target:
                return [[source]]
            source_router = host_num + source // p
            target_router = host_num + target // p
            source_group = (source_router - host_num) // a
            target_group = (target_router - host_num) // a
            path = [source, source_router]
            if source_group == target_group:
                if source_router != target_router:
                    path.append(target_router)
            else:
                source_gateway = router_id(
                    host_num,
                    a,
                    source_group,
                    peer_slot(source_group, target_group) // h,
                )
                target_gateway = router_id(
                    host_num,
                    a,
                    target_group,
                    peer_slot(target_group, source_group) // h,
                )
                if source_router != source_gateway:
                    path.append(source_gateway)
                path.append(target_gateway)
                if target_gateway != target_router:
                    path.append(target_router)
            path.append(target)
            if len(path) != len(set(path)):
                raise ValueError(f"Dragonfly MIN path contains a loop: {path}")
            missing = [
                (left, right)
                for left, right in zip(path, path[1:])
                if not graph.has_edge(left, right)
            ]
            if missing:
                raise ValueError(f"Dragonfly MIN path uses missing links: {missing}")
            return [path]


        if __name__ == "__main__":
            p = 5
            a = 4
            h = 1
            g = 5
            if g != a * h + 1:
                raise ValueError("canonical Dragonfly requires g == a*h + 1")
            host_num = p * a * g
            graph = netsim.NetworkSimulationGraph()
            graph.graph[METADATA_KEY] = {
                "hosts_per_router": p,
                "routers_per_group": a,
                "global_links_per_router": h,
                "group_num": g,
                "host_num": host_num,
            }
            graph.output_dir = str(Path(__file__).parent) + "/"
            for host_id in range(host_num):
                graph.add_netisim_host(host_id, forward_delay="1ns")
            for router_offset in range(a * g):
                graph.add_netisim_node(host_num + router_offset, forward_delay="1ns")
            for host_id in range(host_num):
                graph.add_netisim_edge(
                    host_id,
                    host_num + host_id // p,
                    bandwidth="400Gbps",
                    delay="10ns",
                )
            for group_id in range(g):
                for left in range(a):
                    for right in range(left + 1, a):
                        graph.add_netisim_edge(
                            router_id(host_num, a, group_id, left),
                            router_id(host_num, a, group_id, right),
                            bandwidth="400Gbps",
                            delay="10ns",
                        )
            for source_group in range(g):
                for target_group in range(source_group + 1, g):
                    source_index = peer_slot(source_group, target_group) // h
                    target_index = peer_slot(target_group, source_group) // h
                    graph.add_netisim_edge(
                        router_id(host_num, a, source_group, source_index),
                        router_id(host_num, a, target_group, target_index),
                        bandwidth="400Gbps",
                        delay="10ns",
                    )
            graph.build_graph_config()
            graph.gen_compressed_route_table(
                path_finding_algo=dragonfly_minimal_paths,
                multiple_workers=4,
            )
            write_config(graph)
        """
    )


def topology_script(topology_name: str) -> str:
    if topology_name == "ring":
        return ring_script()
    if topology_name == "fullmesh":
        return fullmesh_script()
    if topology_name == "2dfm10x10":
        return two_dimensional_fullmesh_script()
    if topology_name == "clos10l10s":
        return clos_script()
    if topology_name == "df-p5a4h1g5":
        return dragonfly_script()
    raise ValueError(f"unsupported planned topology: {topology_name}")


def run_python(script: Path, args: list[str] | None = None, timeout: int = 1200) -> None:
    command = [sys.executable, str(script), *(args or [])]
    result = subprocess.run(
        command,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "unknown error").strip()
        raise RuntimeError(f"command failed ({result.returncode}): {detail[-4000:]}")


def expand_range(value: str) -> list[int]:
    if ".." not in value:
        return [int(value)]
    start, end = value.split("..", 1)
    return list(range(int(start), int(end) + 1))


def validate_case(stage: Path, row: dict) -> dict:
    gate = case_checker.check_case_files(stage, transport_channel_mode="on-demand")
    if gate["status"] != "ok":
        raise ValueError(f"case file gate failed: {gate}")
    if (stage / "transport_channel.csv").exists():
        raise ValueError("on-demand case unexpectedly contains transport_channel.csv")

    with (stage / "node.csv").open(newline="", encoding="utf-8") as stream:
        node_reader = csv.DictReader(stream)
        node_fieldnames = node_reader.fieldnames or []
        node_rows = list(node_reader)
    if node_fieldnames != [
        "nodeId",
        "nodeType",
        "portNum",
        "forwardDelay",
        "allocationDelay",
    ]:
        raise ValueError(f"node.csv does not use the explicit delay schema: {node_fieldnames}")
    host_ids = []
    for node_row in node_rows:
        if node_row["nodeType"] == "DEVICE":
            host_ids.extend(expand_range(node_row["nodeId"]))
        if node_row.get("forwardDelay") != "1ns":
            raise ValueError(f"unexpected forwardDelay row: {node_row}")
        if node_row.get("allocationDelay"):
            raise ValueError(f"allocationDelay must inherit the runtime default: {node_row}")
    if sorted(host_ids) != list(range(100)):
        raise ValueError(f"node.csv does not define exactly hosts 0..99: {len(host_ids)}")

    with (stage / "topology.csv").open(newline="", encoding="utf-8") as stream:
        topology_rows = list(csv.DictReader(stream))
    expected_link_counts = {
        "ring": 100,
        "fullmesh": 4950,
        "2dfm10x10": 900,
        "clos10l10s": 200,
        "df-p5a4h1g5": 140,
    }
    topology_name = row["changed_variable"]["physical_topology"]
    if len(topology_rows) != expected_link_counts[topology_name]:
        raise ValueError(
            f"unexpected topology link count for {topology_name}: {len(topology_rows)}"
        )
    if any(item["bandwidth"] != "400Gbps" or item["delay"] != "10ns" for item in topology_rows):
        raise ValueError("topology.csv contains a non-uniform bandwidth or delay")

    with (stage / "traffic.csv").open(newline="", encoding="utf-8") as stream:
        traffic_rows = list(csv.DictReader(stream))
    domain_size = int(row["changed_variable"]["comm_domain_size"])
    expected_tasks = 2 * (domain_size - 1) * 100
    if len(traffic_rows) != expected_tasks:
        raise ValueError(f"unexpected traffic row count: {len(traffic_rows)} != {expected_tasks}")
    source_key = "sourceNodeId" if "sourceNodeId" in traffic_rows[0] else "sourceNode"
    dest_key = "destNodeId" if "destNodeId" in traffic_rows[0] else "destNode"
    sources = set()
    for task in traffic_rows:
        source = int(task[source_key])
        destination = int(task[dest_key])
        sources.add(source)
        if not (0 <= source < 100 and 0 <= destination < 100):
            raise ValueError(f"traffic endpoint outside host range: {task}")
        if source // domain_size != destination // domain_size:
            raise ValueError(f"traffic crosses planned communication domains: {task}")
        if task["opType"] != "URMA_WRITE" or task["delay"] != "0ns":
            raise ValueError(f"unexpected workload control: {task}")
    if sources != set(range(100)):
        raise ValueError("traffic does not cover every host as a sender")

    attributes = (stage / "network_attribute.txt").read_text(encoding="utf-8")
    required_attribute_lines = (
        'default ns3::UbRoutingProcess::RoutingAlgorithm "HASH"',
        'default ns3::UbApp::UseShortestPaths "true"',
        'default ns3::UbTransportChannel::UseShortestPaths "true"',
        'global UB_TASK_TRACE_ENABLE "true"',
        'global UB_PACKET_TRACE_ENABLE "true"',
        'global UB_PORT_TRACE_ENABLE "true"',
        'global UB_PARSE_TRACE_ENABLE "true"',
    )
    for required_line in required_attribute_lines:
        if required_line not in attributes:
            raise ValueError(f"missing resolved attribute: {required_line}")

    if (stage / "routing_table.csv").stat().st_size <= 32:
        raise ValueError("routing_table.csv is unexpectedly empty")
    return {
        "host_count": len(host_ids),
        "topology_links": len(topology_rows),
        "traffic_tasks": len(traffic_rows),
    }


def prepare_case(row: dict, *, refresh_existing: bool) -> dict:
    case_id = row["case_id"]
    case_dir = PACKAGE_ROOT / "cases" / case_id
    stage = case_dir / ".prepare-staging"
    started = time.perf_counter()
    existing = [name for name in PUBLISHED_NAMES if (case_dir / name).exists()]
    if existing:
        if set(existing) == set(PUBLISHED_NAMES) and not refresh_existing:
            try:
                facts = validate_case(case_dir, row)
                return {
                    "case_id": case_id,
                    "status": "ready",
                    "artifacts": list(PUBLISHED_NAMES),
                    "reused_existing": True,
                    "duration_seconds": round(time.perf_counter() - started, 3),
                    **facts,
                }
            except Exception as error:
                return {
                    "case_id": case_id,
                    "status": "failed",
                    "failure_category": "existing-artifact-validation-error",
                    "failure": f"{type(error).__name__}: {error}",
                    "duration_seconds": round(time.perf_counter() - started, 3),
                }
        if set(existing) != set(PUBLISHED_NAMES):
            return {
                "case_id": case_id,
                "status": "failed",
                "failure_category": "overwrite-risk",
                "failure": f"refusing to overwrite partial existing artifacts: {existing}",
            }
    if stage.exists():
        return {
            "case_id": case_id,
            "status": "failed",
            "failure_category": "stale-staging",
            "failure": str(stage),
        }

    try:
        stage.mkdir()
        topology_name = row["changed_variable"]["physical_topology"]
        topology_path = stage / "generate_topology.py"
        topology_path.write_text(topology_script(topology_name), encoding="utf-8")
        run_python(topology_path)

        domain_size = str(row["changed_variable"]["comm_domain_size"])
        traffic_build = stage / "traffic-build"
        run_python(
            TRAFFIC_BUILDER,
            [
                "-n",
                "100",
                "-c",
                domain_size,
                "-b",
                "32MB",
                "-a",
                "ar_ring",
                "-d",
                "0",
                "--rank-mapping",
                "linear",
                "-o",
                str(traffic_build),
            ],
        )
        generated_traffic = list(traffic_build.glob("*/traffic.csv"))
        if len(generated_traffic) != 1:
            raise ValueError(f"expected one generated traffic.csv, found {generated_traffic}")
        shutil.copy2(generated_traffic[0], stage / "traffic.csv")
        shutil.rmtree(traffic_build)

        catalog_path = attribute_writer._catalog_cache_path()
        if attribute_writer._cache_is_stale(catalog_path):
            raise RuntimeError(
                "runtime parameter catalog is stale; refresh is prohibited because it would invoke ns-3"
            )

        def forbid_runtime_query(flag: str) -> str:
            raise RuntimeError(f"runtime catalog query prohibited during prepare-only: {flag}")

        attribute_writer._run_query = forbid_runtime_query
        attribute_writer.write_network_attributes(
            stage,
            explicit_overrides={
                "ns3::UbRoutingProcess::RoutingAlgorithm": "HASH",
                "ns3::UbApp::UseShortestPaths": "true",
                "ns3::UbTransportChannel::UseShortestPaths": "true",
            },
            observability_overrides=attribute_writer.observability_preset("balanced"),
        )
        facts = validate_case(stage, row)

        for name in PUBLISHED_NAMES:
            (stage / name).replace(case_dir / name)
        stage.rmdir()
        return {
            "case_id": case_id,
            "status": "ready",
            "artifacts": list(PUBLISHED_NAMES),
            "refreshed_existing": bool(existing),
            "duration_seconds": round(time.perf_counter() - started, 3),
            **facts,
        }
    except Exception as error:
        if stage.exists():
            shutil.rmtree(stage)
        return {
            "case_id": case_id,
            "status": "failed",
            "failure_category": "preparation-error",
            "failure": f"{type(error).__name__}: {error}",
            "duration_seconds": round(time.perf_counter() - started, 3),
        }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare and validate the planned case matrix.")
    parser.add_argument(
        "--refresh-existing",
        action="store_true",
        help="Atomically regenerate complete existing case inputs and revalidate them.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    matrix = yaml.safe_load(MATRIX_PATH.read_text(encoding="utf-8"))
    rows = matrix["cases"]
    if len(rows) != 30:
        raise ValueError(f"expected 30 matrix rows, found {len(rows)}")
    results = []
    for index, row in enumerate(rows, start=1):
        result = prepare_case(row, refresh_existing=args.refresh_existing)
        results.append(result)
        print(json.dumps({"index": index, "total": len(rows), **result}, sort_keys=True), flush=True)
    ready = sum(result["status"] == "ready" for result in results)
    print(json.dumps({"summary": {"ready": ready, "failed": len(results) - ready}}), flush=True)
    return 0 if ready == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
