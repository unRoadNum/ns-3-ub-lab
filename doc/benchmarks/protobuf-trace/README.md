# Protobuf trace collection benchmark

The 2026-11-01 experiment satisfies its pre-registered **collection-time and raw-space** goals
on this host. It does not establish an end-to-end speedup: direct PB analysis is substantially
slower. All 48 planned cases completed and their complete CSV views, record counts, task/throughput
reports and canonical sets matched the original CSV control. No fields or rows were omitted,
sorted or normalized for comparison.

| Primary block | Original CSV median s | PB median s | Collection reduction | Raw-space reduction |
| --- | --- | --- | --- | --- |
| Clos balanced | 3.3938 | 3.1373 | 7.56% | 21.77% |
| Clos detailed | 4.6981 | 4.2169 | 10.24% | 22.16% |

Each value uses five formal repetitions after a warmup, with rotated treatment order. In both
blocks PB's slowest collection was faster than original CSV's fastest. The balanced separation
is only about 18 ms; this is the recorded five-run range criterion, not a population confidence
interval or a promise on other machines. Candidate CSV retains exact original CSV bytes; its
timing ranges overlap the original, so its performance effect remains inconclusive.

Direct analysis medians rise from 1.0759 to 17.9353 s (balanced, 16.67x), and 1.0859 to
20.7405 s (detailed, 19.10x). Optional full CSV export adds 24.2879/28.6303 s respectively.
These costs are measured separately and remain negative results. Small MPI/hybrid raw archives
grow from 30,489 to 32,040 bytes because the required metadata outweighs stream savings.
Small minimal PB collection was 0.3706 versus 0.3646 s for original CSV; all support cases have
only one observation, so no stable timing conclusion is drawn from them.

## Sealed experiment and evidence

- [Plan](20261101/experiment-plan.md), [matrix](20261101/matrix.yaml),
  [exact commands](20261101/command-manifest.yaml), [ledger](20261101/run-ledger.md).
- [Full report](20261101/report.md) and [machine-readable results](20261101/results.json)
  retain every warmup/formal/support observation, phases, CPU/RSS, bytes, family counts,
  analysis/export measurements, paired ratios and classifications.
- [Provenance](20261101/provenance.json) pins original main `c7f3253ed3f26232702ab40f7991d5879a3794d0`
  / tools `0fec3aedb7fe778b8282a5a1257a262a80d3029d`, and candidate main
  `98dc554302481fa597ffde337e0337d69aadb123` / tools `09a382bdccfeaebeae07acd8e5cc44363a82f9d8`.
  Only benchmark helpers/docs were dirty during execution; production sources were unchanged.
- [Evidence archive](20261101/evidence.tar.gz) and [SHA256 inventory](20261101/evidence-index.json)
  preserve all case inputs/resolved attributes/specs, metrics with full view/report/canonical
  hashes, command logs/resource measurements, runner snapshots, catalog, binary/library hashes,
  CMake caches, compiler/host information, pilot and preparation/failure evidence.
  The 7.6 GiB raw/view package remains locally at `scratch/20261101-protobuf-trace-benchmark/`;
  it is not embedded in Git. Archived paths identify the original host, not portable launch paths.

All simulation/build/test operations were serial. The matched release builds used GCC 13.3,
CMake 3.28.3/Ninja, MPI/MTP/tests enabled, examples disabled, and candidate PB enabled.
This Linux VMware machine exposes 16 vCPUs and about 23 GiB RAM; no dedicated-core or stable-host
frequency claim is made. CPU/RSS and logical file bytes are observations, not physical disk I/O
or fsync durability. MPI RSS is a launcher/descendant maximum, not aggregate live rank memory.

The bounded baseline-balanced pilot used byte multipliers 1, 8, 64, selecting 64 when the
run phase first exceeded one second and raw bytes remained below 256 MiB. The formal Clos
workload keeps eight tasks, each at 25,600,000 bytes; topology, routes, priority, phases, transport
mapping and protocol configuration stay fixed. Both builds expose the same 144 common parameter
defaults; only the new format global is absent in the baseline. The old `InitialRTO` alias is
resolved to the existing `BaseRTO` name in both versions without changing its value.

Initial preparation rejected that old alias before any simulation; the incomplete package is
retained. An initial case-gate harness read the wrong result key and was corrected before all
48 gates passed. Timeout/nonzero probes, and report/control-presence checks, were validated before
formal execution. No formal row failed, timed out, skipped or was retried. Summarizer regression
checks preserve noisy timing as inconclusive and retain failed measurements even without metrics.

## Reproduction

Use the [benchmark instructions](../../../tests/protobuf_trace/README.md) to build independent
baseline and candidate trees and prepare a **new** package. Do not execute the old manifest in
place or overwrite any sealed case. Extract `evidence.tar.gz` into a fresh directory if exact
resolved inputs are needed; `packages/20261101-protobuf-trace-benchmark/cases/` includes them all.
The archived `mpi-x1-support-candidate-csv` case supplies the ordered two-pair parallel reference.
The helper records new absolute commands and hashes for the new machine. Keep the scale at 64
for a direct workload repeat and report new timing separately; fresh results do not replace these.

The broader Clos DAG local/MPI canonical mismatch and missing `known.pcap` remain documented in
[implementation evidence](../../implementation/protobuf-trace.md). This benchmark does not resolve
those failures or establish ordering guarantees for concurrent global Packet UIDs. No further
performance work, compression or asynchronous writer was added to improve the result.
