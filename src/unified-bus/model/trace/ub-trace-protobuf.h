// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_TRACE_PROTOBUF_H
#define UB_TRACE_PROTOBUF_H
#include "ub-trace-records.h"

#include <string>
#include <string_view>

namespace utils
{
bool TraceProtobufAvailable();
std::string_view TraceSchemaBytes();
std::string_view TraceSchemaHashHex();
std::string EncodeTraceProtobufHeader(UbTraceKind kind,
                                      const std::string& relativePath,
                                      uint32_t rank,
                                      const UbTraceOwner& owner);
std::string EncodeTraceProtobuf(const UbPortTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobufFooter(uint64_t count, uint64_t payloadBytes);
std::string EncodeTraceProtobuf(const UbTaskTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbPacketTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbAllPacketTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbQueueTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbTpgPhaseTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbPfcTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbPfcDynamicTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbCbfcTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbDcqcnMarkTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbDcqcnCnpTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbDcqcnSenderTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbCaqmAckTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbCaqmSenderTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbTpDebugTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const ns3::UbLifecycleTraceRecord& record, uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbReliableReroutingTraceRecord& record,
                                uint64_t& payloadBytes);
std::string EncodeTraceProtobuf(const UbRecoveryOccupancyTraceRecord& record,
                                uint64_t& payloadBytes);
} // namespace utils
#endif
