"""Guard benchmark conclusions against noisy timing and lost failed observations."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest

from summarize_benchmark import summarize


class BenchmarkSummaryTest(unittest.TestCase):
    def test_overlapping_times_remain_inconclusive_despite_smaller_files(self):
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory)
            rows, ledger = [], {}
            for treatment, seconds, size in (
                ("baseline-csv", [2, 3, 4, 5, 6], 100),
                ("protobuf", [1, 2, 3, 4, 5], 80),
            ):
                for repetition, wall_s in enumerate(seconds, 1):
                    name = f"{treatment}-{repetition}"
                    case = package / name
                    case.mkdir()
                    rows.append(
                        dict(
                            case_id=name,
                            block_id="clos-balanced",
                            treatment=treatment,
                            repetition=repetition,
                            ranks=1,
                            case_dir=str(case),
                        )
                    )
                    ledger[name] = {"status": "success"}
                    (case / "metrics.json").write_text(
                        json.dumps(
                            dict(
                                wall_s=wall_s,
                                raw_bytes=size,
                                records=10,
                                bytes_per_event=size / 10,
                                user_s=1,
                                system_s=0,
                                peak_rss_kib=100,
                                phases_s=dict(
                                    config=[0], run=[wall_s], trace=[0], total=[wall_s]
                                ),
                                analysis={"wall_s": 1},
                                export={"wall_s": 1},
                                raw_inventory={},
                            )
                        )
                    )
            result = self.run_summary(package, rows, ledger)
            item = result["comparisons"]["clos-balanced/protobuf"]
            self.assertEqual(item["classification"], "inconclusive")
            self.assertEqual(item["time_classification"], "inconclusive")
            self.assertEqual(item["space_classification"], "matched")

    def test_failed_measurement_survives_without_metrics_file(self):
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory)
            measurement = {"wall_s": 180.1, "returncode": -9, "timed_out": True}
            (package / "run-measurement.json").write_text(json.dumps(measurement))
            rows = [
                dict(
                    case_id="failed",
                    block_id="clos-balanced",
                    treatment="protobuf",
                    repetition=1,
                    case_dir=str(package),
                )
            ]
            ledger = {
                "failed": {
                    "status": "failed",
                    "error": "run timed out",
                    "measurements": {"run-measurement.json": measurement},
                }
            }
            result = self.run_summary(package, rows, ledger)
            row = result["cases"][0]
            self.assertEqual(row["measurements"]["run-measurement.json"], measurement)
            self.assertEqual(row["wall_s"], 180.1)
            self.assertTrue(Path(row["evidence"]).exists())
            self.assertTrue(all(Path(p).exists() for p in row["measurement_evidence"].values()))
            self.assertEqual(result["summaries"], {})

    def run_summary(self, package, rows, ledger):
        for name, value in (
            ("matrix.yaml", rows),
            ("ledger.json", ledger),
            ("provenance.json", {}),
        ):
            (package / name).write_text(json.dumps(value))
        with redirect_stdout(io.StringIO()):
            summarize(package)
        return json.loads((package / "results.json").read_text())


if __name__ == "__main__":
    unittest.main()
