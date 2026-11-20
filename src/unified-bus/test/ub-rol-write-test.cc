// SPDX-License-Identifier: GPL-2.0-only
#include "ub-local-tp-test-fixture.h"

#include "ns3/config.h"
#include "ns3/test.h"
#include "ns3/ub-ta-codec.h"
#include "ns3/ub-ctp.h"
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
            NS_TEST_EXPECT_MSG_EQ(m_writes, 1u, "target write precedes completion");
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
            NS_TEST_ASSERT_MSG_EQ(sender->GetCtpTransportService()->PrepareJetty(jetty, key),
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
        const uint32_t bytes = m_ctp ? 64 : 8192;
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
                    NS_TEST_ASSERT_MSG_EQ(length, m_expected.size(), "target write length");
                    auto payload = request->GetExplicitPayload();
                    NS_TEST_ASSERT_MSG_NE(payload, nullptr, "target receives explicit bytes");
                    Simulator::Schedule(MilliSeconds(1), [this, payload, length, done]() {
                        payload->CopyData(m_data.data(), length);
                        NS_TEST_EXPECT_MSG_EQ((m_data == m_expected), true, "received data verified");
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
        NS_TEST_EXPECT_MSG_EQ(m_taacks, (m_ctp || !m_rol ? 1u : 0u), "independent TAACK count");
        NS_TEST_EXPECT_MSG_EQ(m_results, (!m_ctp && m_rol ? 1u : 0u), "result TPACK count");
        NS_TEST_EXPECT_MSG_EQ(jetty->GetTaSsnSndUna(), 1u, "one slice retired");
        NS_TEST_EXPECT_MSG_EQ(jetty->GetTaSsnSndNxt(), 1u, "window empty");
        NS_TEST_EXPECT_MSG_EQ(transaction->GetActiveOperationCount(), 0u, "operations retired");
        Simulator::Destroy();
        Config::Reset();
    }

    bool m_ctp, m_rol, m_async;
    std::vector<uint8_t> m_expected, m_data;
    uint32_t m_packets{}, m_results{}, m_taacks{}, m_writes{}, m_completions{};
    uint32_t m_lastPsn{UINT32_MAX};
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
        if (header.GetRspSt() != 5)
            return;
        UbFlowTag tag;
        copy->PeekPacketTag(tag);
        if (tag.GetFlowId() != 43)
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
        m_senderTp = nullptr;
        Simulator::Destroy();
    }
    Ptr<UbTransportChannel> m_senderTp;
    uint32_t m_wireErrors{};
    UbTargetCompletion m_deferred;
    std::map<uint32_t, uint32_t> m_executions;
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

static RolBindingSuite g_binding;
static WriteConfirmationSuite g_controls(true), g_rol(false);
} // namespace
