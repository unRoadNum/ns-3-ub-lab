#!/usr/bin/env python3
"""Generate one runnable experiment case per communication-domain size."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[4]
TRAFFIC_MAKER_DIR = REPO_ROOT / "scratch/ns-3-ub-tools/traffic_maker"
if str(TRAFFIC_MAKER_DIR) not in sys.path:
    sys.path.insert(0, str(TRAFFIC_MAKER_DIR))

from algorithms.algos import generate_logic_comm_pairs  # noqa: E402
from build_traffic import (  # noqa: E402
    generate_all_rank_table,
    parse_size,
    write_rdma_operations,
)


REQUIRED_BASE_FILES = (
    "network_attribute.txt",
    "node.csv",
    "topology.csv",
    "routing_table.csv",
)
CASE_INPUT_FILES = REQUIRED_BASE_FILES + ("traffic.csv",)
TRANSPORT_CHANNEL_MODES = ("on-demand", "precomputed")
ALLREDUCE_ALGOS = ("ar_fullmesh", "ar_ring", "ar_nhr", "ar_nhr_oneshot", "ar_rhd")


@dataclass(frozen=True)
class DomainCase:
    comm_domain_size: int
    case_id: str
    domains: tuple[tuple[int, ...], ...]
    logic_pairs: list[list[tuple[int, int, int]]]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate a runnable experiment matrix with one complete communication-domain "
            "layout per communication-domain size."
        )
    )
    parser.add_argument(
        "--base-case",
        required=True,
        help="Case providing the fixed physical topology and network configuration",
    )
    parser.add_argument(
        "--package-dir",
        required=True,
        help="New experiment-package directory; it must not already exist",
    )
    parser.add_argument("--host-count", required=True, type=int)
    parser.add_argument(
        "--comm-domain-sizes",
        required=True,
        type=int,
        nargs="+",
        help="Communication-domain sizes; each size produces one complete case",
    )
    parser.add_argument(
        "--rank-mapping",
        choices=("linear", "round-robin"),
        default="linear",
        help="Fixed rank mapping for the whole sweep",
    )
    parser.add_argument("--algo", required=True, choices=ALLREDUCE_ALGOS)
    parser.add_argument(
        "--data-size",
        required=True,
        help="Per-rank collective payload, such as 1GB",
    )
    parser.add_argument("--phase-delay-ns", type=int, default=0)
    parser.add_argument(
        "--baseline-size",
        type=int,
        default=None,
        help=(
            "Optional user-selected control size. When omitted, generate an absolute sweep "
            "and do not select a baseline."
        ),
    )
    parser.add_argument(
        "--transport-channel-mode",
        choices=TRANSPORT_CHANNEL_MODES,
        default="on-demand",
    )
    return parser.parse_args()


def parse_data_size(value: str) -> int:
    try:
        data_size = int(parse_size(value))
    except (TypeError, ValueError) as error:
        raise ValueError(f"invalid data size: {value}") from error
    if data_size <= 0:
        raise ValueError("data-size must be positive")
    return data_size


def validate_inputs(args: argparse.Namespace) -> tuple[Path, Path, int]:
    base_case = Path(args.base_case).resolve()
    package_dir = Path(args.package_dir).resolve()

    if not base_case.is_dir():
        raise FileNotFoundError(f"base case does not exist: {base_case}")
    if package_dir.exists():
        raise FileExistsError(f"package directory already exists: {package_dir}")
    if args.host_count <= 0:
        raise ValueError("host-count must be positive")
    if len(args.comm_domain_sizes) < 2:
        raise ValueError("comm-domain-sizes must contain at least two sizes")
    if len(set(args.comm_domain_sizes)) != len(args.comm_domain_sizes):
        raise ValueError("comm-domain-sizes must not contain duplicates")
    if args.phase_delay_ns < 0:
        raise ValueError("phase-delay-ns must be non-negative")

    for size in args.comm_domain_sizes:
        if size < 2:
            raise ValueError("each communication-domain size must be at least 2")
        if args.host_count % size != 0:
            raise ValueError(
                f"host-count {args.host_count} is not divisible by communication-domain "
                f"size {size}"
            )

    if args.baseline_size is not None and args.baseline_size not in args.comm_domain_sizes:
        raise ValueError("baseline-size must be one of comm-domain-sizes")

    missing = [name for name in REQUIRED_BASE_FILES if not (base_case / name).is_file()]
    if (
        args.transport_channel_mode == "precomputed"
        and not (base_case / "transport_channel.csv").is_file()
    ):
        missing.append("transport_channel.csv")
    if missing:
        raise FileNotFoundError(f"base case is missing required files: {', '.join(missing)}")

    return base_case, package_dir, parse_data_size(args.data_size)


def case_id_for(size: int, mapping: str, host_count: int) -> str:
    width = max(3, len(str(host_count)))
    return f"cd-{size:0{width}d}-{mapping}"


def validate_layout(domains: tuple[tuple[int, ...], ...], host_count: int, size: int) -> None:
    if any(len(domain) != size for domain in domains):
        raise ValueError(f"communication-domain layout for size {size} has unequal domains")
    members = [member for domain in domains for member in domain]
    if sorted(members) != list(range(host_count)):
        raise ValueError(
            f"communication-domain layout for size {size} must cover every host exactly once"
        )


def build_cases(args: argparse.Namespace, data_size_bytes: int) -> list[DomainCase]:
    cases: list[DomainCase] = []
    for size in args.comm_domain_sizes:
        domains = tuple(
            tuple(int(member) for member in domain)
            for domain in generate_all_rank_table(args.host_count, size, args.rank_mapping)
        )
        validate_layout(domains, args.host_count, size)
        logic_pairs = generate_logic_comm_pairs(
            algo=args.algo,
            comm_size=size,
            comm_bytes=data_size_bytes,
        )
        cases.append(
            DomainCase(
                comm_domain_size=size,
                case_id=case_id_for(size, args.rank_mapping, args.host_count),
                domains=domains,
                logic_pairs=logic_pairs,
            )
        )
    return cases


def comparison_mode(args: argparse.Namespace) -> str:
    return "baseline" if args.baseline_size is not None else "absolute-sweep"


def case_role(case: DomainCase, args: argparse.Namespace) -> str:
    if args.baseline_size is None:
        return "sweep"
    return "control" if case.comm_domain_size == args.baseline_size else "treatment"


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def copy_base_inputs(base_case: Path, case_dir: Path, transport_channel_mode: str) -> None:
    for name in REQUIRED_BASE_FILES:
        shutil.copy2(base_case / name, case_dir / name)
    if transport_channel_mode == "precomputed":
        shutil.copy2(base_case / "transport_channel.csv", case_dir / "transport_channel.csv")


def prediction_text(args: argparse.Namespace) -> str:
    if args.baseline_size is None:
        return (
            "At least one communication-domain size will produce a different absolute "
            "AllReduce completion time or simulator runtime."
        )
    return (
        "At least one treatment will produce a different AllReduce completion time or "
        "simulator runtime from the user-selected control."
    )


def falsification_text(args: argparse.Namespace) -> str:
    if args.baseline_size is None:
        return "All successful sweep cases have equal metrics within measurement resolution."
    return (
        "All successful treatments match the user-selected control within measurement "
        "resolution."
    )


def fixed_controls(
    args: argparse.Namespace, base_case: Path, data_size_bytes: int
) -> dict[str, Any]:
    return {
        "host_count": args.host_count,
        "rank_mapping": args.rank_mapping,
        "algo": args.algo,
        "data_size_bytes": data_size_bytes,
        "phase_delay_ns": args.phase_delay_ns,
        "physical_topology_source": str(base_case),
        "transport_channel_mode": args.transport_channel_mode,
    }


def matrix_document(
    cases: list[DomainCase],
    args: argparse.Namespace,
    base_case: Path,
    data_size_bytes: int,
) -> dict[str, Any]:
    prediction = prediction_text(args)
    falsification = falsification_text(args)
    controls = fixed_controls(args, base_case, data_size_bytes)
    rows = []
    for case in cases:
        topology_summary = (
            f"fixed topology from {base_case.name} ({args.host_count} hosts)"
        )
        rows.append(
            {
                "case_id": case.case_id,
                "display_name": (
                    f"{base_case.name} | communication domain {case.comm_domain_size} | "
                    f"{args.algo} | {args.rank_mapping} mapping"
                ),
                "topology_summary": topology_summary,
                "block_id": "comm-domain-size-sweep",
                "role": case_role(case, args),
                "case_dir": f"cases/{case.case_id}",
                "changed_variable": {
                    "comm_domain_size": case.comm_domain_size,
                },
                "fixed_controls": controls,
                "prediction": prediction,
                "reason": (
                    "Communication-domain membership changes the logical transfers and the "
                    "physical links they use or contend for while physical inputs stay fixed."
                ),
                "falsification_signal": falsification,
                "metric_checks": [
                    "task_completion",
                    "allreduce_completion_time",
                    "simulation_wall_time",
                ],
                "expected_artifacts": [
                    *CASE_INPUT_FILES,
                    "domain_layout.json",
                    "output/task_statistics.csv",
                    "console.log",
                ],
                "parallel_group": "comm-domain-size-sweep",
                "checkpoint_ids": [],
            }
        )
    return {
        "schema_version": 1,
        "comparison_mode": comparison_mode(args),
        "baseline_size": args.baseline_size,
        "changed_variable": "comm_domain_size",
        "cases": rows,
    }


def write_case_spec(
    case_dir: Path,
    case: DomainCase,
    args: argparse.Namespace,
    base_case: Path,
    data_size_bytes: int,
) -> None:
    lines = [
        "# Experiment Spec",
        "",
        "## Planning Mode",
        "- `experiment-group`",
        "",
        "## Goal",
        "- Compare communication-domain-size effects on AllReduce simulation outcomes.",
        "",
        "## Matrix Role",
        f"- case_id: `{case.case_id}`",
        f"- display_name: `{base_case.name} | communication domain "
        f"{case.comm_domain_size} | {args.algo} | {args.rank_mapping} mapping`",
        f"- role: `{case_role(case, args)}`",
        f"- comparison_mode: `{comparison_mode(args)}`",
        "",
        "## Topology",
        f"- topology_summary: `fixed topology from {base_case.name} "
        f"({args.host_count} hosts)`",
        f"- fixed physical input source: `{base_case}`",
        f"- host_num: {args.host_count}",
        "",
        "## Topology Realization",
        "- copied fixed `node.csv`, `topology.csv`, and `routing_table.csv`",
        "- logical communication layout: `domain_layout.json`",
        "",
        "## Workload",
        f"- algorithm: `{args.algo}`",
        f"- comm_domain_size: {case.comm_domain_size}",
        f"- domain_count: {len(case.domains)}",
        f"- rank_mapping: `{args.rank_mapping}`",
        f"- data_size_bytes: {data_size_bytes}",
        f"- phase_delay_ns: {args.phase_delay_ns}",
        "- generated traffic: `traffic.csv`",
        "",
        "## Routing Intent",
        "- inherited unchanged from the fixed base case routing table and attributes",
        "",
        "## Network Overrides",
        "- inherited unchanged from the fixed base case `network_attribute.txt`",
        "",
        "## Transport Channel Mode",
        f"- `{args.transport_channel_mode}`",
        "",
        "## Observability",
        "- inherited unchanged from the fixed base case attributes",
        "",
        "## Execution Record",
        "- status: `pending`",
        "",
    ]
    (case_dir / "experiment-spec.md").write_text("\n".join(lines), encoding="utf-8")


def write_experiment_plan(
    package_dir: Path,
    cases: list[DomainCase],
    args: argparse.Namespace,
    base_case: Path,
) -> None:
    if args.baseline_size is None:
        control_text = "- no control; compare absolute metrics across `role: sweep` cases"
        compared_cases_text = "- sweep cases: `" + ", ".join(case.case_id for case in cases) + "`"
    else:
        control = next(
            case.case_id for case in cases if case.comm_domain_size == args.baseline_size
        )
        control_text = f"- control: `{control}` (`comm_domain_size={args.baseline_size}`)"
        treatment_ids = [case.case_id for case in cases if case_role(case, args) == "treatment"]
        compared_cases_text = f"- treatments: `{', '.join(treatment_ids)}`"
    lines = [
        "# Experiment Plan",
        "",
        "## Planning Mode",
        "- `experiment-group`",
        "",
        "## Claim",
        "- Communication-domain size changes AllReduce simulation outcomes by changing the "
        "logical traffic placement over a fixed physical network.",
        "",
        "## Simulator Boundary",
        "- The experiment measures simulator outcomes for the generated cases; it does not "
        "claim that physical link capacity changes with communication-domain size.",
        "",
        "## Control And Treatments",
        f"- comparison_mode: `{comparison_mode(args)}`",
        control_text,
        compared_cases_text,
        "- changed_variable: `comm_domain_size`",
        f"- fixed physical input source: `{base_case}`",
        f"- fixed rank_mapping: `{args.rank_mapping}`",
        f"- fixed algorithm: `{args.algo}`",
        f"- fixed data_size: `{args.data_size}`",
        f"- fixed phase_delay_ns: {args.phase_delay_ns}",
        "",
        "## Prediction And Falsification",
        f"- prediction: {prediction_text(args)}",
        "- reason: domain membership changes logical transfers and their physical resource use.",
        f"- falsification_signal: {falsification_text(args)}",
        "- evidence_plan: task completion, AllReduce completion time, simulator wall time, and "
        "the generated layout and traffic artifacts.",
        "",
        "## Checkpoint Policy",
        "- checkpoint_policy: `continue_full_matrix`",
        "",
        "## Pre-Run Theory",
        "- pre_run_theory: `pending-user-decision`",
        "- approving theory authorizes case-input preparation and theory calculation only; "
        "simulation execution requires a later explicit selection and approval",
        "",
        "## Artifact Contract",
        "- each case contains fixed physical inputs, one complete `traffic.csv`, "
        "`domain_layout.json`, and `experiment-spec.md`",
        "- the generator does not run simulations or calculate theory bounds",
        "- overwrite_policy: fail when the package directory already exists",
        "- failure_behavior: publish no partial package",
        "",
        "## Script Contract",
        "- purpose: generate one complete case per communication-domain size",
        "- entrypoint: `.codex/skills/openusim-plan-experiment/scripts/"
        "domain_experiment_matrix.py`",
        "- idempotency: rerun only with a new package directory",
        "- forbidden_actions: simulation execution, theory ranking, and output overwrites",
        "",
    ]
    (package_dir / "experiment-plan.md").write_text("\n".join(lines), encoding="utf-8")


def write_command_manifest(
    package_dir: Path, final_package_dir: Path, cases: list[DomainCase]
) -> None:
    commands = []
    for case in cases:
        final_case_dir = final_package_dir / "cases" / case.case_id
        commands.append(
            {
                "case_id": case.case_id,
                "phase": "run",
                "command": (
                    "python3.12 ./ns3 run --no-build "
                    f"'scratch/ub-quick-example --case-path={final_case_dir.as_posix()}'"
                ),
                "cwd": REPO_ROOT.as_posix(),
                "output_dir": (final_case_dir / "output").as_posix(),
                "expected_artifacts": [
                    "console.log",
                    "output/task_statistics.csv",
                ],
            }
        )
    write_json(package_dir / "command-manifest.yaml", {"commands": commands})


def write_run_ledger(package_dir: Path, cases: list[DomainCase]) -> None:
    lines = [
        "# Run Ledger",
        "",
        "## Environment",
        f"- repo root: `{REPO_ROOT}`",
        "- branch and dirty status: record at execution time",
        "- runtime: `python3.12`",
        "- runner entrypoint: `scratch/ub-quick-example`",
        "",
        "## Checkpoint Decisions",
        "- checkpoint_policy: `continue_full_matrix`",
        "- pre_run_theory: `pending-user-decision`",
        "",
        "## Preparation Status",
        "",
        "| case_id | status | artifacts | failure |",
        "|---|---|---|---|",
    ]
    for case in cases:
        lines.append(
            f"| {case.case_id} | ready | complete case inputs listed in matrix |  |"
        )
    lines.extend(
        [
            "",
            "## Theory Status",
            "",
            "| case_id | status | artifact | failure |",
            "|---|---|---|---|",
        ]
    )
    for case in cases:
        lines.append(f"| {case.case_id} | pending-user-decision |  |  |")
    lines.extend(
        [
            "",
            "## Case Status",
            "",
            "| case_id | status | command | return code | timing | artifacts | failure | retryable |",
            "|---|---|---|---:|---|---|---|---|",
        ]
    )
    for case in cases:
        lines.append(f"| {case.case_id} | pending | see manifest |  |  |  |  |  |")
    lines.append("")
    (package_dir / "run-ledger.md").write_text("\n".join(lines), encoding="utf-8")


def write_package(
    staged_package_dir: Path,
    final_package_dir: Path,
    base_case: Path,
    cases: list[DomainCase],
    args: argparse.Namespace,
    data_size_bytes: int,
) -> None:
    staged_package_dir.mkdir()
    cases_dir = staged_package_dir / "cases"
    cases_dir.mkdir()

    for case in cases:
        case_dir = cases_dir / case.case_id
        write_rdma_operations(
            str(case_dir),
            [list(domain) for domain in case.domains],
            case.logic_pairs,
            phase_delay_ns=args.phase_delay_ns,
        )
        copy_base_inputs(base_case, case_dir, args.transport_channel_mode)
        write_json(
            case_dir / "domain_layout.json",
            {
                "host_count": args.host_count,
                "comm_domain_size": case.comm_domain_size,
                "domain_count": len(case.domains),
                "rank_mapping": args.rank_mapping,
                "domains": [list(domain) for domain in case.domains],
            },
        )
        write_case_spec(case_dir, case, args, base_case, data_size_bytes)

    write_json(
        staged_package_dir / "matrix.yaml",
        matrix_document(cases, args, base_case, data_size_bytes),
    )
    write_experiment_plan(staged_package_dir, cases, args, base_case)
    write_command_manifest(staged_package_dir, final_package_dir, cases)
    write_run_ledger(staged_package_dir, cases)


def generate_package(args: argparse.Namespace) -> Path:
    base_case, package_dir, data_size_bytes = validate_inputs(args)
    cases = build_cases(args, data_size_bytes)
    package_dir.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(
        prefix=f".{package_dir.name}-", dir=package_dir.parent
    ) as temp_dir:
        staged_package_dir = Path(temp_dir) / package_dir.name
        write_package(
            staged_package_dir,
            package_dir,
            base_case,
            cases,
            args,
            data_size_bytes,
        )
        staged_package_dir.replace(package_dir)
    return package_dir


def main() -> int:
    args = parse_args()
    try:
        package_dir = generate_package(args)
    except (FileNotFoundError, FileExistsError, KeyError, OSError, TypeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print(f"Wrote {package_dir / 'experiment-plan.md'}")
    print(f"Wrote {package_dir / 'matrix.yaml'}")
    print(f"Wrote {package_dir / 'command-manifest.yaml'}")
    print(f"Wrote {package_dir / 'run-ledger.md'}")
    print(f"Wrote {len(args.comm_domain_sizes)} cases under {package_dir / 'cases'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
