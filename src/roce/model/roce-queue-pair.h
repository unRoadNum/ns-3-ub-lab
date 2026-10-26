// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_QUEUE_PAIR_H
#define ROCE_QUEUE_PAIR_H

#include "ns3/event-id.h"
#include "ns3/ipv4-address.h"
#include "ns3/object.h"
#include "ns3/packet.h"

namespace ns3
{
class RoceTransportService;

/** Local preconfigured RC connection state; one outstanding Write in ticket 02. */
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
        return !m_requestPending && !m_executionPending;
    }

  protected:
    void DoDispose() override;

  private:
    friend class RoceTransportService;
    uint32_t m_localQpn{0};
    uint32_t m_peerQpn{0};
    Ipv4Address m_peerAddress;
    uint32_t m_sendPsn{0};
    uint32_t m_receivePsn{0};
    uint32_t m_pendingPsn{0};
    uint64_t m_workRequestId{0};
    uint32_t m_bytes{0};
    uint32_t m_msn{0};
    uint16_t m_udpSourcePort{0};
    bool m_requestPending{false};
    bool m_executionPending{false};
    EventId m_executionEvent;
};
} // namespace ns3
#endif // ROCE_QUEUE_PAIR_H
