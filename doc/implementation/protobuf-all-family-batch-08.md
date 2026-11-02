# Complete production Python processing

Main base9521b806a and tools base54a23217. Ticket08 removes measured Python conversion/object
overhead while retaining the original frame decoder, metric accounting, special CSV formatting,
recovery and publication boundaries. It does not change C++ recording, protocol behavior,
sampling, public CSV/report schemas or defaults.

Port typed ingestion shares the minimally extracted original endpoint accounting and preserves
float conversion order. Task/Packet statistics still use the original extractors; other families
fully validate without converting unused fields to strings. The original frame decoder was
extracted and its old row caller characterized before connecting batch consumers. Row/batch
interleaving shares pending rows, counts, footer and error state. Recovery uses that same frame
boundary. Quotas still validate the remaining selected suffix before publishing.

Export maps validated simple-family columns directly to the original CSV writer. Arrays,
booleans, floating presentation, rerouting sentinels and other special values retain the original
formatter. Legacy CSV/text/gzip imports remain independent of the optional Protobuf runtime.
The batch reader API and its whole-frame validation/early-close semantics are documented.

The complete normal Python CLI processes the original64-host logical workload in3/3:736 streams,
265,953,028 rows and11,736,029,548 actual CSV bytes. Every CSV hash/count/byte matches the frozen
ordered inventory. Both reports match ticket01 and a new legacyCSV parse; canonical, source and
raw inventories also match. This large case has five active families; independent nonempty
production fixtures cover all18. Bounded prefix profiles identify avoidable work but do not
substitute for full processing or establish stable whole-case speedup.

124 affected Python tests,42 reference checks, actual18-family fixtures and all four parallel
reader modes pass. Standards review found one suspended-generator close bug; a failing regression
proved it and an open check on every resume fixed it. The final full suite and independent
recheck pass. Both review axes report no remaining actionable issue.

Production tools were frozen before launch. Exact launcher/verifier/helper/oracle source bindings
were first recorded during processing and independently rechecked through completion; this is
explicitly a post-launch audit, not launch-time attestation. The execution record distinguishes
requested generic seed/run1/1 from the runners' inherited effective seed10/run1. Failed attempts
and the restoration of seven profiling-created caches in the baseline tools copy remain visible.

[Results and measured limits](../benchmarks/protobuf-all-family-batch/08/report.md),
[validation](../benchmarks/protobuf-all-family-batch/08/validation.json),
[reviews](../benchmarks/protobuf-all-family-batch/08/review.md) and provenance retain exact commands,
profiles, reports, inventories, patches, source snapshots and failed/final runs. Multi-GiB raw and
real CSV payloads remain at the recorded local paths; the Git evidence archive has explicit
exclusions. The300s offline target is a challenge, separate from complete processing. Formal
matched collection CPU/space acceptance and any Protobuf default switch remain ticket09.

Knowledge sources: the old production reader/exporter/metric implementations and tests; frozen
ticket01 views/reports; ADR0033/0034; trace-observability, throughput-evidence,
spec-to-toolchain and controlled-experiment-method. No new UB protocol interpretation or
unavailable specification-PDF assumption. No push, merge, new worktree or delegated implementation.
