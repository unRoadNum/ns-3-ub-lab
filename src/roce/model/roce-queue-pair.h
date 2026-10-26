// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_QUEUE_PAIR_H
#define ROCE_QUEUE_PAIR_H

#include "ns3/event-id.h"
#include "ns3/ipv4-address.h"
#include "ns3/object.h"
#include "ns3/packet.h"

#include <cstdint>
#include <deque>

namespace ns3
{
class RoceTransportService;

/** Local preconfigured RC connection state and Write replay records. */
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
               m_incomingQueue.empty() && m_completedAcks.empty();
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

    struct WriteRequest
    {
        uint64_t workRequestId{0};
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
        EventId retryEvent;
    };

    struct IncomingWrite
    {
        bool active{false};
        uint32_t firstPsn{0};
        uint32_t lastPsn{0};
        uint32_t nextPsn{0};
        uint32_t totalBytes{0};
        uint64_t address{0};
        uint32_t rkey{0};
        Ptr<Packet> data;
    };

    struct CompletedAck
    {
        uint32_t psn{0};
        bool success{false};
        EventId expiryEvent;
    };

    std::deque<WriteRequest> m_requests;
    IncomingWrite m_incoming;
    std::deque<IncomingWrite> m_incomingQueue;
    IncomingWrite m_execution;
    std::deque<CompletedAck> m_completedAcks;
    bool m_closed{false};
    bool m_error{false};
    uint32_t m_localQpn{0};
    uint32_t m_peerQpn{0};
    Ipv4Address m_peerAddress;
    uint32_t m_sendPsn{0};
    uint32_t m_receivePsn{0};
    uint32_t m_msn{0};
    uint16_t m_udpSourcePort{0};
    bool m_executionPending{false};
    EventId m_executionEvent;
};
} // namespace ns3
#endif // ROCE_QUEUE_PAIR_H
