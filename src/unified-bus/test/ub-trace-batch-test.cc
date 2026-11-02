// SPDX-License-Identifier: GPL-2.0-only
#include "ns3/test.h"
#include "ns3/ub-reliable-rerouting.h"
#include "ns3/ub-trace-recorder.h"
#include "ns3/ub-trace-writer.h"

#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <thread>

namespace utils
{
namespace
{
class DeferredBytes : public UbTraceDeferredBuffer
{
  public:
    std::string data;
    std::size_t peak{0};

    std::string Append(const void* record) override
    {
        data += *static_cast<const std::string*>(record);
        peak = RetainedBytes();
        return {};
    }

    std::string Flush() override
    {
        peak = RetainedBytes();
        std::string bytes;
        bytes.swap(data);
        return bytes;
    }

    std::size_t RetainedBytes() const override
    {
        return data.empty() ? 0 : data.capacity() + 1;
    }

    std::size_t AppendBound(const void* record) const override
    {
        return 2 * RetainedBytes() +
               std::max(std::string{}.capacity(), static_cast<const std::string*>(record)->size()) +
               1;
    }

    std::size_t OperationPeakBytes() const override
    {
        return peak;
    }
};

class DeferredBudgetTest : public ns3::TestCase
{
  public:
    DeferredBudgetTest()
        : TestCase("Deferred encoding shares writer pressure, ownership and ordered closure")
    {
    }

    void DoRun() override
    {
        const std::filesystem::path root = CreateTempDirFilename("deferred-writer");
        UbTraceWriter writer;
        NS_TEST_ASSERT_MSG_EQ(bool(writer.Configure({32, 128, 64, 1})), true, "configure");
        auto first = writer.ResolveTraceSink((root / "first").string());
        auto second = writer.ResolveTraceSink((root / "second").string());
        NS_TEST_ASSERT_MSG_EQ(bool(writer.SetHeader(first, "header\n")), true, "header");
        DeferredBytes a, b;
        std::string input(80, 'a');
        NS_TEST_ASSERT_MSG_EQ(bool(writer.AppendDeferred(first, a, &input, 0)), true, "append");
        input.assign(80, 'b');
        auto snapshot = writer.GetTraceWriterStorageSnapshot();
        NS_TEST_ASSERT_MSG_EQ(snapshot.currentBufferedBytes, a.RetainedBytes(), "encoder charged");
        NS_TEST_ASSERT_MSG_EQ(bool(writer.AppendDeferred(second, b, &input, 0)), true, "pressure");
        NS_TEST_ASSERT_MSG_EQ(a.RetainedBytes(), 0, "pressure releases prior encoder allocation");
        NS_TEST_ASSERT_MSG_EQ(bool(writer.FlushDeferred(b, 0)), true, "drain old owner");
        input = "tail\n";
        NS_TEST_ASSERT_MSG_EQ(bool(writer.AppendDeferred(second, b, &input, 7)), true, "new owner");
        input = "caller reused its record";
        NS_TEST_ASSERT_MSG_EQ(bool(writer.FlushAll()), true, "complete block/chunk drain");
        NS_TEST_ASSERT_MSG_EQ(bool(writer.CloseAll()), true, "close");
        snapshot = writer.GetTraceWriterStorageSnapshot();
        NS_TEST_ASSERT_MSG_EQ(snapshot.currentBufferedBytes, 0, "no retained uncharged capacity");
        NS_TEST_ASSERT_MSG_EQ(a.RetainedBytes() + b.RetainedBytes(),
                              0,
                              "all encoder capacity freed");
        std::ifstream one(root / "first"), two(root / "second");
        const std::string firstBytes{std::istreambuf_iterator<char>(one), {}};
        const std::string secondBytes{std::istreambuf_iterator<char>(two), {}};
        NS_TEST_ASSERT_MSG_EQ(firstBytes,
                              "header\n" + std::string(80, 'a'),
                              "borrowed input copied");
        NS_TEST_ASSERT_MSG_EQ(secondBytes, std::string(80, 'b') + "tail\n", "owner order");
        writer.Discard();
        NS_TEST_ASSERT_MSG_EQ(writer.GetTraceWriterStorageSnapshot().currentBufferedBytes,
                              0,
                              "discard releases ledger");
    }
};

class QueueIndependentBufferTest : public ns3::TestCase
{
  public:
    QueueIndependentBufferTest()
        : TestCase("Queue buffers independently and drains across execution-owner transfers")
    {
    }

    void DoRun() override
    {
        if (!UbTraceRecorder::ProtobufAvailable())
        {
            return;
        }
        const auto* destination = std::getenv("UB_QUEUE_ROLLBACK_OUTPUT");
        const std::filesystem::path root =
            destination ? destination : CreateTempDirFilename("queue-rollback");
        UbTraceWriter writer;
        UbTraceRecorder recorder(writer);
        UbTraceConfig config;
        config.format = UbTraceFormat::PROTOBUF;
        config.batchedProtobuf = true;
        config.outputRoot = (root / "runlog").string();
        NS_TEST_ASSERT_MSG_EQ(bool(recorder.Initialize(config)), true, "initialize");
        auto stream = recorder.GetStream<UbQueueTraceRecord>({0, 3, {}, {}});
        NS_TEST_ASSERT_MSG_EQ(bool(stream.status), true, "stream");
        for (uint32_t i = 0; i < 2051; ++i)
        {
            UbQueueTraceRecord row{int64_t(i), "event", "source", 99};
            row.inPort = 0;
            row.totalBytes = i;
            const auto owner = i < 1025 || i >= 2050 ? 7 : 0;
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.Record(stream.value, row, owner)),
                                  true,
                                  "accept nonzero owners and transfers");
            if (i == 0)
            {
                const auto storage = writer.GetTraceWriterStorageSnapshot();
                NS_TEST_ASSERT_MSG_EQ(storage.currentBufferedBytes,
                                      0,
                                      "pending Queue row stays outside writer admission");
                NS_TEST_ASSERT_MSG_EQ(storage.ownerCount, 0, "no writer owner before a block");
            }
        }
        const auto finished = recorder.Finalize();
        NS_TEST_ASSERT_MSG_EQ(bool(finished.status), true, "finalize actual-owner tail");
        NS_TEST_ASSERT_MSG_EQ(finished.value.size(), 1, "one stream");
        NS_TEST_ASSERT_MSG_EQ(finished.value[0].recordCount, 2051, "complete logical count");
        NS_TEST_ASSERT_MSG_EQ(bool(recorder.PublishLocalManifest()), true, "publish");
        recorder.Release();
    }
};

class QueueFailureTest : public ns3::TestCase
{
  public:
    QueueFailureTest()
        : TestCase("Queue block, owner-transfer and final-tail failures prevent publication")
    {
    }

    void DoRun() override
    {
#ifndef _WIN32
        if (!UbTraceRecorder::ProtobufAvailable() || !std::filesystem::exists("/dev/full"))
        {
            return;
        }
        for (const std::string operation : {"block", "transfer", "tail"})
        {
            UbTraceRecorder recorder;
            UbTraceConfig config;
            config.format = UbTraceFormat::PROTOBUF;
            config.batchedProtobuf = true;
            config.writer.chunkBytes = 1;
            config.outputRoot = CreateTempDirFilename("queue-failure-" + operation);
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.Initialize(config)), true, "initialize");
            const auto archive = std::filesystem::path(config.outputRoot) / "protobuf";
            std::filesystem::create_symlink("/dev/full",
                                            archive / "QueueTrace_node_0_port_3.pbtrace");
            auto stream = recorder.GetStream<UbQueueTraceRecord>({0, 3, {}, {}});
            UbQueueTraceRecord row{0, "event", "source", 3};
            auto status = recorder.Record(stream.value, row, 7);
            NS_TEST_ASSERT_MSG_EQ(bool(status), true, "first row stays in encoder");
            if (operation == "tail")
            {
                status = recorder.Finalize().status;
            }
            else if (operation == "transfer")
            {
                status = recorder.Record(stream.value, row, 0);
            }
            else
            {
                for (unsigned i = 1; i <= 1024 && status; ++i)
                {
                    status = recorder.Record(stream.value, row, 7);
                }
            }
            NS_TEST_ASSERT_MSG_EQ(bool(status), false, "real I/O error propagates");
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.Record(stream.value, row)), false, "latched");
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.Finalize().status), false, "no successful footer");
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.PublishLocalManifest()), false, "no publication");
            recorder.Release();
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::exists(archive / "manifest.json"),
                                  false,
                                  "release cannot publish failed output");
        }
#endif
    }
};

class BatchRecorderBudgetTest : public ns3::TestCase
{
  public:
    BatchRecorderBudgetTest()
        : TestCase("Independent Queue buffers preserve owner transfer, writer bounds and release")
    {
    }

    void DoRun() override
    {
        if (!UbTraceRecorder::ProtobufAvailable())
        {
            return;
        }
        for (const std::size_t highWater : {16384u, 131072u})
        {
            const bool normalBudget = highWater == 131072;
            UbTraceWriter writer;
            UbTraceRecorder recorder(writer);
            UbTraceConfig config;
            config.format = UbTraceFormat::PROTOBUF;
            config.batchedProtobuf = true;
            const auto* destination = std::getenv("UB_BATCH_BUDGET_OUTPUT");
            const std::string label = normalBudget ? "normal" : "small";
            const std::filesystem::path caseRoot =
                destination
                    ? std::filesystem::path(destination) / label
                    : std::filesystem::path(CreateTempDirFilename("batch-recorder-" + label));
            config.outputRoot = (caseRoot / "runlog").string();
            // Four active writers require four descriptors; LRU still covers 32 streams.
            config.writer = {4096, highWater, highWater / 2, 4};
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.Initialize(config)), true, "initialize");
            NS_TEST_ASSERT_MSG_EQ(UbTraceBatchEncoder::Supports(static_cast<UbTraceKind>(19)),
                                  false,
                                  "unknown families fail explicitly");
            std::vector<UbTraceHandle<UbQueueTraceRecord>> streams;
            for (uint32_t i = 0; i < 32; ++i)
            {
                auto stream = recorder.GetStream<UbQueueTraceRecord>({0, i, {}, {}});
                NS_TEST_ASSERT_MSG_EQ(bool(stream.status), true, "stream");
                streams.push_back(stream.value);
            }
            std::atomic<bool> good{true}, bounded{true};
            std::atomic<uint64_t> observedOwnerBytes{0};
            std::vector<std::thread> threads;
            for (uint32_t thread = 0; thread < 4; ++thread)
            {
                threads.emplace_back([&, thread] {
                    for (uint32_t i = 0; i < 4096; ++i)
                    {
                        UbQueueTraceRecord row{int64_t(i), "future event", "future source", 99};
                        row.inPort = 0;
                        row.priority = thread;
                        const auto stream =
                            normalBudget ? thread * 8 + i % 8 : (i + thread) % streams.size();
                        const auto owner =
                            normalBudget ? (i / 2048 + thread) % 4 : (i / 31 + thread) % 4;
                        if (!recorder.Record(streams[stream], row, owner))
                        {
                            good = false;
                        }
                        if (i % 31 == 0)
                        {
                            const auto sample = writer.GetTraceWriterStorageSnapshot();
                            if (sample.maxOwnerBufferedBytes > highWater)
                            {
                                bounded = false;
                            }
                            auto previous = observedOwnerBytes.load();
                            while (previous < sample.maxOwnerBufferedBytes &&
                                   !observedOwnerBytes.compare_exchange_weak(
                                       previous,
                                       sample.maxOwnerBufferedBytes))
                            {
                            }
                        }
                        row.event.assign(2048, 'x'); // No retained reference to caller storage.
                    }
                });
            }
            for (auto& thread : threads)
            {
                thread.join();
            }
            NS_TEST_ASSERT_MSG_EQ(good.load(), true, recorder.Status().message);
            auto storage = writer.GetTraceWriterStorageSnapshot();
            NS_TEST_ASSERT_MSG_EQ(bounded.load(), true, "sampled execution-owner bounds");
            NS_TEST_ASSERT_MSG_LT_OR_EQ(storage.maxOwnerBufferedBytes,
                                        highWater,
                                        "encoded writer chunks obey owner bound");
            NS_TEST_ASSERT_MSG_LT(storage.peakOpenFiles, 5, "Queue writes reuse descriptor cap");
            NS_TEST_ASSERT_MSG_EQ(storage.reservedTemporaryBytes,
                                  0,
                                  "independent Queue state is not writer scratch");
            const auto normalStorage = storage;
            if (normalBudget)
            {
                NS_TEST_ASSERT_MSG_LT_OR_EQ(storage.peakBufferedBytes,
                                            4 * highWater,
                                            "four owners bound writer chunk peaks only");
            }
            UbQueueTraceRecord large{1, std::string(256 * 1024, 'x'), "future", 7};
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.Record(streams.front(), large)),
                                  true,
                                  "legal oversized singleton");
            storage = writer.GetTraceWriterStorageSnapshot();
            NS_TEST_ASSERT_MSG_LT_OR_EQ(storage.maxOwnerBufferedBytes,
                                        highWater,
                                        "large row not retained");
            const auto finalized = recorder.Finalize();
            NS_TEST_ASSERT_MSG_EQ(bool(finalized.status), true, "drain and footer");
            uint64_t total = 0;
            for (const auto& file : finalized.value)
            {
                total += file.recordCount;
            }
            NS_TEST_ASSERT_MSG_EQ(total, 16385, "all accepted logical records counted");
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.Finalize().status), true, "idempotent finalize");
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.PublishLocalManifest()), true, "manifest");
            NS_TEST_ASSERT_MSG_EQ(writer.GetTraceWriterStorageSnapshot().currentBufferedBytes,
                                  0,
                                  "no retained writer allocation after closure");
            recorder.Release();
            NS_TEST_ASSERT_MSG_EQ(writer.GetTraceWriterStorageSnapshot().fileCount,
                                  0,
                                  "release files");
            std::ofstream evidence(caseRoot / "budget.json");
            evidence << "{\"high_water_bytes\":" << highWater
                     << ",\"sampled_owner_max_bytes\":" << observedOwnerBytes.load()
                     << ",\"normal_current_bytes\":" << normalStorage.currentBufferedBytes
                     << ",\"normal_reserved_bytes\":" << normalStorage.reservedTemporaryBytes
                     << ",\"normal_peak_bytes\":" << normalStorage.peakBufferedBytes
                     << ",\"pressure_flushes\":" << normalStorage.pressureFlushCount
                     << ",\"lru_closes\":" << normalStorage.lruCloseCount
                     << ",\"peak_open_files\":" << normalStorage.peakOpenFiles
                     << ",\"final_current_bytes\":0,\"records\":" << total << "}\n";
            evidence.close();
            const auto partialRoot = (caseRoot / "partial-runlog").string();
            config.outputRoot = partialRoot;
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.Initialize(config)), true, "reuse after release");
            auto stream = recorder.GetStream<UbQueueTraceRecord>({0, 0, {}, {}});
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.Record(stream.value, {0, "future", "future", 0})),
                                  true,
                                  "pending tail");
            recorder.Release();
            NS_TEST_ASSERT_MSG_EQ(std::filesystem::exists(std::filesystem::path(partialRoot) /
                                                          "protobuf/manifest.json"),
                                  false,
                                  "release never publishes incomplete manifest");
            NS_TEST_ASSERT_MSG_EQ(writer.GetTraceWriterStorageSnapshot().currentBufferedBytes,
                                  0,
                                  "discard clears unfinished budget");
        }
    }
};

class DeferredFailureTest : public ns3::TestCase
{
  public:
    DeferredFailureTest()
        : TestCase("Deferred flush failures latch and discard releases ownership")
    {
    }

    void DoRun() override
    {
#ifndef _WIN32
        if (!std::filesystem::exists("/dev/full"))
        {
            return;
        }
        UbTraceWriter writer;
        NS_TEST_ASSERT_MSG_EQ(bool(writer.Configure({4096, 8192, 4096, 1})), true, "configure");
        auto sink = writer.ResolveTraceSink("/dev/full", true);
        DeferredBytes bytes;
        std::string row(512, 'a');
        NS_TEST_ASSERT_MSG_EQ(bool(writer.AppendDeferred(sink, bytes, &row, 0)), true, "pending");
        NS_TEST_ASSERT_MSG_EQ(bool(writer.FlushAll()), false, "real deferred I/O failure");
        NS_TEST_ASSERT_MSG_EQ(bool(writer.Status()), false, "failure latched");
        NS_TEST_ASSERT_MSG_EQ(bool(writer.CloseAll()), false, "close cannot report success");
        writer.Discard();
        NS_TEST_ASSERT_MSG_EQ(writer.GetTraceWriterStorageSnapshot().currentBufferedBytes,
                              0,
                              "failure cleanup");
#endif
    }
};

class RepeatedLabelBudgetTest : public ns3::TestCase
{
  public:
    RepeatedLabelBudgetTest()
        : TestCase("Independent Queue labels retain no writer scratch reservation")
    {
    }

    void DoRun() override
    {
        if (!UbTraceRecorder::ProtobufAvailable())
        {
            return;
        }
        UbTraceWriter writer;
        UbTraceRecorder recorder(writer);
        UbTraceConfig config;
        config.format = UbTraceFormat::PROTOBUF;
        config.batchedProtobuf = true;
        config.outputRoot = CreateTempDirFilename("repeated-label-budget");
        config.writer = {4096, 65536, 32768, 1};
        NS_TEST_ASSERT_MSG_EQ(bool(recorder.Initialize(config)), true, "initialize");
        auto stream = recorder.GetStream<UbQueueTraceRecord>({0, 0, {}, {}});
        UbQueueTraceRecord row{0, std::string(1024, 'x'), "future", 0};
        for (unsigned i = 0; i < 160; ++i)
        {
            row.timePs = i;
            NS_TEST_ASSERT_MSG_EQ(bool(recorder.Record(stream.value, row)), true, "append");
            const auto storage = writer.GetTraceWriterStorageSnapshot();
            NS_TEST_ASSERT_MSG_EQ(storage.reservedTemporaryBytes,
                                  0,
                                  "Queue scratch is independent");
            NS_TEST_ASSERT_MSG_LT(storage.maxOwnerBufferedBytes,
                                  65536,
                                  "encoded chunks fit writer budget");
        }
        NS_TEST_ASSERT_MSG_EQ(bool(recorder.Finalize().status), true, "finalize");
        const auto storage = writer.GetTraceWriterStorageSnapshot();
        NS_TEST_ASSERT_MSG_LT(storage.peakBufferedBytes,
                              65536,
                              "flush did not reserve uncompressed repeated text");
        NS_TEST_ASSERT_MSG_EQ(storage.currentBufferedBytes, 0, "all reservations released");
    }
};

class VariableArrayBudgetTest : public ns3::TestCase
{
  public:
    VariableArrayBudgetTest()
        : TestCase("Variable records share the owner budget and oversized singletons drain")
    {
    }

    template <typename Record>
    void Check(Record row, Record large, const UbTraceOwner& owner, const std::string& name)
    {
        UbTraceWriter writer;
        UbTraceRecorder recorder(writer);
        UbTraceConfig config;
        config.format = UbTraceFormat::PROTOBUF;
        config.batchedProtobuf = true;
        config.outputRoot = CreateTempDirFilename(name);
        config.writer = {4096, 1024 * 1024, 512 * 1024, 1};
        NS_TEST_ASSERT_MSG_EQ(bool(recorder.Initialize(config)), true, "initialize");
        auto stream = recorder.GetStream<Record>(owner);
        NS_TEST_ASSERT_MSG_EQ(bool(stream.status), true, "stream");
        bool reserved = false;
        for (unsigned i = 0; i < 1025; ++i)
        {
            row.timePs = i;
            const auto status = recorder.Record(stream.value, row);
            NS_TEST_ASSERT_MSG_EQ(bool(status), true, status.message);
            if (!status)
            {
                return;
            }
            const auto storage = writer.GetTraceWriterStorageSnapshot();
            reserved |= storage.reservedTemporaryBytes > 0;
            NS_TEST_ASSERT_MSG_LT_OR_EQ(storage.maxOwnerBufferedBytes,
                                        config.writer.highWaterBytes,
                                        "normal arrays and reconstruction reserve fit");
        }
        auto storage = writer.GetTraceWriterStorageSnapshot();
        NS_TEST_ASSERT_MSG_EQ(reserved, true, "array scratch is reserved in the owner ledger");
        NS_TEST_ASSERT_MSG_GT(storage.pressureFlushCount, 0, "arrays cause early pressure drains");
        NS_TEST_ASSERT_MSG_LT_OR_EQ(storage.peakBufferedBytes,
                                    config.writer.highWaterBytes,
                                    "normal array operation peaks fit");
        const auto status = recorder.Record(stream.value, large);
        NS_TEST_ASSERT_MSG_EQ(bool(status), true, status.message);
        storage = writer.GetTraceWriterStorageSnapshot();
        NS_TEST_ASSERT_MSG_EQ(storage.currentBufferedBytes,
                              0,
                              "oversized singleton leaves no encoded payload");
        NS_TEST_ASSERT_MSG_EQ(storage.reservedTemporaryBytes,
                              0,
                              "oversized singleton leaves no reconstruction reservation");
        NS_TEST_ASSERT_MSG_EQ(bool(recorder.Finalize().status), true, "finalize");
        NS_TEST_ASSERT_MSG_EQ(writer.GetTraceWriterStorageSnapshot().currentBufferedBytes,
                              0,
                              "all columns, chunks and reservations released");
        recorder.Release();
    }

    void DoRun() override
    {
        if (!UbTraceRecorder::ProtobufAvailable())
        {
            return;
        }
        UbAllPacketTraceRecord path;
        path.type = "ACK";
        path.path.assign(8, UbTracePathHop{0, 0, 0, INT64_MIN, INT64_MAX});
        auto largePath = path;
        largePath.path.assign(40000, UbTracePathHop{});
        Check(path, largePath, {7, {}, {}, "ACK"}, "path-array-budget");
        UbTpgPhaseTraceRecord phase{0, 7, 9, 0, 3, 2, 5, "future strategy", {5, 0, 5}};
        phase.memberCount = 64;
        phase.initialIndex = 63;
        phase.memberPorts.assign(64, 5);
        phase.memberPorts[1] = 0;
        auto largePhase = phase;
        largePhase.memberCount = 70000;
        largePhase.initialIndex = 69999;
        largePhase.initialPort = 65535;
        largePhase.memberPorts.assign(70000, 65535);
        Check(phase, largePhase, {}, "member-array-budget");
        UbCbfcTraceRecord credit;
        credit.event = "CBFC";
        credit.reason = "";
        credit.availableCreditBytes = 0;
        credit.nextPacketBytes = 0;
        credit.deltaCreditBytes = 0;
        credit.triggerThresholdBytes = 0;
        credit.emitMinPendingBytes = 0;
        credit.creditBytes = 0;
        credit.pendingCreditBytes = 0;
        credit.sendCreditBytes = 0;
        auto largeCredit = credit;
        largeCredit.reason = std::string(300000, 'x');
        Check(credit, largeCredit, {7, 0, {}, {}}, "scalar-credit-budget");
        UbTpDebugTraceRecord debug;
        debug.event = "TP DEBUG";
        auto largeDebug = debug;
        largeDebug.reason = std::string(300000, 'y');
        Check(debug, largeDebug, {7, {}, 3, {}}, "scalar-debug-budget");
        ns3::UbReliableReroutingEvent rerouting;
        rerouting.event = "future event";
        rerouting.oldOutput = 0;
        auto largeRerouting = rerouting;
        largeRerouting.owner.assign(300000, 'r');
        Check(UbReliableReroutingTraceRecord{0, rerouting},
              UbReliableReroutingTraceRecord{0, largeRerouting},
              {},
              "rerouting-budget");
        ns3::UbRecoveryOccupancyEvent occupancy;
        occupancy.stage = "retry";
        occupancy.state = "RECOVERING";
        occupancy.event = "future event";
        auto largeOccupancy = occupancy;
        largeOccupancy.source.assign(300000, 's');
        Check(UbRecoveryOccupancyTraceRecord{0, occupancy},
              UbRecoveryOccupancyTraceRecord{0, largeOccupancy},
              {},
              "occupancy-budget");
    }
};

class TraceBatchSuite : public ns3::TestSuite
{
  public:
    TraceBatchSuite()
        : TestSuite("unified-bus-trace-batch", Type::UNIT)
    {
        AddTestCase(new DeferredBudgetTest, Duration::QUICK);
        AddTestCase(new QueueIndependentBufferTest, Duration::QUICK);
        AddTestCase(new QueueFailureTest, Duration::QUICK);
        AddTestCase(new BatchRecorderBudgetTest, Duration::QUICK);
        AddTestCase(new DeferredFailureTest, Duration::QUICK);
        AddTestCase(new RepeatedLabelBudgetTest, Duration::QUICK);
        AddTestCase(new VariableArrayBudgetTest, Duration::QUICK);
    }
} g_traceBatchSuite;
} // namespace
} // namespace utils
