"""Production path, queue and TPG observations retain their CSV views."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import test_families
from test_families import PROGRAM, ROOT, TOOLS, prepare_case


@unittest.skipUnless(PROGRAM.is_file(), "Build ub-quick-example first")
class TracePathsTest(unittest.TestCase):
    def test_actual_path_callbacks_all_stream_types(self):
        sys.path.insert(0, str(TOOLS))
        from trace_analysis.api import open_trace, export_trace

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get("UB_TRACE_PATH_CALLBACK_FIXTURES", temporary)).resolve()
            result = subprocess.run(
                [str(ROOT / "build/utils/ns3.44-test-runner"),
                 "--test-name=unified-bus-protobuf-trace", "--verbose"],
                cwd=ROOT, capture_output=True, text=True, timeout=60,
                env={**os.environ, "UB_PROTOBUF_PATH_CALLBACK_OUTPUT": str(root)})
            root.mkdir(parents=True, exist_ok=True)
            (root / "recorder.log").write_text(result.stdout + result.stderr)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            expected = {p.name: p.read_bytes() for p in (root / "csv/runlog").glob("*.csv")}
            self.assertEqual(set(expected), {"AllPacketTrace_PKT_node_7.csv",
                                             "AllPacketTrace_ACK_node_7.csv",
                                             "AllPacketTrace_CONTROL_node_7.csv", "TPGPhaseTrace.csv"})
            for fmt in ("protobuf", "protobuf-batch"):
                view = root / ("view-" + fmt)
                report = export_trace(root / fmt, output_dir=view)
                self.assertEqual(report["records_exported"], 4100)
                self.assertTrue(report["input_set_complete"])
                self.assertEqual({p.name: p.read_bytes() for p in view.glob("*.csv")}, expected)
            for path in (root / "protobuf/runlog/protobuf").glob("*.pbtrace"):
                with open_trace(path) as old, open_trace(
                        root / "protobuf-batch/runlog/protobuf" / path.name) as new:
                    expected_rows = [r.fields for r in old]
                    self.assertEqual(len(expected_rows), 1025)
                    self.assertEqual([r.fields for r in new], expected_rows)
                    self.assertEqual(new.status.state, "complete")
                    self.assertEqual(new.stream.schema_version, 3)

    def test_production_paths_queues_tpg(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get("UB_TRACE_PATH_FIXTURES", temporary)).resolve()
            for name in ("2nodes_multiple-tp", "2nodes_ldst-cfg7"):
                with self.subTest(case=name):
                    for format in ("csv", "protobuf", "protobuf-batch"):
                        case = root / name / format
                        prepare_case(ROOT / "scratch" / name, case, format)
                        with (case / "network_attribute.txt").open("a") as config:
                            for gate in (
                                "QUEUE_TRACE_ENABLE",
                                "RECORD_PKT_TRACE",
                                "TPG_PHASE_TRACE_ENABLE",
                            ):
                                config.write(f'global UB_{gate} "true"\n')
                            config.write('global UB_PARSE_TRACE_ENABLE "true"\n')
                            config.write(f'global UB_PYTHON_SCRIPT_PATH "{TOOLS / "trace_analysis/parse_trace.py"}"\n')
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
                        test_families.TraceFamiliesTest.compare_format(self, root / name, format)
                    export = root / name / "export-protobuf-batch"
                    actual = {p.name: p.read_bytes() for p in export.glob("*.csv")}
                    for prefix in ("AllPacketTrace_", "QueueTrace_"):
                        self.assertTrue(any(p.startswith(prefix) for p in actual), prefix)
                    if name == "2nodes_multiple-tp":
                        self.assertIn("TPGPhaseTrace.csv", actual)
                    else:
                        self.assertNotIn("TPGPhaseTrace.csv", actual)
                    self.assertEqual(
                        (root / name / "csv/canonical.rank0.txt").read_bytes(),
                        (root / name / "protobuf/canonical.rank0.txt").read_bytes(),
                    )
                    self.assertFalse(list((root / name / "protobuf/runlog").rglob("*.csv")))
                    self.assertTrue(
                        json.loads((export / "export-info.json").read_text())[
                            "input_set_complete"
                        ]
                    )


if __name__ == "__main__":
    unittest.main()
