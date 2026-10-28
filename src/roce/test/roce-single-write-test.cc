// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/ethernet-header.h"
#include "ns3/ethernet-trailer.h"
#include "ns3/ipv4-header.h"
#include "ns3/node.h"
#include "ns3/packet.h"
#include "ns3/roce-header.h"
#include "ns3/roce-network-helper.h"
#include "ns3/test.h"
#include "ns3/uinteger.h"

#include <array>

using namespace ns3;

namespace
{
class RoceWireHeaderTest : public TestCase
{
  public:
    RoceWireHeaderTest()
        : TestCase("RC Write Only BTH and RETH use network byte order")
    {
    }

  private:
    void DoRun() override
    {
        RoceRethHeader reth;
        reth.SetVirtualAddress(0x0102030405060708ULL);
        reth.SetRkey(0x11223344);
        reth.SetDmaLength(0x55667788);
        RoceBthHeader bth;
        bth.SetOpcode(0x0a);
        bth.SetDestinationQp(0x010203);
        bth.SetPsn(0x040506);
        Ptr<Packet> packet = Create<Packet>();
        packet->AddHeader(reth);
        packet->AddHeader(bth);
        const std::array<uint8_t, 28> expected{
            0x0a, 0x00, 0xff, 0xff, 0x00, 0x01, 0x02, 0x03, 0x00, 0x04, 0x05, 0x06, 0x01, 0x02,
            0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88};
        std::array<uint8_t, 28> actual{};
        NS_TEST_ASSERT_MSG_EQ(packet->GetSize(), 28, "IBTA BTH 12 + RETH 16");
        packet->CopyData(actual.data(), actual.size());
        NS_TEST_ASSERT_MSG_EQ((actual == expected), true, "IBTA BTH/RETH field layout");
    }
};

class RoceSharedFabricBackpressureTest : public TestCase
{
  public:
    RoceSharedFabricBackpressureTest()
        : TestCase("RoCE switch shares VOQ scheduling and preserves its head under egress backpressure")
    {
    }

  private:
    void DoRun() override
    {
        NS_TEST_ASSERT_MSG_EQ(RoceSwitch::MapPriorityToTrafficClass(0), 1u, "priority zero mapping");
        NS_TEST_ASSERT_MSG_EQ(RoceSwitch::MapPriorityToTrafficClass(7), 8u, "priority seven mapping");
        Ptr<Node> sourceNode = CreateObject<Node>();
        Ptr<Node> switchNode = CreateObject<Node>();
        Ptr<Node> targetNode = CreateObject<Node>();
        RoceNetworkHelper helper;
        const DataRate rate("8Gbps");
        auto source = helper.AddPort(sourceNode, Mac48Address("00:00:00:00:01:01"), rate);
        auto input = helper.AddPort(switchNode, Mac48Address("00:00:00:00:01:02"), rate);
        auto output = helper.AddPort(switchNode, Mac48Address("00:00:00:00:01:03"), rate);
        auto target = helper.AddPort(targetNode, Mac48Address("00:00:00:00:01:04"), rate);
        helper.Connect(source, input, NanoSeconds(1));
        helper.Connect(output, target, NanoSeconds(1));
        auto sw = helper.InstallSwitch(switchNode);
        sw->AddRoute(Ipv4Address("10.0.0.2"), output,
                     Mac48Address::ConvertFrom(target->GetAddress()));
        output->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(64));

        Ptr<Packet> datagram = Create<Packet>(100);
        Ipv4Header ipv4;
        ipv4.SetSource(Ipv4Address("10.0.0.1"));
        ipv4.SetDestination(Ipv4Address("10.0.0.2"));
        ipv4.SetProtocol(17);
        ipv4.SetTtl(64);
        ipv4.SetPayloadSize(datagram->GetSize());
        ipv4.EnableChecksum();
        datagram->AddHeader(ipv4);
        NS_TEST_ASSERT_MSG_EQ(source->Send(datagram,
                                           Mac48Address::ConvertFrom(input->GetAddress()),
                                           0x0800),
                              true,
                              "source sends IPv4 datagram to switch ingress");
        Simulator::Schedule(NanoSeconds(200), [this, sw, output]() {
            const auto group = sw->GetFabric()->BuildVoqGroupKey(output->GetIfIndex(), 1);
            const auto* queue = sw->GetFabric()->FindVoq(group, 0);
            NS_TEST_ASSERT_MSG_NE(queue, nullptr, "shared fabric creates output VOQ");
            Ptr<UbIngressQueue> ingress = *queue;
            NS_TEST_ASSERT_MSG_EQ(ingress->GetNextPacketSize(), 138u,
                                  "backpressure retains Ethernet frame accounting at VOQ head");
            output->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(4096));
            output->GetSwitchOutput()->TriggerAllocator();
        });
        Simulator::Schedule(NanoSeconds(500), [this, sw, output]() {
            const auto group = sw->GetFabric()->BuildVoqGroupKey(output->GetIfIndex(), 1);
            const auto* queue = sw->GetFabric()->FindVoq(group, 0);
            NS_TEST_ASSERT_MSG_NE(queue, nullptr, "shared VOQ remains registered after service");
            NS_TEST_ASSERT_MSG_EQ((*queue)->IsEmpty(), true,
                                  "allocator drains the VOQ after output capacity returns");
        });
        Simulator::Stop(NanoSeconds(600));
        Simulator::Run();
        Simulator::Destroy();
    }
};

class RoceWritePathTest : public TestCase
{
  public:
    explicit RoceWritePathTest(uint32_t executorDelay)
        : TestCase("single Write executes then ACK completes over real switch and ports; executor "
                   "delay=" +
                   std::to_string(executorDelay)),
          m_executorDelay(executorDelay)
    {
    }

  private:
    void Execute(const RoceExecutionRequest& request, RoceTransportService::ExecutionDone done)
    {
        ++m_executions;
        NS_TEST_ASSERT_MSG_EQ(Simulator::GetContext(),
                              m_targetNode->GetId(),
                              "executor owner context");
        NS_TEST_ASSERT_MSG_EQ(request.qpn, 3, "wire destination QPN selects receiver");
        NS_TEST_ASSERT_MSG_EQ(request.address, 0x0102030405060708ULL, "wire RETH address");
        NS_TEST_ASSERT_MSG_EQ(request.rkey, 0x11223344, "rkey delivered to future memory executor");
        NS_TEST_ASSERT_MSG_EQ(request.bytes, 5, "wire RETH length");
        std::array<uint8_t, 5> received{};
        request.data->CopyData(received.data(), received.size());
        NS_TEST_ASSERT_MSG_EQ((received == m_payload), true, "payload excluding protocol padding");
        m_executionStart = Simulator::Now();
        Simulator::Schedule(NanoSeconds(m_executorDelay),
                            [done]() { done(RoceExecutionResult{}); });
    }

    void Completed(const RoceCompletion& completion)
    {
        ++m_completions;
        m_completed = Simulator::Now();
        NS_TEST_ASSERT_MSG_EQ(Simulator::GetContext(),
                              m_sourceNode->GetId(),
                              "requester owner context");
        NS_TEST_ASSERT_MSG_EQ(completion.qpn, 3, "local QP");
        NS_TEST_ASSERT_MSG_EQ(completion.workRequestId, 999, "local work request association");
        NS_TEST_ASSERT_MSG_EQ((completion.status == RoceCompletionStatus::SUCCESS),
                              true,
                              "successful RC ACK");
        NS_TEST_ASSERT_MSG_EQ(completion.bytes, 5, "completion byte length");
    }

    void Executed(uint32_t qpn, uint32_t psn)
    {
        m_executed = Simulator::Now();
        NS_TEST_ASSERT_MSG_EQ(qpn, 3, "target QPN");
        NS_TEST_ASSERT_MSG_EQ(psn, 0x040506, "target PSN");
    }

    void Acknowledged(uint32_t, uint32_t)
    {
        ++m_acks;
        NS_TEST_ASSERT_MSG_EQ(Simulator::Now(),
                              m_executed + NanoSeconds(178),
                              "ACK traverses two serialized links and one switch allocation");
    }

    void SourceFrame(Ptr<const Packet> frame)
    {
        ++m_writeFrames;
        NS_TEST_ASSERT_MSG_EQ(frame->GetSize(), 86, "5 payload + 3 IB pad: full frame 86 bytes");
        Ptr<Packet> copy = frame->Copy();
        EthernetHeader ethernet(false);
        copy->RemoveHeader(ethernet);
        NS_TEST_ASSERT_MSG_EQ(ethernet.GetLengthType(), 0x0800, "Ethernet IPv4");
        Ipv4Header ipv4;
        copy->RemoveHeader(ipv4);
        NS_TEST_ASSERT_MSG_EQ(ipv4.GetPayloadSize(), 48, "UDP length includes ICRC");
        NS_TEST_ASSERT_MSG_EQ(ipv4.GetTtl(), 64, "initial TTL");
        UdpHeader udp;
        copy->RemoveHeader(udp);
        NS_TEST_ASSERT_MSG_EQ(udp.GetDestinationPort(), 4791, "IANA RoCEv2 UDP destination");
        RoceBthHeader bth;
        copy->RemoveHeader(bth);
        NS_TEST_ASSERT_MSG_EQ(bth.GetOpcode(), 0x0a, "RC Write Only, not UB TA");
        NS_TEST_ASSERT_MSG_EQ(bth.GetDestinationQp(), 3, "configured peer QPN");
        NS_TEST_ASSERT_MSG_EQ(bth.GetPsn(), 0x040506, "configured initial send PSN");
        NS_TEST_ASSERT_MSG_EQ(bth.GetPadCount(), 3, "IB pad count");
        NS_TEST_ASSERT_MSG_EQ(bth.GetAckRequest(), true, "request RC ACK");
    }

    void TargetFrame(Ptr<const Packet> frame)
    {
        ++m_ackFrames;
        NS_TEST_ASSERT_MSG_EQ(frame->GetSize(), 66, "RC ACK frame with AETH and ICRC");
        Ptr<Packet> copy = frame->Copy();
        EthernetHeader ethernet(false);
        copy->RemoveHeader(ethernet);
        Ipv4Header ipv4;
        copy->RemoveHeader(ipv4);
        UdpHeader udp;
        copy->RemoveHeader(udp);
        RoceBthHeader bth;
        copy->RemoveHeader(bth);
        NS_TEST_ASSERT_MSG_EQ(bth.GetOpcode(), 0x11, "RC ACK only; no UB TAACK");
        RoceAethHeader aeth;
        copy->RemoveHeader(aeth);
        NS_TEST_ASSERT_MSG_EQ(aeth.GetSyndrome(),
                              0x1f,
                              "ACK without end-to-end credit advertisement");
        NS_TEST_ASSERT_MSG_EQ(aeth.GetMsn(), 1, "one completed new message");
        NS_TEST_ASSERT_MSG_EQ(Simulator::Now(),
                              m_executed,
                              "ACK begins after execution completion");
    }

    void DoRun() override
    {
        m_sourceNode = CreateObject<Node>();
        m_targetNode = CreateObject<Node>();
        Ptr<Node> switchNode = CreateObject<Node>();
        RoceNetworkHelper helper;
        DataRate rate("8Gbps"); // 1 byte/ns; expected times below are worked from wire bytes
        auto source = helper.AddPort(m_sourceNode, Mac48Address("00:00:00:00:00:01"), rate);
        auto swLeft = helper.AddPort(switchNode, Mac48Address("00:00:00:00:00:02"), rate);
        auto swRight = helper.AddPort(switchNode, Mac48Address("00:00:00:00:00:03"), rate);
        auto target = helper.AddPort(m_targetNode, Mac48Address("00:00:00:00:00:04"), rate);
        helper.Connect(source, swLeft, NanoSeconds(7));
        helper.Connect(swRight, target, NanoSeconds(7));
        auto sw = helper.InstallSwitch(switchNode);
        sw->SetAttribute("InPortProcessingDelay", TimeValue(NanoSeconds(11)));
        sw->AddRoute(Ipv4Address("10.0.0.1"),
                     swLeft,
                     Mac48Address::ConvertFrom(source->GetAddress()));
        sw->AddRoute(Ipv4Address("10.0.0.2"),
                     swRight,
                     Mac48Address::ConvertFrom(target->GetAddress()));
        auto requester = helper.InstallEndpoint(m_sourceNode,
                                                source,
                                                Ipv4Address("10.0.0.1"),
                                                Mac48Address::ConvertFrom(swLeft->GetAddress()));
        auto responder = helper.InstallEndpoint(m_targetNode,
                                                target,
                                                Ipv4Address("10.0.0.2"),
                                                Mac48Address::ConvertFrom(swRight->GetAddress()));
        requester->SetAttribute("SendWindow", UintegerValue(1));
        responder->SetAttribute("ExecutionDelay", TimeValue(NanoSeconds(50)));
        responder->SetExecutor(MakeCallback(&RoceWritePathTest::Execute, this));
        requester->SetCompletionCallback(MakeCallback(&RoceWritePathTest::Completed, this));
        requester->CreateQueuePair(3, Ipv4Address("10.0.0.2"), 0x040506, 0);
        responder->CreateQueuePair(3, Ipv4Address("10.0.0.1"), 0, 0x040506);
        source->TraceConnectWithoutContext("PhyTxBegin",
                                           MakeCallback(&RoceWritePathTest::SourceFrame, this));
        target->TraceConnectWithoutContext("PhyTxBegin",
                                           MakeCallback(&RoceWritePathTest::TargetFrame, this));
        responder->TraceConnectWithoutContext("ExecutionCompleted",
                                              MakeCallback(&RoceWritePathTest::Executed, this));
        requester->TraceConnectWithoutContext("TransportAcknowledged",
                                              MakeCallback(&RoceWritePathTest::Acknowledged, this));
        Simulator::ScheduleWithContext(
            m_sourceNode->GetId(),
            NanoSeconds(100),
            [this, requester]() {
                NS_TEST_ASSERT_MSG_EQ(
                    requester->Write(3,
                                     999,
                                     0x0102030405060708ULL,
                                     0x11223344,
                                     Create<Packet>(m_payload.data(), m_payload.size())),
                    true,
                    "submit through production QP service");
                NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 1000, 0, 0, Create<Packet>(5)),
                                      false,
                                      "one outstanding request in this stage");
            });
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_executions, 1, "one execution");
        NS_TEST_ASSERT_MSG_EQ(m_completions, 1, "one completion");
        NS_TEST_ASSERT_MSG_EQ(m_acks, 1, "one accepted ACK");
        NS_TEST_ASSERT_MSG_EQ(m_writeFrames, 1, "one Write packet");
        NS_TEST_ASSERT_MSG_EQ(m_ackFrames, 1, "one RC ACK packet");
        NS_TEST_ASSERT_MSG_EQ(m_executionStart, NanoSeconds(368),
                              "one fixed execution delay plus switch allocation");
        NS_TEST_ASSERT_MSG_EQ(m_completed,
                              NanoSeconds(546 + m_executorDelay),
                              "round trip wire time, executor time, and two switch allocations");
        Simulator::Destroy();
    }

    uint32_t m_executorDelay;
    Ptr<Node> m_sourceNode, m_targetNode;
    uint32_t m_executions{0}, m_completions{0}, m_acks{0}, m_writeFrames{0}, m_ackFrames{0};
    Time m_executionStart, m_executed, m_completed;
    const std::array<uint8_t, 5> m_payload{1, 2, 3, 4, 5};
};

class RocePortQueueTest : public TestCase
{
  public:
    RocePortQueueTest()
        : TestCase("accepted Ethernet frames serialize and full egress rejects only new submission")
    {
    }

  private:
    bool Received(Ptr<NetDevice>, Ptr<const Packet> packet, uint16_t, const Address&)
    {
        CheckReceived(packet);
        return true;
    }

    void CheckReceived(Ptr<const Packet> packet)
    {
        NS_TEST_ASSERT_MSG_EQ(packet->GetSize(), 68, "Ethernet header and FCS removed");
        NS_TEST_ASSERT_MSG_EQ(Simulator::Now(),
                              NanoSeconds(m_received == 0 ? 101 : 207),
                              "94ns serialization, 12ns IFG and 7ns link delay");
        ++m_received;
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto leftNode = CreateObject<Node>();
        auto rightNode = CreateObject<Node>();
        auto left = helper.AddPort(leftNode, Mac48Address("00:00:00:00:00:11"), DataRate("8Gbps"));
        auto right =
            helper.AddPort(rightNode, Mac48Address("00:00:00:00:00:12"), DataRate("8Gbps"));
        helper.Connect(left, right, NanoSeconds(7));
        right->SetReceiveCallback(MakeCallback(&RocePortQueueTest::Received, this));
        left->GetEgressQueue()->SetAttribute("MaxEgressBytes", UintegerValue(86));
        Simulator::ScheduleWithContext(leftNode->GetId(), Seconds(0), [this, left, right]() {
            NS_TEST_ASSERT_MSG_EQ(left->Send(Create<Packet>(68), right->GetAddress(), 0x0800),
                                  true,
                                  "first frame starts");
            NS_TEST_ASSERT_MSG_EQ(left->Send(Create<Packet>(68), right->GetAddress(), 0x0800),
                                  true,
                                  "second frame queued");
            NS_TEST_ASSERT_MSG_EQ(left->GetEgressQueue()->GetCurrentBytes(),
                                  86,
                                  "actual queued frame bytes");
            NS_TEST_ASSERT_MSG_EQ(left->Send(Create<Packet>(68), right->GetAddress(), 0x0800),
                                  false,
                                  "capacity failure reported to producer");
        });
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_received, 2, "previously accepted frames both arrive");
        NS_TEST_ASSERT_MSG_EQ(left->GetEgressQueue()->GetCurrentBytes(), 0, "queue drained");
        Simulator::Destroy();
    }

    uint32_t m_received{0};
};

class RoceExecutionFailureTest : public TestCase
{
  public:
    RoceExecutionFailureTest()
        : TestCase("executor failure sends one NAK and one EXECUTION_ERROR completion")
    {
    }

  private:
    void Execute(const RoceExecutionRequest& request, RoceTransportService::ExecutionDone done)
    {
        ++m_executions;
        NS_TEST_ASSERT_MSG_EQ(request.qpn, 3, "failure applies to the target QP");
        NS_TEST_ASSERT_MSG_EQ(request.bytes, 5, "failure request preserves payload length");
        RoceExecutionResult failure;
        failure.success = false;
        done(failure);
        Simulator::Schedule(NanoSeconds(1), [done]() {
            RoceExecutionResult duplicateFailure;
            duplicateFailure.success = false;
            done(duplicateFailure);
        });
    }

    void Completed(const RoceCompletion& completion)
    {
        ++m_completions;
        NS_TEST_ASSERT_MSG_EQ(completion.qpn, 3, "requester QP");
        NS_TEST_ASSERT_MSG_EQ((completion.workRequestId == 777 || completion.workRequestId == 778),
                              true,
                              "request identity reaches completion");
        NS_TEST_ASSERT_MSG_EQ((completion.status == RoceCompletionStatus::EXECUTION_ERROR),
                              true,
                              "executor failure maps to EXECUTION_ERROR");
        NS_TEST_ASSERT_MSG_EQ(completion.bytes, 5, "failed completion preserves payload length");
    }

    void NakFrame(Ptr<const Packet> frame)
    {
        ++m_naks;
        NS_TEST_ASSERT_MSG_EQ(frame->GetSize(), 66, "RC NAK frame size");
        Ptr<Packet> copy = frame->Copy();
        EthernetHeader ethernet(false);
        copy->RemoveHeader(ethernet);
        Ipv4Header ipv4;
        copy->RemoveHeader(ipv4);
        UdpHeader udp;
        copy->RemoveHeader(udp);
        NS_TEST_ASSERT_MSG_EQ(udp.GetDestinationPort(), 4791, "RoCEv2 UDP destination");
        RoceBthHeader bth;
        copy->RemoveHeader(bth);
        NS_TEST_ASSERT_MSG_EQ(bth.GetOpcode(), 0x11, "failure response is an RC ACK/NAK");
        RoceAethHeader aeth;
        copy->RemoveHeader(aeth);
        NS_TEST_ASSERT_MSG_EQ(aeth.GetSyndrome(), 0x63, "remote operation error NAK");
    }

    void Acknowledged(uint32_t, uint32_t)
    {
        ++m_successAcks;
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto sourceNode = CreateObject<Node>();
        auto targetNode = CreateObject<Node>();
        auto source =
            helper.AddPort(sourceNode, Mac48Address("00:00:00:00:03:01"), DataRate("8Gbps"));
        auto target =
            helper.AddPort(targetNode, Mac48Address("00:00:00:00:03:02"), DataRate("8Gbps"));
        helper.Connect(source, target, NanoSeconds(7));
        auto requester = helper.InstallEndpoint(sourceNode,
                                                source,
                                                Ipv4Address("10.0.0.1"),
                                                Mac48Address::ConvertFrom(target->GetAddress()));
        auto responder = helper.InstallEndpoint(targetNode,
                                                target,
                                                Ipv4Address("10.0.0.2"),
                                                Mac48Address::ConvertFrom(source->GetAddress()));
        requester->CreateQueuePair(3, Ipv4Address("10.0.0.2"), 0, 0);
        responder->CreateQueuePair(3, Ipv4Address("10.0.0.1"), 0, 0);
        responder->SetExecutor(MakeCallback(&RoceExecutionFailureTest::Execute, this));
        requester->SetCompletionCallback(MakeCallback(&RoceExecutionFailureTest::Completed, this));
        source->TraceConnectWithoutContext("PhyRxEnd",
                                           MakeCallback(&RoceExecutionFailureTest::NakFrame, this));
        requester->TraceConnectWithoutContext(
            "TransportAcknowledged",
            MakeCallback(&RoceExecutionFailureTest::Acknowledged, this));
        Simulator::ScheduleWithContext(sourceNode->GetId(), Seconds(0), [this, requester]() {
            NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 777, 0x1000, 0x1234, Create<Packet>(5)),
                                  true,
                                  "submit Write for failing executor");
            NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 778, 0x2000, 0x1235, Create<Packet>(5)),
                                  true,
                                  "submit a second Write before the QP fails");
        });
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_executions, 1, "executor called once");
        NS_TEST_ASSERT_MSG_EQ(m_naks, 1, "one NAK reaches requester");
        NS_TEST_ASSERT_MSG_EQ(m_completions, 2, "both affected Writes complete exactly once");
        NS_TEST_ASSERT_MSG_EQ(m_successAcks, 0, "failure does not emit successful ACK trace");
        NS_TEST_ASSERT_MSG_EQ(requester->Write(3, 779, 0x3000, 0x1236, Create<Packet>(5)),
                              false,
                              "a QP in error state rejects later Writes");
        Simulator::Destroy();
    }

    uint32_t m_executions{0};
    uint32_t m_naks{0};
    uint32_t m_completions{0};
    uint32_t m_successAcks{0};
};

class LifetimeRoceNetDevice : public RoceNetDevice
{
  public:
    ~LifetimeRoceNetDevice() override
    {
        *destroyed = true;
    }

    bool* destroyed{nullptr};
};

class RoceInFlightDisposeTest : public TestCase
{
  public:
    RoceInFlightDisposeTest()
        : TestCase(
              "in-flight frame is ignored after node disposal and receiver is released at teardown")
    {
    }

  private:
    bool Received(Ptr<NetDevice>, Ptr<const Packet>, uint16_t, const Address&)
    {
        ++m_received;
        return true;
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto leftNode = CreateObject<Node>();
        auto rightNode = CreateObject<Node>();
        auto left = helper.AddPort(leftNode, Mac48Address("00:00:00:00:02:01"), DataRate("8Gbps"));
        auto right = CreateObject<LifetimeRoceNetDevice>();
        right->destroyed = &m_destroyed;
        right->SetAddress(Mac48Address("00:00:00:00:02:02"));
        rightNode->AddDevice(right);
        auto link = helper.Connect(left, right, NanoSeconds(7));
        right->SetReceiveCallback(MakeCallback(&RoceInFlightDisposeTest::Received, this));
        NS_TEST_ASSERT_MSG_EQ(left->Send(Create<Packet>(68), right->GetAddress(), 0x0800),
                              true,
                              "frame submitted before disposal");
        Simulator::Schedule(NanoSeconds(1), [&]() {
            leftNode->Dispose();
            rightNode->Dispose();
            left = nullptr;
            right = nullptr;
            link = nullptr;
        });
        Simulator::Schedule(NanoSeconds(2), [this]() {
            NS_TEST_ASSERT_MSG_EQ(m_destroyed, false, "carrier still owns disposed receiver");
        });
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_received, 0, "disposed receiver does not deliver to protocol");
        // ChannelList retains the carrier (and its endpoints) until simulation teardown.
        NS_TEST_ASSERT_MSG_EQ(m_destroyed, false, "registered carrier retains receiver");
        Simulator::Destroy();
        NS_TEST_ASSERT_MSG_EQ(m_destroyed, true, "receiver released at simulation teardown");
    }

    bool m_destroyed{false};
    uint32_t m_received{0};
};

class RoceDispatchTest : public TestCase
{
  public:
    RoceDispatchTest()
        : TestCase(
              "wire QPN, PSN and peer context select target; asynchronous completion runs once")
    {
    }

  private:
    void Execute(const RoceExecutionRequest& request, RoceTransportService::ExecutionDone done)
    {
        ++m_executions;
        NS_TEST_ASSERT_MSG_EQ(request.qpn, 4, "second QP chosen by BTH");
        // A faulty extension may invoke done twice; RC must produce one ACK/completion.
        done(RoceExecutionResult{});
        Simulator::Schedule(NanoSeconds(1), [done]() { done(RoceExecutionResult{}); });
    }

    void Completed(const RoceCompletion& completion)
    {
        ++m_completions;
        NS_TEST_ASSERT_MSG_EQ(completion.qpn, 4, "second requester QP");
        NS_TEST_ASSERT_MSG_EQ(completion.workRequestId,
                              222,
                              "local association independent of wire");
    }

    void Dropped(Ptr<const Packet>)
    {
        ++m_drops;
    }

    Ptr<Packet> InvalidWrite(uint32_t qpn, uint32_t psn, Ipv4Address source)
    {
        auto packet = Create<Packet>();
        RoceRethHeader reth;
        packet->AddHeader(reth);
        RoceBthHeader bth;
        bth.SetOpcode(0x0a);
        bth.SetDestinationQp(qpn);
        bth.SetPsn(psn);
        packet->AddHeader(bth);
        packet->AddAtEnd(Create<Packet>(4));
        UdpHeader udp;
        udp.SetSourcePort(50000);
        udp.SetDestinationPort(4791);
        packet->AddHeader(udp);
        Ipv4Header ipv4;
        ipv4.SetSource(source);
        ipv4.SetDestination(Ipv4Address("10.0.0.2"));
        ipv4.SetProtocol(17);
        ipv4.SetTtl(64);
        ipv4.SetDontFragment();
        ipv4.SetPayloadSize(packet->GetSize());
        ipv4.EnableChecksum();
        packet->AddHeader(ipv4);
        return packet;
    }

    void DoRun() override
    {
        RoceNetworkHelper helper;
        auto leftNode = CreateObject<Node>();
        auto rightNode = CreateObject<Node>();
        auto left = helper.AddPort(leftNode, Mac48Address("00:00:00:00:01:01"), DataRate("8Gbps"));
        auto right =
            helper.AddPort(rightNode, Mac48Address("00:00:00:00:01:02"), DataRate("8Gbps"));
        helper.Connect(left, right, NanoSeconds(7));
        auto requester = helper.InstallEndpoint(leftNode,
                                                left,
                                                Ipv4Address("10.0.0.1"),
                                                Mac48Address::ConvertFrom(right->GetAddress()));
        auto responder = helper.InstallEndpoint(rightNode,
                                                right,
                                                Ipv4Address("10.0.0.2"),
                                                Mac48Address::ConvertFrom(left->GetAddress()));
        requester->CreateQueuePair(3, Ipv4Address("10.0.0.2"));
        requester->CreateQueuePair(4, Ipv4Address("10.0.0.2"), 0xffffff);
        responder->CreateQueuePair(3, Ipv4Address("10.0.0.1"));
        responder->CreateQueuePair(4, Ipv4Address("10.0.0.1"), 0, 0xffffff);
        responder->SetExecutor(MakeCallback(&RoceDispatchTest::Execute, this));
        requester->SetCompletionCallback(MakeCallback(&RoceDispatchTest::Completed, this));
        responder->TraceConnectWithoutContext("RxDrop",
                                              MakeCallback(&RoceDispatchTest::Dropped, this));
        Simulator::ScheduleWithContext(leftNode->GetId(),
                                       Seconds(0),
                                       [this, left, right, requester]() {
                                           left->Send(InvalidWrite(99, 0, Ipv4Address("10.0.0.1")),
                                                      right->GetAddress(),
                                                      0x0800);
                                           left->Send(InvalidWrite(3, 42, Ipv4Address("10.0.0.1")),
                                                      right->GetAddress(),
                                                      0x0800);
                                           left->Send(InvalidWrite(3, 0, Ipv4Address("10.9.9.9")),
                                                      right->GetAddress(),
                                                      0x0800);
                                           NS_TEST_ASSERT_MSG_EQ(
                                               requester->Write(4, 222, 0, 0, Create<Packet>(4)),
                                               true,
                                               "valid second QP");
                                       });
        Simulator::Run();
        NS_TEST_ASSERT_MSG_EQ(m_drops, 3, "unmatched QPN, PSN and peer IP rejected");
        NS_TEST_ASSERT_MSG_EQ(m_executions, 1, "only matched packet executed");
        NS_TEST_ASSERT_MSG_EQ(m_completions,
                              1,
                              "duplicate executor callback cannot duplicate ACK completion");
        Simulator::Destroy();
    }

    uint32_t m_executions{0}, m_completions{0}, m_drops{0};
};

class RoceTestSuite : public TestSuite
{
  public:
    RoceTestSuite()
        : TestSuite("roce-single-write", Type::UNIT)
    {
        AddTestCase(new RoceWireHeaderTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceSharedFabricBackpressureTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceWritePathTest(0), TestCase::Duration::QUICK);
        AddTestCase(new RoceWritePathTest(30), TestCase::Duration::QUICK);
        AddTestCase(new RocePortQueueTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceExecutionFailureTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceInFlightDisposeTest, TestCase::Duration::QUICK);
        AddTestCase(new RoceDispatchTest, TestCase::Duration::QUICK);
    }
} g_roceTestSuite;
} // namespace
