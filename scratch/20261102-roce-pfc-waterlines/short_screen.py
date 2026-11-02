#!/usr/bin/env python3
"""Check the original 1 MiB demo on planned watermark/recovery profiles."""
import argparse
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


def main(ai_only=False):
    profiles = [
        ("late", "large", 5, 2), ("late", "xlarge", 5, 2),
        ("late", "large", 10, 5), ("late", "xlarge", 10, 5),
        ("high", "xlarge", 10, 2), ("high", "xlarge", 10, 5),
    ]
    profiles = [(ecn, pfc, cnp, timer, 40, 1) for ecn, pfc, cnp, timer in profiles]
    if ai_only:
        (ROOT / "ai-short-plan.md").write_text(
            "# 固定2 µs增速间隔的原1 MiB短流确认\n\n"
            "比较AI10（本轮长流最少PFC）、40和400Mbps，每档RngRun1/2/3，共9次。"
            "仅改变RateAi；固定ECN32/64KiB、PFC256/128KiB、CNP10µs、timer2µs和原alpha/PFC设置。"
            "使用原02-incast四个同步1MiB Write，每QP一条，不与16条流水Write长流混合归因。"
            "预测各档完整操作goodput≥90Gbps、4次操作和执行成功、完成字节匹配、8个本地QP释放、"
            "交换机零丢包；较低AI可能减少pause，但短流不一定经历足够多AI阶段。"
            "反证是吞吐不足、完整性失败或PFC不减；保留全部结果。"
            "证据为results/ai-short的console和summary，派生ai-short-runs.csv；不声称短流稳态Jain。\n\n"
            "checkpoint_policy: continue_full_matrix。生成和运行入口short_screen.py --ai-only；"
            "输入为登记长流配置及原demo workload，生成cases/ai-short-*和ai-short-manifest.json，"
            "仅覆盖本组同名输入/汇总，逐例日志各自保存；超时和启动异常留存后继续，错误退出非零。\n")
        profiles = [("late", "xlarge", 10, 2, ai, run)
                    for ai in (10, 40, 400) for run in (1, 2, 3)]
    matrix = sweep.engine.read_json(ROOT / "matrix.yaml", [])
    base = REPO / "scratch/20261029-roce-demos/02-incast"
    rows = []
    for ecn, pfc, cnp, timer, ai, run in profiles:
        reference = next(r for r in matrix if r["ecn_profile"] == ecn
                         and r["pfc_profile"] == pfc and r["run"] == 1)
        opts = sweep.overrides(*sweep.HIGH_ECN[ecn], *sweep.HIGH_PFC[pfc])
        opts.update(CnpIntervalNs=str(cnp * 1000), RateIncreaseTimerNs=str(timer * 1000),
                    RateAi=f"{ai}Mbps")
        config = dict(line.split() for line in (REPO / reference["case_dir"] / "roce.conf").read_text().splitlines()
                      if line and not line.startswith("#"))
        config.update(opts, StopTimeNs="10000000")
        case_id = f"ai-short-a{ai}-r{run}" if ai_only else f"short-{ecn}-{pfc}-c{cnp}-t{timer}"
        directory = ROOT / "cases" / case_id
        directory.mkdir(exist_ok=True)
        (directory / "roce.conf").write_text("".join(f"{k} {v}\n" for k, v in config.items()))
        (directory / "workload.txt").write_text((base / "workload.txt").read_text())
        (directory / "experiment-spec.md").write_text(
            f"# {case_id}\n\nFour simultaneous 1 MiB Writes, original five-endpoint demo. "
            f"ECN {ecn}, PFC {pfc}, CNP {cnp} us, recovery timer {timer} us, AI{ai}Mbps. "
            f"Other settings match the registered long-flow reference. RngSeed1/RngRun{run}. "
            "Measure complete-operation goodput and the original demo checks; "
            "do not claim steady Jain from this short run.\n" +
            ("\nSee [ai-short-plan.md](../../ai-short-plan.md) for prediction and controls.\n" if ai_only else ""))
        command = [str(sweep.engine.BINARY.relative_to(REPO)),
                   f"--case-path={directory.relative_to(REPO)}", "--RngSeed=1", f"--RngRun={run}"]
        rows.append(dict(case_id=case_id, overrides=opts, command=command, run=run))
    manifest = "ai-short-manifest.json" if ai_only else "short-screen-manifest.json"
    (ROOT / manifest).write_text(json.dumps(rows, indent=2) + "\n")
    output_dir = ROOT / "results" / ("ai-short" if ai_only else "short-screen")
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
        if ai_only:
            ports = summary["ports"]
            sources = [p for p in ports if p["index"] in (0, 2, 4, 6)]
            switches = demo.records(output, "SWITCH")
            try:
                if not (len(sources) == 4 and switches
                        and all("pfc_pause_episodes" in p and "pfc_paused_priority_ns" in p for p in sources)
                        and all("peak_ingress_queue_bytes" in s for s in switches)):
                    raise ValueError("missing PFC observer fields")
                summaries[-1].update(
                    pfc_observer_valid=True,
                    pfc_pause_episodes=sum(p["pfc_pause_episodes"] for p in sources),
                    source_paused_priority_ns=sum(p["pfc_paused_priority_ns"] for p in sources),
                    peak_ingress_queue_bytes=max(int(s["peak_ingress_queue_bytes"]) for s in switches))
            except (KeyError, ValueError, TypeError) as error:
                summaries[-1].update(pfc_observer_valid=False,
                                     observer_parse_error=f"{type(error).__name__}: {error}")
        (output_dir / "summary.json").write_text(json.dumps(summaries, indent=2) + "\n")
        print(row["case_id"], summary["prediction_matched"],
              summary["payload_goodput_gbps"], "PFC", summary["pfc_pauses"], flush=True)
    return int(any(row["returncode"] != 0 or row.get("observer_parse_error") for row in summaries))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ai-only", action="store_true", help="run the planned fixed-2us AI short-flow comparison")
    raise SystemExit(main(ai_only=parser.parse_args().ai_only))
