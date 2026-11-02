#!/usr/bin/env python3
"""Summarize and plot the fixed-timer RateAi experiment; never run simulations."""
import argparse
import csv
import importlib.util
import json
import math
import pathlib
import statistics

ROOT = pathlib.Path(__file__).resolve().parent
LEVELS = (10, 20, 40, 100, 200, 400)
METRICS = (
    "steady_aggregate_gbps", "payload_goodput_gbps", "jain", "p10_bin_jain",
    "pfc_pauses", "pfc_pause_episodes", "source_paused_priority_ns",
    "peak_ingress_queue_bytes",
)


def load():
    rows = json.loads((ROOT / "results/summary.json").read_text())
    return [r for r in rows if r["block_id"] == "ai-only"]


def ai_value(row):
    return int(row["overrides"]["RateAi"].removesuffix("Mbps"))


def summarize(rows):
    fields = ["case_id", "run", "status", "comparison_status", *METRICS,
              "switch_drops", "successful_operations", "executions", "released_local_qps",
              "common_active_start_ns", "common_active_end_ns", "steady_start_ns", "steady_end_ns",
              *(f"flow{i}_gbps" for i in range(4))]
    with (ROOT / "ai-only-runs.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            flows = row.get("steady_per_flow_gbps", [])
            writer.writerow({**row, **{f"flow{i}_gbps": v for i, v in enumerate(flows)}})
    records = []
    for ai in LEVELS:
        samples = [r for r in rows if ai_value(r) == ai]
        record = {"ai_mbps": ai, "runs": len(samples),
                  "successes": sum(r["status"] == "success" for r in samples),
                  "missing_runs": ",".join(str(run) for run in (1, 2, 3)
                                           if not any(r["run"] == run for r in samples)),
                  "failed_runs": sum(r["status"] != "success" for r in samples),
                  "goal_matches": sum(bool(r.get("tuning_goal_matched")) for r in samples)}
        for metric in METRICS:
            values = [r[metric] for r in samples if r["status"] == "success"
                      and r.get("measurement_valid") and isinstance(r.get(metric), (int, float))
                      and math.isfinite(r[metric])]
            record[f"{metric}_n"] = len(values)
            for name, reducer in (("mean", statistics.mean), ("min", min), ("max", max)):
                record[f"{metric}_{name}"] = reducer(values) if values else None
        records.append(record)
    with (ROOT / "ai-only-summary.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    return records


def summarize_short():
    path = ROOT / "results/ai-short/summary.json"
    if not path.exists():
        return
    rows = json.loads(path.read_text())
    fields = ["case_id", "run", "execution_status", "returncode", "prediction_matched",
              "pfc_observer_valid", "observer_parse_error",
              "payload_goodput_gbps", "pfc_pauses", "pfc_pause_episodes",
              "source_paused_priority_ns", "peak_ingress_queue_bytes", "switch_drops",
              "successful_operations", "executions", "released_local_qps"]
    with (ROOT / "ai-short-runs.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def validate_plot_samples(rows):
    """The three-repeat figure requires all planned, successful observations."""
    for ai in LEVELS:
        samples = [r for r in rows if ai_value(r) == ai]
        if sorted(r["run"] for r in samples) != [1, 2, 3]:
            raise ValueError(f"AI{ai}: plotting requires RngRun1/2/3 exactly once; "
                             "see ai-only-summary.csv for missing/failed runs")
        for row in samples:
            if row["status"] != "success" or not row.get("measurement_valid"):
                raise ValueError(f"{row['case_id']}: failed or invalid measurement; plot not generated")
            for metric in (*METRICS, "steady_start_ns", "steady_end_ns"):
                if not isinstance(row.get(metric), (int, float)) or not math.isfinite(row[metric]):
                    raise ValueError(f"{row['case_id']}: missing/nonfinite {metric}; plot not generated")


def plot(rows, records):
    validate_plot_samples(rows)
    spec = importlib.util.spec_from_file_location("waterline_plot", ROOT / "plot.py")
    drawing = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(drawing)
    drawing.configure_fonts()
    plt, np, base = drawing.plt, drawing.np, drawing.base
    base.RESULTS = ROOT / "results"

    fig, axes = plt.subplots(2, 3, figsize=(13, 7.5), constrained_layout=True)
    panels = (
        (axes[0, 0], [("steady_aggregate_gbps", "统计窗口", 1),
                      ("payload_goodput_gbps", "完整操作窗口", 1)], "聚合 payload（Gbps）"),
        (axes[0, 1], [("jain", "窗口 Jain", 1),
                      ("p10_bin_jain", "100 µs 分箱 p10", 1)], "Jain 指数"),
        (axes[0, 2], [("pfc_pauses", "非零更新（含refresh）", 1)], "PFC 更新（次/运行）"),
        (axes[1, 0], [("pfc_pause_episodes", "源端口/优先级pause区间", 1)], "暂停区间（次/运行）"),
        (axes[1, 1], [("source_paused_priority_ns", "四源累计暂停", 1e6)], "累计暂停（ms/运行）"),
        (axes[1, 2], [("peak_ingress_queue_bytes", "入口单队列峰值", 1024)], "峰值（KiB）"),
    )
    for ax, metrics, ylabel in panels:
        for index, (metric, label, divisor) in enumerate(metrics):
            means = np.array([r[f"{metric}_mean"] for r in records], dtype=float) / divisor
            lows = np.array([r[f"{metric}_min"] for r in records], dtype=float) / divisor
            highs = np.array([r[f"{metric}_max"] for r in records], dtype=float) / divisor
            ax.errorbar(LEVELS, means, yerr=[means - lows, highs - means],
                        color=drawing.COLORS[index], marker=("o", "s")[index],
                        ls=("-", "--")[index], ms=4, capsize=3, lw=1.4, label=label)
        ax.set_xscale("log")
        ax.set_xticks(LEVELS, [str(v) for v in LEVELS])
        ax.set_xlabel("RateAi（Mbps）")
        ax.set_ylabel(ylabel)
        logarithmic = metrics[0][0] in ("pfc_pauses", "pfc_pause_episodes", "source_paused_priority_ns")
        if logarithmic:
            ax.set_yscale("log")
        ax.legend(frameon=False, fontsize=8)
        base.style(ax)
        ax.xaxis.set_minor_locator(base.matplotlib.ticker.NullLocator())
        if logarithmic:
            ax.yaxis.set_minor_locator(base.matplotlib.ticker.LogLocator(base=10, subs=(2, 5)))
    fig.suptitle("只改变 RateAi：CNP 10 µs、增速间隔 2 µs；ECN 32/64 KiB、PFC 256/128 KiB\n"
                 "128 MiB/流、16个流水Write、2 ms错峰；每档3次，点为均值，误差线为观察范围")
    for extension in ("png", "svg"):
        fig.savefig(ROOT / f"ai-only-response.{extension}", dpi=180, facecolor="white")
    plt.close(fig)

    fig, axes = plt.subplots(2, 3, figsize=(14, 8), constrained_layout=True, sharey=True)
    # Control first, then descending AI; show all levels, never select the best-looking repeat.
    for ax, ai in zip(axes.flat, reversed(LEVELS)):
        row = next(r for r in rows if ai_value(r) == ai and r["run"] == 1)
        x, flows = base.load(row["case_id"])
        for source in range(4):
            ax.plot(x, flows[source], color=drawing.COLORS[source], ls=base.STYLES[source],
                    lw=1.2, label=f"流 {source}")
        ax.axhline(25, color="#555555", ls=(0, (5, 3)), lw=1, label="线路 fair share 25 Gbps")
        ax.axvspan(row["steady_start_ns"] / 1e6, row["steady_end_ns"] / 1e6,
                   color="#BBBBBB", alpha=.2)
        ax.set_title(f"AI{ai} Mbps · Jain={row['jain']:.6f}\n"
                     f"稳定 {row['steady_aggregate_gbps']:.3f} Gbps · PFC {row['pfc_pauses']}次")
        ax.set_xlabel("仿真时间（ms）")
        ax.set_xlim(0, x[-1] + .05)
        ax.set_ylim(0, 105)
        base.style(ax)
    for ax in axes[:, 0]:
        ax.set_ylabel("每流唯一到达 payload（Gbps）")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncol=5, frameon=False)
    fig.suptitle("固定增速间隔2 µs，仅降低AI：四流实时吞吐（100 µs分箱）\n"
                 "各档固定展示RngRun1；灰色为统计窗口；四流共用100 Gbps出口")
    for extension in ("png", "svg"):
        fig.savefig(ROOT / f"ai-only-flow-throughput.{extension}", dpi=180, facecolor="white")
    plt.close(fig)
    for path in ROOT.glob("ai-only-*.svg"):
        path.write_text("\n".join(line.rstrip() for line in path.read_text().splitlines()) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plot", action="store_true", help="also render PNG/SVG with Matplotlib")
    args = parser.parse_args()
    rows = load()
    records = summarize(rows)
    summarize_short()
    for record in records:
        print(json.dumps(record))
    if args.plot:
        plot(rows, records)


if __name__ == "__main__":
    main()
