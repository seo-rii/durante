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
 */
#define _GNU_SOURCE
#include <errno.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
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

static int robust(void) {
  pthread_mutexattr_t attr;
  pthread_mutexattr_init(&attr);
  pthread_mutexattr_setrobust(&attr, PTHREAD_MUTEX_ROBUST);
  pthread_mutex_init(&mutex, &attr);
  pthread_t thread;
  void *locked;
  if (pthread_create(&thread, NULL, owner, NULL) || pthread_join(thread, &locked) || locked)
    return 2;
  struct timespec deadline;
  clock_gettime(CLOCK_REALTIME, &deadline);
  deadline.tv_sec += 2;
  int result = pthread_mutex_timedlock(&mutex, &deadline);
  const char *name = result == EOWNERDEAD ? "EOWNERDEAD"
                     : result == ETIMEDOUT ? "ETIMEDOUT"
                     : result == 0        ? "0"
                                          : "other";
  printf("{\"mode\": \"robust\", \"lock\": \"%s\"}\n", name);
  return 0;
}

int main(int argc, char **argv) {
  if (argc > 1 && !strcmp(argv[1], "scatter"))
    return scatter(argc > 2 ? atoi(argv[2]) : 2000);
  if (argc > 1 && !strcmp(argv[1], "robust"))
    return robust();
  return 2;
}
