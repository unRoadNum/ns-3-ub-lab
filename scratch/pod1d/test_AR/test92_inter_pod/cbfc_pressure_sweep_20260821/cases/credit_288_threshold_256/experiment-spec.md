# Experiment Spec: credit_288_threshold_256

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
- `CbfcCtrlCrdRtrThldCell=256`.
- Other network and transport settings are copied from the source case.

## Observability

- Task and CBFC flow-control traces enabled; queue, port, packet, per-hop, congestion-control, and lifecycle traces disabled.

## Execution Record

- Status: success; return code 0; total wall time 50.721764 s.
- FCT 411.558693 us; port1/healthy mean 0.994397; source Access BLOCK 1,675 times across 24 ports; network BLOCK 8,796 times.
- Prediction classification: `mismatched`; pressure propagated globally rather than as a problem-path signal.
