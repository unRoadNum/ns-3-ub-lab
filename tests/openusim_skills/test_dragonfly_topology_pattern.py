import csv
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter, defaultdict
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path


class DragonflyTopologyPatternTest(unittest.TestCase):
    @classmethod
    def repo_root(cls):
        return Path(__file__).resolve().parents[2]

    @classmethod
    def pattern_code(cls):
        path = cls.repo_root() / ".codex/skills/openusim-references/topology-options.md"
        text = path.read_text(encoding="utf-8")
        section = text.split("### Pattern: `dragonfly`", 1)[1]
        return section.split("```python", 1)[1].split("```", 1)[0].strip() + "\n"

    @classmethod
    def load_pattern_module(cls):
        with tempfile.TemporaryDirectory() as temp_dir:
            script_path = Path(temp_dir) / "generate_topology.py"
            script_path.write_text(cls.pattern_code(), encoding="utf-8")
            original_sys_path = sys.path[:]
            sys.path.insert(0, str(cls.repo_root() / "scratch/ns-3-ub-tools"))
            try:
                spec = importlib.util.spec_from_file_location(
                    "openusim_dragonfly_topology_pattern", script_path
                )
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                return module
            finally:
                sys.path[:] = original_sys_path

    @staticmethod
    def global_hop_count(path, host_num, routers_per_group):
        count = 0
        for left, right in zip(path, path[1:]):
            if left < host_num or right < host_num:
                continue
            left_group = (left - host_num) // routers_per_group
            right_group = (right - host_num) // routers_per_group
            count += left_group != right_group
        return count

    def test_pattern_builds_canonical_balanced_dragonfly(self):
        module = self.load_pattern_module()
        hosts_per_router = 2
        routers_per_group = 4
        global_links_per_router = 2
        group_num = 9
        graph = module.build_dragonfly_graph(
            hosts_per_router=hosts_per_router,
            routers_per_group=routers_per_group,
            global_links_per_router=global_links_per_router,
            group_num=group_num,
        )

        host_num = hosts_per_router * routers_per_group * group_num
        router_num = routers_per_group * group_num
        self.assertEqual(graph.get_host_num(), host_num)
        self.assertEqual(graph.get_node_num(), router_num)
        self.assertEqual(list(graph.nodes), list(range(host_num + router_num)))

        host_edges = []
        local_edges = []
        global_edges = []
        for left, right in graph.edges:
            if left < host_num or right < host_num:
                host_edges.append((left, right))
                continue
            left_group = (left - host_num) // routers_per_group
            right_group = (right - host_num) // routers_per_group
            if left_group == right_group:
                local_edges.append((left, right))
            else:
                global_edges.append((left, right))

        self.assertEqual(len(host_edges), host_num)
        self.assertEqual(
            len(local_edges),
            group_num * routers_per_group * (routers_per_group - 1) // 2,
        )
        self.assertEqual(len(global_edges), group_num * (group_num - 1) // 2)
        self.assertEqual(graph.number_of_edges(), 162)

        global_degree = Counter()
        group_pairs = set()
        for left, right in global_edges:
            global_degree[left] += 1
            global_degree[right] += 1
            left_group = (left - host_num) // routers_per_group
            right_group = (right - host_num) // routers_per_group
            group_pairs.add(tuple(sorted((left_group, right_group))))

        self.assertEqual(len(group_pairs), group_num * (group_num - 1) // 2)
        for router_id in range(host_num, host_num + router_num):
            self.assertEqual(global_degree[router_id], global_links_per_router)
            self.assertEqual(
                graph.degree[router_id],
                hosts_per_router + routers_per_group - 1 + global_links_per_router,
            )

    def test_pattern_builds_deterministic_min_paths_for_all_host_pairs(self):
        module = self.load_pattern_module()
        hosts_per_router = 2
        routers_per_group = 4
        global_links_per_router = 2
        group_num = 9
        graph = module.build_dragonfly_graph(
            hosts_per_router=hosts_per_router,
            routers_per_group=routers_per_group,
            global_links_per_router=global_links_per_router,
            group_num=group_num,
        )
        host_num = hosts_per_router * routers_per_group * group_num

        global_hop_counts = Counter()
        next_hops = defaultdict(set)
        for source in range(host_num):
            for target in range(source + 1, host_num):
                paths = module.dragonfly_minimal_paths(graph, source, target)
                self.assertEqual(len(paths), 1)
                path = paths[0]
                self.assertEqual(path[0], source)
                self.assertEqual(path[-1], target)
                self.assertEqual(len(path), len(set(path)))
                for left, right in zip(path, path[1:]):
                    self.assertTrue(graph.has_edge(left, right), msg=path)
                    next_hops[(left, target)].add(right)
                    next_hops[(right, source)].add(left)

                source_group = source // (hosts_per_router * routers_per_group)
                target_group = target // (hosts_per_router * routers_per_group)
                expected_global_hops = int(source_group != target_group)
                actual_global_hops = self.global_hop_count(
                    path,
                    host_num,
                    routers_per_group,
                )
                self.assertEqual(actual_global_hops, expected_global_hops, msg=path)
                global_hop_counts[actual_global_hops] += 1

        self.assertEqual(global_hop_counts, Counter({0: 252, 1: 2304}))
        self.assertEqual(len(next_hops), 7704)
        self.assertTrue(all(len(ports) == 1 for ports in next_hops.values()))

        regression_path = module.dragonfly_minimal_paths(graph, 2, 10)[0]
        self.assertEqual(
            self.global_hop_count(regression_path, host_num, routers_per_group),
            1,
        )

    def test_pattern_rejects_noncanonical_group_count(self):
        module = self.load_pattern_module()
        with self.assertRaisesRegex(
            ValueError,
            r"group_num == routers_per_group \* global_links_per_router \+ 1",
        ):
            module.build_dragonfly_graph(
                hosts_per_router=1,
                routers_per_group=2,
                global_links_per_router=1,
                group_num=4,
            )

    def test_pattern_rejects_invalid_sizing_values(self):
        module = self.load_pattern_module()
        valid = {
            "hosts_per_router": 1,
            "routers_per_group": 2,
            "global_links_per_router": 1,
            "group_num": 3,
        }
        for name, value in (
            ("hosts_per_router", 0),
            ("routers_per_group", 1.5),
            ("global_links_per_router", True),
            ("group_num", -1),
        ):
            with self.subTest(name=name, value=value):
                parameters = dict(valid)
                parameters[name] = value
                with self.assertRaisesRegex(ValueError, "must be a positive integer"):
                    module.build_dragonfly_graph(**parameters)

    def test_pattern_parallel_routes_match_serial_routes(self):
        module = self.load_pattern_module()
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir)
            serial_dir = temp_root / "serial"
            parallel_dir = temp_root / "parallel"
            serial_dir.mkdir()
            parallel_dir.mkdir()

            graph = module.build_dragonfly_graph(
                hosts_per_router=2,
                routers_per_group=4,
                global_links_per_router=2,
                group_num=9,
            )
            graph.output_dir = str(serial_dir) + "/"
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                graph.build_graph_config()
                graph.gen_compressed_route_table(
                    path_finding_algo=module.dragonfly_minimal_paths,
                    multiple_workers=1,
                )
                graph.write_config(include_transport=False)

            script_path = parallel_dir / "generate_topology.py"
            script_path.write_text(self.pattern_code(), encoding="utf-8")
            env = os.environ.copy()
            tools_path = str(self.repo_root() / "scratch/ns-3-ub-tools")
            old_pythonpath = env.get("PYTHONPATH")
            env["PYTHONPATH"] = (
                tools_path
                if not old_pythonpath
                else tools_path + os.pathsep + old_pythonpath
            )
            subprocess.run(
                [sys.executable, str(script_path)],
                cwd=self.repo_root(),
                env=env,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )

            self.assertEqual(
                (parallel_dir / "routing_table.csv").read_text(encoding="utf-8"),
                (serial_dir / "routing_table.csv").read_text(encoding="utf-8"),
            )
            with (parallel_dir / "routing_table.csv").open(
                encoding="utf-8",
                newline="",
            ) as route_file:
                route_rows = list(csv.DictReader(route_file))
            self.assertTrue(route_rows)
            self.assertTrue(
                all(len(row["outPorts"].split()) == 1 for row in route_rows)
            )

    def test_pattern_outputs_feed_theory_validation(self):
        module = self.load_pattern_module()
        graph = module.build_dragonfly_graph(
            hosts_per_router=1,
            routers_per_group=2,
            global_links_per_router=1,
            group_num=3,
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "dragonfly_case"
            case_dir.mkdir()
            graph.output_dir = str(case_dir) + "/"
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                graph.build_graph_config()
                graph.gen_compressed_route_table(
                    path_finding_algo=module.dragonfly_minimal_paths,
                    multiple_workers=1,
                )
                graph.write_config(include_transport=False)

            for name in ("node.csv", "topology.csv", "routing_table.csv"):
                self.assertTrue((case_dir / name).is_file(), msg=name)
            self.assertFalse((case_dir / "transport_channel.csv").exists())

            (case_dir / "network_attribute.txt").write_text("# minimal\n", encoding="utf-8")
            (case_dir / "traffic.csv").write_text(
                "taskId,sourceNode,destNode,dataSize(Byte),phaseId,dependOnPhases\n"
                "0,0,4,1024,0,-1\n",
                encoding="utf-8",
            )
            theory_script = (
                self.repo_root()
                / ".codex/skills/openusim-theory-validate/scripts/theory_validate.py"
            )
            subprocess.run(
                [
                    sys.executable,
                    str(theory_script),
                    "--case-dir",
                    str(case_dir),
                    "--mode",
                    "pre",
                    "--algo",
                    "ar_ring",
                    "--ranks",
                    "4",
                    "--bytes-per-rank",
                    "1KB",
                    "--bandwidth",
                    "400Gbps",
                    "--latency",
                    "10ns",
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            summary = json.loads(
                (case_dir / "output/theory_summary.json").read_text(encoding="utf-8")
            )
            self.assertGreater(summary["theory_completion_time_lower_bound_ns"], 0)
            self.assertEqual(summary["model"], "formula-only-allreduce")
            self.assertNotIn("bottleneck_resource", summary)


if __name__ == "__main__":
    unittest.main()
