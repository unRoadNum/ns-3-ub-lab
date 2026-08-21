# Experiment Spec: case08_fault_64k_original_cbfc

## Planning Mode

- `experiment-group`, CBFC-profile interaction treatment.

## Goal

- Compare the repository-original CBFC profile against the current pressure-sensitive profile on the same case8 `72 -> 0` 512 MiB flow and 64K RTP window.

## Topology And Workload

- Topology is byte-identical to `case08_fault_64k`; `1368:1 <-> 2736:0` remains reduced from `224Gbps` to `112Gbps`.
- One `72 -> 0`, 536870912-byte, priority-7 URMA_WRITE task.

## Routing And Transport

- `PER_PACKET_SHORTEST_PATHS + ADAPTIVE`, on-demand RTP, dedicated Transaction ACK channel.
- `(DefaultMaxInflightPacketSize, DefaultMaxWqeSegNum, TpOooThreshold) = (65536, 4096, 131072)`.

## Network Overrides And Observability

- Repository-original CBFC group `(InitCredit, ReturnThreshold, DataGrain, ControlGrain) = (6553, 1024, 4, 32)`.
- Congestion control and retransmission disabled.
- Task and CBFC traces enabled; Queue, lifecycle, packet, port, congestion-control, and TP-debug traces disabled.

## Prediction And Falsification

- Prediction: the larger original credit pool delays or prevents pressure from reaching `1440:1`, so plane1 receives a larger packet share and FCT is no better than the current `384/160/4/32` case8 result.
- Reason: more queued cells are required before upstream credit is exhausted.
- Falsification: original CBFC still reaches `1440:1` with equal-or-stronger selective blocking and improves FCT relative to current case8.

## Execution Record

- Status: success/matched; return code 0; 1/1 task completed.
- FCT `1628.043946 us`; task throughput `2638.1151 Gbps`.
- Access port1 receives 5454 packets (`4.161072%`), a near-uniform `0.998599` ratio to the other-plane mean.
- No CBFC BLOCK occurs at `1440:1`, source-lower `2760`, endpoint72, or anywhere else in the network; `pressure_reached_1440_port1=false`.
- Port1 minimum available credit remains `5450` cells, so the 64K RTP window does not exhaust the original 6553-cell credit budget at Access.
- Relative to current-CBFC case8, FCT is `589.487379 us` (`56.760257%`) higher and port1 receives 1976 more packets.
- Relative to standard, FCT is `805.555355 us` (`97.941219%`) higher.
- No drop, buffer-full, OOO-window, deadlock, parser, or incomplete-task error.
