#!/usr/bin/env python3
"""Regression tests for Pod1D fault-case generation."""

from __future__ import annotations

import csv
import tempfile
import unittest
from pathlib import Path

from build_fault_cases import (
    HOST_L1_TARGET,
    LinkFaultTarget,
    apply_fault_link_down_preserving_ports,
    host_l1_target_for_case,
    parse_range,
)


def range_contains(value: str, target: int) -> bool:
    start, end = parse_range(value)
    return start <= target <= end


class HostL1LinkDownRouteTest(unittest.TestCase):
    def test_test06_uses_pp_bottleneck_host_l1_target(self) -> None:
        self.assertEqual(
            host_l1_target_for_case(Path("/tmp/test06_pp_send_recv")),
            LinkFaultTarget(
                node1=124,
                port1=0,
                node2=1392,
                port2=52,
                half_bandwidth="112Gbps",
            ),
        )

    def test_host_l1_link_down_remaps_failed_host_source_port_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp)
            (case_dir / "topology.csv").write_text(
                "\n".join(
                    [
                        "nodeId1,portId1,nodeId2,portId2,bandwidth,delay",
                        "0,0,1368,0,224Gbps,10ns",
                        "0,1,1369,0,224Gbps,10ns",
                        "1368,72,1824,0,448Gbps,150ns",
                        "1369,72,1824,1,448Gbps,150ns",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            (case_dir / "routing_table.csv").write_text(
                "\n".join(
                    [
                        "nodeId,dstNodeId,dstPortId,outPorts,metrics",
                        "0,1..71,0,0,2",
                        "144..215,0..71,0,0,4",
                        "1368,0,0,0,1",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            apply_fault_link_down_preserving_ports(case_dir, HOST_L1_TARGET)

            with (case_dir / "routing_table.csv").open("r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))

        source_route = [
            row
            for row in rows
            if row["nodeId"] == "0"
            and row["dstNodeId"] == "1..71"
            and row["dstPortId"] == "0"
        ]
        self.assertEqual(
            source_route,
            [
                {
                    "nodeId": "0",
                    "dstNodeId": "1..71",
                    "dstPortId": "0",
                    "outPorts": "1",
                    "metrics": "2",
                }
            ],
        )

        failed_destination_routes = [
            row
            for row in rows
            if range_contains(row["nodeId"], 144)
            and range_contains(row["dstNodeId"], 0)
            and row["dstPortId"] == "0"
        ]
        self.assertEqual(
            failed_destination_routes,
            [],
        )

    def test_host_l1_link_down_expands_live_host_destination_ports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp)
            (case_dir / "topology.csv").write_text(
                "\n".join(
                    [
                        "nodeId1,portId1,nodeId2,portId2,bandwidth,delay",
                        "0,0,1368,0,224Gbps,10ns",
                        "0,1,1369,0,224Gbps,10ns",
                        "1368,72,1824,0,448Gbps,150ns",
                        "1369,72,1824,1,448Gbps,150ns",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            (case_dir / "routing_table.csv").write_text(
                "\n".join(
                    [
                        "nodeId,dstNodeId,dstPortId,outPorts,metrics",
                        "144..145,0..2,0,7,4",
                        "144..145,0..2,1,8,4",
                        "1368,0,0,0,1",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            apply_fault_link_down_preserving_ports(case_dir, HOST_L1_TARGET)

            with (case_dir / "routing_table.csv").open("r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))

        live_host_port_rows = [
            row
            for row in rows
            if row["dstNodeId"] == "0" and row["dstPortId"] == "1"
        ]
        self.assertEqual(
            live_host_port_rows,
            [
                {
                    "nodeId": "144",
                    "dstNodeId": "0",
                    "dstPortId": "1",
                    "outPorts": "8",
                    "metrics": "4",
                },
                {
                    "nodeId": "145",
                    "dstNodeId": "0",
                    "dstPortId": "1",
                    "outPorts": "8",
                    "metrics": "4",
                },
                {
                    "nodeId": "1368",
                    "dstNodeId": "0",
                    "dstPortId": "1",
                    "outPorts": "72",
                    "metrics": "3",
                },
            ],
        )

        host_destination_range_rows = [
            row
            for row in rows
            if range_contains(row["dstNodeId"], 0)
            and (
                ".." in row["nodeId"]
                or ".." in row["dstNodeId"]
            )
        ]
        self.assertEqual(host_destination_range_rows, [])

    def test_custom_host_l1_link_down_remaps_failed_host_source_port_only(self) -> None:
        target = LinkFaultTarget(
            node1=124,
            port1=0,
            node2=1392,
            port2=52,
            half_bandwidth="112Gbps",
        )
        with tempfile.TemporaryDirectory() as tmp:
            case_dir = Path(tmp)
            (case_dir / "topology.csv").write_text(
                "\n".join(
                    [
                        "nodeId1,portId1,nodeId2,portId2,bandwidth,delay",
                        "124,0,1392,52,224Gbps,10ns",
                        "124,1,1393,52,224Gbps,10ns",
                        "1392,72,1824,0,448Gbps,150ns",
                        "1393,72,1824,1,448Gbps,150ns",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            (case_dir / "routing_table.csv").write_text(
                "\n".join(
                    [
                        "nodeId,dstNodeId,dstPortId,outPorts,metrics",
                        "124,72..123,0,0,2",
                        "144..215,124,0,0,4",
                        "1392,124,0,52,1",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            apply_fault_link_down_preserving_ports(case_dir, target)

            with (case_dir / "routing_table.csv").open("r", encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))

        source_route = [
            row
            for row in rows
            if row["nodeId"] == "124"
            and row["dstNodeId"] == "72..123"
            and row["dstPortId"] == "0"
        ]
        self.assertEqual(
            source_route,
            [
                {
                    "nodeId": "124",
                    "dstNodeId": "72..123",
                    "dstPortId": "0",
                    "outPorts": "1",
                    "metrics": "2",
                }
            ],
        )

        failed_destination_routes = [
            row
            for row in rows
            if range_contains(row["nodeId"], 144)
            and range_contains(row["dstNodeId"], 124)
            and row["dstPortId"] == "0"
        ]
        self.assertEqual(failed_destination_routes, [])

        backup_route = [
            row
            for row in rows
            if row["nodeId"] == "1392"
            and row["dstNodeId"] == "124"
            and row["dstPortId"] == "1"
        ]
        self.assertEqual(
            backup_route,
            [
                {
                    "nodeId": "1392",
                    "dstNodeId": "124",
                    "dstPortId": "1",
                    "outPorts": "72",
                    "metrics": "3",
                }
            ],
        )


if __name__ == "__main__":
    unittest.main()
