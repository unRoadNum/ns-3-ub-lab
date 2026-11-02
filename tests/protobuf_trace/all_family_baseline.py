#!/usr/bin/env python3
"""Freeze and measure the QueueBatch production-Python baseline, without native decoding.

Run prepare/run/verify under the repository's shared resource flock. Outputs are new-only.
The reference checkout and its ignored raw archives are read-only inputs.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone

from benchmark import digest, measured, save

CONTROL_MAIN = "87d6a74589365d207f16601d8e2dbb0227f7a3b5"
CONTROL_TOOLS = "e4167b16a10bdeec1df53cecc1a4ae299806f697"
ARCHIVE = "scratch/20261101-protobuf-queue-batch-experiment"
EVIDENCE = "doc/benchmarks/protobuf-queue-batch-experiment/20261101"
GIB = 1024**3


def inventory(root):
    return {
        p.relative_to(root).as_posix(): {
            "bytes": p.stat().st_size,
            "allocated_bytes": p.stat().st_blocks * 512,
            "sha256": digest(p),
        }
        for p in sorted(root.rglob("*")) if p.is_file()
    }


def resource_problem(package):
    if shutil.disk_usage(package).free < 8 * GIB:
        return "free disk fell below the registered 8 GiB reserve"
    size = 0
    for path in package.rglob("*"):
        try:
            if path.is_file():
                size += path.stat().st_size
        except FileNotFoundError:
            # Output staging can be renamed while the supervisor samples its budget.
            continue
    if size > 16 * GIB:
        return "incremental output exceeded the registered 16 GiB budget"
    return None


def prepare(package, reference):
    if package.exists():
        raise RuntimeError(f"refuse existing package: {package}")
    for path, pin in [(reference, CONTROL_MAIN), (reference / "scratch/ns-3-ub-tools", CONTROL_TOOLS)]:
        actual = subprocess.check_output(["git", "-C", str(path), "rev-parse", "HEAD"], text=True).strip()
        if actual != pin:
            raise RuntimeError(f"source pin mismatch: {path}: {actual}")
    if shutil.disk_usage(package.parent).free < 24 * GIB:
        raise RuntimeError("baseline requires 16 GiB output budget plus 8 GiB reserve")
    evidence, archive = reference / EVIDENCE, reference / ARCHIVE
    index = json.loads((evidence / "artifact-index.json").read_text())
    for name, expected in index["files"].items():
        path = evidence / name
        if path.stat().st_size != expected["bytes"] or digest(path) != expected["sha256"]:
            raise RuntimeError(f"evidence mismatch: {path}")
    inputs = json.loads((evidence / "inputs-sha256.json").read_text())
    for name, sha in inputs.items():
        if digest(archive / name) != sha:
            raise RuntimeError(f"input mismatch: {name}")
    case = archive / "cases/full-batch"
    raw = case / "runlog/protobuf"
    raw_inventory = inventory(raw)
    if len(list(raw.glob("*.pbtrace"))) != 736:
        raise RuntimeError("expected 736 control streams")
    if sum(p["bytes"] for p in raw_inventory.values()) != 3086992999:
        raise RuntimeError("control raw byte count differs from frozen result")
    package.mkdir()
    (package / "control-tools").mkdir()
    with (package / "control-tools.tar").open("wb") as out:
        subprocess.run(["git", "-C", str(reference / "scratch/ns-3-ub-tools"),
                        "archive", CONTROL_TOOLS], stdout=out, check=True)
    with tarfile.open(package / "control-tools.tar") as data:
        data.extractall(package / "control-tools", filter="data")
    save(package / "tools-inventory.json", inventory(package / "control-tools"))
    with tarfile.open(evidence / "evidence.tar.gz") as frozen:
        for name in ("full-batch-views.json", "full-v1-views.json"):
            contents = frozen.extractfile(name).read()
            if contents != (archive / name).read_bytes():
                raise RuntimeError(f"view oracle differs from frozen evidence: {name}")
            (package / name).write_bytes(contents)
    shutil.copyfile(evidence / "inputs-sha256.json", package / "inputs-sha256.json")
    shutil.copyfile(evidence / "artifact-index.json", package / "reference-artifact-index.json")
    save(package / "raw-inventory.json", raw_inventory)
    canonical = case / "canonical.rank0.txt"
    if digest(canonical) != "11acc1dd5a9d550f2164ec985fcea0ba73ece1007701b88bca3b9d1019b5cc50":
        raise RuntimeError("canonical hash differs from frozen reference")
    save(package / "canonical-inventory.json", {
        canonical.name: {"bytes": canonical.stat().st_size, "sha256": digest(canonical)}
    })
    cli = str(package / "control-tools/ub_tools.py")
    commands = []
    for phase, command, format, destination, source in (
        ("parse", "parse", "protobuf", package / "reports", case),
        ("export", "export", None, package / "view", case),
        ("legacy-parse", "parse", "csv", package / "legacy-reports", package / "legacy-case"),
    ):
        argv = ["taskset", "-c", "15", sys.executable, cli, "trace", command, str(source)]
        if format is not None:
            argv += ["--format", format]
        argv += ["--output-dir", str(destination), "--json"]
        commands.append(dict(case_id="full-batch", phase=phase, argv=argv,
                             watchdog_s=3600, output_dir=str(destination)))
    save(package / "command-manifest.yaml", {"commands": commands})
    save(package / "matrix.yaml", {"cases": [{"case_id": "full-batch", "role": "control",
         "case_dir": str(case), "changed_variable": "none; complete baseline measurement",
         "fixed_controls": "frozen raw, tools, Python runtime, CPU15",
         "prediction": "complete lossless production processing within 3600 s per phase",
         "falsification_signal": "timeout, mismatched view or reports, incomplete publication"}]})
    (package / "cases/full-batch").mkdir(parents=True)
    (package / "cases/full-batch/experiment-spec.md").write_text(
        f"# Frozen control\n\nInput case: {case}\n\nNo simulation or input mutation. "
        "Exact input hashes: ../../inputs-sha256.json. Commands: ../../command-manifest.yaml.\n")
    (package / "experiment-plan.md").write_text(
        "# Complete QueueBatch Python baseline\n\n"
        "Control: frozen QueueBatch raw and matching tools; no treatment in ticket 01.\n"
        "Claim/prediction: normal Python parse/export completes losslessly in the registered budget.\n"
        "Evidence: 736 files, 265953028 rows, complete CSV hashes, two reports, raw/canonical hashes.\n"
        "A third production parse reads the full exported CSV view and compares both reports.\n"
        "Checkpoint: stop on hash/content/I/O/resource failure; do not count timeout as completion.\n"
        "Each phase has 3600 s watchdog (+10 s kill grace); 300 s is only a challenge.\n"
        "Incremental output budget 16 GiB; preserve 8 GiB free. All new outputs retained.\n"
        "Use flock -x /tmp/openusim-trace-split-20261101/resource.lock for the entire run.\n"
        "Old collection timing/native helper evidence does not establish this baseline.\n")
    save(package / "provenance.json", dict(
        created_utc=datetime.now(timezone.utc).isoformat(), reference=str(reference),
        main=CONTROL_MAIN, tools=CONTROL_TOOLS, python=sys.version,
        protobuf=subprocess.check_output(
            [sys.executable, "-c", "import google.protobuf; print(google.protobuf.__version__)"],
            text=True).strip(),
        measurement_helper_sha256=digest(Path(__file__).with_name("benchmark.py")),
        baseline_driver_sha256=digest(Path(__file__)),
        view_oracle_sha256={name: digest(package / name) for name in (
            "full-batch-views.json", "full-v1-views.json")},
        host=subprocess.check_output(["uname", "-a"], text=True).strip(),
        tools_archive_sha256=digest(package / "control-tools.tar"),
        evidence_index_sha256=digest(evidence / "artifact-index.json"),
        input_case=str(case), initial_free_bytes=shutil.disk_usage(package).free,
        startup="README/QUICK_START and required paths checked; no new build claimed"))
    shutil.copyfile(__file__, package / "baseline-driver.py")
    shutil.copyfile(Path(__file__).with_name("benchmark.py"), package / "measurement-helper.py")
    (package / "run-ledger.md").write_text("# Baseline run ledger\n\nPreflight passed; parse/export pending.\n")


def run(package):
    provenance = json.loads((package / "provenance.json").read_text())
    for path, key in ((Path(__file__), "baseline_driver_sha256"),
                      (Path(__file__).with_name("benchmark.py"), "measurement_helper_sha256")):
        if digest(path) != provenance[key]:
            raise RuntimeError(f"measurement source changed after preparation: {path}")
    manifest = json.loads((package / "command-manifest.yaml").read_text())
    expected_tools = json.loads((package / "tools-inventory.json").read_text())
    if inventory(package / "control-tools") != expected_tools:
        raise RuntimeError("frozen production tools changed after preparation")
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["PYTHONUNBUFFERED"] = "1"
    for item in manifest["commands"]:
        phase = item["phase"]
        if (package / f"{phase}.log").exists() or Path(item["output_dir"]).exists():
            raise RuntimeError(f"refuse replaying existing attempt: {phase}")
        if shutil.disk_usage(package).free < (20 if phase == "export" else 8) * GIB:
            raise RuntimeError("insufficient free disk for phase and reserve")
        if phase == "legacy-parse":
            case = package / "legacy-case"
            case.mkdir()
            (case / "runlog").symlink_to(package / "view", target_is_directory=True)
            original = Path(json.loads((package / "provenance.json").read_text())["input_case"])
            shutil.copyfile(original / "traffic.csv", case / "traffic.csv")
        with (package / "run-ledger.md").open("a") as ledger:
            ledger.write(f"\n{datetime.now(timezone.utc).isoformat()} {phase}: running\n")
        print(f"{phase}: starting complete production processing", flush=True)
        try:
            result = measured(["timeout", "--foreground", "--signal=TERM", "--kill-after=10s",
                               str(item["watchdog_s"]), *item["argv"]],
                              package, package, phase, item["watchdog_s"] + 30,
                              resource_guard=lambda: resource_problem(package))
        except Exception as error:
            measurement = package / f"{phase}-measurement.json"
            if measurement.exists():
                failure = json.loads(measurement.read_text())
                failure["watchdog_timeout"] = failure["returncode"] == 124
                failure["challenge_300s_passed"] = False
                save(measurement, failure)
            with (package / "run-ledger.md").open("a") as ledger:
                ledger.write(f"{phase}: failed/timeout: {error}; partial output is not success.\n")
            raise
        result["challenge_300s_passed"] = result["wall_s"] <= 300
        save(package / f"{phase}-measurement.json", result)
        with (package / "run-ledger.md").open("a") as ledger:
            ledger.write(f"{phase}: production command exited 0; {result['wall_s']:.3f} s; verification pending.\n")
        print(f"{phase}: command complete", flush=True)


def verify_full_view(view, expected):
    """Verify the fixed 736-stream reference through normal export metadata and bytes."""
    view = Path(view)
    found = {p.relative_to(view).as_posix() for p in view.rglob("*.csv")}
    names = {str(Path(row["path"]).with_suffix(".csv")) for row in expected}
    if found != names:
        raise RuntimeError("export file set mismatch")
    info = json.loads((view / "export-info.json").read_text())
    if (info["records_exported"] != 265953028 or not info["input_set_complete"]
            or len(info["sources"]) != 736
            or any(item["input_state"] != "complete" for item in info["sources"])):
        raise RuntimeError("production export did not validate the complete archive")
    sources = {item["output_path"]: item for item in info["sources"]}
    if set(sources) != names:
        raise RuntimeError("production export metadata file set mismatch")
    results = []
    for row in expected:
        name = str(Path(row["path"]).with_suffix(".csv"))
        path = view / name
        sha = digest(path)
        if sha != row["sha256"] or path.stat().st_size != row["bytes"]:
            raise RuntimeError(f"view mismatch: {name}")
        actual = sources[name]
        if (actual["records_validated"] != row["records"]
                or actual["records_exported"] != row["records"]):
            raise RuntimeError(f"logical record count mismatch: {name}")
        results.append(dict(path=name, sha256=sha, bytes=path.stat().st_size,
                            records=actual["records_validated"]))
    if sum(row["records"] for row in results) != 265953028:
        raise RuntimeError("reference record count mismatch")
    return results


def verify(package):
    problem = resource_problem(package)
    if problem:
        raise RuntimeError(problem)
    provenance = json.loads((package / "provenance.json").read_text())
    for name, expected in provenance["view_oracle_sha256"].items():
        if digest(package / name) != expected:
            raise RuntimeError(f"frozen view oracle changed: {name}")
    original = Path(provenance["input_case"])
    expected_inputs = json.loads((package / "inputs-sha256.json").read_text())
    for name, expected in expected_inputs.items():
        if digest(Path(provenance["reference"]) / ARCHIVE / name) != expected:
            raise RuntimeError(f"original case input changed: {name}")
    for name, expected in json.loads((package / "canonical-inventory.json").read_text()).items():
        if digest(original / name) != expected["sha256"]:
            raise RuntimeError("original canonical changed during processing")
    measurements = {}
    for phase in ("parse", "export", "legacy-parse"):
        result = json.loads((package / f"{phase}-measurement.json").read_text())
        if (result["returncode"] != 0 or result["timed_out"] or result.get("resource_error")
                or result.get("user_s", -1) < 0 or result.get("system_s", -1) < 0
                or result.get("peak_rss_kib", 0) <= 0):
            raise RuntimeError(f"missing complete successful resource measurement: {phase}")
        measurements[phase] = result
    expected_raw = json.loads((package / "raw-inventory.json").read_text())
    if inventory(Path(provenance["input_case"]) / "runlog/protobuf") != expected_raw:
        raise RuntimeError("original raw archive changed after preparation")
    expected_tools = json.loads((package / "tools-inventory.json").read_text())
    if inventory(package / "control-tools") != expected_tools:
        raise RuntimeError("frozen production tools changed during processing")
    expected = json.loads((package / "full-batch-views.json").read_text())
    results = verify_full_view(package / "view", expected)
    for name in ("task_statistics.csv", "throughput.csv"):
        if not (package / "reports" / name).is_file():
            raise RuntimeError(f"missing report: {name}")
        if (package / "reports" / name).read_bytes() != (package / "legacy-reports" / name).read_bytes():
            raise RuntimeError(f"production Protobuf/legacy statistics differ: {name}")
    save(package / "verified-views.json", results)
    save(package / "report-inventory.json", inventory(package / "reports"))
    with (package / "run-ledger.md").open("a") as ledger:
        ledger.write("\nAll 736 CSV files byte/hash-identical to frozen full views; both reports match the production legacy parser.\n")
    save(package / "complete.json", dict(status="passed", streams=736, records=265953028,
                                         view_bytes=sum(row["bytes"] for row in results),
                                         input_bytes=sum(row["bytes"] for row in expected_raw.values()),
                                         reports_match=True, raw_unchanged=True,
                                         measurements=measurements))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run", "verify"))
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--reference", type=Path)
    args = parser.parse_args()
    package = args.package.resolve()
    if args.action == "prepare":
        if not args.reference:
            parser.error("prepare requires --reference")
        prepare(package, args.reference.resolve())
    else:
        {"run": run, "verify": verify}[args.action](package)


if __name__ == "__main__":
    main()
