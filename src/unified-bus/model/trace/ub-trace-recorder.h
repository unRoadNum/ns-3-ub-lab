// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_TRACE_RECORDER_H
#define UB_TRACE_RECORDER_H
#include "ub-trace-batch.h"
#include "ub-trace-writer.h"

#include <atomic>
#include <map>
#include <memory>
#include <mutex>
#include <vector>

namespace utils
{
class UbQueueBatchEncoder;
struct UbTraceConfig
{
    UbTraceFormat format{UbTraceFormat::CSV};
    std::string outputRoot; // Existing runlog directory; PB lives in its protobuf subdirectory.
    uint32_t rank{0};
    uint32_t worldSize{1};
    UbTraceWriterConfig writer;
    bool batchedProtobuf{false}; // Explicit development entry; ordinary Protobuf remains v1.
};

struct UbTraceFileInfo
{
    std::string path;
    UbTraceKind kind;
    uint64_t recordCount{0};
    uint64_t payloadBytes{0};
    uint64_t fileBytes{0};
};

struct UbTraceHandleBase
{
    uint64_t instance{0};
    uint64_t epoch{0};
    void* stream{nullptr};
};

template <typename Record>
class UbTraceHandle
{
    friend class UbTraceRecorder;
    UbTraceHandleBase base;
};

class UbTraceRecorder
{
  public:
    enum class State
    {
        UNINITIALIZED,
        ACTIVE,
        FINALIZED,
        FAILED,
        RELEASED
    };
    UbTraceRecorder();
    explicit UbTraceRecorder(UbTraceWriter& writer);
    ~UbTraceRecorder();
    UbTraceRecorder(const UbTraceRecorder&) = delete;
    UbTraceRecorder& operator=(const UbTraceRecorder&) = delete;

    static bool ProtobufAvailable();
    UbTraceStatus Initialize(const UbTraceConfig& config);

    template <typename Record>
    UbTraceResult<UbTraceHandle<Record>> GetStream(const UbTraceOwner& owner)
    {
        const auto result = GetStreamImpl(TraceKindFor<Record>, owner);
        UbTraceHandle<Record> handle;
        handle.base = result.value;
        return {result.status, handle};
    }

    UbTraceStatus Record(const UbTraceHandle<UbPortTraceRecord>& handle,
                         const UbPortTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbTaskTraceRecord>& handle,
                         const UbTaskTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbPacketTraceRecord>& handle,
                         const UbPacketTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbAllPacketTraceRecord>& handle,
                         const UbAllPacketTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbQueueTraceRecord>& handle,
                         const UbQueueTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbTpgPhaseTraceRecord>& handle,
                         const UbTpgPhaseTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbPfcTraceRecord>& handle,
                         const UbPfcTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbPfcDynamicTraceRecord>& handle,
                         const UbPfcDynamicTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbCbfcTraceRecord>& handle,
                         const UbCbfcTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbDcqcnMarkTraceRecord>& handle,
                         const UbDcqcnMarkTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbDcqcnCnpTraceRecord>& handle,
                         const UbDcqcnCnpTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbDcqcnSenderTraceRecord>& handle,
                         const UbDcqcnSenderTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbCaqmAckTraceRecord>& handle,
                         const UbCaqmAckTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbCaqmSenderTraceRecord>& handle,
                         const UbCaqmSenderTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbTpDebugTraceRecord>& handle,
                         const UbTpDebugTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<ns3::UbLifecycleTraceRecord>& handle,
                         const ns3::UbLifecycleTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbReliableReroutingTraceRecord>& handle,
                         const UbReliableReroutingTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceStatus Record(const UbTraceHandle<UbRecoveryOccupancyTraceRecord>& handle,
                         const UbRecoveryOccupancyTraceRecord& record,
                         uint32_t executionOwner = 0);
    UbTraceResult<std::vector<UbTraceFileInfo>> Finalize();
    UbTraceStatus PublishLocalManifest();
    UbTraceResult<std::string> FinalizedRankJson() const;
    UbTraceStatus PublishManifest(const std::vector<std::string>& rankReports);
    void Release();

    State GetState() const
    {
        return m_state.load(std::memory_order_acquire);
    }

    UbTraceFormat GetFormat() const
    {
        return m_config.format;
    }

    UbTraceStatus Status() const;

  private:
    struct StreamKey
    {
        UbTraceKind kind;
        std::optional<uint32_t> node, port, tpn;
        std::optional<std::string> packetType;
        auto operator<=>(const StreamKey&) const = default;
    };

    struct Stream
    {
        UbTraceOwner owner;
        UbTraceFileInfo info;
        std::string fullPath;
        UbTraceWriter::TraceSinkHandle sink;
        std::unique_ptr<UbTraceBatchEncoder> encoder;
        std::unique_ptr<UbQueueBatchEncoder> queueBatch; // Independent of the writer budget.
        std::optional<uint32_t> executionOwner;
        std::mutex mutex;
    };

    UbTraceResult<UbTraceHandleBase> GetStreamImpl(UbTraceKind kind, const UbTraceOwner& owner);
    template <typename Record>
    UbTraceStatus RecordImpl(const UbTraceHandleBase& handle,
                             const Record& record,
                             uint32_t executionOwner);
    UbTraceStatus FlushQueueBatch(Stream& stream);
    UbTraceStatus Fail(UbTraceStatus status);
    std::unique_ptr<UbTraceWriter> m_ownedWriter;
    UbTraceWriter& m_writer;
    UbTraceConfig m_config;
    inline static std::atomic<uint64_t> s_nextInstance{1};
    const uint64_t m_instance{s_nextInstance.fetch_add(1, std::memory_order_relaxed)};
    uint64_t m_epoch{0};
    std::atomic<State> m_state{State::UNINITIALIZED};
    mutable std::mutex m_mutex;
    UbTraceStatus m_failure;
    std::map<StreamKey, std::unique_ptr<Stream>> m_streams;
    std::vector<UbTraceFileInfo> m_finalFiles;
    bool m_published{false};
};
} // namespace utils
#endif
