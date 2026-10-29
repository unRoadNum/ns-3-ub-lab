// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_EGRESS_QUEUE_H
#define UB_EGRESS_QUEUE_H

#include "ns3/object.h"
#include "ns3/packet.h"
#include "ns3/simulator.h"
#include "ns3/traced-callback.h"
#include "ns3/ub-small-fifo-queue.h"

#include <cstdint>
#include <tuple>

namespace ns3
{

class UbTransportChannel;

// Egress queue enqueue item: (inPortId, priority, packet)
using PacketEntry = std::tuple<uint32_t, uint32_t, Ptr<Packet>>;

/**
 * \class UbEgressQueue
 * \brief Port Egress Queue Management (物理输出队列，用于传输调度)
 */
class UbEgressQueue : public Object
{
  public:
    UbSmallFifoQueue<PacketEntry, 4> m_egressQ; // 通过算法分配到的包, inPortId, priority, packet

    uint64_t m_maxEgressBytes;   // Max bytes accepted by egress queue
    uint64_t m_currentBytes = 0; // Current bytes in egress queue (用于拥塞控制等)
    uint32_t m_ownerNodeId{Simulator::NO_CONTEXT};

    static TypeId GetTypeId(void);
    explicit UbEgressQueue();

    void SetOwnerNodeId(uint32_t nodeId)
    {
        m_ownerNodeId = nodeId;
    }

    bool DoEnqueue(PacketEntry packetEntry, bool notify = true); // 向端口eq塞入包
    bool CanEnqueue(uint32_t packetBytes) const;
    PacketEntry Peekqueue(void);
    PacketEntry DoDequeue(bool notify = true);
    /** Remove the first eligible priority, retaining the order of every other item. */
    PacketEntry DequeueEligible(uint16_t priorities, bool notify = true);
    // 为报文添加UDP、IPV4、DL packet头
    void AddPacketHeader(Ptr<UbTransportChannel> tp, Ptr<Packet> p, bool credit, bool ack);

    bool IsEmpty();

    /**
     * @brief 获取EgressQueue当前字节占用（用于拥塞控制等）
     */
    uint64_t GetCurrentBytes() const
    {
        return m_currentBytes;
    }

    TracedCallback<Ptr<const Packet>, uint32_t> m_traceUbEnqueue;
    TracedCallback<Ptr<const Packet>, uint32_t> m_traceUbDequeue;
};

} // namespace ns3

#endif // UB_EGRESS_QUEUE_H
