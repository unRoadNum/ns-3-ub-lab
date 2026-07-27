from __future__ import annotations

import os
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path

import yaml


PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parents[1]
MATRIX_PATH = PACKAGE_ROOT / "matrix.yaml"
MANIFEST_PATH = PACKAGE_ROOT / "command-manifest.yaml"
SELECTION_PATH = PACKAGE_ROOT / "execution-selection.yaml"
LEDGER_PATH = PACKAGE_ROOT / "run-ledger.md"

REQUIRED_INPUTS = (
    "experiment-spec.md",
    "node.csv",
    "topology.csv",
    "routing_table.csv",
    "traffic.csv",
    "network_attribute.txt",
)
REQUIRED_FLAGS = (
    "--rng-run=10",
    "--mtp-threads=8",
    "--dependency-visibility-delay=10ns",
    "--initial-task-start-offset-window=0ps",
    "--link-delay-offset-window=0ps",
)


def timestamp() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sanitize(value: str, limit: int = 500) -> str:
    compact = " ".join(value.split()).replace("|", "/").replace("`", "'")
    return compact[:limit] if compact else "-"


def write_ledger(lines: list[str]) -> None:
    temporary = LEDGER_PATH.with_suffix(".md.tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(LEDGER_PATH)


def replace_ledger_line(prefix: str, replacement: str) -> None:
    lines = LEDGER_PATH.read_text(encoding="utf-8").splitlines()
    indices = [index for index, line in enumerate(lines) if line.startswith(prefix)]
    if len(indices) != 1:
        raise RuntimeError(f"expected one ledger line starting with {prefix!r}, found {indices}")
    lines[indices[0]] = replacement
    write_ledger(lines)


def set_package_stage(stage: str) -> None:
    replace_ledger_line("- current package stage:", f"- current package stage: {stage}")


def initialize_execution_records(case_ids: list[str]) -> None:
    lines = LEDGER_PATH.read_text(encoding="utf-8").splitlines()
    if "## Execution Records" in lines:
        raise RuntimeError("execution records already exist; automatic retry is forbidden")

    replacements = {
        "- execution selection:": (
            "- execution selection: confirmed; `run_case_ids=45`, `skip_case_ids=0`; "
            "source `execution-selection.yaml`"
        ),
        "- simulation execution:": "- simulation execution: formally authorized; serial manifest run",
    }
    decisions_start = lines.index("## Decisions")
    decisions_end = next(
        index
        for index, line in enumerate(lines[decisions_start + 1 :], start=decisions_start + 1)
        if line.startswith("## ")
    )
    for prefix, replacement in replacements.items():
        indices = [
            index
            for index, line in enumerate(lines)
            if decisions_start < index < decisions_end and line.startswith(prefix)
        ]
        if len(indices) != 1:
            raise RuntimeError(f"expected one ledger line starting with {prefix!r}")
        lines[indices[0]] = replacement

    lines.extend(
        [
            "",
            "## Execution Records",
            "",
            "- execution approval recorded: `2026-07-27`",
            "- execution source: `command-manifest.yaml`, filtered by `execution-selection.yaml`",
            "- order: matrix order, strictly serial",
            "- timeout policy: 300 seconds per case; terminate only the current process group",
            "- retry policy: no automatic retry",
            "- checkpoint decision: `continue_full_matrix`",
            "",
            "| case_id | status | exact command | start | end | elapsed_s | return_code | failure_category | artifacts | failure |",
            "|---|---|---|---|---|---:|---:|---|---|---|",
        ]
    )
    for case_id in case_ids:
        lines.append(f"| {case_id} | pending | - | - | - | - | - | - | - | - |")
    write_ledger(lines)


def replace_execution_row(case_id: str, replacement: str) -> None:
    lines = LEDGER_PATH.read_text(encoding="utf-8").splitlines()
    try:
        start = lines.index("## Execution Records")
    except ValueError as error:
        raise RuntimeError("execution record section is missing") from error
    indices = [
        index
        for index, line in enumerate(lines)
        if index > start and line.startswith(f"| {case_id} |")
    ]
    if len(indices) != 1:
        raise RuntimeError(f"expected one execution row for {case_id}, found {indices}")
    lines[indices[0]] = replacement
    write_ledger(lines)


def execution_row(
    case_id: str,
    status: str,
    command: str,
    start: str,
    end: str,
    elapsed: str,
    return_code: str,
    failure_category: str,
    artifacts: str,
    failure: str,
) -> str:
    return (
        f"| {case_id} | {status} | `{command}` | {start} | {end} | {elapsed} | "
        f"{return_code} | {failure_category} | {artifacts} | {failure} |"
    )


def artifact_inventory(case_dir: Path) -> str:
    artifacts: list[str] = []
    if (case_dir / "console.log").is_file():
        artifacts.append("console.log")
    runlog = case_dir / "runlog"
    if runlog.is_dir():
        count = sum(1 for path in runlog.rglob("*") if path.is_file())
        artifacts.append(f"runlog/ (files={count})")
    output = case_dir / "output"
    if output.is_dir():
        artifacts.extend(
            str(path.relative_to(case_dir))
            for path in sorted(output.rglob("*"))
            if path.is_file()
        )
    return sanitize("; ".join(artifacts), limit=1500)


def console_tail(console_path: Path, line_count: int = 12) -> str:
    if not console_path.is_file():
        return "console.log was not created"
    lines = console_path.read_text(encoding="utf-8", errors="replace").splitlines()
    return sanitize(" ".join(lines[-line_count:]))


def validate_package() -> tuple[list[dict], list[str]]:
    matrix = yaml.safe_load(MATRIX_PATH.read_text(encoding="utf-8"))
    manifest = yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8"))
    selection = yaml.safe_load(SELECTION_PATH.read_text(encoding="utf-8"))

    matrix_rows = matrix["cases"]
    matrix_ids = [row["case_id"] for row in matrix_rows]
    commands = manifest["commands"]
    manifest_ids = [entry["case_id"] for entry in commands]
    if len(matrix_ids) != 45 or len(set(matrix_ids)) != 45:
        raise RuntimeError("matrix must contain 45 unique case IDs")
    if manifest_ids != matrix_ids:
        raise RuntimeError("command manifest order differs from matrix order")
    if selection["run_case_ids"] != matrix_ids or selection["skip_case_ids"] != []:
        raise RuntimeError("execution selection must run all 45 matrix rows in order")
    if manifest["execution_order"] != "sequential":
        raise RuntimeError("manifest execution order is not sequential")
    if manifest["failure_policy"] != "continue_full_matrix":
        raise RuntimeError("manifest failure policy differs from continue_full_matrix")
    if manifest["wall_clock_timeout_seconds_per_case"] != 300:
        raise RuntimeError("manifest package timeout differs from 300 seconds")

    output_dirs: set[str] = set()
    for matrix_row, entry in zip(matrix_rows, commands):
        case_id = matrix_row["case_id"]
        case_dir = REPO_ROOT / matrix_row["case_dir"]
        command = entry["command"]
        if entry["phase"] != "run":
            raise RuntimeError(f"{case_id}: manifest phase is not run")
        if entry["cwd"] != "/mnt/d/Project/ns-3-ub":
            raise RuntimeError(f"{case_id}: manifest cwd differs from the WSL repo root")
        if entry["timeout_seconds"] != 300:
            raise RuntimeError(f"{case_id}: timeout differs from 300 seconds")
        if not command.startswith("python3.12 ./ns3 run --no-build "):
            raise RuntimeError(f"{case_id}: command is not a no-build ns-3 run")
        if any(flag not in command for flag in REQUIRED_FLAGS):
            raise RuntimeError(f"{case_id}: command is missing a fixed runtime flag")
        if f"--case-path={matrix_row['case_dir']}" not in command:
            raise RuntimeError(f"{case_id}: command case path differs from matrix")
        missing = [name for name in REQUIRED_INPUTS if not (case_dir / name).is_file()]
        if missing:
            raise RuntimeError(f"{case_id}: missing prepared inputs: {missing}")
        spec = (case_dir / "experiment-spec.md").read_text(encoding="utf-8")
        if "- preparation: `ready`" not in spec:
            raise RuntimeError(f"{case_id}: case is not preparation-ready")
        output_dir = entry["output_dir"]
        if output_dir in output_dirs:
            raise RuntimeError(f"{case_id}: duplicate output directory {output_dir}")
        output_dirs.add(output_dir)
        execution_artifacts = (
            case_dir / "console.log",
            case_dir / "runlog",
            case_dir / "output" / "task_statistics.csv",
            case_dir / "output" / "throughput.csv",
        )
        collisions = [str(path.relative_to(case_dir)) for path in execution_artifacts if path.exists()]
        if collisions:
            raise RuntimeError(f"{case_id}: pre-existing execution artifacts: {collisions}")

    return commands, matrix_ids


def terminate_process_group(process: subprocess.Popen[object]) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def run_case(index: int, total: int, entry: dict) -> str:
    case_id = entry["case_id"]
    command = entry["command"]
    case_dir = REPO_ROOT / "scratch/20260726-allreduce-n24-payload-sweep/cases" / case_id
    console_path = case_dir / "console.log"
    start_text = timestamp()
    started = time.perf_counter()
    replace_execution_row(
        case_id,
        execution_row(case_id, "running", command, start_text, "-", "-", "-", "-", "-", "-"),
    )
    set_package_stage(f"executing case {index}/{total}: `{case_id}`")
    print(f"START {index}/{total} {case_id}", flush=True)

    timed_out = False
    return_code: int | None = None
    runner_error = ""
    with console_path.open("w", encoding="utf-8", buffering=1) as console:
        console.write(f"[openusim] case_id: {case_id}\n")
        console.write(f"[openusim] start: {start_text}\n")
        console.write(f"[openusim] timeout_seconds: {entry['timeout_seconds']}\n")
        console.write(f"[openusim] command: {command}\n")
        console.flush()
        try:
            process = subprocess.Popen(
                ["bash", "-lc", command],
                cwd=entry["cwd"],
                stdout=console,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                return_code = process.wait(timeout=entry["timeout_seconds"])
            except subprocess.TimeoutExpired:
                timed_out = True
                terminate_process_group(process)
                return_code = process.returncode
        except Exception as error:
            runner_error = f"{type(error).__name__}: {error}"

        end_text = timestamp()
        elapsed = time.perf_counter() - started
        console.write(f"[openusim] end: {end_text}\n")
        console.write(f"[openusim] elapsed_seconds: {elapsed:.3f}\n")
        console.write(f"[openusim] return_code: {return_code}\n")
        console.write(f"[openusim] timed_out: {str(timed_out).lower()}\n")
        if runner_error:
            console.write(f"[openusim] runner_error: {runner_error}\n")

    task_statistics = case_dir / "output" / "task_statistics.csv"
    if timed_out:
        result = "timeout"
        status = "failed-incomplete"
        failure_category = "timeout"
        failure = "wall-clock limit of 300 seconds exceeded; current process group terminated"
    elif runner_error:
        result = "failed"
        status = "failed-incomplete"
        failure_category = "runner-error"
        failure = sanitize(runner_error)
    elif return_code == 0 and task_statistics.is_file():
        result = "success"
        status = "success"
        failure_category = "-"
        failure = "-"
    elif return_code == 0:
        result = "failed"
        status = "failed-incomplete"
        failure_category = "artifact-missing"
        failure = "output/task_statistics.csv is missing"
    else:
        result = "failed"
        status = "failed-incomplete"
        failure_category = "execution-error"
        failure = console_tail(console_path)

    replace_execution_row(
        case_id,
        execution_row(
            case_id,
            status,
            command,
            start_text,
            end_text,
            f"{elapsed:.3f}",
            str(return_code) if return_code is not None else "runner-error",
            failure_category,
            artifact_inventory(case_dir),
            failure,
        ),
    )
    print(
        f"END {index}/{total} {case_id} result={result} rc={return_code} elapsed={elapsed:.3f}s",
        flush=True,
    )
    return result


def main() -> int:
    commands, case_ids = validate_package()
    initialize_execution_records(case_ids)
    set_package_stage("simulation execution authorized; starting serial manifest run")

    results: list[str] = []
    for index, entry in enumerate(commands, start=1):
        results.append(run_case(index, len(commands), entry))

    success = results.count("success")
    failed = results.count("failed")
    timeout = results.count("timeout")
    skipped = 0
    set_package_stage(
        "simulation execution complete; "
        f"success={success}, failed={failed}, timeout={timeout}, skipped={skipped}"
    )
    print(
        f"SUMMARY success={success} failed={failed} timeout={timeout} skipped={skipped}",
        flush=True,
    )
    return 0 if failed == 0 and timeout == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
