import importlib.util
import sys
import unittest
from pathlib import Path


def load_ten_phase_model_module():
    repo_root = Path(__file__).resolve().parents[2]
    script_path = (
        repo_root
        / ".codex/skills/openusim-theory-validate/scripts/ten_phase_model.py"
    )
    spec = importlib.util.spec_from_file_location("openusim_ten_phase_model", script_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class TenPhaseModelRankingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_ten_phase_model_module()

    def test_algorithm_source_manifest_separates_ring_dependencies(self):
        root = self.module.repo_root_from_script()
        manifest = self.module.source_file_manifest("ar_ring", root)

        self.assertEqual(
            manifest["implementation"],
            ["scratch/ns-3-ub-tools/traffic_maker/algorithms/all_reduce/ring.py"],
        )
        self.assertEqual(
            manifest["dependencies"],
            ["scratch/ns-3-ub-tools/traffic_maker/algorithms/all_reduce/nhr.py"],
        )
        self.assertEqual(
            manifest["common_runtime"],
            [
                "scratch/ns-3-ub-tools/traffic_maker/algorithms/algos.py",
                "scratch/ns-3-ub-tools/traffic_maker/algorithms/schedule.py",
            ],
        )

    def test_competition_ranking_preserves_equal_times(self):
        results = [
            {"algorithm": "ar_ring", "status": "completed", "total_time_ns": 256.0},
            {"algorithm": "ar_rhd", "status": "completed", "total_time_ns": 128.0},
            {"algorithm": "ar_fullmesh", "status": "completed", "total_time_ns": 64.0},
            {"algorithm": "ar_nhr", "status": "completed", "total_time_ns": 128.0},
            {"algorithm": "ar_nhr_oneshot", "status": "failed", "total_time_ns": None},
        ]

        successful, ranks = self.module.rank_completed_results(results)

        self.assertEqual(
            [result["algorithm"] for result in successful],
            ["ar_fullmesh", "ar_nhr", "ar_rhd", "ar_ring"],
        )
        self.assertEqual(
            ranks,
            {
                "ar_fullmesh": 1,
                "ar_nhr": 2,
                "ar_rhd": 2,
                "ar_ring": 4,
            },
        )
        self.assertNotIn("ar_nhr_oneshot", ranks)

    def test_contributor_state_bitmask_preserves_phase_union(self):
        module = self.module
        chunk = module.Chunk("test:b0", 1)
        phase_one = module.PhasePlan(
            "p0",
            "Reduce",
            (),
            (module.TransferAction("a0", "p0", 0, 1, ("test:b0",), 1, "REDUCE"),),
            0,
        )
        phase_two = module.PhasePlan(
            "p1",
            "AllGather",
            ("p0",),
            (module.TransferAction("a1", "p1", 1, 0, ("test:b0",), 1, "COPY"),),
            1,
        )
        plan = module.CollectivePlan(
            "test",
            2,
            1,
            (chunk,),
            (phase_one, phase_two),
            (),
        )

        state = module.initial_state(plan)
        state = module.apply_phase_state(state, phase_one)
        self.assertEqual(state[0]["test:b0"], 0b01)
        self.assertEqual(state[1]["test:b0"], 0b11)
        state = module.apply_phase_state(state, phase_two)
        self.assertEqual(state[0]["test:b0"], 0b11)
        self.assertEqual(state[1]["test:b0"], 0b11)

    def make_line_topology(self):
        module = self.module
        nodes = {
            0: module.NodeModel(0, "DEVICE", 1, 0.0),
            1: module.NodeModel(1, "DEVICE", 2, 0.0),
            2: module.NodeModel(2, "DEVICE", 1, 0.0),
        }
        links = {}
        adjacency = {node_id: [] for node_id in nodes}
        port_links = {}

        def add_link(link_id, src, src_port, dst, dst_port):
            link = module.PhysicalLink(
                link_id=link_id,
                src_node=src,
                src_port=src_port,
                dst_node=dst,
                dst_port=dst_port,
                bandwidth_bytes_per_second=50e9,
                bandwidth_bits_per_second=400e9,
                latency_ns=10.0,
                capacity_slots=1,
            )
            links[link_id] = link
            adjacency[src].append(link)
            port_links[(src, src_port)] = link

        add_link("0-1", 0, 0, 1, 0)
        add_link("1-0", 1, 0, 0, 0)
        add_link("1-2", 1, 1, 2, 0)
        add_link("2-1", 2, 0, 1, 1)
        for node_links in adjacency.values():
            node_links.sort(key=lambda link: link.link_id)
        return module.TopologyModel(nodes, links, adjacency, port_links)

    def test_route_policy_compiles_primary_and_explicit_port_routes(self):
        module = self.module
        topology = self.make_line_topology()
        rules = [
            module.RouteRule(0, 0, 2, 2, 0, 0, (0,), (2,), 2),
            module.RouteRule(0, 0, 2, 2, 1, 1, (0,), (1,), 3),
            module.RouteRule(1, 1, 2, 2, 0, 0, (1,), (1,), 4),
            module.RouteRule(1, 1, 2, 2, 1, 1, (1,), (1,), 5),
        ]
        policy = module.RoutePolicy(topology, rules)

        primary = policy.exact_primary_index[(0, 2)]
        self.assertEqual(primary.shortest_ports, (0,))
        self.assertEqual(primary.non_shortest_ports, (0,))

        primary_path, primary_mode = policy.resolve(0, 2, None)
        explicit_path, explicit_mode = policy.resolve(0, 2, 0)

        self.assertEqual(primary_mode, "routing_table")
        self.assertEqual(explicit_mode, "routing_table")
        self.assertEqual([link.link_id for link in primary_path], ["0-1", "1-2"])
        self.assertEqual([link.link_id for link in explicit_path], ["0-1", "1-2"])
        self.assertEqual(policy.route_stats["shortest_path_fallbacks"], 0)

    def test_route_policy_exact_route_overrides_primary_range(self):
        module = self.module
        topology = self.make_line_topology()
        rules = [
            module.RouteRule(0, 0, 10, 20, 0, 0, (0,), (5,), 2),
            module.RouteRule(0, 0, 15, 15, 0, 0, (1,), (1,), 3),
        ]
        policy = module.RoutePolicy(topology, rules)

        self.assertEqual(policy._lookup_candidates(0, 14, None).shortest_ports, (0,))
        self.assertEqual(policy._lookup_candidates(0, 15, None).shortest_ports, (1,))
        self.assertEqual(policy._lookup_candidates(0, 20, 0).shortest_ports, (0,))
        self.assertEqual(policy.route_stats["primary_range_hits"], 1)
        self.assertEqual(policy.route_stats["primary_exact_hits"], 1)

    def test_route_policy_primary_range_merges_shortest_ports_per_destination_port(self):
        module = self.module
        topology = self.make_line_topology()
        rules = [
            module.RouteRule(0, 0, 10, 20, 0, 0, (0, 1), (1, 2), 2),
            module.RouteRule(0, 0, 10, 20, 1, 1, (1, 0), (1, 3), 3),
        ]
        policy = module.RoutePolicy(topology, rules)

        primary = policy._lookup_candidates(0, 15, None)
        port_zero = policy._lookup_candidates(0, 15, 0)

        self.assertEqual(primary.shortest_ports, (0, 1))
        self.assertEqual(primary.non_shortest_ports, (0, 1))
        self.assertEqual(port_zero.shortest_ports, (0,))
        self.assertEqual(port_zero.non_shortest_ports, (1,))

    def test_route_policy_with_table_rejects_unconfigured_destination(self):
        module = self.module
        topology = self.make_line_topology()
        rules = [module.RouteRule(0, 0, 1, 1, 0, 0, (0,), (1,), 2)]
        policy = module.RoutePolicy(topology, rules)

        with self.assertRaisesRegex(ValueError, "routing_table.csv has no route"):
            policy.resolve(0, 2, None)

        self.assertEqual(policy.route_stats["shortest_path_fallbacks"], 0)

    def test_route_policy_without_table_keeps_min_hop_fallback(self):
        topology = self.make_line_topology()
        policy = self.module.RoutePolicy(topology, [])

        path, mode = policy.resolve(0, 2, None)

        self.assertEqual(mode, "min-hop")
        self.assertEqual([link.link_id for link in path], ["0-1", "1-2"])
        self.assertEqual(policy.route_stats["shortest_path_fallbacks"], 1)


if __name__ == "__main__":
    unittest.main()
