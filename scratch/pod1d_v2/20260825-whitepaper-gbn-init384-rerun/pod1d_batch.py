#!/usr/bin/env python3
"""Prepare, run, validate, clean, restore, and summarize the pod1d_v2 batch."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


SCRIPT_PATH = Path(__file__).resolve()
PACKAGE_ROOT = SCRIPT_PATH.parent
POD_ROOT = PACKAGE_ROOT.parent
REPO_ROOT = POD_ROOT.parents[1]
TEST_ROOT = POD_ROOT / "test_AR"
TEMPLATE_XLSX = POD_ROOT / "A6_亚健康仿真_最终版_修正.xlsx"
RESULT_XLSX = POD_ROOT / "A6_亚健康仿真_白皮书GBN_Init384_v2.xlsx"
STATE_PATH = PACKAGE_ROOT / "run-state.json"
LEDGER_PATH = PACKAGE_ROOT / "run-ledger.md"
SNAPSHOT_ROOT = PACKAGE_ROOT / "config-before"
FAILURE_ROOT = PACKAGE_ROOT / "failures"

TEST_LAYOUT = (
    (1, "test01_tp_all_gather", {1: "case01_标准topo", 8: "case08_NPU_L1_lane", 9: "case09_L1_chip", 10: "case10_L1_SFU"}),
    (2, "test02_cp_all_to_all", {1: "case01_标准topo", 8: "case08_NPU_L1_lane", 9: "case09_L1_chip", 10: "case10_L1_SFU"}),
    (3, "test03_tp_reduce_scatter", {1: "case01_标准topo", 8: "case08_NPU_L1_lane", 9: "case09_L1_chip", 10: "case10_L1_SFU"}),
    (4, "test04_tp_reduce_scatter", {1: "case01_标准topo", 8: "case08_NPU_L1_lane", 9: "case09_L1_chip", 10: "case10_L1_SFU"}),
    (5, "test05_pp_send_recv", {1: "case01_标准topo", 8: "case08_NPU_L1_lane", 9: "case09_L1_chip", 10: "case10_L1_SFU"}),
    (6, "test06_epxetp_all_to_all", {1: "case01_标准topo", 8: "case08_NPU_L1_lane", 9: "case09_L1_chip", 10: "case10_L1_SFU"}),
    (7, "test07_etp_all_reduce", {1: "case01_标准topo", 8: "case08_NPU_L1_lane", 9: "case09_L1_chip", 10: "case10_L1_SFU"}),
    (8, "test08_dp_reduce_scatter", {
        1: "case01_standard", 2: "case02_L1_L2_lane", 3: "case03_L1_L2_port",
        4: "case04_L1_HiONE", 5: "case05_L2_HiONE", 6: "case06_L1_9lane",
        7: "case07_L2_9lane", 8: "case08_NPU_L1_lane", 9: "case09_L1_chip",
        10: "case10_L1_SFU", 11: "case11_L2_chip", 12: "case12_L2_device",
    }),
    (9, "test09_dp_all_gather", {
        1: "case01_standard", 2: "case02_L1_L2_lane", 3: "case03_L1_L2_port",
        4: "case04_L1_HiONE", 5: "case05_L2_HiONE", 6: "case06_L1_9lane",
        7: "case07_L2_9lane", 8: "case08_NPU_L1_lane", 9: "case09_L1_chip",
        10: "case10_L1_SFU", 11: "case11_L2_chip", 12: "case12_L2_device",
    }),
    (10, "test10_dp_reduce_scatter", {
        1: "case01_standard", 2: "case02_L1_L2_lane", 3: "case03_L1_L2_port",
        4: "case04_L1_HiONE", 5: "case05_L2_HiONE", 6: "case06_L1_9lane",
        7: "case07_L2_9lane", 8: "case08_NPU_L1_lane", 9: "case09_L1_chip",
        10: "case10_L1_SFU", 11: "case11_L2_chip", 12: "case12_L2_device",
    }),
)

DEFAULT_OVERRIDES = {
    "ns3::UbPort::CbfcFlitLenByte": "20",
    "ns3::UbPort::CbfcFlitsPerCell": "8",
    "ns3::UbPort::CbfcInitCreditCell": "384",
    "ns3::UbPort::CbfcRetCellGrainDataPacket": "4",
    "ns3::UbPort::CbfcRetCellGrainControlPacket": "1",
    "ns3::UbPort::CbfcCtrlCrdRtrThldCell": "160",
    "ns3::UbTransportChannel::TpOooThreshold": "2048",
    "ns3::UbTransportChannel::DefaultMaxInflightPacketSize": "65536",
    "ns3::UbTransportChannel::DefaultMaxWqeSegNum": "4096",
    "ns3::UbTransportChannel::EnableRetrans": "true",
    "ns3::UbTransportChannel::RetransmissionMode": "GBN",
    "ns3::UbTransportChannel::EnableFastRetrans": "false",
    "ns3::UbTransportChannel::EnableSelectiveMarkPsn": "false",
    "ns3::UbTransportChannel::SelectiveAckBitmapBits": "0",
    "ns3::UbTransportChannel::RetransTimeoutMode": "DYNAMIC",
    "ns3::UbTransportChannel::BaseRTO": "+25600ns",
    "ns3::UbTransportChannel::RetransExponentFactor": "1",
    "ns3::UbTransportChannel::MaxRetransAttempts": "7",
}

GLOBAL_OVERRIDES = {
    "UB_TRACE_PRESET": "custom",
    "UB_TRACE_ENABLE": "true",
    "UB_TASK_TRACE_ENABLE": "true",
    "UB_TASK_SEGMENT_TRACE_ENABLE": "false",
    "UB_PACKET_TRACE_ENABLE": "false",
    "UB_PORT_TRACE_ENABLE": "false",
    "UB_QUEUE_TRACE_ENABLE": "false",
    "UB_FLOW_CONTROL_TRACE_ENABLE": "false",
    "UB_CONGESTION_CONTROL_TRACE_ENABLE": "false",
    "UB_RECORD_PKT_TRACE": "false",
    "UB_LIFECYCLE_TRACE_LEVEL": "OFF",
    "UB_PARSE_TRACE_ENABLE": "true",
    "UB_PYTHON_SCRIPT_PATH": "scratch/ns-3-ub-tools/trace_analysis/parse_trace.py",
    "UB_CC_ENABLED": "false",
}

REQUIRED_INPUTS = (
    "network_attribute.txt",
    "node.csv",
    "topology.csv",
    "routing_table.csv",
    "traffic.csv",
)

CELL_RE = re.compile(r'^(default|global)\s+(\S+)\s+"([^"]*)"\s*$')
XML_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
ET.register_namespace("x", XML_NS)
ET.register_namespace("r", REL_NS)


@dataclass(frozen=True)
class Case:
    test_num: int
    test_dir: str
    case_num: int
    case_dirname: str

    @property
    def case_id(self) -> str:
        return f"test{self.test_num:02d}_case{self.case_num:02d}"

    @property
    def path(self) -> Path:
        return TEST_ROOT / self.test_dir / self.case_dirname

    @property
    def repo_relative(self) -> Path:
        return self.path.relative_to(REPO_ROOT)


CASES = tuple(
    Case(test_num, test_dir, case_num, case_dirname)
    for test_num, test_dir, mapping in TEST_LAYOUT
    for case_num, case_dirname in sorted(mapping.items())
)
CASE_BY_ID = {case.case_id: case for case in CASES}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    temp_path.write_text(text, encoding="utf-8")
    os.replace(temp_path, path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def csv_row_count(path: Path) -> int:
    with path.open(newline="", encoding="utf-8-sig") as stream:
        return sum(1 for _ in csv.DictReader(stream))


def assert_safe_case_path(path: Path) -> None:
    resolved = path.resolve()
    if POD_ROOT.resolve() not in resolved.parents or TEST_ROOT.resolve() not in resolved.parents:
        raise RuntimeError(f"refusing operation outside pod1d_v2/test_AR: {resolved}")
    if resolved == TEST_ROOT.resolve():
        raise RuntimeError(f"refusing broad operation on test root: {resolved}")


def validate_inputs() -> None:
    if len(CASES) != 64 or len(CASE_BY_ID) != 64:
        raise RuntimeError(f"official case matrix must contain exactly 64 cases, got {len(CASES)}")
    missing: list[str] = []
    for case in CASES:
        assert_safe_case_path(case.path)
        for name in REQUIRED_INPUTS:
            if not (case.path / name).is_file():
                missing.append(f"{case.case_id}: {case.path / name}")
    if missing:
        raise FileNotFoundError("missing official case inputs:\n" + "\n".join(missing))
    if not TEMPLATE_XLSX.is_file():
        raise FileNotFoundError(f"missing workbook template: {TEMPLATE_XLSX}")


def read_attribute_values(path: Path) -> dict[str, tuple[str, str]]:
    values: dict[str, tuple[str, str]] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        match = CELL_RE.match(raw)
        if not match:
            continue
        kind, key, value = match.groups()
        if key in values:
            raise ValueError(f"duplicate attribute key {key} in {path}")
        values[key] = (kind, value)
    return values


def update_attribute_file(path: Path) -> list[tuple[str, str | None, str]]:
    original = path.read_text(encoding="utf-8")
    lines = original.splitlines()
    combined = {**DEFAULT_OVERRIDES, **GLOBAL_OVERRIDES}
    expected_kind = {key: "default" for key in DEFAULT_OVERRIDES}
    expected_kind.update({key: "global" for key in GLOBAL_OVERRIDES})
    seen: set[str] = set()
    changes: list[tuple[str, str | None, str]] = []

    for index, raw in enumerate(lines):
        match = CELL_RE.match(raw)
        if not match:
            continue
        kind, key, old_value = match.groups()
        if key not in combined:
            continue
        if key in seen:
            raise ValueError(f"duplicate attribute key {key} in {path}")
        seen.add(key)
        if kind != expected_kind[key]:
            raise ValueError(f"wrong attribute kind for {key} in {path}: {kind}")
        new_value = combined[key]
        if old_value != new_value:
            changes.append((key, old_value, new_value))
        lines[index] = f'{kind} {key} "{new_value}"'

    missing_defaults = [key for key in DEFAULT_OVERRIDES if key not in seen]
    missing_globals = [key for key in GLOBAL_OVERRIDES if key not in seen]
    if missing_defaults:
        insert_at = next((i for i, line in enumerate(lines) if line.startswith("global ")), len(lines))
        additions = [f'default {key} "{DEFAULT_OVERRIDES[key]}"' for key in missing_defaults]
        if insert_at and lines[insert_at - 1].strip():
            additions.append("")
        lines[insert_at:insert_at] = additions
        changes.extend((key, None, DEFAULT_OVERRIDES[key]) for key in missing_defaults)
    if missing_globals:
        if lines and lines[-1].strip():
            lines.append("")
        for key in missing_globals:
            lines.append(f'global {key} "{GLOBAL_OVERRIDES[key]}"')
            changes.append((key, None, GLOBAL_OVERRIDES[key]))

    updated = "\n".join(lines).rstrip() + "\n"
    if updated != original:
        atomic_write_text(path, updated)

    actual = read_attribute_values(path)
    for key, expected_value in combined.items():
        kind, value = actual.get(key, ("", ""))
        if kind != expected_kind[key] or value != expected_value:
            raise ValueError(f"attribute validation failed for {key} in {path}: {kind}={value}")
    return changes


def case_fault_label(case: Case) -> str:
    if case.case_num == 1:
        return "无故障标准拓扑"
    return case.case_dirname.split("_", 1)[1] if "_" in case.case_dirname else case.case_dirname


def write_plan_files() -> None:
    plan = f"""# pod1d_v2 白皮书 GBN InitCredit=384 全量重跑

## Planning Mode
- `experiment-group`

## Claim
- 在保持各正式 case 的拓扑、路由、流量与故障定义不变时，使用已确认的 CBFC/RTP/GBN 参数重新生成 64 个 case 的三项 FCT，并按原工作簿版式比较标准 case 与故障 case。

## Simulator Boundary
- 结论仅代表当前分支 `{git_branch()}`、提交 `{git_head()}` 上的 OpenUSim/ns-3 仿真结果，不等同于真实硬件测量。
- 这些历史 CSV case 使用 runner 支持的 `sourceNode/destNode` 流量列名；当前 tools 的新式 case checker 要求 `sourceNodeId/destNodeId`，因此其 schema 检查不适用于本批次，输入有效性由真实冒烟运行和逐任务结果校验确认。

## Control And Treatments
- 每个 test 的 case01 为 control；该 test 其余正式 case 为 treatment。
- fixed_controls：case 自带 topology.csv、routing_table.csv、traffic.csv、node.csv、故障定义、逐包最短路自适应路由，以及同一套最小 trace 和 16 MTP 线程。
- changed_variable：同一 test 内仅 case 目录原有故障定义不同；参数迁移属于整组 interaction-study，不用于宣称单参数因果。

## Confirmed Network Profile
- CBFC：20 B/flit，8 flits/cell，InitCredit=384，data credit grain=4，control credit grain=1，credit return threshold=160。
- RTP：TpOooThreshold=2048，DefaultMaxInflightPacketSize=65536，DefaultMaxWqeSegNum=4096。
- 重传：EnableRetrans=true，GBN，关闭 fast retransmit，DYNAMIC RTO，BaseRTO=25.6 us，指数因子=1，最多 7 次。
- 拥塞控制关闭；保留当前代码中的独立优先 ACK 通道。
- 仅本批次关闭 `UB_TASK_SEGMENT_TRACE_ENABLE`：保留统计所需的任务起止事件，不写解析器忽略的逐 WQE-segment 行。

## Prediction And Falsification
- prediction：故障 case 的 mean FCT、max FCT 或算子完成时间通常不低于同 test 的标准 case；未经过故障路径的流量允许接近标准结果。
- reason：链路/端口/芯片/设备故障降低或重分配可用路径能力，可能引入排队、反压和重传。
- falsification_signal：统计缺失、不完整、输入不一致，或同一故障在重复验证中稳定显著优于标准且无法由流量路径解释。
- evidence_plan：每个 case 仅以 `output/task_statistics.csv` 为 trace-derived 统计源；三项指标定义见 Artifact Contract。

## Checkpoint Policy
- `checkpoint_policy: continue_full_matrix`
- 先并行运行 `test01_case01` 与 `test08_case08` 作为冒烟检查；成功后继续完整矩阵，不设置人工暂停门。
- 安全停止：相同错误连续出现、统计不完整、输出目录冲突、磁盘不足或进程异常。

## Artifact Contract
- 输入：每个正式 case 的 network_attribute.txt、node.csv、topology.csv、routing_table.csv、traffic.csv。
- 运行输出：只保留 `output/task_statistics.csv`；校验成功后立即删除 runlog、throughput.csv 和 output 中的其他派生文件。
- mean FCT：所有任务 `(taskCompletesTime-taskStartTime)` 的算术平均，单位 us。
- max FCT：上述任务 FCT 最大值，单位 us。
- 算子完成：`max(taskCompletesTime)-min(taskStartTime)`，单位 us。
- 最终输出：`{RESULT_XLSX.relative_to(REPO_ROOT)}`，不覆盖模板。

## Execution Policy
- 两个 case 并行，每个 case 使用 `--mtp-threads=16`；编译与仿真不并发。
- 完整统计校验后再清理，随后才补入下一 case；失败 case 保留现场直到诊断完成。
- 进度工作簿从原模板清空旧数值生成；每个 case 校验成功后立即原子刷新，未完成位置保持空白。

## Analysis Notes
- 待全部 case 完成后写入。
"""
    atomic_write_text(PACKAGE_ROOT / "experiment-plan.md", plan)

    matrix_lines = ["cases:"]
    command_lines = ["commands:"]
    for index, case in enumerate(CASES):
        role = "control" if case.case_num == 1 else "treatment"
        fixed = "topology, routing, traffic, transport mode, minimal observability, metric definitions, mtp_threads=16"
        matrix_lines.extend([
            f"  - case_id: {case.case_id}",
            f"    block_id: test{case.test_num:02d}",
            f"    role: {role}",
            f"    case_dir: {json.dumps(str(case.repo_relative), ensure_ascii=False)}",
            f"    changed_variable: {json.dumps(case_fault_label(case), ensure_ascii=False)}",
            f"    fixed_controls: {json.dumps(fixed, ensure_ascii=False)}",
            "    prediction: fault metrics should be non-decreasing versus case01 unless the affected path is unused",
            "    reason: the pre-existing fault can reduce or redistribute usable path capacity",
            "    falsification_signal: missing/incomplete statistics or a stable unexplained material speedup",
            "    metric_checks: [mean_fct_us, max_fct_us, operator_completion_us]",
            "    expected_artifacts: [output/task_statistics.csv]",
            f"    parallel_group: {index // 2 + 1}",
            f"    checkpoint_ids: [{('canary' if case.case_id in {'test01_case01', 'test08_case08'} else 'full-matrix')}]",
        ])
        command = (
            "python3.12 ./ns3 run --no-build "
            f"'scratch/ub-quick-example --case-path={case.repo_relative} --mtp-threads=16'"
        )
        command_lines.extend([
            f"  - case_id: {case.case_id}",
            "    phase: run",
            f"    command: {json.dumps(command, ensure_ascii=False)}",
            f"    cwd: {json.dumps(str(REPO_ROOT), ensure_ascii=False)}",
            f"    output_dir: {json.dumps(str(case.repo_relative / 'output'), ensure_ascii=False)}",
            "    expected_artifacts: [task_statistics.csv]",
        ])
    command_lines.extend([
        "  - case_id: all-cases",
        "    phase: summarize",
        f"    command: {json.dumps('python3 ' + str(SCRIPT_PATH.relative_to(REPO_ROOT)) + ' summarize', ensure_ascii=False)}",
        f"    cwd: {json.dumps(str(REPO_ROOT), ensure_ascii=False)}",
        f"    output_dir: {json.dumps(str(POD_ROOT.relative_to(REPO_ROOT)), ensure_ascii=False)}",
        f"    expected_artifacts: [{json.dumps(RESULT_XLSX.name, ensure_ascii=False)}]",
    ])
    atomic_write_text(PACKAGE_ROOT / "matrix.yaml", "\n".join(matrix_lines) + "\n")
    atomic_write_text(PACKAGE_ROOT / "command-manifest.yaml", "\n".join(command_lines) + "\n")

    for case in CASES:
        spec = f"""# Experiment Spec: {case.case_id}

## Planning Mode
- `experiment-group`; block `test{case.test_num:02d}`; role `{'control' if case.case_num == 1 else 'treatment'}`.

## Goal
- 用确认后的白皮书 GBN InitCredit=384 参数运行原始 `{case.case_dirname}`，生成三项 FCT。

## Topology And Workload
- 复用 `{case.repo_relative}` 中现有 node/topology/routing/traffic；不修改流量和故障行为。

## Routing And Transport
- 保留该 case 的逐包最短路 + ADAPTIVE 路由和既有传输通道方式。
- CBFC 384/160/4/1；RTP 65536/4096/2048；timeout-driven GBN。

## Observability
- custom minimal：TaskTrace 只写任务起止事件用于 task_statistics；逐 WQE-segment、packet/port/queue/CBFC/congestion/lifecycle/record-packet trace 全关。

## Execution Record
- command 由根目录 command-manifest.yaml 固定；16 MTP threads；状态见 run-ledger.md。

## Validation Notes
- task_statistics 行数和 taskId 必须与 traffic.csv 一致，起止时间必须完整且有限。
"""
        atomic_write_text(PACKAGE_ROOT / "cases" / case.case_id / "experiment-spec.md", spec)


def git_branch() -> str:
    return subprocess.run(
        ["git", "branch", "--show-current"], cwd=REPO_ROOT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False,
    ).stdout.strip() or "unknown"


def git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=REPO_ROOT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False,
    ).stdout.strip() or "unknown"


def initial_state() -> dict:
    return {
        "schema_version": 1,
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "repo_root": str(REPO_ROOT),
        "branch": git_branch(),
        "head": git_head(),
        "runner": "scratch/ub-quick-example",
        "mtp_threads_per_case": 16,
        "max_parallel_cases": 2,
        "checkpoint_policy": "continue_full_matrix",
        "cases": {
            case.case_id: {
                "status": "pending",
                "case_dir": str(case.repo_relative),
                "command": command_for(case),
                "return_code": None,
                "started_at": None,
                "ended_at": None,
                "wall_seconds": None,
                "task_count": None,
                "artifacts": [],
                "failure_category": None,
                "retryable": None,
                "interim_observation": "",
            }
            for case in CASES
        },
    }


def load_state() -> dict:
    if not STATE_PATH.is_file():
        return initial_state()
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))


def save_state(state: dict) -> None:
    state["updated_at"] = now_iso()
    atomic_write_text(STATE_PATH, json.dumps(state, ensure_ascii=False, indent=2) + "\n")
    write_ledger(state)


def write_ledger(state: dict) -> None:
    lines = [
        "# Run Ledger",
        "",
        "## Environment",
        f"- package root: `{PACKAGE_ROOT}`",
        f"- repo root: `{state['repo_root']}`",
        f"- branch/head: `{state['branch']}` / `{state['head']}`",
        f"- runtime: Python {sys.version.split()[0]}; runner `{state['runner']}`",
        f"- concurrency: 2 cases × 16 MTP threads",
        "",
        "## Checkpoint Decisions",
        "- `continue_full_matrix`; user explicitly approved two-case parallel execution and validated cleanup before scheduling the next case.",
        "- canary pair: `test01_case01`, `test08_case08`.",
        "",
        "## Case Status",
        "",
        "| case_id | status | return | wall(s) | tasks | artifacts | failure/retry |",
        "| --- | --- | ---: | ---: | ---: | --- | --- |",
    ]
    for case in CASES:
        item = state["cases"][case.case_id]
        retry = ""
        if item.get("failure_category"):
            retry = f"{item['failure_category']}; retryable={item.get('retryable')}"
        lines.append(
            f"| {case.case_id} | {item['status']} | "
            f"{'' if item['return_code'] is None else item['return_code']} | "
            f"{'' if item['wall_seconds'] is None else item['wall_seconds']} | "
            f"{'' if item['task_count'] is None else item['task_count']} | "
            f"{', '.join(item.get('artifacts') or [])} | {retry} |"
        )
    lines.extend([
        "",
        "## Commands And Timing",
        "",
    ])
    for case in CASES:
        item = state["cases"][case.case_id]
        if item["status"] == "pending":
            continue
        lines.extend([
            f"### {case.case_id}",
            f"- status: `{item['status']}`; start `{item['started_at']}`; end `{item['ended_at']}`",
            f"- command: `{item['command']}`",
            f"- interim: {item.get('interim_observation') or 'none'}",
            "",
        ])
    atomic_write_text(LEDGER_PATH, "\n".join(lines).rstrip() + "\n")


def command_args(case: Case) -> list[str]:
    run_arg = f"scratch/ub-quick-example --case-path={case.repo_relative} --mtp-threads=16"
    return ["python3.12", "./ns3", "run", "--no-build", run_arg]


def command_for(case: Case) -> str:
    return (
        "python3.12 ./ns3 run --no-build "
        f"'scratch/ub-quick-example --case-path={case.repo_relative} --mtp-threads=16'"
    )


def prepare() -> None:
    validate_inputs()
    PACKAGE_ROOT.mkdir(parents=True, exist_ok=True)
    change_rows: list[dict[str, str]] = []
    manifest_rows: list[dict[str, str | int]] = []
    input_hashes: dict[str, dict[str, str]] = {}

    for case in CASES:
        attr_path = case.path / "network_attribute.txt"
        snapshot_path = SNAPSHOT_ROOT / case.test_dir / case.case_dirname / "network_attribute.txt"
        if not snapshot_path.exists():
            snapshot_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(attr_path, snapshot_path)
        elif snapshot_path.read_bytes() != attr_path.read_bytes():
            # A prior prepare may already have updated the live file; never overwrite rollback data.
            snapshot_values = read_attribute_values(snapshot_path)
            live_values = read_attribute_values(attr_path)
            expected_live = {**DEFAULT_OVERRIDES, **GLOBAL_OVERRIDES}
            live_is_prepared = all(
                live_values.get(key, (None, None))[1] == value
                or (key not in live_values and key not in snapshot_values)
                for key, value in expected_live.items()
            )
            if not live_is_prepared:
                raise RuntimeError(f"rollback snapshot exists but live config is neither snapshot nor prepared: {case.case_id}")

        update_attribute_file(attr_path)
        snapshot_values = read_attribute_values(snapshot_path)
        live_values = read_attribute_values(attr_path)
        for key, new in {**DEFAULT_OVERRIDES, **GLOBAL_OVERRIDES}.items():
            old = snapshot_values.get(key, (None, None))[1]
            if old == new:
                continue
            change_rows.append({
                "case_id": case.case_id,
                "parameter": key,
                "before": "<absent>" if old is None else old,
                "after": new,
            })

        hashes = {name: sha256(case.path / name) for name in REQUIRED_INPUTS}
        input_hashes[case.case_id] = hashes
        manifest_rows.append({
            "case_id": case.case_id,
            "test_num": case.test_num,
            "case_num": case.case_num,
            "case_dir": str(case.repo_relative),
            "traffic_tasks": csv_row_count(case.path / "traffic.csv"),
            "network_attribute_sha256": hashes["network_attribute.txt"],
        })

    with (PACKAGE_ROOT / "configuration-changes.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["case_id", "parameter", "before", "after"])
        writer.writeheader()
        writer.writerows(change_rows)
    with (PACKAGE_ROOT / "case-manifest.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(manifest_rows[0]))
        writer.writeheader()
        writer.writerows(manifest_rows)
    atomic_write_text(PACKAGE_ROOT / "input-sha256.json", json.dumps(input_hashes, ensure_ascii=False, indent=2) + "\n")
    write_plan_files()
    state = load_state()
    save_state(state)
    completed_count = refresh_progress_workbook(require_all=False)
    print(
        f"PREPARED cases={len(CASES)} changed_rows={len(change_rows)} "
        f"progress={completed_count}/{len(CASES)} package={PACKAGE_ROOT}",
        flush=True,
    )


def restore() -> None:
    validate_inputs()
    missing = []
    for case in CASES:
        snapshot_path = SNAPSHOT_ROOT / case.test_dir / case.case_dirname / "network_attribute.txt"
        if not snapshot_path.is_file():
            missing.append(str(snapshot_path))
    if missing:
        raise FileNotFoundError("rollback snapshot incomplete:\n" + "\n".join(missing))
    for case in CASES:
        snapshot_path = SNAPSHOT_ROOT / case.test_dir / case.case_dirname / "network_attribute.txt"
        shutil.copy2(snapshot_path, case.path / "network_attribute.txt")
    print(f"RESTORED network_attribute.txt for {len(CASES)} cases", flush=True)


def cleanup_before_run(case: Case) -> None:
    assert_safe_case_path(case.path)
    for name in ("runlog", "output", "test"):
        target = case.path / name
        if target.exists():
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()


def validate_statistics(case: Case) -> tuple[int, dict[str, float]]:
    traffic_path = case.path / "traffic.csv"
    stats_path = case.path / "output" / "task_statistics.csv"
    if not stats_path.is_file():
        raise FileNotFoundError(f"missing statistics: {stats_path}")
    with traffic_path.open(newline="", encoding="utf-8-sig") as stream:
        traffic_rows = list(csv.DictReader(stream))
    with stats_path.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        required = {"taskId", "taskStartTime(us)", "taskCompletesTime(us)"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"statistics missing required fields: {stats_path}")
        stat_rows = list(reader)
    expected_ids = [row["taskId"] for row in traffic_rows]
    actual_ids = [row["taskId"] for row in stat_rows]
    if len(stat_rows) != len(traffic_rows) or sorted(actual_ids) != sorted(expected_ids):
        raise ValueError(
            f"task mismatch for {case.case_id}: stats={len(stat_rows)} traffic={len(traffic_rows)}"
        )
    starts: list[float] = []
    completes: list[float] = []
    for row in stat_rows:
        try:
            start = float(row["taskStartTime(us)"])
            complete = float(row["taskCompletesTime(us)"])
        except (TypeError, ValueError) as error:
            raise ValueError(f"incomplete task timing in {case.case_id}, taskId={row.get('taskId')}") from error
        if not math.isfinite(start) or not math.isfinite(complete) or complete < start:
            raise ValueError(f"invalid task timing in {case.case_id}, taskId={row.get('taskId')}")
        starts.append(start)
        completes.append(complete)
    if not starts:
        raise ValueError(f"empty statistics for {case.case_id}")
    fcts = [end - start for start, end in zip(starts, completes)]
    metrics = {
        "mean_fct_us": sum(fcts) / len(fcts),
        "max_fct_us": max(fcts),
        "operator_completion_us": max(completes) - min(starts),
    }
    return len(stat_rows), metrics


def cleanup_after_success(case: Case) -> None:
    assert_safe_case_path(case.path)
    runlog = case.path / "runlog"
    if runlog.exists():
        shutil.rmtree(runlog)
    output = case.path / "output"
    keep = output / "task_statistics.csv"
    if not keep.is_file():
        raise FileNotFoundError(f"cannot clean before statistics exists: {keep}")
    for child in output.iterdir():
        if child == keep:
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    test_dir = case.path / "test"
    if test_dir.exists():
        shutil.rmtree(test_dir) if test_dir.is_dir() else test_dir.unlink()


@dataclass
class ActiveRun:
    case: Case
    process: subprocess.Popen
    log_path: Path
    log_stream: object
    monotonic_start: float


STOP_REQUESTED = False


def request_stop(signum, _frame) -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = True
    print(f"STOP_REQUESTED signal={signum}; terminating active cases", flush=True)


def selected_cases(only: str | None, canary: bool) -> list[Case]:
    if canary:
        return [CASE_BY_ID["test01_case01"], CASE_BY_ID["test08_case08"]]
    if not only:
        canary_ids = ("test01_case01", "test08_case08")
        return [*(CASE_BY_ID[case_id] for case_id in canary_ids), *(case for case in CASES if case.case_id not in canary_ids)]
    ids = [item.strip() for item in only.split(",") if item.strip()]
    unknown = [case_id for case_id in ids if case_id not in CASE_BY_ID]
    if unknown:
        raise ValueError(f"unknown case ids: {', '.join(unknown)}")
    return [CASE_BY_ID[case_id] for case_id in ids]


def run_cases(only: str | None, canary: bool, retry_failed: bool) -> None:
    validate_inputs()
    state = load_state()
    candidates = selected_cases(only, canary)
    queue: list[Case] = []
    for case in candidates:
        try:
            count, _ = validate_statistics(case)
            cleanup_after_success(case)
            item = state["cases"][case.case_id]
            item.update({
                "status": "success",
                "task_count": count,
                "artifacts": ["output/task_statistics.csv"],
                "failure_category": None,
                "retryable": False,
                "interim_observation": "existing complete statistics validated; run skipped",
            })
            print(f"SKIP_VALID {case.case_id} tasks={count}", flush=True)
            continue
        except (OSError, ValueError, csv.Error):
            pass
        status = state["cases"][case.case_id]["status"]
        if status == "failed" and not retry_failed:
            print(f"SKIP_FAILED {case.case_id}; pass --retry-failed to rerun", flush=True)
            continue
        queue.append(case)

    save_state(state)
    if not queue:
        print("NO_PENDING_CASES", flush=True)
        return

    temp_root = Path(tempfile.mkdtemp(prefix="pod1d_v2_batch_", dir="/tmp"))
    active: dict[str, ActiveRun] = {}
    failures = 0
    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    print(f"RUN_BEGIN selected={len(queue)} parallel=2 mtp_threads=16 temp={temp_root}", flush=True)

    try:
        while queue or active:
            if STOP_REQUESTED:
                for run in active.values():
                    run.process.terminate()
                queue.clear()

            while queue and len(active) < 2 and not STOP_REQUESTED:
                case = queue.pop(0)
                cleanup_before_run(case)
                log_path = temp_root / f"{case.case_id}.log"
                log_stream = log_path.open("wb")
                env = os.environ.copy()
                env["UB_DELETE_RUNLOG_AFTER_PARSE"] = "1"
                process = subprocess.Popen(
                    command_args(case), cwd=REPO_ROOT, env=env,
                    stdout=log_stream, stderr=subprocess.STDOUT, start_new_session=True,
                )
                item = state["cases"][case.case_id]
                item.update({
                    "status": "running",
                    "command": command_for(case),
                    "return_code": None,
                    "started_at": now_iso(),
                    "ended_at": None,
                    "wall_seconds": None,
                    "task_count": None,
                    "artifacts": [],
                    "failure_category": None,
                    "retryable": None,
                    "interim_observation": "running",
                })
                active[case.case_id] = ActiveRun(case, process, log_path, log_stream, time.monotonic())
                save_state(state)
                print(f"START {case.case_id} pid={process.pid} remaining={len(queue)}", flush=True)

            completed: list[str] = []
            for case_id, run in active.items():
                return_code = run.process.poll()
                if return_code is None:
                    continue
                run.log_stream.close()
                elapsed = round(time.monotonic() - run.monotonic_start, 2)
                item = state["cases"][case_id]
                item.update({"return_code": return_code, "ended_at": now_iso(), "wall_seconds": elapsed})
                try:
                    if return_code != 0:
                        raise RuntimeError(f"simulator return code {return_code}")
                    count, metrics = validate_statistics(run.case)
                    cleanup_after_success(run.case)
                    item.update({
                        "status": "success",
                        "task_count": count,
                        "artifacts": ["output/task_statistics.csv"],
                        "failure_category": None,
                        "retryable": False,
                        "interim_observation": (
                            f"validated; mean={metrics['mean_fct_us']:.6f}us, "
                            f"max={metrics['max_fct_us']:.6f}us, "
                            f"operator={metrics['operator_completion_us']:.6f}us; runlog removed"
                        ),
                    })
                    run.log_path.unlink(missing_ok=True)
                    print(
                        f"DONE {case_id} wall={elapsed}s tasks={count} "
                        f"mean={metrics['mean_fct_us']:.2f}us max={metrics['max_fct_us']:.2f}us "
                        f"operator={metrics['operator_completion_us']:.2f}us",
                        flush=True,
                    )
                except Exception as error:
                    failures += 1
                    FAILURE_ROOT.mkdir(parents=True, exist_ok=True)
                    failure_path = FAILURE_ROOT / f"{case_id}.txt"
                    log_tail = ""
                    if run.log_path.is_file():
                        data = run.log_path.read_bytes()[-65536:]
                        log_tail = data.decode("utf-8", errors="replace")
                    atomic_write_text(
                        failure_path,
                        f"case_id: {case_id}\nreturn_code: {return_code}\nerror: {error}\n"
                        f"command: {command_for(run.case)}\n\n--- console tail ---\n{log_tail}",
                    )
                    item.update({
                        "status": "failed",
                        "failure_category": type(error).__name__,
                        "retryable": True,
                        "artifacts": [str(failure_path.relative_to(PACKAGE_ROOT))],
                        "interim_observation": str(error).replace("|", "/"),
                    })
                    print(f"FAILED {case_id} wall={elapsed}s error={error}", flush=True)
                save_state(state)
                if item["status"] == "success":
                    try:
                        completed_count = refresh_progress_workbook(require_all=False)
                        print(
                            f"PROGRESS_XLSX updated={completed_count}/{len(CASES)} "
                            f"path={RESULT_XLSX}",
                            flush=True,
                        )
                    except Exception as error:
                        print(f"PROGRESS_XLSX_FAILED {case_id}: {error}", flush=True)
                completed.append(case_id)
            for case_id in completed:
                del active[case_id]
            if queue or active:
                time.sleep(1)
    finally:
        for run in active.values():
            if run.process.poll() is None:
                run.process.terminate()
                try:
                    run.process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    run.process.kill()
            run.log_stream.close()
        shutil.rmtree(temp_root, ignore_errors=True)

    print(f"RUN_END failures={failures} stopped={STOP_REQUESTED}", flush=True)
    if failures or STOP_REQUESTED:
        raise SystemExit(1)


def col_name(index: int) -> str:
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def workbook_cell(case: Case, metric_offset: int) -> str:
    return workbook_ref(case.test_num, case.case_num, metric_offset, formula=False)


def workbook_ref(test_num: int, case_num: int, metric_offset: int, formula: bool) -> str:
    block = (case_num - 1) // 4
    position = (case_num - 1) % 4
    row = 3 + test_num - 1 + block * 14
    col = 2 + position * 6 + metric_offset * 2 + (1 if formula else 0)
    return f"{col_name(col)}{row}"


def clear_cell(cell: ET.Element) -> None:
    cell.attrib.pop("t", None)
    for tag in ("f", "v"):
        element = cell.find(f"{{{XML_NS}}}{tag}")
        if element is not None:
            cell.remove(element)


def set_cell_value(cell: ET.Element, value: float) -> None:
    cell.set("t", "n")
    formula = cell.find(f"{{{XML_NS}}}f")
    if formula is not None:
        cell.remove(formula)
    value_element = cell.find(f"{{{XML_NS}}}v")
    if value_element is None:
        value_element = ET.SubElement(cell, f"{{{XML_NS}}}v")
    value_element.text = format(value, ".15g")


def set_formula(cell: ET.Element, formula_text: str, cached_value: float) -> None:
    cell.set("t", "n")
    formula = cell.find(f"{{{XML_NS}}}f")
    if formula is None:
        formula = ET.Element(f"{{{XML_NS}}}f")
        cell.insert(0, formula)
    formula.text = formula_text
    value_element = cell.find(f"{{{XML_NS}}}v")
    if value_element is None:
        value_element = ET.SubElement(cell, f"{{{XML_NS}}}v")
    value_element.text = format(cached_value, ".17g")


def completed_metrics() -> dict[str, list[float]]:
    metrics_by_case: dict[str, list[float]] = {}
    for case in CASES:
        try:
            _, metrics = validate_statistics(case)
        except (OSError, ValueError, csv.Error):
            continue
        metrics_by_case[case.case_id] = [
            round(metrics["mean_fct_us"], 2),
            round(metrics["max_fct_us"], 2),
            round(metrics["operator_completion_us"], 2),
        ]
    return metrics_by_case


def refresh_progress_workbook(require_all: bool) -> int:
    validate_inputs()
    metrics_by_case = completed_metrics()
    if require_all and len(metrics_by_case) != len(CASES):
        missing = [case.case_id for case in CASES if case.case_id not in metrics_by_case]
        raise ValueError(f"cannot finalize workbook; missing {len(missing)} cases: {', '.join(missing)}")

    with ZipFile(TEMPLATE_XLSX, "r") as source_zip:
        entries = [(info, source_zip.read(info.filename)) for info in source_zip.infolist()]
    payloads = {info.filename: data for info, data in entries}
    sheet_root = ET.fromstring(payloads["xl/worksheets/sheet1.xml"])
    cells = {
        cell.attrib["r"]: cell
        for cell in sheet_root.findall(f".//{{{XML_NS}}}c")
        if "r" in cell.attrib
    }
    missing_cells: list[str] = []
    # Clear all twelve case blocks first so no value from the old workbook is mistaken for new progress.
    for test_num in range(1, 11):
        for case_num in range(1, 13):
            for metric_offset in range(3):
                for formula in (False, True):
                    ref = workbook_ref(test_num, case_num, metric_offset, formula)
                    cell = cells.get(ref)
                    if cell is None:
                        missing_cells.append(ref)
                    else:
                        clear_cell(cell)

    for case in CASES:
        if case.case_id not in metrics_by_case:
            continue
        values = metrics_by_case[case.case_id]
        baseline_id = f"test{case.test_num:02d}_case01"
        baseline = metrics_by_case.get(baseline_id)
        for metric_offset, value in enumerate(values):
            value_ref = workbook_cell(case, metric_offset)
            value_cell = cells.get(value_ref)
            if value_cell is None:
                missing_cells.append(value_ref)
                continue
            set_cell_value(value_cell, value)
            formula_ref = workbook_ref(case.test_num, case.case_num, metric_offset, formula=True)
            formula_cell_element = cells.get(formula_ref)
            if formula_cell_element is None:
                missing_cells.append(formula_ref)
                continue
            if case.case_num == 1:
                set_formula(formula_cell_element, "0", 0.0)
            elif baseline is not None:
                baseline_ref = workbook_cell(CASE_BY_ID[f"test{case.test_num:02d}_case01"], metric_offset)
                cached = (value - baseline[metric_offset]) / baseline[metric_offset]
                set_formula(formula_cell_element, f"({value_ref}-${baseline_ref[0]}${re.search(r'\d+', baseline_ref).group(0)})/${baseline_ref[0]}${re.search(r'\d+', baseline_ref).group(0)}", cached)
    if missing_cells:
        raise ValueError("template is missing mapped cells: " + ", ".join(sorted(set(missing_cells))))
    payloads["xl/worksheets/sheet1.xml"] = ET.tostring(sheet_root, encoding="utf-8", xml_declaration=True)

    workbook_root = ET.fromstring(payloads["xl/workbook.xml"])
    calc_pr = workbook_root.find(f"{{{XML_NS}}}calcPr")
    if calc_pr is None:
        calc_pr = ET.SubElement(workbook_root, f"{{{XML_NS}}}calcPr")
    calc_pr.set("calcMode", "auto")
    calc_pr.set("fullCalcOnLoad", "1")
    calc_pr.set("forceFullCalc", "1")
    payloads["xl/workbook.xml"] = ET.tostring(workbook_root, encoding="utf-8", xml_declaration=True)

    temp_path = RESULT_XLSX.with_name(RESULT_XLSX.name + ".tmp")
    with ZipFile(temp_path, "w") as output_zip:
        for info, _ in entries:
            replacement = payloads[info.filename]
            new_info = ZipInfo(info.filename, date_time=info.date_time)
            new_info.compress_type = info.compress_type or ZIP_DEFLATED
            new_info.comment = info.comment
            new_info.extra = info.extra
            new_info.internal_attr = info.internal_attr
            new_info.external_attr = info.external_attr
            new_info.create_system = info.create_system
            output_zip.writestr(new_info, replacement)
    os.replace(temp_path, RESULT_XLSX)
    verify_workbook(metrics_by_case)
    return len(metrics_by_case)


def summarize() -> None:
    completed_count = refresh_progress_workbook(require_all=True)
    metrics_by_case = completed_metrics()
    write_metric_summary(metrics_by_case)
    print(f"WORKBOOK_OK cases={completed_count} output={RESULT_XLSX}", flush=True)


def verify_workbook(metrics_by_case: dict[str, list[float]]) -> None:
    with ZipFile(RESULT_XLSX, "r") as archive:
        bad = archive.testzip()
        if bad:
            raise ValueError(f"corrupt workbook member: {bad}")
        sheet_root = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    cells = {
        cell.attrib["r"]: cell
        for cell in sheet_root.findall(f".//{{{XML_NS}}}c")
        if "r" in cell.attrib
    }
    for case in CASES:
        if case.case_id not in metrics_by_case:
            continue
        for metric_offset, expected in enumerate(metrics_by_case[case.case_id]):
            ref = workbook_cell(case, metric_offset)
            value_element = cells[ref].find(f"{{{XML_NS}}}v")
            actual = float(value_element.text)
            if actual != expected:
                raise ValueError(f"workbook verification mismatch {ref}: {actual} != {expected}")


def write_metric_summary(metrics_by_case: dict[str, list[float]]) -> None:
    path = PACKAGE_ROOT / "metrics-summary.csv"
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow([
            "case_id", "case_dir", "mean_fct_us", "max_fct_us", "operator_completion_us",
            "mean_vs_standard", "max_vs_standard", "operator_vs_standard",
        ])
        for case in CASES:
            if case.case_id not in metrics_by_case:
                continue
            values = metrics_by_case[case.case_id]
            baseline = metrics_by_case.get(f"test{case.test_num:02d}_case01")
            deltas = [
                0.0 if case.case_num == 1 else ((value - base) / base if baseline else "")
                for value, base in zip(values, baseline or [1.0, 1.0, 1.0])
            ]
            writer.writerow([case.case_id, str(case.repo_relative), *values, *deltas])


def status() -> None:
    state = load_state()
    counts: dict[str, int] = {}
    for item in state["cases"].values():
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    print(json.dumps(counts, ensure_ascii=False, sort_keys=True))
    for case in CASES:
        item = state["cases"][case.case_id]
        if item["status"] in {"running", "failed"}:
            print(f"{case.case_id} {item['status']} {item.get('interim_observation', '')}")


def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("prepare", help="validate inputs, snapshot configs, apply profile, write package")
    run_parser = subparsers.add_parser("run", help="run up to two cases concurrently")
    run_parser.add_argument("--only", help="comma-separated case ids")
    run_parser.add_argument("--canary", action="store_true", help="run test01_case01 and test08_case08")
    run_parser.add_argument("--retry-failed", action="store_true")
    subparsers.add_parser("summarize", help="generate and verify the result workbook")
    subparsers.add_parser("progress", help="refresh the live workbook from completed cases")
    subparsers.add_parser("restore", help="restore all 64 network_attribute.txt snapshots")
    subparsers.add_parser("status", help="print batch status")
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    if args.command == "prepare":
        prepare()
    elif args.command == "run":
        run_cases(args.only, args.canary, args.retry_failed)
    elif args.command == "summarize":
        summarize()
    elif args.command == "progress":
        completed_count = refresh_progress_workbook(require_all=False)
        print(f"PROGRESS_XLSX updated={completed_count}/{len(CASES)} path={RESULT_XLSX}")
    elif args.command == "restore":
        restore()
    elif args.command == "status":
        status()


if __name__ == "__main__":
    main()
