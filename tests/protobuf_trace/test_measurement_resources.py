"""A budget failure must stop the measured process tree and remain a failed attempt."""

import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

from benchmark import measured
from all_family_baseline import resource_problem


class MeasurementResourcesTest(unittest.TestCase):
    def assert_descendant_stopped(self, child_pid):
        status = Path(f"/proc/{child_pid}/status")
        deadline = time.monotonic() + 2
        while True:
            try:
                if "State:\tZ" in status.read_text():
                    return
            except (FileNotFoundError, ProcessLookupError):
                return
            if time.monotonic() >= deadline:
                self.fail("measurement failure left the descendant running")
            time.sleep(0.01)

    def test_guard_stops_descendants_and_retains_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            child_pid = root / "child.pid"
            command = [
                "timeout", "--foreground", "--signal=TERM", "--kill-after=1s", "30",
                sys.executable,
                "-c",
                "import pathlib,subprocess,sys,time; "
                "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
                "pathlib.Path(sys.argv[1]).write_text(str(child.pid)); "
                "f=open('staged.csv','wb'); f.truncate(16*1024**3+1); f.close(); time.sleep(60)",
                str(child_pid),
            ]
            with self.assertRaisesRegex(RuntimeError, "registered 16 GiB budget"):
                measured(command, root, root, "budget", 10,
                         resource_guard=lambda: resource_problem(root) if child_pid.exists() else None)
            result = json.loads((root / "budget-measurement.json").read_text())
            self.assertEqual(result["resource_error"],
                             "incremental output exceeded the registered 16 GiB budget")
            self.assertFalse(result["timed_out"])
            self.assertNotEqual(result["returncode"], 0)
            self.assert_descendant_stopped(int(child_pid.read_text()))

    def test_inner_timeout_cleans_up_grandchild(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            child_pid = root / "child.pid"
            command = [
                "timeout", "--foreground", "--kill-after=1s", "1",
                sys.executable, "-c",
                "import pathlib,subprocess,sys,time; "
                "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
                "pathlib.Path(sys.argv[1]).write_text(str(p.pid)); time.sleep(60)",
                str(child_pid),
            ]
            with self.assertRaisesRegex(RuntimeError, "exited 124"):
                measured(command, root, root, "inner-timeout", 10)
            self.assert_descendant_stopped(int(child_pid.read_text()))

    def test_guard_error_cannot_publish_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            def unavailable():
                raise OSError("disk query failed")

            with self.assertRaisesRegex(RuntimeError, "resource monitor failed: disk query failed"):
                measured([sys.executable, "-c", "import time; time.sleep(60)"],
                         root, root, "guard-error", 10, resource_guard=unavailable)
            result = json.loads((root / "guard-error-measurement.json").read_text())
            self.assertIn("disk query failed", result["resource_error"])
            self.assertNotEqual(result["returncode"], 0)


if __name__ == "__main__":
    unittest.main()
