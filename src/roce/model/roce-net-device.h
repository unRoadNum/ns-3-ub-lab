// SPDX-License-Identifier: GPL-2.0-only
#ifndef ROCE_NET_DEVICE_H
#define ROCE_NET_DEVICE_H

#include "ns3/data-rate.h"
#include "ns3/event-id.h"
#include "ns3/mac48-address.h"
#include "ns3/net-device.h"
#include "ns3/traced-callback.h"
#include "ns3/ub-egress-queue.h"
#include "ns3/ub-link.h"
#include "ns3/ub-switch-output.h"

#include <array>

namespace ns3
{

/** Ethernet port over the shared opaque carrier and byte-limited egress queue. */
class RoceNetDevice : public NetDevice
{
  public:
    using TxReadyCallback = Callback<void>;
    using EgressDequeuedCallback = Callback<void, uint32_t>;

    static TypeId GetTypeId();
    RoceNetDevice();

    /** Attach once to a link after SetNode; the link does not transfer ownership. */
    void Attach(Ptr<UbLink> link);
    /** Enqueue a complete Ethernet frame; returns false when the byte limit rejects it. */
    bool EnqueueFrame(Ptr<Packet> frame, uint32_t priority = 1);
    bool SendWithPriority(Ptr<Packet> packet,
                          const Address& destination,
                          uint16_t protocol,
                          uint32_t priority);

    bool SendPfc(uint8_t enable, const std::array<uint16_t, 8>& quanta);
    bool IsPriorityPaused(uint8_t priority) const;
    bool HasEligibleQueuedFrames() const;
    void SetPfcEnabled(bool enabled);

    bool GetPfcEnabled() const
    {
        return m_pfcEnabled;
    }

    static uint32_t GetFrameBytes(uint32_t datagramBytes);
    void StartQueuedFrames();
    void NotifyFrameEnqueued();

    /** Return the byte-limited FIFO used by this port. */
    Ptr<UbEgressQueue> GetEgressQueue() const
    {
        return m_egress;
    }

    DataRate GetDataRate() const
    {
        return m_rate;
    }

    void SetDataRate(DataRate rate)
    {
        m_rate = rate;
    }

    void SetIfIndex(uint32_t index) override
    {
        m_index = index;
    }

    uint32_t GetIfIndex() const override
    {
        return m_index;
    }

    Ptr<Channel> GetChannel() const override;

    void SetAddress(Address address) override
    {
        m_address = Mac48Address::ConvertFrom(address);
    }

    Address GetAddress() const override
    {
        return m_address;
    }

    bool SetMtu(uint16_t mtu) override;

    uint16_t GetMtu() const override
    {
        return m_mtu;
    }

    bool IsLinkUp() const override
    {
        return m_link != nullptr;
    }

    void AddLinkChangeCallback(Callback<void> callback) override
    {
        m_linkChange.ConnectWithoutContext(callback);
    }

    bool IsBroadcast() const override
    {
        return true;
    }

    Address GetBroadcast() const override
    {
        return Mac48Address::GetBroadcast();
    }

    bool IsMulticast() const override
    {
        return true;
    }

    Address GetMulticast(Ipv4Address group) const override
    {
        return Mac48Address::GetMulticast(group);
    }

    Address GetMulticast(Ipv6Address group) const override
    {
        return Mac48Address::GetMulticast(group);
    }

    bool IsPointToPoint() const override
    {
        return true;
    }

    bool IsBridge() const override
    {
        return false;
    }

    bool Send(Ptr<Packet> packet, const Address& destination, uint16_t protocol) override;
    bool SendFrom(Ptr<Packet> packet,
                  const Address& source,
                  const Address& destination,
                  uint16_t protocol) override;

    Ptr<Node> GetNode() const override
    {
        return m_node;
    }

    void SetNode(Ptr<Node> node) override
    {
        m_node = node;
    }

    bool NeedsArp() const override
    {
        return false;
    }

    void SetReceiveCallback(ReceiveCallback callback) override
    {
        m_receive = callback;
    }

    void SetTxReadyCallback(TxReadyCallback callback)
    {
        m_txReady = callback;
    }

    uint64_t GetEgressPriorityBytes(uint8_t priority) const
    {
        return m_priorityBytes.at(priority);
    }

    void SetEgressDequeuedCallback(EgressDequeuedCallback callback)
    {
        m_egressDequeued = callback;
    }

    void SetSwitchOutput(Ptr<UbSwitchOutput> output)
    {
        m_switchOutput = output;
    }

    Ptr<UbSwitchOutput> GetSwitchOutput() const
    {
        return m_switchOutput;
    }

    void NotifyTxReady();

    void SetPromiscReceiveCallback(PromiscReceiveCallback callback) override
    {
        m_promisc = callback;
    }

    bool SupportsSendFrom() const override
    {
        return true;
    }

  protected:
    void DoDispose() override;

  private:
    static constexpr uint32_t MAC_CONTROL_PRIORITY = 8;
    bool Enqueue(Ptr<Packet> frame, uint32_t priority);
    void ApplyPfc(uint8_t enable, const std::array<uint16_t, 8>& quanta);
    void ExpirePause(uint8_t priority);
    void StartNextFrame();
    void CompleteTransmit();
    void ReceiveFrame(Ptr<Packet> packet);

    Ptr<Node> m_node;
    Ptr<UbLink> m_link;
    Ptr<UbEgressQueue> m_egress;
    Ptr<UbSwitchOutput> m_switchOutput;
    Ptr<Packet> m_pendingEnqueueTrace;
    ReceiveCallback m_receive;
    PromiscReceiveCallback m_promisc;
    TxReadyCallback m_txReady;
    EgressDequeuedCallback m_egressDequeued;
    Mac48Address m_address;
    uint32_t m_index{0};
    uint16_t m_mtu{9000};
    DataRate m_rate{100000000000ULL};
    EventId m_completion;
    bool m_busy{false};
    bool m_disposed{false};
    bool m_pfcEnabled{false};
    std::array<uint64_t, 8> m_priorityBytes{};
    std::array<Time, 8> m_pauseDeadline{};
    std::array<EventId, 8> m_pauseExpiry;
    TracedCallback<uint8_t, uint16_t, Time> m_pfcState;
    TracedCallback<> m_linkChange;
    TracedCallback<Ptr<const Packet>> m_tx;
    TracedCallback<Ptr<const Packet>> m_rx;
    TracedCallback<Ptr<const Packet>> m_drop;
};

} // namespace ns3
#endif // ROCE_NET_DEVICE_H
