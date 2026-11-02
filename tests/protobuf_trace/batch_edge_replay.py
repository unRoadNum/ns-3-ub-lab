#!/usr/bin/env python3
"""Collection-only small/high-entropy cases; all decoding/export uses Python tools.

Run under the shared resource flock. This is supplementary negative-case evidence,
not a whole-simulation performance comparison. Outputs are new-only.
"""

import argparse
import hashlib
import io
import json
from pathlib import Path
import random
import struct
import subprocess
import sys

from benchmark import digest, measured, save


def frame_shapes(path):
    """Inspect test framing only, after public reader validation; bodies stay opaque."""
    data = path.read_bytes()
    stream = io.BytesIO(data)
    stream.seek(52 + struct.unpack_from("<I", data, 48)[0])

    def integer():
        value = 0
        for i in range(5):
            byte = stream.read(1)[0]
            value |= (byte & 127) << (7 * i)
            if byte < 128:
                return value
        raise ValueError("invalid test framing")

    shapes = []
    while (size := integer()) != 0:
        end = stream.tell() + size - 1
        representation = stream.read(1)[0]
        shapes.append([representation, integer()])
        stream.seek(end)
    return shapes


def run(package, tools, helper):
    if package.exists():
        raise RuntimeError("new output directory required")
    package.mkdir(parents=True)
    sys.path.insert(0, str(tools))
    from trace_analysis.api import open_trace, export_trace

    generator = random.Random(20261102)
    cases = []
    for kind, prefix in ((3, "Port"), (5, "Queue")):
        for scenario, count in (("single", 1), ("entropy", 257)):
            binary = b"UTRPLY1\0" + struct.pack("<IIII", kind, count, 0, 0)
            for i in range(count):
                # Alternate legal extremes so adjacent subtraction must end the block.
                time = -(2**63) if i % 2 == 0 else 2**63 - 1
                binary += struct.pack("<q", time)
                if kind == 3:
                    binary += struct.pack("<III", 1 + i % 2, generator.getrandbits(32),
                                          generator.getrandbits(32))
                else:
                    for _ in range(2):
                        label = hashlib.sha256(generator.randbytes(32)).hexdigest().encode()
                        binary += struct.pack("<I", len(label)) + label
                    binary += struct.pack("<I", generator.getrandbits(32))
                    binary += b"\0" * (2 * 5 + 4 * 9)
            name = f"{prefix}-{scenario}"
            source = package / f"{name}.bin"
            source.write_bytes(binary)
            formats = []
            expected = None
            expected_typed = None
            for fmt in ("protobuf", "protobuf-batch"):
                destination = package / name / fmt
                process = measured([str(helper), str(source), str(destination), fmt, "5"],
                                   Path.cwd(), package, f"{name}-{fmt}", 60)
                timing = [json.loads(line) for line in
                          (package / f"{name}-{fmt}.log").read_text().splitlines()]
                outputs = sorted(destination.glob("run-*"))
                if ([case.name for case in outputs] != [f"run-{i}" for i in range(5)]
                        or [row.get("repetition") for row in timing] != list(range(5))
                        or any(row.get("records") != count for row in timing)):
                    raise RuntimeError("missing measured repetition")
                for case in outputs:
                    raw = case / "runlog/protobuf"
                    path = next(raw.glob("*.pbtrace"))
                    with open_trace(path) as reader:
                        typed = [row.fields for row in reader]
                        if len(typed) != count or reader.status.state != "complete":
                            raise RuntimeError("incomplete edge-case archive")
                    export_trace(case, output_dir=case / "view")
                    csv = next((case / "view").glob("*.csv")).read_bytes()
                    if expected is None:
                        expected, expected_typed = csv, typed
                    if csv != expected or typed != expected_typed:
                        raise RuntimeError("edge-case value/order/CSV mismatch")
                    if fmt == "protobuf-batch":
                        shapes = frame_shapes(path)
                        if not all(rep == 0 and rows == 1 for rep, rows in shapes):
                            raise RuntimeError("edge-case raw choice not exercised")
                formats.append(dict(format=fmt, timing=timing, process=process,
                                    csv_sha256=hashlib.sha256(expected).hexdigest(),
                                    frame_shapes=shapes if fmt.endswith("batch") else None))
            cases.append(dict(name=name, count=count, input_sha256=digest(source), formats=formats))
    save(package / "complete.json", dict(status="passed", helper_sha256=digest(helper),
                                        library_sha256=digest(Path("build/lib/libns3.44-unified-bus.so")),
                                        cases=cases))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--helper", type=Path, required=True)
    args = parser.parse_args()
    run(args.package.resolve(), args.tools.resolve(), args.helper.resolve())
