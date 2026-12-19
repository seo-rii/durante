/* Run the two colors.rs histogram loops in an isolated anonymous mapping.
 * Only the mapping's page advice varies. All verification follows timing. */
#define _GNU_SOURCE
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

enum { PAGE = 4096, HUGE = 2 << 20, BYTES = 16 << 20, KEYS = 4096 };

struct sample {
    struct timespec cpu;
    struct rusage usage;
};

static int sample(struct sample *s) {
    return clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &s->cpu) || getrusage(RUSAGE_SELF, &s->usage);
}

static long delta(struct timeval a, struct timeval b) {
    return ((b.tv_sec - a.tv_sec) * 1000000L + b.tv_usec - a.tv_usec) * 1000;
}

static void phase(const struct sample *a, const struct sample *b) {
    printf("{\"cpu_ns\":%ld,\"user_ns\":%ld,\"system_ns\":%ld,\"minor\":%ld,\"major\":%ld}",
           (b->cpu.tv_sec - a->cpu.tv_sec) * 1000000000L + b->cpu.tv_nsec - a->cpu.tv_nsec,
           delta(a->usage.ru_utime, b->usage.ru_utime), delta(a->usage.ru_stime, b->usage.ru_stime),
           b->usage.ru_minflt - a->usage.ru_minflt, b->usage.ru_majflt - a->usage.ru_majflt);
}

/* Only accept the exact table VMA. Adjacent guard pages have no access. */
static int backing(uintptr_t start, long *rss, long *huge) {
    FILE *in = fopen("/proc/self/smaps", "r");
    if (!in)
        return 0;
    char line[512];
    int found = 0;
    while (fgets(line, sizeof(line), in)) {
        unsigned long lo, hi;
        if (sscanf(line, "%lx-%lx", &lo, &hi) == 2) {
            if (found)
                break;
            found = lo == start && hi == start + BYTES;
        } else if (found) {
            sscanf(line, "Rss: %ld kB", rss);
            sscanf(line, "AnonHugePages: %ld kB", huge);
        }
    }
    fclose(in);
    return *rss >= 0 && *huge >= 0;
}

static uint32_t draw(uint32_t *state, uint32_t spacing) {
    *state = *state * 1664525u + 1013904223u;
    return (*state >> 20) * spacing;
}

int main(int argc, char **argv) {
    uint32_t n, k, spacing, state;
    char extra;
    if (argc != 2 || getpagesize() != PAGE ||
        scanf("%u%u%u%u %c", &n, &k, &spacing, &state, &extra) != 4 ||
        k != KEYS || !n || n > 262144 || (spacing != 1 && spacing != 1024))
        return 1;
    const size_t length = BYTES + HUGE + 2 * PAGE;
    void *mapping = mmap(NULL, length, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (mapping == MAP_FAILED)
        return 2;
    uintptr_t start = ((uintptr_t)mapping + PAGE + HUGE - 1) & ~(uintptr_t)(HUGE - 1);
    uint32_t *table = (uint32_t *)start;
    if (mprotect(table, BYTES, PROT_READ | PROT_WRITE))
        return 3;
    int advice = 0;
    if (!strcmp(argv[1], "nohugepage"))
        advice = MADV_NOHUGEPAGE;
    else if (!strcmp(argv[1], "hugepage"))
        advice = MADV_HUGEPAGE;
    else if (strcmp(argv[1], "default"))
        return 4;
    if (advice && madvise(table, BYTES, advice))
        return 4;

    int cpu = sched_getcpu();
    struct sample start_write, start_read, end;
    uint64_t pairs = 0;
    /* Touch the accounting buffers before the first timed loop. */
    if (sample(&start_read) || sample(&end) || sample(&start_write))
        return 5;
    for (uint32_t i = 0; i < n; ++i)
        ++table[draw(&state, spacing)];
    if (sample(&start_read))
        return 5;
    for (uint32_t i = 0; i < n; ++i)
        pairs += table[draw(&state, spacing)];
    if (sample(&end) || cpu < 0 || cpu != sched_getcpu())
        return 5;

    long rss = -1, huge = -1;
    if (!backing(start, &rss, &huge))
        return 6;
    printf("{\"cpu\":%d,\"rss_kib\":%ld,\"huge_kib\":%ld,\"write\":", cpu, rss, huge);
    phase(&start_write, &start_read);
    printf(",\"read\":");
    phase(&start_read, &end);
    printf("}\n%lu\n", (unsigned long)pairs);
    uint32_t counts[KEYS];
    for (unsigned i = 0; i < KEYS; ++i)
        counts[i] = table[i * spacing];
    return munmap(mapping, length) || fwrite(counts, sizeof(*counts), KEYS, stdout) != KEYS;
}
