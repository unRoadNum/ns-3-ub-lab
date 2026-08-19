# Input Validation Report

- mode: `prepare-only`
- simulation invoked: **no**
- cases: `0/100` passed
- failed case count: `100`

## Global checks

| check | result |
|---|:---:|
| `matrix_case_count_100` | PASS |
| `matrix_unique_ids` | PASS |
| `required_package_artifacts` | PASS |
| `selection_complete_disjoint_partition` | PASS |
| `runtime_catalog_nonempty` | PASS |
| `runtime_catalog_has_required_keys` | PASS |
| `resolved_runtime_snapshot_identical` | PASS |
| `output_directories_unique` | PASS |
| `no_shared_case_output_root` | PASS |
| `no_simulation_program_or_outputs` | FAIL |

## Global errors

- simulation output exists: D:\Project\ns-3-ub\scratch\20260807-ten-32rank-ranking-validation\cases\clos8l4s__ar_fullmesh__1MB\runlog, D:\Project\ns-3-ub\scratch\20260807-ten-32rank-ranking-validation\cases\clos8l4s__ar_fullmesh__256KB\runlog, D:\Project\ns-3-ub\scratch\20260807-ten-32rank-ranking-validation\cases\clos8l4s__ar_fullmesh__4MB\runlog, D:\Project\ns-3-ub\scratch\20260807-ten-32rank-ranking-validation\cases\clos8l4s__ar_fullmesh__64KB\runlog, D:\Project\ns-3-ub\scratch\20260807-ten-32rank-ranking-validation\cases\clos8l4s__ar_nhr_oneshot__1MB\runlog

## Case checks

| case_id | topology | algorithm | payload bytes | result | failed checks |
|---|---|---|---:|:---:|---|
| `fullmesh32__ar_fullmesh__64KB` | `fullmesh32` | `ar_fullmesh` | 65536 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_ring__64KB` | `fullmesh32` | `ar_ring` | 65536 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_nhr__64KB` | `fullmesh32` | `ar_nhr` | 65536 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_nhr_oneshot__64KB` | `fullmesh32` | `ar_nhr_oneshot` | 65536 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_rhd__64KB` | `fullmesh32` | `ar_rhd` | 65536 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_fullmesh__64KB` | `ring32` | `ar_fullmesh` | 65536 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_ring__64KB` | `ring32` | `ar_ring` | 65536 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_nhr__64KB` | `ring32` | `ar_nhr` | 65536 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_nhr_oneshot__64KB` | `ring32` | `ar_nhr_oneshot` | 65536 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_rhd__64KB` | `ring32` | `ar_rhd` | 65536 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_fullmesh__64KB` | `ndfm4x8` | `ar_fullmesh` | 65536 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_ring__64KB` | `ndfm4x8` | `ar_ring` | 65536 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_nhr__64KB` | `ndfm4x8` | `ar_nhr` | 65536 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_nhr_oneshot__64KB` | `ndfm4x8` | `ar_nhr_oneshot` | 65536 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_rhd__64KB` | `ndfm4x8` | `ar_rhd` | 65536 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_fullmesh__64KB` | `clos8l4s` | `ar_fullmesh` | 65536 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_ring__64KB` | `clos8l4s` | `ar_ring` | 65536 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_nhr__64KB` | `clos8l4s` | `ar_nhr` | 65536 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_nhr_oneshot__64KB` | `clos8l4s` | `ar_nhr_oneshot` | 65536 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_rhd__64KB` | `clos8l4s` | `ar_rhd` | 65536 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_fullmesh__64KB` | `dragonfly32` | `ar_fullmesh` | 65536 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_ring__64KB` | `dragonfly32` | `ar_ring` | 65536 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_nhr__64KB` | `dragonfly32` | `ar_nhr` | 65536 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_nhr_oneshot__64KB` | `dragonfly32` | `ar_nhr_oneshot` | 65536 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_rhd__64KB` | `dragonfly32` | `ar_rhd` | 65536 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_fullmesh__256KB` | `fullmesh32` | `ar_fullmesh` | 262144 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_ring__256KB` | `fullmesh32` | `ar_ring` | 262144 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_nhr__256KB` | `fullmesh32` | `ar_nhr` | 262144 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_nhr_oneshot__256KB` | `fullmesh32` | `ar_nhr_oneshot` | 262144 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_rhd__256KB` | `fullmesh32` | `ar_rhd` | 262144 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_fullmesh__256KB` | `ring32` | `ar_fullmesh` | 262144 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_ring__256KB` | `ring32` | `ar_ring` | 262144 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_nhr__256KB` | `ring32` | `ar_nhr` | 262144 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_nhr_oneshot__256KB` | `ring32` | `ar_nhr_oneshot` | 262144 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_rhd__256KB` | `ring32` | `ar_rhd` | 262144 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_fullmesh__256KB` | `ndfm4x8` | `ar_fullmesh` | 262144 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_ring__256KB` | `ndfm4x8` | `ar_ring` | 262144 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_nhr__256KB` | `ndfm4x8` | `ar_nhr` | 262144 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_nhr_oneshot__256KB` | `ndfm4x8` | `ar_nhr_oneshot` | 262144 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_rhd__256KB` | `ndfm4x8` | `ar_rhd` | 262144 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_fullmesh__256KB` | `clos8l4s` | `ar_fullmesh` | 262144 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_ring__256KB` | `clos8l4s` | `ar_ring` | 262144 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_nhr__256KB` | `clos8l4s` | `ar_nhr` | 262144 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_nhr_oneshot__256KB` | `clos8l4s` | `ar_nhr_oneshot` | 262144 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_rhd__256KB` | `clos8l4s` | `ar_rhd` | 262144 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_fullmesh__256KB` | `dragonfly32` | `ar_fullmesh` | 262144 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_ring__256KB` | `dragonfly32` | `ar_ring` | 262144 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_nhr__256KB` | `dragonfly32` | `ar_nhr` | 262144 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_nhr_oneshot__256KB` | `dragonfly32` | `ar_nhr_oneshot` | 262144 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_rhd__256KB` | `dragonfly32` | `ar_rhd` | 262144 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_fullmesh__1MB` | `fullmesh32` | `ar_fullmesh` | 1048576 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_ring__1MB` | `fullmesh32` | `ar_ring` | 1048576 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_nhr__1MB` | `fullmesh32` | `ar_nhr` | 1048576 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_nhr_oneshot__1MB` | `fullmesh32` | `ar_nhr_oneshot` | 1048576 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_rhd__1MB` | `fullmesh32` | `ar_rhd` | 1048576 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_fullmesh__1MB` | `ring32` | `ar_fullmesh` | 1048576 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_ring__1MB` | `ring32` | `ar_ring` | 1048576 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_nhr__1MB` | `ring32` | `ar_nhr` | 1048576 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_nhr_oneshot__1MB` | `ring32` | `ar_nhr_oneshot` | 1048576 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_rhd__1MB` | `ring32` | `ar_rhd` | 1048576 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_fullmesh__1MB` | `ndfm4x8` | `ar_fullmesh` | 1048576 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_ring__1MB` | `ndfm4x8` | `ar_ring` | 1048576 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_nhr__1MB` | `ndfm4x8` | `ar_nhr` | 1048576 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_nhr_oneshot__1MB` | `ndfm4x8` | `ar_nhr_oneshot` | 1048576 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_rhd__1MB` | `ndfm4x8` | `ar_rhd` | 1048576 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_fullmesh__1MB` | `clos8l4s` | `ar_fullmesh` | 1048576 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_ring__1MB` | `clos8l4s` | `ar_ring` | 1048576 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_nhr__1MB` | `clos8l4s` | `ar_nhr` | 1048576 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_nhr_oneshot__1MB` | `clos8l4s` | `ar_nhr_oneshot` | 1048576 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_rhd__1MB` | `clos8l4s` | `ar_rhd` | 1048576 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_fullmesh__1MB` | `dragonfly32` | `ar_fullmesh` | 1048576 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_ring__1MB` | `dragonfly32` | `ar_ring` | 1048576 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_nhr__1MB` | `dragonfly32` | `ar_nhr` | 1048576 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_nhr_oneshot__1MB` | `dragonfly32` | `ar_nhr_oneshot` | 1048576 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_rhd__1MB` | `dragonfly32` | `ar_rhd` | 1048576 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_fullmesh__4MB` | `fullmesh32` | `ar_fullmesh` | 4194304 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_ring__4MB` | `fullmesh32` | `ar_ring` | 4194304 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_nhr__4MB` | `fullmesh32` | `ar_nhr` | 4194304 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_nhr_oneshot__4MB` | `fullmesh32` | `ar_nhr_oneshot` | 4194304 | FAIL | simulation_not_executed_for_case |
| `fullmesh32__ar_rhd__4MB` | `fullmesh32` | `ar_rhd` | 4194304 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_fullmesh__4MB` | `ring32` | `ar_fullmesh` | 4194304 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_ring__4MB` | `ring32` | `ar_ring` | 4194304 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_nhr__4MB` | `ring32` | `ar_nhr` | 4194304 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_nhr_oneshot__4MB` | `ring32` | `ar_nhr_oneshot` | 4194304 | FAIL | simulation_not_executed_for_case |
| `ring32__ar_rhd__4MB` | `ring32` | `ar_rhd` | 4194304 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_fullmesh__4MB` | `ndfm4x8` | `ar_fullmesh` | 4194304 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_ring__4MB` | `ndfm4x8` | `ar_ring` | 4194304 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_nhr__4MB` | `ndfm4x8` | `ar_nhr` | 4194304 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_nhr_oneshot__4MB` | `ndfm4x8` | `ar_nhr_oneshot` | 4194304 | FAIL | simulation_not_executed_for_case |
| `ndfm4x8__ar_rhd__4MB` | `ndfm4x8` | `ar_rhd` | 4194304 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_fullmesh__4MB` | `clos8l4s` | `ar_fullmesh` | 4194304 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_ring__4MB` | `clos8l4s` | `ar_ring` | 4194304 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_nhr__4MB` | `clos8l4s` | `ar_nhr` | 4194304 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_nhr_oneshot__4MB` | `clos8l4s` | `ar_nhr_oneshot` | 4194304 | FAIL | simulation_not_executed_for_case |
| `clos8l4s__ar_rhd__4MB` | `clos8l4s` | `ar_rhd` | 4194304 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_fullmesh__4MB` | `dragonfly32` | `ar_fullmesh` | 4194304 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_ring__4MB` | `dragonfly32` | `ar_ring` | 4194304 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_nhr__4MB` | `dragonfly32` | `ar_nhr` | 4194304 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_nhr_oneshot__4MB` | `dragonfly32` | `ar_nhr_oneshot` | 4194304 | FAIL | simulation_not_executed_for_case |
| `dragonfly32__ar_rhd__4MB` | `dragonfly32` | `ar_rhd` | 4194304 | FAIL | simulation_not_executed_for_case |

The checks cover host/rank=32, topology identity and exact edge construction, forwardDelay, byte-valued traffic and fixed algorithm, deterministic single shortest routes with link-ID tie breaking, identical resolved runtime attributes, and output-directory collision safety.

No `./ns3 run` or simulation executable is part of this validation.
