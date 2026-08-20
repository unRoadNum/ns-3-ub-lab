#!/usr/bin/env python3
"""Extract the packet metrics used by the test92 before/after comparison."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path


HEADER_RE = re.compile(
    r"Uid:(?P<uid>\d+) Psn:(?P<psn>\d+) Src:(?P<src>\d+) Dst:(?P<dst>\d+) "
    r"SrcTpn:(?P<src_tpn>\d+) DstTpn:(?P<dst_tpn>\d+) Type:(?P<type>\S+) "
    r"Size:(?P<size>\d+) TaskId:(?P<task>\d+)"
)
SWITCH_RE = re.compile(r"\[\s*(\d+)\s*\]\[\s*(\d+)\s*\]\[\s*(\d+)\s*\]")
TIME_RE = re.compile(r"\[\s*(\d+)\s*\]")


def parse_trace(path: Path) -> list[dict[str, object]]:
    packets: list[dict[str, object]] = []
    with path.open(encoding="utf-8") as stream:
        while header := stream.readline():
            header = header.strip()
            if not header:
                continue
            match = HEADER_RE.fullmatch(header)
            if match is None:
                raise ValueError(f"Unexpected header in {path}: {header}")
            route = stream.readline().strip()
            timestamp_line = stream.readline().strip()
            timestamps = [int(value) for value in TIME_RE.findall(timestamp_line)]
            if len(timestamps) < 2:
                raise ValueError(f"Missing timestamps for UID {match['uid']} in {path}")
            switches = {
                int(node): (int(in_port), int(out_port))
                for in_port, node, out_port in SWITCH_RE.findall(route)
            }
            packet: dict[str, object] = {
                key: int(value) if key not in {"type"} else value
                for key, value in match.groupdict().items()
            }
            packet.update(
                {
                    "first_ns": timestamps[0],
                    "last_ns": timestamps[-1],
                    "delay_ns": timestamps[-1] - timestamps[0],
                    "switches": switches,
                }
            )
            packets.append(packet)
    return packets


def summarize(packets: list[dict[str, object]], data_task: int, ack_task: int) -> dict[str, object]:
    data = [packet for packet in packets if packet["task"] == data_task and packet["size"] == 4096]
    transaction_acks = [
        packet for packet in packets if packet["task"] == ack_task and packet["size"] == 1
    ]
    data.sort(key=lambda packet: (packet["first_ns"], packet["uid"]))
    transaction_acks.sort(key=lambda packet: (packet["first_ns"], packet["uid"]))

    gaps_ns = [
        current["first_ns"] - previous["first_ns"]
        for previous, current in zip(data, data[1:])
    ]
    switch_1368_ingress = Counter(
        packet["switches"][1368][0] for packet in data if 1368 in packet["switches"]
    )
    switch_1368_egress = Counter(
        packet["switches"][1368][1] for packet in data if 1368 in packet["switches"]
    )
    slow_lane = [
        packet for packet in data if packet["switches"].get(1368, (None, None))[0] == 1
    ]
    normal_lane = [
        packet for packet in data if packet["switches"].get(1368, (None, None))[0] != 1
    ]

    def mean(values: list[int]) -> float | None:
        return sum(values) / len(values) if values else None

    return {
        "data_task": data_task,
        "data_packet_count": len(data),
        "data_tpn_pairs": {
            f"{src_tpn}->{dst_tpn}": count
            for (src_tpn, dst_tpn), count in sorted(
                Counter((packet["src_tpn"], packet["dst_tpn"]) for packet in data).items()
            )
        },
        "data_first_send_us": data[0]["first_ns"] / 1000 if data else None,
        "data_last_send_us": data[-1]["first_ns"] / 1000 if data else None,
        "data_last_arrival_us": max(packet["last_ns"] for packet in data) / 1000 if data else None,
        "data_send_span_us": (data[-1]["first_ns"] - data[0]["first_ns"]) / 1000 if data else None,
        "data_sender_gaps_over_1us": sum(gap > 1000 for gap in gaps_ns),
        "data_max_sender_gap_us": max(gaps_ns) / 1000 if gaps_ns else None,
        "switch_1368_ingress_packets": dict(sorted(switch_1368_ingress.items())),
        "switch_1368_egress_packets": dict(sorted(switch_1368_egress.items())),
        "slow_ingress_1_mean_delay_us": mean([packet["delay_ns"] for packet in slow_lane]) / 1000
        if slow_lane
        else None,
        "slow_ingress_1_max_delay_us": max(packet["delay_ns"] for packet in slow_lane) / 1000
        if slow_lane
        else None,
        "other_ingress_mean_delay_us": mean([packet["delay_ns"] for packet in normal_lane]) / 1000
        if normal_lane
        else None,
        "transaction_ack_task": ack_task,
        "transaction_ack_count": len(transaction_acks),
        "transaction_ack_tpn_pairs": {
            f"{src_tpn}->{dst_tpn}": count
            for (src_tpn, dst_tpn), count in sorted(
                Counter(
                    (packet["src_tpn"], packet["dst_tpn"])
                    for packet in transaction_acks
                ).items()
            )
        },
        "transaction_ack_first_send_us": transaction_acks[0]["first_ns"] / 1000
        if transaction_acks
        else None,
        "transaction_ack_last_send_us": transaction_acks[-1]["first_ns"] / 1000
        if transaction_acks
        else None,
        "transaction_ack_last_arrival_us": max(packet["last_ns"] for packet in transaction_acks) / 1000
        if transaction_acks
        else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runlog", type=Path)
    args = parser.parse_args()
    node_0 = parse_trace(args.runlog / "AllPacketTrace_PKT_node_0.tr")
    node_72 = parse_trace(args.runlog / "AllPacketTrace_PKT_node_72.tr")
    result = {
        "node_0_data_task_0_ack_task_1": summarize(node_0, data_task=0, ack_task=1),
        "node_72_data_task_1_ack_task_0": summarize(node_72, data_task=1, ack_task=0),
    }
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
