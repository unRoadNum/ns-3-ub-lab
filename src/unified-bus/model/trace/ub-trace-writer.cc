// SPDX-License-Identifier: GPL-2.0-only
#include "ub-trace-writer.h"

#include "ns3/global-value.h"
#include "ns3/uinteger.h"

#include <algorithm>
#include <cerrno>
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
UbTraceWriter::GetTraceFile(const std::string& fileName, bool binary)
{
    ConfigureTraceWriter();
    std::lock_guard<std::mutex> filesGuard(files_mutex);
    auto [it, inserted] = files.try_emplace(fileName);
    if (inserted)
    {
        it->second.fileName = fileName;
        it->second.binary = binary;
    }
    return it->second;
}

UbTraceWriter::TraceSinkHandle
UbTraceWriter::ResolveTraceSink(const std::string& fileName, bool binary)
{
    while (true)
    {
        const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
        TraceFileState* state = &GetTraceFile(fileName, binary);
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
    TraceRequire(GlobalValue::GetValueByNameFailSafe("UB_TRACE_CHUNK_BYTES", chunkBytes),
                 UbTraceCode::CONFIG,
                 "configure",
                 "",
                 "Missing UB_TRACE_CHUNK_BYTES");
    TraceRequire(
        GlobalValue::GetValueByNameFailSafe("UB_TRACE_OWNER_HIGH_WATER_BYTES", highWaterBytes),
        UbTraceCode::CONFIG,
        "configure",
        "",
        "Missing UB_TRACE_OWNER_HIGH_WATER_BYTES");
    TraceRequire(
        GlobalValue::GetValueByNameFailSafe("UB_TRACE_OWNER_LOW_WATER_BYTES", lowWaterBytes),
        UbTraceCode::CONFIG,
        "configure",
        "",
        "Missing UB_TRACE_OWNER_LOW_WATER_BYTES");
    TraceRequire(GlobalValue::GetValueByNameFailSafe("UB_TRACE_MAX_OPEN_FILES", maxOpenFiles),
                 UbTraceCode::CONFIG,
                 "configure",
                 "",
                 "Missing UB_TRACE_MAX_OPEN_FILES");

    trace_writer_config.chunkBytes = static_cast<std::size_t>(chunkBytes.Get());
    trace_writer_config.highWaterBytes = static_cast<std::size_t>(highWaterBytes.Get());
    trace_writer_config.lowWaterBytes = static_cast<std::size_t>(lowWaterBytes.Get());
    trace_writer_config.maxOpenFiles = static_cast<std::size_t>(maxOpenFiles.Get());
    ResolveDescriptorLimit();
    trace_writer_configured = true;
}

void
UbTraceWriter::ResolveDescriptorLimit()
{
    TraceRequire(trace_writer_config.lowWaterBytes <= trace_writer_config.highWaterBytes,
                 UbTraceCode::CONFIG,
                 "configure",
                 "",
                 "Trace low-water exceeds high-water");
    TraceRequire(trace_writer_config.chunkBytes > 0 &&
                     trace_writer_config.chunkBytes <= trace_writer_config.highWaterBytes &&
                     trace_writer_config.maxOpenFiles > 0,
                 UbTraceCode::CONFIG,
                 "configure",
                 "",
                 "Invalid trace buffer/descriptor budget");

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
    if (cache.instance == instance_id && cache.epoch == epoch && cache.owner != nullptr &&
        cache.ownerId == ownerId)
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
    TraceRequire(fileState.activeWrites == 0,
                 UbTraceCode::STATE,
                 "close",
                 fileState.fileName,
                 "Cannot close active trace file");
    fileState.stream.close();
    TraceRequire(!fileState.stream.fail(),
                 UbTraceCode::IO,
                 "close",
                 fileState.fileName,
                 "Failed to close trace file");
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
                TraceRequire(candidate != nullptr,
                             UbTraceCode::IO,
                             "open",
                             fileState.fileName,
                             "Trace descriptor limit reached with no closable sink");
                CloseTraceFile(*candidate, true);
            }

            namespace fs = std::filesystem;
            std::error_code ec;
            const fs::path parent = fs::path(fileState.fileName).parent_path();
            if (!parent.empty())
            {
                fs::create_directories(parent, ec);
                if (ec)
                {
                    TraceRequire(false, UbTraceCode::IO, "mkdir", parent.string(), ec.message());
                }
            }
            fileState.stream.clear();
            // The first commit of a run owns the file: run-scoped CSV artifacts must not append to
            // a previous run's header and rows. Later commits (LRU reopen) append normally.
            const std::ios::openmode mode =
                fileState.headerCommitted || fileState.headerBytes.empty()
                    ? (std::ios::out | std::ios::app)
                    : (std::ios::out | std::ios::trunc);
            fileState.stream.open(fileState.fileName.c_str(),
                                  mode |
                                      (fileState.binary ? std::ios::binary : std::ios::openmode{}));
            TraceRequire(fileState.stream.is_open(),
                         UbTraceCode::IO,
                         "open",
                         fileState.fileName,
                         "Cannot open trace file");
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
        TraceRequire(!fileState.stream.fail(),
                     UbTraceCode::IO,
                     "write",
                     fileState.fileName,
                     "Failed to write trace file");
        fileState.stream.flush();
        TraceRequire(!fileState.stream.fail(),
                     UbTraceCode::IO,
                     "flush",
                     fileState.fileName,
                     "Failed to flush trace file");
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
UbTraceWriter::AppendBytesImpl(const TraceSinkHandle& sink, std::string line, uint32_t ownerId)
{
    const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
    TraceRequire(sink.IsValid() && sink.instance == instance_id && sink.epoch == epoch,
                 UbTraceCode::HANDLE,
                 "append",
                 "",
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
UbTraceWriter::SetHeaderImpl(const TraceSinkHandle& sink,
                             std::string_view header,
                             std::string_view suffix)
{
    const uint64_t epoch = trace_writer_epoch.load(std::memory_order_acquire);
    TraceRequire(sink.IsValid() && sink.instance == instance_id && sink.epoch == epoch,
                 UbTraceCode::HANDLE,
                 "append",
                 "",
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

UbTraceStatus
UbTraceWriter::SaveFailure(const UbTraceStatus& status)
{
    if (status.code != UbTraceCode::IO && status.code != UbTraceCode::ENCODING)
    {
        return status;
    }
    std::lock_guard<std::mutex> lock(failure_mutex);
    if (!failed.load(std::memory_order_relaxed))
    {
        failure = status;
        failed.store(true, std::memory_order_release);
    }
    return failure;
}

UbTraceStatus
UbTraceWriter::Status() const
{
    if (!failed.load(std::memory_order_acquire))
    {
        return {};
    }
    std::lock_guard<std::mutex> lock(failure_mutex);
    return failure;
}

UbTraceStatus
UbTraceWriter::Configure(const UbTraceWriterConfig& config)
{
    try
    {
        std::lock_guard<std::mutex> lock(files_mutex);
        if (trace_writer_configured && trace_writer_config.chunkBytes == config.chunkBytes &&
            trace_writer_config.highWaterBytes == config.highWaterBytes &&
            trace_writer_config.lowWaterBytes == config.lowWaterBytes &&
            trace_writer_config.maxOpenFiles == config.maxOpenFiles)
        {
            return Status(); // Typed and legacy producers share this writer and its budget.
        }
        TraceRequire(files.empty() && trace_owners.empty(),
                     UbTraceCode::STATE,
                     "configure",
                     "",
                     "Cannot reconfigure an active writer");
        trace_writer_config = config;
        ResolveDescriptorLimit();
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

UbTraceStatus
UbTraceWriter::AppendBytes(const TraceSinkHandle& sink, std::string bytes, uint32_t ownerId)
{
    if (auto status = Status(); !status)
    {
        return status;
    }
    try
    {
        AppendBytesImpl(sink, std::move(bytes), ownerId);
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

UbTraceStatus
UbTraceWriter::SetHeader(const TraceSinkHandle& sink,
                         std::string_view header,
                         std::string_view suffix)
{
    if (auto status = Status(); !status)
    {
        return status;
    }
    try
    {
        SetHeaderImpl(sink, header, suffix);
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

UbTraceStatus
UbTraceWriter::FlushAll()
{
    if (auto status = Status(); !status)
    {
        return status;
    }
    try
    {
        for (auto& [ownerId, owner] : trace_owners)
        {
            (void)ownerId;
            FlushTraceOwner(owner);
        }
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

UbTraceStatus
UbTraceWriter::CloseAll()
{
    if (auto status = Status(); !status)
    {
        return status;
    }
    try
    {
        std::lock_guard<std::mutex> lock(files_mutex);
        for (auto& [name, file] : files)
        {
            (void)name;
            CloseTraceFile(file, false);
        }
        return {};
    }
    catch (const UbTraceFailure& error)
    {
        return SaveFailure(error.status);
    }
}

void
UbTraceWriter::Discard()
{
    // Producers must have stopped. Never drain application chunks on this path.
    std::lock_guard<std::mutex> lock(files_mutex);
    trace_owners.clear();
    files.clear(); // Standard stream destruction may flush its own internal buffer.
    trace_open_sinks.clear();
    trace_open_files = 0;
    trace_lru_clock = 0;
    trace_writer_stats = {};
    trace_writer_config = {};
    trace_writer_configured = false;
    trace_writer_epoch.fetch_add(1, std::memory_order_release);
    std::lock_guard<std::mutex> errorLock(failure_mutex);
    failure = {};
    failed.store(false, std::memory_order_release);
}

UbTraceStatus
UbTraceWriter::Reset()
{
    auto status = FlushAll();
    if (status)
    {
        status = CloseAll();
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
    Discard();
    return status;
}
} // namespace utils
