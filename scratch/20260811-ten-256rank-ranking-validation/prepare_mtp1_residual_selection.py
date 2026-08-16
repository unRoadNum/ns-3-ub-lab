#!/usr/bin/env python3
"""Select the four residual MTP=1 timeout retries in matrix order."""

from datetime import datetime, timezone
from pathlib import Path
import shutil

import yaml


ROOT = Path(__file__).resolve().parent
MATRIX_PATH = ROOT / "matrix.yaml"
SELECTION_PATH = ROOT / "execution-selection-mtp1.yaml"
BACKUP_PATH = ROOT / "execution-selection-mtp1.before-residual-retry.yaml"
RESIDUAL_IDS = {
    "ring256__ar_fullmesh__4MB",
    "ring256__ar_fullmesh__16MB",
    "ring256__ar_nhr__16MB",
    "dragonfly256-custom__ar_fullmesh__16MB",
}


def main() -> None:
    matrix = yaml.safe_load(MATRIX_PATH.read_text(encoding="utf-8"))
    matrix_ids = [row["case_id"] for row in matrix["cases"]]
    if len(matrix_ids) != 100 or len(set(matrix_ids)) != 100:
        raise SystemExit("matrix must contain exactly 100 unique case IDs")
    if not RESIDUAL_IDS.issubset(matrix_ids):
        raise SystemExit("residual selection contains an unknown matrix case")

    selection = yaml.safe_load(SELECTION_PATH.read_text(encoding="utf-8"))
    shutil.copy2(SELECTION_PATH, BACKUP_PATH)
    selection["selection_mode"] = "single_thread_residual_timeout_retry"
    selection["run_case_ids"] = [case_id for case_id in matrix_ids if case_id in RESIDUAL_IDS]
    selection["skip_case_ids"] = [case_id for case_id in matrix_ids if case_id not in RESIDUAL_IDS]
    selection["run_case_count"] = len(selection["run_case_ids"])
    selection["skip_case_count"] = len(selection["skip_case_ids"])
    selection["ub_simulation_authorized"] = True
    selection["retry_watchdog_seconds"] = 1800
    selection["created_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    SELECTION_PATH.write_text(
        yaml.safe_dump(selection, sort_keys=False, allow_unicode=False),
        encoding="utf-8",
    )
    print(f"run_case_ids={selection['run_case_ids']}")
    print(f"run_case_count={selection['run_case_count']}")
    print(f"skip_case_count={selection['skip_case_count']}")
    print(f"backup={BACKUP_PATH}")


if __name__ == "__main__":
    main()
