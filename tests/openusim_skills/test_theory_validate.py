import csv
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def load_theory_module():
    repo_root = Path(__file__).resolve().parents[2]
    script_path = (
        repo_root / ".codex/skills/openusim-theory-validate/scripts/theory_validate.py"
    )
    spec = importlib.util.spec_from_file_location("openusim_theory_validate", script_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class TheoryValidateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_theory_module()

    def script_path(self):
        return (
            Path(__file__).resolve().parents[2]
            / ".codex/skills/openusim-theory-validate/scripts/theory_validate.py"
        )

    def write_csv(self, path, fieldnames, rows):
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    def write_formula_case(self, case_dir, topology_rows=None):
        case_dir.mkdir()
        (case_dir / "experiment-spec.md").write_text(
            "# Experiment Spec\n\n"
            "- `ar_ring`; `comm_domain_size: 4`; `domain_count: 2`; "
            "`data_size: 32MB/rank`\n",
            encoding="utf-8",
        )
        self.write_csv(
            case_dir / "topology.csv",
            ["nodeId1", "portId1", "nodeId2", "portId2", "bandwidth", "delay"],
            topology_rows
            or [
                {
                    "nodeId1": "0",
                    "portId1": "0",
                    "nodeId2": "1",
                    "portId2": "0",
                    "bandwidth": "400Gbps",
                    "delay": "10ns",
                },
                {
                    "nodeId1": "1",
                    "portId1": "1",
                    "nodeId2": "2",
                    "portId2": "0",
                    "bandwidth": "400Gbps",
                    "delay": "10ns",
                },
            ],
        )

    def test_cli_exposes_only_formula_inputs(self):
        result = subprocess.run(
            [sys.executable, str(self.script_path()), "--help"],
            check=True,
            capture_output=True,
            text=True,
        )
        for marker in (
            "--mode {pre,post}",
            "--algo",
            "--ranks",
            "--bytes-per-rank",
            "--bandwidth",
            "--latency",
        ):
            self.assertIn(marker, result.stdout)
        for old_marker in ("--route-mode", "multipath", "SciPy"):
            self.assertNotIn(old_marker, result.stdout)

    def test_units_convert_bytes_bits_and_time(self):
        self.assertEqual(self.module.parse_size_bytes("32MB"), 32 * 1024**2)
        self.assertEqual(self.module.parse_bandwidth_bps("400Gbps"), 400e9)
        self.assertEqual(self.module.parse_bandwidth_bps("1GB/s"), 8e9)
        self.assertEqual(self.module.parse_bandwidth_bps("400000000000"), 400e9)
        self.assertEqual(self.module.parse_time_ns("1us"), 1000.0)
        self.assertEqual(self.module.parse_time_ns("10"), 10.0)

    def test_formula_coefficients_match_algorithm_models(self):
        ring = self.module.formula_coefficients("ar_ring", 4)
        self.assertEqual(ring.latency_steps, 6)
        self.assertAlmostEqual(ring.bandwidth_factor, 1.5)

        hd = self.module.formula_coefficients("ar_rhd", 8)
        self.assertEqual(hd.effective_variant, "halving_doubling_power_of_two")
        self.assertEqual(hd.latency_steps, 6)
        self.assertAlmostEqual(hd.bandwidth_factor, 1.75)

        rhd = self.module.formula_coefficients("ar_rhd", 7)
        self.assertEqual(
            rhd.effective_variant, "recursive_halving_doubling_non_power_of_two"
        )
        self.assertEqual(rhd.latency_steps, 7)
        self.assertAlmostEqual(rhd.bandwidth_factor, 3.5)

        nhr = self.module.formula_coefficients("ar_nhr", 11)
        self.assertEqual(nhr.details["ceil_log2_rank_count"], 4)
        self.assertEqual(nhr.latency_steps, 8)
        self.assertAlmostEqual(nhr.bandwidth_factor, 20 / 11)
        self.assertEqual(
            nhr.symbolic_formula,
            "T = 2ceil(log2(N))L + 2((N-1)/N)(8S/B)",
        )

    def test_nhr_coefficients_cover_power_of_two_and_non_power_of_two_ranks(self):
        for rank_count in (2, 3, 5, 11, 16):
            with self.subTest(rank_count=rank_count):
                expected_steps = (rank_count - 1).bit_length()
                coefficients = self.module.formula_coefficients("ar_nhr", rank_count)
                self.assertEqual(
                    coefficients.details["ceil_log2_rank_count"], expected_steps
                )
                self.assertEqual(coefficients.latency_steps, 2 * expected_steps)
                self.assertAlmostEqual(
                    coefficients.bandwidth_factor,
                    2 * (rank_count - 1) / rank_count,
                )

    def test_numeric_results_include_8s_over_b(self):
        expected = {
            ("ar_ring", 4): 180.0,
            ("ar_rhd", 8): 200.0,
            ("ar_rhd", 7): 350.0,
            ("ar_nhr", 11): 225.45454545454544,
        }
        for (algorithm, ranks), expected_ns in expected.items():
            with self.subTest(algorithm=algorithm, ranks=ranks):
                inputs = self.module.FormulaInputs(
                    algorithm=algorithm,
                    rank_count=ranks,
                    bytes_per_rank=1000,
                    bandwidth_bps=100e9,
                    latency_ns=10.0,
                    sources={},
                )
                result = self.module.compute_theory(inputs)
                self.assertAlmostEqual(
                    result["theory_completion_time_lower_bound_ns"], expected_ns
                )

    def test_one_rank_is_zero_communication(self):
        for algorithm in self.module.SUPPORTED_ALGORITHMS:
            coefficients = self.module.formula_coefficients(algorithm, 1)
            self.assertEqual(coefficients.effective_variant, "single_rank_noop")
            self.assertEqual(coefficients.latency_steps, 0)
            self.assertEqual(coefficients.bandwidth_factor, 0.0)

    def test_case_mode_infers_five_inputs_without_route_or_traffic_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "case"
            self.write_formula_case(case_dir)
            subprocess.run(
                [
                    sys.executable,
                    str(self.script_path()),
                    "--case-dir",
                    str(case_dir),
                    "--mode",
                    "pre",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            summary = json.loads(
                (case_dir / "output/theory_summary.json").read_text(encoding="utf-8")
            )
            self.assertEqual(summary["model"], "formula-only-allreduce")
            self.assertEqual(summary["algorithm"], "ar_ring")
            self.assertEqual(summary["rank_count"], 4)
            self.assertEqual(summary["bytes_per_rank"], 32 * 1024**2)
            self.assertEqual(summary["bandwidth_bps"], 400e9)
            self.assertEqual(summary["latency_ns"], 10.0)
            self.assertEqual(
                summary["parameter_sources"]["rank_count"],
                "experiment-spec.md:comm_domain_size",
            )
            self.assertNotIn("domain_count", summary)
            self.assertNotIn("bottleneck_resource", summary)
            self.assertNotIn("phase_bounds", summary)
            self.assertTrue((case_dir / "output/theory_report.md").is_file())

    def test_nonuniform_topology_requires_explicit_scalar_override(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "case"
            self.write_formula_case(
                case_dir,
                [
                    {
                        "nodeId1": "0",
                        "portId1": "0",
                        "nodeId2": "1",
                        "portId2": "0",
                        "bandwidth": "400Gbps",
                        "delay": "10ns",
                    },
                    {
                        "nodeId1": "1",
                        "portId1": "1",
                        "nodeId2": "2",
                        "portId2": "0",
                        "bandwidth": "200Gbps",
                        "delay": "20ns",
                    },
                ],
            )
            failed = subprocess.run(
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
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn("multiple topology.csv bandwidth", failed.stderr)

            subprocess.run(
                [
                    sys.executable,
                    str(self.script_path()),
                    "--case-dir",
                    str(case_dir),
                    "--mode",
                    "pre",
                    "--bandwidth",
                    "300Gbps",
                    "--latency",
                    "15ns",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            summary = json.loads(
                (case_dir / "output/theory_summary.json").read_text(encoding="utf-8")
            )
            self.assertEqual(summary["bandwidth_bps"], 300e9)
            self.assertEqual(summary["latency_ns"], 15.0)
            self.assertEqual(summary["parameter_sources"]["bandwidth_bps"], "cli:--bandwidth")

    def test_direct_mode_writes_formula_artifacts(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / "output"
            subprocess.run(
                [
                    sys.executable,
                    str(self.script_path()),
                    "--mode",
                    "pre",
                    "--algo",
                    "ar_nhr",
                    "--ranks",
                    "11",
                    "--bytes-per-rank",
                    "32MB",
                    "--bandwidth",
                    "400Gbps",
                    "--latency",
                    "10ns",
                    "--output-dir",
                    str(output_dir),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            summary = json.loads(
                (output_dir / "theory_summary.json").read_text(encoding="utf-8")
            )
            self.assertEqual(summary["effective_variant"], "nonuniform_hierarchical_ring")
            self.assertEqual(summary["formula_coefficients"]["ceil_log2_rank_count"], 4)
            self.assertEqual(summary["formula_coefficients"]["latency_steps"], 8)
            self.assertAlmostEqual(
                summary["formula_coefficients"]["bandwidth_factor"], 20 / 11
            )
            self.assertEqual(
                summary["formula"],
                "T = 2ceil(log2(N))L + 2((N-1)/N)(8S/B)",
            )

    def test_post_mode_reports_attainment_without_bottleneck_attribution(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            case_dir = Path(temp_dir) / "case"
            self.write_formula_case(case_dir)
            subprocess.run(
                [
                    sys.executable,
                    str(self.script_path()),
                    "--case-dir",
                    str(case_dir),
                    "--mode",
                    "pre",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            output_dir = case_dir / "output"
            self.write_csv(
                output_dir / "task_statistics.csv",
                ["taskId", "taskStartTime(us)", "taskCompletesTime(us)"],
                [
                    {
                        "taskId": "0",
                        "taskStartTime(us)": "0",
                        "taskCompletesTime(us)": "2000",
                    },
                    {
                        "taskId": "1",
                        "taskStartTime(us)": "0",
                        "taskCompletesTime(us)": "",
                    },
                ],
            )
            subprocess.run(
                [
                    sys.executable,
                    str(self.script_path()),
                    "--case-dir",
                    str(case_dir),
                    "--mode",
                    "post",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            validation = json.loads(
                (output_dir / "validation_summary.json").read_text(encoding="utf-8")
            )
            self.assertEqual(validation["completed_task_count"], 1)
            self.assertEqual(validation["expected_task_count"], 2)
            self.assertEqual(validation["automatic_diagnosis"]["status"], "incomplete")
            self.assertNotIn("theoretical_bottleneck", validation["automatic_diagnosis"])
            report = (output_dir / "validation_report.md").read_text(encoding="utf-8")
            self.assertIn(
                "does not identify a topology, route, phase, link, or port bottleneck",
                report,
            )


if __name__ == "__main__":
    unittest.main()
