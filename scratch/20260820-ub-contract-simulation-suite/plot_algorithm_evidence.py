#!/usr/bin/env python3
"""Render auditable algorithm evidence figures from the successful raw traces."""

from __future__ import annotations

import bisect
import csv
import math
import re
from collections import defaultdict
from pathlib import Path
from typing import Iterable

import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results" / "04-network-algorithms"
CASES = ROOT / "cases" / "04-network-algorithms"
COLORS = ["#0072B2", "#D55E00", "#009E73", "#CC79A7"]
TIME_RE = re.compile(r"^\[([0-9.]+)us\]\s+(.*)$")
NUMBER_RE = r"([-+]?[0-9]+(?:\.[0-9]+)?)"


class EvidenceRows:
    """Collect every plotted series in one unit-explicit, tidy CSV."""

    def __init__(self) -> None:
        self.rows: list[dict[str, str]] = []

    def add(
        self,
        series: str,
        points: Iterable[tuple[float, float]],
        unit: str,
        source_trace: str,
        event: str = "",
    ) -> None:
        for time_us, value in points:
            self.rows.append(
                {
                    "series": series,
                    "time_us": f"{time_us:.6f}",
                    "value": f"{value:.9g}",
                    "unit": unit,
                    "source_trace": source_trace,
                    "event": event,
                }
            )

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as output:
            writer = csv.DictWriter(
                output,
                fieldnames=["series", "time_us", "value", "unit", "source_trace", "event"],
            )
            writer.writeheader()
            writer.writerows(self.rows)


def read_trace(path: Path) -> list[tuple[float, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"required raw trace is absent: {path}")
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = TIME_RE.match(line)
        if match:
            events.append((float(match.group(1)), match.group(2)))
    if not events:
        raise ValueError(f"required raw trace has no timestamped events: {path}")
    return events


def number(message: str, key: str) -> float | None:
    match = re.search(rf"\b{re.escape(key)}:\s*{NUMBER_RE}", message)
    return float(match.group(1)) if match else None


def event_name(message: str, prefix: str) -> str:
    match = re.match(rf"{re.escape(prefix)}\s+([A-Z_]+)", message)
    return match.group(1) if match else "UNKNOWN"


def state_events(events: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
    """Keep the final value at a repeated timestamp for valid post-step rendering."""
    output: list[tuple[float, float]] = []
    for time_us, value in sorted(events):
        if output and time_us == output[-1][0]:
            output[-1] = (time_us, value)
        else:
            output.append((time_us, value))
    return output


def tx_throughput(events: Iterable[tuple[float, str]], rate_bps: float) -> list[tuple[float, float]]:
    """Calculate 1us Tx throughput bins by apportioning each serialized packet."""
    tx = []
    for time_us, message in events:
        if not message.startswith("Port Tx"):
            continue
        packet_size = number(message, "PacketSize")
        if packet_size is not None:
            tx.append((time_us, packet_size))
    if not tx:
        raise ValueError("PortTrace contains no Port Tx packet bytes")
    first_time = min(time_us for time_us, _ in tx)
    last_time = max(time_us + packet_size * 8e6 / rate_bps for time_us, packet_size in tx)
    first_bin = math.floor(first_time)
    last_bin = math.ceil(last_time) - 1
    byte_bins: dict[int, float] = defaultdict(float)
    for time_us, packet_size in tx:
        transmit_end = time_us + packet_size * 8e6 / rate_bps
        first_packet_bin = math.floor(time_us)
        last_packet_bin = math.ceil(transmit_end) - 1
        for bin_start in range(first_packet_bin, last_packet_bin + 1):
            overlap_us = min(transmit_end, bin_start + 1.0) - max(time_us, float(bin_start))
            if overlap_us > 0:
                byte_bins[bin_start] += packet_size * overlap_us / (transmit_end - time_us)
    # Keep the display coordinate inside the raw trace even when its first or
    # final partial bin has no geometric center inside the observed range.
    return [
        (min(max(bin_start + 0.5, first_time), last_time), byte_bins[bin_start] * 8 / 1000)
        for bin_start in range(first_bin, last_bin + 1)
    ]


def display_mean(points: list[tuple[float, float]], max_points: int = 600) -> tuple[list[tuple[float, float]], int]:
    """Downsample a dense 1us series into contiguous display means only."""
    width = max(1, math.ceil(len(points) / max_points))
    if width == 1:
        return points, width
    output = []
    for start in range(0, len(points), width):
        bucket = points[start : start + width]
        output.append(
            (
                sum(time_us for time_us, _ in bucket) / len(bucket),
                sum(value for _, value in bucket) / len(bucket),
            )
        )
    return output, width


def display_state(points: list[tuple[float, float]], max_points: int = 600) -> tuple[list[tuple[float, float]], int]:
    """Keep the final event in each display bucket for a sparse step series."""
    width = max(1, math.ceil(len(points) / max_points))
    if width == 1:
        return points, width
    output = [points[index] for index in range(width - 1, len(points), width)]
    if output[-1] != points[-1]:
        output.append(points[-1])
    return output, width


def display_events(points: list[tuple[float, float]], max_points: int = 600) -> tuple[list[tuple[float, float]], int]:
    """Use regularly spaced representative event markers while retaining all CSV rows."""
    width = max(1, math.ceil(len(points) / max_points))
    if width == 1:
        return points, width
    output = points[::width]
    if output[-1] != points[-1]:
        output.append(points[-1])
    return output, width


def time_weighted_rolling_mean(events: list[tuple[float, float]], window_us: float) -> list[tuple[float, float]]:
    """Compute a rolling mean over a piecewise-constant queue trace."""
    points = state_events(events)
    times = [time_us for time_us, _ in points]
    values = [value for _, value in points]
    prefix = [0.0] * len(points)
    for index in range(1, len(points)):
        prefix[index] = prefix[index - 1] + values[index - 1] * (times[index] - times[index - 1])

    def integral_at(time_us: float) -> float:
        if time_us <= times[0]:
            return 0.0
        index = bisect.bisect_right(times, time_us) - 1
        return prefix[index] + values[index] * (time_us - times[index])

    output = []
    for time_us in times:
        start = max(times[0], time_us - window_us)
        duration = time_us - start
        output.append((time_us, values[0] if duration == 0 else (integral_at(time_us) - integral_at(start)) / duration))
    return output


def attribute(case: Path, key: str) -> float:
    pattern = re.compile(rf"::{re.escape(key)}\s+\"{NUMBER_RE}\"")
    match = pattern.search((case / "network_attribute.txt").read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"{key} missing from {case / 'network_attribute.txt'}")
    return float(match.group(1))


def port_rate_bps(case: Path) -> float:
    pattern = re.compile(r'::UbDataRate\s+"([0-9]+)bps"')
    match = pattern.search((case / "network_attribute.txt").read_text(encoding="utf-8"))
    if not match:
        raise ValueError(f"UbDataRate missing from {case / 'network_attribute.txt'}")
    return float(match.group(1))


def task_makespan(case: Path) -> float:
    path = case / "output" / "task_statistics.csv"
    with path.open(newline="", encoding="utf-8") as source:
        rows = csv.DictReader(source)
        return max(float(row["taskCompletesTime(us)"]) for row in rows)


def task_throughputs(case: Path) -> dict[int, float]:
    path = case / "output" / "task_statistics.csv"
    with path.open(newline="", encoding="utf-8") as source:
        return {
            int(row["taskId"]): float(row["taskThroughput(Gbps)"])
            for row in csv.DictReader(source)
        }


def plot_step(axis, points, label, color, linestyle="-", linewidth=1.3, alpha=1.0):
    axis.step(
        [time_us for time_us, _ in points],
        [value for _, value in points],
        where="post",
        label=label,
        color=color,
        linestyle=linestyle,
        linewidth=linewidth,
        alpha=alpha,
    )


def plot_throughput(axis, points, label, color, alpha=1.0):
    axis.plot(
        [time_us for time_us, _ in points],
        [value for _, value in points],
        label=label,
        color=color,
        linewidth=1.0,
        alpha=alpha,
    )


def render_throughput(axis, rows, series, raw, source_trace, label, color):
    """Plot a compact view while exporting both complete bins and display means."""
    displayed, width = display_mean(raw)
    display_label = label if width == 1 else f"{label} ({width}us mean)"
    plot_throughput(axis, displayed, display_label, color)
    rows.add(series, raw, "Gbps", source_trace)
    if width > 1:
        rows.add(
            f"{series}_display_mean",
            displayed,
            "Gbps",
            source_trace,
            f"{width}us mean from 1us bins",
        )
    return displayed, width


def finish_figure(figure, axes, output: Path, x_limits: tuple[float, float]) -> None:
    for axis in axes:
        axis.set_xlim(*x_limits)
        axis.grid(axis="y", color="#d9d9d9", linewidth=0.6)
        axis.spines[["top", "right"]].set_visible(False)
    axes[-1].set_xlabel("Simulation time (us)")
    output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output.with_suffix(".png"), dpi=180, bbox_inches="tight")
    figure.savefig(output.with_suffix(".pdf"), bbox_inches="tight")
    plt.close(figure)


def dcqcn() -> None:
    name = "transport-dcqcn"
    parsed = RESULTS / "transport-layer/congestion-control" / name / "parsed"
    output_root = RESULTS / "transport-layer/congestion-control" / name
    case = CASES / "transport-layer/congestion-control" / name
    rows = EvidenceRows()
    figure, axes = plt.subplots(4, 1, figsize=(14, 13), sharex=True, layout="constrained")
    all_times: list[float] = []
    sender_current: dict[int, list[tuple[float, float]]] = {}
    sender_rate_cuts: dict[int, list[tuple[float, float]]] = {}
    rate_bps = port_rate_bps(case)
    makespan = task_makespan(case)
    task_rates = task_throughputs(case)

    for flow in range(4):
        port_path = parsed / f"PortTrace_node_{flow}_port_0.tr"
        throughput = [point for point in tx_throughput(read_trace(port_path), rate_bps) if point[0] <= makespan]
        render_throughput(
            axes[0], rows, f"flow_{flow}_source_tx_throughput", throughput, port_path.name, f"NPU {flow} source Tx", COLORS[flow]
        )
        axes[0].axhline(task_rates[flow], color=COLORS[flow], linestyle=":", linewidth=0.9, alpha=0.8, label=f"NPU {flow} task avg {task_rates[flow]:.1f} Gbps")
        all_times.extend(time_us for time_us, _ in throughput)

        sender_path = parsed / f"DcqcnSenderTrace_node_{flow}_tpn_0.tr"
        sender = read_trace(sender_path)
        current = state_events((time_us, number(message, "currentRateBps")) for time_us, message in sender if number(message, "currentRateBps") is not None)
        target = state_events((time_us, number(message, "targetRateBps")) for time_us, message in sender if number(message, "targetRateBps") is not None)
        plot_step(axes[1], [(time_us, value / 1e9) for time_us, value in current], f"NPU {flow} current", COLORS[flow])
        plot_step(axes[1], [(time_us, value / 1e9) for time_us, value in target], f"NPU {flow} target", COLORS[flow], linestyle="--", alpha=0.75)
        rows.add(f"flow_{flow}_current_rate", current, "bps", sender_path.name)
        rows.add(f"flow_{flow}_target_rate", target, "bps", sender_path.name)
        rate_cuts = [(time_us, 1.0) for time_us, message in sender if event_name(message, "DCQCN SENDER") == "CNP_RATE_CUT"]
        recoveries = [(time_us, 1.0) for time_us, message in sender if event_name(message, "DCQCN SENDER") in {"TIMER_RECOVERY", "BYTE_RECOVERY"}]
        axes[1].scatter([time_us for time_us, _ in rate_cuts], [0.98] * len(rate_cuts), marker="v", s=9, color=COLORS[flow], transform=axes[1].get_xaxis_transform(), label=f"NPU {flow} rate cut")
        axes[1].scatter([time_us for time_us, _ in recoveries], [0.92] * len(recoveries), marker="^", s=7, color=COLORS[flow], alpha=0.45, transform=axes[1].get_xaxis_transform(), label=f"NPU {flow} recovery")
        rows.add(f"flow_{flow}_cnp_rate_cut", rate_cuts, "event", sender_path.name, "CNP_RATE_CUT")
        rows.add(f"flow_{flow}_recovery", recoveries, "event", sender_path.name, "RECOVERY")
        sender_current[flow] = current
        sender_rate_cuts[flow] = rate_cuts
        all_times.extend(time_us for time_us, _ in current)

    switch_port_path = parsed / "PortTrace_node_17_port_0.tr"
    switch_tx = [point for point in tx_throughput(read_trace(switch_port_path), rate_bps) if point[0] <= makespan]
    render_throughput(axes[2], rows, "leaf17_port0_tx_throughput", switch_tx, switch_port_path.name, "Leaf 17 port 0 Tx", "#000000")
    all_times.extend(time_us for time_us, _ in switch_tx)

    queue_path = parsed / "QueueTrace_node_17_port_0.tr"
    queue = state_events((time_us, number(message, "totalBytes")) for time_us, message in read_trace(queue_path) if number(message, "totalBytes") is not None)
    queue_display, queue_width = display_state(queue)
    queue_label = "totalBytes"
    if queue_width > 1:
        queue_label += f" ({queue_width}-event sample)"
    plot_step(axes[3], queue_display, queue_label, "#333333")
    rows.add("leaf17_port0_total_bytes", queue, "bytes", queue_path.name)
    if queue_width > 1:
        rows.add(
            "leaf17_port0_total_bytes_display_sample",
            queue_display,
            "bytes",
            queue_path.name,
            f"final state of each {queue_width}-event display bucket",
        )
    kmin = attribute(case, "KminBytes")
    kmax = attribute(case, "KmaxBytes")
    axes[3].axhline(kmin, color="#E69F00", linestyle="--", label=f"KminBytes = {kmin:.0f} B")
    axes[3].axhline(kmax, color="#56B4E9", linestyle="--", label=f"KmaxBytes = {kmax:.0f} B")
    rows.add("KminBytes", [(queue[0][0], kmin), (queue[-1][0], kmin)], "bytes", "network_attribute.txt")
    rows.add("KmaxBytes", [(queue[0][0], kmax), (queue[-1][0], kmax)], "bytes", "network_attribute.txt")
    all_times.extend(time_us for time_us, _ in queue)

    mark_path = parsed / "DcqcnMarkTrace_node_17_port_0.tr"
    marks = read_trace(mark_path)
    cnp_by_flow: dict[int, tuple[Path, list[tuple[float, str]]]] = {}
    for flow in range(4):
        cnp_path = parsed / f"DcqcnCnpTrace_node_{flow}_tpn_0.tr"
        cnp_by_flow[flow] = (cnp_path, read_trace(cnp_path))
    first_mark = marks[0][0]
    first_cnp = min(events[0][0] for _, events in cnp_by_flow.values())
    for axis in axes:
        axis.axvline(first_mark, color="#E69F00", linewidth=1.0, alpha=0.8)
        axis.axvline(first_cnp, color="#000000", linewidth=1.0, linestyle=":", alpha=0.8)
    axes[0].text(first_mark, 0.97, "first MARK", rotation=90, va="top", ha="right", transform=axes[0].get_xaxis_transform(), color="#8A5A00")
    axes[0].text(first_cnp, 0.97, "first CNP RX", rotation=90, va="top", ha="left", transform=axes[0].get_xaxis_transform())
    rows.add("dcqcn_mark", [(time_us, 1.0) for time_us, _ in marks], "event", mark_path.name, "MARK")
    for flow, (cnp_path, cnp) in cnp_by_flow.items():
        rows.add(f"flow_{flow}_dcqcn_cnp_rx", [(time_us, 1.0) for time_us, _ in cnp], "event", cnp_path.name, "CNP_RX")

    # The full 12ms trace proves completion, while this inset makes the initial
    # feedback ordering legible at the microsecond scale.
    inset = axes[1].inset_axes([0.05, 0.08, 0.30, 0.42])
    for flow in range(4):
        current = [(time_us, value / 1e9) for time_us, value in sender_current[flow] if time_us <= 300.0]
        plot_step(inset, current, f"NPU {flow}", COLORS[flow], linewidth=0.9)
        cuts = sender_rate_cuts[flow]
        inset.scatter([time_us for time_us, _ in cuts if time_us <= 300.0], [98.0] * sum(time_us <= 300.0 for time_us, _ in cuts), marker="v", s=10, color=COLORS[flow])
    inset.axvline(first_mark, color="#E69F00", linewidth=0.9)
    inset.axvline(first_cnp, color="#000000", linewidth=0.9, linestyle=":")
    inset.set_xlim(0.0, 300.0)
    inset.set_ylim(0.0, 105.0)
    inset.set_title("Initial feedback sequence", fontsize=7)
    inset.tick_params(labelsize=6)
    inset.grid(axis="y", color="#dddddd", linewidth=0.4)

    axes[0].set_ylabel("Source Tx (Gbps)")
    axes[1].set_ylabel("Sender rate (Gbps)")
    axes[2].set_ylabel("Leaf Tx (Gbps)")
    axes[3].set_ylabel("Queue (bytes)")
    for axis in axes:
        axis.legend(ncol=2, fontsize=7, loc="upper right")
    finish_figure(figure, axes, output_root / "figures" / "transport-dcqcn-evidence", (0.0, makespan))
    rows.write(output_root / "derived" / "transport-dcqcn-timeseries.csv")


def caqm() -> None:
    name = "transport-caqm"
    parsed = RESULTS / "transport-layer/congestion-control" / name / "parsed"
    output_root = RESULTS / "transport-layer/congestion-control" / name
    case = CASES / "transport-layer/congestion-control" / name
    rows = EvidenceRows()
    figure, axes = plt.subplots(4, 1, figsize=(14, 13), sharex=True, layout="constrained")
    all_times: list[float] = []
    rate_bps = port_rate_bps(case)
    makespan = task_makespan(case)
    task_rates = task_throughputs(case)

    queue_path = parsed / "QueueTrace_node_17_port_0.tr"
    queue = state_events((time_us, number(message, "totalBytes")) for time_us, message in read_trace(queue_path) if number(message, "totalBytes") is not None)
    queue = [point for point in queue if point[0] <= makespan]
    rolling = time_weighted_rolling_mean(queue, 5.0)
    plot_step(axes[0], queue, "raw totalBytes", "#999999", linewidth=0.7, alpha=0.5)
    axes[0].plot([time_us for time_us, _ in rolling], [value for _, value in rolling], color="#000000", linewidth=1.3, label="5us time-weighted mean")
    target = attribute(case, "UbCaqmQt")
    axes[0].axhline(target, color="#D55E00", linestyle="--", label=f"UbCaqmQt = {target:.0f} B")
    rows.add("leaf17_port0_total_bytes", queue, "bytes", queue_path.name)
    rows.add("leaf17_port0_total_bytes_5us_mean", rolling, "bytes", queue_path.name)
    rows.add("UbCaqmQt", [(queue[0][0], target), (queue[-1][0], target)], "bytes", "network_attribute.txt")
    all_times.extend(time_us for time_us, _ in queue)

    for flow in range(4):
        sender_path = parsed / f"CaqmSenderTrace_node_{flow}_tpn_0.tr"
        sender = read_trace(sender_path)
        cwnd = state_events((time_us, number(message, "cwnd")) for time_us, message in sender if number(message, "cwnd") is not None)
        inflight = state_events((time_us, number(message, "inFlight")) for time_us, message in sender if number(message, "inFlight") is not None)
        plot_step(axes[1], cwnd, f"NPU {flow} cwnd", COLORS[flow])
        plot_step(axes[1], inflight, f"NPU {flow} inFlight", COLORS[flow], linestyle="--", alpha=0.75)
        rows.add(f"flow_{flow}_cwnd", cwnd, "bytes", sender_path.name)
        rows.add(f"flow_{flow}_inflight", inflight, "bytes", sender_path.name)
        all_times.extend(time_us for time_us, _ in cwnd)

        ack_path = parsed / f"CaqmAckTrace_node_{flow}_tpn_0.tr"
        acknowledgements = read_trace(ack_path)
        ack_times = [(time_us, 1.0) for time_us, _ in acknowledgements]
        axes[1].scatter([time_us for time_us, _ in ack_times], [0.04] * len(ack_times), marker="|", s=8, color=COLORS[flow], alpha=0.18, transform=axes[1].get_xaxis_transform())
        rows.add(f"flow_{flow}_caqm_ack", ack_times, "event", ack_path.name, "ACK")

        port_path = parsed / f"PortTrace_node_{flow}_port_0.tr"
        throughput = [point for point in tx_throughput(read_trace(port_path), rate_bps) if point[0] <= makespan]
        render_throughput(
            axes[2], rows, f"flow_{flow}_source_tx_throughput", throughput, port_path.name, f"NPU {flow} source Tx", COLORS[flow]
        )
        axes[2].axhline(task_rates[flow], color=COLORS[flow], linestyle=":", linewidth=0.9, alpha=0.8, label=f"NPU {flow} task avg {task_rates[flow]:.1f} Gbps")
        all_times.extend(time_us for time_us, _ in throughput)

    switch_path = parsed / "PortTrace_node_17_port_0.tr"
    switch_tx = [point for point in tx_throughput(read_trace(switch_path), rate_bps) if point[0] <= makespan]
    render_throughput(axes[3], rows, "leaf17_port0_tx_throughput", switch_tx, switch_path.name, "Leaf 17 port 0 Tx", "#000000")
    all_times.extend(time_us for time_us, _ in switch_tx)

    x_limits = (0.0, makespan)
    intervals = [(0.0, 150.0, "startup and overshoot", "#F4A261"), (150.0, 1100.0, "four-flow regulation", "#8AB17D"), (1180.0, x_limits[1], "completion and drain", "#9AA0A6")]
    for start, end, label, color in intervals:
        if end > x_limits[0] and start < x_limits[1]:
            for axis in axes:
                axis.axvspan(max(start, x_limits[0]), min(end, x_limits[1]), color=color, alpha=0.10)
            axes[0].text(max(start, x_limits[0]) + 4, 0.95, label, transform=axes[0].get_xaxis_transform(), va="top", fontsize=8)

    axes[0].set_ylabel("Queue (bytes)")
    axes[1].set_ylabel("Window (bytes)")
    axes[2].set_ylabel("Source Tx (Gbps)")
    axes[3].set_ylabel("Leaf Tx (Gbps)")
    for axis in axes:
        axis.legend(ncol=2, fontsize=7, loc="upper right")
    finish_figure(figure, axes, output_root / "figures" / "transport-caqm-evidence", x_limits)
    rows.write(output_root / "derived" / "transport-caqm-timeseries.csv")


def pfc() -> None:
    name = "datalink-pfc"
    parsed = RESULTS / "data-link-layer/flow-control" / name / "parsed"
    output_root = RESULTS / "data-link-layer/flow-control" / name
    case = CASES / "data-link-layer/flow-control" / name
    rows = EvidenceRows()
    figure, axes = plt.subplots(3, 1, figsize=(14, 11), sharex=True, layout="constrained")
    all_times: list[float] = []
    rate_bps = port_rate_bps(case)
    makespan = task_makespan(case)

    port_path = parsed / "PortTrace_node_17_port_0.tr"
    switch_tx = [point for point in tx_throughput(read_trace(port_path), rate_bps) if point[0] <= makespan]
    render_throughput(axes[0], rows, "leaf17_port0_tx_throughput", switch_tx, port_path.name, "Leaf 17 port 0 Tx", "#000000")
    all_times.extend(time_us for time_us, _ in switch_tx)
    up = attribute(case, "PfcUpThld")
    low = attribute(case, "PfcLowThld")

    for index, port in enumerate((4, 6, 7)):
        queue_path = parsed / f"QueueTrace_node_17_port_{port}.tr"
        queue = state_events(
            (time_us, number(message, "bytes"))
            for time_us, message in read_trace(queue_path)
            if "source: ingress" in message and number(message, "priority") == 7 and number(message, "bytes") is not None
        )
        if not queue:
            raise ValueError(f"no priority-7 ingress queue observations in {queue_path}")
        plot_step(axes[1], queue, f"Ingress port {port}", COLORS[index])
        rows.add(f"ingress_port_{port}_priority7_bytes", queue, "bytes", queue_path.name)
        all_times.extend(time_us for time_us, _ in queue)

        pfc_path = parsed / f"PfcTrace_node_17_port_{port}.tr"
        pfc_events = read_trace(pfc_path)
        states = []
        pauses = []
        resumes = []
        for time_us, message in pfc_events:
            event = event_name(message, "PFC")
            ingress_bytes = number(message, "ingressBytes")
            if event == "PAUSE":
                states.append((time_us, 1.0))
                pauses.append((time_us, ingress_bytes if ingress_bytes is not None else 0.0))
            elif event == "RESUME":
                states.append((time_us, 0.0))
                resumes.append((time_us, ingress_bytes if ingress_bytes is not None else 0.0))
        plot_step(axes[2], states, f"Ingress port {port}", COLORS[index])
        axes[1].scatter([time_us for time_us, _ in pauses], [value for _, value in pauses], marker="v", s=10, color=COLORS[index])
        axes[1].scatter([time_us for time_us, _ in resumes], [value for _, value in resumes], marker="^", s=10, color=COLORS[index])
        rows.add(f"ingress_port_{port}_pfc_paused", states, "boolean", pfc_path.name)
        rows.add(f"ingress_port_{port}_pfc_pause", pauses, "bytes", pfc_path.name, "PAUSE")
        rows.add(f"ingress_port_{port}_pfc_resume", resumes, "bytes", pfc_path.name, "RESUME")
        all_times.extend(time_us for time_us, _ in states)

    axes[1].axhline(up, color="#D55E00", linestyle="--", label=f"PfcUpThld = {up:.0f} B")
    axes[1].axhline(low, color="#0072B2", linestyle="--", label=f"PfcLowThld = {low:.0f} B")
    queue_start, queue_end = min(all_times), max(all_times)
    rows.add("PfcUpThld", [(queue_start, up), (queue_end, up)], "bytes", "network_attribute.txt")
    rows.add("PfcLowThld", [(queue_start, low), (queue_end, low)], "bytes", "network_attribute.txt")
    axes[0].set_ylabel("Leaf Tx (Gbps)")
    axes[1].set_ylabel("P7 ingress (bytes)")
    axes[2].set_ylabel("Paused state")
    axes[2].set_yticks([0, 1], ["running", "paused"])
    for axis in axes:
        axis.legend(ncol=2, fontsize=8, loc="upper right")
    finish_figure(figure, axes, output_root / "figures" / "datalink-pfc-evidence", (0.0, makespan))
    rows.write(output_root / "derived" / "datalink-pfc-timeseries.csv")


def cbfc() -> None:
    name = "datalink-cbfc"
    parsed = RESULTS / "data-link-layer/flow-control" / name / "parsed"
    output_root = RESULTS / "data-link-layer/flow-control" / name
    case = CASES / "data-link-layer/flow-control" / name
    rows = EvidenceRows()
    figure, axes = plt.subplots(4, 1, figsize=(14, 12), sharex=True, layout="constrained")
    all_times: list[float] = []
    rate_bps = port_rate_bps(case)
    makespan = task_makespan(case)

    port_path = parsed / "PortTrace_node_17_port_0.tr"
    switch_tx = [point for point in tx_throughput(read_trace(port_path), rate_bps) if point[0] <= makespan]
    render_throughput(axes[0], rows, "leaf17_port0_tx_throughput", switch_tx, port_path.name, "Leaf 17 port 0 Tx", "#000000")
    all_times.extend(time_us for time_us, _ in switch_tx)

    cbfc_path = parsed / "CbfcTrace_node_17_port_0.tr"
    events = read_trace(cbfc_path)
    credits = []
    deltas: dict[str, list[tuple[float, float]]] = defaultdict(list)
    returns: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for time_us, message in events:
        kind = event_name(message, "CBFC")
        # CREDIT_RESTORE carries a 16-priority vector rather than one priority field.
        # This case has only priority-7 workload, so its nonzero vector lane is the
        # returned credit evidence for the plotted priority-7 stream.
        if kind == "CREDIT_RESTORE":
            returns["CREDIT_RESTORE"].append((time_us, 1.0))
        elif "PIGGYBACK" in message:
            returns["piggyback"].append((time_us, 1.0))
        elif "EXPLICIT" in message:
            returns["explicit control return"].append((time_us, 1.0))
        if number(message, "priority") != 7:
            continue
        value = number(message, "availableCredits")
        delta = number(message, "deltaCredits")
        if value is not None:
            credits.append((time_us, value))
        if delta is not None:
            deltas["consume" if delta < 0 else "restore"].append((time_us, delta))
    credits = state_events(credits)
    credit_display, credit_width = display_state(credits)
    credit_label = "availableCredits, priority 7"
    if credit_width > 1:
        credit_label += f" ({credit_width}-event sample)"
    plot_step(axes[1], credit_display, credit_label, "#0072B2")
    rows.add("priority7_available_credits", credits, "cells", cbfc_path.name)
    if credit_width > 1:
        rows.add(
            "priority7_available_credits_display_sample",
            credit_display,
            "cells",
            cbfc_path.name,
            f"final state of each {credit_width}-event display bucket",
        )
    initial = attribute(case, "CbfcInitCreditCell")
    axes[1].axhline(initial, color="#D55E00", linestyle="--", label=f"CbfcInitCreditCell = {initial:.0f}")
    rows.add("CbfcInitCreditCell", [(credits[0][0], initial), (credits[-1][0], initial)], "cells", "network_attribute.txt")
    all_times.extend(time_us for time_us, _ in credits)

    for label, color in (("consume", "#D55E00"), ("restore", "#009E73")):
        points = deltas[label]
        displayed, width = display_events(points)
        display_label = label if width == 1 else f"{label} ({width}-event sample)"
        axes[2].scatter([time_us for time_us, _ in displayed], [value for _, value in displayed], s=5, color=color, alpha=0.45, label=display_label)
        rows.add(f"priority7_delta_credits_{label}", points, "cells", cbfc_path.name, label.upper())
        if width > 1:
            rows.add(
                f"priority7_delta_credits_{label}_display_sample",
                displayed,
                "cells",
                cbfc_path.name,
                f"every {width}th event display sample",
            )
    for index, (label, points) in enumerate(sorted(returns.items())):
        displayed, width = display_events(points)
        display_label = label if width == 1 else f"{label} ({width}-event sample)"
        axes[3].scatter([time_us for time_us, _ in displayed], [index] * len(displayed), s=5, alpha=0.45, label=display_label)
        rows.add(f"priority7_credit_return_{label.lower().replace(' ', '_')}", points, "event", cbfc_path.name, label)
        if width > 1:
            rows.add(
                f"priority7_credit_return_{label.lower().replace(' ', '_')}_display_sample",
                displayed,
                "event",
                cbfc_path.name,
                f"every {width}th event display sample",
            )
    if not returns:
        raise ValueError(f"no returned-credit events in {cbfc_path}")
    axes[3].set_yticks(range(len(returns)), list(sorted(returns)))
    axes[0].set_ylabel("Leaf Tx (Gbps)")
    axes[1].set_ylabel("Credits (cells)")
    axes[2].set_ylabel("deltaCredits (cells)")
    axes[3].set_ylabel("Return event")
    for axis in axes:
        axis.legend(ncol=2, fontsize=8, loc="upper right")
    finish_figure(figure, axes, output_root / "figures" / "datalink-cbfc-evidence", (0.0, makespan))
    rows.write(output_root / "derived" / "datalink-cbfc-timeseries.csv")


def main() -> None:
    plt.rcParams.update({"font.size": 9, "axes.labelsize": 9, "axes.titlesize": 10})
    dcqcn()
    caqm()
    pfc()
    cbfc()
    print("wrote DCQCN, CAQM, PFC, and CBFC evidence figures and derived CSV files")


if __name__ == "__main__":
    main()
