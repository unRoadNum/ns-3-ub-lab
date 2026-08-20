#!/usr/bin/env python3
"""Validate planning-package identity and path coverage without third-party modules."""

from __future__ import annotations

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent
EXPECTED_COUNT = 25


def values(path: Path, key: str) -> list[str]:
    pattern = re.compile(rf"^\s*-?\s*{re.escape(key)}:\s*(\S+)\s*$")
    found = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = pattern.match(line)
        if match:
            found.append(match.group(1).strip("'\""))
    return found


def require_unique(name: str, items: list[str]) -> None:
    if len(items) != EXPECTED_COUNT:
        raise SystemExit(f"{name}: expected {EXPECTED_COUNT}, got {len(items)}")
    if len(set(items)) != EXPECTED_COUNT:
        raise SystemExit(f"{name}: duplicate IDs found")


def require_paths(name: str, paths: list[str]) -> None:
    missing = [path for path in paths if not (ROOT / path).is_file()]
    if missing:
        raise SystemExit(f"{name}: missing referenced artifacts: {', '.join(missing)}")


def main() -> None:
    matrix_ids = values(ROOT / "matrix.yaml", "case_id")
    coverage_ids = values(ROOT / "contract-coverage.yaml", "primary_case")
    manifest_ids = values(ROOT / "command-manifest.yaml", "case_id")
    require_unique("matrix", matrix_ids)
    require_unique("coverage", coverage_ids)
    require_unique("manifest", manifest_ids)

    if set(matrix_ids) != set(coverage_ids) or set(matrix_ids) != set(manifest_ids):
        raise SystemExit("case ID sets differ across matrix, coverage, and manifest")

    specs = sorted((ROOT / "cases").glob("**/experiment-spec.md"))
    expected = sorted((ROOT / "results").glob("**/expected-result.yaml"))
    if len(specs) != EXPECTED_COUNT or len(expected) != EXPECTED_COUNT:
        raise SystemExit(
            f"artifact counts differ: specs={len(specs)}, expected-results={len(expected)}"
        )

    spec_ids = {path.parent.name for path in specs}
    result_ids = {path.parent.name for path in expected}
    if spec_ids != set(matrix_ids) or result_ids != set(matrix_ids):
        raise SystemExit("case directories do not match the declared case ID set")

    matrix_artifacts = re.findall(r"^\s*-\s+(results/\S+)\s*$", (ROOT / "matrix.yaml").read_text(encoding="utf-8"), re.M)
    require_paths("matrix", matrix_artifacts)

    expected_artifacts = []
    for expected_result in expected:
        expected_artifacts.extend(values(expected_result, "path"))
    require_paths("expected-result", expected_artifacts)

    coverage_text = (ROOT / "contract-coverage.yaml").read_text(encoding="utf-8")
    for relative_path in re.findall(r"^\s*(?:spec|expected_result):\s*(\S+)\s*$", coverage_text, re.M):
        if not (ROOT / relative_path.strip("'\"")).is_file():
            raise SystemExit(f"missing referenced artifact: {relative_path}")

    print(f"verified {EXPECTED_COUNT} contract cases and their planning artifacts")


if __name__ == "__main__":
    main()
