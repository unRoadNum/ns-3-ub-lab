"""Run both frozen TEN versions serially against the unchanged 32-rank inputs."""

import csv
import hashlib
import itertools
import json
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parent
PACKAGE = ROOT.parent
REPO = PACKAGE.parents[1]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def ub_facts(case_id, case_dir):
    record_path = PACKAGE / "execution-records" / f"{case_id}.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    task_path = case_dir / "output/task_statistics.csv"
    facts = {"status": record["status"], "time_us": None, "start_us": None,
             "record_sha256": digest(record_path), "task_sha256": None}
    if record["status"] != "completed" or not task_path.is_file():
        return facts
    with task_path.open(encoding="utf-8-sig", newline="") as stream:
        tasks = list(csv.DictReader(stream))
    expected = record["artifacts"]["expected_task_row_count"]
    if len(tasks) != expected or any(not t["taskCompletesTime(us)"] for t in tasks):
        facts["status"] = "incomplete"
        return facts
    facts.update(time_us=max(float(t["taskCompletesTime(us)"]) for t in tasks),
                 start_us=min(float(t["taskStartTime(us)"]) for t in tasks),
                 task_sha256=digest(task_path))
    return facts


def sign(value):
    return (value > 0) - (value < 0)


def main():
    rows = yaml.safe_load((PACKAGE / "matrix.yaml").read_text(encoding="utf-8"))["cases"]
    assert len(rows) == len({r["case_id"] for r in rows}) == 100
    sources = {v: ROOT / "sources" / f"ten_{v}.py" for v in ("before", "after")}
    for version in sources:
        if (ROOT / version).exists():
            raise FileExistsError(f"refusing to overwrite {ROOT / version}")
    manifest = {
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version, "simulation_invoked": False,
        "matrix_sha256": digest(PACKAGE / "matrix.yaml"),
        "source_sha256": {v: digest(p) for v, p in sources.items()},
        "time_steps_ns": [1, 10], "case_count": 100,
        "ub_metric": "max(taskCompletesTime(us)); original execution records gate completeness",
        "inputs": {}, "ub": {}, "reference_ten": {},
    }
    for row in rows:
        case_id = row["case_id"]
        case_dir = REPO / row["case_dir"]
        manifest["inputs"][case_id] = {
            name: digest(case_dir / name) for name in (
                "experiment-spec.md", "node.csv", "topology.csv", "routing_table.csv",
                "network_attribute.txt", "traffic.csv",
            )
        }
        manifest["ub"][case_id] = ub_facts(case_id, case_dir)
        manifest["reference_ten"][case_id] = {}
        for step in (1, 10):
            reference_path = PACKAGE / "ten-mtu-packed-stream-valid" / f"{step}ns" / case_id / "ten_summary.json"
            reference = json.loads(reference_path.read_text(encoding="utf-8"))
            manifest["reference_ten"][case_id][str(step)] = {
                "sha256": digest(reference_path),
                "endpoint_selection_seed": reference["routing"]["endpoint_selection_seed"],
                "endpoint_injection_seed": reference["model_parameters"]["endpoint_injection_seed"],
                "time_ns": reference["timing"]["total_time_ns"],
            }
    write_json(ROOT / "manifest.json", manifest)
    runs = []
    for version, source in sources.items():
        for step in (1, 10):
            for index, row in enumerate(rows, 1):
                case_id = row["case_id"]
                output = ROOT / version / f"{step}ns" / case_id
                output.mkdir(parents=True)
                reference = manifest["reference_ten"][case_id][str(step)]
                command = [sys.executable, str(source), "--case-dir", str(REPO / row["case_dir"]),
                           "--algo", row["algorithm"], "--ranks", "32",
                           "--bytes-per-rank", str(row["payload_bytes"]),
                           "--rank-mapping", "linear", "--time-step-ns", str(step),
                           "--mtu-bytes", "4096", "--endpoint-selection-seed", str(reference["endpoint_selection_seed"]),
                           "--endpoint-injection-seed", str(reference["endpoint_injection_seed"]), "--output-dir", str(output)]
                started = time.perf_counter()
                with (output / "stdout.log").open("w", encoding="utf-8") as stdout, \
                     (output / "stderr.log").open("w", encoding="utf-8") as stderr:
                    try:
                        process = subprocess.run(command, cwd=REPO, stdout=stdout, stderr=stderr, timeout=180)
                        code = process.returncode
                    except subprocess.TimeoutExpired:
                        code = "timeout"
                run = {"version": version, "time_step_ns": step, "case_id": case_id,
                       "command": command, "return_code": code,
                       "elapsed_seconds": time.perf_counter() - started}
                write_json(output / "execution.json", run)
                runs.append(run)
                if index % 10 == 0 or code != 0:
                    print(f"{version} {step}ns {index}/100 {case_id}: {code}", flush=True)
    comparisons = []
    for step in (1, 10):
        for row in rows:
            case_id = row["case_id"]
            ub = manifest["ub"][case_id]
            result = {"case_id": case_id, "block_id": row["block_id"], "time_step_ns": step,
                      "ub_status": ub["status"], "ub_time_us": ub["time_us"]}
            reference = manifest["reference_ten"][case_id][str(step)]
            result.update(reference_ns=reference["time_ns"],
                          endpoint_selection_seed=reference["endpoint_selection_seed"],
                          endpoint_injection_seed=reference["endpoint_injection_seed"])
            for version in sources:
                summary_path = ROOT / version / f"{step}ns" / case_id / "ten_summary.json"
                summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
                result[f"{version}_status"] = summary.get("status", "missing")
                value = summary.get("timing", {}).get("total_time_ns")
                result[f"{version}_ns"] = value
                comparable = value is not None and ub["time_us"] is not None and summary.get("status") == "completed"
                ratio = value / (ub["time_us"] * 1000) if comparable else None
                result[f"{version}_ratio_percent"] = ratio * 100 if comparable else None
                result[f"{version}_error_percent"] = abs(1 - ratio) * 100 if comparable else None
                result[f"{version}_over_ub"] = ratio > 1 if comparable else None
            valid = all(result[f"{v}_error_percent"] is not None for v in sources)
            result["error_improved"] = result["after_error_percent"] < result["before_error_percent"] if valid else None
            comparisons.append(result)
    write_csv(ROOT / "comparison.csv", comparisons)
    paired = [r for r in comparisons if r["error_improved"] is not None]
    overestimates = [r for r in paired if r["after_over_ub"]]
    if overestimates:
        write_csv(ROOT / "overestimates.csv", overestimates)
    else:
        (ROOT / "overestimates.csv").write_text("case_id,time_step_ns,after_ns,ub_time_us\n", encoding="utf-8")
    blocks = []
    for step in (1, 10):
        for block in dict.fromkeys(r["block_id"] for r in rows):
            group = [r for r in comparisons if r["time_step_ns"] == step and r["block_id"] == block]
            valid = [r for r in group if r["error_improved"] is not None]
            pairs = list(itertools.combinations(valid, 2))
            entry = {"block_id": block, "time_step_ns": step, "completed_candidates": len(valid),
                     "comparable_pairs": len(pairs)}
            for version in sources:
                entry[f"{version}_matched_pairs"] = sum(
                    sign(a[f"{version}_ns"] - b[f"{version}_ns"]) == sign(a["ub_time_us"] - b["ub_time_us"])
                    for a, b in pairs)
            blocks.append(entry)
    write_csv(ROOT / "ranking_comparison.csv", blocks)
    aggregates = []
    for step in (1, 10):
        valid = [r for r in paired if r["time_step_ns"] == step]
        entry = {"time_step_ns": step, "comparable_cases": len(valid),
                 "improved_cases": sum(r["error_improved"] for r in valid)}
        for version in sources:
            entry[version] = {
                "below_90_count": sum(r[f"{version}_ratio_percent"] < 90 for r in valid),
                "over_ub_count": sum(r[f"{version}_over_ub"] for r in valid),
                "mean_absolute_error_percent": statistics.mean(r[f"{version}_error_percent"] for r in valid) if valid else None,
                "max_ratio_percent": max((r[f"{version}_ratio_percent"] for r in valid), default=None),
                "matched_pairs": sum(b[f"{version}_matched_pairs"] for b in blocks if b["time_step_ns"] == step),
                "comparable_pairs": sum(b["comparable_pairs"] for b in blocks if b["time_step_ns"] == step),
            }
        aggregates.append(entry)
    unchanged = all(digest(REPO / row["case_dir"] / name) == hash_value
                    for row in rows for name, hash_value in manifest["inputs"][row["case_id"]].items())
    summary = {"aggregates": aggregates, "invocations": len(runs),
               "run_failures": [r for r in runs if r["return_code"] != 0], "inputs_unchanged": unchanged,
               "baseline_matches_reference": all(r["before_ns"] == r["reference_ns"] for r in comparisons),
               "zero_overestimate_gate_passed": len(paired) == 196 and not overestimates
                   and all(r["return_code"] == 0 for r in runs)}
    write_json(ROOT / "summary.json", summary)
    manifest["finished_utc"] = datetime.now(timezone.utc).isoformat()
    write_json(ROOT / "manifest.json", manifest)
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
