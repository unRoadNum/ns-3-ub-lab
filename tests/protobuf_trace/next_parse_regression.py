"""Run pinned production runners/parsers and compare every report byte with next.

Build both runners first. ``prepare --help`` lists the frozen build/tool inputs;
``run --package ...`` executes only the sealed manifest, serially, without retries.
"""

from __future__ import annotations

import argparse
import csv
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

from benchmark import digest, measured, overrides, save

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).resolve()
VARIANTS = ("next-csv", "current-csv", "current-protobuf", "current-batch")
REPORTS = {"task_statistics.csv", "throughput.csv"}
INPUT_NAMES = (
    "node.csv", "topology.csv", "routing_table.csv", "transport_channel.csv", "traffic.csv",
    "structured_topology.txt", "compressed_routing.bin", "structured_summary.json",
)


def inventory(directory):
    return {str(path.relative_to(directory)): {"bytes": path.stat().st_size, "sha256": digest(path)}
            for path in sorted(directory.rglob("*")) if path.is_file()}


def compare_outputs(control, treatment):
    """Compare bytes directly; hashes are retained evidence, never the equality oracle."""
    left, right = inventory(control), inventory(treatment)
    result = dict(control=str(control), treatment=str(treatment), control_files=left,
                  treatment_files=right, missing=sorted(left.keys() - right.keys()),
                  extra=sorted(right.keys() - left.keys()), differences=[])
    if not left:
        result["error"] = "control output is empty"
    for name in sorted(left.keys() & right.keys()):
        offset = 0
        with (control / name).open("rb") as a, (treatment / name).open("rb") as b:
            while True:
                chunk_a, chunk_b = a.read(1024 * 1024), b.read(1024 * 1024)
                if chunk_a != chunk_b:
                    index = next((i for i, pair in enumerate(zip(chunk_a, chunk_b))
                                  if pair[0] != pair[1]), min(len(chunk_a), len(chunk_b)))
                    result["differences"].append(dict(file=name, offset=offset + index,
                        control_hex=chunk_a[index:index + 32].hex(),
                        treatment_hex=chunk_b[index:index + 32].hex()))
                    break
                if not chunk_a:
                    break
                offset += len(chunk_a)
    result["matched"] = not any(result.get(key) for key in ("missing", "extra", "differences", "error"))
    return result


def self_test():
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        left, right = root / "left", root / "right"
        left.mkdir()
        right.mkdir()
        original = b"task_id,value\r\n0,1.0\r\n1,2.0\r\n"
        (left / "report.csv").write_bytes(original)
        (right / "report.csv").write_bytes(original)
        if not compare_outputs(left, right)["matched"]:
            raise AssertionError("identical bytes rejected")
        mutations = [original.replace(b"1.0", b"1.1"), original.replace(b"\r\n", b"\n"),
                     original.replace(b"1.0", b"1"), original[:-1],
                     b"task_id,value\r\n1,2.0\r\n0,1.0\r\n"]
        for contents in mutations:
            (right / "report.csv").write_bytes(contents)
            if compare_outputs(left, right)["matched"]:
                raise AssertionError("changed report accepted")
        (right / "report.csv").unlink()
        if compare_outputs(left, right)["matched"]:
            raise AssertionError("missing report accepted")
        (right / "report.csv").write_bytes(original)
        (right / "extra.csv").touch()
        if compare_outputs(left, right)["matched"]:
            raise AssertionError("extra report accepted")
        (left / "report.csv").unlink()
        if compare_outputs(left, right)["matched"]:
            raise AssertionError("empty control accepted")
    print("PASS: identical bytes accepted; 8 negative controls rejected", flush=True)


def load_catalog(package, version, source, program):
    sys.path.insert(0, str(ROOT / ".agents/skills/openusim-run-experiment/scripts"))
    from openusim_run_experiment import network_attribute_writer as writer

    destination = package / "catalogs" / version
    destination.mkdir(parents=True)

    def query(flag):
        command = [str(program), "--case-path=" + str(ROOT / "scratch/2nodes_single-tp"), flag]
        result = subprocess.run(command, env=dict(os.environ, LD_LIBRARY_PATH=str(program.parent)),
            capture_output=True, text=True, check=True, timeout=30)
        output = result.stdout + result.stderr
        filename = flag.removeprefix("--").replace("=", "-").replace(":", "_")
        (destination / (filename + ".txt")).write_text(output)
        return output

    # Establish the documented launcher query as well as the frozen runner query.
    command = [sys.executable, "./ns3", "run", "--no-build",
               "scratch/ub-quick-example --case-path=scratch/2nodes_single-tp --PrintTypeIds"]
    output = subprocess.check_output(command, cwd=source, text=True, stderr=subprocess.STDOUT, timeout=30)
    (destination / "launcher-PrintTypeIds.txt").write_text(output)
    save(destination / "launcher-command.json", command)
    writer._run_query = query
    entries = writer._runtime_attribute_entries() + writer._runtime_global_entries()
    catalog = dict(source_root=str(program), entries=entries, entry_count=len(entries))
    save(destination / "parameter-catalog.json", catalog)
    return catalog


def render_ledger(package, rows):
    save(package / "run-ledger.json", rows)
    lines = ["# Run ledger", "", "Sequential production invocations; no retries. Exact commands: command-manifest.yaml.",
        "", "| Case | Status | Exit | Wall s |", "| --- | --- | --- | --- |"]
    for row in rows:
        lines.append(f"| {row['case_id']} | {row['status']} | {row.get('returncode', '')} | {row.get('wall_s', '')} |")
    (package / "run-ledger.md").write_text("\n".join(lines) + "\n")


def prepare(args):
    package = args.package.resolve()
    package.mkdir(parents=True, exist_ok=True)
    if (package / "matrix.yaml").exists():
        raise RuntimeError("refuse replacing an existing matrix")
    settings = {}
    catalogs = {}
    for version in ("next", "current"):
        source = getattr(args, version + "_source").resolve()
        program = getattr(args, version + "_program").resolve()
        tools = getattr(args, version + "_tools").resolve()
        if not program.is_file() or not (tools / "trace_analysis/parse_trace.py").is_file():
            raise RuntimeError("runner or production parser missing: " + version)
        settings[version] = dict(source=str(source), program=str(program), tools=str(tools))
        catalogs[version] = load_catalog(package, version, source, program)
    baseline_values = {e["parameter_key"]: e["default_value"] for e in catalogs["next"]["entries"]}
    current_values = {e["parameter_key"]: e["default_value"] for e in catalogs["current"]["entries"]}
    changed_defaults = {key: [value, current_values[key]] for key, value in baseline_values.items()
                        if key in current_values and value != current_values[key]}
    if changed_defaults:
        raise RuntimeError("unplanned shared runtime defaults changed: " + str(changed_defaults))
    save(package / "catalog-delta.json", dict(changed_defaults=changed_defaults,
        next_only=sorted(baseline_values.keys() - current_values.keys()),
        current_only=sorted(current_values.keys() - baseline_values.keys())))
    sys.path.insert(0, str(ROOT / ".agents/skills/openusim-run-experiment/scripts"))
    from openusim_run_experiment import network_attribute_writer as writer
    from openusim_run_experiment.case_checker import check_case_files

    blocks = [("two-node", ROOT / "scratch/2nodes_single-tp", True, VARIANTS),
              ("clos32", ROOT / "scratch/clos_32hosts-4leafs-8spines_pod2pod", True, VARIANTS)]
    if args.large_case:
        blocks.extend((profile, args.large_case.resolve(), ports, ("next-csv", "current-batch"))
                      for profile, ports in (("alltoall64-packet", False), ("alltoall64-full", True)))
    rows, commands = [], []
    for block, reference, ports, variants in blocks:
        reference_values = overrides(reference / "network_attribute.txt")
        reference_values.pop("UB_PYTHON_SCRIPT_PATH", None)
        unknown_model = {key for key in reference_values if key not in baseline_values
                         and not key.startswith("UB_TRACE_")}
        if unknown_model:
            raise RuntimeError("reference model keys missing in next: " + str(unknown_model))
        reference_values = {key: value for key, value in reference_values.items() if key in baseline_values}
        # Identical logical observability in each block; only raw encoding may vary.
        reference_values.update({key: "false" for key in baseline_values
                                 if key.startswith("UB_") and ("TRACE" in key or "DEBUG" in key)
                                 and baseline_values[key] in ("true", "false")})
        reference_values.update(UB_TRACE_ENABLE="true", UB_TASK_TRACE_ENABLE="true",
            UB_PACKET_TRACE_ENABLE="true", UB_PORT_TRACE_ENABLE=str(ports).lower(),
            UB_QUEUE_TRACE_ENABLE=str(ports).lower(), UB_PARSE_TRACE_ENABLE="true",
            UB_LIFECYCLE_TRACE_LEVEL="OFF", UB_RECORD_PKT_TRACE="false")
        for variant in variants:
            version = "next" if variant == "next-csv" else "current"
            case_id = block + "-" + variant
            case = package / "cases" / case_id
            case.mkdir(parents=True)
            for name in INPUT_NAMES:
                if (reference / name).is_file():
                    shutil.copy2(reference / name, case / name)
            catalog = catalogs[version]
            params = dict(reference_values)
            if version == "current":
                params.update(UB_TRACE_FORMAT="csv" if variant == "current-csv" else "protobuf",
                    UB_TRACE_BATCH_DEVELOPMENT=str(variant == "current-batch").lower())
            writer.load_or_build_parameter_catalog = lambda: (catalog, package / "catalogs" / version / "parameter-catalog.json")
            writer.PROJECT_TRACE_PARSER_PATH = str(Path(settings[version]["tools"]) / "trace_analysis/parse_trace.py")
            resolution = writer.write_network_attributes(case, explicit_overrides=params)
            save(case / "resolution.json", resolution)
            mode = "precomputed" if (case / "transport_channel.csv").exists() else "on-demand"
            gate = check_case_files(case, mode)
            save(case / "case-gate.json", gate)
            if gate["status"] != "ok":
                raise RuntimeError("invalid reference case: " + str(gate))
            with (case / "traffic.csv").open(newline="") as traffic:
                task_count = sum(1 for _ in csv.DictReader(traffic))
            row = dict(case_id=case_id, block=block, variant=variant, version=version,
                       case_dir=str(case), control=block + "-next-csv", expected_tasks=task_count,
                       port_trace=ports, status="pending", transport_channel_mode=mode,
                       inputs={name: digest(case / name) for name in INPUT_NAMES if (case / name).is_file()})
            (case / "experiment-spec.md").write_text(f"# {case_id}\n\nReference: {reference}\n"
                f"{task_count} tasks; transport channel mode: {mode}; profile port/queue: {ports}.\n"
                "Full resolved attributes, inputs and exact commands are sealed; see ../../experiment-plan.md.\n")
            program = Path(settings[version]["program"])
            command = ["env", "LD_LIBRARY_PATH=" + str(program.parent), str(program),
                "--case-path=" + str(case), "--rng-run=10", "--RngRun=1", "--mtp-threads=1",
                "--SchedulerType=ns3::PriorityQueueScheduler", "--canonical-output=" + str(case / "canonical")]
            if (case / "structured_topology.txt").exists():
                command += ["--structured-topology-file=" + str(case / "structured_topology.txt"),
                            "--compressed-routing-file=" + str(case / "compressed_routing.bin"),
                            "--route-runtime-mode=compressed-table-lookup"]
            rows.append(row)
            commands.append(dict(case_id=case_id, argv=command, cwd=str(ROOT), timeout_s=3600))
    # Verify every physical input and shared resolved setting against its block control.
    for row in rows:
        control = next(other for other in rows if other["case_id"] == row["control"])
        if row["inputs"] != control["inputs"]:
            raise RuntimeError("physical inputs differ within block: " + row["case_id"])
        left = overrides(Path(control["case_dir"]) / "network_attribute.txt")
        right = overrides(Path(row["case_dir"]) / "network_attribute.txt")
        for key in (left.keys() & right.keys()) - {"UB_PYTHON_SCRIPT_PATH"}:
            if left[key] != right[key]:
                raise RuntimeError("shared logical setting differs: " + key)
    save(package / "settings.json", settings)
    save(package / "matrix.yaml", rows)
    save(package / "command-manifest.yaml", commands)
    if not (package / "experiment-plan.md").exists():
        (package / "experiment-plan.md").write_text(
            "# Next parse byte regression\n\nClaim/prediction: exact production report equality. "
            "Control: next CSV. Treatments: current CSV, Protobuf v1 and batched Protobuf. "
            "Only versions/encoding vary; physical inputs, shared attributes, scheduler and seed are fixed. "
            "Falsification: any differing byte or file set, failed process or missing evidence. "
            "Evidence: sealed inputs/builds/tools, fresh automatic parses, logs and direct byte comparisons. "
            "Checkpoint: continue_full_matrix for content differences; stop on process/integrity/resource failure. "
            "Artifact contract: retain raw, reports, exact commands, catalog queries, hashes and every case status.\n")
    bound = [SCRIPT, SCRIPT.with_name("benchmark.py"), package / "matrix.yaml",
             package / "command-manifest.yaml", package / "experiment-plan.md"]
    for version, item in settings.items():
        bound += [path for root in (Path(item["program"]).parent, Path(item["tools"]))
                  for path in root.rglob("*") if path.is_file() and "__pycache__" not in path.parts]
    for row in rows:
        case = Path(row["case_dir"])
        bound += [case / name for name in (*row["inputs"], "network_attribute.txt", "resolution.json")]
    save(package / "sealed-files.json", {str(path): digest(path) for path in bound})
    render_ledger(package, rows)
    print(f"Prepared {len(rows)} fresh production runs", flush=True)


def validate_reports(case, row):
    files = inventory(case / "output")
    if set(files) != REPORTS or not all(item["bytes"] for item in files.values()):
        raise RuntimeError("incomplete report set: " + str(files))
    counts = {}
    for name in sorted(REPORTS):
        with (case / "output" / name).open(newline="") as source:
            counts[name] = sum(1 for _ in csv.DictReader(source))
    if counts["task_statistics.csv"] != row["expected_tasks"]:
        raise RuntimeError("task report row count differs from workload: " + str(counts))
    if bool(counts["throughput.csv"]) != row["port_trace"]:
        raise RuntimeError("port report availability differs from profile: " + str(counts))
    return counts


def run(package):
    package = package.resolve()
    for name, expected in json.loads((package / "sealed-files.json").read_text()).items():
        if digest(Path(name)) != expected:
            raise RuntimeError("sealed input/build/tools changed: " + name)
    rows = json.loads((package / "matrix.yaml").read_text())
    commands = json.loads((package / "command-manifest.yaml").read_text())
    if any((Path(row["case_dir"]) / "run.log").exists() for row in rows):
        raise RuntimeError("refuse repeating an existing invocation; prepare a new package")
    (package / "comparisons").mkdir()
    comparisons, failed = [], False
    lock_path = Path("/tmp/openusim-trace-split-20261101/resource.lock")
    lock_path.parent.mkdir(exist_ok=True)
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for index, (row, command) in enumerate(zip(rows, commands, strict=True)):
            if row["case_id"] != command["case_id"]:
                raise RuntimeError("matrix and manifest order differ")
            case = Path(row["case_dir"])

            def guard():
                if shutil.disk_usage(package).free < 32 * 1024 ** 3:
                    return "free disk below 32 GiB reserve"
                size = sum(path.stat().st_size for directory in (case / "runlog", case / "output")
                           for path in directory.rglob("*") if path.is_file())
                if size > 24 * 1024 ** 3:
                    return "case output exceeds 24 GiB"
                return None

            row.update(status="running", start_utc=datetime.now(timezone.utc).isoformat())
            render_ledger(package, rows)
            print("RUN " + row["case_id"], flush=True)
            try:
                if reason := guard():
                    raise RuntimeError(reason)
                measurement = measured(command["argv"], Path(command["cwd"]), case, "run",
                                       command["timeout_s"], resource_guard=guard)
                row.update(measurement)
                row["report_rows"] = validate_reports(case, row)
                save(case / "report-inventory.json", inventory(case / "output"))
                if not list(case.glob("canonical.rank*.txt")):
                    raise RuntimeError("canonical evidence missing")
                row["status"] = "success"
                if row["case_id"] != row["control"]:
                    control = package / "cases" / row["control"]
                    comparison = compare_outputs(control / "output", case / "output")
                    comparison.update(case_id=row["case_id"], control_case=row["control"],
                        canonical_equal={path.name: digest(path) for path in control.glob("canonical.rank*.txt")} ==
                                        {path.name: digest(path) for path in case.glob("canonical.rank*.txt")})
                    comparison["status"] = "matched" if comparison["matched"] else "mismatched"
                    save(package / "comparisons" / (row["case_id"] + ".json"), comparison)
                    comparisons.append(comparison)
                    failed |= not comparison["matched"] or not comparison["canonical_equal"]
                    print(("PASS " if comparison["matched"] else "FAIL ") + row["case_id"], flush=True)
                else:
                    print("CONTROL OK " + row["case_id"], flush=True)
            except Exception as error:
                measurement_path = case / "run-measurement.json"
                if measurement_path.exists():
                    row.update(json.loads(measurement_path.read_text()))
                row.update(status="failed", error=str(error), failure_category="execution/report/resource",
                           retryable=False)
                for pending in rows[index + 1:]:
                    pending.update(status="skipped", reason="preceding execution/integrity failure")
                failed = True
                print("FAILED " + str(error), flush=True)
                break
            finally:
                row["end_utc"] = datetime.now(timezone.utc).isoformat()
                render_ledger(package, rows)
    save(package / "results.json", dict(passed=not failed, comparisons=comparisons, cases=rows))
    lines = ["# Next parse regression", "", "PASS" if not failed else "FAIL / INCOMPLETE", "",
        "Every comparison uses complete output file sets and direct streaming byte equality, without normalization.",
        "", "| Treatment | Control | Parse bytes | Canonical |", "| --- | --- | --- | --- |"]
    for item in comparisons:
        lines.append(f"| {item['case_id']} | {item['control_case']} | {item['status']} | {item['canonical_equal']} |")
    for row in rows:
        if row["status"] != "success":
            lines.append(f"\n{row['case_id']}: {row['status']}: {row.get('error', row.get('reason', ''))}")
    lines += ["", "Scope: production parse reports in this matrix. Raw encoding bytes and wall-clock performance are not equality criteria."]
    (package / "report.md").write_text("\n".join(lines) + "\n")
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="action", required=True)
    subparsers.add_parser("self-test")
    preparation = subparsers.add_parser("prepare")
    preparation.add_argument("--package", type=Path, required=True)
    for version in ("next", "current"):
        for field in ("source", "program", "tools"):
            preparation.add_argument(f"--{version}-{field}", type=Path, required=True)
    preparation.add_argument("--large-case", type=Path)
    execution = subparsers.add_parser("run")
    execution.add_argument("--package", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "self-test":
        self_test()
        return 0
    if args.action == "prepare":
        prepare(args)
        return 0
    return run(args.package)


if __name__ == "__main__":
    raise SystemExit(main())
