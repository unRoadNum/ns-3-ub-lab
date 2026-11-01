"""Production path, queue and TPG observations retain their CSV views."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_families import PROGRAM, ROOT, TOOLS, prepare_case


@unittest.skipUnless(PROGRAM.is_file(), "Build ub-quick-example first")
class TracePathsTest(unittest.TestCase):
    def test_production_paths_queues_tpg(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get("UB_TRACE_PATH_FIXTURES", temporary))
            for name in ("2nodes_multiple-tp", "2nodes_ldst-cfg7"):
                with self.subTest(case=name):
                    for format in ("csv", "protobuf"):
                        case = root / name / format
                        prepare_case(ROOT / "scratch" / name, case, format)
                        with (case / "network_attribute.txt").open("a") as config:
                            for gate in (
                                "QUEUE_TRACE_ENABLE",
                                "RECORD_PKT_TRACE",
                                "TPG_PHASE_TRACE_ENABLE",
                            ):
                                config.write(f'global UB_{gate} "true"\n')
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
                    export = root / name / "export"
                    result = subprocess.run(
                        [
                            sys.executable,
                            "ub_tools.py",
                            "trace",
                            "export",
                            str(root / name / "protobuf"),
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
