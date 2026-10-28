// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_QUEUE_PAIR_H
#define ROCE_QUEUE_PAIR_H

#include "ns3/event-id.h"
#include "ns3/ipv4-address.h"
#include "ns3/object.h"
#include "ns3/packet.h"

#include <algorithm>
#include <cstdint>
#include <deque>
#include <optional>

namespace ns3
{
class RoceTransportService;

enum class RoceOperation : uint8_t
{
    WRITE,
    SEND,
    READ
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
        return m_requests.empty() && !m_executionPending && !m_incoming.active &&
               m_incomingQueue.empty() && m_responseReplayRecords.empty() &&
               std::none_of(m_readReplay.begin(), m_readReplay.end(), [](const auto& record) {
                   return !record.data || record.nextSegment < record.segmentCount;
               });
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
        uint32_t bytes{0};
        uint32_t firstPsn{0};
        uint32_t lastPsn{0};
        uint32_t segmentCount{0};
        uint32_t nextSegment{0};
        uint32_t retries{0};
        bool replayInProgress{false};
        Ptr<Packet> payload;
        Ptr<Packet> readData;
        uint32_t readNextSegment{0};
        bool readRequestSent{false};
        std::optional<uint32_t> readAckMsn;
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
    };

    /** Bounded original Read result, retained until the next negotiated FIFO turn. */
    struct ReadReplayRecord
    {
        uint32_t firstPsn{0};
        uint32_t segmentCount{0};
        uint64_t address{0};
        uint32_t rkey{0};
        uint32_t bytes{0};
        uint32_t nextSegment{0};
        uint32_t msn{0};
        Ptr<Packet> data;
    };

    std::deque<ReadReplayRecord> m_readReplay;
    std::deque<DataRequest> m_requests;
    IncomingData m_incoming;
    std::deque<IncomingData> m_incomingQueue;
    IncomingData m_execution;
    std::deque<ResponseReplayRecord> m_responseReplayRecords;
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
