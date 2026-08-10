import importlib.util
import sys
import unittest
from pathlib import Path


def load_ten_phase_model_module():
    repo_root = Path(__file__).resolve().parents[2]
    script_path = (
        repo_root
        / ".codex/skills/openusim-theory-validate/scripts/ten_phase_model.py"
    )
    spec = importlib.util.spec_from_file_location("openusim_ten_phase_model", script_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class TenPhaseModelRankingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = load_ten_phase_model_module()

    def test_competition_ranking_preserves_equal_times(self):
        results = [
            {"algorithm": "ar_ring", "status": "completed", "total_time_ns": 256.0},
            {"algorithm": "ar_rhd", "status": "completed", "total_time_ns": 128.0},
            {"algorithm": "ar_fullmesh", "status": "completed", "total_time_ns": 64.0},
            {"algorithm": "ar_nhr", "status": "completed", "total_time_ns": 128.0},
            {"algorithm": "ar_nhr_oneshot", "status": "failed", "total_time_ns": None},
        ]

        successful, ranks = self.module.rank_completed_results(results)

        self.assertEqual(
            [result["algorithm"] for result in successful],
            ["ar_fullmesh", "ar_nhr", "ar_rhd", "ar_ring"],
        )
        self.assertEqual(
            ranks,
            {
                "ar_fullmesh": 1,
                "ar_nhr": 2,
                "ar_rhd": 2,
                "ar_ring": 4,
            },
        )
        self.assertNotIn("ar_nhr_oneshot", ranks)


if __name__ == "__main__":
    unittest.main()
