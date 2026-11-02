// SPDX-License-Identifier: GPL-2.0-only
// Replay Python-validated values through the production collection API.
// This program deliberately has no Protobuf input decoder or offline analysis kernel.
#include "../../src/unified-bus/model/trace/ub-trace-scalar-fields.h"

#include "ns3/ub-trace-recorder.h"

#include <array>
#include <bit>
#include <chrono>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace
{
void
Need(bool condition, const char* message)
{
    if (!condition)
    {
        throw std::runtime_error(message);
    }
}

void
Check(utils::UbTraceStatus status)
{
    if (!status)
    {
        throw std::runtime_error(status.operation + ": " + status.message);
    }
}

std::string
Read(std::istream& input, size_t size)
{
    std::string bytes(size, '\0');
    input.read(bytes.data(), size);
    Need(size_t(input.gcount()) == size, "truncated private typed replay input");
    return bytes;
}

template <typename T>
T
Unsigned(std::istream& input)
{
    const auto bytes = Read(input, sizeof(T));
    T value = 0;
    for (size_t i = 0; i < sizeof(T); ++i)
    {
        value |= T(static_cast<unsigned char>(bytes[i])) << (8 * i);
    }
    return value;
}

int64_t
Time(std::istream& input)
{
    return std::bit_cast<int64_t>(Unsigned<uint64_t>(input));
}

std::string
Label(std::istream& input)
{
    const auto size = Unsigned<uint32_t>(input);
    Need(size <= 0x7fffffff, "replay label exceeds original message limit");
    return Read(input, size);
}

template <typename T>
std::optional<T>
Optional(std::istream& input)
{
    const auto present = Unsigned<uint8_t>(input);
    const auto value = Unsigned<T>(input);
    Need(present <= 1 && (present || !value), "invalid private replay presence");
    return present ? std::optional<T>(value) : std::nullopt;
}

template <typename Value>
Value
ScalarInput(std::istream& input)
{
    if constexpr (std::is_same_v<Value, std::string>)
    {
        return Label(input);
    }
    else if constexpr (std::is_same_v<Value, double>)
    {
        return std::bit_cast<double>(Unsigned<uint64_t>(input));
    }
    else if constexpr (std::is_same_v<Value, bool>)
    {
        const auto value = Unsigned<uint8_t>(input);
        Need(value <= 1, "invalid private scalar bool");
        return value;
    }
    else if constexpr (std::is_enum_v<Value>)
    {
        const auto value = Unsigned<uint32_t>(input);
        Need(value <= std::numeric_limits<std::underlying_type_t<Value>>::max(),
             "private enum exceeds native width");
        return static_cast<Value>(value);
    }
    else if constexpr (std::is_signed_v<Value>)
    {
        return Time(input);
    }
    else
    {
        return Unsigned<Value>(input);
    }
}

template <typename Record>
void
Replay(const std::vector<Record>& rows,
       const utils::UbTraceOwner& owner,
       const std::filesystem::path& destination,
       utils::UbTraceFormat format,
       bool batched,
       bool changingOwner,
       size_t repetitions)
{
    for (size_t repetition = 0; repetition < repetitions; ++repetition)
    {
        const auto root = destination / ("run-" + std::to_string(repetition)) / "runlog";
        utils::UbTraceConfig config;
        config.format = format;
        config.outputRoot = root.string();
        config.batchedProtobuf = batched;
        if (changingOwner)
        {
            config.writer = {128, 4096, 2048, 1};
        }
        const auto start = std::chrono::steady_clock::now();
        const auto cpu = std::clock();
        utils::UbTraceRecorder recorder;
        Check(recorder.Initialize(config));
        using NativeRecord = std::remove_cvref_t<decltype(utils::trace_detail::OriginalScalarRecord(
            std::declval<const Record&>()))>;
        const auto stream = recorder.GetStream<NativeRecord>(owner);
        Check(stream.status);
        size_t index = 0;
        for (const auto& row : rows)
        {
            Check(recorder.Record(stream.value,
                                  utils::trace_detail::OriginalScalarRecord(row),
                                  changingOwner ? (index++ / 23) % 2 : 0));
        }
        Check(recorder.Finalize().status);
        if (format == utils::UbTraceFormat::PROTOBUF)
        {
            Check(recorder.PublishLocalManifest());
        }
        recorder.Release();
        const double cpuSeconds = double(std::clock() - cpu) / CLOCKS_PER_SEC;
        const double wall =
            std::chrono::duration<double>(std::chrono::steady_clock::now() - start).count();
        uint64_t bytes = 0;
        for (const auto& entry : std::filesystem::recursive_directory_iterator(root.parent_path()))
        {
            if (entry.is_regular_file())
            {
                bytes += entry.file_size();
            }
        }
        std::cout << "{\"repetition\":" << repetition << ",\"records\":" << rows.size()
                  << ",\"archive_bytes\":" << bytes << ",\"cpu_s\":" << cpuSeconds
                  << ",\"wall_s\":" << wall << "}\n";
    }
}
} // namespace

int
main(int argc, char** argv)
{
    try
    {
        Need(argc == 5, "usage: typed_record_replay INPUT OUTPUT FORMAT REPETITIONS");
        const std::string format = argv[3];
        const bool batched = format == "protobuf-batch" || format == "protobuf-batch-owner";
        Need(format == "csv" || format == "protobuf" || batched, "invalid replay format");
        const size_t repetitions = std::stoul(argv[4]);
        Need(repetitions > 0 && repetitions <= 10, "repetitions must be 1..10");
        const std::filesystem::path destination = argv[2];
        Need(!std::filesystem::exists(destination), "output already exists");
        std::ifstream input(argv[1], std::ios::binary);
        Need(Read(input, 8) == std::string("UTRPLY1\0", 8), "invalid private replay magic");
        const auto kind = Unsigned<uint32_t>(input);
        const auto count = Unsigned<uint32_t>(input);
        const auto node = Unsigned<uint32_t>(input);
        const auto port = Unsigned<uint32_t>(input);
        Need(kind >= 1 && kind <= 18 && count > 0 && count <= 1000000, "invalid replay bounds");
        Need((kind != 1 && kind != 2) || port == 0, "Task/Packet owner has no port");
        if (kind >= 7)
        {
            utils::trace_detail::WithScalarKind(
                static_cast<utils::UbTraceKind>(kind),
                [&](auto type) {
                    using R = typename decltype(type)::type;
                    std::vector<R> rows;
                    for (uint32_t i = 0; i < count; ++i)
                    {
                        R row;
                        utils::trace_detail::ScalarTime(row) = Time(input);
                        utils::trace_detail::VisitScalarFields(row, [&](unsigned, auto& value) {
                            using V = std::decay_t<decltype(value)>;
                            if constexpr (requires { value.has_value(); })
                            {
                                const auto present = Unsigned<uint8_t>(input);
                                auto parsed = ScalarInput<typename V::value_type>(input);
                                Need(present <= 1 &&
                                         (present || parsed == typename V::value_type{}),
                                     "invalid private scalar presence");
                                if (present)
                                {
                                    value = std::move(parsed);
                                }
                            }
                            else
                            {
                                value = ScalarInput<V>(input);
                            }
                        });
                        rows.push_back(std::move(row));
                    }
                    Need(input.peek() == std::char_traits<char>::eof(),
                         "trailing scalar replay input");
                    const utils::UbTraceOwner owner =
                        kind >= 17   ? utils::UbTraceOwner{}
                        : kind == 16 ? utils::UbTraceOwner{node, {}, {}, {}}
                        : kind <= 10 ? utils::UbTraceOwner{node, port, {}, {}}
                                     : utils::UbTraceOwner{node, {}, port, {}};
                    Replay(rows,
                           owner,
                           destination,
                           format == "csv" ? utils::UbTraceFormat::CSV
                                           : utils::UbTraceFormat::PROTOBUF,
                           batched,
                           format == "protobuf-batch-owner",
                           repetitions);
                });
            return 0;
        }
        std::vector<utils::UbTaskTraceRecord> tasks;
        std::vector<utils::UbPacketTraceRecord> packets;
        std::vector<utils::UbPortTraceRecord> ports;
        std::vector<utils::UbQueueTraceRecord> queues;
        std::vector<utils::UbAllPacketTraceRecord> paths;
        std::vector<utils::UbTpgPhaseTraceRecord> phases;
        const auto packetType = kind == 4 ? Label(input) : std::string{};
        for (uint32_t i = 0; i < count; ++i)
        {
            if (kind == 1)
            {
                utils::UbTaskTraceRecord row;
                row.timePs = Time(input);
                row.event = Label(input);
                row.taskId = Unsigned<uint32_t>(input);
                row.jettyNum = Optional<uint32_t>(input);
                row.taSsn = Optional<uint32_t>(input);
                tasks.push_back(std::move(row));
            }
            else if (kind == 2)
            {
                utils::UbPacketTraceRecord row;
                row.timePs = Time(input);
                row.event = Label(input);
                row.transport = Label(input);
                const std::array members{&utils::UbPacketTraceRecord::taskId,
                                         &utils::UbPacketTraceRecord::srcTpn,
                                         &utils::UbPacketTraceRecord::dstTpn,
                                         &utils::UbPacketTraceRecord::tpMsn,
                                         &utils::UbPacketTraceRecord::psn,
                                         &utils::UbPacketTraceRecord::portId,
                                         &utils::UbPacketTraceRecord::srcNode,
                                         &utils::UbPacketTraceRecord::dstNode,
                                         &utils::UbPacketTraceRecord::srcEntity,
                                         &utils::UbPacketTraceRecord::dstEntity,
                                         &utils::UbPacketTraceRecord::vl,
                                         &utils::UbPacketTraceRecord::taSsn,
                                         &utils::UbPacketTraceRecord::outPort,
                                         &utils::UbPacketTraceRecord::payloadBytes,
                                         &utils::UbPacketTraceRecord::taOpcode,
                                         &utils::UbPacketTraceRecord::packetType,
                                         &utils::UbPacketTraceRecord::peerType,
                                         &utils::UbPacketTraceRecord::traversalNode};
                for (const auto member : members)
                {
                    row.*member = Optional<uint32_t>(input);
                }
                packets.push_back(std::move(row));
            }
            else if (kind == 3)
            {
                utils::UbPortTraceRecord row;
                row.timePs = Time(input);
                row.event = static_cast<utils::UbPortTraceEvent>(Unsigned<uint32_t>(input));
                row.portId = Unsigned<uint32_t>(input);
                row.packetSizeBytes = Unsigned<uint32_t>(input);
                ports.push_back(row);
            }
            else if (kind == 4)
            {
                utils::UbAllPacketTraceRecord row;
                row.timePs = Time(input);
                row.packetUid = Unsigned<uint64_t>(input);
                row.psn = Optional<uint32_t>(input);
                row.src = Unsigned<uint32_t>(input);
                row.dst = Unsigned<uint32_t>(input);
                row.srcTpn = Optional<uint32_t>(input);
                row.dstTpn = Optional<uint32_t>(input);
                row.type = Label(input);
                const auto ack = Unsigned<uint8_t>(input);
                Need(ack <= 1, "invalid private ack presence");
                if (ack)
                {
                    row.ackInfo = Label(input);
                }
                row.sizeBytes = Unsigned<uint32_t>(input);
                row.taskId = Unsigned<uint32_t>(input);
                const auto hops = Unsigned<uint32_t>(input);
                Need(hops <= 10000000, "private path fixture too large");
                for (uint32_t j = 0; j < hops; ++j)
                {
                    utils::UbTracePathHop hop;
                    hop.node = Unsigned<uint32_t>(input);
                    hop.recvPort = Optional<uint32_t>(input);
                    hop.sendPort = Optional<uint32_t>(input);
                    if (const auto value = Optional<uint64_t>(input))
                    {
                        hop.recvTimeNs = std::bit_cast<int64_t>(*value);
                    }
                    if (const auto value = Optional<uint64_t>(input))
                    {
                        hop.sendTimeNs = std::bit_cast<int64_t>(*value);
                    }
                    row.path.push_back(hop);
                }
                paths.push_back(std::move(row));
            }
            else if (kind == 5)
            {
                utils::UbQueueTraceRecord row;
                row.timePs = Time(input);
                row.event = Label(input);
                row.source = Label(input);
                row.portId = Unsigned<uint32_t>(input);
                row.inPort = Optional<uint32_t>(input);
                row.priority = Optional<uint32_t>(input);
                row.outPortVoqBytes = Optional<uint64_t>(input);
                row.egressBytes = Optional<uint64_t>(input);
                row.totalBytes = Optional<uint64_t>(input);
                row.ingressOccupancyBytes = Optional<uint64_t>(input);
                queues.push_back(std::move(row));
            }
            else
            {
                utils::UbTpgPhaseTraceRecord row;
                row.timePs = Time(input);
                row.srcNode = Unsigned<uint32_t>(input);
                row.dstNode = Unsigned<uint32_t>(input);
                row.taskId = Unsigned<uint32_t>(input);
                row.memberCount = Unsigned<uint32_t>(input);
                row.initialIndex = Unsigned<uint32_t>(input);
                row.initialPort = Unsigned<uint16_t>(input);
                row.strategy = Label(input);
                Need(row.memberCount <= 10000000, "private member fixture too large");
                for (uint32_t j = 0; j < row.memberCount; ++j)
                {
                    row.memberPorts.push_back(Unsigned<uint16_t>(input));
                }
                phases.push_back(std::move(row));
            }
        }
        Need(input.peek() == std::char_traits<char>::eof(), "trailing private replay input");
        const auto selected =
            format != "csv" ? utils::UbTraceFormat::PROTOBUF : utils::UbTraceFormat::CSV;
        if (kind == 1)
        {
            Replay(tasks,
                   {node, {}, {}, {}},
                   destination,
                   selected,
                   batched,
                   format == "protobuf-batch-owner",
                   repetitions);
        }
        else if (kind == 2)
        {
            Replay(packets,
                   {node, {}, {}, {}},
                   destination,
                   selected,
                   batched,
                   format == "protobuf-batch-owner",
                   repetitions);
        }
        else if (kind == 3)
        {
            Replay(ports,
                   {node, port, {}, {}},
                   destination,
                   selected,
                   batched,
                   format == "protobuf-batch-owner",
                   repetitions);
        }
        else if (kind == 4)
        {
            Replay(paths,
                   {node, {}, {}, packetType},
                   destination,
                   selected,
                   batched,
                   format == "protobuf-batch-owner",
                   repetitions);
        }
        else if (kind == 5)
        {
            Replay(queues,
                   {node, port, {}, {}},
                   destination,
                   selected,
                   batched,
                   format == "protobuf-batch-owner",
                   repetitions);
        }
        else
        {
            Replay(phases,
                   {},
                   destination,
                   selected,
                   batched,
                   format == "protobuf-batch-owner",
                   repetitions);
        }
    }
    catch (const std::exception& error)
    {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
