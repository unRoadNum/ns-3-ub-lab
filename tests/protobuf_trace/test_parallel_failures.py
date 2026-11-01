"""Actual Open MPI launcher failure propagation; every timeout is a test failure."""

import json
import os
from pathlib import Path
import re
import time
import unittest

import test_parallel as production


class ParallelTraceFailureTest(unittest.TestCase):
    setUp = production.ParallelTraceTest.setUp
    prepare = production.ParallelTraceTest.prepare
    run_case = production.ParallelTraceTest.run_case
    run_command = production.ParallelTraceTest.run_command

    def test_runtime_io_failures(self):
        self.check_failures(
            [
                ("prepare-root", 2, 1, 0, "mkdir", "runlog/protobuf", "main"),
                ("prepare-peer", 2, 1, 1, "mkdir", "rank_1", "main"),
                ("schema-publish", 2, 1, 0, "rename", "schema.pb", "main"),
                ("schema-read", 2, 1, 1, "open", "schema.pb", "main"),
                ("record-root", 2, 1, 0, "open", "PortTrace", "main"),
                ("record-peer", 2, 1, 1, "open", "PortTrace", "main"),
                ("close-root", 2, 1, 0, "close", ".pbtrace", "main"),
                ("close-peer", 2, 1, 1, "close", ".pbtrace", "main"),
                ("manifest-publish", 2, 1, 0, "rename", "manifest.json", "main"),
            ],
            "main-failure-ledger.json",
        )

    def test_worker_io_failures(self):
        self.check_failures(
            [
                ("mtp-worker", 1, 2, 0, "write", ".pbtrace", "worker"),
                ("hybrid-root-worker", 2, 2, 0, "write", ".pbtrace", "worker"),
                ("hybrid-peer-worker", 2, 2, 1, "write", ".pbtrace", "worker"),
            ],
            "worker-failure-ledger.json",
        )

    def check_failures(self, matrix, ledger_name):
        library = os.environ.get("UB_TRACE_FAULT_LIBRARY")
        self.assertTrue(
            library and Path(library).is_file(), "Build the I/O preload fixture first"
        )
        evidence = []
        for name, ranks, threads, rank, operation, pattern, thread in matrix:
            if thread == "worker":
                case = self.prepare(
                    name, "protobuf", ranks, detailed=False, pairs=4, data_size=1048576
                )
            else:
                case = self.prepare(name, "protobuf", ranks, detailed=False)
            with (case / "network_attribute.txt").open("a") as config:
                config.write('global UB_TRACE_CHUNK_BYTES "1024"\n')
            env = dict(
                LD_PRELOAD=library,
                UB_TRACE_FAULT_OP=operation,
                UB_TRACE_FAULT_PATH=pattern,
                UB_TRACE_FAULT_RANK=str(rank),
                UB_TRACE_FAULT_THREAD=thread,
                UB_TRACE_FAULT_LOG_COLLECTIVES="1",
            )
            if name == "prepare-root":
                env["UB_TRACE_FAULT_DELAY_MS"] = "200"
            start = time.monotonic()
            result = self.run_case(case, ranks, threads, success=False, env=env)
            elapsed = time.monotonic() - start
            log = result.stdout + result.stderr
            match = re.search(rf"TRACE_FAULT {operation} rank={rank} pid=(\d+) tid=(\d+)", log)
            self.assertIsNotNone(match, f"{name}: requested real I/O boundary was not reached")
            self.assertEqual(match[1] == match[2], thread == "main", name)
            self.assertFalse((case / "runlog/protobuf/manifest.json").exists(), name)
            self.assertNotIn("[trace] Parse runlog", log, name)
            if name == "prepare-root":
                self.assertIn("TRACE_FAULT barrier-enter rank=1", log)
                peer_collectives = re.findall(r"TRACE_FAULT barrier-(enter|exit) rank=1", log)
                self.assertEqual(peer_collectives[-1], "enter")
            evidence.append(
                dict(
                    name=name,
                    ranks=ranks,
                    threads=threads,
                    failed_rank=rank,
                    operation=operation,
                    thread=thread,
                    exit_code=result.returncode,
                    elapsed_seconds=elapsed,
                    orphan_processes=[],
                )
            )
            (self.root / ledger_name).write_text(json.dumps(evidence, indent=2))

    def test_configuration_disagreement_preserves_previous_outputs(self):
        left = self.prepare("configuration-left", "protobuf", ranks=2)
        right = self.prepare("configuration-right", "protobuf", ranks=2)
        for case in (left, right):
            (case / "runlog").mkdir()
            (case / "runlog/old").write_text("preserve")
        command = [
            "mpiexec",
            "--oversubscribe",
            "-n",
            "1",
            str(production.PROGRAM),
            f"--case-path={left}",
            ":",
            "-n",
            "1",
            str(production.PROGRAM),
            f"--case-path={right}",
        ]
        result = self.run_command(
            command, [left, right], self.root / "configuration-mismatch.log", success=False
        )
        self.assertIn("differs across ranks", result.stdout + result.stderr)
        for case in (left, right):
            self.assertEqual((case / "runlog/old").read_text(), "preserve")


if __name__ == "__main__":
    unittest.main()
