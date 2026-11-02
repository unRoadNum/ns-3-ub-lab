"""Real LastAck recovery retains raw views, summaries and existing consumers."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_families import PROGRAM, ROOT, TOOLS, prepare_case

sys.path.insert(0, str(TOOLS))
from trace_analysis.api import export_trace, open_trace

SOURCE = ROOT / "scratch/reliable-rerouting/2nodes_reliable-rerouting"
RAW = ("reliable_rerouting.csv", "reliable_rerouting_occupancy_events.csv")


class TraceReroutingTest(unittest.TestCase):
    def test_callback_boundaries(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get("UB_TRACE_REROUTING_FIXTURES", temporary)) / "callbacks"
            root.mkdir(parents=True)
            result = subprocess.run(
                [
                    str(ROOT / "build/utils/ns3.44-test-runner"),
                    "--test-name=unified-bus-protobuf-trace",
                    "--verbose",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=60,
                env={**os.environ, "UB_PROTOBUF_REROUTING_OUTPUT": str(root)},
            )
            (root / "recorder.log").write_text(result.stdout + result.stderr)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            repetitions = int(os.environ.get("UB_PROTOBUF_TERMINAL_REPETITIONS", "1"))
            for format in ("protobuf", "protobuf-batch"):
                export = root / ("export-" + format)
                export_trace(root / format, output_dir=export)
                for name in RAW:
                    self.assertEqual((root / "csv/output" / name).read_bytes(),
                                     (export / name).read_bytes())
                    with open_trace(root / "csv/output" / name) as reader:
                        original = [r.fields for r in reader]
                    with open_trace(root / format / "runlog/protobuf" /
                                    name.replace('.csv', '.pbtrace')) as reader:
                        self.assertEqual([r.fields for r in reader], original)
                        self.assertEqual(reader.status.state, 'complete')
                    self.assertEqual(len(original), (4 if 'occupancy' in name else 2) * repetitions)
                    if 'occupancy' in name:
                        self.assertEqual(len({r['stage'] for r in original}), 4)
                    else:
                        self.assertEqual(original[0]['old_output'], 0)
                        self.assertIsNone(original[1]['old_output'])
                summary = "reliable_rerouting_occupancy_summary.csv"
                self.assertEqual((root / "csv/output" / summary).read_bytes(),
                                 (root / format / "output" / summary).read_bytes())

    def test_production_gate_independence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get("UB_TRACE_REROUTING_FIXTURES", temporary)) / "gates"
            for name, master, packet, detail, armed in (
                ("master-off", False, False, True, True),
                ("packet-off", True, False, True, True),
                ("detail-off", True, True, False, True),
                ("unarmed", True, True, True, False),
            ):
                for format in ("csv", "protobuf", "protobuf-batch"):
                    with self.subTest(mode=name, format=format):
                        case = root / name / format
                        prepare_case(SOURCE, case, format)
                        if not armed:
                            (case / "link_fault.csv").unlink()
                        with (case / "network_attribute.txt").open("a") as config:
                            config.write(f'global UB_TRACE_ENABLE "{str(master).lower()}"\n')
                            config.write(
                                f'global UB_PACKET_TRACE_ENABLE "{str(packet).lower()}"\n'
                            )
                            config.write(
                                f'default ns3::UbReliableRerouting::TraceOccupancyEvents "{str(detail).lower()}"\n'
                            )
                            config.write(
                                f'default ns3::UbLink::EnableReliableRerouting "{str(armed).lower()}"\n'
                            )
                        result = subprocess.run(
                            [str(PROGRAM), f"--case-path={case}"],
                            cwd=ROOT,
                            capture_output=True,
                            text=True,
                            timeout=30,
                        )
                        (case / "run.log").write_text(result.stdout + result.stderr)
                        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                        raw_root = case / ("output" if format == "csv" else "runlog/protobuf")
                        suffix = ".csv" if format == "csv" else ".pbtrace"
                        self.assertEqual(
                            (raw_root / ("reliable_rerouting" + suffix)).exists(),
                            master and packet and armed,
                        )
                        self.assertEqual(
                            (
                                raw_root / ("reliable_rerouting_occupancy_events" + suffix)
                            ).exists(),
                            detail and armed,
                        )
                        self.assertEqual(
                            (case / "output/reliable_rerouting_occupancy_summary.csv").exists(),
                            armed,
                        )

    def test_production_recovery(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(os.environ.get("UB_TRACE_REROUTING_FIXTURES", temporary))
            for format in ("csv", "protobuf", "protobuf-batch"):
                case = root / format
                prepare_case(SOURCE, case, format)
                with (case / "network_attribute.txt").open("a") as config:
                    config.write(
                        'default ns3::UbReliableRerouting::TraceOccupancyEvents "true"\n'
                    )
                    config.write('global UB_LIFECYCLE_TRACE_LEVEL "DETAIL"\n')
                    for name in (
                        "QUEUE_TRACE_ENABLE",
                        "RECORD_PKT_TRACE",
                        "FLOW_CONTROL_TRACE_ENABLE",
                        "CONGESTION_CONTROL_TRACE_ENABLE",
                        "TPG_PHASE_TRACE_ENABLE",
                        "TP_DEBUG_ENABLE",
                        "PARSE_TRACE_ENABLE",
                    ):
                        config.write(f'global UB_{name} "true"\n')
                    config.write(
                        f'global UB_PYTHON_SCRIPT_PATH "{TOOLS / "trace_analysis/parse_trace.py"}"\n'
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
                    timeout=60,
                )
                (case / "run.log").write_text(result.stdout + result.stderr)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            for format in ("protobuf", "protobuf-batch"):
                self.compare_recovery(root, format)

    def compare_recovery(self, root, format):
        output = root / ("export-" + format)
        export_trace(root / format, output_dir=output)
        old = {p.name: p.read_bytes() for p in (root / "csv/runlog").glob("*.csv")}
        old.update({name: (root / "csv/output" / name).read_bytes() for name in RAW})
        self.assertEqual({p.name: p.read_bytes() for p in output.glob("*.csv")}, old)
        for name in RAW:
            self.assertFalse((root / f"{format}/output" / name).exists())
            with open_trace(root / "csv/output" / name) as reader:
                csv_rows = [record.fields for record in reader]
            with open_trace(
                root / f"{format}/runlog/protobuf" / name.replace(".csv", ".pbtrace")
            ) as reader:
                self.assertEqual([record.fields for record in reader], csv_rows)
        for name in (
            "reliable_rerouting_occupancy_summary.csv",
            "task_statistics.csv",
            "throughput.csv",
        ):
            self.assertEqual(
                (root / "csv/output" / name).read_bytes(),
                (root / f"{format}/output" / name).read_bytes(),
            )
        self.assertEqual(
            (root / "csv/canonical.rank0.txt").read_bytes(),
            (root / f"{format}/canonical.rank0.txt").read_bytes(),
        )
        self.assertFalse(list((root / f"{format}/runlog").rglob("*.csv")))
        # Reuse the scenario's independent protocol checker on a separate readable view.
        view = root / ("readable-case-" + format)
        shutil.copytree(root / format, view, ignore=shutil.ignore_patterns("runlog"))
        for name in RAW:
            shutil.copy2(output / name, view / "output" / name)
        result = subprocess.run(
            [sys.executable, str(SOURCE / "check_results.py"), str(view)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        (root / ("checker-" + format + ".log")).write_text(result.stdout + result.stderr)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
