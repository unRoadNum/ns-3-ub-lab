"""Compare production Task/Packet/Port callbacks through CSV and Protobuf."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "build/scratch/ns3.44-ub-quick-example"
TOOLS = ROOT / "scratch/ns-3-ub-tools"
CASES = ("2nodes_single-tp", "2nodes_atomic_ctp", "2nodes_ldst-cfg7")


def prepare_case(source, target, format):
    target.mkdir(parents=True)
    for name in subprocess.check_output(
        ["git", "ls-files", str(source.relative_to(ROOT))], cwd=ROOT, text=True
    ).splitlines():
        path = ROOT / name
        if path.is_file() and path.parent == source:
            shutil.copy2(path, target / path.name)
    with (target / "network_attribute.txt").open("a") as config:
        for name in (
            "QUEUE_TRACE_ENABLE",
            "RECORD_PKT_TRACE",
            "FLOW_CONTROL_TRACE_ENABLE",
            "CONGESTION_CONTROL_TRACE_ENABLE",
            "TPG_PHASE_TRACE_ENABLE",
            "TP_DEBUG_ENABLE",
            "PARSE_TRACE_ENABLE",
        ):
            config.write(f'global UB_{name} "false"\n')
        for name in (
            "TRACE_ENABLE",
            "TASK_TRACE_ENABLE",
            "PACKET_TRACE_ENABLE",
            "PORT_TRACE_ENABLE",
        ):
            config.write(f'global UB_{name} "true"\n')
        config.write(f'global UB_LIFECYCLE_TRACE_LEVEL "OFF"\nglobal UB_TRACE_FORMAT "{format}"\n')


@unittest.skipUnless(PROGRAM.is_file(), "Build ub-quick-example first")
class TraceFamiliesTest(unittest.TestCase):
    def test_production_task_packet_port_roundtrip(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get("UB_TRACE_FAMILY_FIXTURES", temporary))
            for name in CASES:
                with self.subTest(case=name):
                    for format in ("csv", "protobuf"):
                        case = root / name / format
                        prepare_case(ROOT / "scratch" / name, case, format)
                        with (case / "network_attribute.txt").open("a") as config:
                            config.write('global UB_PARSE_TRACE_ENABLE "true"\n')
                            config.write(f'global UB_PYTHON_SCRIPT_PATH "{TOOLS / "trace_analysis/parse_trace.py"}"\n')
                        result = subprocess.run(
                            [str(PROGRAM), f"--case-path={case}", f"--canonical-output={case / 'canonical'}"],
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
                        p.name: p.read_bytes() for p in (root / name / "csv/runlog").glob("*.csv")
                    }
                    actual = {p.name: p.read_bytes() for p in export.glob("*.csv")}
                    self.assertEqual(actual, expected)
                    for report in ("task_statistics.csv", "throughput.csv"):
                        self.assertEqual((root / name / "csv/output" / report).read_bytes(),
                                         (root / name / "protobuf/output" / report).read_bytes())
                    self.assertEqual((root / name / "csv/canonical.rank0.txt").read_bytes(),
                                     (root / name / "protobuf/canonical.rank0.txt").read_bytes())
                    self.assertFalse(list((root / name / "protobuf/runlog").rglob("*.csv")))
                    for prefix in ("TaskTrace_", "PacketTrace_", "PortTrace_"):
                        self.assertTrue(any(path.startswith(prefix) for path in actual), prefix)
                    self.assertTrue(
                        json.loads((export / "export-info.json").read_text())["input_set_complete"]
                    )


if __name__ == "__main__":
    unittest.main()
