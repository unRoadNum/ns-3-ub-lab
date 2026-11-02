// SPDX-License-Identifier: GPL-2.0-only
#include "ub-trace-recorder.h"

#include "ub-trace-csv.h"
#include "ub-trace-protobuf.h"

#include "ns3/ub-lifecycle-trace.h"
#include "ns3/ub-reliable-rerouting.h"

#include <algorithm>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <limits>
#include <sstream>
#include <type_traits>
#ifdef _WIN32
#include <io.h>
#include <process.h>
#else
#include <unistd.h>
#endif

namespace utils
{
namespace
{
std::string
JsonString(std::string_view value)
{
    std::string result = "\"";
    constexpr char hex[] = "0123456789abcdef";
    for (unsigned char ch : value)
    {
        if (ch == '"' || ch == '\\')
        {
            result += '\\';
            result += ch;
        }
        else if (ch < 32)
        {
            result += "\\u00";
            result += hex[ch >> 4];
            result += hex[ch & 15];
        }
        else
        {
            result += ch;
        }
    }
    return result + '"';
}

// Exclusive temporary file in the destination directory; all bytes and close succeed
// before publication. No fsync/power-loss guarantee is claimed.
void
PublishBytes(const std::filesystem::path& path, std::string_view bytes)
{
    static std::atomic<uint64_t> sequence{0};
#ifdef _WIN32
    const auto pid = _getpid();
#else
    const auto pid = getpid();
#endif
    const auto temporary =
        path.string() + ".tmp." + std::to_string(pid) + "." + std::to_string(sequence.fetch_add(1));
#ifdef _WIN32
    const int fd =
        _open(temporary.c_str(), _O_CREAT | _O_EXCL | _O_WRONLY | _O_BINARY, _S_IREAD | _S_IWRITE);
#else
    const int fd = open(temporary.c_str(), O_CREAT | O_EXCL | O_WRONLY, 0600);
#endif
    TraceRequire(fd >= 0, UbTraceCode::IO, "create", temporary, "Cannot create metadata temporary");
    bool closed = false;
    try
    {
        std::size_t offset = 0;
        while (offset < bytes.size())
        {
#ifdef _WIN32
            const auto count = _write(
                fd,
                bytes.data() + offset,
                static_cast<unsigned>(std::min<std::size_t>(bytes.size() - offset, INT_MAX)));
#else
            const auto count = write(fd, bytes.data() + offset, bytes.size() - offset);
#endif
            if (count < 0 && errno == EINTR)
            {
                continue;
            }
            TraceRequire(count > 0, UbTraceCode::IO, "write", temporary, "Metadata write failed");
            offset += count;
        }
#ifdef _WIN32
        const auto closeResult = _close(fd);
#else
        const auto closeResult = close(fd);
#endif
        closed = true;
        TraceRequire(closeResult == 0,
                     UbTraceCode::IO,
                     "close",
                     temporary,
                     "Metadata close failed");
        std::error_code error;
        std::filesystem::rename(temporary, path, error);
        if (error)
        {
            throw UbTraceFailure(UbTraceStatus::Error(UbTraceCode::IO,
                                                      "rename",
                                                      path.string(),
                                                      error.message(),
                                                      error.value()));
        }
    }
    catch (...)
    {
        if (!closed)
        {
#ifdef _WIN32
            _close(fd);
#else
            close(fd);
#endif
        }
        std::error_code ignored;
        std::filesystem::remove(temporary, ignored);
        throw;
    }
}

std::string
StreamBasename(UbTraceKind kind, const UbTraceOwner& owner)
{
    if (kind == UbTraceKind::TASK || kind == UbTraceKind::PACKET || kind == UbTraceKind::LIFECYCLE)
    {
        TraceRequire(owner.node && !owner.port && !owner.tpn && !owner.packetType,
                     UbTraceCode::CONFIG,
                     "stream",
                     "",
                     "Task/Packet/Lifecycle trace requires node ownership");
        const char* prefix = kind == UbTraceKind::LIFECYCLE ? "LifecycleTrace_node_"
                             : kind == UbTraceKind::TASK    ? "TaskTrace_node_"
                                                            : "PacketTrace_node_";
        return std::string(prefix) + std::to_string(*owner.node);
    }
    if (kind == UbTraceKind::ALL_PACKET)
    {
        TraceRequire(owner.node && !owner.port && !owner.tpn && owner.packetType &&
                         (*owner.packetType == "PKT" || *owner.packetType == "ACK" ||
                          *owner.packetType == "CONTROL"),
                     UbTraceCode::CONFIG,
                     "stream",
                     "",
                     "Invalid AllPacket stream ownership");
        return "AllPacketTrace_" + *owner.packetType + "_node_" + std::to_string(*owner.node);
    }
    if (kind == UbTraceKind::TPG_PHASE || kind == UbTraceKind::RELIABLE_REROUTING ||
        kind == UbTraceKind::RELIABLE_REROUTING_OCCUPANCY)
    {
        TraceRequire(!owner.node && !owner.port && !owner.tpn && !owner.packetType,
                     UbTraceCode::CONFIG,
                     "stream",
                     "",
                     "Case-wide trace stream has no node owner");
        return kind == UbTraceKind::TPG_PHASE            ? "TPGPhaseTrace"
               : kind == UbTraceKind::RELIABLE_REROUTING ? "reliable_rerouting"
                                                         : "reliable_rerouting_occupancy_events";
    }
    const char* prefix = nullptr;
    bool tpnScoped = false;
    switch (kind)
    {
    case UbTraceKind::PORT:
        prefix = "PortTrace";
        break;
    case UbTraceKind::QUEUE:
        prefix = "QueueTrace";
        break;
    case UbTraceKind::PFC:
        prefix = "PfcTrace";
        break;
    case UbTraceKind::PFC_DYNAMIC:
        prefix = "PfcDynamicTrace";
        break;
    case UbTraceKind::CBFC:
        prefix = "CbfcTrace";
        break;
    case UbTraceKind::DCQCN_MARK:
        prefix = "DcqcnMarkTrace";
        break;
    case UbTraceKind::DCQCN_CNP:
        prefix = "DcqcnCnpTrace";
        tpnScoped = true;
        break;
    case UbTraceKind::DCQCN_SENDER:
        prefix = "DcqcnSenderTrace";
        tpnScoped = true;
        break;
    case UbTraceKind::CAQM_ACK:
        prefix = "CaqmAckTrace";
        tpnScoped = true;
        break;
    case UbTraceKind::CAQM_SENDER:
        prefix = "CaqmSenderTrace";
        tpnScoped = true;
        break;
    case UbTraceKind::TP_DEBUG:
        prefix = "TpDebugTrace";
        tpnScoped = true;
        break;
    default:
        break;
    }
    TraceRequire(prefix && owner.node && !owner.packetType &&
                     (tpnScoped ? (owner.tpn && !owner.port) : (owner.port && !owner.tpn)),
                 UbTraceCode::CONFIG,
                 "stream",
                 "",
                 "Invalid node port/TP ownership");
    return std::string(prefix) + "_node_" + std::to_string(*owner.node) +
           (tpnScoped ? "_tpn_" + std::to_string(*owner.tpn)
                      : "_port_" + std::to_string(*owner.port));
}

void
ValidateRecord(const UbReliableReroutingTraceRecord& record)
{
    TraceRequire(!record.value.event.empty() && !record.value.owner.empty(),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Missing rerouting observation label");
}

void
ValidateRecord(const UbRecoveryOccupancyTraceRecord& record)
{
    TraceRequire(!record.value.stage.empty() && !record.value.state.empty() &&
                     !record.value.event.empty() && !record.value.source.empty(),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Missing rerouting observation label");
}

void
ValidateRecord(const ns3::UbLifecycleTraceRecord& record)
{
    TraceRequire(ns3::UbLifecycleTrace::HasValidEnums(record),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Invalid lifecycle enum value");
}

void
ValidateRecord(const UbPortTraceRecord& record)
{
    TraceRequire(record.event == UbPortTraceEvent::TX || record.event == UbPortTraceEvent::RX,
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Invalid Port event");
}

void
ValidateRecord(const UbTaskTraceRecord& record)
{
    TraceRequire(!record.event.empty(), UbTraceCode::ENCODING, "record", "", "Missing Task label");
    const bool jetty = record.event == "WQE Starts" || record.event == "WQE Completes";
    const bool operation =
        record.event == "WQE Segment Sends" || record.event == "WQE Segment Completes";
    TraceRequire((!jetty || record.jettyNum) && (!operation || record.taSsn),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Missing Task observation");
}

void
ValidateRecord(const UbPacketTraceRecord& record)
{
    TraceRequire(!record.event.empty() && !record.transport.empty(),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Missing Packet label");
    const bool sent = record.event == "First Packet Sends" || record.event == "Last Packet Sends" ||
                      record.event == "Last Packet ACKs";
    bool valid = true;
    if (record.transport == "TP" &&
        (sent || record.event == "Last Packet Receives" || record.event == "Last Packet Traverses"))
    {
        valid = record.srcTpn && record.dstTpn && record.tpMsn && record.psn &&
                (record.event == "Last Packet Traverses" ? record.traversalNode : record.portId) &&
                (!sent || record.taskId);
    }
    else if (record.transport == "CTP" &&
             (record.event == "First Packet Sends" || record.event == "Last Packet ACKs"))
    {
        valid = record.taskId && record.srcNode && record.dstNode && record.srcEntity &&
                record.dstEntity && record.vl && record.taSsn && record.payloadBytes &&
                record.taOpcode;
    }
    else if (record.transport == "LDST")
    {
        valid = record.taskId && (record.event != "Peer Send First Packet ACKs" || record.peerType);
    }
    TraceRequire(valid, UbTraceCode::ENCODING, "record", "", "Missing Packet observation");
}

void
ValidateRecord(const UbAllPacketTraceRecord& record)
{
    TraceRequire(record.type == "PKT" || record.type == "ACK" || record.type == "NAK" ||
                     record.type == "SACK" || record.type == "CONTROL",
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Invalid AllPacket type");
    TraceRequire(record.psn.has_value() == record.srcTpn.has_value() &&
                     record.psn.has_value() == record.dstTpn.has_value() &&
                     record.psn.has_value() == record.ackInfo.has_value(),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Incomplete AllPacket TP observations");
    for (const auto& hop : record.path)
    {
        TraceRequire(hop.recvPort.has_value() == hop.recvTimeNs.has_value() &&
                         hop.sendPort.has_value() == hop.sendTimeNs.has_value(),
                     UbTraceCode::ENCODING,
                     "record",
                     "",
                     "Incomplete path endpoint observation");
    }
}

void
ValidateRecord(const UbQueueTraceRecord& record)
{
    bool valid = !record.event.empty() && !record.source.empty();
    if (record.source == "ingress")
    {
        valid = valid && record.inPort && record.priority && record.ingressOccupancyBytes;
    }
    else if (record.source == "VOQ" || record.source == "SAMPLE" ||
             record.source == "EGRESS_ENQUEUE" || record.source == "EGRESS_DEQUEUE")
    {
        valid = valid && record.outPortVoqBytes && record.egressBytes && record.totalBytes;
    }
    TraceRequire(valid, UbTraceCode::ENCODING, "record", "", "Missing Queue observation");
}

void
ValidateRecord(const UbTpgPhaseTraceRecord& record)
{
    TraceRequire(record.memberCount == record.memberPorts.size() &&
                     record.initialIndex < record.memberPorts.size() &&
                     record.initialPort == record.memberPorts[record.initialIndex],
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Invalid TPG member observations");
}

void
ValidateRecord(const UbPfcTraceRecord& record)
{
    TraceRequire(!record.event.empty(), UbTraceCode::ENCODING, "record", "", "Missing Pfc event");
}

void
ValidateRecord(const UbPfcDynamicTraceRecord& record)
{
    TraceRequire(!record.event.empty(),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Missing PfcDynamic event");
    TraceRequire(record.action == "PAUSE" || record.action == "RESUME",
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Invalid dynamic PFC action");
}

void
ValidateRecord(const UbCbfcTraceRecord& record)
{
    TraceRequire(!record.event.empty(), UbTraceCode::ENCODING, "record", "", "Missing Cbfc event");
    // The state callback accepts arbitrary action text, including another callback's label.
    const bool valid =
        (record.availableCreditBytes && record.nextPacketBytes) || record.creditBytes ||
        (record.reason && record.availableCreditBytes && record.deltaCreditBytes) ||
        (record.reason && record.triggerThresholdBytes && record.emitMinPendingBytes &&
         record.pendingCreditBytes && record.sendCreditBytes);
    TraceRequire(valid, UbTraceCode::ENCODING, "record", "", "Missing CBFC observation");
}

void
ValidateRecord(const UbDcqcnMarkTraceRecord& record)
{
    TraceRequire(!record.event.empty(),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Missing DcqcnMark event");
}

void
ValidateRecord(const UbDcqcnCnpTraceRecord& record)
{
    TraceRequire(!record.event.empty(),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Missing DcqcnCnp event");
    TraceRequire(record.ecn <= UINT8_MAX,
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "ECN exceeds callback width");
}

void
ValidateRecord(const UbDcqcnSenderTraceRecord& record)
{
    TraceRequire(!record.event.empty(),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Missing DcqcnSender event");
}

void
ValidateRecord(const UbCaqmAckTraceRecord& record)
{
    TraceRequire(!record.event.empty(),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Missing CaqmAck event");
    TraceRequire(record.ce <= UINT8_MAX && record.ie <= UINT8_MAX && record.hintE <= UINT16_MAX,
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "CAQM encoding exceeds callback width");
}

void
ValidateRecord(const UbCaqmSenderTraceRecord& record)
{
    TraceRequire(!record.event.empty(),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Missing CaqmSender event");
    TraceRequire(record.ce <= UINT8_MAX && record.hint <= UINT16_MAX,
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "CAQM encoding exceeds callback width");
}

void
ValidateRecord(const UbTpDebugTraceRecord& record)
{
    TraceRequire(!record.event.empty(),
                 UbTraceCode::ENCODING,
                 "record",
                 "",
                 "Missing TpDebug event");
}

} // namespace

UbTraceRecorder::UbTraceRecorder()
    : m_ownedWriter(std::make_unique<UbTraceWriter>()),
      m_writer(*m_ownedWriter)
{
}

UbTraceRecorder::UbTraceRecorder(UbTraceWriter& writer)
    : m_writer(writer)
{
}

UbTraceRecorder::~UbTraceRecorder()
{
    Release();
}

bool
UbTraceRecorder::ProtobufAvailable()
{
    return TraceProtobufAvailable();
}

UbTraceStatus
UbTraceRecorder::Fail(UbTraceStatus status)
{
    std::lock_guard<std::mutex> lock(m_mutex);
    if (GetState() != State::FAILED)
    {
        status.rank = m_config.rank;
        m_failure = std::move(status);
        m_state.store(State::FAILED, std::memory_order_release);
    }
    return m_failure;
}

UbTraceStatus
UbTraceRecorder::Status() const
{
    if (GetState() != State::FAILED)
    {
        return {};
    }
    std::lock_guard<std::mutex> lock(m_mutex);
    return m_failure;
}

UbTraceStatus
UbTraceRecorder::Initialize(const UbTraceConfig& config)
{
    if (GetState() != State::UNINITIALIZED && GetState() != State::RELEASED)
    {
        return UbTraceStatus::Error(UbTraceCode::STATE,
                                    "initialize",
                                    config.outputRoot,
                                    "Recorder must be released before initialization");
    }
    if (config.format == UbTraceFormat::PROTOBUF && !ProtobufAvailable())
    {
        return UbTraceStatus::Error(
            UbTraceCode::CONFIG,
            "initialize",
            config.outputRoot,
            "Protobuf trace unavailable: configure NS3_UB_PROTOBUF_TRACE=ON");
    }
    if (config.worldSize == 0 || config.rank >= config.worldSize)
    {
        return UbTraceStatus::Error(UbTraceCode::CONFIG,
                                    "initialize",
                                    config.outputRoot,
                                    "Invalid trace rank/world size");
    }
    m_config = config;
    ++m_epoch;
    auto status = m_writer.Configure(config.writer);
    if (!status)
    {
        return Fail(status);
    }
    try
    {
        TraceRequire(!config.batchedProtobuf || config.format == UbTraceFormat::PROTOBUF,
                     UbTraceCode::CONFIG,
                     "initialize",
                     config.outputRoot,
                     "Batched encoding requires Protobuf format");
        if (config.format == UbTraceFormat::PROTOBUF)
        {
            const auto directory = std::filesystem::path(config.outputRoot) / "protobuf";
            if (config.rank == 0)
            {
                TraceRequire(!std::filesystem::exists(directory) ||
                                 std::filesystem::is_empty(directory),
                             UbTraceCode::CONFIG,
                             "initialize",
                             directory.string(),
                             "Protobuf output directory must be absent or empty");
                std::filesystem::create_directories(directory);
                PublishBytes(directory / "schema.pb", TraceSchemaBytes(config.batchedProtobuf));
            }
            else
            {
                const auto path = directory / "schema.pb";
                std::ifstream snapshot(path, std::ios::binary);
                TraceRequire(snapshot.is_open(),
                             UbTraceCode::IO,
                             "open",
                             path.string(),
                             "Cannot open shared trace schema");
                std::string bytes(TraceSchemaBytes(config.batchedProtobuf).size(), '\0');
                snapshot.read(bytes.data(), bytes.size());
                TraceRequire(snapshot.gcount() == static_cast<std::streamsize>(bytes.size()) &&
                                 !snapshot.bad(),
                             UbTraceCode::IO,
                             "read",
                             path.string(),
                             "Cannot read shared trace schema");
                const bool extra = snapshot.peek() != std::char_traits<char>::eof();
                TraceRequire(!snapshot.bad(),
                             UbTraceCode::IO,
                             "read",
                             path.string(),
                             "Cannot finish reading shared trace schema");
                TraceRequire(!extra && bytes == TraceSchemaBytes(config.batchedProtobuf),
                             UbTraceCode::CONFIG,
                             "schema",
                             path.string(),
                             "Shared trace schema differs from this rank");
            }
            if (config.worldSize > 1)
            {
                const auto rankDirectory = directory / ("rank_" + std::to_string(config.rank));
                TraceRequire(!std::filesystem::exists(rankDirectory) ||
                                 std::filesystem::is_empty(rankDirectory),
                             UbTraceCode::CONFIG,
                             "initialize",
                             rankDirectory.string(),
                             "Rank trace directory must be absent or empty");
                std::filesystem::create_directories(rankDirectory);
            }
        }
        m_state.store(State::ACTIVE, std::memory_order_release);
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return Fail(error.status);
    }
    catch (const std::filesystem::filesystem_error& error)
    {
        return Fail(UbTraceStatus::Error(UbTraceCode::IO,
                                         "initialize",
                                         config.outputRoot,
                                         error.what(),
                                         error.code().value()));
    }
}

UbTraceResult<UbTraceHandleBase>
UbTraceRecorder::GetStreamImpl(UbTraceKind kind, const UbTraceOwner& owner)
{
    if (GetState() != State::ACTIVE)
    {
        return {
            GetState() == State::FAILED
                ? Status()
                : UbTraceStatus::Error(UbTraceCode::STATE, "stream", "", "Recorder is not active"),
            {}};
    }

    struct Cache
    {
        uint64_t instance{0}, epoch{0};
        std::map<StreamKey, UbTraceHandleBase> handles;
    };

    thread_local Cache cache;
    if (cache.instance != m_instance || cache.epoch != m_epoch)
    {
        cache = {m_instance, m_epoch, {}};
    }
    const StreamKey key{kind, owner.node, owner.port, owner.tpn, owner.packetType};
    if (const auto cached = cache.handles.find(key); cached != cache.handles.end())
    {
        return {{}, cached->second};
    }
    try
    {
        TraceRequire(!m_config.batchedProtobuf || UbTraceBatchEncoder::Supports(kind),
                     UbTraceCode::CONFIG,
                     "stream",
                     "",
                     "Development batched trace does not support this family");
        auto basename = StreamBasename(kind, owner);
        if (kind == UbTraceKind::LIFECYCLE && m_config.worldSize > 1)
        {
            basename += "_rank_" + std::to_string(m_config.rank);
        }
        std::lock_guard<std::mutex> lock(m_mutex);
        auto& stream = m_streams[key];
        if (!stream)
        {
            stream = std::make_unique<Stream>();
            stream->owner = owner;
            if (m_config.batchedProtobuf)
            {
                if (kind == UbTraceKind::QUEUE)
                {
                    stream->queueBatch = std::make_unique<UbQueueBatchEncoder>();
                }
                else
                {
                    stream->encoder = std::make_unique<UbTraceBatchEncoder>(kind);
                }
            }
            stream->info.kind = kind;
            stream->info.path =
                basename + (m_config.format == UbTraceFormat::PROTOBUF ? ".pbtrace" : ".csv");
            auto root = std::filesystem::path(m_config.outputRoot);
            if (m_config.format == UbTraceFormat::PROTOBUF)
            {
                root /= "protobuf";
                if (m_config.worldSize > 1)
                {
                    stream->info.path =
                        "rank_" + std::to_string(m_config.rank) + "/" + stream->info.path;
                }
            }
            else if (kind == UbTraceKind::RELIABLE_REROUTING ||
                     kind == UbTraceKind::RELIABLE_REROUTING_OCCUPANCY)
            {
                root = root.parent_path() / "output";
            }
            stream->fullPath = (root / stream->info.path).string();
        }
        UbTraceHandleBase handle{m_instance, m_epoch, stream.get()};
        cache.handles.emplace(key, handle);
        return {{}, handle};
    }
    catch (const UbTraceFailure& error)
    {
        return {error.status, {}};
    }
}

template <typename RecordT>
UbTraceStatus
UbTraceRecorder::RecordImpl(const UbTraceHandleBase& handle,
                            const RecordT& record,
                            uint32_t executionOwner)
{
    if (GetState() != State::ACTIVE)
    {
        return GetState() == State::FAILED ? Status()
                                           : UbTraceStatus::Error(UbTraceCode::STATE,
                                                                  "record",
                                                                  "",
                                                                  "Recorder is not active");
    }
    if (handle.instance != m_instance || handle.epoch != m_epoch || !handle.stream)
    {
        return UbTraceStatus::Error(UbTraceCode::HANDLE,
                                    "record",
                                    "",
                                    "Stale or foreign trace handle");
    }
    auto& stream = *static_cast<Stream*>(handle.stream);
    try
    {
        std::lock_guard<std::mutex> lock(stream.mutex);
        ValidateRecord(record);
        if constexpr (std::is_same_v<RecordT, ns3::UbLifecycleTraceRecord>)
        {
            TraceRequire(stream.owner.node == record.ownerNode,
                         UbTraceCode::ENCODING,
                         "record",
                         stream.fullPath,
                         "Lifecycle record owner differs from stream");
        }
        uint64_t payloadBytes = 0;
        std::string bytes;
        if constexpr (std::is_same_v<RecordT, UbQueueTraceRecord>)
        {
            if (stream.queueBatch)
            {
                if (stream.executionOwner && *stream.executionOwner != executionOwner)
                {
                    if (auto status = FlushQueueBatch(stream); !status)
                    {
                        return Fail(status);
                    }
                    // A completed block may still be in the previous owner's writer chunk.
                    // Drain it before admitting any records from the new owner.
                    if (auto status = m_writer.FlushBytes(stream.sink); !status)
                    {
                        return Fail(status);
                    }
                }
                bytes = stream.queueBatch->Append(record, payloadBytes);
            }
        }
        if (!stream.encoder && !stream.queueBatch)
        {
            bytes = m_config.format == UbTraceFormat::PROTOBUF
                        ? EncodeTraceProtobuf(record, payloadBytes)
                        : EncodeTraceCsv(record);
        }
        if (!stream.sink.IsValid())
        {
            stream.sink = m_writer.ResolveTraceSink(stream.fullPath,
                                                    m_config.format == UbTraceFormat::PROTOBUF);
            const auto header = m_config.format == UbTraceFormat::PROTOBUF
                                    ? EncodeTraceProtobufHeader(stream.info.kind,
                                                                stream.info.path,
                                                                m_config.rank,
                                                                stream.owner,
                                                                m_config.batchedProtobuf)
                                    : std::string(TraceCsvHeader(stream.info.kind)) + '\n';
            if (auto status = m_writer.SetHeader(stream.sink, header); !status)
            {
                return Fail(status);
            }
        }
        TraceRequire(stream.info.recordCount != std::numeric_limits<uint64_t>::max() &&
                         payloadBytes <=
                             std::numeric_limits<uint64_t>::max() - stream.info.payloadBytes,
                     UbTraceCode::ENCODING,
                     "record",
                     stream.fullPath,
                     "Trace counters overflow");
        if (stream.encoder && stream.executionOwner && *stream.executionOwner != executionOwner)
        {
            if (auto status = m_writer.FlushDeferred(*stream.encoder, *stream.executionOwner);
                !status)
            {
                return Fail(status);
            }
        }
        auto status =
            stream.encoder
                ? m_writer.AppendDeferred(stream.sink, *stream.encoder, &record, executionOwner)
                : bytes.empty()
                      ? UbTraceStatus{}
                      : m_writer.AppendBytes(stream.sink, std::move(bytes), executionOwner);
        if (!status)
        {
            return Fail(status);
        }
        ++stream.info.recordCount;
        stream.info.payloadBytes += payloadBytes;
        stream.executionOwner = executionOwner;
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return Fail(error.status);
    }
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbPortTraceRecord>& handle,
                        const UbPortTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbTaskTraceRecord>& handle,
                        const UbTaskTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbPacketTraceRecord>& handle,
                        const UbPacketTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbAllPacketTraceRecord>& handle,
                        const UbAllPacketTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbQueueTraceRecord>& handle,
                        const UbQueueTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbTpgPhaseTraceRecord>& handle,
                        const UbTpgPhaseTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbPfcTraceRecord>& handle,
                        const UbPfcTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbPfcDynamicTraceRecord>& handle,
                        const UbPfcDynamicTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbCbfcTraceRecord>& handle,
                        const UbCbfcTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbDcqcnMarkTraceRecord>& handle,
                        const UbDcqcnMarkTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbDcqcnCnpTraceRecord>& handle,
                        const UbDcqcnCnpTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbDcqcnSenderTraceRecord>& handle,
                        const UbDcqcnSenderTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbCaqmAckTraceRecord>& handle,
                        const UbCaqmAckTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbCaqmSenderTraceRecord>& handle,
                        const UbCaqmSenderTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbTpDebugTraceRecord>& handle,
                        const UbTpDebugTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<ns3::UbLifecycleTraceRecord>& handle,
                        const ns3::UbLifecycleTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbReliableReroutingTraceRecord>& handle,
                        const UbReliableReroutingTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::Record(const UbTraceHandle<UbRecoveryOccupancyTraceRecord>& handle,
                        const UbRecoveryOccupancyTraceRecord& record,
                        uint32_t executionOwner)
{
    return RecordImpl(handle.base, record, executionOwner);
}

UbTraceStatus
UbTraceRecorder::FlushQueueBatch(Stream& stream)
{
    if (!stream.queueBatch)
    {
        return {};
    }
    try
    {
        uint64_t payload = 0;
        auto bytes = stream.queueBatch->Flush(payload);
        TraceRequire(payload <= std::numeric_limits<uint64_t>::max() - stream.info.payloadBytes,
                     UbTraceCode::ENCODING,
                     "queue-batch",
                     stream.fullPath,
                     "Trace payload counter overflow");
        if (!bytes.empty())
        {
            if (auto status = m_writer.AppendBytes(stream.sink,
                                                  std::move(bytes),
                                                  stream.executionOwner.value_or(0));
                !status)
            {
                return status;
            }
            stream.info.payloadBytes += payload;
        }
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return error.status;
    }
}

UbTraceResult<std::vector<UbTraceFileInfo>>
UbTraceRecorder::Finalize()
{
    if (GetState() == State::FINALIZED)
    {
        return {{}, m_finalFiles};
    }
    if (GetState() != State::ACTIVE)
    {
        return {GetState() == State::FAILED ? Status()
                                            : UbTraceStatus::Error(UbTraceCode::STATE,
                                                                   "finalize",
                                                                   "",
                                                                   "Recorder is not active"),
                {}};
    }
    for (auto& [key, stream] : m_streams)
    {
        (void)key;
        if (auto status = FlushQueueBatch(*stream); !status)
        {
            return {Fail(status), {}};
        }
    }
    if (auto status = m_writer.FlushAll(); !status)
    {
        return {Fail(status), {}};
    }
    for (auto& [key, stream] : m_streams)
    {
        (void)key;
        if (stream->info.recordCount && m_config.format == UbTraceFormat::PROTOBUF)
        {
            if (stream->encoder)
            {
                stream->info.payloadBytes = stream->encoder->PayloadBytes();
            }
            auto status = m_writer.AppendBytes(
                stream->sink,
                EncodeTraceProtobufFooter(stream->info.recordCount, stream->info.payloadBytes),
                0);
            if (!status)
            {
                return {Fail(status), {}};
            }
        }
    }
    auto status = m_writer.FlushAll();
    if (status)
    {
        status = m_writer.CloseAll();
    }
    if (!status)
    {
        return {Fail(status), {}};
    }
    for (const auto& [key, stream] : m_streams)
    {
        (void)key;
        if (stream->info.recordCount)
        {
            std::error_code error;
            stream->info.fileBytes = std::filesystem::file_size(stream->fullPath, error);
            if (error)
            {
                return {Fail(UbTraceStatus::Error(UbTraceCode::IO,
                                                  "file-size",
                                                  stream->fullPath,
                                                  error.message(),
                                                  error.value())),
                        {}};
            }
            m_finalFiles.push_back(stream->info);
        }
    }
    std::sort(m_finalFiles.begin(), m_finalFiles.end(), [](const auto& a, const auto& b) {
        return a.path < b.path;
    });
    m_state.store(State::FINALIZED, std::memory_order_release);
    return {{}, m_finalFiles};
}

UbTraceResult<std::string>
UbTraceRecorder::FinalizedRankJson() const
{
    if (GetState() != State::FINALIZED)
    {
        return {GetState() == State::FAILED ? Status()
                                            : UbTraceStatus::Error(UbTraceCode::STATE,
                                                                   "manifest",
                                                                   "",
                                                                   "Recorder is not finalized"),
                {}};
    }
    std::ostringstream json;
    json << "{\"rank\":" << m_config.rank << ",\"files\":[";
    bool first = true;
    for (const auto& file : m_finalFiles)
    {
        if (!first)
        {
            json << ',';
        }
        first = false;
        json << "{\"path\":" << JsonString(file.path)
             << ",\"trace_kind\":" << static_cast<uint32_t>(file.kind)
             << ",\"record_count\":" << file.recordCount
             << ",\"payload_bytes\":" << file.payloadBytes << ",\"file_bytes\":" << file.fileBytes
             << '}';
    }
    json << "]}";
    return {{}, json.str()};
}

UbTraceStatus
UbTraceRecorder::PublishLocalManifest()
{
    const auto report = FinalizedRankJson();
    if (!report.status)
    {
        return report.status;
    }
    return PublishManifest({report.value});
}

UbTraceStatus
UbTraceRecorder::PublishManifest(const std::vector<std::string>& rankReports)
{
    if (GetState() != State::FINALIZED)
    {
        return GetState() == State::FAILED ? Status()
                                           : UbTraceStatus::Error(UbTraceCode::STATE,
                                                                  "manifest",
                                                                  "",
                                                                  "Recorder is not finalized");
    }
    if (m_published || m_config.format == UbTraceFormat::CSV)
    {
        return {};
    }
    if (m_config.rank != 0 || rankReports.size() != m_config.worldSize)
    {
        return Fail(UbTraceStatus::Error(UbTraceCode::CONFIG,
                                         "manifest",
                                         "",
                                         "Rank zero requires a finalized report from every rank"));
    }
    std::ostringstream json;
    const unsigned version = m_config.batchedProtobuf ? 3 : 1;
    json << "{\"container_version\":" << version << ",\"schema_version\":" << version
         << ",\"schema_file\":\"schema.pb\",\"schema_sha256\":"
         << JsonString(TraceSchemaHashHex(m_config.batchedProtobuf))
         << ",\"layout\":" << JsonString(m_config.worldSize > 1 ? "mpi" : "local")
         << ",\"world_size\":" << m_config.worldSize << ",\"ranks\":[";
    for (uint32_t rank = 0; rank < rankReports.size(); ++rank)
    {
        // Reports come only from FinalizedRankJson, after cross-rank configuration agreement.
        const auto prefix = "{\"rank\":" + std::to_string(rank) + ",\"files\":[";
        if (rankReports[rank].rfind(prefix, 0) != 0)
        {
            return Fail(
                UbTraceStatus::Error(UbTraceCode::CONFIG,
                                     "manifest",
                                     "",
                                     "Finalized rank reports are not ordered and complete"));
        }
        if (rank)
        {
            json << ',';
        }
        json << rankReports[rank];
    }
    json << "]}\n";
    try
    {
        PublishBytes(std::filesystem::path(m_config.outputRoot) / "protobuf/manifest.json",
                     json.str());
        m_published = true;
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return Fail(error.status);
    }
}

void
UbTraceRecorder::Release()
{
    if (GetState() == State::RELEASED)
    {
        return;
    }
    m_writer.Discard();
    m_streams.clear();
    m_finalFiles.clear();
    m_published = false;
    ++m_epoch;
    m_state.store(State::RELEASED, std::memory_order_release);
}
} // namespace utils
