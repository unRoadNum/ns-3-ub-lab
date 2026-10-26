// SPDX-License-Identifier: GPL-2.0-only

#include "ns3/node.h"
#include "ns3/packet.h"
#include "ns3/simple-net-device.h"
#include "ns3/simulator.h"
#include "ns3/test.h"
#include "ns3/ub-egress-queue.h"
#include "ns3/ub-link.h"
#include "ns3/ub-port.h"
#ifdef NS3_MPI
#include "ns3/mpi-receiver.h"
#include "ns3/ub-remote-link.h"
#endif

#include <array>

using namespace ns3;

namespace
{

/** Exercise the real carrier without assuming any packet protocol. */
class UbOpaqueLinkEndpointTest : public TestCase
{
  public:
    explicit UbOpaqueLinkEndpointTest(bool legacySender)
        : TestCase(legacySender ? "legacy and opaque link endpoints preserve delivery semantics"
                                : "opaque link endpoints preserve bytes, timing and node context"),
          m_legacySender(legacySender)
    {
    }

  private:
    void ReceiveLeft(Ptr<Packet> packet)
    {
        CheckReceipt(packet, m_leftNode->GetId());
        m_leftReceived = Simulator::Now();
        ++m_leftCount;
    }

    void ReceiveRight(Ptr<Packet> packet)
    {
        CheckReceipt(packet, m_rightNode->GetId());
        m_rightReceived = Simulator::Now();
        ++m_rightCount;
    }

    void ReceiveLegacy(Ptr<UbPort>, Ptr<Packet> packet)
    {
        ReceiveLeft(packet);
    }

    void CheckReceipt(Ptr<Packet> packet, uint32_t nodeId)
    {
        NS_TEST_ASSERT_MSG_EQ(Simulator::GetContext(), nodeId, "receiver owns delivery context");
        NS_TEST_ASSERT_MSG_EQ(packet->GetSize(), m_bytes.size(), "carrier preserves frame length");
        std::array<uint8_t, 7> received{};
        packet->CopyData(received.data(), received.size());
        NS_TEST_ASSERT_MSG_EQ((received == m_bytes), true, "carrier preserves opaque frame bytes");
    }

    void DoRun() override
    {
        m_leftNode = CreateObject<Node>();
        m_rightNode = CreateObject<Node>();
        Ptr<UbLink> link = CreateObject<UbLink>();
        link->SetAttribute("Delay", TimeValue(NanoSeconds(7)));
        Ptr<NetDevice> left;
        if (m_legacySender)
        {
            Ptr<UbPort> legacy = CreateObject<UbPort>();
            m_leftNode->AddDevice(legacy);
            legacy->SetReceiveHandler(MakeCallback(&UbOpaqueLinkEndpointTest::ReceiveLegacy, this));
            legacy->Attach(link);
            left = legacy;
        }
        else
        {
            left = CreateObject<SimpleNetDevice>();
            m_leftNode->AddDevice(left);
            link->AttachEndpoint(left, MakeCallback(&UbOpaqueLinkEndpointTest::ReceiveLeft, this));
        }
        Ptr<NetDevice> right = CreateObject<SimpleNetDevice>();
        m_rightNode->AddDevice(right);
        link->AttachEndpoint(right, MakeCallback(&UbOpaqueLinkEndpointTest::ReceiveRight, this));

        NS_TEST_ASSERT_MSG_EQ(link->GetNDevices(), 2u, "both endpoint types attach");
        NS_TEST_ASSERT_MSG_EQ(link->GetDevice(0), left, "Channel enumerates the actual device");
        NS_TEST_ASSERT_MSG_EQ(link->GetDevice(1), right, "Channel enumerates the actual device");
        NS_TEST_ASSERT_MSG_EQ(link->GetPeerDevice(left), right, "peer lookup is protocol neutral");
        NS_TEST_ASSERT_MSG_EQ(link->GetPeerDevice(right), left, "peer lookup works both ways");

        Ptr<Packet> forward = Create<Packet>(m_bytes.data(), m_bytes.size());
        Ptr<Packet> reverse = forward->Copy();
        Simulator::ScheduleWithContext(m_leftNode->GetId(), NanoSeconds(10), [=, this]() {
            const bool accepted =
                m_legacySender
                    ? link->TransmitStart(forward, DynamicCast<UbPort>(left), NanoSeconds(32))
                    : link->TransmitPacket(forward, left, NanoSeconds(32));
            NS_TEST_ASSERT_MSG_EQ(accepted, true, "forward frame accepted");
        });
        Simulator::ScheduleWithContext(m_rightNode->GetId(), NanoSeconds(20), [=, this]() {
            NS_TEST_ASSERT_MSG_EQ(link->TransmitPacket(reverse, right, NanoSeconds(32)),
                                  true,
                                  "reverse frame accepted independently");
        });
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_leftCount, 1u, "reverse frame delivered once");
        NS_TEST_ASSERT_MSG_EQ(m_rightCount, 1u, "forward frame delivered once");
        NS_TEST_ASSERT_MSG_EQ(m_rightReceived, NanoSeconds(49), "10 + 32 serialization + 7 delay");
        NS_TEST_ASSERT_MSG_EQ(m_leftReceived, NanoSeconds(59), "20 + 32 serialization + 7 delay");
        Simulator::Destroy();
        m_leftNode = nullptr;
        m_rightNode = nullptr;
    }

    const bool m_legacySender;
    const std::array<uint8_t, 7> m_bytes{0x00, 0xff, 0x51, 0xa3, 0x00, 0x7e, 0x11};
    Ptr<Node> m_leftNode;
    Ptr<Node> m_rightNode;
    Time m_leftReceived;
    Time m_rightReceived;
    uint32_t m_leftCount{0};
    uint32_t m_rightCount{0};
};

#ifdef NS3_MPI
class UbOpaqueRemoteReceiverTest : public TestCase
{
  public:
    UbOpaqueRemoteReceiverTest()
        : TestCase("remote opaque endpoint connects its supplied receive callback")
    {
    }

  private:
    void Receive(Ptr<Packet> packet)
    {
        m_receivedBytes += packet->GetSize();
    }

    void DoRun() override
    {
        Ptr<Node> node = CreateObject<Node>();
        Ptr<NetDevice> device = CreateObject<SimpleNetDevice>();
        node->AddDevice(device);
        Ptr<UbLink> link = CreateObject<UbRemoteLink>();
        link->AttachEndpoint(device, MakeCallback(&UbOpaqueRemoteReceiverTest::Receive, this));
        Ptr<MpiReceiver> receiver = device->GetObject<MpiReceiver>();
        NS_TEST_ASSERT_MSG_NE(receiver,
                              nullptr,
                              "remote attachment installs the MPI receive entry");
        if (receiver != nullptr)
        {
            receiver->Receive(Create<Packet>(37));
        }
        NS_TEST_ASSERT_MSG_EQ(m_receivedBytes,
                              37u,
                              "MPI entry invokes the supplied opaque receiver");
        Simulator::Destroy();
    }

    uint32_t m_receivedBytes{0};
};
#endif

class UbNetworkResourceTestSuite : public TestSuite
{
  public:
    UbNetworkResourceTestSuite()
        : TestSuite("unified-bus-network-resources", Type::UNIT)
    {
        AddTestCase(new UbOpaqueLinkEndpointTest(false), TestCase::Duration::QUICK);
        AddTestCase(new UbOpaqueLinkEndpointTest(true), TestCase::Duration::QUICK);
#ifdef NS3_MPI
        AddTestCase(new UbOpaqueRemoteReceiverTest(), TestCase::Duration::QUICK);
#endif
    }
};

static UbNetworkResourceTestSuite g_networkResourceTests;

} // namespace
