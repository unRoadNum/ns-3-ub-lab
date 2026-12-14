import contextlib
import io
import json
import subprocess
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_structured_topo_case


class RunStructuredCaseTest(unittest.TestCase):
    def make_case(self, root, target, route_generation="mixed", binary=True):
        case = root / "case"
        case.mkdir()
        (case / "structured_topology.txt").write_text(
            "NS3_UB_STRUCTURED 5\nNODES 0\nLINKS 0\nTABLE 0\nEND\n",
            encoding="utf-8",
        )
        (case / "structured_summary.json").write_text(
            json.dumps({
                "routeGeneration": route_generation,
                "routingArtifact": target,
            }),
            encoding="utf-8",
        )
        if binary:
            (case / "compressed_routing.bin").write_bytes(b"binary")
        return case

    def run_main(self, arguments):
        completed = type("Completed", (), {"returncode": 0})()
        with patch.object(run_structured_topo_case.subprocess, "run",
                          return_value=completed) as run:
            status = run_structured_topo_case.main(arguments)
        return status, run.call_args

    def test_auto_rule_skips_stale_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            case = self.make_case(Path(directory), "rule", binary=True)
            status, call = self.run_main(["--case-path", str(case)])
            self.assertEqual(status, 0)
            command = " ".join(call.args[0])
            self.assertIn("--route-runtime-mode=structured-rule-compute", command)
            self.assertNotIn("--compressed-routing-file", command)

    def test_auto_rule_accepts_table_only_fallback_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            case = self.make_case(Path(directory), "rule", binary=False)
            (case / "structured_topology.txt").write_text(
                "NS3_UB_STRUCTURED 5\nNODES 2\n"
                "0 DEVICE 1 1ns 0ns 0\n1 DEVICE 1 1ns 0ns 0\n"
                "LINKS 1\n0 0 0 1 0 400Gbps 10ns\n"
                "TABLE 2\n0 1 0 1 0 0\n1 0 0 1 0 0\n"
                "PORT_GROUPS 0\nRULES 0\nRULE_RANGES 0\n"
                "TOPOLOGY_RULES 0\nEND\n",
                encoding="utf-8",
            )
            status, call = self.run_main(["--case-path", str(case)])
            self.assertEqual(status, 0)
            command = " ".join(call.args[0])
            self.assertIn("--route-runtime-mode=structured-rule-compute", command)
            self.assertNotIn("--compressed-routing-file", command)

    def test_table_only_fallback_runs_through_cpp_case_runner(self):
        repo_root = Path(__file__).resolve().parents[1]
        launcher = repo_root / "ns3"
        if not launcher.is_file():
            self.skipTest("ns-3 launcher is required for the C++ integration regression")

        sys.path.insert(0, str(repo_root / "scratch" / "ns-3-ub-tools"))
        from net_sim_builder import NetworkSimulationGraph
        from structured_case import prepare_structured_case

        with tempfile.TemporaryDirectory() as directory:
            case = Path(directory)
            sample = repo_root / "scratch" / "2nodes_single-tp"
            for filename in ("network_attribute.txt", "traffic.csv", "transport_channel.csv"):
                shutil.copy2(sample / filename, case / filename)
            graph = NetworkSimulationGraph()
            graph.add_netisim_host(0)
            graph.add_netisim_host(1)
            graph.add_netisim_edge(0, 1)
            graph.build_graph_config()
            prepared = prepare_structured_case(
                graph,
                case,
                route_generation="mixed",
                use_cache=False,
            )

            completed = subprocess.run(
                [
                    "python3.12",
                    str(launcher),
                    "run",
                    "--no-build",
                    "scratch/ub-quick-example "
                    f"--case-path={case} "
                    f"--structured-topology-file={prepared.topology_path} "
                    "--route-runtime-mode=structured-rule-compute",
                ],
                cwd=repo_root,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )

            self.assertEqual(
                completed.returncode,
                0,
                msg=f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}",
            )
            self.assertIn("Simulation finished.", completed.stdout)
            self.assertIn("Stats: Processed 4 tasks.", completed.stdout)

    def test_auto_both_uses_compressed_table(self):
        with tempfile.TemporaryDirectory() as directory:
            case = self.make_case(Path(directory), "both", binary=True)
            status, call = self.run_main(["--case-path", str(case)])
            self.assertEqual(status, 0)
            command = " ".join(call.args[0])
            self.assertIn("--route-runtime-mode=compressed-table-lookup", command)
            self.assertIn("--compressed-routing-file", command)

    def test_explicit_table_requires_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            case = self.make_case(Path(directory), "table", binary=False)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                status = run_structured_topo_case.main([
                    "--case-path", str(case),
                    "--route-runtime-mode", "compressed-table-lookup",
                ])
            self.assertEqual(status, 2)
            self.assertIn("requires compressed_routing.bin", stderr.getvalue())

    def test_explicit_compressed_rejects_rule_target_with_stale_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            case = self.make_case(Path(directory), "rule", binary=True)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                status = run_structured_topo_case.main([
                    "--case-path", str(case),
                    "--route-runtime-mode", "compressed-table-lookup",
                ])
            self.assertEqual(status, 2)
            self.assertIn("requires a table/both target", stderr.getvalue())

    def test_explicit_rule_rejects_table_case(self):
        with tempfile.TemporaryDirectory() as directory:
            case = self.make_case(Path(directory), "table", binary=True)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                status = run_structured_topo_case.main([
                    "--case-path", str(case),
                    "--route-runtime-mode", "structured-rule-compute",
                ])
            self.assertEqual(status, 2)
            self.assertIn("requires a rule-capable case", stderr.getvalue())

    def test_full_generation_rejects_rule_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            case = self.make_case(
                Path(directory), "table", route_generation="full", binary=True
            )
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                status = run_structured_topo_case.main([
                    "--case-path", str(case),
                    "--route-runtime-mode", "structured-rule-compute",
                ])
            self.assertEqual(status, 2)
            self.assertIn("route-generation=structured", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
