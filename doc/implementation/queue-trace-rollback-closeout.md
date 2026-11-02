# Queue trace rollback integration closeout

Implementation: `8268ee48f` (`perf(trace): restore independent Queue batches across execution modes`).
Paired tools stay at `a8eb060794baa92c5b42fabe728b2c2303bedd83`.

The approved integration is complete: Queue uses the restored dedicated encoder and independent
buffering in the existing 3/3 development path, with sequential, MPI, MTP and hybrid support.
No new rank/owner restriction or runtime selector was introduced. Execution-owner transfer drains
the previous Queue tail and encoded chunks; final tails retain their actual execution owner.
Independent Queue state is explicitly excluded from writer budget/scratch statistics; peak RSS
is recorded separately. Other family codecs, CSV/1/1 and the default-release hold remain intact.

Configured ON/OFF builds, OFF CSV/capability checks, native trace suites, 13 integration tests,
10 reader/Queue boundary tests and 20 documentation checks passed. The integration tests cover
38 actual I/O fault cases, including 10 Queue-specific MPI/main and MTP/hybrid worker failures.
The new independence regression was observed failing before implementation and passing afterward.

The fresh original-case A/B pair completed with full ordered verification of all 736 files,
265,953,028 records and 11,736,029,548 CSV bytes in each case. Collection CPU fell 17.85%, total
raw bytes fell 12.83%, Queue bytes fell 14.63%, and peak RSS rose 5.04%. This is single-pair
descriptive evidence; it neither proves parallel speedup nor closes ticket09's release gates.

Separate source review and final source/binary/evidence hash checks passed. Exact original build
configs and logs are archived without whitespace normalization. The initial filename-inventory
preparation failure remains recorded; no simulation was retried or sample replaced.

[Integration detail](queue-trace-rollback.md) and
[report/evidence](../benchmarks/queue-trace-rollback/20261103/report.md) preserve the accepted
scope, commands, results, limitations and knowledge sources. Full raw/CSV artifacts and the
previous experiments remain local. No push or merge to another branch was performed.
