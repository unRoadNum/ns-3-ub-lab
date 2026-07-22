import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


def load_theory_module():
    repo_root = Path(__file__).resolve().parents[2]
    scripts_dir = repo_root / ".codex/skills/openusim-theory-validate/scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import theory_validation

    return theory_validation


class TheoryValidateTest(unittest.TestCase):
    def setUp(self):
        self.module = load_theory_module()

    def write_csv(self, path, fieldnames, rows):
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    def script_path(self):
        return (
            Path(__file__).resolve().parents[2]
            / ".codex/skills/openusim-theory-validate/scripts/theory_validate.py"
        )

    def theory_args(self, **overrides):
        values = {
            "algo": "unknown",
            "workload": "auto",
            "metric": "wire",
            "route_mode": "auto",
            "bytes_per_rank": None,
        }
        values.update(overrides)
        return self.module.TheoryConfig(**values)

    def test_cli_requires_explicit_pre_or_post_mode(self):
        help_result = subprocess.run(
            [sys.executable, str(self.script_path()), "--help"],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertIn("--mode {pre,post}", help_result.stdout)
        self.assertIn("--route-mode {auto,fixed}", help_result.stdout)
        self.assertNotIn("multipath-lp", help_result.stdout)
        self.assertNotIn("{pre,post,auto}", help_result.stdout)

        missing_result = subprocess.run(
            [sys.executable, str(self.script_path()), "--case-dir", "."],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(missing_result.returncode, 0)
        self.assertIn("the following arguments are required: --mode", missing_result.stderr)

        auto_result = subprocess.run(
            [
                sys.executable,
                str(self.script_path()),
                "--case-dir",
                ".",
                "--mode",
                "auto",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(auto_result.returncode, 0)
        self.assertIn("invalid choice: 'auto'", auto_result.stderr)

    def write_case(self, case_dir, topology_rows, route_rows, traffic_rows):
        case_dir.mkdir()
        (case_dir / "network_attribute.txt").write_text("# minimal\n", encoding="utf-8")
        self.write_csv(
            case_dir / "topology.csv",
            ["nodeId1", "portId1", "nodeId2", "portId2", "bandwidth", "delay"],
            topology_rows,
        )
        self.write_csv(
            case_dir / "routing_table.csv",
            ["nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"],
            route_rows,
        )
        self.write_csv(
            case_dir / "traffic.csv",
            [
                "taskId",
                "sourceNode",
                "destNode",
                "dataSize(Byte)",
                "delay",
                "phaseId",
                "dependOnPhases",
            ],
            traffic_rows,
        )

    def write_diagnosis_inputs(self, case_dir, task_rows, throughput_rows=None):
        case_dir.mkdir()
        (case_dir / "output").mkdir()
        (case_dir / "network_attribute.txt").write_text("# minimal\n", encoding="utf-8")
        self.write_csv(
            case_dir / "traffic.csv",
            ["taskId", "phaseId"],
            [{"taskId": str(index), "phaseId": str(index)} for index in range(len(task_rows))],
        )
        self.write_csv(
            case_dir / "output/task_statistics.csv",
            ["taskId", "phaseId", "taskStartTime(us)", "taskCompletesTime(us)"],
            task_rows,
        )
        if throughput_rows is not None:
            self.write_csv(
                case_dir / "output/throughput.csv",
                ["nodeId", "portId", "type", "throughput(Gbps)"],
                throughput_rows,
            )

    def diagnosis_theory(self):
        return {
            "theory_completion_time_lower_bound_ns": 200.0,
            "bottleneck_resource": "0:0->1:0",
            "phase_bounds": [
                {
                    "phase_id": 0,
                    "lower_bound_ns": 100.0,
                    "bottleneck_link": "0:0->1:0",
                    "bottleneck_link_capacity_bps": 100e9,
                },
                {
                    "phase_id": 1,
                    "lower_bound_ns": 100.0,
                    "bottleneck_link": "1:0->0:0",
                    "bottleneck_link_capacity_bps": 100e9,
                },
            ],
        }

    def diagnosis_validation(self, case_dir, attainment):
        return {
            "simulation_source": str(case_dir / "output/task_statistics.csv"),
            "completion_time_attainment": attainment,
        }

    def test_compressed_route_lookup_matches_range_cross_product(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            route_path = Path(temp_dir) / "routing_table.csv"
            self.write_csv(
                route_path,
                ["nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"],
                [
                    {
                        "nodeId": "12..13",
                        "dstNodeId": "4..7",
                        "dstPortId": "0",
                        "outPorts": "2",
                        "metrics": "1",
                    }
                ],
            )

            routes = self.module.parse_routes(route_path)

            for source in (12, 13):
                for dest in (4, 5, 6, 7):
                    self.assertEqual(routes.lookup(source, dest), [[2]])
            self.assertEqual(routes.lookup(11, 4), [])
            self.assertEqual(routes.lookup(12, 8), [])

    def test_exact_route_overrides_compressed_range_route(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            route_path = Path(temp_dir) / "routing_table.csv"
            self.write_csv(
                route_path,
                ["nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"],
                [
                    {
                        "nodeId": "12..13",
                        "dstNodeId": "4..7",
                        "dstPortId": "0",
                        "outPorts": "2",
                        "metrics": "1",
                    },
                    {
                        "nodeId": "12",
                        "dstNodeId": "5",
                        "dstPortId": "0",
                        "outPorts": "9",
                        "metrics": "1",
                    },
                ],
            )

            routes = self.module.parse_routes(route_path)

            self.assertEqual(routes.lookup(12, 5), [[9]])
            self.assertEqual(routes.lookup(12, 4), [[2]])
            self.assertEqual(routes.lookup(13, 5), [[2]])

    def test_theory_resolves_nonzero_destination_port(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "multi_port_destination_case"
            self.write_case(
                case_dir,
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "1",
                        "bandwidth": "100Gbps",
                        "delay": "1ns",
                    }
                ],
                [
                    {
                        "nodeId": "0",
                        "dstNodeId": "1",
                        "dstPortId": "1",
                        "outPorts": "0",
                        "metrics": "1",
                    }
                ],
                [
                    {
                        "taskId": "0",
                        "sourceNode": "0",
                        "destNode": "1",
                        "dataSize(Byte)": "1000",
                        "phaseId": "0",
                        "dependOnPhases": "-1",
                    }
                ],
            )

            theory, _ = self.module.compute_theory_from_traffic(
                self.module.load_theory_context(case_dir),
                case_dir / "traffic.csv",
                self.theory_args(),
            )

            self.assertEqual(theory["phase_bounds"][0]["candidate_path_count"], 1)
            self.assertAlmostEqual(theory["theory_completion_time_lower_bound_ns"], 80.0)

    def test_pre_mode_accepts_on_demand_case_without_transport_channel(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "ar_ring_case"
            case_dir.mkdir()
            (case_dir / "network_attribute.txt").write_text("# minimal\n", encoding="utf-8")
            self.write_csv(
                case_dir / "topology.csv",
                ["nodeId1", "portId1", "nodeId2", "portId2", "bandwidth", "delay"],
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    }
                ],
            )
            self.write_csv(
                case_dir / "routing_table.csv",
                ["nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"],
                [
                    {
                        "nodeId": "0..1",
                        "dstNodeId": "0..1",
                        "dstPortId": "0",
                        "outPorts": "0",
                        "metrics": "1",
                    }
                ],
            )
            self.write_csv(
                case_dir / "traffic.csv",
                ["taskId", "sourceNode", "destNode", "dataSize(Byte)", "phaseId", "dependOnPhases"],
                [
                    {
                        "taskId": "0",
                        "sourceNode": "0",
                        "destNode": "1",
                        "dataSize(Byte)": "1024",
                        "phaseId": "0",
                        "dependOnPhases": "-1",
                    },
                    {
                        "taskId": "1",
                        "sourceNode": "1",
                        "destNode": "0",
                        "dataSize(Byte)": "1024",
                        "phaseId": "1",
                        "dependOnPhases": "0",
                    },
                ],
            )

            self.assertFalse((case_dir / "transport_channel.csv").exists())
            subprocess.run(
                [
                    sys.executable,
                    str(self.script_path()),
                    "--case-dir",
                    str(case_dir),
                    "--mode",
                    "pre",
                    "--algo",
                    "ar_ring",
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            theory_summary_path = case_dir / "output/theory_summary.json"
            self.assertTrue(theory_summary_path.is_file())
            self.assertTrue((case_dir / "output/theory_report.md").is_file())
            summary = json.loads(theory_summary_path.read_text(encoding="utf-8"))
            self.assertTrue(summary["route_compressed_ranges_present"])
            self.assertEqual(summary["route_range_row_count"], 1)
            self.assertGreater(summary["theory_completion_time_lower_bound_ns"], 0)

    def test_pre_mode_rejects_partial_route(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "partial_route_case"
            self.write_case(
                case_dir,
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "1ns",
                    }
                ],
                [
                    {
                        "nodeId": "0",
                        "dstNodeId": "2",
                        "dstPortId": "0",
                        "outPorts": "0",
                        "metrics": "1",
                    }
                ],
                [
                    {
                        "taskId": "0",
                        "sourceNode": "0",
                        "destNode": "2",
                        "dataSize(Byte)": "1024",
                        "phaseId": "0",
                        "dependOnPhases": "-1",
                    }
                ],
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(self.script_path()),
                    "--case-dir",
                    str(case_dir),
                    "--mode",
                    "pre",
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("route resolution failed for task 0 (0->2)", result.stderr)
            self.assertIn("no route row for 1->2", result.stderr)
            self.assertFalse((case_dir / "output/theory_summary.json").exists())

    def test_direct_link_without_route_row_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "missing_direct_route_case"
            self.write_case(
                case_dir,
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "1ns",
                    }
                ],
                [],
                [
                    {
                        "taskId": "0",
                        "sourceNode": "0",
                        "destNode": "1",
                        "dataSize(Byte)": "1024",
                        "phaseId": "0",
                        "dependOnPhases": "-1",
                    }
                ],
            )

            with self.assertRaisesRegex(ValueError, "no route row for 0->1"):
                self.module.compute_theory_from_traffic(
                    self.module.load_theory_context(case_dir),
                    case_dir / "traffic.csv",
                    self.theory_args(),
                )

    def test_pre_mode_rejects_incomplete_multipath(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "incomplete_multipath_case"
            self.write_case(
                case_dir,
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "1ns",
                    },
                    {
                        "nodeId1": "0",
                        "portId1": "1",
                        "nodeId2": "2",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "1ns",
                    },
                    {
                        "nodeId1": "1",
                        "portId1": "1",
                        "nodeId2": "3",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "1ns",
                    },
                ],
                [
                    {
                        "nodeId": "0",
                        "dstNodeId": "3",
                        "dstPortId": "0",
                        "outPorts": "0 1",
                        "metrics": "1 1",
                    },
                    {
                        "nodeId": "1",
                        "dstNodeId": "3",
                        "dstPortId": "0",
                        "outPorts": "1",
                        "metrics": "1",
                    },
                ],
                [
                    {
                        "taskId": "0",
                        "sourceNode": "0",
                        "destNode": "3",
                        "dataSize(Byte)": "1024",
                        "phaseId": "0",
                        "dependOnPhases": "-1",
                    }
                ],
            )

            result = subprocess.run(
                [
                    sys.executable,
                    str(self.script_path()),
                    "--case-dir",
                    str(case_dir),
                    "--mode",
                    "pre",
                    "--route-mode",
                    "auto",
                ],
                check=False,
                capture_output=True,
                text=True,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("route resolution failed for task 0 (0->3)", result.stderr)
            self.assertIn("incomplete multipath coverage", result.stderr)
            self.assertFalse((case_dir / "output/theory_summary.json").exists())

    def test_unique_path_does_not_load_scipy(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "fixed_case"
            self.write_case(
                case_dir,
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "1ns",
                    }
                ],
                [
                    {
                        "nodeId": "0",
                        "dstNodeId": "1",
                        "dstPortId": "0",
                        "outPorts": "0",
                        "metrics": "1",
                    }
                ],
                [
                    {
                        "taskId": "0",
                        "sourceNode": "0",
                        "destNode": "1",
                        "dataSize(Byte)": "1000",
                        "phaseId": "0",
                        "dependOnPhases": "-1",
                    }
                ],
            )

            context = self.module.load_theory_context(case_dir)
            with mock.patch(
                "theory_validation.route_solver.load_scipy_optimization",
                side_effect=AssertionError("SciPy must not be loaded"),
            ):
                theory, _ = self.module.compute_theory_from_traffic(
                    context,
                    case_dir / "traffic.csv",
                    self.theory_args(),
                )

            self.assertFalse(theory["scipy_used"])
            self.assertEqual(theory["phase_bounds"][0]["route_solver"], "direct-fixed-path")

    def test_multipath_uses_linear_program_instead_of_equal_split(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "multipath_case"
            self.write_case(
                case_dir,
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    },
                    {
                        "nodeId1": "0",
                        "portId1": "1",
                        "nodeId2": "2",
                        "portId2": "0",
                        "bandwidth": "300Gbps",
                        "delay": "0ns",
                    },
                    {
                        "nodeId1": "1",
                        "portId1": "1",
                        "nodeId2": "3",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    },
                    {
                        "nodeId1": "2",
                        "portId1": "1",
                        "nodeId2": "3",
                        "portId2": "1",
                        "bandwidth": "300Gbps",
                        "delay": "0ns",
                    },
                ],
                [
                    {
                        "nodeId": "0",
                        "dstNodeId": "3",
                        "dstPortId": "0",
                        "outPorts": "0 1",
                        "metrics": "2 2",
                    },
                    {
                        "nodeId": "1",
                        "dstNodeId": "3",
                        "dstPortId": "0",
                        "outPorts": "1",
                        "metrics": "1",
                    },
                    {
                        "nodeId": "2",
                        "dstNodeId": "3",
                        "dstPortId": "0",
                        "outPorts": "1",
                        "metrics": "1",
                    },
                ],
                [
                    {
                        "taskId": "0",
                        "sourceNode": "0",
                        "destNode": "3",
                        "dataSize(Byte)": "400",
                        "phaseId": "0",
                        "dependOnPhases": "-1",
                    }
                ],
            )

            theory, resources = self.module.compute_theory_from_traffic(
                self.module.load_theory_context(case_dir),
                case_dir / "traffic.csv",
                self.theory_args(),
            )

            phase = theory["phase_bounds"][0]
            self.assertTrue(theory["scipy_used"])
            self.assertEqual(phase["route_solver"], "scipy.optimize.linprog-highs")
            self.assertEqual(phase["candidate_path_count"], 2)
            self.assertAlmostEqual(phase["lower_bound_ns"], 8.0, places=6)
            loads = sorted(row["load_bits"] for row in resources)
            self.assertEqual(loads, [800.0, 800.0, 2400.0, 2400.0])

    def test_multipath_without_scipy_fails_with_install_hint(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "multipath_case"
            self.write_case(
                case_dir,
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    },
                    {
                        "nodeId1": "0",
                        "portId1": "1",
                        "nodeId2": "2",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    },
                    {
                        "nodeId1": "1",
                        "portId1": "1",
                        "nodeId2": "3",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    },
                    {
                        "nodeId1": "2",
                        "portId1": "1",
                        "nodeId2": "3",
                        "portId2": "1",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    },
                ],
                [
                    {
                        "nodeId": "0",
                        "dstNodeId": "3",
                        "dstPortId": "0",
                        "outPorts": "0 1",
                        "metrics": "2 2",
                    },
                    {
                        "nodeId": "1",
                        "dstNodeId": "3",
                        "dstPortId": "0",
                        "outPorts": "1",
                        "metrics": "1",
                    },
                    {
                        "nodeId": "2",
                        "dstNodeId": "3",
                        "dstPortId": "0",
                        "outPorts": "1",
                        "metrics": "1",
                    },
                ],
                [
                    {
                        "taskId": "0",
                        "sourceNode": "0",
                        "destNode": "3",
                        "dataSize(Byte)": "400",
                        "phaseId": "0",
                        "dependOnPhases": "-1",
                    }
                ],
            )
            install_error = RuntimeError(
                "multipath theory calculation requires SciPy; install it with requirements-multipath.txt"
            )
            with mock.patch(
                "theory_validation.route_solver.load_scipy_optimization",
                side_effect=install_error,
            ):
                with self.assertRaisesRegex(RuntimeError, "requires SciPy"):
                    self.module.compute_theory_from_traffic(
                        self.module.load_theory_context(case_dir),
                        case_dir / "traffic.csv",
                        self.theory_args(),
                    )

    def test_shortest_path_policy_filters_higher_metric_ports(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "metric_case"
            self.write_case(
                case_dir,
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    },
                    {
                        "nodeId1": "0",
                        "portId1": "1",
                        "nodeId2": "2",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    },
                    {
                        "nodeId1": "1",
                        "portId1": "1",
                        "nodeId2": "3",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    },
                    {
                        "nodeId1": "2",
                        "portId1": "1",
                        "nodeId2": "3",
                        "portId2": "1",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    },
                ],
                [
                    {
                        "nodeId": "0",
                        "dstNodeId": "3",
                        "dstPortId": "0",
                        "outPorts": "0 1",
                        "metrics": "2 4",
                    },
                    {
                        "nodeId": "1",
                        "dstNodeId": "3",
                        "dstPortId": "0",
                        "outPorts": "1",
                        "metrics": "1",
                    },
                    {
                        "nodeId": "2",
                        "dstNodeId": "3",
                        "dstPortId": "0",
                        "outPorts": "1",
                        "metrics": "1",
                    },
                ],
                [
                    {
                        "taskId": "0",
                        "sourceNode": "0",
                        "destNode": "3",
                        "dataSize(Byte)": "400",
                        "phaseId": "0",
                        "dependOnPhases": "-1",
                    }
                ],
            )

            theory, _ = self.module.compute_theory_from_traffic(
                self.module.load_theory_context(case_dir),
                case_dir / "traffic.csv",
                self.theory_args(),
            )

            phase = theory["phase_bounds"][0]
            self.assertEqual(phase["candidate_path_count"], 1)
            self.assertEqual(phase["route_solver"], "direct-fixed-path")
            self.assertFalse(theory["scipy_used"])

    def test_intermediate_device_and_traffic_delays_contribute_to_bound(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "delay_case"
            self.write_case(
                case_dir,
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "1ns",
                    },
                    {
                        "nodeId1": "1",
                        "portId1": "1",
                        "nodeId2": "2",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "1ns",
                    },
                ],
                [
                    {
                        "nodeId": "0",
                        "dstNodeId": "2",
                        "dstPortId": "0",
                        "outPorts": "0",
                        "metrics": "2",
                    },
                    {
                        "nodeId": "1",
                        "dstNodeId": "2",
                        "dstPortId": "0",
                        "outPorts": "1",
                        "metrics": "1",
                    },
                ],
                [
                    {
                        "taskId": "0",
                        "sourceNode": "0",
                        "destNode": "2",
                        "dataSize(Byte)": "8",
                        "delay": "11ns",
                        "phaseId": "0",
                        "dependOnPhases": "-1",
                    }
                ],
            )
            self.write_csv(
                case_dir / "node.csv",
                ["nodeId", "nodeType", "portNum", "allocationDelay", "forwardDelay"],
                [
                    {
                        "nodeId": "0",
                        "nodeType": "DEVICE",
                        "portNum": "1",
                        "allocationDelay": "",
                        "forwardDelay": "",
                    },
                    {
                        "nodeId": "1",
                        "nodeType": "DEVICE",
                        "portNum": "2",
                        "allocationDelay": "3ns",
                        "forwardDelay": "2ns",
                    },
                    {
                        "nodeId": "2",
                        "nodeType": "DEVICE",
                        "portNum": "1",
                        "allocationDelay": "",
                        "forwardDelay": "",
                    },
                ],
            )

            theory, _ = self.module.compute_theory_from_traffic(
                self.module.load_theory_context(case_dir),
                case_dir / "traffic.csv",
                self.theory_args(),
            )

            phase = theory["phase_bounds"][0]
            self.assertAlmostEqual(phase["link_delay_bound_ns"], 2.0)
            self.assertAlmostEqual(phase["switch_processing_delay_bound_ns"], 5.0)
            self.assertAlmostEqual(phase["minimum_release_delay_ns"], 11.0)
            self.assertAlmostEqual(phase["lower_bound_ns"], 18.0)
            self.assertTrue(theory["input_coverage"]["hardware_configuration"]["node_csv_present"])

    def test_gap_classification_is_descriptive_not_an_execution_gate(self):
        cases = (
            (1.01, "simulation-faster-than-bound"),
            (1.0, "near-bound"),
            (0.9, "near-bound"),
            (0.8, "small-gap"),
            (0.5, "moderate-gap"),
            (0.49, "large-gap"),
            (None, "unavailable"),
        )
        for attainment, expected in cases:
            with self.subTest(attainment=attainment):
                self.assertEqual(self.module.classify_gap(attainment), expected)

    def test_automatic_diagnosis_reports_no_material_gap_without_throughput(
        self,
    ):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "case"
            self.write_diagnosis_inputs(
                case_dir,
                [
                    {
                        "taskId": "0",
                        "phaseId": "0",
                        "taskStartTime(us)": "0.0",
                        "taskCompletesTime(us)": "0.1",
                    },
                    {
                        "taskId": "1",
                        "phaseId": "1",
                        "taskStartTime(us)": "0.1",
                        "taskCompletesTime(us)": "0.2",
                    },
                ],
            )

            diagnosis = self.module.diagnose_theory_gap(
                case_dir,
                self.diagnosis_theory(),
                self.diagnosis_validation(case_dir, 0.95),
            )

            self.assertTrue(diagnosis["executed"])
            self.assertEqual(diagnosis["status"], "no-material-gap")
            self.assertEqual(diagnosis["gap_class"], "near-bound")
            self.assertTrue(
                any("throughput.csv is missing" in item for item in diagnosis["missing_evidence"])
            )

    def test_automatic_diagnosis_supports_bottleneck_capacity_pressure(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "case"
            self.write_diagnosis_inputs(
                case_dir,
                [
                    {
                        "taskId": "0",
                        "phaseId": "0",
                        "taskStartTime(us)": "0.0",
                        "taskCompletesTime(us)": "0.3",
                    },
                    {
                        "taskId": "1",
                        "phaseId": "1",
                        "taskStartTime(us)": "0.3",
                        "taskCompletesTime(us)": "0.5",
                    },
                ],
                [
                    {
                        "nodeId": "0",
                        "portId": "0",
                        "type": "Tx",
                        "throughput(Gbps)": "90",
                    }
                ],
            )

            diagnosis = self.module.diagnose_theory_gap(
                case_dir,
                self.diagnosis_theory(),
                self.diagnosis_validation(case_dir, 0.4),
            )

            self.assertEqual(diagnosis["status"], "supported")
            self.assertEqual(diagnosis["largest_gap_phase"]["phase_id"], 0)
            self.assertAlmostEqual(diagnosis["bottleneck_average_utilization"], 0.9)
            self.assertIn("supported contributor", diagnosis["findings"][0])

    def test_automatic_diagnosis_is_inconclusive_without_port_evidence(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "case"
            self.write_diagnosis_inputs(
                case_dir,
                [
                    {
                        "taskId": "0",
                        "phaseId": "0",
                        "taskStartTime(us)": "0.0",
                        "taskCompletesTime(us)": "0.3",
                    },
                    {
                        "taskId": "1",
                        "phaseId": "1",
                        "taskStartTime(us)": "0.3",
                        "taskCompletesTime(us)": "0.5",
                    },
                ],
            )

            diagnosis = self.module.diagnose_theory_gap(
                case_dir,
                self.diagnosis_theory(),
                self.diagnosis_validation(case_dir, 0.7),
            )

            self.assertEqual(diagnosis["status"], "inconclusive")
            self.assertEqual(diagnosis["gap_class"], "moderate-gap")
            self.assertIsNone(diagnosis["bottleneck_average_utilization"])

    def test_automatic_diagnosis_marks_anomalous_and_incomplete_results(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            anomalous_case = root / "anomalous"
            complete_rows = [
                {
                    "taskId": "0",
                    "phaseId": "0",
                    "taskStartTime(us)": "0.0",
                    "taskCompletesTime(us)": "0.1",
                },
                {
                    "taskId": "1",
                    "phaseId": "1",
                    "taskStartTime(us)": "0.1",
                    "taskCompletesTime(us)": "0.2",
                },
            ]
            self.write_diagnosis_inputs(anomalous_case, complete_rows)
            anomalous = self.module.diagnose_theory_gap(
                anomalous_case,
                self.diagnosis_theory(),
                self.diagnosis_validation(anomalous_case, 1.1),
            )
            self.assertEqual(anomalous["status"], "anomalous")

            incomplete_case = root / "incomplete"
            incomplete_rows = [dict(complete_rows[0]), dict(complete_rows[1])]
            incomplete_rows[1]["taskCompletesTime(us)"] = ""
            self.write_diagnosis_inputs(incomplete_case, incomplete_rows)
            incomplete = self.module.diagnose_theory_gap(
                incomplete_case,
                self.diagnosis_theory(),
                self.diagnosis_validation(incomplete_case, 0.4),
            )
            self.assertEqual(incomplete["status"], "incomplete")
            self.assertEqual(
                incomplete["task_completion"],
                {"expected": 2, "completed": 1},
            )

    def test_post_mode_writes_deterministic_diagnosis_without_duplicate_report_section(
        self,
    ):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "post-case"
            self.write_case(
                case_dir,
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "0",
                        "bandwidth": "100Gbps",
                        "delay": "0ns",
                    }
                ],
                [
                    {
                        "nodeId": "0..1",
                        "dstNodeId": "0..1",
                        "dstPortId": "0",
                        "outPorts": "0",
                        "metrics": "1",
                    }
                ],
                [
                    {
                        "taskId": "0",
                        "sourceNode": "0",
                        "destNode": "1",
                        "dataSize(Byte)": "1024",
                        "phaseId": "0",
                        "dependOnPhases": "-1",
                    },
                    {
                        "taskId": "1",
                        "sourceNode": "1",
                        "destNode": "0",
                        "dataSize(Byte)": "1024",
                        "phaseId": "1",
                        "dependOnPhases": "0",
                    },
                ],
            )
            output_dir = case_dir / "output"
            output_dir.mkdir()
            theory = {
                **self.diagnosis_theory(),
                "bytes_per_rank": 1024,
                "total_wire_bytes": 2048,
                "rank_count": 2,
                "preferred_metric": "per-rank",
                "theory_per_rank_bandwidth_upper_bound_Gbps": 40.96,
                "theory_aggregate_payload_bandwidth_upper_bound_Gbps": 81.92,
                "theory_wire_bandwidth_upper_bound_Gbps": 81.92,
            }
            (output_dir / "theory_summary.json").write_text(json.dumps(theory), encoding="utf-8")
            self.write_csv(
                output_dir / "task_statistics.csv",
                ["taskId", "phaseId", "taskStartTime(us)", "taskCompletesTime(us)"],
                [
                    {
                        "taskId": "0",
                        "phaseId": "0",
                        "taskStartTime(us)": "0.0",
                        "taskCompletesTime(us)": "0.3",
                    },
                    {
                        "taskId": "1",
                        "phaseId": "1",
                        "taskStartTime(us)": "0.3",
                        "taskCompletesTime(us)": "0.5",
                    },
                ],
            )
            self.write_csv(
                output_dir / "throughput.csv",
                ["nodeId", "portId", "type", "throughput(Gbps)"],
                [
                    {
                        "nodeId": "0",
                        "portId": "0",
                        "type": "Tx",
                        "throughput(Gbps)": "90",
                    }
                ],
            )

            command = [
                sys.executable,
                str(self.script_path()),
                "--case-dir",
                str(case_dir),
                "--mode",
                "post",
            ]
            subprocess.run(command, check=True, capture_output=True, text=True)
            subprocess.run(command, check=True, capture_output=True, text=True)

            validation = json.loads(
                (output_dir / "validation_summary.json").read_text(encoding="utf-8")
            )
            self.assertTrue(validation["automatic_diagnosis"]["executed"])
            self.assertEqual(
                validation["automatic_diagnosis"]["status"],
                "supported",
            )
            report = (output_dir / "validation_report.md").read_text(encoding="utf-8")
            self.assertEqual(report.count("## Automatic Diagnosis"), 1)
            self.assertIn("### Findings", report)
            self.assertIn("### Missing Evidence", report)
            with (output_dir / "validation_summary.csv").open(
                "r", encoding="utf-8", newline=""
            ) as file:
                self.assertEqual(len(list(csv.reader(file))), 3)


if __name__ == "__main__":
    unittest.main()
