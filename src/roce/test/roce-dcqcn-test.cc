// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/boolean.h"
#include "ns3/config.h"
#include "ns3/dcqcn-rate.h"
#include "ns3/double.h"
#include "ns3/ethernet-header.h"
#include "ns3/integer.h"
#include "ns3/node.h"
#include "ns3/roce-network-helper.h"
#include "ns3/string.h"
#include "ns3/test.h"
#include "ns3/uinteger.h"

#include <array>
#include <map>
#include <vector>

using namespace ns3;

namespace
{
class DcqcnCalculationTest : public TestCase
{
  public:
    DcqcnCalculationTest()
        : TestCase("shared DCQCN cut, recovery, pacing and ECN boundaries")
    {
    }

  private:
    void DoRun() override
    {
        DcqcnRateState state;
        const DataRate line("100Gbps");
        state.Start(line, Seconds(0));
        state.PacketSent(1000, Seconds(0));
        NS_TEST_ASSERT_MSG_EQ(state.nextAvailableSendTime, NanoSeconds(80), "exact bit debt");
        state.Congestion(line, 1.0 / 256.0, Seconds(0));
        NS_TEST_ASSERT_MSG_EQ(state.currentRate.GetBitRate(),
                              50000000000ULL,
                              "alpha=1 halves rate");
        NS_TEST_ASSERT_MSG_EQ(state.targetRate.GetBitRate(),
                              line.GetBitRate(),
                              "prior rate target");
        NS_TEST_ASSERT_MSG_EQ(state.nextAvailableSendTime, NanoSeconds(160), "debt rescales");
        state.Recover(false, line, 5, DataRate("40Mbps"), DataRate("100Mbps"));
        NS_TEST_ASSERT_MSG_EQ(state.currentRate.GetBitRate(),
                              75000000000ULL,
                              "fast recovery average");
        state.DecayAlpha(0.25);
        NS_TEST_ASSERT_MSG_EQ(state.alpha, 0.75, "shared EWMA decay");
        NS_TEST_ASSERT_MSG_EQ(DcqcnMarkProbability(100, 100, 200, .1), 0., "at Kmin unmarked");
        NS_TEST_ASSERT_MSG_EQ_TOL(DcqcnMarkProbability(150, 100, 200, .1),
                                  .05,
                                  1e-12,
                                  "linear region");
        NS_TEST_ASSERT_MSG_EQ(DcqcnMarkProbability(200, 100, 200, .1), .1, "at Kmax Pmax");
        NS_TEST_ASSERT_MSG_EQ(DcqcnMarkProbability(201, 100, 200, 0.),
                              1.,
                              "above Kmax always marks");
        NS_TEST_ASSERT_MSG_EQ(DcqcnMarkProbability(101, 100, 100, 0.), 1., "collapsed thresholds");
    }
};

class RoceEcnTest : public TestCase
{
  public:
    explicit RoceEcnTest(uint8_t mode = 0)
        : TestCase(mode == 0   ? "RoCE switch marks ECT using the selected class VOQ and egress"
                   : mode == 1 ? "fixed ingress processing does not count as ECN backlog"
                               : "other traffic class backlog does not mark an empty class"),
          m_mode(mode)
    {
    }

  private:
    void Tx(Ptr<const Packet> frame)
    {
        auto packet = frame->Copy();
        EthernetHeader eth(false);
        packet->RemoveHeader(eth);
        Ipv4Header ip;
        packet->RemoveHeader(ip);
        if ((ip.GetTos() >> 2) == 3)
        {
            m_tos.push_back(ip.GetTos());
        }
    }

    void DoRun() override
    {
        Config::Reset();
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>(), n = CreateObject<Node>();
        auto pa = helper.AddPort(a,
                                 Mac48Address("00:00:00:00:00:01"),
                                 DataRate(m_mode == 1 ? "8Gbps" : "100Gbps"));
        auto sa = helper.AddPort(n,
                                 Mac48Address("00:00:00:00:00:02"),
                                 DataRate(m_mode == 1 ? "8Gbps" : "100Gbps"));
        auto sb = helper.AddPort(n, Mac48Address("00:00:00:00:00:03"), DataRate("8Gbps"));
        auto pb = helper.AddPort(b, Mac48Address("00:00:00:00:00:04"), DataRate("8Gbps"));
        helper.Connect(pa, sa, NanoSeconds(5));
        helper.Connect(sb, pb, NanoSeconds(5));
        auto sw = helper.InstallSwitch(n);
        const bool supported = sw->SetAttributeFailSafe("EcnEnabled", BooleanValue(true));
        NS_TEST_ASSERT_MSG_EQ(supported, true, "ECN must be configurable");
        if (!supported)
        {
            Simulator::Destroy();
            return;
        }
        sw->SetAttribute("KminBytes", UintegerValue(m_mode == 0 ? 0 : 150));
        sw->SetAttribute("KmaxBytes", UintegerValue(m_mode == 0 ? 1 : 151));
        if (m_mode == 1)
        {
            sw->SetAttribute("InPortProcessingDelay", TimeValue(MicroSeconds(10)));
        }
        sw->SetDscpPriority(3, m_mode == 2 ? 0 : 7);
        sw->SetDscpPriority(4, 7);
        sw->AddRoute(Ipv4Address("10.0.0.2"), sb, Mac48Address::ConvertFrom(pb->GetAddress()));
        sb->TraceConnectWithoutContext("PhyTxBegin", MakeCallback(&RoceEcnTest::Tx, this));
        if (m_mode == 2)
        {
            for (uint32_t i = 0; i < 12; ++i)
            {
                auto packet = Create<Packet>(1000);
                Ipv4Header ip;
                ip.SetSource(Ipv4Address("10.0.0.1"));
                ip.SetDestination(Ipv4Address("10.0.0.2"));
                ip.SetTtl(64);
                ip.SetProtocol(17);
                ip.SetPayloadSize(1000);
                ip.SetTos(4 << 2);
                packet->AddHeader(ip);
                pa->Send(packet, sa->GetAddress(), 0x0800);
            }
            Simulator::Schedule(NanoSeconds(1100),
                                [this, sw]() { m_otherBytes = sw->GetOutputPriorityBytes(1, 7); });
        }
        for (uint8_t ecn = m_mode == 2 ? 2 : 0; ecn < (m_mode == 2 ? 3 : 4); ++ecn)
        {
            auto packet = Create<Packet>(100);
            Ipv4Header ip;
            ip.SetSource(Ipv4Address("10.0.0.1"));
            ip.SetDestination(Ipv4Address("10.0.0.2"));
            ip.SetTtl(64);
            ip.SetProtocol(17);
            ip.SetPayloadSize(100);
            ip.SetTos((3 << 2) | ecn);
            packet->AddHeader(ip);
            NS_TEST_ASSERT_MSG_EQ(pa->Send(packet, sa->GetAddress(), 0x0800), true, "wire submit");
        }
        Simulator::Stop(MicroSeconds(30));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_tos.size(), (m_mode == 2 ? 1u : 4u), "all packets forwarded");
        const std::vector<uint8_t> expected = m_mode == 0   ? std::vector<uint8_t>{12, 15, 15, 15}
                                              : m_mode == 1 ? std::vector<uint8_t>{12, 13, 14, 15}
                                                            : std::vector<uint8_t>{14};
        if (m_mode == 2)
        {
            NS_TEST_ASSERT_MSG_GT(m_otherBytes, 150u, "real other-class egress backlog");
        }
        NS_TEST_ASSERT_MSG_EQ((m_tos == expected),
                              true,
                              "DSCP preserved; non-ECT unchanged, ECT marked");
        NS_TEST_ASSERT_MSG_EQ(sw->GetOutputPriorityBytes(1, 7), 0u, "all frame bytes released");
        Simulator::Destroy();
        Config::Reset();
    }

    uint8_t m_mode;
    uint64_t m_otherBytes{0};
    std::vector<uint8_t> m_tos;
};

class RoceCnpTest : public TestCase
{
  public:
    RoceCnpTest()
        : TestCase("CE produces an independent normative CNP and cuts only its QP")
    {
    }

  private:
    void Tx(Ptr<const Packet> frame)
    {
        auto packet = frame->Copy();
        EthernetHeader eth(false);
        packet->RemoveHeader(eth);
        Ipv4Header ip;
        UdpHeader udp;
        if (!DecodeRoceDatagram(packet, ip, udp))
        {
            return;
        }
        RoceBthHeader bth;
        packet->RemoveHeader(bth);
        if (bth.GetOpcode() != 0x81)
        {
            return;
        }
        ++m_cnp;
        NS_TEST_ASSERT_MSG_EQ(frame->GetSize(), 78u, "Figure361 complete IPv4 CNP frame");
        NS_TEST_ASSERT_MSG_EQ(ip.GetPayloadSize(), 40u, "UDP length includes ICRC");
        NS_TEST_ASSERT_MSG_EQ(bth.GetDestinationQp(), 3u, "feedback uses peer QPN");
        NS_TEST_ASSERT_MSG_EQ(bth.GetPsn(), 0u, "CNP has no RC PSN identity");
        NS_TEST_ASSERT_MSG_EQ(bth.GetPadCount(), 0u, "16B reserved is aligned");
        NS_TEST_ASSERT_MSG_EQ((ip.GetTos() & 3), 0u, "control feedback is not ECT");
        std::array<uint8_t, 16> reserved{};
        packet->CopyData(reserved.data(), reserved.size());
        const std::array<uint8_t, 16> zero{};
        NS_TEST_ASSERT_MSG_EQ((reserved == zero), true, "CNP reserved bytes transmitted zero");
        m_cnpTx = Simulator::Now();
    }

    void Rate(uint32_t qpn, double, uint64_t rate, uint64_t)
    {
        NS_TEST_ASSERT_MSG_EQ(qpn, 3u, "QP4 shares endpoint/class but receives no feedback");
        if (rate < 8000000000ULL)
        {
            ++m_cuts;
            m_cutTime = Simulator::Now();
        }
    }

    void Complete(const RoceCompletion& completion)
    {
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(completion.status),
                              static_cast<int>(RoceCompletionStatus::SUCCESS),
                              "RC still completes");
        ++m_completed;
    }

    void DoRun() override
    {
        Config::Reset();
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>(), n = CreateObject<Node>();
        auto pa = helper.AddPort(a, Mac48Address("00:00:00:00:00:01"), DataRate("8Gbps"));
        auto sa = helper.AddPort(n, Mac48Address("00:00:00:00:00:02"), DataRate("8Gbps"));
        auto sb = helper.AddPort(n, Mac48Address("00:00:00:00:00:03"), DataRate("8Gbps"));
        auto pb = helper.AddPort(b, Mac48Address("00:00:00:00:00:04"), DataRate("8Gbps"));
        helper.Connect(pa, sa, NanoSeconds(50));
        helper.Connect(sb, pb, NanoSeconds(50));
        auto sw = helper.InstallSwitch(n);
        sw->SetAttribute("EcnEnabled", BooleanValue(true));
        sw->SetAttribute("KminBytes", UintegerValue(0));
        sw->SetAttribute("KmaxBytes", UintegerValue(1));
        sw->AddRoute(Ipv4Address("10.0.0.1"), sa, Mac48Address::ConvertFrom(pa->GetAddress()));
        sw->AddRoute(Ipv4Address("10.0.0.2"), sb, Mac48Address::ConvertFrom(pb->GetAddress()));
        auto tx = helper.InstallEndpoint(a,
                                         pa,
                                         Ipv4Address("10.0.0.1"),
                                         Mac48Address::ConvertFrom(sa->GetAddress()));
        auto rx = helper.InstallEndpoint(b,
                                         pb,
                                         Ipv4Address("10.0.0.2"),
                                         Mac48Address::ConvertFrom(sb->GetAddress()));
        const bool supported = tx->SetAttributeFailSafe("DcqcnEnabled", BooleanValue(true));
        NS_TEST_ASSERT_MSG_EQ(supported, true, "DCQCN must be opt-in configurable");
        if (!supported)
        {
            Simulator::Destroy();
            return;
        }
        rx->SetAttribute("DcqcnEnabled", BooleanValue(true));
        tx->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(20)));
        tx->SetAttribute("PathMtu", UintegerValue(64));
        rx->SetAttribute("PathMtu", UintegerValue(64));
        tx->CreateQueuePair(3, 13, Ipv4Address("10.0.0.2"));
        tx->CreateQueuePair(4, 14, Ipv4Address("10.0.0.2"));
        rx->CreateQueuePair(13, 3, Ipv4Address("10.0.0.1"));
        rx->CreateQueuePair(14, 4, Ipv4Address("10.0.0.1"));
        pb->TraceConnectWithoutContext("PhyTxBegin", MakeCallback(&RoceCnpTest::Tx, this));
        tx->TraceConnectWithoutContext("DcqcnRate", MakeCallback(&RoceCnpTest::Rate, this));
        tx->SetCompletionCallback(MakeCallback(&RoceCnpTest::Complete, this));
        NS_TEST_ASSERT_MSG_EQ(tx->Write(3, 1, 0, 0, Create<Packet>(256)), true, "admit data");
        Simulator::Stop(MicroSeconds(10));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_GT(m_cnp, 0u, "CE generated a separate feedback frame");
        NS_TEST_ASSERT_MSG_GT(m_cuts, 0u, "CNP reduced the bound QP rate");
        NS_TEST_ASSERT_MSG_GT(m_cutTime,
                              m_cnpTx,
                              "CNP incurs network propagation and serialization");
        NS_TEST_ASSERT_MSG_EQ(m_completed, 1u, "one transport completion");
        Simulator::Destroy();
        Config::Reset();
    }

    uint32_t m_cnp{0}, m_cuts{0}, m_completed{0};
    Time m_cnpTx, m_cutTime;
};

struct DcDecoded
{
    Ipv4Header ip;
    UdpHeader udp;
    RoceBthHeader bth;
    Ptr<Packet> body;
};

DcDecoded
DecodeDcFrame(Ptr<const Packet> frame)
{
    DcDecoded result;
    result.body = frame->Copy();
    EthernetHeader ethernet(false);
    result.body->RemoveHeader(ethernet);
    if (!DecodeRoceDatagram(result.body, result.ip, result.udp))
    {
        result.body = nullptr;
        return result;
    }
    result.body->RemoveHeader(result.bth);
    return result;
}

class DcFaultLink : public UbLink
{
  public:
    bool dropFirst{false}, dropped{false};
    bool markData{false}, dropCnp{false}, duplicateCnp{false};
    uint16_t pkey{0xffff};
    bool invalidReth{false}, bthCongestion{false}, orphanMiddle{false};

    bool TransmitPacket(Ptr<Packet> frame, Ptr<NetDevice> source, Time serialization) override
    {
        const auto parsed = DecodeDcFrame(frame);
        if (parsed.body)
        {
            const uint8_t opcode = parsed.bth.GetOpcode();
            if (opcode == 0x81 && dropCnp)
            {
                return true;
            }
            if (opcode == 0x81 && duplicateCnp)
            {
                UbLink::TransmitPacket(frame->Copy(), source, serialization);
            }
            if (((opcode <= 0x0a) || (opcode >= 0x0d && opcode <= 0x10)) && dropFirst && !dropped)
            {
                dropped = true;
                return true;
            }
            if (markData && ((opcode <= 0x0a) || (opcode >= 0x0d && opcode <= 0x10)))
            {
                auto marked = frame->Copy();
                EthernetHeader eth(false);
                marked->RemoveHeader(eth);
                Ipv4Header ip;
                marked->RemoveHeader(ip);
                ip.SetTos((ip.GetTos() & 0xfc) | 3);
                ip.EnableChecksum();
                UdpHeader udp;
                marked->RemoveHeader(udp);
                udp.ForcePayloadSize(ip.GetPayloadSize());
                RoceBthHeader bth;
                marked->RemoveHeader(bth);
                bth.SetPkey(pkey);
                if (orphanMiddle)
                {
                    bth.SetOpcode(RoceBthHeader::RC_RDMA_WRITE_MIDDLE);
                }
                marked->AddHeader(bth);
                marked->AddHeader(udp);
                marked->AddHeader(ip);
                marked->AddHeader(eth);
                frame = marked;
            }
        }
        if (parsed.body && parsed.bth.GetOpcode() <= 0x0a && (invalidReth || bthCongestion))
        {
            std::vector<uint8_t> wire(frame->GetSize());
            frame->CopyData(wire.data(), wire.size());
            if (invalidReth && wire.size() >= 70)
            {
                std::fill(wire.begin() + 66, wire.begin() + 70, 0);
            }
            if (bthCongestion)
            {
                wire.at(46) |= 0xc0;
            }
            frame = Create<Packet>(wire.data(), wire.size());
        }
        return UbLink::TransmitPacket(frame, source, serialization);
    }
};

struct DcPair
{
    Ptr<Node> a = CreateObject<Node>(), b = CreateObject<Node>();
    Ptr<RoceNetDevice> pa, pb;
    Ptr<RoceTransportService> tx, rx;
    Ptr<RoceQueuePair> qa, qb;
    Ptr<DcFaultLink> link = CreateObject<DcFaultLink>();

    explicit DcPair(bool enabled = true, uint64_t initialRate = 4000000000ULL)
    {
        RoceNetworkHelper helper;
        pa = helper.AddPort(a, Mac48Address("00:00:00:00:00:01"), DataRate("8Gbps"));
        pb = helper.AddPort(b, Mac48Address("00:00:00:00:00:02"), DataRate("8Gbps"));
        link->SetAttribute("Delay", TimeValue(NanoSeconds(7)));
        pa->Attach(link);
        pb->Attach(link);
        tx = helper.InstallEndpoint(a,
                                    pa,
                                    Ipv4Address("10.0.0.1"),
                                    Mac48Address::ConvertFrom(pb->GetAddress()));
        rx = helper.InstallEndpoint(b,
                                    pb,
                                    Ipv4Address("10.0.0.2"),
                                    Mac48Address::ConvertFrom(pa->GetAddress()));
        for (auto service : {tx, rx})
        {
            service->SetAttribute("DcqcnEnabled", BooleanValue(enabled));
            service->SetAttribute("InitialRate", DataRateValue(DataRate(initialRate)));
            service->SetAttribute("PathMtu", UintegerValue(64));
            service->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(5)));
        }
        qa = tx->CreateQueuePair(3, 13, Ipv4Address("10.0.0.2"));
        qb = rx->CreateQueuePair(13, 3, Ipv4Address("10.0.0.1"));
    }

    void Cnp(uint32_t destination = 3,
             uint32_t bytes = 16,
             bool wrongPeer = false,
             bool nonzero = false)
    {
        std::vector<uint8_t> data(bytes, nonzero ? 0xa5 : 0);
        auto packet = Create<Packet>(data.data(), data.size());
        packet->AddAtEnd(Create<Packet>(4));
        RoceBthHeader bth;
        bth.SetOpcode(0x81);
        bth.SetDestinationQp(destination);
        packet->AddHeader(bth);
        UdpHeader udp;
        udp.SetSourcePort(0xc00d);
        udp.SetDestinationPort(4791);
        packet->AddHeader(udp);
        Ipv4Header ip;
        ip.SetSource(Ipv4Address(wrongPeer ? "10.0.0.9" : "10.0.0.2"));
        ip.SetDestination(Ipv4Address("10.0.0.1"));
        ip.SetTtl(64);
        ip.SetProtocol(17);
        ip.SetPayloadSize(packet->GetSize());
        ip.EnableChecksum();
        packet->AddHeader(ip);
        pb->Send(packet, pa->GetAddress(), 0x0800);
    }
};

class RocePacingTest : public TestCase
{
  public:
    explicit RocePacingTest(uint8_t mode)
        : TestCase("wire pacing, successful submit, retry and IFG accounting mode " +
                   std::to_string(mode)),
          m_mode(mode)
    {
    }

  private:
    void Commit(uint32_t qpn, uint32_t bytes, uint64_t rate, Time next)
    {
        NS_TEST_ASSERT_MSG_EQ(qpn, 3u, "one local QP");
        m_frames.push_back(bytes);
        m_commits.push_back(Simulator::Now().GetNanoSeconds());
        m_next.push_back(next.GetNanoSeconds());
        NS_TEST_ASSERT_MSG_EQ(rate,
                              (m_mode == 1 ? 8000000000ULL : 4000000000ULL),
                              "configured rate");
    }

    void Tx(Ptr<const Packet> frame)
    {
        if (DecodeDcFrame(frame).bth.GetOpcode() != 0x81)
        {
            m_tx.push_back(Simulator::Now().GetNanoSeconds());
        }
    }

    void Complete(const RoceCompletion& c)
    {
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(c.status), 0, "Write eventually succeeds");
        ++m_complete;
    }

    void DoRun() override
    {
        Config::Reset();
        DcPair pair(true, m_mode == 1 ? 8000000000ULL : 4000000000ULL);
        pair.link->dropFirst = m_mode == 3;
        pair.tx->TraceConnectWithoutContext("PacedCommit",
                                            MakeCallback(&RocePacingTest::Commit, this));
        pair.pa->TraceConnectWithoutContext("PhyTxBegin", MakeCallback(&RocePacingTest::Tx, this));
        pair.tx->SetCompletionCallback(MakeCallback(&RocePacingTest::Complete, this));
        if (m_mode == 2)
        {
            pair.pa->GetEgressQueue()->m_maxEgressBytes = 0;
        }
        NS_TEST_ASSERT_MSG_EQ(pair.tx->Write(3, 1, 0, 0, Create<Packet>(130)),
                              true,
                              "admit operation");
        if (m_mode == 2)
        {
            NS_TEST_ASSERT_MSG_EQ(pair.qa->GetNextEligibleTime(),
                                  Time(0),
                                  "rejected port submit has no debt");
            Simulator::Schedule(NanoSeconds(100), [&pair]() {
                pair.pa->GetEgressQueue()->m_maxEgressBytes = 65536;
                pair.pa->NotifyTxReady();
            });
        }
        Simulator::Stop(MicroSeconds(20));
        Simulator::Run();
        const std::vector<uint32_t> frames = m_mode == 3
                                                 ? std::vector<uint32_t>{142, 126, 66, 142, 126, 66}
                                                 : std::vector<uint32_t>{142, 126, 66};
        NS_TEST_ASSERT_MSG_EQ((m_frames == frames),
                              true,
                              "F includes padding, ICRC and FCS; retry pays again");
        if (m_mode != 3)
        {
            const std::vector<int64_t> times = m_mode == 1   ? std::vector<int64_t>{0, 162, 308}
                                               : m_mode == 2 ? std::vector<int64_t>{100, 424, 716}
                                                             : std::vector<int64_t>{0, 324, 616};
            const std::vector<int64_t> next = m_mode == 1   ? std::vector<int64_t>{162, 308, 394}
                                              : m_mode == 2 ? std::vector<int64_t>{424, 716, 888}
                                                            : std::vector<int64_t>{324, 616, 788};
            NS_TEST_ASSERT_MSG_EQ((m_commits == times), true, "qualification at F+20 wire rate");
            NS_TEST_ASSERT_MSG_EQ((m_next == next), true, "no extra IFG charge");
            NS_TEST_ASSERT_MSG_EQ((m_tx == times),
                                  true,
                                  "physical serialization overlaps pacing eligibility");
        }
        else
        {
            NS_TEST_ASSERT_MSG_EQ(pair.link->dropped, true, "first wire packet really lost");
            for (size_t i = 1; i < m_commits.size(); ++i)
            {
                NS_TEST_ASSERT_MSG_GT_OR_EQ(m_commits[i],
                                            m_next[i - 1],
                                            "retries respect existing debt");
            }
        }
        NS_TEST_ASSERT_MSG_EQ(m_complete, 1u, "one completion");
        Simulator::Destroy();
        Config::Reset();
    }

    uint8_t m_mode;
    uint32_t m_complete{0};
    std::vector<uint32_t> m_frames;
    std::vector<int64_t> m_commits, m_next, m_tx;
};

class CnpReceiveTest : public TestCase
{
  public:
    explicit CnpReceiveTest(uint8_t mode)
        : TestCase("CNP wire validation, reserved bytes and debt rescaling mode " +
                   std::to_string(mode)),
          m_mode(mode)
    {
    }

  private:
    void Commit(uint32_t, uint32_t, uint64_t, Time)
    {
        m_commits.push_back(Simulator::Now().GetNanoSeconds());
    }

    void DoRun() override
    {
        Config::Reset();
        DcPair pair;
        pair.tx->TraceConnectWithoutContext("PacedCommit",
                                            MakeCallback(&CnpReceiveTest::Commit, this));
        pair.tx->Write(3, 1, 0, 0, Create<Packet>(130));
        pair.Cnp(m_mode == 1 ? 4 : 3, m_mode == 2 ? 12 : 16, m_mode == 3, m_mode == 4);
        Simulator::Stop(NanoSeconds(1000));
        Simulator::Run();
        const bool valid = m_mode == 0 || m_mode == 4;
        NS_TEST_ASSERT_MSG_EQ(
            pair.qa->GetSendRate().GetBitRate(),
            (valid ? 2000000000ULL : 4000000000ULL),
            "only correctly matched, full-length CNP changes rate; reserved values ignored");
        if (valid)
        {
            NS_TEST_ASSERT_MSG_GT_OR_EQ(m_commits.size(), 2u, "pacing wakeup was rescheduled");
            NS_TEST_ASSERT_MSG_EQ(m_commits.at(1), 555, "CNP at 93ns rescales 231ns debt by two");
        }
        Simulator::Destroy();
        Config::Reset();
    }

    uint8_t m_mode;
    std::vector<int64_t> m_commits;
};

class DscpControlTest : public TestCase
{
  public:
    explicit DscpControlTest(bool override)
        : TestCase(override ? "all eight priorities with separate ACK and CNP DSCP"
                            : "all eight priorities with data-class ACK and CNP"),
          m_override(override)
    {
    }

  private:
    void Enqueue(Ptr<RoceNetDevice> port, Ptr<const Packet> frame, uint32_t)
    {
        const auto parsed = DecodeDcFrame(frame);
        if (!parsed.body)
        {
            return;
        }
        const uint8_t dscp = parsed.ip.GetTos() >> 2;
        const uint8_t priority = dscp % 8;
        NS_TEST_ASSERT_MSG_GT_OR_EQ(port->GetEgressPriorityBytes(priority),
                                    frame->GetSize(),
                                    "complete frame is charged to configured Ethernet priority");
        const uint8_t opcode = parsed.bth.GetOpcode();
        const uint32_t index = parsed.bth.GetDestinationQp() - (opcode == 0x0a ? 13 : 3);
        NS_TEST_ASSERT_MSG_LT(index, 8u, "correct QP feedback identity");
        if (opcode == 0x11)
        {
            NS_TEST_ASSERT_MSG_EQ(dscp, (index + (m_override ? 8 : 0)), "ACK DSCP policy");
            ++m_ack;
        }
        else if (opcode == 0x81)
        {
            NS_TEST_ASSERT_MSG_EQ(dscp, (index + (m_override ? 16 : 0)), "CNP DSCP policy");
            ++m_cnp;
        }
        else if (opcode == 0x0a)
        {
            ++m_data;
        }
    }

    void DoRun() override
    {
        Config::Reset();
        DcPair pair;
        pair.link->markData = true;
        for (uint8_t dscp = 0; dscp < 64; ++dscp)
        {
            pair.tx->SetDscpPriority(dscp, dscp % 8);
            pair.rx->SetDscpPriority(dscp, dscp % 8);
        }
        pair.pa->GetEgressQueue()->TraceConnectWithoutContext(
            "UbEnqueue",
            MakeCallback(&DscpControlTest::Enqueue, this, pair.pa));
        pair.pb->GetEgressQueue()->TraceConnectWithoutContext(
            "UbEnqueue",
            MakeCallback(&DscpControlTest::Enqueue, this, pair.pb));
        for (uint32_t i = 0; i < 8; ++i)
        {
            auto qa =
                i == 0 ? pair.qa : pair.tx->CreateQueuePair(3 + i, 13 + i, Ipv4Address("10.0.0.2"));
            auto qb =
                i == 0 ? pair.qb : pair.rx->CreateQueuePair(13 + i, 3 + i, Ipv4Address("10.0.0.1"));
            qa->SetAttribute("Dscp", UintegerValue(i));
            if (m_override)
            {
                qb->SetAttribute("AckDscp", IntegerValue(i + 8));
                qb->SetAttribute("CnpDscp", IntegerValue(i + 16));
            }
            NS_TEST_ASSERT_MSG_EQ(pair.tx->Write(3 + i, i, 0, 0, Create<Packet>(1)),
                                  true,
                                  "QP accepted");
        }
        Simulator::Stop(MicroSeconds(20));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_data, 8u, "each data QP transmits");
        NS_TEST_ASSERT_MSG_EQ(m_ack, 8u, "each QP returns its ACK");
        NS_TEST_ASSERT_MSG_EQ(m_cnp, 8u, "feedback suppression is independent per QP");
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_override;
    uint32_t m_data{0}, m_ack{0}, m_cnp{0};
};

class SharedRateControlTest : public TestCase
{
  public:
    explicit SharedRateControlTest(bool controls)
        : TestCase(controls ? "Read and Atomic controls progress during paced Read responses"
                            : "local Write, Send and Read responses share one QP wire rate"),
          m_controls(controls)
    {
    }

  private:
    void Commit(uint32_t, uint32_t, uint64_t, Time next)
    {
        NS_TEST_ASSERT_MSG_GT_OR_EQ(Simulator::Now(),
                                    m_next,
                                    "all local controlled operations share debt");
        m_next = next;
        ++m_commits;
        if (m_controls && m_commits == 1)
        {
            NS_TEST_ASSERT_MSG_EQ(m_pair->tx->Read(3, 2, 0, 0, 64),
                                  true,
                                  "reverse Read request admitted");
            NS_TEST_ASSERT_MSG_EQ(m_pair->tx->FetchAdd(3, 3, 8, 0, 1),
                                  true,
                                  "Atomic request admitted");
        }
    }

    void Tx(Ptr<const Packet> frame)
    {
        const auto parsed = DecodeDcFrame(frame);
        if (!parsed.body)
        {
            return;
        }
        const uint8_t opcode = parsed.bth.GetOpcode();
        if (opcode >= 0x0d && opcode <= 0x10)
        {
            ++m_readFrames;
        }
        else if (opcode <= 0x0a)
        {
            ++m_writeSendFrames;
        }
        else if (opcode == 0x0c || opcode == 0x14)
        {
            ++m_controlsSent;
            if (m_controls)
            {
                NS_TEST_ASSERT_MSG_LT(Simulator::Now(),
                                      m_firstResponseNext,
                                      "control request does not wait for data pacing");
            }
        }
    }

    void Complete(const RoceCompletion& c)
    {
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(c.status), 0, "all directions complete");
        ++m_complete;
    }

    void DoRun() override
    {
        Config::Reset();
        DcPair pair(true, 1000000000ULL);
        m_pair = &pair;
        pair.tx->SetAttribute("MaxReadOutstanding", UintegerValue(2));
        pair.rx->SetAttribute("MaxReadOutstanding", UintegerValue(2));
        pair.tx->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(50)));
        pair.rx->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(50)));
        pair.tx->TraceConnectWithoutContext("PacedCommit",
                                            MakeCallback(&SharedRateControlTest::Commit, this));
        pair.pa->TraceConnectWithoutContext("PhyTxBegin",
                                            MakeCallback(&SharedRateControlTest::Tx, this));
        pair.tx->SetCompletionCallback(MakeCallback(&SharedRateControlTest::Complete, this));
        pair.rx->SetCompletionCallback(MakeCallback(&SharedRateControlTest::Complete, this));
        m_firstResponseNext = NanoSeconds(2000);
        if (!m_controls)
        {
            pair.tx->Write(3, 1, 0, 0, Create<Packet>(128));
            pair.tx->Send(3, 2, Create<Packet>(64));
        }
        pair.rx->Read(13, 1, 0, 0, 256);
        Simulator::Stop(MicroSeconds(40));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_readFrames, 4u, "Read response segmentation preserved");
        NS_TEST_ASSERT_MSG_EQ(m_commits,
                              (m_controls ? 4u : 7u),
                              "only controlled data consumes pacing");
        NS_TEST_ASSERT_MSG_EQ(m_complete, 3u, "mixed operations complete once");
        NS_TEST_ASSERT_MSG_EQ(m_controlsSent,
                              (m_controls ? 2u : 0u),
                              "protocol controls use separate qualification");
        NS_TEST_ASSERT_MSG_EQ(m_writeSendFrames,
                              (m_controls ? 0u : 3u),
                              "Write and Send use same state");
        m_pair = nullptr;
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_controls;
    DcPair* m_pair{nullptr};
    Time m_next{0}, m_firstResponseNext;
    uint32_t m_commits{0}, m_controlsSent{0}, m_readFrames{0}, m_writeSendFrames{0}, m_complete{0};
};

class CongestionLifecycleTest : public TestCase
{
  public:
    explicit CongestionLifecycleTest(uint8_t mode)
        : TestCase("congestion owner close, release, disposal and error mode " +
                   std::to_string(mode)),
          m_mode(mode)
    {
    }

  private:
    void Commit(uint32_t, uint32_t, uint64_t, Time)
    {
        ++m_commits;
        if (m_mode == 0 && !m_disposed)
        {
            m_disposed = true;
            m_pair->tx->Dispose();
        }
    }

    void Cnp(uint32_t, bool tx)
    {
        if (tx)
        {
            return;
        }
        ++m_cnp;
        if (m_mode == 1 && !m_disposed)
        {
            m_disposed = true;
            m_pair->tx->Dispose();
        }
    }

    void Rate(uint32_t, double, uint64_t, uint64_t)
    {
        ++m_rate;
        if (m_mode == 2 && !m_disposed)
        {
            m_disposed = true;
            m_pair->tx->Dispose();
        }
        if (m_terminal)
        {
            ++m_late;
        }
    }

    void Complete(const RoceCompletion& c)
    {
        ++m_complete;
        m_terminal = true;
        const int expected = m_mode <= 2 ? 3 : m_mode == 5 ? 2 : 0;
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(c.status), expected, "explicit terminal status");
    }

    void DoRun() override
    {
        Config::Reset();
        DcPair pair;
        m_pair = &pair;
        pair.tx->TraceConnectWithoutContext("PacedCommit",
                                            MakeCallback(&CongestionLifecycleTest::Commit, this));
        pair.tx->TraceConnectWithoutContext("Cnp",
                                            MakeCallback(&CongestionLifecycleTest::Cnp, this));
        pair.tx->TraceConnectWithoutContext("DcqcnRate",
                                            MakeCallback(&CongestionLifecycleTest::Rate, this));
        pair.tx->SetCompletionCallback(MakeCallback(&CongestionLifecycleTest::Complete, this));
        if (m_mode == 5)
        {
            pair.rx->SetDropNextAckPackets(100);
        }
        if (m_mode != 3)
        {
            pair.tx->Write(3, 1, 0, 0, Create<Packet>(130));
        }
        if (m_mode != 0)
        {
            pair.Cnp();
        }
        if (m_mode == 3)
        {
            Simulator::Schedule(NanoSeconds(200), [&pair, this]() {
                NS_TEST_ASSERT_MSG_EQ(pair.tx->CloseQueuePair(3),
                                      true,
                                      "idle QP closes and cancels timers");
                NS_TEST_ASSERT_MSG_EQ(pair.tx->ReleaseClosedQueuePair(3),
                                      false,
                                      "ordinary idle QP was auto-released");
                pair.Cnp();
            });
        }
        if (m_mode == 4)
        {
            NS_TEST_ASSERT_MSG_EQ(pair.tx->CloseQueuePair(3), true, "close accepted paced work");
            NS_TEST_ASSERT_MSG_EQ(pair.tx->Send(3, 2, Create<Packet>(1)),
                                  false,
                                  "new admission stopped");
        }
        Simulator::Stop(MicroSeconds(150));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_complete,
                              (m_mode == 3 ? 0u : 1u),
                              "all accepted work reaches one terminal");
        if (m_mode == 0)
        {
            NS_TEST_ASSERT_MSG_EQ(m_commits, 1u, "dispose stops further controlled submits");
        }
        if (m_mode == 1)
        {
            NS_TEST_ASSERT_MSG_EQ(m_rate, 0u, "CNP trace can dispose before rate trace");
        }
        if (m_mode == 3)
        {
            NS_TEST_ASSERT_MSG_EQ(m_cnp, 1u, "late CNP cannot recreate released QP");
        }
        if (m_mode == 5)
        {
            NS_TEST_ASSERT_MSG_EQ(m_late, 0u, "failed QP cancels congestion timers");
        }
        m_pair = nullptr;
        Simulator::Destroy();
        Config::Reset();
    }

    uint8_t m_mode;
    DcPair* m_pair{nullptr};
    bool m_disposed{false}, m_terminal{false};
    uint32_t m_commits{0}, m_rate{0}, m_cnp{0}, m_complete{0}, m_late{0};
};

class QueuePairCongestionDisposeTest : public TestCase
{
  public:
    explicit QueuePairCongestionDisposeTest(bool fromTimer)
        : TestCase(fromTimer ? "QP Dispose in rate timer stops later congestion events"
                             : "QP Dispose in CNP trace stops the following rate trace"),
          m_fromTimer(fromTimer)
    {
    }

  private:
    void Dispose()
    {
        m_disposed = true;
        m_qp->Dispose();
    }

    void Cnp(uint32_t, bool tx)
    {
        if (!tx && !m_fromTimer)
        {
            Dispose();
        }
    }

    void Rate(uint32_t, double, uint64_t, uint64_t)
    {
        if (m_disposed)
        {
            ++m_late;
        }
        ++m_rates;
        if (m_fromTimer && m_rates == 2)
        {
            Dispose();
        }
    }

    void DoRun() override
    {
        Config::Reset();
        DcPair pair;
        m_qp = pair.qa;
        pair.tx->SetAttribute("RateIncreaseTimer", TimeValue(NanoSeconds(100)));
        pair.tx->SetAttribute("AlphaUpdateInterval", TimeValue(NanoSeconds(100)));
        pair.tx->TraceConnectWithoutContext(
            "Cnp",
            MakeCallback(&QueuePairCongestionDisposeTest::Cnp, this));
        pair.tx->TraceConnectWithoutContext(
            "DcqcnRate",
            MakeCallback(&QueuePairCongestionDisposeTest::Rate, this));
        pair.tx->Write(3, 1, 0, 0, Create<Packet>(130));
        pair.Cnp();
        Simulator::Stop(MicroSeconds(2));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_disposed, true, "trace reached direct QP Dispose");
        NS_TEST_ASSERT_MSG_EQ(m_late, 0u, "no congestion event after QP disposal");
        NS_TEST_ASSERT_MSG_EQ(m_rates, (m_fromTimer ? 2u : 0u), "rate traces stop at disposal");
        NS_TEST_ASSERT_MSG_EQ(m_qp->IsError(), true, "disposed QP is terminal");
        m_qp = nullptr;
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_fromTimer;
    bool m_disposed{false};
    uint32_t m_rates{0}, m_late{0};
    Ptr<RoceQueuePair> m_qp;
};

class RoceIncastTest : public TestCase
{
  public:
    explicit RoceIncastTest(bool dwrr)
        : TestCase(std::string(dwrr ? "DWRR" : "SP") +
                   " real shared-output incast closes ECN and CNP per QP"),
          m_dwrr(dwrr)
    {
    }

  private:
    void Mark(uint32_t output, uint32_t tc, uint64_t backlog, double)
    {
        if (output != 2 || tc != 1)
        {
            return;
        }
        ++m_marks;
        const auto voq = m_sw->GetQueueManager()->GetOutPortVoqBytes(output, tc);
        const auto egress = m_sw->GetOutputEgressBytes(output);
        NS_TEST_ASSERT_MSG_EQ(backlog, voq + egress, "mark uses actual same-class frame bytes");
        m_both |= voq > 0 && egress > 0;
    }

    void Rate(uint32_t qpn, double, uint64_t rate, uint64_t)
    {
        if (rate < 100000000000ULL)
        {
            m_cut[qpn] = true;
        }
    }

    void Cnp(uint32_t qpn, bool tx)
    {
        if (!tx)
        {
            ++m_feedback[qpn];
        }
    }

    void Complete(const RoceCompletion& c)
    {
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(c.status), 0, "incast RC operation succeeds");
        ++m_completed;
    }

    void DoRun() override
    {
        Config::Reset();
        Config::SetDefault("ns3::RoceSwitch::VlScheduler", StringValue(m_dwrr ? "DWRR" : "SP"));
        RoceNetworkHelper helper;
        auto a = CreateObject<Node>(), b = CreateObject<Node>(), sink = CreateObject<Node>(),
             n = CreateObject<Node>();
        auto pa = helper.AddPort(a, Mac48Address("00:00:00:00:00:01"), DataRate("100Gbps"));
        auto sa = helper.AddPort(n, Mac48Address("00:00:00:00:00:02"), DataRate("100Gbps"));
        auto pb = helper.AddPort(b, Mac48Address("00:00:00:00:00:03"), DataRate("100Gbps"));
        auto sb = helper.AddPort(n, Mac48Address("00:00:00:00:00:04"), DataRate("100Gbps"));
        auto so = helper.AddPort(n, Mac48Address("00:00:00:00:00:05"), DataRate("8Gbps"));
        auto po = helper.AddPort(sink, Mac48Address("00:00:00:00:00:06"), DataRate("8Gbps"));
        helper.Connect(pa, sa, NanoSeconds(50));
        helper.Connect(pb, sb, NanoSeconds(50));
        helper.Connect(so, po, NanoSeconds(50));
        so->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(2048));
        m_sw = helper.InstallSwitch(n);
        m_sw->SetAttribute("EcnEnabled", BooleanValue(true));
        m_sw->SetAttribute("KminBytes", UintegerValue(2048));
        m_sw->SetAttribute("KmaxBytes", UintegerValue(4096));
        m_sw->SetAttribute("Pmax", DoubleValue(1));
        m_sw->AddRoute(Ipv4Address("10.0.0.1"), sa, Mac48Address::ConvertFrom(pa->GetAddress()));
        m_sw->AddRoute(Ipv4Address("10.0.0.2"), sb, Mac48Address::ConvertFrom(pb->GetAddress()));
        m_sw->AddRoute(Ipv4Address("10.0.0.3"), so, Mac48Address::ConvertFrom(po->GetAddress()));
        auto ta = helper.InstallEndpoint(a,
                                         pa,
                                         Ipv4Address("10.0.0.1"),
                                         Mac48Address::ConvertFrom(sa->GetAddress()));
        auto tb = helper.InstallEndpoint(b,
                                         pb,
                                         Ipv4Address("10.0.0.2"),
                                         Mac48Address::ConvertFrom(sb->GetAddress()));
        auto rx = helper.InstallEndpoint(sink,
                                         po,
                                         Ipv4Address("10.0.0.3"),
                                         Mac48Address::ConvertFrom(so->GetAddress()));
        for (auto service : {ta, tb, rx})
        {
            service->SetAttribute("DcqcnEnabled", BooleanValue(true));
            service->SetAttribute("PathMtu", UintegerValue(512));
            service->SetAttribute("CnpInterval", TimeValue(MicroSeconds(5)));
            service->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(200)));
        }
        for (uint32_t qpn : {3u, 4u, 5u})
        {
            auto sender = qpn == 5 ? tb : ta;
            sender->CreateQueuePair(qpn, qpn + 10, Ipv4Address("10.0.0.3"));
            rx->CreateQueuePair(qpn + 10, qpn, Ipv4Address(qpn == 5 ? "10.0.0.2" : "10.0.0.1"));
        }
        for (auto service : {ta, tb})
        {
            service->SetCompletionCallback(MakeCallback(&RoceIncastTest::Complete, this));
            service->TraceConnectWithoutContext("DcqcnRate",
                                                MakeCallback(&RoceIncastTest::Rate, this));
            service->TraceConnectWithoutContext("Cnp", MakeCallback(&RoceIncastTest::Cnp, this));
        }
        m_sw->TraceConnectWithoutContext("EcnMarked", MakeCallback(&RoceIncastTest::Mark, this));
        NS_TEST_ASSERT_MSG_EQ(ta->Write(3, 1, 0, 0, Create<Packet>(16384)), true, "QP3 admitted");
        NS_TEST_ASSERT_MSG_EQ(ta->Send(4, 2, Create<Packet>(16384)),
                              true,
                              "same endpoint/class QP4 admitted");
        NS_TEST_ASSERT_MSG_EQ(tb->Write(5, 3, 0, 0, Create<Packet>(16384)),
                              true,
                              "second source admitted");
        Simulator::Stop(MilliSeconds(2));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_completed, 3u, "all three flows finish exactly once");
        NS_TEST_ASSERT_MSG_GT(m_marks, 0u, "real congestion marks data");
        NS_TEST_ASSERT_MSG_EQ(m_both,
                              true,
                              "both VOQ and physical egress contribute to congestion");
        for (uint32_t qpn : {3u, 4u, 5u})
        {
            NS_TEST_ASSERT_MSG_GT(m_feedback[qpn], 0u, "feedback delivered separately to every QP");
            NS_TEST_ASSERT_MSG_EQ(m_cut[qpn], true, "each bound QP reduces its own rate");
        }
        NS_TEST_ASSERT_MSG_EQ(
            m_sw->GetQueueManager()->GetSwitchBufferOccupancy().total_buffered_bytes,
            0u,
            "shared accounting drained");
        for (uint32_t output = 0; output < 3; ++output)
        {
            NS_TEST_ASSERT_MSG_EQ(m_sw->GetOutputPriorityBytes(output, 0),
                                  0u,
                                  "all VOQ and egress bytes released");
        }
        m_sw = nullptr;
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_dwrr, m_both{false};
    uint32_t m_marks{0}, m_completed{0};
    Ptr<RoceSwitch> m_sw;
    std::map<uint32_t, uint32_t> m_feedback;
    std::map<uint32_t, bool> m_cut;
};

class RoceRecoveryTest : public TestCase
{
  public:
    explicit RoceRecoveryTest(uint8_t mode)
        : TestCase(mode == 2
                       ? "RoCE combined time and byte recovery enters HAI and clamps at line rate"
                   : mode == 1 ? "RoCE successful wire bytes trigger recovery and line-rate clamp"
                               : "RoCE owner timer decays alpha and recovers a busy QP"),
          m_mode(mode)
    {
    }

  private:
    void Rate(uint32_t, double alpha, uint64_t rate, uint64_t target)
    {
        if (!m_targets.empty() && target == m_targets.back() + 300000000ULL)
        {
            m_hai = true;
        }
        m_rates.push_back(rate);
        m_targets.push_back(target);
        m_alpha.push_back(alpha);
        NS_TEST_ASSERT_MSG_LT_OR_EQ(rate, 8000000000ULL, "rate never exceeds line rate");
    }

    void DoRun() override
    {
        Config::Reset();
        DcPair pair(true, m_mode == 2 ? 4000000000ULL : 8000000000ULL);
        pair.tx->SetAttribute("RateIncreaseTimer",
                              TimeValue(m_mode == 1 ? Seconds(1) : NanoSeconds(500)));
        pair.tx->SetAttribute("AlphaUpdateInterval", TimeValue(NanoSeconds(500)));
        pair.tx->SetAttribute("AlphaGain", DoubleValue(.25));
        pair.tx->SetAttribute("ByteCounterThreshold", UintegerValue(m_mode ? 162 : 0));
        pair.tx->SetAttribute("FastRecoveryLimit", UintegerValue(1));
        pair.tx->SetAttribute("RateAi", DataRateValue(DataRate(m_mode == 2 ? "100Mbps" : "1Gbps")));
        pair.tx->SetAttribute("HyperAiRate",
                              DataRateValue(DataRate(m_mode == 2 ? "300Mbps" : "2Gbps")));
        pair.tx->TraceConnectWithoutContext("DcqcnRate",
                                            MakeCallback(&RoceRecoveryTest::Rate, this));
        if (m_mode == 2)
        {
            pair.tx->SetAttribute("ByteCounterThreshold", UintegerValue(0));
        }
        pair.tx->Write(3, 1, 0, 0, Create<Packet>(4096));
        pair.Cnp();
        if (m_mode == 2)
        {
            Simulator::Schedule(NanoSeconds(100), [&pair]() {
                pair.tx->SetAttribute("ByteCounterThreshold", UintegerValue(162));
            });
        }
        Simulator::Stop(MicroSeconds(15));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_GT(m_rates.size(),
                              3u,
                              "congestion followed by actual owner recovery callbacks");
        const uint64_t cutRate = m_mode == 2 ? 2000000000ULL : 4000000000ULL;
        const auto cut = std::find(m_rates.begin(), m_rates.end(), cutRate);
        NS_TEST_ASSERT_MSG_EQ((cut != m_rates.end()),
                              true,
                              "CNP cuts line rate even after pre-feedback byte recovery");
        if (m_mode != 2)
        {
            NS_TEST_ASSERT_MSG_EQ(m_targets.front(),
                                  8000000000ULL,
                                  "cut retains pre-congestion target");
        }
        NS_TEST_ASSERT_MSG_GT(m_rates.back(), cutRate, "busy QP recovers after the cut");
        if (m_mode == 2)
        {
            NS_TEST_ASSERT_MSG_EQ(m_hai, true, "both counters enter hyper-additive recovery");
            NS_TEST_ASSERT_MSG_EQ(m_targets.back(),
                                  8000000000ULL,
                                  "target recovery clamps at line rate");
        }
        bool decayed = false;
        for (double alpha : m_alpha)
        {
            decayed |= alpha < 1;
        }
        NS_TEST_ASSERT_MSG_EQ(decayed, true, "owner alpha clock decays state");
        Simulator::Destroy();
        Config::Reset();
    }

    uint8_t m_mode;
    bool m_hai{false};
    std::vector<uint64_t> m_rates, m_targets;
    std::vector<double> m_alpha;
};

class RoceFeedbackBoundaryTest : public TestCase
{
  public:
    explicit RoceFeedbackBoundaryTest(uint8_t mode)
        : TestCase("CNP loss, duplicate, suppression, backpressure and valid gap mode " +
                   std::to_string(mode)),
          m_mode(mode)
    {
    }

  private:
    void Cnp(uint32_t, bool tx)
    {
        if (tx)
        {
            m_sent.push_back(Simulator::Now());
        }
        else
        {
            ++m_received;
        }
    }

    void Wire(Ptr<const Packet> frame)
    {
        const auto parsed = DecodeDcFrame(frame);
        if (parsed.body && parsed.bth.GetOpcode() == 0x81)
        {
            NS_TEST_ASSERT_MSG_EQ(parsed.bth.GetPkey(),
                                  0x1234u,
                                  "CNP copies the marked packet P_Key");
        }
    }

    void Complete(const RoceCompletion& c)
    {
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(c.status), 0, "feedback faults do not corrupt RC");
        ++m_complete;
    }

    void DoRun() override
    {
        Config::Reset();
        DcPair pair;
        pair.link->markData = true;
        pair.link->dropCnp = m_mode == 1;
        pair.link->duplicateCnp = m_mode == 2;
        pair.link->dropFirst = m_mode >= 4 && m_mode <= 6;
        pair.link->pkey = 0x1234;
        pair.qa->SetAttribute("PKey", UintegerValue(0x9234));
        pair.qb->SetAttribute("PKey", UintegerValue(0x9234));
        pair.tx->SetAttribute("CnpInterval", TimeValue(NanoSeconds(1000)));
        pair.rx->SetAttribute("CnpInterval", TimeValue(NanoSeconds(m_mode == 7 ? 10000 : 1000)));
        if (m_mode == 7)
        {
            pair.rx->SetAttribute("AckReplayTimeout", TimeValue(NanoSeconds(500)));
        }
        pair.tx->TraceConnectWithoutContext("Cnp",
                                            MakeCallback(&RoceFeedbackBoundaryTest::Cnp, this));
        pair.rx->TraceConnectWithoutContext("Cnp",
                                            MakeCallback(&RoceFeedbackBoundaryTest::Cnp, this));
        pair.pb->TraceConnectWithoutContext("PhyTxBegin",
                                            MakeCallback(&RoceFeedbackBoundaryTest::Wire, this));
        pair.tx->SetCompletionCallback(MakeCallback(&RoceFeedbackBoundaryTest::Complete, this));
        if (m_mode == 3)
        {
            pair.pb->GetEgressQueue()->m_maxEgressBytes = 0;
        }
        if (m_mode == 5)
        {
            pair.tx->Send(3, 1, Create<Packet>(256));
        }
        else if (m_mode == 6)
        {
            pair.tx->Read(3, 1, 0, 0, 256);
        }
        else
        {
            pair.tx->Write(3, 1, 0, 0, Create<Packet>(256));
        }
        if (m_mode == 0 || m_mode == 7)
        {
            Simulator::Schedule(NanoSeconds(900), [&pair, this]() {
                NS_TEST_ASSERT_MSG_EQ(pair.rx->CloseQueuePair(13),
                                      true,
                                      "close keeps pending suppressed feedback");
                NS_TEST_ASSERT_MSG_EQ(pair.rx->ReleaseClosedQueuePair(13),
                                      false,
                                      "accepted work has not drained");
            });
        }
        if (m_mode == 3)
        {
            Simulator::Schedule(NanoSeconds(900), [&pair, this]() {
                NS_TEST_ASSERT_MSG_EQ(m_sent.size(),
                                      0u,
                                      "rejected CNP has no successful submit or interval charge");
                pair.pb->GetEgressQueue()->m_maxEgressBytes = 65536;
                pair.pb->NotifyTxReady();
            });
        }
        if (m_mode >= 4)
        {
            Simulator::Schedule(MicroSeconds(2), [this]() {
                NS_TEST_ASSERT_MSG_GT(m_sent.size(),
                                      0u,
                                      "valid CE beyond a missing PSN feeds back before retry");
            });
        }
        Simulator::Stop(MicroSeconds(40));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_complete, 1u, "one reliable completion");
        NS_TEST_ASSERT_MSG_GT(m_sent.size(), 0u, "receiver emits feedback");
        for (size_t i = 1; i < m_sent.size(); ++i)
        {
            NS_TEST_ASSERT_MSG_GT_OR_EQ(m_sent[i] - m_sent[i - 1],
                                        NanoSeconds(1000),
                                        "per-QP CNP suppression");
        }
        if (m_mode == 1)
        {
            NS_TEST_ASSERT_MSG_EQ(m_received, 0u, "lost CNP cannot reduce source rate");
        }
        else
        {
            NS_TEST_ASSERT_MSG_EQ(m_received,
                                  m_sent.size() * (m_mode == 2 ? 2 : 1),
                                  "duplicates affect only rate feedback");
        }
        if (m_mode == 0)
        {
            NS_TEST_ASSERT_MSG_GT_OR_EQ(m_sent.size(),
                                        2u,
                                        "pending CNP survives close and suppression interval");
        }
        if (m_mode == 7)
        {
            NS_TEST_ASSERT_MSG_EQ(m_sent.size(), 2u, "suppressed feedback drains after ACK expiry");
            NS_TEST_ASSERT_MSG_EQ(pair.qb->IsIdle(), true, "closed QP has drained");
            const bool released = pair.rx->ReleaseClosedQueuePair(13);
            NS_TEST_ASSERT_MSG_EQ(released,
                                  false,
                                  "last CNP automatically released the drained QP");
        }
        Simulator::Destroy();
        Config::Reset();
    }

    uint8_t m_mode;
    uint32_t m_received{0}, m_complete{0};
    std::vector<Time> m_sent;
};

class RoceInvalidCeTest : public TestCase
{
  public:
    explicit RoceInvalidCeTest(uint8_t mode)
        : TestCase("invalid CE feedback boundary mode " + std::to_string(mode)),
          m_mode(mode)
    {
    }

  private:
    void Cnp(uint32_t, bool)
    {
        ++m_cnp;
    }

    void DoRun() override
    {
        Config::Reset();
        DcPair pair;
        pair.link->markData = m_mode != 0;
        pair.link->invalidReth = m_mode == 1;
        pair.link->bthCongestion = m_mode == 0;
        pair.link->orphanMiddle = m_mode == 2;
        pair.rx->TraceConnectWithoutContext("Cnp", MakeCallback(&RoceInvalidCeTest::Cnp, this));
        pair.tx->Write(3, 1, 0, 0, Create<Packet>(m_mode == 2 ? 1 : 64));
        Simulator::Stop(MicroSeconds(2));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_cnp, 0u, "feedback requires valid data and IP CE");
        Simulator::Destroy();
        Config::Reset();
    }

    uint8_t m_mode;
    uint32_t m_cnp{0};
};

class RoceControlWindowTest : public TestCase
{
  public:
    RoceControlWindowTest()
        : TestCase("Read and Atomic use control qualification while data window is full")
    {
    }

  private:
    void Tx(Ptr<const Packet> frame)
    {
        const auto parsed = DecodeDcFrame(frame);
        if (!parsed.body)
        {
            return;
        }
        if (parsed.bth.GetOpcode() == 0x0c || parsed.bth.GetOpcode() == 0x14)
        {
            ++m_controls;
            NS_TEST_ASSERT_MSG_EQ(m_dataCompleted,
                                  false,
                                  "control actually sent before the occupied data slot released");
        }
    }

    void Complete(const RoceCompletion& c)
    {
        NS_TEST_ASSERT_MSG_EQ(static_cast<int>(c.status), 0, "mixed requests succeed once");
        if (c.workRequestId == 1)
        {
            m_dataCompleted = true;
        }
        ++m_complete;
    }

    void DoRun() override
    {
        Config::Reset();
        DcPair pair;
        pair.tx->SetAttribute("SendWindow", UintegerValue(1));
        pair.tx->SetAttribute("MaxReadOutstanding", UintegerValue(2));
        pair.rx->SetAttribute("MaxReadOutstanding", UintegerValue(2));
        pair.rx->SetAttribute("ExecutionDelay", TimeValue(MicroSeconds(2)));
        pair.tx->SetAttribute("RetryTimeout", TimeValue(MicroSeconds(30)));
        pair.pa->TraceConnectWithoutContext("PhyTxBegin",
                                            MakeCallback(&RoceControlWindowTest::Tx, this));
        pair.tx->SetCompletionCallback(MakeCallback(&RoceControlWindowTest::Complete, this));
        NS_TEST_ASSERT_MSG_EQ(pair.tx->Write(3, 1, 0, 0, Create<Packet>(1)),
                              true,
                              "occupy one data slot");
        NS_TEST_ASSERT_MSG_EQ(pair.tx->Send(3, 2, Create<Packet>(1)),
                              false,
                              "full data window rejects another data operation");
        NS_TEST_ASSERT_MSG_EQ(pair.tx->Read(3, 3, 0, 0, 64), true, "Read has independent limit");
        NS_TEST_ASSERT_MSG_EQ(pair.tx->FetchAdd(3, 4, 8, 0, 1),
                              true,
                              "Atomic has independent limit");
        Simulator::Stop(MicroSeconds(20));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_controls, 2u, "both independent controls sent");
        NS_TEST_ASSERT_MSG_EQ(m_complete, 3u, "all admitted work completes");
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_dataCompleted{false};
    uint32_t m_controls{0}, m_complete{0};
};

class RoceEcnDisposeTest : public TestCase
{
  public:
    RoceEcnDisposeTest()
        : TestCase("ECN mark trace may dispose the switch owner")
    {
    }

  private:
    void Mark(uint32_t, uint32_t, uint64_t, double)
    {
        ++m_marks;
        m_switch->Dispose();
    }

    void DoRun() override
    {
        Config::Reset();
        RoceNetworkHelper helper;
        auto source = CreateObject<Node>(), target = CreateObject<Node>(),
             node = CreateObject<Node>();
        auto pa = helper.AddPort(source, Mac48Address("00:00:00:00:00:01"), DataRate("8Gbps"));
        auto sa = helper.AddPort(node, Mac48Address("00:00:00:00:00:02"), DataRate("8Gbps"));
        auto sb = helper.AddPort(node, Mac48Address("00:00:00:00:00:03"), DataRate("8Gbps"));
        auto pb = helper.AddPort(target, Mac48Address("00:00:00:00:00:04"), DataRate("8Gbps"));
        helper.Connect(pa, sa, NanoSeconds(5));
        helper.Connect(sb, pb, NanoSeconds(5));
        m_switch = helper.InstallSwitch(node);
        m_switch->SetAttribute("EcnEnabled", BooleanValue(true));
        m_switch->SetAttribute("KminBytes", UintegerValue(0));
        m_switch->SetAttribute("KmaxBytes", UintegerValue(1));
        m_switch->AddRoute(Ipv4Address("10.0.0.2"),
                           sb,
                           Mac48Address::ConvertFrom(pb->GetAddress()));
        m_switch->TraceConnectWithoutContext("EcnMarked",
                                             MakeCallback(&RoceEcnDisposeTest::Mark, this));
        auto tx = helper.InstallEndpoint(source,
                                         pa,
                                         Ipv4Address("10.0.0.1"),
                                         Mac48Address::ConvertFrom(sa->GetAddress()));
        tx->SetAttribute("DcqcnEnabled", BooleanValue(true));
        tx->CreateQueuePair(3, 13, Ipv4Address("10.0.0.2"));
        tx->Write(3, 1, 0, 0, Create<Packet>(1));
        Simulator::Stop(MicroSeconds(1));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_marks, 1u, "dispose prevents later scheduling");
        NS_TEST_ASSERT_MSG_EQ(m_switch->GetQueueManager(),
                              nullptr,
                              "owner released manager safely");
        m_switch = nullptr;
        Simulator::Destroy();
        Config::Reset();
    }

    uint32_t m_marks{0};
    Ptr<RoceSwitch> m_switch;
};

class RoceDcqcnSuite : public TestSuite
{
  public:
    RoceDcqcnSuite()
        : TestSuite("roce-dcqcn", Type::UNIT)
    {
        AddTestCase(new DcqcnCalculationTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceEcnTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceEcnTest(1), TestCase::Duration::QUICK);
        AddTestCase(new RoceEcnTest(2), TestCase::Duration::QUICK);
        AddTestCase(new RoceCnpTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceInvalidCeTest(false), TestCase::Duration::QUICK);
        AddTestCase(new RoceInvalidCeTest(true), TestCase::Duration::QUICK);
        AddTestCase(new RoceInvalidCeTest(2), TestCase::Duration::QUICK);
        AddTestCase(new RoceControlWindowTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceEcnDisposeTest, TestCase::Duration::QUICK);
        AddTestCase(new QueuePairCongestionDisposeTest(false), TestCase::Duration::QUICK);
        AddTestCase(new QueuePairCongestionDisposeTest(true), TestCase::Duration::QUICK);
        for (uint8_t mode : {4, 5, 6, 0, 1, 2, 3, 7})
        {
            AddTestCase(new RoceFeedbackBoundaryTest(mode), TestCase::Duration::QUICK);
        }
        AddTestCase(new RoceIncastTest(false), TestCase::Duration::QUICK);
        AddTestCase(new RoceIncastTest(true), TestCase::Duration::QUICK);
        AddTestCase(new RoceRecoveryTest(false), TestCase::Duration::QUICK);
        AddTestCase(new RoceRecoveryTest(true), TestCase::Duration::QUICK);
        AddTestCase(new RoceRecoveryTest(2), TestCase::Duration::QUICK);
        for (uint8_t mode = 0; mode < 4; ++mode)
        {
            AddTestCase(new RocePacingTest(mode), TestCase::Duration::QUICK);
        }
        for (uint8_t mode = 0; mode < 5; ++mode)
        {
            AddTestCase(new CnpReceiveTest(mode), TestCase::Duration::QUICK);
        }
        AddTestCase(new DscpControlTest(false), TestCase::Duration::QUICK);
        AddTestCase(new DscpControlTest(true), TestCase::Duration::QUICK);
        AddTestCase(new SharedRateControlTest(false), TestCase::Duration::QUICK);
        AddTestCase(new SharedRateControlTest(true), TestCase::Duration::QUICK);
        for (uint8_t mode = 0; mode < 6; ++mode)
        {
            AddTestCase(new CongestionLifecycleTest(mode), TestCase::Duration::QUICK);
        }
    }
} g_roceDcqcnSuite;
} // namespace
