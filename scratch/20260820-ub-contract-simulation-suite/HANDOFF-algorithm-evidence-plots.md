# Handoff: algorithm evidence plots

## Objective

Produce one contract evidence figure for each algorithm using existing raw traces:

- `transport-dcqcn`
- `transport-caqm`
- `datalink-pfc`
- `datalink-cbfc`

Repository root:

```text
/Users/ytxing/workspace/ns-3-ub-contract-simulation-suite-clean
```

Package root:

```text
scratch/20260820-ub-contract-simulation-suite
```

This is post-processing work. Use the existing successful runs. Do not change workload, topology,
network attributes, simulator core code, case generation, or `run-ledger.md`.

## Owned files

The session may add:

- one plotting/post-processing script under the package root
- `derived/` and `figures/` under the four owned result directories
- references to the four figures in the matching `analysis-report.md` sections

It may update the four matching expected-result files only to list the new derived CSV and figure
artifacts. Keep every other report section and result directory unchanged.

## Common data rules

- Use simulation time in microseconds on every X axis.
- Calculate measured throughput from `PortTrace` packet bytes, not from task-average throughput.
- Use non-overlapping 1us bins for per-flow and port TX throughput:
  `Gbps = bytes_in_bin * 8 / 1000`.
- In the current cases, NPU 0..3 each originates one flow, so source `port 0` TX is the measured
  per-flow throughput series.
- Render queue and control-state values as event-driven step series.
- Keep the four flow colors stable across DCQCN and CAQM.
- Use vertically stacked panels with a shared X axis; avoid dual Y axes.
- Export both PNG and PDF, and export every plotted series to CSV.
- A figure is a presentation artifact; the derived CSV and named raw trace files remain the
  auditable evidence.

Write each algorithm's artifacts here:

```text
results/<case-relative-path>/derived/<algorithm>-timeseries.csv
results/<case-relative-path>/figures/<algorithm>-evidence.png
results/<case-relative-path>/figures/<algorithm>-evidence.pdf
```

## Figure 1: DCQCN

Inputs:

```text
PortTrace_node_{0,1,2,3}_port_0.tr
PortTrace_node_17_port_0.tr
QueueTrace_node_17_port_0.tr
DcqcnSenderTrace_node_{0,1,2,3}_tpn_0.tr
DcqcnMarkTrace_node_17_port_0.tr
DcqcnCnpTrace_node_{0,1,2,3}_tpn_0.tr
network_attribute.txt
```

Panels:

1. Measured TX throughput for flows NPU 0..3 -> NPU 4.
2. Sender `currentRateBps` and `targetRateBps` for all four flows.
3. Leaf 17 port 0 TX throughput.
4. Leaf 17 port 0 `totalBytes`, with `KminBytes` and `KmaxBytes` lines.

Mark the first ECN mark, first sender CNP, each `CNP_RATE_CUT`, and recovery events. The figure must
make the mark -> CNP -> rate cut -> queue response sequence readable.

## Figure 2: CAQM

Inputs:

```text
PortTrace_node_{0,1,2,3}_port_0.tr
PortTrace_node_17_port_0.tr
QueueTrace_node_17_port_0.tr
CaqmSenderTrace_node_{0,1,2,3}_tpn_0.tr
CaqmAckTrace_node_{0,1,2,3}_tpn_0.tr
network_attribute.txt
```

Panels, in this order:

1. Leaf 17 port 0 queue accumulation: raw `totalBytes` as a light step series, 5us rolling mean as
   a dark line, and `UbCaqmQt=40960B` as a horizontal reference.
2. Sender `cwnd` and `inFlight` for flows NPU 0..3.
3. Measured TX throughput for the four flows.
4. Leaf 17 port 0 measured TX throughput.

Shade these interpretation intervals:

```text
0-150us       startup and overshoot
150-1100us    common four-flow regulation interval
after 1180us  flow completion and drain interval
```

Use the current run as the primary evidence. Its queue reaches 121046B during startup; after the
first 10% of simulated time, segment means are about 22-24KB and segment P95 values are about
29-33KB, below the 40960B target. Do not require `cwnd` to become constant; stable queue regulation
may coexist with sender-window oscillation.

## Figure 3: PFC

Inputs:

```text
PortTrace_node_17_port_0.tr
QueueTrace_node_17_port_{4,6,7}.tr
PfcTrace_node_17_port_{4,6,7}.tr
network_attribute.txt
```

Port 5 has no trace in the current result and must not be fabricated.

Panels:

1. Leaf 17 port 0 measured TX throughput.
2. Priority-7 ingress occupancy for ports 4, 6, and 7 as separate step series.
3. PFC paused state over time for each observed ingress port.

Draw `PfcUpThld=819200B` and `PfcLowThld=655360B`. Mark every PAUSE and RESUME at its recorded
`ingressBytes`. The figure must visibly pair threshold crossing with pause/resume behavior and the
key-switch output rate.

## Figure 4: CBFC

Inputs:

```text
PortTrace_node_17_port_0.tr
CbfcTrace_node_17_port_0.tr
network_attribute.txt
```

Panels:

1. Leaf 17 port 0 measured TX throughput.
2. Priority-7 `availableCredits` as an event-driven step series, with the configured
   `CbfcInitCreditCell=128` reference line.
3. `deltaCredits` as signed consume/restore events.
4. Credit-return events, distinguishing `CREDIT_RESTORE`, piggyback, and explicit control return
   when those reasons exist in the trace.

Keep credit units in cells. Do not relabel them as bytes. The figure must show credits being
consumed before transmission, restored by return events, and the output continuing to make
progress.

## Report wording

Add one short positive evidence paragraph to each matching report section:

- DCQCN: sender rates respond to CNP feedback while flows complete.
- CAQM: feedback adjusts sender windows and keeps the accumulated key-switch queue in a sustained
  regulated range after startup.
- PFC: the key switch emits PAUSE above the upper watermark and RESUME below the lower watermark.
- CBFC: available credits decrease on transmission and recover on returned-credit events while
  traffic progresses.

State the metric source in each paragraph: source-port TX, switch-port TX, queue trace, sender
control trace, or flow-control trace.

## Validation

- The plotting command exits zero when run from the repository root.
- All four CSV files are non-empty and contain explicit column names and units.
- All eight image files exist and are non-empty.
- Every plotted threshold equals the matching resolved value in that case's
  `network_attribute.txt`.
- Every plotted time range stays within the corresponding trace range.
- The CAQM steady interval includes all four active flows and excludes their drain tail.
- `.venv/bin/python scratch/20260820-ub-contract-simulation-suite/verify_package.py` still passes.

## Completion report

Report the plotting command, four figure paths, four derived CSV paths, trace files consumed, and
any missing event type. Do not rerun simulations unless a required raw trace is actually absent;
if that happens, stop and report the exact missing trace instead of changing case semantics.
