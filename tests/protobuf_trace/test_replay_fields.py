"""Replay valid values whose binary and legacy presentation contracts differ."""

import os
from pathlib import Path
import struct
import subprocess
import sys
import unittest

from run_typed_replay import ROOT, REPLAY_STREAMS, run

TOOLS = ROOT / "scratch/ns-3-ub-tools"
sys.path.insert(0, str(TOOLS))
from trace_analysis import test_batch_trace as foundation
from trace_analysis.test_scalar_batch import private_input, rows


@unittest.skipUnless(os.environ.get("BATCH_REPLAY_HELPER"), "collection helper not requested")
class ReplayFieldsTest(unittest.TestCase):
    setUp = foundation.BatchTraceTest.setUp

    def replay(self, family, kind, mutate):
        messages = rows(self.classes, kind, 3)
        mutate(messages)
        data = private_input(kind, messages)
        # Match the registered real callback stream's owner; value fields stay independent.
        struct.pack_into("<II", data, 16, 5, 0 if kind <= 10 else 9)
        source = self.root / "input.bin"
        source.write_bytes(data)
        destination = self.root / "source"
        result = subprocess.run(
            [os.environ["BATCH_REPLAY_HELPER"], str(source), str(destination), "protobuf", "1"],
            capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        original = destination / "run-0/runlog/protobuf"
        self.assertTrue((original / (REPLAY_STREAMS[family][1] + ".pbtrace")).is_file())
        run(self.root / "replay", TOOLS, original,
            formats=("csv", "protobuf", "protobuf-batch"), families=(family,), rows=3)

    def test_present_empty_cbfc_reason_uses_the_actual_legacy_csv_view(self):
        def present_empty(messages):
            messages[1].reason = ""
            self.assertTrue(messages[1].HasField("reason"))
        self.replay("Cbfc", 9, present_empty)

    def test_nan_presentation_matches_while_original_double_bits_remain_exact(self):
        def nonfinite(messages):
            messages[0].mark_probability = struct.unpack("<d", bytes.fromhex("214300000000f87f"))[0]
        self.replay("DcqcnMark", 10, nonfinite)


if __name__ == "__main__":
    unittest.main()
