import importlib.util
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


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

    def test_output_profiles_default_to_summary_and_keep_debug_only(self):
        module = self.module
        self.assertEqual(module.OUTPUT_PROFILES, ("summary", "debug"))
        self.assertEqual(module.DEFAULT_OUTPUT_PROFILE, "summary")

        with mock.patch.object(sys, "argv", ["ten_phase_model.py", "--mode", "phase-dag"]):
            self.assertEqual(module.parse_args().output_profile, "summary")
        with mock.patch.object(
            sys,
            "argv",
            ["ten_phase_model.py", "--mode", "phase-dag", "--output-profile", "debug"],
        ):
            self.assertEqual(module.parse_args().output_profile, "debug")
        with mock.patch.object(
            sys,
            "argv",
            ["ten_phase_model.py", "--mode", "phase-dag", "--output-profile", "legacy"],
        ):
            with self.assertRaises(SystemExit):
                module.parse_args()

    def test_multi_case_writes_ranking_and_retains_failed_rows(self):
        module = self.module
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            case_dirs = [root / name for name in ("case-fullmesh", "case-ring", "case-nhr")]
            for case_dir in case_dirs:
                case_dir.mkdir()
            output_dir = root / "group-output"
            records_by_case = {
                "case-fullmesh": ("ar_fullmesh", "completed", 64.0, ""),
                "case-ring": ("ar_ring", "completed", 128.0, ""),
                "case-nhr": ("ar_nhr", "failed", None, "model failed"),
            }

            def fake_run_single_case(_args, case_dir, case_output_dir):
                algorithm, status, total_time, error = records_by_case[case_dir.name]
                result = {
                    "algorithm": algorithm,
                    "status": status,
                    "total_time_ns": total_time,
                    "error": error,
                }
                return {
                    "case_id": case_dir.name,
                    "case_dir": str(case_dir),
                    "case_output_dir": str(case_output_dir),
                    "algorithm": algorithm,
                    "result": result,
                    "failures": [] if status == "completed" else [{"error": error}],
                }

            args = SimpleNamespace(
                case_dir=None,
                case_dirs=[str(case_dir) for case_dir in case_dirs],
                ten_algorithm=None,
                algo="auto",
            )
            with mock.patch.object(module, "_run_single_case", side_effect=fake_run_single_case):
                with self.assertRaisesRegex(ValueError, "one or more cases failed"):
                    module.run_phase_dag(args, output_dir)

            ranking_csv = output_dir / "ten_algorithm_ranking.csv"
            ranking_json = output_dir / "ten_algorithm_ranking.json"
            self.assertTrue(ranking_csv.is_file())
            self.assertTrue(ranking_json.is_file())
            with ranking_csv.open(encoding="utf-8", newline="") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual([row["algorithm"] for row in rows], ["ar_fullmesh", "ar_ring", "ar_nhr"])
            self.assertEqual(rows[0]["rank"], "1")
            self.assertEqual(rows[1]["rank"], "2")
            self.assertEqual(rows[2]["status"], "failed")
            self.assertEqual(rows[2]["rank"], "")
            payload = json.loads(ranking_json.read_text(encoding="utf-8"))
            self.assertEqual(payload["ranking_status"], "partial")
            self.assertEqual(payload["case_count"], 3)
            self.assertEqual(payload["failed_case_count"], 1)

    def test_compact_routing_context_avoids_duplicate_task_count(self):
        compact = self.module.compact_routing_context(self.make_hash_context())
        self.assertNotIn("traffic_task_count", compact)
        self.assertEqual(compact["routing_algorithm"], "HASH")

    def test_debug_artifact_is_plain_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "debug" / "ten_diagnostics.json"
            self.module.write_debug_json(path, {"artifact": "ten_diagnostics", "count": 1})

            self.assertEqual(
                json.loads(path.read_text(encoding="utf-8")),
                {"artifact": "ten_diagnostics", "count": 1},
            )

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

    def test_ns3_hash64_and_ub_key_match_known_vectors(self):
        module = self.module
        self.assertEqual(
            module.ns3_hash64(b"The quick brown fox jumped over the lazy dogs."),
            0xA750412079D53E04,
        )
        serialized = module.serialize_ub_hash_key(
            module.node_id_to_ip(0),
            module.node_id_to_ip(1),
            7,
            module.node_id_to_ip(16),
        )
        self.assertEqual(len(serialized), 17)
        self.assertEqual(serialized.hex(), "0a0000000a00010000000000070a001000")
        self.assertEqual(module.ub_flow_hash64(0, 1, 7, 16), 0x4BE1A5BE4E54423D)

    def write_routing_case(
        self,
        case_dir,
        *,
        transport_mode="RTP",
        app_shortest="true",
        channel_shortest="true",
        app_spray="false",
        channel_spray="false",
        priorities=(7, 7),
    ):
        attributes = f'''\
default ns3::UbRoutingProcess::RoutingAlgorithm "HASH"
default ns3::UbApp::TransportMode "{transport_mode}"
default ns3::UbApp::UseShortestPaths "{app_shortest}"
default ns3::UbApp::UsePacketSpray "{app_spray}"
default ns3::UbTransportChannel::UseShortestPaths "{channel_shortest}"
default ns3::UbTransportChannel::UsePacketSpray "{channel_spray}"
'''
        (case_dir / "network_attribute.txt").write_text(attributes, encoding="utf-8")
        rows = [
            "taskId,sourceNodeId,destNodeId,dataSize(Byte),opType,priority,delay,phaseId,dependOnPhases"
        ]
        rows.extend(
            f"{index},0,1,64,URMA_WRITE,{priority},0ns,0,"
            for index, priority in enumerate(priorities)
        )
        (case_dir / "traffic.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

    def test_case_routing_context_is_resolved_from_case_files(self):
        with tempfile.TemporaryDirectory() as directory:
            case_dir = Path(directory)
            self.write_routing_case(case_dir)

            context = self.module.resolve_case_routing_context(case_dir)

            self.assertEqual(context.routing_mode, "ub_hash_per_flow")
            self.assertEqual(context.routing_algorithm, "HASH")
            self.assertEqual(context.transport_mode, "RTP")
            self.assertEqual(context.priority, 7)
            self.assertTrue(context.use_shortest_paths)
            self.assertFalse(context.use_packet_spray)
            self.assertFalse(context.transport_port_dependent)
            self.assertEqual(context.workload_op_types, ("URMA_WRITE",))
            self.assertEqual(context.traffic_task_count, 2)

    def test_case_routing_context_rejects_unsupported_or_conflicting_inputs(self):
        scenarios = (
            (
                {"transport_mode": "CTP"},
                "transport-port-dependent HASH is unsupported",
            ),
            (
                {"channel_spray": "true"},
                "conflicting UsePacketSpray",
            ),
            (
                {"app_shortest": "false"},
                "conflicting UseShortestPaths",
            ),
            (
                {"priorities": (7, 3)},
                "mixed priorities are unsupported",
            ),
        )
        for options, message in scenarios:
            with self.subTest(options=options), tempfile.TemporaryDirectory() as directory:
                case_dir = Path(directory)
                self.write_routing_case(case_dir, **options)
                with self.assertRaisesRegex(ValueError, message):
                    self.module.resolve_case_routing_context(case_dir)

    def test_case_routing_context_validates_cli_overrides(self):
        with tempfile.TemporaryDirectory() as directory:
            case_dir = Path(directory)
            self.write_routing_case(case_dir)

            context = self.module.resolve_case_routing_context(
                case_dir,
                routing_mode_override="ub_hash_per_flow",
                priority_override="7",
            )
            self.assertEqual(context.routing_mode_override, "ub_hash_per_flow")
            self.assertEqual(context.priority_override, 7)
            with self.assertRaisesRegex(ValueError, "conflicts with traffic.csv priority"):
                self.module.resolve_case_routing_context(
                    case_dir,
                    priority_override="6",
                )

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

    def make_hash_topology(self):
        module = self.module
        nodes = {
            0: module.NodeModel(0, "DEVICE", 2, 0.0),
            1: module.NodeModel(1, "SWITCH", 2, 0.0),
            2: module.NodeModel(2, "SWITCH", 2, 0.0),
            3: module.NodeModel(3, "DEVICE", 2, 0.0),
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
        add_link("0-2", 0, 1, 2, 0)
        add_link("2-0", 2, 0, 0, 1)
        add_link("1-3", 1, 1, 3, 0)
        add_link("3-1", 3, 0, 1, 1)
        add_link("2-3", 2, 1, 3, 1)
        add_link("3-2", 3, 1, 2, 1)
        for node_links in adjacency.values():
            node_links.sort(key=lambda link: link.link_id)
        return module.TopologyModel(nodes, links, adjacency, port_links)

    def make_hash_context(self, priority=7):
        return self.module.CaseRoutingContext(
            routing_mode="ub_hash_per_flow",
            routing_mode_source="network_attribute.txt",
            priority=priority,
            priority_source="traffic.csv",
            routing_algorithm="HASH",
            use_shortest_paths=True,
            use_packet_spray=False,
            transport_mode="RTP",
            transport_port_dependent=False,
            workload_op_types=("URMA_WRITE",),
            traffic_task_count=1,
            shortest_path_sources=("ns3::UbTransportChannel::UseShortestPaths",),
            packet_spray_sources=("ns3::UbTransportChannel::UsePacketSpray",),
        )

    def test_hash_route_is_per_hop_filters_in_port_and_caches_complete_path(self):
        module = self.module
        topology = self.make_hash_topology()
        rules = [
            module.RouteRule(0, 0, 3, 3, 0, 0, (1, 0, 1), (1, 1, 1), 2),
            module.RouteRule(1, 1, 3, 3, 0, 0, (0, 1), (1, 1), 3),
            module.RouteRule(2, 2, 3, 3, 0, 0, (0, 1), (1, 1), 4),
        ]
        context = self.make_hash_context()
        policy = module.RoutePolicy(topology, rules, context)

        path, mode = policy.resolve(0, 3, None)
        first_port = module.ub_flow_hash64(0, 3, context.priority, 0) % 2
        expected = ["0-1", "1-3"] if first_port == 0 else ["0-2", "2-3"]

        self.assertEqual(mode, "ub_hash_per_flow")
        self.assertEqual([link.link_id for link in path], expected)
        self.assertEqual(policy.route_stats["hash_path_builds"], 1)
        self.assertEqual(policy.route_stats["hash_hop_decisions"], 2)
        self.assertEqual(len(policy.cache), 1)
        self.assertEqual(len(next(iter(policy.cache))), 7)

        cached_path, cached_mode = policy.resolve(0, 3, None)
        self.assertEqual(cached_mode, "ub_hash_per_flow")
        self.assertEqual(cached_path, path)
        self.assertEqual(policy.route_stats["cache_hits"], 1)
        self.assertEqual(policy.route_stats["hash_hop_decisions"], 2)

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
