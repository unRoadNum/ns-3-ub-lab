# RoCE demos and experiments

This index is the stable entry point for the repository's RoCE examples. The
case inputs remain in their existing paths because experiment manifests,
reports, and reproduction commands refer to those paths.

## Runnable demos

The four maintained quick demos live in
[`20261029-roce-demos`](../20261029-roce-demos/README.md). They use the dedicated
`roce-quick-example` target and are run together by its standard-library
runner.

| Demo | Behavior | Case |
| --- | --- | --- |
| Line-rate aggregation | 16 QPs share a 100 Gbps egress without oversubscription | [`01-line-rate`](../20261029-roce-demos/01-line-rate/) |
| Incast congestion | Four 100 Gbps senders contend for one 100 Gbps egress with ECN, DCQCN, and PFC | [`02-incast`](../20261029-roce-demos/02-incast/) |
| Bidirectional operations | Write, Send, Read, CAS, and FAA across three priorities | [`03-mixed-bidirectional`](../20261029-roce-demos/03-mixed-bidirectional/) |
| Loss recovery | A single injected data-frame loss exercises RC recovery | [`04-loss-recovery`](../20261029-roce-demos/04-loss-recovery/) |

Build and run all four from the repository root:

```sh
python3.12 ./ns3 build -j6 roce-quick-example
python3.12 scratch/20261029-roce-demos/run.py
```

The runner uses the default build output, runs cases sequentially, stores logs
and a machine-readable summary under the demo package's ignored `results/`
directory, and returns nonzero if a case fails or misses its stated checks.
Use `--case=02-incast` to run one case, `--binary=...` to select another build,
or `--output-dir=...` to keep results elsewhere.

## Selected incast profile

The shipped 1 MiB `02-incast` case uses ECN Kmin/Kmax 32/64 KiB, PFC XOFF/XON
256/128 KiB, CNP interval 10 us, recovery timer 5 us, and RateAi 40 Mbps. The
same profile was checked with four staggered 128 MiB flows and 16 pipelined
Writes per flow. Results and a three-run per-flow fair-share plot are in the
[waterline study](../20261102-roce-pfc-waterlines/RESULTS.md); its selected
long-flow input is [`selected-incast`](../20261102-roce-pfc-waterlines/selected-incast/experiment-spec.md).

## Experiment records

The runnable demos are intentionally kept separate from parameter-sweep
packages. These packages preserve their planned cases, failures, comparisons,
and analysis so that their findings remain reproducible:

| Package | Scope | Report |
| --- | --- | --- |
| [`20261102-roce-pfc-waterlines`](../20261102-roce-pfc-waterlines/README.md) | ECN/PFC waterlines, recovery settings, flow lengths, RateAi comparison, and fairness plots | [RESULTS.md](../20261102-roce-pfc-waterlines/RESULTS.md) |
| [`20261030-roce-dcqcn-timers`](../20261030-roce-dcqcn-timers/README.md) | CNP and DCQCN recovery timer comparison | [RESULTS.md](../20261030-roce-dcqcn-timers/RESULTS.md) |
| [`20261030-roce-dcqcn-lengths`](../20261030-roce-dcqcn-lengths/README.md) | Flow-size and workload-shape comparison | [RESULTS.md](../20261030-roce-dcqcn-lengths/RESULTS.md) |
| [`20261030-roce-dcqcn-sweep`](../20261030-roce-dcqcn-sweep/README.md) | Initial DCQCN parameter sweep | [RESULTS.md](../20261030-roce-dcqcn-sweep/RESULTS.md) |

Keep new user-facing demos small, named by behavior, and runnable through the
shared RoCE runner. Put parameter matrices and derived results in a separate
dated experiment package; promote a chosen configuration into a demo only
after its input and expected checks are stable. Store raw run products in the
package's ignored `results/` directory and keep the summarized evidence,
limitations, and reproduction command in tracked Markdown.
