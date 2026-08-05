import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class DomainExperimentMatrixTest(unittest.TestCase):
    def repo_root(self):
        return Path(__file__).resolve().parents[2]

    def script_path(self):
        return (
            self.repo_root()
            / ".codex/skills/openusim-plan-experiment/scripts/domain_experiment_matrix.py"
        )

    def write_csv(self, path, fieldnames, rows):
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    def write_base_case(self, case_dir, include_transport=False):
        case_dir.mkdir()
        (case_dir / "network_attribute.txt").write_text(
            'default ns3::UbRoutingProcess::RoutingAlgorithm "HASH"\n',
            encoding="utf-8",
        )
        self.write_csv(
            case_dir / "node.csv",
            ["nodeId", "nodeType", "forwardDelay", "allocationDelay"],
            [
                {
                    "nodeId": host,
                    "nodeType": "HOST",
                    "forwardDelay": "1ns",
                    "allocationDelay": "0ns",
                }
                for host in range(4)
            ],
        )
        self.write_csv(
            case_dir / "topology.csv",
            ["nodeId1", "portId1", "nodeId2", "portId2", "bandwidth", "delay"],
            [
                {
                    "nodeId1": host,
                    "portId1": 0,
                    "nodeId2": 4,
                    "portId2": host,
                    "bandwidth": "100Gbps",
                    "delay": "1ns",
                }
                for host in range(4)
            ],
        )
        self.write_csv(
            case_dir / "routing_table.csv",
            ["nodeId", "dstNodeId", "dstPortId", "outPorts", "metrics"],
            [
                {
                    "nodeId": host,
                    "dstNodeId": "0..3",
                    "dstPortId": 0,
                    "outPorts": 0,
                    "metrics": 1,
                }
                for host in range(4)
            ],
        )
        if include_transport:
            (case_dir / "transport_channel.csv").write_text(
                "srcNodeId,dstNodeId\n", encoding="utf-8"
            )

    def run_builder(self, base_case, package_dir, *extra_args, check=True):
        return subprocess.run(
            [
                sys.executable,
                str(self.script_path()),
                "--base-case",
                str(base_case),
                "--package-dir",
                str(package_dir),
                "--host-count",
                "4",
                "--comm-domain-sizes",
                "2",
                "4",
                "--rank-mapping",
                "linear",
                "--algo",
                "ar_ring",
                "--data-size",
                "1KB",
                *extra_args,
            ],
            check=check,
            capture_output=True,
            text=True,
        )

    def read_csv(self, path):
        with path.open("r", encoding="utf-8", newline="") as file:
            return list(csv.DictReader(file))

    def read_json(self, path):
        return json.loads(path.read_text(encoding="utf-8"))

    def assert_traffic_matches_layout(self, case_dir):
        layout = self.read_json(case_dir / "domain_layout.json")
        domain_by_host = {
            host: domain_index
            for domain_index, domain in enumerate(layout["domains"])
            for host in domain
        }
        self.assertEqual(sorted(domain_by_host), list(range(layout["host_count"])))

        traffic = self.read_csv(case_dir / "traffic.csv")
        self.assertTrue(traffic)
        self.assertEqual(
            {int(row["sourceNodeId"]) for row in traffic},
            set(range(layout["host_count"])),
        )
        for row in traffic:
            source = int(row["sourceNodeId"])
            destination = int(row["destNodeId"])
            self.assertEqual(domain_by_host[source], domain_by_host[destination])

        for domain in layout["domains"]:
            phases = [int(row["phaseId"]) for row in traffic if int(row["sourceNodeId"]) in domain]
            first_phase = min(phases)
            first_rows = [
                row
                for row in traffic
                if int(row["sourceNodeId"]) in domain and int(row["phaseId"]) == first_phase
            ]
            self.assertTrue(first_rows)
            self.assertTrue(all(row["dependOnPhases"] == "" for row in first_rows))

    def test_absolute_sweep_writes_one_complete_case_per_size(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base_case = root / "base-case"
            package_dir = root / "domain-sweep"
            self.write_base_case(base_case)
            original = {
                name: (base_case / name).read_bytes()
                for name in (
                    "network_attribute.txt",
                    "node.csv",
                    "topology.csv",
                    "routing_table.csv",
                )
            }

            self.run_builder(base_case, package_dir)

            for name in (
                "experiment-plan.md",
                "matrix.yaml",
                "command-manifest.yaml",
                "run-ledger.md",
            ):
                self.assertTrue((package_dir / name).is_file(), msg=name)

            matrix = self.read_json(package_dir / "matrix.yaml")
            self.assertEqual(matrix["comparison_mode"], "absolute-sweep")
            self.assertIsNone(matrix["baseline_size"])
            self.assertEqual(len(matrix["cases"]), 2)
            self.assertEqual(
                [row["case_id"] for row in matrix["cases"]],
                ["cd-002-linear", "cd-004-linear"],
            )
            self.assertEqual(
                [row["display_name"] for row in matrix["cases"]],
                [
                    "base-case | communication domain 2 | ar_ring | linear mapping",
                    "base-case | communication domain 4 | ar_ring | linear mapping",
                ],
            )
            self.assertEqual(
                {row["topology_summary"] for row in matrix["cases"]},
                {"fixed topology from base-case (4 hosts)"},
            )
            self.assertEqual({row["role"] for row in matrix["cases"]}, {"sweep"})
            self.assertFalse((package_dir / "execution-selection.yaml").exists())

            plan_text = (package_dir / "experiment-plan.md").read_text(encoding="utf-8")
            self.assertIn("pre_run_theory: `pending-user-decision`", plan_text)
            self.assertIn("simulation execution requires a later explicit selection", plan_text)

            ledger_text = (package_dir / "run-ledger.md").read_text(encoding="utf-8")
            self.assertIn("## Preparation Status", ledger_text)
            self.assertIn("## Theory Status", ledger_text)
            self.assertIn("| cd-002-linear | ready |", ledger_text)
            self.assertIn(
                "| cd-004-linear | pending-user-decision |", ledger_text
            )

            expected_layouts = {
                "cd-002-linear": [[0, 1], [2, 3]],
                "cd-004-linear": [[0, 1, 2, 3]],
            }
            for case_id, expected_domains in expected_layouts.items():
                case_dir = package_dir / "cases" / case_id
                self.assertTrue((case_dir / "experiment-spec.md").is_file())
                layout = self.read_json(case_dir / "domain_layout.json")
                self.assertEqual(layout["domains"], expected_domains)
                self.assert_traffic_matches_layout(case_dir)
                for name, content in original.items():
                    self.assertEqual((case_dir / name).read_bytes(), content)

            manifest = self.read_json(package_dir / "command-manifest.yaml")
            self.assertEqual(len(manifest["commands"]), 2)
            self.assertTrue(all(row["phase"] == "run" for row in manifest["commands"]))
            self.assertFalse((base_case / "traffic.csv").exists())

            script_text = self.script_path().read_text(encoding="utf-8")
            for marker in ("theory_validation", "scipy", "potentialSpeedup"):
                self.assertNotIn(marker, script_text)

    def test_user_selected_baseline_sets_control_and_treatment_roles(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base_case = root / "base-case"
            package_dir = root / "domain-sweep"
            self.write_base_case(base_case)

            self.run_builder(base_case, package_dir, "--baseline-size", "4")

            matrix = self.read_json(package_dir / "matrix.yaml")
            self.assertEqual(matrix["comparison_mode"], "baseline")
            self.assertEqual(matrix["baseline_size"], 4)
            roles = {row["case_id"]: row["role"] for row in matrix["cases"]}
            self.assertEqual(roles["cd-002-linear"], "treatment")
            self.assertEqual(roles["cd-004-linear"], "control")

    def test_nhr_oneshot_is_a_supported_matrix_algorithm(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base_case = root / "base-case"
            package_dir = root / "domain-sweep"
            self.write_base_case(base_case)

            self.run_builder(base_case, package_dir, "--algo", "ar_nhr_oneshot")

            matrix = self.read_json(package_dir / "matrix.yaml")
            self.assertTrue(
                all(
                    row["fixed_controls"]["algo"] == "ar_nhr_oneshot"
                    for row in matrix["cases"]
                )
            )
            spec_text = (package_dir / "cases/cd-004-linear/experiment-spec.md").read_text(
                encoding="utf-8"
            )
            self.assertIn("algorithm: `ar_nhr_oneshot`", spec_text)

    def test_fullmesh_is_a_supported_matrix_algorithm(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base_case = root / "base-case"
            package_dir = root / "domain-sweep"
            self.write_base_case(base_case)

            self.run_builder(base_case, package_dir, "--algo", "ar_fullmesh")

            matrix = self.read_json(package_dir / "matrix.yaml")
            self.assertTrue(
                all(row["fixed_controls"]["algo"] == "ar_fullmesh" for row in matrix["cases"])
            )
            spec_text = (package_dir / "cases/cd-004-linear/experiment-spec.md").read_text(
                encoding="utf-8"
            )
            self.assertIn("algorithm: `ar_fullmesh`", spec_text)
            case_dir = package_dir / "cases/cd-004-linear"
            self.assert_traffic_matches_layout(case_dir)
            traffic = self.read_csv(case_dir / "traffic.csv")
            self.assertEqual(len(traffic), 24)
            self.assertEqual({int(row["phaseId"]) for row in traffic}, {0, 1})
            self.assertTrue(all(row["opType"] == "URMA_WRITE" for row in traffic))
            self.assertTrue(all(row["priority"] == "7" for row in traffic))
            self.assertTrue(all(int(row["dataSize(Byte)"]) == 256 for row in traffic))
            self.assertTrue(
                all(
                    row["dependOnPhases"] == ("" if int(row["phaseId"]) == 0 else "0")
                    for row in traffic
                )
            )

    def test_round_robin_layout_is_complete(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base_case = root / "base-case"
            package_dir = root / "domain-sweep"
            self.write_base_case(base_case)

            self.run_builder(base_case, package_dir, "--rank-mapping", "round-robin")

            layout = self.read_json(package_dir / "cases/cd-002-round-robin/domain_layout.json")
            self.assertEqual(layout["domains"], [[0, 2], [1, 3]])
            self.assert_traffic_matches_layout(package_dir / "cases/cd-002-round-robin")

    def test_rejects_non_divisible_size_without_partial_package(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base_case = root / "base-case"
            package_dir = root / "domain-sweep"
            self.write_base_case(base_case)

            result = self.run_builder(
                base_case,
                package_dir,
                "--comm-domain-sizes",
                "2",
                "3",
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("not divisible", result.stderr)
            self.assertFalse(package_dir.exists())

    def test_rejects_baseline_outside_sweep(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base_case = root / "base-case"
            package_dir = root / "domain-sweep"
            self.write_base_case(base_case)

            result = self.run_builder(
                base_case,
                package_dir,
                "--baseline-size",
                "3",
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("baseline-size must be one of", result.stderr)
            self.assertFalse(package_dir.exists())

    def test_refuses_to_overwrite_existing_package(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base_case = root / "base-case"
            package_dir = root / "domain-sweep"
            self.write_base_case(base_case)
            package_dir.mkdir()
            marker = package_dir / "keep.txt"
            marker.write_text("keep\n", encoding="utf-8")

            result = self.run_builder(base_case, package_dir, check=False)

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("already exists", result.stderr)
            self.assertEqual(marker.read_text(encoding="utf-8"), "keep\n")

    def test_precomputed_mode_requires_and_copies_transport_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            base_case = root / "base-case"
            package_dir = root / "domain-sweep"
            self.write_base_case(base_case, include_transport=True)

            self.run_builder(
                base_case,
                package_dir,
                "--transport-channel-mode",
                "precomputed",
            )

            for case_dir in (package_dir / "cases").iterdir():
                self.assertEqual(
                    (case_dir / "transport_channel.csv").read_bytes(),
                    (base_case / "transport_channel.csv").read_bytes(),
                )


if __name__ == "__main__":
    unittest.main()
