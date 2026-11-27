#!/usr/bin/env python3
"""Run an A5 case and write results to its original case directory."""

import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


REPOSITORY = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_directory", type=Path)
    parser.add_argument("simulator_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    case_directory = args.case_directory.resolve()
    if not (case_directory / "traffic.csv").is_file():
        parser.error(f"missing traffic.csv in {case_directory}")

    # The simulator's path option and automatic trace parser split on
    # whitespace. Use an alias that preserves results under the real case.
    with TemporaryDirectory(prefix="a5-case-", dir="/tmp") as directory:
        alias = Path(directory) / "case"
        alias.symlink_to(case_directory, target_is_directory=True)
        command = [
            sys.executable, str(REPOSITORY / "ns3"), "run", "--no-build",
            "scratch/ub-quick-example", "--", f"--case-path={alias}",
            *args.simulator_args,
        ]
        return subprocess.run(command, cwd=REPOSITORY, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
