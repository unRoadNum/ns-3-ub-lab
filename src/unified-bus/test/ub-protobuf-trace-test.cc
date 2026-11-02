// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/test.h"
#include "ns3/ub-trace-recorder.h"
#include "ns3/ub-utils.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <thread>
#include <type_traits>

using namespace ns3;
using namespace utils;

namespace utils
{
class UbTraceFailureStatusTest : public TestCase
{
  public:
    UbTraceFailureStatusTest()
        : TestCase("Trace I/O failures latch and never publish a success manifest")
    {
    }

    void DoRun() override
    {
        if (!UbTraceRecorder::ProtobufAvailable())
        {
            return;
        }
        for (const auto& [operation, batched] :
             std::vector<std::pair<std::string, bool>>{{"write", false},
                                                       {"flush", false},
                                                       {"close", false},
                                                       {"manifest", false},
                                                       {"write", true},
                                                       {"flush", true},
                                                       {"close", true},
                                                       {"manifest", true}})
        {
            UbTraceWriter writer;
            UbTraceRecorder recorder(writer);
            UbTraceConfig config;
            config.format = UbTraceFormat::PROTOBUF;
            config.outputRoot = CreateTempDirFilename(operation + (batched ? "-batch" : "-v1"));
            config.batchedProtobuf = batched;
            config.writer.chunkBytes = 1;
            if (batched)
            {
                config.writer.highWaterBytes = 256;
                config.writer.lowWaterBytes = 128;
            }
            auto status = recorder.Initialize(config);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            if (!status)
            {
                return;
            }
            auto handle = recorder.GetStream<UbPortTraceRecord>({7, 3, {}, {}});
            status = recorder.Record(handle.value, {1, UbPortTraceEvent::TX, 3, 9});
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            auto& file = writer.files.begin()->second;

            class FailingBuffer : public std::streambuf
            {
              public:
                bool failWrite{false};
                std::streambuf* underlying{nullptr};

                std::streamsize xsputn(const char* bytes, std::streamsize count) override
                {
                    return failWrite ? 0 : underlying->sputn(bytes, count);
                }

                int sync() override
                {
                    return -1;
                }
            } buffer;

            auto* original = static_cast<std::ostream&>(file.stream).rdbuf();
            if (operation == "write" || operation == "flush")
            {
                buffer.failWrite = operation == "write";
                buffer.underlying = original;
                static_cast<std::ostream&>(file.stream).rdbuf(&buffer);
                status = recorder.Record(handle.value, {2, UbPortTraceEvent::RX, 3, 11});
                static_cast<std::ostream&>(file.stream).rdbuf(original);
            }
            else if (operation == "close")
            {
                file.stream.setstate(std::ios::badbit);
                status = writer.CloseAll();
                NS_TEST_ASSERT_MSG_EQ(status.operation, "close", "Close failure is observable");
                status = recorder.Finalize().status;
            }
            else
            {
                status = recorder.Finalize().status;
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
                std::filesystem::create_directory(std::filesystem::path(config.outputRoot) /
                                                  "protobuf/manifest.json");
                status = recorder.PublishLocalManifest();
            }
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status),
                                  false,
                                  "Injected failure must propagate");
            NS_TEST_ASSERT_MSG_EQ(status.operation,
                                  (operation == "manifest" ? "rename" : operation),
                                  "Failure identifies the operation");
            const auto again = recorder.Finalize();
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(again.status),
                                  false,
                                  "Failed Finalize never retries");
            NS_TEST_ASSERT_MSG_EQ(again.status.operation,
                                  status.operation,
                                  "Original error is retained");
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(recorder.Record(handle.value, {})),
                                  false,
                                  "Failed recorder rejects subsequent records");
            NS_TEST_ASSERT_MSG_EQ(
                std::filesystem::is_regular_file(std::filesystem::path(config.outputRoot) /
                                                 "protobuf/manifest.json"),
                false,
                "Failed recorder cannot publish a successful manifest");
            recorder.Release();
            recorder.Release();
        }
    }
};
} // namespace utils

namespace
{
class UbProtobufPortTest : public TestCase
{
  public:
    UbProtobufPortTest()
        : TestCase("Port recorder preserves values and finalizes a lazy stream")
    {
    }

    void DoRun() override
    {
        const char* destination = std::getenv("UB_PROTOBUF_TEST_OUTPUT");
        const auto root = destination ? std::filesystem::path(destination)
                                      : std::filesystem::path(CreateTempDirFilename("port-trace"));
        UbTraceConfig config;
        config.outputRoot = root.string();
        config.format = UbTraceFormat::PROTOBUF;
        UbTraceRecorder recorder;
        const auto initialized = recorder.Initialize(config);
        if (!UbTraceRecorder::ProtobufAvailable())
        {
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(initialized), false, "OFF rejects Protobuf");
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::exists(root / "protobuf"),
                                  false,
                                  "Capability failure has no output side effects");
            return;
        }
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(initialized), true, initialized.message);
        const auto stream = recorder.GetStream<UbPortTraceRecord>({7, 3, {}, {}});
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(stream.status), true, stream.status.message);
        const auto path = root / "protobuf/PortTrace_node_7_port_3.pbtrace";
        NS_TEST_ASSERT_MSG_EQ(std::filesystem::exists(path), false, "A handle creates no file");
        const auto first =
            recorder.Record(stream.value, UbPortTraceRecord{1001, UbPortTraceEvent::TX, 3, 64});
        const auto second =
            recorder.Record(stream.value,
                            UbPortTraceRecord{1099511627776LL, UbPortTraceEvent::RX, 3, 0});
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(first), true, first.message);
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(second), true, second.message);
        const auto finished = recorder.Finalize();
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(finished.status), true, finished.status.message);
        NS_TEST_ASSERT_MSG_EQ(finished.value.size(),
                              1u,
                              "Only materialized streams are inventoried");
        NS_TEST_ASSERT_MSG_EQ(finished.value.front().recordCount, 2u, "Both records retained");
        const auto published = recorder.PublishLocalManifest();
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(published), true, published.message);
        const auto again = recorder.Finalize();
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(again.status), true, "Finalize is idempotent");
        const auto late = recorder.Record(stream.value, UbPortTraceRecord{});
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(late), false, "Late records never reopen output");
        recorder.Release();
        recorder.Release();
    }
};

struct WrongRecord
{
    static constexpr UbTraceKind KIND = UbTraceKind::TASK;
};

template <typename Handle>
concept AcceptsPort = requires(UbTraceRecorder& recorder, Handle handle, UbPortTraceRecord record) {
    recorder.Record(handle, record);
};
static_assert(AcceptsPort<UbTraceHandle<UbPortTraceRecord>>);
static_assert(!AcceptsPort<UbTraceHandle<WrongRecord>>);

class UbTraceHandleLifetimeTest : public TestCase
{
  public:
    UbTraceHandleLifetimeTest()
        : TestCase("Typed handles reject foreign and released epochs")
    {
    }

    void DoRun() override
    {
        UbTraceConfig config;
        config.outputRoot = CreateTempDirFilename("handles");
        UbTraceRecorder first, second;
        auto status = first.Initialize(config);
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
        auto handle = first.GetStream<UbPortTraceRecord>({0, 0, {}, {}});
        status = second.Initialize(config);
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(second.Record(handle.value, {})),
                              false,
                              "Foreign handle rejected");
        NS_TEST_ASSERT_MSG_EQ(
            static_cast<bool>(first.Record(UbTraceHandle<UbPortTraceRecord>{}, {})),
            false,
            "Default handle rejected before dereference");
        first.Release();
        status = first.Initialize(config);
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(first.Record(handle.value, {})),
                              false,
                              "Old epoch rejected");
        const auto unused = first.GetStream<UbPortTraceRecord>({0, 0, {}, {}});
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(unused.status), true, unused.status.message);
        const auto finished = first.Finalize();
        NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(finished.status), true, finished.status.message);
        NS_TEST_ASSERT_MSG_EQ(finished.value.empty(),
                              true,
                              "Only obtaining a stream leaves no file");
    }
};

class UbTraceReopenAndConcurrentTest : public TestCase
{
  public:
    UbTraceReopenAndConcurrentTest()
        : TestCase("Port frames survive FD reopen and concurrent submissions")
    {
    }

    void DoRun() override
    {
        if (!UbTraceRecorder::ProtobufAvailable())
        {
            return;
        }
        const char* destination = std::getenv("UB_PROTOBUF_TEST_OUTPUT");
        for (const bool batched : {false, true})
        {
            for (const bool concurrent : {false, true})
            {
                UbTraceWriter writer;
                UbTraceRecorder recorder(writer);
                UbTraceConfig config;
                config.format = UbTraceFormat::PROTOBUF;
                config.batchedProtobuf = batched;
                const uint32_t records = batched ? 1025 : 200;
                const std::string label = concurrent ? "concurrent" : "reopen";
                auto output = destination ? std::filesystem::path(destination)
                                          : std::filesystem::path(CreateTempDirFilename(
                                                label + (batched ? "-batch" : "")));
                if (batched)
                {
                    output /= "batch";
                }
                output /= label;
                if (batched)
                {
                    output /= "runlog";
                }
                config.outputRoot = output.string();
                config.writer.chunkBytes = 1;
                config.writer.maxOpenFiles = concurrent ? 4 : 1;
                auto status = recorder.Initialize(config);
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
                std::atomic<uint32_t> failures{0};
                const auto emit = [&](uint32_t owner, uint32_t sequence) {
                    auto stream = recorder.GetStream<UbPortTraceRecord>({owner, 0, {}, {}});
                    if (!stream.status ||
                        !recorder.Record(stream.value,
                                         {sequence, UbPortTraceEvent::TX, 0, sequence},
                                         owner))
                    {
                        ++failures;
                    }
                };
                if (concurrent)
                {
                    std::vector<std::thread> producers;
                    for (uint32_t owner = 0; owner < 4; ++owner)
                    {
                        producers.emplace_back([&, owner] {
                            for (uint32_t i = 0; i < records; ++i)
                            {
                                emit(owner, i);
                            }
                        });
                    }
                    for (auto& producer : producers)
                    {
                        producer.join();
                    }
                }
                else
                {
                    for (uint32_t i = 0; i < records; ++i)
                    {
                        for (uint32_t owner = 0; owner < 4; ++owner)
                        {
                            emit(owner, i);
                        }
                    }
                }
                NS_TEST_ASSERT_MSG_EQ(failures.load(), 0u, "Every synchronous submission succeeds");
                const auto finished = recorder.Finalize();
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(finished.status),
                                      true,
                                      finished.status.message);
                NS_TEST_ASSERT_MSG_EQ(finished.value.size(), 4u, "Every stream is returned");
                for (const auto& file : finished.value)
                {
                    NS_TEST_ASSERT_MSG_EQ(file.recordCount,
                                          records,
                                          "Every accepted record counted");
                }
                status = recorder.PublishLocalManifest();
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
                const auto snapshot = writer.GetTraceWriterStorageSnapshot();
                NS_TEST_ASSERT_MSG_EQ((snapshot.peakOpenFiles <= config.writer.maxOpenFiles),
                                      true,
                                      "Descriptor budget is honored");
                if (!concurrent)
                {
                    NS_TEST_ASSERT_MSG_EQ((snapshot.lruCloseCount > (batched ? 3u : 700u)),
                                          true,
                                          "Real LRU reopens exercised");
                }
            }
        }
    }
};

class UbTracePathValuesTest : public TestCase
{
  public:
    UbTracePathValuesTest()
        : TestCase("Path, queue and TPG records preserve boundary values and ordered observations")
    {
    }

    void DoRun() override
    {
        const char* destination = std::getenv("UB_PROTOBUF_TEST_OUTPUT");
        const auto root = destination ? std::filesystem::path(destination) / "path-values"
                                      : std::filesystem::path(CreateTempDirFilename("path-values"));
        for (const auto format : {UbTraceFormat::CSV, UbTraceFormat::PROTOBUF})
        {
            if (format == UbTraceFormat::PROTOBUF && !UbTraceRecorder::ProtobufAvailable())
            {
                continue;
            }
            UbTraceRecorder recorder;
            UbTraceConfig config;
            config.format = format;
            config.outputRoot = (root / (format == UbTraceFormat::CSV ? "csv" : "pb")).string();
            auto status = recorder.Initialize(config);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            const auto packet = recorder.GetStream<UbAllPacketTraceRecord>({7, {}, {}, "ACK"});
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(packet.status), true, packet.status.message);
            UbAllPacketTraceRecord record{
                .timePs = INT64_MAX,
                .packetUid = UINT64_MAX,
                .psn = 0,
                .src = 7,
                .dst = 0,
                .srcTpn = 0,
                .dstTpn = 0,
                .type = "SACK",
                .ackInfo = "free, \"ack\"",
                .sizeBytes = 0,
                .taskId = 0,
                .path = {{7, {}, 0, {}, 0}, {0, 0, 3, 0, INT64_MAX}, {1, 0, {}, INT64_MAX, {}}}};
            status = recorder.Record(packet.value, record);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            auto tpg = recorder.GetStream<UbTpgPhaseTraceRecord>({});
            status = recorder.Record(tpg.value, {0, 7, 0, 0, 3, 2, 5, "free, strategy", {5, 0, 5}});
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            auto queue = recorder.GetStream<UbQueueTraceRecord>({7, 0, {}, {}});
            status = recorder.Record(queue.value,
                                     {.timePs = 0,
                                      .event = "Queue Update",
                                      .source = "ingress",
                                      .portId = 0,
                                      .inPort = 0,
                                      .priority = 0,
                                      .ingressOccupancyBytes = UINT64_MAX});
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            const auto finished = recorder.Finalize();
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(finished.status),
                                  true,
                                  finished.status.message);
            if (format == UbTraceFormat::PROTOBUF)
            {
                status = recorder.PublishLocalManifest();
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            }
            recorder.Release();
            config.outputRoot += "-invalid";
            status = recorder.Initialize(config);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            const auto bad = recorder.GetStream<UbAllPacketTraceRecord>({7, {}, {}, "ACK"});
            record.path.front().sendTimeNs.reset();
            status = recorder.Record(bad.value, record);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status),
                                  false,
                                  "Missing paired endpoint is rejected");
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(recorder.Finalize().status),
                                  false,
                                  "Invalid record cannot finalize successfully");
        }
    }
};

} // namespace

namespace utils
{
class UbPathTraceCallbacksTest : public TestCase
{
  public:
    UbPathTraceCallbacksTest()
        : TestCase("Path and TPG callbacks preserve all three stream types across encodings")
    {
    }

    void DoRun() override
    {
        // Reuse the existing algorithm-callback fixture's global save/restore boundary.
        UbUtils::Get()->Destroy();
        UbUtils::FinalizeTrace();
        const std::vector<std::string> globals = {"UB_TRACE_FORMAT",
                                                  "UB_TRACE_BATCH_DEVELOPMENT",
                                                  "UB_TRACE_ENABLE",
                                                  "UB_RECORD_PKT_TRACE",
                                                  "UB_TPG_PHASE_TRACE_ENABLE"};
        std::vector<std::pair<GlobalValue*, StringValue>> saved;
        for (auto it = GlobalValue::Begin(); it != GlobalValue::End(); ++it)
        {
            if (std::find(globals.begin(), globals.end(), (*it)->GetName()) != globals.end())
            {
                StringValue value;
                (*it)->GetValue(value);
                saved.emplace_back(*it, value);
            }
        }
        const char* destination = std::getenv("UB_PROTOBUF_PATH_CALLBACK_OUTPUT");
        const auto root = destination
                              ? std::filesystem::path(destination)
                              : std::filesystem::path(CreateTempDirFilename("path-callbacks"));
        for (const std::string encoding : {"csv", "protobuf", "protobuf-batch"})
        {
            if (encoding != "csv" && !UbTraceRecorder::ProtobufAvailable())
            {
                continue;
            }
            const auto caseDir = root / encoding;
            std::filesystem::create_directories(caseDir / "runlog");
            GlobalValue::Bind("UB_TRACE_FORMAT",
                              StringValue(encoding == "csv" ? "csv" : "protobuf"));
            GlobalValue::Bind("UB_TRACE_BATCH_DEVELOPMENT",
                              BooleanValue(encoding == "protobuf-batch"));
            GlobalValue::Bind("UB_TRACE_ENABLE", BooleanValue(true));
            GlobalValue::Bind("UB_RECORD_PKT_TRACE", BooleanValue(false));
            GlobalValue::Bind("UB_TPG_PHASE_TRACE_ENABLE", BooleanValue(false));
            UbUtils::SetTracePathForTest(caseDir.string());
            UbUtils::TpgPhaseCreateNotify(7, 9, 0, 3, 2, 5, {5, 0, 5}, "free, strategy");
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::is_empty(caseDir / "runlog"),
                                  true,
                                  "Disabled TPG gate cannot create streams");
            GlobalValue::Bind("UB_RECORD_PKT_TRACE", BooleanValue(true));
            GlobalValue::Bind("UB_TPG_PHASE_TRACE_ENABLE", BooleanValue(true));
            for (uint32_t i = 0; i < 1025; ++i)
            {
                UbPacketTraceTag tag;
                if (i % 2)
                {
                    tag.AddPortSendTrace(7, 0, 0);
                    tag.AddPortRecvTrace(9, 3, i);
                }
                UbUtils::TpRecvNotify(i, 0, 7, 9, 0, 0, PacketType::PACKET, 0, 0, "", tag);
                UbUtils::TpRecvNotify(i, 0, 7, 9, 0, 0, PacketType::ACK, 0, 0, "free, ack", tag);
                UbUtils::LdstRecvNotify(i, 7, 9, PacketType::CONTROL_FRAME, 0, 0, tag);
                UbUtils::TpgPhaseCreateNotify(7, 9, i, 3, 2, 5, {5, 0, 5}, "free, strategy");
            }
            UbUtils::FinalizeTrace();
        }
        UbUtils::SetTracePathForTest("");
        for (const auto& [global, value] : saved)
        {
            global->SetValue(value);
        }
    }
};
} // namespace utils

namespace
{

class UbAlgorithmTraceValuesTest : public TestCase
{
  public:
    UbAlgorithmTraceValuesTest()
        : TestCase("Algorithm trace callbacks preserve signed, boolean and rounded observations")
    {
    }

    void DoRun() override
    {
        const char* requested = std::getenv("UB_PROTOBUF_ALGORITHM_REPETITIONS");
        const auto repetitions = requested ? std::stoul(requested) : 1;
        NS_TEST_ASSERT_MSG_EQ((repetitions >= 1 && repetitions <= 2048),
                              true,
                              "Bounded callback repetitions");
        if (repetitions < 1 || repetitions > 2048)
        {
            return;
        }
        UbUtils::Get()->Destroy(); // Instantiate the existing runtime globals first.
        UbUtils::FinalizeTrace();
        const std::vector<std::string> globals = {"UB_TRACE_FORMAT",
                                                  "UB_TRACE_BATCH_DEVELOPMENT",
                                                  "UB_TRACE_ENABLE",
                                                  "UB_FLOW_CONTROL_TRACE_ENABLE",
                                                  "UB_CONGESTION_CONTROL_TRACE_ENABLE",
                                                  "UB_TP_DEBUG_ENABLE",
                                                  "UB_TP_DEBUG_NODE_ID",
                                                  "UB_TP_DEBUG_TPN",
                                                  "UB_TP_DEBUG_START_NS",
                                                  "UB_TP_DEBUG_END_NS"};
        std::vector<std::pair<GlobalValue*, StringValue>> saved;
        for (auto it = GlobalValue::Begin(); it != GlobalValue::End(); ++it)
        {
            if (std::find(globals.begin(), globals.end(), (*it)->GetName()) != globals.end())
            {
                StringValue value;
                (*it)->GetValue(value);
                saved.emplace_back(*it, value);
            }
        }
        const char* destination = std::getenv("UB_PROTOBUF_ALGORITHM_OUTPUT");
        const auto root = destination ? std::filesystem::path(destination)
                                      : std::filesystem::path(CreateTempDirFilename("algorithms"));
        const std::vector<std::string> streams = {"PfcTrace_node_5_port_0",
                                                  "PfcDynamicTrace_node_5_port_0",
                                                  "CbfcTrace_node_5_port_0",
                                                  "DcqcnMarkTrace_node_5_port_0",
                                                  "DcqcnCnpTrace_node_5_tpn_9",
                                                  "DcqcnSenderTrace_node_5_tpn_9",
                                                  "CaqmAckTrace_node_5_tpn_9",
                                                  "CaqmSenderTrace_node_5_tpn_9",
                                                  "TpDebugTrace_node_5_tpn_9"};
        for (const std::string format : {"csv", "protobuf", "protobuf-batch"})
        {
            if (format != "csv" && !UbTraceRecorder::ProtobufAvailable())
            {
                continue;
            }
            const auto caseDir = root / format;
            std::filesystem::create_directories(caseDir / "runlog");
            GlobalValue::Bind("UB_TRACE_FORMAT", StringValue(format == "csv" ? "csv" : "protobuf"));
            GlobalValue::Bind("UB_TRACE_BATCH_DEVELOPMENT",
                              BooleanValue(format == "protobuf-batch"));
            GlobalValue::Bind("UB_TRACE_ENABLE", BooleanValue(true));
            GlobalValue::Bind("UB_FLOW_CONTROL_TRACE_ENABLE", BooleanValue(false));
            GlobalValue::Bind("UB_CONGESTION_CONTROL_TRACE_ENABLE", BooleanValue(false));
            GlobalValue::Bind("UB_TP_DEBUG_ENABLE", BooleanValue(false));
            UbUtils::SetTracePathForTest(caseDir.string());
            UbUtils::PfcStateNotify(5, 0, "PAUSE", 7, 0);
            UbUtils::DcqcnMarkNotify(5, 0, 0, 0.5);
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::is_empty(caseDir / "runlog"),
                                  true,
                                  "Disabled callbacks cannot materialize streams");
            GlobalValue::Bind("UB_FLOW_CONTROL_TRACE_ENABLE", BooleanValue(true));
            GlobalValue::Bind("UB_CONGESTION_CONTROL_TRACE_ENABLE", BooleanValue(true));
            GlobalValue::Bind("UB_TP_DEBUG_ENABLE", BooleanValue(true));
            GlobalValue::Bind("UB_TP_DEBUG_NODE_ID", UintegerValue(5));
            GlobalValue::Bind("UB_TP_DEBUG_TPN", UintegerValue(9));
            GlobalValue::Bind("UB_TP_DEBUG_START_NS", UintegerValue(0));
            GlobalValue::Bind("UB_TP_DEBUG_END_NS", UintegerValue(0));
            for (unsigned repetition = 0; repetition < repetitions; ++repetition)
            {
                GlobalValue::Bind("UB_TRACE_ENABLE", BooleanValue(true));
                UbUtils::PfcStateNotify(5, 0, "free, \"action\"", 7, UINT64_MAX);
                UbUtils::PfcDynamicStateNotify(5, 0, 7, 0, 1, 2, 3, 4, true);
                UbUtils::PfcDynamicStateNotify(5, 0, 7, 0, 0, 0, 0, 0, false);
                UbUtils::CbfcStateNotify(5, 0, "BLOCK", 7, -1, 320, 160);
                for (const std::string action : {"CREDIT_LEVEL", "CREDIT_RESTORE", "CONTROL_SEND"})
                {
                    UbUtils::CbfcStateNotify(5, 1, action, 0, -1, 320, 160);
                }
                UbUtils::CbfcCreditRestoreTraceNotify(5, 0, {INT32_MIN, 0, INT32_MAX}, 80);
                UbUtils::CbfcCreditLevelNotify(5, 0, "free, reason", 0, -2, -3, 160);
                UbUtils::CbfcControlSendNotify(5, 0, "return", -1, 0, {-2, 0}, {1, 2, 3}, 1);
                for (const double value : {0.0,
                                           -0.0,
                                           0.0000005,
                                           std::nextafter(0.0000005, 0.0),
                                           std::nextafter(0.0000005, 1.0),
                                           0.1234565,
                                           std::nextafter(0.1234565, 0.0),
                                           std::nextafter(0.1234565, 1.0),
                                           0.9999995,
                                           1.0,
                                           1e-300,
                                           -0.0000005})
                {
                    UbUtils::DcqcnMarkNotify(5, 0, UINT64_MAX, value);
                    UbUtils::DcqcnSenderStateNotify(5,
                                                    9,
                                                    "free, reason",
                                                    value,
                                                    UINT64_MAX,
                                                    0,
                                                    UINT64_MAX,
                                                    UINT32_MAX,
                                                    0);
                }
                UbUtils::DcqcnCnpNotify(5, 9, "receive", 255, true);
                UbUtils::DcqcnCnpNotify(5, 9, "send", 0, false);
                UbUtils::CaqmAckNotify(5, 9, 0, UINT32_MAX, 255, 255, UINT16_MAX);
                UbUtils::CaqmAckNotify(5, 9, 0, 0, 0, 0, 0); // Existing suppression.
                UbUtils::CaqmSenderStateNotify(5, 9, 0, UINT32_MAX, 0, 0, 255, false, UINT16_MAX);
                UbUtils::CaqmSenderStateNotify(5, 9, 0, 0, 0, 0, 0, true, 0); // Existing
                                                                              // suppression.
                GlobalValue::Bind("UB_TRACE_ENABLE",
                                  BooleanValue(false)); // Debug independent of master.
                UbUtils::TpDebugStateNotify(5,
                                            9,
                                            "free, debug",
                                            UINT64_MAX,
                                            0,
                                            UINT64_MAX,
                                            0,
                                            true,
                                            false,
                                            true,
                                            UINT32_MAX,
                                            0,
                                            0,
                                            UINT32_MAX);
            }
            UbUtils::FinalizeTrace();
            const auto directory = caseDir / "runlog" / (format != "csv" ? "protobuf" : "");
            for (const auto& stream : streams)
            {
                NS_TEST_ASSERT_MSG_EQ(
                    std::filesystem::exists(directory /
                                            (stream + (format != "csv" ? ".pbtrace" : ".csv"))),
                    true,
                    "Every callback family is recorded");
            }
        }
        UbUtils::SetTracePathForTest("");
        for (const auto& [global, value] : saved)
        {
            global->SetValue(value);
        }
    }
};

class UbCbfcFreeActionTest : public TestCase
{
  public:
    UbCbfcFreeActionTest()
        : TestCase("CBFC state action text cannot choose another observation shape")
    {
    }

    void DoRun() override
    {
        for (const auto format : {UbTraceFormat::CSV, UbTraceFormat::PROTOBUF})
        {
            if (format == UbTraceFormat::PROTOBUF && !UbTraceRecorder::ProtobufAvailable())
            {
                continue;
            }
            for (const std::string action : {"CREDIT_LEVEL", "CREDIT_RESTORE", "CONTROL_SEND"})
            {
                UbTraceRecorder recorder;
                UbTraceConfig config;
                config.format = format;
                config.outputRoot =
                    CreateTempDirFilename(action + (format == UbTraceFormat::CSV ? "csv" : "pb"));
                auto status = recorder.Initialize(config);
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
                auto stream = recorder.GetStream<UbCbfcTraceRecord>({5, 1, {}, {}});
                status = recorder.Record(stream.value,
                                         {.timePs = 0,
                                          .event = "CBFC",
                                          .action = action,
                                          .vl = 0,
                                          .availableCreditBytes = -160,
                                          .nextPacketBytes = 320,
                                          .creditCellBytes = 160});
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status),
                                      true,
                                      "Free action retains state observation shape");
            }
        }
    }
};

class UbReroutingTraceValuesTest : public TestCase
{
  public:
    UbReroutingTraceValuesTest()
        : TestCase(
              "Rerouting callbacks retain sentinel, boundary counters and independent occupancy")
    {
    }

    void DoRun() override
    {
        const char* requested = std::getenv("UB_PROTOBUF_TERMINAL_REPETITIONS");
        const auto repetitions = requested ? std::stoul(requested) : 1;
        NS_TEST_ASSERT_MSG_EQ((repetitions >= 1 && repetitions <= 2048),
                              true,
                              "Bounded callback repetitions");
        if (repetitions < 1 || repetitions > 2048)
        {
            return;
        }
        UbUtils::Get()->Destroy();
        UbUtils::FinalizeTrace();
        StringValue oldFormat;
        BooleanValue oldMaster, oldPacket, oldBatch;
        GlobalValue::GetValueByName("UB_TRACE_FORMAT", oldFormat);
        GlobalValue::GetValueByName("UB_TRACE_BATCH_DEVELOPMENT", oldBatch);
        GlobalValue::GetValueByName("UB_TRACE_ENABLE", oldMaster);
        GlobalValue::GetValueByName("UB_PACKET_TRACE_ENABLE", oldPacket);
        const char* destination = std::getenv("UB_PROTOBUF_REROUTING_OUTPUT");
        const auto root = destination ? std::filesystem::path(destination)
                                      : std::filesystem::path(CreateTempDirFilename("rerouting"));
        for (const std::string format : {"csv", "protobuf", "protobuf-batch"})
        {
            if (format != "csv" &&
                (!UbTraceRecorder::ProtobufAvailable() || std::getenv("UB_REROUTING_CSV_BASELINE")))
            {
                continue;
            }
            const auto caseDir = root / format;
            std::filesystem::create_directories(caseDir / "runlog");
            GlobalValue::Bind("UB_TRACE_FORMAT", StringValue(format == "csv" ? "csv" : "protobuf"));
            GlobalValue::Bind("UB_TRACE_BATCH_DEVELOPMENT",
                              BooleanValue(format == "protobuf-batch"));
            GlobalValue::Bind("UB_TRACE_ENABLE", BooleanValue(false));
            GlobalValue::Bind("UB_PACKET_TRACE_ENABLE", BooleanValue(true));
            UbUtils::SetTracePathForTest(caseDir.string());
            UbReliableReroutingEvent record;
            record.nodeId = UINT32_MAX;
            record.portId = 0;
            record.event = "lastack_receive";
            record.attemptId = UINT64_MAX;
            record.oldOutput = 0;
            record.newOutput = UINT32_MAX - 1;
            record.sourceNode = 0;
            record.destinationPort = 0;
            record.receiveNext = 0;
            record.copy = UINT32_MAX;
            record.owner = "retry";
            record.retryPackets = UINT64_MAX;
            record.pendingBytes = UINT64_MAX;
            record.inFlightBytes = UINT64_MAX;
            record.failedEgressPackets = UINT64_MAX;
            record.recoveryVoqBytes = UINT64_MAX;
            UbUtils::ReliableReroutingNotify(record);
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::is_empty(caseDir / "runlog"),
                                  true,
                                  "Master gate suppresses rerouting state");
            NS_TEST_ASSERT_MSG_EQ(
                std::filesystem::exists(caseDir / "output/reliable_rerouting.csv"),
                false,
                "Suppressed CSV raw stream remains absent");
            GlobalValue::Bind("UB_TRACE_ENABLE", BooleanValue(true));
            GlobalValue::Bind("UB_PACKET_TRACE_ENABLE", BooleanValue(false));
            UbUtils::ReliableReroutingNotify(record);
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::is_empty(caseDir / "runlog"),
                                  true,
                                  "Packet gate suppresses rerouting state");
            NS_TEST_ASSERT_MSG_EQ(
                std::filesystem::exists(caseDir / "output/reliable_rerouting.csv"),
                false,
                "Packet gate also suppresses CSV output");
            GlobalValue::Bind("UB_PACKET_TRACE_ENABLE", BooleanValue(true));
            const auto original = record;
            for (unsigned repetition = 0; repetition < repetitions; ++repetition)
            {
                record = original;
                UbUtils::ReliableReroutingNotify(record);
                record.event = "ownership_transfer";
                record.oldOutput = UB_REROUTING_NO_OUTPUT;
                record.newOutput = UB_REROUTING_NO_OUTPUT;
                UbUtils::ReliableReroutingNotify(record);
            }
            GlobalValue::Bind("UB_TRACE_ENABLE", BooleanValue(false));
            GlobalValue::Bind("UB_PACKET_TRACE_ENABLE", BooleanValue(false));
            for (uint32_t index = 0; index < static_cast<uint32_t>(UbRecoveryStage::COUNT); ++index)
            {
                UbRecoveryOccupancyEvent occupancy;
                occupancy.nodeId = UINT32_MAX;
                occupancy.portId = 0;
                occupancy.stage =
                    UbReliableRerouting::GetStageName(static_cast<UbRecoveryStage>(index));
                occupancy.state = "RECOVERING";
                occupancy.event = "voq_handoff";
                occupancy.source = "failed_egress";
                occupancy.occupancy = {0, UINT64_MAX, UINT64_MAX, UINT64_MAX};
                for (unsigned repetition = 0; repetition < repetitions; ++repetition)
                {
                    UbUtils::ReliableReroutingOccupancyNotify(occupancy, false);
                }
                occupancy.event = "summary";
                UbUtils::ReliableReroutingOccupancyNotify(occupancy, true);
            }
            UbUtils::Get()->Destroy();
            Simulator::Destroy();
            UbUtils::FinalizeTrace();
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::exists(
                                      caseDir / "output/reliable_rerouting_occupancy_summary.csv"),
                                  true,
                                  "Summary remains CSV independently of raw format and gates");
        }
        GlobalValue::Bind("UB_TRACE_FORMAT", oldFormat);
        GlobalValue::Bind("UB_TRACE_BATCH_DEVELOPMENT", oldBatch);
        GlobalValue::Bind("UB_TRACE_ENABLE", oldMaster);
        GlobalValue::Bind("UB_PACKET_TRACE_ENABLE", oldPacket);
        UbUtils::SetTracePathForTest("");
    }
};

class UbLifecycleTraceValuesTest : public TestCase
{
  public:
    UbLifecycleTraceValuesTest()
        : TestCase("Lifecycle batches retain signed counters, order and destroy-time observations")
    {
    }

    void DoRun() override
    {
        const char* requested = std::getenv("UB_PROTOBUF_TERMINAL_REPETITIONS");
        const auto repetitions = requested ? std::stoul(requested) : 1;
        NS_TEST_ASSERT_MSG_EQ((repetitions >= 1 && repetitions <= 2048),
                              true,
                              "Bounded callback repetitions");
        if (repetitions < 1 || repetitions > 2048)
        {
            return;
        }
        // Reuse the summary record shape from UbLifecycleTraceBatchEncodingTest.
        UbLifecycleTraceRecord first{10,
                                     7,
                                     41,
                                     UbLifecycleTraceRecordType::SUMMARY,
                                     UbLifecycleResourceKind::RTP_ENDPOINT,
                                     12,
                                     3,
                                     UbLifecycleTraceSubjectKind::RESOURCE,
                                     12,
                                     UbLifecycleTraceEvent::SUMMARY_ACTIVE_WORK_LEASES,
                                     UbLifecycleTrace::NOT_APPLICABLE,
                                     UbLifecycleTrace::NOT_APPLICABLE,
                                     9,
                                     UbLifecycleTraceOutcome::NONE,
                                     UbLifecycleTraceReason::NONE,
                                     UbLifecycleTraceSite::COORDINATOR_SUMMARY};
        auto second = first;
        second.ownerSequence = 42;
        second.event = UbLifecycleTraceEvent::SUMMARY_SUCCESSFUL_TERMINALS;
        auto last = second;
        last.timeNs = INT64_MIN;
        last.ownerSequence = UINT64_MAX;
        last.localId = UINT64_MAX;
        last.generation = UINT64_MAX;
        last.before = INT64_MIN;
        last.delta = -9;
        last.after = INT64_MAX;
        const char* destination = std::getenv("UB_PROTOBUF_LIFECYCLE_OUTPUT");
        const auto root = destination ? std::filesystem::path(destination)
                                      : std::filesystem::path(CreateTempDirFilename("lifecycle"));
        for (const std::string encoding : {"csv", "protobuf", "protobuf-batch"})
        {
            const auto format = encoding == "csv" ? UbTraceFormat::CSV : UbTraceFormat::PROTOBUF;
            if (format == UbTraceFormat::PROTOBUF && !UbTraceRecorder::ProtobufAvailable())
            {
                continue;
            }
            UbTraceRecorder recorder;
            UbTraceConfig config;
            config.format = format;
            config.batchedProtobuf = encoding == "protobuf-batch";
            config.outputRoot = (root / encoding / "runlog").string();
            auto status = recorder.Initialize(config);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            const auto handle = recorder.GetStream<UbLifecycleTraceRecord>({7, {}, {}, {}});
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(handle.status), true, handle.status.message);
            UbLifecycleTrace::Configure(
                config.outputRoot,
                UbLifecycleTraceLevel::DETAIL,
                3,
                1,
                0,
                false,
                {},
                [&](const UbLifecycleTraceRecord& record) {
                    auto result = recorder.Record(handle.value, record);
                    NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(result), true, result.message);
                });
            UbLifecycleTrace::PrepareOwner(7);
            for (unsigned repetition = 0; repetition < repetitions; ++repetition)
            {
                UbLifecycleTrace::EmitBatch({first, second});
            }
            // A real simulator destroy callback must be observed before the caller finalizes.
            Simulator::ScheduleDestroy([last] { UbLifecycleTrace::Emit(last); });
            Simulator::Run();
            Simulator::Destroy();
            UbLifecycleTrace::Reset();
            const auto finished = recorder.Finalize();
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(finished.status),
                                  true,
                                  finished.status.message);
            NS_TEST_ASSERT_MSG_EQ(finished.value.size(), 1u, "One lazy owner stream");
            NS_TEST_ASSERT_MSG_EQ(finished.value.front().recordCount,
                                  2 * repetitions + 1,
                                  "Destroy callback retained");
            const auto path =
                std::filesystem::path(config.outputRoot) / finished.value.front().path;
            const auto actualPath = format == UbTraceFormat::CSV
                                        ? path
                                        : std::filesystem::path(config.outputRoot) / "protobuf" /
                                              finished.value.front().path;
            const auto size = std::filesystem::file_size(actualPath);
            const auto modified = std::filesystem::last_write_time(actualPath);
            status = recorder.Finalize().status;
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::file_size(actualPath),
                                  size,
                                  "No repeated footer");
            NS_TEST_ASSERT_MSG_EQ((std::filesystem::last_write_time(actualPath) == modified),
                                  true,
                                  "No repeated I/O");
            status = recorder.Record(handle.value, first);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status),
                                  false,
                                  "Late observation cannot reopen stream");
            if (format == UbTraceFormat::PROTOBUF)
            {
                status = recorder.PublishLocalManifest();
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            }
            else
            {
                std::ifstream input(actualPath);
                const std::string actual((std::istreambuf_iterator<char>(input)), {});
                std::string expected = std::string(UbLifecycleTrace::GetRecordHeader()) + '\n';
                for (unsigned repetition = 0; repetition < repetitions; ++repetition)
                {
                    expected += UbLifecycleTrace::EncodeRecord(first) + '\n' +
                                UbLifecycleTrace::EncodeRecord(second) + '\n';
                }
                expected += UbLifecycleTrace::EncodeRecord(last) + '\n';
                NS_TEST_ASSERT_MSG_EQ(actual, expected, "Existing lifecycle encoder is the oracle");
            }
            recorder.Release();
            config.outputRoot += "-next";
            status = recorder.Initialize(config);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            status = recorder.Record(handle.value, first);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), false, "Previous run handle rejected");
            const auto current = recorder.GetStream<UbLifecycleTraceRecord>({7, {}, {}, {}});
            auto invalid = first;
            invalid.recordType = static_cast<UbLifecycleTraceRecordType>(3);
            status = recorder.Record(current.value, invalid);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), false, "Undefined enum is rejected");
            status = recorder.Finalize().status;
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status),
                                  false,
                                  "Invalid enum cannot publish success");
        }
    }
};

} // namespace

namespace utils
{
class UbLifecycleRunnerTeardownTest : public TestCase
{
  public:
    UbLifecycleRunnerTeardownTest()
        : TestCase("Production lifecycle remains live through simulator destroy and closes once")
    {
    }

    void DoRun() override
    {
        if (!UbTraceRecorder::ProtobufAvailable())
        {
            return;
        }
        for (const bool batch : {false, true})
        {
            auto* runtime = UbUtils::Get();
            runtime->Destroy();
            UbUtils::FinalizeTrace();
            StringValue oldFormat, oldLevel;
            BooleanValue oldEnable, oldBatch;
            GlobalValue::GetValueByName("UB_TRACE_FORMAT", oldFormat);
            GlobalValue::GetValueByName("UB_TRACE_BATCH_DEVELOPMENT", oldBatch);
            GlobalValue::GetValueByName("UB_LIFECYCLE_TRACE_LEVEL", oldLevel);
            GlobalValue::GetValueByName("UB_TRACE_ENABLE", oldEnable);
            const auto oldPath = runtime->g_config_path;
            GlobalValue::Bind("UB_TRACE_FORMAT", StringValue("protobuf"));
            GlobalValue::Bind("UB_TRACE_BATCH_DEVELOPMENT", BooleanValue(batch));
            GlobalValue::Bind("UB_LIFECYCLE_TRACE_LEVEL", StringValue("DETAIL"));
            GlobalValue::Bind("UB_TRACE_ENABLE", BooleanValue(true));
            const auto* destination = std::getenv("UB_PROTOBUF_TEARDOWN_OUTPUT");
            const std::string encoding = batch ? "protobuf-batch" : "protobuf";
            const std::filesystem::path caseDir =
                destination
                    ? std::filesystem::path(destination) / encoding
                    : std::filesystem::path(CreateTempDirFilename("lifecycle-runner-" + encoding));
            std::filesystem::create_directories(caseDir);
            runtime->g_config_path = (caseDir / "network_attribute.txt").string();
            runtime->CreateTraceDir();
            UbLifecycleTraceRecord record;
            record.ownerNode = 7;
            record.ownerSequence = 1;
            Simulator::ScheduleDestroy([record] { UbLifecycleTrace::Emit(record); });
            Simulator::Run();
            runtime->Destroy();
            const auto root = caseDir / "runlog/protobuf";
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::exists(root / "manifest.json"),
                                  false,
                                  "Destroy must leave recorder live for simulator callbacks");
            Simulator::Destroy();
            UbUtils::FinalizeTrace();
            const auto path = root / "LifecycleTrace_node_7.pbtrace";
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::exists(path),
                                  true,
                                  "Destroy callback was recorded");
            const auto size = std::filesystem::file_size(path);
            const auto modified = std::filesystem::last_write_time(path);
            const auto manifestTime = std::filesystem::last_write_time(root / "manifest.json");
            UbUtils::FinalizeTrace();
            runtime->Destroy();
            UbLifecycleTrace::Emit(
                record); // Reset trace level prevents disconnected callbacks reopening.
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::file_size(path),
                                  size,
                                  "No post-finalize records");
            NS_TEST_ASSERT_MSG_EQ((std::filesystem::last_write_time(path) == modified),
                                  true,
                                  "No repeated writes");
            NS_TEST_ASSERT_MSG_EQ(
                (std::filesystem::last_write_time(root / "manifest.json") == manifestTime),
                true,
                "No repeated manifest publication");
            GlobalValue::Bind("UB_TRACE_FORMAT", oldFormat);
            GlobalValue::Bind("UB_TRACE_BATCH_DEVELOPMENT", oldBatch);
            GlobalValue::Bind("UB_LIFECYCLE_TRACE_LEVEL", oldLevel);
            GlobalValue::Bind("UB_TRACE_ENABLE", oldEnable);
            runtime->g_config_path = oldPath;
            UbUtils::SetTracePathForTest("");
        }
    }
};

} // namespace utils

namespace
{
class UbTraceRankArchiveTest : public TestCase
{
  public:
    UbTraceRankArchiveTest()
        : TestCase("Rank archives isolate basenames and retain empty ranks")
    {
    }

    void DoRun() override
    {
        if (!UbTraceRecorder::ProtobufAvailable())
        {
            return;
        }
        for (const bool batched : {false, true})
        {
            const auto* destination = std::getenv("UB_PROTOBUF_RANK_OUTPUT");
            UbTraceConfig config;
            config.format = UbTraceFormat::PROTOBUF;
            config.batchedProtobuf = batched;
            auto output = destination ? std::filesystem::path(destination)
                                      : std::filesystem::path(CreateTempDirFilename(batched ? "rank-archive-batch" : "rank-archive"));
            if (batched)
            {
                output /= "batch";
                output /= "runlog";
            }
            config.outputRoot = output.string();
            config.worldSize = 3;
            std::array<UbTraceRecorder, 3> ranks;
            std::vector<std::string> reports;
            for (uint32_t rank = 0; rank < 3; ++rank)
            {
                config.rank = rank;
                auto status = ranks[rank].Initialize(config);
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
                const auto stream = ranks[rank].GetStream<UbPortTraceRecord>({7, 3, {}, {}});
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(stream.status),
                                      true,
                                      stream.status.message);
                if (rank != 1)
                {
                    status = ranks[rank].Record(stream.value, {42, UbPortTraceEvent::TX, 3, 7});
                    NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
                }
                const auto result = ranks[rank].Finalize();
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(result.status),
                                      true,
                                      result.status.message);
                NS_TEST_ASSERT_MSG_EQ(result.value.size(),
                                      (rank == 1 ? 0u : 1u),
                                      "Lazy empty rank");
                if (rank != 1)
                {
                    NS_TEST_ASSERT_MSG_EQ(result.value[0].path,
                                          "rank_" + std::to_string(rank) +
                                              "/PortTrace_node_7_port_3.pbtrace",
                                          "Same basenames remain rank isolated");
                }
                const auto report = ranks[rank].FinalizedRankJson();
                NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(report.status),
                                      true,
                                      report.status.message);
                reports.push_back(report.value);
            }
            const auto manifest =
                std::filesystem::path(config.outputRoot) / "protobuf/manifest.json";
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::exists(manifest),
                                  false,
                                  "No premature manifest");
            auto status = ranks[0].PublishManifest(reports);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::exists(manifest),
                                  true,
                                  "All-rank manifest published");
            const auto modified = std::filesystem::last_write_time(manifest);
            status = ranks[0].PublishManifest(reports);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            NS_TEST_ASSERT_MSG_EQ((std::filesystem::last_write_time(manifest) == modified),
                                  true,
                                  "Sequential publication is idempotent");

            UbTraceRecorder leader, mismatched;
            config.outputRoot += "-schema-mismatch";
            config.rank = 0;
            config.worldSize = 2;
            status = leader.Initialize(config);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status), true, status.message);
            const auto schema = std::filesystem::path(config.outputRoot) / "protobuf/schema.pb";
            {
                std::fstream edit(schema, std::ios::in | std::ios::out | std::ios::binary);
                edit.put('X');
            }
            config.rank = 1;
            status = mismatched.Initialize(config);
            NS_TEST_ASSERT_MSG_EQ(static_cast<bool>(status),
                                  false,
                                  "Rank rejects different shared schema");
            NS_TEST_ASSERT_MSG_EQ(status.operation, "schema", "Schema disagreement is explicit");
            NS_TEST_ASSERT_MSG_EQ((mismatched.GetState() == UbTraceRecorder::State::FAILED),
                                  true,
                                  "Schema failure remains latched");
        }
    }
};

class UbProtobufTraceSuite : public TestSuite
{
  public:
    UbProtobufTraceSuite()
        : TestSuite("unified-bus-protobuf-trace", Type::UNIT)
    {
        AddTestCase(new UbTraceRankArchiveTest, TestCase::Duration::QUICK);
        AddTestCase(new UbReroutingTraceValuesTest, TestCase::Duration::QUICK);
        AddTestCase(new UbLifecycleRunnerTeardownTest, TestCase::Duration::QUICK);
        AddTestCase(new UbLifecycleTraceValuesTest, TestCase::Duration::QUICK);
        AddTestCase(new UbCbfcFreeActionTest, TestCase::Duration::QUICK);
        AddTestCase(new UbAlgorithmTraceValuesTest, TestCase::Duration::QUICK);
        AddTestCase(new UbTracePathValuesTest, TestCase::Duration::QUICK);
        AddTestCase(new UbPathTraceCallbacksTest, TestCase::Duration::QUICK);
        AddTestCase(new UbProtobufPortTest, TestCase::Duration::QUICK);
        AddTestCase(new UbTraceHandleLifetimeTest, TestCase::Duration::QUICK);
        AddTestCase(new UbTraceReopenAndConcurrentTest, TestCase::Duration::QUICK);
        AddTestCase(new UbTraceFailureStatusTest, TestCase::Duration::QUICK);
    }
};

UbProtobufTraceSuite suite;
} // namespace
