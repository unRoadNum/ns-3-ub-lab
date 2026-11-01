// SPDX-License-Identifier: GPL-2.0-only
#ifndef UB_TRACE_WRITER_H
#define UB_TRACE_WRITER_H

#include <atomic>
#include <cstdint>
#include <fstream>
#include <map>
#include <mutex>
#include <string>
#include <string_view>

namespace utils
{
class UbTraceWriterBoundedTest;
class UbTraceWriterDescriptorLruTest;

struct UbTraceWriterStorageSnapshot
{
    uint64_t ownerCount{0};
    uint64_t fileCount{0};
    uint64_t openFileCount{0};
    uint64_t currentBufferedBytes{0};
    uint64_t maxOwnerBufferedBytes{0};
    uint64_t openCount{0};
    uint64_t writeCount{0};
    uint64_t flushCount{0};
    uint64_t closeCount{0};
    uint64_t lruCloseCount{0};
    uint64_t pressureFlushCount{0};
    uint64_t peakOpenFiles{0};
    uint64_t peakBufferedBytes{0};
};

// Byte buffering and file ownership only. Callers supply encoded headers/payloads.
// Reset requires producers to be stopped, as did UbUtils::Destroy before extraction.
class UbTraceWriter
{
  public:
    struct TraceSinkHandle
    {
        bool IsValid() const
        {
            return state != nullptr;
        }

      private:
        friend class UbTraceWriter;
        void* state{nullptr};
        uint64_t instance{0};
        uint64_t epoch{0};
    };

    TraceSinkHandle ResolveTraceSink(const std::string& fileName);
    TraceSinkHandle GetCachedTraceSink(const std::string& fileName);
    void SetHeader(const TraceSinkHandle& sink,
                   std::string_view header,
                   std::string_view suffix = {});
    void AppendBytes(const TraceSinkHandle& sink, std::string bytes, uint32_t ownerId);
    UbTraceWriterStorageSnapshot GetTraceWriterStorageSnapshot();
    void Reset();

  private:
    friend class UbTraceWriterBoundedTest;
    friend class UbTraceWriterDescriptorLruTest;
    struct TraceFileState
    {
        std::string fileName;
        std::ofstream stream;
        std::mutex mutex;
        uint64_t lastUse{0};
        uint32_t activeWrites{0};
        bool headerWritten{false};
        bool headerCommitted{false};
        std::string headerBytes;
        bool open{false};
    };

    struct TraceOwnerState
    {
        std::mutex mutex;
        std::map<TraceFileState*, std::string> chunks;
        std::size_t bufferedBytes{0};
    };

    struct TraceWriterConfig
    {
        std::size_t chunkBytes;
        std::size_t highWaterBytes;
        std::size_t lowWaterBytes;
        std::size_t maxOpenFiles;
        std::size_t effectiveMaxOpenFiles;
    };

    struct TraceWriterStats
    {
        uint64_t openCount;
        uint64_t writeCount;
        uint64_t flushCount;
        uint64_t closeCount;
        uint64_t lruCloseCount;
        uint64_t pressureFlushCount;
        std::size_t peakOpenFiles;
        std::size_t peakBufferedBytes;
    };

    std::map<std::string, TraceFileState> files;
    // Open sinks only; filenames retain the full registry's lexical eviction order.
    // Updated under files_mutex together with stream open/close and trace_open_files.
    std::map<std::string, TraceFileState*> trace_open_sinks;
    std::map<uint32_t, TraceOwnerState> trace_owners;
    std::mutex files_mutex;
    TraceWriterConfig trace_writer_config{64 * 1024, 1024 * 1024, 512 * 1024, 1024, 256};
    TraceWriterStats trace_writer_stats{};
    bool trace_writer_configured = false;
    std::size_t trace_open_files = 0;
    uint64_t trace_lru_clock = 0;
    inline static std::atomic<uint64_t> next_instance{1};
    const uint64_t instance_id{next_instance.fetch_add(1, std::memory_order_relaxed)};
    std::atomic<uint64_t> trace_writer_epoch{1};

    TraceFileState& GetTraceFile(const std::string& fileName);
    TraceOwnerState& GetTraceOwner(uint32_t ownerId);
    void ConfigureTraceWriter();
    void CommitTraceChunk(TraceFileState& fileState, std::string& chunk);
    void CloseTraceFile(TraceFileState& fileState, bool lruClose);
    void FlushTraceOwner(TraceOwnerState& owner);
    void FlushTraceFile(TraceFileState& fileState);
};
} // namespace utils

#endif
