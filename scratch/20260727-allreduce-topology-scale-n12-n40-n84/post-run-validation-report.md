# Post-Run Theory Validation

- Generated: `2026-07-27T15:13:54+08:00`
- Simulation time: `max(taskCompletesTime(us)) - min(taskStartTime(us))`
- Attainment: `T_theory / T_simulation`
- Complete timing: `45/45`
- Classification: absolute-pass=`12`, below-target=`33`, theory-bound-anomaly=`0`, failed-incomplete=`0`
- Scope: absolute attainment validation only; scaling factors and trend interpretation are not evaluated here.

| case_id | block_id | role | topology | algorithm | effective_variant | N | theory_us | simulation_us | attainment | completed/expected | execution_status | classification |
|---|---|---|---|---|---|---:|---:|---:|---:|---:|---|---|
| fullmesh-ar-ring-n012 | fullmesh-ar-ring-scale | control | FullMesh | ar_ring | ring | 12 | 154.011146667 | 158.992360000 | 0.968670109 | 264/264 | success | absolute-pass |
| fullmesh-ar-nhr-n012 | fullmesh-ar-nhr-scale | control | FullMesh | ar_nhr | nonuniform_hierarchical_ring | 12 | 153.871146667 | 158.371120000 | 0.971585897 | 96/96 | success | absolute-pass |
| fullmesh-ar-rhd-n012 | fullmesh-ar-rhd-scale | control | FullMesh | ar_rhd | recursive_halving_doubling_non_power_of_two | 12 | 314.662800000 | 334.184220000 | 0.941584854 | 56/56 | success | absolute-pass |
| ring-ar-ring-n012 | ring-ar-ring-scale | control | Physical Ring | ar_ring | ring | 12 | 154.011146667 | 158.992360000 | 0.968670109 | 264/264 | success | absolute-pass |
| ring-ar-nhr-n012 | ring-ar-nhr-scale | control | Physical Ring | ar_nhr | nonuniform_hierarchical_ring | 12 | 153.871146667 | 287.575460000 | 0.535063551 | 96/96 | success | below-target |
| ring-ar-rhd-n012 | ring-ar-rhd-scale | control | Physical Ring | ar_rhd | recursive_halving_doubling_non_power_of_two | 12 | 314.662800000 | 681.400140000 | 0.461788576 | 56/56 | success | below-target |
| ndfm3x4-ar-ring-n012 | ndfm-ar-ring-scale | control | nDFM 3x4 | ar_ring | ring | 12 | 154.011146667 | 274.980680000 | 0.560079881 | 264/264 | success | below-target |
| ndfm3x4-ar-nhr-n012 | ndfm-ar-nhr-scale | control | nDFM 3x4 | ar_nhr | nonuniform_hierarchical_ring | 12 | 153.871146667 | 249.485820000 | 0.616753075 | 96/96 | success | below-target |
| ndfm3x4-ar-rhd-n012 | ndfm-ar-rhd-scale | control | nDFM 3x4 | ar_rhd | recursive_halving_doubling_non_power_of_two | 12 | 314.662800000 | 382.009260000 | 0.823704640 | 56/56 | success | below-target |
| clos3l4s4hpl-ar-ring-n012 | clos-ar-ring-scale | control | Clos 3L x 4S x 4H/L | ar_ring | ring | 12 | 154.011146667 | 180.644500000 | 0.852564826 | 264/264 | success | below-target |
| clos3l4s4hpl-ar-nhr-n012 | clos-ar-nhr-scale | control | Clos 3L x 4S x 4H/L | ar_nhr | nonuniform_hierarchical_ring | 12 | 153.871146667 | 275.477300000 | 0.558561982 | 96/96 | success | below-target |
| clos3l4s4hpl-ar-rhd-n012 | clos-ar-rhd-scale | control | Clos 3L x 4S x 4H/L | ar_rhd | recursive_halving_doubling_non_power_of_two | 12 | 314.662800000 | 435.602980000 | 0.722361449 | 56/56 | success | below-target |
| df-p2a2h1g3-ar-ring-n012 | dragonfly-ar-ring-scale | control | Dragonfly p=2/a=2/h=1/g=3 | ar_ring | ring | 12 | 154.011146667 | 340.770880000 | 0.451949259 | 264/264 | success | below-target |
| df-p2a2h1g3-ar-nhr-n012 | dragonfly-ar-nhr-scale | control | Dragonfly p=2/a=2/h=1/g=3 | ar_nhr | nonuniform_hierarchical_ring | 12 | 153.871146667 | 479.149780000 | 0.321133710 | 96/96 | success | below-target |
| df-p2a2h1g3-ar-rhd-n012 | dragonfly-ar-rhd-scale | control | Dragonfly p=2/a=2/h=1/g=3 | ar_rhd | recursive_halving_doubling_non_power_of_two | 12 | 314.662800000 | 484.982840000 | 0.648812234 | 56/56 | success | below-target |
| fullmesh-ar-ring-n040 | fullmesh-ar-ring-scale | treatment | FullMesh | ar_ring | ring | 40 | 164.357856000 | 172.484520000 | 0.952884676 | 3120/3120 | success | absolute-pass |
| fullmesh-ar-nhr-n040 | fullmesh-ar-nhr-scale | treatment | FullMesh | ar_nhr | nonuniform_hierarchical_ring | 40 | 163.697856000 | 168.764160000 | 0.969979977 | 480/480 | success | absolute-pass |
| fullmesh-ar-rhd-n040 | fullmesh-ar-rhd-scale | treatment | FullMesh | ar_rhd | recursive_halving_doubling_non_power_of_two | 40 | 330.431440000 | 351.859540000 | 0.939100415 | 336/336 | success | absolute-pass |
| ring-ar-ring-n040 | ring-ar-ring-scale | treatment | Physical Ring | ar_ring | ring | 40 | 164.357856000 | 172.484520000 | 0.952884676 | 3120/3120 | success | absolute-pass |
| ring-ar-nhr-n040 | ring-ar-nhr-scale | treatment | Physical Ring | ar_nhr | nonuniform_hierarchical_ring | 40 | 163.697856000 | 434.961240000 | 0.376350444 | 480/480 | success | below-target |
| ring-ar-rhd-n040 | ring-ar-rhd-scale | treatment | Physical Ring | ar_rhd | recursive_halving_doubling_non_power_of_two | 40 | 330.431440000 | 2247.459400000 | 0.147024431 | 336/336 | success | below-target |
| ndfm5x8-ar-ring-n040 | ndfm-ar-ring-scale | treatment | nDFM 5x8 | ar_ring | ring | 40 | 164.357856000 | 332.708000000 | 0.494000313 | 3120/3120 | success | below-target |
| ndfm5x8-ar-nhr-n040 | ndfm-ar-nhr-scale | treatment | nDFM 5x8 | ar_nhr | nonuniform_hierarchical_ring | 40 | 163.697856000 | 321.413120000 | 0.509306702 | 480/480 | success | below-target |
| ndfm5x8-ar-rhd-n040 | ndfm-ar-rhd-scale | treatment | nDFM 5x8 | ar_rhd | recursive_halving_doubling_non_power_of_two | 40 | 330.431440000 | 440.365040000 | 0.750358021 | 336/336 | success | below-target |
| clos10l4s4hpl-ar-ring-n040 | clos-ar-ring-scale | treatment | Clos 10L x 4S x 4H/L | ar_ring | ring | 40 | 164.357856000 | 221.165580000 | 0.743143920 | 3120/3120 | success | below-target |
| clos10l4s4hpl-ar-nhr-n040 | clos-ar-nhr-scale | treatment | Clos 10L x 4S x 4H/L | ar_nhr | nonuniform_hierarchical_ring | 40 | 163.697856000 | 306.359780000 | 0.534332072 | 480/480 | success | below-target |
| clos10l4s4hpl-ar-rhd-n040 | clos-ar-rhd-scale | treatment | Clos 10L x 4S x 4H/L | ar_rhd | recursive_halving_doubling_non_power_of_two | 40 | 330.431440000 | 692.307440000 | 0.477290032 | 336/336 | success | below-target |
| df-p2a4h1g5-ar-ring-n040 | dragonfly-ar-ring-scale | treatment | Dragonfly p=2/a=4/h=1/g=5 | ar_ring | ring | 40 | 164.357856000 | 362.641120000 | 0.453224543 | 3120/3120 | success | below-target |
| df-p2a4h1g5-ar-nhr-n040 | dragonfly-ar-nhr-scale | treatment | Dragonfly p=2/a=4/h=1/g=5 | ar_nhr | nonuniform_hierarchical_ring | 40 | 163.697856000 | 570.706920000 | 0.286833487 | 480/480 | success | below-target |
| df-p2a4h1g5-ar-rhd-n040 | dragonfly-ar-rhd-scale | treatment | Dragonfly p=2/a=4/h=1/g=5 | ar_rhd | recursive_halving_doubling_non_power_of_two | 40 | 330.431440000 | 1451.967660000 | 0.227574931 | 336/336 | success | below-target |
| fullmesh-ar-ring-n084 | fullmesh-ar-ring-scale | treatment | FullMesh | ar_ring | ring | 84 | 167.434872381 | 178.254440000 | 0.939302675 | 13944/13944 | success | absolute-pass |
| fullmesh-ar-nhr-n084 | fullmesh-ar-nhr-scale | treatment | FullMesh | ar_nhr | nonuniform_hierarchical_ring | 84 | 165.914872381 | 171.286680000 | 0.968638498 | 1176/1176 | success | absolute-pass |
| fullmesh-ar-rhd-n084 | fullmesh-ar-rhd-scale | treatment | FullMesh | ar_rhd | recursive_halving_doubling_non_power_of_two | 84 | 333.072880000 | 354.757620000 | 0.938874491 | 808/808 | success | absolute-pass |
| ring-ar-ring-n084 | ring-ar-ring-scale | treatment | Physical Ring | ar_ring | ring | 84 | 167.434872381 | 178.254440000 | 0.939302675 | 13944/13944 | success | absolute-pass |
| ring-ar-nhr-n084 | ring-ar-nhr-scale | treatment | Physical Ring | ar_nhr | nonuniform_hierarchical_ring | 84 | 165.914872381 | 554.261240000 | 0.299344173 | 1176/1176 | success | below-target |
| ring-ar-rhd-n084 | ring-ar-rhd-scale | treatment | Physical Ring | ar_rhd | recursive_halving_doubling_non_power_of_two | 84 | 333.072880000 | 4279.687820000 | 0.077826443 | 808/808 | success | below-target |
| ndfm7x12-ar-ring-n084 | ndfm-ar-ring-scale | treatment | nDFM 7x12 | ar_ring | ring | 84 | 167.434872381 | 349.127640000 | 0.479580684 | 13944/13944 | success | below-target |
| ndfm7x12-ar-nhr-n084 | ndfm-ar-nhr-scale | treatment | nDFM 7x12 | ar_nhr | nonuniform_hierarchical_ring | 84 | 165.914872381 | 340.821200000 | 0.486809132 | 1176/1176 | success | below-target |
| ndfm7x12-ar-rhd-n084 | ndfm-ar-rhd-scale | treatment | nDFM 7x12 | ar_rhd | recursive_halving_doubling_non_power_of_two | 84 | 333.072880000 | 522.534140000 | 0.637418409 | 808/808 | success | below-target |
| clos21l4s4hpl-ar-ring-n084 | clos-ar-ring-scale | treatment | Clos 21L x 4S x 4H/L | ar_ring | ring | 84 | 167.434872381 | 262.231680000 | 0.638499789 | 13944/13944 | success | below-target |
| clos21l4s4hpl-ar-nhr-n084 | clos-ar-nhr-scale | treatment | Clos 21L x 4S x 4H/L | ar_nhr | nonuniform_hierarchical_ring | 84 | 165.914872381 | 320.242320000 | 0.518091651 | 1176/1176 | success | below-target |
| clos21l4s4hpl-ar-rhd-n084 | clos-ar-rhd-scale | treatment | Clos 21L x 4S x 4H/L | ar_rhd | recursive_halving_doubling_non_power_of_two | 84 | 333.072880000 | 724.639040000 | 0.459639712 | 808/808 | success | below-target |
| df-p2a6h1g7-ar-ring-n084 | dragonfly-ar-ring-scale | treatment | Dragonfly p=2/a=6/h=1/g=7 | ar_ring | ring | 84 | 167.434872381 | 400.749120000 | 0.417804716 | 13944/13944 | success | below-target |
| df-p2a6h1g7-ar-nhr-n084 | dragonfly-ar-nhr-scale | treatment | Dragonfly p=2/a=6/h=1/g=7 | ar_nhr | nonuniform_hierarchical_ring | 84 | 165.914872381 | 593.917000000 | 0.279357002 | 1176/1176 | success | below-target |
| df-p2a6h1g7-ar-rhd-n084 | dragonfly-ar-rhd-scale | treatment | Dragonfly p=2/a=6/h=1/g=7 | ar_rhd | recursive_halving_doubling_non_power_of_two | 84 | 333.072880000 | 1585.457220000 | 0.210080017 | 808/808 | success | below-target |

## Incomplete Cases

- None.
