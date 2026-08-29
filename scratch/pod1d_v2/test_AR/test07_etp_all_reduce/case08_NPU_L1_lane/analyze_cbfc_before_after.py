#!/usr/bin/env python3
"""Snapshot task statistics and draw the case08 CBFC before/after comparison."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


CASE = Path(__file__).resolve().parent
OUTPUT = CASE / "output"


def snapshot(label: str, credit_cells: int, return_threshold_cells: int) -> None:
    rows = list(csv.DictReader((OUTPUT / "task_statistics.csv").open(newline="")))
    tasks = []
    for row in rows:
        start = float(row["taskStartTime(us)"])
        finish = float(row["taskCompletesTime(us)"])
        tasks.append(
            {
                "task_id": int(row["taskId"]),
                "source_node": int(row["sourceNode"]),
                "dest_node": int(row["destNode"]),
                "fct_us": finish - start,
                "finish_us": finish,
                "throughput_gbps": float(row["taskThroughput(Gbps)"]),
            }
        )
    tasks.sort(key=lambda item: item["task_id"])
    fcts = [item["fct_us"] for item in tasks]
    affected = [item["fct_us"] for item in tasks if item["task_id"] in (0, 1)]
    normal = [item["fct_us"] for item in tasks if item["task_id"] not in (0, 1)]
    payload = {
        "label": label,
        "cbfc_initial_credit_cells": credit_cells,
        "cbfc_control_return_threshold_cells": return_threshold_cells,
        "task_count": len(tasks),
        "summary": {
            "average_fct_us": statistics.mean(fcts),
            "maximum_fct_us": max(fcts),
            "maximum_fct_task_id": tasks[fcts.index(max(fcts))]["task_id"],
            "operator_completion_us": max(item["finish_us"] for item in tasks),
            "affected_pair_average_fct_us": statistics.mean(affected),
            "normal_flows_average_fct_us": statistics.mean(normal),
        },
        "tasks": tasks,
    }
    (OUTPUT / f"cbfc_{label}.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    )


def compare() -> None:
    before = json.loads((OUTPUT / "cbfc_before_6553.json").read_text())
    after = json.loads((OUTPUT / "cbfc_after_614.json").read_text())
    before_fct = np.array([item["fct_us"] for item in before["tasks"]])
    after_fct = np.array([item["fct_us"] for item in after["tasks"]])

    metrics = ("average_fct_us", "maximum_fct_us", "operator_completion_us")
    comparison = {
        "before": before,
        "after": after,
        "change_percent": {
            metric: (after["summary"][metric] - before["summary"][metric])
            / before["summary"][metric]
            * 100
            for metric in metrics
        },
    }
    (OUTPUT / "cbfc_before_after_summary.json").write_text(
        json.dumps(comparison, indent=2, ensure_ascii=False) + "\n"
    )

    fig, axes = plt.subplots(2, 1, figsize=(13.5, 8.5), height_ratios=(2, 1))
    task_ids = np.arange(len(before_fct))
    axes[0].plot(task_ids, before_fct, "o-", ms=3.5, lw=1.2, label="Before: 6553 cells")
    axes[0].plot(task_ids, after_fct, "o-", ms=3.5, lw=1.2, label="After: 614 cells")
    axes[0].axvspan(-0.5, 1.5, color="#D62728", alpha=0.10, label="lane-down pair")
    axes[0].set_ylabel("Flow completion time (us)")
    axes[0].set_xlabel("Task ID")
    axes[0].set_title("All 72 flows")
    axes[0].grid(alpha=0.25)
    axes[0].legend()

    labels = ("Average FCT", "Maximum FCT", "Operator completion")
    before_values = [before["summary"][metric] for metric in metrics]
    after_values = [after["summary"][metric] for metric in metrics]
    x = np.arange(len(labels))
    width = 0.36
    axes[1].bar(x - width / 2, before_values, width, label="Before: 6553 cells")
    axes[1].bar(x + width / 2, after_values, width, label="After: 614 cells")
    axes[1].set_xticks(x, labels)
    axes[1].set_ylabel("Time (us)")
    axes[1].set_title("Summary metrics")
    axes[1].grid(axis="y", alpha=0.25)
    axes[1].legend()

    fig.suptitle("test07/case08 full workload: CBFC pacing before vs after", fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(OUTPUT / "cbfc_before_after.png", dpi=180)
    plt.close(fig)


def rank_sweep() -> None:
    inputs = (
        ("6553/1024", "cbfc_before_6553.json"),
        ("614/128", "cbfc_after_614.json"),
        ("192/64", "cbfc_sweep_192_64.json"),
        ("256/64", "cbfc_sweep_256_64.json"),
        ("384/64", "cbfc_sweep_384_64.json"),
        ("416/64", "cbfc_sweep_416_64.json"),
        ("448/64", "cbfc_sweep_448_64.json"),
        ("384/96", "cbfc_sweep_384_96.json"),
        ("384/128", "cbfc_sweep_384_128.json"),
        ("384/160", "cbfc_sweep_384_160.json"),
        ("384/192", "cbfc_sweep_384_192.json"),
    )
    records = []
    for config, filename in inputs:
        payload = json.loads((OUTPUT / filename).read_text())
        records.append({"config": config, **payload["summary"]})

    operator_ranking = sorted(records, key=lambda item: item["operator_completion_us"])
    average_ranking = sorted(records, key=lambda item: item["average_fct_us"])
    for rank, item in enumerate(operator_ranking, 1):
        item["operator_rank"] = rank
    average_rank = {item["config"]: rank for rank, item in enumerate(average_ranking, 1)}
    for item in operator_ranking:
        item["average_fct_rank"] = average_rank[item["config"]]

    ranking = {
        "primary_metric": "operator_completion_us",
        "best_completed_configuration": operator_ranking[0]["config"],
        "operator_ranking": operator_ranking,
        "average_fct_ranking": average_ranking,
    }
    (OUTPUT / "cbfc_parameter_ranking.json").write_text(
        json.dumps(ranking, indent=2, ensure_ascii=False) + "\n"
    )

    names = [item["config"] for item in operator_ranking]
    operator = np.array([item["operator_completion_us"] for item in operator_ranking])
    average = np.array([item["average_fct_us"] for item in operator_ranking])
    affected = np.array([item["affected_pair_average_fct_us"] for item in operator_ranking])
    normal = np.array([item["normal_flows_average_fct_us"] for item in operator_ranking])
    colors = ["#2CA02C" if name == names[0] else "#2878B5" for name in names]

    fig, axes = plt.subplots(2, 2, figsize=(15, 10))
    y = np.arange(len(names))
    axes[0, 0].barh(y, operator, color=colors)
    axes[0, 0].set_yticks(y, names)
    axes[0, 0].invert_yaxis()
    axes[0, 0].set_xlabel("Operator completion (us)")
    axes[0, 0].set_title("All configurations, ranked")
    axes[0, 0].grid(axis="x", alpha=0.25)
    for idx, value in enumerate(operator):
        axes[0, 0].text(value + 12, idx, f"{value:.2f}", va="center", fontsize=8)

    tuned_mask = operator < 2400
    tuned_names = [name for name, keep in zip(names, tuned_mask) if keep]
    tuned_operator = operator[tuned_mask]
    tuned_colors = [color for color, keep in zip(colors, tuned_mask) if keep]
    tuned_y = np.arange(len(tuned_names))
    axes[0, 1].barh(tuned_y, tuned_operator, color=tuned_colors)
    axes[0, 1].set_yticks(tuned_y, tuned_names)
    axes[0, 1].invert_yaxis()
    axes[0, 1].set_xlim(min(tuned_operator) - 10, max(tuned_operator) + 15)
    axes[0, 1].set_xlabel("Operator completion (us)")
    axes[0, 1].set_title("Tuned configurations (zoom)")
    axes[0, 1].grid(axis="x", alpha=0.25)
    for idx, value in enumerate(tuned_operator):
        axes[0, 1].text(value + 1, idx, f"{value:.2f}", va="center", fontsize=8)

    width = 0.38
    axes[1, 0].bar(y - width / 2, normal, width, label="70 normal flows")
    axes[1, 0].bar(y + width / 2, affected, width, label="lane-down pair")
    axes[1, 0].set_xticks(y, names, rotation=45, ha="right")
    axes[1, 0].set_ylabel("Average FCT (us)")
    axes[1, 0].set_title("Normal flows vs lane-down pair")
    axes[1, 0].grid(axis="y", alpha=0.25)
    axes[1, 0].legend()

    axes[1, 1].scatter(average, operator, c=colors, s=65)
    for name, avg, op in zip(names, average, operator):
        axes[1, 1].annotate(name, (avg, op), xytext=(4, 3), textcoords="offset points", fontsize=8)
    axes[1, 1].set_xlabel("Average FCT (us)")
    axes[1, 1].set_ylabel("Operator completion (us)")
    axes[1, 1].set_title("Average/straggler trade-off")
    axes[1, 1].grid(alpha=0.25)

    fig.suptitle("test07/case08 CBFC parameter sweep (72 flows, 32 MTP threads)", fontsize=14)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(OUTPUT / "cbfc_parameter_ranking.png", dpi=180)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    snapshot_parser = subparsers.add_parser("snapshot")
    snapshot_parser.add_argument("--label", required=True)
    snapshot_parser.add_argument("--credit-cells", type=int, required=True)
    snapshot_parser.add_argument("--return-threshold-cells", type=int, required=True)
    subparsers.add_parser("compare")
    subparsers.add_parser("rank-sweep")
    args = parser.parse_args()
    if args.command == "snapshot":
        snapshot(args.label, args.credit_cells, args.return_threshold_cells)
    elif args.command == "compare":
        compare()
    else:
        rank_sweep()


if __name__ == "__main__":
    main()
