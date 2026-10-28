// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/ub-switch-allocator.h"

#include "protocol/ub-routing-process.h"
#include "protocol/ub-transport.h"
#include "ub-queue-manager.h"

#include "ns3/ub-controller.h"
#include "ns3/hash.h"
#include "ns3/ub-port.h"
#include "ns3/ub-switch.h"
#include "ns3/ub-switch-output.h"
#include "ns3/ub-tag.h"

#include <algorithm>
#include <limits>
#include <sstream>

namespace ns3 {

namespace {

uint32_t
ComputeInitialIngressPhase(uint32_t nodeId, uint32_t outPortId, size_t qSize)
{
    if (qSize == 0) {
        return 0;
    }
    return static_cast<uint32_t>((nodeId + outPortId) % qSize);
}

uint32_t
ComputeSeededIngressPhase(uint32_t seed,
                          uint32_t nodeId,
                          uint32_t outPortId,
                          uint32_t priority,
                          size_t qSize)
{
    std::ostringstream key;
    key << "ALLOCATOR_RR_PHASE:" << seed << ':' << nodeId << ':' << outPortId << ':'
        << priority << ':' << qSize;
    return qSize == 0 ? 0 : static_cast<uint32_t>(Hash64(key.str()) % qSize);
}

} // namespace

NS_OBJECT_ENSURE_REGISTERED(UbSwitchAllocator);
NS_OBJECT_ENSURE_REGISTERED(UbDwrrAllocator);
NS_LOG_COMPONENT_DEFINE("UbSwitchAllocator");

namespace {

UbFlowControlEventContext
MakeAllocatorFlowControlEventContext(Ptr<Packet> packet,
                                     Ptr<UbIngressQueue> ingressQueue,
                                     uint32_t inPortId,
                                     uint32_t outPortId,
                                     uint32_t priority)
{
    // Capture the switch-local marker before the successful service transaction. Consume it
    // only after the switch has used it for queue accounting; neither step changes wire bytes.
    UbRecoveredCreditTag recoveredCreditTag;
    const bool upstreamCreditAlreadyReturned = packet->PeekPacketTag(recoveredCreditTag);
    return {
        .packet = packet,
        .ingressQueue = ingressQueue,
        .inPortId = inPortId,
        .outPortId = outPortId,
        .priority = priority,
        .upstreamCreditAlreadyReturned = upstreamCreditAlreadyReturned,
    };
}

} // namespace

TypeId UbSwitchAllocator::GetTypeId(void)
{
    static TypeId tid = TypeId("ns3::UbSwitchAllocator")
        .SetParent<Object>()
        .AddConstructor<UbSwitchAllocator>()
        .AddAttribute("AllocationTime",
                      "Latency of the switch allocation pipeline per scheduling round.",
                      TimeValue(NanoSeconds(5)),
                      MakeTimeAccessor(&UbSwitchAllocator::m_allocationTime),
                      MakeTimeChecker())
        .AddAttribute("EnableDirectAllocationCompletion",
                      "Synchronously start an idle egress port after allocation completes.",
                      BooleanValue(true),
                      MakeBooleanAccessor(&UbSwitchAllocator::m_enableDirectAllocationCompletion),
                      MakeBooleanChecker());
    return tid;
}
UbSwitchAllocator::UbSwitchAllocator()
{
}

UbSwitchAllocator::~UbSwitchAllocator()
{
}

void UbSwitchAllocator::DoDispose()
{
    if (m_disposed) {
        return;
    }
    m_disposed = true;
    m_forcedEventResidue = GetPendingEventCountForTest();
    for (auto& state : m_outputEventState)
    {
        if (state.activeIngressQueue != nullptr) {
            ++m_forcedEventResidue;
        }
        state.CancelPendingEvents();
        state.activeIngressQueue = nullptr;
        state.grantActive = false;
        state.grantRunAgain = false;
    }
    if (m_deadlockPending) {
        m_deadlockEvent.Cancel();
    }
    m_deadlockPending = false;
    if (m_runningAllocationCallbacks == 0)
    {
        FinalizeDisposeStorage();
    }
    else
    {
        m_deferredDisposeCleanup = true;
    }
    Object::DoDispose();
}

void UbSwitchAllocator::FinalizeDisposeStorage()
{
    for (auto& byPriority : m_ingressSources)
    {
        for (auto& queues : byPriority)
        {
            for (const auto& queue : queues)
            {
                UnbindIngressSummary(queue);
            }
        }
    }
    m_outputEventState.clear();
    m_ingressSources.clear();
    m_nonEmptyIngressCount.clear();
    m_deferredDisposeCleanup = false;
}

void
UbSwitchAllocator::OutputEventState::CancelPendingEvents()
{
    if (allocationPending)
    {
        allocation.Cancel();
    }
    allocationPending = false;
    schedulingWorkCount = 0;
    for (auto& [token, event] : notifications)
    {
        (void)token;
        event.Cancel();
    }
    notifications.clear();
}

void
UbSwitchAllocator::InitializeOutputEventState(uint32_t portsNum)
{
    m_outputEventState.resize(portsNum);
    for (auto& state : m_outputEventState)
    {
        state.grantActive = false;
        state.grantRunAgain = false;
    }
}

void UbSwitchAllocator::ScheduleAllocation(Ptr<UbPort> outPort)
{
    if (m_disposed) {
        return;
    }
    const uint32_t outPortId = outPort->GetIfIndex();
    if (!GetEgressStatus(outPortId)) {
        return;
    }
    NS_ASSERT_MSG(outPortId < m_outputEventState.size(),
                  "Allocation requires initialized output-port ownership state");
    auto& state = m_outputEventState[outPortId];
    NS_ASSERT_MSG(!state.allocationPending,
                  "Only one allocation callback may be pending for an output port");
    state.allocationPending = true;
    ++state.schedulingWorkCount;
    state.allocation = Simulator::Schedule(m_allocationTime,
                                           &UbSwitchAllocator::RunAllocation,
                                           this,
                                           outPort);
}

void UbSwitchAllocator::SchedulePortNotification(Ptr<UbPort> outPort)
{
    if (m_disposed) {
        return;
    }
    const uint32_t outPortId = outPort->GetIfIndex();
    NS_ASSERT_MSG(outPortId < m_outputEventState.size(),
                  "Port notification requires initialized output-port ownership state");
    auto& state = m_outputEventState[outPortId];
    NS_ABORT_MSG_IF(m_nextEventToken == std::numeric_limits<uint64_t>::max(),
                    "Allocator event token exhausted");
    const uint64_t token = ++m_nextEventToken;
    EventId event = Simulator::ScheduleNow(&UbSwitchAllocator::RunPortNotification,
                                           this,
                                           outPortId,
                                           token,
                                           outPort);
    const bool inserted = state.notifications.emplace(token, event).second;
    NS_ABORT_MSG_IF(!inserted, "Allocator notification event token collision");
}

void UbSwitchAllocator::ScheduleDeadlockCheck()
{
    if (m_disposed) {
        return;
    }
    NS_ASSERT_MSG(!m_deadlockPending, "Only one deadlock callback may be pending");
    m_deadlockPending = true;
    m_deadlockEvent = Simulator::Schedule(MilliSeconds(10),
                                          &UbSwitchAllocator::RunDeadlockCheck,
                                          this);
}

void UbSwitchAllocator::RunAllocation(Ptr<UbPort> outPort)
{
    // A synchronous commit callback may release the switch's last allocator reference.
    Ptr<UbSwitchAllocator> keepAlive = this;
    const uint32_t outPortId = outPort->GetIfIndex();
    NS_ASSERT_MSG(outPortId < m_outputEventState.size(),
                  "Allocation callback requires retained output-port ownership state");
    auto& state = m_outputEventState[outPortId];
    NS_ASSERT(state.allocationPending && state.schedulingWorkCount > 0);
    state.allocationPending = false;
    --state.schedulingWorkCount;
    ++m_runningAllocationCallbacks;
    AllocateNextPacket(outPort);
    NS_ASSERT(m_runningAllocationCallbacks > 0);
    --m_runningAllocationCallbacks;
    if (m_deferredDisposeCleanup && m_runningAllocationCallbacks == 0) {
        FinalizeDisposeStorage();
    }
}

void UbSwitchAllocator::RegisterOutput(Ptr<UbSwitchOutput> output)
{
    NS_ABORT_MSG_IF(output == nullptr, "Cannot register a null switch output");
    const uint32_t id = output->GetOutputId();
    NS_ABORT_MSG_IF(id >= m_outputEventState.size(), "Switch output exceeds initialized state");
    auto& state = m_outputEventState[id];
    NS_ABORT_MSG_IF(state.output != nullptr && state.output != output,
                    "Switch output IDs must be unique within an allocator");
    state.output = output;
}

void UbSwitchAllocator::TriggerOutputAllocator(Ptr<UbSwitchOutput> output)
{
    if (m_disposed || output == nullptr) return;
    RegisterOutput(output);
    const uint32_t outputId = output->GetOutputId();
    auto& state = m_outputEventState.at(outputId);
    if (!GetEgressStatus(outputId)) return;
    if (state.callbackRunning)
    {
        state.callbackRunAgain = true;
        return;
    }
    if (state.allocationPending) return;
    state.callbackRunning = true;
    ++m_runningAllocationCallbacks;
    if (GetActiveIngressQueue(outputId) == nullptr)
    {
        auto selected = PickNextIngressQueue(output);
        // Source eligibility is a re-entrant callback.  It may suspend this output while
        // selecting a source, so do not retain the grant or schedule it after that callback.
        if (!m_disposed && GetEgressStatus(outputId))
        {
            SetActiveIngressQueue(selected);
        }
    }
    state.callbackRunning = false;
    --m_runningAllocationCallbacks;
    if (m_disposed)
    {
        if (m_runningAllocationCallbacks == 0) FinalizeDisposeStorage();
        return;
    }
    if (!GetEgressStatus(outputId))
    {
        return;
    }
    state.allocationPending = true;
    m_outputEventState[outputId].grantActive = true;
    m_outputEventState[outputId].grantRunAgain = false;
    state.allocation = Simulator::Schedule(m_allocationTime,
                                           &UbSwitchAllocator::RunOutputAllocation,
                                           this, outputId);
}

void UbSwitchAllocator::ScheduleTriggerOutputAllocator(Ptr<UbSwitchOutput> output)
{
    TriggerOutputAllocator(output);
}

void UbSwitchAllocator::ScheduleOutputNotification(Ptr<UbSwitchOutput> output)
{
    if (m_disposed || output == nullptr) return;
    RegisterOutput(output);
    if (!GetEgressStatus(output->GetOutputId())) return;
    NS_ABORT_MSG_IF(m_nextEventToken == std::numeric_limits<uint64_t>::max(),
                    "Allocator event token exhausted");
    const uint64_t token = ++m_nextEventToken;
    auto event = Simulator::ScheduleNow(&UbSwitchAllocator::RunOutputNotification,
                                        this, output->GetOutputId(), token);
    m_outputEventState.at(output->GetOutputId()).notifications.emplace(token, event);
}

void UbSwitchAllocator::NotifyOutputAllocationFinish(Ptr<UbSwitchOutput> output)
{
    if (m_disposed || !GetEgressStatus(output->GetOutputId())) return;
    const bool queued = output->HasQueuedPackets();
    if (m_disposed || !GetEgressStatus(output->GetOutputId())) return;
    if (m_enableDirectAllocationCompletion)
    {
        if (queued) output->NotifyAllocationFinish();
    }
    else ScheduleOutputNotification(output);
}

void UbSwitchAllocator::RunOutputNotification(uint32_t outputId, uint64_t token)
{
    NS_ASSERT_MSG(outputId < m_outputEventState.size() && m_outputEventState[outputId].output,
                  "Output notification requires registered output");
    auto& state = m_outputEventState[outputId];
    const size_t erased = state.notifications.erase(token);
    NS_ASSERT(erased == 1);
    if (!GetEgressStatus(outputId)) return;
    Ptr<UbSwitchOutput> output = state.output;
    output->NotifyAllocationFinish();
}

void UbSwitchAllocator::RunOutputAllocation(uint32_t outputId)
{
    NS_ASSERT_MSG(outputId < m_outputEventState.size() && m_outputEventState[outputId].output &&
                      m_outputEventState[outputId].allocationPending,
                  "Generic output callback requires registered pending output state");
    auto& state = m_outputEventState[outputId];
    state.allocationPending = false;
    state.callbackRunning = true;
    m_outputEventState[outputId].grantActive = false;
    ++m_runningAllocationCallbacks;
    if (!GetEgressStatus(outputId))
    {
        state.callbackRunning = false;
        --m_runningAllocationCallbacks;
        return;
    }
    AllocateNextOutput(state.output);
    state.callbackRunning = false;
    NS_ASSERT(m_runningAllocationCallbacks > 0);
    --m_runningAllocationCallbacks;
    if (m_deferredDisposeCleanup && m_runningAllocationCallbacks == 0) FinalizeDisposeStorage();
    else if (!m_disposed &&
             (state.callbackRunAgain || m_outputEventState[outputId].grantRunAgain) &&
             HasNonEmptyIngress(outputId))
    {
        state.callbackRunAgain = false;
        m_outputEventState[outputId].grantRunAgain = false;
        TriggerOutputAllocator(state.output);
    }
}

void UbSwitchAllocator::RunPortNotification(uint32_t outPortId,
                                            uint64_t token,
                                            Ptr<UbPort> outPort)
{
    NS_ASSERT_MSG(outPortId < m_outputEventState.size(),
                  "Port notification callback requires retained output-port ownership state");
    auto& state = m_outputEventState[outPortId];
    const size_t erased = state.notifications.erase(token);
    NS_ASSERT(erased == 1);
    NotifyAllocationFinish(outPort);
}

void UbSwitchAllocator::RunDeadlockCheck()
{
    NS_ASSERT(m_deadlockPending);
    m_deadlockPending = false;
    CheckDeadlock();
}

uint32_t
UbSwitchAllocator::GetPendingEventCountForTest() const
{
    uint32_t count = m_deadlockPending ? 1u : 0u;
    for (const auto& state : m_outputEventState)
    {
        count += state.allocationPending ? 1u : 0u;
        count += static_cast<uint32_t>(state.notifications.size());
    }
    return count;
}

bool
UbSwitchAllocator::HasPendingOrActiveWork(Ptr<UbIngressQueue> ingressQueue) const
{
    if (ingressQueue == nullptr) {
        return false;
    }
    const uint32_t outPortId = ingressQueue->GetOutPortId();
    if (outPortId >= m_outputEventState.size())
    {
        return false;
    }
    const auto& state = m_outputEventState[outPortId];
    return state.activeIngressQueue == ingressQueue || state.schedulingWorkCount != 0;
}

void
UbSwitchAllocator::SetActiveIngressQueue(Ptr<UbIngressQueue> ingressQueue)
{
    if (ingressQueue != nullptr) {
        const uint32_t outPortId = ingressQueue->GetOutPortId();
        NS_ASSERT_MSG(outPortId < m_outputEventState.size(),
                      "Active ingress queue requires initialized output-port ownership state");
        m_outputEventState[outPortId].activeIngressQueue = ingressQueue;
    }
}

Ptr<UbIngressQueue>
UbSwitchAllocator::GetActiveIngressQueue(uint32_t outPortId) const
{
    NS_ASSERT_MSG(outPortId < m_outputEventState.size(),
                  "Active ingress lookup requires initialized output-port ownership state");
    return m_outputEventState[outPortId].activeIngressQueue;
}

void
UbSwitchAllocator::ClearActiveIngressQueue(uint32_t outPortId)
{
    NS_ASSERT_MSG(outPortId < m_outputEventState.size(),
                  "Active ingress clear requires initialized output-port ownership state");
    m_outputEventState[outPortId].activeIngressQueue = nullptr;
}

void
UbSwitchAllocator::NotifyAllocationFinish(Ptr<UbPort> outPort)
{
    outPort->NotifyAllocationFinish();
}

void UbSwitchAllocator::TriggerAllocator(Ptr<UbPort> outPort)
{
    std::string typeName = GetInstanceTypeId().GetName();
    NS_LOG_DEBUG("[" << typeName << " TriggerAllocator] portId: " << outPort->GetIfIndex());

    auto outPortId = outPort->GetIfIndex();

    if (m_disposed || outPortId >= m_outputEventState.size())
    {
        NS_LOG_WARN("Port ID out of range in Allocator");
        return;
    }

    if (!GetEgressStatus(outPortId)) {
        // Detected failed output: no grant may commit to it.
        NS_LOG_DEBUG("[" << typeName << " TriggerAllocator] output suspended: " << outPortId);
        return;
    }

    if (m_outputEventState[outPortId].grantActive)
    {
        m_outputEventState[outPortId].grantRunAgain = true;
        NS_LOG_DEBUG("[" << typeName << " TriggerAllocator] Allocator is running, will run again.");
        return;
    }
    m_outputEventState[outPortId].grantActive = true;
    m_outputEventState[outPortId].grantRunAgain = false;
    // Eligibility may invoke protocol callbacks which close this allocator.
    ++m_runningAllocationCallbacks;
    auto selected = PickNextIngressQueue(outPort);
    if (!m_disposed)
    {
        SetActiveIngressQueue(selected);
    }
    --m_runningAllocationCallbacks;
    if (m_disposed) {
        if (m_runningAllocationCallbacks == 0)
        {
            FinalizeDisposeStorage();
        }
        return;
    }
    ScheduleAllocation(outPort);
}

void
UbSwitchAllocator::ScheduleTriggerAllocator(Ptr<UbPort> outPort)
{
    TriggerAllocator(outPort);
}

void UbSwitchAllocator::AllocateNextPacket(Ptr<UbPort> outPort)
{
}

void UbSwitchAllocator::AllocateNextOutput(Ptr<UbSwitchOutput> output)
{
}

Ptr<UbIngressQueue>
UbSwitchAllocator::PickNextIngressQueue(Ptr<UbPort> outPort)
{
    return nullptr;
}

Ptr<UbIngressQueue>
UbSwitchAllocator::PickNextIngressQueue(Ptr<UbSwitchOutput>)
{
    return nullptr;
}

void UbSwitchAllocator::Init()
{
    ScheduleDeadlockCheck();
}

void
UbSwitchAllocator::InitForFabric(uint32_t outputCount, uint32_t trafficClassCount)
{
    NS_ABORT_MSG_IF(outputCount == 0 || trafficClassCount == 0,
                    "A switch fabric requires outputs and traffic classes");
    InitializeOutputEventState(outputCount);
    m_nonEmptyIngressCount.assign(outputCount, 0);
    m_voqIngressSlotCount = outputCount;
    RegisterEgressStauts(outputCount);
    m_ingressSources.assign(outputCount,
                            std::vector<std::vector<Ptr<UbIngressQueue>>>(trafficClassCount));
}

void UbSwitchAllocator::RegisterUbIngressQueue(Ptr<UbIngressQueue> ingressQueue, uint32_t outPort, uint32_t priority)
{
    NS_ABORT_MSG_IF(ingressQueue == nullptr, "Cannot register a null ingress queue");
    NS_ABORT_MSG_IF(outPort >= m_ingressSources.size() ||
                        priority >= m_ingressSources[outPort].size(),
                    "Invalid ingress registration coordinates");
    NS_ABORT_MSG_IF(ingressQueue->GetOutPortId() != outPort ||
                        ingressQueue->GetIngressPriority() != priority,
                    "Ingress registration coordinates must match the queue");
    auto& queues = m_ingressSources[outPort][priority];
    if (std::find(queues.begin(), queues.end(), ingressQueue) != queues.end())
    {
        return;
    }
    NS_ABORT_MSG_IF(ingressQueue->m_allocatorOwner != nullptr,
                    "Ingress queue is already registered with an allocator");
    if (ingressQueue->GetIngressQueueType() != IngressQueueType::VOQ) {
        queues.push_back(ingressQueue);
        BindIngressSummary(ingressQueue);
        return;
    }

    const uint32_t inPort = ingressQueue->GetInPortId();
    auto insertAt = queues.begin();
    for (; insertAt != queues.end(); ++insertAt) {
        Ptr<UbIngressQueue> existing = *insertAt;
        if (existing->GetIngressQueueType() != IngressQueueType::VOQ ||
            existing->GetInPortId() > inPort) {
            break;
        }
    }
    queues.insert(insertAt, ingressQueue);
    BindIngressSummary(ingressQueue);
}

void
UbSwitchAllocator::BindIngressSummary(Ptr<UbIngressQueue> ingressQueue)
{
    ingressQueue->BindAllocatorSummary(this);
}

void
UbSwitchAllocator::UnbindIngressSummary(Ptr<UbIngressQueue> ingressQueue)
{
    if (ingressQueue != nullptr)
    {
        ingressQueue->UnbindAllocatorSummary(this);
    }
}

void
UbSwitchAllocator::UpdateIngressSummary(UbIngressQueue* ingressQueue, bool nonEmpty)
{
    NS_ASSERT_MSG(ingressQueue != nullptr, "Cannot update summary for a null ingress queue");
    NS_ABORT_MSG_IF(ingressQueue->m_allocatorOwner != this,
                    "Ingress summary updates must come from a bound queue");
    const uint32_t outPortId = ingressQueue->GetOutPortId();
    NS_ABORT_MSG_IF(outPortId >= m_nonEmptyIngressCount.size(),
                    "Ingress summary requires initialized output-port state");
    if (nonEmpty)
    {
        ++m_nonEmptyIngressCount[outPortId];
        return;
    }
    NS_ABORT_MSG_IF(m_nonEmptyIngressCount[outPortId] == 0,
                    "Ingress summary count cannot underflow");
    --m_nonEmptyIngressCount[outPortId];
}

bool
UbSwitchAllocator::HasNonEmptyIngress(uint32_t outPortId) const
{
    return outPortId < m_nonEmptyIngressCount.size() && m_nonEmptyIngressCount[outPortId] != 0;
}

uint32_t
UbSwitchAllocator::GetIngressQueueSlotCount(uint32_t outPort, uint32_t priority) const
{
    const auto& queues = m_ingressSources[outPort][priority];
    uint32_t nonVoqCount = 0;
    for (const auto& queue : queues) {
        if (queue->GetIngressQueueType() != IngressQueueType::VOQ) {
            ++nonVoqCount;
        }
    }
    return m_voqIngressSlotCount + nonVoqCount;
}

template <typename EligibilityQuery>
std::optional<UbSwitchAllocator::IngressCandidate>
UbSwitchAllocator::FindNextEligibleIngressQueueCore(uint32_t outPort,
                                                    uint32_t priority,
                                                    uint32_t startIngressQueueSlot,
                                                    EligibilityQuery query) const
{
    const auto& queues = m_ingressSources[outPort][priority];
    const uint32_t ingressQueueSlotCount = GetIngressQueueSlotCount(outPort, priority);
    if (ingressQueueSlotCount == 0 || queues.empty()) {
        return std::nullopt;
    }

    std::optional<IngressCandidate> bestAtOrAfterStart;
    std::optional<IngressCandidate> bestWrapped;
    uint32_t nonVoqQueueOrdinal = 0;
    for (const auto& queue : queues)
    {
        const uint32_t slot = queue->GetIngressQueueType() == IngressQueueType::VOQ
                                  ? queue->GetInPortId()
                                  : m_voqIngressSlotCount + nonVoqQueueOrdinal++;
        if (slot >= ingressQueueSlotCount || queue->IsEmpty() || queue->IsLimited())
        {
            continue;
        }
        const auto eligibility = query(queue);
        if (eligibility == IngressEligibility::Cancelled)
        {
            return std::nullopt;
        }
        if (eligibility == IngressEligibility::Limited)
        {
            continue;
        }
        IngressCandidate candidate{queue, slot};
        auto& best = slot >= startIngressQueueSlot ? bestAtOrAfterStart : bestWrapped;
        if (!best || slot < best->ingressQueueSlot)
        {
            best = candidate;
        }
    }
    return bestAtOrAfterStart ? bestAtOrAfterStart : bestWrapped;
}

std::optional<UbSwitchAllocator::IngressCandidate>
UbSwitchAllocator::FindNextEligibleIngressQueue(uint32_t outPort,
                                                uint32_t priority,
                                                uint32_t startIngressQueueSlot,
                                                Ptr<UbPort> egressPort) const
{
    return FindNextEligibleIngressQueueCore(
        outPort,
        priority,
        startIngressQueueSlot,
        [this, egressPort](Ptr<UbIngressQueue> queue) {
            const bool limited = egressPort->GetFlowControl()->IsFcLimited(queue);
            if (m_disposed)
            {
                return IngressEligibility::Cancelled;
            }
            return limited ? IngressEligibility::Limited : IngressEligibility::Eligible;
        });
}

std::optional<UbSwitchAllocator::IngressCandidate>
UbSwitchAllocator::FindNextEligibleIngressQueue(uint32_t outputId,
                                                uint32_t priority,
                                                uint32_t startIngressQueueSlot,
                                                Ptr<UbSwitchOutput> output) const
{
    return FindNextEligibleIngressQueueCore(outputId,
                                            priority,
                                            startIngressQueueSlot,
                                            [this, outputId, output](Ptr<UbIngressQueue> queue) {
                                                const bool limited = output->IsSourceLimited(queue);
                                                if (m_disposed || IsOutputSuspended(outputId))
                                                {
                                                    return IngressEligibility::Cancelled;
                                                }
                                                return limited ? IngressEligibility::Limited
                                                               : IngressEligibility::Eligible;
                                            });
}

void UbSwitchAllocator::CheckDeadlock()
{
    Time now = Simulator::Now();
    Time threshold = MilliSeconds(10);

    for (uint32_t outPort = 0; outPort < m_ingressSources.size(); ++outPort) {
        for (uint32_t pri = 0; pri < m_ingressSources[outPort].size(); ++pri) {
            for (const auto& queue : m_ingressSources[outPort][pri]) {
                if (queue && !queue->IsEmpty()) {
                    if (now - queue->GetHeadArrivalTime() > threshold) {
                        std::stringstream ss;
                        ss << "Potential Deadlock in Node " << m_nodeId
                           << " OutPort:" << outPort << " Pri:" << pri;

                        if (queue->GetIngressQueueType() == IngressQueueType::VOQ) {
                            ss << " QueueType:VOQ InPort:" << queue->GetInPortId();
                        } else if (queue->GetIngressQueueType() == IngressQueueType::TP &&
                                   !queue->IsGeneratedDataPacket()) {
                            auto tp = DynamicCast<UbTransportChannel>(queue);
                            if (tp) {
                                ss << " QueueType:TP TPN:" << tp->GetTpn();
                            } else {
                                ss << " QueueType:TP (Cast Failed)";
                            }
                        } else if (queue->GetIngressQueueType() == IngressQueueType::CTP) {
                            ss << " QueueType:CTP";
                        } else {
                            ss << " QueueType:Unknown(" << (int)queue->GetIngressQueueType() << ")";
                        }

                        ss << " Head packet stuck for " << (now - queue->GetHeadArrivalTime()).GetMilliSeconds() << " ms";
                        NS_LOG_WARN(ss.str());
                    }
                }
            }
        }
    }
    ScheduleDeadlockCheck();
}

void UbSwitchAllocator::UnregisterUbIngressQueue(Ptr<UbIngressQueue> ingressQueue, uint32_t outPort, uint32_t priority)
{
    if (outPort >= m_ingressSources.size() || priority >= m_ingressSources[outPort].size())
    {
        return;
    }
    if (ingressQueue == nullptr || ingressQueue->GetOutPortId() != outPort ||
        ingressQueue->GetIngressPriority() != priority)
    {
        return;
    }
    auto& queues = m_ingressSources[outPort][priority];
    if (std::find(queues.begin(), queues.end(), ingressQueue) == queues.end())
    {
        return;
    }
    queues.erase(std::remove(queues.begin(), queues.end(), ingressQueue), queues.end());
    UnbindIngressSummary(ingressQueue);
}

void UbSwitchAllocator::RegisterEgressStauts(uint32_t portsNum)
{
    m_egressStatus.resize(portsNum, true);
}

void UbSwitchAllocator::SetEgressStatus(uint32_t portId, bool status)
{
    if (portId >= m_egressStatus.size())
    {
        m_egressStatus.resize(portId + 1, true);
    }
    m_egressStatus[portId] = status;
}

bool UbSwitchAllocator::GetEgressStatus(uint32_t portId)
{
    // An unregistered port is a healthy output: the vector is only sized by the derived Init().
    return portId >= m_egressStatus.size() || m_egressStatus[portId];
}

void
UbSwitchAllocator::SuspendOutput(uint32_t portId)
{
    if (portId >= m_egressStatus.size())
    {
        m_egressStatus.resize(portId + 1, true);
    }
    m_egressStatus[portId] = false;

    if (portId >= m_outputEventState.size())
    {
        return;
    }
    auto& state = m_outputEventState[portId];
    state.CancelPendingEvents();
    if (state.output != nullptr)
    {
        state.callbackRunAgain = false;
        state.grantActive = false;
    }
    NS_LOG_DEBUG("[UbSwitchAllocator] suspended output port " << portId);
}

bool
UbSwitchAllocator::IsOutputSuspended(uint32_t portId) const
{
    return portId < m_egressStatus.size() && !m_egressStatus[portId];
}

/*-----------------------------------------UbRoundRobinAllocator----------------------------------------------*/
TypeId UbRoundRobinAllocator::GetTypeId(void)
{
    static TypeId tid = TypeId("ns3::UbRoundRobinAllocator")
        .SetParent<UbSwitchAllocator>()
        .AddConstructor<UbRoundRobinAllocator>();
    return tid;
}

void UbRoundRobinAllocator::Init()
{
    UbSwitchAllocator::Init();
    auto node = NodeList::GetNode(m_nodeId);
    uint32_t portsNum = node->GetNDevices();
    InitializeOutputEventState(portsNum);
    auto vlNum = node->GetObject<UbSwitch>()->GetVLNum();
    m_rrIdx.resize(portsNum);
    m_rrPhaseSeeded.resize(portsNum);
    for (auto &v: m_rrIdx) {
        v.resize(vlNum, 0);
    }
    for (auto &v: m_rrPhaseSeeded) {
        v.resize(vlNum, false);
    }
    m_selectedIngressQueueSlot.assign(portsNum, 0);
    RegisterEgressStauts(portsNum);
    m_ingressSources.resize(portsNum);
    m_nonEmptyIngressCount.assign(portsNum, 0);
    m_voqIngressSlotCount = portsNum;
    for (auto &i : m_ingressSources) {
        i.resize(vlNum);
    }
}

void
UbRoundRobinAllocator::InitForFabric(uint32_t outputCount, uint32_t trafficClassCount)
{
    UbSwitchAllocator::InitForFabric(outputCount, trafficClassCount);
    m_rrIdx.assign(outputCount, std::vector<uint32_t>(trafficClassCount, 0));
    m_rrPhaseSeeded.assign(outputCount, std::vector<bool>(trafficClassCount, false));
    m_selectedIngressQueueSlot.assign(outputCount, 0);
}

void
UbSwitchAllocator::FinishPortAllocation(Ptr<UbPort> outPort, bool allocatorOwnedEpisode)
{
    const uint32_t outPortId = outPort->GetIfIndex();
    ClearActiveIngressQueue(outPortId);
    if (m_enableDirectAllocationCompletion)
    {
        if (!outPort->GetUbQueue()->IsEmpty())
        {
            outPort->NotifyAllocationFinish();
        }
    }
    else
    {
        SchedulePortNotification(outPort);
    }
    const bool shouldRunAgain = allocatorOwnedEpisode &&
                                m_outputEventState[outPortId].grantRunAgain &&
                                HasNonEmptyIngress(outPortId);
    m_outputEventState[outPortId].grantRunAgain = false;
    m_outputEventState[outPortId].grantActive = false;
    if (shouldRunAgain)
    {
        TriggerAllocator(outPort);
    }
}

bool
UbSwitchAllocator::TransferToUbPort(Ptr<UbPort> outPort, Ptr<UbIngressQueue> ingressQueue)
{
    auto node = NodeList::GetNode(m_nodeId);
    Ptr<UbSwitch> owner = node->GetObject<UbSwitch>();
    const uint32_t outPortId = outPort->GetIfIndex();
    auto packet = ingressQueue->GetNextPacket();
    auto inPortId = ingressQueue->GetInPortId();
    auto priority = ingressQueue->GetIngressPriority();
    auto packetEntry = std::make_tuple(inPortId, priority, packet);
    auto context =
        MakeAllocatorFlowControlEventContext(packet, ingressQueue, inPortId, outPortId, priority);
    const bool enqueueOk = outPort->EnqueueToEgress(packetEntry);
    NS_ASSERT_MSG(enqueueOk,
                  "allocator pre-check promised egress queue capacity, but DoEnqueue still failed");
    if (owner->GetQueueManager() == nullptr)
    {
        return false;
    }
    auto egressFlowControl = outPort->GetFlowControl();
    egressFlowControl->OnEgressEnqueued(context);
    if (owner->GetQueueManager() == nullptr)
    {
        return false;
    }

    if (ingressQueue->GetIngressQueueType() != IngressQueueType::TP &&
        ingressQueue->GetIngressQueueType() != IngressQueueType::CTP &&
        !ingressQueue->IsGeneratedDataPacket())
    {
        auto inPort = DynamicCast<UbPort>(node->GetDevice(inPortId));
        auto ingressFlowControl = inPort->GetFlowControl();
        owner->NotifySwitchDequeue(inPortId, outPortId, priority, packet);
        if (owner->GetQueueManager() == nullptr)
        {
            return false;
        }
        // Allocator-only disposal still completes this accepted packet's release.
        ingressFlowControl->OnIngressReleased(context);
    }
    return !m_disposed;
}

void UbRoundRobinAllocator::AllocateNextPacket(Ptr<UbPort> outPort)
{
    Ptr<UbRoundRobinAllocator> keepAlive = this;
    if (m_disposed)
    {
        return;
    }
    // 轮询调度
    NS_LOG_DEBUG("[UbRoundRobinAllocator AllocateNextPacket] portId: " << outPort->GetIfIndex());
    auto outPortId = outPort->GetIfIndex();
    const bool allocatorOwnedEpisode = m_outputEventState[outPortId].grantActive;
    auto ingressQueue = GetActiveIngressQueue(outPortId);
    if (!allocatorOwnedEpisode && ingressQueue == nullptr) {
        ingressQueue = SelectNextIngressQueue(outPort);
        SetActiveIngressQueue(ingressQueue);
    }
    if (m_disposed) {
        return;
    }
    if (!GetEgressStatus(outPortId)) {
        // Detected failed output: keep the packet in its ingress queue for recovery.
        ClearActiveIngressQueue(outPortId);
        m_outputEventState[outPortId].grantActive = false;
        return;
    }
    SetActiveIngressQueue(ingressQueue);
    // 调度得到的ingressqueue加入egressqueue
    if (ingressQueue != nullptr) {
        const uint32_t nextPacketBytes = ingressQueue->GetNextPacketSize();
        if (!outPort->GetUbQueue()->CanEnqueue(nextPacketBytes)) {
            NS_LOG_DEBUG("[UbRoundRobinAllocator AllocateNextPacket] egress queue full, keep packet in ingress queue"
                         << " outPortId=" << outPortId
                         << " bytes=" << nextPacketBytes);
            const uint32_t priority = ingressQueue->GetIngressPriority();
            m_rrIdx[outPortId][priority] = m_selectedIngressQueueSlot[outPortId];
            ClearActiveIngressQueue(outPortId);
            m_outputEventState[outPortId].grantActive = false;
            return;
        }

        if (!TransferToUbPort(outPort, ingressQueue))
        {
            // Dispose already cleared active work, including direct-call storage.
            return;
        }
    }
    FinishPortAllocation(outPort, allocatorOwnedEpisode);
}

Ptr<UbIngressQueue>
UbRoundRobinAllocator::PickNextIngressQueue(Ptr<UbPort> outPort)
{
    return SelectNextIngressQueue(outPort);
}

Ptr<UbIngressQueue> UbRoundRobinAllocator::SelectNextIngressQueue(Ptr<UbPort> outPort)
{
    const uint32_t outputId = outPort->GetIfIndex();
    const uint32_t classCount = NodeList::GetNode(m_nodeId)->GetObject<UbSwitch>()->GetVLNum();
    return SelectNextIngressQueueCore(outputId, classCount,
        [this, outPort](uint32_t id, uint32_t trafficClass, uint32_t start) {
            return FindNextEligibleIngressQueue(id, trafficClass, start, outPort);
        });
}

Ptr<UbIngressQueue> UbRoundRobinAllocator::SelectNextIngressQueue(Ptr<UbSwitchOutput> output)
{
    const uint32_t outputId = output->GetOutputId();
    const uint32_t classCount = output->GetTrafficClassCount();
    NS_ABORT_MSG_IF(outputId >= m_ingressSources.size() || classCount > m_rrIdx[outputId].size(),
                    "Generic output coordinates exceed initialized allocator state");
    return SelectNextIngressQueueCore(outputId, classCount,
        [this, output](uint32_t id, uint32_t trafficClass, uint32_t start) {
            return FindNextEligibleIngressQueue(id, trafficClass, start, output);
        });
}

Ptr<UbIngressQueue>
UbRoundRobinAllocator::PickNextIngressQueue(Ptr<UbSwitchOutput> output)
{
    return SelectNextIngressQueue(output);
}

Ptr<UbIngressQueue> UbRoundRobinAllocator::SelectNextIngressQueueCore(
    uint32_t outputId,
    uint32_t trafficClassCount,
    const std::function<std::optional<IngressCandidate>(uint32_t, uint32_t, uint32_t)>& findCandidate)
{
    for (uint32_t trafficClass = 0; trafficClass < trafficClassCount; ++trafficClass) {
        const uint32_t slotCount = GetIngressQueueSlotCount(outputId, trafficClass);
        if (slotCount == 0) continue;
        if (!m_rrPhaseSeeded[outputId][trafficClass]) {
            BooleanValue enabled;
            UintegerValue seed;
            const bool useSeededPhase =
                GlobalValue::GetValueByNameFailSafe("UB_ALLOCATOR_RR_PHASE_HASH_ENABLE", enabled) &&
                enabled.Get() &&
                GlobalValue::GetValueByNameFailSafe("UB_ALLOCATOR_RR_PHASE_SEED", seed);
            m_rrIdx[outputId][trafficClass] = useSeededPhase
                ? ComputeSeededIngressPhase(seed.Get(), m_nodeId, outputId, trafficClass, slotCount)
                : ComputeInitialIngressPhase(m_nodeId, outputId, slotCount);
            m_rrPhaseSeeded[outputId][trafficClass] = true;
        } else if (m_rrIdx[outputId][trafficClass] >= slotCount) {
            m_rrIdx[outputId][trafficClass] %= slotCount;
        }
        auto candidate = findCandidate(outputId, trafficClass, m_rrIdx[outputId][trafficClass]);
        if (m_disposed || !GetEgressStatus(outputId)) return nullptr;
        if (candidate) {
            m_selectedIngressQueueSlot[outputId] = candidate->ingressQueueSlot;
            m_rrIdx[outputId][trafficClass] = (candidate->ingressQueueSlot + 1) % slotCount;
            NS_LOG_DEBUG("[UbRoundRobinAllocator select] NodeId=" << m_nodeId
                                                                  << " outputId=" << outputId
                                                                  << " class=" << trafficClass);
            return candidate->queue;
        }
    }
    return nullptr;
}

void UbRoundRobinAllocator::AllocateNextOutput(Ptr<UbSwitchOutput> output)
{
    const uint32_t outputId = output->GetOutputId();
    auto queue = GetActiveIngressQueue(outputId);
    if (queue != nullptr) {
        const uint32_t size = queue->GetNextPacketSize();
        const bool capacity = output->CanAccept(size);
        if (m_disposed) return;
        if (!GetEgressStatus(outputId))
        {
            m_rrIdx[outputId][queue->GetIngressPriority()] = m_selectedIngressQueueSlot[outputId];
            ClearActiveIngressQueue(outputId);
            return;
        }
        if (!capacity) {
            m_rrIdx[outputId][queue->GetIngressPriority()] = m_selectedIngressQueueSlot[outputId];
            ClearActiveIngressQueue(outputId);
            return;
        }
        auto packet = queue->PeekFrontPacket();
        const uint32_t inPort = queue->GetInPortId();
        const uint32_t trafficClass = queue->GetIngressPriority();
        const bool accepted = packet && output->TryEnqueue(inPort, trafficClass, packet);
        if (m_disposed) return;
        // A successful enqueue already transferred ownership, so finish accounting below;
        // a rejected enqueue must leave the packet and selector state in the VOQ.
        if (!accepted) {
            m_rrIdx[outputId][trafficClass] = m_selectedIngressQueueSlot[outputId];
            ClearActiveIngressQueue(outputId);
            return;
        }
        Ptr<Packet> removed = queue->GetNextPacket();
        NS_ASSERT_MSG(removed == packet,
                      "Ingress head changed during atomic output submission");
        output->CommitSwitchPacket(queue, inPort, trafficClass, packet, size);
        if (m_disposed) return;
    }
    ClearActiveIngressQueue(outputId);
    NotifyOutputAllocationFinish(output);
}


/*-----------------------------------------UbDwrrAllocator----------------------------------------------*/

TypeId UbDwrrAllocator::GetTypeId(void)
{
    static TypeId tid = TypeId("ns3::UbDwrrAllocator")
        .SetParent<UbSwitchAllocator>()
        .AddConstructor<UbDwrrAllocator>()
        .AddAttribute("DefaultQuantum",
                      "Default DWRR quantum in bytes for all VLs.",
                      UintegerValue(1500),
                      MakeUintegerAccessor(&UbDwrrAllocator::m_defaultQuantum),
                      MakeUintegerChecker<uint32_t>(500, 1<<30))
        .AddAttribute("VlQuantums",
                      "Per-VL quantum overrides as 'vl:bytes,vl:bytes', e.g. '7:6000,8:12000'.",
                      StringValue(""),
                      MakeStringAccessor(&UbDwrrAllocator::m_vlQuantumsStr),
                      MakeStringChecker())
        ;
    return tid;
}

void UbDwrrAllocator::Init()
{
    auto node = NodeList::GetNode(m_nodeId);
    uint32_t portsNum = node->GetNDevices();
    InitializeOutputEventState(portsNum);
    auto vlNum = node->GetObject<UbSwitch>()->GetVLNum();

    m_rrIdx.assign(portsNum, std::vector<uint32_t>(vlNum, 0));
    m_rrPhaseSeeded.assign(portsNum, std::vector<bool>(vlNum, false));
    m_quantum.assign(portsNum, std::vector<uint32_t>(vlNum, 0));
    m_deficit.assign(portsNum, std::vector<uint32_t>(vlNum, 0));
    m_lastSelectedIngressQueueSlot.assign(portsNum, std::vector<uint32_t>(vlNum, 0));
    m_currVlIdx.assign(portsNum, 0);
    m_resumeGrantClass.assign(portsNum, std::numeric_limits<uint32_t>::max());

    m_nonEmptyIngressCount.assign(portsNum, 0);
    m_voqIngressSlotCount = portsNum;
    RegisterEgressStauts(portsNum);

    m_ingressSources.resize(portsNum);
    for (auto &i : m_ingressSources) {
        i.resize(vlNum);
    }

    ApplyDefaultQuantum();
    ParseAndApplyVlQuantums(m_vlQuantumsStr);
}

void
UbDwrrAllocator::InitForFabric(uint32_t outputCount, uint32_t trafficClassCount)
{
    UbSwitchAllocator::InitForFabric(outputCount, trafficClassCount);
    m_rrIdx.assign(outputCount, std::vector<uint32_t>(trafficClassCount, 0));
    m_rrPhaseSeeded.assign(outputCount, std::vector<bool>(trafficClassCount, false));
    m_quantum.assign(outputCount, std::vector<uint32_t>(trafficClassCount, 0));
    m_deficit.assign(outputCount, std::vector<uint32_t>(trafficClassCount, 0));
    m_lastSelectedIngressQueueSlot.assign(outputCount,
                                           std::vector<uint32_t>(trafficClassCount, 0));
    m_currVlIdx.assign(outputCount, 0);
    m_resumeGrantClass.assign(outputCount, std::numeric_limits<uint32_t>::max());
    ApplyDefaultQuantum();
    ParseAndApplyVlQuantums(m_vlQuantumsStr);
}

void UbDwrrAllocator::SetQuantum(uint32_t priority, uint32_t quantum)
{
    for (uint32_t port = 0; port < m_quantum.size(); ++port) {
        if (priority < m_quantum[port].size()) {
            m_quantum[port][priority] = quantum;
        }
    }
}

void UbDwrrAllocator::SetQuantum(uint32_t outPort, uint32_t priority, uint32_t quantum)
{
    if (outPort >= m_quantum.size()) {
        return;
    }
    if (priority >= m_quantum[outPort].size()) {
        return;
    }
    m_quantum[outPort][priority] = quantum;
}

Ptr<UbIngressQueue> UbDwrrAllocator::SelectNextIngressQueue(Ptr<UbPort> outPort)
{
    const uint32_t outputId = outPort->GetIfIndex();
    const uint32_t classCount = NodeList::GetNode(m_nodeId)->GetObject<UbSwitch>()->GetVLNum();
    return SelectNextIngressQueueCore(outputId, classCount,
        [this, outPort](uint32_t id, uint32_t trafficClass, uint32_t start) {
            return FindNextEligibleIngressQueue(id, trafficClass, start, outPort);
        });
}

Ptr<UbIngressQueue> UbDwrrAllocator::SelectNextIngressQueue(Ptr<UbSwitchOutput> output)
{
    const uint32_t outputId = output->GetOutputId();
    const uint32_t classCount = output->GetTrafficClassCount();
    NS_ABORT_MSG_IF(outputId >= m_ingressSources.size() || classCount > m_quantum[outputId].size(),
                    "Generic output coordinates exceed initialized allocator state");
    return SelectNextIngressQueueCore(outputId, classCount,
        [this, output](uint32_t id, uint32_t trafficClass, uint32_t start) {
            return FindNextEligibleIngressQueue(id, trafficClass, start, output);
        });
}

Ptr<UbIngressQueue>
UbDwrrAllocator::PickNextIngressQueue(Ptr<UbSwitchOutput> output)
{
    return SelectNextIngressQueue(output);
}

Ptr<UbIngressQueue> UbDwrrAllocator::SelectNextIngressQueueCore(
    uint32_t outputId,
    uint32_t trafficClassCount,
    const std::function<std::optional<IngressCandidate>(uint32_t, uint32_t, uint32_t)>& findCandidate)
{
    if (trafficClassCount == 0) return nullptr;
    uint32_t& resumeClass = m_resumeGrantClass[outputId];
    if (resumeClass < trafficClassCount)
    {
        const uint32_t trafficClass = resumeClass;
        const uint32_t slotCount = GetIngressQueueSlotCount(outputId, trafficClass);
        auto candidate = findCandidate(outputId,
                                       trafficClass,
                                       m_rrIdx[outputId][trafficClass]);
        const bool suspended = outputId < m_egressStatus.size() && !m_egressStatus[outputId];
        if (m_disposed || suspended) return nullptr;
        if (candidate && slotCount > 0)
        {
            m_lastSelectedIngressQueueSlot[outputId][trafficClass] = candidate->ingressQueueSlot;
            m_rrIdx[outputId][trafficClass] = (candidate->ingressQueueSlot + 1) % slotCount;
            m_currVlIdx[outputId] = (trafficClass + 1) % trafficClassCount;
            return candidate->queue;
        }
        resumeClass = std::numeric_limits<uint32_t>::max();
        m_deficit[outputId][trafficClass] = 0;
        m_currVlIdx[outputId] = (trafficClass + 1) % trafficClassCount;
    }
    const uint32_t startClass = m_currVlIdx[outputId] % trafficClassCount;
    for (uint32_t offset = 0; offset < trafficClassCount; ++offset) {
        const uint32_t trafficClass = (startClass + offset) % trafficClassCount;
        const uint32_t slotCount = GetIngressQueueSlotCount(outputId, trafficClass);
        if (slotCount == 0) {
            m_deficit[outputId][trafficClass] = 0;
            continue;
        }
        if (!m_rrPhaseSeeded[outputId][trafficClass]) {
            BooleanValue enabled;
            UintegerValue seed;
            const bool useSeededPhase =
                GlobalValue::GetValueByNameFailSafe("UB_ALLOCATOR_RR_PHASE_HASH_ENABLE", enabled) &&
                enabled.Get() &&
                GlobalValue::GetValueByNameFailSafe("UB_ALLOCATOR_RR_PHASE_SEED", seed);
            m_rrIdx[outputId][trafficClass] = useSeededPhase
                ? ComputeSeededIngressPhase(seed.Get(), m_nodeId, outputId, trafficClass, slotCount)
                : ComputeInitialIngressPhase(m_nodeId, outputId, slotCount);
            m_rrPhaseSeeded[outputId][trafficClass] = true;
        } else if (m_rrIdx[outputId][trafficClass] >= slotCount) {
            m_rrIdx[outputId][trafficClass] %= slotCount;
        }
        auto candidate = findCandidate(outputId, trafficClass, m_rrIdx[outputId][trafficClass]);
        if (m_disposed || !GetEgressStatus(outputId)) return nullptr;
        if (!candidate) {
            m_deficit[outputId][trafficClass] = 0;
            continue;
        }
        m_deficit[outputId][trafficClass] += m_quantum[outputId][trafficClass];
        m_lastSelectedIngressQueueSlot[outputId][trafficClass] = candidate->ingressQueueSlot;
        m_rrIdx[outputId][trafficClass] = (candidate->ingressQueueSlot + 1) % slotCount;
        m_currVlIdx[outputId] = (trafficClass + 1) % trafficClassCount;
        return candidate->queue;
    }
    return nullptr;
}

void UbDwrrAllocator::AllocateNextOutput(Ptr<UbSwitchOutput> output)
{
    const uint32_t outputId = output->GetOutputId();
    Ptr<UbIngressQueue> queue = GetActiveIngressQueue(outputId);
    if (queue == nullptr)
    {
        ClearActiveIngressQueue(outputId);
        return;
    }

    const uint32_t trafficClass = queue->GetIngressPriority();
    uint32_t& deficit = m_deficit[outputId][trafficClass];
    bool resumingGrant = m_resumeGrantClass[outputId] == trafficClass;
    uint32_t slot = m_lastSelectedIngressQueueSlot[outputId][trafficClass];
    bool sentAny = false;
    bool egressBlocked = false;
    bool sourceExhausted = false;

    // One class selection grants one quantum. Serve that class continuously in this
    // allocation round, using the same byte deficit and source RR cursor as UB's path.
    while (deficit > 0 && queue != nullptr)
    {
        const uint32_t size = queue->GetNextPacketSize();
        const bool capacity = output->CanAccept(size);
        if (m_disposed) return;
        if (!GetEgressStatus(outputId))
        {
            m_rrIdx[outputId][trafficClass] = slot;
            if (!sentAny && !resumingGrant)
            {
                deficit -= m_quantum[outputId][trafficClass];
                m_currVlIdx[outputId] = trafficClass;
            }
            else if (sentAny && deficit > 0)
            {
                m_resumeGrantClass[outputId] = trafficClass;
            }
            ClearActiveIngressQueue(outputId);
            return;
        }
        if (!capacity)
        {
            egressBlocked = true;
            m_rrIdx[outputId][trafficClass] = slot;
            if (!sentAny && !resumingGrant)
            {
                deficit -= m_quantum[outputId][trafficClass];
                m_currVlIdx[outputId] = trafficClass;
            }
            else if (sentAny && deficit > 0)
            {
                m_resumeGrantClass[outputId] = trafficClass;
            }
            break;
        }
        if (size > deficit)
        {
            if (resumingGrant)
            {
                m_resumeGrantClass[outputId] = std::numeric_limits<uint32_t>::max();
                resumingGrant = false;
            }
            m_rrIdx[outputId][trafficClass] = slot;
            break;
        }

        Ptr<Packet> packet = queue->PeekFrontPacket();
        const uint32_t input = queue->GetInPortId();
        const bool accepted = packet && output->TryEnqueue(input, trafficClass, packet);
        if (m_disposed) return;
        // As above, an accepted enqueue is already a transfer and must be committed.  For a
        // rejection, suspend the grant without consuming its quantum or source turn.
        if (!accepted)
        {
            m_rrIdx[outputId][trafficClass] = slot;
            egressBlocked = true;
            if (!sentAny && !resumingGrant)
            {
                deficit -= m_quantum[outputId][trafficClass];
                m_rrIdx[outputId][trafficClass] = slot;
                m_currVlIdx[outputId] = trafficClass;
            }
            else if (sentAny && deficit > 0)
            {
                m_resumeGrantClass[outputId] = trafficClass;
            }
            break;
        }
        if (resumingGrant)
        {
            m_resumeGrantClass[outputId] = std::numeric_limits<uint32_t>::max();
            resumingGrant = false;
        }
        Ptr<Packet> removed = queue->GetNextPacket();
        NS_ASSERT_MSG(removed == packet,
                      "Ingress head changed during atomic output submission");
        output->CommitSwitchPacket(queue, input, trafficClass, packet, size);
        if (m_disposed) return;
        sentAny = true;
        deficit -= size;

        const uint32_t slotCount = GetIngressQueueSlotCount(outputId, trafficClass);
        if (slotCount == 0)
        {
            sourceExhausted = true;
            break;
        }
        m_rrIdx[outputId][trafficClass] = (slot + 1) % slotCount;
        auto next = FindNextEligibleIngressQueue(outputId,
                                                 trafficClass,
                                                 m_rrIdx[outputId][trafficClass],
                                                 output);
        if (m_disposed) return;
        // Source eligibility may suspend the output after this packet has committed.  In
        // that case retain the remaining deficit and RR cursor for the interrupted burst.
        if (!GetEgressStatus(outputId))
        {
            m_resumeGrantClass[outputId] =
                deficit > 0 ? trafficClass : std::numeric_limits<uint32_t>::max();
            ClearActiveIngressQueue(outputId);
            return;
        }
        if (!next)
        {
            deficit = 0;
            sourceExhausted = true;
            break;
        }
        queue = next->queue;
        slot = next->ingressQueueSlot;
        SetActiveIngressQueue(queue);
    }

    ClearActiveIngressQueue(outputId);
    NotifyOutputAllocationFinish(output);
    if (m_disposed) return;
    if (!sentAny && !egressBlocked && !sourceExhausted && GetActiveIngressQueue(outputId) == nullptr)
    {
        TriggerOutputAllocator(output);
    }
}

void UbDwrrAllocator::AllocateNextPacket(Ptr<UbPort> outPort)
{
    Ptr<UbDwrrAllocator> keepAlive = this;
    if (m_disposed)
    {
        return;
    }
    NS_LOG_DEBUG("[UbDwrrAllocator AllocateNextPacket] portId: " << outPort->GetIfIndex());
    auto outPortId = outPort->GetIfIndex();
    const bool allocatorOwnedEpisode = m_outputEventState[outPortId].grantActive;

    // 标记这轮调度是否实际发出了至少一个包
    bool sentAny = false;
    bool egressBlocked = false;

    auto ingressQueue = GetActiveIngressQueue(outPortId);
    if (!allocatorOwnedEpisode && ingressQueue == nullptr) {
        ingressQueue = SelectNextIngressQueue(outPort);
        SetActiveIngressQueue(ingressQueue);
    }
    if (m_disposed) {
        return;
    }
    if (!GetEgressStatus(outPortId)) {
        // Detected failed output: keep the packet in its ingress queue for recovery.
        ClearActiveIngressQueue(outPortId);
        m_outputEventState[outPortId].grantActive = false;
        return;
    }
    SetActiveIngressQueue(ingressQueue);
    if (ingressQueue != nullptr) {
        auto priority = ingressQueue->GetIngressPriority();
        uint32_t pi = priority;
        auto &queues = m_ingressSources[outPortId][pi];
        uint32_t ingressQueueSlotCount = GetIngressQueueSlotCount(outPortId, pi);
        if (ingressQueueSlotCount > 0) {
            uint32_t ingressQueueSlot =
                m_lastSelectedIngressQueueSlot[outPortId][pi] % ingressQueueSlotCount;
            uint32_t &deficit = m_deficit[outPortId][pi];

            bool first = true;

            while (deficit > 0 && ingressQueueSlotCount > 0) {
                Ptr<UbIngressQueue> q;
                if (first) {
                    // The first grant was selected at wakeup; AllocationTime models the
                    // computation of that decision, so later flow-control changes do not
                    // revoke it. Subsequent packets in the burst are selected at commit time.
                    q = ingressQueue;
                } else {
                    auto candidate =
                        FindNextEligibleIngressQueue(outPortId, pi, ingressQueueSlot, outPort);
                    if (!candidate.has_value()) {
                        deficit = 0;
                        break;
                    }
                    q = candidate->queue;
                    ingressQueueSlot = candidate->ingressQueueSlot;
                }
                SetActiveIngressQueue(q);

                uint32_t pktSize = q->GetNextPacketSize();
                if (!outPort->GetUbQueue()->CanEnqueue(pktSize)) {
                    NS_LOG_DEBUG("[UbDwrrAllocator AllocateNextPacket] egress queue full, keep packet in ingress queue"
                                 << " outPortId=" << outPortId
                                 << " bytes=" << pktSize);
                    egressBlocked = true;
                    break;
                }

                // 第一个包就发不出去：不扣赤字，并回滚 m_rrIdx
                if (pktSize > deficit) {
                    if (!sentAny) {
                        m_rrIdx[outPortId][pi] = ingressQueueSlot;
                    }
                    break;
                }

                if (!TransferToUbPort(outPort, q))
                {
                    // Dispose already cleared active work, including direct-call storage.
                    return;
                }

                sentAny = true;
                deficit -= pktSize;

                if (first) {
                    ingressQueueSlot = m_rrIdx[outPortId][pi];
                    first = false;
                } else {
                    ingressQueueSlotCount = GetIngressQueueSlotCount(outPortId, pi);
                    if (ingressQueueSlotCount == 0) {
                        break;
                    }
                    m_rrIdx[outPortId][pi] =
                        (ingressQueueSlot + 1) % ingressQueueSlotCount;
                    ingressQueueSlot = m_rrIdx[outPortId][pi];
                }
            }

            bool vlHasNoEligibleQueue = true;
            for (auto &qq : queues) {
                if (qq->IsEmpty()) {
                    continue;
                }
                const bool fcLimited = outPort->GetFlowControl()->IsFcLimited(qq);
                if (m_disposed) {
                    return;
                }
                if (!fcLimited) {
                    vlHasNoEligibleQueue = false;
                    break;
                }
            }
            // Preserve the wakeup grant's pre-selection deficit when its first
            // commit is rejected by egress capacity; the rollback below must
            // subtract the quantum that SelectNextIngressQueue added.
            if (vlHasNoEligibleQueue && !egressBlocked) {
                deficit = 0;
            }
        }
    }

    if (ingressQueue != nullptr && !sentAny) {
        if (egressBlocked) {
            const uint32_t priority = ingressQueue->GetIngressPriority();
            m_deficit[outPortId][priority] -= m_quantum[outPortId][priority];
            m_rrIdx[outPortId][priority] =
                m_lastSelectedIngressQueueSlot[outPortId][priority];
            m_currVlIdx[outPortId] = priority;
        }
        ClearActiveIngressQueue(outPortId);
        m_outputEventState[outPortId].grantActive = false;
        if (egressBlocked) {
            m_outputEventState[outPortId].grantRunAgain = false;
            return;
        }
        TriggerAllocator(outPort);
        return;
    }

    FinishPortAllocation(outPort, allocatorOwnedEpisode);
}

Ptr<UbIngressQueue>
UbDwrrAllocator::PickNextIngressQueue(Ptr<UbPort> outPort)
{
    return SelectNextIngressQueue(outPort);
}

void UbDwrrAllocator::ApplyDefaultQuantum()
{
    const uint32_t portsNum = m_quantum.size();
    const uint32_t vlNum = portsNum == 0 ? 0 : m_quantum.front().size();

    uint32_t q = std::max<uint32_t>(m_defaultQuantum, 64);
    for (uint32_t p = 0; p < portsNum; ++p) {
        for (uint32_t vl = 0; vl < vlNum; ++vl) {
            m_quantum[p][vl] = q;
        }
    }
}

void UbDwrrAllocator::ParseAndApplyVlQuantums(const std::string& s)
{
    if (s.empty()) return;

    std::istringstream ss(s);
    std::string token;

    const uint32_t portsNum = m_quantum.size();
    const uint32_t vlNum = portsNum == 0 ? 0 : m_quantum.front().size();

    while (std::getline(ss, token, ',')) {
        if (token.empty()) continue;

        token.erase(0, token.find_first_not_of(" \t"));
        token.erase(token.find_last_not_of(" \t") + 1);

        auto pos = token.find(':');
        if (pos == std::string::npos) continue;

        std::string vlStr = token.substr(0, pos);
        std::string qStr  = token.substr(pos + 1);

        vlStr.erase(0, vlStr.find_first_not_of(" \t"));
        vlStr.erase(vlStr.find_last_not_of(" \t") + 1);
        qStr.erase(0, qStr.find_first_not_of(" \t"));
        qStr.erase(qStr.find_last_not_of(" \t") + 1);

        char* endp = nullptr;
        long vl = std::strtol(vlStr.c_str(), &endp, 10);
        if (endp == vlStr.c_str() || vl < 0 || (uint32_t)vl >= vlNum) {
            NS_LOG_WARN("UbDwrrAllocator::VlQuantums invalid vl: " << vlStr);
            continue;
        }

        endp = nullptr;
        long q = std::strtol(qStr.c_str(), &endp, 10);
        if (endp == qStr.c_str() || q <= 0) {
            NS_LOG_WARN("UbDwrrAllocator::VlQuantums invalid quantum: " << qStr);
            continue;
        }

        for (uint32_t p = 0; p < portsNum; ++p) {
            m_quantum[p][(uint32_t)vl] = (uint32_t)q;
        }
    }
}

} // namespae ns3
