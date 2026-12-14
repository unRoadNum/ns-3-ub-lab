// SPDX-License-Identifier: GPL-2.0-only
#include "ub-rule-routing.h"

#include "ub-rule-routing-row-cache.h"

#include "ns3/abort.h"
#include "ns3/node-list.h"
#include "ns3/ub-controller.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <condition_variable>
#include <deque>
#include <functional>
#include <list>
#include <memory>
#include <mutex>
#include <queue>
#include <set>
#include <tuple>
#include <unordered_set>

namespace ns3
{

struct UbRuleRoutingTable::LookupContext
{
    struct DistanceEntry
    {
        uint32_t key{0};
        UbRuleRoutingRowCache<uint32_t>::RowHandle handle;
    };

    struct UpstreamEntry
    {
        uint32_t key{0};
        UbRuleRoutingRowCache<uint8_t>::RowHandle handle;
    };

    explicit LookupContext(const UbRuleRoutingTable& owner)
        : table(owner)
    {
    }

    const UbDistanceRow* DistanceRow(uint32_t sourceNodeId);
    const UbUpstreamRow* UpstreamRow(uint32_t destinationNodeId,
                                     const UbDistanceRow* destinationRow);

    const UbRuleRoutingTable& table;
    std::array<DistanceEntry, 8> distances{};
    std::size_t distanceCount{0};
    std::vector<DistanceEntry> distanceOverflow;
    std::array<UpstreamEntry, 4> upstreams{};
    std::size_t upstreamCount{0};
    std::vector<UpstreamEntry> upstreamOverflow;
};

namespace
{

void
NormalizePorts(std::vector<uint16_t>& ports)
{
    std::sort(ports.begin(), ports.end());
    ports.erase(std::unique(ports.begin(), ports.end()), ports.end());
}

} // namespace

class UbTopologyNextHopIndex
{
  public:
    explicit UbTopologyNextHopIndex(const UbRuleRoutingTable& table)
        : m_table(table)
    {
        Build();
    }

    bool TryLookupPort(UbRuleRoutingTable::LookupContext& context,
                       uint32_t currentNodeId,
                       uint32_t destinationNodeId,
                       uint32_t destinationPortId,
                       std::vector<uint16_t>& shortestPorts) const;
    bool TryLookupNode(UbRuleRoutingTable::LookupContext& context,
                       uint32_t currentNodeId,
                       uint32_t destinationNodeId,
                       std::vector<uint16_t>& shortestPorts) const;

  private:
    struct DestinationPort
    {
        uint32_t predecessorNodeId;
        uint16_t predecessorPort;
    };

    void Build();

    const UbRuleRoutingTable& m_table;
    std::unordered_map<uint64_t, DestinationPort> m_destinationPorts;
};

UbRuleRoutingTable::UbRuleRoutingTable()
    : UbRuleRoutingTable(UbRuleRoutingCacheOptions{})
{
}

UbRuleRoutingTable::UbRuleRoutingTable(const UbRuleRoutingCacheOptions& cacheOptions)
    : m_cacheOptions(cacheOptions)
{
}

UbRuleRoutingTable::~UbRuleRoutingTable() = default;

void
UbTopologyNextHopIndex::Build()
{
    for (const auto& [endpointKey, link] : m_table.m_linkByEndpoint)
    {
        const uint32_t destinationNodeId = static_cast<uint32_t>(endpointKey >> 32);
        if (destinationNodeId >= m_table.m_topologyRulesByNode.size() ||
            m_table.m_topologyRulesByNode[destinationNodeId].empty())
        {
            continue;
        }
        // Every physical destination port remains lookup-key material. Ownership only
        // proves which local edges belong to a structure; it does not narrow distances.
        m_destinationPorts.emplace(endpointKey, DestinationPort{link.peerNodeId, link.peerPort});
    }
}

bool
UbTopologyNextHopIndex::TryLookupPort(UbRuleRoutingTable::LookupContext& context,
                                      uint32_t currentNodeId,
                                      uint32_t destinationNodeId,
                                      uint32_t destinationPortId,
                                      std::vector<uint16_t>& shortestPorts) const
{
    // A structured lookup is proven only for destinations covered by a certified
    // topology region. Physical links outside those regions remain available to
    // the ordinary exact/index/full-route fallback.
    if (destinationNodeId >= m_table.m_topologyRulesByNode.size() ||
        m_table.m_topologyRulesByNode[destinationNodeId].empty())
    {
        return false;
    }
    const auto destination = m_destinationPorts.find(
        UbRuleRoutingTable::MakeEndpointKey(destinationNodeId, destinationPortId));
    if (destination == m_destinationPorts.end())
    {
        return false;
    }

    const auto& branch = destination->second;
    const auto* distances = context.DistanceRow(branch.predecessorNodeId);
    const auto* destinationDistances = context.DistanceRow(destinationNodeId);
    if (distances == nullptr || destinationDistances == nullptr ||
        currentNodeId >= distances->size() || currentNodeId >= destinationDistances->size() ||
        (*distances)[currentNodeId] == std::numeric_limits<uint32_t>::max())
    {
        return false;
    }
    if ((*distances)[currentNodeId] + 1 != (*destinationDistances)[currentNodeId])
    {
        return false;
    }
    if (!m_table.HasUpstreamSource(context, currentNodeId, destinationNodeId, destinationDistances))
    {
        return false;
    }
    if (currentNodeId == branch.predecessorNodeId)
    {
        shortestPorts.push_back(branch.predecessorPort);
    }
    else if (currentNodeId < m_table.m_physicalAdjacency.size())
    {
        for (const auto& neighbor : m_table.m_physicalAdjacency[currentNodeId])
        {
            if (neighbor.peerNodeId < distances->size() &&
                (*distances)[neighbor.peerNodeId] + 1 == (*distances)[currentNodeId])
            {
                shortestPorts.push_back(neighbor.localPort);
            }
        }
    }
    NormalizePorts(shortestPorts);
    return !shortestPorts.empty();
}

bool
UbTopologyNextHopIndex::TryLookupNode(UbRuleRoutingTable::LookupContext& context,
                                      uint32_t currentNodeId,
                                      uint32_t destinationNodeId,
                                      std::vector<uint16_t>& shortestPorts) const
{
    if (destinationNodeId >= m_table.m_topologyRulesByNode.size() ||
        m_table.m_topologyRulesByNode[destinationNodeId].empty())
    {
        return false;
    }
    const auto* distances = context.DistanceRow(destinationNodeId);
    if (distances == nullptr || currentNodeId >= distances->size() ||
        (*distances)[currentNodeId] == std::numeric_limits<uint32_t>::max())
    {
        return false;
    }
    if (!m_table.HasUpstreamSource(context, currentNodeId, destinationNodeId, distances))
    {
        return false;
    }

    if (currentNodeId >= m_table.m_physicalAdjacency.size())
    {
        return false;
    }
    for (const auto& neighbor : m_table.m_physicalAdjacency[currentNodeId])
    {
        if (neighbor.peerNodeId < distances->size() &&
            (*distances)[neighbor.peerNodeId] + 1 == (*distances)[currentNodeId])
        {
            shortestPorts.push_back(neighbor.localPort);
        }
    }
    NormalizePorts(shortestPorts);
    return !shortestPorts.empty();
}

void
UbRuleRoutingTable::AddPortGroup(const UbPortGroup& portGroup)
{
    NS_ABORT_MSG_IF(m_readyForLookup,
                    "cannot add a rule-routing port group after preparing the table");
    std::vector<uint16_t> ports = portGroup.ports;
    NormalizePorts(ports);
    NS_ABORT_MSG_IF(ports.empty(), "rule-routing port group must not be empty");

    NodeRules& nodeRules = GetOrCreateNodeRules(portGroup.nodeId);
    if (nodeRules.portGroups.size() <= portGroup.groupId)
    {
        nodeRules.portGroups.resize(portGroup.groupId + 1);
    }
    NS_ABORT_MSG_IF(nodeRules.portGroups[portGroup.groupId] != nullptr,
                    "duplicate rule-routing port group");
    nodeRules.portGroups[portGroup.groupId] = InternPorts(std::move(ports));
}

void
UbRuleRoutingTable::AddRule(const UbRoutingRule& rule)
{
    NS_ABORT_MSG_IF(m_readyForLookup, "cannot add a rule-routing rule after preparing the table");
    NS_ABORT_MSG_IF(rule.shortestPortGroups.empty() && rule.nonShortestPortGroups.empty(),
                    "rule-routing rule must reference at least one port group");
    NodeRules& nodeRules = GetOrCreateNodeRules(rule.currentNodeId);
    const uint64_t key = MakeDestinationKey(rule.destination.nodeId, rule.destination.portId);
    const auto [_, inserted] = nodeRules.exactRules.emplace(
        key,
        ResolveRule(rule.currentNodeId, rule.shortestPortGroups, rule.nonShortestPortGroups));
    NS_ABORT_MSG_IF(!inserted, "duplicate rule-routing rule");
}

void
UbRuleRoutingTable::AddRangeRule(const UbRoutingRangeRule& rule)
{
    NS_ABORT_MSG_IF(m_readyForLookup, "cannot add a rule-routing range after preparing the table");
    NS_ABORT_MSG_IF(rule.destinationStartNodeId > rule.destinationEndNodeId,
                    "rule-routing range start must not exceed its end");
    NS_ABORT_MSG_IF(rule.shortestPortGroups.empty() && rule.nonShortestPortGroups.empty(),
                    "rule-routing range must reference at least one port group");

    NodeRules& nodeRules = GetOrCreateNodeRules(rule.currentNodeId);
    auto& ranges = nodeRules.rangeRulesByPort[rule.destinationPortId];
    const auto position =
        std::lower_bound(ranges.begin(),
                         ranges.end(),
                         rule.destinationStartNodeId,
                         [](const ResolvedRangeRule& entry, uint32_t startNodeId) {
                             return entry.destinationStartNodeId < startNodeId;
                         });
    NS_ABORT_MSG_IF(position != ranges.end() &&
                        position->destinationStartNodeId <= rule.destinationEndNodeId,
                    "overlapping rule-routing destination ranges");
    NS_ABORT_MSG_IF(position != ranges.begin() &&
                        std::prev(position)->destinationEndNodeId >= rule.destinationStartNodeId,
                    "overlapping rule-routing destination ranges");
    ranges.insert(
        position,
        ResolvedRangeRule{
            rule.destinationStartNodeId,
            rule.destinationEndNodeId,
            ResolveRule(rule.currentNodeId, rule.shortestPortGroups, rule.nonShortestPortGroups),
        });
}

void
UbRuleRoutingTable::AddTopologyLink(const UbTopologyLink& link)
{
    NS_ABORT_MSG_IF(m_readyForLookup, "cannot add a topology link after preparing the rule table");
    NS_ABORT_MSG_IF(link.node1 == link.node2, "topology routing does not support self links");
    const uint64_t firstKey = MakeEndpointKey(link.node1, link.port1);
    const uint64_t secondKey = MakeEndpointKey(link.node2, link.port2);
    NS_ABORT_MSG_IF(m_linkByEndpoint.contains(firstKey) || m_linkByEndpoint.contains(secondKey),
                    "a physical port must belong to exactly one topology link");

    if (link.linkId != UbTopologyLink::NO_LINK_ID)
    {
        NS_ABORT_MSG_IF(m_linkById.contains(link.linkId),
                        "duplicate topology-routing physical link ID " << link.linkId);
        m_linkById.emplace(link.linkId, link);
    }

    // Direct topology lookups stay clean misses until PrepareForLookup builds destination
    // coverage and the fixed cache entries. Physical links remain mutable only before that point.
    const uint32_t largestNodeId = std::max(link.node1, link.node2);
    if (m_physicalAdjacency.size() <= largestNodeId)
    {
        m_physicalAdjacency.resize(largestNodeId + 1);
    }
    const PhysicalNeighbor first{link.node2, link.port1, link.port2};
    const PhysicalNeighbor second{link.node1, link.port2, link.port1};
    m_physicalAdjacency[link.node1].push_back(first);
    m_physicalAdjacency[link.node2].push_back(second);
    m_linkByEndpoint.emplace(firstKey, first);
    m_linkByEndpoint.emplace(secondKey, second);
}

void
UbRuleRoutingTable::AddTopologyRule(const UbTopologyRule& rule)
{
    NS_ABORT_MSG_IF(m_readyForLookup, "cannot add a topology rule after preparing the rule table");
    NS_ABORT_MSG_IF(rule.nodes.empty(), "topology rule must contain at least one node");
    if (rule.type == UbTopologyRuleType::DIMENSION)
    {
        NS_ABORT_MSG_IF(rule.shape.empty() || rule.shape.size() != rule.connections.size(),
                        "dimension topology rule shape and connections must have equal sizes");
        uint64_t nodeCount = 1;
        for (uint32_t size : rule.shape)
        {
            NS_ABORT_MSG_IF(size < 2, "dimension topology rule sizes must be at least two");
            nodeCount *= size;
        }
        NS_ABORT_MSG_IF(nodeCount != rule.nodes.size(),
                        "dimension topology rule shape does not match its node count");
    }
    else
    {
        NS_ABORT_MSG_IF(!rule.shape.empty() || !rule.connections.empty(),
                        "non-dimension topology rules must not contain dimension parameters");
    }
    if (!m_topologyRules.empty())
    {
        NS_ABORT_MSG_IF(m_topologyRules.front().hasPhysicalLinkOwnership !=
                            rule.hasPhysicalLinkOwnership,
                        "cannot mix topology rules with explicit physical link ownership "
                        "and legacy rules without ownership");
    }
    if (rule.hasPhysicalLinkOwnership)
    {
        NS_ABORT_MSG_IF(rule.nodes.size() > 1 && rule.physicalLinkIds.empty(),
                        "structured topology rule must declare at least one owned physical link");
    }

    IndexedTopologyRule indexed{
        rule.type,
        rule.shape,
        rule.connections,
        rule.nodes,
        rule.physicalLinkIds,
        rule.hasPhysicalLinkOwnership,
        {},
        {},
        {},
    };
    m_topologyRules.push_back(std::move(indexed));
}

void
UbRuleRoutingTable::PrepareForLookup()
{
    if (m_readyForLookup)
    {
        return;
    }
    for (auto& nodeRules : m_nodeRules)
    {
        if (nodeRules != nullptr)
        {
            nodeRules->portGroups.clear();
            nodeRules->portGroups.shrink_to_fit();
        }
    }
    for (uint32_t ruleId = 0; ruleId < m_topologyRules.size(); ++ruleId)
    {
        IndexTopologyRule(m_topologyRules[ruleId], ruleId);
    }
    BuildSourceHostNodeIds();
    ValidateTopologyLinkOwnership();
    PrepareTopologyCaches();
    PrepareCompressedDistanceGraph();
    m_topologyNextHopIndex = std::make_unique<UbTopologyNextHopIndex>(*this);
    m_portSetPool.clear();
    m_readyForLookup = true;
}

void
UbRuleRoutingTable::ValidateTopologyLinkOwnership()
{
    if (m_topologyRules.empty() || !m_topologyRules.front().hasPhysicalLinkOwnership)
    {
        // Legacy direct-API rules predate explicit ownership; lookup still uses all physical links.
        return;
    }
    std::unordered_map<uint32_t, uint32_t> ownerByLinkId;
    ownerByLinkId.reserve(m_linkById.size());
    for (uint32_t ruleId = 0; ruleId < m_topologyRules.size(); ++ruleId)
    {
        const auto& rule = m_topologyRules[ruleId];
        for (uint32_t linkId : rule.physicalLinkIds)
        {
            const auto link = m_linkById.find(linkId);
            NS_ABORT_MSG_IF(link == m_linkById.end(),
                            "topology rule " << ruleId << " owns unknown physical link ID "
                                             << linkId);
            NS_ABORT_MSG_IF(!ownerByLinkId.emplace(linkId, ruleId).second,
                            "physical link ID " << linkId << " has multiple topology rule owners");
            const auto& physicalLink = link->second;
            const auto* left = FindTopologyNode(rule, physicalLink.node1);
            const auto* right = FindTopologyNode(rule, physicalLink.node2);
            NS_ABORT_MSG_IF(left == nullptr || right == nullptr,
                            "topology rule " << ruleId << " owns physical link ID " << linkId
                                             << " with an endpoint outside the rule");
            NS_ABORT_MSG_IF(!AreTopologyNeighbors(rule, *left, *right),
                            "topology rule " << ruleId << " does not accept owned physical "
                                             << "link ID " << linkId
                                             << " as a logical topology edge");
        }
    }
}

void
UbRuleRoutingTable::BuildSourceHostNodeIds()
{
    std::set<uint32_t> hostNodeIds;
    for (const auto& rule : m_topologyRules)
    {
        hostNodeIds.insert(rule.hostNodeIds.begin(), rule.hostNodeIds.end());
    }
    for (uint32_t nodeId = 0; nodeId < NodeList::GetNNodes(); ++nodeId)
    {
        Ptr<Node> node = NodeList::GetNode(nodeId);
        if (node != nullptr && node->GetObject<UbController>() != nullptr)
        {
            hostNodeIds.insert(nodeId);
        }
    }
    m_sourceHostNodeIds.assign(hostNodeIds.begin(), hostNodeIds.end());
}

void
UbRuleRoutingTable::PrepareTopologyCaches()
{
    m_topologyDistanceCache =
        std::make_unique<UbRuleRoutingRowCache<uint32_t>>(m_physicalAdjacency.size(),
                                                          m_cacheOptions.distanceEntries,
                                                          m_cacheOptions.distanceBytes,
                                                          m_cacheOptions.inFlightEntries);
    m_upstreamSourceCache =
        std::make_unique<UbRuleRoutingRowCache<uint8_t>>(m_physicalAdjacency.size(),
                                                         m_cacheOptions.upstreamEntries,
                                                         m_cacheOptions.upstreamBytes,
                                                         m_cacheOptions.inFlightEntries);
}

UbRuleRoutingTable::NodeRules&
UbRuleRoutingTable::GetOrCreateNodeRules(uint32_t currentNodeId)
{
    if (m_nodeRules.size() <= currentNodeId)
    {
        m_nodeRules.resize(currentNodeId + 1);
    }
    if (m_nodeRules[currentNodeId] == nullptr)
    {
        m_nodeRules[currentNodeId] = std::make_unique<NodeRules>();
    }
    return *m_nodeRules[currentNodeId];
}

UbRuleRoutingTable::PortSet
UbRuleRoutingTable::InternPorts(std::vector<uint16_t> ports)
{
    NormalizePorts(ports);
    auto existing = m_portSetPool.find(ports);
    if (existing != m_portSetPool.end())
    {
        return existing->second;
    }
    auto sharedPorts = std::make_shared<const std::vector<uint16_t>>(std::move(ports));
    m_portSetPool.emplace(*sharedPorts, sharedPorts);
    return sharedPorts;
}

UbRuleRoutingTable::PortSet
UbRuleRoutingTable::ResolvePortGroups(uint32_t currentNodeId, const std::vector<uint32_t>& groupIds)
{
    if (groupIds.empty())
    {
        return nullptr;
    }
    NodeRules& nodeRules = GetOrCreateNodeRules(currentNodeId);
    std::vector<uint16_t> ports;
    for (uint32_t groupId : groupIds)
    {
        NS_ABORT_MSG_IF(groupId >= nodeRules.portGroups.size() ||
                            nodeRules.portGroups[groupId] == nullptr,
                        "rule-routing rule references an unknown local port group");
        const auto& group = *nodeRules.portGroups[groupId];
        ports.insert(ports.end(), group.begin(), group.end());
    }
    return InternPorts(std::move(ports));
}

UbRuleRoutingTable::ResolvedRule
UbRuleRoutingTable::ResolveRule(uint32_t currentNodeId,
                                const std::vector<uint32_t>& shortestPortGroups,
                                const std::vector<uint32_t>& nonShortestPortGroups)
{
    return ResolvedRule{
        ResolvePortGroups(currentNodeId, shortestPortGroups),
        ResolvePortGroups(currentNodeId, nonShortestPortGroups),
    };
}

uint64_t
UbRuleRoutingTable::MakeDestinationKey(uint32_t destinationNodeId, uint32_t destinationPortId)
{
    return (static_cast<uint64_t>(destinationNodeId) << 32) | destinationPortId;
}

uint64_t
UbRuleRoutingTable::MakeEndpointKey(uint32_t nodeId, uint32_t portId)
{
    return (static_cast<uint64_t>(nodeId) << 32) | portId;
}

void
UbRuleRoutingTable::IndexTopologyRule(IndexedTopologyRule& rule, uint32_t ruleId)
{
    std::set<std::vector<uint32_t>> coordinates;
    for (std::size_t index = 0; index < rule.nodes.size(); ++index)
    {
        const auto& node = rule.nodes[index];
        const std::size_t expectedCoordinates =
            rule.type == UbTopologyRuleType::DIMENSION          ? rule.shape.size()
            : rule.type == UbTopologyRuleType::DIRECT_SWITCH    ? 2
            : rule.type == UbTopologyRuleType::TWO_LEVEL_SWITCH ? 3
                                                                : 4;
        NS_ABORT_MSG_IF(node.coordinates.size() != expectedCoordinates,
                        "topology rule node has the wrong coordinate count");
        NS_ABORT_MSG_IF(!coordinates.insert(node.coordinates).second,
                        "topology rule coordinates must be unique");
        if (rule.type == UbTopologyRuleType::DIMENSION)
        {
            for (std::size_t dimension = 0; dimension < rule.shape.size(); ++dimension)
            {
                NS_ABORT_MSG_IF(node.coordinates[dimension] >= rule.shape[dimension],
                                "dimension topology coordinate exceeds its shape");
            }
        }
        else
        {
            const uint32_t role = node.coordinates[0];
            NS_ABORT_MSG_IF((node.isHost && role != 0) || (!node.isHost && role == 0),
                            "topology rule node role differs from its node type");
            NS_ABORT_MSG_IF(rule.type == UbTopologyRuleType::DIRECT_SWITCH && role > 1,
                            "direct-switch topology rule has an invalid role");
            NS_ABORT_MSG_IF(rule.type == UbTopologyRuleType::TWO_LEVEL_SWITCH && role > 2,
                            "two-level topology rule has an invalid role");
            NS_ABORT_MSG_IF(rule.type == UbTopologyRuleType::DRAGONFLY && role > 1,
                            "Dragonfly topology rule has an invalid role");
        }
        const auto [_, inserted] = rule.nodeIndex.emplace(node.nodeId, index);
        NS_ABORT_MSG_IF(!inserted, "topology rule contains a duplicate node");
        if (node.isHost)
        {
            rule.hostNodeIds.push_back(node.nodeId);
        }
        if (m_topologyRulesByNode.size() <= node.nodeId)
        {
            m_topologyRulesByNode.resize(node.nodeId + 1);
        }
        m_topologyRulesByNode[node.nodeId].push_back(ruleId);
    }

    if (rule.type != UbTopologyRuleType::DRAGONFLY)
    {
        return;
    }
    for (const auto& node : rule.nodes)
    {
        if (!node.isHost)
        {
            rule.attachedRouterByNode.emplace(node.nodeId, node.nodeId);
            continue;
        }
        const auto router =
            std::find_if(rule.nodes.begin(),
                         rule.nodes.end(),
                         [&node](const UbTopologyRuleNode& candidate) {
                             return !candidate.isHost && candidate.coordinates[0] == 1 &&
                                    candidate.coordinates[1] == node.coordinates[1] &&
                                    candidate.coordinates[2] == node.coordinates[2];
                         });
        NS_ABORT_MSG_IF(router == rule.nodes.end(),
                        "Dragonfly host coordinates do not identify an attached router");
        rule.attachedRouterByNode.emplace(node.nodeId, router->nodeId);
    }
}

const UbTopologyRuleNode*
UbRuleRoutingTable::FindTopologyNode(const IndexedTopologyRule& rule, uint32_t nodeId) const
{
    const auto position = rule.nodeIndex.find(nodeId);
    return position == rule.nodeIndex.end() ? nullptr : &rule.nodes[position->second];
}

bool
UbRuleRoutingTable::AreTopologyNeighbors(const IndexedTopologyRule& rule,
                                         uint32_t leftNodeId,
                                         uint32_t rightNodeId) const
{
    const auto* left = FindTopologyNode(rule, leftNodeId);
    const auto* right = FindTopologyNode(rule, rightNodeId);
    if (left == nullptr || right == nullptr)
    {
        return false;
    }
    return AreTopologyNeighbors(rule, *left, *right);
}

bool
UbRuleRoutingTable::AreTopologyNeighbors(const IndexedTopologyRule& rule,
                                         const UbTopologyRuleNode& left,
                                         const UbTopologyRuleNode& right) const
{
    if (left.nodeId == right.nodeId)
    {
        return false;
    }
    const auto& leftCoordinates = left.coordinates;
    const auto& rightCoordinates = right.coordinates;
    if (rule.type == UbTopologyRuleType::DIMENSION)
    {
        std::size_t changedDimension = rule.shape.size();
        for (std::size_t dimension = 0; dimension < rule.shape.size(); ++dimension)
        {
            if (leftCoordinates[dimension] == rightCoordinates[dimension])
            {
                continue;
            }
            if (changedDimension != rule.shape.size())
            {
                return false;
            }
            changedDimension = dimension;
        }
        if (changedDimension == rule.shape.size())
        {
            return false;
        }
        const uint32_t leftValue = leftCoordinates[changedDimension];
        const uint32_t rightValue = rightCoordinates[changedDimension];
        const uint32_t delta =
            leftValue > rightValue ? leftValue - rightValue : rightValue - leftValue;
        const auto connection = rule.connections[changedDimension];
        return connection == UbDimensionConnection::FULL_MESH || delta == 1 ||
               (connection == UbDimensionConnection::RING &&
                delta == rule.shape[changedDimension] - 1);
    }
    if (rule.type == UbTopologyRuleType::DIRECT_SWITCH)
    {
        return leftCoordinates[0] != rightCoordinates[0];
    }
    if (rule.type == UbTopologyRuleType::TWO_LEVEL_SWITCH)
    {
        const uint32_t leftRole = leftCoordinates[0];
        const uint32_t rightRole = rightCoordinates[0];
        if ((leftRole == 0 && rightRole == 1) || (leftRole == 1 && rightRole == 0))
        {
            const auto& host = leftRole == 0 ? leftCoordinates : rightCoordinates;
            const auto& leaf = leftRole == 1 ? leftCoordinates : rightCoordinates;
            return host[1] == leaf[1];
        }
        return (leftRole == 1 && rightRole == 2) || (leftRole == 2 && rightRole == 1);
    }

    const uint32_t leftRole = leftCoordinates[0];
    const uint32_t rightRole = rightCoordinates[0];
    if ((leftRole == 0 && rightRole == 1) || (leftRole == 1 && rightRole == 0))
    {
        const auto& host = leftRole == 0 ? leftCoordinates : rightCoordinates;
        const auto& router = leftRole == 1 ? leftCoordinates : rightCoordinates;
        return host[1] == router[1] && host[2] == router[2];
    }
    return leftRole == 1 && rightRole == 1;
}

bool
UbRuleRoutingTable::ArePhysicallyAdjacent(const IndexedTopologyRule& rule,
                                          uint32_t leftNodeId,
                                          uint32_t rightNodeId) const
{
    if (leftNodeId >= m_physicalAdjacency.size())
    {
        return false;
    }
    return std::any_of(m_physicalAdjacency[leftNodeId].begin(),
                       m_physicalAdjacency[leftNodeId].end(),
                       [&](const PhysicalNeighbor& neighbor) {
                           return neighbor.peerNodeId == rightNodeId &&
                                  AreTopologyNeighbors(rule, leftNodeId, rightNodeId);
                       });
}

uint32_t
UbRuleRoutingTable::RouterDistance(const IndexedTopologyRule& rule,
                                   uint32_t leftRouter,
                                   uint32_t rightRouter) const
{
    if (leftRouter == rightRouter)
    {
        return 0;
    }
    if (ArePhysicallyAdjacent(rule, leftRouter, rightRouter))
    {
        return 1;
    }
    if (leftRouter < m_physicalAdjacency.size())
    {
        for (const auto& neighbor : m_physicalAdjacency[leftRouter])
        {
            const auto* neighborNode = FindTopologyNode(rule, neighbor.peerNodeId);
            if (neighborNode != nullptr && !neighborNode->isHost &&
                AreTopologyNeighbors(rule, leftRouter, neighbor.peerNodeId) &&
                ArePhysicallyAdjacent(rule, neighbor.peerNodeId, rightRouter))
            {
                return 2;
            }
        }
    }
    // A verified classic Dragonfly has full-mesh groups and one direct link per group pair.
    return 3;
}

uint32_t
UbRuleRoutingTable::TopologyDistance(const IndexedTopologyRule& rule,
                                     uint32_t leftNodeId,
                                     uint32_t rightNodeId) const
{
    if (leftNodeId == rightNodeId)
    {
        return 0;
    }
    const auto* left = FindTopologyNode(rule, leftNodeId);
    const auto* right = FindTopologyNode(rule, rightNodeId);
    NS_ABORT_MSG_IF(left == nullptr || right == nullptr,
                    "topology distance requires both nodes in one rule");
    const auto& leftCoordinates = left->coordinates;
    const auto& rightCoordinates = right->coordinates;
    if (rule.type == UbTopologyRuleType::DIMENSION)
    {
        uint32_t distance = 0;
        for (std::size_t dimension = 0; dimension < rule.shape.size(); ++dimension)
        {
            const uint32_t leftValue = leftCoordinates[dimension];
            const uint32_t rightValue = rightCoordinates[dimension];
            const uint32_t delta =
                leftValue > rightValue ? leftValue - rightValue : rightValue - leftValue;
            if (rule.connections[dimension] == UbDimensionConnection::LINE)
            {
                distance += delta;
            }
            else if (rule.connections[dimension] == UbDimensionConnection::RING)
            {
                distance += std::min(delta, rule.shape[dimension] - delta);
            }
            else
            {
                distance += delta != 0;
            }
        }
        return distance;
    }
    if (rule.type == UbTopologyRuleType::DIRECT_SWITCH)
    {
        return leftCoordinates[0] == rightCoordinates[0] ? 2 : 1;
    }
    if (rule.type == UbTopologyRuleType::TWO_LEVEL_SWITCH)
    {
        const uint32_t leftRole = leftCoordinates[0];
        const uint32_t rightRole = rightCoordinates[0];
        auto attachedLeaf = [&](uint32_t hostNodeId) {
            NS_ABORT_MSG_IF(hostNodeId >= m_physicalAdjacency.size(),
                            "two-level topology host has no physical adjacency");
            const auto leaf = std::find_if(m_physicalAdjacency[hostNodeId].begin(),
                                           m_physicalAdjacency[hostNodeId].end(),
                                           [&](const PhysicalNeighbor& neighbor) {
                                               const auto* node =
                                                   FindTopologyNode(rule, neighbor.peerNodeId);
                                               return node != nullptr && node->coordinates[0] == 1;
                                           });
            NS_ABORT_MSG_IF(leaf == m_physicalAdjacency[hostNodeId].end(),
                            "two-level topology host has no attached leaf");
            return leaf->peerNodeId;
        };
        if (leftRole == 0 && rightRole == 0)
        {
            return attachedLeaf(leftNodeId) == attachedLeaf(rightNodeId) ? 2 : 4;
        }
        if (leftRole == 2 && rightRole == 2)
        {
            if (leftNodeId < m_physicalAdjacency.size())
            {
                for (const auto& neighbor : m_physicalAdjacency[leftNodeId])
                {
                    const auto* node = FindTopologyNode(rule, neighbor.peerNodeId);
                    if (node != nullptr && node->coordinates[0] == 1 &&
                        ArePhysicallyAdjacent(rule, neighbor.peerNodeId, rightNodeId))
                    {
                        return 2;
                    }
                }
            }
            return 4;
        }
        if ((leftRole == 0 && rightRole == 2) || (leftRole == 2 && rightRole == 0))
        {
            const uint32_t hostNodeId = leftRole == 0 ? leftNodeId : rightNodeId;
            const uint32_t upperNodeId = leftRole == 2 ? leftNodeId : rightNodeId;
            return ArePhysicallyAdjacent(rule, attachedLeaf(hostNodeId), upperNodeId) ? 2 : 4;
        }
        if ((leftRole == 1 && rightRole == 2) || (leftRole == 2 && rightRole == 1))
        {
            return ArePhysicallyAdjacent(rule, leftNodeId, rightNodeId) ? 1 : 3;
        }
        if (leftRole == 1 && rightRole == 1)
        {
            return 2;
        }
        const uint32_t hostNodeId = leftRole == 0 ? leftNodeId : rightNodeId;
        const uint32_t leafNodeId = leftRole == 1 ? leftNodeId : rightNodeId;
        return attachedLeaf(hostNodeId) == leafNodeId ? 1 : 3;
    }

    const uint32_t leftRouter = rule.attachedRouterByNode.at(leftNodeId);
    const uint32_t rightRouter = rule.attachedRouterByNode.at(rightNodeId);
    return static_cast<uint32_t>(left->isHost) + RouterDistance(rule, leftRouter, rightRouter) +
           static_cast<uint32_t>(right->isHost);
}

void
UbRuleRoutingTable::PrepareCompressedDistanceGraph()
{
    m_compressedTransitions.clear();
    m_distanceResidualAdjacency.clear();
    m_transitionsByNode.clear();
    m_useCompressedDistanceGraph = false;
    m_compressionSnapshot = {};

    if (m_topologyRules.empty())
    {
        return;
    }
    for (const auto& rule : m_topologyRules)
    {
        // Legacy direct-API rules carry no ownership proof.  They must keep the
        // complete physical BFS rather than inheriting unverified structure.
        if (!rule.hasPhysicalLinkOwnership)
        {
            return;
        }
    }

    struct Candidate
    {
        std::vector<uint32_t> members;
        std::vector<uint32_t> targets;
        bool symmetric{false};
    };

    std::vector<Candidate> candidates;
    std::set<std::tuple<std::vector<uint32_t>, std::vector<uint32_t>, bool>> seen;

    auto addCandidate =
        [&](std::vector<uint32_t> members, std::vector<uint32_t> targets, bool symmetric) {
            std::sort(members.begin(), members.end());
            members.erase(std::unique(members.begin(), members.end()), members.end());
            std::sort(targets.begin(), targets.end());
            targets.erase(std::unique(targets.begin(), targets.end()), targets.end());
            if (members.empty() || targets.empty())
            {
                return;
            }
            const std::uint64_t directedEdges =
                symmetric ? static_cast<std::uint64_t>(members.size()) * (members.size() - 1)
                          : static_cast<std::uint64_t>(members.size()) * targets.size();
            // Membership + targets must be strictly cheaper than the directed
            // simple adjacency it replaces; allow a small fixed bookkeeping cost.
            if (directedEdges <= members.size() + targets.size() + 4)
            {
                return;
            }
            if (!seen.emplace(members, targets, symmetric).second)
            {
                return;
            }
            candidates.push_back(Candidate{std::move(members), std::move(targets), symmetric});
        };

    auto pairKey = [](uint32_t left, uint32_t right) {
        const uint32_t first = std::min(left, right);
        const uint32_t second = std::max(left, right);
        return (static_cast<uint64_t>(first) << 32) | second;
    };
    auto directedKey = [](uint32_t source, uint32_t target) {
        return (static_cast<uint64_t>(source) << 32) | target;
    };

    for (const auto& rule : m_topologyRules)
    {
        std::unordered_set<uint64_t> ownedPairs;
        std::unordered_map<uint32_t, std::unordered_set<uint32_t>> ownedNeighbors;
        for (uint32_t linkId : rule.physicalLinkIds)
        {
            const auto link = m_linkById.find(linkId);
            if (link == m_linkById.end())
            {
                continue;
            }
            const uint32_t left = link->second.node1;
            const uint32_t right = link->second.node2;
            if (left == right)
            {
                continue;
            }
            ownedPairs.insert(pairKey(left, right));
            ownedNeighbors[left].insert(right);
            ownedNeighbors[right].insert(left);
        }

        if (rule.type == UbTopologyRuleType::DIMENSION)
        {
            for (std::size_t dimension = 0; dimension < rule.shape.size(); ++dimension)
            {
                if (rule.connections[dimension] != UbDimensionConnection::FULL_MESH)
                {
                    continue;
                }
                std::map<std::vector<uint32_t>, std::vector<uint32_t>> fibers;
                for (const auto& node : rule.nodes)
                {
                    std::vector<uint32_t> key = node.coordinates;
                    key.erase(key.begin() + dimension);
                    fibers[key].push_back(node.nodeId);
                }
                for (auto& [key, members] : fibers)
                {
                    if (members.size() != rule.shape[dimension])
                    {
                        continue;
                    }
                    std::set<uint32_t> values;
                    for (uint32_t nodeId : members)
                    {
                        const auto node = rule.nodeIndex.find(nodeId);
                        if (node == rule.nodeIndex.end())
                        {
                            values.clear();
                            break;
                        }
                        values.insert(rule.nodes[node->second].coordinates[dimension]);
                    }
                    if (values.size() != rule.shape[dimension])
                    {
                        continue;
                    }
                    bool complete = true;
                    for (std::size_t left = 0; left < members.size() && complete; ++left)
                    {
                        for (std::size_t right = left + 1; right < members.size(); ++right)
                        {
                            if (ownedPairs.find(pairKey(members[left], members[right])) ==
                                ownedPairs.end())
                            {
                                complete = false;
                                break;
                            }
                        }
                    }
                    if (complete)
                    {
                        addCandidate(members, members, true);
                    }
                }
            }
        }
        else if (rule.type == UbTopologyRuleType::DIRECT_SWITCH)
        {
            std::vector<uint32_t> first;
            std::vector<uint32_t> second;
            for (const auto& node : rule.nodes)
            {
                if (node.coordinates.empty())
                {
                    continue;
                }
                (node.coordinates[0] == 0 ? first : second).push_back(node.nodeId);
            }
            bool complete = !first.empty() && !second.empty();
            for (uint32_t left : first)
            {
                for (uint32_t right : second)
                {
                    if (ownedPairs.find(pairKey(left, right)) == ownedPairs.end())
                    {
                        complete = false;
                        break;
                    }
                }
                if (!complete)
                {
                    break;
                }
            }
            if (complete)
            {
                addCandidate(first, second, false);
                addCandidate(second, first, false);
            }
        }
        else if (rule.type == UbTopologyRuleType::TWO_LEVEL_SWITCH)
        {
            auto role = [&rule](uint32_t nodeId) {
                const auto position = rule.nodeIndex.find(nodeId);
                return position == rule.nodeIndex.end()
                           ? std::numeric_limits<uint32_t>::max()
                           : rule.nodes[position->second].coordinates[0];
            };
            std::map<std::vector<uint32_t>, std::vector<uint32_t>> lowerGroups;
            for (const auto& node : rule.nodes)
            {
                if (node.coordinates.empty() || node.coordinates[0] != 1)
                {
                    continue;
                }
                std::vector<uint32_t> peers;
                for (uint32_t peer : ownedNeighbors[node.nodeId])
                {
                    if (role(peer) == 2)
                    {
                        peers.push_back(peer);
                    }
                }
                if (!peers.empty())
                {
                    std::sort(peers.begin(), peers.end());
                    lowerGroups[peers].push_back(node.nodeId);
                }
            }
            for (auto& [targets, members] : lowerGroups)
            {
                bool complete = true;
                for (uint32_t member : members)
                {
                    for (uint32_t target : targets)
                    {
                        if (ownedPairs.find(pairKey(member, target)) == ownedPairs.end())
                        {
                            complete = false;
                            break;
                        }
                    }
                    if (!complete)
                    {
                        break;
                    }
                }
                if (complete)
                {
                    addCandidate(members, targets, false);
                }
            }

            std::map<std::vector<uint32_t>, std::vector<uint32_t>> upperGroups;
            for (const auto& node : rule.nodes)
            {
                if (node.coordinates.empty() || node.coordinates[0] != 2)
                {
                    continue;
                }
                std::vector<uint32_t> peers;
                for (uint32_t peer : ownedNeighbors[node.nodeId])
                {
                    if (role(peer) == 1)
                    {
                        peers.push_back(peer);
                    }
                }
                if (!peers.empty())
                {
                    std::sort(peers.begin(), peers.end());
                    upperGroups[peers].push_back(node.nodeId);
                }
            }
            for (auto& [targets, members] : upperGroups)
            {
                bool complete = true;
                for (uint32_t member : members)
                {
                    for (uint32_t target : targets)
                    {
                        if (ownedPairs.find(pairKey(member, target)) == ownedPairs.end())
                        {
                            complete = false;
                            break;
                        }
                    }
                    if (!complete)
                    {
                        break;
                    }
                }
                if (complete)
                {
                    addCandidate(members, targets, false);
                }
            }
        }
    }

    if (candidates.empty())
    {
        return;
    }

    std::unordered_set<uint64_t> directedCoverage;
    std::unordered_set<uint64_t> symmetricCoverage;
    std::size_t membershipEntries = 0;
    std::size_t targetEntries = 0;
    std::size_t replacedDirectedEdges = 0;
    for (auto& candidate : candidates)
    {
        CompressedDistanceTransition transition;
        transition.members = std::move(candidate.members);
        transition.targets = std::move(candidate.targets);
        transition.symmetric = candidate.symmetric;
        for (uint32_t member : transition.members)
        {
            for (uint32_t target : transition.targets)
            {
                if (member == target)
                {
                    continue;
                }
                if (transition.symmetric)
                {
                    symmetricCoverage.insert(pairKey(member, target));
                }
                else
                {
                    directedCoverage.insert(directedKey(member, target));
                }
            }
        }
        if (transition.symmetric)
        {
            replacedDirectedEdges += transition.members.size() * (transition.members.size() - 1);
        }
        else
        {
            replacedDirectedEdges += transition.members.size() * transition.targets.size();
        }
        membershipEntries += transition.members.size();
        targetEntries += transition.targets.size();
        m_compressedTransitions.push_back(std::move(transition));
    }

    m_transitionsByNode.assign(m_physicalAdjacency.size(), {});
    for (uint32_t transitionId = 0; transitionId < m_compressedTransitions.size(); ++transitionId)
    {
        for (uint32_t member : m_compressedTransitions[transitionId].members)
        {
            if (member < m_transitionsByNode.size())
            {
                m_transitionsByNode[member].push_back(transitionId);
            }
        }
    }

    m_distanceResidualAdjacency.assign(m_physicalAdjacency.size(), {});
    std::size_t residualEdges = 0;
    for (uint32_t node = 0; node < m_physicalAdjacency.size(); ++node)
    {
        for (const auto& neighbor : m_physicalAdjacency[node])
        {
            if (node >= neighbor.peerNodeId)
            {
                continue;
            }
            const uint32_t first = std::min(node, neighbor.peerNodeId);
            const uint32_t second = std::max(node, neighbor.peerNodeId);
            const bool symmetric = symmetricCoverage.contains(pairKey(first, second));
            const bool forward = directedCoverage.contains(directedKey(first, second));
            const bool backward = directedCoverage.contains(directedKey(second, first));
            if (!symmetric && (!forward || !backward))
            {
                m_distanceResidualAdjacency[first].push_back(second);
                m_distanceResidualAdjacency[second].push_back(first);
                ++residualEdges;
            }
        }
    }
    for (auto& neighbors : m_distanceResidualAdjacency)
    {
        std::sort(neighbors.begin(), neighbors.end());
        neighbors.erase(std::unique(neighbors.begin(), neighbors.end()), neighbors.end());
    }

    m_useCompressedDistanceGraph = true;
    m_compressionSnapshot.transitions = m_compressedTransitions.size();
    m_compressionSnapshot.membershipEntries = membershipEntries;
    m_compressionSnapshot.targetEntries = targetEntries;
    m_compressionSnapshot.residualEdges = residualEdges;
    m_compressionSnapshot.replacedDirectedEdges = replacedDirectedEdges;
}

UbDistanceRow
UbRuleRoutingTable::ComputeDistanceRow(uint32_t sourceNodeId) const
{
    const uint32_t nodeCount = m_physicalAdjacency.size();
    UbDistanceRow distances(nodeCount, std::numeric_limits<uint32_t>::max());
    std::queue<uint32_t> pending;
    distances[sourceNodeId] = 0;
    pending.push(sourceNodeId);

    if (!m_useCompressedDistanceGraph)
    {
        while (!pending.empty())
        {
            const uint32_t current = pending.front();
            pending.pop();
            for (const auto& neighbor : m_physicalAdjacency[current])
            {
                if (distances[neighbor.peerNodeId] != std::numeric_limits<uint32_t>::max())
                {
                    continue;
                }
                distances[neighbor.peerNodeId] = distances[current] + 1;
                pending.push(neighbor.peerNodeId);
            }
        }
        return distances;
    }

    std::vector<uint8_t> activated(m_compressedTransitions.size(), 0);
    while (!pending.empty())
    {
        const uint32_t current = pending.front();
        pending.pop();
        for (uint32_t neighbor : m_distanceResidualAdjacency[current])
        {
            if (distances[neighbor] != std::numeric_limits<uint32_t>::max())
            {
                continue;
            }
            distances[neighbor] = distances[current] + 1;
            pending.push(neighbor);
        }
        for (uint32_t transitionId : m_transitionsByNode[current])
        {
            if (activated[transitionId] != 0)
            {
                continue;
            }
            activated[transitionId] = 1;
            const uint32_t nextDistance = distances[current] + 1;
            for (uint32_t target : m_compressedTransitions[transitionId].targets)
            {
                if (nextDistance < distances[target])
                {
                    distances[target] = nextDistance;
                    pending.push(target);
                }
            }
        }
    }
    return distances;
}

UbRuleRoutingCompressionSnapshot
UbRuleRoutingTable::CompressionSnapshot() const
{
    return m_compressionSnapshot;
}

const UbDistanceRow*
UbRuleRoutingTable::LookupContext::DistanceRow(uint32_t sourceNodeId)
{
    for (std::size_t index = 0; index < distanceCount; ++index)
    {
        if (distances[index].key == sourceNodeId)
        {
            return distances[index].handle.Get();
        }
    }
    for (const auto& entry : distanceOverflow)
    {
        if (entry.key == sourceNodeId)
        {
            return entry.handle.Get();
        }
    }

    // Never enter ComputeDistanceRow for an out-of-range node or before a
    // prepared cache exists.
    if (sourceNodeId >= table.m_physicalAdjacency.size() ||
        table.m_topologyDistanceCache == nullptr)
    {
        return nullptr;
    }
    auto handle = table.m_topologyDistanceCache->Acquire(sourceNodeId, [this, sourceNodeId]() {
        return table.ComputeDistanceRow(sourceNodeId);
    });
    if (!handle)
    {
        return nullptr;
    }
    const UbDistanceRow* row = handle.Get();

    DistanceEntry entry{sourceNodeId, std::move(handle)};
    if (distanceCount < distances.size())
    {
        distances[distanceCount++] = std::move(entry);
    }
    else
    {
        distanceOverflow.push_back(std::move(entry));
    }
    return row;
}

uint32_t
UbRuleRoutingTable::GlobalTopologyDistance(LookupContext& context,
                                           uint32_t leftNodeId,
                                           uint32_t rightNodeId) const
{
    if (leftNodeId >= m_physicalAdjacency.size() || rightNodeId >= m_physicalAdjacency.size())
    {
        return std::numeric_limits<uint32_t>::max();
    }
    const UbDistanceRow* distances = context.DistanceRow(leftNodeId);
    if (distances == nullptr || rightNodeId >= distances->size())
    {
        return std::numeric_limits<uint32_t>::max();
    }
    return (*distances)[rightNodeId];
}

const UbUpstreamRow*
UbRuleRoutingTable::LookupContext::UpstreamRow(uint32_t destinationNodeId,
                                               const UbDistanceRow* destinationRow)
{
    for (std::size_t index = 0; index < upstreamCount; ++index)
    {
        if (upstreams[index].key == destinationNodeId)
        {
            return upstreams[index].handle.Get();
        }
    }
    for (const auto& entry : upstreamOverflow)
    {
        if (entry.key == destinationNodeId)
        {
            return entry.handle.Get();
        }
    }

    if (destinationRow == nullptr || destinationNodeId >= table.m_physicalAdjacency.size() ||
        table.m_upstreamSourceCache == nullptr)
    {
        return nullptr;
    }
    auto handle = table.m_upstreamSourceCache->Acquire(destinationNodeId, [this, destinationRow]() {
        UbUpstreamRow hasUpstreamSource(destinationRow->size(), 0);
        std::queue<uint32_t> pending;
        for (uint32_t hostNodeId : table.m_sourceHostNodeIds)
        {
            if (hostNodeId >= destinationRow->size() ||
                (*destinationRow)[hostNodeId] == std::numeric_limits<uint32_t>::max() ||
                hasUpstreamSource[hostNodeId] != 0)
            {
                continue;
            }
            hasUpstreamSource[hostNodeId] = 1;
            pending.push(hostNodeId);
        }

        // Propagate host reachability along the shortest-path DAG toward the destination.
        while (!pending.empty())
        {
            const uint32_t nodeId = pending.front();
            pending.pop();
            if (nodeId >= table.m_physicalAdjacency.size())
            {
                continue;
            }
            for (const auto& neighbor : table.m_physicalAdjacency[nodeId])
            {
                if (neighbor.peerNodeId >= destinationRow->size() ||
                    (*destinationRow)[neighbor.peerNodeId] + 1 != (*destinationRow)[nodeId] ||
                    hasUpstreamSource[neighbor.peerNodeId] != 0)
                {
                    continue;
                }
                hasUpstreamSource[neighbor.peerNodeId] = 1;
                pending.push(neighbor.peerNodeId);
            }
        }
        return hasUpstreamSource;
    });
    if (!handle)
    {
        return nullptr;
    }
    const UbUpstreamRow* row = handle.Get();

    UpstreamEntry entry{destinationNodeId, std::move(handle)};
    if (upstreamCount < upstreams.size())
    {
        upstreams[upstreamCount++] = std::move(entry);
    }
    else
    {
        upstreamOverflow.push_back(std::move(entry));
    }
    return row;
}

bool
UbRuleRoutingTable::HasUpstreamSource(LookupContext& context,
                                      uint32_t currentNodeId,
                                      uint32_t destinationNodeId,
                                      const UbDistanceRow* destinationRow) const
{
    if (currentNodeId >= m_physicalAdjacency.size() ||
        destinationNodeId >= m_physicalAdjacency.size() || destinationRow == nullptr ||
        m_upstreamSourceCache == nullptr)
    {
        return false;
    }
    if (currentNodeId >= destinationRow->size() ||
        (*destinationRow)[currentNodeId] == std::numeric_limits<uint32_t>::max())
    {
        return false;
    }
    const UbUpstreamRow* row = context.UpstreamRow(destinationNodeId, destinationRow);
    return row != nullptr && currentNodeId < row->size() && (*row)[currentNodeId] != 0;
}

UbRuleRoutingCacheSnapshot
UbRuleRoutingTable::DistanceCacheSnapshot() const
{
    return m_topologyDistanceCache == nullptr ? UbRuleRoutingCacheSnapshot{}
                                              : m_topologyDistanceCache->Snapshot();
}

UbRuleRoutingCacheSnapshot
UbRuleRoutingTable::UpstreamCacheSnapshot() const
{
    return m_upstreamSourceCache == nullptr ? UbRuleRoutingCacheSnapshot{}
                                            : m_upstreamSourceCache->Snapshot();
}

const UbRuleRoutingTable::ResolvedRule*
UbRuleRoutingTable::FindExactRule(uint32_t currentNodeId,
                                  uint32_t destinationNodeId,
                                  uint32_t destinationPortId) const
{
    if (currentNodeId >= m_nodeRules.size() || m_nodeRules[currentNodeId] == nullptr)
    {
        return nullptr;
    }
    const NodeRules& nodeRules = *m_nodeRules[currentNodeId];
    auto exact =
        nodeRules.exactRules.find(MakeDestinationKey(destinationNodeId, destinationPortId));
    if (exact != nodeRules.exactRules.end())
    {
        return &exact->second;
    }
    return FindRangeRule(nodeRules, destinationNodeId, destinationPortId);
}

const UbRuleRoutingTable::ResolvedRule*
UbRuleRoutingTable::FindRule(uint32_t currentNodeId,
                             uint32_t destinationNodeId,
                             uint32_t destinationPortId) const
{
    const ResolvedRule* exact = FindExactRule(currentNodeId, destinationNodeId, destinationPortId);
    if (exact != nullptr)
    {
        return exact;
    }

    if (currentNodeId >= m_nodeRules.size() || m_nodeRules[currentNodeId] == nullptr)
    {
        return nullptr;
    }
    const NodeRules& nodeRules = *m_nodeRules[currentNodeId];
    if (destinationPortId != UbRuleDestination::ANY_PORT)
    {
        const auto wildcard = nodeRules.exactRules.find(
            MakeDestinationKey(destinationNodeId, UbRuleDestination::ANY_PORT));
        if (wildcard != nodeRules.exactRules.end())
        {
            return &wildcard->second;
        }
    }

    const ResolvedRule* range = FindRangeRule(nodeRules, destinationNodeId, destinationPortId);
    if (range == nullptr && destinationPortId != UbRuleDestination::ANY_PORT)
    {
        range = FindRangeRule(nodeRules, destinationNodeId, UbRuleDestination::ANY_PORT);
    }
    return range;
}

const UbRuleRoutingTable::ResolvedRule*
UbRuleRoutingTable::FindRangeRule(const NodeRules& nodeRules,
                                  uint32_t destinationNodeId,
                                  uint32_t destinationPortId)
{
    const auto rangesByPort = nodeRules.rangeRulesByPort.find(destinationPortId);
    if (rangesByPort == nodeRules.rangeRulesByPort.end())
    {
        return nullptr;
    }
    const auto& ranges = rangesByPort->second;
    auto position = std::upper_bound(ranges.begin(),
                                     ranges.end(),
                                     destinationNodeId,
                                     [](uint32_t nodeId, const ResolvedRangeRule& entry) {
                                         return nodeId < entry.destinationStartNodeId;
                                     });
    if (position == ranges.begin())
    {
        return nullptr;
    }
    --position;
    return destinationNodeId <= position->destinationEndNodeId ? &position->candidates : nullptr;
}

bool
UbRuleRoutingTable::TryLookupTopologyPort(LookupContext& context,
                                          uint32_t currentNodeId,
                                          uint32_t destinationNodeId,
                                          uint32_t destinationPortId,
                                          std::vector<uint16_t>& shortestPorts) const
{
    if (m_topologyNextHopIndex != nullptr &&
        m_topologyNextHopIndex->TryLookupPort(context,
                                              currentNodeId,
                                              destinationNodeId,
                                              destinationPortId,
                                              shortestPorts))
    {
        return true;
    }
    shortestPorts.clear();
    return TryLookupTopologyPortReference(context,
                                          currentNodeId,
                                          destinationNodeId,
                                          destinationPortId,
                                          shortestPorts);
}

bool
UbRuleRoutingTable::TryLookupTopologyPortReference(LookupContext& context,
                                                   uint32_t currentNodeId,
                                                   uint32_t destinationNodeId,
                                                   uint32_t destinationPortId,
                                                   std::vector<uint16_t>& shortestPorts) const
{
    if (destinationNodeId >= m_topologyRulesByNode.size() ||
        m_topologyRulesByNode[destinationNodeId].empty())
    {
        return false;
    }
    const auto finalLink =
        m_linkByEndpoint.find(MakeEndpointKey(destinationNodeId, destinationPortId));
    if (finalLink == m_linkByEndpoint.end())
    {
        return false;
    }
    const uint32_t predecessorNodeId = finalLink->second.peerNodeId;
    const uint16_t predecessorPort = finalLink->second.peerPort;
    const auto* distances = context.DistanceRow(predecessorNodeId);
    const auto* destinationDistances = context.DistanceRow(destinationNodeId);
    if (distances == nullptr || destinationDistances == nullptr ||
        currentNodeId >= distances->size() || currentNodeId >= destinationDistances->size() ||
        (*distances)[currentNodeId] == std::numeric_limits<uint32_t>::max())
    {
        return false;
    }
    if ((*distances)[currentNodeId] + 1 != (*destinationDistances)[currentNodeId])
    {
        return false;
    }
    if (!HasUpstreamSource(context, currentNodeId, destinationNodeId, destinationDistances))
    {
        return false;
    }
    if (currentNodeId == predecessorNodeId)
    {
        shortestPorts.push_back(predecessorPort);
    }
    else if (currentNodeId < m_physicalAdjacency.size())
    {
        for (const auto& neighbor : m_physicalAdjacency[currentNodeId])
        {
            if (neighbor.peerNodeId < distances->size() &&
                (*distances)[neighbor.peerNodeId] + 1 == (*distances)[currentNodeId])
            {
                shortestPorts.push_back(neighbor.localPort);
            }
        }
    }
    NormalizePorts(shortestPorts);
    return !shortestPorts.empty();
}

bool
UbRuleRoutingTable::TryLookupTopology(LookupContext& context,
                                      uint32_t currentNodeId,
                                      uint32_t destinationNodeId,
                                      uint32_t destinationPortId,
                                      std::vector<uint16_t>& shortestPorts) const
{
    shortestPorts.clear();
    if (m_topologyRules.empty() || currentNodeId == destinationNodeId)
    {
        return false;
    }
    if (destinationPortId != UbRuleDestination::ANY_PORT)
    {
        return TryLookupTopologyPort(context,
                                     currentNodeId,
                                     destinationNodeId,
                                     destinationPortId,
                                     shortestPorts);
    }
    if (m_topologyNextHopIndex != nullptr &&
        m_topologyNextHopIndex->TryLookupNode(context,
                                              currentNodeId,
                                              destinationNodeId,
                                              shortestPorts))
    {
        return true;
    }
    shortestPorts.clear();
    return TryLookupTopologyReference(context,
                                      currentNodeId,
                                      destinationNodeId,
                                      destinationPortId,
                                      shortestPorts);
}

bool
UbRuleRoutingTable::TryLookupTopologyReference(LookupContext& context,
                                               uint32_t currentNodeId,
                                               uint32_t destinationNodeId,
                                               uint32_t destinationPortId,
                                               std::vector<uint16_t>& shortestPorts) const
{
    shortestPorts.clear();
    if (m_topologyRules.empty() || currentNodeId == destinationNodeId)
    {
        return false;
    }
    if (destinationPortId != UbRuleDestination::ANY_PORT)
    {
        return TryLookupTopologyPortReference(context,
                                              currentNodeId,
                                              destinationNodeId,
                                              destinationPortId,
                                              shortestPorts);
    }
    if (destinationNodeId >= m_physicalAdjacency.size() ||
        destinationNodeId >= m_topologyRulesByNode.size() ||
        m_topologyRulesByNode[destinationNodeId].empty() ||
        GlobalTopologyDistance(context, currentNodeId, destinationNodeId) ==
            std::numeric_limits<uint32_t>::max())
    {
        return false;
    }

    bool handled = false;
    std::vector<uint16_t> ports;
    for (const auto& link : m_physicalAdjacency[destinationNodeId])
    {
        ports.clear();
        if (TryLookupTopologyPortReference(context,
                                           currentNodeId,
                                           destinationNodeId,
                                           link.localPort,
                                           ports))
        {
            shortestPorts.insert(shortestPorts.end(), ports.begin(), ports.end());
            handled = true;
        }
    }
    NormalizePorts(shortestPorts);
    return handled && !shortestPorts.empty();
}

bool
UbRuleRoutingTable::TryLookup(uint32_t currentNodeId,
                              uint32_t destinationNodeId,
                              uint32_t destinationPortId,
                              std::vector<uint16_t>& shortestPorts,
                              std::vector<uint16_t>& nonShortestPorts) const
{
    std::optional<LookupContext> context;
    return TryLookupInternal(context,
                             currentNodeId,
                             destinationNodeId,
                             destinationPortId,
                             shortestPorts,
                             nonShortestPorts);
}

bool
UbRuleRoutingTable::TryLookupInternal(std::optional<LookupContext>& context,
                                      uint32_t currentNodeId,
                                      uint32_t destinationNodeId,
                                      uint32_t destinationPortId,
                                      std::vector<uint16_t>& shortestPorts,
                                      std::vector<uint16_t>& nonShortestPorts) const
{
    shortestPorts.clear();
    nonShortestPorts.clear();
    const ResolvedRule* rule = FindRule(currentNodeId, destinationNodeId, destinationPortId);
    if (rule == nullptr)
    {
        LookupContext& lookup = context.has_value() ? *context : context.emplace(*this);
        return TryLookupTopology(lookup,
                                 currentNodeId,
                                 destinationNodeId,
                                 destinationPortId,
                                 shortestPorts);
    }

    if (rule->shortestPorts != nullptr)
    {
        shortestPorts = *rule->shortestPorts;
    }
    if (rule->nonShortestPorts != nullptr)
    {
        nonShortestPorts = *rule->nonShortestPorts;
    }
    return true;
}

bool
UbRuleRoutingTable::TryLookupExact(uint32_t currentNodeId,
                                   uint32_t destinationNodeId,
                                   uint32_t destinationPortId,
                                   std::vector<uint16_t>& shortestPorts,
                                   std::vector<uint16_t>& nonShortestPorts) const
{
    std::optional<LookupContext> context;
    return TryLookupExactInternal(context,
                                  currentNodeId,
                                  destinationNodeId,
                                  destinationPortId,
                                  shortestPorts,
                                  nonShortestPorts);
}

bool
UbRuleRoutingTable::TryLookupExactInternal(std::optional<LookupContext>& context,
                                           uint32_t currentNodeId,
                                           uint32_t destinationNodeId,
                                           uint32_t destinationPortId,
                                           std::vector<uint16_t>& shortestPorts,
                                           std::vector<uint16_t>& nonShortestPorts) const
{
    shortestPorts.clear();
    nonShortestPorts.clear();
    const ResolvedRule* rule = FindExactRule(currentNodeId, destinationNodeId, destinationPortId);
    if (rule == nullptr)
    {
        LookupContext& lookup = context.has_value() ? *context : context.emplace(*this);
        return TryLookupTopology(lookup,
                                 currentNodeId,
                                 destinationNodeId,
                                 destinationPortId,
                                 shortestPorts);
    }

    if (rule->shortestPorts != nullptr)
    {
        shortestPorts = *rule->shortestPorts;
    }
    if (rule->nonShortestPorts != nullptr)
    {
        nonShortestPorts = *rule->nonShortestPorts;
    }
    return true;
}

bool
UbRuleRoutingTable::TryLookupWithPrimaryFallback(uint32_t currentNodeId,
                                                 uint32_t destinationNodeId,
                                                 uint32_t destinationPortId,
                                                 std::vector<uint16_t>& shortestPorts,
                                                 std::vector<uint16_t>& nonShortestPorts) const
{
    std::optional<LookupContext> context;
    return TryLookupWithPrimaryFallbackInternal(context,
                                                currentNodeId,
                                                destinationNodeId,
                                                destinationPortId,
                                                shortestPorts,
                                                nonShortestPorts);
}

bool
UbRuleRoutingTable::TryLookupWithPrimaryFallbackInternal(
    std::optional<LookupContext>& context,
    uint32_t currentNodeId,
    uint32_t destinationNodeId,
    uint32_t destinationPortId,
    std::vector<uint16_t>& shortestPorts,
    std::vector<uint16_t>& nonShortestPorts) const
{
    shortestPorts.clear();
    nonShortestPorts.clear();
    const ResolvedRule* rule = FindRule(currentNodeId, destinationNodeId, destinationPortId);
    if (destinationPortId == UbRuleDestination::ANY_PORT)
    {
        if (rule != nullptr)
        {
            if (rule->shortestPorts != nullptr)
            {
                shortestPorts = *rule->shortestPorts;
            }
            if (rule->nonShortestPorts != nullptr)
            {
                nonShortestPorts = *rule->nonShortestPorts;
            }
            return true;
        }
        if (currentNodeId < m_nodeRules.size() && m_nodeRules[currentNodeId] != nullptr)
        {
            return TryLookupPrimary(context,
                                    currentNodeId,
                                    destinationNodeId,
                                    shortestPorts,
                                    nonShortestPorts);
        }
        LookupContext& lookup = context.has_value() ? *context : context.emplace(*this);
        return TryLookupTopology(lookup,
                                 currentNodeId,
                                 destinationNodeId,
                                 destinationPortId,
                                 shortestPorts);
    }
    if (rule == nullptr)
    {
        LookupContext& lookup = context.has_value() ? *context : context.emplace(*this);
        if (TryLookupTopology(lookup,
                              currentNodeId,
                              destinationNodeId,
                              destinationPortId,
                              shortestPorts))
        {
            return true;
        }

        // Only an exact miss pays for primary fallback.  This mirrors the
        // table/index path without adding primary work to every topology hit.
        return TryLookupPrimary(context,
                                currentNodeId,
                                destinationNodeId,
                                shortestPorts,
                                nonShortestPorts);
    }
    if (rule->shortestPorts != nullptr)
    {
        shortestPorts = *rule->shortestPorts;
    }
    if (rule->nonShortestPorts != nullptr)
    {
        nonShortestPorts = *rule->nonShortestPorts;
    }
    if (!shortestPorts.empty() && !nonShortestPorts.empty())
    {
        return true;
    }

    std::vector<uint16_t> primaryShortestPorts;
    std::vector<uint16_t> primaryNonShortestPorts;
    if (!TryLookupPrimary(context,
                          currentNodeId,
                          destinationNodeId,
                          primaryShortestPorts,
                          primaryNonShortestPorts))
    {
        return true;
    }
    if (shortestPorts.empty())
    {
        shortestPorts = std::move(primaryShortestPorts);
    }
    if (nonShortestPorts.empty())
    {
        nonShortestPorts = std::move(primaryNonShortestPorts);
    }
    return true;
}

bool
UbRuleRoutingTable::TryLookupPrimary(std::optional<LookupContext>& context,
                                     uint32_t currentNodeId,
                                     uint32_t destinationNodeId,
                                     std::vector<uint16_t>& shortestPorts,
                                     std::vector<uint16_t>& nonShortestPorts) const
{
    shortestPorts.clear();
    nonShortestPorts.clear();
    if (destinationNodeId >= m_physicalAdjacency.size())
    {
        return false;
    }

    // Without static NodeRules every exact candidate at this current node is
    // topology-derived, and ANY_PORT is their exact union.  Reuse the existing
    // topology lookup instead of re-querying every physical destination port.
    // The guard is intentionally the same as the existing ANY rule branch.
    if (currentNodeId >= m_nodeRules.size() || m_nodeRules[currentNodeId] == nullptr)
    {
        LookupContext& lookup = context.has_value() ? *context : context.emplace(*this);
        return TryLookupTopology(lookup,
                                 currentNodeId,
                                 destinationNodeId,
                                 UbRuleDestination::ANY_PORT,
                                 shortestPorts);
    }

    bool handled = false;
    std::vector<uint16_t> portShortest;
    std::vector<uint16_t> portNonShortest;
    for (const auto& link : m_physicalAdjacency[destinationNodeId])
    {
        if (!TryLookupInternal(context,
                               currentNodeId,
                               destinationNodeId,
                               link.localPort,
                               portShortest,
                               portNonShortest))
        {
            continue;
        }
        shortestPorts.insert(shortestPorts.end(), portShortest.begin(), portShortest.end());
        nonShortestPorts.insert(nonShortestPorts.end(),
                                portNonShortest.begin(),
                                portNonShortest.end());
        handled = true;
    }
    NormalizePorts(shortestPorts);
    NormalizePorts(nonShortestPorts);
    return handled && (!shortestPorts.empty() || !nonShortestPorts.empty());
}

} // namespace ns3
