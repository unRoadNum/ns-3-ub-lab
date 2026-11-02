"""Serial, manifest-driven trace measurements; never builds or modifies simulator sources."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "scratch/ns-3-ub-tools"
BASELINE_COMMIT = "c7f3253ed3f26232702ab40f7991d5879a3794d0"
BASELINE_TOOLS = "0fec3aedb7fe778b8282a5a1257a262a80d3029d"
sys.path.insert(0, str(ROOT / ".agents/skills/openusim-run-experiment/scripts"))
from openusim_run_experiment.network_attribute_writer import (
    observability_preset,
    write_network_attributes,
)

INPUT_NAMES = (
    "node.csv",
    "topology.csv",
    "routing_table.csv",
    "transport_channel.csv",
    "traffic.csv",
)
RAW_OUTPUT_NAMES = ("reliable_rerouting.csv", "reliable_rerouting_occupancy_events.csv")
TREATMENTS = ("baseline-csv", "candidate-csv", "protobuf")


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def overrides(path):
    # Existing ConfigStore input: retain all original model choices, then apply the named preset.
    result = {}
    for line in path.read_text().splitlines():
        match = re.fullmatch(r'(?:default|global) (\S+) "(.*)"', line.strip())
        if match:
            # Same compatibility alias used by UbUtils::SetComponentsAttribute in both builds.
            key = (
                "ns3::UbTransportChannel::BaseRTO"
                if match[1] == "ns3::UbTransportChannel::InitialRTO"
                else match[1]
            )
            result[key] = match[2]
    return result


def prepare_case(package, row, source):
    case = package / "cases" / row["case_id"]
    case.mkdir(parents=True)
    for name in INPUT_NAMES:
        if (source / name).is_file():
            shutil.copy2(source / name, case / name)
    if row["scale"] != 1:
        path = case / "traffic.csv"
        with path.open() as stream:
            reader = csv.DictReader(stream)
            fields, traffic = reader.fieldnames, list(reader)
        with path.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            for task in traffic:
                task["dataSize(Byte)"] = str(int(task["dataSize(Byte)"]) * row["scale"])
                writer.writerow(task)
    values = overrides(source / "network_attribute.txt")
    values.update(observability_preset(row["preset"]))
    values.update(
        {
            "UB_TRACE_FORMAT": "protobuf" if row["treatment"] == "protobuf" else "csv",
            "UB_PARSE_TRACE_ENABLE": "false",
        }
    )
    resolution = write_network_attributes(case, explicit_overrides=values)
    if row["treatment"] == "baseline-csv":
        path = case / "network_attribute.txt"
        path.write_text(
            "\n".join(
                line
                for line in path.read_text().splitlines()
                if not line.startswith("global UB_TRACE_FORMAT ")
            )
            + "\n"
        )
        resolution["baseline_omission"] = "UB_TRACE_FORMAT is absent in the frozen baseline"
    save(case / "resolution.json", resolution)
    inputs = {
        p.name: digest(p)
        for p in case.iterdir()
        if p.name in (*INPUT_NAMES, "network_attribute.txt")
    }
    row["input_sha256"] = inputs
    row["case_dir"] = str(case)
    row["source_dir"] = str(source)
    row["fixed_controls"] = {
        "input_sha256": inputs,
        "seed": 10,
        "ranks": row["ranks"],
        "threads": row["threads"],
        "automatic_analysis": False,
        "transport_channel_mode": (
            "precomputed" if "transport_channel.csv" in inputs else "on-demand"
        ),
    }
    (case / "experiment-spec.md").write_text(
        f"# {row['case_id']}\n\nPlanning mode: experiment-group. Goal: host trace collection cost.\n"
        f"Reference topology/routes/workload: `{source}`; input hashes in matrix.yaml.\n"
        f"Traffic byte multiplier: {row['scale']}; task pairs, phases, routes and priority unchanged.\n"
        f"Routing intent: preserve all reference model overrides in full runtime-catalog snapshot.\n"
        f"Transport: {row['fixed_controls']['transport_channel_mode']}. Observability: {row['preset']}.\n"
        f"Treatment: {row['treatment']}. Ranks/threads: {row['ranks']}/{row['threads']}; seed10.\n"
        "Startup: README/QUICK_START and launcher/tools/build prerequisites verified.\n"
        "Execution and analysis: command-manifest.yaml, run-ledger.md and per-case metrics.json.\n"
        "No stop time; canonical output and test completion required. Automatic analysis disabled.\n"
        "Full resolved attributes, per-case inputs and hashes are preserved; no output reuse.\n"
    )
    return case


def prepare(package, baseline, stage, scale, parallel_source):
    package.mkdir(parents=True, exist_ok=False)
    candidate = ROOT
    rows = []
    if stage == "pilot":
        definitions = [
            (
                "pilot",
                "balanced",
                factor,
                ["pilot"],
                1,
                1,
                ROOT / "scratch/clos_32hosts-4leafs-8spines_pod2pod",
                ("baseline-csv",),
            )
            for factor in (1, 8, 64)
        ]
    else:
        definitions = [
            (
                "clos-" + preset,
                preset,
                scale,
                ["warmup", *range(1, 6)],
                1,
                1,
                ROOT / "scratch/clos_32hosts-4leafs-8spines_pod2pod",
                TREATMENTS,
            )
            for preset in ("balanced", "detailed")
        ]
        definitions += [
            (
                "small-" + preset,
                preset,
                1,
                ["support"],
                1,
                1,
                ROOT / "scratch/2nodes_single-tp",
                TREATMENTS,
            )
            for preset in ("minimal", "balanced")
        ]
        definitions += [
            (mode, "detailed", 1, ["support"], 2, threads, parallel_source, TREATMENTS)
            for mode, threads in (("mpi", 1), ("hybrid", 2))
        ]
    commands = []
    for block, preset, factor, rounds, ranks, threads, source, treatments in definitions:
        for index, repetition in enumerate(rounds):
            order = (
                treatments[index % len(treatments) :] + treatments[: index % len(treatments)]
            )
            for treatment in order:
                row = dict(
                    case_id=f"{block}-x{factor}-{repetition}-{treatment}",
                    block_id=block,
                    role="control" if treatment == "baseline-csv" else "treatment",
                    treatment=treatment,
                    preset=preset,
                    scale=factor,
                    repetition=repetition,
                    ranks=ranks,
                    threads=threads,
                    parallel_group="serial",
                    changed_variable="trace implementation / encoding",
                    prediction="PB reduces collection wall time and raw bytes at equal information",
                    reason="avoid text formatting and repeated labels",
                    falsification_signal="information mismatch, no byte reduction, or time not outside repeat spread",
                    metric_checks=[
                        "external wall",
                        "phase time",
                        "CPU",
                        "peak RSS",
                        "raw bytes",
                        "bytes/event",
                        "reports",
                        "canonical",
                        "raw view",
                    ],
                    expected_artifacts=[
                        "run.log",
                        "metrics.json",
                        "runlog/",
                        "canonical.rank*.txt",
                    ],
                    checkpoint_ids=["completion", "content-equality", "resource-budget"],
                )
                case = prepare_case(package, row, source)
                producer = baseline if treatment == "baseline-csv" else candidate
                program = producer / "build/scratch/ns3.44-ub-quick-example"
                command = [
                    str(program),
                    f"--case-path={case}",
                    f"--mtp-threads={threads}",
                    "--rng-run=10",
                    "--test=1",
                    f"--canonical-output={case / 'canonical'}",
                ]
                if ranks > 1:
                    command = [
                        "mpiexec",
                        "--oversubscribe",
                        "--bind-to",
                        "none",
                        "-n",
                        str(ranks),
                        *command,
                    ]
                commands.append(
                    dict(
                        case_id=row["case_id"],
                        phase="run",
                        command=command,
                        cwd=str(producer),
                        output_dir=str(case),
                        expected_artifacts=row["expected_artifacts"],
                    )
                )
                row["producer_root"] = str(producer)
                rows.append(row)
    save(
        package / "matrix.yaml", rows
    )  # JSON is a strict YAML subset; no YAML runtime dependency.
    save(package / "command-manifest.yaml", {"commands": commands})
    build_identity = {}
    for label, source in (("baseline", baseline), ("candidate", candidate)):
        paths = [
            source / "build/scratch/ns3.44-ub-quick-example",
            source / "cmake-cache/CMakeCache.txt",
        ]
        paths.extend(sorted((source / "build/lib").glob("*.so")))
        build_identity[label] = {str(path): digest(path) for path in paths}
    save(package / "build-identity.json", build_identity)
    shutil.copy2(
        ROOT / ".openusim/project/parameter-catalog.json", package / "parameter-catalog.json"
    )
    save(
        package / "provenance.json",
        {
            "baseline_main": BASELINE_COMMIT,
            "baseline_tools": BASELINE_TOOLS,
            "candidate_main": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
            ).strip(),
            "candidate_tools": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=TOOLS, text=True
            ).strip(),
            "script_sha256": digest(Path(__file__)),
            "stage": stage,
            "baseline_root": str(baseline),
            "candidate_root": str(candidate),
            "machine": (
                os.uname()._asdict() if hasattr(os.uname(), "_asdict") else list(os.uname())
            ),
            "env": {
                key: os.environ.get(key) for key in ("NS_LOG", "LD_PRELOAD", "OMP_NUM_THREADS")
            },
        },
    )
    (package / "experiment-plan.md").write_text(
        f"""# Trace collection benchmark ({stage})

## Claim and simulator boundary
PB reduces host collection time and raw bytes relative to original CSV with identical observations.
This is measured host execution cost, not network hardware performance or a change in simulated throughput.
Control: main {BASELINE_COMMIT}, tools {BASELINE_TOOLS}, independently archived and built.
Treatments: current CSV and PB. Same release compiler/profile, enabled MPI/MTP, topology, routes,
reference traffic (common byte multiplier {scale}), seed10, preset, buffer/FD defaults, no auto-analysis.
Full resolved catalog snapshots and input hashes are in each case and matrix.yaml. Only baseline
omits the newly introduced format global. Precomputed transport mappings are retained when present.

## Prediction and falsification
PB should reduce formatting/label costs and both primary metrics. Event/view/report/canonical mismatch
invalidates the comparison. For five formal repetitions, claim robust time improvement only if PB's
maximum full collection wall time is below baseline's minimum; otherwise overlapping ranges are
inconclusive (report medians, all values and paired ratios). Raw bytes must decrease in both main
balanced/detailed blocks. Analysis cost is reported independently and need not improve.

## Checkpoint policy
continue_full_matrix for performance mismatch; no automatic extra repeats. Stop and retain ledger
on semantic mismatch, failed/timeout command, raw pilot >256MiB, or available disk <20GiB.
One bounded baseline-balanced pilot each at x1,x8,x64, stopping after first run phase >=1s; later
pilot rows are marked skipped. The chosen common scale is sealed into a separate formal package.
If the cap/last pilot cannot provide stable timing, report inconclusive; never mix pilot/formal data.
Main balanced/detailed each have one warmup and five formal repetitions of all three treatments,
rotated order. Small minimal/balanced and MPI/hybrid support blocks have one run per treatment.
All operations are serial; no source/protocol/sampling changes to obtain gains.

## Artifact and measurement contract
Before execution, matrix/manifest/per-case specs/full attributes/input hashes and pending ledger exist.
Each process is timed externally from launch through exit, including output cleanup, simulation,
final callbacks, footer/schema/manifest and process shutdown. GNU time records CPU and peak RSS;
RSS for MPI is launcher/descendant maximum, not simultaneous aggregate rank memory. Existing runner
config/run/trace/total phase lines are retained; total-config-run-trace is a derived teardown gap.
No phase timer is relabeled as full collection time. Offline analysis and PB export are separately timed.
Raw bytes include all runlog trace/metadata files and the two legacy raw rerouting files in output;
ordinary console logs, canonical files and derived reports are excluded. Whole-case size is reported
separately. Fixed old CSV hashes/row counts, both reports and canonical hashes form the oracle;
PB's complete exported view must match. No row sort, field omission or timestamp normalization.

## Script contract and authority
`tests/protobuf_trace/benchmark.py prepare` only creates a new package and refuses existing roots.
`run` consumes its manifest, validates input hashes, refuses previously attempted rows, records
pending/running/success/failed/skipped states and never generates new cases or rebuilds sources.
The user authorized all ticket implementation and controlled benchmarks. Evidence11 baseline-src is
an explicitly permitted external build path; original cases are read-only. Analysis never overwrites
raw input. Raw archives and all failures remain available; retries require new named case rows.
"""
    )
    save(package / "ledger.json", {row["case_id"]: {"status": "pending"} for row in rows})
    render_ledger(package)
    print(package, len(rows), "planned cases")


def render_ledger(package):
    ledger = json.loads((package / "ledger.json").read_text())
    lines = [
        "# Run ledger",
        "",
        "Commands: command-manifest.yaml. Environment: provenance.json.",
        "Checkpoint policy: continue_full_matrix for performance; stop on failure/content/resource.",
        "Detailed timing, artifacts and failures: ledger.json and per-case metrics.json.",
        "",
        "| Case | Status | Exit | Wall s |",
        "| --- | --- | --- | --- |",
    ]
    for name, item in ledger.items():
        lines.append(
            f"| {name} | {item['status']} | {item.get('returncode', '')} | {item.get('wall_s', '')} |"
        )
    (package / "run-ledger.md").write_text("\n".join(lines) + "\n")


def measured(command, cwd, case, label, timeout, *, resource_guard=None):
    resource = case / f"{label}-resource.txt"
    wrapped = ["/usr/bin/time", "-f", "%U %S %M %e", "-o", str(resource), *command]
    start = time.perf_counter()
    timed_out = False
    resource_error = None
    with (case / f"{label}.log").open("w") as log:
        process = subprocess.Popen(
            wrapped, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
        )

        def terminate():
            nonlocal timed_out
            if process.poll() is None:
                timed_out = True
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

        watchdog = threading.Timer(timeout, terminate)
        watchdog.start()
        finished = threading.Event()

        def check_resources():
            nonlocal resource_error
            while not finished.wait(1):
                try:
                    reason = resource_guard()
                except Exception as error:
                    reason = f"resource monitor failed: {error}"
                if reason and process.poll() is None:
                    resource_error = reason
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    return

        monitor = threading.Thread(target=check_resources) if resource_guard else None
        if monitor:
            monitor.start()
        try:
            # Blocking wait avoids the up-to-50ms polling delay of wait(timeout=...).
            code = process.wait()
            elapsed = time.perf_counter() - start
        finally:
            watchdog.cancel()
            watchdog.join()
            finished.set()
            if monitor:
                monitor.join()
        if code:
            # An inner foreground timeout can exit before a grandchild. Keep the
            # failed invocation's remaining group inside this supervisor's lifetime.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    result = dict(command=command, cwd=str(cwd), wall_s=elapsed, returncode=code)
    if resource.exists():
        lines = resource.read_text().splitlines()
        fields = lines[-1].split() if lines else []
        if len(fields) == 4:
            result.update(
                user_s=float(fields[0]),
                system_s=float(fields[1]),
                peak_rss_kib=int(fields[2]),
                time_wall_s=float(fields[3]),
            )
    result["timed_out"] = timed_out
    if resource_error:
        result["resource_error"] = resource_error
    save(case / f"{label}-measurement.json", result)
    if resource_error:
        raise RuntimeError(f"{label}: {resource_error}")
    if timed_out:
        raise RuntimeError(f"{label} timed out after {timeout}s")
    if code:
        raise RuntimeError(f"{label} exited {code}; see {case / (label + '.log')}")
    return result


def raw_files(case):
    return [p for p in (case / "runlog").rglob("*") if p.is_file()] + [
        case / "output" / name
        for name in RAW_OUTPUT_NAMES
        if (case / "output" / name).is_file()
    ]


def csv_view(case):
    result = {
        p.relative_to(case / "runlog").as_posix(): p for p in (case / "runlog").rglob("*.csv")
    }
    result.update(
        {
            name: case / "output" / name
            for name in RAW_OUTPUT_NAMES
            if (case / "output" / name).is_file()
        }
    )
    return result


def phase_times(log):
    factors = {"us": 1e-6, "ms": 1e-3, "s": 1.0}
    phases = {}
    for phase, value, unit in re.findall(
        r"\[summary\]\s+(config|run|trace|total)\s+:\s+([\d.]+)\s+(us|ms|s)", log
    ):
        phases.setdefault(phase, []).append(float(value) * factors[unit])
    return phases


def run(package, selected):
    rows = {row["case_id"]: row for row in json.loads((package / "matrix.yaml").read_text())}
    manifest = json.loads((package / "command-manifest.yaml").read_text())["commands"]
    ledger = json.loads((package / "ledger.json").read_text())
    identity = package / "build-identity.json"
    if identity.exists():
        for build in json.loads(identity.read_text()).values():
            for path, sha in build.items():
                if digest(Path(path)) != sha:
                    raise RuntimeError(f"Build changed after experiment preparation: {path}")
    script_sha = digest(Path(__file__))
    snapshots = package / "runner-snapshots"
    snapshots.mkdir(exist_ok=True)
    if not (snapshots / (script_sha + ".py")).exists():
        shutil.copy2(__file__, snapshots / (script_sha + ".py"))
    for item in manifest:
        name = item["case_id"]
        if selected and name not in selected:
            continue
        if ledger[name]["status"] != "pending":
            raise RuntimeError(f"Refuse to overwrite previous attempt {name}")
        if shutil.disk_usage(package).free < 20 * 1024**3:
            raise RuntimeError("Disk safety checkpoint: less than 20GiB available")
        row, case = rows[name], Path(item["output_dir"])
        for path, sha in row["input_sha256"].items():
            if digest(case / path) != sha:
                raise RuntimeError(f"Changed planned input: {case / path}")
        ledger[name] = dict(
            status="running",
            started=time.time(),
            command=item["command"],
            measurement_script_sha256=script_sha,
        )
        save(package / "ledger.json", ledger)
        render_ledger(package)
        try:
            metrics = measured(item["command"], Path(item["cwd"]), case, "run", 180)
            log = (case / "run.log").read_text()
            metrics["phases_s"] = phase_times(log)
            if "PASSED" not in log:
                raise RuntimeError("Missing successful task-completion assertion")
            raw = raw_files(case)
            metrics["raw_bytes"] = sum(path.stat().st_size for path in raw)
            metrics["raw_inventory"] = {str(p.relative_to(case)): p.stat().st_size for p in raw}
            metrics["collection_case_bytes"] = sum(
                p.stat().st_size for p in case.rglob("*") if p.is_file()
            )
            metrics["canonical"] = {p.name: digest(p) for p in case.glob("canonical.rank*.txt")}
            if not metrics["canonical"]:
                raise RuntimeError("No canonical completion evidence")
            if row["block_id"] == "pilot" and metrics["raw_bytes"] > 256 * 1024**2:
                save(case / "metrics.json", metrics)
                raise RuntimeError("Pilot raw byte safety limit exceeded")
            # Pilot does not perform analysis or enter formal comparisons.
            if row["block_id"] != "pilot":
                parser = (
                    Path(row["producer_root"])
                    / "scratch/ns-3-ub-tools/trace_analysis/parse_trace.py"
                )
                metrics["analysis"] = measured(
                    [sys.executable, str(parser), str(case)],
                    Path(row["producer_root"]),
                    case,
                    "analysis",
                    600,
                )
                metrics["reports"] = {
                    p.name: digest(p)
                    for p in (case / "output").glob("*.csv")
                    if p.name in ("task_statistics.csv", "throughput.csv")
                }
                if set(metrics["reports"]) != {"task_statistics.csv", "throughput.csv"}:
                    raise RuntimeError("Incomplete analysis: both reports are required")
                if row["treatment"] == "protobuf":
                    view = case / "view"
                    metrics["export"] = measured(
                        [
                            sys.executable,
                            str(TOOLS / "ub_tools.py"),
                            "trace",
                            "export",
                            str(case),
                            "--output-dir",
                            str(view),
                            "--json",
                        ],
                        ROOT,
                        case,
                        "export",
                        600,
                    )
                    paths = {p.relative_to(view).as_posix(): p for p in view.rglob("*.csv")}
                    if row["ranks"] > 1:
                        paths = {Path(key).name: p for key, p in paths.items()}
                        if len(paths) != len(list(view.rglob("*.csv"))):
                            raise RuntimeError(
                                "Rank flattening would collide with legacy filenames"
                            )
                else:
                    paths = csv_view(case)
                metrics["view"] = {key: digest(path) for key, path in paths.items()}
                counts = {}
                for key, path in paths.items():
                    with path.open(newline="") as stream:
                        reader = csv.reader(stream)
                        next(reader)
                        counts[key] = sum(1 for _ in reader)
                metrics["stream_records"] = counts
                metrics["records"] = sum(counts.values())
                metrics["bytes_per_event"] = (
                    metrics["raw_bytes"] / metrics["records"] if metrics["records"] else None
                )
                reference_row = next(
                    r
                    for r in rows.values()
                    if r["block_id"] == row["block_id"] and r["treatment"] == "baseline-csv"
                )
                reference = Path(reference_row["case_dir"]) / "metrics.json"
                if not reference.exists() and reference_row["case_id"] != name:
                    raise RuntimeError(
                        "Reference has not been validated; run the control first"
                    )
                if reference.exists():
                    expected = json.loads(reference.read_text())
                    mismatches = [
                        key
                        for key in ("view", "stream_records", "reports", "canonical")
                        if metrics[key] != expected[key]
                    ]
                    metrics["comparison"] = {
                        "reference": reference_row["case_id"],
                        "mismatches": mismatches,
                    }
                    save(case / "metrics.json", metrics)
                    if mismatches:
                        raise RuntimeError(f"Content checkpoint failed: {mismatches}")
            save(case / "metrics.json", metrics)
            ledger[name].update(
                status="success", returncode=0, wall_s=metrics["wall_s"], ended=time.time()
            )
            print(name, f"{metrics['wall_s']:.3f}s", metrics["raw_bytes"], "bytes", flush=True)
            if row["block_id"] == "pilot" and max(metrics["phases_s"]["run"]) >= 1:
                save(
                    package / "pilot-selection.json",
                    {
                        "scale": row["scale"],
                        "reason": "first planned pilot with run phase >=1s",
                        "case_id": name,
                    },
                )
                for later, state in ledger.items():
                    if state["status"] == "pending":
                        state.update(status="skipped", reason="pilot target already reached")
                save(package / "ledger.json", ledger)
                render_ledger(package)
                break
        except Exception as error:
            ledger[name].update(
                status="failed", error=str(error), ended=time.time(), retryable=False
            )
            ledger[name]["measurements"] = {
                p.name: json.loads(p.read_text()) for p in case.glob("*-measurement.json")
            }
            save(package / "ledger.json", ledger)
            render_ledger(package)
            raise
        save(package / "ledger.json", ledger)
        render_ledger(package)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("prepare", "run"))
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--stage", choices=("pilot", "formal"), default="pilot")
    parser.add_argument("--scale", type=int, default=1)
    parser.add_argument("--parallel-source", type=Path)
    parser.add_argument("--case", action="append")
    args = parser.parse_args()
    if args.operation == "prepare":
        if not args.baseline or (args.stage == "formal" and not args.parallel_source):
            parser.error("prepare needs --baseline; formal also needs --parallel-source")
        prepare(
            args.package.resolve(),
            args.baseline.resolve(),
            args.stage,
            args.scale,
            args.parallel_source,
        )
    else:
        run(args.package.resolve(), args.case)


if __name__ == "__main__":
    main()
