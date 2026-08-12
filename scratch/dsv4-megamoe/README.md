# Routing-derived MegaMoE traffic generator

`generate_traffic.py` emits a runnable ns-3-UB case for a simulator-local
DeepSeek-V4-style expert-parallel workload. It generates the routing and
network-visible Dispatch/Combine traffic from the requested rank, expert, and
token counts; it does not copy a fixed-size topology or implement a ring
collective.

## Example

```bash
python3.12 scratch/dsv4-megamoe/generate_traffic.py \
  --output scratch/dsv4-megamoe/case \
  --ranks 4 \
  --experts 8 \
  --tokens-per-rank 16 \
  --top-k 2 \
  --token-block-size 4 \
  --experts-per-wave 1 \
  --hidden-size 7168 \
  --intermediate-size 3072 \
  --dtype-bytes 2 \
  --hardware-profile 950DT \
  --routing-distribution uniform-random \
  --seed 20260812 \
  --token-bytes 7168

python3.12 ./ns3 run --no-build \
  'scratch/ub-quick-example --case-path=scratch/dsv4-megamoe/case'
```

The output directory contains `traffic.csv`, `node.csv`, `topology.csv`,
`routing_table.csv`, `network_attribute.txt`, and `generator.json`. The case
uses a fully connected device topology with direct shortest paths. Local
expert assignments are recorded in `generator.json`; local phases are kept in
`traffic.csv` as `LOCAL_READY` markers, while no network bytes are fabricated.

## Routing model

Each source rank owns `tokens-per-rank` input tokens. A token block is a bounded
range of tokens from one source rank; its routed assignments are then grouped
by destination owner and local expert wave. For every token, the
generator samples `top-k` distinct expert IDs without replacement. Expert IDs
are assigned contiguously and as evenly as possible across ranks: the first
`experts % ranks` ranks own one extra expert. This mapping is deterministic and
is stored as `expert_owner_by_id` and `experts_by_rank` in `generator.json`.

Supported routing distributions are:

* `uniform-random`: uniform expert weights;
* `power-law`: expert `i` has weight `1 / (i + 1)`;
* `lognormal`: one seeded log-normal weight per expert, shared by all source
  ranks and token samples.

`balanced` and external routing traces are intentionally unsupported in this
version. Passing `--routing-distribution balanced` is rejected by the CLI.

## Variable-size All-to-All-V and block/wave DAG

One routed token contributes `token-bytes` to the owner-rank pair. When
`--token-bytes` is omitted, the payload is derived as
`hidden-size * dtype-bytes` (BF16 defaults to 2 bytes). For each source-rank
token block, the generator aggregates token/expert choices into owner-local
token blocks and groups local experts into `experts-per-wave` waves. Each
non-local owner block is one variable-size Dispatch row; the matching Combine
row reverses the pair and carries the same byte count. Local ownership uses a
one-byte `LOCAL_READY` task recorded in the same phase; it does not fabricate
network traffic or consume the UBPU compute slot.

`traffic.csv` keeps the existing nine-column schema:

```text
taskId,sourceNode,destNode,dataSize(Byte),opType,priority,delay,phaseId,dependOnPhases
```

The phase contract in `generator.json` uses exact all-of phase edges (the ns-3
loader does not provide per-task edges):

```text
Dispatch(owner, block, wave)    depends on: none (`URMA_WRITE` or local `LOCAL_READY`)
L1(owner, block, wave)          depends on: Dispatch and previous-wave L2
ACT                             fused L1 epilogue metadata, no network task
L2(owner, block, wave)          depends on: matching L1
Combine(owner, block, wave)     depends on: matching L2
top-k reduce(source, block)     local COMPUTE; depends on all block combines/L2
```

Dispatch phases are independent across blocks and waves, so a later wave can
transfer while an earlier wave is computing. Only L1 is ordered by the
previous wave's L2 on the same owner; this preserves wave progression without
creating a global Dispatch barrier or network collective. `LOCAL_READY` executes
with zero local cost, but its phase still follows the runtime's normal dependency
visibility delay. It is intentionally separate from the bounded `COMPUTE` resource.

## Parameters

The important CLI arguments are `--ranks`, `--experts`,
`--tokens-per-rank`, `--top-k`, `--token-block-size`, `--experts-per-wave`
(`--wave-size` is an alias), `--seed`, `--routing-distribution`,
`--hidden-size`, `--intermediate-size`, `--dtype-bytes`,
`--compute-utilization`, `--hbm-utilization`, and `--hardware-profile`.
`--dispatch-bytes` and `--combine-bytes` remain accepted as compatibility
aliases for `--token-bytes`; routing-derived traffic uses one common per-token
payload so Dispatch/Combine conservation is explicit.

`--hardware-profile` accepts built-in `950DT` and `950PR` profiles or a JSON
path with `compute.cube_tflops.bf16` and `memory.hbm.bandwidth_tb_per_s`.
COMPUTE `dataSize(Byte)` is a roofline duration in nanoseconds:

```text
ceil(max(
  FLOPs / (cube BF16 TFLOP/s * compute-utilization * 1000),
  HBM bytes / (HBM TB/s * hbm-utilization * 1000)))
```

L1 uses `4 * hidden-size * intermediate-size` FLOPs per token-expert pair and
L2 uses `2 * hidden-size * intermediate-size`; together they are the
`6 * hidden-size * intermediate-size` pair-level projection accounting. ACT is
fused into the L1 epilogue. L1 HBM accounting reads the input activation and
writes the intermediate activation; L2 reads the intermediate activation and
writes the output activation. HBM accounting is activation-only and does not
include expert weights or cache reuse. Source-side top-k reduce uses
`2 * token-count * top-k * hidden-size` FLOPs and conservative
`(top-k + 1) * hidden-size * dtype-bytes` HBM bytes per token. The resolved
profile, provenance, formulas, utilization values, per-stage FLOPs/bytes, and
roofline bottleneck are written to `generator.json`.

The old `--blocks` option is accepted only as a compatibility shortcut when
`--tokens-per-rank` is omitted: it sets
`tokens-per-rank = blocks * token-block-size`. Old FLOP/profile options remain
accepted and are recorded under `legacy_options`; they do not override the
explicit block/wave formulas.
