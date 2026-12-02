#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

static const size_t size = 256UL << 20, alignment = 2UL << 20, stride = 4096;

static void fail(const char *name) {
    perror(name);
    exit(1);
}

static int64_t cpu_ns(const struct timespec *t) {
    return (int64_t)t->tv_sec * 1000000000 + t->tv_nsec;
}

static int64_t usec(const struct timeval *v) {
    return (int64_t)v->tv_sec * 1000000 + v->tv_usec;
}

static void print_usage(const struct rusage *r) {
    printf("{\"user_us\":%" PRId64 ",\"system_us\":%" PRId64 ",\"minor_faults\":%ld,\"major_faults\":%ld}",
           usec(&r->ru_utime), usec(&r->ru_stime), r->ru_minflt, r->ru_majflt);
}

static long huge_kb(uintptr_t start) {
    FILE *map = fopen("/proc/self/smaps", "r");
    if (!map) fail("smaps");
    char line[512];
    int found = 0, selected = 0;
    long result = -1;
    while (fgets(line, sizeof(line), map)) {
        uintptr_t lo, hi;
        long amount;
        if (sscanf(line, "%" SCNxPTR "-%" SCNxPTR, &lo, &hi) == 2) {
            selected = lo == start && hi == start + size;
            if (selected) ++found;
        } else if (selected && sscanf(line, "AnonHugePages: %ld kB", &amount) == 1) {
            result = amount;
        }
    }
    if (ferror(map)) fail("read smaps");
    fclose(map);
    return found == 1 ? result : -1;
}

int main(int argc, char **argv) {
    if (argc != 2 || (strcmp(argv[1], "nohuge") && strcmp(argv[1], "huge"))) return 2;
    cpu_set_t cpus;
    if (sched_getaffinity(0, sizeof(cpus), &cpus) < 0) fail("getaffinity");
    if (CPU_COUNT(&cpus) != 1 || !CPU_ISSET(1, &cpus) || sysconf(_SC_PAGESIZE) != (long)stride) return 3;
    unsigned char *raw = mmap(NULL, size + alignment, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (raw == MAP_FAILED) fail("mmap");
    uintptr_t base = (uintptr_t)raw;
    uintptr_t addr = (base + alignment - 1) & ~(alignment - 1);
    size_t prefix = (size_t)(addr - base), suffix = alignment - prefix;
    if (prefix && munmap(raw, prefix)) fail("munmap leading");
    if (suffix && munmap((void *)(addr + size), suffix)) fail("munmap trailing");
    volatile unsigned char *memory = (void *)addr;
    int advice = strcmp(argv[1], "huge") == 0 ? MADV_HUGEPAGE : MADV_NOHUGEPAGE;
    if (madvise((void *)addr, size, advice)) fail("madvise");
    struct timespec begin, end;
    struct rusage before, after;
    // Warm syscall wrappers and destination stack slots before the measured loop.
    if (clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &end) || getrusage(RUSAGE_SELF, &after)) fail("warm clocks");
    if (getrusage(RUSAGE_SELF, &before) || clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &begin)) fail("begin");
    for (size_t i = 0; i < size / stride; ++i) memory[i * stride] = (unsigned char)(1 + (i & 127));
    if (clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &end) || getrusage(RUSAGE_SELF, &after)) fail("end");
    long thp = huge_kb(addr);
    uint64_t checksum = 0;
    for (size_t i = 0; i < size / stride; ++i) checksum += memory[i * stride];
    printf("{\"mode\":\"%s\",\"cpu\":%d,\"bytes\":%zu,\"address_mod_2m\":%" PRIuPTR
           ",\"touched_pages\":%zu,\"checksum\":%" PRIu64 ",\"anon_huge_kb\":%ld,\"before_cpu_ns\":%" PRId64
           ",\"after_cpu_ns\":%" PRId64 ",\"cpu_ns\":%" PRId64 ",\"before\":",
           argv[1], sched_getcpu(), size, addr % alignment, size / stride, checksum, thp,
           cpu_ns(&begin), cpu_ns(&end), cpu_ns(&end)-cpu_ns(&begin));
    print_usage(&before);
    printf(",\"after\":");
    print_usage(&after);
    printf(",\"minor_faults\":%ld,\"major_faults\":%ld}\n",
           after.ru_minflt-before.ru_minflt, after.ru_majflt-before.ru_majflt);
    if (munmap((void *)addr, size)) fail("munmap result");
    return 0;
}
