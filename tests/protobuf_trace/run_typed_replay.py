#!/usr/bin/env python3
"""Real values -> collection recorder -> production Python export/typed comparison.

Run under flock -x /tmp/openusim-trace-split-20261101/resource.lock. The simulator
library must already be built; this driver builds only its collection-side helper.
All outputs are new-only and small. CPU results describe bounded replay, not simulation.
"""

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from benchmark import digest, measured, save

ROOT = Path(__file__).resolve().parents[2]
REPLAY_STREAMS = {
    "Task": (1, "TaskTrace_node_0"), "Packet": (2, "PacketTrace_node_0"),
    "Port": (3, "PortTrace_node_0_port_0"), "Queue": (5, "QueueTrace_node_0_port_0"),
    "AllPacketPKT": (4, "AllPacketTrace_PKT_node_7"),
    "AllPacketACK": (4, "AllPacketTrace_ACK_node_7"),
    "AllPacketCONTROL": (4, "AllPacketTrace_CONTROL_node_7"),
    "TPGPhase": (6, "TPGPhaseTrace"),
    "Pfc": (7, "PfcTrace_node_5_port_0"),
    "PfcDynamic": (8, "PfcDynamicTrace_node_5_port_0"),
    "Cbfc": (9, "CbfcTrace_node_5_port_0"),
    "DcqcnMark": (10, "DcqcnMarkTrace_node_5_port_0"),
    "DcqcnCnp": (11, "DcqcnCnpTrace_node_5_tpn_9"),
    "DcqcnSender": (12, "DcqcnSenderTrace_node_5_tpn_9"),
    "CaqmAck": (13, "CaqmAckTrace_node_5_tpn_9"),
    "CaqmSender": (14, "CaqmSenderTrace_node_5_tpn_9"),
    "TpDebug": (15, "TpDebugTrace_node_5_tpn_9"),
    "Lifecycle": (16, "LifecycleTrace_node_7"),
    "ReliableRerouting": (17, "reliable_rerouting"),
    "ReliableReroutingOccupancy": (18, "reliable_rerouting_occupancy_events"),
}


def same_fields(actual, expected):
    return actual.keys() == expected.keys() and all(
        actual[name] == value or (
            isinstance(actual[name], float) and isinstance(value, float)
            and math.isnan(actual[name]) and math.isnan(value))
        for name, value in expected.items())


def run(package, tools, original, formats=("csv", "protobuf"), families=("Port", "Queue"), rows=65536):
    if package.exists():
        raise RuntimeError("replay output already exists")
    package.mkdir(parents=True)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.path.insert(0, str(tools))
    from extract_typed_replay import extract
    from trace_analysis.api import open_trace, export_trace

    library = ROOT / "build/lib/libns3.44-unified-bus.so"
    source = Path(__file__).with_name("typed_record_replay.cc")
    helper = package / "typed-record-replay"
    compiler = ["g++", "-std=c++20", "-O3", "-Wall", "-Wextra", "-Werror",
                "-isystem", str(ROOT / "build/include"), str(source),
                "-L" + str(ROOT / "build/lib"), "-Wl,-rpath," + str(ROOT / "build/lib"),
                "-lns3.44-unified-bus", "-lns3.44-core", "-o", str(helper)]
    save(package / "provenance.json", dict(
        library_sha256=digest(library), source_sha256=digest(source),
        cmake_cache_sha256=digest(ROOT / "cmake-cache/CMakeCache.txt"),
        compiler=subprocess.check_output(["g++", "--version"], text=True).splitlines()[0],
        linked_libraries=subprocess.check_output(["ldd", str(library)], text=True),
        python=sys.version,
        python_sources_sha256={name: digest(Path(__file__).with_name(name)) for name in (
            "run_typed_replay.py", "extract_typed_replay.py", "benchmark.py")},
        tools=str(tools), original=str(original), rows=rows, repetitions=5,
        boundary="CPU includes Initialize/Record/Finalize/manifest/Release, excludes input decoding; bounded replay only",
        source_main=subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip(),
        compile_argv=compiler))
    for name in ("run_typed_replay.py", "extract_typed_replay.py", "benchmark.py", "typed_record_replay.cc"):
        (package / ("source-" + name)).write_bytes(Path(__file__).with_name(name).read_bytes())
    measured(compiler, ROOT, package, "compile", 120)
    results = []
    for prefix in families:
        kind, stem = REPLAY_STREAMS[prefix]
        frozen = package / prefix / "input"
        source = original / (stem + ".pbtrace")
        extract(source, frozen, rows)
        for format in formats:
            output = package / prefix / format
            measurement = measured([str(helper), str(frozen / "input.bin"), str(output), format, "5"],
                                   ROOT, package, f"{prefix}-{format}", 120)
            logs = [json.loads(line) for line in
                    (package / f"{prefix}-{format}.log").read_text().splitlines()]
            cases = sorted(output.glob("run-*"))
            if ([path.name for path in cases] != [f"run-{i}" for i in range(5)]
                    or [row.get("repetition") for row in logs] != list(range(5))
                    or any(row.get("records") != rows for row in logs)):
                raise RuntimeError("replay must produce all five registered repetitions")
            repetitions = []
            for case in cases:
                if format.startswith("protobuf"):
                    view = case / "view"
                    info = export_trace(case, output_dir=view)
                    if not info["input_set_complete"] or info["records_exported"] != rows:
                        raise RuntimeError("incomplete replay export")
                else:
                    view = case / ("output" if kind in (17, 18) else "runlog")
                path = view / (stem + ".csv")
                if digest(path) != digest(frozen / "expected.csv"):
                    raise RuntimeError(f"replay CSV differs from original production view: {path}")
                is_pb = format.startswith("protobuf")
                raw = case / "runlog/protobuf" if is_pb else view
                read_path = raw / f"{stem}.{'pbtrace' if is_pb else 'csv'}"
                with open_trace(read_path) as reader, (frozen / "typed.jsonl").open() as typed:
                    count = 0
                    for record, expected in zip(reader, typed, strict=True):
                        # CSV was compared byte-for-byte above. Its legacy typed
                        # view can collapse present empty optional text to None.
                        # Binary presence stays strict; original double bits are
                        # checked separately even when the public value is NaN.
                        if is_pb and not same_fields(record.fields, json.loads(expected)):
                            raise RuntimeError(f"replay typed mismatch: {read_path}: {count}")
                        count += 1
                    if count != rows or (is_pb and reader.status.state != "complete"):
                        raise RuntimeError("replay record count or closure mismatch")
                if is_pb and 7 <= kind <= 18:
                    import struct
                    from trace_analysis.test_scalar_probe import scalar_values
                    unrounded, _ = scalar_values(read_path, rows)
                    expected_bits = [json.loads(line) for line in
                                     (frozen/"raw-double-bits.jsonl").read_text().splitlines()]
                    if len(expected_bits) != rows or any(
                            {name: struct.pack("<d", value[name]).hex() for name in bits} != bits
                            for value, bits in zip(unrounded, expected_bits, strict=True)):
                        raise RuntimeError("replay changed raw double bits")
                files = [p for p in raw.rglob("*") if p.is_file()]
                repetitions.append(dict(case=case.name, csv_sha256=digest(path), records=count,
                                        archive_bytes=sum(p.stat().st_size for p in files),
                                        allocated_bytes=sum(p.stat().st_blocks * 512 for p in files)))
            results.append(dict(family=prefix, kind=kind, format=format, process_measurement=measurement,
                                encode_measurements=logs,
                                repetitions=repetitions))
            save(package / "results.json", results)
    save(package / "complete.json", dict(status="passed", results=results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--formats", nargs="+", choices=("csv", "protobuf", "protobuf-batch"),
                        default=("csv", "protobuf"))
    parser.add_argument("--families", nargs="+", choices=tuple(REPLAY_STREAMS),
                        default=("Port", "Queue"))
    parser.add_argument("--rows", type=int, default=65536)
    args = parser.parse_args()
    run(args.package.resolve(), args.tools.resolve(), args.original.resolve(), args.formats,
        args.families, args.rows)
