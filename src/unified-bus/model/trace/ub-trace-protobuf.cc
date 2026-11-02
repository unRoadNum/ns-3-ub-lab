// SPDX-License-Identifier: GPL-2.0-only
#include "ub-trace-protobuf.h"

#include "ns3/ub-lifecycle-trace.h"
#include "ns3/ub-reliable-rerouting.h"

#include <limits>
#include <unordered_map>
#ifdef UB_HAVE_PROTOBUF_TRACE
#include "ub-trace.pb.h"
#include "ub-trace-queue-experiment.pb.h"
#endif

namespace utils
{
#ifdef UB_HAVE_PROTOBUF_TRACE
extern const unsigned char ubTraceSchema[];
extern const std::size_t ubTraceSchemaSize;
extern const unsigned char ubTraceSchemaHash[32];
extern const char ubTraceSchemaHashHex[];
extern const unsigned char ubTraceBatchSchema[];
extern const std::size_t ubTraceBatchSchemaSize;
extern const unsigned char ubTraceBatchSchemaHash[32];
extern const char ubTraceBatchSchemaHashHex[];
#endif
namespace
{
void
AppendLittleEndian(std::string& bytes, uint64_t value, unsigned width)
{
    for (unsigned i = 0; i < width; ++i)
    {
        bytes.push_back(static_cast<char>(value & 255));
        value >>= 8;
    }
}

#ifdef UB_HAVE_PROTOBUF_TRACE
std::string
EncodeFrame(const google::protobuf::MessageLite& message, uint64_t& payloadBytes,
            uint32_t logicalCount = 0)
{
    const auto size = message.ByteSizeLong();
    TraceRequire(size <= static_cast<std::size_t>(std::numeric_limits<int32_t>::max()),
                 UbTraceCode::ENCODING,
                 "encode",
                 "",
                 "Protobuf payload exceeds 2^31-1 bytes");
    // Preserve the 3/3 columns envelope while reusing the original Queue body.
    const auto envelopeBytes = logicalCount ? (logicalCount < 128 ? 2u : 3u) : 0u;
    uint32_t length = static_cast<uint32_t>(size) + envelopeBytes + 1;
    std::string frame;
    frame.reserve(size + 5);
    while (length >= 128)
    {
        frame.push_back(static_cast<char>((length & 127) | 128));
        length >>= 7;
    }
    frame.push_back(static_cast<char>(length));
    if (logicalCount)
    {
        frame.push_back(1); // Column representation.
        uint32_t count = logicalCount;
        while (count >= 128)
        {
            frame.push_back(static_cast<char>((count & 127) | 128));
            count >>= 7;
        }
        frame.push_back(static_cast<char>(count));
    }
    const auto offset = frame.size();
    frame.resize(offset + size);
    TraceRequire(message.SerializeToArray(frame.data() + offset, static_cast<int>(size)),
                 UbTraceCode::ENCODING,
                 "encode",
                 "",
                 "Protobuf serialization failed");
    payloadBytes = size + envelopeBytes;
    return frame;
}
#endif
} // namespace

struct UbQueueBatchEncoder::Impl
{
    UbQueueBatchOptions options;
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::QueueBatchExperiment batch;
    std::unordered_map<std::string, uint32_t> events, sources;
    int64_t previousTime{0};
    std::size_t estimatedBytes{0};
#endif
};

UbQueueBatchEncoder::UbQueueBatchEncoder(UbQueueBatchOptions options)
    : m_impl(std::make_unique<Impl>())
{
    TraceRequire(TraceProtobufAvailable() && options.maxRecords > 0 && options.maxRecords <= 1024 &&
                     options.maxEstimatedBytes > 0,
                 UbTraceCode::CONFIG,
                 "queue-batch",
                 "",
                 "Experimental QueueTrace requires Protobuf and 1..1024 rows per block");
    m_impl->options = options;
}

UbQueueBatchEncoder::~UbQueueBatchEncoder() = default;

std::string
UbQueueBatchEncoder::Flush(uint64_t& payloadBytes)
{
    payloadBytes = 0;
#ifdef UB_HAVE_PROTOBUF_TRACE
    auto& state = *m_impl;
    if (state.batch.count() == 0)
    {
        return {};
    }
    auto bytes = EncodeFrame(state.batch, payloadBytes, state.batch.count());
    state.batch.Clear();
    state.events.clear();
    state.sources.clear();
    state.estimatedBytes = 0;
    return bytes;
#else
    return {};
#endif
}

std::string
UbQueueBatchEncoder::Append(const UbQueueTraceRecord& record, uint64_t& payloadBytes)
{
    payloadBytes = 0;
#ifdef UB_HAVE_PROTOBUF_TRACE
    auto& state = *m_impl;
    auto& batch = state.batch;
    const auto& options = state.options;
    // Conservative bound on scalar packed data, plus new label bytes. A single
    // large record is legal under the same 2^31-1 payload limit as v1.
    const std::size_t estimate = 128 + record.event.size() + record.source.size();
    const bool deltaOverflow =
        options.deltaTime &&
        ((state.previousTime > 0 &&
          record.timePs < std::numeric_limits<int64_t>::min() + state.previousTime) ||
         (state.previousTime < 0 &&
          record.timePs > std::numeric_limits<int64_t>::max() + state.previousTime));
    std::string frames;
    if (batch.count() && ((options.fixedPort && batch.port_id() != record.portId) ||
                          deltaOverflow || estimate > options.maxEstimatedBytes ||
                          state.estimatedBytes > options.maxEstimatedBytes - estimate))
    {
        frames = Flush(payloadBytes);
    }
    if (batch.count() == 0)
    {
        batch.set_encoding_flags((options.dictionary ? 1 : 0) | (options.deltaTime ? 2 : 0) |
                                 (options.fixedPort ? 4 : 0));
        if (options.deltaTime)
        {
            batch.set_first_time_ps(record.timePs);
        }
        if (options.fixedPort)
        {
            batch.set_port_id(record.portId);
        }
    }
    else if (options.deltaTime)
    {
        batch.add_delta_ps(record.timePs - state.previousTime);
    }
    if (!options.deltaTime)
    {
        batch.add_absolute_time_ps(record.timePs);
    }
    if (!options.fixedPort)
    {
        batch.add_port_ids(record.portId);
    }
    state.previousTime = record.timePs;
    if (options.dictionary)
    {
        const auto [event, newEvent] = state.events.try_emplace(record.event, state.events.size());
        if (newEvent)
        {
            batch.add_event_dictionary(record.event);
        }
        batch.add_event_id(event->second);
        const auto [source, newSource] =
            state.sources.try_emplace(record.source, state.sources.size());
        if (newSource)
        {
            batch.add_source_dictionary(record.source);
        }
        batch.add_source_id(source->second);
    }
    else
    {
        batch.add_event_text(record.event);
        batch.add_source_text(record.source);
    }
    uint32_t presence = 0;
    if (record.inPort)
    {
        presence |= 1;
        batch.add_in_port(*record.inPort);
    }
    if (record.priority)
    {
        presence |= 2;
        batch.add_priority(*record.priority);
    }
    if (record.outPortVoqBytes)
    {
        presence |= 4;
        batch.add_out_port_voq_bytes(*record.outPortVoqBytes);
    }
    if (record.egressBytes)
    {
        presence |= 8;
        batch.add_egress_bytes(*record.egressBytes);
    }
    if (record.totalBytes)
    {
        presence |= 16;
        batch.add_total_bytes(*record.totalBytes);
    }
    if (record.ingressOccupancyBytes)
    {
        presence |= 32;
        batch.add_ingress_occupancy_bytes(*record.ingressOccupancyBytes);
    }
    batch.add_presence(presence);
    batch.set_count(batch.count() + 1);
    state.estimatedBytes += estimate;
    if (batch.count() == options.maxRecords || state.estimatedBytes >= options.maxEstimatedBytes)
    {
        uint64_t flushedPayload = 0;
        frames += Flush(flushedPayload);
        payloadBytes += flushedPayload;
    }
    return frames;
#else
    (void)record;
    return {};
#endif
}

bool
TraceProtobufAvailable()
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    return true;
#else
    return false;
#endif
}

std::string_view
TraceSchemaBytes(bool batched)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    return {reinterpret_cast<const char*>(batched ? ubTraceBatchSchema : ubTraceSchema),
            batched ? ubTraceBatchSchemaSize : ubTraceSchemaSize};
#else
    (void)batched;
    return {};
#endif
}

std::string_view
TraceSchemaHashHex(bool batched)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    return batched ? ubTraceBatchSchemaHashHex : ubTraceSchemaHashHex;
#else
    (void)batched;
    return {};
#endif
}

std::string
EncodeTraceProtobufHeader(UbTraceKind kind,
                          const std::string& relativePath,
                          uint32_t rank,
                          const UbTraceOwner& owner,
                          bool batched)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::TraceFileHeader header;
    header.set_trace_kind(static_cast<openusim::trace::TraceKind>(kind));
    header.set_relative_path(relativePath);
    header.set_rank(rank);
    if (owner.node)
    {
        header.set_owner_node(*owner.node);
    }
    if (owner.port)
    {
        header.set_owner_port(*owner.port);
    }
    if (owner.tpn)
    {
        header.set_owner_tpn(*owner.tpn);
    }
    if (owner.packetType)
    {
        header.set_packet_type(*owner.packetType);
    }
    const auto size = header.ByteSizeLong();
    TraceRequire(size <= 1024 * 1024,
                 UbTraceCode::ENCODING,
                 "header",
                 relativePath,
                 "Trace header exceeds 1 MiB");
    std::string bytes("UBTRACE\0", 8);
    AppendLittleEndian(bytes, batched ? 3 : 1, 4);
    AppendLittleEndian(bytes, batched ? 3 : 1, 4);
    bytes.append(
        reinterpret_cast<const char*>(batched ? ubTraceBatchSchemaHash : ubTraceSchemaHash),
        32);
    AppendLittleEndian(bytes, size, 4);
    const auto offset = bytes.size();
    bytes.resize(offset + size);
    TraceRequire(header.SerializeToArray(bytes.data() + offset, static_cast<int>(size)),
                 UbTraceCode::ENCODING,
                 "header",
                 relativePath,
                 "Cannot encode trace header");
    return bytes;
#else
    (void)kind;
    (void)relativePath;
    (void)rank;
    (void)owner;
    (void)batched;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "header",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbPortTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::PortRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(static_cast<openusim::trace::PortEvent>(record.event));
    message.set_port_id(record.portId);
    message.set_packet_size_bytes(record.packetSizeBytes);
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobufFooter(uint64_t count, uint64_t payloadBytes)
{
    std::string bytes(1, '\0');
    AppendLittleEndian(bytes, count, 8);
    AppendLittleEndian(bytes, payloadBytes, 8);
    bytes.append("UBEND\0\0\0", 8);
    return bytes;
}

std::string
EncodeTraceProtobuf(const UbTaskTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::TaskRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    message.set_task_id(record.taskId);
    if (record.jettyNum)
    {
        message.set_jetty_num(*record.jettyNum);
    }
    if (record.taSsn)
    {
        message.set_ta_ssn(*record.taSsn);
    }
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbPacketTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::PacketRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    if (record.taskId)
    {
        message.set_task_id(*record.taskId);
    }
    message.set_transport(record.transport);
    if (record.srcTpn)
    {
        message.set_src_tpn(*record.srcTpn);
    }
    if (record.dstTpn)
    {
        message.set_dst_tpn(*record.dstTpn);
    }
    if (record.tpMsn)
    {
        message.set_tp_msn(*record.tpMsn);
    }
    if (record.psn)
    {
        message.set_psn(*record.psn);
    }
    if (record.portId)
    {
        message.set_port_id(*record.portId);
    }
    if (record.srcNode)
    {
        message.set_src_node(*record.srcNode);
    }
    if (record.dstNode)
    {
        message.set_dst_node(*record.dstNode);
    }
    if (record.srcEntity)
    {
        message.set_src_entity(*record.srcEntity);
    }
    if (record.dstEntity)
    {
        message.set_dst_entity(*record.dstEntity);
    }
    if (record.vl)
    {
        message.set_vl(*record.vl);
    }
    if (record.taSsn)
    {
        message.set_ta_ssn(*record.taSsn);
    }
    if (record.outPort)
    {
        message.set_out_port(*record.outPort);
    }
    if (record.payloadBytes)
    {
        message.set_payload_bytes(*record.payloadBytes);
    }
    if (record.taOpcode)
    {
        message.set_ta_opcode(*record.taOpcode);
    }
    if (record.packetType)
    {
        message.set_packet_type(*record.packetType);
    }
    if (record.peerType)
    {
        message.set_peer_type(*record.peerType);
    }
    if (record.traversalNode)
    {
        message.set_traversal_node(*record.traversalNode);
    }
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbAllPacketTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::AllPacketRecord message;
    message.set_time_ps(record.timePs);
    message.set_packet_uid(record.packetUid);
    if (record.psn)
    {
        message.set_psn(*record.psn);
    }
    message.set_src(record.src);
    message.set_dst(record.dst);
    if (record.srcTpn)
    {
        message.set_src_tpn(*record.srcTpn);
    }
    if (record.dstTpn)
    {
        message.set_dst_tpn(*record.dstTpn);
    }
    message.set_type(record.type);
    if (record.ackInfo)
    {
        message.set_ack_info(*record.ackInfo);
    }
    message.set_size_bytes(record.sizeBytes);
    message.set_task_id(record.taskId);
    for (const auto& value : record.path)
    {
        auto& hop = *message.add_path();
        hop.set_node(value.node);
        if (value.recvPort)
        {
            hop.set_recv_port(*value.recvPort);
        }
        if (value.sendPort)
        {
            hop.set_send_port(*value.sendPort);
        }
        if (value.recvTimeNs)
        {
            hop.set_recv_time_ns(*value.recvTimeNs);
        }
        if (value.sendTimeNs)
        {
            hop.set_send_time_ns(*value.sendTimeNs);
        }
    }
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbQueueTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::QueueRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    message.set_source(record.source);
    message.set_port_id(record.portId);
    if (record.inPort)
    {
        message.set_in_port(*record.inPort);
    }
    if (record.priority)
    {
        message.set_priority(*record.priority);
    }
    if (record.outPortVoqBytes)
    {
        message.set_out_port_voq_bytes(*record.outPortVoqBytes);
    }
    if (record.egressBytes)
    {
        message.set_egress_bytes(*record.egressBytes);
    }
    if (record.totalBytes)
    {
        message.set_total_bytes(*record.totalBytes);
    }
    if (record.ingressOccupancyBytes)
    {
        message.set_ingress_occupancy_bytes(*record.ingressOccupancyBytes);
    }
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbTpgPhaseTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::TpgPhaseRecord message;
    message.set_time_ps(record.timePs);
    message.set_src_node(record.srcNode);
    message.set_dst_node(record.dstNode);
    message.set_task_id(record.taskId);
    message.set_member_count(record.memberCount);
    message.set_initial_index(record.initialIndex);
    message.set_initial_port(record.initialPort);
    message.set_strategy(record.strategy);
    for (const auto value : record.memberPorts)
    {
        message.add_member_ports(value);
    }
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbPfcTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::PfcRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    message.set_action(record.action);
    message.set_priority(record.priority);
    message.set_ingress_bytes(record.ingressBytes);
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbPfcDynamicTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::PfcDynamicRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    message.set_action(record.action);
    message.set_priority(record.priority);
    message.set_ingress_total_bytes(record.ingressTotalBytes);
    message.set_shared_used_bytes(record.sharedUsedBytes);
    message.set_headroom_used_bytes(record.headroomUsedBytes);
    message.set_xoff_bytes(record.xoffBytes);
    message.set_xon_bytes(record.xonBytes);
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbCbfcTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::CbfcRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    message.set_action(record.action);
    if (record.reason)
    {
        message.set_reason(*record.reason);
    }
    message.set_vl(record.vl);
    if (record.availableCreditBytes)
    {
        message.set_available_credit_bytes(*record.availableCreditBytes);
    }
    if (record.nextPacketBytes)
    {
        message.set_next_packet_bytes(*record.nextPacketBytes);
    }
    if (record.deltaCreditBytes)
    {
        message.set_delta_credit_bytes(*record.deltaCreditBytes);
    }
    if (record.triggerThresholdBytes)
    {
        message.set_trigger_threshold_bytes(*record.triggerThresholdBytes);
    }
    if (record.emitMinPendingBytes)
    {
        message.set_emit_min_pending_bytes(*record.emitMinPendingBytes);
    }
    if (record.creditBytes)
    {
        message.set_credit_bytes(*record.creditBytes);
    }
    if (record.pendingCreditBytes)
    {
        message.set_pending_credit_bytes(*record.pendingCreditBytes);
    }
    if (record.sendCreditBytes)
    {
        message.set_send_credit_bytes(*record.sendCreditBytes);
    }
    message.set_credit_cell_bytes(record.creditCellBytes);
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbDcqcnMarkTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::DcqcnMarkRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    message.set_out_port(record.outPort);
    message.set_total_queue_bytes(record.totalQueueBytes);
    message.set_mark_probability(record.markProbability);
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbDcqcnCnpTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::DcqcnCnpRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    message.set_action(record.action);
    message.set_ecn(record.ecn);
    message.set_location(record.location);
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbDcqcnSenderTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::DcqcnSenderRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    message.set_reason(record.reason);
    message.set_alpha(record.alpha);
    message.set_current_rate_bps(record.currentRateBps);
    message.set_target_rate_bps(record.targetRateBps);
    message.set_bytes_since_last_increase(record.bytesSinceLastIncrease);
    message.set_time_recovery_events(record.timeRecoveryEvents);
    message.set_byte_recovery_events(record.byteRecoveryEvents);
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbCaqmAckTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::CaqmAckRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    message.set_psn_start(record.psnStart);
    message.set_psn_end(record.psnEnd);
    message.set_ce(record.ce);
    message.set_ie(record.ie);
    message.set_hint_e(record.hintE);
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbCaqmSenderTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::CaqmSenderRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    message.set_psn(record.psn);
    message.set_sequence(record.sequence);
    message.set_in_flight(record.inFlight);
    message.set_cwnd(record.cwnd);
    message.set_ce(record.ce);
    message.set_ie(record.ie);
    message.set_hint(record.hint);
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbTpDebugTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::TpDebugRecord message;
    message.set_time_ps(record.timePs);
    message.set_event(record.event);
    message.set_reason(record.reason);
    message.set_psn_snd_nxt(record.psnSndNxt);
    message.set_psn_snd_una(record.psnSndUna);
    message.set_inflight_packets(record.inflightPackets);
    message.set_max_inflight_packets(record.maxInflightPackets);
    message.set_inflight_limited(record.inflightLimited);
    message.set_cc_limited(record.ccLimited);
    message.set_send_window_limited(record.sendWindowLimited);
    message.set_active_segments(record.activeSegments);
    message.set_total_segments(record.totalSegments);
    message.set_ack_queue_len(record.ackQueueLen);
    message.set_cnp_queue_len(record.cnpQueueLen);
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const ns3::UbLifecycleTraceRecord& record, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    openusim::trace::LifecycleRecord message;
    message.set_time_ns(record.timeNs);
    message.set_owner_node(record.ownerNode);
    message.set_owner_sequence(record.ownerSequence);
    message.set_record_type(static_cast<uint32_t>(record.recordType));
    message.set_resource_kind(static_cast<uint32_t>(record.resourceKind));
    message.set_local_id(record.localId);
    message.set_generation(record.generation);
    message.set_subject_kind(static_cast<uint32_t>(record.subjectKind));
    message.set_subject_id(record.subjectId);
    message.set_event(static_cast<uint32_t>(record.event));
    message.set_before(record.before);
    message.set_delta(record.delta);
    message.set_after(record.after);
    message.set_outcome(static_cast<uint32_t>(record.outcome));
    message.set_reason(static_cast<uint32_t>(record.reason));
    message.set_site_id(static_cast<uint32_t>(record.site));
    return EncodeFrame(message, payloadBytes);
#else
    (void)record;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbReliableReroutingTraceRecord& observation, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    const auto& record = observation.value;
    openusim::trace::ReliableReroutingRecord message;
    message.set_time_ps(observation.timePs);
    message.set_node_id(record.nodeId);
    message.set_port_id(record.portId);
    message.set_event(record.event);
    message.set_attempt_id(record.attemptId);
    if (record.oldOutput != ns3::UB_REROUTING_NO_OUTPUT)
    {
        message.set_old_output(record.oldOutput);
    }
    if (record.newOutput != ns3::UB_REROUTING_NO_OUTPUT)
    {
        message.set_new_output(record.newOutput);
    }
    message.set_retry_packets(record.retryPackets);
    message.set_retry_bytes(record.retryBytes);
    message.set_pending_packets(record.pendingPackets);
    message.set_pending_bytes(record.pendingBytes);
    if (record.sourceNode != ns3::UB_REROUTING_NO_OUTPUT)
    {
        message.set_source_node(record.sourceNode);
    }
    if (record.sourcePort != ns3::UB_REROUTING_NO_OUTPUT)
    {
        message.set_source_port(record.sourcePort);
    }
    if (record.destinationNode != ns3::UB_REROUTING_NO_OUTPUT)
    {
        message.set_destination_node(record.destinationNode);
    }
    if (record.destinationPort != ns3::UB_REROUTING_NO_OUTPUT)
    {
        message.set_destination_port(record.destinationPort);
    }
    if (record.receiveNext != ns3::UB_REROUTING_NO_OUTPUT)
    {
        message.set_receive_next(record.receiveNext);
    }
    message.set_copy(record.copy);
    message.set_owner(record.owner);
    message.set_processing_packets(record.processingPackets);
    message.set_in_flight_packets(record.inFlightPackets);
    message.set_in_flight_bytes(record.inFlightBytes);
    message.set_failed_egress_packets(record.failedEgressPackets);
    message.set_failed_egress_bytes(record.failedEgressBytes);
    message.set_recovery_voq_packets(record.recoveryVoqPackets);
    message.set_recovery_voq_bytes(record.recoveryVoqBytes);
    return EncodeFrame(message, payloadBytes);
#else
    (void)observation;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}

std::string
EncodeTraceProtobuf(const UbRecoveryOccupancyTraceRecord& observation, uint64_t& payloadBytes)
{
#ifdef UB_HAVE_PROTOBUF_TRACE
    const auto& record = observation.value;
    openusim::trace::ReliableReroutingOccupancyRecord message;
    message.set_time_ps(observation.timePs);
    message.set_node_id(record.nodeId);
    message.set_failed_port(record.portId);
    message.set_stage(record.stage);
    message.set_packets(record.occupancy.packets);
    message.set_bytes(record.occupancy.bytes);
    message.set_peak_packets(record.occupancy.peakPackets);
    message.set_peak_bytes(record.occupancy.peakBytes);
    message.set_state(record.state);
    message.set_event(record.event);
    message.set_source(record.source);
    return EncodeFrame(message, payloadBytes);
#else
    (void)observation;
    (void)payloadBytes;
    throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                              "encode",
                                              "",
                                              "Protobuf trace support is disabled"));
#endif
}
} // namespace utils
