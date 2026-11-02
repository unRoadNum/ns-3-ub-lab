// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_TRACE_SCALAR_FIELDS_H
#define UB_TRACE_SCALAR_FIELDS_H

#include "ub-trace-records.h"

#include "ns3/ub-lifecycle-trace.h"
#include "ns3/ub-reliable-rerouting.h"

#include <type_traits>
#ifdef UB_HAVE_PROTOBUF_TRACE
#include "ub-trace.pb.h"
#endif

namespace utils::trace_detail
{
// Only selected-raw reconstruction and collection tests need owned observations.
// Production append still borrows the unchanged native callback record.
template <typename Event, UbTraceKind Kind>
struct OwnedScalarObservation
{
    static constexpr UbTraceKind KIND = Kind;
    int64_t timePs{};
    Event value{};
};

using OwnedReroutingRecord =
    OwnedScalarObservation<ns3::UbReliableReroutingEvent, UbTraceKind::RELIABLE_REROUTING>;
using OwnedOccupancyRecord = OwnedScalarObservation<ns3::UbRecoveryOccupancyEvent,
                                                    UbTraceKind::RELIABLE_REROUTING_OCCUPANCY>;

template <typename Record>
auto&
ScalarTime(Record& row)
{
    if constexpr (std::is_same_v<std::remove_cv_t<Record>, ns3::UbLifecycleTraceRecord>)
    {
        return row.timeNs;
    }
    else
    {
        return row.timePs;
    }
}

template <typename Record>
const Record&
OriginalScalarRecord(const Record& row)
{
    return row;
}

template <typename Event, UbTraceKind Kind>
auto
OriginalScalarRecord(const OwnedScalarObservation<Event, Kind>& row)
{
    if constexpr (Kind == UbTraceKind::RELIABLE_REROUTING)
    {
        return UbReliableReroutingTraceRecord{row.timePs, row.value};
    }
    else
    {
        return UbRecoveryOccupancyTraceRecord{row.timePs, row.value};
    }
}

inline unsigned
ScalarLabelGroup(UbTraceKind kind, unsigned field)
{
    if (kind == UbTraceKind::RELIABLE_REROUTING)
    {
        return field == 4 ? 0 : 1; // event, owner
    }
    if (kind == UbTraceKind::RELIABLE_REROUTING_OCCUPANCY)
    {
        switch (field)
        {
        case 4:
            return 0; // stage
        case 9:
            return 1; // state
        case 10:
            return 2; // event
        case 11:
            return 3; // source
        default:
            throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                                      "batch",
                                                      "",
                                                      "Unmapped occupancy label field"));
        }
    }
    return field - 2;
}

template <typename Field, typename Function>
void
VisitReroutingOptional(Field& field, unsigned number, Function function)
{
    std::optional<uint32_t> value;
    if (field != ns3::UB_REROUTING_NO_OUTPUT)
    {
        value = field;
    }
    function(number, value);
    if constexpr (!std::is_const_v<Field>)
    {
        field = value.value_or(ns3::UB_REROUTING_NO_OUTPUT);
    }
}

#ifdef UB_HAVE_PROTOBUF_TRACE
#define UB_SCALAR_FIELD(proto, member, token, number)                                              \
    static_assert(openusim::trace::proto::k##token##FieldNumber == number);                        \
    function(number, row.member)
#define UB_SENTINEL_FIELD(proto, member, token, number)                                            \
    static_assert(openusim::trace::proto::k##token##FieldNumber == number);                        \
    VisitReroutingOptional(row.member, number, function)
#else
#define UB_SCALAR_FIELD(proto, member, token, number) function(number, row.member)
#define UB_SENTINEL_FIELD(proto, member, token, number)                                            \
    VisitReroutingOptional(row.member, number, function)
#endif

// Mapped from the existing typed EncodeTraceProtobuf setters. The same bindings
// drive size estimates, column append and selected-raw reconstruction.
template <typename Record, typename Function>
void
VisitScalarFields(Record& row, Function function)
{
    using R = std::remove_cv_t<Record>;
    if constexpr (std::is_same_v<R, UbPfcTraceRecord>)
    {
        UB_SCALAR_FIELD(PfcRecord, event, Event, 2);
        UB_SCALAR_FIELD(PfcRecord, action, Action, 3);
        UB_SCALAR_FIELD(PfcRecord, priority, Priority, 4);
        UB_SCALAR_FIELD(PfcRecord, ingressBytes, IngressBytes, 5);
    }
    else if constexpr (std::is_same_v<R, UbPfcDynamicTraceRecord>)
    {
        UB_SCALAR_FIELD(PfcDynamicRecord, event, Event, 2);
        UB_SCALAR_FIELD(PfcDynamicRecord, action, Action, 3);
        UB_SCALAR_FIELD(PfcDynamicRecord, priority, Priority, 4);
        UB_SCALAR_FIELD(PfcDynamicRecord, ingressTotalBytes, IngressTotalBytes, 5);
        UB_SCALAR_FIELD(PfcDynamicRecord, sharedUsedBytes, SharedUsedBytes, 6);
        UB_SCALAR_FIELD(PfcDynamicRecord, headroomUsedBytes, HeadroomUsedBytes, 7);
        UB_SCALAR_FIELD(PfcDynamicRecord, xoffBytes, XoffBytes, 8);
        UB_SCALAR_FIELD(PfcDynamicRecord, xonBytes, XonBytes, 9);
    }
    else if constexpr (std::is_same_v<R, UbCbfcTraceRecord>)
    {
        UB_SCALAR_FIELD(CbfcRecord, event, Event, 2);
        UB_SCALAR_FIELD(CbfcRecord, action, Action, 3);
        UB_SCALAR_FIELD(CbfcRecord, reason, Reason, 4);
        UB_SCALAR_FIELD(CbfcRecord, vl, Vl, 5);
        UB_SCALAR_FIELD(CbfcRecord, availableCreditBytes, AvailableCreditBytes, 6);
        UB_SCALAR_FIELD(CbfcRecord, nextPacketBytes, NextPacketBytes, 7);
        UB_SCALAR_FIELD(CbfcRecord, deltaCreditBytes, DeltaCreditBytes, 8);
        UB_SCALAR_FIELD(CbfcRecord, triggerThresholdBytes, TriggerThresholdBytes, 9);
        UB_SCALAR_FIELD(CbfcRecord, emitMinPendingBytes, EmitMinPendingBytes, 10);
        UB_SCALAR_FIELD(CbfcRecord, creditBytes, CreditBytes, 11);
        UB_SCALAR_FIELD(CbfcRecord, pendingCreditBytes, PendingCreditBytes, 12);
        UB_SCALAR_FIELD(CbfcRecord, sendCreditBytes, SendCreditBytes, 13);
        UB_SCALAR_FIELD(CbfcRecord, creditCellBytes, CreditCellBytes, 14);
    }
    else if constexpr (std::is_same_v<R, UbDcqcnMarkTraceRecord>)
    {
        UB_SCALAR_FIELD(DcqcnMarkRecord, event, Event, 2);
        UB_SCALAR_FIELD(DcqcnMarkRecord, outPort, OutPort, 3);
        UB_SCALAR_FIELD(DcqcnMarkRecord, totalQueueBytes, TotalQueueBytes, 4);
        UB_SCALAR_FIELD(DcqcnMarkRecord, markProbability, MarkProbability, 5);
    }
    else if constexpr (std::is_same_v<R, UbDcqcnCnpTraceRecord>)
    {
        UB_SCALAR_FIELD(DcqcnCnpRecord, event, Event, 2);
        UB_SCALAR_FIELD(DcqcnCnpRecord, action, Action, 3);
        UB_SCALAR_FIELD(DcqcnCnpRecord, ecn, Ecn, 4);
        UB_SCALAR_FIELD(DcqcnCnpRecord, location, Location, 5);
    }
    else if constexpr (std::is_same_v<R, UbDcqcnSenderTraceRecord>)
    {
        UB_SCALAR_FIELD(DcqcnSenderRecord, event, Event, 2);
        UB_SCALAR_FIELD(DcqcnSenderRecord, reason, Reason, 3);
        UB_SCALAR_FIELD(DcqcnSenderRecord, alpha, Alpha, 4);
        UB_SCALAR_FIELD(DcqcnSenderRecord, currentRateBps, CurrentRateBps, 5);
        UB_SCALAR_FIELD(DcqcnSenderRecord, targetRateBps, TargetRateBps, 6);
        UB_SCALAR_FIELD(DcqcnSenderRecord, bytesSinceLastIncrease, BytesSinceLastIncrease, 7);
        UB_SCALAR_FIELD(DcqcnSenderRecord, timeRecoveryEvents, TimeRecoveryEvents, 8);
        UB_SCALAR_FIELD(DcqcnSenderRecord, byteRecoveryEvents, ByteRecoveryEvents, 9);
    }
    else if constexpr (std::is_same_v<R, UbCaqmAckTraceRecord>)
    {
        UB_SCALAR_FIELD(CaqmAckRecord, event, Event, 2);
        UB_SCALAR_FIELD(CaqmAckRecord, psnStart, PsnStart, 3);
        UB_SCALAR_FIELD(CaqmAckRecord, psnEnd, PsnEnd, 4);
        UB_SCALAR_FIELD(CaqmAckRecord, ce, Ce, 5);
        UB_SCALAR_FIELD(CaqmAckRecord, ie, Ie, 6);
        UB_SCALAR_FIELD(CaqmAckRecord, hintE, HintE, 7);
    }
    else if constexpr (std::is_same_v<R, UbCaqmSenderTraceRecord>)
    {
        UB_SCALAR_FIELD(CaqmSenderRecord, event, Event, 2);
        UB_SCALAR_FIELD(CaqmSenderRecord, psn, Psn, 3);
        UB_SCALAR_FIELD(CaqmSenderRecord, sequence, Sequence, 4);
        UB_SCALAR_FIELD(CaqmSenderRecord, inFlight, InFlight, 5);
        UB_SCALAR_FIELD(CaqmSenderRecord, cwnd, Cwnd, 6);
        UB_SCALAR_FIELD(CaqmSenderRecord, ce, Ce, 7);
        UB_SCALAR_FIELD(CaqmSenderRecord, ie, Ie, 8);
        UB_SCALAR_FIELD(CaqmSenderRecord, hint, Hint, 9);
    }
    else if constexpr (std::is_same_v<R, UbTpDebugTraceRecord>)
    {
        UB_SCALAR_FIELD(TpDebugRecord, event, Event, 2);
        UB_SCALAR_FIELD(TpDebugRecord, reason, Reason, 3);
        UB_SCALAR_FIELD(TpDebugRecord, psnSndNxt, PsnSndNxt, 4);
        UB_SCALAR_FIELD(TpDebugRecord, psnSndUna, PsnSndUna, 5);
        UB_SCALAR_FIELD(TpDebugRecord, inflightPackets, InflightPackets, 6);
        UB_SCALAR_FIELD(TpDebugRecord, maxInflightPackets, MaxInflightPackets, 7);
        UB_SCALAR_FIELD(TpDebugRecord, inflightLimited, InflightLimited, 8);
        UB_SCALAR_FIELD(TpDebugRecord, ccLimited, CcLimited, 9);
        UB_SCALAR_FIELD(TpDebugRecord, sendWindowLimited, SendWindowLimited, 10);
        UB_SCALAR_FIELD(TpDebugRecord, activeSegments, ActiveSegments, 11);
        UB_SCALAR_FIELD(TpDebugRecord, totalSegments, TotalSegments, 12);
        UB_SCALAR_FIELD(TpDebugRecord, ackQueueLen, AckQueueLen, 13);
        UB_SCALAR_FIELD(TpDebugRecord, cnpQueueLen, CnpQueueLen, 14);
    }
    else if constexpr (std::is_same_v<R, ns3::UbLifecycleTraceRecord>)
    {
        UB_SCALAR_FIELD(LifecycleRecord, ownerNode, OwnerNode, 2);
        UB_SCALAR_FIELD(LifecycleRecord, ownerSequence, OwnerSequence, 3);
        UB_SCALAR_FIELD(LifecycleRecord, recordType, RecordType, 4);
        UB_SCALAR_FIELD(LifecycleRecord, resourceKind, ResourceKind, 5);
        UB_SCALAR_FIELD(LifecycleRecord, localId, LocalId, 6);
        UB_SCALAR_FIELD(LifecycleRecord, generation, Generation, 7);
        UB_SCALAR_FIELD(LifecycleRecord, subjectKind, SubjectKind, 8);
        UB_SCALAR_FIELD(LifecycleRecord, subjectId, SubjectId, 9);
        UB_SCALAR_FIELD(LifecycleRecord, event, Event, 10);
        UB_SCALAR_FIELD(LifecycleRecord, before, Before, 11);
        UB_SCALAR_FIELD(LifecycleRecord, delta, Delta, 12);
        UB_SCALAR_FIELD(LifecycleRecord, after, After, 13);
        UB_SCALAR_FIELD(LifecycleRecord, outcome, Outcome, 14);
        UB_SCALAR_FIELD(LifecycleRecord, reason, Reason, 15);
        UB_SCALAR_FIELD(LifecycleRecord, site, SiteId, 16);
    }
    else if constexpr (TraceKindFor<R> == UbTraceKind::RELIABLE_REROUTING)
    {
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.nodeId, NodeId, 2);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.portId, PortId, 3);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.event, Event, 4);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.attemptId, AttemptId, 5);
        UB_SENTINEL_FIELD(ReliableReroutingRecord, value.oldOutput, OldOutput, 6);
        UB_SENTINEL_FIELD(ReliableReroutingRecord, value.newOutput, NewOutput, 7);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.retryPackets, RetryPackets, 8);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.retryBytes, RetryBytes, 9);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.pendingPackets, PendingPackets, 10);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.pendingBytes, PendingBytes, 11);
        UB_SENTINEL_FIELD(ReliableReroutingRecord, value.sourceNode, SourceNode, 12);
        UB_SENTINEL_FIELD(ReliableReroutingRecord, value.sourcePort, SourcePort, 13);
        UB_SENTINEL_FIELD(ReliableReroutingRecord, value.destinationNode, DestinationNode, 14);
        UB_SENTINEL_FIELD(ReliableReroutingRecord, value.destinationPort, DestinationPort, 15);
        UB_SENTINEL_FIELD(ReliableReroutingRecord, value.receiveNext, ReceiveNext, 16);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.copy, Copy, 17);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.owner, Owner, 18);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.processingPackets, ProcessingPackets, 19);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.inFlightPackets, InFlightPackets, 20);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.inFlightBytes, InFlightBytes, 21);
        UB_SCALAR_FIELD(ReliableReroutingRecord,
                        value.failedEgressPackets,
                        FailedEgressPackets,
                        22);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.failedEgressBytes, FailedEgressBytes, 23);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.recoveryVoqPackets, RecoveryVoqPackets, 24);
        UB_SCALAR_FIELD(ReliableReroutingRecord, value.recoveryVoqBytes, RecoveryVoqBytes, 25);
    }
    else if constexpr (TraceKindFor<R> == UbTraceKind::RELIABLE_REROUTING_OCCUPANCY)
    {
        UB_SCALAR_FIELD(ReliableReroutingOccupancyRecord, value.nodeId, NodeId, 2);
        UB_SCALAR_FIELD(ReliableReroutingOccupancyRecord, value.portId, FailedPort, 3);
        UB_SCALAR_FIELD(ReliableReroutingOccupancyRecord, value.stage, Stage, 4);
        UB_SCALAR_FIELD(ReliableReroutingOccupancyRecord, value.occupancy.packets, Packets, 5);
        UB_SCALAR_FIELD(ReliableReroutingOccupancyRecord, value.occupancy.bytes, Bytes, 6);
        UB_SCALAR_FIELD(ReliableReroutingOccupancyRecord,
                        value.occupancy.peakPackets,
                        PeakPackets,
                        7);
        UB_SCALAR_FIELD(ReliableReroutingOccupancyRecord, value.occupancy.peakBytes, PeakBytes, 8);
        UB_SCALAR_FIELD(ReliableReroutingOccupancyRecord, value.state, State, 9);
        UB_SCALAR_FIELD(ReliableReroutingOccupancyRecord, value.event, Event, 10);
        UB_SCALAR_FIELD(ReliableReroutingOccupancyRecord, value.source, Source, 11);
    }
}

#undef UB_SCALAR_FIELD
#undef UB_SENTINEL_FIELD

template <typename Record>
inline constexpr bool IsScalarRecord =
    TraceKindFor<Record> >= UbTraceKind::PFC &&
    TraceKindFor<Record> <= UbTraceKind::RELIABLE_REROUTING_OCCUPANCY;

template <typename Function>
auto
WithScalarKind(UbTraceKind kind, Function function)
{
    switch (kind)
    {
    case UbTraceKind::PFC:
        return function(std::type_identity<UbPfcTraceRecord>{});
    case UbTraceKind::PFC_DYNAMIC:
        return function(std::type_identity<UbPfcDynamicTraceRecord>{});
    case UbTraceKind::CBFC:
        return function(std::type_identity<UbCbfcTraceRecord>{});
    case UbTraceKind::DCQCN_MARK:
        return function(std::type_identity<UbDcqcnMarkTraceRecord>{});
    case UbTraceKind::DCQCN_CNP:
        return function(std::type_identity<UbDcqcnCnpTraceRecord>{});
    case UbTraceKind::DCQCN_SENDER:
        return function(std::type_identity<UbDcqcnSenderTraceRecord>{});
    case UbTraceKind::CAQM_ACK:
        return function(std::type_identity<UbCaqmAckTraceRecord>{});
    case UbTraceKind::CAQM_SENDER:
        return function(std::type_identity<UbCaqmSenderTraceRecord>{});
    case UbTraceKind::TP_DEBUG:
        return function(std::type_identity<UbTpDebugTraceRecord>{});
    case UbTraceKind::LIFECYCLE:
        return function(std::type_identity<ns3::UbLifecycleTraceRecord>{});
    case UbTraceKind::RELIABLE_REROUTING:
        return function(std::type_identity<OwnedReroutingRecord>{});
    case UbTraceKind::RELIABLE_REROUTING_OCCUPANCY:
        return function(std::type_identity<OwnedOccupancyRecord>{});
    default:
        throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                                  "batch",
                                                  "",
                                                  "Unsupported development scalar family"));
    }
}
} // namespace utils::trace_detail
#endif
