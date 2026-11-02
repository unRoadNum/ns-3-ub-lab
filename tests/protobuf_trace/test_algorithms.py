"""Cross-language acceptance of the real algorithm trace callback fixture."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "scratch/ns-3-ub-tools"
RUNNER = ROOT / "build/utils/ns3.44-test-runner"

VIEW_CHECK = """
import sys
from pathlib import Path
from trace_analysis.api import open_trace
root = Path(sys.argv[1])
repetitions = int(sys.argv[2])
kinds = set()
for pb in (root / 'protobuf/runlog/protobuf').glob('*.pbtrace'):
    csv = root / 'csv/runlog' / pb.with_suffix('.csv').name
    with open_trace(pb) as binary, open_trace(csv) as legacy:
        records = [row.fields for row in binary]
        assert records == [row.fields for row in legacy], pb.name
        csv_text = csv.read_text()
        kinds.add(binary.stream.trace_kind)
        for row in records:
            for key in ('alpha', 'mark_probability'):
                if key in row and row[key] == 0:
                    # Matching the original C++ CSV also verifies the sign of rounded zero.
                    rendered = format(row[key], '.6f')
                    assert rendered in csv_text
            if binary.stream.trace_kind == 15:
                assert type(row['inflight_limited']) is bool
                assert row['psn_snd_nxt'] == 2**64 - 1
        if pb.name == 'CbfcTrace_node_5_port_1.pbtrace':
            assert [r['action'] for r in records] == ['CREDIT_LEVEL', 'CREDIT_RESTORE', 'CONTROL_SEND'] * repetitions
            assert all(r['reason'] is None and r['next_packet_bytes'] == 320 for r in records)
assert kinds == set(range(7, 16)), kinds
print('All nine callback family views match')
"""


@unittest.skipUnless(RUNNER.is_file(), "Build the Protobuf-enabled test runner first")
class AlgorithmCallbacksTest(unittest.TestCase):
    def test_callback_views_and_export(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get("UB_TRACE_ALGORITHM_FIXTURES", temporary)).resolve()
            result = subprocess.run(
                [str(RUNNER), "--test-name=unified-bus-protobuf-trace", "--verbose"],
                cwd=ROOT,
                env={**os.environ, "UB_PROTOBUF_ALGORITHM_OUTPUT": str(root)},
                capture_output=True,
                text=True,
                timeout=30,
            )
            root.mkdir(parents=True, exist_ok=True)
            (root / "recorder.log").write_text(result.stdout + result.stderr)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            output = root / "export"
            result = subprocess.run(
                [
                    sys.executable,
                    "ub_tools.py",
                    "trace",
                    "export",
                    str(root / "protobuf"),
                    "--output-dir",
                    str(output),
                    "--json",
                ],
                cwd=TOOLS,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            expected = {p.name: p.read_bytes() for p in (root / "csv/runlog").glob("*.csv")}
            actual = {p.name: p.read_bytes() for p in output.glob("*.csv")}
            self.assertEqual(actual, expected)
            self.assertEqual(len(actual), 10)
            self.assertFalse(list((root / "protobuf/runlog").glob("*.csv")))
            result = subprocess.run(
                [sys.executable, "-c", VIEW_CHECK, str(root),
                 os.environ.get("UB_PROTOBUF_ALGORITHM_REPETITIONS", "1")],
                cwd=TOOLS,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            batch = root / "batch-export"
            result = subprocess.run(
                [sys.executable, "ub_tools.py", "trace", "export", str(root/"protobuf-batch"),
                 "--output-dir", str(batch), "--json"], cwd=TOOLS, capture_output=True,
                text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual({p.name: p.read_bytes() for p in batch.glob('*.csv')}, expected)
            sys.path.insert(0, str(TOOLS))
            from trace_analysis.api import open_trace
            from trace_analysis.test_scalar_probe import scalar_values
            for path in (root/'protobuf/runlog/protobuf').glob('*.pbtrace'):
                current = root/'protobuf-batch/runlog/protobuf'/path.name
                with open_trace(path) as old, open_trace(current) as new:
                    original = [row.fields for row in old]
                    self.assertTrue(original)
                    self.assertEqual([row.fields for row in new], original)
                    self.assertEqual(new.status.state, 'complete')
                    self.assertEqual(new.stream.schema_version, 3)
                if path.name.startswith(('DcqcnMark', 'DcqcnSender')):
                    import struct
                    name = 'alpha' if 'Sender' in path.name else 'mark_probability'
                    old_values, _ = scalar_values(path, len(original))
                    new_values, _ = scalar_values(current, len(original))
                    self.assertEqual([struct.pack('<d', row[name]) for row in old_values],
                                     [struct.pack('<d', row[name]) for row in new_values])


if __name__ == "__main__":
    unittest.main()
