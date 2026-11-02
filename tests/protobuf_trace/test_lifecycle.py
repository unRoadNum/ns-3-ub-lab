"""Lifecycle levels and identity sampling retain the production numeric view."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_families import PROGRAM, ROOT, TOOLS, prepare_case

sys.path.insert(0, str(TOOLS))
from trace_analysis.api import open_trace


@unittest.skipUnless(PROGRAM.is_file(), "Build ub-quick-example first")
class TraceLifecycleTest(unittest.TestCase):
    def test_callback_boundaries_and_destroy_order(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get("UB_TRACE_LIFECYCLE_FIXTURES", temporary)) / "callbacks"
            root.mkdir(parents=True)
            result = subprocess.run(
                [
                    str(ROOT / "build/utils/ns3.44-test-runner"),
                    "--test-name=unified-bus-protobuf-trace",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=60,
                env={**os.environ, "UB_PROTOBUF_LIFECYCLE_OUTPUT": str(root),
                     "UB_PROTOBUF_TEARDOWN_OUTPUT": str(root / "teardown")},
            )
            (root / "recorder.log").write_text(result.stdout + result.stderr)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            from trace_analysis.api import export_trace

            filename = "LifecycleTrace_node_7.csv"
            repetitions = int(os.environ.get("UB_PROTOBUF_TERMINAL_REPETITIONS", "1"))
            original = None
            for format in ("protobuf", "protobuf-batch"):
                output = root / ("export-" + format)
                export_trace(root / format, output_dir=output)
                self.assertEqual((root / "csv/runlog" / filename).read_bytes(),
                                 (output / filename).read_bytes())
                with open_trace(root / format / "runlog/protobuf/LifecycleTrace_node_7.pbtrace") as reader:
                    records = [record.fields for record in reader]
                    self.assertEqual(reader.status.state, "complete")
                    self.assertEqual(reader.stream.container_version, 3 if format.endswith("batch") else 1)
                self.assertEqual([r["ownerSequence"] for r in records],
                                 [41, 42] * repetitions + [2**64 - 1])
                self.assertEqual(records[-1]["time_ns"], -(2**63))
                self.assertEqual(records[-1]["delta"], -9)
                self.assertEqual(records[-1]["after"], 2**63 - 1)
                if original is None: original = records
                else: self.assertEqual(records, original)
                with open_trace(root / "teardown" / format /
                                "runlog/protobuf/LifecycleTrace_node_7.pbtrace") as reader:
                    self.assertEqual([r.fields["ownerSequence"] for r in reader], [1])
                    self.assertEqual(reader.status.state, "complete")
                    self.assertEqual(reader.stream.container_version, 3 if format.endswith("batch") else 1)

    def test_levels_and_sampling(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get("UB_TRACE_LIFECYCLE_FIXTURES", temporary))
            for level, stride, offset in (
                ("OFF", 1, 0),
                ("SUMMARY", 1, 0),
                ("EVENT", 1, 0),
                ("DETAIL", 1, 0),
                ("DETAIL", 3, 1),
            ):
                name = f"{level}-{stride}-{offset}"
                with self.subTest(configuration=name):
                    for format in ("csv", "protobuf", "protobuf-batch"):
                        case = root / name / format
                        prepare_case(ROOT / "scratch/2nodes_single-tp", case, format)
                        with (case / "network_attribute.txt").open("a") as config:
                            config.write(f'global UB_LIFECYCLE_TRACE_LEVEL "{level}"\n')
                            config.write(
                                f'global UB_LIFECYCLE_DETAIL_SAMPLE_STRIDE "{stride}"\n'
                            )
                            config.write(
                                f'global UB_LIFECYCLE_DETAIL_SAMPLE_OFFSET "{offset}"\n'
                            )
                        result = subprocess.run(
                            [
                                str(PROGRAM),
                                f"--case-path={case}",
                                f"--canonical-output={case / 'canonical'}",
                            ],
                            cwd=ROOT,
                            capture_output=True,
                            text=True,
                            timeout=30,
                        )
                        (case / "run.log").write_text(result.stdout + result.stderr)
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    for format in ("protobuf", "protobuf-batch"):
                        self.compare_level(root, name, level, format)

    def compare_level(self, root, name, level, format):
        export = root / name / ("export-" + format)
        result = subprocess.run(
            [
                sys.executable,
                "ub_tools.py",
                "trace",
                "export",
                str(root / name / format),
                "--output-dir",
                str(export),
                "--json",
            ],
            cwd=TOOLS,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        expected = {
            p.name: p.read_bytes()
            for p in (root / name / "csv/runlog").glob("*.csv")
        }
        actual = {p.name: p.read_bytes() for p in export.glob("*.csv")}
        self.assertEqual(actual, expected)
        lifecycle = sorted(p for p in expected if p.startswith("LifecycleTrace_"))
        self.assertEqual(bool(lifecycle), level != "OFF")
        for filename in lifecycle:
            with open_trace(root / name / "csv/runlog" / filename) as csv_reader:
                csv_records = [record.fields for record in csv_reader]
            with open_trace(
                root
                / name
                / f"{format}/runlog/protobuf"
                / filename.replace(".csv", ".pbtrace")
            ) as pb_reader:
                pb_records = [record.fields for record in pb_reader]
            self.assertEqual(csv_records, pb_records)
        self.assertEqual(
            {
                p.name: p.read_bytes()
                for p in (root / name / "csv/runlog").glob("*.json")
            },
            {
                p.name: p.read_bytes()
                for p in (root / name / f"{format}/runlog").glob("*.json")
            },
        )
        self.assertEqual(
            (root / name / "csv/canonical.rank0.txt").read_bytes(),
            (root / name / f"{format}/canonical.rank0.txt").read_bytes(),
        )
        self.assertFalse(list((root / name / f"{format}/runlog").rglob("*.csv")))


if __name__ == "__main__":
    unittest.main()
