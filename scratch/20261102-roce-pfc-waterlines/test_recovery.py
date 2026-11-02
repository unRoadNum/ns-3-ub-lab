#!/usr/bin/env python3
"""Exercise interruption/worker/launcher failures without launching simulations."""
import importlib.util
import json
import pathlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

PACKAGE = pathlib.Path(__file__).resolve().parent


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, PACKAGE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def completed(row):
    return {**row, "status": "success", "returncode": 0, "checks": {},
            "measurement_valid": True, "successful_operations": 64, "executions": 64,
            "tuning_goal_matched": True}


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = pathlib.Path(self.temporary.name)
        self.module = load("waterline_test", "sweep.py")
        self.module.ROOT = self.root
        self.module.engine.ROOT = self.root
        self.module.engine.RESULTS = self.root / "results"
        self.module.engine.RESULTS.mkdir()

    def matrix(self, *names):
        rows = [{"case_id": name} for name in names]
        (self.root / "matrix.yaml").write_text(json.dumps(rows))
        return rows

    def fake_run(self, row):
        directory = self.root / "results" / row["case_id"]
        directory.mkdir()
        (directory / "console.log").write_text("new run\n")
        result = completed(row)
        (directory / "summary.json").write_text(json.dumps(result))
        return result

    def test_completed_child_is_recovered_without_launch(self):
        row = self.matrix("completed")[0]
        self.fake_run(row)
        with patch.object(self.module.engine, "run_case") as launch:
            results = self.module.run(2)
        launch.assert_not_called()
        self.assertEqual(results[0]["status"], "success")
        self.assertEqual(json.loads((self.root / "results/summary.json").read_text())[0]["case_id"], "completed")
        self.assertEqual((self.root / "results/completed/console.log").read_text(), "new run\n")

    def test_partial_directory_is_preserved_before_retry(self):
        self.matrix("partial")
        directory = self.root / "results/partial"
        directory.mkdir()
        (directory / "console.log").write_text("partial output\n")
        (directory / "summary.json").write_text("[]")
        with patch.object(self.module.engine, "run_case", side_effect=self.fake_run):
            results = self.module.run(1)
        saved = self.root / "results/attempts/partial-attempt-1/console.log"
        self.assertEqual(saved.read_text(), "partial output\n")
        self.assertEqual(results[0]["status"], "success")
        self.assertEqual((directory / "console.log").read_text(), "new run\n")

    def test_truncated_aggregate_recovers_completed_children(self):
        row = self.matrix("completed")[0]
        self.fake_run(row)
        (self.root / "results/summary.json").write_text("[{\n")
        with patch.object(self.module.engine, "run_case") as launch:
            results = self.module.run(1)
        launch.assert_not_called()
        self.assertEqual(results[0]["status"], "success")
        self.assertEqual((self.root / "results/attempts/summary-attempt-1.json").read_text(), "[{\n")
        self.assertEqual(len(json.loads((self.root / "results/summary.json").read_text())), 1)

    def test_worker_exception_does_not_discard_other_results(self):
        self.matrix("broken", "other")

        def launch(row):
            if row["case_id"] == "broken":
                directory = self.root / "results/broken"
                directory.mkdir()
                (directory / "console.log").write_text("before worker error\n")
                raise OSError("worker failed")
            return self.fake_run(row)

        with patch.object(self.module.engine, "run_case", side_effect=launch):
            results = self.module.run(2)
        self.assertEqual([r["status"] for r in results], ["failed", "success"])
        self.assertIn("worker failed", results[0]["execution_error"])
        self.assertEqual((self.root / "results/broken/console.log").read_text(), "before worker error\n")
        self.assertTrue((self.root / "results/broken/worker-error.json").is_file())
        self.assertEqual(len(json.loads((self.root / "results/summary.json").read_text())), 2)

    def test_short_timeout_and_launch_error_preserve_output_and_continue(self):
        short = load("short_test", "short_screen.py")
        short.ROOT, short.REPO = self.root, self.root
        short.sweep.engine.BINARY = self.root / "binary"
        base = self.root / "scratch/20261029-roce-demos/02-incast"
        base.mkdir(parents=True)
        (base / "workload.txt").write_text("# test process boundary\n")
        (self.root / "cases").mkdir()
        rows = []
        for n, (ecn, pfc) in enumerate((("late", "large"), ("late", "xlarge"), ("high", "xlarge"))):
            directory = self.root / f"reference-{n}"
            directory.mkdir()
            (directory / "roce.conf").write_text("SourceCount 4\n")
            rows.append(dict(ecn_profile=ecn, pfc_profile=pfc, run=1, case_dir=directory.name))
        (self.root / "matrix.yaml").write_text(json.dumps(rows))
        failures = [subprocess.TimeoutExpired(["binary"], 120, output=b"RESULT endpoint=", stderr=b"partial stderr\n"),
                    OSError("missing binary")]
        returns = failures + [subprocess.CompletedProcess(["binary"], 0, "", "") for _ in range(4)]
        with patch.object(short.subprocess, "run", side_effect=returns) as launch:
            self.assertEqual(short.main(), 1)
        self.assertEqual(launch.call_count, 6)
        output = self.root / "results/short-screen"
        summaries = json.loads((output / "summary.json").read_text())
        self.assertEqual(len(summaries), 6)
        self.assertEqual(summaries[0]["execution_status"], "timeout")
        self.assertIn("parse_error", summaries[0])
        self.assertIn("partial stderr", (output / (summaries[0]["case_id"] + ".log")).read_text())
        self.assertEqual(summaries[1]["execution_status"], "launch_error")
        self.assertTrue(all(r["execution_status"] == "completed" for r in summaries[2:]))


    def test_ai_short_truncated_observer_preserves_output_and_continues(self):
        short = load("ai_short_test", "short_screen.py")
        short.ROOT, short.REPO = self.root, self.root
        short.sweep.engine.BINARY = self.root / "binary"
        base = self.root / "scratch/20261029-roce-demos/02-incast"
        base.mkdir(parents=True)
        (base / "workload.txt").write_text("# test process boundary\n")
        (self.root / "cases").mkdir()
        reference = self.root / "reference"
        reference.mkdir()
        (reference / "roce.conf").write_text("SourceCount 4\n")
        (self.root / "matrix.yaml").write_text(json.dumps([
            dict(ecn_profile="late", pfc_profile="xlarge", run=1, case_dir="reference")]))
        partial = "".join(
            f"PORT index={index} frames=0 frame_bytes=0 wire_bytes=0 wire_time_ns=0 "
            "pfc_pauses=0 rate_bps=100000000000 first_tx_ns=-1 last_tx_end_ns=-1 "
            "pfc_pause_episodes=0 pfc_paused_priority_ns=0\n" for index in (0, 2, 4, 6))
        partial += "SWITCH ecn_marks=1 peak_ingress_queue_bytes="
        returns = [subprocess.TimeoutExpired(["binary"], 120, output=partial.encode())]
        returns += [subprocess.CompletedProcess(["binary"], 0, "", "") for _ in range(8)]
        with patch.object(short.subprocess, "run", side_effect=returns) as launch:
            self.assertEqual(short.main(ai_only=True), 1)
        self.assertEqual(launch.call_count, 9)
        output = self.root / "results/ai-short"
        summaries = json.loads((output / "summary.json").read_text())
        self.assertEqual(len(summaries), 9)
        self.assertFalse(summaries[0]["pfc_observer_valid"])
        self.assertIn("ValueError", summaries[0]["observer_parse_error"])
        self.assertIn("peak_ingress_queue_bytes=", (output / "ai-short-a10-r1.log").read_text())
        self.assertEqual(summaries[-1]["execution_status"], "completed")


class AiAnalysisTest(unittest.TestCase):
    def setUp(self):
        self.module = load("ai_analysis_test", "ai_only.py")
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.module.ROOT = pathlib.Path(self.temporary.name)
        self.rows = [dict(case_id=f"ai-only-a{ai}-r{run}", run=run, status="success",
                          comparison_status="matched", tuning_goal_matched=True,
                          measurement_valid=True, steady_start_ns=100000, steady_end_ns=200000,
                          overrides={"RateAi": f"{ai}Mbps"},
                          **{metric: 1 for metric in self.module.METRICS})
                     for ai in self.module.LEVELS for run in (1, 2, 3)]

    def test_missing_repeat_is_reported_and_cannot_be_plotted_as_three(self):
        self.rows.pop(1)
        records = self.module.summarize(self.rows)
        self.assertEqual(records[0]["runs"], 2)
        self.assertEqual(records[0]["missing_runs"], "2")
        self.assertEqual(records[0]["jain_n"], 2)
        with self.assertRaisesRegex(ValueError, "AI10.*RngRun1/2/3"):
            self.module.validate_plot_samples(self.rows)

    def test_failed_or_missing_metric_is_visible_and_cannot_be_plotted_as_complete(self):
        self.module.validate_plot_samples(self.rows)
        self.rows[0]["status"] = "failed"
        records = self.module.summarize(self.rows)
        self.assertEqual(records[0]["failed_runs"], 1)
        self.assertEqual(records[0]["jain_n"], 2)
        with self.assertRaisesRegex(ValueError, "failed or invalid measurement"):
            self.module.validate_plot_samples(self.rows)
        self.rows[0]["status"] = "success"
        self.rows[0].pop("jain")
        records = self.module.summarize(self.rows)
        self.assertEqual(records[0]["jain_n"], 2)
        with self.assertRaisesRegex(ValueError, "missing/nonfinite jain"):
            self.module.validate_plot_samples(self.rows)


if __name__ == "__main__":
    unittest.main()
