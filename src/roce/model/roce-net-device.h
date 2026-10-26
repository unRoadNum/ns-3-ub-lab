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

namespace ns3
{

/** Ethernet port over the shared opaque carrier and byte-limited egress queue. */
class RoceNetDevice : public NetDevice
{
  public:
    using TxReadyCallback = Callback<void>;

    static TypeId GetTypeId();
    RoceNetDevice();

    /** Attach once to a link after SetNode; the link does not transfer ownership. */
    void Attach(Ptr<UbLink> link);
    /** Enqueue a complete Ethernet frame; returns false when the byte limit rejects it. */
    bool EnqueueFrame(Ptr<Packet> frame, uint32_t priority = 1);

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
    void StartNextFrame();
    void CompleteTransmit();
    void ReceiveFrame(Ptr<Packet> packet);

    Ptr<Node> m_node;
    Ptr<UbLink> m_link;
    Ptr<UbEgressQueue> m_egress;
    ReceiveCallback m_receive;
    PromiscReceiveCallback m_promisc;
    TxReadyCallback m_txReady;
    Mac48Address m_address;
    uint32_t m_index{0};
    uint16_t m_mtu{9000};
    DataRate m_rate{100000000000ULL};
    EventId m_completion;
    bool m_busy{false};
    bool m_disposed{false};
    TracedCallback<> m_linkChange;
    TracedCallback<Ptr<const Packet>> m_tx;
    TracedCallback<Ptr<const Packet>> m_rx;
    TracedCallback<Ptr<const Packet>> m_drop;
};

} // namespace ns3
#endif // ROCE_NET_DEVICE_H
