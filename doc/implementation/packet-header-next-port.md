# Packet-header migration onto GitCode next

Destination base: `08005efd4c3ff656ec7f2f3d3c6f3d17079c3bb5`.
Branch: `feat/packet-header-encapsulation`.
Original branch: `refactor/packet-header-encapsulation` at `5da5a0d9d` (preserved).

The user approved four local commits: full CTP prerequisites, packet-format encapsulation,
terminal receive consumption, and RTP header overhead reductions through `031950a32`.
Each commit combines its implementation, tests and closeout. Later global runtime optimizations
are excluded. No push, remote merge or PR is part of this migration.

## Source commit mapping

Each range is applied as a net three-way delta, including its original documentation. In particular,
the prerequisite merge is represented by its net tree delta, not cherry-picked as an ordinary commit.
Full original hashes below are also recorded in the corresponding destination commit messages.

### 1. feat(unified-bus): port full CTP transaction headers

Source range: `89b96eb8..b9da61208`.

```text
6ba518285f6187076671ea591cacdfe1c874d071 refactor(ub): share bounded full transaction header codec
ada0985fc5674ab32036c67f44ffcd40a26fa88c docs(ub): close full TA codec ticket 01
8f8a917b99967b8b950fb80386638f5fbf36854f feat(ub): prepare CTP requesters with independent RCIDs
4504425bdc8d65a689742a862affe5bb2236d661 docs(ub): close CTP requester preparation ticket 02
55dfed30fc02a1cbf24b2f6faa692d60079eddbe feat(ub): use full CFG6 headers and match CTP wire identity
2f84f2fe834307b6a937fb18ec7cf9c721a3a834 docs(ub): close CFG6 wire migration ticket 03
c5eafff50fee5943d94f4bef657921fcc45511a8 fix(unified-bus): advance CTP requesters independently
f08c21187ed19688f6bd26490b74f5e5e7b77985 docs(unified-bus): close independent CTP progress ticket
d7dc57a7fb773b50fae1fc70eb0cfce874c2ac36 fix(unified-bus): retire CTP requesters without stale work
e66c8c6284a03844fde2e482f228d3d41635b2ba docs(unified-bus): close CTP requester retirement ticket
73cceacaca7fa37599b36ca2438f3c6263b477bc test(unified-bus): complete CFG6 CTP integration acceptance
58f99f4a6588f5d16f3939abe6f17940f41b8249 docs(unified-bus): close CFG6 CTP integration tickets
e1ffd97e078a8872ade05e9119b4dc6e3c3e24e0 fix(ub): adapt CTP header migration to main
b9da61208aeb44975ee4177879d6f454599e1a0b !62 merge fix/ctp-full-tah into main
```

### 2. refactor(unified-bus): encapsulate packet header formats

Source range: `b9da61208..7d569d914`.

```text
a47da1dbb72d3cc1d7fa4c2f637a2ee389907ddd refactor(unified-bus): encapsulate RTP data packet format
4a50a2d3b6873604196134fc390d6d665ee90d6e docs(unified-bus): close RTP data format ticket
9f38e090d5e9024de6866f041868febc6c42af2b refactor(unified-bus): encapsulate RTP response packet format
6d54bf1bbba917490b74e5b6fb1806a9cd2a4aa9 docs(unified-bus): close RTP response format ticket
2b6be927ee4f0149e16bce79ed07917b05a71e00 refactor(unified-bus): encapsulate CNP and network modification
99103b5ce93cc5fd1d318f57f97ccd7a7e33d6d6 docs(unified-bus): close RTP congestion format ticket
49a488ecd00e415e956ac9733078d0236db155bb refactor(unified-bus): encapsulate CTP format and staged parsing
305f92044171c04c1ede342563593b85411fe08f docs(unified-bus): close CTP packet format ticket
11bfe446b3d7cc34697ef20bebcb9fe50a33f221 refactor(unified-bus): share LDST packet format across endpoints
74d9c3008b6ae4b67cd66a24175e375a763d5be8 docs(unified-bus): close LDST packet format ticket
1f3d138d9906dd3f4d9f535d4bec42dd7157507d refactor(unified-bus): encapsulate credit and LastAck formats
c40bc05a05837dbdfbdbe01c5ed7016ef43beb61 docs(unified-bus): close link control format ticket
e24e2637cd018891b51cccdf88b5ce05e885609a refactor(unified-bus): remove legacy packet format entry points
7d569d914b64040644de8e378d94a5c2143b4f1d docs(unified-bus): close packet format integration ticket
```

### 3. perf(unified-bus): streamline terminal header consumption

Source range: `7d569d914..d1eb3a967`.

```text
633a6f1c774d3d206b3b51a9d3c46a8ecde76b0f perf(unified-bus): consume RTP headers during terminal receive
4ef8f196951ed47c565b56033f03bbc2bfe9afdb docs(unified-bus): close RTP receive performance ticket
084c4c74737d8ec876d01338b2360fd8292e36d0 perf(unified-bus): consume LDST headers during terminal receive
6cd5354b0f3da44360d3988423ebe1c1d6141bd3 docs(unified-bus): close LDST receive performance ticket
3aa09af4b81eceefad6ca90a4520fa0dc55e46e2 perf(unified-bus): consume CTP headers through receive stages
67f89a16a16b9102eb347659d148c99e5fd74aa6 docs(unified-bus): close CTP receive performance ticket
b90c481419852fa9f8a9d0aa32e41643e913869f perf(unified-bus): inline synchronous link header modifiers
2e1c70c50c43c54b2d7a9639a5035ee438397fea docs(unified-bus): close synchronous CBFC modifier ticket
af20c59de42674509b765e2cbe1a4a8fed5cdcbf docs(unified-bus): record receive performance acceptance
d1eb3a967a92c3795a9ca58e5e1b694a9b1bb702 docs(unified-bus): close receive performance acceptance
```

### 4. perf(unified-bus): reduce RTP header processing overhead

Source range: `d1eb3a967..031950a32`.

```text
70f6bb7e60192d45a70d9acf8f83b34c1ff2d887 perf(unified-bus): avoid owning RTP size-query descriptions
7e78d98f7c2af58d575545c03f408c3df9f01b47 docs(unified-bus): close RTP size-query optimization
8497a4be183b335d583b97d46a1506fce0a86709 perf(unified-bus): peek TP headers during prefix observation
b03174bc587f781769fb759952c6f0ebd73ac0eb docs(unified-bus): close RTP prefix performance comparison
c36a52b0556a30e577d3f1450fe2bae47ccee82f perf(unified-bus): decode RTP data into receive context
e8ecafb9ea050401d64835069c9a505c4ceec9b8 docs(perf): record direct receive comparison and closeout
5a268d45166d0cc23dc8e2d6dcbbed00eae8492c perf(unified-bus): remove redundant RTP hot-path ownership
84e6674e08fa5b7c8db3577029e444c134914066 docs(perf): record four-point RTP comparison and closeout
031950a32a82936ebee218bb479c201afaa00bb0 docs(perf): record fresh serial A and G comparison
```

## Historical evidence boundary

All `ctp-full-tah*.md`, `packet-header-encapsulation*.md`, `packet-receive-performance*.md`
and `rtp-*-performance.md` reports imported by this migration describe their original baselines.
Their dates, PASS results, benchmark numbers and old local paths are historical evidence only.
Those raw local artifacts are not copied into this worktree; links to absent scratch packages
remain provenance references. This record alone reports fresh next-migration validation.
No new runtime performance comparison or speedup claim is made.

## Fresh validation

Configuration: release, unified-bus plus dependencies, tests enabled; general examples, MPI and
MTP disabled. All build/test/simulation work is serial; build parallelism is at most two.
Operational scope, commands, logs and per-stage results are retained locally in
`.scratch/next-header-port/`. Original tracked scenario inputs are copied for verification.

Stage 1 destination: `9b964a415`. Targeted build (`python3.12 ./ns3 build -j2 ub-quick-example test-runner`) PASS;
21/21 focused suites PASS. Exact suite/command lists are in `suites.json` and
`stage-1-suites.json` under the evidence root. Eleven original small scenarios PASS with
`--test=1 --rng-run=1`, parser exit 0, exact expected task IDs and finite ordered completion times.
Six cross-family scenarios freeze 26,984 timestamped wire records at the existing port transmit
trace boundary (no protocol decoding). Five additional CTP scenarios cover all three extension
families, endpoint ports and the maintained Clos Entity case.
The local capture wrapper reuses `RunUbCaseRunner` and the existing optional wire-evidence sink;
its source and build command are retained. No production instrumentation was added.

Stage 1 source review: all production/test differences from original `b9da61208` are exactly
the retained next delta. Reviewed requester validation, progress, callback ownership and retirement.
No unresolved migration-specific findings.

All four stages, the final configured build, QUICK regression and scenario comparison are complete.
The sole baseline fixture limitation is recorded under Final integration below.

## Preservation review

The base's six unique commits are retained. The connection lookup/index, packed bitmap,
trace/runtime memory changes and amortized ingress event cleanup remain intact at every stage.
Source code outside overlaps is checked against the approved source endpoint; overlap review
checks next additions rather than replacing whole files.

`src/network/test/known.pcap` is absent in the destination base. The final QUICK run
reproduces the fixture-open failure below; no replacement fixture was synthesized.

## Knowledge Sources

- `doc/adr/0028-own-ctp-requester-context-identifiers-in-transaction.md`, ADR0029 requester
  progress, ADR0030 response identity and ADR0031 full CFG6: approved prerequisite semantics.
- Original source ranges and production-boundary regression fixtures: implementation authority.
- `dev-knowledge/specification/`: unavailable in this worktree; no missing PDF is claimed as read.

Stage 1 mechanical config correction: the source range missed the tracked
`scratch/reliable-rerouting/clos_128nodes_alltoall_64k/network_attribute.txt` snapshot.
Removed its obsolete `ExperimentTaAckPacketBytes "0"` line, following the already approved
parameter removal. No workload/topology/other parameter changed; this large case is not rerun.
The normal rejection/catalog fixtures validate that the retired key cannot remain accepted.

## Stage 2 fresh acceptance

Destination commit: `3d3451be9` (packet-format encapsulation).
Stage 2 targeted build PASS; 31/31 focused suites PASS. All six scenarios and parsers PASS;
26,984 timestamped wire records and 169 output artifacts exactly equal stage 1, without
normalization. Source input hashes also match. Evidence: `stage-2-suites.json`,
`stage-2-cases/comparison.json` and stage 2 logs under the local evidence root.
Separate source review and delta audit confirm exact approved source `7d569d914` plus next's
unchanged additions, including switch event pruning and tests. No unresolved findings.

## Stage 3 fresh acceptance

Destination commit: `8269664d1` (terminal consumption).
Stage 3 targeted build PASS; 22/22 focused suites PASS. All six scenarios and parsers PASS;
26,984 timestamped wire records and 169 output artifacts equal stage 1 exactly, without normalization.
Evidence: `stage-3-suites.json`, `stage-3-cases/comparison.json` and stage 3 logs.
Separate review checked terminal rejection consumption, observer restoration, payload/tag lifetime,
CTP owner validation order, LDST trace lengths and synchronous ModifyLink behavior.
Source audit confirms exact `d1eb3a967` production/test code plus retained next additions.
No unresolved findings or extra protocol changes.

## Stage 4 fresh acceptance

This stage is recorded in the fourth and final local migration commit.
`python3.12 ./ns3 build -j2` completed the full configured build successfully, including
all configured scratch programs and the ROI write-counter caller. This is both stage 4 build
acceptance and the one final full build. Stage 4 focused acceptance: 22/22 suites PASS.
Source audit confirms exact approved `031950a32` code plus the retained next delta.

All eleven scenarios pass runner `--test=1 --rng-run=1`, trace parsing, expected task-ID cardinality
and finite ordered completion-time checks: 115 tasks total. The final 48,117 timestamped wire records
and 448 output artifacts are byte-identical to stage 1 (including all five extra CTP scenarios).
Stages 2 and 3 additionally compare the six cross-family cases to stage 1 independently.
Evidence: `stage-4-suites.json`, `final-case-summary.json`, `stage-4-cases/comparison.json`,
`stage-4-ctp-cases/comparison.json` and stage 4 build/capture/run logs.

Final root review checked synchronous reference lifetimes, fresh receive contexts, full ATAH
storage, shared size/TA helpers, prefix observation and unchanged buffering/ACK/RTO/CC behavior.
Independent Standards and Spec reviews each report 0 actionable findings. Both reviews were
read-only and ran no builds/tests; records are in `final-review.md`.

## Final integration

- Full configured release build: PASS (`python3.12 ./ns3 build -j2`).
- Default QUICK regression: **181/182 PASS, exit 1**; 0 skipped, 0 crashed. All 49 UnifiedBus
  suites PASS. This is not a full-suite PASS.
- The sole failure is `pcap-file`, opening absent `src/network/test/known.pcap` at
  `src/network/test/pcap-file-test-suite.cc:1249`. Actual failure XML and the exact command
  are retained in `logs/final-quick.xml` and `final-quick-command.json`.
  The base tree also lacks the fixture; the pcap implementation/header/test bytes are unchanged
  from `08005efd`. Hash proof and exact counts: `final-quick-summary.json`.
- Skill documentation regression: 20/20 PASS via the unittest command below.
- Four per-stage source delta audits, source/config fingerprint verification and `git diff --check`:
  PASS. Production sources validated by the full build and tests did not change afterward.
- Root review plus independent Standards/Spec review: 0 actionable findings on each axis.
- Final scenario acceptance: 11/11 PASS, 115 tasks, 48,117 wire rows and 448 output artifacts exactly
  equal stage 1; source inputs unchanged. Only the approved CTP prerequisite changes establish
  a new baseline. No equivalence claim is made between pre-migration compact CTP and full CTP.

MPI/MTP, general ns-3 examples and EXTENSIVE/TAKES_FOREVER tests are outside the configured
acceptance. The existing UnifiedBus examples suites did execute. Historical performance
measurements were not rerun. No remote push, merge or PR was performed.

## Reproduction commands

Executed from the new worktree; all commands were serial:

```sh
python3.12 ./ns3 configure --enable-modules=unified-bus --disable-examples --enable-tests --disable-mpi --disable-mtp --disable-werror -d release -G Ninja
python3.12 ./ns3 build -j2 ub-quick-example test-runner
# Each stage's exact suite names and invocations: .scratch/next-header-port/suites.json
python3.12 .scratch/next-header-port/run-suites.py 1
python3.12 .scratch/next-header-port/run-suites.py 2
python3.12 .scratch/next-header-port/run-suites.py 3
python3.12 ./ns3 build -j2
python3.12 .scratch/next-header-port/run-suites.py 4
python3.12 ./test.py --no-build --jobs 1 --retain --nocolor --verbose-failed --text=.scratch/next-header-port/logs/final-quick --xml=.scratch/next-header-port/logs/final-quick
python3.12 -m unittest discover -s tests/openusim_skills -p test_skill_docs.py
```

The targeted build was repeated after each of stages 1–3; stage 4 used the full build instead.
The local `build-capture.py` compiles the original small wrapper against the same configured
libraries. `run-cases.py` records exact runner/parser invocations, input/output SHA256 and wire
hashes in each case directory's `commands.jsonl` and `case-evidence.json`; `compare-cases.py`
checks equality without normalization. No historical raw evidence or wrapper was added to Git.

## Exact focused suite sets

All names below carry the `unified-bus-` prefix and ran via
`./build/utils/ns3.44-test-runner --test-name=NAME --verbose`.

Stage 1 (21 suites):

```text
wire-format, transaction-header-codecs, transaction-rules, transaction-urma
atomic, transaction-extensions, ldst-cfg, ctp-transaction
ctp-lifecycle, ctp-input, ctp-endpoint, jetty-inflight
modulo-sequence-regression, lifecycle, lifecycle-storage, examples
runtime-tools, switch-voq, tp-reservation, identity-connection-destroy
trace-writer
```

Stage 2 (31 suites):

```text
atomic, congestion-control, ctp-endpoint, ctp-input
ctp-lifecycle, ctp-transaction, dcqcn-marking, examples-compat
examples-smoke, flow-control, identity-connection-destroy, ldst-cfg
ldst-lifecycle, lifecycle, link-fault-input, modulo-sequence-regression
reliable-rerouting, retrans-cc-regression, runtime-tools, switch-voq
target-execution, tp-reservation, trace-writer, transaction-extensions
transaction-header-codecs, transaction-rules, transaction-urma, transport-ooo-regression
transport-pipeline, transport-retrans, wire-format
```

Stage 3 (22 suites):

```text
wire-format, transaction-header-codecs, transaction-rules, rtp-resolution
transport-retrans, transport-pipeline, congestion-control, transaction-extensions
atomic, transport-ooo-regression, modulo-sequence-regression, ldst-cfg
ldst-lifecycle, ctp-transaction, ctp-input, ctp-endpoint
ctp-lifecycle, target-execution, flow-control, reliable-rerouting
routing-modes, switch-voq
```

Stage 4 (22 suites):

```text
wire-format, transaction-header-codecs, transaction-rules, transaction-extensions
transaction-urma, transport-retrans, transport-pipeline, transport-ooo-regression
congestion-control, atomic, flow-control, routing
reliable-rerouting, ctp-transaction, ctp-lifecycle, ctp-input
ctp-endpoint, switch-voq, modulo-sequence-regression, rtp-resolution
routing-modes, structured-routing
```
