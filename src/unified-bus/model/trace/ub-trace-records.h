// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_TRACE_RECORDS_H
#define UB_TRACE_RECORDS_H

#include <cerrno>
#include <cstdint>
#include <exception>
#include <optional>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace ns3
{
struct UbLifecycleTraceRecord;
struct UbReliableReroutingEvent;
struct UbRecoveryOccupancyEvent;
}

namespace utils
{
enum class UbTraceCode
{
    OK,
    STATE,
    HANDLE,
    CONFIG,
    IO,
    ENCODING,
};

struct [[nodiscard]] UbTraceStatus
{
    UbTraceCode code{UbTraceCode::OK};
    std::string operation;
    std::string path;
    std::string message;
    int systemError{0};
    std::optional<uint32_t> rank;

    explicit operator bool() const
    {
        return code == UbTraceCode::OK;
    }

    static UbTraceStatus Error(UbTraceCode code,
                               std::string operation,
                               std::string path,
                               std::string message,
                               int systemError = 0)
    {
        return {code, std::move(operation), std::move(path), std::move(message), systemError, {}};
    }
};

// Internal unwind boundary: public writer/recorder operations return the saved status
// after all local locks have unwound. No low-level trace component terminates a process.
class UbTraceFailure : public std::exception
{
  public:
    explicit UbTraceFailure(UbTraceStatus value)
        : status(std::move(value))
    {
    }

    const char* what() const noexcept override
    {
        return status.message.c_str();
    }

    UbTraceStatus status;
};

inline void
TraceRequire(bool condition,
             UbTraceCode code,
             const char* operation,
             std::string_view path,
             std::string_view message)
{
    if (!condition)
    {
        throw UbTraceFailure(
            UbTraceStatus::Error(code, operation, std::string(path), std::string(message), errno));
    }
}

template <typename T>
struct [[nodiscard]] UbTraceResult
{
    UbTraceStatus status;
    T value{};
};

enum class UbTraceFormat
{
    CSV,
    PROTOBUF,
};

enum class UbTraceKind : uint32_t
{
    TASK = 1,
    PACKET = 2,
    PORT = 3,
    ALL_PACKET = 4,
    QUEUE = 5,
    TPG_PHASE = 6,
    PFC = 7,
    PFC_DYNAMIC = 8,
    CBFC = 9,
    DCQCN_MARK = 10,
    DCQCN_CNP = 11,
    DCQCN_SENDER = 12,
    CAQM_ACK = 13,
    CAQM_SENDER = 14,
    TP_DEBUG = 15,
    LIFECYCLE = 16,
    RELIABLE_REROUTING = 17,
    RELIABLE_REROUTING_OCCUPANCY = 18,
};

// Adapt the existing lifecycle record without coupling its ledger to this recorder.
template <typename Record>
inline constexpr UbTraceKind TraceKindFor = Record::KIND;
template <>
inline constexpr UbTraceKind TraceKindFor<ns3::UbLifecycleTraceRecord> = UbTraceKind::LIFECYCLE;

struct UbTraceOwner
{
    std::optional<uint32_t> node;
    std::optional<uint32_t> port;
    std::optional<uint32_t> tpn;
    std::optional<std::string> packetType;
};

enum class UbPortTraceEvent : uint32_t
{
    TX = 1,
    RX = 2,
};

struct UbPortTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::PORT;
    int64_t timePs{0};
    UbPortTraceEvent event{UbPortTraceEvent::TX};
    uint32_t portId{0};
    uint32_t packetSizeBytes{0};
};

struct UbTaskTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::TASK;
    int64_t timePs{};
    std::string event{};
    uint32_t taskId{};
    std::optional<uint32_t> jettyNum{};
    std::optional<uint32_t> taSsn{};
};

struct UbPacketTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::PACKET;
    int64_t timePs{};
    std::string event{};
    std::optional<uint32_t> taskId{};
    std::string transport{};
    std::optional<uint32_t> srcTpn{};
    std::optional<uint32_t> dstTpn{};
    std::optional<uint32_t> tpMsn{};
    std::optional<uint32_t> psn{};
    std::optional<uint32_t> portId{};
    std::optional<uint32_t> srcNode{};
    std::optional<uint32_t> dstNode{};
    std::optional<uint32_t> srcEntity{};
    std::optional<uint32_t> dstEntity{};
    std::optional<uint32_t> vl{};
    std::optional<uint32_t> taSsn{};
    std::optional<uint32_t> outPort{};
    std::optional<uint32_t> payloadBytes{};
    std::optional<uint32_t> taOpcode{};
    std::optional<uint32_t> packetType{};
    std::optional<uint32_t> peerType{};
    std::optional<uint32_t> traversalNode{};
};

struct UbTracePathHop
{
    uint32_t node{};
    std::optional<uint32_t> recvPort{};
    std::optional<uint32_t> sendPort{};
    std::optional<int64_t> recvTimeNs{};
    std::optional<int64_t> sendTimeNs{};
};

struct UbAllPacketTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::ALL_PACKET;
    int64_t timePs{};
    uint64_t packetUid{};
    std::optional<uint32_t> psn{};
    uint32_t src{};
    uint32_t dst{};
    std::optional<uint32_t> srcTpn{};
    std::optional<uint32_t> dstTpn{};
    std::string type{};
    std::optional<std::string> ackInfo{};
    uint32_t sizeBytes{};
    uint32_t taskId{};
    std::vector<UbTracePathHop> path{};
};

struct UbQueueTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::QUEUE;
    int64_t timePs{};
    std::string event{};
    std::string source{};
    uint32_t portId{};
    std::optional<uint32_t> inPort{};
    std::optional<uint32_t> priority{};
    std::optional<uint64_t> outPortVoqBytes{};
    std::optional<uint64_t> egressBytes{};
    std::optional<uint64_t> totalBytes{};
    std::optional<uint64_t> ingressOccupancyBytes{};
};

struct UbTpgPhaseTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::TPG_PHASE;
    int64_t timePs{};
    uint32_t srcNode{};
    uint32_t dstNode{};
    uint32_t taskId{};
    uint32_t memberCount{};
    uint32_t initialIndex{};
    uint16_t initialPort{};
    std::string strategy{};
    std::vector<uint16_t> memberPorts{};
};

struct UbPfcTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::PFC;
    int64_t timePs{};
    std::string event{};
    std::string action{};
    uint32_t priority{};
    uint64_t ingressBytes{};
};

struct UbPfcDynamicTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::PFC_DYNAMIC;
    int64_t timePs{};
    std::string event{};
    std::string action{};
    uint32_t priority{};
    uint64_t ingressTotalBytes{};
    uint64_t sharedUsedBytes{};
    uint64_t headroomUsedBytes{};
    uint64_t xoffBytes{};
    uint64_t xonBytes{};
};

struct UbCbfcTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::CBFC;
    int64_t timePs{};
    std::string event{};
    std::string action{};
    std::optional<std::string> reason{};
    uint64_t vl{};
    std::optional<int64_t> availableCreditBytes{};
    std::optional<uint32_t> nextPacketBytes{};
    std::optional<int64_t> deltaCreditBytes{};
    std::optional<int64_t> triggerThresholdBytes{};
    std::optional<int64_t> emitMinPendingBytes{};
    std::optional<int64_t> creditBytes{};
    std::optional<int64_t> pendingCreditBytes{};
    std::optional<int64_t> sendCreditBytes{};
    uint32_t creditCellBytes{};
};

struct UbDcqcnMarkTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::DCQCN_MARK;
    int64_t timePs{};
    std::string event{};
    uint32_t outPort{};
    uint64_t totalQueueBytes{};
    double markProbability{};
};

struct UbDcqcnCnpTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::DCQCN_CNP;
    int64_t timePs{};
    std::string event{};
    std::string action{};
    uint32_t ecn{};
    bool location{};
};

struct UbDcqcnSenderTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::DCQCN_SENDER;
    int64_t timePs{};
    std::string event{};
    std::string reason{};
    double alpha{};
    uint64_t currentRateBps{};
    uint64_t targetRateBps{};
    uint64_t bytesSinceLastIncrease{};
    uint32_t timeRecoveryEvents{};
    uint32_t byteRecoveryEvents{};
};

struct UbCaqmAckTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::CAQM_ACK;
    int64_t timePs{};
    std::string event{};
    uint32_t psnStart{};
    uint32_t psnEnd{};
    uint32_t ce{};
    uint32_t ie{};
    uint32_t hintE{};
};

struct UbCaqmSenderTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::CAQM_SENDER;
    int64_t timePs{};
    std::string event{};
    uint32_t psn{};
    uint32_t sequence{};
    uint32_t inFlight{};
    uint32_t cwnd{};
    uint32_t ce{};
    bool ie{};
    uint32_t hint{};
};

struct UbTpDebugTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::TP_DEBUG;
    int64_t timePs{};
    std::string event{};
    std::string reason{};
    uint64_t psnSndNxt{};
    uint64_t psnSndUna{};
    uint64_t inflightPackets{};
    uint64_t maxInflightPackets{};
    bool inflightLimited{};
    bool ccLimited{};
    bool sendWindowLimited{};
    uint32_t activeSegments{};
    uint32_t totalSegments{};
    uint32_t ackQueueLen{};
    uint32_t cnpQueueLen{};
};

// Record consumes these borrowed observations synchronously, before the callback returns.
struct UbReliableReroutingTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::RELIABLE_REROUTING;
    int64_t timePs;
    const ns3::UbReliableReroutingEvent& value;
};

struct UbRecoveryOccupancyTraceRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::RELIABLE_REROUTING_OCCUPANCY;
    int64_t timePs;
    const ns3::UbRecoveryOccupancyEvent& value;
};
} // namespace utils

#endif
