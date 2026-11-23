// SPDX-License-Identifier: GPL-2.0-only
#include "ub-local-tp-test-fixture.h"

#include "ns3/config.h"
#include "ns3/enum.h"
#include "ns3/test.h"
#include "ns3/ub-ta-codec.h"
#include "ns3/ub-ctp.h"
#include <fstream>
#include <numeric>

namespace
{
using namespace ns3;

class WriteConfirmationTest : public TestCase
{
  public:
    WriteConfirmationTest(bool ctp, bool rol, bool async)
        : TestCase(std::string(ctp ? "CTP" : "RTP") + (rol ? " ROL" : " ROI") +
                   (async ? " asynchronous" : " built-in") + " write confirmation"),
          m_ctp(ctp), m_rol(rol), m_async(async)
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
                if (atRequester && tp.GetTPOpcode() ==
                        static_cast<uint8_t>(TpOpcode::TP_OPCODE_ACK_WITHOUT_CETPH) &&
                    tp.GetRspSt() == 5)
                {
                    ++m_results;
                    NS_TEST_EXPECT_MSG_EQ(+tp.GetRspInfo(), 2, "ordinary WRITE success");
                    NS_TEST_EXPECT_MSG_EQ(tp.GetPsn(), m_lastPsn, "result identifies last packet");
                    NS_TEST_EXPECT_MSG_EQ((m_data == m_expected), true, "write precedes result");
                }
                return;
            }
            if (!atRequester)
            {
                ++m_packets;
                if (tp.GetLastPacket())
                    m_lastPsn = tp.GetPsn();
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
        GlobalValue::Bind("UB_CC_ENABLED", BooleanValue(false));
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

        auto observer = MakeCallback(&WriteConfirmationTest::OnWire, this);
        topo.senderPort->TraceConnectWithoutContext("PktRcvNotify", observer.Bind(true));
        topo.receiverPort->TraceConnectWithoutContext("PktRcvNotify", observer.Bind(false));
        const uint32_t bytes = m_ctp && m_async ? UbCtpTransportConstraints{}.maxSegmentBytes + 64
                                                : m_ctp ? 64 : 8192;
        m_slices = m_ctp && m_async ? 2 : 1;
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
        NS_TEST_EXPECT_MSG_EQ(m_results, (!m_ctp && m_rol ? 1u : 0u), "result TPACK count");
        NS_TEST_EXPECT_MSG_EQ(jetty->GetTaSsnSndUna(), m_slices, "all slices retired");
        NS_TEST_EXPECT_MSG_EQ(jetty->GetTaSsnSndNxt(), m_slices, "window empty");
        NS_TEST_EXPECT_MSG_EQ(transaction->GetActiveOperationCount(), 0u, "operations retired");
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_ctp, m_rol, m_async;
    uint32_t m_slices{1};
    Ptr<Packet> m_firstTaack;
    Ptr<UbCtpTransportService> m_requester;
    std::vector<uint8_t> m_expected, m_data;
    uint32_t m_packets{}, m_results{}, m_taacks{}, m_writes{}, m_completions{};
    uint32_t m_lastPsn{UINT32_MAX};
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
        NS_TEST_EXPECT_MSG_EQ(+header.GetRspInfo(), 1, "unrecoverable error on the wire");
        auto duplicate = copy->Copy();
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
class RolBindingSuite : public TestSuite
{
  public:
    RolBindingSuite() : TestSuite("unified-bus-rol-binding", Type::UNIT)
    {
        AddTestCase(new RolBindingTest, TestCase::Duration::QUICK);
    }
};
class RolOrderTest : public TestCase
{
  public:
    explicit RolOrderTest(bool error)
        : TestCase(error ? "ordered successor follows predecessor failure" :
                           "SO delivery waits for all preceding RO slices"), m_error(error) {}

  private:
    void Receive(Ptr<Packet> packet)
    {
        UbFlowTag flow;
        if (packet->PeekPacketTag(flow) && flow.GetFlowId() == 52 && !m_arrived)
            m_arrived = Simulator::Now();
    }
    void Complete(UbWqeCompletion event)
    {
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
            auto id = request->GetTaskId();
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
        NS_TEST_EXPECT_MSG_EQ((*m_arrived < m_execution[50].back()), true, "B interleaves with A slices");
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
                  << " A_finished_ps=" << m_finished.GetPicoSeconds() << " B_delivered_ps="
                  << (m_error ? -1 : m_execution[52][0].GetPicoSeconds()) << '\n';
        Simulator::Destroy();
    }
    bool m_error;
    std::optional<Time> m_arrived;
    Time m_finished;
    std::map<uint32_t, std::vector<Time>> m_execution;
    std::map<uint32_t, std::vector<UbWorkOutcome>> m_outcomes;
};

class RolOrderSuite : public TestSuite
{
  public:
    RolOrderSuite() : TestSuite("unified-bus-rol-order", Type::UNIT)
    {
        AddTestCase(new RolOrderTest(false), TestCase::Duration::QUICK);
        AddTestCase(new RolOrderTest(true), TestCase::Duration::QUICK);
    }
};
static RolOrderSuite g_order;

class RolReplayTest : public TestCase
{
  public:
    RolReplayTest() : TestCase("lost ROL results retry after data ACK and retire while idle") {}
  private:
    int OnWire(Ptr<Packet> packet, uint32_t, uint32_t, Ptr<UbPort> port)
    {
        auto copy = packet->Copy();
        UbDatalinkPacketHeader dl;
        copy->RemoveHeader(dl);
        if (dl.GetConfig() == static_cast<uint8_t>(UbDatalinkHeaderConfig::PACKET_IPV4))
        {
            UbIpBasedNetworkHeader network;
            Ipv4Header ip;
            UdpHeader udp;
            UbTransportHeader tp;
            copy->RemoveHeader(network);
            copy->RemoveHeader(ip);
            copy->RemoveHeader(udp);
            copy->PeekHeader(tp);
            UbFlowTag flow;
            packet->PeekPacketTag(flow);
            const auto id = flow.GetFlowId();
            if (tp.GetRspSt() == 5)
            {
                ++m_results[id];
                if ((id == 60 || id == 62) && m_results[id] == 1)
                {
                    Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
                    return 0;
                }
                if (id == 63 || id == 65)
                {
                    m_late = copy;
                    Simulator::ScheduleNow(&UbPort::TransmitComplete, port);
                    return 0;
                }
            }
            else if (tp.GetTPOpcode() == static_cast<uint8_t>(TpOpcode::TP_OPCODE_RELIABLE_TA) &&
                     tp.GetLastPacket())
                ++m_ends[id];
        }
        port->TransmitPacket(packet, Time(0));
        return 0;
    }
    void Complete(UbWqeCompletion completion) { m_outcomes[completion.wqeId].push_back(completion); }

    void DoRun() override
    {
        Config::Reset();
        auto topo = BuildLocalTpTopology();
        InstallStaticTpPair(topo);
        auto sender = topo.sender->GetObject<UbController>();
        auto receiver = topo.receiver->GetObject<UbController>();
        auto txTp = sender->GetTransportChannelManager()->GetTp(101);
        auto rxTp = receiver->GetTransportChannelManager()->GetTp(202);
        txTp->SetAttribute("RolResultTimeout", TimeValue(MicroSeconds(100)));
        txTp->SetAttribute("MaxRetransAttempts", UintegerValue(3));
        // Start just before 24-bit wire PSN wrap. B cumulatively confirms from the new epoch.
        const uint64_t first = (uint64_t{1} << 24) - 1;
        txTp->SetPsnSndUnaForTest(first);
        txTp->SetPsnSndNxtForTest(first);
        txTp->UpdatePsnCnt(first);
        rxTp->SetPsnRecvNxtForTest(first);
        auto wire = MakeCallback(&RolReplayTest::OnWire, this);
        topo.senderPort->SetFaultCallBack(wire);
        topo.receiverPort->SetFaultCallBack(wire);
        auto src = topo.sender->GetId();
        auto dst = topo.receiver->GetId();
        auto function = sender->GetUbFunction();
        for (auto id : {1u, 2u})
        {
            function->CreateJetty(src, dst, id, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
            NS_TEST_ASSERT_MSG_EQ(sender->GetUbTransaction()->JettyBindTp(src, dst, id, false, {101}),
                                  true, "bind");
            function->GetJetty(id)->SetWqeCompletionCallback(MakeCallback(&RolReplayTest::Complete, this));
        }
        receiver->GetUbTransaction()->SetTargetExecutor(UbTargetExecutor(
            [this](Ptr<const UbWqeSegment> segment, const UbTransactionRule&, UbTargetCompletion done) {
                auto id = segment->GetTaskId();
                ++m_executions[id];
                UbWorkExecutionResult result;
                if (id == 62)
                    result.protocolStatus = UbTransactionProtocolStatus::UNRECOVERABLE;
                Simulator::Schedule(id == 60 ? MicroSeconds(150) : Time(0), [done, result] { done(result); });
            }));
        auto send = [&](uint32_t jetty, uint32_t id) {
            auto wqe = function->CreateWqe(src, dst, 64, id, UbTransactionOpcode::WRITE);
            NS_TEST_EXPECT_MSG_EQ((function->SubmitWqe(wqe, jetty).status ==
                                   UbWqeSubmissionStatus::ACCEPTED), true, "admitted");
        };
        send(1, 60);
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
                                  "last permanently lost response leaves no outstanding data");
            NS_TEST_EXPECT_MSG_EQ(rxTp->GetRolReplayCount(), 0u, "timeout releases last cached result");
            txTp->RecvTpAck(m_late->Copy());
            send(2, 64);
        });
        Simulator::Schedule(MilliSeconds(3), [&] { send(1, 65); });
        Simulator::Schedule(MilliSeconds(3) + MicroSeconds(50), [&, this] {
            NS_TEST_ASSERT_MSG_EQ(m_results[65], 1u, "waiting for the lost result");
            function->DestroyJetty(1, UbDestroyReason::ERROR);
            txTp->RecvTpAck(m_late->Copy());
            send(2, 66);
        });
        Simulator::Stop(MilliSeconds(100));
        Simulator::Run();
        for (auto id : {60u, 61u, 62u, 63u, 64u, 65u, 66u})
        {
            NS_TEST_EXPECT_MSG_EQ(m_executions[id], 1u, "one target execution task " << id);
            NS_TEST_ASSERT_MSG_EQ(m_outcomes[id].size(), 1u, "one sender terminal task " << id);
            NS_TEST_EXPECT_MSG_EQ((m_outcomes[id][0].outcome == UbWorkOutcome::FAILED),
                                  (id == 62 || id == 63 || id == 65), "terminal result");
        }
        NS_TEST_EXPECT_MSG_EQ((m_outcomes[62][0].reason == UbWqeFailureReason::TARGET_UNRECOVERABLE),
                              true, "target failure reason");
        NS_TEST_EXPECT_MSG_EQ((m_outcomes[63][0].reason ==
                              UbWqeFailureReason::RESULT_TIMEOUT_REMOTE_STATE_UNKNOWN),
                              true, "timeout reports unknown remote state");
        NS_TEST_EXPECT_MSG_EQ(m_ends[60], 3u, "duplicates during and after execution");
        NS_TEST_EXPECT_MSG_EQ(m_results[60], 2u, "successful result replayed");
        NS_TEST_EXPECT_MSG_EQ(m_results[62], 2u, "error result replayed");
        NS_TEST_EXPECT_MSG_EQ(m_ends[65], 1u, "destroy cancelled replay timer");
        NS_TEST_EXPECT_MSG_EQ(m_results[63], 4u, "finite retry budget");
        NS_TEST_EXPECT_MSG_EQ(sender->GetUbTransaction()->GetResidentSegmentCount(), 0u, "idle sender");
        NS_TEST_EXPECT_MSG_EQ(txTp->GetRolOutstandingCount(), 0u, "no result timers");
        NS_TEST_EXPECT_MSG_EQ(rxTp->GetRolReplayCount(), 0u, "target cache retired at idle");
        Simulator::Destroy();
        Config::Reset();
    }
    Ptr<Packet> m_late;
    std::map<uint32_t, uint32_t> m_results, m_ends, m_executions;
    std::map<uint32_t, std::vector<UbWqeCompletion>> m_outcomes;
};
class RolCapacityTest : public TestCase
{
  public:
    RolCapacityTest() : TestCase("ROL result retention is bounded under sustained writes") {}
  private:
    void Sample(Ptr<Packet>)
    {
        m_peakSender = std::max(m_peakSender, m_tx->GetRolOutstandingCount());
        m_peakTarget = std::max(m_peakTarget, m_rx->GetRolReplayCount());
    }
    void Complete(UbWqeCompletion c)
    {
        NS_TEST_EXPECT_MSG_EQ((c.outcome == UbWorkOutcome::COMPLETED), true, "all succeed");
        m_completed.insert(c.wqeId);
    }
    void DoRun() override
    {
        auto topo = BuildLocalTpTopology();
        InstallStaticTpPair(topo);
        auto sender = topo.sender->GetObject<UbController>();
        auto target = topo.receiver->GetObject<UbController>();
        m_tx = sender->GetTransportChannelManager()->GetTp(101);
        m_rx = target->GetTransportChannelManager()->GetTp(202);
        m_tx->SetMaxQueueSizeForTest(2);
        auto observe = MakeCallback(&RolCapacityTest::Sample, this);
        topo.senderPort->TraceConnectWithoutContext("PktRcvNotify", observe);
        topo.receiverPort->TraceConnectWithoutContext("PktRcvNotify", observe);
        auto s = topo.sender->GetId(), d = topo.receiver->GetId();
        auto function = sender->GetUbFunction();
        function->CreateJetty(s, d, 1, UbJettyLifetime::REUSABLE, TransactionServiceMode::ROL);
        NS_TEST_ASSERT_MSG_EQ(sender->GetUbTransaction()->JettyBindTp(s, d, 1, false, {101}), true, "bind");
        function->GetJetty(1)->SetWqeCompletionCallback(MakeCallback(&RolCapacityTest::Complete, this));
        target->GetUbTransaction()->SetTargetExecutor(UbTargetExecutor(
            [this](Ptr<const UbWqeSegment> req, const UbTransactionRule&, UbTargetCompletion done) {
                ++m_runs[req->GetTaskId()];
                Simulator::Schedule(req->GetTaskId() % 2 ? MicroSeconds(20) : Time(0),
                                    [done] { done(UbWorkExecutionResult{}); });
            }));
        for (uint32_t id = 1; id <= 12; ++id)
        {
            auto wqe = function->CreateWqe(s, d, 64, id, UbTransactionOpcode::WRITE);
            NS_TEST_ASSERT_MSG_EQ((function->SubmitWqe(wqe, 1).status == UbWqeSubmissionStatus::ACCEPTED),
                                  true, "all WQEs accepted");
        }
        Simulator::Stop(MilliSeconds(10));
        Simulator::Run();
        NS_TEST_EXPECT_MSG_EQ(m_completed.size(), 12u, "more completions than capacity");
        for (uint32_t id = 1; id <= 12; ++id)
            NS_TEST_EXPECT_MSG_EQ(m_runs[id], 1u, "each executed once");
        NS_TEST_EXPECT_MSG_EQ(m_peakSender, 2u, "two concurrent waits");
        NS_TEST_EXPECT_MSG_EQ((m_peakTarget <= 2 && m_peakTarget > 0), true, "bounded peer replay");
        NS_TEST_EXPECT_MSG_EQ(m_rx->GetRolReplayCount(), 0u, "idle peer reclaimed last result");
        m_rx = m_tx = nullptr;
        Simulator::Destroy();
    }
    Ptr<UbTransportChannel> m_tx, m_rx;
    size_t m_peakSender{}, m_peakTarget{};
    std::set<uint32_t> m_completed;
    std::map<uint32_t, uint32_t> m_runs;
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
        auto rx = receiver->GetTransportChannelManager()->GetTp(202);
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
                Simulator::Schedule(req->GetTaskId() == 70 ? MicroSeconds(100) : Time(0),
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
        NS_TEST_EXPECT_MSG_EQ(tx->GetRolOutstandingCount(), 0u, "timers retired");
        NS_TEST_EXPECT_MSG_EQ(rx->GetRolReplayCount(), 0u, "results retired");
        NS_TEST_EXPECT_MSG_NE(sender->GetTransportChannelManager()->GetTp(101), tx, "same number, new TP");
        Simulator::Destroy();
    }
    bool m_before;
    std::map<uint32_t,uint32_t> m_runs;
    std::map<uint32_t,std::vector<UbWorkOutcome>> m_outcomes;
};

class RolReplaySuite : public TestSuite
{
  public:
    RolReplaySuite() : TestSuite("unified-bus-rol-replay", Type::UNIT)
    {
        AddTestCase(new RolReplayTest, TestCase::Duration::QUICK);
        AddTestCase(new RolCapacityTest, TestCase::Duration::QUICK);
        AddTestCase(new RolRetireTest(false), TestCase::Duration::QUICK);
        AddTestCase(new RolRetireTest(true), TestCase::Duration::QUICK);
    }
};
static RolReplaySuite g_replay;

static RolBindingSuite g_binding;
static WriteConfirmationSuite g_controls(true), g_rol(false);
} // namespace
