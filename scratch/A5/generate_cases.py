#!/usr/bin/env python3
"""Build Specification  14 through 36 from the transposed requirements workbook."""

import argparse
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT.parent / "ns-3-ub-tools"))

from traffic_maker.algorithms.registry import get_algorithm
from traffic_maker.algorithms.writer import write_schedule_csv


XLSX_NAMESPACE = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
SIZE_PATTERN = re.compile(r"([\d,]+(?:\.\d+)?)\s*(GiB|MiB|KiB|B)\b")
UNIT_BYTES = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3}
CASE_INPUTS = ("node.csv", "topology.csv", "routing_table.csv", "network_attribute.txt")
SPECIFICATIONS = range(14, 37)


@dataclass(frozen=True)
class Demand:
    spec: int
    column: str
    index: int
    operator: str
    host_count: int
    dp_size: int | None
    operator_domain: tuple[str, int] | None
    label: str
    group_total: Decimal
    per_npu: Decimal
    payload_components: tuple[Decimal, ...] = ()


def read_workbook(path):
    """Read the requirement grid by cell address, including shared text cells."""
    with ZipFile(path) as archive:
        sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        shared_strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
            shared_strings = [
                "".join(child.text or "" for child in item.findall(".//s:t", XLSX_NAMESPACE))
                for item in strings
            ]
    cells = {}
    for cell in sheet.findall(".//s:c", XLSX_NAMESPACE):
        value = cell.findtext("s:v", "", XLSX_NAMESPACE)
        if cell.get("t") == "s":
            value = shared_strings[int(value)]
        elif cell.get("t") == "inlineStr":
            value = "".join(item.text or "" for item in cell.findall(".//s:t", XLSX_NAMESPACE))
        cells[cell.attrib["r"]] = value
    return cells


def sizes(text):
    return [
        Decimal(number.replace(",", "")) * UNIT_BYTES[unit]
        for number, unit in SIZE_PATTERN.findall(text)
    ]


def load_demands(path):
    cells = read_workbook(path)
    if cells.get("A14") != "通信域 DP":
        raise ValueError("expected the transposed workbook with 通信域 DP on row 14")
    for spec in SPECIFICATIONS:
        column = chr(ord("B") + spec - 14)
        if cells.get(f"{column}1") != f"规格 {spec}":
            raise ValueError(f"expected 规格 {spec} in {column}1")

        host_count = int(re.match(r"\d+", cells[f"{column}3"]).group())
        operator = cells[f"{column}4"]
        dp_match = re.match(r"\d+", cells.get(f"{column}14", ""))
        dp_size = int(dp_match.group()) if dp_match else None
        operator_domains = [
            (axis, int(number))
            for axis, row in (("TP", 10), ("CP", 11), ("EP", 13))
            for number in re.findall(r"[0-9]+", cells.get(f"{column}{row}", ""))
        ]
        totals = sizes(cells[f"{column}7"])
        amounts = sizes(cells[f"{column}8"])
        components = [()] * len(amounts)
        labels = [""] * len(amounts)
        if spec in (20, 30):
            if (len(totals) != 3 or sum(totals[:2]) != totals[2]
                    or len(amounts) != 3 or sum(amounts[:2]) != amounts[2]):
                raise ValueError(f"gradient totals do not reconcile for specification {spec}")
            components = [tuple(amounts[:2])]
            totals = [sum(totals[:2])]
            amounts = [sum(amounts[:2])]
            labels = ["梯度 + 路由权重梯度"]
        if spec == 34:
            components = [tuple(amounts[offset::2][:3]) for offset in range(2)]
            totals, amounts = totals[-2:], amounts[-2:]
            labels = ["T112", "T400"]
        if spec in (31, 32):
            operator_domains = [domain for domain in operator_domains for _ in range(2)]
            labels = ["Dense/Shared 档位 1", "Dense/Shared 档位 2",
                      "Attention 档位 1", "Attention 档位 2"]
        elif spec in (25, 26):
            labels = ["BF16 档位 1", "BF16 档位 2", "FP32"]
        if len(totals) != len(amounts) or not amounts:
            raise ValueError(f"unpaired workbook sizes for specification {spec}")
        if len(operator_domains) == 1:
            operator_domains *= len(amounts)
        for index, (total, amount) in enumerate(zip(totals, amounts), 1):
            yield Demand(spec, column, index, operator, host_count, dp_size,
                         operator_domains[index - 1] if operator_domains else None,
                         labels[index - 1], total, amount, components[index - 1])


def workload(demand, group_size):
    per_npu_bytes = int(demand.per_npu.to_integral_value(rounding=ROUND_HALF_UP))
    operator = demand.operator.lower()
    peer_count = group_size - 1
    if "allgather" in operator:
        shard_bytes = round(Decimal(per_npu_bytes) / peer_count)
        return get_algorithm("allgather", "ring").build(group_size, shard_bytes)
    if "reducescatter" in operator:
        input_bytes = round(Decimal(per_npu_bytes) * group_size / peer_count)
        return get_algorithm("reduce-scatter", "ring").build(group_size, input_bytes)
    if demand.spec == 33:
        # The 180 KiB figure includes the local TP shard, which stays on the NPU.
        return get_algorithm("alltoall", "pairwise").build(group_size, per_npu_bytes)

    # Divide the cross-card byte budget over remote peers. Rotating the
    # remainder by ring distance balances both transmitted and received bytes.
    base, remainder = divmod(per_npu_bytes, peer_count)
    matrix = [
        [
            0 if source == dest else base + ((dest - source) % group_size <= remainder)
            for dest in range(group_size)
        ]
        for source in range(group_size)
    ]
    return get_algorithm("alltoallv", "pairwise").build_matrix(matrix)


def generate_case(demand, workbook, output):
    domain_source = "DP" if demand.dp_size is not None else "topology"
    group_size = demand.dp_size if demand.dp_size is not None else demand.host_count
    group_count, remainder = divmod(demand.host_count, group_size)
    if remainder or group_size < 2:
        raise ValueError(f"invalid group size for specification {demand.spec}")
    groups = [list(range(group_id, demand.host_count, group_count)) for group_id in range(group_count)]
    spec_dir = output / f"Specification  {demand.spec}"
    case_name = f"case{demand.index:02d}"
    case_dir = spec_dir / case_name
    status = "ready"
    if demand.spec == 32:
        status = "traffic_deferred"
    elif demand.spec == 34:
        status = "not_running"
    if status != "ready" and (case_dir / "traffic.csv").exists():
        raise ValueError(f"{case_dir} has existing traffic.csv but the requested status is {status}")
    metadata = {
        "status": status,
        "specification": demand.spec,
        "case": case_name,
        "operator": demand.operator,
        "data_tier": demand.label,
        "reference_workbook": workbook.name,
        "reference_cells": {
            "group_total": f"{demand.column}7",
            "per_npu": f"{demand.column}8",
            "dp": f"{demand.column}14",
        },
        "npu_count": demand.host_count,
        "domain_source": domain_source,
        "domain_size": group_size,
        "domain_count": group_count,
        "workbook_operator_domain": demand.operator_domain,
        "rank_groups": groups,
        "workbook_group_total_bytes": str(demand.group_total),
        "workbook_per_npu_bytes": str(demand.per_npu),
        "workbook_total_to_per_npu_ratio": str(demand.group_total / demand.per_npu),
        "workbook_payload_components_per_npu_bytes": [str(value) for value in demand.payload_components],
    }

    spec_dir.mkdir(parents=True, exist_ok=True)
    note = spec_dir / "README.md"
    if demand.spec == 34 and not note.exists():
        note.write_text("# 规格 34 · MegaMoe\n\n暂时不运行。\n", encoding="utf-8")
    with TemporaryDirectory(prefix=f".{case_name}-", dir=spec_dir) as temporary:
        staging = Path(temporary)
        for item in CASE_INPUTS:
            shutil.copyfile(PROJECT / f"{demand.host_count}npu" / item, staging / item)
        if status == "ready":
            schedule = workload(demand, group_size)
            per_rank_totals = [0] * group_size
            tasks_per_group = 0
            for phase in schedule.phases:
                for transfer in phase.transfers:
                    per_rank_totals[transfer.sender] += transfer.byte_length
                    tasks_per_group += 1
            metadata.update(
                algorithm=schedule.algorithm,
                traffic_collective=(
                    "alltoall" if schedule.contract.collective == "alltoallv"
                    else schedule.contract.collective
                ),
                traffic_phases_per_domain=len(schedule.phases),
                traffic_tasks=tasks_per_group * group_count,
                traffic_send_min_bytes_per_npu=min(per_rank_totals),
                traffic_send_max_bytes_per_npu=max(per_rank_totals),
                traffic_group_send_bytes=sum(per_rank_totals),
                traffic_job_send_bytes=sum(per_rank_totals) * group_count,
                traffic_placement="interleaved",
                domains_start_together=True,
                workload_kind="network simulation baseline",
            )
            write_schedule_csv(staging / "traffic.csv", groups, schedule)
        manifest = staging / "case.json"
        manifest.write_text(
            json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        if case_dir.exists():
            for artifact in staging.iterdir():
                if artifact != manifest:
                    artifact.replace(case_dir / artifact.name)
            manifest.replace(case_dir / manifest.name)
        else:
            staging.rename(case_dir)
    print(f"spec {demand.spec} {case_name}: {status}, {group_count} x {group_size}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("--output-dir", type=Path, default=PROJECT / "test")
    parser.add_argument("--spec", type=int, choices=SPECIFICATIONS, nargs="+")
    args = parser.parse_args()
    demands = list(load_demands(args.workbook))
    for demand in demands:
        if args.spec is None or demand.spec in args.spec:
            generate_case(demand, args.workbook, args.output_dir)


if __name__ == "__main__":
    main()
