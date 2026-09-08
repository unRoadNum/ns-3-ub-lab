import importlib.util
import sys
import unittest
from types import SimpleNamespace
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
        self.assertEqual(self.module.ACK_PACKET_BYTES, 26)
        self.assertEqual(self.module.MODEL_VERSION, 3)

    def make_evaluator(self, payload=100, time_step=1, max_layers=10000, ranks=2):
        m = self.module
        nodes = {i: m.NodeModel(i, "DEVICE", 1, 0) for i in range(ranks)}
        links = [] if ranks == 1 else [
            m.PhysicalLink("a", 0, 0, 1, 0, 50e9, 10, 1),
            m.PhysicalLink("b", 1, 0, 0, 0, 50e9, 10, 1),
        ]
        topology = m.TopologyModel(
            nodes, {link.link_id: link for link in links},
            {i: [link for link in links if link.src_node == i] for i in nodes},
            {(link.src_node, link.src_port): link for link in links},
        )
        return m.PackedStreamEvaluator(
            m.build_collective_plan("ar_fullmesh", ranks, payload), topology,
            m.RoutePolicy(topology, []), [list(range(ranks))], time_step,
            max_layers=max_layers,
        )

    def test_ack_delays_each_phase_and_parallel_actions_use_maximum(self):
        evaluator = self.make_evaluator()
        result = evaluator.evaluate()
        # Each phase: 50B / 50B/ns + 10ns data + 26B / 50B/ns + 10ns ACK.
        self.assertEqual(result["total_time_ns"], 44)
        self.assertEqual(sorted(p.start_layer for p in evaluator.phase_runtimes.values()), [0, 22])
        self.assertTrue(result["validation"]["bytes_conserved"])
        self.assertTrue(result["validation"]["phase_state_valid"])

    def test_data_and_ack_are_rounded_together(self):
        result = self.make_evaluator(time_step=10).evaluate()
        self.assertEqual(result["total_time_ns"], 60)

    def test_multiple_fragments_add_only_one_completion_ack(self):
        result = self.make_evaluator(payload=20000).evaluate()
        self.assertEqual(result["total_time_ns"], 442)
        self.assertEqual(result["fragment_count_completed"], 12)

    def test_local_collective_has_no_ack_delay(self):
        evaluator = self.make_evaluator(ranks=1)
        self.assertEqual(evaluator._ack_return_delay_ns(()), 0)
        self.assertEqual(evaluator.evaluate()["total_time_ns"], 0)

    def test_ack_completion_beyond_max_layers_is_incomplete(self):
        result = self.make_evaluator(max_layers=43).evaluate()
        self.assertEqual(result["status"], "incomplete")
        self.assertIsNone(result["total_time_ns"])
        self.assertIn("max_layers=43", result["warnings"][0])

    def test_return_path_uses_bound_ports_and_reverse_bandwidth(self):
        m = self.module
        evaluator = self.make_evaluator()
        forward = (m.PhysicalLink("forward", 0, 3, 1, 7, 50e9, 10, 1),)
        reverse = (
            m.PhysicalLink("reverse1", 1, 7, 2, 0, 25e9, 20, 1),
            m.PhysicalLink("reverse2", 2, 1, 0, 3, 50e9, 30, 1),
        )
        evaluator.topology.nodes[2] = m.NodeModel(2, "SWITCH", 2, 200)
        # Endpoint forwarding delay must not be charged.
        evaluator.topology.nodes[0] = m.NodeModel(0, "DEVICE", 4, 900)
        evaluator.route_policy = SimpleNamespace(resolve=mock.Mock(return_value=(reverse, "hash")))
        self.assertAlmostEqual(evaluator._ack_return_delay_ns(forward), 251.56)
        evaluator.route_policy.resolve.assert_called_once_with(
            1, 0, source_port=7, destination_port=3,
        )

    def test_missing_ack_route_is_not_zero_latency(self):
        evaluator = self.make_evaluator()
        evaluator.route_policy = SimpleNamespace(resolve=mock.Mock(return_value=((), "missing")))
        with self.assertRaisesRegex(ValueError, "missing return path"):
            evaluator._ack_return_delay_ns((evaluator.topology.links["a"],))

    def test_group_rejects_legacy_completion_model(self):
        with self.assertRaisesRegex(ValueError, "mixed completion models"):
            self.module.write_group_ranking(None, None, [{"summary": {"model_version": 1}}])


if __name__ == "__main__":
    unittest.main()
