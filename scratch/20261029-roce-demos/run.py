#!/usr/bin/env python3
"""Run the four RoCE demos sequentially and summarize the simulator reports."""

import argparse
import datetime
import json
import pathlib
import subprocess
import time


CASES = ("01-line-rate", "02-incast", "03-mixed-bidirectional", "04-loss-recovery")
ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parents[1]


def records(output, kind):
    """Read the existing driver's key=value report, without parsing wire packets."""
    return [dict(item.split("=", 1) for item in line.split()[1:] if "=" in item)
            for line in output.splitlines() if line.startswith(kind + " ")]


def summarize(case, output, returncode):
    results = records(output, "RESULT")
    endpoints = records(output, "ENDPOINT")
    ports = records(output, "PORT")
    switches = records(output, "SWITCH")
    faults = records(output, "FAULT")
    successful = [r for r in results if r["status"] == "SUCCESS"]
    finished = len(successful) == len(results) and bool(results)
    active_ns = (max(int(r["finish_ns"]) for r in successful)
                 - min(int(r["submit_ns"]) for r in results)) if finished else None
    goodput = sum(int(r["completed_bytes"]) for r in successful) * 8 / active_ns if active_ns else None
    port_metrics = []
    for port in ports:
        span = int(port["last_tx_end_ns"]) - int(port["first_tx_ns"])
        port_metrics.append({**{key: int(value) for key, value in port.items()},
                             "active_span_ns": span,
                             "busy_ratio": int(port["wire_time_ns"]) / span if span > 0 else None,
                             "wire_gbps": int(port["wire_bytes"]) * 8 / span if span > 0 else None})
    by_port = {p["index"]: p for p in port_metrics}
    executions = sum(int(e["executions"]) for e in endpoints)
    released = sum(int(e["released"]) for e in endpoints)
    cnp = sum(int(e["cnp_rx"]) for e in endpoints)
    rate_updates = sum(int(e["rate_cuts"]) for e in endpoints)
    pauses = sum(int(p["pfc_pauses"]) for p in ports)
    marks = sum(int(s["ecn_marks"]) for s in switches)
    drops = sum(int(value) for s in switches for key, value in s.items() if key.startswith("drop_"))
    checks = {
        "process_success": returncode == 0,
        "all_operations_succeed": finished,
        "execution_total_matches_operations": executions == len(results) and bool(results),
        "completed_bytes_match": bool(results) and all(r["completed_bytes"] == r["payload_bytes"] for r in results),
        "owner_contexts_correct": bool(endpoints) and all(int(e["owner_errors"]) == 0 for e in endpoints),
    }
    if case == "01-line-rate":
        checks.update(operations_16=len(results) == 16, local_qps_32=released == 32,
                      output_busy_at_least_98_percent=(by_port.get(9, {}).get("busy_ratio") or 0) >= .98,
                      payload_95_to_100_gbps=goodput is not None and 95 <= goodput <= 100,
                      no_switch_drops=drops == 0)
    elif case == "02-incast":
        checks.update(operations_4=len(results) == 4, local_qps_8=released == 8,
                      ecn_feedback=marks > 0 and cnp > 0 and rate_updates > 0,
                      pfc_observed=pauses > 0,
                      output_busy_at_least_50_percent=(by_port.get(9, {}).get("busy_ratio") or 0) >= .5,
                      payload_within_output_capacity=goodput is not None and 0 < goodput <= 100)
    elif case == "03-mixed-bidirectional":
        checks.update(operations_40=len(results) == 40, local_qps_80=released == 80,
                      eight_of_each_operation=all(sum(r["operation"] == op for r in results) == 8
                                                  for op in ("WRITE", "SEND", "READ", "CAS", "FAA")))
    else:
        lost = next((r for r in results if r["endpoint"] == "0" and r["qpn"] == "3"), None)
        background = [r for r in results if r is not lost]
        checks.update(operations_4=len(results) == 4, local_qps_8=released == 8,
                      one_injected_loss=len(faults) == 1 and int(faults[0]["hits"]) == 1,
                      source0_replayed_frames=by_port.get(0, {}).get("frames", 0) > 256,
                      background_finishes_before_recovery=(lost is not None and len(background) == 3
                          and finished and all(int(r["finish_ns"]) < int(lost["finish_ns"])
                                               for r in background)))
    return dict(case=case, returncode=returncode, prediction_matched=all(checks.values()),
                checks=checks, successful_operations=len(successful), planned_operations=len(results),
                executions=executions, released_local_qps=released, active_ns=active_ns,
                payload_goodput_gbps=goodput, ecn_marks=marks, cnp_received=cnp,
                below_line_rate_updates=rate_updates, pfc_pauses=pauses, switch_drops=drops,
                ports=port_metrics, operations=results, faults=faults,
                metric_source="log-derived from RESULT/PORT/ENDPOINT/SWITCH/FAULT")


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--case", choices=("all", *CASES), default="all")
    parser.add_argument("--binary", type=pathlib.Path,
                        default=REPO / "build/scratch/ns3.44-roce-quick-example-default")
    parser.add_argument("--output-dir", type=pathlib.Path, default=ROOT / "results")
    parser.add_argument("--timeout-seconds", type=float, default=120)
    args = parser.parse_args()
    if args.timeout_seconds <= 0:
        parser.error("--timeout-seconds must be positive")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    summaries = []
    for case in CASES if args.case == "all" else (args.case,):
        command = [str(args.binary.resolve()), f"--case-path={ROOT / case}"]
        start = time.monotonic()
        try:
            run = subprocess.run(command, cwd=REPO, capture_output=True, text=True,
                                 timeout=args.timeout_seconds)
            output, returncode = run.stdout + run.stderr, run.returncode
        except subprocess.TimeoutExpired as error:
            # TimeoutExpired may carry bytes even when text=True. Preserve both streams.
            stdout = error.stdout or b""
            stderr = error.stderr or b""
            stdout = stdout.decode(errors="replace") if isinstance(stdout, bytes) else stdout
            stderr = stderr.decode(errors="replace") if isinstance(stderr, bytes) else stderr
            output, returncode = stdout + stderr + "\n" + str(error) + "\n", -1
        except OSError as error:
            output, returncode = str(error), -1
        (args.output_dir / f"{case}.log").write_text(output)
        try:
            summary = summarize(case, output, returncode)
        except (KeyError, ValueError) as error:
            # A timeout can truncate a report line. Keep its raw log and fail this case.
            summary = summarize(case, "", returncode)
            summary["parse_error"] = f"{type(error).__name__}: {error}"
        summary.update(command=command, elapsed_seconds=round(time.monotonic() - start, 3),
                       finished_at=datetime.datetime.now().astimezone().isoformat(timespec="seconds"))
        summaries.append(summary)
        (args.output_dir / "summary.json").write_text(json.dumps(summaries, indent=2) + "\n")
        status = "MATCH" if summary["prediction_matched"] else "MISMATCH"
        print(f"{case}: {status}; success={summary['successful_operations']}/{summary['planned_operations']}; "
              f"payload_goodput_gbps={summary['payload_goodput_gbps']}", flush=True)
        if "parse_error" in summary:
            print(f"  report parse error: {summary['parse_error']}", flush=True)
        for check, passed in summary["checks"].items():
            if not passed:
                print(f"  unmet: {check}", flush=True)
    return 0 if all(s["prediction_matched"] for s in summaries) else 1


if __name__ == "__main__":
    raise SystemExit(main())
