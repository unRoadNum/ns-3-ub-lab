// SPDX-License-Identifier: GPL-2.0-only
#include "ub-trace-batch.h"

#include "ub-trace-protobuf.h"
#include "ub-trace-scalar-fields.h"

#include <algorithm>
#include <array>
#include <bit>
#include <limits>
#include <type_traits>
#include <unordered_map>
#ifdef UB_HAVE_PROTOBUF_TRACE
#include "ub-trace-batch.pb.h"
#include "ub-trace-queue-experiment.pb.h"
#endif

namespace utils
{
namespace
{
constexpr std::size_t kTargetBytes = 64 * 1024;
constexpr uint32_t kMaxRows = 1024;

// Original tags are checked against frozen schema1 in enabled builds. One list
// keeps native members, column tags and original-message fallback aligned.
#define PACKET_COLUMNS(OP)                                                                         \
    OP(taskId, task_id, TaskId, 3)                                                                 \
    OP(srcTpn, src_tpn, SrcTpn, 5)                                                                 \
    OP(dstTpn, dst_tpn, DstTpn, 6)                                                                 \
    OP(tpMsn, tp_msn, TpMsn, 7)                                                                    \
    OP(psn, psn, Psn, 8)                                                                           \
    OP(portId, port_id, PortId, 9)                                                                 \
    OP(srcNode, src_node, SrcNode, 10)                                                             \
    OP(dstNode, dst_node, DstNode, 11)                                                             \
    OP(srcEntity, src_entity, SrcEntity, 12)                                                       \
    OP(dstEntity, dst_entity, DstEntity, 13)                                                       \
    OP(vl, vl, Vl, 14)                                                                             \
    OP(taSsn, ta_ssn, TaSsn, 15)                                                                   \
    OP(outPort, out_port, OutPort, 16)                                                             \
    OP(payloadBytes, payload_bytes, PayloadBytes, 17)                                              \
    OP(taOpcode, ta_opcode, TaOpcode, 18)                                                          \
    OP(packetType, packet_type, PacketType, 19)                                                    \
    OP(peerType, peer_type, PeerType, 20)                                                          \
    OP(traversalNode, traversal_node, TraversalNode, 21)
#define PACKET_MEMBER(member, name, token, tag) &UbPacketTraceRecord::member,
constexpr std::array packetMembers{PACKET_COLUMNS(PACKET_MEMBER)};
#undef PACKET_MEMBER
#define PACKET_TAG(member, name, token, tag) tag,
constexpr std::array packetTags{PACKET_COLUMNS(PACKET_TAG)};
#undef PACKET_TAG
#ifdef UB_HAVE_PROTOBUF_TRACE
#define PACKET_CHECK(member, name, token, tag)                                                     \
    static_assert(openusim::trace::PacketRecord::k##token##FieldNumber == tag);
PACKET_COLUMNS(PACKET_CHECK)
#undef PACKET_CHECK
#endif

template <typename Function>
auto
WithRecord(UbTraceKind kind, const void* record, Function function)
{
    switch (kind)
    {
    case UbTraceKind::TASK:
        return function(*static_cast<const UbTaskTraceRecord*>(record));
    case UbTraceKind::PACKET:
        return function(*static_cast<const UbPacketTraceRecord*>(record));
    case UbTraceKind::ALL_PACKET:
        return function(*static_cast<const UbAllPacketTraceRecord*>(record));
    case UbTraceKind::TPG_PHASE:
        return function(*static_cast<const UbTpgPhaseTraceRecord*>(record));
    case UbTraceKind::PORT:
        return function(*static_cast<const UbPortTraceRecord*>(record));
    case UbTraceKind::QUEUE:
        return function(*static_cast<const UbQueueTraceRecord*>(record));
    default:
        return trace_detail::WithScalarKind(kind, [&](auto type) {
            using Storage = typename decltype(type)::type;
            using R = std::remove_cvref_t<decltype(trace_detail::OriginalScalarRecord(
                std::declval<const Storage&>()))>;
            return function(*static_cast<const R*>(record));
        });
    }
}

void
Varint(std::string& bytes, uint64_t value)
{
    while (value >= 128)
    {
        bytes.push_back(static_cast<char>((value & 127) | 128));
        value >>= 7;
    }
    bytes.push_back(static_cast<char>(value));
}

std::size_t
VarintSize(uint64_t value)
{
    std::size_t size = 1;
    while (value >= 128)
    {
        ++size;
        value >>= 7;
    }
    return size;
}

uint64_t
Zigzag(int64_t value)
{
    return (static_cast<uint64_t>(value) << 1) ^ (value < 0 ? UINT64_MAX : 0);
}

std::size_t
HeapBytes(const std::string& value)
{
    static const auto inlineCapacity = std::string{}.capacity();
    return value.capacity() > inlineCapacity ? value.capacity() + 1 : 0;
}

#ifdef UB_HAVE_PROTOBUF_TRACE
void
Scalar(std::string& bytes, unsigned field, uint64_t value)
{
    if (value)
    {
        Varint(bytes, uint64_t(field) << 3);
        Varint(bytes, value);
    }
}

void
Text(std::string& bytes, unsigned field, const std::string& values)
{
    Varint(bytes, (uint64_t(field) << 3) | 2);
    Varint(bytes, values.size());
    bytes += values;
}

void
Packed(std::string& bytes, unsigned field, const std::string& values)
{
    if (!values.empty())
    {
        Text(bytes, field, values);
    }
}
#endif

uint64_t
RawSize(const UbPortTraceRecord& row)
{
    return (row.timePs ? 1 + VarintSize(static_cast<uint64_t>(row.timePs)) : 0) + 1 +
           VarintSize(static_cast<uint32_t>(row.event)) +
           (row.portId ? 1 + VarintSize(row.portId) : 0) +
           (row.packetSizeBytes ? 1 + VarintSize(row.packetSizeBytes) : 0);
}

uint64_t
RawSize(const UbTaskTraceRecord& row)
{
    return (row.timePs ? 1 + VarintSize(static_cast<uint64_t>(row.timePs)) : 0) + 1 +
           VarintSize(row.event.size()) + row.event.size() +
           (row.taskId ? 1 + VarintSize(row.taskId) : 0) +
           (row.jettyNum ? 1 + VarintSize(*row.jettyNum) : 0) +
           (row.taSsn ? 1 + VarintSize(*row.taSsn) : 0);
}

uint64_t
RawSize(const UbPacketTraceRecord& row)
{
    uint64_t size = (row.timePs ? 1 + VarintSize(static_cast<uint64_t>(row.timePs)) : 0) + 1 +
                    VarintSize(row.event.size()) + row.event.size() + 1 +
                    VarintSize(row.transport.size()) + row.transport.size();
    for (unsigned i = 0; i < packetMembers.size(); ++i)
    {
        if (const auto& value = row.*packetMembers[i]; value)
        {
            size += VarintSize(uint64_t(packetTags[i]) << 3) + VarintSize(*value);
        }
    }
    return size;
}

uint64_t
RawSize(const UbQueueTraceRecord& row)
{
    uint64_t size = (row.timePs ? 1 + VarintSize(static_cast<uint64_t>(row.timePs)) : 0) + 1 +
                    VarintSize(row.event.size()) + row.event.size() + 1 +
                    VarintSize(row.source.size()) + row.source.size() +
                    (row.portId ? 1 + VarintSize(row.portId) : 0);
    const auto optional = [&](const auto& value) {
        if (value)
        {
            size += 1 + VarintSize(*value);
        }
    };
    optional(row.inPort);
    optional(row.priority);
    optional(row.outPortVoqBytes);
    optional(row.egressBytes);
    optional(row.totalBytes);
    optional(row.ingressOccupancyBytes);
    return size;
}

uint64_t
NonzeroSize(uint64_t value)
{
    return value ? 1 + VarintSize(value) : 0;
}

template <typename Value>
constexpr bool IsOptional = false;
template <typename Value>
constexpr bool IsOptional<std::optional<Value>> = true;

template <typename Value>
uint64_t
IntegerBits(Value value)
{
    if constexpr (std::is_signed_v<Value>)
    {
        return Zigzag(value);
    }
    else
    {
        return static_cast<uint64_t>(value);
    }
}

template <typename Value>
uint64_t
ScalarValueSize(unsigned field, const Value& value, bool present)
{
    if constexpr (std::is_same_v<Value, std::string>)
    {
        return present || !value.empty() ? VarintSize((uint64_t(field) << 3) | 2) +
                                               VarintSize(value.size()) + value.size()
                                         : 0;
    }
    else if constexpr (std::is_same_v<Value, double>)
    {
        return std::bit_cast<uint64_t>(value) ? VarintSize((uint64_t(field) << 3) | 1) + 8 : 0;
    }
    else
    {
        const auto bits = IntegerBits(value);
        return present || bits ? VarintSize(uint64_t(field) << 3) + VarintSize(bits) : 0;
    }
}

template <typename Record>
    requires trace_detail::IsScalarRecord<Record>
uint64_t
RawSize(const Record& row)
{
    uint64_t size = NonzeroSize(static_cast<uint64_t>(trace_detail::ScalarTime(row)));
    trace_detail::VisitScalarFields(row, [&](unsigned field, const auto& value) {
        using V = std::decay_t<decltype(value)>;
        if constexpr (IsOptional<V>)
        {
            if (value)
            {
                size += ScalarValueSize(field, *value, true);
            }
        }
        else
        {
            size += ScalarValueSize(field, value, false);
        }
    });
    return size;
}

#ifdef UB_HAVE_PROTOBUF_TRACE
template <typename Value>
Value
ScalarValue(const openusim::trace::ScalarColumn& column, unsigned index)
{
    if constexpr (std::is_same_v<Value, std::string>)
    {
        return column.dictionary(column.string_id(index));
    }
    else if constexpr (std::is_same_v<Value, double>)
    {
        return std::bit_cast<double>(column.bits(index));
    }
    else if constexpr (std::is_signed_v<Value>)
    {
        const auto value = column.values(index);
        return std::bit_cast<int64_t>((value >> 1) ^ (value & 1 ? UINT64_MAX : 0));
    }
    else
    {
        return static_cast<Value>(column.values(index));
    }
}
#endif

uint64_t
RawSize(const UbAllPacketTraceRecord& row)
{
    uint64_t size = NonzeroSize(static_cast<uint64_t>(row.timePs)) + NonzeroSize(row.packetUid) +
                    NonzeroSize(row.src) + NonzeroSize(row.dst) + NonzeroSize(row.sizeBytes) +
                    NonzeroSize(row.taskId) + 1 + VarintSize(row.type.size()) + row.type.size();
    for (const auto& value : {row.psn, row.srcTpn, row.dstTpn})
    {
        if (value)
        {
            size += 1 + VarintSize(*value);
        }
    }
    if (row.ackInfo)
    {
        size += 1 + VarintSize(row.ackInfo->size()) + row.ackInfo->size();
    }
    for (const auto& hop : row.path)
    {
        uint64_t bytes = NonzeroSize(hop.node);
        for (const auto& value : {hop.recvPort, hop.sendPort})
        {
            if (value)
            {
                bytes += 1 + VarintSize(*value);
            }
        }
        for (const auto& value : {hop.recvTimeNs, hop.sendTimeNs})
        {
            if (value)
            {
                bytes += 1 + VarintSize(static_cast<uint64_t>(*value));
            }
        }
        size += 1 + VarintSize(bytes) + bytes;
    }
    return size;
}

uint64_t
RawSize(const UbTpgPhaseTraceRecord& row)
{
    uint64_t members = 0;
    for (const auto port : row.memberPorts)
    {
        members += VarintSize(port);
    }
    return NonzeroSize(static_cast<uint64_t>(row.timePs)) + NonzeroSize(row.srcNode) +
           NonzeroSize(row.dstNode) + NonzeroSize(row.taskId) + NonzeroSize(row.memberCount) +
           NonzeroSize(row.initialIndex) + NonzeroSize(row.initialPort) +
           (row.strategy.empty() ? 0 : 1 + VarintSize(row.strategy.size()) + row.strategy.size()) +
           (members ? 1 + VarintSize(members) + members : 0);
}

template <typename Record>
std::size_t
VariableBytes(const Record& row)
{
    if constexpr (trace_detail::IsScalarRecord<Record>)
    {
        std::size_t bytes = 0;
        trace_detail::VisitScalarFields(row, [&](unsigned, const auto& value) {
            using V = std::decay_t<decltype(value)>;
            if constexpr (std::is_same_v<V, std::string>)
            {
                bytes += value.size();
            }
            else if constexpr (std::is_same_v<V, std::optional<std::string>>)
            {
                bytes += value ? value->size() : 0;
            }
        });
        return bytes;
    }
    else if constexpr (std::is_same_v<Record, UbPortTraceRecord>)
    {
        return 0;
    }
    else if constexpr (std::is_same_v<Record, UbQueueTraceRecord>)
    {
        return row.event.size() + row.source.size();
    }
    else if constexpr (std::is_same_v<Record, UbPacketTraceRecord>)
    {
        return row.event.size() + row.transport.size();
    }
    else if constexpr (std::is_same_v<Record, UbAllPacketTraceRecord>)
    {
        return row.type.size() + (row.ackInfo ? row.ackInfo->size() : 0) +
               row.path.size() * sizeof(UbTracePathHop);
    }
    else if constexpr (std::is_same_v<Record, UbTpgPhaseTraceRecord>)
    {
        return row.strategy.size() + row.memberPorts.size() * sizeof(uint16_t);
    }
    else
    {
        return row.event.size();
    }
}
} // namespace

struct UbTraceBatchEncoder::Impl
{
    uint32_t count{0}, port{0};
    int64_t first{0}, previous{0};
    uint64_t rawFrames{0}, rawPayload{0};
    std::size_t heap{0};
    std::size_t dictionaryWireBytes{0};
    std::array<std::string, 10> columns;
    std::unique_ptr<std::array<std::string, 16>> extraColumns;
    std::unordered_map<std::string, uint32_t> events, sources;
    std::vector<const std::string*> eventKeys, sourceKeys;

    struct Dictionary
    {
        std::unordered_map<std::string, uint32_t> values;
        std::vector<const std::string*> keys;
    };

    std::array<std::unique_ptr<Dictionary>, 2> extraDictionaries;

    std::size_t Memory() const
    {
        return sizeof(Impl) + heap;
    }

    std::size_t WireBound(std::size_t overhead = 128) const
    {
        // Packed tags/lengths, scalars and the V3 envelope fit within this slack.
        std::size_t bytes = dictionaryWireBytes + overhead;
        for (const auto& column : columns)
        {
            bytes += column.size();
        }
        if (extraColumns)
        {
            for (const auto& column : *extraColumns)
            {
                bytes += column.size();
            }
        }
        return bytes;
    }

    const std::string& Column(unsigned column) const
    {
        static const std::string empty;
        return column < columns.size() ? columns[column]
               : extraColumns          ? (*extraColumns)[column - columns.size()]
                                       : empty;
    }

    void Add(unsigned column, uint64_t value)
    {
        if (column >= columns.size() && !extraColumns)
        {
            extraColumns = std::make_unique<std::array<std::string, 16>>();
            heap += sizeof(*extraColumns);
        }
        auto& bytes =
            column < columns.size() ? columns[column] : (*extraColumns)[column - columns.size()];
        const auto before = HeapBytes(bytes);
        Varint(bytes, value);
        heap += HeapBytes(bytes) - before;
    }

    void AddDouble(unsigned column, double value)
    {
        // The two existing double fields use original tags4/5, in inline columns.
        auto& bytes = columns.at(column);
        const auto before = HeapBytes(bytes);
        const auto bits = std::bit_cast<uint64_t>(value);
        for (unsigned i = 0; i < 8; ++i)
        {
            bytes.push_back(static_cast<char>(bits >> (8 * i)));
        }
        heap += HeapBytes(bytes) - before;
    }

    const std::vector<const std::string*>& Keys(unsigned group) const
    {
        static const std::vector<const std::string*> empty;
        return group == 0                        ? eventKeys
               : group == 1                      ? sourceKeys
               : extraDictionaries.at(group - 2) ? extraDictionaries.at(group - 2)->keys
                                                 : empty;
    }

    uint32_t ScalarLabel(unsigned group, const std::string& label)
    {
        if (group < 2)
        {
            return Label(label, group == 0);
        }
        auto& dictionary = extraDictionaries.at(group - 2);
        if (!dictionary)
        {
            dictionary = std::make_unique<Dictionary>();
            heap += sizeof(Dictionary);
        }
        return Intern(dictionary->values, dictionary->keys, label);
    }

    template <typename Value>
    void AddScalar(unsigned field, const Value& value, UbTraceKind kind)
    {
        if constexpr (std::is_same_v<Value, std::string>)
        {
            Add(field, ScalarLabel(trace_detail::ScalarLabelGroup(kind, field), value));
        }
        else if constexpr (std::is_same_v<Value, double>)
        {
            AddDouble(field, value);
        }
        else
        {
            Add(field, IntegerBits(value));
        }
    }

    uint32_t Label(const std::string& label, bool event)
    {
        auto& dictionary = event ? events : sources;
        auto& keys = event ? eventKeys : sourceKeys;
        return Intern(dictionary, keys, label);
    }

    uint32_t Intern(std::unordered_map<std::string, uint32_t>& dictionary,
                    std::vector<const std::string*>& keys,
                    const std::string& label)
    {
        const auto buckets = dictionary.bucket_count();
        auto [item, inserted] = dictionary.try_emplace(label, dictionary.size());
        if (inserted)
        {
            const auto capacity = keys.capacity();
            keys.push_back(&item->first); // Own map keys remain stable through rehash.
            heap += (keys.capacity() - capacity) * sizeof(const std::string*);
            heap += sizeof(std::pair<const std::string, uint32_t>) + 8 * sizeof(void*) +
                    HeapBytes(item->first);
            const auto oldBuckets = buckets > 1 ? buckets : 0;
            heap += (dictionary.bucket_count() - oldBuckets) * sizeof(void*);
            dictionaryWireBytes += 1 + VarintSize(label.size()) + label.size();
        }
        return item->second;
    }
};

bool
UbTraceBatchEncoder::Supports(UbTraceKind kind)
{
    return kind == UbTraceKind::PORT || kind == UbTraceKind::QUEUE || kind == UbTraceKind::TASK ||
           kind == UbTraceKind::PACKET || kind == UbTraceKind::ALL_PACKET ||
           kind == UbTraceKind::TPG_PHASE ||
           (kind >= UbTraceKind::PFC && kind <= UbTraceKind::RELIABLE_REROUTING_OCCUPANCY);
}

UbTraceBatchEncoder::UbTraceBatchEncoder(UbTraceKind kind)
    : m_kind(kind)
{
    TraceRequire(TraceProtobufAvailable() && Supports(kind),
                 UbTraceCode::CONFIG,
                 "batch",
                 "",
                 "Development batched trace does not support this family/build");
}

UbTraceBatchEncoder::~UbTraceBatchEncoder() = default;

std::size_t
UbTraceBatchEncoder::RetainedBytes() const
{
    return m_impl ? m_impl->Memory() : 0;
}

std::size_t
UbTraceBatchEncoder::FlushBound() const
{
    // Includes column output, original-message fallback and its temporary parser.
    // WireBound <= retained allocation +128: dictionaries include node overhead.
    // Sparse zero-node paths can expand considerably when reconstructed as native
    // hops for the original-message fallback. Reserve that scratch before flush.
    const bool scalar =
        m_kind >= UbTraceKind::PFC && m_kind <= UbTraceKind::RELIABLE_REROUTING_OCCUPANCY;
    const auto factor = m_kind == UbTraceKind::ALL_PACKET ? 96 : scalar ? 32 : 16;
    return m_impl ? factor * m_impl->Memory() + (scalar ? 8192 : 4096) : 0;
}

std::size_t
UbTraceBatchEncoder::OperationPeakBytes() const
{
    return m_peak;
}

uint64_t
UbTraceBatchEncoder::PayloadBytes() const
{
    return m_payload;
}

std::size_t
UbTraceBatchEncoder::AppendBound(const void* record) const
{
    const auto variable =
        WithRecord(m_kind, record, [](const auto& row) { return VariableBytes(row); });
    // Old-block flush, geometric column growth, incoming labels, and the next
    // flush reservation are covered before allocating. A single over-budget
    // operation is drained synchronously rather than retained.
    const bool scalar =
        m_kind >= UbTraceKind::PFC && m_kind <= UbTraceKind::RELIABLE_REROUTING_OCCUPANCY;
    const auto factor = m_kind == UbTraceKind::ALL_PACKET ? 192 : scalar ? 64 : 32;
    return factor * (RetainedBytes() + variable + 1024);
}

std::string
UbTraceBatchEncoder::Frame(std::string body, unsigned representation, uint32_t count)
{
    TraceRequire(body.size() <= INT32_MAX,
                 UbTraceCode::ENCODING,
                 "batch",
                 "",
                 "Protobuf body exceeds original message limit");
    const uint64_t payload = body.size() + 1 + VarintSize(count);
    TraceRequire(payload <= UINT64_MAX - m_payload,
                 UbTraceCode::ENCODING,
                 "batch",
                 "",
                 "Trace payload counter overflow");
    std::string prefix;
    Varint(prefix, payload + 1);
    prefix.push_back(static_cast<char>(representation));
    Varint(prefix, count);
    body.insert(0, prefix);
    m_payload += payload;
    m_peak = std::max(m_peak, RetainedBytes() + body.capacity() + 1);
    return body;
}

std::string
UbTraceBatchEncoder::Raw(std::string frame)
{
    // Remove framing produced by our existing encoder, never decode archive input.
    std::size_t prefix = 0;
    while ((static_cast<unsigned char>(frame.at(prefix++)) & 128) != 0)
    {
    }
    const auto capacity = frame.capacity();
    frame.erase(0, prefix);
    auto bytes = Frame(std::move(frame), 0, 1);
    m_peak = std::max(m_peak, RetainedBytes() + capacity + bytes.capacity() + 2);
    return bytes;
}

std::string
UbTraceBatchEncoder::Append(const void* record)
{
    m_peak = RetainedBytes();
    const auto time =
        WithRecord(m_kind, record, [](const auto& row) { return trace_detail::ScalarTime(row); });
    const auto port = WithRecord(m_kind, record, [](const auto& row) -> uint32_t {
        using R = std::decay_t<decltype(row)>;
        if constexpr (std::is_same_v<R, UbPortTraceRecord> || std::is_same_v<R, UbQueueTraceRecord>)
        {
            return row.portId;
        }
        else
        {
            return 0;
        }
    });
    const auto rawSize = WithRecord(m_kind, record, [](const auto& row) { return RawSize(row); });
    std::string frames;
    if (m_impl)
    {
        const auto previous = m_impl->previous;
        const bool overflow = (previous > 0 && time < INT64_MIN + previous) ||
                              (previous < 0 && time > INT64_MAX + previous);
        if (m_impl->port != port || overflow || rawSize > kTargetBytes ||
            m_impl->rawPayload + rawSize > kTargetBytes)
        {
            frames = Flush();
        }
    }
    if (rawSize > kTargetBytes)
    {
        uint64_t ignored = 0;
        auto raw = WithRecord(m_kind, record, [&](const auto& row) {
            return EncodeTraceProtobuf(row, ignored);
        });
        const auto old = frames.capacity();
        frames += Raw(std::move(raw));
        const auto variable =
            WithRecord(m_kind, record, [](const auto& row) { return VariableBytes(row); });
        m_peak = std::max(m_peak, 8 * variable + old + 2 * frames.capacity() + 1024);
        return frames;
    }
    if (!m_impl)
    {
        m_impl = std::make_unique<Impl>();
        m_impl->first = time;
        m_impl->port = port;
    }
    auto& state = *m_impl;
    if (state.count)
    {
        state.Add(0, Zigzag(time - state.previous));
    }
    state.previous = time;
    if (m_kind >= UbTraceKind::PFC && m_kind <= UbTraceKind::RELIABLE_REROUTING_OCCUPANCY)
    {
        WithRecord(m_kind, record, [&](const auto& row) {
            using R = std::decay_t<decltype(row)>;
            if constexpr (trace_detail::IsScalarRecord<R>)
            {
                uint64_t mask = 0;
                bool hasOptional = false;
                trace_detail::VisitScalarFields(row, [&](unsigned field, const auto& value) {
                    using V = std::decay_t<decltype(value)>;
                    if constexpr (IsOptional<V>)
                    {
                        hasOptional = true;
                        if (value)
                        {
                            mask |= uint64_t{1} << field;
                            state.AddScalar(field, *value, m_kind);
                        }
                    }
                    else
                    {
                        state.AddScalar(field, value, m_kind);
                    }
                });
                if (hasOptional)
                {
                    state.Add(1, mask);
                }
            }
        });
    }
    else if (m_kind == UbTraceKind::PORT)
    {
        const auto& row = *static_cast<const UbPortTraceRecord*>(record);
        state.Add(1, static_cast<uint32_t>(row.event));
        state.Add(2, row.packetSizeBytes);
    }
    else if (m_kind == UbTraceKind::TASK)
    {
        const auto& row = *static_cast<const UbTaskTraceRecord*>(record);
        state.Add(1, state.Label(row.event, true));
        state.Add(2, row.taskId);
        const unsigned mask =
            unsigned(row.jettyNum.has_value()) | (unsigned(row.taSsn.has_value()) << 1);
        state.Add(3, mask);
        if (row.jettyNum)
        {
            state.Add(4, *row.jettyNum);
        }
        if (row.taSsn)
        {
            state.Add(5, *row.taSsn);
        }
    }
    else if (m_kind == UbTraceKind::PACKET)
    {
        const auto& row = *static_cast<const UbPacketTraceRecord*>(record);
        state.Add(1, state.Label(row.event, true));
        state.Add(2, state.Label(row.transport, false));
        uint32_t mask = 0;
        for (unsigned i = 0; i < packetMembers.size(); ++i)
        {
            if (const auto& value = row.*packetMembers[i]; value)
            {
                mask |= 1u << i;
                state.Add(4 + i, *value);
            }
        }
        state.Add(3, mask);
    }
    else if (m_kind == UbTraceKind::ALL_PACKET)
    {
        const auto& row = *static_cast<const UbAllPacketTraceRecord*>(record);
        state.Add(1, row.packetUid);
        state.Add(2, row.src);
        state.Add(3, row.dst);
        state.Add(4, state.Label(row.type, true));
        state.Add(5, row.sizeBytes);
        state.Add(6, row.taskId);
        const unsigned mask =
            unsigned(row.psn.has_value()) | (unsigned(row.srcTpn.has_value()) << 1) |
            (unsigned(row.dstTpn.has_value()) << 2) | (unsigned(row.ackInfo.has_value()) << 3);
        state.Add(7, mask);
        if (row.psn)
        {
            state.Add(8, *row.psn);
        }
        if (row.srcTpn)
        {
            state.Add(9, *row.srcTpn);
        }
        if (row.dstTpn)
        {
            state.Add(10, *row.dstTpn);
        }
        if (row.ackInfo)
        {
            state.Add(11, state.Label(*row.ackInfo, false));
        }
        state.Add(12, row.path.size());
        for (const auto& hop : row.path)
        {
            state.Add(13, hop.node);
            state.Add(14,
                      unsigned(hop.recvPort.has_value()) |
                          (unsigned(hop.sendPort.has_value()) << 1) |
                          (unsigned(hop.recvTimeNs.has_value()) << 2) |
                          (unsigned(hop.sendTimeNs.has_value()) << 3));
            if (hop.recvPort)
            {
                state.Add(15, *hop.recvPort);
            }
            if (hop.sendPort)
            {
                state.Add(16, *hop.sendPort);
            }
            if (hop.recvTimeNs)
            {
                state.Add(17, Zigzag(*hop.recvTimeNs));
            }
            if (hop.sendTimeNs)
            {
                state.Add(18, Zigzag(*hop.sendTimeNs));
            }
        }
    }
    else if (m_kind == UbTraceKind::TPG_PHASE)
    {
        const auto& row = *static_cast<const UbTpgPhaseTraceRecord*>(record);
        state.Add(1, row.srcNode);
        state.Add(2, row.dstNode);
        state.Add(3, row.taskId);
        state.Add(4, row.memberCount);
        state.Add(5, row.initialIndex);
        state.Add(6, row.initialPort);
        state.Add(7, state.Label(row.strategy, true));
        for (const auto port : row.memberPorts)
        {
            state.Add(8, port);
        }
    }
    else
    {
        const auto& row = *static_cast<const UbQueueTraceRecord*>(record);
        state.Add(1, state.Label(row.event, true));
        state.Add(2, state.Label(row.source, false));
        uint32_t presence = 0;
        const auto optional = [&](const auto& value, unsigned bit) {
            if (value)
            {
                presence |= 1u << bit;
                state.Add(4 + bit, *value);
            }
        };
        optional(row.inPort, 0);
        optional(row.priority, 1);
        optional(row.outPortVoqBytes, 2);
        optional(row.egressBytes, 3);
        optional(row.totalBytes, 4);
        optional(row.ingressOccupancyBytes, 5);
        state.Add(3, presence);
    }
    state.rawPayload += rawSize;
    state.rawFrames += VarintSize(rawSize + 3) + rawSize + 2;
    ++state.count;
    m_peak = std::max(m_peak, 2 * state.Memory() + frames.capacity());
    if (state.count == kMaxRows)
    {
        auto tail = Flush();
        const auto peak = frames.capacity() + tail.capacity();
        frames += tail;
        m_peak = std::max(m_peak, peak + frames.capacity());
    }
    return frames;
}

std::string
UbTraceBatchEncoder::Flush()
{
    if (!m_impl)
    {
        m_peak = 0;
        return {};
    }
    m_peak = RetainedBytes();
    std::string body;
#ifdef UB_HAVE_PROTOBUF_TRACE
    auto& state = *m_impl;
    const bool scalar =
        m_kind >= UbTraceKind::PFC && m_kind <= UbTraceKind::RELIABLE_REROUTING_OCCUPANCY;
    body.reserve(state.WireBound(scalar ? 512 : 128));
    if (scalar)
    {
        using B = openusim::trace::ScalarBatch;
        using C = openusim::trace::ScalarColumn;
        Scalar(body,
               m_kind == UbTraceKind::LIFECYCLE ? B::kFirstTimeNsFieldNumber
                                                : B::kFirstTimePsFieldNumber,
               Zigzag(state.first));
        Packed(body,
               m_kind == UbTraceKind::LIFECYCLE ? B::kDeltaNsFieldNumber : B::kDeltaPsFieldNumber,
               state.Column(0));
        Scalar(body, B::kCountFieldNumber, state.count);
        Packed(body, B::kPresenceFieldNumber, state.Column(1));
        trace_detail::WithScalarKind(m_kind, [&](auto type) {
            using R = typename decltype(type)::type;
            R row;
            trace_detail::VisitScalarFields(row, [&](unsigned field, const auto& value) {
                using V = std::decay_t<decltype(value)>;
                std::string column;
                Scalar(column, C::kFieldNumberFieldNumber, field);
                if constexpr (std::is_same_v<V, std::string> ||
                              std::is_same_v<V, std::optional<std::string>>)
                {
                    for (const auto* key :
                         state.Keys(trace_detail::ScalarLabelGroup(m_kind, field)))
                    {
                        Text(column, C::kDictionaryFieldNumber, *key);
                    }
                    Packed(column, C::kStringIdFieldNumber, state.Column(field));
                }
                else
                {
                    Packed(column,
                           std::is_same_v<V, double> ? C::kBitsFieldNumber : C::kValuesFieldNumber,
                           state.Column(field));
                }
                Text(body, B::kColumnsFieldNumber, column);
            });
        });
    }
    else if (m_kind == UbTraceKind::PORT)
    {
        using P = openusim::trace::PortBatch;
        Scalar(body, P::kFirstTimePsFieldNumber, Zigzag(state.first));
        Scalar(body, P::kPortIdFieldNumber, state.port);
        Packed(body, P::kDeltaPsFieldNumber, state.Column(0));
        Packed(body, P::kEventsFieldNumber, state.Column(1));
        Packed(body, P::kPacketSizeBytesFieldNumber, state.Column(2));
        Scalar(body, P::kCountFieldNumber, state.count);
    }
    else if (m_kind == UbTraceKind::TASK)
    {
        using T = openusim::trace::TaskBatch;
        Scalar(body, T::kFirstTimePsFieldNumber, Zigzag(state.first));
        for (const auto* key : state.eventKeys)
        {
            Packed(body, T::kEventDictionaryFieldNumber, *key);
        }
        const unsigned fields[] = {T::kDeltaPsFieldNumber,
                                   T::kEventIdFieldNumber,
                                   T::kTaskIdFieldNumber,
                                   T::kPresenceFieldNumber,
                                   T::kJettyNumFieldNumber,
                                   T::kTaSsnFieldNumber};
        for (unsigned i = 0; i < 6; ++i)
        {
            Packed(body, fields[i], state.Column(i));
        }
        Scalar(body, T::kCountFieldNumber, state.count);
    }
    else if (m_kind == UbTraceKind::PACKET)
    {
        using P = openusim::trace::PacketBatch;
        Scalar(body, P::kFirstTimePsFieldNumber, Zigzag(state.first));
        for (const auto* key : state.eventKeys)
        {
            Packed(body, P::kEventDictionaryFieldNumber, *key);
        }
        for (const auto* key : state.sourceKeys)
        {
            Packed(body, P::kTransportDictionaryFieldNumber, *key);
        }
#define PACKET_BATCH_TAG(member, name, token, tag) P::k##token##FieldNumber,
        const unsigned fields[] = {P::kDeltaPsFieldNumber,
                                   P::kEventIdFieldNumber,
                                   P::kTransportIdFieldNumber,
                                   P::kPresenceFieldNumber,
                                   PACKET_COLUMNS(PACKET_BATCH_TAG)};
#undef PACKET_BATCH_TAG
        for (unsigned i = 0; i < 22; ++i)
        {
            Packed(body, fields[i], state.Column(i));
        }
        Scalar(body, P::kCountFieldNumber, state.count);
    }
    else if (m_kind == UbTraceKind::ALL_PACKET)
    {
        using P = openusim::trace::AllPacketBatch;
        Scalar(body, P::kFirstTimePsFieldNumber, Zigzag(state.first));
        for (const auto* key : state.eventKeys)
        {
            Text(body, P::kTypeDictionaryFieldNumber, *key);
        }
        for (const auto* key : state.sourceKeys)
        {
            Text(body, P::kAckDictionaryFieldNumber, *key);
        }
        const unsigned fields[] = {P::kDeltaPsFieldNumber,
                                   P::kPacketUidFieldNumber,
                                   P::kSrcFieldNumber,
                                   P::kDstFieldNumber,
                                   P::kTypeIdFieldNumber,
                                   P::kSizeBytesFieldNumber,
                                   P::kTaskIdFieldNumber,
                                   P::kPresenceFieldNumber,
                                   P::kPsnFieldNumber,
                                   P::kSrcTpnFieldNumber,
                                   P::kDstTpnFieldNumber,
                                   P::kAckIdFieldNumber,
                                   P::kPathLengthFieldNumber,
                                   P::kPathNodeFieldNumber,
                                   P::kHopPresenceFieldNumber,
                                   P::kRecvPortFieldNumber,
                                   P::kSendPortFieldNumber,
                                   P::kRecvTimeNsFieldNumber,
                                   P::kSendTimeNsFieldNumber};
        for (unsigned i = 0; i < 19; ++i)
        {
            Packed(body, fields[i], state.Column(i));
        }
        Scalar(body, P::kCountFieldNumber, state.count);
    }
    else if (m_kind == UbTraceKind::TPG_PHASE)
    {
        using P = openusim::trace::TpgPhaseBatch;
        Scalar(body, P::kFirstTimePsFieldNumber, Zigzag(state.first));
        for (const auto* key : state.eventKeys)
        {
            Text(body, P::kStrategyDictionaryFieldNumber, *key);
        }
        const unsigned fields[] = {P::kDeltaPsFieldNumber,
                                   P::kSrcNodeFieldNumber,
                                   P::kDstNodeFieldNumber,
                                   P::kTaskIdFieldNumber,
                                   P::kMemberCountFieldNumber,
                                   P::kInitialIndexFieldNumber,
                                   P::kInitialPortFieldNumber,
                                   P::kStrategyIdFieldNumber,
                                   P::kMemberPortsFieldNumber};
        for (unsigned i = 0; i < 9; ++i)
        {
            Packed(body, fields[i], state.Column(i));
        }
        Scalar(body, P::kCountFieldNumber, state.count);
    }
    else
    {
        using Q = openusim::trace::QueueBatchExperiment;
        Scalar(body, Q::kFirstTimePsFieldNumber, Zigzag(state.first));
        Scalar(body, Q::kPortIdFieldNumber, state.port);
        for (const auto* key : state.eventKeys)
        {
            Packed(body, Q::kEventDictionaryFieldNumber, *key);
        }
        for (const auto* key : state.sourceKeys)
        {
            Packed(body, Q::kSourceDictionaryFieldNumber, *key);
        }
        const unsigned fields[] = {Q::kDeltaPsFieldNumber,
                                   Q::kEventIdFieldNumber,
                                   Q::kSourceIdFieldNumber,
                                   Q::kPresenceFieldNumber,
                                   Q::kInPortFieldNumber,
                                   Q::kPriorityFieldNumber,
                                   Q::kOutPortVoqBytesFieldNumber,
                                   Q::kEgressBytesFieldNumber,
                                   Q::kTotalBytesFieldNumber,
                                   Q::kIngressOccupancyBytesFieldNumber};
        for (unsigned i = 0; i < 10; ++i)
        {
            Packed(body, fields[i], state.Column(i));
        }
        Scalar(body, Q::kCountFieldNumber, state.count);
        Scalar(body, Q::kEncodingFlagsFieldNumber, 7);
    }
    const auto columnBytes = VarintSize(body.size() + 2 + VarintSize(state.count)) + body.size() +
                             1 + VarintSize(state.count);
    std::string frames;
    if (columnBytes < state.rawFrames)
    {
        frames = Frame(std::move(body), 1, state.count);
    }
    else if (scalar)
    {
        openusim::trace::ScalarBatch batch;
        TraceRequire(batch.ParseFromString(body),
                     UbTraceCode::ENCODING,
                     "batch",
                     "",
                     "Scalar columns");
        std::array<const openusim::trace::ScalarColumn*, 26> columns{};
        for (const auto& column : batch.columns())
        {
            columns.at(column.field_number()) = &column;
        }
        trace_detail::WithScalarKind(m_kind, [&](auto type) {
            using R = typename decltype(type)::type;
            std::array<unsigned, 26> indices{};
            int64_t time =
                m_kind == UbTraceKind::LIFECYCLE ? batch.first_time_ns() : batch.first_time_ps();
            for (uint32_t i = 0; i < state.count; ++i)
            {
                if (i)
                {
                    time += m_kind == UbTraceKind::LIFECYCLE ? batch.delta_ns(i - 1)
                                                             : batch.delta_ps(i - 1);
                }
                R row;
                trace_detail::ScalarTime(row) = time;
                trace_detail::VisitScalarFields(row, [&](unsigned field, auto& value) {
                    using V = std::decay_t<decltype(value)>;
                    if constexpr (IsOptional<V>)
                    {
                        if (batch.presence(i) & (uint64_t{1} << field))
                        {
                            value = ScalarValue<typename V::value_type>(*columns.at(field),
                                                                        indices[field]++);
                        }
                    }
                    else
                    {
                        value = ScalarValue<V>(*columns.at(field), indices[field]++);
                    }
                });
                uint64_t ignored = 0;
                frames +=
                    Raw(EncodeTraceProtobuf(trace_detail::OriginalScalarRecord(row), ignored));
            }
        });
    }
    else if (m_kind == UbTraceKind::PORT)
    {
        openusim::trace::PortBatch batch;
        TraceRequire(batch.ParseFromString(body),
                     UbTraceCode::ENCODING,
                     "batch",
                     "",
                     "Port columns");
        int64_t time = batch.first_time_ps();
        for (uint32_t i = 0; i < state.count; ++i)
        {
            if (i)
            {
                time += batch.delta_ps(i - 1);
            }
            uint64_t ignored = 0;
            const UbPortTraceRecord row{time,
                                        static_cast<UbPortTraceEvent>(batch.events(i)),
                                        batch.port_id(),
                                        batch.packet_size_bytes(i)};
            frames += Raw(EncodeTraceProtobuf(row, ignored));
        }
    }
    else if (m_kind == UbTraceKind::TASK)
    {
        openusim::trace::TaskBatch batch;
        TraceRequire(batch.ParseFromString(body),
                     UbTraceCode::ENCODING,
                     "batch",
                     "",
                     "Task columns");
        std::array<unsigned, 2> indices{};
        int64_t time = batch.first_time_ps();
        for (uint32_t i = 0; i < state.count; ++i)
        {
            if (i)
            {
                time += batch.delta_ps(i - 1);
            }
            UbTaskTraceRecord row{time,
                                  batch.event_dictionary(batch.event_id(i)),
                                  batch.task_id(i)};
            if (batch.presence(i) & 1)
            {
                row.jettyNum = batch.jetty_num(indices[0]++);
            }
            if (batch.presence(i) & 2)
            {
                row.taSsn = batch.ta_ssn(indices[1]++);
            }
            uint64_t ignored = 0;
            frames += Raw(EncodeTraceProtobuf(row, ignored));
        }
    }
    else if (m_kind == UbTraceKind::PACKET)
    {
        using P = openusim::trace::PacketBatch;
        using Getter = uint32_t (P::*)(int) const;
#define PACKET_GETTER(member, name, token, tag) static_cast<Getter>(&P::name),
        const Getter getters[] = {PACKET_COLUMNS(PACKET_GETTER)};
#undef PACKET_GETTER
        P batch;
        TraceRequire(batch.ParseFromString(body),
                     UbTraceCode::ENCODING,
                     "batch",
                     "",
                     "Packet columns");
        std::array<unsigned, 18> indices{};
        int64_t time = batch.first_time_ps();
        for (uint32_t i = 0; i < state.count; ++i)
        {
            if (i)
            {
                time += batch.delta_ps(i - 1);
            }
            UbPacketTraceRecord row;
            row.timePs = time;
            row.event = batch.event_dictionary(batch.event_id(i));
            row.transport = batch.transport_dictionary(batch.transport_id(i));
            for (unsigned j = 0; j < packetMembers.size(); ++j)
            {
                if (batch.presence(i) & (1u << j))
                {
                    row.*packetMembers[j] = (batch.*getters[j])(indices[j]++);
                }
            }
            uint64_t ignored = 0;
            frames += Raw(EncodeTraceProtobuf(row, ignored));
        }
    }
    else if (m_kind == UbTraceKind::ALL_PACKET)
    {
        openusim::trace::AllPacketBatch batch;
        TraceRequire(batch.ParseFromString(body),
                     UbTraceCode::ENCODING,
                     "batch",
                     "",
                     "AllPacket columns");
        std::array<unsigned, 8> indices{};
        int64_t time = batch.first_time_ps();
        unsigned offset = 0;
        for (uint32_t i = 0; i < state.count; ++i)
        {
            if (i)
            {
                time += batch.delta_ps(i - 1);
            }
            UbAllPacketTraceRecord row;
            row.timePs = time;
            row.packetUid = batch.packet_uid(i);
            row.src = batch.src(i);
            row.dst = batch.dst(i);
            row.type = batch.type_dictionary(batch.type_id(i));
            row.sizeBytes = batch.size_bytes(i);
            row.taskId = batch.task_id(i);
            const auto mask = batch.presence(i);
            if (mask & 1)
            {
                row.psn = batch.psn(indices[0]++);
            }
            if (mask & 2)
            {
                row.srcTpn = batch.src_tpn(indices[1]++);
            }
            if (mask & 4)
            {
                row.dstTpn = batch.dst_tpn(indices[2]++);
            }
            if (mask & 8)
            {
                row.ackInfo = batch.ack_dictionary(batch.ack_id(indices[3]++));
            }
            row.path.reserve(batch.path_length(i));
            for (unsigned j = 0; j < batch.path_length(i); ++j, ++offset)
            {
                UbTracePathHop hop;
                hop.node = batch.path_node(offset);
                const auto presence = batch.hop_presence(offset);
                if (presence & 1)
                {
                    hop.recvPort = batch.recv_port(indices[4]++);
                }
                if (presence & 2)
                {
                    hop.sendPort = batch.send_port(indices[5]++);
                }
                if (presence & 4)
                {
                    hop.recvTimeNs = batch.recv_time_ns(indices[6]++);
                }
                if (presence & 8)
                {
                    hop.sendTimeNs = batch.send_time_ns(indices[7]++);
                }
                row.path.push_back(hop);
            }
            uint64_t ignored = 0;
            frames += Raw(EncodeTraceProtobuf(row, ignored));
        }
    }
    else if (m_kind == UbTraceKind::TPG_PHASE)
    {
        openusim::trace::TpgPhaseBatch batch;
        TraceRequire(batch.ParseFromString(body),
                     UbTraceCode::ENCODING,
                     "batch",
                     "",
                     "TPG columns");
        int64_t time = batch.first_time_ps();
        unsigned offset = 0;
        for (uint32_t i = 0; i < state.count; ++i)
        {
            if (i)
            {
                time += batch.delta_ps(i - 1);
            }
            UbTpgPhaseTraceRecord row{time,
                                      batch.src_node(i),
                                      batch.dst_node(i),
                                      batch.task_id(i),
                                      batch.member_count(i),
                                      batch.initial_index(i),
                                      static_cast<uint16_t>(batch.initial_port(i)),
                                      batch.strategy_dictionary(batch.strategy_id(i))};
            row.memberPorts.reserve(row.memberCount);
            for (uint32_t j = 0; j < row.memberCount; ++j)
            {
                row.memberPorts.push_back(batch.member_ports(offset++));
            }
            uint64_t ignored = 0;
            frames += Raw(EncodeTraceProtobuf(row, ignored));
        }
    }
    else
    {
        openusim::trace::QueueBatchExperiment batch;
        TraceRequire(batch.ParseFromString(body),
                     UbTraceCode::ENCODING,
                     "batch",
                     "",
                     "Queue columns");
        std::array<unsigned, 6> indices{};
        int64_t time = batch.first_time_ps();
        for (uint32_t i = 0; i < state.count; ++i)
        {
            if (i)
            {
                time += batch.delta_ps(i - 1);
            }
            UbQueueTraceRecord row{time,
                                   batch.event_dictionary(batch.event_id(i)),
                                   batch.source_dictionary(batch.source_id(i)),
                                   batch.port_id()};
            const auto mask = batch.presence(i);
            if (mask & 1)
            {
                row.inPort = batch.in_port(indices[0]++);
            }
            if (mask & 2)
            {
                row.priority = batch.priority(indices[1]++);
            }
            if (mask & 4)
            {
                row.outPortVoqBytes = batch.out_port_voq_bytes(indices[2]++);
            }
            if (mask & 8)
            {
                row.egressBytes = batch.egress_bytes(indices[3]++);
            }
            if (mask & 16)
            {
                row.totalBytes = batch.total_bytes(indices[4]++);
            }
            if (mask & 32)
            {
                row.ingressOccupancyBytes = batch.ingress_occupancy_bytes(indices[5]++);
            }
            uint64_t ignored = 0;
            frames += Raw(EncodeTraceProtobuf(row, ignored));
        }
    }
    // Parser/representation selection scratch has an explicit conservative charge.
    const auto scratchFactor = m_kind == UbTraceKind::ALL_PACKET ? 64 : scalar ? 12 : 4;
    m_peak = std::max(m_peak,
                      scratchFactor * state.Memory() + 4 * body.capacity() + 2 * frames.capacity() +
                          1024);
    m_impl.reset();
    return frames;
#else
    return {};
#endif
}

#undef PACKET_COLUMNS
} // namespace utils
