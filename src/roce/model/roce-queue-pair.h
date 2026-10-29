// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_QUEUE_PAIR_H
#define ROCE_QUEUE_PAIR_H

#include "ns3/dcqcn-rate.h"
#include "ns3/event-id.h"
#include "ns3/ipv4-address.h"
#include "ns3/object.h"
#include "ns3/packet.h"

#include <algorithm>
#include <cstdint>
#include <deque>
#include <optional>
#include <utility>

namespace ns3
{
class RoceTransportService;

enum class RoceOperation : uint8_t
{
    WRITE,
    SEND,
    READ,
    COMPARE_SWAP,
    FETCH_ADD
};

/** Local preconfigured RC connection state, operation progress and response replay records. */
class RoceQueuePair : public Object
{
  public:
    static TypeId GetTypeId();

    uint32_t GetQpn() const
    {
        return m_localQpn;
    }

    uint32_t GetPeerQpn() const
    {
        return m_peerQpn;
    }

    bool IsIdle() const
    {
        return !m_cnpPending && !m_protocolNak && !m_duplicateAckPending && m_requests.empty() &&
               !m_executionPending && !m_incoming.active && m_incomingQueue.empty() &&
               m_responseReplayRecords.empty() &&
               std::none_of(m_resultReplay.begin(), m_resultReplay.end(), [](const auto& record) {
                   return !record.data || record.nextSegment < record.endSegment;
               });
    }

    DataRate GetSendRate() const
    {
        return m_rate.currentRate;
    }

    Time GetNextEligibleTime() const
    {
        return m_rate.nextAvailableSendTime;
    }

    bool IsClosed() const
    {
        return m_closed;
    }

    /** Return whether the QP has entered its terminal error state. */
    bool IsError() const
    {
        return m_error;
    }

  protected:
    void DoDispose() override;

  private:
    friend class RoceTransportService;

    struct DataRequest
    {
        RoceOperation operation{RoceOperation::WRITE};
        uint64_t workRequestId{0};
        uint32_t ssn{0};
        uint64_t address{0};
        uint32_t rkey{0};
        uint64_t swapAdd{0};
        uint64_t compare{0};
        uint32_t bytes{0};
        uint32_t firstPsn{0};
        uint32_t lastPsn{0};
        uint32_t segmentCount{0};
        uint32_t nextSegment{0};
        uint32_t retries{0};
        bool replayInProgress{false};
        Ptr<Packet> payload;
        Ptr<Packet> resultData;
        uint32_t resultNextSegment{0};
        bool resultRequestSent{false};
        std::optional<uint32_t> resultAckMsn;
        EventId retryEvent;
    };

    struct IncomingData
    {
        RoceOperation operation{RoceOperation::WRITE};
        bool active{false};
        uint32_t firstPsn{0};
        uint32_t lastPsn{0};
        uint32_t nextPsn{0};
        uint32_t totalBytes{0};
        uint64_t address{0};
        uint32_t rkey{0};
        Ptr<Packet> data;
        uint64_t swapAdd{0};
        uint64_t compare{0};
        uint8_t dscp{0};
        Ptr<Packet> receiveBuffer;
        uint32_t receiveCapacity{0};
    };

    /** Retained terminal ACK/NAK response for RC duplicate replay. */
    struct ResponseReplayRecord
    {
        uint32_t psn{0};
        uint32_t msn{0};
        uint8_t syndrome{0};
        bool success{false};
        RoceOperation operation{RoceOperation::WRITE};
        bool pending{false};
        EventId replayExpiryEvent;
        uint8_t dscp{0};
    };

    /** Bounded Read/Atomic result, retained until the next negotiated FIFO turn. */
    struct ResultReplayRecord
    {
        RoceOperation operation{RoceOperation::READ};
        uint32_t firstPsn{0};
        uint32_t segmentCount{0};
        uint64_t address{0};
        uint32_t rkey{0};
        uint32_t bytes{0};
        uint32_t nextSegment{0};
        uint32_t endSegment{0}; // Exclusive end of the active original/subset response.
        std::deque<std::pair<uint32_t, uint32_t>> pendingReadReplays;
        Ptr<Packet> data;
    };

    std::deque<ResultReplayRecord> m_resultReplay;

    struct ProtocolNak
    {
        uint32_t psn;
        uint8_t syndrome;
        uint8_t dscp;
    };

    std::optional<ProtocolNak> m_protocolNak;
    bool m_sequenceNakSuppressed{false};
    bool m_duplicateAckPending{false};
    std::optional<uint32_t> m_lastCompletedPsn;
    std::deque<DataRequest> m_requests;
    IncomingData m_incoming;
    std::deque<IncomingData> m_incomingQueue;
    IncomingData m_execution;
    std::deque<ResponseReplayRecord> m_responseReplayRecords;
    DcqcnRateState m_rate;
    EventId m_pacingEvent, m_rateIncreaseEvent, m_alphaEvent, m_cnpEvent;
    bool m_rateRecoveryStarted{false};
    bool m_pacingBlocked{false};
    bool m_cnpPending{false}, m_hasSentCnp{false};
    Time m_lastCnpSent{0};
    uint16_t m_cnpPkey{0xffff};
    uint16_t m_pkey{0xffff};
    uint8_t m_dscp{0}, m_receivedDscp{0}, m_cnpDataDscp{0};
    int32_t m_ackDscp{-1}, m_cnpDscp{-1};
    bool m_closed{false};
    bool m_error{false};
    uint32_t m_localQpn{0};
    uint32_t m_peerQpn{0};
    Ipv4Address m_peerAddress;
    // Requester Next PSN allocation cursor; it advances when a data operation is posted.
    uint32_t m_nextPsn{0};
    uint32_t m_nextPsnToTransmit{0};
    // Responder Expected PSN (ePSN), the next packet accepted in sequence.
    uint32_t m_expectedPsn{0};
    // Responder MSN: the most recently completed data message.
    uint32_t m_msn{0};
    uint32_t m_lastObservedMsn{0};
    uint32_t m_nextSsn{1};
    uint16_t m_udpSourcePort{0};
    bool m_executionPending{false};
    EventId m_executionEvent;
};
} // namespace ns3
#endif // ROCE_QUEUE_PAIR_H
