/* Ordinary programs whose behavior -protect_meter could change
 * (tests/meter_protect_compat.py). Prints one JSON line.
 *
 *   scatter ROUNDS  Map a fresh page, write an AVX-512 scatter kernel to it,
 *                   make it executable, call it and unmap it, ROUNDS times:
 *                   the runtime builds the block anew each time and deletes
 *                   it with the mapping. Every call's stores are checked.
 *                   Exits 77 without AVX-512F. (A kernel rewritten in place
 *                   is not used: once the runtime sandboxes its page, it
 *                   cannot encode its write check for a scatter.)
 *   robust          A thread locks a robust mutex and exits without unlocking
 *                   it; the main thread then locks it with a 2 s timeout.
 *                   Natively the kernel marks the owner dead and the lock
 *                   returns EOWNERDEAD.
 *   robust-process  A forked child locks two process-shared robust mutexes in
 *                   a shared mapping, one in its main thread and one in a
 *                   second thread, and leaves through exit_group (_exit) while
 *                   the second thread waits. The parent then locks each with a
 *                   2 s timeout: natively both return EOWNERDEAD.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>
#include <time.h>

/* mov eax, 0xffff; kmovw k1, eax; vmovdqu32 zmm0, [rsi]; vmovdqu32 zmm1, [rdx] */
static const unsigned char setup[] = {
    0xb8, 0xff, 0xff, 0x00, 0x00, 0xc5, 0xf8, 0x92, 0xc8, 0x62, 0xf1,
    0x7e, 0x48, 0x6f, 0x06, 0x62, 0xf1, 0x7e, 0x48, 0x6f, 0x0a};
/* vpscatterdd [rdi + zmm1*4 + disp]{k1}, zmm0; vzeroupper; ret.
 * The +516 form has a nonzero byte in the second 64-bit instruction word. */
static const unsigned char store[] = {
    0x62, 0xf2, 0x7d, 0x49, 0xa0, 0x04, 0x8f, 0xc5, 0xf8, 0x77, 0xc3};
static const unsigned char displaced_store[] = {
    0x62, 0xf2, 0x7d, 0x49, 0xa0, 0x84, 0x8f, 0x04, 0x02, 0x00, 0x00, 0xc5, 0xf8, 0x77, 0xc3};
enum { displaced_elements = 516 / sizeof(int32_t) };

typedef void (*scatter_t)(int32_t *base, const int32_t *values, const int32_t *indices);

static int scatter(int rounds) {
  if (!__builtin_cpu_supports("avx512f")) {
    printf("{\"mode\": \"scatter\", \"skipped\": \"no avx512f\"}\n");
    return 77;
  }
  int32_t values[16] __attribute__((aligned(64))), indices[16] __attribute__((aligned(64)));
  int32_t out[64 + displaced_elements], expected[64 + displaced_elements];
  long bad = 0;
  for (int r = 0; r < rounds; ++r) {
    unsigned char *code = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS,
                               -1, 0);
    if (code == MAP_FAILED)
      return 2;
    const int offset = r % 2 ? displaced_elements : 0;
    memcpy(code, setup, sizeof(setup));
    if (offset)
      memcpy(code + sizeof(setup), displaced_store, sizeof(displaced_store));
    else
      memcpy(code + sizeof(setup), store, sizeof(store));
    if (mprotect(code, 4096, PROT_READ | PROT_EXEC) != 0)
      return 2;
    memset(expected, 0xff, sizeof(expected));
    for (int i = 0; i < 16; ++i) {
      values[i] = r * 16 + i;
      indices[i] = (i * 7 + r) % 4 * 16 + i; /* Distinct, within each 64-element slice. */
      expected[offset + indices[i]] = values[i];
    }
    memset(out, 0xff, sizeof(out));
    ((scatter_t)(void *)code)(out, values, indices);
    munmap(code, 4096);
    for (size_t i = 0; i < sizeof(out) / sizeof(out[0]); ++i)
      bad += out[i] != expected[i];
  }
  printf("{\"mode\": \"scatter\", \"rounds\": %d, \"bad\": %ld}\n", rounds, bad);
  return bad != 0;
}

static pthread_mutex_t mutex;

static void *owner(void *arg) {
  (void)arg;
  return (void *)(intptr_t)pthread_mutex_lock(&mutex); /* Exits holding it. */
}

static void robust_init(pthread_mutex_t *m, int shared) {
  pthread_mutexattr_t attr;
  pthread_mutexattr_init(&attr);
  pthread_mutexattr_setrobust(&attr, PTHREAD_MUTEX_ROBUST);
  pthread_mutexattr_setpshared(&attr, shared);
  pthread_mutex_init(m, &attr);
  pthread_mutexattr_destroy(&attr);
}

static const char *timed_lock(pthread_mutex_t *m) {
  struct timespec deadline;
  clock_gettime(CLOCK_REALTIME, &deadline);
  deadline.tv_sec += 2;
  int result = pthread_mutex_timedlock(m, &deadline);
  return result == EOWNERDEAD ? "EOWNERDEAD"
         : result == ETIMEDOUT ? "ETIMEDOUT"
         : result == 0        ? "0"
                              : "other";
}

static int robust(void) {
  robust_init(&mutex, PTHREAD_PROCESS_PRIVATE);
  pthread_t thread;
  void *locked;
  if (pthread_create(&thread, NULL, owner, NULL) || pthread_join(thread, &locked) || locked)
    return 2;
  printf("{\"mode\": \"robust\", \"lock\": \"%s\"}\n", timed_lock(&mutex));
  return 0;
}

typedef struct {
  pthread_mutex_t main, thread;
  int locked;
} shared_locks_t;

static void *hold_and_wait(void *arg) {
  shared_locks_t *s = arg;
  if (pthread_mutex_lock(&s->thread) == 0)
    __atomic_store_n(&s->locked, 1, __ATOMIC_RELEASE);
  for (;;)
    pause(); /* Still waiting when the main thread calls _exit. */
  return NULL;
}

static int robust_process(void) {
  shared_locks_t *s = mmap(NULL, sizeof(*s), PROT_READ | PROT_WRITE, MAP_SHARED | MAP_ANONYMOUS,
                           -1, 0);
  if (s == MAP_FAILED)
    return 2;
  robust_init(&s->main, PTHREAD_PROCESS_SHARED);
  robust_init(&s->thread, PTHREAD_PROCESS_SHARED);
  pid_t child = fork();
  if (child < 0)
    return 2;
  if (child == 0) {
    pthread_t thread;
    if (pthread_mutex_lock(&s->main) || pthread_create(&thread, NULL, hold_and_wait, s))
      _exit(3);
    while (!__atomic_load_n(&s->locked, __ATOMIC_ACQUIRE))
      sched_yield();
    _exit(0);
  }
  int status;
  if (waitpid(child, &status, 0) != child || !WIFEXITED(status) || WEXITSTATUS(status))
    return 2;
  const char *main_lock = timed_lock(&s->main);
  printf("{\"mode\": \"robust-process\", \"main\": \"%s\", \"thread\": \"%s\"}\n", main_lock,
         timed_lock(&s->thread));
  return 0;
}

int main(int argc, char **argv) {
  if (argc > 1 && !strcmp(argv[1], "scatter"))
    return scatter(argc > 2 ? atoi(argv[2]) : 2000);
  if (argc > 1 && !strcmp(argv[1], "robust"))
    return robust();
  if (argc > 1 && !strcmp(argv[1], "robust-process"))
    return robust_process();
  return 2;
}
