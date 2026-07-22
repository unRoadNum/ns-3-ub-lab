from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
MATRIX_PATH = PACKAGE_ROOT / "matrix.yaml"
THEORY_TOOL = (
    REPO_ROOT
    / ".codex"
    / "skills"
    / "openusim-theory-validate"
    / "scripts"
    / "theory_validate.py"
)
REQUIRED_INPUTS = (
    "node.csv",
    "topology.csv",
    "routing_table.csv",
    "traffic.csv",
    "network_attribute.txt",
)


def summarize(case_id: str, summary_path: Path, duration_seconds: float) -> dict:
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    return {
        "case_id": case_id,
        "status": "success",
        "duration_seconds": round(duration_seconds, 3),
        "completion_lower_bound_ns": summary["theory_completion_time_lower_bound_ns"],
        "per_rank_bandwidth_upper_bound_Gbps": summary[
            "theory_per_rank_bandwidth_upper_bound_Gbps"
        ],
        "aggregate_payload_bandwidth_upper_bound_Gbps": summary[
            "theory_aggregate_payload_bandwidth_upper_bound_Gbps"
        ],
        "wire_bandwidth_upper_bound_Gbps": summary[
            "theory_wire_bandwidth_upper_bound_Gbps"
        ],
        "bottleneck_type": summary["bottleneck_type"],
        "bottleneck_resource": summary["bottleneck_resource"],
        "multipath_phase_count": summary["multipath_phase_count"],
        "scipy_used": summary["scipy_used"],
        "artifacts": [
            str(summary_path.relative_to(PACKAGE_ROOT)).replace("\\", "/"),
            str((summary_path.parent / "theory_report.md").relative_to(PACKAGE_ROOT)).replace(
                "\\", "/"
            ),
        ],
    }


def calculate_case(case_id: str) -> dict:
    case_dir = PACKAGE_ROOT / "cases" / case_id
    missing = [name for name in REQUIRED_INPUTS if not (case_dir / name).is_file()]
    if missing:
        return {
            "case_id": case_id,
            "status": "blocked-preparation",
            "failure": f"missing prepared inputs: {missing}",
        }

    started = time.perf_counter()
    command = [
        sys.executable,
        str(THEORY_TOOL),
        "--case-dir",
        str(case_dir),
        "--mode",
        "pre",
        "--bytes-per-rank",
        "32MB",
    ]
    try:
        result = subprocess.run(
            command,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
            timeout=1200,
        )
    except subprocess.TimeoutExpired as error:
        return {
            "case_id": case_id,
            "status": "failed",
            "failure": f"theory timeout after {error.timeout} seconds",
            "duration_seconds": round(time.perf_counter() - started, 3),
        }
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "unknown error").strip()
        return {
            "case_id": case_id,
            "status": "failed",
            "failure": detail[-4000:],
            "duration_seconds": round(time.perf_counter() - started, 3),
        }

    summary_path = case_dir / "output" / "theory_summary.json"
    report_path = case_dir / "output" / "theory_report.md"
    if not summary_path.is_file() or not report_path.is_file():
        return {
            "case_id": case_id,
            "status": "failed",
            "failure": "theory command succeeded without both required case-local artifacts",
            "duration_seconds": round(time.perf_counter() - started, 3),
        }
    try:
        return summarize(case_id, summary_path, time.perf_counter() - started)
    except Exception as error:
        return {
            "case_id": case_id,
            "status": "failed",
            "failure": f"invalid theory summary: {type(error).__name__}: {error}",
            "duration_seconds": round(time.perf_counter() - started, 3),
        }


def main() -> int:
    if (PACKAGE_ROOT / "execution-selection.yaml").exists():
        raise RuntimeError("execution-selection.yaml must not exist before user run selection")
    matrix = yaml.safe_load(MATRIX_PATH.read_text(encoding="utf-8"))
    rows = matrix["cases"]
    if len(rows) != 30:
        raise ValueError(f"expected 30 matrix rows, found {len(rows)}")

    results = []
    for index, row in enumerate(rows, start=1):
        result = calculate_case(row["case_id"])
        results.append(result)
        print(json.dumps({"index": index, "total": len(rows), **result}), flush=True)
    success = sum(result["status"] == "success" for result in results)
    print(json.dumps({"summary": {"success": success, "failed": len(results) - success}}))
    return 0 if success == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
