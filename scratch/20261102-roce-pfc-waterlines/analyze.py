#!/usr/bin/env python3
"""Aggregate replicated watermark cases without hiding failed runs."""
import csv
import json
import pathlib
import statistics

ROOT = pathlib.Path(__file__).resolve().parent


def mean_range(values):
    values = [float(value) for value in values if value is not None]
    if not values:
        return "", "", ""
    return statistics.mean(values), min(values), max(values)


def main():
    results = json.loads((ROOT / "results/summary.json").read_text())
    groups = {}
    for row in results:
        key = (row["block_id"], row["ecn_profile"], row["pfc_profile"],
               row.get("dcqcn_profile", "C10/T2/AI400Mbps"),
               row["size_mib"], row["chunks"], row["start_gap_ns"])
        groups.setdefault(key, []).append(row)
    fields = [
        "block_id", "ecn_profile", "pfc_profile", "dcqcn_profile", "size_mib", "chunks", "start_gap_ns",
        "runs", "successful_runs", "tuning_goal_runs", "drop_runs",
        "steady_gbps_mean", "steady_gbps_min", "steady_gbps_max",
        "jain_mean", "jain_min", "jain_max", "p10_jain_mean", "p10_jain_min", "p10_jain_max",
        "ecn_marks_mean", "cnp_rx_mean", "rate_cuts_mean", "pfc_pauses_mean",
        "pfc_pauses_min", "pfc_pauses_max", "pfc_episodes_mean", "source_paused_ms_mean",
        "peak_ingress_queue_bytes_max",
        "first_mark_ns_mean", "first_cnp_rx_ns_mean", "first_rate_cut_ns_mean",
        "first_pfc_assert_ns_mean", "pfc_before_rate_cut_runs",
    ]
    output = []
    lines = [
        "# ECN/PFC 水线扫描汇总", "",
        "各条件保留单次结果于 `all-runs.csv`；表中性能指标给出均值和观察到的范围。PFC updates 包含非零 pause assert/refresh。episodes 是每端口/优先级实际暂停区间；源累计暂停时间是四个源端口各优先级时间之和。历史未观测字段显示 n/a，不填0。",
        "", "| 阶段 | ECN Kmin/Kmax | PFC XOFF/XON | CNP us/timer us/AI | MiB/流；间隔ms | 成功/运行 | steady Gbps 均值 [范围] | Jain 均值 [范围] | 100us p10 Jain 均值 | CNP RX | PFC updates [范围] | pause episodes | 源累计暂停ms | 入口峰值KiB |", "| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    threshold_names = {
        "early": "8/16 KiB", "baseline": "16/32 KiB", "late": "32/64 KiB",
        "high": "64/128 KiB",
    }
    pfc_names = {
        "tight": "16/8 KiB", "matched": "32/16 KiB", "roomy": "64/32 KiB",
        "large": "128/64 KiB", "xlarge": "256/128 KiB",
        "xxlarge": "512/256 KiB", "reserve": "768/384 KiB", "off": "off",
    }
    for (block, ecn, pfc, profile, size, chunks, gap), rows in sorted(groups.items()):
        success = [row for row in rows if row.get("status") == "success"]
        measured = [row for row in rows if row.get("steady_aggregate_gbps") is not None]
        steady = mean_range([row.get("steady_aggregate_gbps") for row in measured])
        jain = mean_range([row.get("jain") for row in measured])
        p10 = mean_range([row.get("p10_bin_jain") for row in measured])
        metrics = [
            mean_range([row.get(key) for row in measured])[0]
            for key in ("ecn_marks", "cnp_received", "below_line_rate_updates", "pfc_pauses")
        ]
        timeline = [
            mean_range([row.get(key, -1) for row in measured if row.get(key, -1) >= 0])[0]
            for key in ("first_mark_ns", "first_cnp_rx_ns", "first_rate_cut_ns", "first_pfc_assert_ns")
        ]
        before = sum(bool(row.get("pfc_before_first_rate_cut")) for row in measured)
        pauses = mean_range([row.get("pfc_pauses") for row in measured])
        episodes = mean_range([row.get("pfc_pause_episodes") for row in measured])
        paused_ms = mean_range([row["source_paused_priority_ns"] / 1e6 for row in measured
                                if "source_paused_priority_ns" in row])
        peak = mean_range([row.get("peak_ingress_queue_bytes") for row in measured])
        record = {
            "block_id": block,
            "ecn_profile": ecn,
            "pfc_profile": pfc,
            "dcqcn_profile": profile, "size_mib": size, "chunks": chunks, "start_gap_ns": gap,
            "runs": len(rows),
            "successful_runs": len(success),
            "tuning_goal_runs": sum(bool(row.get("tuning_goal_matched")) for row in rows),
            "drop_runs": sum((row.get("switch_drops") or 0) > 0 for row in rows),
            "steady_gbps_mean": steady[0], "steady_gbps_min": steady[1], "steady_gbps_max": steady[2],
            "jain_mean": jain[0], "jain_min": jain[1], "jain_max": jain[2],
            "p10_jain_mean": p10[0], "p10_jain_min": p10[1], "p10_jain_max": p10[2],
            "ecn_marks_mean": metrics[0], "cnp_rx_mean": metrics[1],
            "rate_cuts_mean": metrics[2], "pfc_pauses_mean": metrics[3],
            "pfc_pauses_min": pauses[1], "pfc_pauses_max": pauses[2],
            "pfc_episodes_mean": episodes[0], "source_paused_ms_mean": paused_ms[0],
            "peak_ingress_queue_bytes_max": peak[2],
            "first_mark_ns_mean": timeline[0], "first_cnp_rx_ns_mean": timeline[1],
            "first_rate_cut_ns_mean": timeline[2], "first_pfc_assert_ns_mean": timeline[3],
            "pfc_before_rate_cut_runs": before,
        }
        output.append(record)
        fmt = lambda value, digits=3: "n/a" if value == "" else f"{value:.{digits}f}"
        lines.append(
            f"| {block} | {threshold_names.get(ecn, ecn)} | {pfc_names.get(pfc, pfc)} | {profile} | {size};{gap/1e6:g} | {len(success)}/{len(rows)} | "
            f"{fmt(steady[0])} [{fmt(steady[1])}, {fmt(steady[2])}] | "
            f"{fmt(jain[0], 4)} [{fmt(jain[1], 4)}, {fmt(jain[2], 4)}] | {fmt(p10[0], 4)} | "
            f"{fmt(metrics[1], 0)} | {fmt(pauses[0], 1)} [{fmt(pauses[1], 0)}, {fmt(pauses[2], 0)}] | "
            f"{fmt(episodes[0], 1)} | {fmt(paused_ms[0])} | {fmt(peak[2]/1024 if peak[2] != '' else '', 1)} |"
        )
    run_fields = [
        "case_id", "ecn_profile", "pfc_profile", "dcqcn_profile", "size_mib", "chunks", "start_gap_ns", "run", "status", "switch_drops",
        "steady_aggregate_gbps", "jain", "p10_bin_jain", "ecn_marks", "cnp_received",
        "below_line_rate_updates", "pfc_pauses", "first_mark_ns", "first_cnp_rx_ns",
        "first_rate_cut_ns", "first_pfc_assert_ns", "first_event_order",
        "pfc_observer_valid", "pfc_pause_episodes", "source_paused_priority_ns", "peak_ingress_queue_bytes",
    ]
    with (ROOT / "all-runs.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=run_fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows({**r, "dcqcn_profile": r.get("dcqcn_profile", "C10/T2/AI400Mbps")} for r in results)
    with (ROOT / "grouped-summary.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(output)
    (ROOT / "summary-table.md").write_text("\n".join(lines) + "\n")
    print(f"summarized {len(results)} runs into {len(output)} conditions")


if __name__ == "__main__":
    main()
