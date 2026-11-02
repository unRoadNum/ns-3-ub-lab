#!/usr/bin/env python3
"""Extract a bounded real typed prefix with the production Python reader.

The private little-endian replay transport is not a .pbtrace decoder. It contains
typed values already checked by open_trace, for the C++ collection-side recorder.
"""

import argparse
import csv
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import struct
import sys


def extract(source, destination, count):
    from trace_analysis.api import open_trace
    from trace_analysis.trace_export import _csv_fields

    if not 1 <= count <= 1_000_000:
        raise ValueError("replay prefix must contain 1..1000000 rows")
    if source.suffix != ".pbtrace":
        raise ValueError("typed replay input must be a Protobuf archive stream")
    destination.mkdir(parents=True, exist_ok=False)
    with open_trace(source) as reader:
        kind = reader.stream.trace_kind
        if kind not in range(1, 19):
            raise ValueError("unsupported replay family")
        raw_scalars = None
        if 7 <= kind <= 18:
            from trace_analysis.test_scalar_probe import scalar_values
            raw_scalars, _ = scalar_values(source, count)
        owner = reader.stream.owner
        with (destination / "input.bin").open("wb") as binary, (
            destination / "expected.csv"
        ).open("w", newline="", encoding="utf-8") as view, (
            destination / "typed.jsonl"
        ).open("w", encoding="utf-8") as typed:
            endpoint = owner["port"] if owner["port"] is not None else owner["tpn"] or 0
            binary.write(b"UTRPLY1\0" + struct.pack("<IIII", kind, count, owner["node"] or 0,
                                                   endpoint))
            if kind == 4:
                packet_type = owner["packet_type"].encode("utf-8")
                binary.write(struct.pack("<I", len(packet_type)) + packet_type)
            writer = csv.DictWriter(view, fieldnames=reader.columns, lineterminator="\n")
            writer.writeheader()
            for index in range(count):
                record = next(reader)
                fields = record.fields
                writer.writerow(_csv_fields(record))
                typed.write(json.dumps(fields, ensure_ascii=False, separators=(",", ":")) + "\n")
                binary.write(struct.pack("<q", fields["time_ns" if kind == 16 else "time_ps"]))
                def label(name):
                    value = fields[name].encode("utf-8")
                    binary.write(struct.pack("<I", len(value)) + value)

                def optional(name, code="I"):
                    value = fields[name]
                    binary.write(struct.pack("<B" + code, value is not None,
                                             0 if value is None else value))

                if 7 <= kind <= 18:
                    # Public fields retain their historical six-decimal view;
                    # private replay input uses the validated unrounded message.
                    values = raw_scalars[index]
                    for field in reader.record_class.DESCRIPTOR.fields:
                        if field.number == 1:
                            continue
                        value = values[field.name]
                        if field.has_presence:
                            binary.write(struct.pack("<B", value is not None))
                            if value is None:
                                value = field.default_value
                        if field.type == field.TYPE_STRING:
                            text = value.encode("utf-8")
                            binary.write(struct.pack("<I", len(text)) + text)
                        else:
                            code = {field.TYPE_DOUBLE: "d", field.TYPE_UINT32: "I",
                                    field.TYPE_UINT64: "Q", field.TYPE_SINT64: "q",
                                    field.TYPE_BOOL: "B"}[field.type]
                            binary.write(struct.pack("<" + code, value))
                elif kind == 1:
                    label("event")
                    binary.write(struct.pack("<I", fields["task_id"]))
                    for name in ("jetty_num", "ta_ssn"):
                        optional(name)
                elif kind == 2:
                    label("event")
                    label("transport")
                    for field in reader.record_class.DESCRIPTOR.fields:
                        if field.has_presence:
                            optional(field.name)
                elif kind == 3:
                    binary.write(struct.pack("<III", {"Port Tx": 1, "Port Rx": 2}[fields["event"]],
                                             fields["port_id"], fields["packet_size_bytes"]))
                elif kind == 4:
                    binary.write(struct.pack("<Q", fields["packet_uid"]))
                    optional("psn")
                    binary.write(struct.pack("<II", fields["src"], fields["dst"]))
                    optional("src_tpn")
                    optional("dst_tpn")
                    label("type")
                    binary.write(struct.pack("<B", fields["ack_info"] is not None))
                    if fields["ack_info"] is not None:
                        label("ack_info")
                    binary.write(struct.pack("<III", fields["size_bytes"], fields["task_id"],
                                             len(fields["path_nodes"])))
                    for values in zip(*(fields[name] for name in (
                            "path_nodes", "recv_ports", "send_ports", "recv_times_ns", "send_times_ns"))):
                        binary.write(struct.pack("<I", values[0]))
                        for value, code in zip(values[1:], ("I", "I", "q", "q")):
                            binary.write(struct.pack("<B" + code, value is not None,
                                                     0 if value is None else value))
                elif kind == 6:
                    binary.write(struct.pack("<IIIIIH", *(fields[name] for name in (
                        "src_node", "dst_node", "task_id", "member_count", "initial_index", "initial_port"))))
                    label("strategy")
                    for port in fields["member_ports"]:
                        binary.write(struct.pack("<H", port))
                else:
                    for name in ("event", "source"):
                        value = fields[name].encode("utf-8")
                        binary.write(struct.pack("<I", len(value)) + value)
                    binary.write(struct.pack("<I", fields["port_id"]))
                    for name, code in (("in_port", "I"), ("priority", "I"),
                                       ("out_port_voq_bytes", "Q"), ("egress_bytes", "Q"),
                                       ("total_bytes", "Q"), ("ingress_occupancy_bytes", "Q")):
                        value = fields[name]
                        binary.write(struct.pack("<B" + code, value is not None,
                                                 0 if value is None else value))
        if raw_scalars is not None:
            with (destination / "raw-double-bits.jsonl").open("w", encoding="utf-8") as bits:
                doubles = [field.name for field in reader.record_class.DESCRIPTOR.fields
                           if field.type == field.TYPE_DOUBLE]
                for values in raw_scalars:
                    bits.write(json.dumps({name: struct.pack("<d", values[name]).hex()
                                           for name in doubles}, sort_keys=True) + "\n")
        metadata = dict(source=str(source), stream=asdict(reader.stream), rows=count,
                        selection="first N records, original stream order",
                        source_status=asdict(reader.status),
                        integrity_boundary=("entire scalar source validated; bounded raw-value replay prefix" if raw_scalars is not None else
                                            "bounded prefix; full baseline separately validates complete archive"))
    metadata["files"] = {}
    for path in destination.iterdir():
        with path.open("rb") as data:
            metadata["files"][path.name] = dict(bytes=path.stat().st_size,
                                                sha256=hashlib.file_digest(data, "sha256").hexdigest())
    (destination / "provenance.json").write_text(json.dumps(metadata, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rows", type=int, default=65536)
    args = parser.parse_args()
    sys.path.insert(0, str(args.tools.resolve()))
    extract(args.source.resolve(), args.output.resolve(), args.rows)
