# Complete Archive Contents

This archive is an overlay snapshot for the clean contract-suite checkout. Extract it at the
repository root when the matching simulator checkout is available.

Included:

- the 25-case contract package under `scratch/20260820-ub-contract-simulation-suite/`
- the current standalone `scratch/dcqcn-paper-fig10-reproduction/` case and its analysis outputs
- the package generation, execution, verification, and plotting scripts
- the `scratch/ns-3-ub-tools` source snapshot used by case generation
- the OpenUSim run-script package, the current runtime parameter catalog, and the changed focused
  script test
- the selected production source files that add `opType` to task-keyed protocol runlog records:
  `src/unified-bus/model/ub-traffic-gen.cc`, `src/unified-bus/model/ub-traffic-gen.h`, and
  `src/unified-bus/model/ub-utils.cc`, plus the matching trace-observability reference
- repository and submodule provenance under `provenance/`

The archive preserves raw traces, parsed traces, derived CSV files, figures, console logs, and
planning metadata. It does not contain the ns-3 source tree, compiled binaries, build directories,
virtual environments, Git metadata, temporary PDF renders, or the old 20260521 DCQCN/CAQM cases.
The three selected production source files are an explicit overlay for the runlog change; the rest
of the ns-3 source tree remains excluded.

The archive and its checksum are kept outside the archive payload to avoid nesting one archive
inside another.
