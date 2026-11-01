# Unified Bus Trace Runlog Format

By default, the Unified Bus trace writer emits comma-separated value (CSV) files under a
case's `runlog/` directory. Each file has one fixed header followed by data
rows. The header is the format contract; no per-run JSON schema is required.

This document is a human reference for the CSV headers. It does not replace
the CSV header itself.

## General Rules

- `time_ps` is an integer simulation timestamp in picoseconds.
- `time_ns` is an integer simulation timestamp in nanoseconds. It is used only
  by lifecycle traces.
- An empty field is not applicable or was not provided by the event. Empty and
  numeric zero are different values.
- Fields ending in `_bytes` are byte counts. Fields ending in `_bps` are bit
  rates.
- `node_X` and `port_Y` in a filename identify the writer owner and local
  port. They are not additional columns.
- CSV fields use normal CSV quoting. Semicolon-separated values inside one
  field are not separate CSV columns.

## TaskTrace

Files: `TaskTrace_node_*.csv`

For MEM tasks, the standard runner subscribes to `UbLdstInstance` start/completion events.
It does not also subscribe to the App's forwarded MEM events, which would write duplicate
rows for the same task. Public App trace sources remain available to custom observers.

Header:

```csv
time_ps,event,task_id,jetty_num,ta_ssn
```

| Field | Meaning |
| --- | --- |
| `time_ps` | Simulation time of the task event, in ps. |
| `event` | Task event name, such as `WQE Starts`, `WQE Completes`, `MEM Task Starts`, or `COMPUTE Task Completes`. |
| `task_id` | Identifier of the whole task. One task may contain multiple transaction operations. |
| `jetty_num` | Local Jetty identifier when the event is Jetty-scoped; empty otherwise. |
| `ta_ssn` | Transaction-operation sequence number when operation-scoped; empty for task-only events. |

Use `(task_id, ta_ssn)` for an operation-level join. Joining only on
`task_id` intentionally groups all operations in one task.

## PortTrace

Files: `PortTrace_node_*_port_*.csv`

Header:

```csv
time_ps,event,port_id,packet_size_bytes
```

`event` is normally `Port Tx` or `Port Rx`. `packet_size_bytes` is the
size reported by that port event. This trace is a port event stream and does
not contain transport or task metadata.

## QueueTrace

Files: `QueueTrace_node_*_port_*.csv`

Header:

```csv
time_ps,event,source,port_id,in_port,priority,out_port_voq_bytes,egress_bytes,total_bytes,ingress_occupancy_bytes
```

| Field | Meaning |
| --- | --- |
| `time_ps` | Simulation time of the queue observation, in ps. |
| `event` | Queue event family. The current writer uses `Queue Update`. |
| `source` | Producer or observation point: `SAMPLE`, `VOQ`, `ingress`, `EGRESS_ENQUEUE`, or `EGRESS_DEQUEUE`. |
| `port_id` | Output-port context for output/egress observations. For ingress records it is the input-port context used by the callback. |
| `in_port` | Input-port identifier for ingress-scoped rows; empty for aggregate output rows. |
| `priority` | Ingress queue priority for ingress-scoped rows; empty for aggregate output rows. |
| `out_port_voq_bytes` | Aggregate bytes held by all VOQ groups under this output port. Groups are keyed by `(outPort, priority, inPort)`; this is not one individual VOQ. |
| `egress_bytes` | Current bytes in the local egress queue for this output port. |
| `total_bytes` | `out_port_voq_bytes + egress_bytes` for output-port observations. Empty without an aggregate snapshot. |
| `ingress_occupancy_bytes` | Current post-update bytes held by the ingress queue identified by `(in_port, priority)`. It is an occupancy snapshot, not an enqueue/dequeue delta. |

`VOQ` and `SAMPLE` rows are aggregate snapshots. Ingress rows carry the
per-input `(in_port, priority)` occupancy in `ingress_occupancy_bytes`. Egress rows
use the callback's egress occupancy in `egress_bytes`; an empty
`ingress_occupancy_bytes` means the row has no ingress occupancy snapshot.

## PacketTrace

Files: `PacketTrace_node_*.csv`

Header:

```csv
time_ps,event,task_id,transport,src_tpn,dst_tpn,tp_msn,psn,port_id,src_node,dst_node,src_entity,dst_entity,vl,ta_ssn,out_port,payload_bytes,ta_opcode,packet_type,peer_type,traversal_node
```

| Field | Meaning |
| --- | --- |
| `time_ps` | Simulation time of the packet event, in ps. |
| `event` | Unified Bus packet event, for example `First Packet Sends`, `Last Packet ACKs`, or `Last Packet Traverses`. |
| `task_id` | Owning task identifier when available. |
| `transport` | Unified Bus path that produced the event, such as `TP`, `CTP`, or `LDST`. |
| `src_tpn`, `dst_tpn` | Source and destination transport-point numbers when available. |
| `tp_msn` | Transport message sequence number when available. |
| `psn` | Packet sequence number when available. |
| `port_id` | Local port associated with the event when available. |
| `src_node`, `dst_node` | Packet source and destination node identifiers when available. |
| `src_entity`, `dst_entity` | Transaction entity identifiers when available. |
| `vl` | Virtual-lane identifier from the packet or transaction route. |
| `ta_ssn` | Transaction-operation sequence number when available. |
| `out_port` | Output port selected by the current node when available. |
| `payload_bytes` | Payload size associated with the event, in bytes. |
| `ta_opcode` | Transaction operation code when available. |
| `packet_type` | Unified Bus packet type when available. |
| `peer_type` | Peer classification when available. |
| `traversal_node` | Node that emitted a `Last Packet Traverses` record. It is an event owner, not a hop count or routing decision. |

`PacketTrace` is an event stream for Unified Bus paths covered by these
callbacks. It is not a generic trace for every ns-3 protocol and does not mean
that every row is an RTP row.

## AllPacketTrace

Files: `AllPacketTrace_PKT_node_*.csv`, `AllPacketTrace_ACK_node_*.csv`,
and other packet-type files emitted by the same callback.

Header:

```csv
time_ps,packet_uid,psn,src,dst,src_tpn,dst_tpn,type,ack_info,size_bytes,task_id,path_nodes,recv_ports,send_ports,recv_times_ns,send_times_ns
```

| Field | Meaning |
| --- | --- |
| `time_ps` | Time at which the complete packet observation is emitted, in ps. |
| `packet_uid` | Packet identifier assigned by the simulation. |
| `psn` | Packet sequence number when available. |
| `src`, `dst` | Source and destination node identifiers. |
| `src_tpn`, `dst_tpn` | Source and destination transport-point numbers when available. |
| `type` | Packet type such as `PKT`, `ACK`, `NAK`, `SACK`, or `CONTROL`. |
| `ack_info` | ACK/NAK detail when available. |
| `size_bytes` | Packet size, in bytes. |
| `task_id` | Owning task identifier when available. |
| `path_nodes` | Node sequence observed for the packet. |
| `recv_ports` | Receive-port sequence aligned with `path_nodes`. |
| `send_ports` | Send-port sequence aligned with `path_nodes`. |
| `recv_times_ns` | Receive timestamps aligned with `path_nodes`, in ns. |
| `send_times_ns` | Send timestamps aligned with `path_nodes`, in ns. |

The five path fields are semicolon-separated arrays inside one CSV cell. The
same array index is the same path observation. An endpoint can have an empty
receive or send port/time because that direction does not apply at that end.
The writer keeps this compact one-row representation; analysis code may split
it into one row per hop as a derived view.

## TPGPhaseTrace

File: `TPGPhaseTrace.csv`

Header:

```csv
time_ps,src_node,dst_node,task_id,member_count,initial_index,initial_port,strategy,member_ports
```

`member_ports` is a semicolon-separated list of member ports. The file is
created only when the TPG trace gate is enabled and a TPG phase event occurs.

## PFC Traces

Files: `PfcTrace_node_*_port_*.csv` and
`PfcDynamicTrace_node_*_port_*.csv`.

Headers:

```csv
time_ps,event,action,priority,ingress_bytes
time_ps,event,action,priority,ingress_total_bytes,shared_used_bytes,headroom_used_bytes,xoff_bytes,xon_bytes
```

The first file records fixed-PFC actions and the ingress byte amount. The
second records dynamic-PFC accounting and whether the action pauses or resumes
the priority. All byte fields are bytes; `priority` is a scheduler priority
and is not renamed to `vl` here.

## CBFC Trace

Files: `CbfcTrace_node_*_port_*.csv`

Header:

```csv
time_ps,event,action,reason,vl,available_credit_bytes,next_packet_bytes,delta_credit_bytes,trigger_threshold_bytes,emit_min_pending_bytes,credit_bytes,pending_credit_bytes,send_credit_bytes,credit_cell_bytes
```

All credit quantities in this file are bytes. The producer passes the current
cell geometry for the port, and the writer records it in `credit_cell_bytes`
on every row. The conversion is:

```text
credit_bytes = credit_cells * credit_cell_bytes
credit_cell_bytes = CbfcFlitLenByte * CbfcFlitsPerCell
```

Control-frame pending/send values are first converted to cell-equivalent
amounts using the configured control return grain. This keeps the CSV in bytes
without exposing a second cell-valued column family.

| Field | Meaning |
| --- | --- |
| `time_ps` | Event time, in ps. |
| `event` | `CBFC`. |
| `action` | `BLOCK`, `RESUME`, `CREDIT_LEVEL`, `CREDIT_RESTORE`, or `CONTROL_SEND`. |
| `reason` | Producer reason for a level change or control-frame send. |
| `vl` | VL row index. Vector values are emitted one row per VL. Scalar events use the credit array index passed by CBFC. |
| `available_credit_bytes` | Current available credit for the row's VL, in bytes. |
| `next_packet_bytes` | Size of the next packet considered by admission, in bytes. |
| `delta_credit_bytes` | Signed change in available credit, in bytes. |
| `trigger_threshold_bytes` | Control-return threshold, in bytes. |
| `emit_min_pending_bytes` | Minimum pending credit required to emit a control update, in bytes. |
| `credit_bytes` | Credit amount carried by a restore observation, in bytes. |
| `pending_credit_bytes` | Pending return credit for the row's VL, in bytes. |
| `send_credit_bytes` | Credit for the row's VL carried by the control frame, in bytes. |
| `credit_cell_bytes` | Runtime cell size used for this row, in bytes. |

## Congestion-Control Traces

DCQCN files and headers:

```csv
time_ps,event,out_port,total_queue_bytes,mark_probability
time_ps,event,action,ecn,location
time_ps,event,reason,alpha,current_rate_bps,target_rate_bps,bytes_since_last_increase,time_recovery_events,byte_recovery_events
```

These are respectively mark, CNP, and sender-state records. `location` is
the producer's location flag; it is not a node identifier.

CAQM files and headers:

```csv
time_ps,event,psn_start,psn_end,ce,ie,hint_e
time_ps,event,psn,sequence,in_flight,cwnd,ce,ie,hint
```

These are respectively ACK feedback and sender-state records. The `ce`,
`ie`, and hint fields retain the protocol's encoded values.

## TP Debug Trace

Files: `TpDebugTrace_node_*_tpn_*.csv`

Header:

```csv
time_ps,event,reason,psn_snd_nxt,psn_snd_una,inflight_packets,max_inflight_packets,inflight_limited,cc_limited,send_window_limited,active_segments,total_segments,ack_queue_len,cnp_queue_len
```

Counters are snapshots from the transport sender. The three `*_limited`
fields are boolean values encoded as `0` or `1`.

## LifecycleTrace

Files: `LifecycleTrace_node_*.csv` (with an optional rank suffix in MPI mode).

Header:

```csv
time_ns,ownerNode,ownerSequence,recordType,resourceKind,localId,generation,subjectKind,subjectId,event,before,delta,after,outcome,reason,siteId
```

`recordType`, `resourceKind`, `subjectKind`, `event`, `outcome`,
`reason`, and `siteId` are numeric enum values defined in
`src/unified-bus/model/ub-lifecycle-trace.h`. Stable values currently used
by the writer include:

| Enum | Values |
| --- | --- |
| `recordType` | `1 RESOURCE_STATE`, `2 LEDGER_DELTA`, `4 TERMINAL_OUTCOME`, `5 SUMMARY` |
| `subjectKind` | `0 NONE`, `1 RESOURCE`, `3 LEASE`, `4 WORK` |
| `outcome` | `0 NONE`, `1 COMPLETED`, `2 FAILED`, `3 CANCELED`, `4 FLUSHED` |
| `resourceKind` | `1 RTP_ENDPOINT`, `2 WQE`, `3 TRANSACTION_OPERATION`, `4 TRANSACTION_SEGMENT`, `5 JETTY`, `6 RTP_TPG`, `7 RTP_CONNECTION`, `8 CTP_SERVICE`, `9 LDST_INSTANCE`, `10 LDST_SEGMENT` |

The event, reason, and site registries are kept in the same C++ enum header;
the CSV does not emit a separate lifecycle schema file. `before`, `delta`,
and `after` are signed lifecycle counters. `ownerSequence` is monotonic
within an owner node. `localId` plus `generation` distinguishes reused
local resource identifiers.

## Joining Traces

- Task-level joins use `task_id`.
- Transaction-operation joins use `(task_id, ta_ssn)` when both are present.
- Packet-level joins use `packet_uid`; use `psn` when packet sequence is also needed.
- `PacketTrace` is an event stream. `AllPacketTrace` is a packet-level path summary. They answer different questions and are not interchangeable.
- `path_nodes`, `recv_ports`, `send_ports`, `recv_times_ns`, and `send_times_ns` are aligned arrays, not independent lists.

## File Selection and Compatibility

For a logical trace basename, tools should select at most one representation in
this order:

1. uncompressed `.csv`;
2. compressed `.csv.gz`;
3. legacy prose `.tr`;
4. compressed legacy `.tr.gz`.

This prevents a stale legacy file from being read when a canonical CSV exists.
The CSV header remains authoritative for the CSV representation. Legacy `.tr`
files remain readable for historical cases; they do not acquire the new column
names retroactively.

Trace gates permit recording but do not create modeled events. For example, a
TPG or congestion-control file may be absent when its corresponding event never
occurs in the case.

## Optional Protobuf trace (frozen v1)

For runnable build/case/analysis/recovery commands, start with the
[usage guide](protobuf-trace-guide.md). The [acceptance index](protobuf-trace-acceptance.md)
records requirement coverage and the [benchmark](benchmarks/protobuf-trace/README.md) separates
collection savings from substantially slower offline analysis.

`NS3_UB_PROTOBUF_TRACE` is a CMake option, OFF by default. OFF never discovers,
generates or links Protobuf. ON requires an explicitly installed compatible `protoc`, C++
headers and `protobuf::libprotobuf-lite`; configuration generates and runs a small native
round-trip compatibility check. It never downloads dependencies. The first validated combination
is Ubuntu packages 3.21.12-8.2ubuntu0.4 (protoc/headers/Lite 3.21.12), CMake 3.28.3,
GCC 13 and Python protobuf 7.35.1. Cross-compiling is currently rejected by that native probe.

Add `-- -DNS3_UB_PROTOBUF_TRACE=ON` to the usual `./ns3 configure` command. For a
nonstandard install, pass `-DCMAKE_PREFIX_PATH=/path/to/prefix` and, when needed,
`-DProtobuf_PROTOC_EXECUTABLE=/path/to/protoc`. The configure output records selected paths
and versions. Python support is optional: install the tools submodule's
`trace_analysis/requirements-protobuf.txt` only when reading the new format.

At runtime, `global UB_TRACE_FORMAT "csv"` is the default. `"protobuf"` selects the new
encoding. **All 18 families are enabled in frozen schema/container 1/1.** All 18 family IDs and fields are registered in the schema and
[field registry](protobuf-trace-fields.md). Local, MTP, MPI and hybrid runners are supported;
MPI requires a result directory shared by every rank.
Reliable rerouting shares the packet gate; occupancy events retain their independent producer gate. Existing CSV presets remain available.

Task/Packet preserve the original fields and stream owners, including operation-specific presence,
TP/CTP/LDST differences and zero-valued observations. Optional absent values are Python `None`;
CSV restores empty fields. Known event shapes reject missing required observations. MEM remains
subscribed once through the existing LDST path. Direct automatic task and throughput analysis is
supported, using the historical formulas and endpoint subtraction without raw CSV intermediates.
AllPacket exposes the five aligned path arrays as lists of integers/None; export restores the
original semicolon columns, preserving ps event time and ns hop times. TPG member ports remain
ordered lists with duplicates retained. Queue observation points preserve their original empty
columns and occupancy values. Packet paths do not replace PacketTrace event timing.
Flow-control, congestion-control and TP debug keep original category gates and lazy streams.
CBFC credit columns remain signed bytes using the observed cell size. DCQCN alpha/probability
are normalized to six decimal places in the public view and retain six digits in CSV export;
bool fields export as 0/1. Free action/reason strings and CAQM numeric encodings are retained.

Protobuf files retain their basename and use `.pbtrace` under `runlog/protobuf/`. There
is no automatic CSV copy. The directory contains a compiled `schema.pb` snapshot and, only
after successful stream close, `manifest.json`. Each stream contains:

1. `UBTRACE\0`, little-endian uint32 container/schema versions, 32 raw SHA-256 bytes,
   and a uint32 length followed by the protobuf `TraceFileHeader` (at most 1 MiB).
2. Frames with minimal unsigned varint32 `(payload_bytes+1)` and a typed payload (at most
   `2^31-1` bytes). A length of 1 is a valid zero-byte message frame; Port still requires a valid event.
3. A zero sentinel, little-endian uint64 record and payload-byte counts, `UBEND\0\0\0`, EOF.

The header records family, rank, relative path and optional ownership. Streams are lazy: obtaining
an unused handle creates no file. LRU reopen appends without repeating the header. Finalize drains
accepted bytes, writes footers, checks flush/close and returns an exact inventory. Repeated successful
Finalize returns that inventory; failed finalization cannot be retried into success. Release discards
application chunks and never adds a footer. The runner exits nonzero on I/O failure. Completion
means that the recorded stream/set closed correctly, not that every simulated task completed.
There is no payload checksum, run identity, compression or power-loss durability guarantee.

The manifest records schema/container versions and schema file/hash. Local runs use layout=`local`,
world_size=1 and rank 0. MPI runs use layout=`mpi`, the actual world_size, and exactly ranks
0 through world_size-1 in order, including ranks with no events. Each rank has a sorted list of files.
Each entry contains path, trace_kind,
record_count, payload_bytes and file_bytes. An empty list is a valid zero-event run. The reader
rejects missing/extra `.pbtrace` files, duplicates, unsafe paths, unsupported versions, schema
mismatches, truncation and incorrect footers. Schema-only output without a manifest is incomplete.

The shared Python entry points are `trace_analysis.api.open_trace` and `export_trace`:

```python
from trace_analysis.api import open_trace, export_trace

with open_trace("case/runlog/protobuf/PortTrace_node_0_port_0.pbtrace") as trace:
    for record in trace:
        # record.fields holds named Python values; record.stream holds ownership/version metadata.
        process(record.fields)
    assert trace.status.state == "complete"

export_trace("case", output_dir="port-csv")
```

`open_trace` is a single-pass context manager. Early break/close leaves `unchecked`;
`validate_remaining()` consumes and validates the unread suffix without replay. Successful legacy
CSV/text/gzip exhaustion is `legacy_eof`. Ordinary errors raise the typed `TraceError` subclasses
exported by the API; they are never silently treated as EOF. Current shared-record support covers all 18 families in CSV;
legacy prose supports Task/Packet/Port. Historical text only exposes the
fields it contains; it does not acquire optional fields from the modern schema.

```sh
python3 scratch/ns-3-ub-tools/ub_tools.py trace export CASE --output-dir NEW_DIR --json
python3 scratch/ns-3-ub-tools/ub_tools.py trace export --file FILE.pbtrace --output-dir NEW_DIR
```

Case export validates the complete manifest and all streams; explicit files validate only the selected
streams and schemas. Schema discovery uses the file's directory (or the parent of a rank directory),
with `--schema` for an explicit location. It never reads source or downloads schema definitions.
The output must be absent or empty, and cannot be an input root or ancestor. All CSV and
`export-info.json` are prepared in a sibling staging directory and published only after validation
and close succeed. Export metadata records validation scope, counts, versions, hash and stop state.
`trace parse --format auto|csv|protobuf`
rejects mixed raw sources, including incomplete Protobuf output. Explicit format selection never
fills missing data from another format. Ordinary logs, traffic inputs and derived reports are not
competing raw formats. The compatible script accepts `parse_trace.py CASE [true|false]
[--format auto|csv|protobuf]`; its nonzero failures propagate through the runner.

Both reports are prepared and closed only after the required input is validated. Publication
uses an exclusive `.trace-analysis-publish.json` marker and backups in the output directory.
A handled replacement failure rolls back already replaced reports. Rollback failure or a crash
leaves the marker and available backups; subsequent analysis rejects the directory and identifies
those paths for inspection. This is recoverable two-file publication, not a cross-file atomic or
power-loss guarantee. Existing reports require `--overwrite` through `ub_tools.py`; the legacy
script retains its overwrite behavior.

Custom analysis owns its publication boundary. For a single input file, this example validates
the entire stream before replacing its own derived JSON result (it does not validate the case manifest):

```python
import json
import os
from pathlib import Path
import tempfile
from trace_analysis.api import open_trace

result = Path("port-total.json")
total = 0
with open_trace("case/runlog/protobuf/PortTrace_node_0_port_0.pbtrace") as reader:
    for record in reader:
        total += record.fields["packet_size_bytes"]
    assert reader.status.state == "complete"
    # If analysis had stopped early, call reader.validate_remaining() before publication.
with tempfile.NamedTemporaryFile(mode="w", dir=result.parent, delete=False) as output:
    temporary = Path(output.name)
    json.dump({"observed_bytes": total}, output)
try:
    os.replace(temporary, result)
finally:
    temporary.unlink(missing_ok=True)
```

The configure release check follows the official [version numbering scheme](https://protobuf.dev/support/version-support/):
modern compiler releases omit the language-specific C++ major. Release comparison supplements the
generated-code compile/link/run probe; it does not replace it. Use a paired installation as required
by the [C++ runtime compatibility policy](https://protobuf.dev/support/cross-version-runtime-guarantee/).
Only explicitly recorded combinations are verified. The tools
[compatibility matrix](../scratch/ns-3-ub-tools/testdata/protobuf/README.md) records Python
5.29.5, 6.33.5 and 7.35.1 historical checks and the unsupported 3.20.3 runtime.
No arbitrary future C++ or Python version is promised.

The frozen tools fixture `testdata/protobuf/schema-1-container-1/` contains real C++ archives,
paired CSV and report expectations, provenance and an exact file/hash inventory. Regression tests
read these inputs without regeneration. They cover all 18 families, local and hybrid output,
empty ranks and a zero-event archive, plus fixed CSV/text/gzip legacy inputs. The structure
contract `trace_analysis/schemas/schema-1.pb` remains immutable when later versions are added.
Decoding uses the archive descriptor, without simulator sources, protoc or generated Python
bindings. File hashes establish the archived schema identity; normalized message structure,
field types/presence and enum values establish support. Generator-only metadata changes can
change the hash without changing the schema version. Unknown versions or structural changes
are rejected, including when recovery is requested.

Lifecycle records use the existing record type and enum numbers. The shared reader/export view
retains camelCase column names, `time_ns`, signed counters and the INT64_MIN sentinel. Batch
emission writes ordinary ordered records, without a new on-disk batch wrapper. Protobuf output
remains active through `Simulator::Destroy()` and finalizes afterward; repeated finalization
adds no records or footer. Existing CSV output timing and optional lifecycle JSON metadata are
unchanged. MTP workers join before final simulator callbacks and Protobuf finalization.

### Parallel archives and failure handling

Single-process output remains flat. MPI files live under `runlog/protobuf/rank_N/`, so ranks can
use the same logical basename. Lifecycle retains its existing `_rank_N` basename suffix. Export
preserves rank directories; explicit-file reading needs the root archived `schema.pb` when it
cannot be discovered. Readers verify the manifest's complete rank list, rank/path ownership and
exact file set. Event traversal follows rank/path/in-file order, without global timestamp sorting.

Before cleanup, ranks compare resolved UB globals, UB attribute defaults, case path, MTP thread
count and schema identity. Rank 0 prepares the directory and publishes the schema; peers read and
compare its bytes before recording. After workers join and simulator callbacks finish, each rank
finalizes its own streams. Only finalized inventories are gathered, never events. Rank 0 publishes
the manifest, then runs automatic analysis once when enabled. Analysis failure makes the job fail
while leaving the already completed raw archive valid. MPI communicator release follows these steps.

Trace failures exit the failing process without draining chunks or calling MPI from a worker.
Whole-job termination depends on the launcher. The validated launcher is Open MPI 4.1.6 on Linux:
MPI-only runs provide `MPI_THREAD_SINGLE` (0), hybrid runs `MPI_THREAD_SERIALIZED` (2). Trace
collectives run on the main thread before workers start or after they join. No additional thread
support is requested. Validation of another launcher is required before claiming the same failure
propagation behavior; the 30-second watchdog is a failure, not a successful termination mechanism.

Rerouting raw streams are case-wide `reliable_rerouting.pbtrace` and
`reliable_rerouting_occupancy_events.pbtrace` under `runlog/protobuf/`. CSV retains the two
old `output/` paths. Export uses those original basenames in the selected output directory;
scenario CSV checkers can consume a separate readable case assembled from these exported files.
The occupancy summary remains CSV in `output/` in both modes. Optional rerouting endpoint values
are `None` in shared records and `na` in exported CSV; numeric zero remains zero. New runs clean
only runlog and the two old raw files, preserving summaries, reports and unrelated output files.


### Filtered export and explicit prefix recovery

```sh
python3 scratch/ns-3-ub-tools/ub_tools.py trace export CASE --output-dir VIEW --start-ps 1000 --end-ps 2000 --max-records 100
python3 scratch/ns-3-ub-tools/ub_tools.py trace recover CASE --output-dir RECOVERED --json
python3 scratch/ns-3-ub-tools/ub_tools.py trace recover --file FILE.pbtrace --schema schema.pb --output-dir RECOVERED
```

The matching public API is `recover_trace(case_path=None, *, files=None, output_dir,
schema_path=None, start_ps=None, end_ps=None, max_records=None)`; `export_trace` accepts the same
selection keywords. CASE and files are mutually exclusive. Selection uses integer ps and the
half-open interval `[start_ps, end_ps)`; lifecycle `time_ns * 1000` is used only for filtering,
leaving original units unchanged. `max_records` is a positive command-wide quota after time
filtering. Traversal is numeric rank, relative path, then original record order, not global time.
All selected input is validated even after the quota, and zero-match files retain the header.

`open_recovery_trace(path, *, schema_path=None)` reuses the regular decoder after strict header,
schema and version checks. A malformed record or footer stops at the continuous valid prefix;
state is `partial`, with reason and the bad frame/footer's starting offset. `bytes_read` counts
all examined bytes. No scanning past corruption, source repair or version bypass occurs. Header,
schema, unknown-version and OS I/O errors remain fatal. Early close stays `unchecked`.
`validate_remaining()` checks the suffix without replaying records or extending a custom aggregate.

Recovery of CASE discovers actual files without requiring a successful manifest. Discovery cannot
prove case completeness. Ordinary whole-case export requires the manifest and exact file set;
explicit files validate only their streams and schemas. Every selected input must pass its
preconditions; a fatal second input or failed second output leaves no formal output from this command.
Expected partial recovery exits 0 and the CLI explicitly reports partial; fatal errors exit nonzero.

Only actually incomplete inputs use `.partial.csv`; complete filtered or recovered input uses
`.csv`. Keep `export-info.json` with readable views. Version 1 metadata records mode, scope
(`whole_case`, `selected_files`, `discovered_files`), filters, total exported count and per-source
path, versions/hash, input state, validated/exported counts, stop offset and reason.
`input_set_complete` is true only for successful ordinary whole-case validation, false when an
input is partial, otherwise null for selected/discovered files. It never asserts task completion.

Both modes reuse staged whole-directory publication: no destination overwrite, no dangerous input
ancestor target, no recursive removal of an existing destination. Write/close/rename failure cleans
only this command's temporary output. This does not promise concurrent-writer transactions or fsync
power-loss durability. For custom analysis, use the validated-publication example above; recovery
consumers must additionally label partial results explicitly before publishing them.
