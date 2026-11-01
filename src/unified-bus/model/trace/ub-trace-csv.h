// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_TRACE_CSV_H
#define UB_TRACE_CSV_H
#include "ub-trace-records.h"

#include <initializer_list>
#include <string>
#include <string_view>

namespace utils
{
std::string CsvEscape(std::string_view value);
std::string CsvRow(std::initializer_list<std::string> fields);
std::string_view TraceCsvHeader(UbTraceKind kind);
std::string EncodeTraceCsv(const UbPortTraceRecord& record);
std::string EncodeTraceCsv(const UbTaskTraceRecord& record);
std::string EncodeTraceCsv(const UbPacketTraceRecord& record);
std::string EncodeTraceCsv(const UbAllPacketTraceRecord& record);
std::string EncodeTraceCsv(const UbQueueTraceRecord& record);
std::string EncodeTraceCsv(const UbTpgPhaseTraceRecord& record);
std::string EncodeTraceCsv(const UbPfcTraceRecord& record);
std::string EncodeTraceCsv(const UbPfcDynamicTraceRecord& record);
std::string EncodeTraceCsv(const UbCbfcTraceRecord& record);
std::string EncodeTraceCsv(const UbDcqcnMarkTraceRecord& record);
std::string EncodeTraceCsv(const UbDcqcnCnpTraceRecord& record);
std::string EncodeTraceCsv(const UbDcqcnSenderTraceRecord& record);
std::string EncodeTraceCsv(const UbCaqmAckTraceRecord& record);
std::string EncodeTraceCsv(const UbCaqmSenderTraceRecord& record);
std::string EncodeTraceCsv(const UbTpDebugTraceRecord& record);
std::string EncodeTraceCsv(const ns3::UbLifecycleTraceRecord& record);
std::string EncodeTraceCsv(const UbReliableReroutingTraceRecord& record);
std::string EncodeTraceCsv(const UbRecoveryOccupancyTraceRecord& record);
} // namespace utils
#endif
