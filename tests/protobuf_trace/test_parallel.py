"""Production parallel archive and automatic-analysis integration (MPI/MTP build required)."""

import csv
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest

from test_families import PROGRAM, ROOT, TOOLS, prepare_case

sys.path.insert(0, str(TOOLS))
from trace_analysis.api import export_trace


class ParallelTraceTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(os.environ.get("UB_TRACE_PARALLEL_FIXTURES", self.temporary.name))
        self.root.mkdir(parents=True, exist_ok=True)

    def prepare(
        self,
        name,
        format,
        ranks=1,
        detailed=True,
        analysis=True,
        pairs=1,
        data_size=None,
        ordered_pairs=False,
    ):
        case = self.root / name / format
        prepare_case(ROOT / "scratch/ub-mpi-minimal", case, format)
        if ranks == 1:
            node = case / "node.csv"
            node.write_text(node.read_text().replace("1,DEVICE,1,1ns,,1", "1,DEVICE,1,1ns,,0"))
        # Duplicate the existing independent two-node case. Hybrid needs at least two
        # local LPs per rank to start an actual worker beside the main thread.
        if pairs > 1 or data_size is not None:
            for name, node_columns in (
                ("node.csv", ("nodeId",)),
                ("topology.csv", ("nodeId1", "nodeId2")),
                ("routing_table.csv", ("nodeId", "dstNodeId")),
                ("traffic.csv", ("sourceNode", "destNode")),
            ):
                path = case / name
                with path.open() as source:
                    reader = csv.DictReader(source)
                    fields, rows = reader.fieldnames, list(reader)
                with path.open("w", newline="") as target:
                    writer = csv.DictWriter(target, fieldnames=fields)
                    writer.writeheader()
                    for pair in range(pairs):
                        for original in rows:
                            row = dict(original)
                            for column in node_columns:
                                row[column] = str(int(row[column]) + pair * 2)
                            if name == "traffic.csv":
                                row["taskId"] = str(int(row["taskId"]) + pair * len(rows))
                                if data_size is not None:
                                    row["dataSize(Byte)"] = str(data_size)
                                if ordered_pairs:
                                    row["phaseId"] = str(pair)
                                    row["dependOnPhases"] = str(pair - 1) if pair else ""
                            writer.writerow(row)
        with (case / "network_attribute.txt").open("a") as config:
            config.write(
                f'global UB_LIFECYCLE_TRACE_LEVEL "{"DETAIL" if detailed else "OFF"}"\n'
            )
            config.write(f'global UB_RECORD_PKT_TRACE "{str(detailed).lower()}"\n')
            config.write(f'global UB_PARSE_TRACE_ENABLE "{str(analysis).lower()}"\n')
            config.write(
                f'global UB_PYTHON_SCRIPT_PATH "{TOOLS / "trace_analysis/parse_trace.py"}"\n'
            )
        return case

    def run_case(self, case, ranks=1, threads=1, *, success=True, extra=(), env=None):
        command = [
            str(PROGRAM),
            f"--case-path={case}",
            f"--mtp-threads={threads}",
            f"--canonical-output={case / 'canonical'}",
            *extra,
        ]
        if ranks > 1:
            command = [
                "mpiexec",
                "--oversubscribe",
                "--bind-to",
                "none",
                "-n",
                str(ranks),
                *command,
            ]
        return self.run_command(command, [case], case / "run.log", success=success, env=env)

    def run_command(self, command, cases, log_path, *, success=True, env=None):
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
            env={**os.environ, **(env or {})},
        )
        timed_out = False
        try:
            stdout, stderr = process.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            stdout, stderr = process.communicate()
            timed_out = True
        result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
        log_path.write_text(result.stdout + result.stderr)
        remaining = []
        for entry in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                command_line = entry.read_bytes().split(b"\0")
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                continue
            if str(PROGRAM).encode() in command_line and any(
                f"--case-path={case}".encode() in command_line for case in cases
            ):
                remaining.append(int(entry.parent.name))
        self.assertEqual(remaining, [], "Launcher left simulation processes running")
        self.assertFalse(
            timed_out, "Parallel run exceeded 30-second watchdog; this is a failure"
        )
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result

    def test_production_modes(self):
        for mode, ranks, threads in (
            ("local", 1, 1),
            ("mtp", 1, 2),
            ("mpi", 2, 1),
            ("hybrid", 2, 2),
        ):
            with self.subTest(mode=mode):
                for format in ("csv", "protobuf"):
                    # Concurrent independent births have run-dependent legacy Packet UIDs,
                    # even CSV versus CSV. Preserve exact bytes with existing phase ordering;
                    # the failure suite separately exercises concurrent worker writes.
                    case = self.prepare(mode, format, ranks, pairs=2, ordered_pairs=True)
                    self.run_case(case, ranks, threads)
                pair = self.root / mode
                view = pair / "view"
                info = export_trace(pair / "protobuf", output_dir=view)
                self.assertTrue(info["input_set_complete"])
                expected_paths = {path.name for path in (pair / "csv/runlog").glob("*.csv")}
                actual_paths = [Path(source["output_path"]).name for source in info["sources"]]
                self.assertEqual(len(actual_paths), len(set(actual_paths)))
                self.assertEqual(set(actual_paths), expected_paths, mode)
                for source in info["sources"]:
                    expected = pair / "csv/runlog" / Path(source["output_path"]).name
                    self.assertEqual(
                        (view / source["output_path"]).read_bytes(),
                        expected.read_bytes(),
                        f"{mode}: {expected.name}",
                    )
                for name in ("task_statistics.csv", "throughput.csv"):
                    self.assertEqual(
                        (pair / "csv/output" / name).read_bytes(),
                        (pair / "protobuf/output" / name).read_bytes(),
                        mode,
                    )
                canonical = {path.name for path in (pair / "csv").glob("canonical.rank*.txt")}
                self.assertTrue(canonical)
                self.assertEqual(
                    canonical,
                    {path.name for path in (pair / "protobuf").glob("canonical.rank*.txt")},
                )
                for name in canonical:
                    self.assertEqual(
                        (pair / "csv" / name).read_bytes(),
                        (pair / "protobuf" / name).read_bytes(),
                    )

    def test_manifest_keeps_zero_event_ranks(self):
        case = self.prepare("empty-rank", "protobuf", ranks=3, detailed=False, analysis=False)
        with (case / "network_attribute.txt").open("a") as config:
            config.write('global UB_PACKET_TRACE_ENABLE "false"\n')
            config.write('global UB_PORT_TRACE_ENABLE "false"\n')
        self.run_case(case, ranks=3)
        manifest = json.loads((case / "runlog/protobuf/manifest.json").read_text())
        self.assertEqual([r["rank"] for r in manifest["ranks"]], [0, 1, 2])
        self.assertEqual(manifest["ranks"][2]["files"], [])
        self.assertTrue(manifest["ranks"][0]["files"])
        export_trace(case, output_dir=self.root / "empty-rank-view")

    def test_analysis_runs_once_disabled_never_and_failure_propagates(self):
        for enabled, fail in ((True, False), (False, False), (True, True)):
            name = f"analysis-{enabled}-{fail}"
            case = self.prepare(name, "protobuf", ranks=2, analysis=enabled)
            script = case / "analysis_probe.py"
            script.write_text(
                "from pathlib import Path\nimport sys\n"
                "with (Path(sys.argv[1])/'analysis-invocations').open('a') as out: out.write('one\\n')\n"
                f"raise SystemExit({7 if fail else 0})\n"
            )
            with (case / "network_attribute.txt").open("a") as config:
                config.write(f'global UB_PYTHON_SCRIPT_PATH "{script}"\n')
            self.run_case(case, ranks=2, threads=2, success=not fail)
            marker = case / "analysis-invocations"
            self.assertEqual(
                marker.read_text() if marker.exists() else "", "one\n" if enabled else ""
            )
            # Analysis failure does not invalidate the already finalized raw archive.
            export_trace(case, output_dir=self.root / (name + "-view"))


if __name__ == "__main__":
    unittest.main()
