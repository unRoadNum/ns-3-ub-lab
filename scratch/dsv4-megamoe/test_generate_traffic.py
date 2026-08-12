#!/usr/bin/env python3
"""Focused generator seam tests for the routing-derived MegaMoE case."""

from __future__ import annotations

import csv
import importlib.util
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path


SCRIPT = Path(__file__).with_name("generate_traffic.py")
SPEC = importlib.util.spec_from_file_location("dsv4_megamoe_generator", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
GENERATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GENERATOR)


class GeneratorTests(unittest.TestCase):
    def generate(self, **overrides):
        parameters = {
            "ranks": 3,
            "experts": 7,
            "tokens_per_rank": 5,
            "top_k": 3,
            "token_block_size": 2,
            "seed": 41,
            "routing_distribution": "uniform-random",
            "token_bytes": 128,
        }
        parameters.update(overrides)
        output = Path(tempfile.mkdtemp(prefix="dsv4-megamoe-test-"))
        metadata = GENERATOR.generate_case(output, **parameters)
        return output, metadata

    def test_routing_is_distinct_and_owner_mapping_is_contiguous(self):
        output, metadata = self.generate()
        self.assertTrue(output.joinpath("generator.json").is_file())
        self.assertEqual(metadata["expert_owner_by_id"], [0, 0, 0, 1, 1, 2, 2])
        self.assertEqual(metadata["experts_by_rank"], [[0, 1, 2], [3, 4], [5, 6]])
        for source_routes in metadata["routing"]:
            for token_experts in source_routes:
                self.assertEqual(len(token_experts), 3)
                self.assertEqual(len(token_experts), len(set(token_experts)))

    def test_all_distributions_are_seeded_and_balanced_is_rejected(self):
        for distribution in ("uniform-random", "power-law", "lognormal"):
            _, first = self.generate(routing_distribution=distribution)
            _, second = self.generate(routing_distribution=distribution)
            self.assertEqual(first["routing"], second["routing"])
            self.assertEqual(first["logical_assignment_count"], 45)
        with self.assertRaises(ValueError):
            self.generate(routing_distribution="balanced")

    def test_dispatch_combine_are_variable_size_and_byte_conserving(self):
        output, metadata = self.generate()
        with output.joinpath("traffic.csv").open(newline="", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        phase_metadata = metadata["phase_contract"]["phase_metadata"]
        dispatch_ids = {
            item["phase_id"]
            for item in phase_metadata
            if item["kind"] == "dispatch" and item["network"]
        }
        combine_ids = {
            item["phase_id"]
            for item in phase_metadata
            if item["kind"] == "combine" and item["network"]
        }
        dispatch = defaultdict(int)
        combine = defaultdict(int)
        for row in rows:
            key = (int(row["sourceNode"]), int(row["destNode"]))
            if int(row["phaseId"]) in dispatch_ids:
                dispatch[key] += int(row["dataSize(Byte)"])
                self.assertEqual(row["opType"], "URMA_WRITE")
                self.assertEqual(row["dependOnPhases"], "")
            elif int(row["phaseId"]) in combine_ids:
                combine[key] += int(row["dataSize(Byte)"])
                self.assertEqual(row["opType"], "URMA_WRITE")
                self.assertTrue(row["dependOnPhases"])
        self.assertEqual(sum(dispatch.values()), metadata["dispatch_remote_bytes"])
        self.assertEqual(sum(combine.values()), metadata["combine_remote_bytes"])
        self.assertEqual(sum(dispatch.values()), sum(combine.values()))
        self.assertGreater(len({int(row["dataSize(Byte)"]) for row in rows}), 1)

    def test_block_phases_are_independent_and_case_files_are_complete(self):
        output, metadata = self.generate(tokens_per_rank=5, token_block_size=2)
        self.assertEqual(metadata["token_block_count_per_rank"], 3)
        phase_metadata = metadata["phase_contract"]["phase_metadata"]
        dispatch_phases = [item for item in phase_metadata if item["kind"] == "dispatch"]
        combine_phases = [item for item in phase_metadata if item["kind"] == "combine"]
        self.assertGreater(len(dispatch_phases), 9)
        self.assertEqual(len(combine_phases), len(dispatch_phases))
        self.assertTrue(all(not item["depends_on"] for item in dispatch_phases))
        for item in combine_phases:
            self.assertEqual(len(item["depends_on"]), 1)
            self.assertEqual(
                next(entry["kind"] for entry in phase_metadata if entry["phase_id"] == item["depends_on"][0]),
                "l2",
            )
        phase_ids = {
            item["phase_id"] for item in phase_metadata if item["phase_id"] is not None
        }
        self.assertNotIn(None, phase_ids)
        with output.joinpath("traffic.csv").open(newline="", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(phase_ids, {int(row["phaseId"]) for row in rows})
        self.assertTrue(
            all(
                item["phase_id"] is not None
                or item["materialization"] == "local-ready-task"
                for item in phase_metadata
                if item["kind"] in {"dispatch", "combine"}
            )
        )
        task_by_id = {int(row["taskId"]): row for row in rows}
        for item in phase_metadata:
            if item["kind"] in {"dispatch", "combine"} and not item["network"]:
                self.assertTrue(item["task_ids"])
                self.assertTrue(
                    all(task_by_id[task_id]["opType"] == "LOCAL_READY" for task_id in item["task_ids"])
                )
        self.assertTrue(
            all(
                task_by_id[task_id]["opType"] == "COMPUTE"
                for task in metadata["compute_tasks"]
                for task_id in [task["task_id"]]
            )
        )
        for name in (
            "traffic.csv",
            "node.csv",
            "topology.csv",
            "routing_table.csv",
            "network_attribute.txt",
            "generator.json",
        ):
            self.assertTrue(output.joinpath(name).is_file(), name)

    def test_wave_dag_links_l1_to_previous_l2_but_dispatch_is_early(self):
        _, metadata = self.generate(
            ranks=2,
            experts=8,
            tokens_per_rank=8,
            top_k=4,
            token_block_size=8,
            experts_per_wave=1,
        )
        by_owner_block = defaultdict(list)
        for entry in metadata["owner_local_blocks"]:
            by_owner_block[(entry["block_id"], entry["owner_rank"])].append(entry)
        self.assertTrue(any(len(entries) > 1 for entries in by_owner_block.values()))
        phase_by_id = {
            item["phase_id"]: item for item in metadata["phase_contract"]["phase_metadata"]
            if item["phase_id"] is not None
        }
        for entries in by_owner_block.values():
            entries.sort(key=lambda entry: entry["wave_id"])
            for previous, current in zip(entries, entries[1:]):
                l1 = phase_by_id[current["l1_phase"]]
                dispatch = (
                    phase_by_id[current["dispatch_phase"]]
                    if current["dispatch_phase"] is not None
                    else next(
                        item
                        for item in metadata["phase_contract"]["phase_metadata"]
                        if item["kind"] == "dispatch"
                        and item["block_id"] == current["block_id"]
                        and item["owner_rank"] == current["owner_rank"]
                        and item["wave_id"] == current["wave_id"]
                    )
                )
                self.assertIn(previous["l2_phase"], l1["depends_on"])
                self.assertEqual(dispatch["depends_on"], [])

    def test_roofline_profiles_and_provenance(self):
        _, dt = self.generate(hardware_profile="950DT", token_bytes=None)
        _, pr = self.generate(hardware_profile="950PR", token_bytes=None)
        self.assertEqual(dt["roofline"]["profile"]["profile_id"], "950DT")
        self.assertEqual(pr["roofline"]["profile"]["profile_id"], "950PR")
        self.assertEqual(dt["roofline"]["profile_provenance"], "builtin:950DT")
        self.assertEqual(pr["roofline"]["profile_provenance"], "builtin:950PR")
        l1 = next(item for item in dt["compute_tasks"] if item["kind"] == "l1")
        self.assertEqual(l1["flops"], l1["token_expert_count"] * 4 * 7168 * 3072)
        self.assertEqual(l1["hbm_bytes"], l1["token_expert_count"] * (7168 + 3072) * 2)
        self.assertEqual(l1["duration_ns"], l1["roofline"]["duration_ns"])
        self.assertGreaterEqual(l1["duration_ns"], 1)

    def test_utilization_reduces_effective_roofline_capacity(self):
        _, full = self.generate(compute_utilization=1.0, hbm_utilization=1.0)
        _, half = self.generate(compute_utilization=0.5, hbm_utilization=0.5)
        full_l1 = next(item for item in full["compute_tasks"] if item["kind"] == "l1")
        half_l1 = next(item for item in half["compute_tasks"] if item["kind"] == "l1")
        self.assertGreaterEqual(half_l1["duration_ns"], full_l1["duration_ns"])
        self.assertEqual(half["compute_utilization"], 0.5)
        self.assertEqual(half["hbm_utilization"], 0.5)

    def test_roofline_can_be_compute_or_hbm_bound(self):
        profile = {
            "compute": {"cube_tflops": {"bf16": 1}},
            "memory": {"hbm": {"bandwidth_tb_per_s": 1}},
        }
        compute = GENERATOR._roofline_components(10_000, 1, profile, 1.0, 1.0)
        hbm = GENERATOR._roofline_components(1, 10_000, profile, 1.0, 1.0)
        self.assertEqual(compute["bottleneck"], "compute")
        self.assertEqual(hbm["bottleneck"], "hbm")
        self.assertEqual(compute["duration_ns"], 10)
        self.assertEqual(hbm["duration_ns"], 10)

    def test_invalid_wave_and_utilization_args_are_rejected(self):
        with self.assertRaises(ValueError):
            self.generate(experts_per_wave=8, experts=7)
        with self.assertRaises(ValueError):
            self.generate(compute_utilization=0)
        with self.assertRaises(ValueError):
            self.generate(hbm_utilization=1.1)
        with self.assertRaises(ValueError):
            self.generate(hardware_profile={"compute": {}})

    def test_wave_size_alias_is_accepted(self):
        arguments = GENERATOR.parse_args(["--output", "/tmp/megamoe", "--wave-size", "2"])
        self.assertEqual(arguments.experts_per_wave, 2)

    def test_legacy_topology_wrapper_writes_a_complete_topology(self):
        output = Path(tempfile.mkdtemp(prefix="dsv4-megamoe-topology-"))
        GENERATOR.generate_topology(output, 4, "400Gbps", "10ns")
        for name in ("node.csv", "topology.csv", "routing_table.csv"):
            self.assertTrue(output.joinpath(name).is_file(), name)
        with output.joinpath("routing_table.csv").open(newline="", encoding="utf-8") as file:
            self.assertEqual(sum(1 for _ in csv.DictReader(file)), 12)


if __name__ == "__main__":
    unittest.main()
