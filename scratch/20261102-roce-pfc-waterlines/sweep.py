#!/usr/bin/env python3
"""Run the fixed-workload ECN/PFC watermark matrix in parallel."""
import argparse
import concurrent.futures
import importlib.util
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent
REPO = ROOT.parents[1]
SOURCE = REPO / "scratch/20261030-roce-dcqcn-sweep/sweep.py"
spec = importlib.util.spec_from_file_location("length_engine", SOURCE)
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)
engine.ROOT = ROOT
engine.RESULTS = ROOT / "results"

ECN = {
    "early": (8192, 16384),
    "baseline": (16384, 32768),
    "late": (32768, 65536),
}
PFC = {
    "tight": (16384, 8192),
    "matched": (32768, 16384),
    "roomy": (65536, 32768),
}
HIGH_ECN = {"baseline": (16384, 32768), "late": (32768, 65536), "high": (65536, 131072)}
HIGH_PFC = {
    "large": (131072, 65536),
    "xlarge": (262144, 131072),
    "xxlarge": (524288, 262144),
    "reserve": (786432, 393216),
}


def update_ledger(matrix):
    summaries = engine.read_json(ROOT / "results/summary.json", [])
    done = {r["case_id"]: r for r in summaries}
    lines = ["# Run ledger", "", f"Repository: `{REPO}`; branch `feat/rocev2`.",
             "Runtime: built default RoCE quick runner; each simulation uses SERIAL.",
             "Independent simulations run in up to 8 processes, each writing its own directory; the parent writes aggregate files.",
             "Checkpoint policy: continue_full_matrix; failures and performance mismatches remain visible.",
             "Commands: `command-manifest.yaml`; per-run start/end times, inputs and checks: `results/<case-id>/summary.json`.",
             "", "| Case | Status | Exit | Seconds | Goal | Log/CSV/JSON present |",
             "| --- | --- | ---: | ---: | --- | --- |"]
    for row in matrix:
        result = done.get(row["case_id"], {})
        directory = ROOT / "results" / row["case_id"]
        present = sum((directory / name).is_file() for name in ("console.log", "flow.csv", "summary.json"))
        goal = str(result["tuning_goal_matched"]) if "tuning_goal_matched" in result else "pending"
        lines.append(f"| {row['case_id']} | {result.get('status', 'pending')} | "
                     f"{result.get('returncode', '')} | {result.get('elapsed_seconds', '')} | {goal} | {present}/3 |")
    (ROOT / "run-ledger.md").write_text("\n".join(lines) + "\n")


engine.update_ledger = update_ledger


def overrides(kmin, kmax, xoff, xon, enabled=True):
    return {
        "KminBytes": str(kmin),
        "KmaxBytes": str(kmax),
        "PfcXoffBytes": str(xoff),
        "PfcXonBytes": str(xon),
        "PfcEnabled": "1" if enabled else "0",
        "CnpIntervalNs": "10000",
        "RateIncreaseTimerNs": "2000",
        "RateAi": "400Mbps",
        "AlphaGain": "0.0625",
        "AlphaUpdateIntervalNs": "5000",
    }


def matrix_rows():
    rows = []
    for prefix, ecn, pfc in (("waterline", ECN, PFC),
                             ("highwaterline", HIGH_ECN, HIGH_PFC)):
        for ecn_name, (kmin, kmax) in ecn.items():
            for pfc_name, (xoff, xon) in pfc.items():
                for run in (1, 2, 3):
                    rows.append((
                        f"{prefix}-{ecn_name}-{pfc_name}-r{run}",
                        "ECN/PFC watermark relationship",
                        overrides(kmin, kmax, xoff, xon),
                        ecn_name,
                        pfc_name,
                        run,
                    ))
    for run in (1, 2, 3):
        rows.append((
            f"waterline-baseline-pfc-off-r{run}",
            "PFC-off diagnostic",
            overrides(16384, 32768, 65536, 32768, enabled=False),
            "baseline",
            "off",
            run,
        ))
    return rows


def recovery_rows():
    rows = []
    for run in (1, 2, 3):
        rows.append((f"recovery-control-r{run}", "observer-only control replay",
                     overrides(65536, 131072, 262144, 131072), "high", "xlarge", run))
    for cnp_us in (2, 5, 10):
        for timer_us in (2, 5):
            for ai_mbps in (40, 100):
                for run in (1, 2, 3):
                    opts = overrides(65536, 131072, 262144, 131072)
                    opts.update(CnpIntervalNs=str(cnp_us * 1000),
                                RateIncreaseTimerNs=str(timer_us * 1000),
                                RateAi=f"{ai_mbps}Mbps")
                    rows.append((f"recovery-c{cnp_us}-t{timer_us}-a{ai_mbps}-r{run}",
                                 "CNP/recovery timer/AI interaction", opts, "high", "xlarge", run))
    return rows


def refinement_rows():
    rows = []
    for ecn_name, pfc_name in (("late", "large"), ("late", "xlarge"), ("high", "large")):
        for cnp_us, timer_us in ((5, 2), (10, 5)):
            for run in (1, 2, 3):
                opts = overrides(*HIGH_ECN[ecn_name], *HIGH_PFC[pfc_name])
                opts.update(CnpIntervalNs=str(cnp_us * 1000),
                            RateIncreaseTimerNs=str(timer_us * 1000), RateAi="40Mbps")
                rows.append((f"refine-{ecn_name}-{pfc_name}-c{cnp_us}-t{timer_us}-r{run}",
                             "ECN/PFC and feedback interval interaction", opts, ecn_name, pfc_name, run))
    return rows


def prepare(recovery=False, refine=False):
    matrix = engine.read_json(ROOT / "matrix.yaml", [])
    known = {row["case_id"] for row in matrix}
    planned = refinement_rows() if refine else recovery_rows() if recovery else matrix_rows()
    for case_id, changed, opts, ecn_name, pfc_name, run in planned:
        if case_id in known:
            continue
        engine.register(
            "refine" if refine else "recovery" if recovery else "waterline",
            [(case_id, changed, opts)],
            size_mib=128,
            chunks=16,
            start_gap_ns=2000000,
            rng_run=run,
        )
        matrix = engine.read_json(ROOT / "matrix.yaml", [])
        row = matrix[-1]
        row.update(
            ecn_profile=ecn_name,
            pfc_profile=pfc_name,
            pfc_enabled=opts["PfcEnabled"] == "1",
            kmin_bytes=int(opts["KminBytes"]),
            kmax_bytes=int(opts["KmaxBytes"]),
            xoff_bytes=int(opts["PfcXoffBytes"]),
            xon_bytes=int(opts["PfcXonBytes"]),
            dcqcn_profile=f"C{int(opts['CnpIntervalNs']) // 1000}/T{int(opts['RateIncreaseTimerNs']) // 1000}/AI{opts['RateAi']}",
            requires_pfc_observer=recovery or refine,
            parallel_group="independent-processes",
        )
        (ROOT / "matrix.yaml").write_text(json.dumps(matrix, indent=2) + "\n")
        known.add(case_id)
    matrix = engine.read_json(ROOT / "matrix.yaml", [])
    if refine:
        (ROOT / "refinement-plan.md").write_text(refinement_plan_text())
    elif recovery:
        (ROOT / "recovery-plan.md").write_text(recovery_plan_text())
    else:
        (ROOT / "experiment-plan.md").write_text(plan_text())
    (ROOT / "command-manifest.yaml").write_text(json.dumps([
        {"case_id": r["case_id"], "command": r["command"], "timeout_seconds": 120}
        for r in matrix
    ], indent=2) + "\n")
    engine.update_ledger(matrix)
    print(f"registered {len(matrix)} cases")


def recovery_plan_text():
    return """# 大水线下的反馈与增速联合扫描

目标：在 ECN 64/128 KiB、固定 PFC 256/128 KiB 下，减少 PFC 使用，同时保持四流近线速和稳定公平性。
对照是高水线矩阵同水线的 CNP10us/timer2us/AI400Mbps；处理是 CNP={2,5,10}us × timer={2,5}us × AI={40,100}Mbps，12 个组合各 RngRun1/2/3。
固定四源到单目标、单交换机、每流128MiB、16个流水Write、2ms错峰、PMTU4096、100Gbps、AlphaGain1/16、alpha更新5us、Pmax1、quanta4096和refresh10us。使用同一 SERIAL quick runner；每次运行是重复单位，100us箱不是独立重复。
预测：较小AI和较密CNP在大水线下可减少PFC；吞吐≥90Gbps、稳定Jain≥0.98、100us分箱Jain p10≥0.95是原调优目标。若减pause以吞吐、公平性或完整性为代价，则不选为最终demo。不对三项同时变化作单变量解释。
证据：每例console.log、flow.csv、summary.json；记录完成/字节/释放/丢包、稳定吞吐、Jain、分箱p10、非零PFC更新、独立暂停区间、按优先级累计暂停ns、入口单队列峰值和首次反馈时序。新观测复用已有trace，只读更新指标。
checkpoint_policy: continue_full_matrix。全部预定组合运行并保留失败和不匹配；进程输出目录独立，主线程写汇总。算法和默认值均沿用。历史低/高水线结果继续单独分组，不与本轮混合计算均值。
"""


def refinement_plan_text():
    return """# 大水线与低PFC恢复配置的交互确认

承接高水线和反馈/恢复联合扫描。比较 ECN32/64KiB+PFC128/64KiB、ECN32/64KiB+PFC256/128KiB、ECN64/128KiB+PFC128/64KiB；每组搭配 CNP5us/timer2us/AI40Mbps 与 CNP10us/timer5us/AI40Mbps，各3个RngRun。对照是 recovery 组 ECN64/128KiB+PFC256/128KiB 的相同恢复配置。
目标是确认比原8/16KiB更大的ECN门限下，是否能同时取得≥97Gbps稳定payload、Jain≥0.98、100us分箱p10≥0.95、全部无损完成，以及较少PFC。它是水线/恢复交互研究；不把多个参数同改解释成单变量作用。
固定拓扑、每流128MiB/16流水Write、2ms错峰、100Gbps、PMTU4096、AlphaGain1/16、alpha5us、quanta4096、refresh10us和相同SERIAL observer。保留每例日志/CSV/JSON和所有负结果；观察独立pause区间、累计时间与入口峰值，不能只比较refresh次数。
checkpoint_policy: continue_full_matrix。只执行已登记的18次运行，输出目录互不重叠。新矩阵在执行前登记；不改写既有预测。
"""


def prepare_lengths():
    selection = engine.read_json(ROOT / "selection.json", {})
    opts = selection["overrides"]
    (ROOT / "length-plan.md").write_text("""# 最终配置的同步流长确认

固定最终 ECN32/64KiB、PFC256/128KiB、CNP10us/timer5us/AI40Mbps，以及原alpha和PFC刷新设置。
四源同步、每QP16个流水Write；仅改变每流总长8/32/64/128MiB，每档RngRun1/2/3。原128MiB、2ms错峰确认独立保留，不把启动方式差异归因为流长效应。
预测：四个长度档均无损完成，稳定窗口吞吐≥90Gbps、Jain≥0.98、100us分箱p10≥0.95；记录PFC实际区间、非零更新和入口峰值。零PFC允许，目标是少暂停且性能合格。1MiB原demo只另报操作goodput，不从其短窗口声称稳态。
checkpoint_policy: continue_full_matrix。保持完整12次结果和负结果。每例console.log/flow.csv/summary.json，沿用目的设备首次唯一Write payload观测和共同活跃中段60%、100us对齐指标。
""")
    matrix = engine.read_json(ROOT / "matrix.yaml", [])
    known = {r["case_id"] for r in matrix}
    for size in (8, 32, 64, 128):
        for run in (1, 2, 3):
            case_id = f"length-{size}m-sync-r{run}"
            if case_id in known:
                continue
            engine.register("length", [(case_id, "flow length", opts)],
                            size_mib=size, chunks=16, start_gap_ns=0, rng_run=run)
            matrix = engine.read_json(ROOT / "matrix.yaml", [])
            matrix[-1].update(ecn_profile=selection["ecn_profile"],
                              pfc_profile=selection["pfc_profile"], pfc_enabled=True,
                              kmin_bytes=int(opts["KminBytes"]), kmax_bytes=int(opts["KmaxBytes"]),
                              xoff_bytes=int(opts["PfcXoffBytes"]), xon_bytes=int(opts["PfcXonBytes"]),
                              dcqcn_profile=selection["dcqcn_profile"], requires_pfc_observer=True,
                              parallel_group="independent-processes")
            (ROOT / "matrix.yaml").write_text(json.dumps(matrix, indent=2) + "\n")
    engine.update_ledger(matrix)


def prepare_ai_only():
    """Keep the left-panel controls fixed and change only RateAi."""
    plan = """# 固定2 µs增速间隔的RateAi单因素实验

问题：在原selected-flow-throughput左图条件下，仅降低RateAi，能否减少PFC而维持吞吐和公平性？
对照为AI400Mbps；处理为AI10/20/40/100/200Mbps；每档RngSeed1、RngRun1/2/3，共18次。对照重新运行以获得相同的pause区间/时间观测，历史对照不与新结果混合平均。
固定ECN32/64KiB、PFC256/128KiB、CNP10µs、RateIncreaseTimer2µs、AlphaGain1/16、alpha更新5µs、HyperAiRate100Mbps、FastRecoveryLimit5、ByteCounterThreshold10MiB、InitialRate0bps（线路速率启动）。固定100Gbps四源到单接收者、单交换机、PMTU4096、每流128MiB、16个流水Write、2ms错峰、PFC quanta4096和refresh10µs、SERIAL runner及相同观测。
预测：降低AI可降低恢复过冲，减少PFC非零更新和实际累计暂停；但过低AI可能降低吞吐或恶化公平性。原性能目标为稳定payload≥90Gbps、窗口Jain≥0.98、100µs分箱Jain p10≥0.95；选择时优先保持≥97Gbps且PFC少。反证是PFC不降，或以性能、完成数、字节完整性、丢包为代价。
证据：每例console.log、flow.csv、summary.json；完整操作goodput、共同活跃中段60%（向内100µs对齐）的聚合吞吐/每流吞吐/Jain/p10；非零PFC更新（含refresh）、源端口优先级独立pause区间与累计时间、入口单队列峰值。每次仿真是重复单位；100µs箱不是独立重复。
checkpoint_policy: continue_full_matrix。18次均执行并保留负结果；最多8个独立进程，各写独立目录，主线程汇总。逐例comparison_status沿用原性能目标；针对“减少PFC且近线速”的判断另在分析表中报告。
候选若拟用于最终demo，另登记原1MiB同步四Write的三次确认；只报告完整操作goodput及完整性，不从短窗口声称稳态。
生成入口：sweep.py prepare-ai-only；输入为原demo配置和上述显式覆盖；输出为本包cases、追加matrix、command-manifest和run-ledger。已有case跳过，结果和历史预测均不改写；错误抛出，不执行仿真。运行入口：sweep.py run --jobs=8。
"""
    (ROOT / "ai-only-plan.md").write_text(plan)
    matrix = engine.read_json(ROOT / "matrix.yaml", [])
    known = {row["case_id"] for row in matrix}
    for ai in (10, 20, 40, 100, 200, 400):
        for run in (1, 2, 3):
            case_id = f"ai-only-a{ai}-r{run}"
            if case_id in known:
                continue
            opts = overrides(32768, 65536, 262144, 131072)
            opts["RateAi"] = f"{ai}Mbps"
            engine.register("ai-only", [(case_id, "RateAi", opts)],
                            size_mib=128, chunks=16, start_gap_ns=2000000, rng_run=run)
            matrix = engine.read_json(ROOT / "matrix.yaml", [])
            row = matrix[-1]
            row.update(
                role="control" if ai == 400 else "treatment",
                ecn_profile="late", pfc_profile="xlarge", pfc_enabled=True,
                kmin_bytes=32768, kmax_bytes=65536, xoff_bytes=262144, xon_bytes=131072,
                dcqcn_profile=f"C10/T2/AI{ai}Mbps", requires_pfc_observer=True,
                parallel_group="independent-processes",
                fixed_controls="ECN32/64KiB; PFC256/128KiB; CNP10us; timer2us; "
                               "alpha1/16/5us; 4x100G->100G; PMTU4096; "
                               "128MiB/flow; 16 WRITEs; gap2ms; SERIAL; same observer",
                prediction="Lower AI reduces PFC updates and cumulative pause while keeping "
                           "steady >=90Gbps, Jain >=0.98 and bin Jain p10 >=0.95.",
                reason="Smaller additive recovery steps may reduce queue overshoot.",
                falsification_signal="No PFC reduction, impaired throughput/fairness, "
                                     "incomplete operations/bytes, or drops.",
            )
            (ROOT / "matrix.yaml").write_text(json.dumps(matrix, indent=2) + "\n")
            case_spec = REPO / row["case_dir"] / "experiment-spec.md"
            case_spec.write_text(case_spec.read_text() +
                                 "\n## Single-factor plan\n\nSee [ai-only-plan.md](../../ai-only-plan.md). "
                                 f"Role: {row['role']}. Control: AI400Mbps with matching RngRun. "
                                 f"{row['prediction']} {row['falsification_signal']}\n")
            known.add(case_id)
    (ROOT / "command-manifest.yaml").write_text(json.dumps([
        {"case_id": r["case_id"], "command": r["command"], "cwd": ".", "timeout_seconds": 120}
        for r in matrix
    ], indent=2) + "\n")
    engine.update_ledger(matrix)
    print(f"registered {len(matrix)} cases")


def plan_text():
    return """# ECN/PFC 高水线补充实验

固定四流单瓶颈长流工作负载：每流 128 MiB、16 个流水 WRITE、2 ms 错峰、100 Gbps 输入和出口，DCQCN 固定为 CNP 10 us、增速 timer 2 us、RateAi 400 Mbps、AlphaGain 1/16、alpha 更新 5 us。每个 ECN/PFC 组合使用 RngRun 1/2/3。

ECN 档位为 baseline 16/32 KiB、late 32/64 KiB、high 64/128 KiB；PFC 档位为 large 128/64 KiB、xlarge 256/128 KiB、xxlarge 512/256 KiB、reserve 768/384 KiB。最高 XOFF 低于每 ingress queue 的 1 MiB reserve，并保留约 256 KiB 余量。ECN 观察出口 VOQ+egress，PFC 观察每个输入 ingress 总量，因此水线数值只作为相对实验因素，不能直接视作同一队列。

每例保存 `flow.csv`、quick runner 输出、事件时间线和汇总 JSON。主要响应为 100 us 稳定窗口聚合吞吐、四流 Jain、100 us 分箱 Jain p10、PFC/CNP/ECN 计数、丢包和首次事件顺序。历史低水线扫描及其结果保持不变。

追加的单因素RateAi实验独立登记于[ai-only-plan.md](ai-only-plan.md)，原1MiB确认见[ai-short-plan.md](ai-short-plan.md)。两组均为continue_full_matrix；主矩阵包含18次新长流，九次短流使用独立manifest和汇总，不混入长流分组。
"""


def parse_timeline(text):
    match = re.search(r"^TIMELINE (.+)$", text, re.MULTILINE)
    if not match:
        return {"timeline_valid": False}
    result = {"timeline_valid": True}
    try:
        for item in match.group(1).split():
            key, value = item.split("=", 1)
            result[key] = int(value)
    except ValueError as error:
        return {"timeline_valid": False, "timeline_parse_error": str(error)}
    required = {"first_mark_ns", "first_cnp_tx_ns", "first_cnp_rx_ns",
                "first_rate_cut_ns", "first_pfc_assert_ns", "first_pfc_resume_ns"}
    if not required.issubset(result):
        return {"timeline_valid": False, "timeline_parse_error": "missing first-event fields"}
    events = [
        ("mark", result.get("first_mark_ns", -1)),
        ("cnp_tx", result.get("first_cnp_tx_ns", -1)),
        ("cnp_rx", result.get("first_cnp_rx_ns", -1)),
        ("rate_cut", result.get("first_rate_cut_ns", -1)),
        ("pfc_assert", result.get("first_pfc_assert_ns", -1)),
    ]
    valid = [(name, value) for name, value in events if value >= 0]
    result["first_event_order"] = [name for name, _ in sorted(valid, key=lambda pair: pair[1])]
    result["pfc_before_first_rate_cut"] = (
        result.get("first_pfc_assert_ns", -1) >= 0
        and result.get("first_rate_cut_ns", -1) >= 0
        and result["first_pfc_assert_ns"] < result["first_rate_cut_ns"]
    )
    return result


def finish_summary(row, summary):
    log = ROOT / "results" / row["case_id"] / "console.log"
    output = log.read_text() if log.exists() else ""
    summary.update(parse_timeline(output))
    demo = engine.load_demo()
    ports = demo.records(output, "PORT")
    switches = demo.records(output, "SWITCH")
    summary["pfc_observer_valid"] = bool(ports and switches
        and all("pfc_pause_episodes" in port and "pfc_paused_priority_ns" in port for port in ports)
        and all("peak_ingress_queue_bytes" in sw for sw in switches))
    if summary["pfc_observer_valid"]:
        try:
            sources = [p for p in ports if int(p["index"]) in (0, 2, 4, 6)]
            summary["pfc_pause_episodes"] = sum(int(p["pfc_pause_episodes"]) for p in sources)
            summary["source_paused_priority_ns"] = sum(int(p["pfc_paused_priority_ns"]) for p in sources)
            summary["peak_ingress_queue_bytes"] = max(int(sw["peak_ingress_queue_bytes"]) for sw in switches)
        except (KeyError, ValueError) as error:
            summary.update(pfc_observer_valid=False, pfc_observer_error=str(error))
    if row.get("requires_pfc_observer") and not (summary["pfc_observer_valid"] and summary["timeline_valid"]):
        summary.update(status="failed", tuning_goal_matched=False, comparison_status="inconclusive")
    path = ROOT / "results" / row["case_id"] / "summary.json"
    path.write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def run_one(row):
    return finish_summary(row, engine.run_case(row))


def save_attempt(path):
    attempts = ROOT / "results/attempts"
    attempts.mkdir(exist_ok=True)
    stem, suffix = (path.stem, path.suffix) if path.is_file() else (path.name, "")
    attempt = 1
    destination = attempts / f"{stem}-attempt-{attempt}{suffix}"
    while destination.exists():
        attempt += 1
        destination = attempts / f"{stem}-attempt-{attempt}{suffix}"
    path.rename(destination)
    print(f"saved incomplete {path.name} to {destination.relative_to(ROOT)}", flush=True)


def save_aggregate(matrix, done):
    path = ROOT / "results/summary.json"
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps([done[row["case_id"]] for row in matrix
                                     if row["case_id"] in done], indent=2) + "\n")
    temporary.replace(path)


def recover_case(row):
    directory = ROOT / "results" / row["case_id"]
    path = directory / "summary.json"
    if path.is_file() and (directory / "console.log").is_file():
        try:
            summary = json.loads(path.read_text())
            required = {"checks", "returncode", "measurement_valid", "successful_operations", "executions"}
            if (isinstance(summary, dict) and summary.get("case_id") == row["case_id"] and required.issubset(summary)
                    and summary.get("status") in ("success", "failed")):
                return finish_summary(row, summary)
        except (OSError, ValueError, TypeError):
            pass
    if directory.exists():
        save_attempt(directory)
    return None


def run(jobs):
    matrix = engine.read_json(ROOT / "matrix.yaml", [])
    results_dir = ROOT / "results"
    results_dir.mkdir(exist_ok=True)
    try:
        previous = engine.read_json(results_dir / "summary.json", [])
        if not isinstance(previous, list) or not all(isinstance(row, dict) and "case_id" in row for row in previous):
            raise ValueError("invalid aggregate report")
        done = {row["case_id"]: row for row in previous}
    except (ValueError, OSError):
        save_attempt(results_dir / "summary.json")
        done = {}
    for row in matrix:
        if row["case_id"] not in done:
            recovered = recover_case(row)
            if recovered:
                done[row["case_id"]] = recovered
    pending = [row for row in matrix if row["case_id"] not in done]
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(run_one, row): row for row in pending}
        for future in concurrent.futures.as_completed(futures):
            row = futures[future]
            try:
                result = future.result()
            except Exception as error:
                result = {**row, "status": "failed", "returncode": -1,
                          "measurement_valid": False, "tuning_goal_matched": False,
                          "comparison_status": "inconclusive",
                          "execution_error": f"{type(error).__name__}: {error}"}
                directory = results_dir / row["case_id"]
                directory.mkdir(exist_ok=True)
                (directory / "worker-error.json").write_text(json.dumps(result, indent=2) + "\n")
            done[result["case_id"]] = result
            save_aggregate(matrix, done)
            print(result["case_id"], result["status"], result.get("steady_aggregate_gbps"), result.get("jain"), flush=True)
    save_aggregate(matrix, done)
    engine.update_ledger(matrix)
    return [done[row["case_id"]] for row in matrix if row["case_id"] in done]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("prepare", "prepare-recovery", "prepare-refine", "prepare-length", "prepare-ai-only", "run"))
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.action == "prepare-ai-only":
        prepare_ai_only()
    elif args.action == "prepare-length":
        prepare_lengths()
    elif args.action != "run":
        prepare(recovery=args.action == "prepare-recovery", refine=args.action == "prepare-refine")
    else:
        return int(any("execution_error" in row for row in run(args.jobs)))


if __name__ == "__main__":
    raise SystemExit(main())
