#!/usr/bin/env python3
"""Render watermark response heatmaps and per-flow fair-share traces."""
import csv
import importlib.util
import json
import pathlib
import statistics

ROOT = pathlib.Path(__file__).resolve().parent
BASE_PLOT = ROOT.parent / "20261030-roce-dcqcn-sweep/plot.py"
spec = importlib.util.spec_from_file_location("roce_plot_base", BASE_PLOT)
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
plt, np = base.plt, base.np
ECN_ORDER = ["early", "baseline", "late"]
PFC_ORDER = ["tight", "matched", "roomy"]
COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7"]


def configure_fonts():
    manager = base.font_manager.fontManager
    families = {font.name for font in manager.ttflist}
    # macOS exposes the TTC's first (HK) face to Matplotlib; select its SC face.
    if "PingFang SC" not in families and "PingFang HK" in families:
        from fontTools.ttLib import TTCollection
        for font in TTCollection(base.font_manager.findfont("PingFang HK"), lazy=True).fonts:
            if font["name"].getDebugName(1) == "PingFang SC" and font["name"].getDebugName(2) == "Regular":
                cache = ROOT / "results/plot-fonts/PingFangSC-Regular.otf"
                cache.parent.mkdir(parents=True, exist_ok=True)
                font.save(cache)
                manager.addfont(str(cache))
                families.add("PingFang SC")
                break
    preferred = [name for name in ("PingFang SC", "PingFang HK", "Source Han Sans SC",
                                   "Noto Sans CJK SC", "Arial Unicode MS") if name in families]
    plt.rcParams["font.family"] = preferred + ["DejaVu Sans"]


def grouped(rows):
    result = {}
    for row in rows:
        result.setdefault((row["ecn_profile"], row["pfc_profile"]), []).append(row)
    return result


def heatmaps(rows):
    data = grouped([row for row in rows if row["pfc_enabled"]])
    specs = [
        ("steady_aggregate_gbps", "Steady aggregate goodput (Gbps)", "waterline-throughput"),
        ("jain", "Stable-window Jain index", "waterline-jain"),
        ("pfc_pauses", "PFC pause events per run", "waterline-pfc-events"),
    ]
    for field, title, stem in specs:
        values = np.full((3, 3), np.nan)
        for i, ecn in enumerate(ECN_ORDER):
            for j, pfc in enumerate(PFC_ORDER):
                sample = [row.get(field) for row in data.get((ecn, pfc), [])
                          if row.get("status") == "success" and row.get(field) is not None]
                if sample:
                    values[i, j] = float(np.mean(sample))
        fig, ax = plt.subplots(figsize=(7.0, 4.8), constrained_layout=True)
        image = ax.imshow(values, cmap="viridis", aspect="auto")
        ax.set_xticks(range(3), ["16/8 KiB", "32/16 KiB", "64/32 KiB"])
        ax.set_yticks(range(3), ["8/16 KiB", "16/32 KiB", "32/64 KiB"])
        ax.set_xlabel("PFC XOFF/XON")
        ax.set_ylabel("ECN Kmin/Kmax")
        ax.set_title(title)
        ax.tick_params(axis="both", which="both", direction="in", top=True, right=True,
                       labeltop=False, labelright=False)
        ax.tick_params(which="major", length=5, width=1)
        for i in range(3):
            for j in range(3):
                label = "n/a" if np.isnan(values[i, j]) else f"{values[i,j]:.4f}" if field == "jain" else f"{values[i,j]:.1f}"
                color = "white" if np.isnan(values[i, j]) or image.norm(values[i, j]) < .5 else "black"
                ax.text(j, i, label, ha="center", va="center", color=color, fontsize=10)
        bar = fig.colorbar(image, ax=ax, shrink=.86)
        bar.ax.tick_params(direction="in")
        fig.savefig(ROOT / f"{stem}.png", dpi=180, facecolor="white")
        fig.savefig(ROOT / f"{stem}.svg", facecolor="white")
        plt.close(fig)


def high_waterline_heatmaps(rows):
    selected = [row for row in rows if row["case_id"].startswith("highwaterline-")
                and row.get("status") == "success"]
    ecn_order = ["baseline", "late", "high"]
    pfc_order = ["large", "xlarge", "xxlarge", "reserve"]
    labels = {
        "steady_aggregate_gbps": ("Steady aggregate goodput (Gbps)", "highwaterline-throughput"),
        "jain": ("Stable-window Jain index", "highwaterline-jain"),
        "pfc_pauses": ("PFC pause events per run", "highwaterline-pfc-events"),
    }
    for field, (title, stem) in labels.items():
        values = np.full((len(ecn_order), len(pfc_order)), np.nan)
        for i, ecn in enumerate(ecn_order):
            for j, pfc in enumerate(pfc_order):
                sample = [row.get(field) for row in selected
                          if row["ecn_profile"] == ecn and row["pfc_profile"] == pfc
                          and row.get(field) is not None]
                if sample:
                    values[i, j] = float(np.mean(sample))
        fig, ax = plt.subplots(figsize=(8.6, 4.8), constrained_layout=True)
        image = ax.imshow(values, cmap="viridis", aspect="auto")
        ax.set_xticks(range(4), ["128/64 KiB", "256/128 KiB", "512/256 KiB", "768/384 KiB"])
        ax.set_yticks(range(3), ["16/32 KiB", "32/64 KiB", "64/128 KiB"])
        ax.set_xlabel("PFC XOFF/XON")
        ax.set_ylabel("ECN Kmin/Kmax")
        ax.set_title(title)
        ax.tick_params(axis="both", which="both", direction="in", top=True, right=True,
                       labeltop=False, labelright=False)
        ax.tick_params(which="major", length=5, width=1)
        for i in range(3):
            for j in range(4):
                label = "n/a" if np.isnan(values[i, j]) else f"{values[i,j]:.4f}" if field == "jain" else f"{values[i,j]:.1f}"
                color = "white" if np.isnan(values[i, j]) or image.norm(values[i, j]) < .5 else "black"
                ax.text(j, i, label, ha="center", va="center", color=color, fontsize=10)
        bar = fig.colorbar(image, ax=ax, shrink=.86)
        bar.ax.tick_params(direction="in")
        fig.savefig(ROOT / f"{stem}.png", dpi=180, facecolor="white")
        fig.savefig(ROOT / f"{stem}.svg", facecolor="white")
        plt.close(fig)


def flow_bins(path):
    bins = [{} for _ in range(4)]
    with path.open() as stream:
        for row in csv.DictReader(stream):
            source = int(row["source"])
            bin_start = int(row["bin_start_ns"])
            window = bin_start // 100000
            bins[source][window] = bins[source].get(window, 0) + int(row["unique_payload_bytes"])
    return bins


def time_series(rows):
    panels = [("tight", "PFC XOFF/XON = 16/8 KiB"), ("matched", "PFC XOFF/XON = 32/16 KiB")]
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.8), sharey=True, constrained_layout=True)
    for ax, (pfc, title) in zip(axes, panels):
        selected = [row for row in rows if row["ecn_profile"] == "baseline" and row["pfc_profile"] == pfc
                    and row["run"] in (1, 2, 3) and row.get("status") == "success"]
        per_run = []
        max_bin = 0
        for row in selected:
            bins = flow_bins(ROOT / "results" / row["case_id"] / "flow.csv")
            per_run.append(bins)
            max_bin = max(max_bin, max((max(flow.keys()) for flow in bins if flow), default=0))
        x_ms = np.arange(max_bin + 1) * .1
        for source in range(4):
            values = []
            for window in range(max_bin + 1):
                # 100,000 ns per bin: bits/ns numerically equals Gbps.
                rates = [bins[source].get(window, 0) * 8 / 100000 for bins in per_run]
                values.append(float(np.mean(rates)) if rates else np.nan)
            ax.plot(x_ms, values, color=COLORS[source], lw=1.35, label=f"Flow {source}")
        ax.axhline(25, color="#222222", lw=1, ls="--", label="25 Gbps fair share")
        ax.set_title(title)
        ax.set_xlabel("Simulation time (ms)")
        ax.tick_params(axis="both", which="both", direction="in", top=True, right=True,
                       labeltop=False, labelright=False)
        ax.tick_params(which="major", length=5, width=1)
    axes[0].set_ylabel("Per-flow throughput (Gbps, 100 us bins)")
    axes[1].legend(frameon=False, loc="upper right", ncol=1)
    fig.savefig(ROOT / "baseline-flow-throughput.png", dpi=180, facecolor="white")
    fig.savefig(ROOT / "baseline-flow-throughput.svg", facecolor="white")
    plt.close(fig)


def recovery_response(rows):
    data = [r for r in rows if r["case_id"].startswith("recovery-c")
            and r.get("measurement_valid")]
    if not data:
        return
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.5), constrained_layout=True)
    for column, ai in enumerate((40, 100)):
        for index, (field, title, unit) in enumerate((
            ("pfc_pauses", "PFC 非零更新", "次/运行"),
            ("steady_aggregate_gbps", "稳定聚合 payload", "Gbps"),
        )):
            ax = axes[index, column]
            values = np.full((3, 2), np.nan)
            accepted = np.zeros((3, 2), dtype=int)
            for i, cnp in enumerate((2, 5, 10)):
                for j, timer in enumerate((2, 5)):
                    samples = [r for r in data if r["dcqcn_profile"] == f"C{cnp}/T{timer}/AI{ai}Mbps"]
                    if samples:
                        values[i, j] = np.mean([r[field] for r in samples])
                        accepted[i, j] = sum(r["tuning_goal_matched"] for r in samples)
            artist = ax.imshow(values, aspect="auto", cmap="viridis")
            ax.set_xticks(range(2), ["2", "5"])
            ax.set_yticks(range(3), ["2", "5", "10"])
            ax.set_xlabel("增速间隔（µs）")
            ax.set_ylabel("CNP 间隔（µs）")
            ax.set_title(f"{title}；AI={ai} Mbps")
            for i in range(3):
                for j in range(2):
                    if np.isnan(values[i, j]):
                        label = "n/a"
                    else:
                        label = f"{values[i, j]:.1f}\n目标 {accepted[i,j]}/3"
                    color = "white" if np.isnan(values[i, j]) or artist.norm(values[i, j]) < .5 else "black"
                    ax.text(j, i, label, ha="center", va="center", color=color)
            fig.colorbar(artist, ax=ax, shrink=.8, label=unit)
    fig.suptitle("ECN 64/128 KiB、PFC 256/128 KiB；每格 3 次运行均值\n目标同时要求完整无丢包、吞吐≥90、Jain≥0.98、分箱p10≥0.95")
    fig.savefig(ROOT / "recovery-response.png", dpi=180, facecolor="white")
    fig.savefig(ROOT / "recovery-response.svg", facecolor="white")
    plt.close(fig)


def selected_time_series(rows):
    selection_path = ROOT / "selection.json"
    if not selection_path.exists():
        return
    selection = json.loads(selection_path.read_text())
    by_id = {r["case_id"]: r for r in rows}
    examples = [(selection["control_case_id"], "同水线对照"),
                (selection["selected_case_ids"][0], "最终长流配置")]
    fig, axes = plt.subplots(3, 2, figsize=(13, 9), constrained_layout=True, sharex="col", sharey="row")
    base.RESULTS = ROOT / "results"
    for col, (case_id, title) in enumerate(examples):
        r = by_id[case_id]
        x, flows = base.load(case_id)
        for source in range(4):
            axes[0, col].plot(x, flows[source], color=COLORS[source], ls=base.STYLES[source],
                              lw=1.2, label=f"流 {source}")
        axes[0, col].axhline(25, color="#555555", ls=(0, (5, 3)), lw=1,
                            label="线路公平份额 25 Gbps")
        axes[0, col].set_title(f"{title} · {r.get('dcqcn_profile', 'C10/T2/AI400Mbps')}\n稳定吞吐 {r['steady_aggregate_gbps']:.3f} Gbps；Jain={r['jain']:.4f}")
        aggregate = flows.sum(axis=0)
        axes[1, col].plot(x, aggregate, color="#222222", lw=1.2)
        denominator = 4 * (flows * flows).sum(axis=0)
        fairness = np.divide(aggregate * aggregate, denominator,
                             out=np.full(len(x), np.nan), where=denominator > 0)
        fairness[(x * 1e6 < r["common_active_start_ns"]) |
                 (x * 1e6 >= r["common_active_end_ns"])] = np.nan
        axes[2, col].plot(x, fairness, color="#0072B2", lw=1.2)
        axes[2, col].axhline(.98, color="#777777", ls="--", lw=1)
        for ax in axes[:, col]:
            ax.axvspan(r["steady_start_ns"] / 1e6, r["steady_end_ns"] / 1e6,
                       color="#BBBBBB", alpha=.2)
            ax.set_xlim(0, x[-1] + .05)
            base.style(ax)
        axes[0, col].set_ylim(0, 105)
        axes[1, col].set_ylim(0, 105)
        axes[2, col].set_ylim(0, 1.01)
        axes[2, col].set_xlabel("仿真时间（ms）")
    axes[0, 0].set_ylabel("每流唯一到达 payload（Gbps）")
    axes[1, 0].set_ylabel("聚合 payload（Gbps）")
    axes[2, 0].set_ylabel("100 µs 分箱 Jain")
    axes[0, 0].legend(frameon=False, fontsize=8, ncol=3, loc="upper right")
    fig.suptitle("4×100 Gbps → 100 Gbps；128 MiB/流、16个流水Write、2 ms错峰；RngRun=1\nECN 32/64 KiB、PFC 256/128 KiB；灰色为统计窗口；100 µs 分箱")
    fig.savefig(ROOT / "selected-flow-throughput.png", dpi=180, facecolor="white")
    fig.savefig(ROOT / "selected-flow-throughput.svg", facecolor="white")
    plt.close(fig)


def selected_final_time_series(rows):
    selection = json.loads((ROOT / "selection.json").read_text())
    by_id = {r["case_id"]: r for r in rows}
    selected = [by_id[case_id] for case_id in selection["selected_case_ids"]]
    if len(selected) != 3 or any(r.get("status") != "success" or not r.get("measurement_valid")
                                 for r in selected):
        raise ValueError("final time series requires all three valid selected runs")
    base.RESULTS = ROOT / "results"
    runs = []
    for row in selected:
        x, flows = base.load(row["case_id"])
        runs.append((row, x, flows))
    count = min(len(x) for _, x, _ in runs)
    if any(not np.array_equal(runs[0][1][:count], x[:count]) for _, x, _ in runs[1:]):
        raise ValueError("selected runs do not share aligned 100 us bins")

    flow_runs = np.stack([flows[:, :count] for _, _, flows in runs])
    mean_flows = flow_runs.mean(axis=0)
    low_flows = flow_runs.min(axis=0)
    high_flows = flow_runs.max(axis=0)
    x = runs[0][1][:count]

    fig, ax = plt.subplots(figsize=(12, 5.2), constrained_layout=True)
    for source in range(4):
        color = COLORS[source]
        for flows in flow_runs:
            ax.plot(x, flows[source], color=color, lw=.7, alpha=.2)
        ax.fill_between(x, low_flows[source], high_flows[source], color=color, alpha=.13,
                        linewidth=0)
        ax.plot(x, mean_flows[source], color=color, ls=base.STYLES[source], lw=1.8,
                label=f"流 {source}：三次均值")

    active_start = max(row["common_active_start_ns"] for row, _, _ in runs) / 1e6
    active_end = min(row["common_active_end_ns"] for row, _, _ in runs) / 1e6
    fair_payload = 100 * 4096 / 4178 / 4
    ax.hlines(fair_payload, active_start, active_end, color="#555555", ls=(0, (5, 3)),
              lw=1.1, label=f"四流线路公平份额（payload）{fair_payload:.2f} Gbps")
    steady_start = max(row["steady_start_ns"] for row, _, _ in runs) / 1e6
    steady_end = min(row["steady_end_ns"] for row, _, _ in runs) / 1e6
    ax.axvspan(steady_start, steady_end, color="#BBBBBB", alpha=.18,
               label="三次运行共同统计窗口")
    ax.set_xlim(0, x[-1] + .05)
    ax.set_ylim(0, 105)
    ax.set_xlabel("仿真时间（ms）")
    ax.set_ylabel("每流唯一到达 payload（Gbps）")
    ax.legend(frameon=False, ncol=3, loc="upper center", fontsize=9)
    base.style(ax)
    ax.set_title("最终配置 CNP 10 µs / 增速间隔 5 µs / RateAi 40 Mbps\n"
                 "四流 128 MiB 错峰 incast；100 µs 分箱，粗线为三次 RngRun 均值，浅色带为观测范围")
    for extension in ("png", "svg"):
        fig.savefig(ROOT / f"selected-final-flow-throughput.{extension}", dpi=180,
                    bbox_inches="tight", facecolor="white")
    plt.close(fig)


def length_response(rows):
    samples = [r for r in rows if r["block_id"] == "length"]
    if not samples:
        return
    sizes = [8, 32, 64, 128]
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.5), constrained_layout=True)
    specs = [
        (axes[0, 0], [("steady_aggregate_gbps", "统计窗口", COLORS[0]),
                      ("payload_goodput_gbps", "完整操作窗口", COLORS[1])], "payload（Gbps）", (75, 101)),
        (axes[0, 1], [("jain", "窗口 Jain", COLORS[0]),
                      ("p10_bin_jain", "100 µs 分箱 Jain p10", COLORS[1])], "Jain 指数", (.98, 1.002)),
        (axes[1, 0], [("pfc_pauses", "非零更新", COLORS[0]),
                      ("pfc_pause_episodes", "独立暂停区间", COLORS[1])], "PFC 计数（次/运行）", (0, 24)),
        (axes[1, 1], [("peak_ingress_queue_bytes", "入口单队列峰值", COLORS[0])], "峰值（KiB）", (0, 300)),
    ]
    for ax, fields, ylabel, limits in specs:
        for field, label, color in fields:
            means, lows, highs = [], [], []
            for size in sizes:
                values = [r[field] / (1024 if field == "peak_ingress_queue_bytes" else 1)
                          for r in samples if r["size_mib"] == size]
                means.append(np.mean(values))
                lows.append(min(values))
                highs.append(max(values))
            means = np.asarray(means)
            ax.errorbar(sizes, means, yerr=[means - lows, np.asarray(highs) - means],
                        marker="o", ms=4, capsize=3, lw=1.3, color=color, label=label)
        ax.set_xscale("log", base=2)
        ax.set_xticks(sizes, [str(size) for size in sizes])
        ax.set_ylim(*limits)
        ax.set_xlabel("每流长度（MiB）")
        ax.set_ylabel(ylabel)
        ax.legend(frameon=False, fontsize=9)
        base.style(ax)
        ax.xaxis.set_minor_locator(base.matplotlib.ticker.NullLocator())
    fig.suptitle("最终配置的流长确认：四流同步、16个流水Write/流\n每档 3 个 RngRun；点为均值，误差线为观测范围")
    fig.savefig(ROOT / "length-response.png", dpi=180, facecolor="white")
    fig.savefig(ROOT / "length-response.svg", facecolor="white")
    plt.close(fig)


def main():
    configure_fonts()
    rows = json.loads((ROOT / "results/summary.json").read_text())
    heatmaps(rows)
    high_waterline_heatmaps(rows)
    time_series(rows)
    recovery_response(rows)
    selected_time_series(rows)
    selected_final_time_series(rows)
    length_response(rows)
    for path in ROOT.glob("*.svg"):
        path.write_text("\n".join(line.rstrip() for line in path.read_text().splitlines()) + "\n")
    print("wrote waterline heatmaps and per-flow throughput plot")


if __name__ == "__main__":
    main()
