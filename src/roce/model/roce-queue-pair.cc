// SPDX-License-Identifier: GPL-2.0-only
#include "roce-queue-pair.h"

#include "ns3/integer.h"
#include "ns3/log.h"
#include "ns3/uinteger.h"

namespace ns3
{
NS_OBJECT_ENSURE_REGISTERED(RoceQueuePair);

TypeId
RoceQueuePair::GetTypeId()
{
    static TypeId tid = TypeId("ns3::RoceQueuePair")
                            .SetParent<Object>()
                            .SetGroupName("Roce")
                            .AddConstructor<RoceQueuePair>()
                            .AddAttribute("PKey",
                                          "RC partition key, including full-membership bit.",
                                          UintegerValue(0xffff),
                                          MakeUintegerAccessor(&RoceQueuePair::m_pkey),
                                          MakeUintegerChecker<uint16_t>(1, 0xffff))
                            .AddAttribute("Dscp",
                                          "DSCP for local data and protocol requests.",
                                          UintegerValue(0),
                                          MakeUintegerAccessor(&RoceQueuePair::m_dscp),
                                          MakeUintegerChecker<uint8_t>(0, 63))
                            .AddAttribute("AckDscp",
                                          "ACK/NAK DSCP; -1 follows the received data.",
                                          IntegerValue(-1),
                                          MakeIntegerAccessor(&RoceQueuePair::m_ackDscp),
                                          MakeIntegerChecker<int32_t>(-1, 63))
                            .AddAttribute("CnpDscp",
                                          "CNP DSCP; -1 follows the marked packet.",
                                          IntegerValue(-1),
                                          MakeIntegerAccessor(&RoceQueuePair::m_cnpDscp),
                                          MakeIntegerChecker<int32_t>(-1, 63));
    return tid;
}

void
RoceQueuePair::DoDispose()
{
    // All transport continuations use this terminal flag after synchronous traces.
    m_error = true;
    m_pacingEvent.Cancel();
    m_rateIncreaseEvent.Cancel();
    m_alphaEvent.Cancel();
    m_cnpEvent.Cancel();
    m_cnpPending = false;
    m_executionEvent.Cancel();
    for (auto& response : m_responseReplayRecords)
    {
        response.replayExpiryEvent.Cancel();
    }
    for (auto& request : m_requests)
    {
        request.retryEvent.Cancel();
    }
    m_resultReplay.clear();
    m_protocolNak.reset();
    m_duplicateAckPending = false;
    m_requests.clear();
    m_incoming = {};
    m_incomingQueue.clear();
    m_execution = {};
    m_executionPending = false;
    m_responseReplayRecords.clear();
    Object::DoDispose();
}
} // namespace ns3
