# Packet header encapsulation 07: integration and legacy entry-point cleanup

> Historical source evidence imported from `7d569d914`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

Status: completed. Implementation: `e24e2637`. Pre-cleanup source: `c40bc05a`.
Feature baseline: `b9da61208aeb44975ee4177879d6f454599e1a0b`.
This document is the separate closeout commit.

All seven tickets now use the shared `UbPacketFormat` boundary. The final cleanup removes unused
or forwarding-only datalink, port, LDST, switch and LastAck helpers; existing fixtures call the
same format implementation directly. RTP size descriptions include payload length. Unused CTP
base and LDST response-link parsed outputs are removed, while the actual decoded headers remain
local for restoration. Protocol owners retain state, validation, payload lifetime and Packet birth.

The [source navigation and ownership inventory](packet-header-encapsulation.md) records every
remaining direct packet operation, all format translation units, owner responsibilities and wire
contracts. Header serializers and TA rule sources are unchanged from the feature baseline.
Independent root review against both baselines found no open standards or specification findings.
No byte exception, expected-value update or protocol fix was made. `git diff --check` passed.

## Actual validation

Evidence resides locally in `.scratch/packet-header-encapsulation/execution/07/`, including the
Batch Reuse Map, exact command/exit-code ledgers, independent review and ownership scan.
Build/test work was serial; build parallelism was two jobs. The actual final build command was
`python3.12 ./ns3 build -j 2`; it passed in 139.6 seconds.

The final repository test command completed in 190.1 seconds:

```sh
python3.12 ./test.py --no-build --jobs 1 --retain --verbose-failed --nocolor \
  --xml /home/luosichen/workspace/worktree/packet-header-encapsulation/.scratch/packet-header-encapsulation/execution/07/acceptance/full \
  --text /home/luosichen/workspace/worktree/packet-header-encapsulation/.scratch/packet-header-encapsulation/execution/07/acceptance/full
```

All 27 required suites passed in that run, including examples-smoke, examples-compat and lifecycle.
The actual result was **181/182 PASS, exit 1**, with no skipped or crashed suite. The only failure
was `pcap-file`, opening absent `src/network/test/known.pcap` at
`src/network/test/pcap-file-test-suite.cc:1249`. Before cleanup, the same full command also produced
181/182 PASS. Every suite result and every failure-detail field are identical between those runs.
The pcap component/test source blobs are unchanged from the original feature baseline, whose tree
also lacks this fixture. See `pcap-baseline-audit.json`, `pcap-failure-comparison.json` and
`acceptance/full-result-summary.json`. This is an observed baseline limitation, not a full-suite PASS.

## Frozen scenario and fixture evidence

The existing runner capture wrapper was rebuilt with `execution/build-capture.py`. All six scene
runs and their trace parsers exited zero. Their source input hashes, all recorded output hashes and
entire wire CSVs equal `execution/baseline/capture` without normalization. Wire rows include time,
node, port, size and full serialized bytes; baseline repeatability was established before ticket 01.

| Existing scene under `scratch/` | Wire records | Output artifacts |
| --- | ---: | ---: |
| `2nodes_single-tp` | 3,456 | 39 |
| `retrans/SELE_fast/non_first_tp_packet_loss_markpsn` | 38 | 19 |
| `2nodes_atomic_ctp` | 208 | 37 |
| `2nodes_ldst-cfg7` | 128 | 19 |
| `2nodes_single-tp_cbfc-credit-small` | 9,716 | 23 |
| `reliable-rerouting/2nodes_reliable-rerouting` | 13,438 | 32 |

All 26,984 scene records match exactly. Commands, inventories and comparisons are recorded in
`07/capture/commands.jsonl`, `07/capture/case-evidence.json` and `07/milestone-comparison.json`.

`execution/capture-suites.py 07/fixture-capture` ran twelve existing suites serially using the
test-only production-port observer; all passed. Six emitted wire records, all identical to
`baseline/fixture-capture`: congestion-control (114), ctp-transaction (393,276), ldst-cfg (107),
target-execution (48), transaction-extensions (522), transaction-urma (639), totaling 394,706.
This retains production coverage of CNP, CTP extensions and CFG9 beyond the scene selection.
Credit/LastAck scene wire evidence supplements the existing flow-control and recovery fixtures.
The six non-emitting suites retain their original field/byte/state assertions; no nonexistent
port evidence is claimed. Capture-suite reruns collect milestone bytes, rather than repeating
uncaptured acceptance already supplied by test.py.

## Limits and completion

The configured build is release, unified-bus plus dependencies, tests enabled, examples/MPI/MTP
disabled. test.py used its default QUICK fullness; EXTENSIVE/TAKES_FOREVER and MPI/MTP execution
were not run. The Unified Bus examples test suites did run. No runtime speedup is claimed.
Raw logs and packet captures are intentionally ignored local artifacts; tracked closeout records
and source navigation summarize them. Existing scenario inputs were preserved; newly generated
examples test outputs were moved into the evidence directory.

Tickets 01–06 each have their own implementation and closeout commits. This ticket closes their
remaining six-scene and cross-family milestone and removes obsolete C++ entry points. No feature
implementation or required acceptance work remains; the unrelated missing-pcap failure is retained
explicitly rather than hidden or repaired outside this scope.

## Knowledge Sources

Approved design, ticket index and issues 01–07; AGENTS.md, CONTEXT.md and
`doc/agents/implementation-workflow.md`; ADRs 0023/0029/0030/0031; original active code and existing
production-boundary fixtures at `b9da6120`. These define ownership, reuse, wire preservation and
validation boundaries. `dev-knowledge/specification/` is absent; no unavailable specification PDF
is cited as inspected.
