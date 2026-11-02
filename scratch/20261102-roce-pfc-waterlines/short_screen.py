#!/usr/bin/env python3
"""Check the original 1 MiB demo on six predeclared watermark/recovery profiles."""
import importlib.util
import json
import pathlib
import subprocess
import time

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parents[1]
spec = importlib.util.spec_from_file_location("waterline", ROOT / "sweep.py")
sweep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sweep)


def main():
    profiles = [
        ("late", "large", 5, 2), ("late", "xlarge", 5, 2),
        ("late", "large", 10, 5), ("late", "xlarge", 10, 5),
        ("high", "xlarge", 10, 2), ("high", "xlarge", 10, 5),
    ]
    matrix = sweep.engine.read_json(ROOT / "matrix.yaml", [])
    base = REPO / "scratch/20261029-roce-demos/02-incast"
    rows = []
    for ecn, pfc, cnp, timer in profiles:
        reference = next(r for r in matrix if r["ecn_profile"] == ecn
                         and r["pfc_profile"] == pfc and r["run"] == 1)
        opts = sweep.overrides(*sweep.HIGH_ECN[ecn], *sweep.HIGH_PFC[pfc])
        opts.update(CnpIntervalNs=str(cnp * 1000), RateIncreaseTimerNs=str(timer * 1000),
                    RateAi="40Mbps")
        config = dict(line.split() for line in (REPO / reference["case_dir"] / "roce.conf").read_text().splitlines()
                      if line and not line.startswith("#"))
        config.update(opts, StopTimeNs="10000000")
        case_id = f"short-{ecn}-{pfc}-c{cnp}-t{timer}"
        directory = ROOT / "cases" / case_id
        directory.mkdir(exist_ok=True)
        (directory / "roce.conf").write_text("".join(f"{k} {v}\n" for k, v in config.items()))
        (directory / "workload.txt").write_text((base / "workload.txt").read_text())
        (directory / "experiment-spec.md").write_text(
            f"# {case_id}\n\nFour simultaneous 1 MiB Writes, original five-endpoint demo. "
            f"ECN {ecn}, PFC {pfc}, CNP {cnp} us, recovery timer {timer} us, AI40Mbps. "
            "Other settings match the registered long-flow reference. RngSeed1/RngRun1. "
            "Measure complete-operation goodput and the original demo checks; "
            "do not claim steady Jain from this short run.\n")
        command = [str(sweep.engine.BINARY.relative_to(REPO)),
                   f"--case-path={directory.relative_to(REPO)}", "--RngSeed=1", "--RngRun=1"]
        rows.append(dict(case_id=case_id, overrides=opts, command=command))
    (ROOT / "short-screen-manifest.json").write_text(json.dumps(rows, indent=2) + "\n")
    output_dir = ROOT / "results/short-screen"
    output_dir.mkdir(parents=True, exist_ok=True)
    summaries = []
    for row in rows:
        start = time.monotonic()
        execution_status = "completed"
        try:
            result = subprocess.run(row["command"], cwd=REPO, capture_output=True, text=True, timeout=120)
            output, code = result.stdout + result.stderr, result.returncode
        except subprocess.TimeoutExpired as error:
            # Reuse the existing sweep engine's partial-output handling.
            output = "".join(s.decode(errors="replace") if isinstance(s, bytes) else (s or "")
                             for s in (error.stdout, error.stderr)) + "\nTIMEOUT\n"
            code, execution_status = -1, "timeout"
        except OSError as error:
            output, code, execution_status = str(error) + "\n", -1, "launch_error"
        (output_dir / f"{row['case_id']}.log").write_text(output)
        demo = sweep.engine.load_demo()
        try:
            summary = demo.summarize("02-incast", output, code)
        except (KeyError, ValueError) as error:
            summary = demo.summarize("02-incast", "", code)
            summary["parse_error"] = f"{type(error).__name__}: {error}"
        summaries.append({**row, **summary, "execution_status": execution_status,
                          "elapsed_seconds": round(time.monotonic() - start, 3)})
        (output_dir / "summary.json").write_text(json.dumps(summaries, indent=2) + "\n")
        print(row["case_id"], summary["prediction_matched"],
              summary["payload_goodput_gbps"], "PFC", summary["pfc_pauses"], flush=True)
    return int(any(row["returncode"] != 0 for row in summaries))


if __name__ == "__main__":
    raise SystemExit(main())
