# Experiment Spec: credit_288_160

## Goal

- Test source-Access pressure propagation for one cross-Pod `72 -> 0` 128 MiB flow on case08.

## Topology and workload

- Exact case08 CSV topology and routes; degraded link `1368:1 <-> 2736:0` is `112Gbps`.
- One `72 -> 0`, `134217728 Byte`, `URMA_WRITE`, priority 7 task.

## Routing and transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`; on-demand RTP transport channels.
- Dedicated RTP Transaction ACK transport is supplied by the current build.

## Network overrides

- `CbfcInitCreditCell=288`.
- `CbfcCtrlCrdRtrThldCell=160`.
- Other network and transport settings are copied from the source case.

## Observability

- Task and CBFC flow-control traces enabled; queue, port, packet, per-hop, congestion-control, and lifecycle traces disabled.

## Execution Record

- Status: success; return code 0; total wall time 51.525386 s.
- FCT 412.063615 us; port1/healthy mean 1.005096; endpoint 72 BLOCK 20 times, source Access BLOCK 0 times.
- Prediction classification: `mismatched`.
