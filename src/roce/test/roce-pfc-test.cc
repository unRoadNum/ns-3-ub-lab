// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/boolean.h"
#include "ns3/config.h"
#include "ns3/ethernet-header.h"
#include "ns3/ipv4-header.h"
#include "ns3/roce-network-helper.h"
#include "ns3/roce-pfc-header.h"
#include "ns3/string.h"
#include "ns3/test.h"
#include "ns3/uinteger.h"

#include <algorithm>
#include <array>
#include <vector>

using namespace ns3;

namespace
{
class RocePfcConfigurationTest : public TestCase
{
  public:
    RocePfcConfigurationTest()
        : TestCase("Ethernet PFC is opt-in on each link port")
    {
    }

  private:
    void DoRun() override
    {
        auto port = CreateObject<RoceNetDevice>();
        BooleanValue enabled;
        const bool supported = port->GetAttributeFailSafe("PfcEnabled", enabled);
        NS_TEST_ASSERT_MSG_EQ(supported, true, "PFC receive must be configurable");
        if (supported)
        {
            NS_TEST_ASSERT_MSG_EQ(enabled.Get(), false, "default behavior is unchanged");
            NS_TEST_ASSERT_MSG_EQ(port->SetAttributeFailSafe("PfcEnabled", BooleanValue(true)),
                                  true,
                                  "enable the link PFC receiver");
        }
        port->Dispose();
        Simulator::Destroy();
        Config::Reset();
    }
};

class RocePfcQueueTest : public TestCase
{
  public:
    RocePfcQueueTest()
        : TestCase("shared egress skips paused classes and preserves retained FIFO")
    {
    }

  private:
    void DoRun() override
    {
        auto queue = CreateObject<UbEgressQueue>();
        auto a = Create<Packet>(20), b = Create<Packet>(30), c = Create<Packet>(40);
        queue->DoEnqueue({0, 0, a}, false);
        queue->DoEnqueue({0, 7, b}, false);
        queue->DoEnqueue({0, 0, c}, false);
        auto blocked = queue->DequeueEligible(0, false);
        NS_TEST_ASSERT_MSG_EQ(std::get<2>(blocked), nullptr, "paused is retained, never dropped");
        NS_TEST_ASSERT_MSG_EQ(queue->GetCurrentBytes(), 90u, "no bytes released for backpressure");
        auto eligible = queue->DequeueEligible(1 << 7, false);
        NS_TEST_ASSERT_MSG_EQ(std::get<2>(eligible), b, "unpaused class bypasses paused head");
        NS_TEST_ASSERT_MSG_EQ(queue->GetCurrentBytes(), 60u, "only selected frame released");
        NS_TEST_ASSERT_MSG_EQ(std::get<2>(queue->DoDequeue(false)),
                              a,
                              "oldest paused item retained");
        NS_TEST_ASSERT_MSG_EQ(std::get<2>(queue->DoDequeue(false)), c, "same-class FIFO retained");
        NS_TEST_ASSERT_MSG_EQ(queue->GetCurrentBytes(), 0u, "drained accounting");
        queue->Dispose();
        Simulator::Destroy();
    }
};

class RocePfcPortTest : public TestCase
{
  public:
    RocePfcPortTest()
        : TestCase("PFC priority zero pauses for one 512-bit quantum after wire arrival")
    {
    }

  private:
    void State(uint8_t priority, uint16_t quanta, Time deadline)
    {
        NS_TEST_ASSERT_MSG_EQ(priority, 0u, "only enabled class is touched");
        m_quanta.push_back(quanta);
        m_deadlines.push_back(deadline);
    }

    void Tx(Ptr<const Packet> frame)
    {
        std::array<uint8_t, 34> bytes{};
        frame->CopyData(bytes.data(), bytes.size());
        NS_TEST_ASSERT_MSG_EQ(frame->GetSize(), 64u, "minimum MAC Control frame including FCS");
        const std::array<uint8_t, 6> destination{1, 0x80, 0xc2, 0, 0, 1};
        NS_TEST_ASSERT_MSG_EQ(std::equal(destination.begin(), destination.end(), bytes.begin()),
                              true,
                              "IEEE reserved link-local MAC");
        NS_TEST_ASSERT_MSG_EQ(bytes[12], 0x88u, "MAC Control EtherType high byte");
        NS_TEST_ASSERT_MSG_EQ(bytes[13], 0x08u, "MAC Control EtherType low byte");
        NS_TEST_ASSERT_MSG_EQ(bytes[14], 1u, "PFC opcode high byte");
        NS_TEST_ASSERT_MSG_EQ(bytes[15], 1u, "PFC opcode low byte");
        NS_TEST_ASSERT_MSG_EQ(bytes[16], 0u, "reserved enable octet is zero");
        NS_TEST_ASSERT_MSG_EQ(bytes[17], 1u, "enable priority zero");
        NS_TEST_ASSERT_MSG_EQ(bytes[18], 0u, "quanta is network-order u16");
        NS_TEST_ASSERT_MSG_EQ(bytes[19], 1u, "one quantum");
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>();
        auto pa = helper.AddPort(a, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto pb = helper.AddPort(b, Mac48Address::Allocate(), DataRate("8Gbps"));
        helper.Connect(pa, pb, NanoSeconds(5));
        pa->SetAttribute("PfcEnabled", BooleanValue(true));
        pb->SetAttribute("PfcEnabled", BooleanValue(true));
        pa->TraceConnectWithoutContext("PfcState", MakeCallback(&RocePfcPortTest::State, this));
        pb->TraceConnectWithoutContext("PhyTxBegin", MakeCallback(&RocePfcPortTest::Tx, this));
        std::array<uint16_t, 8> quanta{};
        quanta[0] = 1;
        NS_TEST_ASSERT_MSG_EQ(pb->SendPfc(1, quanta), true, "real link control enqueue");
        Simulator::Schedule(NanoSeconds(76), [this, pa]() {
            NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(0),
                                  false,
                                  "not effective before full arrival");
        });
        Simulator::Schedule(NanoSeconds(78), [this, pa, pb]() {
            NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(0),
                                  true,
                                  "priority zero paused at receiver");
            NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(7), false, "other priority unaffected");
            NS_TEST_ASSERT_MSG_EQ(
                pa->SendWithPriority(Create<Packet>(46), pb->GetAddress(), 0x0800, 0),
                false,
                "new paused data is backpressured");
            NS_TEST_ASSERT_MSG_EQ(
                pa->SendWithPriority(Create<Packet>(46), pb->GetAddress(), 0x0800, 7),
                true,
                "other class progresses");
        });
        Simulator::Schedule(NanoSeconds(142), [this, pa, pb]() {
            NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(0),
                                  false,
                                  "expiry resumes without a resume frame");
            NS_TEST_ASSERT_MSG_EQ(
                pa->SendWithPriority(Create<Packet>(46), pb->GetAddress(), 0x0800, 0),
                true,
                "new data accepted after expiry");
        });
        Simulator::Stop(NanoSeconds(400));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_quanta.size(), 2u, "pause and expiry are observable");
        if (m_deadlines.size() == 2)
        {
            NS_TEST_ASSERT_MSG_EQ(m_deadlines.front(),
                                  NanoSeconds(141),
                                  "77ns arrival plus 64ns pause");
            NS_TEST_ASSERT_MSG_EQ(m_deadlines.back(),
                                  NanoSeconds(141),
                                  "expiry at recorded deadline");
        }
        Simulator::Destroy();
        Config::Reset();
    }

    std::vector<uint16_t> m_quanta;
    std::vector<Time> m_deadlines;
};

enum class PfcHeadroom
{
    SUFFICIENT,
    TRANSIENT_LOSS,
    PERSISTENT_LOSS
};

class RocePfcSwitchTest : public TestCase
{
  public:
    RocePfcSwitchTest(bool dwrr,
                      PfcHeadroom headroom = PfcHeadroom::SUFFICIENT,
                      std::string policy = "FIXED")
        : TestCase(std::string(dwrr ? "DWRR" : "SP") + " " + policy + " PFC incast " +
                   (headroom == PfcHeadroom::SUFFICIENT ? "drains with threshold pause and resume"
                    : headroom == PfcHeadroom::TRANSIENT_LOSS
                        ? "recovers transient headroom loss with RC"
                        : "reports retry exhaustion under persistent loss")),
          m_dwrr(dwrr),
          m_smallHeadroom(headroom != PfcHeadroom::SUFFICIENT),
          m_persistentLoss(headroom == PfcHeadroom::PERSISTENT_LOSS),
          m_policy(policy)
    {
    }

  private:
    void State(uint8_t priority, uint16_t quanta, Time)
    {
        NS_TEST_ASSERT_MSG_EQ(priority, 0u, "incast protects Ethernet priority zero");
        if (quanta)
        {
            ++m_pauses;
        }
        else
        {
            ++m_resumes;
        }
    }

    void Drop(Ptr<const Packet>, uint32_t reason)
    {
        NS_TEST_ASSERT_MSG_EQ(reason, 4u, "only headroom admission loss is expected");
        ++m_drops;
    }

    void Complete(const RoceCompletion& completion)
    {
        if (m_persistentLoss)
        {
            NS_TEST_ASSERT_MSG_EQ(static_cast<int>(completion.status),
                                  static_cast<int>(RoceCompletionStatus::RETRY_EXHAUSTED),
                                  "persistent loss terminates with retry exhaustion");
            ++m_failed;
            return;
        }
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(completion.status),
                              static_cast<int>(RoceCompletionStatus::SUCCESS),
                              "RC succeeds");
        ++m_completed;
    }

    void DoRun() override
    {
        Config::Reset();
        Config::SetDefault("ns3::UbQueueManager::ReservePerQueueBytes", UintegerValue(0));
        Config::SetDefault("ns3::UbQueueManager::SharedPoolBytes", UintegerValue(0));
        Config::SetDefault("ns3::UbQueueManager::HeadroomPerPortBytes",
                           UintegerValue(m_smallHeadroom ? 256 : 65536));
        Config::SetDefault("ns3::RoceSwitch::VlScheduler", StringValue(m_dwrr ? "DWRR" : "SP"));
        RoceNetworkHelper helper;
        auto n = CreateObject<Node>(), target = CreateObject<Node>();
        std::vector<Ptr<RoceNetDevice>> sourcePorts, inputPorts;
        std::vector<Ptr<RoceTransportService>> senders;
        std::vector<Ptr<Node>> sources;
        for (uint32_t i = 0; i < 2; ++i)
        {
            auto node = CreateObject<Node>();
            sources.push_back(node);
            auto p = helper.AddPort(node, Mac48Address::Allocate(), DataRate("8Gbps"));
            auto in = helper.AddPort(n, Mac48Address::Allocate(), DataRate("8Gbps"));
            helper.Connect(p, in, NanoSeconds(200));
            p->SetAttribute("PfcEnabled", BooleanValue(true));
            p->TraceConnectWithoutContext("PfcState",
                                          MakeCallback(&RocePfcSwitchTest::State, this));
            sourcePorts.push_back(p);
            inputPorts.push_back(in);
        }
        auto output = helper.AddPort(n, Mac48Address::Allocate(), DataRate("1Gbps"));
        auto sink = helper.AddPort(target, Mac48Address::Allocate(), DataRate("1Gbps"));
        helper.Connect(output, sink, NanoSeconds(200));
        output->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(300));
        auto sw = helper.InstallSwitch(n);
        const bool supported = sw->SetAttributeFailSafe("PfcEnabled", BooleanValue(true));
        NS_TEST_ASSERT_MSG_EQ(supported, true, "switch automatically emits PFC on congestion");
        if (!supported)
        {
            Simulator::Destroy();
            Config::Reset();
            return;
        }
        sw->SetAttribute("PfcMode", StringValue(m_policy));
        sw->SetAttribute("PfcXoffBytes", UintegerValue(m_smallHeadroom ? 200 : 300));
        sw->SetAttribute("PfcXonBytes", UintegerValue(150));
        sw->SetAttribute("PfcQuanta", UintegerValue(100));
        sw->SetAttribute("PfcRefreshInterval", TimeValue(MicroSeconds(2)));
        sw->TraceConnectWithoutContext("Drop", MakeCallback(&RocePfcSwitchTest::Drop, this));
        sw->AddRoute(Ipv4Address("10.0.0.3"),
                     output,
                     Mac48Address::ConvertFrom(sink->GetAddress()));
        auto rx = helper.InstallEndpoint(target,
                                         sink,
                                         Ipv4Address("10.0.0.3"),
                                         Mac48Address::ConvertFrom(output->GetAddress()));
        rx->SetAttribute("PathMtu", UintegerValue(128));
        for (uint32_t i = 0; i < 2; ++i)
        {
            Ipv4Address ip(i == 0 ? "10.0.0.1" : "10.0.0.2");
            sw->AddRoute(ip,
                         inputPorts[i],
                         Mac48Address::ConvertFrom(sourcePorts[i]->GetAddress()));
            auto tx =
                helper.InstallEndpoint(sources[i],
                                       sourcePorts[i],
                                       ip,
                                       Mac48Address::ConvertFrom(inputPorts[i]->GetAddress()));
            tx->SetAttribute("PathMtu", UintegerValue(128));
            tx->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(50)));
            // One-frame headroom can make only one new segment progress per replay.
            tx->SetAttribute("MaxRetries",
                             UintegerValue(m_smallHeadroom && !m_persistentLoss ? 64 : 3));
            tx->CreateQueuePair(3, 13 + i, Ipv4Address("10.0.0.3"));
            rx->CreateQueuePair(13 + i, 3, ip);
            tx->SetCompletionCallback(MakeCallback(&RocePfcSwitchTest::Complete, this));
            senders.push_back(tx);
            NS_TEST_ASSERT_MSG_EQ(tx->Write(3, i, 0, 0, Create<Packet>(2048)),
                                  true,
                                  "incast accepted");
        }
        if (m_smallHeadroom && !m_persistentLoss)
        {
            // Model a bounded downstream blockage. With one-frame ingress headroom,
            // permanent overload can repeatedly drop the same suffix on every replay.
            Simulator::Schedule(MicroSeconds(20), [output, sw]() {
                output->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(65536));
                sw->TxReady(output->GetIfIndex());
            });
        }
        Simulator::Stop(MilliSeconds(2));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(
            m_completed,
            (m_persistentLoss ? 0u : 2u),
            "finite observation distinguishes successful completion from failure");
        NS_TEST_ASSERT_MSG_EQ(m_failed,
                              (m_persistentLoss ? 2u : 0u),
                              "persistent loss has bounded failure evidence");
        NS_TEST_ASSERT_MSG_GT(m_pauses, 0u, "real downstream congestion pauses sources");
        NS_TEST_ASSERT_MSG_GT(m_resumes, 0u, "resume or expiry restores progress");
        if (m_smallHeadroom)
        {
            NS_TEST_ASSERT_MSG_GT(m_drops, 0u, "undersized headroom really drops frames");
        }
        else
        {
            NS_TEST_ASSERT_MSG_EQ(m_drops, 0u, "adequate headroom absorbs feedback flight");
        }
        NS_TEST_ASSERT_MSG_EQ(
            sw->GetQueueManager()->GetSwitchBufferOccupancy().total_buffered_bytes,
            0u,
            "all data accounting drains");
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_dwrr, m_smallHeadroom, m_persistentLoss;
    std::string m_policy;
    uint32_t m_failed{0};
    uint32_t m_pauses{0}, m_resumes{0}, m_drops{0}, m_completed{0};
};

class RocePfcResumeLossLink : public UbLink
{
  public:
    bool dropped{false};
    bool dropResume{false};

    bool TransmitPacket(Ptr<Packet> frame, Ptr<NetDevice> source, Time txTime) override
    {
        auto p = frame->Copy();
        EthernetHeader eth(false);
        p->RemoveHeader(eth);
        if (eth.GetLengthType() == RocePfcHeader::ETHER_TYPE && p->GetSize() >= 20)
        {
            RocePfcHeader pfc;
            p->RemoveHeader(pfc);
            if (dropResume && pfc.IsPfc() && pfc.enable == 0x80 && pfc.quanta[7] == 0)
            {
                dropped = true;
                return true; // Carrier fault after real port serialization/IFG charging.
            }
        }
        return UbLink::TransmitPacket(frame, source, txTime);
    }
};

class RocePfcTimerTest : public TestCase
{
  public:
    explicit RocePfcTimerTest(bool maxExpiry = false)
        : TestCase(maxExpiry ? "65535 quanta expires without a resume frame"
                             : "enable masks and refresh replace independent priority timers"),
          m_maxExpiry(maxExpiry)
    {
    }

  private:
    void State(uint8_t priority, uint16_t quanta, Time deadline)
    {
        m_updates.emplace_back(priority, quanta, deadline);
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>();
        auto pa = helper.AddPort(a, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto pb = helper.AddPort(b, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto link = CreateObject<RocePfcResumeLossLink>();
        link->dropResume = m_maxExpiry;
        link->SetAttribute("Delay", TimeValue(NanoSeconds(5)));
        pa->Attach(link);
        pb->Attach(link);
        pa->SetPfcEnabled(true);
        pb->SetPfcEnabled(true);
        pa->TraceConnectWithoutContext("PfcState", MakeCallback(&RocePfcTimerTest::State, this));
        std::array<uint16_t, 8> q{};
        q[0] = 10;
        q[7] = 65535;
        pb->SendPfc(m_maxExpiry ? 0x80 : 0x81, q);
        if (m_maxExpiry)
        {
            Simulator::Schedule(NanoSeconds(1000), [pb]() { pb->SendPfc(0x80, {}); });
            Simulator::Schedule(NanoSeconds(4194316), [this, pa]() {
                NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(7),
                                      true,
                                      "maximum 16-bit timer still active");
            });
            Simulator::Schedule(NanoSeconds(4194318), [this, pa]() {
                NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(7),
                                      false,
                                      "timer expires at 77+65535*64ns");
            });
            Simulator::Stop(MilliSeconds(5));
        }
        else
        {
            Simulator::Schedule(NanoSeconds(100), [pb]() {
                std::array<uint16_t, 8> q{};
                q[0] = 20;
                pb->SendPfc(1, q); // priority 7's zero quanta has a disabled enable bit.
            });
            Simulator::Schedule(NanoSeconds(300), [pb]() {
                pb->SendPfc(0, {}); // Entire enable vector disabled: no state change.
            });
            Simulator::Schedule(NanoSeconds(800), [this, pa]() {
                NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(0),
                                      true,
                                      "old 717ns expiry was canceled");
                NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(7),
                                      true,
                                      "disabled zero never resumes class 7");
            });
            Simulator::Schedule(NanoSeconds(900), [pb]() {
                std::array<uint16_t, 8> q{};
                q[0] = 1;
                pb->SendPfc(1, q); // Replaces 1457ns with 1041ns, not max(old,new).
            });
            Simulator::Schedule(NanoSeconds(1042), [this, pa]() {
                NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(0),
                                      false,
                                      "shorter refresh replaces prior deadline");
                NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(7),
                                      true,
                                      "independent class remains paused");
            });
            Simulator::Schedule(NanoSeconds(1200), [pb]() { pb->SendPfc(0x80, {}); });
            Simulator::Schedule(NanoSeconds(1278), [this, pa]() {
                NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(7),
                                      false,
                                      "enabled quanta zero resumes immediately");
            });
            Simulator::Stop(NanoSeconds(1600));
        }
        Simulator::Run();
        if (m_maxExpiry)
        {
            NS_TEST_ASSERT_MSG_EQ(link->dropped, true, "resume frame lost on actual carrier");
        }
        NS_TEST_ASSERT_MSG_EQ(m_updates.size(),
                              (m_maxExpiry ? 2u : 6u),
                              "no stale or masked timer callbacks");
        if (!m_updates.empty())
        {
            const auto expected = m_maxExpiry ? NanoSeconds(4194317) : NanoSeconds(717);
            NS_TEST_ASSERT_MSG_EQ(std::get<2>(m_updates.front()),
                                  expected,
                                  "independent worked timing example");
        }
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_maxExpiry;
    std::vector<std::tuple<uint8_t, uint16_t, Time>> m_updates;
};

class RocePfcInFlightTest : public TestCase
{
  public:
    RocePfcInFlightTest()
        : TestCase("in-flight frame finishes, queued classes and MAC Control share real wire time")
    {
    }

  private:
    void Tx(Ptr<const Packet> frame)
    {
        auto packet = frame->Copy();
        EthernetHeader eth(false);
        packet->RemoveHeader(eth);
        m_protocols.push_back(eth.GetLengthType());
        m_times.push_back(Simulator::Now());
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>();
        auto pa = helper.AddPort(a, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto pb = helper.AddPort(b, Mac48Address::Allocate(), DataRate("8Gbps"));
        helper.Connect(pa, pb, NanoSeconds(5));
        pa->SetPfcEnabled(true);
        pb->SetPfcEnabled(true);
        pa->TraceConnectWithoutContext("PhyTxBegin", MakeCallback(&RocePfcInFlightTest::Tx, this));
        // F=1000, busy=1020ns. Both later frames are accepted before pause arrival.
        pa->SendWithPriority(Create<Packet>(982), pb->GetAddress(), 0x800, 0);
        pa->SendWithPriority(Create<Packet>(46), pb->GetAddress(), 0x801, 0);
        pa->SendWithPriority(Create<Packet>(46), pb->GetAddress(), 0x802, 7);
        std::array<uint16_t, 8> q{};
        q[0] = 100;
        pb->SendPfc(1, q);
        Simulator::Schedule(NanoSeconds(100), [this, pa]() {
            NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(0),
                                  true,
                                  "pause arrives during initial frame");
            NS_TEST_ASSERT_MSG_EQ(pa->SendPfc(0, {}),
                                  true,
                                  "MAC Control enqueues while data is paused");
        });
        Simulator::Schedule(NanoSeconds(1400), [pb]() { pb->SendPfc(1, {}); });
        Simulator::Stop(NanoSeconds(1800));
        Simulator::Run();
        const std::vector<uint16_t> expected{0x800, 0x802, 0x8808, 0x801};
        const std::vector<Time> times{NanoSeconds(0),
                                      NanoSeconds(1020),
                                      NanoSeconds(1104),
                                      NanoSeconds(1477)};
        NS_TEST_ASSERT_MSG_EQ((m_protocols == expected),
                              true,
                              "no truncation, HOL bypass and retained frame resume");
        NS_TEST_ASSERT_MSG_EQ((m_times == times),
                              true,
                              "control waits for prior frame and consumes 84ns including IFG");
        NS_TEST_ASSERT_MSG_EQ(pa->GetEgressQueue()->GetCurrentBytes(),
                              0u,
                              "no accepted frame lost");
        Simulator::Destroy();
        Config::Reset();
    }

    std::vector<uint16_t> m_protocols;
    std::vector<Time> m_times;
};

class RocePfcCodecTest : public TestCase
{
  public:
    RocePfcCodecTest()
        : TestCase("PFC wire codec covers all priorities, reserved enable octet and unknown opcode")
    {
    }

  private:
    void DoRun() override
    {
        RocePfcHeader header;
        header.enable = 0xa5;
        header.quanta = {0, 1, 0xffff, 0x1234, 4, 5, 6, 0x789a};
        auto packet = Create<Packet>();
        packet->AddHeader(header);
        std::array<uint8_t, 20> bytes{};
        packet->CopyData(bytes.data(), bytes.size());
        const std::array<uint8_t, 20> expected{1,    1,    0, 0xa5, 0, 0, 0, 1, 0xff, 0xff,
                                               0x12, 0x34, 0, 4,    0, 5, 0, 6, 0x78, 0x9a};
        NS_TEST_ASSERT_MSG_EQ((bytes == expected),
                              true,
                              "final IEEE field order and network byte order");
        bytes[2] = 0xff; // Receiver ignores high reserved octet.
        auto raw = Create<Packet>(bytes.data(), bytes.size());
        RocePfcHeader decoded;
        raw->RemoveHeader(decoded);
        NS_TEST_ASSERT_MSG_EQ(decoded.IsPfc(), true, "valid opcode");
        NS_TEST_ASSERT_MSG_EQ(decoded.enable, 0xa5u, "reserved bits are ignored");
        NS_TEST_ASSERT_MSG_EQ((decoded.quanta == header.quanta),
                              true,
                              "all eight quanta always present");
        bytes[15] = 0x99;
        bytes[0] = 0;
        raw = Create<Packet>(bytes.data(), bytes.size());
        raw->RemoveHeader(decoded);
        NS_TEST_ASSERT_MSG_EQ(decoded.IsPfc(), false, "unknown opcode is not PFC");
    }
};

class RocePfcBidirectionalTest : public TestCase
{
  public:
    RocePfcBidirectionalTest()
        : TestCase("bidirectional sustained PFC stalls unsent work without RTO and resumes")
    {
    }

  private:
    void Tx(Ptr<const Packet> frame)
    {
        auto p = frame->Copy();
        EthernetHeader eth(false);
        p->RemoveHeader(eth);
        if (eth.GetLengthType() == 0x0800)
        {
            ++m_data;
        }
        else if (eth.GetLengthType() == 0x8808)
        {
            ++m_control;
        }
    }

    void Complete(const RoceCompletion& c)
    {
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(c.status),
                              static_cast<int>(RoceCompletionStatus::SUCCESS),
                              "both directions complete after release");
        ++m_completed;
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>();
        auto pa = helper.AddPort(a, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto pb = helper.AddPort(b, Mac48Address::Allocate(), DataRate("8Gbps"));
        helper.Connect(pa, pb, NanoSeconds(5));
        auto tx = helper.InstallEndpoint(a,
                                         pa,
                                         Ipv4Address("10.0.0.1"),
                                         Mac48Address::ConvertFrom(pb->GetAddress()));
        auto rx = helper.InstallEndpoint(b,
                                         pb,
                                         Ipv4Address("10.0.0.2"),
                                         Mac48Address::ConvertFrom(pa->GetAddress()));
        tx->CreateQueuePair(3, Ipv4Address("10.0.0.2"));
        rx->CreateQueuePair(3, Ipv4Address("10.0.0.1"));
        for (auto service : {tx, rx})
        {
            service->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(1)));
            service->SetCompletionCallback(MakeCallback(&RocePfcBidirectionalTest::Complete, this));
        }
        for (auto port : {pa, pb})
        {
            port->SetPfcEnabled(true);
            port->TraceConnectWithoutContext("PhyTxBegin",
                                             MakeCallback(&RocePfcBidirectionalTest::Tx, this));
        }
        for (uint32_t us = 0; us < 24; us += 2)
        {
            Simulator::Schedule(MicroSeconds(us), [pa, pb]() {
                std::array<uint16_t, 8> q{};
                q[0] = 100;
                pa->SendPfc(1, q);
                pb->SendPfc(1, q);
            });
        }
        Simulator::Schedule(NanoSeconds(500), [this, tx, rx]() {
            NS_TEST_ASSERT_MSG_EQ(tx->Write(3, 1, 0, 0, Create<Packet>(64)),
                                  true,
                                  "accepted requester work");
            NS_TEST_ASSERT_MSG_EQ(rx->Write(3, 2, 0, 0, Create<Packet>(64)),
                                  true,
                                  "accepted reverse work");
        });
        Simulator::Schedule(MicroSeconds(20), [this, pa, pb]() {
            NS_TEST_ASSERT_MSG_EQ(m_completed,
                                  0u,
                                  "finite observation classifies stalled, not completed or failed");
            NS_TEST_ASSERT_MSG_EQ(m_data, 0u, "first frames not submitted; no initial RTO exists");
            NS_TEST_ASSERT_MSG_GT(m_control, 10u, "MAC Control still crosses both paused links");
            NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(0) && pb->IsPriorityPaused(0),
                                  true,
                                  "both directions sustained");
        });
        Simulator::Schedule(MicroSeconds(25), [pa, pb]() {
            pa->SendPfc(1, {});
            pb->SendPfc(1, {});
        });
        Simulator::Stop(MicroSeconds(30));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_completed, 2u, "explicit unpause restores both operations");
        Simulator::Destroy();
        Config::Reset();
    }

    uint32_t m_data{0}, m_control{0}, m_completed{0};
};

class RocePfcLifecycleTest : public TestCase
{
  public:
    explicit RocePfcLifecycleTest(uint8_t phase)
        : TestCase("PFC synchronous disposal phase " + std::to_string(phase)),
          m_phase(phase)
    {
    }

  private:
    void Dispose()
    {
        ++m_callbacks;
        if (m_device)
        {
            m_device->Dispose();
            m_device = nullptr;
        }
    }

    void PacketTrace(Ptr<const Packet>)
    {
        Dispose();
    }

    void QueueTrace(Ptr<const Packet>, uint32_t)
    {
        Dispose();
    }

    void State(uint8_t, uint16_t quanta, Time)
    {
        if (m_phase == 0 || quanta == 0)
        {
            Dispose();
        }
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>();
        auto pa = helper.AddPort(a, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto pb = helper.AddPort(b, Mac48Address::Allocate(), DataRate("8Gbps"));
        helper.Connect(pa, pb, NanoSeconds(5));
        pa->SetPfcEnabled(true);
        pb->SetPfcEnabled(true);
        m_device = pa;
        if (m_phase == 0 || m_phase == 5)
        {
            pa->TraceConnectWithoutContext("PfcState",
                                           MakeCallback(&RocePfcLifecycleTest::State, this));
        }
        else if (m_phase < 3)
        {
            pa->GetEgressQueue()->TraceConnectWithoutContext(
                m_phase == 1 ? "UbEnqueue" : "UbDequeue",
                MakeCallback(&RocePfcLifecycleTest::QueueTrace, this));
        }
        else
        {
            pa->TraceConnectWithoutContext(m_phase == 3 ? "PhyTxBegin" : "PhyRxEnd",
                                           MakeCallback(&RocePfcLifecycleTest::PacketTrace, this));
        }
        if (m_phase == 0 || m_phase >= 4)
        {
            std::array<uint16_t, 8> q{};
            q[0] = 1;
            pb->SendPfc(1, q);
        }
        else
        {
            pa->SendPfc(1, {});
        }
        Simulator::Stop(MicroSeconds(10));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(
            m_callbacks,
            1u,
            "disposal cancels future callbacks and does not restart transmission");
        NS_TEST_ASSERT_MSG_EQ(pa->GetEgressQueue()->GetCurrentBytes(), 0u, "closed queue drained");
        Simulator::Destroy();
        Config::Reset();
    }

    uint8_t m_phase;
    uint32_t m_callbacks{0};
    Ptr<RoceNetDevice> m_device;
};

class RocePfcDequeueReentrancyTest : public TestCase
{
  public:
    RocePfcDequeueReentrancyTest()
        : TestCase("dequeue callback enqueues PFC without starting overlapping frames")
    {
    }

  private:
    void Dequeue(Ptr<const Packet>, uint32_t)
    {
        if (++m_dequeues == 1)
        {
            m_device->SendPfc(0, {});
        }
    }

    void Tx(Ptr<const Packet> frame)
    {
        auto packet = frame->Copy();
        EthernetHeader eth(false);
        packet->RemoveHeader(eth);
        m_protocols.push_back(eth.GetLengthType());
        m_times.push_back(Simulator::Now());
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>();
        m_device = helper.AddPort(a, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto peer = helper.AddPort(b, Mac48Address::Allocate(), DataRate("8Gbps"));
        helper.Connect(m_device, peer, NanoSeconds(5));
        m_device->SetPfcEnabled(true);
        m_device->GetEgressQueue()->TraceConnectWithoutContext(
            "UbDequeue",
            MakeCallback(&RocePfcDequeueReentrancyTest::Dequeue, this));
        m_device->TraceConnectWithoutContext("PhyTxBegin",
                                             MakeCallback(&RocePfcDequeueReentrancyTest::Tx, this));
        m_device->SendWithPriority(Create<Packet>(982), peer->GetAddress(), 0x800, 0);
        Simulator::Stop(NanoSeconds(1200));
        Simulator::Run();
        const std::vector<uint16_t> protocols{0x800, 0x8808};
        const std::vector<Time> times{NanoSeconds(0), NanoSeconds(1020)};
        NS_TEST_ASSERT_MSG_EQ((m_protocols == protocols),
                              true,
                              "first dequeued frame owns serialization");
        NS_TEST_ASSERT_MSG_EQ((m_times == times), true, "one shared physical transmitter");
        Simulator::Destroy();
        m_device = nullptr;
        Config::Reset();
    }

    Ptr<RoceNetDevice> m_device;
    uint32_t m_dequeues{0};
    std::vector<uint16_t> m_protocols;
    std::vector<Time> m_times;
};

class RocePfcReceiveFilterTest : public TestCase
{
  public:
    explicit RocePfcReceiveFilterTest(uint8_t mode)
        : TestCase("MAC Control receive filtering case " + std::to_string(mode)),
          m_mode(mode)
    {
    }

  private:
    bool Receive(Ptr<NetDevice>, Ptr<const Packet>, uint16_t, const Address&)
    {
        ++m_ipDeliveries;
        return true;
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>();
        auto pa = helper.AddPort(a, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto pb = helper.AddPort(b, Mac48Address::Allocate(), DataRate("8Gbps"));
        helper.Connect(pa, pb, NanoSeconds(5));
        pa->SetPfcEnabled(m_mode != 0);
        pa->SetReceiveCallback(MakeCallback(&RocePfcReceiveFilterTest::Receive, this));
        std::array<uint8_t, 20> raw{1, 1, 0xff, 0xff};
        for (uint8_t p = 0; p < 8; ++p)
        {
            raw[5 + 2 * p] = 10;
        }
        if (m_mode == 2)
        {
            raw[1] = 2;
        }
        pb->Send(Create<Packet>(raw.data(), raw.size()),
                 m_mode == 1 ? pa->GetAddress() : Mac48Address("01:80:c2:00:00:01"),
                 m_mode == 4 ? 0x0800 : 0x8808);
        Simulator::Schedule(NanoSeconds(100), [this, pa]() {
            for (uint8_t p = 0; p < 8; ++p)
            {
                NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(p),
                                      (m_mode == 3),
                                      "only enabled valid PFC updates all eight classes");
            }
        });
        Simulator::Stop(NanoSeconds(800));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_ipDeliveries,
                              (m_mode == 4 ? 1u : 0u),
                              "MAC Control never reaches IP forwarding");
        for (uint8_t p = 0; p < 8; ++p)
        {
            NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(p), false, "each enabled timer expires");
        }
        Simulator::Destroy();
        Config::Reset();
    }

    uint8_t m_mode;
    uint32_t m_ipDeliveries{0};
};

class RocePfcGrantTest : public TestCase
{
  public:
    explicit RocePfcGrantTest(bool dwrr)
        : TestCase(std::string(dwrr ? "DWRR" : "SP") +
                   " pause arriving after grant selection preserves other-class progress"),
          m_dwrr(dwrr)
    {
    }

  private:
    Ptr<Packet> Datagram(uint8_t dscp)
    {
        auto p = Create<Packet>(20);
        Ipv4Header ip;
        ip.SetDestination(Ipv4Address("10.0.0.2"));
        ip.SetSource(Ipv4Address("10.0.0.1"));
        ip.SetProtocol(17);
        ip.SetPayloadSize(20);
        ip.SetTtl(64);
        ip.SetTos(dscp << 2);
        p->AddHeader(ip);
        return p;
    }

    void Tx(Ptr<const Packet> frame)
    {
        auto p = frame->Copy();
        EthernetHeader eth(false);
        p->RemoveHeader(eth);
        if (eth.GetLengthType() != 0x0800)
        {
            return;
        }
        Ipv4Header ip;
        p->RemoveHeader(ip);
        m_classes.push_back(ip.GetTos() >> 2);
    }

    void DoRun() override
    {
        Config::Reset();
        Config::SetDefault("ns3::UbSwitchAllocator::AllocationTime", TimeValue(NanoSeconds(200)));
        Config::SetDefault("ns3::RoceSwitch::VlScheduler", StringValue(m_dwrr ? "DWRR" : "SP"));
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>(), n = CreateObject<Node>();
        auto pa = helper.AddPort(a, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto in = helper.AddPort(n, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto out = helper.AddPort(n, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto pb = helper.AddPort(b, Mac48Address::Allocate(), DataRate("8Gbps"));
        helper.Connect(pa, in, NanoSeconds(5));
        helper.Connect(out, pb, NanoSeconds(5));
        auto sw = helper.InstallSwitch(n);
        out->SetPfcEnabled(true);
        pb->SetPfcEnabled(true);
        sw->SetDscpPriority(7, 7);
        sw->AddRoute(Ipv4Address("10.0.0.2"), out, Mac48Address::ConvertFrom(pb->GetAddress()));
        out->TraceConnectWithoutContext("PhyTxBegin", MakeCallback(&RocePfcGrantTest::Tx, this));
        pa->SendWithPriority(Datagram(0), in->GetAddress(), 0x0800, 0);
        pa->SendWithPriority(Datagram(7), in->GetAddress(), 0x0800, 7);
        Simulator::Schedule(NanoSeconds(100), [pb]() {
            std::array<uint16_t, 8> q{};
            q[0] = 100;
            pb->SendPfc(1, q);
        });
        Simulator::Schedule(NanoSeconds(650), [this, out]() {
            NS_TEST_ASSERT_MSG_EQ(out->IsPriorityPaused(0),
                                  true,
                                  "pause arrived between selection and grant");
            NS_TEST_ASSERT_MSG_EQ(m_classes.size(),
                                  1u,
                                  "another class makes progress during pause");
            if (!m_classes.empty())
            {
                NS_TEST_ASSERT_MSG_EQ(m_classes.front(), 7u, "paused grant retained in VOQ");
            }
        });
        Simulator::Schedule(NanoSeconds(700), [pb]() { pb->SendPfc(1, {}); });
        Simulator::Stop(NanoSeconds(1500));
        Simulator::Run();
        const std::vector<uint8_t> expected{7, 0};
        NS_TEST_ASSERT_MSG_EQ((m_classes == expected),
                              true,
                              "retained selected frame resumes once");
        NS_TEST_ASSERT_MSG_EQ(
            sw->GetQueueManager()->GetSwitchBufferOccupancy().total_buffered_bytes,
            0u,
            "no grant accounting loss");
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_dwrr;
    std::vector<uint8_t> m_classes;
};

class RocePfcSwitchControlTest : public TestCase
{
  public:
    explicit RocePfcSwitchControlTest(uint8_t mode)
        : TestCase("switch PFC refresh and owner closure case " + std::to_string(mode)),
          m_mode(mode)
    {
    }

  private:
    void State(uint8_t p, uint16_t q, Time)
    {
        NS_TEST_ASSERT_MSG_EQ(p, 0u, "only occupied class is advertised");
        if (q)
        {
            ++m_pauses;
        }
        else
        {
            ++m_resumes;
        }
    }

    void Enqueue(Ptr<const Packet>, uint32_t)
    {
        if (m_mode == 2 && m_sw)
        {
            m_sw->Dispose();
        }
    }

    void Occupancy(uint32_t, uint32_t, uint64_t bytes)
    {
        if (m_mode == 3 && bytes == 0 && m_sw)
        {
            m_sw->Dispose();
        }
    }

    void DoRun() override
    {
        Config::Reset();
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>(), n = CreateObject<Node>();
        auto pa = helper.AddPort(a, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto in = helper.AddPort(n, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto out = helper.AddPort(n, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto pb = helper.AddPort(b, Mac48Address::Allocate(), DataRate("8Gbps"));
        helper.Connect(pa, in, NanoSeconds(5));
        helper.Connect(out, pb, NanoSeconds(5));
        m_sw = helper.InstallSwitch(n);
        m_sw->SetPfcEnabled(true);
        pa->SetPfcEnabled(true);
        m_sw->SetAttribute("PfcXoffBytes", UintegerValue(100));
        m_sw->SetAttribute("PfcXonBytes", UintegerValue(50));
        m_sw->SetAttribute("PfcQuanta", UintegerValue(100));
        m_sw->SetAttribute("PfcRefreshInterval", TimeValue(MicroSeconds(2)));
        m_sw->AddRoute(Ipv4Address("10.0.0.2"), out, Mac48Address::ConvertFrom(pb->GetAddress()));
        out->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(0));
        if (m_mode == 1)
        {
            in->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(0));
        }
        if (m_mode == 2)
        {
            in->GetEgressQueue()->TraceConnectWithoutContext(
                "UbEnqueue",
                MakeCallback(&RocePfcSwitchControlTest::Enqueue, this));
        }
        if (m_mode == 3)
        {
            m_sw->GetQueueManager()->TraceConnectWithoutContext(
                "IngressQueueOccupancyBytes",
                MakeCallback(&RocePfcSwitchControlTest::Occupancy, this));
        }
        pa->TraceConnectWithoutContext("PfcState",
                                       MakeCallback(&RocePfcSwitchControlTest::State, this));
        auto packet = Create<Packet>(100);
        Ipv4Header ip;
        ip.SetSource(Ipv4Address("10.0.0.1"));
        ip.SetDestination(Ipv4Address("10.0.0.2"));
        ip.SetTtl(64);
        ip.SetProtocol(17);
        ip.SetPayloadSize(100);
        packet->AddHeader(ip);
        pa->SendWithPriority(packet, in->GetAddress(), 0x0800, 0);
        if (m_mode == 1)
        {
            Simulator::Schedule(MicroSeconds(3), [this, pa]() {
                NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(0),
                                      false,
                                      "rejected control was not delivered");
            });
            Simulator::Schedule(MicroSeconds(5), [in]() {
                in->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(65536));
            });
        }
        if (m_mode != 2)
        {
            Simulator::Schedule(MicroSeconds(12), [this, pa]() {
                NS_TEST_ASSERT_MSG_GT(m_pauses,
                                      2u,
                                      "generator refreshes beyond initial 6.4us duration");
                NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(0),
                                      true,
                                      "refresh sustains a blocked ingress");
            });
            Simulator::Schedule(MicroSeconds(15), [this, out]() {
                out->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(65536));
                m_sw->TxReady(out->GetIfIndex());
            });
        }
        Simulator::Stop(MicroSeconds(25));
        Simulator::Run();
        if (m_mode == 2)
        {
            NS_TEST_ASSERT_MSG_EQ(m_pauses, 0u, "owner closes before control transmission begins");
        }
        else
        {
            NS_TEST_ASSERT_MSG_GT(m_resumes, 0u, "explicit resume or final expiry restores class");
        }
        NS_TEST_ASSERT_MSG_EQ(pa->IsPriorityPaused(0),
                              false,
                              "no stale pause survives shutdown/drain");
        if (m_mode >= 2)
        {
            NS_TEST_ASSERT_MSG_EQ(m_sw->GetQueueManager(),
                                  nullptr,
                                  "synchronous owner disposal completed");
        }
        else
        {
            NS_TEST_ASSERT_MSG_EQ(
                m_sw->GetQueueManager()->GetSwitchBufferOccupancy().total_buffered_bytes,
                0u,
                "released ingress accounting");
        }
        Simulator::Destroy();
        m_sw = nullptr;
        Config::Reset();
    }

    uint8_t m_mode;
    Ptr<RoceSwitch> m_sw;
    uint32_t m_pauses{0}, m_resumes{0};
};

class RocePfcSetterReentrancyTest : public TestCase
{
  public:
    RocePfcSetterReentrancyTest()
        : TestCase("reentrant PFC enable supersedes an older disable broadcast")
    {
    }

  private:
    void Tx(Ptr<const Packet>)
    {
        if (++m_reentries == 1)
        {
            m_switch->SetPfcEnabled(true);
        }
    }

    void DoRun() override
    {
        Config::Reset();
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>(), n = CreateObject<Node>();
        auto pa = helper.AddPort(a, Mac48Address::Allocate(), DataRate("1Gbps"));
        auto out = helper.AddPort(n, Mac48Address::Allocate(), DataRate("1Gbps"));
        auto in = helper.AddPort(n, Mac48Address::Allocate(), DataRate("8Gbps"));
        auto pb = helper.AddPort(b, Mac48Address::Allocate(), DataRate("8Gbps"));
        helper.Connect(pa, out, NanoSeconds(5));
        helper.Connect(in, pb, NanoSeconds(5));
        m_switch = helper.InstallSwitch(n);
        m_switch->SetPfcEnabled(true);
        pa->SetPfcEnabled(true);
        m_switch->AddRoute(Ipv4Address("10.0.0.1"),
                           out,
                           Mac48Address::ConvertFrom(pa->GetAddress()));
        for (uint32_t i = 0; i < 2; ++i)
        {
            auto p = Create<Packet>(1000);
            Ipv4Header ip;
            ip.SetSource(Ipv4Address("10.0.0.2"));
            ip.SetDestination(Ipv4Address("10.0.0.1"));
            ip.SetProtocol(17);
            ip.SetTtl(64);
            ip.SetPayloadSize(1000);
            p->AddHeader(ip);
            pb->SendWithPriority(p, in->GetAddress(), 0x0800, 0);
        }
        Simulator::Schedule(MicroSeconds(2), [pa]() {
            std::array<uint16_t, 8> q{};
            q[0] = 100;
            pa->SendPfc(1, q);
        });
        Simulator::Schedule(MicroSeconds(11), [this, out, in]() {
            NS_TEST_ASSERT_MSG_EQ(out->IsPriorityPaused(0),
                                  true,
                                  "an accepted backlog is waiting under pause");
            NS_TEST_ASSERT_MSG_GT(out->GetEgressPriorityBytes(0),
                                  0u,
                                  "accepted second frame remains queued");
            out->TraceConnectWithoutContext("PhyTxBegin",
                                            MakeCallback(&RocePfcSetterReentrancyTest::Tx, this));
            m_switch->SetPfcEnabled(false);
            NS_TEST_ASSERT_MSG_EQ(m_reentries,
                                  1u,
                                  "disable synchronously starts one retained frame");
            NS_TEST_ASSERT_MSG_EQ(m_switch->GetPfcEnabled(),
                                  true,
                                  "new reentrant request is authoritative");
            NS_TEST_ASSERT_MSG_EQ(out->GetPfcEnabled(),
                                  true,
                                  "first port matches new switch setting");
            NS_TEST_ASSERT_MSG_EQ(in->GetPfcEnabled(),
                                  true,
                                  "later port is not overwritten by stale disable");
        });
        Simulator::Stop(MicroSeconds(25));
        Simulator::Run();
        Simulator::Destroy();
        m_switch = nullptr;
        Config::Reset();
    }

    Ptr<RoceSwitch> m_switch;
    uint32_t m_reentries{0};
};

class RocePfcSuite : public TestSuite
{
  public:
    RocePfcSuite()
        : TestSuite("roce-pfc", Type::UNIT)
    {
        AddTestCase(new RocePfcSetterReentrancyTest(), TestCase::Duration::QUICK);
        for (uint8_t mode = 0; mode < 4; ++mode)
        {
            AddTestCase(new RocePfcSwitchControlTest(mode), TestCase::Duration::QUICK);
        }
        for (uint8_t mode = 0; mode < 5; ++mode)
        {
            AddTestCase(new RocePfcReceiveFilterTest(mode), TestCase::Duration::QUICK);
        }
        AddTestCase(new RocePfcGrantTest(false), TestCase::Duration::QUICK);
        AddTestCase(new RocePfcGrantTest(true), TestCase::Duration::QUICK);
        AddTestCase(new RocePfcDequeueReentrancyTest(), TestCase::Duration::QUICK);
        AddTestCase(new RocePfcBidirectionalTest(), TestCase::Duration::QUICK);
        for (uint8_t phase = 0; phase < 6; ++phase)
        {
            AddTestCase(new RocePfcLifecycleTest(phase), TestCase::Duration::QUICK);
        }
        AddTestCase(new RocePfcSwitchTest(false, PfcHeadroom::PERSISTENT_LOSS),
                    TestCase::Duration::QUICK);
        AddTestCase(new RocePfcSwitchTest(true, PfcHeadroom::PERSISTENT_LOSS),
                    TestCase::Duration::QUICK);
        for (auto policy : {"DYNAMIC", "DYNAMIC_PAPER"})
        {
            AddTestCase(new RocePfcSwitchTest(false, PfcHeadroom::SUFFICIENT, policy),
                        TestCase::Duration::QUICK);
            AddTestCase(new RocePfcSwitchTest(true, PfcHeadroom::SUFFICIENT, policy),
                        TestCase::Duration::QUICK);
        }
        AddTestCase(new RocePfcTimerTest(), TestCase::Duration::QUICK);
        AddTestCase(new RocePfcTimerTest(true), TestCase::Duration::QUICK);
        AddTestCase(new RocePfcInFlightTest(), TestCase::Duration::QUICK);
        AddTestCase(new RocePfcCodecTest(), TestCase::Duration::QUICK);
        AddTestCase(new RocePfcSwitchTest(true), TestCase::Duration::QUICK);
        AddTestCase(new RocePfcSwitchTest(false, PfcHeadroom::TRANSIENT_LOSS),
                    TestCase::Duration::QUICK);
        AddTestCase(new RocePfcSwitchTest(true, PfcHeadroom::TRANSIENT_LOSS),
                    TestCase::Duration::QUICK);
        AddTestCase(new RocePfcSwitchTest(false), TestCase::Duration::QUICK);
        AddTestCase(new RocePfcPortTest(), TestCase::Duration::QUICK);
        AddTestCase(new RocePfcQueueTest(), TestCase::Duration::QUICK);
        AddTestCase(new RocePfcConfigurationTest(), TestCase::Duration::QUICK);
    }
} g_rocePfcSuite;
} // namespace
