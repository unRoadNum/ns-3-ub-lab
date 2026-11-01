// SPDX-License-Identifier: GPL-2.0-only
#include "ub-trace-csv.h"

#include "ns3/ub-lifecycle-trace.h"
#include "ns3/ub-reliable-rerouting.h"

#include <iomanip>
#include <sstream>
#include <type_traits>

namespace utils
{
namespace
{
template <typename T>
std::string
CsvVector(const std::vector<T>& values)
{
    std::ostringstream out;
    for (std::size_t i = 0; i < values.size(); ++i)
    {
        if (i != 0)
        {
            out << ';';
        }
        if constexpr (std::is_same_v<std::remove_cv_t<T>, uint8_t>)
        {
            out << static_cast<unsigned int>(values[i]);
        }
        else
        {
            out << values[i];
        }
    }
    return out.str();
}

std::string
CsvFixedSix(double value)
{
    std::ostringstream text;
    text << std::fixed << std::setprecision(6) << value;
    return text.str();
}
} // namespace

std::string
CsvEscape(std::string_view value)
{
    const bool quote = value.find_first_of(",\"\r\n") != std::string_view::npos;
    if (!quote)
    {
        return std::string(value);
    }

    std::string escaped;
    escaped.reserve(value.size() + 2);
    escaped.push_back('"');
    for (const char c : value)
    {
        if (c == '"')
        {
            escaped.push_back('"');
        }
        escaped.push_back(c);
    }
    escaped.push_back('"');
    return escaped;
}

std::string
CsvRow(std::initializer_list<std::string> fields)
{
    std::string row;
    bool first = true;
    for (const auto& field : fields)
    {
        if (!first)
        {
            row.push_back(',');
        }
        first = false;
        row += CsvEscape(field);
    }
    return row;
}

std::string_view
TraceCsvHeader(UbTraceKind kind)
{
    switch (kind)
    {
    case UbTraceKind::RELIABLE_REROUTING:
        return "time_ps,node_id,port_id,event,attempt_id,old_output,new_output,retry_packets,retry_"
               "bytes,"
               "pending_packets,pending_bytes,source_node,source_port,destination_node,destination_"
               "port,receive_next,copy,owner,processing_packets,"
               "in_flight_packets,in_flight_bytes,failed_egress_packets,failed_egress_bytes,"
               "recovery_voq_packets,recovery_voq_bytes";
    case UbTraceKind::RELIABLE_REROUTING_OCCUPANCY:
        return "time_ps,node_id,failed_port,stage,packets,bytes,peak_packets,peak_bytes,state,"
               "event,source";
    case UbTraceKind::LIFECYCLE:
        return ns3::UbLifecycleTrace::GetRecordHeader();
    case UbTraceKind::PORT:
        return "time_ps,event,port_id,packet_size_bytes";
    case UbTraceKind::TASK:
        return "time_ps,event,task_id,jetty_num,ta_ssn";
    case UbTraceKind::PACKET:
        return "time_ps,event,task_id,transport,src_tpn,dst_tpn,tp_msn,psn,port_id,src_node,dst_"
               "node,src_entity,dst_entity,vl,ta_ssn,out_port,payload_bytes,ta_opcode,packet_type,"
               "peer_type,traversal_node";
    case UbTraceKind::ALL_PACKET:
        return "time_ps,packet_uid,psn,src,dst,src_tpn,dst_tpn,type,ack_info,size_bytes,task_id,"
               "path_nodes,recv_ports,send_ports,recv_times_ns,send_times_ns";
    case UbTraceKind::QUEUE:
        return "time_ps,event,source,port_id,in_port,priority,out_port_voq_bytes,egress_bytes,"
               "total_bytes,ingress_occupancy_bytes";
    case UbTraceKind::TPG_PHASE:
        return "time_ps,src_node,dst_node,task_id,member_count,initial_index,initial_port,strategy,"
               "member_ports";
    case UbTraceKind::PFC:
        return "time_ps,event,action,priority,ingress_bytes";
    case UbTraceKind::PFC_DYNAMIC:
        return "time_ps,event,action,priority,ingress_total_bytes,shared_used_bytes,headroom_used_"
               "bytes,xoff_bytes,xon_bytes";
    case UbTraceKind::CBFC:
        return "time_ps,event,action,reason,vl,available_credit_bytes,next_packet_bytes,delta_"
               "credit_bytes,trigger_threshold_bytes,emit_min_pending_bytes,credit_bytes,pending_"
               "credit_bytes,send_credit_bytes,credit_cell_bytes";
    case UbTraceKind::DCQCN_MARK:
        return "time_ps,event,out_port,total_queue_bytes,mark_probability";
    case UbTraceKind::DCQCN_CNP:
        return "time_ps,event,action,ecn,location";
    case UbTraceKind::DCQCN_SENDER:
        return "time_ps,event,reason,alpha,current_rate_bps,target_rate_bps,bytes_since_last_"
               "increase,time_recovery_events,byte_recovery_events";
    case UbTraceKind::CAQM_ACK:
        return "time_ps,event,psn_start,psn_end,ce,ie,hint_e";
    case UbTraceKind::CAQM_SENDER:
        return "time_ps,event,psn,sequence,in_flight,cwnd,ce,ie,hint";
    case UbTraceKind::TP_DEBUG:
        return "time_ps,event,reason,psn_snd_nxt,psn_snd_una,inflight_packets,max_inflight_packets,"
               "inflight_limited,cc_limited,send_window_limited,active_segments,total_segments,ack_"
               "queue_len,cnp_queue_len";
    default:
        throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::ENCODING,
                                                  "csv-header",
                                                  "",
                                                  "Unsupported trace family"));
    }
}

std::string
EncodeTraceCsv(const UbPortTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event == UbPortTraceEvent::TX ? "Port Tx" : "Port Rx",
                   std::to_string(record.portId),
                   std::to_string(record.packetSizeBytes)}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbTaskTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event,
                   std::to_string(record.taskId),
                   record.jettyNum ? std::to_string(*record.jettyNum) : std::string{},
                   record.taSsn ? std::to_string(*record.taSsn) : std::string{}}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbPacketTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event,
                   record.taskId ? std::to_string(*record.taskId) : std::string{},
                   record.transport,
                   record.srcTpn ? std::to_string(*record.srcTpn) : std::string{},
                   record.dstTpn ? std::to_string(*record.dstTpn) : std::string{},
                   record.tpMsn ? std::to_string(*record.tpMsn) : std::string{},
                   record.psn ? std::to_string(*record.psn) : std::string{},
                   record.portId ? std::to_string(*record.portId) : std::string{},
                   record.srcNode ? std::to_string(*record.srcNode) : std::string{},
                   record.dstNode ? std::to_string(*record.dstNode) : std::string{},
                   record.srcEntity ? std::to_string(*record.srcEntity) : std::string{},
                   record.dstEntity ? std::to_string(*record.dstEntity) : std::string{},
                   record.vl ? std::to_string(*record.vl) : std::string{},
                   record.taSsn ? std::to_string(*record.taSsn) : std::string{},
                   record.outPort ? std::to_string(*record.outPort) : std::string{},
                   record.payloadBytes ? std::to_string(*record.payloadBytes) : std::string{},
                   record.taOpcode ? std::to_string(*record.taOpcode) : std::string{},
                   record.packetType ? std::to_string(*record.packetType) : std::string{},
                   record.peerType ? std::to_string(*record.peerType) : std::string{},
                   record.traversalNode ? std::to_string(*record.traversalNode) : std::string{}}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbAllPacketTraceRecord& record)
{
    std::vector<std::string> nodes, recvPorts, sendPorts, recvTimes, sendTimes;
    for (const auto& hop : record.path)
    {
        nodes.push_back(std::to_string(hop.node));
        recvPorts.push_back(hop.recvPort ? std::to_string(*hop.recvPort) : std::string{});
        sendPorts.push_back(hop.sendPort ? std::to_string(*hop.sendPort) : std::string{});
        recvTimes.push_back(hop.recvTimeNs ? std::to_string(*hop.recvTimeNs) : std::string{});
        sendTimes.push_back(hop.sendTimeNs ? std::to_string(*hop.sendTimeNs) : std::string{});
    }
    return CsvRow({std::to_string(record.timePs),
                   std::to_string(record.packetUid),
                   record.psn ? std::to_string(*record.psn) : std::string{},
                   std::to_string(record.src),
                   std::to_string(record.dst),
                   record.srcTpn ? std::to_string(*record.srcTpn) : std::string{},
                   record.dstTpn ? std::to_string(*record.dstTpn) : std::string{},
                   record.type,
                   record.ackInfo.value_or(""),
                   std::to_string(record.sizeBytes),
                   std::to_string(record.taskId),
                   CsvVector(nodes),
                   CsvVector(recvPorts),
                   CsvVector(sendPorts),
                   CsvVector(recvTimes),
                   CsvVector(sendTimes)}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbQueueTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event,
                   record.source,
                   std::to_string(record.portId),
                   record.inPort ? std::to_string(*record.inPort) : std::string{},
                   record.priority ? std::to_string(*record.priority) : std::string{},
                   record.outPortVoqBytes ? std::to_string(*record.outPortVoqBytes) : std::string{},
                   record.egressBytes ? std::to_string(*record.egressBytes) : std::string{},
                   record.totalBytes ? std::to_string(*record.totalBytes) : std::string{},
                   record.ingressOccupancyBytes ? std::to_string(*record.ingressOccupancyBytes)
                                                : std::string{}}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbTpgPhaseTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   std::to_string(record.srcNode),
                   std::to_string(record.dstNode),
                   std::to_string(record.taskId),
                   std::to_string(record.memberCount),
                   std::to_string(record.initialIndex),
                   std::to_string(record.initialPort),
                   record.strategy,
                   CsvVector(record.memberPorts)}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbPfcTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event,
                   record.action,
                   std::to_string(record.priority),
                   std::to_string(record.ingressBytes)}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbPfcDynamicTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event,
                   record.action,
                   std::to_string(record.priority),
                   std::to_string(record.ingressTotalBytes),
                   std::to_string(record.sharedUsedBytes),
                   std::to_string(record.headroomUsedBytes),
                   std::to_string(record.xoffBytes),
                   std::to_string(record.xonBytes)}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbCbfcTraceRecord& record)
{
    return CsvRow(
               {std::to_string(record.timePs),
                record.event,
                record.action,
                record.reason.value_or(""),
                std::to_string(record.vl),
                record.availableCreditBytes ? std::to_string(*record.availableCreditBytes)
                                            : std::string{},
                record.nextPacketBytes ? std::to_string(*record.nextPacketBytes) : std::string{},
                record.deltaCreditBytes ? std::to_string(*record.deltaCreditBytes) : std::string{},
                record.triggerThresholdBytes ? std::to_string(*record.triggerThresholdBytes)
                                             : std::string{},
                record.emitMinPendingBytes ? std::to_string(*record.emitMinPendingBytes)
                                           : std::string{},
                record.creditBytes ? std::to_string(*record.creditBytes) : std::string{},
                record.pendingCreditBytes ? std::to_string(*record.pendingCreditBytes)
                                          : std::string{},
                record.sendCreditBytes ? std::to_string(*record.sendCreditBytes) : std::string{},
                std::to_string(record.creditCellBytes)}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbDcqcnMarkTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event,
                   std::to_string(record.outPort),
                   std::to_string(record.totalQueueBytes),
                   CsvFixedSix(record.markProbability)}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbDcqcnCnpTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event,
                   record.action,
                   std::to_string(record.ecn),
                   std::to_string(static_cast<uint32_t>(record.location))}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbDcqcnSenderTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event,
                   record.reason,
                   CsvFixedSix(record.alpha),
                   std::to_string(record.currentRateBps),
                   std::to_string(record.targetRateBps),
                   std::to_string(record.bytesSinceLastIncrease),
                   std::to_string(record.timeRecoveryEvents),
                   std::to_string(record.byteRecoveryEvents)}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbCaqmAckTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event,
                   std::to_string(record.psnStart),
                   std::to_string(record.psnEnd),
                   std::to_string(record.ce),
                   std::to_string(record.ie),
                   std::to_string(record.hintE)}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbCaqmSenderTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event,
                   std::to_string(record.psn),
                   std::to_string(record.sequence),
                   std::to_string(record.inFlight),
                   std::to_string(record.cwnd),
                   std::to_string(record.ce),
                   std::to_string(static_cast<uint32_t>(record.ie)),
                   std::to_string(record.hint)}) +
           '\n';
}

std::string
EncodeTraceCsv(const UbTpDebugTraceRecord& record)
{
    return CsvRow({std::to_string(record.timePs),
                   record.event,
                   record.reason,
                   std::to_string(record.psnSndNxt),
                   std::to_string(record.psnSndUna),
                   std::to_string(record.inflightPackets),
                   std::to_string(record.maxInflightPackets),
                   std::to_string(static_cast<uint32_t>(record.inflightLimited)),
                   std::to_string(static_cast<uint32_t>(record.ccLimited)),
                   std::to_string(static_cast<uint32_t>(record.sendWindowLimited)),
                   std::to_string(record.activeSegments),
                   std::to_string(record.totalSegments),
                   std::to_string(record.ackQueueLen),
                   std::to_string(record.cnpQueueLen)}) +
           '\n';
}

std::string
EncodeTraceCsv(const ns3::UbLifecycleTraceRecord& record)
{
    return ns3::UbLifecycleTrace::EncodeRecord(record) + '\n';
}

std::string
EncodeTraceCsv(const UbReliableReroutingTraceRecord& observation)
{
    const auto& record = observation.value;
    const auto outputField = [](uint32_t outPort) {
        return outPort == ns3::UB_REROUTING_NO_OUTPUT ? std::string("na") : std::to_string(outPort);
    };

    std::ostringstream row;
    row << observation.timePs << ',' << record.nodeId << ',' << record.portId << ',' << record.event
        << ',' << record.attemptId << ',' << outputField(record.oldOutput) << ','
        << outputField(record.newOutput) << ',' << record.retryPackets << ',' << record.retryBytes
        << ',' << record.pendingPackets << ',' << record.pendingBytes << ','
        << outputField(record.sourceNode) << ',' << outputField(record.sourcePort) << ','
        << outputField(record.destinationNode) << ',' << outputField(record.destinationPort) << ','
        << outputField(record.receiveNext) << ',' << record.copy << ',' << record.owner << ','
        << record.processingPackets << ',' << record.inFlightPackets << ',' << record.inFlightBytes
        << ',' << record.failedEgressPackets << ',' << record.failedEgressBytes << ','
        << record.recoveryVoqPackets << ',' << record.recoveryVoqBytes;
    return row.str() + '\n';
}

std::string
EncodeTraceCsv(const UbRecoveryOccupancyTraceRecord& observation)
{
    const auto& record = observation.value;
    const auto& count = record.occupancy;
    std::ostringstream row;
    row << observation.timePs << ',' << record.nodeId << ',' << record.portId << ',' << record.stage
        << ',' << count.packets << ',' << count.bytes << ',' << count.peakPackets << ','
        << count.peakBytes << ',' << record.state << ',' << record.event << ',' << record.source;
    return row.str() + '\n';
}
} // namespace utils
