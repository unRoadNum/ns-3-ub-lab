# TEN v3 32-rank results

`ten_v3_ub_comparison.csv` preserves all 100 cases, including 98 completed UB cases and two UB timeouts. Empty UB times mean unavailable, not zero.

UB values were preserved from `../ack-tail-comparison-20260907/comparison.csv` (1 ns rows), not rerun. Source SHA256: `a1454b63275558e6e3779a7c3e342b60f097a0c80d294cfd3887ba553368054e`. UB metric: max(taskCompletesTime(us)), with completion gated by the retained `../execution-records/` statuses. Original verification recorded earliest task start as zero.

TEN values and internal wallclock come from this directory's 100 case-level `ten_summary.json` files, excluding `smoke/`. TEN model v3 uses 26-byte ACK, 4096-byte MTU and 1 ns time step. Seeds are preserved per case. TEN time is an ordering score; absolute comparison is an observed diagnostic, not a guarantee of a timing bound.

Recomputed from the saved CSV before removal of the old directory: 187/193 pairwise matches (96.8912%), comparing only within block_id. Exact ties count as matching only when both models tie. No overestimate among 98 completed UB cases. Internal wallclock sum for those 98 cases: 19821.148899996842 ms.

Deletion of the old directory was requested after CSV verification, but automatic command review blocked the recursive removal. The old directory has not been removed by this migration. Old v2 outputs and diagnostic attempts are not copied here. `run_manifest.json` and `run_intid_100.ps1` retain historical references to that directory; the old runner depends on it and cannot run unchanged after deletion. For future runs, use parameters from `run_manifest.json` or this CSV and inputs in `../cases/`. `preserve_comparison.py` records the one-time migration and also requires the old source if rerun.
