// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_RULE_ROUTING_H
#define UB_RULE_ROUTING_H

#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <limits>
#include <list>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <unordered_map>
#include <utility>
#include <vector>

namespace ns3
{

struct UbRuleDestination
{
    static constexpr uint32_t ANY_PORT = std::numeric_limits<uint32_t>::max();

    uint32_t nodeId;
    uint32_t portId{ANY_PORT};
};

struct UbPortGroup
{
    uint32_t nodeId;
    uint32_t groupId;
    std::vector<uint16_t> ports;
};

struct UbRoutingRule
{
    uint32_t currentNodeId;
    UbRuleDestination destination;
    std::vector<uint32_t> shortestPortGroups;
    std::vector<uint32_t> nonShortestPortGroups;
};

struct UbRoutingRangeRule
{
    uint32_t currentNodeId;
    uint32_t destinationStartNodeId;
    uint32_t destinationEndNodeId;
    uint32_t destinationPortId{UbRuleDestination::ANY_PORT};
    std::vector<uint32_t> shortestPortGroups;
    std::vector<uint32_t> nonShortestPortGroups;
};

enum class UbTopologyRuleType
{
    DIMENSION,
    DIRECT_SWITCH,
    TWO_LEVEL_SWITCH,
    DRAGONFLY,
};

enum class UbDimensionConnection
{
    LINE,
    RING,
    FULL_MESH,
};

struct UbTopologyRuleNode
{
    uint32_t nodeId;
    bool isHost;
    std::vector<uint32_t> coordinates;
};

struct UbTopologyRule
{
    UbTopologyRuleType type;
    std::vector<uint32_t> shape;
    std::vector<UbDimensionConnection> connections;
    std::vector<UbTopologyRuleNode> nodes;
    // Explicit physical link ownership is required for structured artifacts. Direct API users
    // that predate ownership leave this flag false; queries still use the complete physical graph.
    std::vector<uint32_t> physicalLinkIds;
    bool hasPhysicalLinkOwnership{false};
};

struct UbTopologyLink
{
    static constexpr uint32_t NO_LINK_ID = std::numeric_limits<uint32_t>::max();

    uint32_t node1;
    uint16_t port1;
    uint32_t node2;
    uint16_t port2;
    uint32_t linkId{NO_LINK_ID};
};

struct UbRuleRoutingCacheOptions
{
    // Admission-only cache: entries and actual row payload bytes cap the
    // rows accepted until cache destruction.  Rows beyond this budget are
    // computed privately for the requesting query; accepted rows are never
    // evicted.  The defaults keep a bounded 16 MiB resident payload budget.
    std::size_t distanceEntries{4096};
    std::size_t distanceBytes{8 << 20};
    std::size_t upstreamEntries{4096};
    std::size_t upstreamBytes{8 << 20};
    std::size_t inFlightEntries{8};
};

struct UbRuleRoutingCacheSnapshot
{
    std::size_t entries{0};
    std::size_t bytes{0};
    // Cold-path lookup counters only.  Hot direct-slot adoptions do not
    // synchronize a counter.
    std::size_t hits{0};
    std::size_t misses{0};
    // Admission-only caches never evict; retained for snapshot compatibility.
    std::size_t evictions{0};
    std::size_t inFlight{0};
    std::size_t maxInFlight{0};
    std::size_t privateComputations{0};
    // Direct-index slot metadata, separate from payload entries/bytes.
    std::size_t hotSlots{0};
    std::size_t hotSlotBytes{0};
};

struct UbRuleRoutingCompressionSnapshot
{
    std::size_t transitions{0};
    std::size_t membershipEntries{0};
    std::size_t targetEntries{0};
    std::size_t residualEdges{0};
    std::size_t replacedDirectedEdges{0};
};

using UbDistanceRow = std::vector<uint32_t>;
using UbUpstreamRow = std::vector<uint8_t>;
template <typename T>
using UbRowPtr = std::shared_ptr<const std::vector<T>>;

template <typename T>
class UbRuleRoutingRowCache;

// Compiles topology relationships into local output-port candidates without expanding routes for
// every current-node and destination pair.
class UbTopologyNextHopIndex;

class UbRuleRoutingTable
{
  public:
    UbRuleRoutingTable();
    explicit UbRuleRoutingTable(const UbRuleRoutingCacheOptions& cacheOptions);
    ~UbRuleRoutingTable();

    void AddPortGroup(const UbPortGroup& portGroup);
    void AddRule(const UbRoutingRule& rule);
    void AddRangeRule(const UbRoutingRangeRule& rule);
    void AddTopologyLink(const UbTopologyLink& link);
    void AddTopologyRule(const UbTopologyRule& rule);
    // Builds runtime indexes and releases data used only while adding rules.
    void PrepareForLookup();

    bool TryLookup(uint32_t currentNodeId,
                   uint32_t destinationNodeId,
                   uint32_t destinationPortId,
                   std::vector<uint16_t>& shortestPorts,
                   std::vector<uint16_t>& nonShortestPorts) const;
    bool TryLookupExact(uint32_t currentNodeId,
                        uint32_t destinationNodeId,
                        uint32_t destinationPortId,
                        std::vector<uint16_t>& shortestPorts,
                        std::vector<uint16_t>& nonShortestPorts) const;
    bool TryLookupWithPrimaryFallback(uint32_t currentNodeId,
                                      uint32_t destinationNodeId,
                                      uint32_t destinationPortId,
                                      std::vector<uint16_t>& shortestPorts,
                                      std::vector<uint16_t>& nonShortestPorts) const;
    UbRuleRoutingCacheSnapshot DistanceCacheSnapshot() const;
    UbRuleRoutingCacheSnapshot UpstreamCacheSnapshot() const;
    UbRuleRoutingCompressionSnapshot CompressionSnapshot() const;

  private:
    friend class UbTopologyNextHopIndex;

    using PortSet = std::shared_ptr<const std::vector<uint16_t>>;

    // Query-scope lease for the bounded row caches.  The definition lives in
    // the implementation so the private cache layout stays out of this header.
    struct LookupContext;

    struct ResolvedRule
    {
        PortSet shortestPorts;
        PortSet nonShortestPorts;
    };

    struct ResolvedRangeRule
    {
        uint32_t destinationStartNodeId;
        uint32_t destinationEndNodeId;
        ResolvedRule candidates;
    };

    struct NodeRules
    {
        std::vector<PortSet> portGroups;
        std::unordered_map<uint64_t, ResolvedRule> exactRules;
        std::unordered_map<uint32_t, std::vector<ResolvedRangeRule>> rangeRulesByPort;
    };

    struct PhysicalNeighbor
    {
        uint32_t peerNodeId;
        uint16_t localPort;
        uint16_t peerPort;
    };

    struct IndexedTopologyRule
    {
        UbTopologyRuleType type;
        std::vector<uint32_t> shape;
        std::vector<UbDimensionConnection> connections;
        std::vector<UbTopologyRuleNode> nodes;
        std::vector<uint32_t> physicalLinkIds;
        bool hasPhysicalLinkOwnership{false};
        std::unordered_map<uint32_t, std::size_t> nodeIndex;
        std::vector<uint32_t> hostNodeIds;
        std::unordered_map<uint32_t, uint32_t> attachedRouterByNode;
    };

    NodeRules& GetOrCreateNodeRules(uint32_t currentNodeId);
    PortSet InternPorts(std::vector<uint16_t> ports);
    PortSet ResolvePortGroups(uint32_t currentNodeId, const std::vector<uint32_t>& groupIds);
    ResolvedRule ResolveRule(uint32_t currentNodeId,
                             const std::vector<uint32_t>& shortestPortGroups,
                             const std::vector<uint32_t>& nonShortestPortGroups);
    const ResolvedRule* FindRule(uint32_t currentNodeId,
                                 uint32_t destinationNodeId,
                                 uint32_t destinationPortId) const;
    const ResolvedRule* FindExactRule(uint32_t currentNodeId,
                                      uint32_t destinationNodeId,
                                      uint32_t destinationPortId) const;
    static const ResolvedRule* FindRangeRule(const NodeRules& nodeRules,
                                             uint32_t destinationNodeId,
                                             uint32_t destinationPortId);
    static uint64_t MakeDestinationKey(uint32_t destinationNodeId, uint32_t destinationPortId);
    static uint64_t MakeEndpointKey(uint32_t nodeId, uint32_t portId);
    bool TryLookupInternal(std::optional<LookupContext>& context,
                           uint32_t currentNodeId,
                           uint32_t destinationNodeId,
                           uint32_t destinationPortId,
                           std::vector<uint16_t>& shortestPorts,
                           std::vector<uint16_t>& nonShortestPorts) const;
    bool TryLookupExactInternal(std::optional<LookupContext>& context,
                                uint32_t currentNodeId,
                                uint32_t destinationNodeId,
                                uint32_t destinationPortId,
                                std::vector<uint16_t>& shortestPorts,
                                std::vector<uint16_t>& nonShortestPorts) const;
    bool TryLookupWithPrimaryFallbackInternal(std::optional<LookupContext>& context,
                                              uint32_t currentNodeId,
                                              uint32_t destinationNodeId,
                                              uint32_t destinationPortId,
                                              std::vector<uint16_t>& shortestPorts,
                                              std::vector<uint16_t>& nonShortestPorts) const;
    bool TryLookupTopology(LookupContext& context,
                           uint32_t currentNodeId,
                           uint32_t destinationNodeId,
                           uint32_t destinationPortId,
                           std::vector<uint16_t>& shortestPorts) const;
    bool TryLookupTopologyPort(LookupContext& context,
                               uint32_t currentNodeId,
                               uint32_t destinationNodeId,
                               uint32_t destinationPortId,
                               std::vector<uint16_t>& shortestPorts) const;
    bool TryLookupTopologyReference(LookupContext& context,
                                    uint32_t currentNodeId,
                                    uint32_t destinationNodeId,
                                    uint32_t destinationPortId,
                                    std::vector<uint16_t>& shortestPorts) const;
    bool TryLookupTopologyPortReference(LookupContext& context,
                                        uint32_t currentNodeId,
                                        uint32_t destinationNodeId,
                                        uint32_t destinationPortId,
                                        std::vector<uint16_t>& shortestPorts) const;
    bool TryLookupPrimary(std::optional<LookupContext>& context,
                          uint32_t currentNodeId,
                          uint32_t destinationNodeId,
                          std::vector<uint16_t>& shortestPorts,
                          std::vector<uint16_t>& nonShortestPorts) const;
    const UbTopologyRuleNode* FindTopologyNode(const IndexedTopologyRule& rule,
                                               uint32_t nodeId) const;
    bool AreTopologyNeighbors(const IndexedTopologyRule& rule,
                              uint32_t leftNodeId,
                              uint32_t rightNodeId) const;
    bool AreTopologyNeighbors(const IndexedTopologyRule& rule,
                              const UbTopologyRuleNode& left,
                              const UbTopologyRuleNode& right) const;
    bool ArePhysicallyAdjacent(const IndexedTopologyRule& rule,
                               uint32_t leftNodeId,
                               uint32_t rightNodeId) const;
    uint32_t TopologyDistance(const IndexedTopologyRule& rule,
                              uint32_t leftNodeId,
                              uint32_t rightNodeId) const;
    uint32_t RouterDistance(const IndexedTopologyRule& rule,
                            uint32_t leftRouter,
                            uint32_t rightRouter) const;
    uint32_t GlobalTopologyDistance(LookupContext& context,
                                    uint32_t leftNodeId,
                                    uint32_t rightNodeId) const;
    bool HasUpstreamSource(LookupContext& context,
                           uint32_t currentNodeId,
                           uint32_t destinationNodeId,
                           const UbDistanceRow* destinationRow) const;
    void PrepareCompressedDistanceGraph();
    UbDistanceRow ComputeDistanceRow(uint32_t sourceNodeId) const;
    void IndexTopologyRule(IndexedTopologyRule& rule, uint32_t ruleId);
    void ValidateTopologyLinkOwnership();
    void BuildSourceHostNodeIds();
    void PrepareTopologyCaches();

    std::vector<std::unique_ptr<NodeRules>> m_nodeRules;
    std::map<std::vector<uint16_t>, PortSet> m_portSetPool;
    std::vector<std::vector<PhysicalNeighbor>> m_physicalAdjacency;
    const UbRuleRoutingCacheOptions m_cacheOptions;
    mutable std::unique_ptr<UbRuleRoutingRowCache<uint32_t>> m_topologyDistanceCache;
    mutable std::unique_ptr<UbRuleRoutingRowCache<uint8_t>> m_upstreamSourceCache;
    std::unordered_map<uint64_t, PhysicalNeighbor> m_linkByEndpoint;
    std::unordered_map<uint32_t, UbTopologyLink> m_linkById;

    struct CompressedDistanceTransition
    {
        std::vector<uint32_t> members;
        std::vector<uint32_t> targets;
        bool symmetric{false};
    };

    std::vector<CompressedDistanceTransition> m_compressedTransitions;
    std::vector<std::vector<uint32_t>> m_distanceResidualAdjacency;
    std::vector<std::vector<uint32_t>> m_transitionsByNode;
    bool m_useCompressedDistanceGraph{false};
    UbRuleRoutingCompressionSnapshot m_compressionSnapshot;
    std::vector<uint32_t> m_sourceHostNodeIds;
    std::vector<IndexedTopologyRule> m_topologyRules;
    std::vector<std::vector<uint32_t>> m_topologyRulesByNode;
    std::unique_ptr<UbTopologyNextHopIndex> m_topologyNextHopIndex;
    bool m_readyForLookup{false};
};

} // namespace ns3

#endif // UB_RULE_ROUTING_H
