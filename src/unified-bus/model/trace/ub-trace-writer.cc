// SPDX-License-Identifier: GPL-2.0-only
#include "ub-trace-writer.h"

#include "ns3/abort.h"
#include "ns3/global-value.h"
#include "ns3/uinteger.h"

#include <algorithm>
#include <cstdlib>
#include <filesystem>
#include <iostream>
#include <string_view>
#include <unordered_map>
#include <vector>
#ifndef _WIN32
#include <sys/resource.h>
#endif

using namespace ns3;
namespace utils
{
UbTraceWriter::TraceFileState&
UbTraceWriter::GetTraceFile(const std::string& fileName)
{
    ConfigureTraceWriter();
    std::lock_guard<std::mutex> filesGuard(files_mutex);
    auto [it, inserted] = files.try_emplace(fileName);
    if (inserted)
    {
        it->second.fileName = fileName;
    }
    return it->second;
}

UbTraceWriter::TraceSinkHandle
UbTraceWriter::ResolveTraceSink(const std::string& fileName)
{
    while (true)
    {
        const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
        TraceFileState* state = &GetTraceFile(fileName);
        if (epoch == trace_writer_epoch.load(std::memory_order_acquire))
        {
            TraceSinkHandle handle;
            handle.state = state;
            handle.instance = instance_id;
            handle.epoch = epoch;
            return handle;
        }
    }
}

UbTraceWriter::TraceSinkHandle
UbTraceWriter::GetCachedTraceSink(const std::string& fileName)
{
    struct SinkCache
    {
        uint64_t instance{0};
        uint64_t epoch{0};
        std::unordered_map<std::string, TraceSinkHandle> sinks;
    };

    thread_local SinkCache cache;

    const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
    if (cache.instance != instance_id || cache.epoch != epoch)
    {
        cache.instance = instance_id;
        cache.epoch = epoch;
        cache.sinks.clear();
    }
    auto it = cache.sinks.find(fileName);
    if (it == cache.sinks.end())
    {
        it = cache.sinks.emplace(fileName, ResolveTraceSink(fileName)).first;
    }
    return it->second;
}

void
UbTraceWriter::ConfigureTraceWriter()
{
    std::lock_guard<std::mutex> guard(files_mutex);
    if (trace_writer_configured)
    {
        return;
    }

    UintegerValue chunkBytes;
    UintegerValue highWaterBytes;
    UintegerValue lowWaterBytes;
    UintegerValue maxOpenFiles;
    NS_ABORT_MSG_IF(!GlobalValue::GetValueByNameFailSafe("UB_TRACE_CHUNK_BYTES", chunkBytes),
                    "Missing UB_TRACE_CHUNK_BYTES");
    NS_ABORT_MSG_IF(
        !GlobalValue::GetValueByNameFailSafe("UB_TRACE_OWNER_HIGH_WATER_BYTES", highWaterBytes),
        "Missing UB_TRACE_OWNER_HIGH_WATER_BYTES");
    NS_ABORT_MSG_IF(
        !GlobalValue::GetValueByNameFailSafe("UB_TRACE_OWNER_LOW_WATER_BYTES", lowWaterBytes),
        "Missing UB_TRACE_OWNER_LOW_WATER_BYTES");
    NS_ABORT_MSG_IF(!GlobalValue::GetValueByNameFailSafe("UB_TRACE_MAX_OPEN_FILES", maxOpenFiles),
                    "Missing UB_TRACE_MAX_OPEN_FILES");

    trace_writer_config.chunkBytes = static_cast<std::size_t>(chunkBytes.Get());
    trace_writer_config.highWaterBytes = static_cast<std::size_t>(highWaterBytes.Get());
    trace_writer_config.lowWaterBytes = static_cast<std::size_t>(lowWaterBytes.Get());
    trace_writer_config.maxOpenFiles = static_cast<std::size_t>(maxOpenFiles.Get());
    NS_ABORT_MSG_IF(trace_writer_config.lowWaterBytes > trace_writer_config.highWaterBytes,
                    "Trace owner low-water mark exceeds high-water mark");
    NS_ABORT_MSG_IF(trace_writer_config.chunkBytes > trace_writer_config.highWaterBytes,
                    "Trace chunk size exceeds owner high-water mark");

    std::size_t platformLimit = 256;
#ifndef _WIN32
    constexpr std::size_t kReservedDescriptors = 128;
    struct rlimit limit;
    if (getrlimit(RLIMIT_NOFILE, &limit) == 0)
    {
        if (limit.rlim_cur == RLIM_INFINITY)
        {
            platformLimit = trace_writer_config.maxOpenFiles;
        }
        else if (limit.rlim_cur > kReservedDescriptors)
        {
            platformLimit = static_cast<std::size_t>(limit.rlim_cur) - kReservedDescriptors;
        }
        else
        {
            platformLimit = 1;
        }
    }
#endif
    trace_writer_config.effectiveMaxOpenFiles =
        std::max<std::size_t>(1, std::min(trace_writer_config.maxOpenFiles, platformLimit));
    trace_writer_configured = true;
}

UbTraceWriter::TraceOwnerState&
UbTraceWriter::GetTraceOwner(uint32_t ownerId)
{
    struct OwnerCache
    {
        uint64_t instance{0};
        uint64_t epoch{0};
        uint32_t ownerId{0};
        TraceOwnerState* owner{nullptr};
    };

    thread_local OwnerCache cache;

    const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
    if (cache.instance == instance_id && cache.epoch == epoch && cache.owner != nullptr && cache.ownerId == ownerId)
    {
        return *cache.owner;
    }
    std::lock_guard<std::mutex> guard(files_mutex);
    auto [it, inserted] = trace_owners.try_emplace(ownerId);
    (void)inserted;
    cache = {instance_id, epoch, ownerId, &it->second};
    return *cache.owner;
}

UbTraceWriterStorageSnapshot
UbTraceWriter::GetTraceWriterStorageSnapshot()
{
    UbTraceWriterStorageSnapshot snapshot;
    std::vector<TraceOwnerState*> owners;
    {
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        snapshot.ownerCount = trace_owners.size();
        snapshot.fileCount = files.size();
        snapshot.openFileCount = trace_open_files;
        snapshot.openCount = trace_writer_stats.openCount;
        snapshot.writeCount = trace_writer_stats.writeCount;
        snapshot.flushCount = trace_writer_stats.flushCount;
        snapshot.closeCount = trace_writer_stats.closeCount;
        snapshot.lruCloseCount = trace_writer_stats.lruCloseCount;
        snapshot.pressureFlushCount = trace_writer_stats.pressureFlushCount;
        snapshot.peakOpenFiles = trace_writer_stats.peakOpenFiles;
        snapshot.peakBufferedBytes = trace_writer_stats.peakBufferedBytes;
        owners.reserve(trace_owners.size());
        for (auto& [ownerId, owner] : trace_owners)
        {
            (void)ownerId;
            owners.push_back(&owner);
        }
    }
    for (TraceOwnerState* owner : owners)
    {
        std::lock_guard<std::mutex> ownerGuard(owner->mutex);
        snapshot.currentBufferedBytes += owner->bufferedBytes;
        snapshot.maxOwnerBufferedBytes =
            std::max<uint64_t>(snapshot.maxOwnerBufferedBytes, owner->bufferedBytes);
    }
    return snapshot;
}

void
UbTraceWriter::CloseTraceFile(TraceFileState& fileState, bool lruClose)
{
    if (!fileState.open)
    {
        return;
    }
    NS_ABORT_MSG_IF(fileState.activeWrites != 0,
                    "Cannot close active trace file: " << fileState.fileName);
    fileState.stream.close();
    NS_ABORT_MSG_IF(fileState.stream.fail(), "Failed to close trace file: " << fileState.fileName);
    fileState.open = false;
    trace_open_sinks.erase(fileState.fileName);
    --trace_open_files;
    ++trace_writer_stats.closeCount;
    if (lruClose)
    {
        ++trace_writer_stats.lruCloseCount;
    }
}

void
UbTraceWriter::CommitTraceChunk(TraceFileState& fileState, std::string& chunk)
{
    if (chunk.empty())
    {
        return;
    }

    std::string header;
    {
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        if (!fileState.open)
        {
            while (trace_open_files >= trace_writer_config.effectiveMaxOpenFiles)
            {
                TraceFileState* candidate = nullptr;
                for (auto& [name, openState] : trace_open_sinks)
                {
                    (void)name;
                    TraceFileState& state = *openState;
                    if (state.open && state.activeWrites == 0 && &state != &fileState &&
                        (candidate == nullptr || state.lastUse < candidate->lastUse))
                    {
                        candidate = &state;
                    }
                }
                NS_ABORT_MSG_IF(candidate == nullptr,
                                "Trace file descriptor limit reached with no closable sink");
                CloseTraceFile(*candidate, true);
            }

            namespace fs = std::filesystem;
            std::error_code ec;
            const fs::path parent = fs::path(fileState.fileName).parent_path();
            if (!parent.empty())
            {
                fs::create_directories(parent, ec);
                NS_ABORT_MSG_IF(ec,
                                "Failed to create trace parent dir: " << parent
                                                                      << " err=" << ec.message());
            }
            fileState.stream.clear();
            // The first commit of a run owns the file: run-scoped CSV artifacts must not append to
            // a previous run's header and rows. Later commits (LRU reopen) append normally.
            const std::ios::openmode mode =
                fileState.headerCommitted || fileState.headerBytes.empty()
                    ? (std::ios::out | std::ios::app)
                    : (std::ios::out | std::ios::trunc);
            fileState.stream.open(fileState.fileName.c_str(), mode);
            NS_ABORT_MSG_IF(!fileState.stream.is_open(),
                            "Cannot open trace file: " << fileState.fileName);
            fileState.open = true;
            trace_open_sinks.emplace(fileState.fileName, &fileState);
            ++trace_open_files;
            ++trace_writer_stats.openCount;
            trace_writer_stats.peakOpenFiles =
                std::max(trace_writer_stats.peakOpenFiles, trace_open_files);
        }
        if (!fileState.headerCommitted && !fileState.headerBytes.empty())
        {
            fileState.headerCommitted = true;
            header = fileState.headerBytes;
        }
        ++fileState.activeWrites;
        fileState.lastUse = ++trace_lru_clock;
    }

    {
        std::lock_guard<std::mutex> fileGuard(fileState.mutex);
        if (!header.empty())
        {
            fileState.stream.write(header.data(), static_cast<std::streamsize>(header.size()));
        }
        fileState.stream.write(chunk.data(), static_cast<std::streamsize>(chunk.size()));
        NS_ABORT_MSG_IF(fileState.stream.fail(),
                        "Failed to write trace file: " << fileState.fileName);
        fileState.stream.flush();
        NS_ABORT_MSG_IF(fileState.stream.fail(),
                        "Failed to flush trace file: " << fileState.fileName);
    }

    {
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        --fileState.activeWrites;
        fileState.lastUse = ++trace_lru_clock;
        ++trace_writer_stats.writeCount;
        ++trace_writer_stats.flushCount;
    }
    std::string empty;
    chunk.swap(empty);
}

void
UbTraceWriter::AppendBytes(const TraceSinkHandle& sink, std::string line, uint32_t ownerId)
{
    const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
    NS_ABORT_MSG_IF(!sink.IsValid() || sink.instance != instance_id || sink.epoch != epoch,
                    "Stale or invalid trace sink handle");
    auto& fileState = *static_cast<TraceFileState*>(sink.state);
    TraceOwnerState& owner = GetTraceOwner(ownerId);
    std::lock_guard<std::mutex> ownerGuard(owner.mutex);

    const auto pressureFlush = [&](std::size_t incomingBytes) {
        std::vector<std::pair<TraceFileState*, std::string*>> pending;
        pending.reserve(owner.chunks.size());
        for (auto& [state, buffered] : owner.chunks)
        {
            if (!buffered.empty())
            {
                pending.emplace_back(state, &buffered);
            }
        }
        std::sort(pending.begin(), pending.end(), [](const auto& lhs, const auto& rhs) {
            return lhs.second->size() > rhs.second->size();
        });
        const std::size_t target = trace_writer_config.lowWaterBytes > incomingBytes
                                       ? trace_writer_config.lowWaterBytes - incomingBytes
                                       : 0;
        for (auto& [state, buffered] : pending)
        {
            if (owner.bufferedBytes <= target)
            {
                break;
            }
            const std::size_t bytes = buffered->size();
            CommitTraceChunk(*state, *buffered);
            owner.bufferedBytes -= bytes;
        }
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        ++trace_writer_stats.pressureFlushCount;
    };

    if (owner.bufferedBytes + line.size() >= trace_writer_config.highWaterBytes)
    {
        pressureFlush(line.size());
    }

    std::string& chunk = owner.chunks[&fileState];
    if (!chunk.empty() && chunk.size() + line.size() > trace_writer_config.chunkBytes)
    {
        const std::size_t bytes = chunk.size();
        CommitTraceChunk(fileState, chunk);
        owner.bufferedBytes -= bytes;
    }
    if (line.size() >= trace_writer_config.chunkBytes)
    {
        CommitTraceChunk(fileState, line);
        return;
    }

    chunk += line;
    owner.bufferedBytes += line.size();
    {
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        trace_writer_stats.peakBufferedBytes =
            std::max(trace_writer_stats.peakBufferedBytes, owner.bufferedBytes);
    }
    if (chunk.size() >= trace_writer_config.chunkBytes)
    {
        const std::size_t bytes = chunk.size();
        CommitTraceChunk(fileState, chunk);
        owner.bufferedBytes -= bytes;
    }
}

void
UbTraceWriter::FlushTraceFile(TraceFileState& fileState)
{
    std::vector<TraceOwnerState*> owners;
    {
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        owners.reserve(trace_owners.size());
        for (auto& [ownerId, owner] : trace_owners)
        {
            (void)ownerId;
            owners.push_back(&owner);
        }
    }
    for (TraceOwnerState* owner : owners)
    {
        std::lock_guard<std::mutex> ownerGuard(owner->mutex);
        auto it = owner->chunks.find(&fileState);
        if (it != owner->chunks.end() && !it->second.empty())
        {
            const std::size_t bytes = it->second.size();
            CommitTraceChunk(fileState, it->second);
            owner->bufferedBytes -= bytes;
        }
    }
}

void
UbTraceWriter::FlushTraceOwner(TraceOwnerState& owner)
{
    std::lock_guard<std::mutex> ownerGuard(owner.mutex);
    for (auto& [fileState, chunk] : owner.chunks)
    {
        if (!chunk.empty())
        {
            CommitTraceChunk(*fileState, chunk);
        }
    }
    owner.bufferedBytes = 0;
}

void
UbTraceWriter::SetHeader(const TraceSinkHandle& sink,
                         std::string_view header,
                         std::string_view suffix)
{
    const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
    NS_ABORT_MSG_IF(!sink.IsValid() || sink.instance != instance_id || sink.epoch != epoch,
                    "Stale or invalid trace sink handle");
    std::lock_guard<std::mutex> filesGuard(files_mutex);
    auto& state = *static_cast<TraceFileState*>(sink.state);
    if (!state.headerWritten)
    {
        state.headerWritten = true;
        state.headerBytes = header;
        state.headerBytes += suffix;
    }
}

void
UbTraceWriter::Reset()
{
    for (auto& [ownerId, owner] : trace_owners)
    {
        (void)ownerId;
        FlushTraceOwner(owner);
    }

    {
        std::lock_guard<std::mutex> filesGuard(files_mutex);
        for (auto& [fileName, fileState] : files)
        {
            (void)fileName;
            CloseTraceFile(fileState, false);
        }
        const char* report = std::getenv("UB_TRACE_WRITER_REPORT");
        if (report != nullptr && std::string_view(report) == "1")
        {
            std::cerr << "TRACE_WRITER_METRICS"
                      << " chunkBytes=" << trace_writer_config.chunkBytes
                      << " highWaterBytes=" << trace_writer_config.highWaterBytes
                      << " lowWaterBytes=" << trace_writer_config.lowWaterBytes
                      << " effectiveMaxOpenFiles=" << trace_writer_config.effectiveMaxOpenFiles
                      << " opens=" << trace_writer_stats.openCount
                      << " writes=" << trace_writer_stats.writeCount
                      << " flushes=" << trace_writer_stats.flushCount
                      << " closes=" << trace_writer_stats.closeCount
                      << " lruCloses=" << trace_writer_stats.lruCloseCount
                      << " pressureFlushes=" << trace_writer_stats.pressureFlushCount
                      << " peakOpenFiles=" << trace_writer_stats.peakOpenFiles
                      << " peakBufferedBytes=" << trace_writer_stats.peakBufferedBytes << '\n';
        }
        trace_open_sinks.clear();
        files.clear();
        trace_owners.clear();
        trace_writer_config = {};
        trace_writer_stats = {};
        trace_writer_configured = false;
        trace_open_files = 0;
        trace_lru_clock = 0;
        trace_writer_epoch.fetch_add(1, std::memory_order_release);
    }
}
} // namespace utils
