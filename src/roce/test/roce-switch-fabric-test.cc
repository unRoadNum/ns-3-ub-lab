// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/boolean.h"
#include "ns3/config.h"
#include "ns3/ethernet-header.h"
#include "ns3/ipv4-header.h"
#include "ns3/roce-network-helper.h"
#include "ns3/test.h"
#include "ns3/ub-switch-output.h"
#include "ns3/uinteger.h"

#include <map>
#include <vector>

using namespace ns3;

namespace
{
class FabricProcessingTransferTest : public TestCase
{
  public:
    explicit FabricProcessingTransferTest(bool disposeInTrace)
        : TestCase(disposeInTrace
                       ? "fabric processing trace can dispose before VOQ insertion"
                       : "fabric processing transfer preserves full-frame bytes and trace order"),
          m_disposeInTrace(disposeInTrace)
    {
    }

  private:
    void AccountingTrace(uint32_t, uint32_t, uint64_t)
    {
        ++m_traces;
        NS_TEST_ASSERT_MSG_EQ(m_fabric->FindVoq(m_fabric->BuildVoqGroupKey(0, 1), 0),
                              nullptr,
                              "accounting trace precedes VOQ creation and packet insertion");
        if (m_disposeInTrace)
        {
            m_fabric->Shutdown();
        }
    }

    void DoRun() override
    {
        Config::Reset();
        auto allocator = CreateObject<UbRoundRobinAllocator>();
        allocator->InitForFabric(1, 2);
        auto manager = CreateObject<UbQueueManager>();
        manager->SetVLNum(2);
        manager->SetPortsNum(1);
        manager->Init();
        m_fabric = CreateObject<UbSwitchFabric>();
        m_fabric->ConfigureVoqs(1, 2);
        m_fabric->SetAllocator(allocator);
        m_fabric->SetQueueManager(manager);
        auto packet = Create<Packet>(40);
        manager->PushToInPortProcessing(0, 0, 1, 64);
        manager->TraceConnectWithoutContext(
            "IngressQueueOccupancyBytes",
            MakeCallback(&FabricProcessingTransferTest::AccountingTrace, this));
        const bool completed = m_fabric->CompleteIngressProcessing(packet, 0, 0, 1, 64);
        NS_TEST_ASSERT_MSG_EQ(completed,
                              !m_disposeInTrace,
                              "disposed transfer stops before insertion");
        NS_TEST_ASSERT_MSG_EQ(m_traces, 1u, "existing accounting trace runs exactly once");
        manager->TraceDisconnectWithoutContext(
            "IngressQueueOccupancyBytes",
            MakeCallback(&FabricProcessingTransferTest::AccountingTrace, this));
        if (completed)
        {
            auto slot = m_fabric->FindVoq(m_fabric->BuildVoqGroupKey(0, 1), 0);
            NS_TEST_ASSERT_MSG_NE(slot, nullptr, "successful transfer creates the VOQ");
            NS_TEST_ASSERT_MSG_EQ((*slot)->GetNextPacketSize(),
                                  64u,
                                  "frame bytes survive the transfer");
            NS_TEST_ASSERT_MSG_EQ((*slot)->GetNextPacket(),
                                  packet,
                                  "the original opaque packet is queued");
            manager->PopFromVoq(0, 0, 1, 64);
            NS_TEST_ASSERT_MSG_EQ(manager->GetSwitchBufferOccupancy().total_buffered_bytes,
                                  0u,
                                  "one transfer and dequeue releases the complete frame");
        }
        m_fabric->Dispose();
        allocator->Dispose();
        m_fabric = nullptr;
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_disposeInTrace;
    uint32_t m_traces{0};
    Ptr<UbSwitchFabric> m_fabric;
};

class FabricAllocatorTest : public TestCase
{
  public:
    FabricAllocatorTest(bool dwrr, bool delayed)
        : TestCase(
              std::string(dwrr ? "DWRR" : "SP") +
              " generic output: byte grants, input RR, rejection, eligibility and notification" +
              (delayed ? " scheduled" : " direct")),
          m_dwrr(dwrr),
          m_delayed(delayed)
    {
    }

  private:
    bool Capacity(uint32_t bytes)
    {
        return bytes <= m_capacity;
    }

    bool Limited(Ptr<UbIngressQueue> q)
    {
        return m_limit && q->GetInPortId() == 1;
    }

    bool Enqueue(uint32_t input, uint32_t tc, Ptr<Packet> p)
    {
        if (m_reject)
        {
            return false;
        }
        if (m_rejectSecond && m_ids.size() == 1)
        {
            return false;
        }
        uint8_t id;
        p->CopyData(&id, 1);
        m_queued = true;
        m_ids.push_back(id);
        m_inputs.push_back(input);
        m_classes.push_back(tc);
        // Reentrant wakeups must coalesce into one later allocation.
        for (int i = 0; i < 5; ++i)
        {
            m_output->TriggerAllocator();
        }
        return true;
    }

    void Commit(Ptr<UbIngressQueue>, uint32_t, uint32_t, Ptr<Packet>, uint32_t bytes)
    {
        m_bytes += bytes;
    }

    bool Queued()
    {
        return m_queued;
    }

    void Finish()
    {
        ++m_notifications;
        bool sent = m_queued;
        m_queued = false;
        if (m_auto && sent)
        {
            m_output->TriggerAllocator();
        }
    }

    void Push(uint32_t input, uint32_t tc, uint8_t id, uint32_t bytes)
    {
        m_fabric->GetOrCreateVoq(0, tc, input, m_allocator)->Push(Create<Packet>(&id, 1), bytes);
    }

    void RunFor(uint32_t ns)
    {
        Simulator::Stop(NanoSeconds(ns));
        Simulator::Run();
    }

    void DoRun() override
    {
        Config::Reset();
        m_allocator = m_dwrr ? Ptr<UbSwitchAllocator>(CreateObject<UbDwrrAllocator>())
                             : Ptr<UbSwitchAllocator>(CreateObject<UbRoundRobinAllocator>());
        m_allocator->SetNodeId(0);
        m_allocator->InitForFabric(2, 3);
        m_allocator->SetAttribute("EnableDirectAllocationCompletion", BooleanValue(!m_delayed));
        if (m_dwrr)
        {
            auto dwrr = DynamicCast<UbDwrrAllocator>(m_allocator);
            dwrr->SetQuantum(1, 100);
            dwrr->SetQuantum(2, 200);
        }
        m_fabric = CreateObject<UbSwitchFabric>();
        m_fabric->ConfigureVoqs(2, 3);
        m_output = CreateObject<UbSwitchOutput>();
        m_output->Configure(0,
                            3,
                            MakeCallback(&FabricAllocatorTest::Capacity, this),
                            MakeCallback(&FabricAllocatorTest::Limited, this),
                            MakeCallback(&FabricAllocatorTest::Enqueue, this),
                            MakeCallback(&FabricAllocatorTest::Commit, this),
                            MakeCallback(&FabricAllocatorTest::Queued, this),
                            MakeCallback(&FabricAllocatorTest::Finish, this));
        m_output->SetAllocator(m_allocator);
        Push(0, 1, 1, 60);
        Push(0, 1, 3, 60);
        Push(1, 1, 2, 60);
        Push(1, 1, 4, 160);
        Push(0, 2, 5, 100);
        Push(1, 2, 6, 100);
        m_reject = true;
        for (int i = 0; i < 20; ++i)
        {
            m_output->TriggerAllocator();
        }
        NS_TEST_ASSERT_MSG_EQ(m_allocator->GetPendingEventCountForTest(),
                              1u,
                              "single allocation in flight");
        RunFor(10);
        NS_TEST_ASSERT_MSG_EQ(m_bytes, 0u, "enqueue rejection cannot consume bytes");
        NS_TEST_ASSERT_MSG_EQ(
            (*m_fabric->FindVoq(m_fabric->BuildVoqGroupKey(0, 1), 0))->GetPacketCount(),
            2u,
            "rejection retains FIFO");
        m_reject = false;
        m_capacity = 50;
        m_output->TriggerAllocator();
        RunFor(10);
        NS_TEST_ASSERT_MSG_EQ(m_bytes, 0u, "capacity rejection cannot consume bytes or deficit");
        m_capacity = 1000;
        m_auto = true;
        m_output->TriggerAllocator();
        RunFor(200);
        const std::vector<uint8_t> expected = m_dwrr ? std::vector<uint8_t>{1, 5, 6, 2, 3, 4}
                                                     : std::vector<uint8_t>{1, 2, 3, 4, 5, 6};
        NS_TEST_ASSERT_MSG_EQ((m_ids == expected),
                              true,
                              "quantitative class grant and input RR order");
        NS_TEST_ASSERT_MSG_EQ(m_bytes,
                              540u,
                              "accounting uses explicit frame bytes, not one-byte test payload");
        NS_TEST_ASSERT_MSG_EQ(m_allocator->GetPendingEventCountForTest(),
                              0u,
                              "reentrant wakeups settle");
        m_limit = true;
        Push(1, 1, 7, 60);
        Push(0, 2, 8, 60);
        m_output->TriggerAllocator();
        RunFor(40);
        NS_TEST_ASSERT_MSG_EQ(m_ids.back(), 8u, "ineligible source cannot block another class");
        m_limit = false;
        m_output->TriggerAllocator();
        RunFor(40);
        NS_TEST_ASSERT_MSG_EQ(m_ids.back(), 7u, "eligibility recovery makes progress");
        // A later packet rejection in a DWRR burst must leave its source cursor intact.
        m_ids.clear();
        m_auto = false;
        m_rejectSecond = true;
        if (m_dwrr)
        {
            DynamicCast<UbDwrrAllocator>(m_allocator)->SetQuantum(1, 300);
        }
        Push(0, 1, 9, 60);
        Push(1, 1, 10, 60);
        Push(0, 1, 11, 60);
        m_output->TriggerAllocator();
        RunFor(30);
        NS_TEST_ASSERT_MSG_EQ(m_ids.size(), 1u, "later rejection leaves remaining packets queued");
        m_rejectSecond = false;
        m_auto = true;
        m_output->TriggerAllocator();
        RunFor(60);
        NS_TEST_ASSERT_MSG_EQ(m_ids.size(), 3u, "burst rejection recovers all packets");
        NS_TEST_ASSERT_MSG_EQ(m_ids[1], 10u, "rejected source keeps next RR turn");
        NS_TEST_ASSERT_MSG_EQ(m_ids[2], 11u, "same-source FIFO remains ordered");
        m_allocator->Dispose();
        m_output->Dispose();
        m_fabric->Dispose();
        m_output = nullptr;
        m_fabric = nullptr;
        m_allocator = nullptr;
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_queued{false};
    bool m_dwrr, m_delayed, m_reject{false}, m_auto{false}, m_limit{false}, m_rejectSecond{false};
    uint32_t m_capacity{1000}, m_notifications{0};
    uint64_t m_bytes{0};
    Ptr<UbSwitchAllocator> m_allocator;
    Ptr<UbSwitchOutput> m_output;
    Ptr<UbSwitchFabric> m_fabric;
    std::vector<uint8_t> m_ids;
    std::vector<uint32_t> m_inputs, m_classes;
};

class FabricDisposeTest : public TestCase
{
  public:
    explicit FabricDisposeTest(uint32_t phase)
        : TestCase("generic output dispose phase " + std::to_string(phase)),
          m_phase(phase)
    {
    }

  private:
    bool Capacity(uint32_t)
    {
        if (m_phase == 1)
        {
            m_allocator->Dispose();
        }
        return true;
    }

    bool Limited(Ptr<UbIngressQueue>)
    {
        if (m_phase == 0)
        {
            m_allocator->Dispose();
        }
        return false;
    }

    bool Enqueue(uint32_t, uint32_t, Ptr<Packet>)
    {
        if (m_phase == 2)
        {
            m_allocator->Dispose();
        }
        return true;
    }

    void Commit(Ptr<UbIngressQueue>, uint32_t, uint32_t, Ptr<Packet>, uint32_t)
    {
        ++m_commits;
        if (m_phase == 3)
        {
            m_allocator->Dispose();
        }
    }

    bool Queued()
    {
        return true;
    }

    void Finish()
    {
        if (m_phase == 4)
        {
            m_allocator->Dispose();
        }
    }

    void DoRun() override
    {
        m_allocator = CreateObject<UbRoundRobinAllocator>();
        m_allocator->SetNodeId(0);
        m_allocator->InitForFabric(1, 2);
        m_allocator->SetAttribute("EnableDirectAllocationCompletion", BooleanValue(m_phase != 5));
        auto fabric = CreateObject<UbSwitchFabric>();
        fabric->ConfigureVoqs(1, 2);
        auto queue = fabric->GetOrCreateVoq(0, 1, 0, m_allocator);
        queue->Push(Create<Packet>(1), 64);
        auto output = CreateObject<UbSwitchOutput>();
        output->Configure(0,
                          2,
                          MakeCallback(&FabricDisposeTest::Capacity, this),
                          MakeCallback(&FabricDisposeTest::Limited, this),
                          MakeCallback(&FabricDisposeTest::Enqueue, this),
                          MakeCallback(&FabricDisposeTest::Commit, this),
                          MakeCallback(&FabricDisposeTest::Queued, this),
                          MakeCallback(&FabricDisposeTest::Finish, this));
        output->SetAllocator(m_allocator);
        output->TriggerAllocator();
        if (m_phase == 5)
        {
            Simulator::Schedule(NanoSeconds(5), [this]() { m_allocator->Dispose(); });
        }
        if (m_phase == 6)
        {
            m_allocator->SuspendOutput(0);
            m_allocator->Dispose();
        }
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_allocator->GetPendingEventCountForTest(),
                              0u,
                              "dispose cancels every output event");
        NS_TEST_ASSERT_MSG_EQ(m_commits,
                              (m_phase >= 3 && m_phase <= 5 ? 1u : 0u),
                              "no commit after early disposal");
        output->Dispose();
        fabric->Dispose();
        m_allocator = nullptr;
        Simulator::Destroy();
    }

    uint32_t m_phase, m_commits{0};
    Ptr<UbSwitchAllocator> m_allocator;
};

class RoceFabricNetworkTest : public TestCase
{
  public:
    RoceFabricNetworkTest()
        : TestCase(
              "RoCE multi-output routing, frame accounting, DSCP, headroom and eight-priority PFC")
    {
    }

  private:
    Ptr<Packet> Datagram(uint8_t id,
                         uint32_t payload,
                         uint8_t priority = 0,
                         const char* destination = "10.0.0.2",
                         uint8_t ttl = 64)
    {
        std::vector<uint8_t> data(payload, id);
        auto p = Create<Packet>(data.data(), data.size());
        Ipv4Header ip;
        ip.SetSource(Ipv4Address("10.0.0.1"));
        ip.SetDestination(Ipv4Address(destination));
        ip.SetProtocol(17);
        ip.SetTtl(ttl);
        ip.SetTos(priority << 2);
        ip.SetPayloadSize(payload);
        ip.EnableChecksum();
        p->AddHeader(ip);
        return p;
    }

    bool Receive(Ptr<NetDevice> device, Ptr<const Packet> packet, uint16_t, const Address& source)
    {
        VerifyReceive(device, packet, source);
        return true;
    }

    void VerifyReceive(Ptr<NetDevice> device, Ptr<const Packet> packet, const Address& source)
    {
        auto p = packet->Copy();
        Ipv4Header ip;
        ip.EnableChecksum();
        p->RemoveHeader(ip);
        NS_TEST_ASSERT_MSG_EQ(ip.IsChecksumOk(), true, "forwarded checksum validates");
        NS_TEST_ASSERT_MSG_EQ(ip.GetTtl(), 63u, "switch decrements TTL once");
        NS_TEST_ASSERT_MSG_EQ((source == m_expectedMac[device->GetNode()->GetId()]),
                              true,
                              "next hop source MAC");
        uint8_t id;
        p->CopyData(&id, 1);
        m_received.push_back(id);
    }

    void Drop(Ptr<const Packet>, uint32_t reason)
    {
        m_drops.push_back(reason);
    }

    void QueueTrace(Ptr<const Packet>, uint32_t)
    {
        auto qm = m_sw->GetQueueManager();
        uint64_t summed = 0;
        for (uint32_t out = 0; out < 3; ++out)
        {
            for (uint8_t p = 0; p < 8; ++p)
            {
                summed += m_sw->GetOutputPriorityBytes(out, p);
            }
        }
        NS_TEST_ASSERT_MSG_EQ(summed,
                              qm->GetSwitchBufferOccupancy().total_buffered_bytes,
                              "trace observes conserved per-class and global bytes");
        ++m_queueTraces;
    }

    void DoRun() override
    {
        Config::Reset();
        Config::SetDefault("ns3::UbQueueManager::ReservePerQueueBytes", UintegerValue(0));
        Config::SetDefault("ns3::UbQueueManager::SharedPoolBytes", UintegerValue(0));
        Config::SetDefault("ns3::UbQueueManager::HeadroomPerPortBytes", UintegerValue(2048));
        auto sourceNode = CreateObject<Node>();
        auto switchNode = CreateObject<Node>();
        auto targetA = CreateObject<Node>();
        auto targetB = CreateObject<Node>();
        RoceNetworkHelper helper;
        DataRate rate("8Gbps");
        auto source = helper.AddPort(sourceNode, Mac48Address::Allocate(), rate);
        auto in = helper.AddPort(switchNode, Mac48Address::Allocate(), rate);
        auto outA = helper.AddPort(switchNode, Mac48Address::Allocate(), rate);
        auto outB = helper.AddPort(switchNode, Mac48Address::Allocate(), rate);
        auto a = helper.AddPort(targetA, Mac48Address::Allocate(), rate);
        auto b = helper.AddPort(targetB, Mac48Address::Allocate(), rate);
        helper.Connect(source, in, NanoSeconds(1));
        helper.Connect(outA, a, NanoSeconds(1));
        helper.Connect(outB, b, NanoSeconds(1));
        m_sw = helper.InstallSwitch(switchNode);
        a->SetReceiveCallback(MakeCallback(&RoceFabricNetworkTest::Receive, this));
        b->SetReceiveCallback(MakeCallback(&RoceFabricNetworkTest::Receive, this));
        m_expectedMac[targetA->GetId()] = outA->GetAddress();
        m_expectedMac[targetB->GetId()] = outB->GetAddress();
        m_sw->TraceConnectWithoutContext("Drop", MakeCallback(&RoceFabricNetworkTest::Drop, this));
        for (auto out : {outA, outB})
        {
            out->GetEgressQueue()->TraceConnectWithoutContext(
                "UbEnqueue",
                MakeCallback(&RoceFabricNetworkTest::QueueTrace, this));
            out->GetEgressQueue()->TraceConnectWithoutContext(
                "UbDequeue",
                MakeCallback(&RoceFabricNetworkTest::QueueTrace, this));
        }
        auto hook = CreateObject<UbPfcFixedDecisionHook>();
        hook->Init(64, 32);
        m_sw->SetPfcDecisionHook(hook);
        m_sw->AddRoute(Ipv4Address("10.0.0.2"), outA, Mac48Address::ConvertFrom(a->GetAddress()));
        m_sw->AddRoute(Ipv4Address("10.0.0.3"), outB, Mac48Address::ConvertFrom(b->GetAddress()));
        outA->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(0));
        for (uint8_t p = 0; p < 8; ++p)
        {
            NS_TEST_ASSERT_MSG_EQ(m_sw->GetDscpPriority(p), 0u, "default single priority");
            m_sw->SetDscpPriority(p, p);
            source->Send(Datagram(p + 1, p == 0 ? 1 : 100, p), in->GetAddress(), 0x0800);
        }
        Simulator::Schedule(NanoSeconds(1600), [this, outA, outB, b, source, in]() {
            uint64_t total = 0;
            for (uint8_t p = 0; p < 8; ++p)
            {
                uint32_t bytes = p == 0 ? 64 : 138;
                total += bytes;
                NS_TEST_ASSERT_MSG_EQ(m_sw->GetIngressHeadroomBytes(0, p),
                                      bytes,
                                      "all priorities reserve full frame headroom");
                NS_TEST_ASSERT_MSG_EQ(m_sw->GetOutputPriorityBytes(1, p),
                                      bytes,
                                      "per-class output isolation");
                auto decision = m_sw->EvaluatePfc(0, p);
                NS_TEST_ASSERT_MSG_EQ(decision.pause,
                                      true,
                                      "shared hook pauses every occupied priority");
                NS_TEST_ASSERT_MSG_EQ(decision.ingress_total_bytes, bytes, "PFC frame byte units");
            }
            NS_TEST_ASSERT_MSG_EQ(m_sw->CanAdmitIngress(0, 0, 2048),
                                  false,
                                  "headroom overflow rejected");
            NS_TEST_ASSERT_MSG_EQ(
                m_sw->GetQueueManager()->GetSwitchBufferOccupancy().total_buffered_bytes,
                total,
                "admission probe leaves state untouched");
            // Existing queued packets retain their selected old next hop.
            m_sw->AddRoute(Ipv4Address("10.0.0.2"),
                           outB,
                           Mac48Address::ConvertFrom(b->GetAddress()));
            source->Send(Datagram(9, 100), in->GetAddress(), 0x0800);
            source->Send(Datagram(10, 100, 0, "10.0.0.99"), in->GetAddress(), 0x0800);
            source->Send(Datagram(11, 100, 0, "10.0.0.3", 1), in->GetAddress(), 0x0800);
            Simulator::Schedule(NanoSeconds(400), [outB]() { outB->SetMtu(80); });
            source->Send(Datagram(12, 100, 0, "10.0.0.3"), in->GetAddress(), 0x0800);
            source->Send(Datagram(13, 2048), in->GetAddress(), 0x0800);
            Simulator::Schedule(NanoSeconds(700), [outB]() { outB->SetMtu(9000); });
        });
        Simulator::Schedule(NanoSeconds(2400), [this, outA]() {
            NS_TEST_ASSERT_MSG_EQ(m_received.size(),
                                  1u,
                                  "healthy output progresses while old output is blocked");
            NS_TEST_ASSERT_MSG_EQ(m_received.front(),
                                  9u,
                                  "route replacement sends new admission to new output");
            outA->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(4096));
            outA->GetSwitchOutput()->TriggerAllocator();
        });
        Simulator::Stop(NanoSeconds(5000));
        Simulator::Run();
        const std::vector<uint8_t> expected{9, 1, 2, 3, 4, 5, 6, 7, 8};
        NS_TEST_ASSERT_MSG_EQ((m_received == expected),
                              true,
                              "blocked FIFO drains after recovery with fixed next hop");
        const std::vector<uint32_t> reasons{2, 3, 5, 4};
        NS_TEST_ASSERT_MSG_EQ((m_drops == reasons),
                              true,
                              "exact route miss, TTL and output MTU are observable");
        NS_TEST_ASSERT_MSG_EQ(
            m_sw->GetQueueManager()->GetSwitchBufferOccupancy().total_buffered_bytes,
            0u,
            "all accounting drains");
        for (uint8_t p = 0; p < 8; ++p)
        {
            NS_TEST_ASSERT_MSG_EQ(m_sw->EvaluatePfc(0, p).resume,
                                  true,
                                  "all priorities resume after drain");
        }
        NS_TEST_ASSERT_MSG_EQ(m_queueTraces,
                              18u,
                              "every accepted frame has enqueue and dequeue accounting traces");
        Simulator::Destroy();
        m_sw = nullptr;
        Config::Reset();
    }

    Ptr<RoceSwitch> m_sw;
    std::map<uint32_t, Address> m_expectedMac;
    std::vector<uint8_t> m_received;
    std::vector<uint32_t> m_drops;
    uint32_t m_queueTraces{0};
};

class RoceIsolationTest : public TestCase
{
  public:
    RoceIsolationTest()
        : TestCase("RoCE DWRR multi-ingress VOQs isolate a blocked output and drain FIFO")
    {
    }

  private:
    Ptr<Packet> PacketFor(uint8_t id, bool healthy)
    {
        std::vector<uint8_t> bytes(id % 2 ? 100 : 1, id);
        auto packet = Create<Packet>(bytes.data(), bytes.size());
        Ipv4Header ip;
        ip.SetSource(Ipv4Address("10.1.0.1"));
        ip.SetDestination(Ipv4Address(healthy ? "10.1.0.3" : "10.1.0.2"));
        ip.SetTtl(64);
        ip.SetPayloadSize(bytes.size());
        ip.EnableChecksum();
        packet->AddHeader(ip);
        return packet;
    }

    bool Receive(Ptr<NetDevice>, Ptr<const Packet> packet, uint16_t, const Address&)
    {
        auto p = packet->Copy();
        Ipv4Header ip;
        p->RemoveHeader(ip);
        uint8_t id;
        p->CopyData(&id, 1);
        m_ids.push_back(id);
        return true;
    }

    void DoRun() override
    {
        Config::Reset();
        Config::SetDefault("ns3::RoceSwitch::VlScheduler", StringValue("DWRR"));
        RoceNetworkHelper h;
        DataRate rate("8Gbps");
        auto sn0 = CreateObject<Node>(), sn1 = CreateObject<Node>(), swNode = CreateObject<Node>();
        auto tn0 = CreateObject<Node>(), tn1 = CreateObject<Node>();
        auto s0 = h.AddPort(sn0, Mac48Address::Allocate(), rate),
             s1 = h.AddPort(sn1, Mac48Address::Allocate(), rate);
        auto i0 = h.AddPort(swNode, Mac48Address::Allocate(), rate),
             i1 = h.AddPort(swNode, Mac48Address::Allocate(), rate);
        auto o0 = h.AddPort(swNode, Mac48Address::Allocate(), rate),
             o1 = h.AddPort(swNode, Mac48Address::Allocate(), rate);
        auto t0 = h.AddPort(tn0, Mac48Address::Allocate(), rate),
             t1 = h.AddPort(tn1, Mac48Address::Allocate(), rate);
        h.Connect(s0, i0, NanoSeconds(1));
        h.Connect(s1, i1, NanoSeconds(1));
        h.Connect(o0, t0, NanoSeconds(1));
        h.Connect(o1, t1, NanoSeconds(1));
        auto sw = h.InstallSwitch(swNode);
        sw->AddRoute(Ipv4Address("10.1.0.2"), o0, Mac48Address::ConvertFrom(t0->GetAddress()));
        sw->AddRoute(Ipv4Address("10.1.0.3"), o1, Mac48Address::ConvertFrom(t1->GetAddress()));
        t0->SetReceiveCallback(MakeCallback(&RoceIsolationTest::Receive, this));
        t1->SetReceiveCallback(MakeCallback(&RoceIsolationTest::Receive, this));
        o0->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(0));
        s0->Send(PacketFor(1, false), i0->GetAddress(), 0x0800);
        s0->Send(PacketFor(3, false), i0->GetAddress(), 0x0800);
        s0->Send(PacketFor(5, true), i0->GetAddress(), 0x0800);
        s1->Send(PacketFor(2, false), i1->GetAddress(), 0x0800);
        s1->Send(PacketFor(4, false), i1->GetAddress(), 0x0800);
        Simulator::Schedule(NanoSeconds(1000), [this, sw, o0]() {
            const std::vector<uint8_t> before{5};
            NS_TEST_ASSERT_MSG_EQ((m_ids == before),
                                  true,
                                  "same ingress reaches healthy output past blocked destination");
            auto fabric = sw->GetFabric();
            auto group = fabric->BuildVoqGroupKey(2, 1);
            NS_TEST_ASSERT_MSG_EQ((*fabric->FindVoq(group, 0))->GetPacketCount(),
                                  2u,
                                  "input zero retains two FIFO packets");
            NS_TEST_ASSERT_MSG_EQ((*fabric->FindVoq(group, 1))->GetPacketCount(),
                                  2u,
                                  "input one has an independent VOQ");
            NS_TEST_ASSERT_MSG_EQ(sw->GetOutputPriorityBytes(2, 0),
                                  404u,
                                  "two padded and two long frames accounted");
            o0->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(138));
            o0->GetSwitchOutput()->TriggerAllocator();
        });
        Simulator::Stop(NanoSeconds(3000));
        Simulator::Run();
        std::vector<uint8_t> left, right;
        for (auto id : m_ids)
        {
            if (id == 1 || id == 3)
            {
                left.push_back(id);
            }
            if (id == 2 || id == 4)
            {
                right.push_back(id);
            }
        }
        const std::vector<uint8_t> expectedLeft{1, 3}, expectedRight{2, 4};
        NS_TEST_ASSERT_MSG_EQ((left == expectedLeft),
                              true,
                              "first source drains FIFO through repeated queue backpressure");
        NS_TEST_ASSERT_MSG_EQ((right == expectedRight),
                              true,
                              "second source drains FIFO through repeated queue backpressure");
        NS_TEST_ASSERT_MSG_EQ(m_ids.size(), 5u, "all accepted packets delivered once");
        NS_TEST_ASSERT_MSG_EQ(
            sw->GetQueueManager()->GetSwitchBufferOccupancy().total_buffered_bytes,
            0u,
            "buffer accounting fully released");
        Simulator::Destroy();
        Config::Reset();
    }

    std::vector<uint8_t> m_ids;
};

class RoceDeviceDisposeTest : public TestCase
{
  public:
    explicit RoceDeviceDisposeTest(uint32_t phase)
        : TestCase("RoCE device disposal inside trace phase " + std::to_string(phase)),
          m_phase(phase)
    {
    }

  private:
    void PacketTrace(Ptr<const Packet>)
    {
        ++m_callbacks;
        m_device->Dispose();
    }

    void QueueTrace(Ptr<const Packet>, uint32_t)
    {
        ++m_callbacks;
        m_device->Dispose();
    }

    void DoRun() override
    {
        RoceNetworkHelper h;
        auto a = CreateObject<Node>(), b = CreateObject<Node>();
        DataRate rate("8Gbps");
        auto left = h.AddPort(a, Mac48Address::Allocate(), rate),
             right = h.AddPort(b, Mac48Address::Allocate(), rate);
        h.Connect(left, right, NanoSeconds(1));
        m_device = m_phase == 3 ? right : left;
        if (m_phase < 2)
        {
            m_device->GetEgressQueue()->TraceConnectWithoutContext(
                m_phase == 0 ? "UbEnqueue" : "UbDequeue",
                MakeCallback(&RoceDeviceDisposeTest::QueueTrace, this));
        }
        else
        {
            m_device->TraceConnectWithoutContext(
                m_phase == 2 ? "PhyTxBegin" : "PhyRxEnd",
                MakeCallback(&RoceDeviceDisposeTest::PacketTrace, this));
        }
        left->Send(Create<Packet>(100), right->GetAddress(), 0x0800);
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(
            m_callbacks,
            1u,
            "trace callback disposes device exactly once without later carrier access");
        Simulator::Destroy();
        m_device = nullptr;
    }

    uint32_t m_phase, m_callbacks{0};
    Ptr<RoceNetDevice> m_device;
};

class FabricSuspendReentrancyTest : public TestCase
{
  public:
    explicit FabricSuspendReentrancyTest(bool dwrr)
        : TestCase(std::string(dwrr ? "DWRR" : "SP") +
                   " generic output suspension during selection and capacity query"),
          m_dwrr(dwrr)
    {
    }

  private:
    bool Capacity(uint32_t)
    {
        if (m_suspendDuringCapacity)
        {
            m_suspendDuringCapacity = false;
            m_allocator->SuspendOutput(0);
        }
        return true;
    }

    bool Limited(Ptr<UbIngressQueue>)
    {
        if (m_suspendDuringSelection)
        {
            m_suspendDuringSelection = false;
            m_allocator->SuspendOutput(0);
        }
        return false;
    }

    bool Enqueue(uint32_t, uint32_t, Ptr<Packet>)
    {
        ++m_enqueues;
        return true;
    }

    void Commit(Ptr<UbIngressQueue>, uint32_t, uint32_t, Ptr<Packet>, uint32_t)
    {
        ++m_commits;
    }

    bool HasQueued()
    {
        if (m_suspendDuringFinish)
        {
            m_suspendDuringFinish = false;
            m_allocator->SuspendOutput(0);
            return true;
        }
        return false;
    }
    void Finish() { ++m_finishCalls; }

    void TriggerAndCheckSuspended(bool duringSelection)
    {
        m_suspendDuringSelection = duringSelection;
        m_suspendDuringCapacity = !duringSelection;
        m_output->TriggerAllocator();
        Simulator::Stop(NanoSeconds(10));
        Simulator::Run();
        auto queue = *m_fabric->FindVoq(m_fabric->BuildVoqGroupKey(0, 1), 0);
        NS_TEST_ASSERT_MSG_EQ(m_allocator->IsOutputSuspended(0),
                              true,
                              "reentrant callback suspends the output");
        NS_TEST_ASSERT_MSG_EQ(m_enqueues, 0u, "suspended grant does not enqueue");
        NS_TEST_ASSERT_MSG_EQ(m_commits, 0u, "suspended grant does not commit");
        NS_TEST_ASSERT_MSG_EQ(queue->GetPacketCount(), 1u, "suspended grant retains its VOQ head");
        NS_TEST_ASSERT_MSG_EQ(m_allocator->GetPendingEventCountForTest(),
                              0u,
                              "suspended output leaves no allocation event");
    }

    void DoRun() override
    {
        Config::Reset();
        m_allocator = m_dwrr ? Ptr<UbSwitchAllocator>(CreateObject<UbDwrrAllocator>())
                             : Ptr<UbSwitchAllocator>(CreateObject<UbRoundRobinAllocator>());
        m_allocator->SetNodeId(0);
        m_allocator->InitForFabric(1, 2);
        m_fabric = CreateObject<UbSwitchFabric>();
        m_fabric->ConfigureVoqs(1, 2);
        m_output = CreateObject<UbSwitchOutput>();
        m_output->Configure(0,
                            2,
                            MakeCallback(&FabricSuspendReentrancyTest::Capacity, this),
                            MakeCallback(&FabricSuspendReentrancyTest::Limited, this),
                            MakeCallback(&FabricSuspendReentrancyTest::Enqueue, this),
                            MakeCallback(&FabricSuspendReentrancyTest::Commit, this),
                            MakeCallback(&FabricSuspendReentrancyTest::HasQueued, this),
                            MakeCallback(&FabricSuspendReentrancyTest::Finish, this));
        m_output->SetAllocator(m_allocator);
        auto queue = m_fabric->GetOrCreateVoq(0, 1, 0, m_allocator);
        queue->Push(Create<Packet>(64), 64);

        TriggerAndCheckSuspended(true);
        m_allocator->SetEgressStatus(0, true);
        TriggerAndCheckSuspended(false);
        m_allocator->SetEgressStatus(0, true);
        m_suspendDuringFinish = true;
        m_output->TriggerAllocator();
        Simulator::Stop(NanoSeconds(10));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_commits, 1u, "resumed output commits the retained packet once");
        NS_TEST_ASSERT_MSG_EQ(queue->GetPacketCount(), 0u, "resumed output drains the VOQ");
        NS_TEST_ASSERT_MSG_EQ(m_allocator->IsOutputSuspended(0),
                              true,
                              "finish query suspends output after packet commit");
        NS_TEST_ASSERT_MSG_EQ(m_finishCalls,
                              0u,
                              "suspended output does not receive a transmission notification");
        m_allocator->Dispose();
        m_output->Dispose();
        m_fabric->Dispose();
        m_output = nullptr;
        m_fabric = nullptr;
        m_allocator = nullptr;
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_dwrr;
    bool m_suspendDuringSelection{false};
    bool m_suspendDuringCapacity{false};
    bool m_suspendDuringFinish{false};
    uint32_t m_enqueues{0};
    uint32_t m_commits{0};
    uint32_t m_finishCalls{0};
    Ptr<UbSwitchAllocator> m_allocator;
    Ptr<UbSwitchOutput> m_output;
    Ptr<UbSwitchFabric> m_fabric;
};

class FabricDwrrBurstSuspendTest : public TestCase
{
  public:
    FabricDwrrBurstSuspendTest()
        : TestCase("DWRR generic output suspension after a committed burst packet")
    {
    }

  private:
    bool Capacity(uint32_t)
    {
        if (m_rejectCapacity)
        {
            m_rejectCapacity = false;
            return false;
        }
        return true;
    }

    bool Limited(Ptr<UbIngressQueue>)
    {
        if (m_commits > 0 && !m_suspended)
        {
            m_suspended = true;
            m_allocator->SuspendOutput(0);
        }
        return false;
    }

    bool Enqueue(uint32_t input, uint32_t trafficClass, Ptr<Packet>)
    {
        m_inputs.push_back(input);
        m_classes.push_back(trafficClass);
        return true;
    }

    void Commit(Ptr<UbIngressQueue>, uint32_t, uint32_t, Ptr<Packet>, uint32_t)
    {
        ++m_commits;
    }

    bool HasQueued() { return false; }
    void Finish() {}

    void DoRun() override
    {
        Config::Reset();
        m_allocator = CreateObject<UbDwrrAllocator>();
        m_allocator->SetNodeId(0);
        m_allocator->InitForFabric(3, 3);
        DynamicCast<UbDwrrAllocator>(m_allocator)->SetQuantum(1, 256);
        DynamicCast<UbDwrrAllocator>(m_allocator)->SetQuantum(2, 64);
        m_fabric = CreateObject<UbSwitchFabric>();
        m_fabric->ConfigureVoqs(3, 3);
        m_output = CreateObject<UbSwitchOutput>();
        m_output->Configure(0,
                            3,
                            MakeCallback(&FabricDwrrBurstSuspendTest::Capacity, this),
                            MakeCallback(&FabricDwrrBurstSuspendTest::Limited, this),
                            MakeCallback(&FabricDwrrBurstSuspendTest::Enqueue, this),
                            MakeCallback(&FabricDwrrBurstSuspendTest::Commit, this),
                            MakeCallback(&FabricDwrrBurstSuspendTest::HasQueued, this),
                            MakeCallback(&FabricDwrrBurstSuspendTest::Finish, this));
        m_output->SetAllocator(m_allocator);
        auto first = m_fabric->GetOrCreateVoq(0, 1, 0, m_allocator);
        auto second = m_fabric->GetOrCreateVoq(0, 1, 1, m_allocator);
        auto competingClass = m_fabric->GetOrCreateVoq(0, 2, 2, m_allocator);
        first->Push(Create<Packet>(64), 64);
        for (uint32_t i = 0; i < 5; ++i)
        {
            second->Push(Create<Packet>(64), 64);
            competingClass->Push(Create<Packet>(64), 64);
        }

        m_output->TriggerAllocator();
        Simulator::Stop(NanoSeconds(10));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_commits, 1u, "first burst packet commits before reentrant suspend");
        NS_TEST_ASSERT_MSG_EQ(m_suspended, true, "source eligibility suspends the output mid-burst");
        NS_TEST_ASSERT_MSG_EQ(second->GetPacketCount(), 5u, "second source remains queued");
        NS_TEST_ASSERT_MSG_EQ(m_allocator->GetPendingEventCountForTest(),
                              0u,
                              "mid-burst suspension cancels the allocation event");

        m_allocator->SetEgressStatus(0, true);
        m_rejectCapacity = true;
        m_output->TriggerAllocator();
        Simulator::Stop(NanoSeconds(10));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_commits, 1u, "capacity rejection leaves resumed deficit untouched");
        NS_TEST_ASSERT_MSG_EQ(second->GetPacketCount(), 5u, "rejected resume retains the source FIFO");

        m_output->TriggerAllocator();
        Simulator::Stop(NanoSeconds(10));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_commits, 4u, "resumed burst spends only its retained quantum");
        NS_TEST_ASSERT_MSG_EQ((m_classes == std::vector<uint32_t>{1, 1, 1, 1}),
                              true,
                              "resumed DWRR grant finishes before another traffic class");
        NS_TEST_ASSERT_MSG_EQ((m_inputs == std::vector<uint32_t>{0, 1, 1, 1}),
                              true,
                              "resumed burst preserves source order");
        NS_TEST_ASSERT_MSG_EQ(second->GetPacketCount(), 2u, "resumed burst retains bytes beyond quantum");
        NS_TEST_ASSERT_MSG_EQ(competingClass->GetPacketCount(),
                              5u,
                              "another class waits until the interrupted grant is spent");
        m_allocator->Dispose();
        m_output->Dispose();
        m_fabric->Dispose();
        m_output = nullptr;
        m_fabric = nullptr;
        m_allocator = nullptr;
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_suspended{false};
    bool m_rejectCapacity{false};
    uint32_t m_commits{0};
    std::vector<uint32_t> m_inputs;
    std::vector<uint32_t> m_classes;
    Ptr<UbDwrrAllocator> m_allocator;
    Ptr<UbSwitchOutput> m_output;
    Ptr<UbSwitchFabric> m_fabric;
};

class RoceSwitchFabricSuite : public TestSuite
{
  public:
    RoceSwitchFabricSuite()
        : TestSuite("roce-switch-fabric", Type::UNIT)
    {
        AddTestCase(new FabricProcessingTransferTest(false), TestCase::Duration::QUICK);
        AddTestCase(new FabricProcessingTransferTest(true), TestCase::Duration::QUICK);
        for (bool dwrr : {false, true})
        {
            AddTestCase(new FabricSuspendReentrancyTest(dwrr), TestCase::Duration::QUICK);
            for (bool delayed : {false, true})
            {
                AddTestCase(new FabricAllocatorTest(dwrr, delayed), TestCase::Duration::QUICK);
            }
        }
        AddTestCase(new FabricDwrrBurstSuspendTest(), TestCase::Duration::QUICK);
        for (uint32_t phase = 0; phase < 7; ++phase)
        {
            AddTestCase(new FabricDisposeTest(phase), TestCase::Duration::QUICK);
        }
        AddTestCase(new RoceFabricNetworkTest(), TestCase::Duration::QUICK);
        AddTestCase(new RoceIsolationTest(), TestCase::Duration::QUICK);
        for (uint32_t phase = 0; phase < 4; ++phase)
        {
            AddTestCase(new RoceDeviceDisposeTest(phase), TestCase::Duration::QUICK);
        }
    }
} g_roceSwitchFabricSuite;
} // namespace
