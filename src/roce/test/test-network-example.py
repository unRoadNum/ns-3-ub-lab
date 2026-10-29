#!/usr/bin/env python3
"""Black-box acceptance of the formal RoCE case entry point, standard library only."""
import argparse
import functools
import pathlib
import subprocess
import tempfile


def fields(line):
    return dict(item.split("=", 1) for item in line.split()[1:] if "=" in item)


def rows(output, kind):
    return [fields(line) for line in output.splitlines() if line.startswith(kind + " ")]


def run_case(binary, config, workload=None, program_args=(), launcher=(), expect=0):
    with tempfile.TemporaryDirectory(prefix="roce-case-") as directory:
        path = pathlib.Path(directory)
        (path / "roce.conf").write_text(config)
        if workload is not None:
            (path / "workload.txt").write_text(workload)
        run = subprocess.run(
            [*launcher, str(binary), *program_args, "--NetworkProtocol=ROCE_V2", f"--case-path={path}"],
            capture_output=True, text=True, timeout=60)
        assert run.returncode == expect, run.stdout + run.stderr
        print(run.stdout, end="")
        print(run.stderr, end="")
        return run.stdout + run.stderr


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--binary", type=pathlib.Path, required=True)
    parser.add_argument("--execution", choices=["SERIAL", "MTP", "MPI", "HYBRID"], default="SERIAL")
    parser.add_argument("--mpi-launcher", default="mpiexec")
    args = parser.parse_args()
    binary = args.binary.resolve()
    run = functools.partial(run_case, binary, program_args=[f"--execution={args.execution}", "--mtp-threads=2"],
                            launcher=[args.mpi_launcher, "-n", "2"] if args.execution in ("MPI", "HYBRID") else [])
    root = pathlib.Path(__file__).resolve().parents[3]
    case = root / "src/roce/examples/cases/mixed"
    config = (case / "roce.conf").read_text()
    workload = (case / "workload.txt").read_text()
    for dcqcn, pfc in [(0, 0), (1, 0), (0, 1), (1, 1)]:
        print(f"CASE dcqcn={dcqcn} pfc={pfc}")
        output = run(config + f"\nDcqcnEnabled {dcqcn}\nEcnEnabled {dcqcn}\nPfcEnabled {pfc}\n", workload)
        results = rows(output, "RESULT")
        assert len(results) == 8, output
        assert {r["operation"] for r in results} == {"WRITE", "SEND", "READ", "CAS", "FAA"}
        assert all(r["status"] == "SUCCESS" and int(r["fct_ns"]) > 0 for r in results), output
        assert all(r["completed_bytes"] == r["payload_bytes"] for r in results)
        assert all(int(r["finish_ns"]) - int(r["submit_ns"]) == int(r["fct_ns"]) for r in results)
        ports = rows(output, "PORT")
        assert len(ports) == 6 and all(int(p["frames"]) > 0 for p in ports), output
        assert all(int(p["wire_bytes"]) == int(p["frame_bytes"]) + 20 * int(p["frames"]) for p in ports)
        endpoints = rows(output, "ENDPOINT")
        assert sum(int(e["executions"]) for e in endpoints) == 8
        assert sum(int(e["released"]) for e in endpoints) == 8
        assert all(int(e["owner_errors"]) == 0 for e in endpoints)
        if dcqcn:
            assert sum(int(e["cnp_rx"]) for e in endpoints) > 0, output
            assert sum(int(e["rate_cuts"]) for e in endpoints) > 0, output
            assert int(rows(output, "SWITCH")[0]["ecn_marks"]) > 0, output
        else:
            assert sum(int(e["cnp_rx"]) for e in endpoints) == 0
            assert int(rows(output, "SWITCH")[0]["ecn_marks"]) == 0
        if pfc:
            assert sum(int(p["pfc_pauses"]) for p in ports) > 0, output
        else:
            assert sum(int(p["pfc_pauses"]) for p in ports) == 0
        if args.execution in ("MTP", "HYBRID"):
            assert all(int(e["worker"]) > 0 for e in endpoints), output
    print("CASE bidirectional shared QP closes only after both planned operations finish")
    output = run("Workload workload.txt\nPathMtu 64\nRetryTimeoutNs 10000\n",
                 "0 1 3 3 1 WRITE 129 0 100\n1 0 3 3 1 SEND 129 0 100\n")
    assert len(rows(output, "RESULT")) == 2
    assert all(r["status"] == "SUCCESS" for r in rows(output, "RESULT")), output
    assert sum(int(e["released"]) for e in rows(output, "ENDPOINT")) == 2
    print("CASE default 5-byte Write")
    output = run("PayloadBytes 5\n")
    assert "time_ns=546" in output
    assert rows(output, "RESULT")[0]["fct_ns"] == "446"
    # Four full Ethernet frames: 86-byte Write and 66-byte ACK on both hops.
    ports = rows(output, "PORT")
    assert sum(int(p["frames"]) for p in ports) == 4
    assert sum(int(p["frame_bytes"]) for p in ports) == 304
    assert sum(int(p["wire_bytes"]) for p in ports) == 384
    assert sum(int(p["wire_time_ns"]) for p in ports) == 384
    print("CASE 4096 PMTU crosses the serialized MPI carrier without truncation")
    output = run("PayloadBytes 8195\nPathMtu 4096\nRetryTimeoutNs 100000\n")
    assert rows(output, "RESULT")[0]["completed_bytes"] == "8195"
    ports = rows(output, "PORT")
    assert sum(int(p["frames"]) for p in ports) == 8
    assert sum(int(p["frame_bytes"]) for p in ports) == 16928
    assert sum(int(p["wire_bytes"]) for p in ports) == 17088
    for operation, required in [("WRITE", 124), ("READ", 112), ("CAS", 72), ("FAA", 72)]:
        config = f"Operation {operation}\nPayloadBytes 64\nPathMtu 64\n"
        run(config + f"PortMtu {required}\n")
        output = run(config + f"PortMtu {required - 1}\n", expect=1)
        assert "known path MTU exceeded" in output and "RESULT " not in output
    print("CASE finite observation distinguishes a stalled uncommitted packet")
    output = run("PayloadBytes 64\nEgressQueueBytes 64\nStopTimeNs 500\n", expect=1)
    assert rows(output, "RESULT")[0]["status"] == "STALLED"
    for fault, reason in [("TTL", "drop_3"), ("NO_ROUTE", "drop_2")]:
        output = run(f"Fault {fault}\nPayloadBytes 129\nPathMtu 64\n", expect=1)
        assert rows(output, "RESULT")[0]["status"] == "RETRY_EXHAUSTED", output
        assert int(rows(output, "SWITCH")[0][reason]) > 1, output
    for fault in ["DROP_DATA", "DUPLICATE_DATA", "REORDER_DATA", "REORDER_RESPONSE", "REORDER_CONTROL"]:
        op = "READ" if fault == "REORDER_RESPONSE" else "WRITE"
        workload = f"0 1 3 3 1 {op} 129 0 100\n"
        if fault == "REORDER_CONTROL":
            workload += "0 1 3 3 2 WRITE 129 0 100\n"
        output = run(f"Fault {fault}\nWorkload workload.txt\nPathMtu 64\nRetryTimeoutNs 10000\n", workload)
        assert all(r["status"] == "SUCCESS" for r in rows(output, "RESULT")), output
        assert sum(int(e["executions"]) for e in rows(output, "ENDPOINT")) == len(rows(output, "RESULT")), output
        evidence = rows(output, "FAULT")[0]
        assert int(evidence["hits"]) > 0, output
        if fault.startswith("REORDER"):
            assert int(evidence["overtook"]) > 0, output
    # Three marked packets produce feedback that overtakes the held first CNP.
    output = run("Fault REORDER_CNP\nPayloadBytes 129\nPathMtu 64\nDcqcnEnabled 1\nEcnEnabled 1\nKminBytes 0\nKmaxBytes 1\nPmax 1\nCnpIntervalNs 1\nRetryTimeoutNs 200000\nStopTimeNs 5000000\n")
    assert rows(output, "RESULT")[0]["status"] == "SUCCESS", output
    assert int(rows(output, "FAULT")[0]["overtook"]) > 0, output
    print("PASS formal mixed/control matrix, lifecycle, MTU, faults, FCT and wire accounting")


if __name__ == "__main__":
    main()
