// SPDX-License-Identifier: GPL-2.0-only
// Linux-only integration fixture. Interpose real file I/O; no production fault switches.
#include <atomic>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <limits.h>
#include <mpi.h>
#include <ostream>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <utility>

namespace
{
std::atomic<unsigned> matches{0};
thread_local bool inStreamFlush{false};

int
Rank()
{
    const auto* rank = std::getenv("OMPI_COMM_WORLD_RANK");
    return rank ? std::atoi(rank) : 0;
}

void
Report(const char* operation, const char* path)
{
    char text[PATH_MAX + 160];
    const auto count = std::snprintf(text,
                                     sizeof(text),
                                     "TRACE_FAULT %s rank=%d pid=%d tid=%ld path=%s\n",
                                     operation,
                                     Rank(),
                                     getpid(),
                                     syscall(SYS_gettid),
                                     path);
    syscall(SYS_write, STDERR_FILENO, text, static_cast<size_t>(count));
}

bool
Fail(const char* operation, const char* path)
{
    const auto* requested = std::getenv("UB_TRACE_FAULT_OP");
    const auto* target = std::getenv("UB_TRACE_FAULT_PATH");
    const auto* rank = std::getenv("UB_TRACE_FAULT_RANK");
    const auto* thread = std::getenv("UB_TRACE_FAULT_THREAD");
    if (!requested || !target || !path || std::strcmp(requested, operation) != 0 ||
        !std::strstr(path, target) || (rank && Rank() != std::atoi(rank)))
    {
        return false;
    }
    const bool main = syscall(SYS_gettid) == getpid();
    if (thread && ((std::strcmp(thread, "main") == 0 && !main) ||
                   (std::strcmp(thread, "worker") == 0 && main)))
    {
        return false;
    }
    const auto* after = std::getenv("UB_TRACE_FAULT_AFTER");
    const unsigned occurrence = after ? static_cast<unsigned>(std::atoi(after)) : 1;
    if (++matches != occurrence)
    {
        return false;
    }
    if (const auto* delay = std::getenv("UB_TRACE_FAULT_DELAY_MS"))
    {
        usleep(static_cast<useconds_t>(std::atoi(delay)) * 1000);
    }
    Report(operation, path);
    errno = EIO;
    return true;
}

bool
FailFd(const char* operation, int fd)
{
    char link[80], path[PATH_MAX + 1];
    std::snprintf(link, sizeof(link), "/proc/self/fd/%d", fd);
    const auto count = readlink(link, path, PATH_MAX);
    if (count < 0)
    {
        return false;
    }
    path[count] = '\0';
    return Fail(operation, path);
}
} // namespace

extern "C" FILE*
fopen64(const char* path, const char* mode)
{
    static auto original =
        reinterpret_cast<FILE* (*)(const char*, const char*)>(dlsym(RTLD_NEXT, "fopen64"));
    return Fail("open", path) ? nullptr : original(path, mode);
}

extern "C" FILE*
fopen(const char* path, const char* mode)
{
    static auto original =
        reinterpret_cast<FILE* (*)(const char*, const char*)>(dlsym(RTLD_NEXT, "fopen"));
    return Fail("open", path) ? nullptr : original(path, mode);
}

extern "C" ssize_t
write(int fd, const void* data, size_t size)
{
    static auto original =
        reinterpret_cast<ssize_t (*)(int, const void*, size_t)>(dlsym(RTLD_NEXT, "write"));
    return ((inStreamFlush && FailFd("flush", fd)) || FailFd("write", fd))
               ? -1 : original(fd, data, size);
}

// libstdc++ filebuf sync writes its own buffer, without calling C fflush.
// Keep the real ostream flush and inject only its underlying matching write.
extern "C" std::ostream& TraceStreamFlush(std::ostream* stream) asm("_ZNSo5flushEv");
extern "C" std::ostream&
TraceStreamFlush(std::ostream* stream)
{
    static auto original = reinterpret_cast<std::ostream& (*)(std::ostream*)>(
        dlsym(RTLD_NEXT, "_ZNSo5flushEv"));
    struct Restore
    {
        bool previous{std::exchange(inStreamFlush, true)};
        ~Restore() { inStreamFlush = previous; }
    } restore;
    return original(stream);
}

extern "C" int
fflush(FILE* file)
{
    static auto original = reinterpret_cast<int (*)(FILE*)>(dlsym(RTLD_NEXT, "fflush"));
    return file && FailFd("flush", fileno(file)) ? EOF : original(file);
}

extern "C" int
fclose(FILE* file)
{
    static auto original = reinterpret_cast<int (*)(FILE*)>(dlsym(RTLD_NEXT, "fclose"));
    const bool fail = FailFd("close", fileno(file));
    const auto result = original(file);
    if (fail)
    {
        errno = EIO;
        return EOF;
    }
    return result;
}

extern "C" int
mkdir(const char* path, mode_t mode)
{
    static auto original =
        reinterpret_cast<int (*)(const char*, mode_t)>(dlsym(RTLD_NEXT, "mkdir"));
    return Fail("mkdir", path) ? -1 : original(path, mode);
}

extern "C" int
rename(const char* source, const char* destination)
{
    static auto original =
        reinterpret_cast<int (*)(const char*, const char*)>(dlsym(RTLD_NEXT, "rename"));
    return Fail("rename", destination) ? -1 : original(source, destination);
}

extern "C" int
MPI_Barrier(MPI_Comm communicator)
{
    static auto original = reinterpret_cast<int (*)(MPI_Comm)>(dlsym(RTLD_NEXT, "MPI_Barrier"));
    if (std::getenv("UB_TRACE_FAULT_LOG_COLLECTIVES"))
    {
        Report("barrier-enter", "MPI communicator");
    }
    const auto result = original(communicator);
    if (std::getenv("UB_TRACE_FAULT_LOG_COLLECTIVES"))
    {
        Report("barrier-exit", "MPI communicator");
    }
    return result;
}
