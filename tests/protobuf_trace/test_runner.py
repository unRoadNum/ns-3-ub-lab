"""Serial integration checks against the already-built production runner."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "build/scratch/ns3.44-ub-quick-example"


@unittest.skipUnless(PROGRAM.is_file(), "Build ub-quick-example first")
class TracePreflightTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.case = Path(self.tmp.name)
        for source in (ROOT / "scratch/2nodes_single-tp").iterdir():
            if source.is_file():
                shutil.copy2(source, self.case / source.name)
        (self.case / "runlog").mkdir()
        self.marker = self.case / "runlog/existing-evidence"
        self.marker.write_bytes(b"preserve the previous run")
        self.old_raw = self.case / "output/reliable_rerouting.csv"
        self.old_raw.parent.mkdir()
        self.old_raw.write_bytes(b"previous rerouting evidence")

    def reject(self, values, message):
        with (self.case / "network_attribute.txt").open("a") as output:
            for name, value in values.items():
                output.write(f'global {name} "{value}"\n')
        result = subprocess.run(
            [str(PROGRAM), f"--case-path={self.case}"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(message, result.stdout + result.stderr)
        self.assertTrue(self.marker.exists(), "Invalid configuration deleted previous evidence")
        self.assertEqual(self.marker.read_bytes(), b"preserve the previous run")
        self.assertEqual(self.old_raw.read_bytes(), b"previous rerouting evidence")

    def test_invalid_budget_preserves_runlog(self):
        self.reject(
            {
                "UB_TRACE_FORMAT": "csv",
                "UB_TRACE_CHUNK_BYTES": 65536,
                "UB_TRACE_OWNER_HIGH_WATER_BYTES": 1024,
                "UB_TRACE_OWNER_LOW_WATER_BYTES": 0,
            },
            "Invalid trace buffer/descriptor budget",
        )

    def test_unknown_format_preserves_runlog(self):
        self.reject({"UB_TRACE_FORMAT": "typo"}, "Expected csv or protobuf")

    def test_zero_writer_chunk_preserves_previous_outputs(self):
        self.reject({"UB_TRACE_CHUNK_BYTES": 0},
                    "Invalid new value for global value: UB_TRACE_CHUNK_BYTES")

    def test_development_batches_require_protobuf_before_runlog_changes(self):
        self.reject({"UB_TRACE_FORMAT": "csv", "UB_TRACE_BATCH_DEVELOPMENT": "true"},
                    "Development batches require protobuf format")

    def test_analysis_subprocess_failure_reaches_runner(self):
        script = self.case / "failing analysis.py"
        script.write_text("raise SystemExit(7)\n")
        with (self.case / "network_attribute.txt").open("a") as output:
            output.write(f'global UB_PYTHON_SCRIPT_PATH "{script}"\n')
            output.write('global UB_TRACE_FORMAT "csv"\nglobal UB_PARSE_TRACE_ENABLE "true"\n')
        result = subprocess.run(
            [str(PROGRAM), f"--case-path={self.case}"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("analysis subprocess failed", result.stdout + result.stderr)

    def test_invalid_lifecycle_configuration_preserves_runlog(self):
        enabled = (
            "NS3_UB_PROTOBUF_TRACE:BOOL=ON" in (ROOT / "cmake-cache/CMakeCache.txt").read_text()
        )
        if not enabled:
            self.skipTest("Requires the optional Protobuf build")
        for values, message in (
            ({"UB_LIFECYCLE_TRACE_LEVEL": "bogus"}, "Unknown lifecycle trace level"),
            (
                {
                    "UB_LIFECYCLE_TRACE_LEVEL": "DETAIL",
                    "UB_LIFECYCLE_DETAIL_SAMPLE_STRIDE": 3,
                    "UB_LIFECYCLE_DETAIL_SAMPLE_OFFSET": 3,
                },
                "sample offset",
            ),
        ):
            with self.subTest(values=values):
                self.reject(
                    {"UB_TRACE_FORMAT": "protobuf", "UB_TRACE_ENABLE": "true", **values},
                    message,
                )

    def test_new_run_removes_only_the_two_legacy_raw_files(self):
        output = self.case / "output"
        output.mkdir(exist_ok=True)
        raw = ("reliable_rerouting.csv", "reliable_rerouting_occupancy_events.csv")
        retained = (
            "reliable_rerouting_occupancy_summary.csv",
            "task_statistics.csv",
            "throughput.csv",
            "canonical.rank0.txt",
            "user-note.txt",
        )
        for name in (*raw, *retained):
            (output / name).write_bytes(b"previous artifact")
        enabled = (
            "NS3_UB_PROTOBUF_TRACE:BOOL=ON" in (ROOT / "cmake-cache/CMakeCache.txt").read_text()
        )
        for format in ("csv", "protobuf") if enabled else ("csv",):
            with self.subTest(format=format):
                for name in raw:
                    (output / name).write_bytes(b"old raw")
                with (self.case / "network_attribute.txt").open("a") as config:
                    config.write(f'global UB_TRACE_FORMAT "{format}"\n')
                    config.write(
                        'global UB_TRACE_ENABLE "false"\nglobal UB_PARSE_TRACE_ENABLE "false"\n'
                    )
                result = subprocess.run(
                    [str(PROGRAM), f"--case-path={self.case}"],
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                for name in raw:
                    self.assertFalse((output / name).exists(), name)
                for name in retained:
                    self.assertEqual((output / name).read_bytes(), b"previous artifact", name)

    def test_unavailable_protobuf_request_preserves_runlog(self):
        enabled = (
            "NS3_UB_PROTOBUF_TRACE:BOOL=ON" in (ROOT / "cmake-cache/CMakeCache.txt").read_text()
        )
        if enabled:
            self.skipTest("Capability rejection applies to builds with Protobuf disabled")
        self.reject({"UB_TRACE_FORMAT": "protobuf"}, "Protobuf trace unavailable")


if __name__ == "__main__":
    unittest.main()
