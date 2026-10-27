# Packet header encapsulation: implementation navigation

> Historical source evidence imported from `7d569d914`. Fresh next-migration results are
> recorded in [the next-port record](packet-header-next-port.md); results below were not rerun here.

The approved seven-ticket change introduces `ns3::UbPacketFormat`. Protocol owners prepare field
values and payloads; the format module owns header composition, restoring parsing, pure size
calculation and synchronous field modification. Header serialization and TA rules are unchanged.

## Source ownership

| Source | Responsibility |
| --- | --- |
| `src/unified-bus/model/protocol/ub-packet-format.h` | Value descriptions/parsed outputs and encode/parse/size/consume/modify contracts |
| `ub-packet-format-rtp.cc` in the same directory | Shared RTP prefix; DATA, ACK/NAK/SACK and CNP; UDP/IPv4 prepend; network modifier |
| `ub-packet-format-ctp.cc` | CFG6 CTP carrier/base/extensions; existing switch CNA16/CNA24 observation; CNA next-protocol read; NTH-based padding |
| `ub-packet-format-ldst.cc` | CFG7/NLP4 and CFG9/NLP0 compact request/response layouts, actual CNA restoration and explicit consumption |
| `ub-packet-format-control.cc` | Ordinary LPH, synchronous LPH modifier, control credit and LastAck body/header format |
| `ub-ta-codec.h/.cc` | Existing full TA base/extension codecs and UbTaHeaderPlan; synchronous extension restoration reuses actual decoded Headers |
| `ub-header.h/.cc` | Existing individual Header bit serialization; unchanged by this feature |
| `ub-transaction-rules.h/.cc` | Existing rule/response layouts and validation; no second rule table |
| `ub-ldst-packet-utils.h/.cc` | Existing address values, encoding constraints, CNA conversion and attribute checker; no packet-chain assembly |

All four format translation units and the public header are registered in
`src/unified-bus/CMakeLists.txt`. The namespace is a stateless C++ formatting boundary, not a new
protocol owner or ns-3 Object.

| Owner | Retained behavior and format calls |
| --- | --- |
| `ub-transport.cc` | Payload/fragment/tag preparation, PSN/MSN, CC, ACK/RTO/retransmission and completion; DATA/CNP/response encode and parse, complete packet size |
| `ub-ctp.cc` | Entity/port checks, salts, owner request lookup, peer/profile/opcode/TAID validation, explicit payload and completion; carrier → base → owner lookup → extensions |
| `ub-ldst-api.cc`, `ub-ldst-endpoint.cc` | LOAD/STORE behavior, salt/progress/requestId/inflight, payload copies, target callbacks, response scheduling and trace lengths |
| `ub-caqm.cc`, `ub-dcqcn.cc` | CC decisions, random draws, accounting and notifications inside synchronous network modifier callbacks |
| `ub-cbfc.cc`, `ub-datalink.cc` | Credit selection/accounting/notifications, control-frame Packet birth, read → Reset/SetCredits → consume, transmit scheduling |
| `ub-reliable-rerouting.cc` | LastAck input checks and original body Packet birth, three sends, timeouts, attempt/receiveNext state, traces and original-packet recovery |
| `ub-switch.cc` | Classification/routing/VOQ/owner dispatch and failure policy; shared prefix reads and LPH modifiers |
| `ub-fault.cc` | Existing fault classification and decisions; checked RTP prefix observation without a Packet snapshot |

## Remaining direct packet operations

The final audit searches both `.cc` and `.h` files under `src/unified-bus/model`, including indirect
helper callers and size paths. No unexplained external complete header chain remains.

| Operation outside format/TA/Header sources | Classification and reason |
| --- | --- |
| `ub-port.cc`: control detection, IncreaseRcvQueueSize, DecreaseRcvQueueSize | Single common header or LPH PeekHeader for control/VL accounting |
| `ub-switch.cc`: GetPacketType common-header read | Single Header classification; deeper CNA/RTP/CTP/LDST observations use the format API |
| `ub-caqm.cc`, `ub-dcqcn.cc`: initial common-header read | Single Header precondition before owner CC decision and synchronous format modification |
| `ub-cbfc.cc`: CbfcConsumeCrd, AccumulateReturnedCredit, CbfcSharedConsumeCrd | Single LPH VL read; existing cell/grant algorithms remain outside format |
| Existing explicit payload Copy/CreateFragment and Packet tags | Required business payload retention, fragmentation and identity, separate from parsing |
| CTP padding tail CreateFragment | Existing bounded 0–3-byte validation fragment, held only synchronously to restore removed padding; never a parsed Packet/payload view |
| CTP encoding AddAtEnd(Create<Packet>(zeroPadding, padding)) | Original carrier padding creation; excluded from logical payload and included in shared size calculation |
| `ub-remote-link.cc`: optional observer CopyPacketView and CopyPacketTransfer | Pre-existing observer isolation/remote transfer, with no protocol parsing introduced into links; MPI execution is outside this configured validation |
| Queue, trace, flow-control and recovery GetSize | Measurement of already prepared/queued complete Packets or explicitly consumed payload stages |

Legacy datalink aliases, port header helpers, LDST packet-network wrappers, switch prefix wrappers,
LastAck parser wrapper, unused EgressQueue header declaration and TTL macro were removed. Credit
and LastAck owner methods remain because they retain the original Packet birth and protocol-state
operations; they delegate wire mechanics to the format. RTP size queries include payload in the
same description used by the pure format size function. Parsed outputs contain required values,
never Packet ownership. Modifiers invoke the owner once synchronously and retain no callback or
Header reference.

## Wire contract

RTP DATA/ACK/SACK/CNP retain their original header chains and conditional extensions. CTP retains
CNA16, CTPH, UPI/EID, full TA and 0–3 trailing padding bytes aligned from NTH, excluding LPH. Its CNP
branch still returns before DATA-only TA/padding work. LDST retains compact headers, CFG7/CNA24
NLP4, CFG9/CNA16 NLP0, response CFG, current LOAD payload and encodedLength. Credit control has no
extra ordinary LPH. LastAck retains its four-byte big-endian body and 16/18-byte total lengths.
Restoring reads use actual decoded Header instances; there is no reserved-bit or serialization fix.

## Validation records

Per-ticket scope, actual commands, results, reviews and limitations are recorded separately:
[01](packet-header-encapsulation-01.md), [02](packet-header-encapsulation-02.md),
[03](packet-header-encapsulation-03.md), [04](packet-header-encapsulation-04.md),
[05](packet-header-encapsulation-05.md), [06](packet-header-encapsulation-06.md),
[07](packet-header-encapsulation-07.md).
Raw logs, frozen inputs, wire CSVs, output hashes and operational Batch Reuse Maps are intentionally
local under `.scratch/packet-header-encapsulation/execution/`; they are not committed artifacts.

Final configured full build passed. All 27 required suites passed in the final test.py run;
the full result was 181/182 PASS, with only the same missing-pcap failure observed before cleanup.
All six agreed scene runs and trace parsers succeeded. Their inputs, recorded output hashes and
26,984 timestamped wire records exactly match the frozen feature baseline. Twelve capture suites
passed; the six emitting fixtures also exactly match their frozen 394,706 wire records.

The validation configuration is release, unified-bus plus dependencies, tests enabled, and
examples/MPI/MTP disabled. Build/test tasks run serially with build parallelism limited to two jobs.
Default test.py QUICK fullness is used. Unified Bus examples-smoke/examples-compat are test suites
and still run despite general ns-3 examples being disabled. No runtime performance improvement is
claimed. The original missing `src/network/test/known.pcap` fixture is recorded with exact component
blob hashes and baseline tree evidence; no unrelated fixture or expected output was generated.

## Knowledge Sources

Approved design/tickets and issues 01–07; AGENTS.md, CONTEXT.md, repository implementation workflow;
ADRs 0023/0029/0030/0031; original active source at `b9da61208aeb44975ee4177879d6f454599e1a0b` and
existing production-boundary fixtures. `dev-knowledge/specification/` is absent in this worktree;
no unavailable specification PDF is cited as inspected.
