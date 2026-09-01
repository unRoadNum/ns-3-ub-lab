import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock


def load_ranker_module():
    repo_root = Path(__file__).resolve().parents[2]
    script_path = (
        repo_root
        / ".codex/skills/openusim-theory-validate/scripts/ten_theory_bound_ranker.py"
    )
    spec = importlib.util.spec_from_file_location("openusim_ten_theory_bound_ranker", script_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load {script_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class TenTheoryBoundRankerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_ranker_module()

    def test_parser_uses_time_step_and_current_artifact_defaults(self):
        with mock.patch.object(
            sys,
            "argv",
            [
                "ten_theory_bound_ranker.py",
                "--case-dir",
                "case",
                "--time-step-ns",
                "10ns",
                "--mtu-bytes",
                "4096",
                "--endpoint-injection-seed",
                "2",
            ],
        ):
            args = self.module.parse_args()

        self.assertEqual(args.time_step_ns, 10.0)
        self.assertEqual(args.mtu_bytes, 4096)
        self.assertEqual(args.endpoint_injection_seed, 2)
        self.assertEqual(args.mode, "phase-dag")

    def test_parser_rejects_removed_time_quantum_interface(self):
        with mock.patch.object(
            sys,
            "argv",
            ["ten_theory_bound_ranker.py", "--time-quantum", "1"],
        ):
            with self.assertRaises(SystemExit):
                self.module.parse_args()

    def test_input_quantity_and_rank_domain_parsers(self):
        self.assertEqual(self.module.parse_size_bytes("1MB"), 1024 * 1024)
        self.assertEqual(self.module.parse_time_ns("0.5ns"), 0.5)
        self.assertEqual(
            self.module.parse_rank_nodes("0,1;2,3"),
            [[0, 1], [2, 3]],
        )

    def test_hash_key_is_deterministic_for_a_route(self):
        module = self.module
        route_key = module.RouteKey(
            source_node=0,
            destination_node=1,
            source_endpoint_port=0,
            destination_endpoint_port=0,
            endpoint_port_encoded_in_ip=False,
            priority=7,
            use_shortest_paths=True,
            use_packet_spray=False,
            hash_includes_transport_ports=False,
        )
        encoded = module.serialize_hash_key(
            module.node_id_to_ip(0),
            module.node_id_to_ip(1),
            0,
            0,
            7,
            module.node_id_to_ip(16),
        )

        self.assertEqual(module.flow_hash64(route_key, 16), module.ns3_hash64(encoded))
        self.assertEqual(module.flow_hash64(route_key, 16), module.flow_hash64(route_key, 16))

    def test_current_model_and_artifact_contract(self):
        self.assertEqual(self.module.MODEL_NAME, "ten_theory_bound_ranker")
        self.assertEqual(self.module.SWITCH_QUEUE_MODEL, "coarse_aggregate")
        self.assertEqual(self.module.DEFAULT_TIME_STEP_NS, 1.0)


if __name__ == "__main__":
    unittest.main()
