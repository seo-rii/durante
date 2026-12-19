/* Generated code whose page protection changes while other threads run it.
 *
 * Worker threads call a small generated function through a register in a loop
 * and check its result. The main thread keeps making the function's page
 * writable and then read-only again (RX -> RWX -> RX), without changing the
 * code. A second phase races two writers covering one and two pages. Both
 * ranges contain the function, so a pending change must survive completion
 * of the other writer's system call. Each change removes the
 * page's executable area in the runtime, often right after it was added and
 * before any worker executed from it. A runtime that kept a stale pointer to
 * such an area when a lookup failed crashed here.
 *
 * Usage: exec_area_race [ROUNDS [THREADS]]. Prints one JSON line.
 */
#define _GNU_SOURCE
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

typedef long (*fn_t)(long);
enum { PAGE_BYTES = 4096 };

static unsigned char *code;
static atomic_int started, stop;
static atomic_long calls, wrong;
static pthread_barrier_t writers_ready;

static void *worker(void *arg) {
  (void)arg;
  fn_t fn = (fn_t)code;
  long n = 1, bad = fn(0) != 1;
  atomic_fetch_add(&started, 1);
  while (!atomic_load_explicit(&stop, memory_order_relaxed)) {
    if (fn(n) != n + 1)
      bad++;
    n++;
  }
  atomic_fetch_add(&calls, n - 1); /* Exclude the warmup call. */
  atomic_fetch_add(&wrong, bad);
  return NULL;
}

static int change_protection(size_t length, long rounds) {
  for (long i = 0; i < rounds; ++i) {
    if (mprotect(code, length, PROT_READ | PROT_WRITE | PROT_EXEC) != 0 ||
        mprotect(code, length, PROT_READ | PROT_EXEC) != 0)
      return -1;
    for (volatile int j = 0; j < 2000; ++j) {
      /* Let the workers run the code between changes. */
    }
  }
  return 0;
}

static void *second_writer(void *arg) {
  pthread_barrier_wait(&writers_ready);
  return change_protection(2 * PAGE_BYTES, *(long *)arg) == 0 ? NULL : arg;
}

int main(int argc, char **argv) {
  long rounds = argc > 1 ? atol(argv[1]) : 5000;
  int threads = argc > 2 ? atoi(argv[2]) : 3;
  if (rounds <= 0 || threads < 1 || threads > 16)
    return 2;
  code = mmap(NULL, 2 * PAGE_BYTES, PROT_READ | PROT_WRITE | PROT_EXEC,
              MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  if (code == MAP_FAILED)
    return 2;
  static const unsigned char body[] = {
      0x48, 0x8d, 0x47, 0x01, /* lea rax, [rdi+1] */
      0xc3,                   /* ret */
  };
  memcpy(code, body, sizeof(body));
  if (mprotect(code, 2 * PAGE_BYTES, PROT_READ | PROT_EXEC) != 0)
    return 2;
  pthread_t tid[16];
  for (int i = 0; i < threads; ++i) {
    if (pthread_create(&tid[i], NULL, worker, NULL) != 0)
      return 2;
  }
  while (atomic_load(&started) < threads)
    sched_yield();
  if (change_protection(PAGE_BYTES, rounds) != 0)
    return 3;

  long overlap_rounds = rounds / 2 + rounds % 2;
  pthread_t writer;
  void *result;
  if (pthread_barrier_init(&writers_ready, NULL, 2) != 0 ||
      pthread_create(&writer, NULL, second_writer, &overlap_rounds) != 0)
    return 2;
  pthread_barrier_wait(&writers_ready);
  if (change_protection(PAGE_BYTES, overlap_rounds) != 0 ||
      pthread_join(writer, &result) != 0 || result != NULL)
    return 3;
  pthread_barrier_destroy(&writers_ready);
  atomic_store(&stop, 1);
  for (int i = 0; i < threads; ++i)
    if (pthread_join(tid[i], NULL) != 0)
      return 2;
  printf("{\"rounds\":%ld,\"overlap_rounds\":%ld,\"calls\":%ld,\"wrong\":%ld}\n",
         rounds, overlap_rounds, atomic_load(&calls), atomic_load(&wrong));
  return atomic_load(&wrong) != 0;
}
