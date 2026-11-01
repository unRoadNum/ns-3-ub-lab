# Protobuf trace field registry (frozen schema 1)

The only editable wire schema is `src/unified-bus/proto/ub-trace.proto`. This table records
its frozen field tags, types, presence and existing producer types for all 18 families.
Container/schema 1/1 and the public/CSV rendering described here are historical contracts.
Never reuse published field tags or enum numbers. A changed event structure or meaning requires
an explicitly supported schema version; generator metadata alone does not.

Source boundaries: `ub-utils.cc` callbacks (most families), `ub-lifecycle-trace.h/.cc`
(lifecycle), and `ub-reliable-rerouting.h` (rerouting event structures).
Implicit fields are always provided by that event. Optional fields preserve missing versus zero;
CSV renders missing as empty, except rerouting `na`. Strings retain original labels and quoting.
Numeric values use decimal output; booleans use 0/1; time fields keep their named units.
Lifecycle's existing INT64_MIN counters remain actual numeric values, not new null sentinels.
AllPacket path times have uint64_t storage in the old tag but derive from signed simulation time;
the typed adapter must reject values outside int64_t rather than truncate.

## TraceFileHeader

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `trace_kind` | `TraceKind` | implicit | Stream metadata; optional ownership is distinct from event endpoints. |
| 2 | `relative_path` | `string` | implicit | Stream metadata; optional ownership is distinct from event endpoints. |
| 3 | `rank` | `uint32` | implicit | Stream metadata; optional ownership is distinct from event endpoints. |
| 4 | `owner_node` | `uint32` | optional | Stream metadata; optional ownership is distinct from event endpoints. |
| 5 | `owner_port` | `uint32` | optional | Stream metadata; optional ownership is distinct from event endpoints. |
| 6 | `owner_tpn` | `uint32` | optional | Stream metadata; optional ownership is distinct from event endpoints. |
| 7 | `packet_type` | `string` | optional | Stream metadata; optional ownership is distinct from event endpoints. |

## PortRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t Simulator::Now().GetPicoSeconds(), ps |
| 2 | `event` | `PortEvent` | implicit | Port Tx/Rx callback: enum1/2 → Port Tx/Port Rx |
| 3 | `port_id` | `uint32` | implicit | uint32_t callback portId |
| 4 | `packet_size_bytes` | `uint32` | implicit | uint32_t callback size, bytes |

## TaskRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | callback label |
| 3 | `task_id` | `uint32` | implicit | uint32_t |
| 4 | `jetty_num` | `uint32` | optional | uint32_t, empty if task-only |
| 5 | `ta_ssn` | `uint32` | optional | uint32_t, empty if not operation-scoped |

## PacketRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | callback label |
| 3 | `task_id` | `uint32` | optional | uint32_t |
| 4 | `transport` | `string` | implicit | TP/CTP/LDST label |
| 5 | `src_tpn` | `uint32` | optional | uint32_t, unavailable -> empty |
| 6 | `dst_tpn` | `uint32` | optional | uint32_t, unavailable -> empty |
| 7 | `tp_msn` | `uint32` | optional | uint32_t, unavailable -> empty |
| 8 | `psn` | `uint32` | optional | uint32_t, unavailable -> empty |
| 9 | `port_id` | `uint32` | optional | uint32_t, unavailable -> empty |
| 10 | `src_node` | `uint32` | optional | uint32_t, unavailable -> empty |
| 11 | `dst_node` | `uint32` | optional | uint32_t, unavailable -> empty |
| 12 | `src_entity` | `uint32` | optional | uint32_t, unavailable -> empty |
| 13 | `dst_entity` | `uint32` | optional | uint32_t, unavailable -> empty |
| 14 | `vl` | `uint32` | optional | uint32_t, unavailable -> empty |
| 15 | `ta_ssn` | `uint32` | optional | uint32_t, unavailable -> empty |
| 16 | `out_port` | `uint32` | optional | uint32_t, unavailable -> empty |
| 17 | `payload_bytes` | `uint32` | optional | uint32_t, unavailable -> empty |
| 18 | `ta_opcode` | `uint32` | optional | uint32_t, unavailable -> empty |
| 19 | `packet_type` | `uint32` | optional | uint32_t, unavailable -> empty |
| 20 | `peer_type` | `uint32` | optional | uint32_t, unavailable -> empty |
| 21 | `traversal_node` | `uint32` | optional | uint32_t, unavailable -> empty |

## AllPacketRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `packet_uid` | `uint64` | implicit | uint32_t callback, widen for Packet::GetUid |
| 3 | `psn` | `uint32` | optional | uint32_t |
| 4 | `src` | `uint32` | implicit | uint32_t |
| 5 | `dst` | `uint32` | implicit | uint32_t |
| 6 | `src_tpn` | `uint32` | optional | uint32_t |
| 7 | `dst_tpn` | `uint32` | optional | uint32_t |
| 8 | `type` | `string` | implicit | PacketType rendered label |
| 9 | `ack_info` | `string` | optional | std::string, unavailable -> empty |
| 10 | `size_bytes` | `uint32` | implicit | uint32_t, bytes |
| 11 | `task_id` | `uint32` | implicit | uint32_t |
| 12 | `path` | `PathHop` | repeated | UbPacketTraceTag, ordered aligned observations |

## PathHop

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `node` | `uint32` | implicit | uint32_t |
| 2 | `recv_port` | `uint32` | optional | uint32_t, UINT32_MAX -> empty |
| 3 | `send_port` | `uint32` | optional | uint32_t, UINT32_MAX -> empty |
| 4 | `recv_time_ns` | `int64` | optional | uint64_t source, ns; checked signed time conversion |
| 5 | `send_time_ns` | `int64` | optional | uint64_t source, ns; checked signed time conversion |

## QueueRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | Queue Update label |
| 3 | `source` | `string` | implicit | observation point label |
| 4 | `port_id` | `uint32` | implicit | uint32_t |
| 5 | `in_port` | `uint32` | optional | uint32_t, ingress-only |
| 6 | `priority` | `uint32` | optional | uint32_t, ingress-only |
| 7 | `out_port_voq_bytes` | `uint64` | optional | uint64_t occupancy, bytes; unavailable -> empty |
| 8 | `egress_bytes` | `uint64` | optional | uint64_t occupancy, bytes; unavailable -> empty |
| 9 | `total_bytes` | `uint64` | optional | uint64_t occupancy, bytes; unavailable -> empty |
| 10 | `ingress_occupancy_bytes` | `uint64` | optional | uint64_t occupancy, bytes; unavailable -> empty |

## TpgPhaseRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `src_node` | `uint32` | implicit | uint32_t |
| 3 | `dst_node` | `uint32` | implicit | uint32_t |
| 4 | `task_id` | `uint32` | implicit | uint32_t |
| 5 | `member_count` | `uint32` | implicit | uint32_t |
| 6 | `initial_index` | `uint32` | implicit | uint32_t |
| 7 | `initial_port` | `uint32` | implicit | uint16_t |
| 8 | `strategy` | `string` | implicit | const std::string& |
| 9 | `member_ports` | `uint32` | repeated | vector<uint16_t>, ordered; semicolon CSV |

## PfcRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | PFC label |
| 3 | `action` | `string` | implicit | const std::string& |
| 4 | `priority` | `uint32` | implicit | uint32_t |
| 5 | `ingress_bytes` | `uint64` | implicit | uint64_t, bytes |

## PfcDynamicRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | PFC_DYNAMIC label |
| 3 | `action` | `string` | implicit | bool pause rendered PAUSE/RESUME |
| 4 | `priority` | `uint32` | implicit | uint32_t |
| 5 | `ingress_total_bytes` | `uint64` | implicit | uint64_t, bytes |
| 6 | `shared_used_bytes` | `uint64` | implicit | uint64_t, bytes |
| 7 | `headroom_used_bytes` | `uint64` | implicit | uint64_t, bytes |
| 8 | `xoff_bytes` | `uint64` | implicit | uint64_t, bytes |
| 9 | `xon_bytes` | `uint64` | implicit | uint64_t, bytes |

## CbfcRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | CBFC label |
| 3 | `action` | `string` | implicit | const std::string& |
| 4 | `reason` | `string` | optional | const std::string&, unavailable -> empty |
| 5 | `vl` | `uint64` | implicit | uint32_t scalar or size_t vector index |
| 6 | `available_credit_bytes` | `sint64` | optional | int64_t CreditBytes, signed bytes |
| 7 | `next_packet_bytes` | `uint32` | optional | uint32_t, bytes |
| 8 | `delta_credit_bytes` | `sint64` | optional | int64_t CreditBytes, signed bytes |
| 9 | `trigger_threshold_bytes` | `sint64` | optional | int64_t CreditBytes, signed bytes |
| 10 | `emit_min_pending_bytes` | `sint64` | optional | int64_t CreditBytes, signed bytes |
| 11 | `credit_bytes` | `sint64` | optional | int64_t CreditBytes, signed bytes |
| 12 | `pending_credit_bytes` | `sint64` | optional | int64_t CreditBytes, signed bytes |
| 13 | `send_credit_bytes` | `sint64` | optional | int64_t CreditBytes, signed bytes |
| 14 | `credit_cell_bytes` | `uint32` | implicit | uint32_t, bytes |

## DcqcnMarkRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | DCQCN MARK label |
| 3 | `out_port` | `uint32` | implicit | uint32_t |
| 4 | `total_queue_bytes` | `uint64` | implicit | uint64_t, bytes |
| 5 | `mark_probability` | `double` | implicit | double; public view and CSV six decimal places |

## DcqcnCnpRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | DCQCN CNP label |
| 3 | `action` | `string` | implicit | const std::string& |
| 4 | `ecn` | `uint32` | implicit | uint8_t |
| 5 | `location` | `bool` | implicit | bool; CSV 0/1 |

## DcqcnSenderRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | DCQCN SENDER label |
| 3 | `reason` | `string` | implicit | const std::string& |
| 4 | `alpha` | `double` | implicit | double; public view and CSV six decimal places |
| 5 | `current_rate_bps` | `uint64` | implicit | uint64_t, bps |
| 6 | `target_rate_bps` | `uint64` | implicit | uint64_t, bps |
| 7 | `bytes_since_last_increase` | `uint64` | implicit | uint64_t, bytes |
| 8 | `time_recovery_events` | `uint32` | implicit | uint32_t |
| 9 | `byte_recovery_events` | `uint32` | implicit | uint32_t |

## CaqmAckRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | CAQM ACK label |
| 3 | `psn_start` | `uint32` | implicit | uint32_t |
| 4 | `psn_end` | `uint32` | implicit | uint32_t |
| 5 | `ce` | `uint32` | implicit | uint8_t |
| 6 | `ie` | `uint32` | implicit | uint8_t |
| 7 | `hint_e` | `uint32` | implicit | uint16_t |

## CaqmSenderRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | CAQM SENDER label |
| 3 | `psn` | `uint32` | implicit | uint32_t |
| 4 | `sequence` | `uint32` | implicit | uint32_t |
| 5 | `in_flight` | `uint32` | implicit | uint32_t |
| 6 | `cwnd` | `uint32` | implicit | uint32_t |
| 7 | `ce` | `uint32` | implicit | uint8_t |
| 8 | `ie` | `bool` | implicit | bool; CSV 0/1 |
| 9 | `hint` | `uint32` | implicit | uint16_t |

## TpDebugRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `event` | `string` | implicit | TP DEBUG label |
| 3 | `reason` | `string` | implicit | const std::string& |
| 4 | `psn_snd_nxt` | `uint64` | implicit | uint64_t |
| 5 | `psn_snd_una` | `uint64` | implicit | uint64_t |
| 6 | `inflight_packets` | `uint64` | implicit | uint64_t |
| 7 | `max_inflight_packets` | `uint64` | implicit | uint64_t |
| 8 | `inflight_limited` | `bool` | implicit | bool; CSV 0/1 |
| 9 | `cc_limited` | `bool` | implicit | bool; CSV 0/1 |
| 10 | `send_window_limited` | `bool` | implicit | bool; CSV 0/1 |
| 11 | `active_segments` | `uint32` | implicit | uint32_t |
| 12 | `total_segments` | `uint32` | implicit | uint32_t |
| 13 | `ack_queue_len` | `uint32` | implicit | uint32_t |
| 14 | `cnp_queue_len` | `uint32` | implicit | uint32_t |

## LifecycleRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ns` | `int64` | implicit | int64_t, ns |
| 2 | `owner_node / ownerNode` | `uint32` | implicit | uint32_t; CSV ownerNode |
| 3 | `owner_sequence / ownerSequence` | `uint64` | implicit | uint64_t; CSV ownerSequence |
| 4 | `record_type / recordType` | `uint32` | implicit | UbLifecycleTraceRecordType uint8_t; CSV recordType |
| 5 | `resource_kind / resourceKind` | `uint32` | implicit | UbLifecycleResourceKind uint8_t; CSV resourceKind |
| 6 | `local_id / localId` | `uint64` | implicit | uint64_t; CSV localId |
| 7 | `generation` | `uint64` | implicit | uint64_t |
| 8 | `subject_kind / subjectKind` | `uint32` | implicit | UbLifecycleTraceSubjectKind uint8_t; CSV subjectKind |
| 9 | `subject_id / subjectId` | `uint64` | implicit | uint64_t; CSV subjectId |
| 10 | `event` | `uint32` | implicit | UbLifecycleTraceEvent uint16_t |
| 11 | `before` | `sint64` | implicit | int64_t, signed counter including existing INT64_MIN sentinel |
| 12 | `delta` | `sint64` | implicit | int64_t, signed counter including existing INT64_MIN sentinel |
| 13 | `after` | `sint64` | implicit | int64_t, signed counter including existing INT64_MIN sentinel |
| 14 | `outcome` | `uint32` | implicit | UbLifecycleTraceOutcome uint16_t |
| 15 | `reason` | `uint32` | implicit | UbLifecycleTraceReason uint16_t |
| 16 | `site_id / siteId` | `uint32` | implicit | UbLifecycleTraceSite uint16_t; CSV siteId |

## ReliableReroutingRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `node_id` | `uint32` | implicit | uint32_t |
| 3 | `port_id` | `uint32` | implicit | uint32_t |
| 4 | `event` | `string` | implicit | std::string |
| 5 | `attempt_id` | `uint64` | implicit | uint64_t |
| 6 | `old_output` | `uint32` | optional | uint32_t, UB_REROUTING_NO_OUTPUT -> na |
| 7 | `new_output` | `uint32` | optional | uint32_t, UB_REROUTING_NO_OUTPUT -> na |
| 8 | `retry_packets` | `uint64` | implicit | uint64_t |
| 9 | `retry_bytes` | `uint64` | implicit | uint64_t |
| 10 | `pending_packets` | `uint64` | implicit | uint64_t |
| 11 | `pending_bytes` | `uint64` | implicit | uint64_t |
| 12 | `source_node` | `uint32` | optional | uint32_t, UB_REROUTING_NO_OUTPUT -> na |
| 13 | `source_port` | `uint32` | optional | uint32_t, UB_REROUTING_NO_OUTPUT -> na |
| 14 | `destination_node` | `uint32` | optional | uint32_t, UB_REROUTING_NO_OUTPUT -> na |
| 15 | `destination_port` | `uint32` | optional | uint32_t, UB_REROUTING_NO_OUTPUT -> na |
| 16 | `receive_next` | `uint32` | optional | uint32_t, UB_REROUTING_NO_OUTPUT -> na |
| 17 | `copy` | `uint32` | implicit | uint32_t |
| 18 | `owner` | `string` | implicit | std::string |
| 19 | `processing_packets` | `uint64` | implicit | uint64_t |
| 20 | `in_flight_packets` | `uint64` | implicit | uint64_t |
| 21 | `in_flight_bytes` | `uint64` | implicit | uint64_t |
| 22 | `failed_egress_packets` | `uint64` | implicit | uint64_t |
| 23 | `failed_egress_bytes` | `uint64` | implicit | uint64_t |
| 24 | `recovery_voq_packets` | `uint64` | implicit | uint64_t |
| 25 | `recovery_voq_bytes` | `uint64` | implicit | uint64_t |

## ReliableReroutingOccupancyRecord

| Tag | Field / original CSV column | Wire type | Presence | C++ source, unit and rendering |
| --- | --- | --- | --- | --- |
| 1 | `time_ps` | `int64` | implicit | int64_t, ps |
| 2 | `node_id` | `uint32` | implicit | uint32_t |
| 3 | `failed_port` | `uint32` | implicit | uint32_t portId |
| 4 | `stage` | `string` | implicit | std::string |
| 5 | `packets` | `uint64` | implicit | uint64_t |
| 6 | `bytes` | `uint64` | implicit | uint64_t |
| 7 | `peak_packets` | `uint64` | implicit | uint64_t |
| 8 | `peak_bytes` | `uint64` | implicit | uint64_t |
| 9 | `state` | `string` | implicit | std::string |
| 10 | `event` | `string` | implicit | std::string |
| 11 | `source` | `string` | implicit | std::string |

## Family IDs

IDs1–18 follow the `TraceKind` enum and the family list in `trace-runlog-format.md`.
0 is reserved for unspecified and cannot identify a stream. No message wrapper/oneof is added
per event. AllPacket tag12 is the ordered PathHop list, restoring the five original CSV arrays.

The tool's `trace_analysis/schemas/schema-1.pb` is generated from this same schema,
not independently maintained. It validates supported descriptor structure; decoding uses the
archived schema pool, cached by its bytes/hash identity. Generator metadata is not a version test.

| ID | Family |
| --- | --- |
| 0 | TRACE_KIND_UNSPECIFIED |
| 1 | TASK |
| 2 | PACKET |
| 3 | PORT |
| 4 | ALL_PACKET |
| 5 | QUEUE |
| 6 | TPG_PHASE |
| 7 | PFC |
| 8 | PFC_DYNAMIC |
| 9 | CBFC |
| 10 | DCQCN_MARK |
| 11 | DCQCN_CNP |
| 12 | DCQCN_SENDER |
| 13 | CAQM_ACK |
| 14 | CAQM_SENDER |
| 15 | TP_DEBUG |
| 16 | LIFECYCLE |
| 17 | RELIABLE_REROUTING |
| 18 | RELIABLE_REROUTING_OCCUPANCY |

## Port event values

| Value | PortEvent | CSV label |
| --- | --- | --- |
| 0 | PORT_EVENT_UNSPECIFIED | Invalid event; rejected |
| 1 | PORT_TX | Port Tx |
| 2 | PORT_RX | Port Rx |

Lifecycle numeric registries retain the existing C++ values documented in
`trace-runlog-format.md`; they are uint32 wire fields, not newly assigned Protobuf enums.

## Path/Queue/TPG capture boundaries

`TpRecvNotify` and `LdstRecvNotify` retain the original packet-type switch; NAK/SACK
remain in the ACK stream while the row retains its type. Owner node is the existing `src`
argument. The typed path adapter traverses `GetNodeTrace(i)` then `GetPortTrace(node)`
without sorting or deduplication. Port `UINT32_MAX` means both endpoint port/time are absent;
actual zero remains present. Present times are checked before conversion from uint64 to int64.
The shared view exposes five aligned integer/None arrays, and export restores semicolon columns.

Queue sample/VOQ/egress retain the original VOQ and egress readings and their sum; ingress
records retain only ingress occupancy, in-port and priority. Missing totals remain empty.
`TpgPhaseCreateNotify` retains member order, count, initial selection and free strategy text.
Its stream has no node owner and is created only on a recorded event. Both paired path
endpoint presence and TPG member-count/selection consistency are validated.

## Flow-control, congestion and debug capture boundaries

`PfcStateNotify` retains priority and a free action string; `PfcDynamicStateNotify` retains
PAUSE/RESUME and all five occupancy/threshold values. CBFC's four callbacks retain the same
per-VL loops, vector padding and presence differences. Credit cells are multiplied by the
callback's actual `creditCellBytes` using the original signed int64 expression before encoding.
No static cell size, new credit accounting or priority-to-VL conversion is introduced.

DCQCN mark/CNP/sender and CAQM ACK/sender retain their original callbacks and suppression
conditions. ECN/CE/IE/hint keep the source numeric encodings; bool fields export as 0/1.
`TpDebugStateNotify` retains its independent enable, node/TP filters and inclusive time window.
Reason/action strings remain free text where the callback accepts strings.

DCQCN doubles retain the captured value on wire. The public Python view normalizes alpha and
mark probability to the old six-decimal view; export always writes six decimal places, including
negative zero. The C++ CSV codec reuses the original fixed/setprecision(6) stream renderer.
Cross-language acceptance compares the previous renderer at ties and adjacent binary values.
