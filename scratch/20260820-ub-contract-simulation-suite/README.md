# UB Contract Simulation Suite

This package contains 25 small, contract-traceable OpenUSim cases and their completed results.
It separates topology, collective traffic, protocol behavior, and network algorithms by UB
protocol layer.

Use `demo-commands.md` for copy-pasteable commands and short introductions to every case.
The accepted result snapshot is stored in `BASELINE-20260820.md` and the compressed
archive under `archive/`. The latest full rerun was completed on 2026-08-20; its durable run
record is `run-ledger.md`.

## Layout

```text
experiment-plan.md
contract-coverage.yaml
matrix.yaml
command-manifest.yaml
run-ledger.md
demo-commands.md
BASELINE-20260820.md
shared/
cases/
results/
archive/
```

Every contract item has exactly one primary case in `contract-coverage.yaml`. Reused topology and
traffic definitions live under `shared/`; reuse does not remove the per-case specification or its
expected result.
