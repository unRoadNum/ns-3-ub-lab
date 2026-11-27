// SPDX-License-Identifier: GPL-2.0-only
#include "ub-local-tp-test-fixture.h"

#include "ns3/config.h"
#ifdef NS3_MTP
#include "ns3/mtp-interface.h"
#endif
#include "ns3/ub-caqm.h"
#include "ns3/enum.h"
#include "ns3/test.h"
#include "ns3/ub-ta-codec.h"
#include "ns3/ub-ctp.h"
#include <fstream>
#include <numeric>

namespace
{
using namespace ns3;

Ptr<Packet>
WireCopy(Ptr<const Packet> packet)
{
    std::vector<uint8_t> bytes(packet->GetSize());
    packet->CopyData(bytes.data(), bytes.size());
    return Create<Packet>(bytes.data(), bytes.size());
}

int
TransmitWireBytes(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
{
    port->TransmitPacket(WireCopy(packet), Time(0));
    return 0;
}

class WriteConfirmationTest : public TestCase
{
  public:
    WriteConfirmationTest(bool ctp, bool rol, bool async, bool cc = false)
        : TestCase(std::string(ctp ? "CTP" : "RTP") + (rol ? " ROL" : " ROI") +
                   (async ? " asynchronous" : " built-in") + " write confirmation"),
          m_ctp(ctp), m_rol(rol), m_async(async), m_cc(cc)
    {
    }

  private:
    void OnWire(bool atRequester, Ptr<Packet> original)
    {
        auto packet = original->Copy();
        UbDatalinkPacketHeader link;
        packet->RemoveHeader(link);
        if (m_ctp)
        {
            if (link.GetConfig() != static_cast<uint8_t>(UbDatalinkHeaderConfig::PACKET_CNA16))
                return;
            UbCna16NetworkHeader network;
            UbCtpHeader ctp;
            UbCompactUpiHeader upi;
            UbCompactEidHeader eid;
            packet->RemoveHeader(network);
            if (network.GetNlp() != UB_CNA_NLP_CTPH)
                return;
            packet->RemoveHeader(ctp);
            if (ctp.GetTPOpcode() != static_cast<uint8_t>(CtpOpcode::CTP_DATA))
                return;
            packet->RemoveHeader(upi);
            packet->RemoveHeader(eid);
        }
        else
        {
            if (link.GetConfig() != static_cast<uint8_t>(UbDatalinkHeaderConfig::PACKET_IPV4))
                return;
            UbIpBasedNetworkHeader network;
            Ipv4Header ip;
            UdpHeader udp;
            UbTransportHeader tp;
            packet->RemoveHeader(network);
            packet->RemoveHeader(ip);
            packet->RemoveHeader(udp);
            packet->RemoveHeader(tp);
            if (tp.GetTPOpcode() != static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA))
            {
                if (atRequester && tp.GetRspSt() == 5)
                {
                    ++m_results;
                    auto opcode = m_cc ? TpOpcode::TP_OPCODE_ACK_WITH_CETPH
                                       : TpOpcode::TP_OPCODE_ACK_WITHOUT_CETPH;
                    NS_TEST_EXPECT_MSG_EQ(+tp.GetTPOpcode(), static_cast<uint8_t>(opcode), "opcode");
                    NS_TEST_EXPECT_MSG_EQ(tp.GetSrcTpn(), 202u, "peer TPN");
                    NS_TEST_EXPECT_MSG_EQ(tp.GetDestTpn(), 101u, "local TPN");
                    NS_TEST_EXPECT_MSG_EQ(tp.GetLastPacket(), false, "ACK has no data last bit");
                    NS_TEST_EXPECT_MSG_EQ(tp.GetAckRequest(), false, "result does not solicit an ACK");
                    NS_TEST_EXPECT_MSG_EQ(packet->GetSize(), m_cc ? UbCongestionExtTph().GetSerializedSize() : 0u,
                                          "only CETPH can follow the result RTPH");
                    std::clog << "result 5,2 TPN 202->101 PSN " << tp.GetPsn()
                              << " frame bytes " << original->GetSize() << '\n';
                    NS_TEST_EXPECT_MSG_EQ(+tp.GetRspInfo(), 2, "ordinary WRITE success");
                    const auto message = m_receivedMessages.extract(tp.GetPsn());
                    NS_TEST_EXPECT_MSG_EQ(message.empty(), false,
                                          "result identifies an outstanding final PSN " << tp.GetPsn());
                    if (!message.empty())
                    {
                        NS_TEST_EXPECT_MSG_EQ(message.mapped(), tp.GetTpMsn(),
                                              "result reports messages received through that final PSN");
                    }
                    NS_TEST_EXPECT_MSG_EQ((m_writes >= m_results), true, "write precedes result");
                }
                return;
            }
            if (!atRequester)
            {
                ++m_packets;
                if (tp.GetLastPacket())
                    m_receivedMessages.emplace(tp.GetPsn(), ++m_received);
                return;
            }
        }
        UbFullTaHeader base;
        NS_TEST_ASSERT_MSG_EQ(DecodeFullTaBase(packet, base).IsSuccess(), true, "full TA header");
        NS_TEST_ASSERT_MSG_EQ(base.isResponse, atRequester, "direction");
        if (atRequester)
        {
            NS_TEST_EXPECT_MSG_EQ(+base.response.GetUbTransactionOpcode(), 0x11, "TAACK");
            NS_TEST_EXPECT_MSG_EQ(+base.response.GetRspStatus(), 0, "successful TAACK");
            if (m_ctp && m_async && m_taacks == 0)
                m_firstTaack = original->Copy();
            ++m_taacks;
        }
        else
        {
            NS_TEST_EXPECT_MSG_EQ(base.request.GetNoTaAck(), false, "ordinary CTP response required");
            ++m_packets;
        }
    }

    void Complete(UbWqeCompletion event)
    {
        NS_TEST_EXPECT_MSG_EQ((event.outcome == UbWorkOutcome::COMPLETED), true, "successful WQE");
        NS_TEST_EXPECT_MSG_EQ(event.wqeId, 36u, "request identity");
        if (m_async)
        {
            NS_TEST_EXPECT_MSG_EQ((m_data == m_expected), true, "target buffer at WQE completion");
            NS_TEST_EXPECT_MSG_EQ(m_writes, m_slices, "all target writes precede completion");
        }
        ++m_completions;
    }

    void DoRun() override
    {
        Config::Reset();
        GlobalValue::Bind("UB_CC_ENABLED", BooleanValue(m_cc));
        auto topo = BuildLocalTpTopology();
        auto sender = topo.sender->GetObject<UbController>();
        auto target = topo.receiver->GetObject<UbController>()->GetUbTransaction();
        auto transaction = sender->GetUbTransaction();
        auto function = sender->GetUbFunction();
        const auto src = topo.sender->GetId();
        const auto dst = topo.receiver->GetId();
        constexpr uint32_t id = 3;
        auto mode = m_rol ? TransactionServiceMode::ROL : TransactionServiceMode::ROI;
        function->CreateJetty(src, dst, id, UbJettyLifetime::REUSABLE, mode);
        auto jetty = function->GetJetty(id);
        jetty->SetWqeCompletionCallback(MakeCallback(&WriteConfirmationTest::Complete, this));
        UbCtpEntityKey key{1, dst, 1, 7};
        if (m_ctp)
        {
            m_requester = sender->GetCtpTransportService();
            NS_TEST_ASSERT_MSG_EQ(m_requester->PrepareJetty(jetty, key),
                                  true, "prepare CTP");
        }
        else
        {
            InstallStaticTpPair(topo);
            NS_TEST_ASSERT_MSG_EQ(transaction->JettyBindTp(src, dst, id, false,
                                                           {kUrmaWriteRegressionSenderTpn}),
                                  true, "bind RTP");
        }

        if (m_rol && !m_ctp)
        {
            topo.senderPort->SetFaultCallBack(MakeCallback(&TransmitWireBytes));
            topo.receiverPort->SetFaultCallBack(MakeCallback(&TransmitWireBytes));
        }
        auto observer = MakeCallback(&WriteConfirmationTest::OnWire, this);
        topo.senderPort->TraceConnectWithoutContext("PktRcvNotify", observer.Bind(true));
        topo.receiverPort->TraceConnectWithoutContext("PktRcvNotify", observer.Bind(false));
        const uint32_t bytes = m_ctp && m_async ? UbCtpTransportConstraints{}.maxSegmentBytes + 64
                                                : m_ctp ? 64 : m_rol ? 2 * UB_WQE_TA_SEGMENT_BYTE + 8192 : 8192;
        m_slices = m_ctp && m_async ? 2 : !m_ctp && m_rol ? 3 : 1;
        m_data.resize(bytes);
        m_expected.resize(bytes);
        std::iota(m_expected.begin(), m_expected.end(), 1);
        if (m_async)
        {
            target->SetTargetExecutor(UbTargetExecutor(
                [this](Ptr<const UbWqeSegment> request, const UbTransactionRule&, UbTargetCompletion done) {
                    NS_TEST_EXPECT_MSG_EQ(request->GetRolRequester().has_value(), (m_rol && !m_ctp),
                                          "target resolved requester at RTP delivery");
                    auto length = request->GetLogicalBytes();
                    const auto offset = request->GetRemoteAddress();
                    NS_TEST_ASSERT_MSG_EQ((offset + length <= m_data.size()), true, "target range");
                    auto payload = request->GetExplicitPayload();
                    NS_TEST_ASSERT_MSG_NE(payload, nullptr, "target receives explicit bytes");
                    const bool last = offset + length == m_expected.size();
                    Simulator::Schedule(last ? MilliSeconds(1) : Time(0),
                                        [this, payload, offset, length, last, done]() {
                        if (last && m_ctp)
                        {
                            NS_TEST_EXPECT_MSG_EQ(m_taacks, m_slices - 1, "earlier TAACK received");
                            NS_TEST_ASSERT_MSG_NE(m_firstTaack, nullptr, "captured first response");
                            NS_TEST_EXPECT_MSG_EQ(m_requester->HandleReceivedPacket(m_firstTaack, 0),
                                                  false, "duplicate cannot acknowledge last slice");
                            NS_TEST_EXPECT_MSG_EQ(m_completions, 0u, "final slice still pending");
                        }
                        payload->CopyData(m_data.data() + offset, length);
                        ++m_writes;
                        done(UbWorkExecutionResult{});
                    });
                }));
        }
        auto wqe = function->CreateWqe(src, dst, bytes, 36, UbTransactionOpcode::WRITE);
        wqe->SetExplicitPayload(Create<Packet>(m_expected.data(), bytes));
        wqe->SetSrcEntityId(1);
        wqe->SetDstEntityId(1);
        wqe->SetPriority(7);
        wqe->SetSport(0);
        wqe->SetDport(0);
        auto result = m_ctp ? function->SubmitCtpWqe(wqe, id, key) : function->SubmitWqe(wqe, id);
        NS_TEST_ASSERT_MSG_EQ((result.status == UbWqeSubmissionStatus::ACCEPTED), true, "submit");
        if (m_ctp)
            sender->GetCtpTransportService()->StartJetty(jetty, key);
        Simulator::Stop(MilliSeconds(4));
        Simulator::Run();
        NS_TEST_EXPECT_MSG_EQ((m_packets >= (m_ctp ? 1u : 2u)), true, "request reaches target");
        NS_TEST_EXPECT_MSG_EQ(m_completions, 1u, "exactly one terminal");
        NS_TEST_EXPECT_MSG_EQ(m_taacks, (m_ctp || !m_rol ? m_slices : 0u), "independent TAACK count");
        NS_TEST_EXPECT_MSG_EQ(m_results, (!m_ctp && m_rol ? m_slices : 0u), "result TPACK count");
        NS_TEST_EXPECT_MSG_EQ(jetty->GetTaSsnSndUna(), m_slices, "all slices retired");
        NS_TEST_EXPECT_MSG_EQ(jetty->GetTaSsnSndNxt(), m_slices, "window empty");
        NS_TEST_EXPECT_MSG_EQ(transaction->GetActiveOperationCount(), 0u, "operations retired");
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_ctp, m_rol, m_async, m_cc;
    uint32_t m_slices{1};
    Ptr<Packet> m_firstTaack;
    Ptr<UbCtpTransportService> m_requester;
    std::vector<uint8_t> m_expected, m_data;
    uint32_t m_packets{}, m_results{}, m_taacks{}, m_writes{}, m_completions{};
    std::map<uint32_t, uint32_t> m_receivedMessages;
    uint32_t m_received{};
};

class CtpExplicitModeReadTest : public TestCase
{
  public:
    CtpExplicitModeReadTest() : TestCase("CTP READ follows the effective Jetty mode") {}

  private:
    void Complete(UbWqeCompletion result)
    {
        NS_TEST_EXPECT_MSG_EQ((result.outcome == UbWorkOutcome::COMPLETED), true, "READ success");
        NS_TEST_EXPECT_MSG_EQ(result.jettyNum, 2u, "explicit ROI Jetty");
        NS_TEST_EXPECT_MSG_EQ(result.wqeId, 2u, "accepted READ");
        ++m_completions;
    }

    void DoRun() override
    {
        auto topo = BuildLocalTpTopology();
        const auto src = topo.sender->GetId();
        const auto dst = topo.receiver->GetId();
        auto controller = topo.sender->GetObject<UbController>();
        auto function = controller->GetUbFunction();
        auto service = controller->GetCtpTransportService();
        const UbCtpEntityKey key{1, dst, 1, 7};
        function->SetAttribute("TransactionServiceMode", EnumValue(TransactionServiceMode::ROL));
        function->CreateJetty(src, dst, 1);
        function->CreateJetty(src, dst, 2, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROI);
        for (uint32_t id : {1u, 2u})
        {
            auto jetty = function->GetJetty(id);
            NS_TEST_ASSERT_MSG_EQ(service->PrepareJetty(jetty, key), true, "prepare requester");
            jetty->SetWqeCompletionCallback(MakeCallback(&CtpExplicitModeReadTest::Complete, this));
            auto wqe = function->CreateWqe(src, dst, 64, id, UbTransactionOpcode::READ);
            wqe->SetSrcEntityId(1);
            wqe->SetDstEntityId(1);
            wqe->SetPriority(7);
            wqe->SetSport(0);
            wqe->SetDport(0);
            const auto status = function->SubmitCtpWqe(wqe, id, key).status;
            const auto expected = id == 1 ? UbWqeSubmissionStatus::ROL_REQUIRES_WRITE
                                          : UbWqeSubmissionStatus::ACCEPTED;
            NS_TEST_ASSERT_MSG_EQ((status == expected), true, "effective mode controls admission");
            service->StartJetty(jetty, key);
        }
        Simulator::Stop(MilliSeconds(1));
        Simulator::Run();
        NS_TEST_EXPECT_MSG_EQ(m_completions, 1u, "explicit ROI READ completes once");
        Simulator::Destroy();
    }

    uint32_t m_completions{};
};

class RolResultTest : public TestCase
{
  public:
    RolResultTest() : TestCase("a later cumulative ACK cannot finish an earlier ROL slice") {}

  private:
    void Complete(UbWqeCompletion result)
    {
        m_outcomes[result.wqeId].push_back(result.outcome);
    }

    void ObserveAck(Ptr<Packet> original)
    {
        auto copy = original->Copy();
        UbDatalinkPacketHeader dl;
        copy->RemoveHeader(dl);
        if (dl.GetConfig() != static_cast<uint8_t>(UbDatalinkHeaderConfig::PACKET_IPV4))
            return;
        UbIpBasedNetworkHeader network;
        Ipv4Header ip;
        UdpHeader udp;
        UbTransportHeader header;
        copy->RemoveHeader(network);
        copy->RemoveHeader(ip);
        copy->RemoveHeader(udp);
        copy->PeekHeader(header);
        UbFlowTag tag;
        copy->PeekPacketTag(tag);
        if (tag.GetFlowId() == 41 || tag.GetFlowId() == 42)
        {
            NS_TEST_EXPECT_MSG_EQ(header.GetDestTpn(), kUrmaWriteRegressionSenderTpn, "shared TP");
            if (header.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA))
            {
                copy->RemoveHeader(header);
                UbFullTaHeader base;
                NS_TEST_ASSERT_MSG_EQ(DecodeFullTaBase(copy, base).IsSuccess(), true, "full TA");
                NS_TEST_EXPECT_MSG_EQ(base.isResponse, true, "ROI response");
                NS_TEST_EXPECT_MSG_EQ(+base.response.GetUbTransactionOpcode(), 0x11, "TAACK");
                NS_TEST_EXPECT_MSG_EQ(tag.GetFlowId(), 42u, "only ROI uses TAACK");
                ++m_sharedTaacks;
            }
            else if (header.GetRspSt() == 5)
            {
                NS_TEST_EXPECT_MSG_EQ(+header.GetRspInfo(), 2, "successful execution result");
                NS_TEST_EXPECT_MSG_EQ(tag.GetFlowId(), 41u, "only ROL uses result TPACK");
                ++m_sharedResults;
            }
            return;
        }
        if (header.GetRspSt() != 5 || tag.GetFlowId() != 43)
            return;
        ++m_wireErrors;
        std::clog << "result 5,1 TPN " << header.GetSrcTpn() << "->" << header.GetDestTpn()
                  << " PSN " << header.GetPsn() << " frame bytes " << original->GetSize() << '\n';
        NS_TEST_EXPECT_MSG_EQ(+header.GetRspInfo(), 1, "unrecoverable error on the wire");
        auto duplicate = WireCopy(copy);
        for (int variant = 0; variant < 4; ++variant)
        {
            auto invalid = WireCopy(copy);
            UbTransportHeader altered;
            invalid->RemoveHeader(altered);
            if (variant == 0)
                altered.SetSrcTpn(777);
            else if (variant == 1)
                altered.SetPsn(altered.GetPsn() + 1);
            else if (variant == 2)
                altered.SetRspSt(7);
            else
                invalid->AddAtEnd(Create<Packet>(1));
            invalid->AddHeader(altered);
            m_senderTp->RecvTpAck(invalid);
            NS_TEST_EXPECT_MSG_EQ(m_outcomes[43].empty(), true, "invalid result ignored");
        }
        copy->RemoveHeader(header);
        header.SetRspInfo(7);
        copy->AddHeader(header);
        m_senderTp->RecvTpAck(copy);
        NS_TEST_EXPECT_MSG_EQ(m_outcomes[43].empty(), true, "unknown result cannot succeed");
        Simulator::ScheduleNow(&UbTransportChannel::RecvTpAck, m_senderTp, duplicate);
    }

    void DoRun() override
    {
        auto topo = BuildLocalTpTopology();
        InstallStaticTpPair(topo);
        auto sender = topo.sender->GetObject<UbController>();
        auto function = sender->GetUbFunction();
        auto target = topo.receiver->GetObject<UbController>()->GetUbTransaction();
        auto transport = sender->GetTransportChannelManager()->GetTp(kUrmaWriteRegressionSenderTpn);
        m_senderTp = transport;
        topo.senderPort->TraceConnectWithoutContext("PktRcvNotify", MakeCallback(&RolResultTest::ObserveAck, this));
        auto src = topo.sender->GetId();
        auto dst = topo.receiver->GetId();
        for (uint32_t id : {1u, 2u, 3u})
        {
            auto mode = id == 3 ? TransactionServiceMode::ROI : TransactionServiceMode::ROL;
            function->CreateJetty(src, dst, id, UbJettyLifetime::REUSABLE, mode);
            NS_TEST_ASSERT_MSG_EQ(sender->GetUbTransaction()->JettyBindTp(src, dst, id, false,
                                   {kUrmaWriteRegressionSenderTpn}), true, "shared TP");
            function->GetJetty(id)->SetWqeCompletionCallback(MakeCallback(&RolResultTest::Complete, this));
        }
        target->SetTargetExecutor(UbTargetExecutor([this](Ptr<const UbWqeSegment> request,
            const UbTransactionRule&, UbTargetCompletion done) {
            const auto id = request->GetTaskId();
            ++m_executions[id];
            if (id == 40 && request->GetTaSsn() == 1)
            {
                m_deferred = done;
                return;
            }
            UbWorkExecutionResult result;
            if (id == 43)
                result.protocolStatus = UbTransactionProtocolStatus::UNRECOVERABLE;
            done(result);
        }));
        auto submit = [&](uint32_t jetty, uint32_t task, uint32_t bytes) {
            auto wqe = function->CreateWqe(src, dst, bytes, task, UbTransactionOpcode::WRITE);
            wqe->SetRemoteAddress(0);
            auto result = function->SubmitWqe(wqe, jetty);
            NS_TEST_EXPECT_MSG_EQ((result.status == UbWqeSubmissionStatus::ACCEPTED), true, "submit");
        };
        submit(1, 40, UB_WQE_TA_SEGMENT_BYTE + 64);
        Simulator::Schedule(MicroSeconds(20), [&] {
            submit(2, 41, 64);
            submit(3, 42, 64);
        });
        Simulator::Schedule(MicroSeconds(50), [&, this] {
            NS_TEST_EXPECT_MSG_EQ(m_executions[40], 2u, "both slices arrived");
            NS_TEST_EXPECT_MSG_EQ(m_outcomes[40].size(), 0u, "one result still missing");
            NS_TEST_EXPECT_MSG_EQ(m_outcomes[41].size(), 1u, "independent ROL success");
            NS_TEST_EXPECT_MSG_EQ(m_outcomes[42].size(), 1u, "independent ROI success");
            NS_TEST_EXPECT_MSG_EQ(transport->GetPsnSndUnaForTest(), transport->GetPsnSndNxtForTest(),
                                  "later traffic cumulatively ACKed all data");
            NS_TEST_ASSERT_MSG_EQ(m_deferred.IsNull(), false, "delayed slice reached target");
            m_deferred(UbWorkExecutionResult{});
            m_deferred(UbWorkExecutionResult{});
            m_deferred = {};
        });
        Simulator::Schedule(MicroSeconds(100), [&] { submit(2, 43, 64); });
        Simulator::Stop(MilliSeconds(2));
        Simulator::Run();
        for (auto id : {40u, 41u, 42u, 43u})
        {
            NS_TEST_ASSERT_MSG_EQ(m_outcomes[id].size(), 1u, "one terminal for " << id);
            NS_TEST_EXPECT_MSG_EQ((m_outcomes[id][0] == (id == 43 ? UbWorkOutcome::FAILED :
                                   UbWorkOutcome::COMPLETED)), true, "correct terminal for " << id);
        }
        NS_TEST_EXPECT_MSG_EQ(sender->GetUbTransaction()->GetResidentSegmentCount(), 0u, "all retired");
        NS_TEST_EXPECT_MSG_EQ(m_wireErrors, 1u, "one original error result");
        NS_TEST_EXPECT_MSG_EQ(m_sharedTaacks, 1u, "one shared-TP ROI TAACK");
        NS_TEST_EXPECT_MSG_EQ(m_sharedResults, 1u, "one shared-TP ROL result TPACK");
        m_senderTp = nullptr;
        Simulator::Destroy();
    }
    Ptr<UbTransportChannel> m_senderTp;
    uint32_t m_wireErrors{}, m_sharedTaacks{}, m_sharedResults{};
    UbTargetCompletion m_deferred;
    std::map<uint32_t, uint32_t> m_executions;
    std::map<uint32_t, std::vector<UbWorkOutcome>> m_outcomes;
};

// Submit through the public WQE API so ordering and routing are exercised end to end.
Ptr<UbWqe>
MakeCtpWrite(Ptr<UbFunction> function, uint32_t src, uint32_t dst, uint32_t task,
             uint32_t bytes, OrderType order)
{
    auto wqe = function->CreateWqe(src, dst, bytes, task, UbTransactionOpcode::WRITE);
    wqe->SetOrderType(order);
    wqe->SetRemoteAddress(uint64_t{task} << 20);
    wqe->SetSrcEntityId(1);
    wqe->SetDstEntityId(1);
    wqe->SetPriority(7);
    wqe->SetSport(CTP_WILDCARD_PORT);
    wqe->SetDport(CTP_WILDCARD_PORT);
    return wqe;
}

class CtpRolSameTargetOrderTest : public TestCase
{
  public:
    explicit CtpRolSameTargetOrderTest(bool firstStrong)
        : TestCase(firstStrong ? "CTP SO waits for a segmented SO and subsequent RO"
                               : "CTP SO waits for both preceding RO writes"),
          m_firstStrong(firstStrong)
    {
    }

  private:
    void Complete(UbWqeCompletion event)
    {
        NS_TEST_EXPECT_MSG_EQ((event.outcome == UbWorkOutcome::COMPLETED), true, "WQE success");
        m_completions[event.jettyNum].push_back(event.wqeId);
    }

    void ObserveRoute(Ptr<Packet> original)
    {
        auto copy = original->Copy();
        UbDatalinkPacketHeader dl;
        copy->RemoveHeader(dl);
        if (dl.GetConfig() != static_cast<uint8_t>(UbDatalinkHeaderConfig::PACKET_CNA16))
            return;
        UbFlowTag tag;
        if (copy->PeekPacketTag(tag))
            m_routes[tag.GetFlowId()].push_back(dl.GetRoutingType());
    }

    void DoRun() override
    {
        auto topo = BuildLocalTpTopology();
        const auto src = topo.sender->GetId();
        const auto dst = topo.receiver->GetId();
        auto sender = topo.sender->GetObject<UbController>();
        auto fn = sender->GetUbFunction();
        auto service = sender->GetCtpTransportService();
        service->SetRoutingType(RoutingType::PER_PACKET_SHORTEST_PATHS);
        const UbCtpEntityKey key{1, dst, 1, 7};
        for (uint32_t id : {3u, 4u})
        {
            fn->CreateJetty(src, dst, id, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            auto jetty = fn->GetJetty(id);
            NS_TEST_ASSERT_MSG_EQ(service->PrepareJetty(jetty, key), true, "prepare");
            jetty->SetWqeCompletionCallback(MakeCallback(&CtpRolSameTargetOrderTest::Complete, this));
        }
        topo.receiverPort->TraceConnectWithoutContext(
            "PktRcvNotify", MakeCallback(&CtpRolSameTargetOrderTest::ObserveRoute, this));
        auto target = topo.receiver->GetObject<UbController>()->GetUbTransaction();
        target->SetTargetExecutor(UbTargetExecutor([this](Ptr<const UbWqeSegment> op,
            const UbTransactionRule&, UbTargetCompletion done) {
            const auto id = op->GetTaskId();
            m_starts[id].push_back(Simulator::Now());
            const auto order = m_orders.at(id);
            // The target sees the actual decoded BTAH, independently of the WQE.
            NS_TEST_EXPECT_MSG_EQ((op->GetOrderType() == order), true, "wire order");
            const bool lastSlice = id == 90 && op->GetRemoteAddress() > (uint64_t{id} << 20);
            Time delay = lastSlice ? MicroSeconds(100) : Time(0);
            if (id == 91)
                delay = MicroSeconds(200);
            Simulator::Schedule(delay, [this, id, done] {
                m_ends[id].push_back(Simulator::Now());
                done(UbWorkExecutionResult{});
            });
        }));
        auto submit = [&](uint32_t jetty, uint32_t id, uint32_t bytes, OrderType order) {
            m_orders[id] = order;
            auto wqe = MakeCtpWrite(fn, src, dst, id, bytes, order);
            const auto result = fn->SubmitCtpWqe(wqe, jetty, key);
            NS_TEST_EXPECT_MSG_EQ((result.status == UbWqeSubmissionStatus::ACCEPTED), true, "submit");
        };
        // Check the configured Entity, even when the service default still says per-flow.
        service->ConfigureRoutingPolicy(key, RoutingType::PER_PACKET_SHORTEST_PATHS);
        auto invalid = MakeCtpWrite(fn, src, dst, 5, 64, OrderType::ORDER_RELAX);
        NS_TEST_ASSERT_MSG_EQ((fn->SubmitCtpWqe(invalid, 3, key).status ==
                               UbWqeSubmissionStatus::CTP_ORDER_REQUIRES_PER_FLOW), true,
                              "reject ordered packet spraying before reserving a WQE");
        submit(4, 5, 64, OrderType::ORDER_NO);
        // Keep the path in effect through actual transmission.
        Simulator::Schedule(MicroSeconds(5), [&] {
            service->ConfigureRoutingPolicy(key, RoutingType::PER_FLOW_SHORTEST_PATHS);
            submit(3, 91, 64, OrderType::ORDER_NO); // unrelated gap in the ACK frontier
            submit(3, 90, UbCtpTransportConstraints{}.maxSegmentBytes + 64,
                   m_firstStrong ? OrderType::ORDER_STRONG : OrderType::ORDER_RELAX);
            submit(3, 70, 64, OrderType::ORDER_RELAX);
            submit(3, 12, 64, OrderType::ORDER_STRONG);
            submit(3, 13, 64, OrderType::ORDER_NO);
            submit(4, 14, 64, OrderType::ORDER_STRONG);
        });
        Simulator::Schedule(MicroSeconds(20), [&] {
            // Neither preparing a sibling nor answering a reverse per-packet request
            // can replace the local route used by the pending SO.
            fn->CreateJetty(src, dst, 6, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            NS_TEST_ASSERT_MSG_EQ(service->PrepareJetty(fn->GetJetty(6), key), true, "sibling");
            auto peer = topo.receiver->GetObject<UbController>();
            auto remote = peer->GetUbFunction();
            auto reverse = peer->GetCtpTransportService();
            const UbCtpEntityKey reverseKey{1, src, 1, 7};
            remote->CreateJetty(dst, src, 7, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            auto jetty = remote->GetJetty(7);
            NS_TEST_ASSERT_MSG_EQ(reverse->PrepareJetty(jetty, reverseKey), true, "reverse path");
            reverse->ConfigureRoutingPolicy(reverseKey, RoutingType::PER_PACKET_SHORTEST_PATHS);
            jetty->SetWqeCompletionCallback(MakeCallback(&CtpRolSameTargetOrderTest::Complete, this));
            auto wqe = MakeCtpWrite(remote, dst, src, 99, 64, OrderType::ORDER_NO);
            NS_TEST_ASSERT_MSG_EQ((remote->SubmitCtpWqe(wqe, 7, reverseKey).status ==
                                   UbWqeSubmissionStatus::ACCEPTED), true, "reverse NO");
        });
        Simulator::Stop(MilliSeconds(1));
        Simulator::Run();

        for (uint32_t id : {91u, 90u, 70u, 12u, 13u, 14u, 5u})
        {
            const unsigned slices = id == 90 ? 2 : 1;
            NS_TEST_ASSERT_MSG_EQ(m_starts[id].size(), slices, "executor entries for " << id);
            NS_TEST_ASSERT_MSG_EQ(m_ends[id].size(), slices, "executed slices for " << id);
            NS_TEST_ASSERT_MSG_EQ(m_routes[id].size(), slices, "wire requests for " << id);
            const auto route = id == 5 ? RoutingType::PER_PACKET_SHORTEST_PATHS
                                       : RoutingType::PER_FLOW_SHORTEST_PATHS;
            for (auto observed : m_routes[id])
                NS_TEST_EXPECT_MSG_EQ((observed == route), true, "effective wire routing type");
        }
        const auto aDone = *std::max_element(m_ends[90].begin(), m_ends[90].end());
        NS_TEST_EXPECT_MSG_EQ((m_starts[12][0] >= std::max(aDone, m_ends[70][0])), true,
                              "SO starts after all earlier ordered slices finish");
        for (auto id : {70u, 13u, 14u})
            NS_TEST_EXPECT_MSG_EQ((m_starts[id][0] < aDone), true, "independent execution " << id);
        NS_TEST_EXPECT_MSG_EQ((m_starts[12][0] < m_ends[91][0]), true,
                              "unrelated NO confirmation does not gate SO execution");
        const std::vector<uint32_t> expected{91, 90, 70, 12, 13};
        const std::vector<uint32_t> other{5, 14};
        NS_TEST_EXPECT_MSG_EQ((m_completions[7] == std::vector<uint32_t>{99}), true, "reverse NO");
        NS_TEST_ASSERT_MSG_EQ(m_routes[99].size(), 1u, "reverse TAACK received");
        NS_TEST_EXPECT_MSG_EQ((m_routes[99][0] == RoutingType::PER_PACKET_SHORTEST_PATHS), true,
                              "response follows its request routing type");
        NS_TEST_EXPECT_MSG_EQ((m_completions[3] == expected), true, "terminals in submission order");
        NS_TEST_EXPECT_MSG_EQ((m_completions[4] == other), true, "other Jetty completes once");
        Simulator::Destroy();
    }

    bool m_firstStrong;
    std::map<uint32_t, std::vector<Time>> m_starts, m_ends;
    std::map<uint32_t, std::vector<uint32_t>> m_completions;
    std::map<uint32_t, std::vector<RoutingType>> m_routes;
    std::map<uint32_t, OrderType> m_orders;
};

class CtpRolCrossTargetOrderTest : public TestCase
{
  public:
    explicit CtpRolCrossTargetOrderTest(OrderType firstOrder)
        : TestCase(firstOrder == OrderType::ORDER_RELAX ? "CTP unbound RO then SO across targets"
                                                        : "CTP unbound SO then SO across targets"),
          m_firstOrder(firstOrder)
    {
    }

  private:
    void Record(uint32_t node, const char* event, uint32_t task, uint32_t sequence)
    {
        m_trace << Simulator::Now().GetPicoSeconds() << ',' << node << ',' << event << ','
                << task << ',' << sequence << '\n';
    }

    void Complete(UbWqeCompletion event)
    {
        m_terminals[event.jettyNum].push_back(event.wqeId);
        m_outcomes[event.wqeId].push_back(event.outcome);
        Record(m_source, event.outcome == UbWorkOutcome::COMPLETED ? "success" : "abort",
               event.wqeId, event.jettyNum);
    }

    void Ack(uint32_t node, uint32_t task, uint32_t, uint32_t, uint32_t, uint32_t,
             uint32_t, uint32_t tassn, uint32_t, uint32_t, uint32_t)
    {
        m_acks[task].push_back(tassn);
        Record(node, "valid-TAACK", task, tassn);
    }

    void InstallTarget(Ptr<Node> node)
    {
        const uint32_t target = node->GetId();
        auto tx = node->GetObject<UbController>()->GetUbTransaction();
        tx->SetTargetExecutor(UbTargetExecutor([this, target](Ptr<const UbWqeSegment> op,
            const UbTransactionRule&, UbTargetCompletion done) {
            const auto task = op->GetTaskId();
            const auto ssn = op->GetTaSsn();
            NS_TEST_EXPECT_MSG_EQ(target, m_destinations.at(task), "correct target executor");
            if (task == 30)
            {
                const std::vector<uint32_t> allValid{1, 2, 0};
                NS_TEST_EXPECT_MSG_EQ((m_acks[80] == allValid), true,
                                      "all three valid TAACKs precede B entering target 2");
            }
            m_starts[task].push_back(Simulator::Now());
            m_requesters[task].insert(*op->GetCtpRcid());
            Record(target, "start", task, ssn);
            Time delay(0);
            if (task == 80 && ssn == 0)
                delay = MicroSeconds(20);
            if (task == 61)
                delay = MicroSeconds(100);
            Simulator::Schedule(delay, [this, target, task, ssn, done] {
                m_ends[task].push_back(Simulator::Now());
                Record(target, "done", task, ssn);
                done(UbWorkExecutionResult{});
            });
        }));
    }

    void CheckMissingResponse(Ptr<UbController> sender, Ptr<Node> first, Ptr<Node> second,
                              uint32_t rcid)
    {
        auto service = sender->GetCtpTransportService();
        auto tx = sender->GetUbTransaction();
        UbCtpEntityKey owner;
        std::string reason;
        auto request = tx->FindCtpOutstanding(rcid, 0, owner, reason);
        NS_TEST_ASSERT_MSG_NE(request, nullptr, "the delayed valid TAACK is still outstanding");
        const std::vector<uint32_t> later{1, 2};
        NS_TEST_ASSERT_MSG_EQ((m_acks[80] == later), true, "later TAACKs already validated");
        NS_TEST_ASSERT_MSG_EQ(m_ends[80].size(), 3u, "target has executed all slices of A");
        NS_TEST_ASSERT_MSG_EQ(m_starts[30].empty(), true, "B still gated by the missing TAACK");
        NS_TEST_EXPECT_MSG_EQ(m_outcomes[40].empty(), true, "later NO waits for callback prefix");

        // Use the production response builder and wire parser for every rejected variation.
        auto reject = [&](Ptr<Node> peer, uint32_t requester, uint32_t seq) {
            auto remote = peer->GetObject<UbController>();
            auto response = remote->GetUbTransaction()->BuildTransactionResponse(
                UINT32_MAX, request, *FindTransactionRule(UbTransactionOpcode::WRITE), {});
            response->SetRequestTassn(seq);
            response->SetCtpRequesterIdentity(requester, request->GetCtpRcType());
            auto packet = remote->GetCtpTransportService()->BuildResponsePacketForTest(
                response, {1, m_source, 1, 7});
            NS_TEST_EXPECT_MSG_EQ(service->HandleReceivedPacket(packet, 0), false,
                                  "invalid TAACK rejected at wire ingress");
        };
        reject(first, rcid, 2);         // duplicate of an already confirmed slice
        reject(first, rcid, 31);        // outside the active window
        reject(first, 0xfffff, 0);      // unallocated requester
        reject(second, rcid, 0);        // correct sequence from the wrong peer
        NS_TEST_EXPECT_MSG_EQ(tx->FindCtpOutstanding(rcid, 0, owner, reason), request,
                              "all invalid responses leave the same slice outstanding");
    }

    void DoRun() override
    {
        Config::Reset();
        GlobalValue::Bind("UB_CC_ENABLED", BooleanValue(false));
        m_trace.open(CreateTempDirFilename("execution.csv"));
        NS_TEST_ASSERT_MSG_EQ(m_trace.is_open(), true, "open executor and requester event log");
        m_trace << "time_ps,node,event,task,tassn_or_terminal_jetty\n";

        auto source = CreateObject<Node>();
        auto first = CreateObject<Node>();
        auto second = CreateObject<Node>();
        auto sw = CreateObject<Node>();
        InitNode(sw, UB_SWITCH, 3);
        const std::array<Ptr<Node>, 3> endpoints{source, first, second};
        for (uint16_t port = 0; port < endpoints.size(); ++port)
        {
            auto node = endpoints[port];
            InitNode(node, UB_DEVICE, 1);
            auto link = CreateObject<UbLink>();
            DynamicCast<UbPort>(node->GetDevice(0))->Attach(link);
            DynamicCast<UbPort>(sw->GetDevice(port))->Attach(link);
            AddShortestRoute(sw, node->GetId(), 0, port);
            for (auto peer : endpoints)
                if (peer != node)
                    AddShortestRoute(node, peer->GetId(), 0, 0);
        }
        m_source = source->GetId();
        InstallTarget(first);
        InstallTarget(second);
        auto sender = source->GetObject<UbController>();
        auto fn = sender->GetUbFunction();
        auto tx = sender->GetUbTransaction();
        auto ctp = sender->GetCtpTransportService();
        auto key = ctp->MakeSourceGroupKeyForRequest({1, first->GetId(), 1, 7});
        auto prepare = [&](uint32_t id) {
            fn->CreateJetty(m_source, id, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            auto jetty = fn->GetJetty(id);
            NS_TEST_ASSERT_MSG_EQ(ctp->PrepareJetty(jetty, key), true, "unbound requester");
            jetty->SetWqeCompletionCallback(MakeCallback(&CtpRolCrossTargetOrderTest::Complete, this));
        };
        prepare(3);
        prepare(4);
        auto jetty = fn->GetJetty(3);
        const uint32_t oldRcid = *tx->GetCtpRequesterRcid(3);
        ctp->TraceConnectWithoutContext("LastPacketACKsNotify",
                                       MakeCallback(&CtpRolCrossTargetOrderTest::Ack, this));
        ctp->SetAttribute("DelayTaAckSrcNode", UintegerValue(m_source));
        ctp->SetAttribute("DelayTaAckSequence", UintegerValue(0));
        ctp->SetAttribute("DelayTaAckTime", TimeValue(MicroSeconds(100)));

        auto submit = [&](uint32_t id, Ptr<Node> peer, uint32_t task, OrderType order, uint32_t bytes) {
            m_destinations[task] = peer->GetId();
            auto write = MakeCtpWrite(fn, m_source, peer->GetId(), task, bytes, order);
            NS_TEST_ASSERT_MSG_EQ((fn->SubmitCtpWqe(write, id, key).status ==
                                   UbWqeSubmissionStatus::ACCEPTED), true, "submit");
        };
        const uint32_t threeSlices = 2 * UbCtpTransportConstraints{}.maxSegmentBytes + 64;
        submit(3, first, 80, m_firstOrder, threeSlices);
        submit(3, second, 30, OrderType::ORDER_STRONG, 64);
        submit(3, second, 40, OrderType::ORDER_NO, 64);
        submit(4, second, 50, OrderType::ORDER_STRONG, 64);
        Simulator::Schedule(MicroSeconds(50), [&] {
            CheckMissingResponse(sender, first, second, oldRcid);
            NS_TEST_EXPECT_MSG_EQ(jetty->GetTaSsnSndUna(), 0u, "shared window has a hole");
            NS_TEST_EXPECT_MSG_EQ(jetty->GetTaSsnSndNxt(), 4u, "three A slices and independent NO");
        });
        Simulator::Schedule(MicroSeconds(200), [&] {
            const std::vector<uint32_t> expected{80, 30, 40};
            NS_TEST_ASSERT_MSG_EQ((m_terminals[3] == expected), true, "single submission prefix");
            NS_TEST_ASSERT_MSG_EQ(jetty->GetTaSsnSndUna(), 5u, "all five slices confirmed");
            NS_TEST_ASSERT_MSG_EQ(jetty->GetTaSsnSndNxt(), 5u, "shared window drained");
            submit(3, first, 61, OrderType::ORDER_RELAX, 64);
            submit(3, second, 62, OrderType::ORDER_STRONG, 64);
        });
        Simulator::Schedule(MicroSeconds(210), [&] {
            NS_TEST_ASSERT_MSG_EQ(m_starts[61].size(), 1u, "old predecessor is executing");
            NS_TEST_ASSERT_MSG_EQ(m_starts[62].empty(), true, "old SO still blocked");
            NS_TEST_ASSERT_MSG_EQ((fn->DestroyJetty(3, UbDestroyReason::ERROR) ==
                                   UbDestroyStatus::COMPLETED), true, "destroy pending generation");
            prepare(3);
            NS_TEST_ASSERT_MSG_NE(*tx->GetCtpRequesterRcid(3), oldRcid, "fresh RCID");
            submit(3, second, 63, OrderType::ORDER_STRONG, 64);
        });
        Simulator::Stop(MilliSeconds(1));
        Simulator::Run();

        NS_TEST_ASSERT_MSG_EQ(m_starts[30].size(), 1u, "B executed exactly once");
        NS_TEST_ASSERT_MSG_EQ(m_ends[80].size(), 3u, "all A slices completed");
        const auto lastA = *std::max_element(m_ends[80].begin(), m_ends[80].end());
        NS_TEST_EXPECT_MSG_EQ((m_starts[30][0] >= lastA), true, "target 2 waits for target 1");
        const std::vector<uint32_t> ackOrder{1, 2, 0};
        NS_TEST_EXPECT_MSG_EQ((m_acks[80] == ackOrder), true, "final valid TAACK releases B");
        for (auto task : {40u, 50u})
        {
            NS_TEST_ASSERT_MSG_EQ(m_starts[task].size(), 1u, "independent write executed");
            NS_TEST_EXPECT_MSG_EQ((m_starts[task][0] < lastA), true, "independent progress");
        }
        for (auto task : {80u, 30u, 40u})
            NS_TEST_EXPECT_MSG_EQ((m_requesters[task] == std::set<uint32_t>{oldRcid}), true,
                                  "same wire requester at both destinations");
        for (auto task : {80u, 30u, 40u, 50u, 63u})
            NS_TEST_EXPECT_MSG_EQ((m_outcomes[task] == std::vector{UbWorkOutcome::COMPLETED}), true,
                                  "exactly one success for " << task);
        for (auto task : {61u, 62u})
            NS_TEST_EXPECT_MSG_EQ((m_outcomes[task] == std::vector{UbWorkOutcome::FAILED}), true,
                                  "one typed abort for " << task);
        NS_TEST_EXPECT_MSG_EQ(m_starts[62].empty(), true, "retired SO never executes");
        NS_TEST_ASSERT_MSG_EQ(m_starts[63].size(), 1u, "fresh SO executed once");
        NS_TEST_ASSERT_MSG_EQ(m_ends[61].size(), 1u, "old target eventually responded");
        NS_TEST_EXPECT_MSG_EQ((m_starts[63][0] < m_ends[61][0]), true, "no inherited dependency");
        NS_TEST_EXPECT_MSG_EQ(fn->GetJetty(3)->IsIdle(), true, "fresh window drained");
        m_trace.close();
        Simulator::Destroy();
        Config::Reset();
    }

    OrderType m_firstOrder;
    uint32_t m_source{};
    std::ofstream m_trace;
    std::map<uint32_t, uint32_t> m_destinations;
    std::map<uint32_t, std::vector<Time>> m_starts, m_ends;
    std::map<uint32_t, std::set<uint32_t>> m_requesters;
    std::map<uint32_t, std::vector<uint32_t>> m_terminals, m_acks;
    std::map<uint32_t, std::vector<UbWorkOutcome>> m_outcomes;
};

class WriteConfirmationSuite : public TestSuite
{
  public:
    explicit WriteConfirmationSuite(bool controls)
        : TestSuite(controls ? "unified-bus-write-confirmation-controls" : "unified-bus-rol-write",
                    Type::UNIT)
    {
        if (controls)
        {
            for (auto order : {OrderType::ORDER_RELAX, OrderType::ORDER_STRONG})
                AddTestCase(new CtpRolCrossTargetOrderTest(order), TestCase::Duration::QUICK);
            AddTestCase(new CtpRolSameTargetOrderTest(false), TestCase::Duration::QUICK);
            AddTestCase(new CtpRolSameTargetOrderTest(true), TestCase::Duration::QUICK);
            AddTestCase(new CtpExplicitModeReadTest(), TestCase::Duration::QUICK);
            AddTestCase(new WriteConfirmationTest(false, false, true), TestCase::Duration::QUICK);
            AddTestCase(new WriteConfirmationTest(true, true, false), TestCase::Duration::QUICK);
            AddTestCase(new WriteConfirmationTest(true, true, true), TestCase::Duration::QUICK);
        }
        else
        {
            AddTestCase(new WriteConfirmationTest(false, true, true), TestCase::Duration::QUICK);
            AddTestCase(new WriteConfirmationTest(false, true, true, true), TestCase::Duration::QUICK);
            AddTestCase(new RolResultTest(), TestCase::Duration::QUICK);
        }
    }
};

class RolBindingTest : public TestCase
{
  public:
    RolBindingTest() : TestCase("per-Jetty RTP mode, rollback and pre-admission checks") {}
    void DoRun() override
    {
        auto topology = BuildLocalTpTopology();
        InstallStaticTpPair(topology);
        auto controller = topology.sender->GetObject<UbController>();
        auto function = controller->GetUbFunction();
        auto tx = controller->GetUbTransaction();
        auto target = topology.receiver->GetObject<UbController>()->GetTransportChannelManager()
                         ->GetTp(kUrmaWriteRegressionReceiverTpn);
        auto src = topology.sender->GetId();
        auto dst = topology.receiver->GetId();
        uint32_t nextId = 10;
        for (auto mode : {TransactionServiceMode::ROL, TransactionServiceMode::ROI})
        {
            function->SetAttribute("TransactionServiceMode", EnumValue(mode));
            const auto other = mode == TransactionServiceMode::ROI ? TransactionServiceMode::ROL
                                                                   : TransactionServiceMode::ROI;
            for (bool bound : {true, false})
            {
                const auto id = nextId++;
                if (bound)
                {
                    function->CreateJetty(src, dst, id);
                    function->CreateJetty(src, dst, nextId++, UbJettyLifetime::REUSABLE, other);
                }
                else
                {
                    function->CreateJetty(src, id);
                    function->CreateJetty(src, nextId++, UbJettyLifetime::REUSABLE, other);
                }
                NS_TEST_EXPECT_MSG_EQ((tx->GetTransactionServiceMode(id) == mode), true, "inherit");
                NS_TEST_EXPECT_MSG_EQ((tx->GetTransactionServiceMode(id + 1) == other), true,
                                      "explicit override");
            }
        }
        NS_TEST_EXPECT_MSG_EQ((tx->GetTransactionServiceMode(10) == TransactionServiceMode::ROL),
                              true, "live generation retains its original mode");
        function->CreateJetty(src, dst, 1);
        function->CreateJetty(src, dst, 2, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
        NS_TEST_ASSERT_MSG_EQ(tx->JettyBindTp(src, dst, 1, false, {101}), true, "default ROI");
        NS_TEST_ASSERT_MSG_EQ(tx->JettyBindTp(src, dst, 2, true, {101, 999}), false, "bad member");
        NS_TEST_ASSERT_MSG_EQ(target->HasRolRequester(2), false, "no partial binding");
        NS_TEST_ASSERT_MSG_EQ(tx->JettyBindTp(src, dst, 2, false, {101}), true, "explicit ROL");
        NS_TEST_ASSERT_MSG_EQ(tx->JettyBindTp(src, dst, 2, false, {101}), true, "same binding");
        NS_TEST_EXPECT_MSG_EQ(target->HasRolRequester(1), false, "ROI on same TP");
        NS_TEST_EXPECT_MSG_EQ(target->HasRolRequester(2), true, "peer registered");
        for (auto op : {UbTransactionOpcode::READ, UbTransactionOpcode::WRITE_WITH_REMOTE_SYNC,
                        UbTransactionOpcode::ATOMIC_LOAD})
        {
            auto wqe = function->CreateWqe(src, dst, 8, 36, op);
            auto result = function->SubmitWqe(wqe, 2);
            NS_TEST_EXPECT_MSG_EQ((result.status != UbWqeSubmissionStatus::ACCEPTED), true,
                                  "ROL accepts ordinary WRITE");
            NS_TEST_EXPECT_MSG_EQ(wqe->IsLifecycleManaged(), false, "no lease");
        }
        NS_TEST_EXPECT_MSG_EQ(tx->GetActiveOperationCount(), 0u, "no operation");
        NS_TEST_EXPECT_MSG_EQ(function->GetJetty(2)->GetActiveWqeCount(), 0u, "nothing queued");
        InstallAdditionalTpPair(topology, 103, 204);
        function->CreateJetty(src, dst, 4, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
        NS_TEST_ASSERT_MSG_EQ(tx->JettyBindTp(src, dst, 4, true, {101,103}), true, "ROL TPG");
        NS_TEST_EXPECT_MSG_EQ(topology.receiver->GetObject<UbController>()->GetTransportChannelManager()
                                  ->GetTp(204)->HasRolRequester(4), true, "second member registered");
        for (auto order : {OrderType::ORDER_RELAX, OrderType::ORDER_STRONG})
        {
            auto ordered = function->CreateWqe(src, dst, 64, 37, UbTransactionOpcode::WRITE);
            ordered->SetOrderType(order);
            NS_TEST_EXPECT_MSG_EQ((function->SubmitWqe(ordered, 4).status ==
                                  UbWqeSubmissionStatus::ROL_ORDER_REQUIRES_SINGLE_TP), true,
                                  "ordered admission rejects a multi-member binding");
            NS_TEST_EXPECT_MSG_EQ(ordered->IsLifecycleManaged(), false, "rejection before leasing");
        }
        for (auto id : {1u, 2u, 4u})
        {
            auto write = function->CreateWqe(src, dst, 64, id, UbTransactionOpcode::WRITE);
            NS_TEST_ASSERT_MSG_EQ((function->SubmitWqe(write, id).status ==
                                  UbWqeSubmissionStatus::ACCEPTED), true, "ordinary WRITE accepted");
        }
        auto receiverTx = topology.receiver->GetObject<UbController>()->GetUbTransaction();
        std::set<uint32_t> observed;
        receiverTx->SetTargetExecutor(UbTargetExecutor(
            [this, &observed](Ptr<const UbWqeSegment> segment, const UbTransactionRule&, UbTargetCompletion done) {
                const auto id = segment->GetOriginJettyNum();
                observed.insert(id);
                NS_TEST_EXPECT_MSG_EQ(segment->GetRolRequester().has_value(), (id != 1),
                                      "target resolves each WRITE by request RCID");
                done(UbWorkExecutionResult{});
            }));
        Simulator::Stop(MilliSeconds(2));
        Simulator::Run();
        NS_TEST_EXPECT_MSG_EQ(observed.size(), 3u, "all requesters reached target");
        // Another sender can use the same wire RCID and source TPN towards this node.
        LocalTpTopology second = topology;
        second.sender = CreateObject<Node>();
        InitNode(second.sender, UB_DEVICE, 1);
        second.senderPort = DynamicCast<UbPort>(second.sender->GetDevice(0));
        InstallAdditionalTpPair(second, 101, 208);
        auto secondController = second.sender->GetObject<UbController>();
        secondController->GetUbFunction()->CreateJetty(second.sender->GetId(), dst, 2);
        NS_TEST_ASSERT_MSG_EQ(secondController->GetUbTransaction()->JettyBindTp(
                                  second.sender->GetId(), dst, 2, false, {101}),
                              true, "independent ROI binding with same identifiers");
        NS_TEST_EXPECT_MSG_EQ(topology.receiver->GetObject<UbController>()->GetTransportChannelManager()
                                  ->GetTp(208)->HasRolRequester(2), false, "different requester node");
        NS_TEST_EXPECT_MSG_EQ(target->HasRolRequester(2), true, "first requester remains ROL");

        // The first registration succeeds before the missing peer of the second TP rejects.
        InstallAdditionalTpPair(topology, 109, 210);
        controller->GetTransportChannelManager()->CreateTp(src, dst, 0, 0, kUrmaWriteRegressionPriority,
            105, 206, UbCongestionControl::Create(UB_DEVICE));
        function->CreateJetty(src, dst, 6, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
        NS_TEST_EXPECT_MSG_EQ(tx->JettyBindTp(src, dst, 6, true, {109, 105}), false, "bind rollback");
        NS_TEST_EXPECT_MSG_EQ(tx->HasJettyTpBinding(6), false, "sender released group");
        NS_TEST_EXPECT_MSG_EQ(topology.receiver->GetObject<UbController>()->GetTransportChannelManager()
                                  ->GetTp(210)->HasRolRequester(6), false, "first member rolled back");
        function->DestroyJetty(2);
        NS_TEST_EXPECT_MSG_EQ(target->HasRolRequester(2), false, "registration retired");
        NS_TEST_EXPECT_MSG_EQ(tx->HasJettyTpBinding(1), true, "neighbor unaffected");
        Simulator::Destroy();
    }
};
class RolPeerBindingTest : public TestCase
{
  public:
    RolPeerBindingTest() : TestCase("RTP ROL binds and admits writes only to the requested peer") {}

    void DoRun() override
    {
        auto topology = BuildLocalTpTopology();
        InstallStaticTpPair(topology);
        InstallAdditionalTpPair(topology, 103, 204);
        auto controller = topology.sender->GetObject<UbController>();
        auto function = controller->GetUbFunction();
        auto tx = controller->GetUbTransaction();
        const auto src = topology.sender->GetId();
        const auto dst = topology.receiver->GetId();
        auto other = CreateObject<Node>();
        InitNode(other, UB_DEVICE, 1);

        function->CreateJetty(src, other->GetId(), 1, UbJettyLifetime::REUSABLE,
                              TransactionServiceMode::ROL);
        const bool bound = tx->JettyBindTp(src, dst, 1, false, {101});
        NS_TEST_EXPECT_MSG_EQ(bound, false, "the TP peer differs from the Jetty destination");
        NS_TEST_EXPECT_MSG_EQ(tx->HasJettyTpBinding(1), false, "no local binding published");
        auto target = topology.receiver->GetObject<UbController>()->GetTransportChannelManager();
        NS_TEST_EXPECT_MSG_EQ(target->GetTp(202)->HasRolRequester(1), false,
                              "no registration at the wrong peer");

        for (bool multiPath : {false, true})
        {
            const uint32_t id = multiPath ? 3 : 2;
            const std::vector<uint32_t> tpns = multiPath ? std::vector<uint32_t>{101, 103}
                                                         : std::vector<uint32_t>{101};
            function->CreateJetty(src, id, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            const bool boundToPeer = tx->JettyBindTp(src, dst, id, multiPath, tpns);
            NS_TEST_ASSERT_MSG_EQ(boundToPeer, true, "bind a destination-unbound Jetty");
            auto wrong = function->CreateWqe(src, other->GetId(), 64, id);
            const auto rejected = function->SubmitWqe(wrong, id);
            NS_TEST_EXPECT_MSG_EQ((rejected.status == UbWqeSubmissionStatus::JETTY_BINDING_MISMATCH),
                                  true, "reject a WRITE to a different peer");
            NS_TEST_EXPECT_MSG_EQ(wrong->IsLifecycleManaged(), false, "rejection precedes admission");

            auto valid = function->CreateWqe(src, dst, 64, id);
            const auto accepted = function->SubmitWqe(valid, id);
            NS_TEST_EXPECT_MSG_EQ((accepted.status == UbWqeSubmissionStatus::ACCEPTED), true,
                                  "the same WQE ID can still be submitted to the bound peer");
        }
        Simulator::Stop(MicroSeconds(100));
        Simulator::Run();
        for (uint32_t id : {2u, 3u})
        {
            NS_TEST_EXPECT_MSG_EQ(function->GetJetty(id)->GetTaSsnSndUna(), 1u,
                                  "the correctly addressed WRITE completed");
        }
        Simulator::Destroy();
    }
};

class RolDynamicMemberTest : public TestCase
{
  public:
    explicit RolDynamicMemberTest(bool remote)
        : TestCase(remote ? "ROL dynamic TPG member waits for its remote binding confirmation"
                          : "ROL dynamic TPG member serves all bound Jetties"),
          m_remote(remote)
    {
    }

  private:
    void OnAdmission(uint32_t tpn, uint32_t, uint32_t, uint32_t)
    {
        m_admissions[tpn].push_back(Simulator::Now());
    }

    void OnCompletion(UbWqeCompletion completion)
    {
        if (completion.outcome == UbWorkOutcome::COMPLETED)
        {
            m_completed.push_back(completion.wqeId);
        }
    }

    void DoRun() override
    {
        Config::Reset();
        GlobalValue::Bind("UB_CC_ENABLED", BooleanValue(false));
#ifdef NS3_MTP
        if (m_remote)
        {
            Config::SetDefault("ns3::UbLink::Delay", TimeValue(NanoSeconds(10)));
            MtpInterface::Enable(2, 2);
        }
#endif
        auto topology = BuildLocalTpTopology(true, m_remote ? 1 : 0, m_remote ? 2 : 0);
        InstallStaticTpPair(topology);
        InstallAdditionalTpPair(topology, 103, 204);
        InstallAdditionalTpPair(topology, 105, 206);
        const uint32_t src = topology.sender->GetId();
        const uint32_t dst = topology.receiver->GetId();
        auto controller = topology.sender->GetObject<UbController>();
        auto transaction = controller->GetUbTransaction();
        auto function = controller->GetUbFunction();
        auto manager = controller->GetTransportChannelManager();
        for (uint32_t tpn : {101u, 105u})
        {
            manager->GetTp(tpn)->TraceConnectWithoutContext("WqeSegmentSendsNotify",
                MakeCallback(&RolDynamicMemberTest::OnAdmission, this).Bind(tpn));
        }
        Simulator::ScheduleWithContext(src, NanoSeconds(1), [&]() {
            for (uint32_t jetty : {1u, 2u})
            {
                function->CreateJetty(src, dst, jetty, UbJettyLifetime::REUSABLE,
                                      TransactionServiceMode::ROL);
                NS_TEST_ASSERT_MSG_EQ(transaction->JettyBindTp(src, dst, jetty, true, {101, 103}),
                                      true, "bind both ROL Jetties to the same TPG");
                function->GetJetty(jetty)->SetWqeCompletionCallback(
                    MakeCallback(&RolDynamicMemberTest::OnCompletion, this));
            }
        });
        auto submit = [&](uint32_t jetty, uint32_t id) {
            auto wqe = function->CreateWqe(src, dst, 64, id, UbTransactionOpcode::WRITE);
            wqe->SetOrderType(OrderType::ORDER_NO);
            NS_TEST_ASSERT_MSG_EQ((function->SubmitWqe(wqe, jetty).status ==
                                  UbWqeSubmissionStatus::ACCEPTED), true, "admit NO WRITE");
        };
        const Time addTime = MicroSeconds(1);
        Time earliestConfirmation = addTime;
        UbLifecycleResourceIdentity group;
        Simulator::ScheduleWithContext(src, addTime, [&]() {
            group = transaction->FindRtpTransportReference(1)->GetIdentity();
            auto removed = controller->RemoveRtpTpGroupMember(group, manager->GetTp(103)->GetLifecycleOwner(),
                                                               UbDestroyReason::EXPLICIT);
            NS_TEST_ASSERT_MSG_EQ((removed == UbTpgMemberMutationStatus::REMOVED), true, "remove idle TP");
            auto added = controller->AddRtpTpGroupMember(group, manager->GetTp(105)->GetLifecycleOwner());
            NS_TEST_ASSERT_MSG_EQ((added == UbTpgMemberMutationStatus::ADDED), true, "add replacement TP");
#ifdef NS3_MTP
            if (m_remote)
            {
                earliestConfirmation += MtpInterface::GetCausalDeliveryDelay(dst) +
                                        MtpInterface::GetCausalDeliveryDelay(src);
            }
#endif
            submit(1, 11);
            submit(2, 12);
        });
        Simulator::ScheduleWithContext(src, addTime + NanoSeconds(1), [&]() {
            const auto member = manager->GetTp(105)->GetLifecycleOwner();
            auto removed = controller->RemoveRtpTpGroupMember(group, member, UbDestroyReason::EXPLICIT);
            NS_TEST_ASSERT_MSG_EQ((removed == UbTpgMemberMutationStatus::REMOVED), true, "withdraw addition");
            auto added = controller->AddRtpTpGroupMember(group, member);
            NS_TEST_ASSERT_MSG_EQ((added == UbTpgMemberMutationStatus::ADDED), true, "re-add same live TP");
            earliestConfirmation += NanoSeconds(1);
            removed = controller->RemoveRtpTpGroupMember(group, manager->GetTp(101)->GetLifecycleOwner(),
                                                         UbDestroyReason::EXPLICIT);
            NS_TEST_ASSERT_MSG_EQ((removed == UbTpgMemberMutationStatus::REMOVED), true, "remove old TP");
            submit(1, 13);
            submit(2, 14);
        });
        Simulator::Stop(MicroSeconds(100));
        Simulator::Run();
        std::sort(m_completed.begin(), m_completed.end());
        const std::vector<uint32_t> expected{11, 12, 13, 14};
        NS_TEST_EXPECT_MSG_EQ((m_completed == expected), true,
                              "both Jetties complete on the new member and old slices finish");
        auto receiver = topology.receiver->GetObject<UbController>()->GetTransportChannelManager();
        for (uint32_t jetty : {1u, 2u})
        {
            NS_TEST_EXPECT_MSG_EQ(receiver->GetTp(202)->HasRolRequester(jetty), false,
                                  "old binding retires after the last assigned slice");
            NS_TEST_EXPECT_MSG_EQ(receiver->GetTp(206)->HasRolRequester(jetty), true,
                                  "replacement has the current registration for each Jetty");
        }
        NS_TEST_ASSERT_MSG_EQ(m_admissions[101].empty(), false, "old member served available work");
        NS_TEST_ASSERT_MSG_EQ(m_admissions[105].empty(), false, "new member served available work");
        if (m_remote)
        {
            NS_TEST_EXPECT_MSG_LT(m_admissions[101].front(), earliestConfirmation,
                                  "a ready member must continue during the binding round trip");
            NS_TEST_EXPECT_MSG_EQ((m_admissions[105].front() >= earliestConfirmation), true,
                                  "a new member must wait for the reply to reach the initiator");
        }
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_remote;
    std::map<uint32_t, std::vector<Time>> m_admissions;
    std::vector<uint32_t> m_completed;
};

class RolBindingSuite : public TestSuite
{
  public:
    RolBindingSuite() : TestSuite("unified-bus-rol-binding", Type::UNIT)
    {
        AddTestCase(new RolBindingTest, TestCase::Duration::QUICK);
        AddTestCase(new RolPeerBindingTest, TestCase::Duration::QUICK);
        AddTestCase(new RolDynamicMemberTest(false), TestCase::Duration::QUICK);
#ifdef NS3_MTP
        AddTestCase(new RolDynamicMemberTest(true), TestCase::Duration::QUICK);
#endif
    }
};
// Return the body following RTPH, using only the bytes visible to the link.
Ptr<Packet>
ReadRtpHeader(Ptr<const Packet> packet, UbTransportHeader& tp)
{
    auto copy = packet->Copy();
    UbDatalinkPacketHeader link;
    copy->RemoveHeader(link);
    if (link.GetConfig() != static_cast<uint8_t>(UbDatalinkHeaderConfig::PACKET_IPV4))
        return nullptr;
    UbIpBasedNetworkHeader network;
    Ipv4Header ip;
    UdpHeader udp;
    copy->RemoveHeader(network);
    copy->RemoveHeader(ip);
    copy->RemoveHeader(udp);
    copy->RemoveHeader(tp);
    return copy;
}

class RolOrderTest : public TestCase
{
  public:
    explicit RolOrderTest(bool error, bool retransmit = false)
        : TestCase(retransmit ? "ordered writes across a transport DATA retransmission" : error ? "ordered successor follows predecessor failure" :
                           "SO delivery waits for all preceding RO slices"), m_error(error), m_retransmit(retransmit) {}

  private:
    int DelayPacket(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        UbTransportHeader tp;
        auto body = ReadRtpHeader(packet, tp);
        const bool forward = port->GetNode()->GetId() == m_source;
        if (body && forward)
        {
            UbFullTaHeader ta;
            if (DecodeFullTaBase(body, ta).IsSuccess() && !ta.isResponse)
            {
                UbMAExtTah address;
                body->PeekHeader(address);
                m_wireIds[tp.GetPsn()] = address.GetVirtualAddress() / kAddressStride;
            }
        }
        const bool delayFirst = body && forward && tp.GetPsn() == 0 && !m_delayedFirst;
        const bool delayResult = body && !forward && tp.GetRspSt() == 5 &&
                                 m_wireIds.at(tp.GetPsn()) == 50 && m_finished.IsStrictlyPositive();
        auto raw = WireCopy(packet);
        if (delayFirst || delayResult)
        {
            m_delayedFirst |= delayFirst;
            Simulator::Schedule(delayFirst ? MicroSeconds(8) : MicroSeconds(50),
                                &UbPort::TransmitPacketDetached, port, raw);
            Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
        }
        else
            port->TransmitPacket(raw, Time(0));
        return 0;
    }
    void Receive(Ptr<Packet> packet)
    {
        UbTransportHeader tp;
        if (!ReadRtpHeader(packet, tp) ||
            tp.GetTPOpcode() != static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA))
            return;
        const auto psn = tp.GetPsn();
        const auto id = m_wireIds.at(psn);
        if (id == 50 && m_firstArrivedPsn == UINT32_MAX)
            m_firstArrivedPsn = psn;
        m_psns[id].insert(psn);
        if (psn == 0)
            ++m_zeroArrivals;
        if (id == 52 && !m_arrived)
            m_arrived = Simulator::Now();
    }
    void Complete(UbWqeCompletion event)
    {
        if (event.wqeId == 50)
            m_predecessorTerminal = Simulator::Now();
        m_outcomes[event.wqeId].push_back(event.outcome);
    }

    void DoRun() override
    {
        auto topo = BuildLocalTpTopology();
        InstallStaticTpPair(topo);
        auto sender = topo.sender->GetObject<UbController>();
        auto function = sender->GetUbFunction();
        auto target = topo.receiver->GetObject<UbController>()->GetUbTransaction();
        auto src = topo.sender->GetId();
        auto dst = topo.receiver->GetId();
        m_source = src;
        if (m_retransmit)
        {
            auto tp = sender->GetTransportChannelManager()->GetTp(101);
            tp->SetAttribute("EnableRetrans", BooleanValue(true));
            tp->SetAttribute("BaseRTO", TimeValue(MicroSeconds(4)));
        }
        auto fault = MakeCallback(&RolOrderTest::DelayPacket, this);
        topo.senderPort->SetFaultCallBack(fault);
        topo.receiverPort->SetFaultCallBack(fault);
        for (auto id : {1u, 2u})
        {
            function->CreateJetty(src, dst, id, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            NS_TEST_ASSERT_MSG_EQ(sender->GetUbTransaction()->JettyBindTp(src, dst, id, false, {101}),
                                  true, "single TP");
            function->GetJetty(id)->SetWqeCompletionCallback(MakeCallback(&RolOrderTest::Complete, this));
        }
        topo.receiverPort->TraceConnectWithoutContext("PktRcvNotify", MakeCallback(&RolOrderTest::Receive, this));
        target->SetTargetExecutor(UbTargetExecutor([this](Ptr<const UbWqeSegment> request,
            const UbTransactionRule&, UbTargetCompletion done) {
            auto id = request->GetRemoteAddress() / kAddressStride;
            m_execution[id].push_back(Simulator::Now());
            if (id == 50 && request->GetTaSsn() == 0)
            {
                Simulator::Schedule(MicroSeconds(100), [this, done] {
                    m_finished = Simulator::Now();
                    UbWorkExecutionResult result;
                    if (m_error)
                        result.protocolStatus = UbTransactionProtocolStatus::UNRECOVERABLE;
                    done(result);
                });
            }
            else
                done(UbWorkExecutionResult{});
        }));
        auto submit = [&](uint32_t jetty, uint32_t id, OrderType order, uint32_t size) {
            auto wqe = function->CreateWqe(src, dst, size, id, UbTransactionOpcode::WRITE);
            wqe->SetOrderType(order);
            wqe->SetRemoteAddress(id * kAddressStride);
            NS_TEST_EXPECT_MSG_EQ((function->SubmitWqe(wqe, jetty).status ==
                                   UbWqeSubmissionStatus::ACCEPTED), true, "submit");
        };
        submit(1, 50, OrderType::ORDER_RELAX, 3 * UB_WQE_TA_SEGMENT_BYTE);
        submit(1, 51, OrderType::ORDER_RELAX, 64);
        submit(1, 52, OrderType::ORDER_STRONG, 64);
        submit(1, 53, OrderType::ORDER_STRONG, 64);
        submit(1, 54, OrderType::ORDER_NO, 64);
        submit(2, 55, OrderType::ORDER_STRONG, 64);
        Simulator::Stop(MilliSeconds(2));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_arrived.has_value(), true, "B reached target RTP");
        NS_TEST_EXPECT_MSG_EQ((*m_arrived < m_finished), true, "B arrived during A execution");
        NS_TEST_ASSERT_MSG_EQ(m_execution[50].size(), 3u, "all predecessor slices delivered");
        NS_TEST_ASSERT_MSG_EQ((m_psns[50].size() > 3), true, "three multi-packet slices");
        NS_TEST_ASSERT_MSG_EQ(m_psns[52].empty(), false, "B has a PSN");
        NS_TEST_EXPECT_MSG_EQ((*m_psns[50].rbegin() < *m_psns[52].begin()), true,
                              "all A PSNs precede the first dependent PSN");
        NS_TEST_EXPECT_MSG_NE(m_firstArrivedPsn, 0u, "later data arrived ahead of PSN zero");
        if (!m_error && !m_execution[52].empty())
            NS_TEST_EXPECT_MSG_EQ((m_execution[52][0] < m_predecessorTerminal), true,
                                  "target releases B before A result returns");
        if (m_retransmit)
            NS_TEST_EXPECT_MSG_GT(m_zeroArrivals, 1u, "transport resends the original first PSN");
        std::clog << "PSN zero arrivals=" << m_zeroArrivals << " A PSNs";
        for (auto psn : m_psns[50])
            std::clog << ' ' << psn;
        std::clog << " B first PSN " << *m_psns[52].begin() << '\n';
        for (auto id : {51u, 54u, 55u})
        {
            NS_TEST_ASSERT_MSG_EQ(m_execution[id].size(), 1u, "independent request executed");
            NS_TEST_EXPECT_MSG_EQ((m_execution[id][0] < m_finished), true, "independent overlap");
        }
        for (auto id : {52u, 53u})
        {
            NS_TEST_ASSERT_MSG_EQ(m_execution[id].size(), (m_error ? 0u : 1u), "dependent executions");
            if (!m_error)
                NS_TEST_EXPECT_MSG_EQ((m_execution[id][0] >= m_finished), true, "ordered delivery");
        }
        for (auto id : {50u, 51u, 52u, 53u, 54u, 55u})
        {
            NS_TEST_ASSERT_MSG_EQ(m_outcomes[id].size(), 1u, "one terminal for " << id);
            bool failed = m_error && (id == 50 || id == 52 || id == 53);
            NS_TEST_EXPECT_MSG_EQ((m_outcomes[id][0] == UbWorkOutcome::FAILED), failed, "terminal");
        }
        std::clog << "ROL order error=" << m_error << " B_arrived_ps=" << m_arrived->GetPicoSeconds()
                  << " A_sender_terminal_ps=" << m_predecessorTerminal.GetPicoSeconds()
                  << " A_finished_ps=" << m_finished.GetPicoSeconds() << " B_delivered_ps="
                  << (m_error ? -1 : m_execution[52][0].GetPicoSeconds()) << '\n';
        Simulator::Destroy();
    }
    std::map<uint32_t, std::set<uint32_t>> m_psns;
    uint32_t m_source{}, m_firstArrivedPsn{UINT32_MAX};
    bool m_delayedFirst{false};
    Time m_predecessorTerminal;
    static constexpr uint64_t kAddressStride = 1024 * 1024;
    std::map<uint32_t, uint32_t> m_wireIds;
    uint32_t m_zeroArrivals{};
    bool m_error;
    bool m_retransmit;
    std::optional<Time> m_arrived;
    Time m_finished;
    std::map<uint32_t, std::vector<Time>> m_execution;
    std::map<uint32_t, std::vector<UbWorkOutcome>> m_outcomes;
};

class RolPredecessorResultTest : public TestCase
{
  public:
    enum Scenario { DATA_LOSS, BACKLOG };
    explicit RolPredecessorResultTest(Scenario scenario)
        : TestCase(scenario == DATA_LOSS ? "ordinary RTP retransmission of a lost ROL DATA packet" :
                                           "target failure terminates queued ordered writes"), m_scenario(scenario) {}

  private:
    void Complete(UbWqeCompletion event)
    {
        m_outcomes[event.wqeId].push_back(event);
    }

    int Wire(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        auto view = packet->Copy();
        UbDatalinkPacketHeader dl;
        view->RemoveHeader(dl);
        if (dl.GetConfig() == static_cast<uint8_t>(UbDatalinkHeaderConfig::PACKET_IPV4))
        {
            UbIpBasedNetworkHeader net;
            Ipv4Header ip;
            UdpHeader udp;
            UbTransportHeader tp;
            view->RemoveHeader(net);
            view->RemoveHeader(ip);
            view->RemoveHeader(udp);
            view->RemoveHeader(tp);
            UbFlowTag flow;
            packet->PeekPacketTag(flow);
            auto id = flow.GetFlowId();
            if (tp.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA))
            {
                if (m_scenario == DATA_LOSS && id == 80 && tp.GetPsn() == 0 && ++m_firstAttempts == 1)
                {
                    Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
                    return 0;
                }
            }
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }

    void DoRun() override
    {
        auto topo = BuildLocalTpTopology();
        InstallStaticTpPair(topo);
        auto sender = topo.sender->GetObject<UbController>();
        auto target = topo.receiver->GetObject<UbController>()->GetUbTransaction();
        auto tx = sender->GetTransportChannelManager()->GetTp(101);
        if (m_scenario == DATA_LOSS)
        {
            tx->SetAttribute("EnableRetrans", BooleanValue(true));
            tx->SetAttribute("BaseRTO", TimeValue(MicroSeconds(80)));
            tx->SetAttribute("MaxRetransAttempts", UintegerValue(2));
        }
        auto wire = MakeCallback(&RolPredecessorResultTest::Wire, this);
        topo.senderPort->SetFaultCallBack(wire);
        topo.receiverPort->SetFaultCallBack(wire);
        auto function = sender->GetUbFunction();
        auto s = topo.sender->GetId(), d = topo.receiver->GetId();
        for (uint32_t jetty : {1u, 2u})
        {
            function->CreateJetty(s, d, jetty, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            NS_TEST_ASSERT_MSG_EQ(sender->GetUbTransaction()->JettyBindTp(s, d, jetty, false, {101}), true, "bind");
            function->GetJetty(jetty)->SetWqeCompletionCallback(
                MakeCallback(&RolPredecessorResultTest::Complete, this));
        }
        target->SetTargetExecutor(UbTargetExecutor([this](Ptr<const UbWqeSegment> request,
                                            const UbTransactionRule&, UbTargetCompletion done) {
            const auto id = request->GetTaskId();
            ++m_runs[id];
            if (id != 80)
            {
                done(UbWorkExecutionResult{});
                return;
            }
            Time delay = m_scenario == BACKLOG ? MicroSeconds(500) : Time(0);
            Simulator::Schedule(delay, [this, done] {
                UbWorkExecutionResult result;
                if (m_scenario == BACKLOG)
                    result.protocolStatus = UbTransactionProtocolStatus::UNRECOVERABLE;
                m_finished = Simulator::Now();
                done(result);
                done(result);
            });
        }));
        auto submit = [&](uint32_t jetty, uint32_t id, uint32_t bytes, OrderType order) {
            auto wqe = function->CreateWqe(s, d, bytes, id, UbTransactionOpcode::WRITE);
            wqe->SetOrderType(order);
            NS_TEST_ASSERT_MSG_EQ((function->SubmitWqe(wqe, jetty).status ==
                                   UbWqeSubmissionStatus::ACCEPTED), true, "accepted");
        };
        submit(1, 80, m_scenario == DATA_LOSS ? UB_MTU_BYTE + 64 : 64, OrderType::ORDER_RELAX);
        Simulator::Schedule(MicroSeconds(60), [&] { submit(1, 81, 64, OrderType::ORDER_STRONG); });
        Simulator::Schedule(MicroSeconds(110), [&] {
            submit(2, 82, 64, OrderType::ORDER_STRONG);
            submit(1, 83, 64, OrderType::ORDER_NO);
        });
        if (m_scenario == BACKLOG)
        {
            Simulator::Schedule(MicroSeconds(70), [&] {
                for (uint32_t id = 100; id < 240; ++id)
                    submit(1, id, 64, OrderType::ORDER_STRONG);
            });
            Simulator::Schedule(MicroSeconds(490), [&, this] {
                auto rx = topo.receiver->GetObject<UbController>()->GetTransportChannelManager()->GetTp(202);
                NS_TEST_EXPECT_MSG_EQ(rx->GetPsnRecvNxtForTest(), 144u, "all data arrived during A");
                NS_TEST_EXPECT_MSG_EQ(m_finished.IsZero(), true, "predecessor still executing");
            });
        }
        Simulator::Stop(MilliSeconds(2));
        Simulator::Run();
        for (auto id : {80u, 81u, 82u, 83u})
            NS_TEST_ASSERT_MSG_EQ(m_outcomes[id].size(), 1u, "exactly one terminal for " << id);
        for (auto id : {80u, 81u})
        {
            if (m_scenario == DATA_LOSS)
            {
                NS_TEST_EXPECT_MSG_EQ((m_outcomes[id][0].outcome == UbWorkOutcome::COMPLETED),
                                      true, "target success");
            }
            else
            {
                NS_TEST_EXPECT_MSG_EQ((m_outcomes[id][0].reason == UbWqeFailureReason::TARGET_UNRECOVERABLE),
                                      true, "target error");
            }
        }
        if (m_scenario == DATA_LOSS)
        {
            NS_TEST_EXPECT_MSG_GT(m_firstAttempts, 1u, "lost nonfinal PSN recovered by RTP");
            NS_TEST_EXPECT_MSG_EQ(tx->GetPsnSndUnaForTest(), tx->GetPsnSndNxtForTest(), "data drained");
            NS_TEST_EXPECT_MSG_EQ(tx->IsRetransTimerRunningForTest(), false, "transport timer released");
        }
        NS_TEST_EXPECT_MSG_EQ(m_runs[80], 1u, "predecessor executed once");
        NS_TEST_EXPECT_MSG_EQ(m_runs[81], (m_scenario == DATA_LOSS ? 1u : 0u), "dependent executions");
        for (auto id : {82u, 83u})
            NS_TEST_EXPECT_MSG_EQ((m_outcomes[id][0].outcome == UbWorkOutcome::COMPLETED), true, "independent success");
        if (m_scenario == BACKLOG)
        {
            for (uint32_t id = 100; id < 240; ++id)
            {
                NS_TEST_EXPECT_MSG_EQ(m_runs[id], 0u, "failed predecessor prevents execution");
                NS_TEST_ASSERT_MSG_EQ(m_outcomes[id].size(), 1u, "one successor terminal");
                NS_TEST_EXPECT_MSG_EQ((m_outcomes[id][0].reason == UbWqeFailureReason::TARGET_UNRECOVERABLE),
                                      true, "ordered successor reports the target error");
            }
        }
        Simulator::Destroy();
    }
    uint32_t m_firstAttempts{};
    Scenario m_scenario;
    Time m_finished;
    std::map<uint32_t, uint32_t> m_runs;
    std::map<uint32_t, std::vector<UbWqeCompletion>> m_outcomes;
};

class RolOrderSuite : public TestSuite
{
  public:
    RolOrderSuite() : TestSuite("unified-bus-rol-order", Type::UNIT)
    {
        AddTestCase(new RolOrderTest(false), TestCase::Duration::QUICK);
        AddTestCase(new RolOrderTest(false, true), TestCase::Duration::QUICK);
        AddTestCase(new RolOrderTest(true), TestCase::Duration::QUICK);
        for (auto scenario : {RolPredecessorResultTest::DATA_LOSS, RolPredecessorResultTest::BACKLOG})
            AddTestCase(new RolPredecessorResultTest(scenario), TestCase::Duration::QUICK);
    }
};
static RolOrderSuite g_order;

class RolFeedbackOrderTest : public TestCase
{
  public:
    RolFeedbackOrderTest() : TestCase("reordered ROL results and CAQM feedback across PSN wrap") {}
  private:
    int OnWire(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        UbTransportHeader tp;
        auto body = ReadRtpHeader(packet, tp);
        if (body)
        {
            const bool request = tp.GetSrcTpn() == 101 &&
                tp.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA);
            if (request)
            {
                UbFullTaHeader ta;
                if (DecodeFullTaBase(body, ta).IsSuccess() && !ta.isResponse)
                {
                    UbMAExtTah address;
                    body->PeekHeader(address);
                    m_wireIds[tp.GetPsn()] = address.GetVirtualAddress();
                }
            }
            const auto id = m_wireIds[tp.GetPsn()];
            if ((id == 60 || id == 64) && tp.GetSrcTpn() == 202 &&
                tp.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_ACK_WITH_CETPH))
            {
                // Install a known hint on both copies of this PSN's feedback.
                auto frame = packet->CreateFragment(0, packet->GetSize() - body->GetSize());
                UbCongestionExtTph feedback;
                body->RemoveHeader(feedback);
                feedback.SetC(0);
                feedback.SetI(1);
                feedback.SetHint(37);
                body->AddHeader(feedback);
                frame->AddAtEnd(body);
                packet = frame;
            }
            if ((id == 60 || id == 61 || id == 64) && tp.GetRspSt() == 0 &&
                tp.GetSrcTpn() == 202 &&
                tp.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_ACK_WITH_CETPH))
            {
                Simulator::Schedule(id == 61 ? MicroSeconds(20) : MicroSeconds(10),
                                    &UbPort::TransmitPacketDetached, port, WireCopy(packet));
                Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
                return 0;
            }
            if (tp.GetRspSt() == 5)
            {
                ++m_results[id];
                NS_TEST_EXPECT_MSG_EQ(tp.GetPsn(), m_psn[id], "result echoes its final PSN");
                NS_TEST_EXPECT_MSG_EQ(+tp.GetRspInfo(), (id == 62 ? 1 : 2), "original status");
                if (id == 63 || id == 65)
                {
                    m_late = WireCopy(body);
                    m_late->AddHeader(tp);
                    Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
                    return 0;
                }
            }
            else if (tp.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA) &&
                     tp.GetSrcTpn() == 101 && tp.GetLastPacket())
            {
                ++m_ends[id];
                m_psn[id] = tp.GetPsn();
            }
            // ROI retains its normal transaction correlation; the ROL path uses wire bytes.
            if (id != 67 && (request || tp.GetRspSt() == 5 || tp.GetSrcTpn() == 202))
                packet = WireCopy(packet);
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }
    void Complete(UbWqeCompletion completion) { m_outcomes[completion.wqeId].push_back(completion); }

    void DoRun() override
    {
        Config::Reset();
        GlobalValue::Bind("UB_CC_ENABLED", BooleanValue(true));
        Config::SetDefault("ns3::UbHostCaqm::UbCaqmCwnd", UintegerValue(2 * UB_MTU_BYTE));
        auto topo = BuildLocalTpTopology();
        InstallStaticTpPair(topo);
        auto sender = topo.sender->GetObject<UbController>();
        auto receiver = topo.receiver->GetObject<UbController>();
        auto txTp = sender->GetTransportChannelManager()->GetTp(101);
        auto rxTp = receiver->GetTransportChannelManager()->GetTp(202);
        // Start just before 24-bit wire PSN wrap. B cumulatively confirms from the new epoch.
        const uint64_t first = (uint64_t{1} << 24) - 1;
        txTp->SetPsnSndUnaForTest(first);
        txTp->SetPsnSndNxtForTest(first);
        txTp->UpdatePsnCnt(first);
        rxTp->SetPsnRecvNxtForTest(first);
        auto wire = MakeCallback(&RolFeedbackOrderTest::OnWire, this);
        topo.senderPort->SetFaultCallBack(wire);
        topo.receiverPort->SetFaultCallBack(wire);
        auto src = topo.sender->GetId();
        auto dst = topo.receiver->GetId();
        auto function = sender->GetUbFunction();
        for (auto id : {1u, 2u, 3u})
        {
            function->CreateJetty(src, dst, id, UbJettyLifetime::REUSABLE,
                                  id == 3 ? TransactionServiceMode::ROI : TransactionServiceMode::ROL);
            NS_TEST_ASSERT_MSG_EQ(sender->GetUbTransaction()->JettyBindTp(src, dst, id, false, {101}),
                                  true, "bind");
            function->GetJetty(id)->SetWqeCompletionCallback(MakeCallback(&RolFeedbackOrderTest::Complete, this));
        }
        receiver->GetUbTransaction()->SetTargetExecutor(UbTargetExecutor(
            [this](Ptr<const UbWqeSegment> segment, const UbTransactionRule&, UbTargetCompletion done) {
                auto id = segment->GetRemoteAddress();
                ++m_executions[id];
                UbWorkExecutionResult result;
                if (id == 62)
                    result.protocolStatus = UbTransactionProtocolStatus::UNRECOVERABLE;
                Simulator::Schedule(id == 60 ? MicroSeconds(150) : Time(0), [done, result] { done(result); });
            }));
        auto send = [&](uint32_t jetty, uint32_t id) {
            auto wqe = function->CreateWqe(src, dst, id == 63 ? UB_MTU_BYTE : 64, id, UbTransactionOpcode::WRITE);
            wqe->SetRemoteAddress(id);
            NS_TEST_EXPECT_MSG_EQ((function->SubmitWqe(wqe, jetty).status ==
                                   UbWqeSubmissionStatus::ACCEPTED), true, "admitted");
        };
        send(1, 60);
        send(3, 67); // Ordinary RTP shares the same PSN space across wrap.
        send(2, 61);
        Simulator::Schedule(MicroSeconds(50), [&, this] {
            NS_TEST_EXPECT_MSG_EQ(txTp->GetPsnSndUnaForTest(), txTp->GetPsnSndNxtForTest(),
                                 "B frees transport window while A awaits result");
            NS_TEST_EXPECT_MSG_EQ(m_outcomes[60].empty(), true, "A still outstanding");
        });
        Simulator::Schedule(MicroSeconds(300), [&] { send(2, 62); });
        Simulator::Schedule(MicroSeconds(500), [&] { send(1, 63); });
        Simulator::Schedule(MilliSeconds(2), [&, this] {
            NS_TEST_ASSERT_MSG_NE(m_late, nullptr, "real delayed response");
            NS_TEST_EXPECT_MSG_EQ(txTp->GetPsnSndUnaForTest(), txTp->GetPsnSndNxtForTest(),
                                  "withheld result leaves no outstanding DATA");
            NS_TEST_EXPECT_MSG_EQ(m_outcomes[63].empty(), true, "missing result still pending");
            txTp->RecvTpAck(m_late->Copy());
            send(2, 64);
        });
        {
            auto cc = DynamicCast<UbHostCaqm>(txTp->GetCongestionCtrlForTest());
            NS_TEST_ASSERT_MSG_NE(cc, nullptr, "CAQM sender");
            Simulator::Schedule(MicroSeconds(5), [cc, this] {
                NS_TEST_ASSERT_MSG_EQ(m_outcomes[61].size(), 1u, "later result has arrived first");
                m_window = cc->GetRestCwnd() + cc->GetInflightForTest();
            });
            Simulator::Schedule(MicroSeconds(15), [cc, this] {
                NS_TEST_EXPECT_MSG_EQ(cc->GetRestCwnd() + cc->GetInflightForTest(), m_window + 37,
                                      "first congestion hint for the earlier PSN still applies");
                NS_TEST_EXPECT_MSG_EQ(cc->GetInflightForTest(), 0u, "older marks cannot rewind byte credit");
            });
            Simulator::Schedule(MicroSeconds(250), [cc, this] {
                NS_TEST_ASSERT_MSG_EQ(m_outcomes[60].size(), 1u, "original execution result arrived");
                NS_TEST_EXPECT_MSG_EQ(cc->GetRestCwnd(), m_window + 37,
                                      "result after its receipt cannot apply the same hint twice");
            });
            Simulator::Schedule(MilliSeconds(2) + MicroSeconds(5), [&, cc, this] {
                NS_TEST_EXPECT_MSG_EQ(m_outcomes[64].size(), 1u, "result arrived before data ACK");
                m_window = cc->GetRestCwnd();
            });
            Simulator::Schedule(MilliSeconds(2) + MicroSeconds(20), [cc, this] {
                NS_TEST_EXPECT_MSG_EQ(cc->GetRestCwnd(), m_window, "late duplicate CETPH ignored");
                NS_TEST_EXPECT_MSG_EQ(cc->GetDataByteSentForTest(), 5u * 64 + UB_MTU_BYTE, "only original bytes charged");
            });
        }
        Simulator::Schedule(MilliSeconds(3), [&] { send(1, 65); });
        Simulator::Schedule(MilliSeconds(3) + MicroSeconds(50), [&, this] {
            NS_TEST_ASSERT_MSG_EQ(m_results[65], 1u, "waiting for the lost result");
            function->DestroyJetty(1, UbDestroyReason::ERROR);
            txTp->RecvTpAck(m_late->Copy());
            send(2, 66);
        });
        Simulator::Stop(MilliSeconds(100));
        Simulator::Run();
        for (auto id : {60u, 61u, 62u, 63u, 64u, 65u, 66u, 67u})
        {
            NS_TEST_EXPECT_MSG_EQ(m_executions[id], 1u, "one target execution task " << id);
            NS_TEST_ASSERT_MSG_EQ(m_outcomes[id].size(), 1u, "one sender terminal task " << id);
            NS_TEST_EXPECT_MSG_EQ((m_outcomes[id][0].outcome == UbWorkOutcome::FAILED),
                                  (id == 62 || id == 65), "terminal result");
        }
        NS_TEST_EXPECT_MSG_EQ((m_outcomes[62][0].reason == UbWqeFailureReason::TARGET_UNRECOVERABLE),
                              true, "target failure reason");
        for (auto id : {60u, 62u, 63u, 65u})
        {
            NS_TEST_EXPECT_MSG_EQ(m_ends[id], 1u, "one original DATA");
            NS_TEST_EXPECT_MSG_EQ(m_results[id], 1u, "one original result");
        }
        NS_TEST_EXPECT_MSG_EQ(sender->GetUbTransaction()->GetResidentSegmentCount(), 0u, "idle sender");
        NS_TEST_EXPECT_MSG_EQ(txTp->GetRolOutstandingCount(), 0u, "outstanding results retired");
        Simulator::Destroy();
        Config::Reset();
    }
    uint32_t m_window{};
    std::map<uint32_t, uint32_t> m_wireIds;
    Ptr<Packet> m_late;
    std::map<uint32_t, uint32_t> m_results, m_ends, m_executions, m_psn;
    std::map<uint32_t, std::vector<UbWqeCompletion>> m_outcomes;
};

class RolResultRestoresCaqmCreditTest : public TestCase
{
  public:
    explicit RolResultRestoresCaqmCreditTest(bool afterAbort)
        : TestCase(afterAbort ? "late ROL result restores CAQM credit after explicit WQE abort"
                                : "ROL result restores CAQM credit after a bare ACK"),
          m_afterAbort(afterAbort)
    {
    }

  private:
    void DuplicateFirstData(Ptr<Packet> packet)
    {
        UbTransportHeader tp;
        if (!m_copied && ReadRtpHeader(packet, tp) && tp.GetPsn() == 0 &&
            tp.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA))
        {
            m_copied = true;
            Simulator::Schedule(MicroSeconds(5), &UbPort::Receive, m_receiverPort, WireCopy(packet));
        }
    }

    int TransmitReply(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        UbTransportHeader tp;
        if (ReadRtpHeader(packet, tp) && tp.GetPsn() == 0 &&
            tp.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_ACK_WITH_CETPH))
        {
            if (tp.GetRspSt() == 0)
            {
                ++m_droppedReceipts;
                Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
                return 0;
            }
            if (m_afterAbort && tp.GetRspSt() == 5)
            {
                Simulator::Schedule(MicroSeconds(35), &UbPort::TransmitPacketDetached, port,
                                    WireCopy(packet));
                Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
                return 0;
            }
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }

    void Complete(UbWqeCompletion completion)
    {
        if (m_afterAbort && completion.wqeId == 1)
        {
            NS_TEST_EXPECT_MSG_EQ((completion.outcome == UbWorkOutcome::FAILED), true,
                                  "explicit abort remains terminal");
        }
        else
        {
            NS_TEST_EXPECT_MSG_EQ((completion.outcome == UbWorkOutcome::COMPLETED), true,
                                  "WRITE completed");
        }
        m_completed.push_back(completion.wqeId);
    }

    void DoRun() override
    {
        Config::Reset();
        GlobalValue::Bind("UB_CC_ENABLED", BooleanValue(true));
        Config::SetDefault("ns3::UbHostCaqm::UbCaqmCwnd", UintegerValue(UB_MTU_BYTE));
        auto topology = BuildLocalTpTopology();
        InstallStaticTpPair(topology);
        auto sender = topology.sender->GetObject<UbController>();
        auto target = topology.receiver->GetObject<UbController>()->GetUbTransaction();
        const auto src = topology.sender->GetId();
        const auto dst = topology.receiver->GetId();
        auto function = sender->GetUbFunction();
        for (uint32_t jetty : {1u, 2u})
        {
            function->CreateJetty(src, dst, jetty, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            NS_TEST_ASSERT_MSG_EQ(sender->GetUbTransaction()->JettyBindTp(src, dst, jetty, false, {101}),
                                  true, "bind ROL sender");
            function->GetJetty(jetty)->SetWqeCompletionCallback(
                MakeCallback(&RolResultRestoresCaqmCreditTest::Complete, this));
        }
        auto tx = sender->GetTransportChannelManager()->GetTp(101);
        auto cc = DynamicCast<UbHostCaqm>(tx->GetCongestionCtrlForTest());
        NS_TEST_ASSERT_MSG_NE(cc, nullptr, "CAQM sender");
        target->SetTargetExecutionDelay(MicroSeconds(18));
        m_receiverPort = topology.receiverPort;
        m_receiverPort->TraceConnectWithoutContext("PktRcvNotify",
            MakeCallback(&RolResultRestoresCaqmCreditTest::DuplicateFirstData, this));
        topology.receiverPort->SetFaultCallBack(
            MakeCallback(&RolResultRestoresCaqmCreditTest::TransmitReply, this));

        for (auto id : {1u, 2u})
        {
            auto wqe = function->CreateWqe(src, dst, UB_MTU_BYTE, id, UbTransactionOpcode::WRITE);
            NS_TEST_ASSERT_MSG_EQ((function->SubmitWqe(wqe, id).status ==
                                   UbWqeSubmissionStatus::ACCEPTED), true, "WRITE admitted");
        }
        Simulator::Schedule(MicroSeconds(15), [this, tx, cc] {
            NS_TEST_EXPECT_MSG_EQ(m_droppedReceipts, 1u, "first CETPH receipt was lost");
            NS_TEST_EXPECT_MSG_EQ(tx->GetPsnSndUnaForTest(), 1u, "bare ACK confirmed PSN zero");
            NS_TEST_EXPECT_MSG_EQ(tx->GetPsnSndNxtForTest(), 1u, "second WRITE still queued");
            NS_TEST_EXPECT_MSG_EQ(cc->GetRestCwnd(), 0u, "bare ACK supplies no byte credit");
            NS_TEST_EXPECT_MSG_EQ(m_completed.empty(), true, "target execution still pending");
        });
        if (m_afterAbort)
        {
            Simulator::Schedule(MicroSeconds(30), [function] {
                function->DestroyJetty(1, UbDestroyReason::ERROR);
            });
            Simulator::Schedule(MicroSeconds(40), [this, tx, cc] {
                NS_TEST_EXPECT_MSG_EQ((m_completed == std::vector<uint32_t>{1}), true,
                                      "first WRITE terminal before receiving the CETPH");
                NS_TEST_EXPECT_MSG_EQ(tx->GetPsnSndNxtForTest(), 1u, "next WRITE needs credit");
                NS_TEST_EXPECT_MSG_EQ(cc->GetRestCwnd(), 0u, "abort did not fabricate credit");
            });
        }
        Simulator::Stop(MilliSeconds(1));
        Simulator::Run();
        const std::vector<uint32_t> expected{1, 2};
        NS_TEST_EXPECT_MSG_EQ((m_completed == expected), true,
                              "result CETPH unblocks the queued WRITE");
        NS_TEST_EXPECT_MSG_EQ(cc->GetInflightForTest(), 0u, "both writes returned their credit");
        Simulator::Destroy();
        Config::Reset();
    }

    Ptr<UbPort> m_receiverPort;
    bool m_copied{false};
    bool m_afterAbort;
    uint32_t m_droppedReceipts{};
    std::vector<uint32_t> m_completed;
};

class RolCapacityTest : public TestCase
{
  public:
    RolCapacityTest()
        : TestCase("a lost ROL result waits for cleanup while independent writes use the TP window")
    {
    }

  private:
    int OnWire(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        UbTransportHeader tp;
        if (ReadRtpHeader(packet, tp))
        {
            if (tp.GetSrcTpn() == 101 && tp.GetPsn() == 0 &&
                tp.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA))
            {
                ++m_firstData;
                m_original = WireCopy(packet);
            }
            if (tp.GetSrcTpn() == 202)
            {
                if (tp.GetPsn() == 0 && tp.GetRspSt() == 5)
                {
                    ++m_firstResults;
                    Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
                    return 0;
                }
                if (tp.GetPsn() == 0 &&
                    tp.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_ACK_WITHOUT_CETPH))
                {
                    ++m_firstTransportAcks;
                }
                if (m_holdReplies)
                {
                    Simulator::Schedule(MicroSeconds(25), &UbPort::TransmitPacketDetached, port, packet);
                    Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
                    return 0;
                }
            }
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }

    void Complete(UbWqeCompletion c)
    {
        NS_TEST_EXPECT_MSG_EQ((c.outcome == UbWorkOutcome::COMPLETED), (c.wqeId != 1),
                              "only explicitly aborted WRITE fails");
        NS_TEST_EXPECT_MSG_EQ(m_terminal.insert(c.wqeId).second, true, "one WQE outcome");
    }

    void DoRun() override
    {
        Config::Reset();
        GlobalValue::Bind("UB_CC_ENABLED", BooleanValue(false));
        Config::SetDefault("ns3::UbTransportChannel::DefaultMaxInflightPacketSize", UintegerValue(2));
        auto topo = BuildLocalTpTopology();
        InstallStaticTpPair(topo);
        auto sender = topo.sender->GetObject<UbController>();
        auto target = topo.receiver->GetObject<UbController>();
        auto tx = sender->GetTransportChannelManager()->GetTp(101);
        tx->SetAttribute("MaxRetransAttempts", UintegerValue(1));
        tx->SetMaxQueueSizeForTest(8);
        auto wire = MakeCallback(&RolCapacityTest::OnWire, this);
        topo.senderPort->SetFaultCallBack(wire);
        topo.receiverPort->SetFaultCallBack(wire);
        auto s = topo.sender->GetId(), d = topo.receiver->GetId();
        auto function = sender->GetUbFunction();
        for (uint32_t jetty : {1u, 2u})
        {
            function->CreateJetty(s, d, jetty, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            NS_TEST_ASSERT_MSG_EQ(sender->GetUbTransaction()->JettyBindTp(s, d, jetty, false, {101}),
                                  true, "two Jetties share a TP");
            function->GetJetty(jetty)->SetWqeCompletionCallback(MakeCallback(&RolCapacityTest::Complete, this));
        }
        target->GetUbTransaction()->SetTargetExecutor(UbTargetExecutor(
            [this](Ptr<const UbWqeSegment> req, const UbTransactionRule&, UbTargetCompletion done) {
                ++m_runs[req->GetTaskId()];
                done(UbWorkExecutionResult{});
            }));
        auto submit = [&](uint32_t id, uint32_t jetty) {
            auto wqe = function->CreateWqe(s, d, 64, id, UbTransactionOpcode::WRITE);
            NS_TEST_ASSERT_MSG_EQ((function->SubmitWqe(wqe, jetty).status == UbWqeSubmissionStatus::ACCEPTED),
                                  true, "submit");
        };

        submit(1, 1);
        Simulator::Schedule(MicroSeconds(10), [&, this] {
            NS_TEST_ASSERT_MSG_NE(m_original, nullptr, "captured first DATA");
            NS_TEST_EXPECT_MSG_EQ(m_firstResults, 1u, "first result lost after execution");
            const uint32_t before = m_firstTransportAcks;
            topo.receiverPort->Receive(m_original);
            Simulator::Schedule(MicroSeconds(5), [this, before] {
                NS_TEST_EXPECT_MSG_EQ(m_firstTransportAcks, before + 1, "duplicate gets a transport ACK");
                NS_TEST_EXPECT_MSG_EQ(m_firstResults, 1u, "duplicate does not replay a result");
            });
        });
        Simulator::Schedule(MicroSeconds(20), [&, this] {
            m_holdReplies = true;
            for (uint32_t id = 2; id <= 140; ++id)
                submit(id, 2);
        });
        Simulator::Schedule(MicroSeconds(30), [&, this] {
            NS_TEST_EXPECT_MSG_EQ(tx->GetPsnSndUnaForTest(), 1u, "independent DATA unacknowledged");
            NS_TEST_EXPECT_MSG_EQ(tx->GetPsnSndNxtForTest(), 3u, "configured two-packet window is full");
            m_holdReplies = false;
        });
        Simulator::Stop(MilliSeconds(10));
        Simulator::Run();

        NS_TEST_EXPECT_MSG_EQ(m_firstData, 1u, "sender never probes for the lost result");
        NS_TEST_EXPECT_MSG_EQ(m_firstResults, 1u, "one result sent");
        NS_TEST_EXPECT_MSG_EQ(m_terminal.count(1), 0u, "no timeout or false success");
        NS_TEST_EXPECT_MSG_EQ(m_terminal.size(), 139u, "independent writes advance beyond 64 PSNs");
        NS_TEST_EXPECT_MSG_EQ(tx->GetRolOutstandingCount(), 1u, "lost result still pending");
        for (uint32_t id = 1; id <= 140; ++id)
            NS_TEST_EXPECT_MSG_EQ(m_runs[id], 1u, "each WRITE executed once");
        function->DestroyJetty(1, UbDestroyReason::ERROR);
        NS_TEST_EXPECT_MSG_EQ(m_terminal.count(1), 1u, "explicit abort supplies terminal outcome");
        NS_TEST_EXPECT_MSG_EQ(tx->GetRolOutstandingCount(), 0u, "explicit abort releases the pending slot");
        Simulator::Destroy();
        Config::Reset();
    }

    Ptr<Packet> m_original;
    bool m_holdReplies{false};
    uint32_t m_firstData{}, m_firstResults{}, m_firstTransportAcks{};
    std::set<uint32_t> m_terminal;
    std::map<uint32_t, uint32_t> m_runs;
};

class RolPendingPsnWrapTest : public TestCase
{
  public:
    RolPendingPsnWrapTest()
        : TestCase("wire PSN reuse waits for the previous ROL result at wraparound")
    {
    }

  private:
    int HoldResult(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        UbTransportHeader tp;
        auto body = ReadRtpHeader(packet, tp);
        if (!m_delayed && body && tp.GetRspSt() == 5 && tp.GetPsn() == 0)
        {
            body->AddHeader(tp);
            m_delayed = body;
            Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
            return 0;
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }

    void Complete(UbWqeCompletion outcome)
    {
        NS_TEST_EXPECT_MSG_EQ((outcome.outcome == UbWorkOutcome::COMPLETED), true, "write succeeds");
        m_completed.push_back(outcome.wqeId);
    }

    void DoRun() override
    {
        auto topo = BuildLocalTpTopology();
        InstallStaticTpPair(topo);
        auto sender = topo.sender->GetObject<UbController>();
        auto function = sender->GetUbFunction();
        const uint32_t src = topo.sender->GetId(), dst = topo.receiver->GetId();
        for (uint32_t jetty : {1u, 2u})
        {
            function->CreateJetty(src, dst, jetty, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            NS_TEST_ASSERT_MSG_EQ(sender->GetUbTransaction()->JettyBindTp(src, dst, jetty, false, {101}),
                                  true, "bind");
            function->GetJetty(jetty)->SetWqeCompletionCallback(MakeCallback(&RolPendingPsnWrapTest::Complete, this));
        }
        topo.receiverPort->SetFaultCallBack(MakeCallback(&RolPendingPsnWrapTest::HoldResult, this));
        auto tx = sender->GetTransportChannelManager()->GetTp(101);
        auto rx = topo.receiver->GetObject<UbController>()->GetTransportChannelManager()->GetTp(202);
        auto submit = [&](uint32_t id, uint32_t jetty) {
            auto wqe = function->CreateWqe(src, dst, 64, id, UbTransactionOpcode::WRITE);
            NS_TEST_ASSERT_MSG_EQ((function->SubmitWqe(wqe, jetty).status == UbWqeSubmissionStatus::ACCEPTED),
                                  true, "submit");
        };
        submit(1, 1);
        constexpr uint32_t cycle = 1u << 24;
        Simulator::Schedule(MicroSeconds(10), [&, this] {
            NS_TEST_ASSERT_MSG_NE(m_delayed, nullptr, "old result held");
            NS_TEST_ASSERT_MSG_EQ(tx->GetPsnSndUnaForTest(), 1u, "old DATA transport acknowledged");
            // Advance the idle DATA sequence to its last unused wire value in this epoch.
            tx->SetPsnSndUnaForTest(cycle - 1);
            tx->SetPsnSndNxtForTest(cycle - 1);
            tx->UpdatePsnCnt(cycle - 2);
            rx->SetPsnRecvNxtForTest(cycle - 1);
            submit(2, 2);
            submit(3, 2);
        });
        Simulator::Schedule(MicroSeconds(50), [&, this] {
            NS_TEST_EXPECT_MSG_EQ((m_completed == std::vector<uint32_t>{2}), true,
                                  "only the independent noncolliding PSN completes");
            NS_TEST_EXPECT_MSG_EQ(tx->GetPsnSndNxtForTest(), cycle, "wire PSN zero is still in use");
            tx->RecvTpAck(m_delayed->Copy());
        });
        Simulator::Stop(MilliSeconds(1));
        Simulator::Run();
        const std::vector<uint32_t> expected{2, 1, 3};
        NS_TEST_EXPECT_MSG_EQ((m_completed == expected), true, "released wire PSN is reused safely");
        NS_TEST_EXPECT_MSG_EQ(tx->GetRolOutstandingCount(), 0u, "both generations matched");
        Simulator::Destroy();
    }

    Ptr<Packet> m_delayed;
    std::vector<uint32_t> m_completed;
};

class RolRetireTest : public TestCase
{
  public:
    explicit RolRetireTest(bool beforeDelivery)
        : TestCase(beforeDelivery ? "retirement before delayed target delivery" :
                                   "retirement while target execution is outstanding"), m_before(beforeDelivery) {}
  private:
    void Complete(UbWqeCompletion c) { m_outcomes[c.wqeId].push_back(c.outcome); }
    void DoRun() override
    {
        auto topo = BuildLocalTpTopology();
        InstallStaticTpPair(topo);
        auto sender = topo.sender->GetObject<UbController>();
        auto receiver = topo.receiver->GetObject<UbController>();
        auto tx = sender->GetTransportChannelManager()->GetTp(101);
        auto function = sender->GetUbFunction();
        auto s = topo.sender->GetId(), d = topo.receiver->GetId();
        auto create = [&](uint32_t jetty) {
            function->CreateJetty(s, d, jetty, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            NS_TEST_ASSERT_MSG_EQ(sender->GetUbTransaction()->JettyBindTp(s,d,jetty,false,{101}), true, "bind");
            function->GetJetty(jetty)->SetWqeCompletionCallback(MakeCallback(&RolRetireTest::Complete, this));
        };
        auto submit = [&](uint32_t jetty, uint32_t id) {
            auto wqe = function->CreateWqe(s, d, 64, id, UbTransactionOpcode::WRITE);
            NS_TEST_ASSERT_MSG_EQ((function->SubmitWqe(wqe, jetty).status == UbWqeSubmissionStatus::ACCEPTED),
                                  true, "submit");
        };
        create(1);
        create(2);
        receiver->GetUbTransaction()->SetTargetExecutionDelay(m_before ? MicroSeconds(50) : Time(0));
        receiver->GetUbTransaction()->SetTargetExecutor(UbTargetExecutor(
            [this](Ptr<const UbWqeSegment> req, const UbTransactionRule&, UbTargetCompletion done) {
                ++m_runs[req->GetTaskId()];
                Simulator::Schedule(req->GetTaskId() == 70 ? MicroSeconds(500) :
                                    req->GetTaskId() == 73 ? MicroSeconds(350) : Time(0),
                                    [done] { done(UbWorkExecutionResult{}); });
            }));
        submit(1, 70);
        submit(2, 71);
        Simulator::Schedule(MicroSeconds(10), [&] {
            auto status = function->DestroyJetty(1, UbDestroyReason::ERROR);
            NS_TEST_ASSERT_MSG_EQ((status == UbDestroyStatus::COMPLETED), true, "abort old generation");
            create(1);
            submit(1, 72);
        });
        Simulator::Schedule(MicroSeconds(25), [&] {
            // Graceful TP drain preserves accepted sibling operations.
            sender->GetTransportChannelManager()->DestroyTp(101, UbDestroyReason::EXPLICIT);
        });
        Simulator::Schedule(MicroSeconds(200), [&] {
            function->DestroyJetty(1);
            function->DestroyJetty(2);
            sender->GetTransportChannelManager()->NotifyStateChanged(101);
        });
        Simulator::Schedule(MicroSeconds(250), [&] {
            receiver->GetTransportChannelManager()->DestroyTp(202, UbDestroyReason::EXPLICIT);
            NS_TEST_ASSERT_MSG_EQ(sender->GetTransportChannelManager()->Contains(101), false, "old TP drained");
            NS_TEST_ASSERT_MSG_EQ(receiver->GetTransportChannelManager()->Contains(202), false, "peer TP drained");
            InstallStaticTpPair(topo);
            create(1);
            submit(1, 73);
        });
        Simulator::Stop(MilliSeconds(10));
        Simulator::Run();
        for (auto id : {70u, 71u, 72u, 73u})
        {
            NS_TEST_ASSERT_MSG_EQ(m_outcomes[id].size(), 1u, "one terminal");
            NS_TEST_EXPECT_MSG_EQ((m_outcomes[id][0] == UbWorkOutcome::FAILED), (id == 70), "outcome");
            NS_TEST_EXPECT_MSG_EQ(m_runs[id], (id == 70 && m_before ? 0u : 1u), "generation-safe delivery");
        }
        NS_TEST_EXPECT_MSG_EQ(tx->GetRolOutstandingCount(), 0u, "pending waits retired");
        NS_TEST_EXPECT_MSG_NE(sender->GetTransportChannelManager()->GetTp(101), tx, "same number, new TP");
        Simulator::Destroy();
    }
    bool m_before;
    std::map<uint32_t,uint32_t> m_runs;
    std::map<uint32_t,std::vector<UbWorkOutcome>> m_outcomes;
};

class RolLateWireTest : public TestCase
{
  public:
    explicit RolLateWireTest(bool rebuildTp)
        : TestCase(rebuildTp ? "delayed wire frames across TP recreation" :
                               "undelivered original across Jetty recreation"), m_rebuildTp(rebuildTp) {}
  private:
    int Capture(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        auto view = packet->Copy();
        UbDatalinkPacketHeader dl;
        view->RemoveHeader(dl);
        if (dl.GetConfig() == static_cast<uint8_t>(UbDatalinkHeaderConfig::PACKET_IPV4))
        {
            UbIpBasedNetworkHeader net;
            Ipv4Header ip;
            UdpHeader udp;
            UbTransportHeader tp;
            view->RemoveHeader(net);
            view->RemoveHeader(ip);
            view->RemoveHeader(udp);
            view->RemoveHeader(tp);
            UbFlowTag flow;
            packet->PeekPacketTag(flow);
            const auto task = flow.GetFlowId();
            if (tp.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA))
            {
                m_psns[task] = tp.GetPsn();
                if (task == 90)
                    m_original = WireCopy(packet);
                if (task == 91 || (m_rebuildTp && task == 92))
                {
                    m_held = WireCopy(packet);
                    Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
                    return 0;
                }
            }
            if (task == 90 && tp.GetRspSt() == 5)
                m_oldResult = WireCopy(packet);
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }
    void Complete(UbWqeCompletion c) { m_terminals[c.wqeId].push_back(c.outcome); }
    void DoRun() override
    {
        auto topo = BuildLocalTpTopology();
        InstallStaticTpPair(topo);
        auto sender = topo.sender->GetObject<UbController>();
        auto receiver = topo.receiver->GetObject<UbController>();
        auto f = sender->GetUbFunction();
        auto s = topo.sender->GetId(), d = topo.receiver->GetId();
        auto wire = MakeCallback(&RolLateWireTest::Capture, this);
        topo.senderPort->SetFaultCallBack(wire);
        topo.receiverPort->SetFaultCallBack(wire);
        auto bind = [&] {
            f->CreateJetty(s, d, 1, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            NS_TEST_ASSERT_MSG_EQ(sender->GetUbTransaction()->JettyBindTp(s, d, 1, false, {101}), true, "bind");
            f->GetJetty(1)->SetWqeCompletionCallback(MakeCallback(&RolLateWireTest::Complete, this));
        };
        auto send = [&](uint32_t id) {
            auto wqe = f->CreateWqe(s, d, 64, id, UbTransactionOpcode::WRITE);
            wqe->SetRemoteAddress(id);
            NS_TEST_ASSERT_MSG_EQ((f->SubmitWqe(wqe, 1).status == UbWqeSubmissionStatus::ACCEPTED), true, "submit");
        };
        receiver->GetUbTransaction()->SetTargetExecutor(UbTargetExecutor(
            [this](Ptr<const UbWqeSegment> seg, const UbTransactionRule&, UbTargetCompletion done) {
                auto address = seg->GetRemoteAddress();
                ++m_writes[address];
                if (address == 92)
                    m_newCompletion = done;
                else
                    done(UbWorkExecutionResult{});
            }));
        bind();
        send(90);
        if (!m_rebuildTp)
            Simulator::Schedule(MicroSeconds(5), [&] { send(91); });
        Simulator::Schedule(MicroSeconds(10), [&, this] {
            NS_TEST_ASSERT_MSG_EQ(m_terminals[90].size(), 1u, "original result arrived");
            NS_TEST_ASSERT_MSG_EQ((f->DestroyJetty(1, UbDestroyReason::ERROR) == UbDestroyStatus::COMPLETED), true, "old Jetty closed");
            if (m_rebuildTp)
            {
                NS_TEST_ASSERT_MSG_EQ((sender->GetTransportChannelManager()->DestroyTp(101) == UbDestroyStatus::COMPLETED), true, "sender closed");
                NS_TEST_ASSERT_MSG_EQ((receiver->GetTransportChannelManager()->DestroyTp(202) == UbDestroyStatus::COMPLETED), true, "target closed");
                InstallStaticTpPair(topo);
            }
            bind();
            send(92);
        });
        Simulator::Schedule(MicroSeconds(20), [&, this] {
            NS_TEST_ASSERT_MSG_NE(m_oldResult, nullptr, "captured actual result");
            NS_TEST_ASSERT_MSG_NE(m_held, nullptr, "captured actual data");
            topo.senderPort->Receive(m_oldResult);
            topo.receiverPort->Receive(m_original);
            topo.receiverPort->Receive(m_held);
        });
        Simulator::Schedule(MicroSeconds(30), [this] {
            NS_TEST_ASSERT_MSG_EQ(m_terminals[92].empty(), true, "stale result cannot complete new work");
            NS_TEST_ASSERT_MSG_EQ(m_newCompletion.IsNull(), false, "replacement reached executor");
            m_newCompletion(UbWorkExecutionResult{});
            m_newCompletion = {};
        });
        Simulator::Stop(MilliSeconds(1));
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_terminals[92].size(), 1u, "one replacement terminal");
        NS_TEST_EXPECT_MSG_EQ((m_terminals[92][0] == UbWorkOutcome::COMPLETED), true, "replacement succeeded");
        NS_TEST_EXPECT_MSG_EQ(m_writes[90], 1u, "no duplicate old write");
        NS_TEST_EXPECT_MSG_EQ(m_writes[91], 0u, "retired original cannot write");
        NS_TEST_EXPECT_MSG_EQ(m_writes[92], 1u, "new write exactly once");
        NS_TEST_EXPECT_MSG_NE(m_psns[90], m_psns[92], "connection PSNs survive reconstruction");
        std::clog << "recreate TP=" << m_rebuildTp << " old/new PSNs=" << m_psns[90] << '/'
                  << m_psns[92] << " writes at 90/91/92=" << m_writes[90] << '/' << m_writes[91]
                  << '/' << m_writes[92] << '\n';
        Simulator::Destroy();
    }
    bool m_rebuildTp;
    Ptr<Packet> m_original, m_held, m_oldResult;
    UbTargetCompletion m_newCompletion;
    std::map<uint32_t, uint32_t> m_psns, m_writes;
    std::map<uint32_t, std::vector<UbWorkOutcome>> m_terminals;
};

class RolResultWaitSuite : public TestSuite
{
  public:
    RolResultWaitSuite() : TestSuite("unified-bus-rol-result-wait", Type::UNIT)
    {
        AddTestCase(new RolLateWireTest(false), TestCase::Duration::QUICK);
        AddTestCase(new RolLateWireTest(true), TestCase::Duration::QUICK);
        AddTestCase(new RolResultRestoresCaqmCreditTest(false), TestCase::Duration::QUICK);
        AddTestCase(new RolResultRestoresCaqmCreditTest(true), TestCase::Duration::QUICK);
        AddTestCase(new RolFeedbackOrderTest, TestCase::Duration::QUICK);
        AddTestCase(new RolCapacityTest, TestCase::Duration::QUICK);
        AddTestCase(new RolPendingPsnWrapTest, TestCase::Duration::QUICK);
        AddTestCase(new RolRetireTest(false), TestCase::Duration::QUICK);
        AddTestCase(new RolRetireTest(true), TestCase::Duration::QUICK);
    }
};
static RolResultWaitSuite g_resultWait;

static RolBindingSuite g_binding;
static WriteConfirmationSuite g_controls(true), g_rol(false);
} // namespace
