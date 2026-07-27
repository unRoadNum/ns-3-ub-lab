# Post-Run Theory Validation

- Generated: `2026-07-27T10:40:29+08:00`
- Simulation time: `max(taskCompletesTime(us)) - min(taskStartTime(us))`
- Attainment: `T_theory / T_simulation`
- Complete timing: `44/45`
- Classification: pass=`9`, below-target=`35`, theory-bound-anomaly=`0`, failed-incomplete=`1`

| case_id | topology | algorithm | data_size | theory_us | simulation_us | attainment | completed/expected | execution_status | classification |
|---|---|---|---:|---:|---:|---:|---:|---|---|
| fullmesh-ar-ring-s64k | FullMesh | ar_ring | 64 KiB/rank | 2.972213333 | 5.485160000 | 0.541864473 | 1104/1104 | success | below-target |
| fullmesh-ar-ring-s4m | FullMesh | ar_ring | 4 MiB/rank | 161.241653333 | 167.708520000 | 0.961439844 | 1104/1104 | success | pass |
| fullmesh-ar-ring-s32m | FullMesh | ar_ring | 32 MiB/rank | 1286.713226667 | 1322.869960000 | 0.972667961 | 1104/1104 | success | pass |
| fullmesh-ar-nhr-s64k | FullMesh | ar_nhr | 64 KiB/rank | 2.612213333 | 3.254760000 | 0.802582474 | 240/240 | success | below-target |
| fullmesh-ar-nhr-s4m | FullMesh | ar_nhr | 4 MiB/rank | 160.881653333 | 165.718120000 | 0.970815101 | 240/240 | success | pass |
| fullmesh-ar-nhr-s32m | FullMesh | ar_nhr | 32 MiB/rank | 1286.353226667 | 1321.181800000 | 0.973638319 | 240/240 | success | pass |
| fullmesh-ar-rhd-s64k | FullMesh | ar_rhd | 64 KiB/rank | 5.189040000 | 5.719820000 | 0.907203374 | 144/144 | success | pass |
| fullmesh-ar-rhd-s4m | FullMesh | ar_rhd | 4 MiB/rank | 325.168560000 | 345.948060000 | 0.939934625 | 144/144 | success | pass |
| fullmesh-ar-rhd-s32m | FullMesh | ar_rhd | 32 MiB/rank | 2600.578480000 | 2760.725920000 | 0.941990822 | 144/144 | success | pass |
| ring-ar-ring-s64k | Physical Ring | ar_ring | 64 KiB/rank | 2.972213333 | 5.485160000 | 0.541864473 | 1104/1104 | success | below-target |
| ring-ar-ring-s4m | Physical Ring | ar_ring | 4 MiB/rank | 161.241653333 | 167.708520000 | 0.961439844 | 1104/1104 | success | pass |
| ring-ar-ring-s32m | Physical Ring | ar_ring | 32 MiB/rank | 1286.713226667 | 1322.869960000 | 0.972667961 | 1104/1104 | success | pass |
| ring-ar-nhr-s64k | Physical Ring | ar_nhr | 64 KiB/rank | 2.612213333 | 8.207220000 | 0.318282358 | 240/240 | success | below-target |
| ring-ar-nhr-s4m | Physical Ring | ar_nhr | 4 MiB/rank | 160.881653333 | 374.278740000 | 0.429844488 | 240/240 | success | below-target |
| ring-ar-nhr-s32m | Physical Ring | ar_nhr | 32 MiB/rank | 1286.353226667 | n/a | n/a | n/a/240 | timeout | failed-incomplete |
| ring-ar-rhd-s64k | Physical Ring | ar_rhd | 64 KiB/rank | 5.189040000 | 20.122040000 | 0.257878426 | 144/144 | success | below-target |
| ring-ar-rhd-s4m | Physical Ring | ar_rhd | 4 MiB/rank | 325.168560000 | 1226.203480000 | 0.265183198 | 144/144 | success | below-target |
| ring-ar-rhd-s32m | Physical Ring | ar_rhd | 32 MiB/rank | 2600.578480000 | 9822.056780000 | 0.264769237 | 144/144 | success | below-target |
| ndfm4x6-ar-ring-s64k | nDFM 4x6 | ar_ring | 64 KiB/rank | 2.972213333 | 10.156680000 | 0.292636308 | 1104/1104 | success | below-target |
| ndfm4x6-ar-ring-s4m | nDFM 4x6 | ar_ring | 4 MiB/rank | 161.241653333 | 311.753960000 | 0.517208036 | 1104/1104 | success | below-target |
| ndfm4x6-ar-ring-s32m | nDFM 4x6 | ar_ring | 32 MiB/rank | 1286.713226667 | 2468.252240000 | 0.521305402 | 1104/1104 | success | below-target |
| ndfm4x6-ar-nhr-s64k | nDFM 4x6 | ar_nhr | 64 KiB/rank | 2.612213333 | 6.101800000 | 0.428105368 | 240/240 | success | below-target |
| ndfm4x6-ar-nhr-s4m | nDFM 4x6 | ar_nhr | 4 MiB/rank | 160.881653333 | 330.398440000 | 0.486932243 | 240/240 | success | below-target |
| ndfm4x6-ar-nhr-s32m | nDFM 4x6 | ar_nhr | 32 MiB/rank | 1286.353226667 | 2635.823360000 | 0.488027099 | 240/240 | success | below-target |
| ndfm4x6-ar-rhd-s64k | nDFM 4x6 | ar_rhd | 64 KiB/rank | 5.189040000 | 8.850040000 | 0.586329553 | 144/144 | success | below-target |
| ndfm4x6-ar-rhd-s4m | nDFM 4x6 | ar_rhd | 4 MiB/rank | 325.168560000 | 488.351580000 | 0.665849305 | 144/144 | success | below-target |
| ndfm4x6-ar-rhd-s32m | nDFM 4x6 | ar_rhd | 32 MiB/rank | 2600.578480000 | 3908.125540000 | 0.665428593 | 144/144 | success | below-target |
| clos4l6s6hpl-ar-ring-s64k | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_ring | 64 KiB/rank | 2.972213333 | 19.227200000 | 0.154583784 | 1104/1104 | success | below-target |
| clos4l6s6hpl-ar-ring-s4m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_ring | 4 MiB/rank | 161.241653333 | 203.229880000 | 0.793395407 | 1104/1104 | success | below-target |
| clos4l6s6hpl-ar-ring-s32m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_ring | 32 MiB/rank | 1286.713226667 | 1442.394180000 | 0.892067678 | 1104/1104 | success | below-target |
| clos4l6s6hpl-ar-nhr-s64k | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_nhr | 64 KiB/rank | 2.612213333 | 7.870420000 | 0.331902660 | 240/240 | success | below-target |
| clos4l6s6hpl-ar-nhr-s4m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_nhr | 4 MiB/rank | 160.881653333 | 239.317840000 | 0.672250984 | 240/240 | success | below-target |
| clos4l6s6hpl-ar-nhr-s32m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_nhr | 32 MiB/rank | 1286.353226667 | 1886.000140000 | 0.682053622 | 240/240 | success | below-target |
| clos4l6s6hpl-ar-rhd-s64k | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_rhd | 64 KiB/rank | 5.189040000 | 12.541040000 | 0.413764728 | 144/144 | success | below-target |
| clos4l6s6hpl-ar-rhd-s4m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_rhd | 4 MiB/rank | 325.168560000 | 591.690560000 | 0.549558472 | 144/144 | success | below-target |
| clos4l6s6hpl-ar-rhd-s32m | Clos 4 leaf x 6 spine x 6 hosts/leaf | ar_rhd | 32 MiB/rank | 2600.578480000 | 4709.845520000 | 0.552157915 | 144/144 | success | below-target |
| df-p2a3h1g4-ar-ring-s64k | Dragonfly p=2/a=3/h=1/g=4 | ar_ring | 64 KiB/rank | 2.972213333 | 24.100620000 | 0.123325181 | 1104/1104 | success | below-target |
| df-p2a3h1g4-ar-ring-s4m | Dragonfly p=2/a=3/h=1/g=4 | ar_ring | 4 MiB/rank | 161.241653333 | 345.659360000 | 0.466475588 | 1104/1104 | success | below-target |
| df-p2a3h1g4-ar-ring-s32m | Dragonfly p=2/a=3/h=1/g=4 | ar_ring | 32 MiB/rank | 1286.713226667 | 2647.820520000 | 0.485951830 | 1104/1104 | success | below-target |
| df-p2a3h1g4-ar-nhr-s64k | Dragonfly p=2/a=3/h=1/g=4 | ar_nhr | 64 KiB/rank | 2.612213333 | 11.770700000 | 0.221925063 | 240/240 | success | below-target |
| df-p2a3h1g4-ar-nhr-s4m | Dragonfly p=2/a=3/h=1/g=4 | ar_nhr | 4 MiB/rank | 160.881653333 | 493.962700000 | 0.325695955 | 240/240 | success | below-target |
| df-p2a3h1g4-ar-nhr-s32m | Dragonfly p=2/a=3/h=1/g=4 | ar_nhr | 32 MiB/rank | 1286.353226667 | 4651.746500000 | 0.276531240 | 240/240 | success | below-target |
| df-p2a3h1g4-ar-rhd-s64k | Dragonfly p=2/a=3/h=1/g=4 | ar_rhd | 64 KiB/rank | 5.189040000 | 12.910800000 | 0.401914676 | 144/144 | success | below-target |
| df-p2a3h1g4-ar-rhd-s4m | Dragonfly p=2/a=3/h=1/g=4 | ar_rhd | 4 MiB/rank | 325.168560000 | 617.298420000 | 0.526760720 | 144/144 | success | below-target |
| df-p2a3h1g4-ar-rhd-s32m | Dragonfly p=2/a=3/h=1/g=4 | ar_rhd | 32 MiB/rank | 2600.578480000 | 4967.980320000 | 0.523467951 | 144/144 | success | below-target |

## Incomplete Cases

- `ring-ar-nhr-s32m`: wall-clock limit of 300 seconds exceeded; current process group terminated; simulation time and attainment are not available.
