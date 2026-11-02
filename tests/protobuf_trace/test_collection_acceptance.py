"""The approved five-pair collection release gate, including negative evidence."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import all_family_collection as collection
from all_family_collection import evaluate_pairs


def complete_rows():
    rows = []
    for repetition in ("warmup", 1, 2, 3, 4, 5):
        for variant, cpu, raw in (("A", 100.0, 300), ("B", 99.0, 299)):
            rows.append(dict(repetition=repetition, variant=variant, status="passed",
                             evidence_matched=True, cpu_s=cpu, raw_bytes=raw))
    return rows


class CollectionAcceptanceTest(unittest.TestCase):
    def test_resource_sampling_tolerates_atomic_publication_rename(self):
        vanished, stable = Mock(), Mock()
        vanished.is_file.return_value = stable.is_file.return_value = True
        vanished.stat.side_effect = FileNotFoundError("published under final name")
        stable.stat.return_value = SimpleNamespace(st_size=10)
        package = Mock()
        package.rglob.return_value = [vanished, stable]
        with patch.object(collection.shutil, "disk_usage", return_value=SimpleNamespace(free=1000)):
            self.assertIsNone(collection.resource_problem(package, 100, 50))

    def test_all_five_strictly_lower_pass_without_minimum_percentage(self):
        rows = complete_rows()
        for row in rows:
            if row["variant"] == "B":
                row["cpu_s"] = 99.97
        result = evaluate_pairs(rows)
        self.assertEqual(result["status"], "passed")
        self.assertTrue(result["cpu_passed"])
        self.assertTrue(result["space_passed"])
        self.assertEqual(len(result["pairs"]), 5)

    def test_one_reverse_pair_fails_even_when_median_is_lower(self):
        rows = complete_rows()
        rows[-1]["cpu_s"] = 101
        result = evaluate_pairs(rows)
        self.assertEqual(result["status"], "not_met")
        self.assertFalse(result["cpu_passed"])
        self.assertTrue(result["space_passed"])

    def test_rounding_uncertainty_is_not_a_cpu_improvement(self):
        for candidate in (100.0, 99.99, 99.98):
            with self.subTest(candidate=candidate):
                rows = complete_rows()
                rows[-1]["cpu_s"] = candidate
                self.assertFalse(evaluate_pairs(rows)["cpu_passed"])

    def test_space_must_be_strictly_smaller_in_every_pair(self):
        rows = complete_rows()
        rows[-1]["raw_bytes"] = 300
        result = evaluate_pairs(rows)
        self.assertEqual(result["status"], "not_met")
        self.assertTrue(result["cpu_passed"])
        self.assertFalse(result["space_passed"])

    def test_warmup_is_required_but_does_not_enter_performance_statistics(self):
        rows = complete_rows()
        rows[1].update(cpu_s=200, raw_bytes=400)
        self.assertEqual(evaluate_pairs(rows)["status"], "passed")
        with self.assertRaises(ValueError):
            evaluate_pairs(rows[2:])

    def test_collection_metrics_cannot_pass_before_logical_validation(self):
        rows = complete_rows()
        rows[-1].update(status="collected_pending_logical_validation", evidence_matched=False)
        with self.assertRaises(ValueError):
            evaluate_pairs(rows)

    def test_missing_duplicate_failed_or_invalid_evidence_never_passes(self):
        variants = []
        rows = complete_rows(); variants.append(rows[:-1])
        rows = complete_rows(); rows[-1] = dict(rows[-2]); variants.append(rows)
        rows = complete_rows(); rows[-1]["status"] = "failed"; variants.append(rows)
        rows = complete_rows(); rows[-1]["evidence_matched"] = False; variants.append(rows)
        for rows in variants:
            with self.subTest(rows=rows[-1]):
                with self.assertRaises(ValueError):
                    evaluate_pairs(rows)


if __name__ == "__main__":
    unittest.main()
