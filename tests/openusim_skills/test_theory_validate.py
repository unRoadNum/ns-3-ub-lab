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
    script_path = repo_root / ".codex/skills/openusim-theory-validate/scripts/theory_validate.py"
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

    def test_formula_terms_match_algorithm_models(self):
        bytes_per_rank = 1000
        ring = self.module.formula_terms("ar_ring", 4, bytes_per_rank)
        self.assertEqual(ring.sequential_rounds, 6)
        self.assertAlmostEqual(ring.communication_volume_bytes_per_rank, 1500.0)

        hd = self.module.formula_terms("ar_rhd", 8, bytes_per_rank)
        self.assertEqual(hd.effective_variant, "halving_doubling_power_of_two")
        self.assertEqual(hd.sequential_rounds, 6)
        self.assertAlmostEqual(hd.communication_volume_bytes_per_rank, 1750.0)

        rhd = self.module.formula_terms("ar_rhd", 7, bytes_per_rank)
        self.assertEqual(rhd.effective_variant, "recursive_halving_doubling_non_power_of_two")
        self.assertEqual(rhd.sequential_rounds, 6)
        self.assertAlmostEqual(rhd.communication_volume_bytes_per_rank, 3500.0)

        nhr = self.module.formula_terms("ar_nhr", 11, bytes_per_rank)
        self.assertEqual(nhr.details["ceil_log2_rank_count"], 4)
        self.assertEqual(nhr.sequential_rounds, 8)
        self.assertAlmostEqual(
            nhr.communication_volume_bytes_per_rank,
            (20 / 11) * bytes_per_rank,
        )
        self.assertEqual(
            nhr.symbolic_formula,
            "T = 2ceil(log2(N))alpha + 2((N-1)/N)(S/beta)",
        )

        nhr_oneshot = self.module.formula_terms("ar_nhr_oneshot", 11, bytes_per_rank)
        self.assertEqual(nhr_oneshot.effective_variant, "nhr_oneshot_binomial_tree")
        self.assertEqual(nhr_oneshot.details["ceil_log2_rank_count"], 4)
        self.assertEqual(nhr_oneshot.sequential_rounds, 8)
        self.assertEqual(nhr_oneshot.communication_volume_bytes_per_rank, 8 * bytes_per_rank)
        self.assertEqual(
            nhr_oneshot.symbolic_formula,
            "T = 2ceil(log2(N))alpha + 2ceil(log2(N))(S/beta)",
        )

        fullmesh = self.module.formula_terms("ar_fullmesh", 5, bytes_per_rank)
        self.assertEqual(fullmesh.effective_variant, "mesh_reduce_scatter_allgather")
        self.assertEqual(fullmesh.sequential_rounds, 2)
        self.assertEqual(fullmesh.communication_volume_bytes_per_rank, 1600.0)
        self.assertEqual(fullmesh.critical_path_transfer_bytes, 400.0)
        self.assertEqual(fullmesh.symbolic_formula, "T = 2alpha + 2(S/N)/beta")

    def test_nhr_terms_cover_power_of_two_and_non_power_of_two_ranks(self):
        for rank_count in (2, 3, 5, 11, 16):
            with self.subTest(rank_count=rank_count):
                expected_steps = (rank_count - 1).bit_length()
                bytes_per_rank = rank_count * 128
                terms = self.module.formula_terms("ar_nhr", rank_count, bytes_per_rank)
                self.assertEqual(terms.details["ceil_log2_rank_count"], expected_steps)
                self.assertEqual(terms.sequential_rounds, 2 * expected_steps)
                self.assertAlmostEqual(
                    terms.communication_volume_bytes_per_rank,
                    2 * (rank_count - 1) * bytes_per_rank / rank_count,
                )

    def test_formula_terms_match_generated_schedules(self):
        repo_root = Path(__file__).resolve().parents[2]
        traffic_maker = repo_root / "scratch/ns-3-ub-tools/traffic_maker"
        sys.path.insert(0, str(traffic_maker))
        try:
            from algorithms.all_reduce.nhr import build_nhr_schedule
            from algorithms.all_reduce.nhr_oneshot import build_nhr_oneshot_schedule
            from algorithms.all_reduce.recursive_hd import build_ar_rhd_schedule
            from algorithms.all_reduce.ring import build_ar_ring_schedule
        finally:
            sys.path.remove(str(traffic_maker))

        builders = {
            "ar_ring": build_ar_ring_schedule,
            "ar_nhr": build_nhr_schedule,
            "ar_nhr_oneshot": build_nhr_oneshot_schedule,
            "ar_rhd": build_ar_rhd_schedule,
        }
        for rank_count in (3, 5, 7, 8, 12):
            power_of_two = 1 << (rank_count.bit_length() - 1)
            bytes_per_rank = 128 * rank_count * power_of_two
            for algorithm, builder in builders.items():
                with self.subTest(algorithm=algorithm, rank_count=rank_count):
                    schedule = builder(rank_count, bytes_per_rank)
                    terms = self.module.formula_terms(algorithm, rank_count, bytes_per_rank)
                    phase_bytes = [
                        max(operation.tx_bytes for operation in phase.rank_ops)
                        for phase in schedule.phases
                    ]
                    self.assertEqual(terms.sequential_rounds, len(schedule.phases))
                    self.assertAlmostEqual(
                        terms.communication_volume_bytes_per_rank,
                        sum(phase_bytes),
                    )

    def test_fullmesh_terms_match_generated_traffic(self):
        repo_root = Path(__file__).resolve().parents[2]
        traffic_maker = repo_root / "scratch/ns-3-ub-tools/traffic_maker"
        sys.path.insert(0, str(traffic_maker))
        try:
            from algorithms.all_reduce.fullmesh import generate_ar_fullmesh_logic_comm_pairs
        finally:
            sys.path.remove(str(traffic_maker))

        for rank_count in (2, 3, 5, 8):
            with self.subTest(rank_count=rank_count):
                bytes_per_rank = rank_count * 128
                phases = generate_ar_fullmesh_logic_comm_pairs(rank_count, bytes_per_rank)
                terms = self.module.formula_terms("ar_fullmesh", rank_count, bytes_per_rank)
                aggregate_bytes = sum(byte_count for phase in phases for _, _, byte_count in phase)
                critical_bytes = sum(
                    max(byte_count for _, _, byte_count in phase) for phase in phases
                )

                self.assertEqual(len(phases), terms.sequential_rounds)
                self.assertEqual(aggregate_bytes, 2 * (rank_count - 1) * bytes_per_rank)
                self.assertEqual(
                    aggregate_bytes / rank_count,
                    terms.communication_volume_bytes_per_rank,
                )
                self.assertEqual(critical_bytes, terms.critical_path_transfer_bytes)

    def test_numeric_results_use_alpha_beta_units(self):
        expected = {
            ("ar_ring", 4): 180.0,
            ("ar_rhd", 8): 200.0,
            ("ar_rhd", 7): 340.0,
            ("ar_nhr", 11): 225.45454545454544,
            ("ar_nhr_oneshot", 5): 540.0,
            ("ar_fullmesh", 5): 52.0,
        }
        for (algorithm, ranks), expected_ns in expected.items():
            with self.subTest(algorithm=algorithm, ranks=ranks):
                inputs = self.module.FormulaInputs(
                    algorithm=algorithm,
                    rank_count=ranks,
                    bytes_per_rank=1000,
                    alpha_ns=10.0,
                    beta_bytes_per_second=12.5e9,
                    sources={},
                )
                result = self.module.compute_theory(inputs)
                self.assertAlmostEqual(result["theory_completion_time_lower_bound_ns"], expected_ns)
                self.assertNotIn("critical_path_transfer_bytes", result)
                self.assertNotIn("critical_path_transfer_bytes", result["formula_terms"])

    def test_one_rank_is_zero_communication(self):
        for algorithm in self.module.SUPPORTED_ALGORITHMS:
            terms = self.module.formula_terms(algorithm, 1, 1000)
            self.assertEqual(terms.effective_variant, "single_rank_noop")
            self.assertEqual(terms.sequential_rounds, 0)
            self.assertEqual(terms.communication_volume_bytes_per_rank, 0.0)
            self.assertEqual(terms.critical_path_transfer_bytes, 0.0)

    def test_case_algorithm_inference_keeps_nhr_oneshot_distinct_from_nhr(self):
        self.assertEqual(
            self.module.infer_algorithm("- algorithm: `ar_nhr_oneshot`"),
            "ar_nhr_oneshot",
        )

    def test_case_algorithm_inference_supports_fullmesh(self):
        self.assertEqual(
            self.module.infer_algorithm("- algorithm: `ar_fullmesh`"),
            "ar_fullmesh",
        )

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
            self.assertEqual(summary["schema_version"], 3)
            self.assertEqual(summary["model"], "formula-only-allreduce")
            self.assertEqual(summary["cost_model"], "alpha-beta")
            self.assertEqual(summary["algorithm"], "ar_ring")
            self.assertEqual(summary["rank_count"], 4)
            self.assertEqual(summary["bytes_per_rank"], 32 * 1024**2)
            self.assertEqual(summary["beta_bytes_per_second"], 50e9)
            self.assertEqual(summary["alpha_ns"], 10.0)
            self.assertEqual(summary["formula_terms"]["sequential_rounds"], 6)
            self.assertEqual(
                summary["formula_terms"]["communication_volume_bytes_per_rank"],
                48 * 1024**2,
            )
            self.assertNotIn("formula_coefficients", summary)
            self.assertNotIn("critical_message_size_bytes", summary)
            self.assertEqual(
                summary["parameter_sources"]["rank_count"],
                "experiment-spec.md:comm_domain_size",
            )
            self.assertNotIn("domain_count", summary)
            self.assertNotIn("bottleneck_resource", summary)
            self.assertNotIn("phase_bounds", summary)
            self.assertTrue((case_dir / "output/theory_report.md").is_file())
            report = (case_dir / "output/theory_report.md").read_text(encoding="utf-8")
            self.assertIn("Cost model: `alpha-beta`", report)
            self.assertIn("Sequential communication rounds: 6", report)
            self.assertNotIn("Sequential rounds R", report)
            self.assertIn(
                "Per-rank aggregate communication volume (Byte/rank): 50331648.000",
                report,
            )
            self.assertNotIn("critical_path_transfer_bytes", report)
            self.assertNotIn("K_alpha", report)
            self.assertNotIn("K_V", report)
            self.assertNotIn("Critical message size", report)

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
            self.assertEqual(summary["beta_bytes_per_second"], 37.5e9)
            self.assertEqual(summary["alpha_ns"], 15.0)
            self.assertEqual(
                summary["parameter_sources"]["beta_bytes_per_second"],
                "cli:--bandwidth",
            )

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
            summary = json.loads((output_dir / "theory_summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["effective_variant"], "nonuniform_hierarchical_ring")
            self.assertEqual(summary["formula_terms"]["ceil_log2_rank_count"], 4)
            self.assertEqual(summary["formula_terms"]["sequential_rounds"], 8)
            self.assertAlmostEqual(
                summary["formula_terms"]["communication_volume_bytes_per_rank"],
                (20 / 11) * 32 * 1024**2,
            )
            self.assertNotIn("formula_coefficients", summary)
            self.assertEqual(
                summary["formula"],
                "T = 2ceil(log2(N))alpha + 2((N-1)/N)(S/beta)",
            )

    def test_direct_fullmesh_uses_critical_path_without_extending_schema(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir) / "output"
            subprocess.run(
                [
                    sys.executable,
                    str(self.script_path()),
                    "--mode",
                    "pre",
                    "--algo",
                    "ar_fullmesh",
                    "--ranks",
                    "5",
                    "--bytes-per-rank",
                    "1000B",
                    "--bandwidth",
                    "100Gbps",
                    "--latency",
                    "10ns",
                    "--output-dir",
                    str(output_dir),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            summary = json.loads((output_dir / "theory_summary.json").read_text(encoding="utf-8"))
            report = (output_dir / "theory_report.md").read_text(encoding="utf-8")

            self.assertEqual(summary["schema_version"], 3)
            self.assertEqual(summary["effective_variant"], "mesh_reduce_scatter_allgather")
            self.assertEqual(summary["formula"], "T = 2alpha + 2(S/N)/beta")
            self.assertEqual(summary["formula_terms"]["sequential_rounds"], 2)
            self.assertEqual(
                summary["formula_terms"]["communication_volume_bytes_per_rank"],
                1600.0,
            )
            self.assertEqual(summary["theory_completion_time_lower_bound_ns"], 52.0)
            self.assertNotIn("critical_path_transfer_bytes", summary)
            self.assertNotIn("critical_path_transfer_bytes", report)

    def test_post_requires_schema_v3_theory_summary(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            legacy = {
                "schema_version": 2,
                "model": "formula-only-allreduce",
                "algorithm": "ar_ring",
                "effective_variant": "ring",
            }
            (output_dir / "theory_summary.json").write_text(json.dumps(legacy), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "rerun --mode pre"):
                self.module.load_theory_summary(output_dir)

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
