"""Preregister and execute the finite matched QueueBatch/all-family collection study."""

import argparse
from decimal import Decimal
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import tarfile
import time

from benchmark import ROOT, digest, measured, overrides, save
from all_family_baseline import inventory, verify_full_view


CONTROL_MAIN = "87d6a74589365d207f16601d8e2dbb0227f7a3b5"
CONTROL_TOOLS = "e4167b16a10bdeec1df53cecc1a4ae299806f697"
CANONICAL = "11acc1dd5a9d550f2164ec985fcea0ba73ece1007701b88bca3b9d1019b5cc50"
INPUTS = ("structured_topology.txt", "compressed_routing.bin", "structured_summary.json", "traffic.csv")
ROUNDING = Decimal("0.02")


def evaluate_pairs(rows):
    expected = {(repetition, variant) for repetition in ("warmup", 1, 2, 3, 4, 5)
                for variant in ("A", "B")}
    by_key = {(row["repetition"], row["variant"]): row for row in rows}
    if len(rows) != 12 or set(by_key) != expected:
        raise ValueError("Exactly one warmup and five complete formal pairs are required")
    for row in rows:
        if row["status"] != "passed" or row["evidence_matched"] is not True:
            raise ValueError("Every registered run must pass its integrity checks")
        if (not math.isfinite(row["cpu_s"]) or row["cpu_s"] <= 0
                or type(row["raw_bytes"]) is not int or row["raw_bytes"] <= 0):
            raise ValueError("Missing or invalid collection metrics")
    pairs = []
    for repetition in range(1, 6):
        a, b = by_key[(repetition, "A")], by_key[(repetition, "B")]
        difference = Decimal(str(b["cpu_s"])) - Decimal(str(a["cpu_s"]))
        pairs.append(dict(repetition=repetition, control_cpu_s=a["cpu_s"],
                          treatment_cpu_s=b["cpu_s"], cpu_delta_s=float(difference),
                          cpu_delta_percent=100 * float(difference) / a["cpu_s"],
                          cpu_lower_beyond_rounding=difference < -ROUNDING,
                          control_raw_bytes=a["raw_bytes"], treatment_raw_bytes=b["raw_bytes"],
                          raw_delta_bytes=b["raw_bytes"] - a["raw_bytes"],
                          raw_strictly_lower=b["raw_bytes"] < a["raw_bytes"]))
    medians = {v: statistics.median(by_key[(r, v)]["cpu_s"] for r in range(1, 6))
               for v in ("A", "B")}
    median_lower = Decimal(str(medians["B"])) < Decimal(str(medians["A"])) - ROUNDING
    cpu = all(p["cpu_lower_beyond_rounding"] for p in pairs) and median_lower
    space = all(p["raw_strictly_lower"] for p in pairs)
    return dict(status="passed" if cpu and space else "not_met", cpu_passed=cpu,
                space_passed=space, pairs=pairs, median_cpu_s=medians,
                median_lower_beyond_rounding=median_lower, rounding_uncertainty_s=float(ROUNDING),
                warmup_excluded=True, default_release_authorized=cpu and space)


def read(path):
    return json.loads(Path(path).read_text())


def content_inventory(path):
    return {name: {key: row[key] for key in ("bytes", "sha256")}
            for name, row in inventory(path).items()}


def cache_values(path):
    return {line.split(":", 1)[0]: line.split("=", 1)[1]
            for line in path.read_text().splitlines()
            if line and not line.startswith(("#", "//")) and ":" in line and "=" in line}


def compile_options(cache):
    result = {}
    wanted = ("/model/simulator.cc.o:", "/model/ub-utils.cc.o:", "/examples/ub-case-runner.cc.o:")
    current = None
    for line in (cache / "build.ninja").read_text().splitlines():
        if line.startswith("build "):
            current = next((suffix for suffix in wanted if suffix in line), None)
            if current:
                result[current] = {}
        elif current and line.startswith(("  FLAGS =", "  DEFINES =")):
            name, value = line.strip().split(" =", 1)
            result[current][name] = value.strip()
    if set(result) != set(wanted):
        raise RuntimeError("Missing representative compiled-source options")
    return result


def comparable_options(options, source_root):
    quote = chr(92) + '"'
    token = "-DPROJECT_SOURCE_PATH=" + quote + str(source_root) + quote
    result = {}
    for name, values in options.items():
        if values["DEFINES"].count(token) != 1:
            raise RuntimeError("Unexpected source-root compile definition")
        result[name] = dict(values, DEFINES=values["DEFINES"].replace(token, "-DPROJECT_SOURCE_PATH=<source-root>"))
    return result


def resource_problem(package, budget_bytes, free_reserve_bytes):
    # The original baseline guard has fixed16/8GiB limits. Reuse its continuous
    # per-path loop with explicit study bounds, keeping rename tolerance.
    if shutil.disk_usage(package).free < free_reserve_bytes:
        return "Free space below preregistered reserve"
    size = 0
    for path in package.rglob("*"):
        try:
            if path.is_file():
                size += path.stat().st_size
        except FileNotFoundError:
            # Output staging can be renamed while the supervisor samples its budget.
            continue
    if size > budget_bytes:
        return "Package exceeds preregistered budget"
    return None


def prepare(args):
    package = args.package.resolve()
    reference, control, control_build = (p.resolve() for p in
                                          (args.reference, args.control_source, args.control_build))
    baseline, new_anchor = args.baseline.resolve(), args.new_anchor.resolve()
    if read(baseline / "complete.json")["status"] != "passed":
        raise RuntimeError("Incomplete control production Python anchor")
    if (read(new_anchor / "complete.json")["status"] != "passed"
            or read(new_anchor / "supplemental-audit-complete.json")["status"] != "passed"):
        raise RuntimeError("Incomplete treatment production Python anchor")
    old_views = {Path(r["path"]).with_suffix(".csv").as_posix():
                 (r["sha256"], r["bytes"], r["records"])
                 for r in read(baseline / "full-batch-views.json")}
    new_views = {r["path"]: (r["sha256"], r["bytes"], r["records"])
                 for r in read(new_anchor / "verified-views.json")}
    if old_views != new_views or len(old_views) != 736:
        raise RuntimeError("Full Python anchors do not prove identical ordered CSV")
    if shutil.disk_usage(ROOT).free < 96 * 1024**3:
        raise RuntimeError("Need96GiB free before the64GiB bounded matrix")
    package.mkdir()
    (package / ".gitignore").write_text("*\n")
    (package / "launch-src").mkdir()
    frozen_tools = package / "processing-tools"
    frozen_tools.mkdir()
    tools = ROOT / "scratch/ns-3-ub-tools"
    if subprocess.check_output(["git", "-C", str(tools), "status", "--porcelain"]):
        raise RuntimeError("Validation tools must be committed and clean")
    with (package / "processing-tools.tar").open("wb") as out:
        subprocess.run(["git", "-C", str(tools), "archive", "HEAD"], stdout=out, check=True)
    with tarfile.open(package / "processing-tools.tar") as archive:
        archive.extractall(frozen_tools, filter="data")
    bindings = {}
    for name, row in content_inventory(frozen_tools).items():
        bindings[str(frozen_tools / name)] = row["sha256"]
    for source in (Path(__file__), ROOT / "tests/protobuf_trace/benchmark.py",
                   ROOT / "tests/protobuf_trace/all_family_baseline.py",
                   ROOT / ".agents/skills/openusim-run-experiment/scripts/openusim_run_experiment/network_attribute_writer.py",
                   ROOT / ".agents/skills/openusim-run-experiment/scripts/openusim_run_experiment/case_checker.py"):
        shutil.copy2(source, package / "launch-src" / source.name)
        bindings[str(source.resolve())] = digest(source)
    cache_a, cache_b = control_build.parent / "control-cache", ROOT / "cmake-cache"
    fixed_keys = ("CMAKE_BUILD_TYPE", "CMAKE_CXX_COMPILER", "CMAKE_CXX_FLAGS", "CMAKE_CXX_FLAGS_RELEASE",
                  "NS3_ASSERT", "NS3_LOG", "NS3_EXAMPLES", "NS3_TESTS", "NS3_MPI", "NS3_MTP",
                  "NS3_UB_PROTOBUF_TRACE", "NS3_WARNINGS_AS_ERRORS", "NS3_NATIVE_OPTIMIZATIONS",
                  "NS3_LINK_TIME_OPTIMIZATION", "NS3_PRECOMPILE_HEADERS", "NS3_COLORED_OUTPUT",
                  "Protobuf_INCLUDE_DIR", "Protobuf_LIBRARY_RELEASE", "Protobuf_LITE_LIBRARY_RELEASE",
                  "Protobuf_PROTOC_EXECUTABLE")
    a, b = cache_values(cache_a / "CMakeCache.txt"), cache_values(cache_b / "CMakeCache.txt")
    options_a, options_b = compile_options(cache_a), compile_options(cache_b)
    normalized_a, normalized_b = comparable_options(options_a, control), comparable_options(options_b, ROOT)
    if any(a[k] != b[k] for k in fixed_keys) or normalized_a != normalized_b:
        raise RuntimeError("Control/treatment compiler, dependencies or options differ")
    build_evidence = dict(fixed_cache_values={k: a[k] for k in fixed_keys},
                          compile_options=normalized_a, original_options=dict(A=options_a, B=options_b),
                          permitted_difference="Only PROJECT_SOURCE_PATH absolute root; independent source directories. No optimization/feature definition normalized.", files={})
    for variant, cache in (("A", cache_a), ("B", cache_b)):
        destination = package / ("build-" + variant)
        destination.mkdir()
        for name in ("CMakeCache.txt", "build.ninja"):
            shutil.copy2(cache / name, destination / name)
        build_evidence["files"][variant] = {name: digest(destination / name)
                                             for name in ("CMakeCache.txt", "build.ninja")}
    save(package / "matched-builds.json", build_evidence)
    variants = {
        "A": dict(source=control, program=control_build / "scratch/ns3.44-ub-quick-example",
                  library=control_build / "lib/libns3.44-unified-bus.so",
                  input=reference / "scratch/20261101-protobuf-queue-batch-experiment/cases/full-batch",
                  raw=reference / "scratch/20261101-protobuf-queue-batch-experiment/cases/full-batch/runlog/protobuf",
                  anchor=baseline, raw_inventory=baseline / "raw-inventory.json"),
        "B": dict(source=ROOT, program=ROOT / "build/scratch/ns3.44-ub-quick-example",
                  library=ROOT / "build/lib/libns3.44-unified-bus.so",
                  input=new_anchor / "cases/full-current",
                  raw=new_anchor / "cases/full-current/runlog/protobuf",
                  anchor=new_anchor, raw_inventory=new_anchor / "raw-inventory.json"),
    }
    dependencies = {}
    for variant, info in variants.items():
        listing = subprocess.check_output(["ldd", str(info["program"])], text=True)
        (package / ("linked-dependencies-" + variant + ".txt")).write_text(listing)
        dependencies[variant] = {}
        for name, path in re.findall(r"\s*(\S+) => (/\S+) ", listing):
            bindings[path] = digest(Path(path))
            dependencies[variant][name] = bindings[path]
    common_dependencies = set(dependencies["A"]) | set(dependencies["B"])
    for name in common_dependencies:
        if not name.startswith("libns3.") and dependencies["A"].get(name) != dependencies["B"].get(name):
            raise RuntimeError("Non-ns3 linked dependency mismatch: " + name)
    save(package / "linked-dependencies.json", dependencies)
    sys.path.insert(0, str(ROOT / ".agents/skills/openusim-run-experiment/scripts"))
    from openusim_run_experiment import network_attribute_writer as writer
    from openusim_run_experiment.case_checker import check_case_files
    templates = {}
    oracle_hashes = {}
    for variant, info in variants.items():
        expected = {name: {key: row[key] for key in ("bytes", "sha256")}
                    for name, row in read(info["raw_inventory"]).items()}
        if content_inventory(info["raw"]) != expected:
            raise RuntimeError("Frozen raw anchor changed: " + variant)
        save(package / ("raw-anchor-" + variant + ".json"), expected)
        shutil.copy2(info["raw"] / "manifest.json", package / ("anchor-manifest-" + variant + ".json"))
        oracle_names = (("complete.json", "full-batch-views.json", "verified-views.json", "raw-inventory.json")
                        if variant == "A" else
                        ("complete.json", "verified-views.json", "raw-inventory.json", "supplemental-audit-complete.json"))
        oracle_hashes[variant] = {str(info["anchor"] / name): digest(info["anchor"] / name)
                                  for name in oracle_names}
        for path, sha in oracle_hashes[variant].items():
            destination = package / ("oracles-" + variant) / Path(path).name
            destination.parent.mkdir(exist_ok=True)
            shutil.copy2(path, destination)
            if digest(destination) != sha:
                raise RuntimeError("Oracle copy differs")
            bindings[str(destination)] = sha
        for key in ("program", "library"):
            bindings[str(info[key])] = digest(info[key])
        templates[variant] = package / ("template-" + variant)
        templates[variant].mkdir()
        writer.repo_root = lambda info=info: info["source"]

        def query(flag, info=info):
            command = [str(info["program"]), "--case-path=" + str(info["source"] / "scratch/2nodes_single-tp"), flag]
            result = subprocess.run(command, cwd=info["source"], capture_output=True, text=True, timeout=30, check=True)
            return result.stdout + result.stderr

        writer._run_query = query
        # Each source has its own query cache; never mutate the readonly reference.
        writer.load_or_build_parameter_catalog()
        resolution = writer.write_network_attributes(templates[variant], explicit_overrides=overrides(info["input"] / "network_attribute.txt"))
        save(templates[variant] / "resolution.json", resolution)
        shutil.copy2(info["source"] / writer.CATALOG_CACHE_PATH, package / ("parameter-catalog-" + variant + ".json"))
    resolved = {v: overrides(p / "network_attribute.txt") for v, p in templates.items()}
    encoding = {"UB_TRACE_BATCH_DEVELOPMENT", "UB_TRACE_QUEUE_BATCH_EXPERIMENT"}
    common = [{k: val for k, val in resolved[v].items() if k not in encoding} for v in ("A", "B")]
    if common[0] != common[1]:
        raise RuntimeError("Unplanned non-encoding parameter difference")
    if (resolved["A"].get("UB_TRACE_QUEUE_BATCH_EXPERIMENT") != "true"
            or resolved["B"].get("UB_TRACE_BATCH_DEVELOPMENT") != "true"
            or common[0]["UB_PARSE_TRACE_ENABLE"] != "false"):
        raise RuntimeError("Incorrect encoding or automatic analysis selection")
    (package / "temporary-views").mkdir()
    cases, commands, validation_commands = [], [], []
    for repetition, order in (("warmup", "AB"), (1, "AB"), (2, "BA"), (3, "AB"), (4, "BA"), (5, "AB")):
        for variant in order:
            info = variants[variant]
            case_id = str(repetition) + "-" + variant
            case = package / "cases" / case_id
            case.mkdir(parents=True)
            (case / "experiment-spec.md").write_text(
                f"# {case_id}\n\nFrozen original64host structured inputs;4032 RTP URMA_WRITE tasks3853517B,\n"
                f"on-demandTP, balanced+Queue/SUMMARY, variant{variant},CPU15/local1rank/1thread.\n"
                "Generic seed/run1/1 flags preserve inherited effective seed10/run1. AnalysisOFF.\n"
                "Claim/controls/prediction/artifact/checkpoint contracts:../../experiment-plan.md.\n"
                "Warmup excluded; all five formal pairs must pass CPU/space; no output reuse.\n")
            for name in INPUTS:
                shutil.copy2(info["input"] / name, case / name)
            for name in ("network_attribute.txt", "resolution.json"):
                shutil.copy2(templates[variant] / name, case / name)
            gate = check_case_files(case, transport_channel_mode="on-demand")
            save(case / "case-gate.json", gate)
            if gate["status"] != "ok":
                raise RuntimeError("Case gate failed")
            input_hashes = {name: digest(case / name) for name in (*INPUTS, "network_attribute.txt")}
            for name in INPUTS:
                if input_hashes[name] != digest(variants["A"]["input"] / name):
                    raise RuntimeError("Original input differs: " + name)
            argv = ["taskset", "-c", "15", str(info["program"]), "--case-path=" + str(case),
                    "--RngSeed=1", "--RngRun=1", "--mtp-threads=1", "--canonical-output=" + str(case / "canonical"),
                    "--runtime-storage-snapshot=" + str(case / "storage.csv"),
                    "--structured-topology-file=" + str(case / "structured_topology.txt"),
                    "--compressed-routing-file=" + str(case / "compressed_routing.bin"),
                    "--route-runtime-mode=compressed-table-lookup"]
            row = dict(case_id=case_id, repetition=repetition, variant=variant, case_dir=str(case),
                       status="pending", input_sha256=input_hashes, role="control" if variant == "A" else "treatment",
                       changed_variable="whole trace recording implementation QueueBatch vs all-family3/3",
                       prediction="equal logical evidence, lower totalraw and collectionCPU",
                       falsification_signal="any evidence mismatch or CPU/space gate failure",
                       expected_artifacts=["runlog/protobuf", "canonical.rank0.txt", "storage.csv"],
                       checkpoint_policy="continue_full_matrix on safe performance negatives; stop on integrity/resource/failure")
            cases.append(row)
            commands.append(dict(case_id=case_id, argv=argv, timeout=3600))
            validation_commands.append(dict(case_id=case_id, execute_if="raw differs from fully verified anchor",
                argv=["taskset", "-c", "15", "python3.12", str(frozen_tools / "ub_tools.py"), "trace", "export", str(case),
                      "--output-dir", str(package / "temporary-views" / case_id), "--json"],
                output=str(package / "temporary-views" / case_id), timeout=3600,
                retention="Declared temporary; remove only after full publication, all736 ordered hash/count/byte checks and saved proof"))
    save(package / "matrix.yaml", dict(cases=cases))
    save(package / "command-manifest.yaml", dict(commands=commands, logical_validation=validation_commands))
    (package / "experiment-plan.md").write_text(
        "# Matched full collection comparison\n\n"
        "Approved ticket09; control frozen QueueBatch87d6a745/tools e4167b16; treatment08c8d5c62ef/toolsa8eb0607.\n"
        "Claim: all-family3/3 lowers total raw bytes and complete collection CPU with identical evidence.\n"
        "Prediction: both decrease, due to fewer repeated values/messages/writer calls. This is a whole\n"
        "implementation interaction study; no individual transform attribution. Same exact original64host\n"
        "structured topology/routes/traffic and all common model/observability/budget attributes; full\n"
        "runtime-catalog snapshots per build. GCC13.3/release-O3/PB3.21.12/MPI+MTP ON/testsON match.\n"
        "CPU15/local1rank/1thread/generic seed/run1/1 with inherited effective seed10/run1, analysisOFF.\n"
        "One fresh warmupAB, five formal AB/BA/AB/BA/AB; exactly12 runs, whole matrix one continuous flock.\n"
        "Measure GNUtime user+system/wall/RSS over complete process including setup/Finalize/metadata/Release;\n"
        "no analysis. Every formal BCPU must be lower by more than0.02s paired rounding uncertainty,\n"
        "B median lower by that bound; every B totalraw+schema+manifest strictly lower. No minimumpercent.\n"
        "Space also records allocated bytes/per-family records+bytes/full case space; not deviceIO.\n"
        "Between timed runs the shared inventory helper hashes all raw files outside collection timing\n"
        "for both variants, probing the cached proof and recording sizes. These serial inter-run hashes\n"
        "are explicitly part of supervision, not collectionCPU; no fullCSV export interleaves collection.\n"
        "Evidence: exact736streamfile-set/schema/265953028counts/canonical preliminary checks. After all12\n"
        "fresh collection runs, execute the registered logical validation phase. Raw byte/hash equality\n"
        "against the fully productionPython-verified01/08 anchor is a cached full logical proof. A raw\n"
        "cache miss requires actual full normal productionPythonCSVexport and the shared verifier's all736\n"
        "ordered hashes/counts/11736029548bytes. Binary block variation is allowed; not metadata-only\n"
        "acceptance. Collection success stays pending logical validation; allproofs required before gates.\n"
        "ProductionCSVviews are declaredtemporary: delete onlyaftercompletepublication+fullchecks+saved\n"
        "proof/export-info/inventory; keep allraw andoriginal01/08realCSV. Failure/partial views retained.\n"
        "No sorting, new decoder/native offline helper or reuse/resume of the earlier failedraw-anchor\n"
        "matrix. Exact12freshcases, unchangedCPU/spacegates; evidence method preregistered before samples.\n"
        "Artifact contract: allraw/schema/manifest,inputs/catalog/resolution,canonical,measurements,source/\n"
        "build/oracle/harness hashes,logs/ledger retained. Prior08postlaunchattestation limitation persists.\n"
        "Checkpoint: continue_full_matrix on safe performance mismatch; stop dependent runs on hash/\n"
        "canonical/correctness/IO/timeout/resource failure. No silent retry/overwrite/extra samples.\n"
        "Eachcollection/export3600s, package64GiB/free32GiB; source/build preparation outsidepackage retained.\n"
        "If dualgate fails, keep all negatives, do not release/switch default/close09complete; next designdecision.\n")
    (package / "run-ledger.md").write_text("# Run ledger\n\nPrepared; no samples executed. continue_full_matrix on safe performance negatives.\n")
    for name in ("experiment-plan.md", "matrix.yaml", "command-manifest.yaml", "matched-builds.json",
                 "raw-anchor-A.json", "raw-anchor-B.json", "parameter-catalog-A.json", "parameter-catalog-B.json",
                 "anchor-manifest-A.json", "anchor-manifest-B.json", "linked-dependencies.json", "processing-tools.tar"):
        bindings[str(package / name)] = digest(package / name)
    for row in cases:
        case = Path(row["case_dir"])
        for name in (*INPUTS, "network_attribute.txt", "experiment-spec.md"):
            bindings[str(case / name)] = digest(case / name)
    toolchain = ROOT / ".scratch/protobuf-trace/toolchain/root/usr/lib/x86_64-linux-gnu"
    for name in ("libprotobuf.so.32.0.12", "libprotobuf-lite.so.32.0.12"):
        bindings[str(toolchain / name)] = digest(toolchain / name)
    save(package / "launch-bindings.json", dict(bindings=bindings, oracle_hashes=oracle_hashes,
         created_ns=time.time_ns(), timing="All bindings and exact source copies recorded before any sample",
         main_base=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
         tools=subprocess.check_output(["git", "-C", str(ROOT / "scratch/ns-3-ub-tools"), "rev-parse", "HEAD"], text=True).strip(),
         control_main=CONTROL_MAIN, control_tools=CONTROL_TOOLS, environment={name: os.environ.get(name)
         for name in ("LD_LIBRARY_PATH", "LD_PRELOAD", "OMP_NUM_THREADS", "CLICOLOR")},
         budget_bytes=64 * 1024**3, free_reserve_bytes=32 * 1024**3))
    print("Prepared12 registered cases; no samples executed", flush=True)


def run(package):
    package = package.resolve()
    if (package / "run-ledger.json").exists():
        raise RuntimeError("New execution only; never overwrite or silently resume a matrix")
    launch_path = package / "launch-bindings.json"
    launch = read(launch_path)
    launch_sha256 = digest(launch_path)
    rows = read(package / "matrix.yaml")["cases"]
    manifest = read(package / "command-manifest.yaml")
    commands = manifest["commands"]
    validation_commands = manifest["logical_validation"]
    ids = [row["case_id"] for row in rows]
    if (len(rows) != 12 or ids != [c["case_id"] for c in commands]
            or ids != [c["case_id"] for c in validation_commands]):
        raise RuntimeError("Invalid registered matrix/command pairing")
    if os.environ.get("LD_PRELOAD"):
        raise RuntimeError("Unexpected preload in formal collection environment")
    for name, expected in launch["environment"].items():
        if os.environ.get(name) != expected:
            raise RuntimeError("Launch environment changed: " + name)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

    def check_bindings():
        if digest(launch_path) != launch_sha256:
            raise RuntimeError("Launch binding record changed")
        for path, sha in launch["bindings"].items():
            if digest(Path(path)) != sha:
                raise RuntimeError("Preregistered source/input/build binding changed: " + path)
        for oracles in launch["oracle_hashes"].values():
            for path, sha in oracles.items():
                if digest(Path(path)) != sha:
                    raise RuntimeError("Production Python anchor metadata changed: " + path)

    def persist(message=None):
        save(package / "run-ledger.json", rows)
        if message:
            with (package / "run-ledger.md").open("a") as out:
                out.write("\n" + message + "\n")

    def guard():
        return resource_problem(package, launch["budget_bytes"], launch["free_reserve_bytes"])

    check_bindings()
    problem = guard()
    if problem:
        raise RuntimeError(problem)
    save(package / "execution-start.json", dict(started_ns=time.time_ns(),
         launch_bindings_sha256=launch_sha256, python=sys.version, cpu_affinity=15,
         lock_contract="Caller holds one exclusive flock for whole collection+validation matrix"))
    persist("Fresh12-run collection stage starting; logical proof required before acceptance. One continuous resource lock.")
    raw_anchors = {v: read(package / ("raw-anchor-" + v + ".json")) for v in ("A", "B")}
    expected_manifests = {v: read(package / ("anchor-manifest-" + v + ".json")) for v in ("A", "B")}
    for row, command in zip(rows, commands):
        case = Path(row["case_dir"])
        if (case / "runlog").exists() or (case / "collection.log").exists():
            raise RuntimeError("Output collision: " + row["case_id"])
        check_bindings()
        row.update(status="running", started_ns=time.time_ns())
        persist(row["case_id"] + " starting registered complete collection")
        print(row["case_id"], "starting collection", flush=True)
        try:
            metrics = measured(command["argv"], ROOT, case, "collection", command["timeout"], resource_guard=guard)
            row["measurement"] = metrics
            case_inventory = inventory(case)
            raw = {name[len("runlog/protobuf/"):]: value for name, value in case_inventory.items()
                   if name.startswith("runlog/protobuf/")}
            actual = {name: {key: value[key] for key in ("bytes", "sha256")} for name, value in raw.items()}
            anchor = raw_anchors[row["variant"]]
            if set(actual) != set(anchor) or actual["schema.pb"] != anchor["schema.pb"]:
                raise RuntimeError("Raw stream file-set or schema mismatch")
            if digest(case / "canonical.rank0.txt") != CANONICAL:
                raise RuntimeError("Canonical mismatch")
            current_manifest = read(case / "runlog/protobuf/manifest.json")
            expected_manifest = expected_manifests[row["variant"]]
            if ({k: v for k, v in current_manifest.items() if k != "ranks"}
                    != {k: v for k, v in expected_manifest.items() if k != "ranks"}):
                raise RuntimeError("Manifest version/schema/layout mismatch")
            files = [f for rank in current_manifest["ranks"] for f in rank["files"]]
            expected_files = [f for rank in expected_manifest["ranks"] for f in rank["files"]]
            identity = lambda f: (f["path"], f["trace_kind"], f["record_count"])
            if (sorted(map(identity, files)) != sorted(map(identity, expected_files))
                    or len(files) != 736 or sum(f["record_count"] for f in files) != 265953028):
                raise RuntimeError("Logical stream identity/count mismatch")
            families = {}
            for file in files:
                if raw[file["path"]]["bytes"] != file["file_bytes"]:
                    raise RuntimeError("Manifest file size mismatch")
                family = families.setdefault(str(file["trace_kind"]),
                    dict(streams=0, records=0, bytes=0, allocated_bytes=0, payload_bytes=0))
                family["streams"] += 1
                family["records"] += file["record_count"]
                family["bytes"] += raw[file["path"]]["bytes"]
                family["allocated_bytes"] += raw[file["path"]]["allocated_bytes"]
                family["payload_bytes"] += file["payload_bytes"]
            row.update(cpu_s=round(metrics["user_s"] + metrics["system_s"], 2),
                       raw_bytes=sum(v["bytes"] for v in raw.values()),
                       raw_allocated_bytes=sum(v["allocated_bytes"] for v in raw.values()),
                       full_case_bytes=sum(v["bytes"] for v in case_inventory.values()),
                       full_case_allocated_bytes=sum(v["allocated_bytes"] for v in case_inventory.values()),
                       families=families, streams=736, records=265953028,
                       raw_matches_anchor=actual == anchor, evidence_matched=False,
                       metadata_bytes=sum(v["bytes"] for n, v in raw.items() if not n.endswith(".pbtrace")))
            destination = package / "inventories"
            destination.mkdir(exist_ok=True)
            save(destination / (row["case_id"] + ".json"), case_inventory)
            check_bindings()
            row.update(status="collected_pending_logical_validation", collection_ended_ns=time.time_ns())
            persist(f"{row['case_id']} collected; preliminary file-set/schema/count/canonical match; CPU{row['cpu_s']:.2f}s,raw{row['raw_bytes']}B. Logical validation pending.")
            print(row["case_id"], "collected", row["cpu_s"], "CPU s; logical validation pending", flush=True)
        except BaseException as error:
            row.update(status="failed", ended_ns=time.time_ns(), failure=str(error), retryability="Separate explicitly recorded retry/package only")
            persist(row["case_id"] + " failed; dependent execution stopped: " + str(error))
            raise
    persist("All12 fresh collection processes completed. Starting preregistered logical validation; no acceptance yet.")
    expected_views = read(package / "oracles-A/full-batch-views.json")
    for row, command in zip(rows, validation_commands):
        proof_dir = package / "logical-validation" / row["case_id"]
        proof_dir.mkdir(parents=True)
        row.update(status="validating_logical_evidence")
        persist(row["case_id"] + " logical validation starting")
        print(row["case_id"], "logical validation starting", flush=True)
        try:
            check_bindings()
            before = read(package / "inventories" / (row["case_id"] + ".json"))
            expected_raw = {name[len("runlog/protobuf/"):]: {k: data[k] for k in ("bytes", "sha256")}
                            for name, data in before.items() if name.startswith("runlog/protobuf/")}
            raw_path = Path(row["case_dir"]) / "runlog/protobuf"
            if content_inventory(raw_path) != expected_raw:
                raise RuntimeError("Collected raw changed before logical verification")
            if row["raw_matches_anchor"]:
                proof = dict(status="passed", mode="exact_raw_matches_full_python_anchor",
                    source_anchor="01" if row["variant"] == "A" else "08", streams=736,
                    records=265953028, view_bytes=11736029548, validation_command_status="skipped_cache_hit")
            else:
                view = Path(command["output"])
                if view.exists() or (proof_dir / "export.log").exists():
                    raise RuntimeError("Logical output collision")
                measurement = measured(command["argv"], ROOT, proof_dir, "export", command["timeout"], resource_guard=guard)
                views = verify_full_view(view, expected_views)
                save(proof_dir / "verified-views.json", views)
                shutil.copy2(view / "export-info.json", proof_dir / "export-info.json")
                if content_inventory(raw_path) != expected_raw:
                    raise RuntimeError("Raw changed during production CSV validation")
                check_bindings()
                proof = dict(status="passed", mode="fresh_full_production_csv", streams=736,
                    records=265953028, view_bytes=sum(r["bytes"] for r in views), measurement=measurement,
                    validation_command_status="passed", view_retention="Verified and saved; declared cleanup pending")
                save(proof_dir / "complete.json", proof)
                if view.is_symlink() or view.resolve().parent != (package / "temporary-views").resolve():
                    raise RuntimeError("Refuse removing a path outside declared temporary view root")
                shutil.rmtree(view)
                proof.update(view_retention="Removed after successful full verification", temporary_view_removed=True)
            save(proof_dir / "complete.json", proof)
            row.update(status="passed", evidence_matched=True, logical_proof=proof, ended_ns=time.time_ns())
            persist(row["case_id"] + " logical proof passed: " + proof["mode"])
            print(row["case_id"], "logical proof passed", proof["mode"], flush=True)
        except BaseException as error:
            row.update(status="failed", ended_ns=time.time_ns(), failure=str(error), retryability="Separate explicitly recorded retry/package only")
            persist(row["case_id"] + " logical verification failed; dependent validation stopped: " + str(error))
            raise
    check_bindings()
    acceptance = evaluate_pairs(rows)
    save(package / "acceptance.json", acceptance)
    save(package / "run-complete.json", dict(execution_status="complete", integrity_status="passed",
         performance_status=acceptance["status"], samples=12, formal_pairs=5, warmup_pairs=1,
         source_input_build_oracle_bindings_unchanged=True, ended_ns=time.time_ns()))
    persist("Finite fresh matrix+logical proofs complete; integrity passed; performance " + acceptance["status"] + ". No default change performed.")
    print("Finite fresh matrix complete; performance", acceptance["status"], flush=True)



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--control-source", type=Path)
    parser.add_argument("--control-build", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--new-anchor", type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        if any(getattr(args, name) is None for name in
               ("reference", "control_source", "control_build", "baseline", "new_anchor")):
            parser.error("prepare requires reference/control-source/control-build/baseline/new-anchor")
        prepare(args)
    else:
        run(args.package)


if __name__ == "__main__":
    main()
