/*
 * Derived from DynamoRIO api/samples/inscount.cpp and countcalls.c.
 * Copyright (c) 2014-2023 Google, Inc. All rights reserved.
 * Copyright (c) 2011 Massachusetts Institute of Technology. All rights
 * reserved. Copyright (c) 2003-2010 VMware, Inc. All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions are met:
 *
 * * Redistributions of source code must retain the above copyright notice,
 *   this list of conditions and the following disclaimer.
 * * Redistributions in binary form must reproduce the above copyright notice,
 *   this list of conditions and the following disclaimer in the documentation
 *   and/or other materials provided with the distribution.
 * * Neither the name of VMware, Inc. nor the names of its contributors may be
 *   used to endorse or promote products derived from this software without
 *   specific prior written permission.
 *
 * THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
 * AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
 * IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
 * ARE DISCLAIMED. IN NO EVENT SHALL VMWARE, INC. OR CONTRIBUTORS BE LIABLE FOR
 * ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
 * DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
 * SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
 * CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
 * OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
 * OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
 */

#include "dr_api.h"
#include "drmgr.h"
#include "durante_runtime.h"
#include "cpu_policy.h"
#include "cpuid_emulation.h"
#include "latency_bound.h"
#include "activity_types.h"
#include "activity.h"
#include "locality.h"
#ifdef DURANTE_TEST_BLOCK_LATENCY_BOUND
/* The state-function harness stubs only IR accessors and supplies bounds. */
static uint32_t DURANTE_TEST_BLOCK_LATENCY_BOUND(void *drcontext, void *tag, instrlist_t *bb,
                                                 uint instructions);
#define durante_block_latency_bound DURANTE_TEST_BLOCK_LATENCY_BOUND
#else
#define durante_block_latency_bound durante_latency_bound_x16
#endif
#include <elf.h>
#include <errno.h>
#include <fcntl.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <linux/mman.h>
#include <sys/shm.h>
#include <sys/stat.h>
#include <signal.h>
#include <sys/syscall.h>
#include <sys/uio.h>
#include <unistd.h>
#ifndef X86_64
#error "durante supports Linux x86-64 only"
#endif
#define CLONE_THREAD_FLAG UINT64_C(0x00010000)
#define CLONE_VM_FLAG UINT64_C(0x00000100)
#define CLONE_VFORK_FLAG UINT64_C(0x00004000)
#define CLONE_FILES_FLAG UINT64_C(0x00000400)
#define CLONE_CLEAR_SIGHAND_FLAG UINT64_C(0x100000000)
#define X32_SYSCALL_BIT 0x40000000U
#define MAX_STREAM_BYTES (1024 * 1024)
#define MAX_EVENTS 4096

typedef struct {
  uint64_t instructions, counter_overflows;
  /* Optional static latency bound (latency_bound.h), in 1/16 cycles. The
   * current block's charge is kept so a replay can return its unexecuted
   * share; an unanalyzable block or underflow is sticky invalidity. Flat
   * entries reach these fields with 8-bit displacements.
   * latency_entry_base is the counter before the most recent flat entry's
   * charge, which relocation restores and the next entry checks for a wrap
   * (as entry_base does for instructions). */
  uint64_t latency_bound_x16, latency_entry_base;
  uint32_t block_instructions, block_bound_x16;
  uint64_t unsupported_rep_entries;
  uint64_t rep_movs_bytes, rep_stos_bytes, rep_movs_entries, rep_stos_entries;
  uint64_t published_instructions, published_movs, published_stos;
  /* Flat live entries charge a block by counting live_room down from
   * fast_until - instructions - 1, and store no other count than the
   * optional latency bound. instructions lags until settle_live_count() adds
   * the distance live_room has moved since room_settled. A negative value
   * takes the boundary callback. It may run low after replay or relocation,
   * which only adds a callback; the callback recomputes it. entry_room is
   * live_room before the current entry, or ENTRY_ROOM_CHARGED once the
   * callback has charged that entry. */
  int64_t live_room, entry_room;
  /* The value of instructions before the most recent block entry (set by flat
   * entries without a live clock, and by the live boundary callback), and its
   * value just after a RETRY rollback. */
  uint64_t entry_base, restart_base;
  uint64_t fast_until; /* The raw TLS entry tests after subtracting. Zero forces a callback. */
  int64_t room_settled;
  byte *raw_tls_base; /* This thread's runtime segment base, for state restoration. */
  bool pending_stdin_read, received_stdin;
  bool rep_error;
  bool replay_error;
  /* A CPUID-profile request outside the fixed table (sticky invalidity). */
  bool cpuid_error;
  uint64_t signals, rep_bytes, rep_entries;
  uint32_t write_block_instructions, write_block_bound_x16;
  bool latency_error;
  app_pc write_pc, write_next_pc, restart_pc;
  uint64_t write_suffix, write_rep_request, restart_rep_request;
  int write_rep_opcode, write_rep_bytes, write_rep_count_reg;
  int restart_rep_opcode, restart_rep_bytes, restart_rep_count_reg;
  bool write_rep, restart_rep, restart_entered;
  bool pending_spawn, pending_exec, pending_unsupported;
  int pending_syscall;
  uint64_t pending_clone_flags;
  process_id_t child_pid;
  char child_segment[80];
  int child_file, child_exit_code;
  size_t child_bytes;
  uint64_t child_sequence;
  bool child_exit_seen, child_policy_exit;
  uint64_t memory_operand_bytes;
  uint32_t write_suffix_bytes, write_operand_bytes;
  /* The arguments a live entry passes to the shared boundary routine. Kept
   * after the fields the entries access with 8-bit displacements. */
  int32_t boundary_count;
  app_pc boundary_pc;
  byte *boundary_routine;
  /* The boundary routine's private stack (its top is 16-byte aligned), and
   * the two registers it keeps here while that stack is in use. */
  byte *boundary_stack, *boundary_stack_top;
  reg_t boundary_rsp;
  /* -protect_meter syscall state (meter_protect.h): a parameter replaced by a
   * validated copy for the current syscall, and the copies themselves. */
  int protect_param;
  reg_t protect_param_value, protect_param_saved;
  bool protect_open, protect_map;
  int protect_open_flags;
  struct iovec protect_iov[64];
  stack_t protect_stack;
  uint64_t protect_clone_args[16];
  /* The robust futex list this thread registered, which protection records
   * instead of registering it with the kernel (protect_exit_robust_list()). */
  ptr_uint_t protect_robust_head;
  /* tls_live: the stop and countdown at which restore_state() last undid an
   * inline charge, so that restoring the same stop again changes nothing. */
  byte *undo_stop;
  uint64_t undo_instructions;
  int64_t undo_room;
  activity_state_t activity;
  locality_state_t locality;
} thread_data_t;
/* Flat and live entries address these fields with 8-bit displacements. */
_Static_assert(offsetof(thread_data_t, entry_base) + 8 <= 128 &&
                   offsetof(thread_data_t, block_bound_x16) + 4 <= 128,
               "entry fields need 8-bit displacements");
static int tls_index;
/* In ordinary static code the generated accounting runs at every block and
 * store. Mirror the drmgr-owned pointer for a single segment-relative load. */
static bool raw_tls_enabled;
static reg_id_t raw_tls_register;
static uint raw_tls_offset, raw_tls_slots;
static bool packed_memory_writes;
/* Client-owned raw TLS slots: the accounting pointer, two scratch spills and
 * the packed write checkpoint. Operand-byte mode also uses a word for the
 * suffix and operand widths. Private spill slots let restore_state() recognize
 * exactly this client's sequences; the runtime's shared spill slots are also
 * used by its mangling. */
enum {
  RAW_TLS_STATE,
  RAW_TLS_SPILL_RCX,
  RAW_TLS_SPILL_R11,
  RAW_TLS_WRITE,
  RAW_TLS_WRITE_BYTES, /* Operand-byte mode only: the write's suffix and operand widths. */
  RAW_TLS_SLOTS
};
/* -protect_meter (flat mode only) adds a slot set by a failed inline store
 * check, and the checkpoint identity test build one for each write's full
 * address. */
enum { RAW_TLS_VIOLATION = RAW_TLS_SLOTS, RAW_TLS_PROTECT_SLOTS };
#ifdef DURANTE_TEST_CHECKPOINT_IDENTITY
enum { RAW_TLS_WRITE_PC = RAW_TLS_PROTECT_SLOTS, RAW_TLS_IDENTITY_SLOTS };
#endif
/* The segment-relative clock (tls_live) shares RAW_TLS_WRITE between the
 * countdown and the write checkpoint. The boundary routine's arguments and
 * saved state follow every slot another mode or test build uses. */
enum {
  RAW_TLS_BOUNDARY_COUNT = RAW_TLS_PROTECT_SLOTS + 1,
  RAW_TLS_BOUNDARY_PC,
  RAW_TLS_RESUME,
  RAW_TLS_SAVED_RSP,
  RAW_TLS_STACK_TOP,
  RAW_TLS_ROUTINE,
  RAW_TLS_LIVE_SLOTS
};
/* tls_live excludes the protected layout. */
enum { RAW_TLS_SECOND_INDEX = RAW_TLS_VIOLATION };
#ifdef DURANTE_TEST_CHECKPOINT_IDENTITY
_Static_assert((int)RAW_TLS_BOUNDARY_COUNT >= (int)RAW_TLS_IDENTITY_SLOTS,
               "live slots follow the identity slot");
#endif
/* The plain counter (no latency bound, operand bytes, meter protection or
 * cache probe), with or without -live_work_v1, charges blocks through the
 * segment-relative countdown entry; other flat modes keep their state in
 * thread_data_t. With or without a live page the countdown also selects
 * sparse locality samples on plain entries. */
static bool tls_live;
static activity_counts_t total_activity;
static locality_counts_t total_locality;
/* Without a live clock nothing is published between syscalls. Every block and
 * store then uses flag-free inline accounting, including shared libraries and
 * generated code. Restart validation moves from block entry to the callbacks
 * that consume restart state (see settle_restart). */
static bool flat_inline;
static void *state_lock;
static int report_file = -1;
static process_id_t owner_pid;
static char outdir[4096], segment[80];
static uint64_t total_instructions, total_signals, total_rep_bytes,
    total_rep_entries, total_unsupported_rep_entries, threads_started,
    threads_ended, event_sequence;
static uint64_t total_rep_movs_bytes, total_rep_stos_bytes,
    total_rep_movs_entries, total_rep_stos_entries;
static bool rep_bytes_enabled, accounting_error, app_exit_seen, report_written;
static bool deny_avx, deny_simd;
/* -protect_meter: isolate the meter from the application (meter_protect.h). */
static bool protect_meter;
static uint64_t live_dev, live_ino;
static bool latency_bound_enabled, memory_operand_bytes_enabled;
static uint64_t total_latency_bound_x16, total_memory_operand_bytes;
static app_pc cpu_policy_exit_pc;
/* A replay callback must never do I/O or take a lock, even on a broken TLS
 * invariant.  This sticky process/shared-VM flag invalidates every snapshot. */
static int replay_without_tls;
/* Linux x86-64 little-endian ABI for -live_work_v1. The owner exclusively
 * creates a fresh, zero-filled file for one role before launch. All mappings of
 * a followed tree contribute to this one file, including across exec. */
typedef struct {
  uint64_t ready, invalid, instructions, movs, stos, overflow;
} live_work_t;
_Static_assert(sizeof(live_work_t) == 48 && __atomic_always_lock_free(8, 0),
               "live work requires lock-free aligned 64-bit counters");
static live_work_t *live_work;
static bool live_work_require_eligible;
static int app_exit_code;
static size_t file_bytes;
#ifdef DURANTE_TEST_COUNT_LOCATIONS
#include "../tests/count_locations/profile.h"
#endif

#ifdef DURANTE_L1D_PROBE
static bool probe_l1d, probe_outer_requested;
#endif

/* Only the original file-backed text of a static main executable is qualified
 * for the ordinary inline client. Unknown ELF layouts take the checked calls. */
static uintptr_t static_text_start, static_text_end, static_text_page_start;
static bool static_text_revoked;

static void find_static_text(const module_data_t *main) {
  Elf64_Ehdr elf;
  if (!main || !main->num_segments || main->segments[0].start != main->start ||
      main->segments[0].offset || !(main->segments[0].prot & DR_MEMPROT_READ) ||
      !dr_safe_read(main->start, sizeof(elf), &elf, NULL) ||
      memcmp(elf.e_ident, ELFMAG, SELFMAG) || elf.e_ident[EI_CLASS] != ELFCLASS64 ||
      elf.e_ident[EI_DATA] != ELFDATA2LSB || elf.e_machine != EM_X86_64 ||
      elf.e_type != ET_EXEC || elf.e_entry != (uintptr_t)main->entry_point ||
      elf.e_phentsize != sizeof(Elf64_Phdr) || !elf.e_phnum || elf.e_phnum > 128)
    return;
  size_t mapped = (uintptr_t)main->segments[0].end - (uintptr_t)main->start;
  if (elf.e_phoff > mapped || elf.e_phnum * sizeof(Elf64_Phdr) > mapped - elf.e_phoff)
    return;
  uintptr_t start = 0, end = 0;
  for (uint i = 0; i < elf.e_phnum; ++i) {
    Elf64_Phdr ph;
    if (!dr_safe_read(main->start + elf.e_phoff + i * sizeof(ph), sizeof(ph), &ph, NULL) ||
        ph.p_type == PT_INTERP || ph.p_type == PT_DYNAMIC)
      return;
    if (ph.p_type == PT_LOAD && ph.p_flags == (PF_R | PF_X) && ph.p_filesz <= ph.p_memsz &&
        ph.p_filesz <= UINTPTR_MAX - ph.p_vaddr && elf.e_entry >= ph.p_vaddr &&
        elf.e_entry - ph.p_vaddr < ph.p_filesz) {
      start = ph.p_vaddr;
      end = start + ph.p_filesz;
    }
  }
  for (uint i = 0; start && i < main->num_segments; ++i) {
    const module_segment_data_t *seg = &main->segments[i];
    if (seg->prot == (DR_MEMPROT_READ | DR_MEMPROT_EXEC) &&
        start >= (uintptr_t)seg->start && end <= (uintptr_t)seg->end) {
      static_text_start = start;
      static_text_end = end;
      static_text_page_start = (uintptr_t)seg->start;
      return;
    }
  }
}

#ifndef DURANTE_TEST_COUNT_LOCATIONS
static bool static_text_site(app_pc pc) {
  uintptr_t addr = (uintptr_t)pc;
  return addr >= static_text_start && addr < static_text_end &&
         !__atomic_load_n(&static_text_revoked, __ATOMIC_ACQUIRE);
}
#endif

static bool overlaps_static_text(uintptr_t addr, size_t size) {
  return size && addr < static_text_end &&
         (addr >= static_text_page_start || size > static_text_page_start - addr);
}

/* Live mode already intercepts every syscall. Revoke before any attempted
 * replacement, including failed attempts: addresses can subsequently name
 * another mapping. The kernel rounds mapping changes to page boundaries. */
static bool changes_static_text(void *ctx, int number) {
  switch (number) {
    case SYS_mmap:
      if (!(dr_syscall_get_param(ctx, 3) & MAP_FIXED))
        return false;
      break;
    case SYS_mremap:
      if ((dr_syscall_get_param(ctx, 3) & MREMAP_FIXED) &&
          overlaps_static_text(dr_syscall_get_param(ctx, 4), dr_syscall_get_param(ctx, 2)))
        return true;
      break;
    case SYS_shmat:
      return (dr_syscall_get_param(ctx, 2) & SHM_REMAP) != 0;
    case SYS_munmap:
    case SYS_mprotect:
    case SYS_pkey_mprotect:
    case SYS_remap_file_pages:
      break;
    default:
      return false;
  }
  return overlaps_static_text(dr_syscall_get_param(ctx, 0), dr_syscall_get_param(ctx, 1));
}

static bool cache_probe_enabled(void) {
#ifdef DURANTE_L1D_PROBE
  return probe_l1d;
#else
  return false;
#endif
}

/* The live boundary routine saves only the general registers and the flags
 * around its callback, so everything that callback can execute is compiled
 * without vector or x87 instructions. */
#define SCALAR __attribute__((target("general-regs-only")))

SCALAR static inline void invalidate_live_work(void) {
  if (live_work)
    __atomic_store_n(&live_work->invalid, 1, __ATOMIC_RELEASE);
}

SCALAR static inline void counter_error(bool *flag) {
  *flag = true;
  invalidate_live_work();
}

static void fail(const char *m) {
  invalidate_live_work();
  dr_fprintf(STDERR, "durante: %s\n", m);
  dr_abort();
}

static void open_live_work(const char *path) {
  if (path[0] != '/')
    fail("live work path must be absolute");
  /* Use openat: the runtime redirects libc open() for writable files. */
  int fd = openat(AT_FDCWD, path, O_RDWR | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
  struct stat st;
  if (fd < 0 || fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) ||
      st.st_nlink != 1 || st.st_size != (off_t)sizeof(*live_work))
    fail("invalid live work file");
  live_dev = st.st_dev;
  live_ino = st.st_ino;
  size_t size = sizeof(*live_work);
  void *mapping = dr_map_file(fd, &size, 0, NULL, DR_MEMPROT_READ | DR_MEMPROT_WRITE, 0);
  close(fd);
  if (!mapping || size < sizeof(*live_work))
    fail("cannot map live work file");
  live_work = mapping;
}

/* Use process-shared atomics rather than inherited process totals. Only the
 * thread owning a TLS baseline adds a delta. There is no snapshot merging at
 * fork/exec and a failed exec can publish the same baseline again for free. */
SCALAR static void add_live_delta(uint64_t *counter, uint64_t delta, uint64_t overflow_bit) {
  if (!delta)
    return;
  uint64_t old = __atomic_load_n(counter, __ATOMIC_RELAXED);
  for (;;) {
    bool overflow = delta > UINT64_MAX - old;
    uint64_t next = overflow ? UINT64_MAX : old + delta;
    if (__atomic_compare_exchange_n(counter, &old, next, false,
                                    __ATOMIC_RELEASE, __ATOMIC_RELAXED)) {
      if (overflow)
        __atomic_fetch_or(&live_work->overflow, overflow_bit, __ATOMIC_RELEASE);
      return;
    }
  }
}

enum { LIVE_WORK_BATCH = 4096 };

/* A flat live entry reads the countdown's sign from its top byte, which must
 * be zero for every non-negative value. A capped countdown only adds a
 * callback, which recomputes it. */
#define LIVE_ROOM_MAX ((INT64_C(1) << 56) - 1)
#define TLS_ROOM_MAX ((INT64_C(1) << 24) - 1)

#define ENTRY_ROOM_CHARGED INT64_MIN

/* In tls_live only, the low 32 bits count down and the high 32 hold a
 * checkpoint. An entry subtracts at most INT32_MAX from a value of at
 * least -1. A negative result fits and takes the callback immediately. */
SCALAR static inline uint64_t *raw_write_slot(thread_data_t *d) {
  return (uint64_t *)(d->raw_tls_base + raw_tls_offset) + RAW_TLS_WRITE;
}

SCALAR static inline int64_t live_room(thread_data_t *d) {
  return tls_live ? (int32_t)*raw_write_slot(d) : d->live_room;
}

SCALAR static inline void store_live_room(thread_data_t *d, int64_t room) {
  if (tls_live) {
    uint64_t *slot = raw_write_slot(d);
    *slot = (*slot & (UINT64_MAX << 32)) | (uint32_t)room;
  } else {
    d->live_room = room;
  }
}

/* Add what flat live entries have charged since the count was last settled.
 * The thread_state() accessor and direct boundary callbacks settle before
 * accounting. Outside these callbacks set_fast_until() also settles before
 * replacing the room, so an inline charge can never be overwritten. */
SCALAR static void settle_live_count(thread_data_t *d) {
  if (tls_live && !d->raw_tls_base)
    return; /* Not yet attached to this thread's segment: nothing was charged. */
  int64_t room = live_room(d);
  if (room == d->room_settled)
    return;
  uint64_t charged = (uint64_t)d->room_settled - (uint64_t)room;
  bool rose = room > d->room_settled; /* Entries only count down. */
  d->room_settled = room;
  if (rose || charged > UINT64_MAX - d->instructions) {
    /* Sticky invalidity, as for a callback charge that would wrap. */
    d->counter_overflows = 1;
    invalidate_live_work();
    if (rose)
      return;
  }
  d->instructions += charged;
}

/* Called only after accounting for all earlier inline entries. */
SCALAR static void set_settled_deadline(thread_data_t *d, uint64_t until) {
  d->fast_until = until;
  int64_t limit = tls_live ? TLS_ROOM_MAX : LIVE_ROOM_MAX;
  int64_t room;
  if (until <= d->instructions)
    room = -1;
  else
    room = until - d->instructions - 1 > (uint64_t)limit
               ? limit
               : (int64_t)(until - d->instructions - 1);
  d->room_settled = room;
  if (!tls_live || d->raw_tls_base)
    store_live_room(d, room);
}

SCALAR static void set_fast_until(thread_data_t *d, uint64_t until) {
  settle_live_count(d);
  set_settled_deadline(d, until);
}

/* A thread's state with its live count settled. */
static thread_data_t *thread_state(void *ctx) {
  thread_data_t *d = drmgr_get_tls_field(ctx, tls_index);
  if (d)
    settle_live_count(d);
  return d;
}

/* Signals and CMPS/SCAS entries do not make a thread's counts unusable: the
 * terminal record accepts both and carries the same counts. The budget unit has
 * no CMPS/SCAS bytes, so such an entry charges its one instruction here too. */
SCALAR static bool invalid_thread_work(const thread_data_t *d) {
  return d->rep_error || d->replay_error || d->cpuid_error || d->counter_overflows;
}

SCALAR static void publish_settled_work(thread_data_t *d, bool flush) {
  if (invalid_thread_work(d) || d->instructions < d->published_instructions ||
      d->rep_movs_bytes < d->published_movs || d->rep_stos_bytes < d->published_stos) {
    invalidate_live_work();
    return;
  }
  if (d->restart_pc) {
    if (flush)
      invalidate_live_work();
    return;
  }
  uint64_t instructions = d->instructions - d->published_instructions;
  uint64_t movs = d->rep_movs_bytes - d->published_movs;
  uint64_t stos = d->rep_stos_bytes - d->published_stos;
  /* Omit the current BB's speculative entry charge. Prior BBs have passed
   * the runtime's replay correction boundary. Flush small deltas at each
   * application syscall, including those that may block or replace the image. */
  if (!flush && (instructions | movs | stos) < LIVE_WORK_BATCH)
    return;
  add_live_delta(&live_work->instructions, instructions, 1);
  add_live_delta(&live_work->movs, movs, 2);
  add_live_delta(&live_work->stos, stos, 4);
  d->published_instructions = d->instructions;
  d->published_movs = d->rep_movs_bytes;
  d->published_stos = d->rep_stos_bytes;
}

SCALAR static void publish_live_work(thread_data_t *d, bool flush) {
  settle_live_count(d);
  publish_settled_work(d, flush);
}

/* Flat inline blocks cannot run a callback at entry. Reconstruct what
 * charge_block() would have decided for those entries from two counter values:
 * no entry since the retry leaves the instruction count at restart_base, and
 * exactly one entry leaves entry_base at restart_base (every block charges at
 * least one instruction). Call before reading restart state. A non-REP retry
 * needs no first-block check for its counts: its unexecuted suffix was already
 * returned and the resumed block charges itself. */
SCALAR static void settle_restart(thread_data_t *d) {
  if (!flat_inline || !d->restart_pc || d->instructions == d->restart_base)
    return;
  bool one_entry = d->entry_base == d->restart_base;
  if (d->restart_rep && one_entry) {
    d->restart_entered = true;
    return;
  }
  /* A REP restart must observe its REP in the first resumed block. */
  if (d->restart_rep)
    counter_error(&d->replay_error);
  d->restart_pc = NULL;
}

/* Settle the last flat charge before aggregation or replay. Later block
 * entries latch earlier wraps before overwriting entry_base. */
static void check_flat_counter(thread_data_t *d) {
  if (flat_inline && (d->instructions < d->entry_base ||
                      (latency_bound_enabled && d->latency_bound_x16 < d->latency_entry_base))) {
    d->counter_overflows = 1;
    invalidate_live_work();
  }
}

/* Caller holds state_lock, except before application execution/fork resume. */
static void write_event(int fd, size_t *bytes, uint64_t *sequence,
                        process_id_t process, const char *image,
                        const char *kind, const char *fields) {
  char buffer[3072];
  if (++*sequence > MAX_EVENTS)
    fail("record count exceeded");
  int length = dr_snprintf(
      buffer, sizeof(buffer),
      "{\"schema\":1,\"client_version\":1,\"authority\":\"diagnostic_only\","
      "\"metric\":\"bb_entry_app_instructions\",\"pid\":%d,\"segment\":\"%s\","
      "\"seq\":%llu,\"event\":\"%s\"%s}\n",
      (int)process, image, (unsigned long long)*sequence, kind, fields);
  if (length <= 0 || (size_t)length >= sizeof(buffer) ||
      *bytes + (size_t)length > MAX_STREAM_BYTES)
    fail("record size exceeded");
  ssize_t n;
  do {
    n = dr_write_file(fd, buffer, (size_t)length);
  } while (n < 0 && errno == EINTR);
  if (n != length)
    fail("incomplete lifecycle write");
  *bytes += (size_t)length;
}
static void event(const char *kind, const char *fields) {
  write_event(report_file, &file_bytes, &event_sequence, owner_pid, segment,
              kind, fields);
}
static int open_pid_file(process_id_t process, size_t *bytes) {
  int dir = open(outdir, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
  if (dir < 0)
    fail("cannot open report directory without symlinks");
  char name[64];
  dr_snprintf(name, sizeof(name), "process-%d.jsonl", (int)process);
  int fd = openat(
      dir, name,
      O_WRONLY | O_CREAT | O_EXCL | O_APPEND | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK,
      0600);
  if (fd < 0 && errno == EEXIST)
    /* Validate the opened inode, but do not block before reaching fstat when a
     * target replaces its earlier image's stream pathname with a FIFO. */
    fd = openat(dir, name,
                O_WRONLY | O_APPEND | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK);
  close(dir);
  struct stat st;
  if (fd < 0 || fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) ||
      st.st_nlink != 1 || st.st_uid != geteuid() || st.st_size < 0 ||
      st.st_size >= MAX_STREAM_BYTES)
    fail("unsafe or oversized report stream");
  /* Open the already validated inode through a kernel-owned fd alias, so
   * DynamoRIO reserves/protects the stream from application close/close_range.
   * Keep the no-follow/openat checks above: dr_open_file by pathname alone would
   * permit the application to redirect this write through a symlink. */
  char alias[64];
  dr_snprintf(alias, sizeof(alias), "/proc/self/fd/%d", fd);
  file_t protected_fd = dr_open_file(alias, DR_FILE_WRITE_APPEND);
  struct stat protected_st;
  if (protected_fd == INVALID_FILE || fstat(protected_fd, &protected_st) != 0 ||
      protected_st.st_dev != st.st_dev || protected_st.st_ino != st.st_ino)
    fail("cannot protect lifecycle stream");
  close(fd);
  *bytes = (size_t)st.st_size;
  return protected_fd;
}
static void child_event(thread_data_t *d, const char *kind,
                        const char *fields) {
  if (d->child_file < 0)
    d->child_file = open_pid_file(d->child_pid, &d->child_bytes);
  write_event(d->child_file, &d->child_bytes, &d->child_sequence, d->child_pid,
              d->child_segment, kind, fields);
}
static void route_event(thread_data_t *d, const char *kind,
                        const char *fields) {
  if (d && d->child_pid)
    child_event(d, kind, fields);
  else
    event(kind, fields);
}
static void start_record(thread_data_t *d, const char *origin,
                         process_id_t parent, const char *parent_segment) {
  char fields[512];
  const char *policy = deny_avx && deny_simd ? "avx,simd" : deny_avx ? "avx" : "simd";
  char policy_fields[96] = "";
  if (deny_avx || deny_simd)
    dr_snprintf(policy_fields, sizeof(policy_fields),
                ",\"cpu_policy_version\":1,\"cpu_policy\":\"%s\"", policy);
  char latency_fields[40] = "";
  if (latency_bound_enabled)
    dr_snprintf(latency_fields, sizeof(latency_fields), ",\"latency_bound_version\":%d",
                DURANTE_LATENCY_BOUND_VERSION);
  char cpuid_fields[96] = "";
  if (durante_cpuid_active != DURANTE_CPUID_NONE)
    dr_snprintf(cpuid_fields, sizeof(cpuid_fields),
                ",\"cpuid_profile_version\":%d,\"cpuid_profile\":\"%s\"",
                DURANTE_CPUID_PROFILE_VERSION,
                durante_cpuid_profile_name(durante_cpuid_active));
  dr_snprintf(fields, sizeof(fields),
              ",\"origin\":\"%s\",\"parent_pid\":%d,"
              "\"parent_segment\":\"%s\",\"rep_bytes_enabled\":%s,"
              "\"rep_breakdown_version\":1,\"sdk_"
              "version\":\"11.3.0\"%s%s%s%s%s%s%s",
              origin, (int)parent, parent_segment,
              rep_bytes_enabled ? "true" : "false", policy_fields, cpuid_fields,
              latency_fields, memory_operand_bytes_enabled ? ",\"memory_operand_bytes_version\":1" : "",
              protect_meter ? ",\"meter_protection_version\":1" : "",
              tls_live ? ",\"locality_version\":1,\"activity_version\":2" : "",
              tls_live && rep_bytes_enabled ? ",\"rep_locality_version\":1" : "");
  route_event(d, "start", fields);
}
static void open_stream(const char *origin, process_id_t parent,
                        const char *parent_segment) {
  report_file = open_pid_file(owner_pid, &file_bytes);
  dr_snprintf(segment, sizeof(segment), "%d-%llu", (int)owner_pid,
              (unsigned long long)dr_get_microseconds());
  start_record(NULL, origin, parent, parent_segment);
}

/* Settle on the thread, before either an exec checkpoint or final
 * aggregation. Both pressure counters already pay for some of the
 * sweep. Only record an uncovered remainder, never subtract work
 * reported by an earlier, unsuccessful exec. */
static void settle_sweep(activity_state_t *s) {
  uint64_t floor = s->sweep_floor_x4;
  if (floor <= s->sum.load_delay_x4)
    return;
  /* Give an interval with an observed address one page of coverage,
   * and an insertion or write eviction one more. These costs overlap
   * the sweep. At most two credits per regular sample. The targets
   * are at least 3,584 instructions apart. */
  uint64_t pages = s->sum.addresses + s->sum.regions + s->sum.write_evictions;
  uint64_t paid = 16 * pages + s->sum.pressure_x128 / 32;
  if (floor > paid && floor - paid > s->sum.load_delay_x4)
    s->sum.load_delay_x4 = floor - paid;
}

static bool add_thread(thread_data_t *d) {
  if (d) {
    settle_restart(d);
    check_flat_counter(d);
    if (tls_live)
      settle_sweep(&d->activity);
  }
  if (!d || d->rep_error || d->replay_error || d->cpuid_error || d->restart_pc ||
      d->counter_overflows || d->latency_error ||
      UINT64_MAX - total_instructions < d->instructions ||
      UINT64_MAX - total_latency_bound_x16 < d->latency_bound_x16 ||
      UINT64_MAX - total_memory_operand_bytes < d->memory_operand_bytes ||
      UINT64_MAX - total_signals < d->signals ||
      UINT64_MAX - total_rep_bytes < d->rep_bytes ||
      UINT64_MAX - total_rep_entries < d->rep_entries ||
      UINT64_MAX - total_rep_movs_bytes < d->rep_movs_bytes ||
      UINT64_MAX - total_rep_stos_bytes < d->rep_stos_bytes ||
      UINT64_MAX - total_rep_movs_entries < d->rep_movs_entries ||
      UINT64_MAX - total_rep_stos_entries < d->rep_stos_entries ||
      UINT64_MAX - total_unsupported_rep_entries < d->unsupported_rep_entries ||
      (tls_live && d->activity.sum.bounded_hops > d->locality.counts.serial_far) ||
      (tls_live && !add_activity(&total_activity, &d->activity.sum)) ||
      (tls_live && !add_locality(&total_locality, &d->locality.counts)))
    return false;
  total_instructions += d->instructions;
  total_latency_bound_x16 += d->latency_bound_x16;
  total_memory_operand_bytes += d->memory_operand_bytes;
  total_signals += d->signals;
  total_rep_bytes += d->rep_bytes;
  total_rep_entries += d->rep_entries;
  total_rep_movs_bytes += d->rep_movs_bytes;
  total_rep_stos_bytes += d->rep_stos_bytes;
  total_rep_movs_entries += d->rep_movs_entries;
  total_rep_stos_entries += d->rep_stos_entries;
  total_unsupported_rep_entries += d->unsupported_rep_entries;
  return true;
}

static void snapshot_event(const char *kind, void *ctx, bool is_exec) {
  thread_data_t *d = ctx ? thread_state(ctx) : NULL;
  if (d) {
    settle_restart(d);
    check_flat_counter(d);
    if (tls_live)
      settle_sweep(&d->activity);
  }
  bool child = d && d->child_pid;
  activity_counts_t sum = child ? (activity_counts_t){0} : total_activity;
  locality_counts_t locality = child ? (locality_counts_t){0} : total_locality;
  uint64_t instructions = child ? 0 : total_instructions,
           latency = child ? 0 : total_latency_bound_x16,
           operand_bytes = child ? 0 : total_memory_operand_bytes,
           signals = child ? 0 : total_signals,
           bytes = child ? 0 : total_rep_bytes,
           entries = child ? 0 : total_rep_entries,
           movs_bytes = child ? 0 : total_rep_movs_bytes,
           stos_bytes = child ? 0 : total_rep_stos_bytes,
           movs_entries = child ? 0 : total_rep_movs_entries,
           stos_entries = child ? 0 : total_rep_stos_entries,
           unsupported = child ? 0 : total_unsupported_rep_entries;
  uint64_t started = child ? 1 : threads_started,
           ended = child ? 0 : threads_ended;
  bool error = child ? false : accounting_error;
  error = error || __atomic_load_n(&replay_without_tls, __ATOMIC_RELAXED);
  if (is_exec || child) {
    error = error || !d || d->rep_error || d->replay_error || d->cpuid_error ||
            d->restart_pc || d->counter_overflows || d->latency_error ||
            started != ended + 1;
    if (d) {
      if (UINT64_MAX - instructions < d->instructions ||
          UINT64_MAX - latency < d->latency_bound_x16 ||
          UINT64_MAX - operand_bytes < d->memory_operand_bytes ||
          UINT64_MAX - signals < d->signals ||
          UINT64_MAX - bytes < d->rep_bytes ||
          UINT64_MAX - entries < d->rep_entries ||
          UINT64_MAX - movs_bytes < d->rep_movs_bytes ||
          UINT64_MAX - stos_bytes < d->rep_stos_bytes ||
          UINT64_MAX - movs_entries < d->rep_movs_entries ||
          UINT64_MAX - stos_entries < d->rep_stos_entries ||
          UINT64_MAX - unsupported < d->unsupported_rep_entries ||
          (tls_live && d->activity.sum.bounded_hops > d->locality.counts.serial_far) ||
          (tls_live && !add_activity(&sum, &d->activity.sum)) ||
          (tls_live && !add_locality(&locality, &d->locality.counts)))
        error = true;
      else {
        instructions += d->instructions;
        latency += d->latency_bound_x16;
        operand_bytes += d->memory_operand_bytes;
        signals += d->signals;
        bytes += d->rep_bytes;
        entries += d->rep_entries;
        movs_bytes += d->rep_movs_bytes;
        stos_bytes += d->rep_stos_bytes;
        movs_entries += d->rep_movs_entries;
        stos_entries += d->rep_stos_entries;
        unsupported += d->unsupported_rep_entries;
      }
    }
    ++ended;
  }
  /* An interrupted block may have charged operands after the last instruction
   * that actually ran. Only the runtime's authenticated replay has a precise suffix. */
  if (memory_operand_bytes_enabled && signals)
    error = true;
  bool complete = started > 0 && started == ended;
  bool exit_seen = child ? d->child_exit_seen : app_exit_seen;
  int exit_code = child ? d->child_exit_code : app_exit_code;
  bool valid = !error && complete && instructions > 0 && (is_exec || exit_seen);
  char fields[2048];
  dr_snprintf(
      fields, sizeof(fields),
      ",\"instructions\":%llu,\"rep_bytes\":%llu,"
      "\"rep_entries\":%llu,\"rep_movs_bytes\":%llu,\"rep_stos_bytes\":%llu,"
      "\"rep_movs_entries\":%llu,\"rep_stos_entries\":%llu,"
      "\"unsupported_rep_entries\":%llu,\"signals_"
      "observed\":%llu,"
      "\"threads_started\":%llu,\"threads_finished\":%llu,\"threads_complete\":"
      "%s,"
      "\"accounting_error\":%s,\"app_exit_seen\":%s,\"app_exit_code\":%d,"
      "\"valid\":%s,\"quality\":\"%s\"",
      (unsigned long long)instructions, (unsigned long long)bytes,
      (unsigned long long)entries, (unsigned long long)movs_bytes,
      (unsigned long long)stos_bytes, (unsigned long long)movs_entries,
      (unsigned long long)stos_entries, (unsigned long long)unsupported,
      (unsigned long long)signals, (unsigned long long)started,
      (unsigned long long)ended, complete ? "true" : "false",
      error ? "true" : "false", exit_seen ? "true" : "false", exit_code,
      valid ? "true" : "false", signals ? "signals_observed" : "uninterrupted");
  if (latency_bound_enabled) {
    size_t used = strlen(fields);
    dr_snprintf(fields + used, sizeof(fields) - used, ",\"latency_bound_x16\":%llu",
                (unsigned long long)latency);
  }
  if (memory_operand_bytes_enabled) {
    size_t used = strlen(fields);
    dr_snprintf(fields + used, sizeof(fields) - used, ",\"memory_operand_bytes\":%llu",
                (unsigned long long)operand_bytes);
  }
  if (tls_live) {
    size_t used = strlen(fields);
    dr_snprintf(fields + used, sizeof(fields) - used,
                ",\"locality_serial_pairs\":%llu,\"locality_serial_far\":%llu,"
                "\"locality_parallel_pairs\":%llu,\"locality_parallel_far\":%llu",
                (unsigned long long)locality.serial_pairs, (unsigned long long)locality.serial_far,
                (unsigned long long)locality.parallel_pairs, (unsigned long long)locality.parallel_far);
    used = strlen(fields);
    int added = dr_snprintf(
        fields + used, sizeof(fields) - used,
        ",\"activity_blocks\":%llu,\"activity_branch_pairs\":%llu,\"activity_changes\":%llu,"
        "\"activity_periodic_changes\":%llu,\"activity_write_evictions\":%llu,"
        "\"activity_load_delay_x4\":%llu,\"activity_overlapped_divides\":%llu,"
        "\"activity_bounded_hops\":%llu,\"activity_divides\":%llu,"
        "\"activity_indirect\":%llu,\"activity_excess_x4\":%llu,"
        "\"activity_addresses\":%llu,\"activity_regions\":%llu,\"activity_pressure_x128\":%llu",
        (unsigned long long)sum.blocks, (unsigned long long)sum.branch_pairs,
        (unsigned long long)sum.changes, (unsigned long long)sum.periodic_changes,
        (unsigned long long)sum.write_evictions, (unsigned long long)sum.load_delay_x4,
        (unsigned long long)sum.overlapped_divides, (unsigned long long)sum.bounded_hops,
        (unsigned long long)sum.divides, (unsigned long long)sum.indirect,
        (unsigned long long)sum.excess_x4,
        (unsigned long long)sum.addresses, (unsigned long long)sum.regions,
        (unsigned long long)sum.pressure_x128);
    if (added <= 0 || (size_t)added >= sizeof(fields) - used)
      fail("activity record size exceeded");
    if (rep_bytes_enabled) {
      used += (size_t)added;
      added = dr_snprintf(
          fields + used, sizeof(fields) - used,
          ",\"rep_locality_movs_wide_bytes\":%llu,\"rep_locality_movs_stream_bytes\":%llu,"
          "\"rep_locality_stos_wide_bytes\":%llu,\"rep_locality_stos_stream_bytes\":%llu",
          (unsigned long long)sum.movs_wide_bytes, (unsigned long long)sum.movs_stream_bytes,
          (unsigned long long)sum.stos_wide_bytes, (unsigned long long)sum.stos_stream_bytes);
      if (added <= 0 || (size_t)added >= sizeof(fields) - used)
        fail("REP locality record size exceeded");
    }
  }
  route_event(d, kind, fields);
}

/* The ordinary callback and the optional fused probe record the same replay
 * checkpoint. Its integer-only target matches the fused callback. */
#ifdef DURANTE_L1D_PROBE
__attribute__((target("general-regs-only")))
#endif
static inline void record_write_checkpoint(thread_data_t *data, app_pc pc,
                                           app_pc next_pc, int suffix) {
  data->write_pc = pc;
  data->write_next_pc = next_pc;
  data->write_suffix = suffix > 0 ? (uint64_t)suffix : 0;
  data->write_rep = false;
  /* The write belongs to the block most recently charged in this thread. */
  data->write_block_instructions = data->block_instructions;
  data->write_block_bound_x16 = data->block_bound_x16;
}

#ifdef DURANTE_L1D_PROBE
#include "../experiments/l1d_probe/probe.h"
static bool probe_partial_block;
#endif

static void set_raw_accounting_state(thread_data_t *d) {
  if (raw_tls_enabled) {
    byte *base = dr_get_dr_segment_base(raw_tls_register);
    *(thread_data_t **)(base + raw_tls_offset + RAW_TLS_STATE * sizeof(void *)) = d;
    d->raw_tls_base = base;
    /* A forked child's segment still holds its parent's countdown. */
    if (tls_live)
      store_live_room(d, d->room_settled);
  }
}

/* Inline writes keep the checkpoint identity as one word in RAW_TLS_WRITE,
 * stored with one move of a sign-extended 32-bit immediate and no scratch
 * register: the low bits of the write's address, its length and its block
 * suffix. In tls_live these occupy the top half of the countdown slot.
 * Other flat entries sign-extend a nonnegative immediate. Operand-byte mode
 * first stores the write's suffix and operand widths in RAW_TLS_WRITE_BYTES.
 * A flat block entry stores zero; the entry callback of operand-byte mode
 * clears the word. Callbacks settle the word into the checkpoint fields before
 * they read or replace them, and leave WRITE_WORD_SETTLED while the fields are
 * current. A callback knows which write it expects (the REP instruction it
 * observes, or the write the runtime replays): settling takes the address from
 * it and keeps the checkpoint only if the low bits match. A packed word has a
 * nonzero length, so it equals neither marker.
 *
 * The low bits identify the write because the word and the expected write
 * belong to the block being executed. Every block entry clears the word,
 * inline or in the callback that charges it, and so do before_write(),
 * kernel transfers and fork. Each settling callback names a write of the
 * current block: observe_rep() runs at its own REP instruction (one that does
 * not write, such as REPE CMPS, finds the word of an earlier write of the
 * block, which it rejects as the full address did), a retry names
 * the write that faulted in it, and a completed write names the instruction
 * after a write that just ran in it. Traces are disabled, so a fragment is one
 * block entered at its top. For a client the runtime elides no direct jumps
 * or calls by default, so a block is contiguous code of about -max_bb_instrs
 * instructions; with -max_elide_jmp or -max_elide_call it can join distant
 * code. Inline code therefore stores packed words only in blocks whose
 * application code spans less than WRITE_WORD_PACKED_SPAN bytes
 * (packed_checkpoints_fit()). Two addresses of
 * such a block, or one of them and an expected address up to 15 bytes before
 * it, differ by less than 2^WRITE_WORD_PC_BITS, so equal low bits mean equal
 * addresses. Other blocks take the full checkpoint of before_write(). A test
 * build (DURANTE_TEST_CHECKPOINT_IDENTITY) also stores each write's full
 * address and checks every settled word against it. */
enum {
  WRITE_WORD_PC_BITS = 17,
  WRITE_WORD_LENGTH_BITS = 4,
  WRITE_WORD_SUFFIX_BITS = 10,
  WRITE_WORD_SETTLED = 1
};
_Static_assert(WRITE_WORD_PC_BITS + WRITE_WORD_LENGTH_BITS + WRITE_WORD_SUFFIX_BITS == 31,
               "a packed write word is a non-negative 32-bit immediate");
#define WRITE_WORD_MAX_SUFFIX ((UINT64_C(1) << WRITE_WORD_SUFFIX_BITS) - 1)
#define WRITE_WORD_PC_MASK ((UINT64_C(1) << WRITE_WORD_PC_BITS) - 1)
#define WRITE_WORD_PACKED_SPAN \
  ((UINT64_C(1) << WRITE_WORD_PC_BITS) - (UINT64_C(1) << WRITE_WORD_LENGTH_BITS))

SCALAR static inline uint64_t packed_checkpoint(const uint64_t *word) {
  return tls_live ? *word >> 32 : *word;
}

SCALAR static inline void mark_checkpoint_settled(uint64_t *word) {
  *word = tls_live ? ((uint64_t)WRITE_WORD_SETTLED << 32) | (uint32_t)*word : WRITE_WORD_SETTLED;
}

#ifdef DURANTE_TEST_CHECKPOINT_IDENTITY
static uint64_t identity_settled, identity_unnamed, identity_foreign, identity_packed_blocks,
    identity_unfit_blocks;
enum { IDENTITY_REP, IDENTITY_RETRY, IDENTITY_AFTER_WRITE, IDENTITY_OTHER, IDENTITY_KINDS };
static uint64_t identity_kind[IDENTITY_KINDS];

/* Count the packed words each kind of callback settles. */
static void note_checkpoint_identity(const uint64_t *word, int kind) {
  if (word && packed_checkpoint(word) >> WRITE_WORD_PC_BITS != 0)
    __atomic_fetch_add(&identity_kind[kind], 1, __ATOMIC_RELAXED);
}

/* The full checkpoint of the old layout would have kept this word exactly
 * when the write that stored it is the expected write. */
static void check_checkpoint_identity(const uint64_t *word, app_pc expected, bool kept) {
  app_pc stored = (app_pc)(ptr_uint_t)word[RAW_TLS_WRITE_PC - RAW_TLS_WRITE];
  __atomic_fetch_add(&identity_settled, 1, __ATOMIC_RELAXED);
  if (expected == NULL)
    __atomic_fetch_add(&identity_unnamed, 1, __ATOMIC_RELAXED);
  else if (stored != expected)
    __atomic_fetch_add(&identity_foreign, 1, __ATOMIC_RELAXED);
  if (kept != (expected != NULL && stored == expected)) {
    dr_fprintf(STDERR, "durante: packed checkpoint of %p settled as %p\n", stored, expected);
    dr_abort();
  }
}

static void report_checkpoint_identity(void) {
  dr_fprintf(STDERR,
             "durante-checkpoint-identity: pid=%d settled=%llu rep=%llu retry=%llu "
             "after_write=%llu other=%llu unnamed=%llu foreign=%llu packed_blocks=%llu "
             "unfit_blocks=%llu\n",
             (int)dr_get_process_id(),
             (unsigned long long)__atomic_load_n(&identity_settled, __ATOMIC_RELAXED),
             (unsigned long long)__atomic_load_n(&identity_kind[IDENTITY_REP], __ATOMIC_RELAXED),
             (unsigned long long)__atomic_load_n(&identity_kind[IDENTITY_RETRY], __ATOMIC_RELAXED),
             (unsigned long long)__atomic_load_n(&identity_kind[IDENTITY_AFTER_WRITE],
                                                 __ATOMIC_RELAXED),
             (unsigned long long)__atomic_load_n(&identity_kind[IDENTITY_OTHER], __ATOMIC_RELAXED),
             (unsigned long long)__atomic_load_n(&identity_unnamed, __ATOMIC_RELAXED),
             (unsigned long long)__atomic_load_n(&identity_foreign, __ATOMIC_RELAXED),
             (unsigned long long)__atomic_load_n(&identity_packed_blocks, __ATOMIC_RELAXED),
             (unsigned long long)__atomic_load_n(&identity_unfit_blocks, __ATOMIC_RELAXED));
}
#endif

static bool pack_write_checkpoint(app_pc pc, app_pc next_pc, int suffix, uint64_t *word) {
  uint64_t address = (uint64_t)(ptr_uint_t)pc, kept = suffix > 0 ? (uint64_t)suffix : 0;
  if (!pc || next_pc <= pc || next_pc - pc >= 1 << WRITE_WORD_LENGTH_BITS ||
      address >> 48 || kept > WRITE_WORD_MAX_SUFFIX)
    return false;
  *word = (address & WRITE_WORD_PC_MASK) | (uint64_t)(next_pc - pc) << WRITE_WORD_PC_BITS |
          kept << (WRITE_WORD_PC_BITS + WRITE_WORD_LENGTH_BITS);
  return true;
}

SCALAR static inline uint64_t *write_word(thread_data_t *d) {
  return (flat_inline || packed_memory_writes) && d->raw_tls_base ? raw_write_slot(d) : NULL;
}

/* Settle a packed word stored by the write at expect_pc, or by the write that
 * ends at expect_next when expect_pc is NULL. A word stored by any other write
 * leaves no checkpoint, as a block entry after it does. */
SCALAR static void settle_write_checkpoint(thread_data_t *d, app_pc expect_pc, app_pc expect_next) {
  uint64_t *word = write_word(d);
  if (!word || packed_checkpoint(word) == WRITE_WORD_SETTLED)
    return;
  uint64_t packed = packed_checkpoint(word);
  mark_checkpoint_settled(word);
  if (packed >> WRITE_WORD_PC_BITS == 0) {
    d->write_pc = NULL; /* A block was entered after the last checkpoint. */
    return;
  }
  uint length = (uint)(packed >> WRITE_WORD_PC_BITS & ((1 << WRITE_WORD_LENGTH_BITS) - 1));
  app_pc pc = expect_pc ? expect_pc : expect_next ? expect_next - length : NULL;
  bool kept = pc && ((ptr_uint_t)pc & WRITE_WORD_PC_MASK) == (packed & WRITE_WORD_PC_MASK);
#ifdef DURANTE_TEST_CHECKPOINT_IDENTITY
  check_checkpoint_identity(word, pc, kept);
#endif
  if (!kept) {
    d->write_pc = NULL;
    return;
  }
  d->write_pc = pc;
  d->write_next_pc = pc + length;
  d->write_suffix = packed >> (WRITE_WORD_PC_BITS + WRITE_WORD_LENGTH_BITS);
  d->write_rep = false;
  if (packed_memory_writes) {
    uint64_t widths = word[RAW_TLS_WRITE_BYTES - RAW_TLS_WRITE];
    d->write_suffix_bytes = (uint32_t)widths;
    d->write_operand_bytes = (uint32_t)(widths >> 32);
  }
  /* An entry discards the word before it replaces the block fields, so a packed
   * word belongs to the block they describe, as at before_write(). */
  d->write_block_instructions = d->block_instructions;
  d->write_block_bound_x16 = d->block_bound_x16;
}

/* Discard the checkpoint, including one inline code stored but no callback
 * has settled. */
SCALAR static void clear_write_checkpoint(thread_data_t *d) {
  uint64_t *word = write_word(d);
  if (word)
    mark_checkpoint_settled(word);
  d->write_pc = NULL;
}

enum { BOUNDARY_STACK_BYTES = 16 * 1024 };

/* Allocate the activity tables after the private stack. The callback
 * still owns all 16 KiB below its aligned top. Keeping the thread's
 * scratch state together avoids a second large runtime allocation. */
static size_t boundary_allocation_size(void) {
  return BOUNDARY_STACK_BYTES + (tls_live ? sizeof(activity_tables_t) : 0);
}
static void set_boundary_state(void *ctx, thread_data_t *d);
static void protect_check_thread(thread_data_t *d);
static void integrity_violation(void *ctx, const char *vector);

static void free_thread_state(void *ctx, thread_data_t *d) {
  /* The runtime must stop reading boundary_pc before it is freed. */
  dr_durante_set_return_tag(ctx, NULL);
  drmgr_set_tls_field(ctx, tls_index, NULL);
  if (d->boundary_stack)
    dr_thread_free(ctx, d->boundary_stack, boundary_allocation_size());
  dr_thread_free(ctx, d, sizeof(*d));
}

static void thread_init(void *ctx) {
  thread_data_t *d = dr_thread_alloc(ctx, sizeof(*d));
  if (!d)
    fail("thread allocation failed");
  memset(d, 0, sizeof(*d));
#ifdef DURANTE_L1D_PROBE
  if (probe_l1d)
    probe_thread_init(d);
#endif
  d->child_file = -1;
  if (!drmgr_set_tls_field(ctx, tls_index, d))
    fail("TLS init failed");
  d->protect_param = -1;
  set_raw_accounting_state(d);
  set_boundary_state(ctx, d);
  protect_check_thread(d);
  set_fast_until(d, 0);
  process_id_t process = dr_get_process_id();
  if (process != owner_pid) {
    /* DR models CLONE_VM/vfork before exec as a separate drcontext sharing the
     * parent's client globals. Keep its counters, stream and exit state in TLS.
     */
    d->child_pid = process;
    dr_snprintf(d->child_segment, sizeof(d->child_segment), "%d-%llu",
                (int)process, (unsigned long long)dr_get_microseconds());
    start_record(d, "fork", owner_pid, segment);
    return;
  }
  dr_mutex_lock(state_lock);
  ++threads_started;
  dr_mutex_unlock(state_lock);
}
static void protect_exit_robust_list(void *ctx, thread_data_t *d, bool terminate);
static void thread_exit(void *ctx) {
  thread_data_t *d = thread_state(ctx);
  /* In a forked child the runtime runs this event, before fork_init(), for
   * each parent thread that did not survive the fork, on a copy of its state.
   * Those counts belong to the parent thread, which still publishes and
   * aggregates them: publishing the copy would count its remainder twice, and
   * a replay it had pending would invalidate the page. fork_init() resets the
   * totals, so the copy is only freed. Only such a context belongs to another
   * process while owner_pid is not yet this one: a shared-VM child's own
   * context, or a child's state exiting in the parent, fails one condition. */
  if (d && dr_get_process_id() != owner_pid &&
      dr_get_process_id_from_drcontext(ctx) != dr_get_process_id()) {
    free_thread_state(ctx, d);
    return;
  }
  /* A thread that did not reach exit itself (another thread's exit_group)
   * dies here, as the kernel would mark its robust futexes. */
  if (protect_meter && d && d->protect_robust_head)
    protect_exit_robust_list(ctx, d, false);
  /* A thread stopped by another thread's exit_group can be anywhere in a
   * charged BB. Its terminal record counts that final prefix as it stands, so
   * publish the same remainder; the live total then matches the record. */
  if (live_work && d) {
    if (!d->child_pid)
      publish_live_work(d, true);
    else if (d->instructions != d->published_instructions ||
             d->rep_movs_bytes != d->published_movs || d->rep_stos_bytes != d->published_stos)
      invalidate_live_work();
  }
  if (memory_operand_bytes_enabled && d && !d->child_pid &&
      d->pending_syscall != SYS_exit && d->pending_syscall != SYS_exit_group)
    d->latency_error = true; /* Another thread may have stopped this one mid-block. */
  if (d && d->child_pid) {
    /* This callback can run in the parent after child exec. Its fd number
     * refers to the child's descriptor table, so NEVER close that number in the
     * parent. Exec/_exit checkpoints close it in child context before the
     * transition. */
    free_thread_state(ctx, d);
    return;
  }
  dr_mutex_lock(state_lock);
  if (!add_thread(d)) {
    invalidate_live_work();
    accounting_error = true;
  }
  ++threads_ended;
  dr_mutex_unlock(state_lock);
  if (d) {
    free_thread_state(ctx, d);
  }
}

/* An emulation start label represents one logical instruction; its physical
 * application instructions must not be counted a second time. */
static bool consume_logical_instruction(instr_t *ins, bool *in_emulation) {
  if (instr_is_label(ins)) {
    if (drmgr_is_emulation_start(ins)) {
      *in_emulation = true;
      return true;
    }
    if (drmgr_is_emulation_end(ins)) {
      *in_emulation = false;
      return false;
    }
  }
  return !*in_emulation && instr_is_app(ins);
}

static dr_emit_flags_t analyze_block(void *drcontext, void *tag,
                                     instrlist_t *bb, bool for_trace,
                                     bool translating, void **user_data) {
  (void)for_trace;
  (void)translating;
  uint count = 0;
  bool in_emulation = false;
  for (instr_t *ins = instrlist_first(bb); ins != NULL;
       ins = instr_get_next(ins)) {
    if (consume_logical_instruction(ins, &in_emulation))
      ++count;
  }
  /* The low half carries the instruction count, the high half the optional
   * latency bound (UINT32_MAX when the block cannot be analyzed). */
  uint64_t bound = 0;
  if (latency_bound_enabled && count > 0)
    bound = durante_block_latency_bound(drcontext, tag, bb, count);
  *user_data = (void *)(ptr_uint_t)((uint64_t)count | bound << 32);
  return DR_EMIT_DEFAULT;
}

/* Version 1 sums fixed-size data operands from the decoded logical application
 * stream. Read-modify-write has both a source and destination; REP, predicated
 * and masked operations contribute nominal decoded widths once at block entry.
 * XSAVE's runtime-selected area has no fixed width. FXSAVE's 512 bytes do.
 * An address operand (LEA, NOP, prefetch, cache-line controls) carries no data. */
static uint32_t fixed_memory_bytes(opnd_t operand) {
  if (!opnd_is_memory_reference(operand))
    return 0;
  opnd_size_t size = opnd_get_size(operand);
  if (size == OPSZ_0 || size == OPSZ_NA || size == OPSZ_xsave)
    return 0;
  uint width = opnd_size_in_bytes(size);
  return width && opnd_size_from_bytes(width) == size ? width : 0;
}

static uint32_t instruction_memory_bytes(instr_t *ins) {
  int op = instr_get_opcode(ins);
  if (op == OP_lea || op == OP_nop_modrm || instr_is_prefetch(ins) ||
      op == OP_clflush || op == OP_clflushopt || op == OP_clwb ||
      op == OP_cldemote || op == OP_invlpg || op == OP_bndmk ||
      op == OP_bndcl || op == OP_bndcu || op == OP_bndcn)
    return 0;
  uint32_t bytes = 0;
  for (int i = 0; i < instr_num_srcs(ins); ++i)
    bytes += fixed_memory_bytes(instr_get_src(ins, i));
  for (int i = 0; i < instr_num_dsts(ins); ++i)
    bytes += fixed_memory_bytes(instr_get_dst(ins, i));
  return bytes;
}

static uint32_t suffix_memory_bytes(instr_t *start) {
  uint64_t bytes = 0;
  bool in_emulation = false;
  for (instr_t *ins = start; ins; ins = instr_get_next(ins)) {
    if (drmgr_is_emulation_start(ins)) {
      emulated_instr_t logical = {.size = sizeof(logical)};
      if (!drmgr_get_emulated_instr_data(ins, &logical) || !logical.instr)
        return UINT32_MAX;
      bytes += instruction_memory_bytes(logical.instr);
      in_emulation = true;
    } else if (drmgr_is_emulation_end(ins))
      in_emulation = false;
    else if (!in_emulation && instr_is_app(ins))
      bytes += instruction_memory_bytes(ins);
  }
  return bytes < UINT32_MAX ? (uint32_t)bytes : UINT32_MAX;
}

/* A single long REP and many short REPs can move the same data. Compare
 * the spread of start addresses plus the current request with a byte
 * limit. Crossing it starts a new span and marks up to one span of work,
 * including this operation. A larger request qualifies in full. This is
 * an O(1) motion proxy, independent of direction and instruction width. */
SCALAR static inline uint64_t rep_span_bytes(rep_span_t *s, uint64_t limit, uint64_t from,
                                      uint64_t to, uint64_t bytes) {
  if (!s->initialized) {
    s->from_min = s->from_max = from;
    s->to_min = s->to_max = to;
    s->initialized = true;
  } else {
    if (from < s->from_min)
      s->from_min = from;
    if (from > s->from_max)
      s->from_max = from;
    if (to < s->to_min)
      s->to_min = to;
    if (to > s->to_max)
      s->to_max = to;
  }
  if (bytes > limit || s->from_max - s->from_min > limit - bytes ||
      s->to_max - s->to_min > limit - bytes) {
    s->from_min = s->from_max = from;
    s->to_min = s->to_max = to;
    s->remaining = bytes > limit ? bytes : limit;
  }
  uint64_t counted = bytes < s->remaining ? bytes : s->remaining;
  s->remaining -= counted;
  return counted;
}

SCALAR static inline void observe_rep_span(activity_state_t *a, bool copy, uint64_t from, uint64_t to,
                                    uint64_t bytes) {
  if (!bytes)
    return;
  rep_history_t *h = copy ? &a->movs : &a->stos;
  if (!copy)
    from = 0;
  /* Both ranges already include these starts. A no-larger request
   * still fits them and cannot consume any outstanding span credit.
   * A request larger than the smaller span must always be processed. */
  if (bytes <= h->reusable_bytes && from == h->last_from && to == h->last_to)
    return;
  uint64_t wide = rep_span_bytes(&h->wide, 1u << 20, from, to, bytes);
  uint64_t stream = rep_span_bytes(&h->stream, 16u << 20, from, to, bytes);
  h->last_from = from;
  h->last_to = to;
  h->reusable_bytes =
      bytes <= (1u << 20) && !h->wide.remaining && !h->stream.remaining ? bytes : 0;
  /* The two spans can restart on different operations. Every byte in
   * the larger class must also be in the smaller class. The enclosing
   * operation counter was checked for overflow before this call. */
  if (wide < stream)
    wide = stream;
  if (copy) {
    a->sum.movs_wide_bytes += wide;
    a->sum.movs_stream_bytes += stream;
  } else {
    a->sum.stos_wide_bytes += wide;
    a->sum.stos_stream_bytes += stream;
  }
}

/* Read REP MOVS/STOS operands at that instruction, after any earlier
 * application instructions in the block. The first, second and fourth
 * arguments already occupy RDI, RSI and RCX on Linux x86-64. Passing
 * them directly avoids fetching a full machine context per entry.
 * Address-size override truncates all three, regardless of element width.
 * Requested bytes can exceed the actual transfer. CMPS/SCAS can stop
 * early, so they contribute only to the unsupported count. */
SCALAR static void observe_rep_state(thread_data_t *data, reg_t to, reg_t from, app_pc pc,
                                     reg_t repeats, int opcode, int bytes, int count_reg) {
  if (data == NULL)
    fail("REP observation without thread state");
  settle_restart(data);
#ifdef DURANTE_TEST_CHECKPOINT_IDENTITY
  note_checkpoint_identity(write_word(data), IDENTITY_REP);
#endif
  settle_write_checkpoint(data, pc, NULL);
  /* The caller settled this block. Keep its instruction deadline for
   * ordinary transfers. A pending sample or another operation may already
   * have disarmed it, in which case we must not re-arm it. */
  if (!bytes || data->restart_pc)
    set_settled_deadline(data, 0);
  if (bytes != 0) {
    if (count_reg == DR_REG_ECX) {
      repeats = (uint32_t)repeats;
      from = (uint32_t)from;
      to = (uint32_t)to;
    } else if (count_reg != DR_REG_RCX) {
      goto invalid;
    }
  }
  bool resumed = data->restart_pc != NULL;
  uint64_t request = repeats;
  if (resumed) {
    if (!data->restart_entered || !data->restart_rep ||
        data->restart_pc != pc || data->restart_rep_opcode != opcode ||
        data->restart_rep_bytes != bytes ||
        data->restart_rep_count_reg != count_reg ||
        repeats > data->restart_rep_request) {
      counter_error(&data->replay_error);
      data->restart_pc = NULL;
      return;
    }
    /* A protected later page can fault after earlier REP iterations complete.
     * Keep the original requested work, not the reduced architectural RCX. */
    request = data->restart_rep_request;
    data->restart_pc = NULL;
  }
  if (data->write_pc == pc) {
    data->write_rep = true;
    data->write_rep_opcode = opcode;
    data->write_rep_bytes = bytes;
    data->write_rep_count_reg = count_reg;
    data->write_rep_request = request;
  }
  if (resumed)
    return;
  if (bytes == 0) {
    if (live_work_require_eligible)
      invalidate_live_work();
    if (data->unsupported_rep_entries == UINT64_MAX)
      counter_error(&data->rep_error);
    else
      ++data->unsupported_rep_entries;
    return;
  }
  if ((opcode != OP_rep_movs && opcode != OP_rep_stos) ||
      (bytes != 1 && bytes != 2 && bytes != 4 && bytes != 8) ||
      repeats > UINT64_MAX / (unsigned)bytes) {
    goto invalid;
  }
  uint64_t requested_bytes = repeats * (unsigned)bytes;
  uint64_t *kind_bytes =
      opcode == OP_rep_movs ? &data->rep_movs_bytes : &data->rep_stos_bytes;
  uint64_t *kind_entries =
      opcode == OP_rep_movs ? &data->rep_movs_entries : &data->rep_stos_entries;
  /* Commit the aggregate and operation-specific counters together. Even a
   * zero-repeat observation contributes one entry to its original opcode. */
  if (UINT64_MAX - data->rep_bytes < requested_bytes ||
      data->rep_entries == UINT64_MAX ||
      UINT64_MAX - *kind_bytes < requested_bytes ||
      *kind_entries == UINT64_MAX) {
    goto invalid;
  }
  data->rep_bytes += requested_bytes;
  ++data->rep_entries;
  *kind_bytes += requested_bytes;
  ++*kind_entries;
  /* Only the changed byte total can newly require publication. As for
   * instruction batches, publish the completed block at the next entry. */
  if (live_work) {
    uint64_t last = opcode == OP_rep_movs ? data->published_movs : data->published_stos;
    if (*kind_bytes - last >= LIVE_WORK_BATCH)
      set_settled_deadline(data, 0);
  }
  if (tls_live)
    observe_rep_span(&data->activity, opcode == OP_rep_movs, from, to, requested_bytes);
  return;
invalid:
  counter_error(&data->rep_error);
  set_settled_deadline(data, 0);
}

static void observe_rep(reg_t to, reg_t from, app_pc pc, reg_t repeats, int opcode, int bytes,
                        int count_reg) {
  observe_rep_state(thread_state(dr_get_current_drcontext()), to, from, pc, repeats,
                    opcode, bytes, count_reg);
}

#ifndef DURANTE_TEST_CHECKPOINT_IDENTITY
/* The ordinary path gets the thread state directly from the raw TLS
 * slot. One immediate for the three static operands keeps all arguments
 * in registers. This callback and its callees must stay scalar. */
enum { REP_WIDTH = 15, REP_STORE = 16, REP_ADDR32 = 32 };
SCALAR static void observe_rep_tls(reg_t to, reg_t from, app_pc pc, reg_t repeats,
                                  thread_data_t *data, unsigned spec) {
  if (data)
    settle_live_count(data);
  observe_rep_state(data, to, from, pc, repeats, spec & REP_STORE ? OP_rep_stos : OP_rep_movs,
                    spec & REP_WIDTH, spec & REP_ADDR32 ? DR_REG_ECX : DR_REG_RCX);
}
#endif

/* A shared-VM child must take DR's ordinary syscall-exit path so its suspended
 * parent keeps the correct runtime state. Only our exit syscall may run after
 * this decision, never application handlers or the rejected instruction. */
static void cpu_policy_exit(void) {
  invalidate_live_work();
  void *ctx = dr_get_current_drcontext();
  thread_data_t *d = thread_state(ctx);
  if (!d)
    fail("CPU policy exit without valid thread state");
  if (d->child_pid) {
    dr_mcontext_t mc = {.size = sizeof(mc), .flags = DR_MC_ALL};
    d->child_policy_exit = true;
    if (!dr_get_mcontext(ctx, &mc))
      fail("cannot redirect CPU policy exit");
    mc.xax = SYS_exit_group;
    mc.xdi = 126;
    mc.pc = cpu_policy_exit_pc;
    dr_redirect_execution(&mc);
    fail("cannot execute CPU policy exit");
  }
  dr_abort_with_code(126);
}

/* The client implements the Linux x86-64 syscall ABI only. In particular an
 * int 0x80 fork can create a child without either the native spawn callback or
 * the child's client running. Measurement-only mode preserves the instruction
 * but invalidates the partial tree. CPU policy mode stops before execution. */
static void unsupported_syscall_abi(void) {
  if (protect_meter)
    integrity_violation(dr_get_current_drcontext(), "syscall_abi");
  __atomic_store_n(&static_text_revoked, true, __ATOMIC_RELEASE);
  invalidate_live_work();
  if (deny_avx || deny_simd) {
    dr_fprintf(STDERR, "durante: syscall ABI unsupported with CPU policy\n");
    cpu_policy_exit();
  }
  dr_mutex_lock(state_lock);
  accounting_error = true;
  dr_mutex_unlock(state_lock);
}

static bool x32_syscall(int number) {
  return number >= 0 && (((unsigned int)number & X32_SYSCALL_BIT) != 0);
}

static inline thread_data_t *accounting_thread_data(void) {
#ifdef DURANTE_L1D_PROBE
  if (probe_l1d)
    return probe_thread_data;
#endif
  return thread_state(dr_get_current_drcontext());
}

/* Callers pass settled state. No inline entry can run between settlement
 * and publication, including during a replay restart. */
SCALAR static thread_data_t *charge_block_state(thread_data_t *data, int instructions,
                                                app_pc first_pc) {
  if (data == NULL || instructions <= 0)
    fail("instruction count without valid thread state");
  if (data->restart_pc) {
    if (data->restart_entered || data->restart_pc != first_pc) {
      counter_error(&data->replay_error);
      data->restart_pc = NULL;
    } else if (data->restart_rep) {
      data->restart_entered = true;
    } else {
      data->restart_pc = NULL;
    }
  }
  clear_write_checkpoint(data);
  if (live_work) {
    /* Use an existing sample callback to publish the completed prefix
     * when at least 1/16 of a batch has accumulated. This may save a
     * separate callback. Keep the current block available for replay.
     * If it reaches a full batch, keep publication at the next entry. */
    uint64_t end = data->instructions + (uint64_t)instructions;
    bool align = tls_live && !data->restart_pc && end > data->instructions &&
                 end > data->locality.next &&
                 data->instructions - data->published_instructions >= LIVE_WORK_BATCH / 16 &&
                 end - data->published_instructions < LIVE_WORK_BATCH;
    publish_settled_work(data, align);
  }
  if (UINT64_MAX - data->instructions < (uint64_t)instructions) {
    /* Sticky invalidity: subsequent blocks cannot make an overflow usable. */
    data->counter_overflows = 1;
    invalidate_live_work();
    return NULL;
  }
  data->instructions += (uint64_t)instructions;
#ifdef DURANTE_TEST_COUNT_LOCATIONS
  profile_count(first_pc, (uint64_t)instructions);
#endif
  return data;
}

static thread_data_t *charge_block(int instructions, app_pc first_pc) {
  return charge_block_state(accounting_thread_data(), instructions, first_pc);
}

static void count_block(int instructions, app_pc first_pc) {
  charge_block(instructions, first_pc);
}

/* pushf, then the registers in emit_tls_boundary_routine(). RCX has
 * already been spilled to its dedicated slot before the transfer. */
SCALAR static reg_t sampled_reg(const thread_data_t *d, unsigned reg) {
  static const unsigned char position[16] = {2, 0, 4, 11, 0, 12, 5, 6, 7, 8, 9, 10, 13, 14, 15, 16};
  if (reg == DR_REG_RSP - DR_REG_RAX)
    return 0;
  if (reg == DR_REG_RCX - DR_REG_RAX)
    return ((const reg_t *)(d->raw_tls_base + raw_tls_offset))[RAW_TLS_SPILL_RCX];
  return ((const reg_t *)d->boundary_stack_top)[-(int)position[reg]];
}

/* Four tags per set, most recent first. Zero is unused. The page
 * number plus one uses at most 53 bits. In the shared read history,
 * mark uncharged pages seen only in write-only streams in the top
 * bit. Give the first read its full weight after write initialization.
 * Count a write separately only if its page leaves before being read. */
SCALAR static inline bool touch_region(uint64_t tags[][REGION_WAYS], unsigned sets,
                                       uint64_t value, bool write, uint64_t *evictions) {
  const uint64_t pending = UINT64_C(1) << 63;
  uint64_t tag = (value >> 12) + 1;
  uint64_t *set = tags[tag % sets];
  unsigned i = 0;
  while (i < REGION_WAYS && (set[i] & ~pending) != tag)
    ++i;
  bool hit = i < REGION_WAYS;
  bool read_before = hit && !(set[i] & pending);
  if (!hit) {
    --i;
    if (evictions && (set[i] & pending))
      ++*evictions;
  }
  /* At most three scalar stores. As in remember_paths, the compiler
   * must not turn this shift into a call to libc on the live boundary. */
  volatile uint64_t *dest = set;
  for (; i; --i)
    dest[i] = set[i - 1];
  set[0] = tag | (write && !read_before ? pending : 0);
  return !read_before;
}

/* Strided accesses have independent histories with no deferred writes. */
SCALAR static inline bool insert_region(uint64_t tags[][REGION_WAYS], unsigned sets,
                                        uint64_t value) {
  return touch_region(tags, sets, value, false, NULL);
}

/* A power-of-two stride can churn one set while most sets are
 * empty. Also remember inserts in a table of coprime size. Recording
 * the incoming tag in both tables keeps the additional history short
 * on broad, irregular scans. A common page shift permutes each set of
 * indices without changing the hit sequence. */
SCALAR static inline bool comparison_page(activity_tables_t *tables, uint64_t value) {
  if (!insert_region(tables->comparisons, LINK_SETS, value))
    return false;
  uint64_t tag = (value >> 12) + 1;
  uint64_t *slot = &tables->alternate[tag % COMPARISON_SLOTS];
  bool cold = *slot != tag;
  *slot = tag;
  return cold;
}

SCALAR static inline bool is_write_pair(uint32_t word, unsigned count) {
  unsigned bits = word & 255;
  return count < ACT_READ_PAIR && (word & ACT_FIRST_STREAM) && (word >> 20) &&
         (bits == (ACT_WRITE_PAIR | 1) || bits == (ACT_WRITE_PAIR | 2));
}

/* For a short indexed update, the second stream slot holds three
 * register numbers. The first stream retains its ordinary stride. */
SCALAR static inline bool is_indexed_update(uint32_t word, unsigned count) {
  return count < 4 * ACT_UPDATE_CYCLES && (word & (255u ^ (3u << 1))) == ACT_INDEXED_UPDATE;
}

SCALAR static inline uint64_t update_offset(const thread_data_t *d, uint32_t word) {
  /* The high bits lost in a scaled x86 index cannot distinguish slots. */
  return (uint64_t)sampled_reg(d, word >> 28) << ((word >> 1) & 3);
}

SCALAR static void observe_region(activity_state_t *s, uint64_t value, bool write) {
  bool first = touch_region(s->tables->tags, REGION_SETS, value, write, &s->sum.write_evictions);
  if (!write) {
    ++s->sum.addresses;
    s->sum.regions += first;
    /* A hot sampled read may hide a second, growing stream. The
     * regular address and insertion counts still cover one read. */
    if (!first && (s->stream_word >> 20) &&
        !is_indexed_update(s->stream_word, s->stream_count)) {
      s->second_unseen = s->stream_base[1] != value;
      s->sampled_first = s->stream_base[0] == value;
    }
  }
}

SCALAR static reg_t stream_component(const thread_data_t *d, unsigned code) {
  reg_t value = sampled_reg(d, (code & 15) ^ STREAM_NULL);
  return code & STREAM_NARROW ? (uint32_t)value : value;
}

SCALAR static uint64_t stream_address(const thread_data_t *d, unsigned stream) {
  return stream_component(d, stream) +
         (stream_component(d, stream >> 5) << ((stream >> 10) & 3));
}

SCALAR static uint64_t stream_distance(uint64_t a, uint64_t b) {
  return a - b < b - a ? a - b : b - a;
}

SCALAR static inline bool recent_fill(const activity_state_t *s, uint64_t value) {
  return s->fill_tick && s->sum.blocks - s->fill_tick <= REGION_SETS * REGION_WAYS &&
         value >= s->fill_lo && value <= s->fill_hi;
}

/* Count only the part of [lo, hi) outside the span of all earlier
 * confirmed sweeps on this thread. Leave holes unpaid, including
 * later writes inside a hole. A pair of alternating buffers must
 * not look like a fresh allocation on every pass. */
SCALAR static void note_sweep(activity_state_t *s, uint64_t lo, uint64_t hi) {
  uint64_t fresh = hi - lo;
  if (s->swept_hi) {
    uint64_t left = lo > s->swept_lo ? lo : s->swept_lo;
    uint64_t right = hi < s->swept_hi ? hi : s->swept_hi;
    if (left < right)
      fresh -= right - left;
    if (lo > s->swept_lo)
      lo = s->swept_lo;
    if (hi < s->swept_hi)
      hi = s->swept_hi;
  }
  s->swept_lo = lo;
  s->swept_hi = hi;
  /* At most one nominal 2 MiB page of boundary fragments per
   * thread. Model two cycles per byte there and half a cycle per
   * byte thereafter. Do not select a rate by virtual alignment or
   * by the host's huge page policy. Each edge is a separate sample. */
  unsigned early = (2u << 20) - s->sweep_prefix;
  if (early > fresh)
    early = (unsigned)fresh;
  s->sweep_prefix += early;
  uint64_t cost = early / 128 + (fresh - early) / 512;
  s->sweep_floor_x4 += cost < PRESSURE_LIMIT ? cost : PRESSURE_LIMIT;
}

/* A single write-only stream can allocate pages between samples.
 * Match the local stride at both ends and the exact displacement
 * over all intervening instructions. Skipped samples, wraps and
 * changes of direction cannot extend the run. */
SCALAR static void extend_fill(activity_state_t *s, uint64_t step, uint64_t bytes) {
  unsigned n = s->stream_count;
  if (!s->fill_gap || bytes > 256 || s->fill_gap % n)
    return;
  uint64_t from = s->fill_from, to = s->stream_base[0];
  uint64_t lo = from < to ? from : to, hi = from < to ? to : from;
  if ((to < from) != !!(step >> 63) || hi - lo != bytes * (s->fill_gap / n))
    return;
  note_sweep(s, lo, hi);
  /* Dense streams already insert sampled writes in the ordinary
   * region table. Keep their comparison behavior unchanged. */
  if (bytes <= 32)
    return;
  /* Extending a sweep or touching just part of it cannot refresh
   * the oldest addresses. Only restart the clock on full coverage. */
  if ((recent_fill(s, from) || recent_fill(s, to)) && (lo > s->fill_lo || hi < s->fill_hi)) {
    if (lo < s->fill_lo)
      s->fill_lo = lo;
    if (hi > s->fill_hi)
      s->fill_hi = hi;
    return;
  }
  s->fill_lo = lo;
  s->fill_hi = hi;
  s->fill_tick = s->sum.blocks;
}

/* Allow non-stream blocks between two observations of the same loop,
 * for up to eight sample intervals. A large stride in a small ring
 * need not leave the hot working set. */
SCALAR static void start_stream(thread_data_t *d, app_pc pc, uint32_t word, unsigned count,
                                unsigned room, bool fill) {
  activity_state_t *s = &d->activity;
  bool previous = pc == s->stream_pc && word == s->completed_stream &&
                  count == s->stream_count && s->sum.blocks - s->stream_tick <= 8;
  s->fill_gap = 0;
  if (fill) {
    uint64_t elapsed = d->instructions - s->fill_entry;
    if (previous && s->fill_entry && s->sum.blocks - s->stream_tick == 1 && elapsed <= UINT32_MAX) {
      s->fill_from = s->stream_base[0];
      s->fill_gap = (unsigned)elapsed;
    }
    s->fill_entry = d->instructions;
  } else
    s->fill_entry = 0;
  s->completed_stream = 0;
  s->stream_tick = s->sum.blocks;
  s->stream_active = 0;
  s->second_unseen = false;
  unsigned fields = word >> 8;
  if (is_indexed_update(word, count)) {
    fields &= 4095;
    s->stream_base[1] = update_offset(d, word);
    if (!previous)
      s->repeated_updates = 0;
  }
  for (unsigned i = 0, stream = fields; stream; ++i, stream >>= 12) {
    uint64_t now = stream_address(d, stream);
    if (previous && stream_distance(now, s->stream_base[i]) >= 32768)
      s->stream_active |= 1u << i;
    s->stream_base[i] = now;
  }
  s->stream_pc = pc;
  s->stream_word = word;
  s->stream_count = count;
  s->stream_room = room;
}

/* The conditional successor callback observes the very next iteration.
 * Both measurements use only saved registers. Charge the earlier sample. */
SCALAR static void finish_stream(thread_data_t *d) {
  activity_state_t *s = &d->activity;
  unsigned extra = 0;
  bool cold = false;
  uint32_t word = s->stream_word;
  unsigned fields = word >> 8;
  if (is_indexed_update(word, s->stream_count)) {
    fields &= 4095;
    /* Most isolated read-after-write pairs can overlap other keys.
     * Reserve six cycles for a store, reload and integer update after
     * six consecutive sampled back edges agree on same-key feedback. */
    if (s->stream_base[1] != update_offset(d, word) ||
        sampled_reg(d, (word >> ACT_BASE) & 15) != sampled_reg(d, (word >> ACT_INDEX) & 15))
      s->repeated_updates = 0;
    else if (s->repeated_updates < ACT_UPDATE_MATCHES - 1)
      ++s->repeated_updates;
    else
      extra = 128 * (4 * ACT_UPDATE_CYCLES - s->stream_count);
  }
  for (unsigned i = 0, stream = fields; stream; ++i, stream >>= 12) {
    uint64_t step = stream_address(d, stream) - s->stream_base[i];
    uint64_t old_step = s->stream_step[i];
    s->stream_step[i] = step;
    uint64_t delta = stream_distance(step, 0);
    /* One missing address per regular sample. Sparse streams above
     * half a line already have a separate write cost below. */
    bool write = !(s->stream_word & 255);
    if (!i && s->stream_needs_address && delta && delta <= (write ? 32 : 64))
      observe_region(s, s->stream_base[0], write);
    /* Count a dense second stream only on a new page, without
     * charging the same stride twice. Reserve two pressure units
     * per sampled instruction at the transition. */
    if (i && !write && delta && delta <= 32 &&
        (s->stream_base[0] >> 12) != (s->stream_base[1] >> 12)) {
      if (is_write_pair(word, s->stream_count) && step == s->stream_step[0]) {
        /* A lockstep transfer allocates the output page. Pay here
         * instead of charging a later read of the same page. */
        if (!touch_region(s->tables->tags, REGION_SETS, s->stream_base[1], false,
                          &s->sum.write_evictions))
          continue;
      } else if (!s->second_unseen ||
                 (s->sampled_first && delta <= stream_distance(s->stream_step[0], 0)) ||
                 !insert_region(s->tables->strided[i], STRIDE_SETS, s->stream_base[i]))
        continue;
      unsigned due = s->stream_room < 256 ? s->stream_room : 256;
      s->sum.pressure_x128 += due;
      s->stream_room -= due;
    }
    if (!i && write && s->fill_gap && step == old_step && delta)
      extend_fill(s, step, delta);
    /* A sparse read can advance by varying amounts. Require two large
     * steps in the same direction. Write-only loops need a fixed step. */
    if (!(s->stream_active & (1u << i)) || stream_distance(old_step, 0) <= 32 ||
        ((step ^ old_step) >> 63) || (!(s->stream_word & 255) && step != old_step))
      continue;
    /* Ignore steps up to half a line. Price separation up to two lines
     * and a page, using a gentler slope above 128. */
    if (delta > 32) {
      /* A short recurring ring can have the same step as a much
       * larger traversal. Give each stream position its own history
       * so a mirrored second stream cannot warm the first one.
       * Observe both even if the first is cold. */
      cold |= insert_region(s->tables->strided[i], STRIDE_SETS, s->stream_base[i]);
      unsigned span = delta > 4096 ? 4096 : (unsigned)delta;
      extra += 16 * ((span < 128 ? span : 128) - 32) + (span - 32) / 2;
    }
  }
  s->completed_stream = s->stream_word;
  if (extra) {
    extra = (extra + s->stream_count / 2) / s->stream_count;
    s->sum.pressure_x128 += cold || extra > s->stream_room ? s->stream_room : extra;
  }
}

SCALAR static inline uint32_t boundary_reads(const thread_data_t *d) {
  const reg_t *slots = (const reg_t *)(d->raw_tls_base + raw_tls_offset);
  uint64_t entry = slots[RAW_TLS_BOUNDARY_COUNT];
  uint32_t word = entry >> 32;
  /* Chain tags (11 in the top bits of the low word) reserve the
   * high part of the read word for the first alignment prefix. */
  return ((uint32_t)entry >> 30) == 3 ? word & 255 : word;
}

/* The base contribution was already counted at entry. Only a confirmed
 * sample can spend its remaining pressure and excess. Round each total
 * once, including for a block that reaches the pressure cap. */
SCALAR static void finish_recurrence(activity_state_t *s, unsigned extra) {
  unsigned n = s->deferred_count;
  unsigned cost = 1 + 2 * (s->exit_word & 255) + s->deferred_excess + extra;
  unsigned pressure = (128 * cost + n / 2) / n;
  if (pressure > PRESSURE_LIMIT)
    pressure = PRESSURE_LIMIT;
  s->sum.pressure_x128 += pressure - s->successor_pressure;
  if (s->deferred_window)
    s->sum.excess_x4 += s->deferred_excess;
}

/* A sustained unit quotient can make a serial remainder recurrence
 * considerably cheaper. Keep the divide count even on this path.
 * Register zero in the saved frame is RAX. Retain only the streak. */
SCALAR static void finish_division(thread_data_t *d, app_pc pc) {
  activity_state_t *s = &d->activity;
  bool unit = s->input_pair ? s->input_pair_unit : sampled_reg(d, 0) == 1;
  if (s->quotient_pc != pc || !unit)
    s->quotient_run = 0;
  if (unit && s->quotient_run < 3)
    ++s->quotient_run;
  s->quotient_pc = pc;
  /* Even a short recurrence cannot issue faster than the divider.
   * Apply the same issue floor used for independent operations. */
  if (s->quotient_run >= 3) {
    if (!s->long_division)
      return;
    unsigned n = s->deferred_count;
    unsigned issue = 4 * ACT_DIVIDE_INTERVAL;
    unsigned room = issue > n ? issue - n : 0;
    if (s->deferred_excess > room)
      s->deferred_excess = room;
  }
  finish_recurrence(s, 0);
}

SCALAR static inline bool scatter_sample(uint32_t word) {
  unsigned mask = ACT_TABLE | (ACT_FIRST_STREAM & ~(15u << ACT_DENSE_SHIFT));
  return (word & mask) == ACT_SCATTER;
}

SCALAR static inline bool select_sample(uint32_t word) {
  return (word & (ACT_TABLE | 255)) == (ACT_TABLE | 1);
}

/* Only a confirmed successor can add a dependent load delay. Use
 * quarter-instruction units for the four-wide model and cap the sum
 * per regular sample independently of the ordinary pressure. */
SCALAR static void add_load_delay(activity_state_t *s, unsigned cycles, unsigned n) {
  unsigned cost = (16 * cycles + n / 2) / n;
  s->sum.load_delay_x4 += cost < PRESSURE_LIMIT ? cost : PRESSURE_LIMIT;
}

SCALAR static inline uint64_t layer_offset(uint64_t reg, unsigned code, uint32_t word) {
  if (word & ACT_SIGNED_PAIR)
    reg = (uint64_t)(int64_t)(int32_t)reg;
  else if (code & STREAM_NARROW)
    reg = (uint32_t)reg;
  return reg << (code >> 5);
}

SCALAR static inline bool computed_compare(uint32_t word) {
  return (word & ~ACT_ADDRESS_MASK) == (ACT_EXIT | 1u);
}

/* A calculated address can first become available at the next entry.
 * Keep it separate from the direct read history. Two successive long
 * moves at one site incur the extra cost for an update or comparison.
 * A lookup can hide one read only after two successive short moves. */
SCALAR static inline bool two_compared_reads(uint32_t word) {
  return (word & ~ACT_ADDRESS_MASK) == (ACT_TWO_READS | 2u);
}

SCALAR static inline unsigned branch_slot(app_pc pc);

SCALAR static bool finish_exit_address(thread_data_t *d, app_pc pc) {
  activity_state_t *s = &d->activity;
  unsigned slot = ((ptr_uint_t)pc >> 2) % EXIT_SLOTS;
  unsigned bit = 1u << slot;
  uint32_t word = s->exit_word;
  bool paired = (word & (ACT_DENSE_MASK | ACT_TABLE)) == (ACT_LOOKUP | ACT_EXIT);
  bool both = two_compared_reads(word);
  bool vector = both || (word & ACT_TABLE) == ACT_COMPUTE;
  bool twin = (word & (ACT_TABLE | ACT_FIRST_STREAM)) == ACT_TWIN;
  bool copied = (vector && (word & ACT_SAVED_INDEX)) ||
                ((paired || twin) && (word & ACT_SAVED_BASE));
  uint64_t index = copied
      ? ((reg_t *)(d->raw_tls_base + raw_tls_offset))[RAW_TLS_SECOND_INDEX]
      : sampled_reg(d, (word >> ACT_INDEX) & 15);
  uint64_t value = both ? s->first_compare : paired ? index : sampled_reg(d, (word >> ACT_BASE) & 15) +
                                    (twin ? 0 : (index << ((word >> ACT_SCALE) & 3)));
  bool scatter = scatter_sample(word);
  bool select = select_sample(word);
  bool table = !both && !select && (word & ACT_TABLE) == ACT_TABLE;
  uint64_t previous = s->tables->exits[slot].address;
  uint64_t distance = stream_distance(value, previous);
  bool same = (s->exit_seen & bit) && s->tables->exits[slot].pc == pc;
  s->tables->exits[slot].address = value;
  if (both) {
    /* One region sample and at most one wait. Prefer the operand
     * with larger motion since its own preceding observation. At a
     * new site or on a tie choose the lower of the two values, so
     * reversing either the loads or the CMP cannot change a sample. */
    uint64_t second = stream_distance(s->pending_base, s->tables->exits[slot].second);
    s->tables->exits[slot].second = s->pending_base;
    if ((!same || second == distance) ? s->pending_base < value : second > distance) {
      value = s->pending_base;
      distance = second;
    }
  }
  bool near = same && distance < 32768, far = same && !near;
  bool pair = table ? near && (s->exit_near & bit) : far && (s->exit_far & bit);
  /* A direct stream can hide a scattered table behind a predictable
   * comparison. For a keyed table or a lone computed comparison,
   * require two long moves and a new page in a separate history.
   * A lone comparison already receives up to sixteen cycles below. */
  if (twin) {
    /* Two distinct bases arrive at the same site. Record each
     * page once and use the surviving base to confirm motion. */
    unsigned cold = comparison_page(s->tables, value);
    cold += comparison_page(s->tables, index);
    if (cold && far && (s->exit_far & bit))
      add_load_delay(s, cold * 64, s->deferred_count);
  } else if (!paired && !scatter && !select && !vector && !s->exit_divides &&
      (table ? s->lookup_active : (word & 255) == 1)) {
    bool cold = comparison_page(s->tables, value);
    /* Repeated addresses alone do not imply hot data. For two
     * exact addresses in a recent fill, a page hit and a move below
     * the first cold-delay threshold may drop the motion charge.
     * A changing branch still gets its own allowance. */
    if (s->compare_pending && !cold) {
      branch_slot_t *h = &s->tables->history[branch_slot(pc)];
      if (s->periodic_pending || (h->from == pc && h->streak >= 16) ||
          (pair && distance < 524288 && (word & (63u << ACT_INDEX)) == ACT_EXACT_BASE &&
           recent_fill(s, previous) && recent_fill(s, value)))
        pair = false;
    }
    if (cold && far && (s->exit_far & bit) && distance >= 524288) {
      unsigned cycles = distance >= 4194304 ? 128 : distance >= 1048576 ? 64 : 32;
      /* A cold sample within a recently swept range can still
       * miss. Limit its delay by the area, retaining the existing
       * page, branch and short-distance allowances. Only an exact
       * base-only comparison may share a write range. */
      if (s->compare_pending && (word & (63u << ACT_INDEX)) == ACT_EXACT_BASE &&
          recent_fill(s, value) && recent_fill(s, previous)) {
        uint64_t bound = (s->fill_hi - s->fill_lo) / 524288;
        if (cycles > bound)
          cycles = bound < 16 ? 16 : (unsigned)bound;
      }
      add_load_delay(s, table ? cycles : cycles - 16, s->deferred_count);
    }
  }
  if ((word & (ACT_TABLE | ACT_FIRST_STREAM)) == ACT_INDIRECT_CMP) {
    /* Outside a confirmed traversal, only the last comparison is
     * exposed. Keep the separate changing-branch allowance. */
    bool cold = comparison_page(s->tables, value);
    if (cold && far && (s->exit_far & bit) && distance >= 524288)
      add_load_delay(s, 16, s->deferred_count);
    s->exit_word = 0;
  } else if (s->traversal) {
    /* A few hot keys can occupy distant pages. Only charge an
     * insertion after two consecutive long moves at the site. */
    bool cold = insert_region(s->tables->traversal, FRAGMENT_SETS, value);
    if (cold && pair)
      s->sum.pressure_x128 += s->successor_pressure;
  } else if (scatter) {
    /* Account for fetching the destination line on a scattered store.
     * Keep the original read count and group cost, even on a hit. */
    bool cold = insert_region(s->tables->stores, STRIDE_SETS, value);
    if (cold && same && distance >= 4096) {
      unsigned cycles = distance >= 4194304 ? 256 : distance >= 524288 ? 128 : 64;
      add_load_delay(s, cycles, s->deferred_count);
    }
  } else if (paired) {
    /* Both offsets were observed at entry. Equal or recently seen
     * pages cannot contribute a second wait. Repeated movement of
     * the base and a large index step must also be present. */
    uint64_t first = value + s->index_value;
    uint64_t next = value + s->second_index;
    bool miss = insert_region(s->tables->layers, STRIDE_SETS, first);
    unsigned cold = miss && s->index_far;
    if ((first >> 12) != (next >> 12)) {
      cold = miss && (s->index_far & 1);
      if (insert_region(s->tables->layers, STRIDE_SETS, next) && (s->index_far & 2))
        ++cold;
    }
    if (cold && pair)
      add_load_delay(s, cold * 64, s->deferred_count);
  } else if (vector) {
    observe_region(s, value, false);
    if (pair) {
      unsigned cycles = distance >= 4194304 ? 64 : distance >= 524288 ? 32 : 16;
      unsigned n = s->deferred_count;
      unsigned extra = (128 * 4 * cycles + n / 2) / n;
      s->sum.pressure_x128 += s->successor_pressure < extra ? s->successor_pressure : extra;
    }
  } else if (select) {
    /* Short moves can stay local even across many comparisons.
     * Larger moves can serialize on the load feeding the select. */
    if (pair)
      finish_recurrence(s, (distance >= 524288 ? 16 : 0) + (distance >= 1048576 ? 64 : 0));
  } else if (s->exit_divides) {
    /* A divide and a lookup can overlap at small distances. Only
     * charge the divider latency and a distance-dependent memory
     * cost after the observed address has moved far twice. */
    if (pair && distance >= 524288) {
      unsigned memory = distance >= 4194304 ? 64 : distance >= 1048576 ? 32 : 16;
      unsigned cycles = memory + s->exit_divides * ACT_DIVIDE_CYCLES;
      unsigned n = s->deferred_count;
      unsigned extra = (128 * 4 * cycles + n / 2) / n;
      s->sum.pressure_x128 += s->successor_pressure < extra ? s->successor_pressure : extra;
    }
  } else if (table ? !pair : pair) {
    s->sum.pressure_x128 += s->successor_pressure;
    s->successor_pressure = 0;
  }
  s->exit_seen |= bit;
  s->exit_near = (s->exit_near & ~bit) | (near ? bit : 0);
  s->exit_far = (s->exit_far & ~bit) | (far ? bit : 0);
  s->tables->exits[slot].pc = pc;
  return pair;
}

/* A branch can start at most one probe. A new regular target always
 * ends it. No probe entry contributes another sample to the counters. */
SCALAR static inline bool divides_in(uint32_t desc) {
  return ((desc >> ACT_DIV) & 3) != 0;
}

SCALAR static uint32_t loop_value(const thread_data_t *d, const loop_probe_t *p) {
  /* A low-half change also establishes a change for a 64-bit operand. */
  return (uint32_t)sampled_reg(d, p->word & ACT_TRIP_RDX ? DR_REG_RDX - DR_REG_RAX : 0);
}

SCALAR static inline bool register_loop(uint32_t word) {
  return (word & ~(255u << ACT_BASE)) == ACT_REGISTER_LOOP;
}

SCALAR static void loop_exit(thread_data_t *d, app_pc pc) {
  loop_probe_t *p = &d->activity.probe;
  p->gap = 1;
  p->visits = 0;
  p->prev = pc;
  p->repeats = 0;
  if (divides_in(p->desc)) {
    p->value = loop_value(d, p);
  } else if (register_loop(p->word)) {
    if (!p->first_visits) {
      p->exit = pc;
      p->reset = true;
    } else {
      p->first_operand[0] = p->operand[0];
      p->first_operand[1] = p->operand[1];
    }
    p->operand[0] = (uint32_t)sampled_reg(d, (p->word >> ACT_BASE) & 15);
    p->operand[1] = (uint32_t)sampled_reg(d, (p->word >> ACT_INDEX) & 15);
  }
}

SCALAR static void stop_probe(loop_probe_t *p) {
  p->pc = NULL;
  p->gap = 0;
  p->checking = false;
  p->room = 0;
  p->value = 0;
}

SCALAR static loop_history_t *branch_period(activity_state_t *s, app_pc pc) {
  if (pc == s->restarted.pc)
    return &s->restarted;
  return pc == s->companion.pc ? &s->companion : &s->period;
}

/* A compute word with a saved address always has at least one
 * read. With no reads this field can hold a guarded loop's residual
 * or the divisor register and width of a split exchange. */
SCALAR static inline bool guarded_compute(uint32_t word) {
  return (word & (ACT_TABLE | ACT_DENSE_MASK | 255u)) == (ACT_COMPUTE | ACT_DENSE);
}

SCALAR static inline bool register_compute(uint32_t word) {
  return (word & ~ACT_ADDRESS_MASK) == ACT_COMPUTE || guarded_compute(word);
}

/* In a five-instruction exchange, compare both inputs at the next
 * entry with the actual previous divisor and remainder. Keep the
 * ordinary split-division delay on a final or unrelated exit. */
SCALAR static inline uint64_t exchange_value(const thread_data_t *d, uint32_t word, unsigned reg) {
  uint64_t x = sampled_reg(d, reg);
  return word & (16u << ACT_DENSE_SHIFT) ? (uint32_t)x : x;
}

SCALAR static bool exchange_guard(thread_data_t *d, loop_probe_t *p, uint32_t desc) {
  unsigned n = p->desc & 255, gap = desc & 255;
  if (gap < 2 || gap >= ACT_BRANCH_WINDOW ||
      desc != (ACT_TAG | ACT_NO_ADDRESS | ACT_BRANCH | gap))
    return false;
  uint32_t guard = boundary_reads(d);
  if (guard && (guard & ~ACT_ADDRESS_MASK) != ACT_TARGET)
    return false;
  uint64_t rem = sampled_reg(d, DR_REG_RDX - DR_REG_RAX);
  if (!rem || rem >= p->divisor || exchange_value(d, p->word, 0) != p->divisor)
    return false;
  /* Credit the whole issue floor and the original DIV window,
   * as in divider_pressure. The sampled body already paid its cost. */
  unsigned bound = 4 * (ACT_DIVIDE_CYCLES + ACT_DIVIDE_INTERVAL);
  unsigned paid = 3 * n + gap;
  if (bound <= paid)
    return false;
  unsigned full = (128 * (bound - paid) + n / 2) / n;
  unsigned base = (p->word & ACT_ADDRESS_MASK) >> ACT_BASE;
  if (full <= base)
    return false;
  if (p->value > full - base)
    p->value = full - base;
  p->remainder = rem;
  return true;
}

/* A divide probe admits eight intervening entries and 32 iterations.
 * A pair of loops or a register restart gets 32 entries per traversal,
 * including the gap. A register restart allows at most eight gap entries. */
SCALAR static void follow_loop(thread_data_t *d, app_pc pc, uint32_t desc) {
  activity_state_t *s = &d->activity;
  loop_probe_t *p = &s->probe;
  bool division = divides_in(p->desc);
  if (p->checking) {
    if (division && (p->word & ~(ACT_TRIP_RDX | ACT_TRIP_EARLY)) == ACT_REMAINDER) {
      /* A long dependent traversal has no opportunity to overlap
       * with the next restart. Require 32 matching entries, including
       * the one at the original sampling position. */
      if (pc == p->pc && desc == p->desc && boundary_reads(d) == p->word) {
        if (++p->visits < 32)
          return;
        s->division = (loop_history_t){ .pc = pc, .at = s->sum.blocks,
                                        .desc = desc, .word = p->word };
      }
      goto done;
    }
    /* Abort a stale discount as soon as a sampled run demonstrates
     * more than 32 visits, even if no later exit lands on a target. */
    if (pc == p->pc) {
      if (desc == p->desc && p->word == boundary_reads(d) && ++p->visits <= 32)
        return;
      loop_history_t *h = division ? &s->division : branch_period(s, p->pc);
      h->pc = NULL;
    }
    goto done;
  }
  bool guarded = (p->desc & ACT_BRANCH) && guarded_compute(p->word) &&
                 (!division || ((p->desc >> ACT_DIV) & 3) == 1);
  if (!(p->desc & ACT_BRANCH) || guarded) {
    /* Allow one latch, a low-bit test that preserves all registers
     * or a checked exchange. Then require the exact original block. */
    bool exchange = guarded && division;
    if (p->gap == 1 && pc != p->pc) {
      uint32_t guard = guarded ? ACT_PARITY : ACT_LATCH;
      if (exchange ? exchange_guard(d, p, desc) :
          (desc & ACT_BRANCH) && (desc & 255) == 2 && boundary_reads(d) == guard) {
        p->gap = 2;
        return;
      }
      goto done;
    }
    if (p->gap != 2 || pc != p->pc || desc != p->desc || p->word != boundary_reads(d))
      goto done;
    if (exchange) {
      unsigned reg = (p->word >> ACT_DENSE_SHIFT) & 15;
      if (exchange_value(d, p->word, 0) != p->divisor ||
          exchange_value(d, p->word, reg) != p->remainder)
        goto done;
    }
    s->sum.pressure_x128 += p->value;
    goto done;
  }
  if (pc == p->pc) {
    if (p->desc != desc || p->word != boundary_reads(d))
      goto done;
    if (!p->visits) {
      /* Compare the low halves at exit and reentry. Preserve the
       * entire latency when even one carried register survives. */
      if (division) {
        if (loop_value(d, p) == p->value)
          goto done;
      } else if (!p->repeats) {
        if (!register_loop(p->word) || p->other || p->gap > 8)
          goto done;
        uint32_t a = (uint32_t)sampled_reg(d, (p->word >> ACT_BASE) & 15);
        uint32_t b = (uint32_t)sampled_reg(d, (p->word >> ACT_INDEX) & 15);
        if (p->operand[0] == a || p->operand[1] == b)
          p->reset = false;
        p->operand[0] = a;
        p->operand[1] = b;
      }
      p->value = 0;
    }
    if (++p->visits <= 32 && (division || p->gap + p->visits <= 32))
      return;
  } else if (!p->visits) {
    if (!division) {
      if (pc == p->prev && (desc & ACT_BRANCH)) {
        if (p->other && pc != p->other)
          goto done;
        p->other = pc;
        ++p->repeats;
      } else if (p->repeats && pc == p->other) {
        goto done;
      }
    }
    p->prev = pc;
    if (++p->gap <= (division ? 8 : 31))
      return;
  } else if (register_loop(p->word) && !p->other && pc != p->exit) {
    goto done;
  } else if (!p->first_visits) {
    p->first_visits = p->visits;
    p->first_gap = p->gap;
    p->first_repeats = p->repeats;
    loop_exit(d, pc);
    return;
  } else if (!division && !p->other && register_loop(p->word)) {
    /* Compare two complete traversals, then repeat the comparison
     * at a separate target. Check both unrelated and carried starts. */
    loop_history_t *h = &s->restarted;
    int change = p->visits - p->first_visits;
    bool regular = change >= -1 && change <= 1;
    if (p->gap != p->first_gap || p->visits < 4 || p->first_visits < 4)
      goto done;
    /* A changed value can still depend on the previous result.
     * Require each fresh operand to repeat its initial value or
     * to equal the trip count in both complete traversals. */
    for (unsigned i = 0; i < 2; ++i)
      if (p->first_operand[i] != p->operand[i] &&
          (p->first_operand[i] != p->first_visits || p->operand[i] != p->visits))
        p->reset = false;
    unsigned mean = (p->visits + p->first_visits + 1) / 2;
    bool same = h->pc == p->pc && h->desc == p->desc && h->word == p->word &&
                h->partner == pc && h->gap == p->gap && s->sum.blocks - h->at <= 512;
    /* Do not revive an older paired-loop history on expiry. */
    if (s->period.pc == p->pc)
      s->period.pc = NULL;
    if (s->companion.pc == p->pc)
      s->companion.pc = NULL;
    *h = (loop_history_t){ .pc = p->pc, .partner = pc, .at = s->sum.blocks,
                           .desc = p->desc, .word = p->word, .mean = mean,
                           .gap = p->gap, .stable = same && regular && h->regular,
                           .regular = regular, .reset = p->reset,
                           .overlap = same && h->reset && p->reset };
    stop_probe(p);
    return;
  } else {
    loop_history_t *h = division ? &s->division : &s->period;
    if (!division) {
      if (!p->first_repeats)
        goto done;
      int change = p->visits - p->first_visits;
      int gap = p->gap - p->first_gap;
      /* Require the other self-loop to account for the whole change
       * in the gap. A different path around a fixed loop is not enough. */
      if (!change || gap != p->repeats - p->first_repeats ||
          (gap != change && gap != -change)) {
        loop_history_t *other = branch_period(s, p->pc);
        /* Identical lengths in both traversals neither establish a
         * changing pair nor contradict a prior one. Do not refresh it. */
        bool tied = !change && !gap && p->repeats == p->first_repeats &&
                    other != &s->restarted && other->partner == p->other &&
                    other->desc == p->desc && other->word == p->word;
        if (p->pc == other->pc && !tied)
          other->pc = NULL;
        goto done;
      }
      /* Only keep the opposite direction of this same pair. Each
       * loop needs a complete observation of its own. */
      if (s->period.pc == p->other && s->period.partner == p->pc)
        s->companion = s->period;
      else if (s->companion.pc != p->other || s->companion.partner != p->pc)
        s->companion.pc = NULL;
      h->partner = p->other;
    }
    h->pc = p->pc;
    h->desc = p->desc;
    h->word = p->word;
    h->at = s->sum.blocks;
    h->stable = p->visits == p->first_visits;
    h->mean = (p->visits + p->first_visits + 1) / 2;
  }
done:
  /* A conflicting traversal revokes the previous result. A sampled
   * self-edge merely checking for a long run cannot refresh it. */
  if (!p->checking && s->restarted.pc == p->pc)
    s->restarted.pc = NULL;
  stop_probe(p);
}

SCALAR static bool recent_loop(loop_history_t *h, app_pc pc, uint32_t desc,
                               uint32_t word, uint64_t tick) {
  if (pc != h->pc)
    return false;
  if (h->desc == desc && h->word == word && tick - h->at <= 512)
    return true;
  h->pc = NULL;
  return false;
}

/* Preserve the divider issue floor and the original sample windows.
 * Taper the overlap over one 160-instruction span of normalized
 * pressure, leaving the residual issue term. */
SCALAR static unsigned division_overlap(const loop_history_t *h, unsigned count,
                                        unsigned *excess) {
  if (!h->stable && !(h->word & ACT_TRIP_EARLY))
    return 0;
  unsigned window = h->mean * count;
  unsigned issue = 4 * ACT_DIVIDE_INTERVAL;
  /* One issue interval for each nominal span. A full two-span
   * traversal reaches the nominal ten-cycle latency. */
  enum { SPAN = 160 };
  unsigned bound = (issue * window + SPAN / 2) / SPAN;
  if (bound < issue)
    bound = issue;
  if (bound < count + *excess)
    *excess = bound - count;
  /* A restarted remainder traversal within one span already
   * contributes through both the divider and excess windows. */
  if (h->word & ACT_TRIP_RDX)
    window = window > SPAN ? window - SPAN : 0;
  return window < SPAN ? (*excess * (SPAN - window) + SPAN / 2) / SPAN : 0;
}

/* Hash relative values and in-page PCs, independent of relocation. */
SCALAR static inline uint32_t outcome_hash(uint32_t delta, app_pc pc) {
  return delta * UINT32_C(0x9e3779b9) ^
         ((uint32_t)(ptr_uint_t)pc & 4095) * UINT32_C(0x85ebca6b);
}

/* Short conditional jumps can begin just two bytes apart. */
SCALAR static inline unsigned branch_slot(app_pc pc) {
  return ((ptr_uint_t)pc >> 1) % BRANCH_SLOTS;
}

SCALAR static inline bool indexed_lookup(const branch_slot_t *h, app_pc pc, unsigned desc,
                                         unsigned word) {
  return (word & (ACT_TABLE | ACT_FIRST_STREAM)) == (ACT_TABLE | ACT_LOOKUP) &&
         ((desc >> ACT_INDIRECT) & 3) && ((desc >> ACT_INDEX) & 15) != STREAM_NULL &&
         h->from == pc && h->to != pc && h->lookup && h->stable >= 64;
}

/* Reuse an existing circuit trace. After a confident table lookup,
 * check its register and stack pointer at every observed entry,
 * including straight-line code without a memory descriptor. Remember
 * which register to test on future regular samples. */
SCALAR static void trace_index(thread_data_t *d, app_pc pc, unsigned desc, unsigned word) {
  activity_state_t *s = &d->activity;
  const reg_t *slots = (const reg_t *)(d->raw_tls_base + raw_tls_offset);
  if (s->trace_reg && (slots[RAW_TLS_SAVED_RSP] != s->trace_stack ||
                       sampled_reg(d, s->trace_reg - 1) != s->trace_value))
    s->trace_reg = 0;
  if (!(desc & ACT_BRANCH) || (desc & 255) >= ACT_BRANCH_WINDOW ||
      divides_in(desc) || ((desc >> ACT_EXCESS) & 127))
    return;
  branch_slot_t *h = &s->tables->history[branch_slot(pc)];
  if ((word & (ACT_TABLE | ACT_FIRST_STREAM)) == (ACT_TABLE | ACT_LOOKUP)) {
    s->trace_reg = 0;
    if (indexed_lookup(h, pc, desc, word)) {
      unsigned reg = (desc >> ACT_INDEX) & 15;
      s->trace_reg = reg + 1;
      s->trace_value = sampled_reg(d, reg);
      s->trace_stack = slots[RAW_TLS_SAVED_RSP];
    }
  } else if (s->trace_reg && h->from == pc && h->to != pc) {
    if (h->index_reg != s->trace_reg) {
      h->index_reg = s->trace_reg;
      h->index_origin = (uint32_t)s->trace_value;
      h->index_confidence = 0;
    }
    h->indexed_at = s->sum.blocks;
  }
}

/* An unchanged index in a trace is insufficient to infer a
 * predictable outcome. Train a separate history from changes at
 * this branch alone. A contradiction costs four confirmations. */
SCALAR static bool indexed_outcome(activity_state_t *s, branch_slot_t *h,
                                   app_pc last, app_pc pc) {
  if (h->from != last || pc == last) {
    h->index_reg = 0;
    return false;
  }
  if (!s->pending_reg || h->index_reg != s->pending_reg)
    return false;
  uint32_t hash = outcome_hash(s->pending_index - h->index_origin, last);
  uint16_t *entry = &s->tables->indexed[hash >> 20];
  uint16_t tag = (hash & 0xfffc) | 2;
  uint16_t old = *entry;
  *entry = tag | (pc != h->first);
  if ((old & 0xfffe) == tag) {
    if (old != *entry) {
      h->index_confidence = h->index_confidence < 4 ? 0 : h->index_confidence - 4;
      return false;
    }
    if (pc != h->to && h->index_confidence < 64)
      ++h->index_confidence;
  }
  return h->index_confidence >= 16;
}

/* Index a short memory test by its address. At other sites a
 * recursive traversal can return different outcomes at different
 * stack depths. Use a saved register only, relative to the first
 * observation at the site to cancel relocation. */
SCALAR static bool repeated_outcome(activity_state_t *s, branch_slot_t *slot,
                                    app_pc last, app_pc pc) {
  bool lookup = s->lookup_active;
  if (lookup && pc == last) {
    slot->first = NULL;
    return false;
  }
  uint32_t key = s->lookup_key;
  if (slot->from != last || !slot->first || slot->lookup != lookup) {
    slot->lookup = lookup;
    slot->nested = false;
    slot->first = pc;
    slot->origin = key;
    slot->stable = 0;
  }
  if (!lookup && !slot->nested && key == slot->origin)
    return false;
  uint32_t hash = outcome_hash(key - slot->origin, last);
  if (!lookup) {
    slot->nested = true;
    uint32_t *history = &s->tables->frames[hash >> 22];
    uint32_t prior = *history;
    uint32_t tag = (hash << 2 & 0xfffffc) | 2;
    *history = tag | (pc != slot->first);
    /* Only a change predicted from an earlier visit at the same
     * depth is evidence. One contradiction costs two successes.
     * A cold slot or a collision cannot confirm an outcome. */
    if (pc != slot->to && (prior & ~1u) == tag) {
      if (prior != *history)
        slot->stable = slot->stable < 2 ? 0 : slot->stable - 2;
      else if (slot->stable < 64)
        ++slot->stable;
    }
    return slot->stable >= 16 && prior == *history;
  }
  uint16_t *entry = &s->tables->lookup[hash >> 20];
  uint16_t tag = ((hash >> 4) & 0xfffc) | 2;
  uint16_t old = *entry;
  *entry = tag | (pc != slot->first);
  /* At least sixteen successes. Lose one on a miss and the equivalent
   * of eight successes on an observed change for the same address. */
  if ((old & 0xfffe) != tag) {
    if (slot->stable)
      --slot->stable;
  } else if (old == *entry) {
    slot->stable = slot->stable < 124 ? slot->stable + 4 : 127;
  } else {
    slot->stable = slot->stable < 32 ? 0 : slot->stable - 32;
  }
  return slot->stable >= 64;
}

SCALAR static bool matching_site(const activity_site_t *site, app_pc pc, uint32_t desc,
                                 uint32_t word) {
  return site->pc == pc && site->desc == desc && site->word == word;
}

/* Recognize short exact periods and longer recurring fragments. Use
 * transitions so complementing every outcome has the same signature.
 * A 12-bit prefix selects a slot. The low byte and a valid bit test the
 * suffix. Only fragments with frequent transitions build confidence
 * across windows, since a long biased run often repeats by chance. */
SCALAR static bool repeated_path(activity_state_t *s, bool local) {
  path_probe_t *p = &s->scan;
  const activity_site_t *head = &p->sites.head;
  unsigned n = p->visits, history = p->history;
  bool regular = false;
  for (unsigned period = 1; period <= n / 2; ++period) {
    unsigned mask = UINT32_MAX >> (32 + period - n);
    if (!((history ^ (history >> period)) & mask)) {
      regular = true;
      break;
    }
  }
  /* Overlapping windows in a short scan can repeat by chance. For
   * its conditional latches only accept a period in this probe. */
  if (local)
    return regular;
  int confidence = 0;
  if (matching_site(&s->paths.sites.head, head->pc, head->desc, head->word) &&
      s->sum.blocks - s->paths.at <= 512)
    confidence = s->paths.confidence;
  unsigned known = 0;
  unsigned windows = n > PATH_BITS ? n - PATH_BITS : 0;
  for (unsigned i = 0; i < windows; ++i) {
    unsigned bits = (history ^ (history >> 1)) >> i;
    unsigned slot = ((bits >> 8) ^ (unsigned)((ptr_uint_t)head->pc >> 2)) & 4095;
    uint16_t tag = (bits & 255) | 256;
    known += s->tables->pattern[slot] == tag;
    s->tables->pattern[slot] = tag;
  }
  confidence -= (int)windows;
  if (!regular && 4 * p->flips >= n)
    confidence += 16 * (int)known;
  s->paths.confidence = confidence < 0 ? 0 : confidence > 255 ? 255 : confidence;
  return regular || confidence >= 64 || (windows && 2 * known >= windows);
}

/* For transition frequency t, t / (2 * (1 - t)) estimates the
 * fraction missed by a saturating two-bit predictor on independent
 * outcomes. Cap that fraction at one half. The miss term is zero
 * for a repeating path. All charges still share the per-block cap. */
SCALAR static unsigned branch_penalty(unsigned visits, unsigned flips) {
  unsigned same = visits - 1 - flips;
  return flips >= same ? 12 : (12 * flips + same / 2) / same;
}

SCALAR static inline bool forward_read(uint32_t word) {
  return (word & ~ACT_ADDRESS_MASK) == (ACT_FORWARD | 1);
}

/* A recovered index uses a spare first-stream code. A divider or
 * indirect lookup may use the same bits with a different meaning. */
SCALAR static inline uint32_t recovered_index(uint32_t word, uint32_t desc) {
  unsigned kind = word & ~(ACT_ADDRESS_MASK | ACT_ENTRY_TARGET | 255u);
  if ((kind == ACT_ENTRY_ZERO || kind == ACT_ENTRY_SIGN) &&
      (desc & ACT_BRANCH) && !divides_in(desc))
    return kind;
  return 0;
}

SCALAR static inline bool read_check(uint32_t word, uint32_t desc) {
  return (word & ~ACT_ADDRESS_MASK) == (ACT_CHECK_READ | 1u) &&
         (desc & ~ACT_ADDRESS_MASK) == (ACT_TAG | ACT_BRANCH | 2);
}

SCALAR static inline bool neighbor_pair(uint32_t word, uint32_t desc) {
  return (word & ~ACT_ADDRESS_MASK) == (ACT_NEIGHBOR | 2u) &&
         (desc & ACT_BRANCH) && !divides_in(desc);
}

/* Both CMP inputs are reads. For a dense output the adjacent
 * input uses the store's address registers. Match either once. */
SCALAR static inline bool matches_read_address(uint32_t prior, uint32_t desc, uint32_t word) {
  if (!((prior ^ desc) & ACT_ADDRESS_MASK))
    return true;
  if ((prior ^ word) & ACT_ADDRESS_MASK)
    return false;
  return neighbor_pair(word, desc) ||
         ((desc & ACT_BRANCH) && !divides_in(desc) && two_compared_reads(word));
}

/* Restore the ordinary path tag. The recovered address belongs
 * only to the region sample, never to direct-address path tests. */
SCALAR static inline uint32_t path_encoding(uint32_t word, uint32_t *desc) {
  /* An adjacent load supplies a second address, never a target. */
  if (neighbor_pair(word, *desc))
    return 2;
  if (read_check(word, *desc))
    return ACT_LOOKUP | 1u;
  if (!recovered_index(word, *desc))
    return word;
  *desc = (*desc & ~ACT_ADDRESS_MASK) | ACT_NO_ADDRESS;
  return word & ACT_ENTRY_TARGET ? (word & ~ACT_FIRST_STREAM) | ACT_TARGET : word & 255;
}

SCALAR static inline uint64_t read_base(const thread_data_t *d, uint32_t desc) {
  unsigned base = (desc >> ACT_BASE) & 15, index = (desc >> ACT_INDEX) & 15;
  return sampled_reg(d, base) + (sampled_reg(d, index) << ((desc >> ACT_SCALE) & 3));
}

/* Remove target metadata before comparing observations with the
 * other loop and circuit checks. A long read count or divider can
 * also set this field. */
SCALAR static inline uint32_t path_reads(uint32_t word, uint32_t desc) {
  if ((desc & ACT_BRANCH) && (desc & 255) < ACT_BRANCH_WINDOW && !divides_in(desc)) {
    uint32_t kind = word & ~ACT_ADDRESS_MASK;
    if (kind >= ACT_TARGET && kind <= ACT_TARGET + 2)
      return word & 255;
    if (kind == ACT_TARGET_STORE)
      return ACT_LOOP_STORE;
  }
  return word;
}

/* Two consecutive short tests can fall through without a transfer.
 * Keep single-read and computed-address paths on their own checks. */
SCALAR static inline bool straight_check(uint32_t word, uint32_t desc) {
  unsigned kind = word & ~ACT_ADDRESS_MASK;
  if (kind != ACT_TARGET &&
      (kind != (ACT_TARGET | 2u) || (desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS))
    return false;
  return (desc & ACT_BRANCH) && (desc & 255) < ACT_BRANCH_WINDOW && !divides_in(desc);
}

SCALAR static inline bool direct_jump(uint32_t word) {
  return (word & ~255u) == ACT_DIRECT_JUMP || (word & ~255u) == ACT_BACK_JUMP;
}

/* Spread the measured transfer density across all members of the loop. */
SCALAR static void remember_paths(activity_state_t *s) {
  path_probe_t *p = &s->scan;
  if (p->visits < PATH_MIN)
    return;
  /* A direct conditional latch on each side also closes two
   * separate paths. For a plain one-read test with a known target,
   * a single latch suffices to measure the taken fraction. */
  bool scan = !p->jumped && p->visits == PATH_VISITS && forward_read(p->sites.head.word) &&
              p->sites.length[0] == 1;
  bool forward = scan && p->sites.length[1] <= 1 && !p->sites.path[0][0].word &&
                 (!p->sites.length[1] || !p->sites.path[1][0].word) && p->instructions <= 8 * p->visits;
  bool pair = scan && !p->flips && p->sites.path[0][0].word == 1;
  bool lookup = p->visits == PATH_VISITS && p->sites.head.word == (ACT_LOOKUP | 1) &&
                p->sites.length[0] == 1 && p->sites.length[1] == 1;
  if (!p->jumped && !forward && !pair && !lookup)
    return;
  /* One repeated leaf can be an unconditional call in a simple
   * counted loop. Require both arms before using a call as evidence. */
  if (!p->sites.length[1]) {
    for (unsigned i = 0; i < p->sites.length[0]; ++i)
      if (p->sites.path[0][i].word == ACT_CALL)
        return;
  }
  unsigned flips = repeated_path(s, forward || pair) ? 0 : p->flips;
  unsigned work = 4 * p->visits * branch_penalty(p->visits, flips);
  if (forward) {
    unsigned right = 0;
    for (unsigned mask = p->history; mask; mask &= mask - 1)
      ++right;
    for (unsigned arm = 0; arm < 2; ++arm)
      if (p->sites.length[arm] && (ptr_uint_t)p->sites.path[arm][0].pc -
          (ptr_uint_t)p->sites.head.pc == (p->sites.head.word >> ACT_BASE))
        work += 4 * (arm ? right : p->visits - right);
  }
  if (p->jumped) {
    work += ACT_TRANSFER_X4 * p->entries;
    /* A single jump back to the header need not mean the preceding
     * conditional was taken. Up to two direct reads can overlap the
     * transfers. Every completed pair has a taken jump. */
    const activity_site_t *to = p->sites.path[0];
    uint32_t head = p->sites.head.word;
    if (p->sites.length[0] == 1 && !p->sites.length[1] && direct_jump(to->word) &&
        (head != p->head_word || forward_read(head))) {
      ptr_uint_t target = (ptr_uint_t)p->sites.head.pc + (p->head_word >> ACT_BASE);
      if (head != p->head_word)
        target -= ACT_TARGET_BIAS;
      unsigned saved = (target != (ptr_uint_t)to->pc ? ACT_TRANSFER_X4 : 0) + 2 * (head & 255);
      work -= saved * p->visits;
    }
  }
  s->paths.pressure = (128 * work + p->instructions / 2) / p->instructions;
  s->paths.at = s->sum.blocks;
  s->paths.regular = !pair && !flips;
  s->paths.paired_reads = pair;
  s->paths.sites.head = p->sites.head;
  for (unsigned i = 0; i < 2; ++i) {
    s->paths.sites.length[i] = p->sites.length[i];
    /* The boundary saves only GPRs. Keep these few scalar stores
     * explicit: a variable-length struct copy can become a call to
     * libc memmove, outside the general-regs-only target. */
    volatile activity_site_t *path = s->paths.sites.path[i];
    for (unsigned j = 0; j < p->sites.length[i]; ++j) {
      const activity_site_t *site = &p->sites.path[i][j];
      path[j].pc = site->pc;
      path[j].desc = site->desc;
      path[j].word = site->word;
    }
  }
}

SCALAR static void start_path(path_probe_t *p, app_pc pc, uint32_t desc, uint32_t word) {
  p->head_word = word;
  p->sites.head = (activity_site_t){pc, desc, path_reads(word, desc)};
  p->sites.length[0] = p->sites.length[1] = 0;
  p->history = p->flips = p->instructions = p->entries = 0;
  p->visits = p->step = 0;
  p->latch = p->jumped = false;
  p->active = true;
}

/* One optional conditional latch per path. A direct jump or
 * direct call and return provides evidence even when the window
 * ends at an early exit. Only use completed traversals. */
SCALAR static void follow_path(thread_data_t *d, app_pc pc, uint32_t desc) {
  activity_state_t *s = &d->activity;
  path_probe_t *p = &s->scan;
  uint32_t encoded = path_encoding(boundary_reads(d), &desc);
  uint32_t word = path_reads(encoded, desc);
  p->active = false;
  bool after_call = p->step && p->sites.path[p->side][p->step - 1].word == ACT_CALL;
  if (pc == p->sites.head.pc) {
    if (after_call)
      return;
    if (!p->step || encoded != p->head_word || !matching_site(&p->sites.head, pc, desc, word))
      return;
    unsigned side = p->side;
    if (p->sites.length[side] && p->sites.length[side] != p->step)
      return;
    /* Verify a common step on each completed two-read traversal. */
    if (forward_read(word) && p->sites.path[0][0].word == 1) {
      if (p->step != 1 || side)
        return;
      uint64_t current = read_base(d, desc);
      if (p->visits && current - p->head_read != p->stride)
        return;
      p->head_read = current;
    }
    p->sites.length[side] = p->step;
    p->instructions += p->span + (desc & 255);
    p->entries += 1 + p->step;
    if (p->step > 1 || !p->latch)
      p->jumped = true;
    p->step = 0;
    p->latch = false;
    p->flips += (p->history & 1u) != side;
    p->history = (p->history << 1) | side;
    if (++p->visits == PATH_VISITS)
      remember_paths(s);
    else
      p->active = true;
    return;
  }
  /* A backward jump is evidence only on a one-step return to
   * this header. No other arms or intervening blocks may use it. */
  bool back = !(desc & ACT_BRANCH) && (word & ~255u) == ACT_BACK_JUMP;
  bool returning = (p->visits || p->step) &&
                   (p->sites.path[0][0].word & ~255u) == ACT_BACK_JUMP;
  if (back || returning || p->sites.head.word == 2 || p->sites.head.word == ACT_LOOP_STORE) {
    if (p->step || (desc & ACT_BRANCH) || !direct_jump(word) ||
        (p->head_word == p->sites.head.word && !forward_read(p->head_word)) ||
        (p->visits && pc != p->sites.path[0][0].pc))
      return;
  }
  /* A single path can pass through consecutive checks of a
   * loaded value. Stop extending it once both arms have run. */
  bool nested = (p->sites.head.word == 1 || forward_read(p->sites.head.word)) &&
                !p->flips && (desc & ACT_BRANCH) &&
                (!word || register_compute(word));
  if (p->latch && (!nested || p->step == PATH_LENGTH)) {
    remember_paths(s);
    return;
  }
  if (p->step == PATH_LENGTH || !desc || (desc & 255) >= ACT_BRANCH_WINDOW ||
      divides_in(desc) || ((desc >> ACT_EXCESS) & 127))
    return;
  if (after_call) {
    if ((desc & ACT_BRANCH) || word != (ACT_RETURN | 1))
      return;
  } else if (desc & ACT_BRANCH) {
    if (word == 1 && forward_read(p->sites.head.word)) {
      if ((ptr_uint_t)pc - (ptr_uint_t)p->sites.head.pc == (p->sites.head.word >> ACT_BASE) ||
          p->step || (desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS ||
          (p->visits && !matching_site(p->sites.path[0], pc, desc, word)))
        return;
      uint64_t current = read_base(d, desc);
      if (p->visits) {
        uint64_t step = current - p->latch_read;
        /* Equal addresses and a read from the previous latch can
         * carry store dependencies even with identical strides. */
        if (!step || stream_distance(step, 0) > 8 || p->head_read == current ||
            p->head_read == p->latch_read ||
            (p->visits > 1 && step != p->stride))
          return;
        p->stride = step;
      }
      p->latch_read = current;
    } else if (word && word != ACT_LATCH && !nested) {
      return;
    }
    p->latch = true;
  } else if (!direct_jump(word) && word != ACT_CALL) {
    return;
  }
  if (!p->step) {
    p->span = 0;
    p->side = p->sites.length[0] && pc != p->sites.path[0][0].pc;
  }
  unsigned n = p->sites.length[p->side];
  activity_site_t *site = &p->sites.path[p->side][p->step];
  if (n && (p->step >= n || !matching_site(site, pc, desc, word)))
    return;
  *site = (activity_site_t){pc, desc, word};
  p->span += desc & 255;
  ++p->step;
  p->active = true;
}

SCALAR static bool path_member(const branch_paths_t *sites, app_pc pc, uint32_t desc,
                               uint32_t word) {
  for (unsigned i = 0; i < 2; ++i)
    for (unsigned j = 0; j < sites->length[i]; ++j)
      if (matching_site(&sites->path[i][j], pc, desc, word))
        return true;
  return false;
}

/* For a loaded base plus a scaled index, compare the index motion at
 * entry even if the load will clobber its own address. Across a 32-bit
 * copy, take the shorter distance modulo 2^32 before scaling. Both sign
 * and zero extension preserve that lower bound. */
SCALAR static inline uint64_t index_distance(uint64_t now, uint64_t prev, unsigned code) {
  unsigned shift = code >> 5;
  if (code & STREAM_NARROW) {
    uint32_t step = (uint32_t)(now - prev);
    return (uint64_t)(step < 0u - step ? step : 0u - step) << shift;
  }
  return stream_distance(now << shift, prev << shift);
}

SCALAR static inline unsigned index_cycles(uint64_t delta) {
  return delta >= 4194304 ? 32 : delta >= 524288 ? 16 : delta >= 32768 ? 8 : 0;
}

SCALAR static unsigned index_pressure(thread_data_t *d, app_pc pc, uint32_t desc, uint32_t raw,
                                      unsigned code, unsigned count) {
  activity_state_t *s = &d->activity;
  uint64_t now = sampled_reg(d, code & 15);
  bool same = s->sum.blocks - s->index_at <= 8 && matching_site(&s->index_site, pc, desc, raw);
  /* For a pair the descriptor specifies the actual extension. Keep
   * byte offsets so boundary crossings agree with the page history.
   * A single narrow index carries only a modular lower bound. */
  bool modulo = divides_in(desc);
  bool paired = !modulo && (raw & ACT_TABLE) == ACT_EXIT;
  uint64_t step;
  if (modulo) {
    /* Use the shorter distance on the first residue ring. A site
     * match includes the scale and both input register numbers. */
    uint64_t divisor = sampled_reg(d, (raw >> ACT_INDEX) & 15);
    unsigned shift = (raw >> ACT_SCALE) & 3;
    if (raw & ACT_MOD32) {
      now = (uint32_t)now;
      divisor = (uint32_t)divisor;
    }
    if (!divisor || divisor > (UINT64_MAX >> shift))
      return 0;
    now %= divisor;
    same &= divisor == s->second_index;
    uint64_t prev = same ? s->index_value : now;
    uint64_t delta = now >= prev ? now - prev : prev - now;
    step = (delta < divisor - delta ? delta : divisor - delta) << shift;
    s->second_index = divisor;
  } else if (paired) {
    now = layer_offset(now, code, raw);
    step = stream_distance(now, s->index_value);
  } else
    step = index_distance(now, s->index_value, code);
  unsigned first = index_cycles(step);
  unsigned far = !!first;
  unsigned cycles = s->index_far & 1 ? first : 0;
  if (paired) {
    /* Both indices are available at entry. Test their motion
     * independently and charge a shared cache line only once. */
    uint64_t other = layer_offset(sampled_reg(d, (raw >> ACT_BASE) & 15), code, raw);
    unsigned second = index_cycles(stream_distance(other, s->second_index));
    if (second)
      far |= 2;
    if (s->index_far & 2) {
      if (stream_distance(now, other) >= 64)
        cycles += second;
      else if (second > cycles)
        cycles = second;
    }
    s->second_index = other;
  }
  s->index_site = (activity_site_t){pc, desc, raw};
  s->index_at = s->sum.blocks;
  s->index_value = now;
  s->index_far = same ? far : 0;
  return same ? (128 * 4 * cycles + count / 2) / count : 0;
}

/* Only credit a full circuit when two distinct conditional sites
 * each visit two non-self successors. The second copy supplies the
 * successor of the final site. A hash collision can only lose evidence. */
SCALAR static bool repeated_circuit(activity_tables_t *t, unsigned period, activity_state_t *s) {
  for (unsigned i = 0; i < BRANCH_SLOTS; ++i)
    t->member[i] = 0;
  activity_site_t *unstable = NULL;
  bool found = false;
  bool described = true;
  for (unsigned i = 0; i < period; ++i) {
    activity_site_t *a = t->circuit + i;
    if (!a->desc)
      described = false;
    unsigned index = branch_slot(a->pc);
    unsigned previous = t->member[index];
    if (previous && (a->desc & ACT_BRANCH) &&
        matching_site(&t->circuit[previous - 1], a->pc, a->desc, a->word)) {
      app_pc left = t->circuit[previous].pc;
      app_pc right = t->circuit[i + 1].pc;
      if (left != right && a->pc != left && a->pc != right) {
        if (unstable && unstable->pc != a->pc)
          found = true;
        unstable = a;
      }
    }
    t->member[index] = i + 1;
  }
  /* Four complete copies with no unknown transfers can establish
   * just one predictable branch. Preserve the ordinary entry cost
   * on every block. In particular, skip an indirect call. */
  if (s && !found && unstable && described && period <= CIRCUIT_LENGTH / 4) {
    unsigned j = t->member[branch_slot(unstable->pc)];
    unsigned desc = unstable->desc;
    if (j && matching_site(t->circuit + j - 1, unstable->pc, desc, unstable->word) &&
        (desc & 255) < ACT_BRANCH_WINDOW && !divides_in(desc) && !((desc >> ACT_EXCESS) & 127)) {
      s->candidate = *unstable;
      s->regular_branch = true;
    }
  }
  return found;
}

/* A loop with several paths need not replay its full instruction
 * sequence to predict an individual branch. Check a window of 32
 * visits for lags up to 16. Also check longer lags in a dense
 * trace with at least twenty comparisons per lag. Both successors
 * must be frequent in the initial window and neither may
 * be a self-edge. Require the same lag in two disjoint probes.
 * UINT64_MAX means the site is ineligible. Zero rules out all lags. */
SCALAR static uint64_t branch_periods(const activity_site_t *head, const activity_tables_t *t,
                                       unsigned *irregular) {
  app_pc first = NULL, second = NULL;
  uint64_t outcomes = 0;
  unsigned visits = 0, right = 0;
  for (unsigned i = 0; i < CIRCUIT_LENGTH / 2; ++i) {
    const activity_site_t *site = t->circuit + i;
    if (site->pc != head->pc)
      continue;
    app_pc to = t->circuit[i + 1].pc;
    if (to == site->pc || site->word != head->word || site->desc != head->desc)
      return UINT64_MAX;
    if (!first)
      first = to;
    else if (to != first && !second)
      second = to;
    else if (to != first && to != second)
      return UINT64_MAX;
    outcomes = (outcomes << 1) | (to != first);
    if (visits < 32)
      right += to != first;
    if (++visits == 64)
      break;
  }
  if (visits < 32 || right < 8 || right > 24)
    return UINT64_MAX;
  uint32_t initial = outcomes >> (visits - 32);
  uint64_t periods = 0;
  for (unsigned lag = 1; lag <= 16; ++lag) {
    /* Clear one disagreement, then test for at most one more. */
    uint32_t diff = (initial ^ (initial >> lag)) & (UINT32_MAX >> lag);
    diff &= diff - 1;
    if (diff & (diff - 1))
      continue;
    /* Later visits can disprove an early match. Across all pairs
     * keep at least the agreement of the shortest window (14/16). */
    unsigned pairs = visits - lag;
    uint64_t full = (outcomes ^ (outcomes >> lag)) & (UINT64_MAX >> (64 - pairs));
    for (unsigned i = 0; full && i < pairs / 8; ++i)
      full &= full - 1;
    if (!full)
      periods |= 1u << (lag - 1);
  }
  for (unsigned lag = 17; lag + 20 <= visits; ++lag) {
    unsigned pairs = visits - lag;
    uint64_t range = UINT64_MAX >> (64 - pairs);
    uint64_t past = outcomes >> lag;
    uint64_t diff = (outcomes ^ past) & range;
    for (unsigned i = 0; diff && i < pairs / 12; ++i)
      diff &= diff - 1;
    if (diff)
      continue;
    /* The middle of a long period may have no matching partner.
     * Require evidence for both successors among actual pairs,
     * even if the first 32 outcomes looked balanced. */
    uint64_t left = ~(outcomes | past) & range, right_pairs = outcomes & past;
    for (unsigned i = 1; i < pairs / 8; ++i) {
      left &= left - 1;
      right_pairs &= right_pairs - 1;
    }
    if (left && right_pairs)
      periods |= UINT64_C(1) << (lag - 1);
  }
  /* Prefer evidence of a regular pattern. Otherwise look for a short
   * direct read with at least 48 visits and neither a strong tendency
   * to alternate nor to stay on one arm. The trace sees intervening
   * outcomes that a pair of regular samples cannot observe. */
  if (irregular && !periods && visits >= 48 && (head->word & ~ACT_FIRST_STREAM) == 1 &&
      (head->desc & 255) < ACT_BRANCH_WINDOW &&
      !(head->desc & ((127u << ACT_EXCESS) | (3u << ACT_INDIRECT))) &&
      !divides_in(head->desc) && (head->desc & ACT_ADDRESS_MASK) != ACT_NO_ADDRESS) {
    uint64_t changes = (outcomes ^ (outcomes >> 1)) & (UINT64_MAX >> (65 - visits));
    unsigned flips = 0;
    for (; changes; changes &= changes - 1)
      ++flips;
    if (3 * flips >= visits - 1 && 3 * flips <= 2 * (visits - 1))
      *irregular = branch_penalty(visits, flips);
  }
  return periods;
}

/* The first 128 edges are complete once the shortest period exceeds
 * 128. The prefix search has finished, so its scratch space can
 * hold a link and visit count for each of the first 128 sites.
 * Separate sites which hash to the same bucket. In particular, a
 * second conditional may veto a regular pattern at the first. */
SCALAR static void check_branch_patterns(activity_state_t *s) {
  activity_tables_t *t = s->tables;
  s->regular_branch = false;
  activity_site_t *head = NULL;
  uint64_t periods = UINT64_MAX;
  unsigned irregular = 0;
  for (unsigned i = 0; i < BRANCH_SLOTS; ++i)
    t->member[i] = 0;
  for (unsigned i = 0; i < CIRCUIT_LENGTH / 2; ++i) {
    activity_site_t *a = t->circuit + i;
    if (!(a->desc & ACT_BRANCH))
      continue;
    unsigned slot = branch_slot(a->pc);
    uint8_t *links = t->prefix, *visits = links + CIRCUIT_LENGTH / 2;
    unsigned site = t->member[slot];
    while (site && t->circuit[site - 1].pc != a->pc)
      site = links[site - 1];
    if (!site) {
      links[i] = t->member[slot];
      visits[i] = 0;
      site = t->member[slot] = i + 1;
    }
    if (++visits[site - 1] != 32)
      continue;
    uint64_t mask = branch_periods(a, t, head ? NULL : &irregular);
    if (mask == UINT64_MAX)
      continue;
    if (!head)
      head = a;
    periods &= mask;
    if (!periods)
      break;
  }
  /* Another heavily visited conditional without a common lag makes
   * the route ambiguous. Keep the ordinary change allowance. */
  s->irregular_cycles = 0;
  if (head && (periods || irregular)) {
    if (matching_site(&s->candidate, head->pc, head->desc, head->word)) {
      s->regular_branch = (periods & s->candidate_periods) != 0;
      if (s->irregular_candidate)
        s->irregular_cycles = irregular;
    }
    s->candidate = *head;
  }
  s->irregular_candidate = irregular != 0;
  s->candidate_periods = head ? periods : 0;
}

/* For a guard with frequent transitions allow one disagreement
 * per twelve pairs. Keep a minimum of twenty comparisons even at
 * the longest lag. A biased branch needs an exact repetition. */
SCALAR static bool regular_guard(uint64_t seq, unsigned visits, unsigned changes) {
  if (visits < 32 || changes < 4)
    return false;
  unsigned valid = visits < 64 ? visits : 64;
  for (unsigned lag = 1; lag <= 32 && lag + 20 <= valid; ++lag) {
    unsigned pairs = valid - lag;
    uint64_t diff = (seq ^ (seq >> lag)) & (UINT64_MAX >> (64 - pairs));
    if (4 * changes >= visits) {
      for (unsigned i = 0; diff && i < pairs / 12; ++i)
        diff &= diff - 1;
    }
    if (!diff)
      return true;
  }
  return false;
}

/* Observe guards on one read with an entry or exit address, or two
 * adjacent reads with addresses hidden from both observations. A trace can
 * start mid-iteration, so a latch may have one extra visit.
 * The site offsets remain valid until we start the next trace. */
SCALAR static void guard_trace(activity_state_t *s, unsigned count) {
  struct guard_slot {
    app_pc first, last;
    unsigned visits, changes, adjacent;
    uint64_t outcomes;
  } stats[GUARD_SITES];
  const activity_site_t *sites = s->tables->circuit;
  unsigned used = 0, instructions = 0, header = GUARD_SITES, second = GUARD_SITES;
  bool stored = false;
  unsigned jumps = 0;
  for (unsigned i = 0; i + 1 < count; ++i) {
    const activity_site_t *a = sites + i;
    uint32_t desc = a->desc;
    /* Only the observed load may be in a longer block. */
    bool observed = (a->word == 1 && (desc & ACT_ADDRESS_MASK) != ACT_NO_ADDRESS) ||
                    computed_compare(a->word);
    if (!(desc & 255) || ((desc & 255) >= ACT_BRANCH_WINDOW && !observed) || divides_in(desc) ||
        ((desc >> ACT_EXCESS) & 127) || a->pc == a[1].pc)
      return;
    bool branch = (desc & ACT_BRANCH) != 0;
    stored |= branch && a->word == ACT_LOOP_STORE;
    jumps += !branch;
    if (branch ? a->word > 1 && !observed && !forward_read(a->word) && a->word != ACT_LOOP_STORE &&
                     !register_compute(a->word)
               : a->word != ACT_DIRECT_JUMP)
      return;
    unsigned k = 0;
    while (k < used && sites[s->guards[k]].pc != a->pc)
      ++k;
    if (k == used) {
      if (used == GUARD_SITES)
        return;
      if (observed || a->word == 1 || forward_read(a->word)) {
        if (second != GUARD_SITES)
          return;
        if (header == GUARD_SITES)
          header = k;
        else
          second = k;
      }
      s->guards[k] = i;
      stats[used++] = (struct guard_slot){0};
    } else if (!matching_site(sites + s->guards[k], a->pc, desc, a->word)) {
      return;
    }
    instructions += desc & 255;
    struct guard_slot *g = &stats[k];
    g->adjacent += a->word == 1 && a[1].word == 1;
    if (!g->visits)
      g->first = a[1].pc;
    else if (g->last != a[1].pc)
      ++g->changes;
    g->last = a[1].pc;
    g->outcomes = (g->outcomes << 1) | (g->last != g->first);
    ++g->visits;
  }
  if (header == GUARD_SITES)
    return;
  const activity_site_t *first = sites + s->guards[header];
  bool hidden = (first->desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS && !computed_compare(first->word);
  if (second != GUARD_SITES) {
    if (!hidden || (sites[s->guards[second]].desc & ACT_ADDRESS_MASK) != ACT_NO_ADDRESS ||
        stats[header].visits < PATH_MIN || stats[second].visits < PATH_MIN)
      return;
    /* Require one consistent order. Mixing A->B and B->A edges
     * can also add up to the observed visit count by chance. */
    unsigned a = stats[header].visits, b = stats[second].visits;
    unsigned pairs = a < b ? a : b;
    if (stats[header].adjacent < pairs && stats[second].adjacent < pairs)
      return;
    if (b > a)
      header = second;
  } else if (hidden || stored || stats[header].visits < PATH_MIN)
    return;
  /* Only the complete trace contributes a price. A candidate
   * keeps the remaining entries active until completion or abort. */
  if (count < CIRCUIT_LENGTH) {
    s->guard_sites = used;
    return;
  }
  /* For the paired path keep the read pressure already charged at
   * entry. Add transfers for the unconditional jumps only. */
  unsigned work = ACT_TRANSFER_X4 * (second == GUARD_SITES ? count - 1 : jumps);
  unsigned regular = 0;
  for (unsigned k = 0; k < used; ++k) {
    struct guard_slot *g = &stats[k];
    if (g->visits > stats[header].visits + 1)
      return;
    if (!g->changes)
      continue;
    if (regular_guard(g->outcomes, g->visits, g->changes))
      regular |= 1u << k;
    else if ((sites[s->guards[k]].desc & 255) < ACT_BRANCH_WINDOW)
      /* A long guard already contributes ordinary change samples
       * across its full length. It keeps the transfer term only. */
      work += 4 * g->visits * branch_penalty(g->visits, g->changes);
  }
  s->guard_pressure = (128 * work + instructions / 2) / instructions;
  s->guard_regular = regular;
  s->guard_sites = used;
}

/* A repeated fragment can predict branches in a longer traversal
 * even when no period fits the trace. Require several changing
 * conditional sites with indirect reads. Hash overlapping windows
 * of block offsets modulo 2^32, omitting page numbers for ASLR.
 * As in the path predictor, a tag collision can suggest reuse. */
SCALAR static bool recurring_fragments(activity_state_t *s) {
  activity_tables_t *t = s->tables;
  activity_site_t previous = s->fragment_head;
  s->fragment_head.pc = NULL;
  /* A pair of correlated forks may contribute only one independent
   * decision per four blocks. Short keys then repeat by chance. */
  enum { length = CIRCUIT_LENGTH / 2, span = length / 2 };
  unsigned indirect = 0;
  for (unsigned i = 0; i < length; ++i) {
    const activity_site_t *a = t->circuit + i;
    if (!(a->desc & ACT_BRANCH) || (a->desc & 255) >= ACT_BRANCH_WINDOW ||
        a->pc == a[1].pc || divides_in(a->desc) || ((a->desc >> ACT_EXCESS) & 127))
      return false;
    indirect += ((a->desc >> ACT_INDIRECT) & 3) != 0;
  }
  if (indirect < length / 8 || !repeated_circuit(t, length, NULL))
    return false;
  uint32_t sig = 0, power = 1;
  for (unsigned i = 0; i < span; ++i)
    power *= 65599;
  unsigned hits = 0;
  for (unsigned i = 0; i < length; ++i) {
    sig = sig * 65599 + ((ptr_uint_t)t->circuit[i].pc & 4095);
    if (i >= span)
      sig -= power * ((ptr_uint_t)t->circuit[i - span].pc & 4095);
    if (i + 1 < span)
      continue;
    uint32_t hash = sig * UINT32_C(0x9e3779b9);
    uint16_t *slot = &t->fragments[hash >> 21];
    uint16_t tag = hash | 1;
    hits += *slot == tag;
    *slot = tag;
  }
  /* Require one in four windows to match. Hysteresis down to
   * one in eight requires a recent match at the same site. */
  unsigned prev = t->member[branch_slot(previous.pc)];
  bool recent = previous.pc && prev && s->sum.blocks - s->fragment_at <= 2 * CIRCUIT_GAP &&
                matching_site(&t->circuit[prev - 1], previous.pc, previous.desc, previous.word);
  if ((recent ? 8 : 4) * hits < length - span + 1) {
    s->variable_fragment = true;
    return false;
  }
  /* A single overlapping trace can hit many adjacent windows even
   * on a long shuffled traversal. Wait for another observation of
   * the same route before consuming the match. */
  s->fragment_at = s->sum.blocks;
  s->fragment_head = t->circuit[0];
  return recent;
}

/* Find the shortest period online. As soon as the prefix requires
 * more than half the trace, no period can have two complete copies.
 * Keep sampling a candidate guard chain up to the original cap
 * to check individual outcomes even when the full path varies.
 * A repeating circuit requires all entries, including the final
 * partial copy, to agree on PC and both descriptors. */
SCALAR static void follow_circuit(thread_data_t *d, app_pc pc, unsigned desc) {
  activity_state_t *s = &d->activity;
  activity_tables_t *t = s->tables;
  unsigned i = s->circuit_next - 1;
  uint32_t encoded = path_encoding(boundary_reads(d), &desc);
  uint32_t word = path_reads(encoded, desc);
  t->circuit[i] = (activity_site_t){pc, desc, word};
  if (!i)
    s->trace_reg = 0;
  if (s->trace_reg || (word & (ACT_TABLE | ACT_FIRST_STREAM)) == (ACT_TABLE | ACT_LOOKUP))
    trace_index(d, pc, desc, word);
  unsigned matched = i ? t->prefix[i - 1] : 0;
  if (i) {
    while (matched && !matching_site(t->circuit + matched, pc, desc, word))
      matched = t->prefix[matched - 1];
    if (matching_site(t->circuit + matched, pc, desc, word))
      ++matched;
  }
  t->prefix[i] = matched;
  unsigned period = i + 1 - matched;
  if (i + 1 == CIRCUIT_LENGTH) {
    s->guard_sites = 0;
    guard_trace(s, i + 1);
  } else {
    if (period > CIRCUIT_LENGTH / 2 && !s->guard_sites)
      guard_trace(s, i + 1);
    if (period <= CIRCUIT_LENGTH / 2 || s->guard_sites) {
      ++s->circuit_next;
      return;
    }
  }
  if (period > CIRCUIT_LENGTH / 2) {
    check_branch_patterns(s);
    if (!s->guard_sites)
      s->repeating = recurring_fragments(s);
  } else {
    s->candidate_periods = 0;
    s->irregular_candidate = false;
    s->repeating = repeated_circuit(t, period, s);
  }
  s->circuit_next = 0;
}

SCALAR static bool circuit_member(activity_state_t *s, app_pc pc, uint32_t desc, uint32_t word) {
  if (!(s->repeating || s->variable_fragment) || s->sum.blocks - s->circuit_at > CIRCUIT_GAP)
    return false;
  unsigned index = s->tables->member[branch_slot(pc)];
  return index && matching_site(&s->tables->circuit[index - 1], pc, desc, word);
}

/* A sampled conditional block forces one more callback for its successor.
 * Only compare two observations of the same source PC in this thread.
 * Unrelated blocks may evict it, and skipped iterations do not contribute. */
/* A long jump can alternate between two hot nodes. Use line tags
 * biased by one so a row offset of zero has its own nonempty tag. */
SCALAR static unsigned link_cycles(activity_state_t *s) {
  link_probe_t *p = &s->link;
  uint64_t dist = stream_distance(p->target, p->origin);
  if (dist <= 64)
    return 0;
  uint64_t address = p->row_bytes ? p->origin : p->target;
  uint64_t line = (address >> 6) + 1;
  uint64_t first = p->recent[0], second = p->recent[1];
  if (line != first) {
    p->recent[1] = first;
    p->recent[0] = line;
  }
  bool cold = insert_region(s->tables->pointers, LINK_SETS, address);
  bool nearby = !insert_region(s->tables->nearby, NEAR_SETS, address);
  if (line == first || line == second)
    return 0;
  unsigned cost = dist >= 32768 ? 4 * index_cycles(dist) : dist >= 4096 ? 16 : 8;
  if (!cold) {
    unsigned cap = nearby || p->row_bytes ? 4 : 16;
    return cost < cap ? cost : cap;
  }
  /* Two distant allocations may each be small. Require movement
   * across the preceding threshold before using the longest tiers. */
  if (second && dist >= 524288) {
    uint64_t a = stream_distance(address, (first - 1) << 6);
    uint64_t b = stream_distance(address, (second - 1) << 6);
    uint64_t motion = a > b ? a : b;
    if (motion < 32768)
      return 32;
    if (motion < 524288)
      return 64;
  }
  return cost;
}

/* A succession of long jumps can visit the same columns of
 * adjacent rows. Group by signed byte hop. Two short advances
 * of the origin in the same direction suggest a dense traversal.
 * A collision can discard evidence but cannot supply a match. */
SCALAR static bool row_progress(activity_state_t *s, const activity_site_t *site) {
  link_probe_t *p = &s->link;
  uint64_t hop = p->origin - p->target;
  unsigned slot = hop * UINT64_C(0x9e3779b97f4a7c15) >> (64 - ROW_BITS);
  row_history_t *h = &s->tables->rows[slot];
  uint64_t age = s->sum.blocks - h->tick;
  uint64_t motion = stream_distance(p->origin, h->origin);
  unsigned direction = 0;
  if (age && age <= 256 && motion && motion <= 65536 && motion <= age * 4096 &&
      h->hop == hop && h->width == p->row_bytes &&
      matching_site(&h->site, site->pc, site->desc, site->word))
    direction = 1 + ((p->origin - h->origin) >> 63);
  bool dense = direction && direction == h->direction;
  h->site = *site;
  h->width = p->row_bytes;
  h->hop = hop;
  h->origin = p->origin;
  h->tick = s->sum.blocks;
  h->direction = direction;
  return dense;
}

SCALAR static inline bool fixed_row(uint32_t word) {
  return (word & (ACT_TABLE | ACT_FIRST_STREAM)) == ACT_FIXED_ROW;
}

SCALAR static inline uint64_t row_width(thread_data_t *d, uint32_t word) {
  if (fixed_row(word))
    return 1 + ((word >> ACT_INDEX) & 63);
  return sampled_reg(d, (word >> ACT_INDEX) & 15) << ((word >> ACT_SCALE) & 3);
}

/* A pointer test can reach the loaded node either directly or on the
 * next loop entry. For a computed row, require the row index to feed
 * the next address at this same site. No application memory is read. */
SCALAR static void follow_link(thread_data_t *d, app_pc pc, uint32_t desc, bool due) {
  activity_state_t *s = &d->activity;
  link_probe_t *p = &s->link;
  activity_site_t site = p->site;
  p->site.pc = NULL;
  if (!pc || invalid_thread_work(d) || d->restart_pc || !(desc & ACT_BRANCH))
    return;
  bool row = p->row_bytes != 0;
  unsigned reg = (site.word >> (row ? ACT_BASE : ACT_INDEX)) & 15;
  uint64_t next = sampled_reg(d, reg);
  uint32_t word = boundary_reads(d);
  if (!p->gap) {
    p->target = next;
    if (!p->target && !row)
      return;
  }
  uint32_t address = (reg << ACT_BASE) | (STREAM_NULL << ACT_INDEX);
  bool direct = !row && !p->gap && (word & 255) && matches_read_address(address, desc, word);
  if (!direct) {
    if (pc != site.pc) {
      if (!due && !p->gap) {
        p->site.pc = site.pc;
        p->gap = desc & 255;
        p->checked = false;
      } else if (!due && fixed_row(site.word) && !p->checked &&
                 desc == (ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2) &&
                 !path_reads(word, desc) && next == p->target) {
        /* A separate register check can guard the next iteration.
         * Keep at most one, with the original row still available. */
        p->site.pc = site.pc;
        p->gap += 2;
        p->checked = true;
      }
      return;
    }
    if (!matching_site(&site, pc, desc, word))
      return;
    if (row) {
      uint64_t width = row_width(d, word);
      /* Compare the full indices before scaling can drop high bits. */
      if (width != p->row_bytes || next != p->target)
        return;
      p->target *= width;
    } else if (sampled_reg(d, (desc >> ACT_BASE) & 15) != p->target)
      return;
  }
  unsigned n = site.desc & 255;
  unsigned loop = n + p->gap;
  /* A split, single-read recurrence has no self-loop excess. The
   * multiply, address generation and load take up to nine cycles
   * in the same four-wide model. Avoid stacking this on other reads. */
  unsigned cycles = row && !fixed_row(site.word) && p->gap && (site.word & 255) == 1 && loop < 36
                        ? (36 - loop + 2) / 4 : 0;
  unsigned delay = link_cycles(s);
  cycles += row && row_progress(s, &site) && delay > 4 ? 4 : delay;
  if (cycles)
    add_load_delay(s, cycles, n);
}

/* A sweep can wrap between samples. Require a run of repeated
 * addresses before extending the forwarding charge beyond the range
 * of the usual proximity check. */
enum { UPDATE_PAIRS = 20 };

/* After a sweep, three ordinary visits to the same word warrant
 * one adjacent check. Keep the longer window where a two-word
 * history already makes this coincidence likely. A confirmed
 * stationary chain needs no extra check. */
SCALAR static inline bool confirm_update(const activity_state_t *s) {
  return s->update_moved && s->update_still == 2 &&
         s->update_span < UPDATE_PAIRS && s->update_run < UPDATE_PAIRS;
}

/* Compare adjacent iterations on a subset of vector updates. An index
 * block can separate them. A pair that spans another sample, a restart,
 * a different update, or more than one short branch is inconclusive. */
SCALAR static void follow_update(thread_data_t *d, app_pc pc, uint32_t desc, bool due) {
  activity_state_t *s = &d->activity;
  if (!due && pc && !invalid_thread_work(d)) {
    uint32_t raw = boundary_reads(d);
    if (matching_site(&s->update, pc, desc, raw)) {
      uint64_t next = read_base(d, desc);
      if (s->update_at != next) {
        s->update_moved = true;
        s->update_still = s->update_run = 0;
        if (next != s->update_other) {
          s->update_other = next;
          s->update_span = 0;
        }
      } else {
        if (confirm_update(s))
          s->update_still = UPDATE_PAIRS;
        if (s->update_run < UPDATE_PAIRS)
          ++s->update_run;
      }
      s->update_wait = 0;
      return;
    }
    if (s->update_wait == 2 && pc != s->update.pc && (desc & ACT_BRANCH) &&
        (desc & 255) < ACT_BRANCH_WINDOW && !divides_in(desc) && path_reads(raw, desc) <= 1) {
      s->update_wait = 1;
      return;
    }
  }
  s->update_wait = s->update_span = s->update_run = s->update_still = 0;
  s->update_moved = false;
}

SCALAR static void observe_activity(thread_data_t *d, uint32_t desc, app_pc pc, bool due,
                                    unsigned count) {
  activity_state_t *s = &d->activity;
  app_pc last = s->pending;
  s->pending = NULL;
  if (!pc || invalid_thread_work(d) || d->restart_pc) {
    s->base_desc = 0;
    s->periodic_pending = false;
    stop_probe(&s->probe);
    return;
  }
  if (last && s->base_desc) {
    uint64_t value = s->pending_base;
    unsigned slot = branch_slot(last) % LINK_SETS;
    sparse_base_t *site = s->tables->distributed + slot;
    if (pc != last && read_base(d, s->base_desc) == value) {
      uint64_t distance = stream_distance(value, site->address);
      int direction = 0;
      if (site->pc == last && s->sum.blocks - site->tick <= HOP_AGE && distance >= 524288) {
        direction = (value - site->address) >> 63 ? -1 : 1;
        if (site->direction == -direction && s->base_cold)
          add_load_delay(s, distance >= 4194304 ? 128 : 64, s->base_desc & 255);
      }
      site->pc = last;
      site->address = value;
      site->tick = s->sum.blocks;
      site->direction = direction;
    } else
      site->pc = NULL;
  }
  s->base_desc = 0;
  if (last) {
    if (last == pc && !due) {
      s->sum.pressure_x128 += s->carried_pressure;
      s->sum.excess_x4 += s->carried_excess;
    }
    if (s->probe.pc == last && !s->probe.gap) {
      loop_history_t *h = divides_in(s->probe.desc) ? &s->division : branch_period(s, last);
      if (!due && pc != last) {
        /* A new exit starts the next comparison for a loop pair.
         * Keep its last complete result until we have new evidence. */
        if (last == h->pc && divides_in(s->probe.desc))
          h->pc = NULL;
        loop_exit(d, pc);
      } else if (!due && last == h->pc && desc == h->desc && boundary_reads(d) == h->word) {
        /* The sampled entry and the successor were both in this loop. */
        s->probe.checking = true;
        s->probe.gap = 1;
        s->probe.visits = 2;
      } else {
        stop_probe(&s->probe);
      }
    }
    if (s->jump_pressure && desc && !(desc & ACT_BRANCH) && (desc & 255) < ACT_BRANCH_WINDOW &&
        (boundary_reads(d) & ~255u) == ACT_DIRECT_JUMP) {
      s->sum.pressure_x128 += s->jump_pressure;
      if (s->successor_pressure > s->jump_room)
        s->successor_pressure = s->jump_room;
    }
    bool pair = false;
    if (s->exit_word == ACT_REMAINDER)
      finish_division(d, last);
    else if (s->exit_word)
      pair = finish_exit_address(d, last);
    unsigned i = branch_slot(last);
    branch_slot_t *slot = &s->tables->history[i];
    /* A conditional latch back to this same head is a two-block
     * loop. Preserve its transfer and arithmetic allowances. */
    uint32_t next = s->check_pending && slot->from == last && slot->to == pc
                        ? boundary_reads(d) : 0;
    ptr_uint_t gap = (ptr_uint_t)pc - (ptr_uint_t)last;
    bool again = (s->check_read == desc && read_check(next, desc) &&
                  gap != (next >> ACT_CHECK_BACK)) ||
                 (straight_check(next, desc) && gap + (next >> ACT_BASE) != ACT_TARGET_BIAS);
    if (!again)
      slot->checks = 0;
    else if (slot->checks < 16)
      ++slot->checks;
    s->check_pending = false;
    bool predictable = repeated_outcome(s, slot, last, pc);
    if (slot->index_reg)
      predictable |= indexed_outcome(s, slot, last, pc);
    if ((!s->lookup_active && !s->compare_pending) || slot->from != last || slot->to != pc)
      slot->streak = 0;
    else if (slot->streak < 16)
      ++slot->streak;
    if (slot->from == last) {
      ++s->sum.branch_pairs;
      if (slot->to != pc) {
        ++s->sum.changes;
        if (!due && last != pc && last != slot->to &&
            s->sum.blocks - s->circuit_at >= (s->circuit_wait ? s->circuit_wait : CIRCUIT_GAP) &&
            s->sum.changes - s->circuit_changes >= CIRCUIT_CHANGES) {
          if (s->sum.blocks - s->circuit_at > 2 * CIRCUIT_GAP) {
            s->candidate_periods = 0;
            s->irregular_candidate = false;
          }
          s->irregular_cycles = 0;
          s->regular_branch = false;
          s->circuit_at = s->sum.blocks;
          /* A trace can repeatedly land at the same point in an outer
           * loop even with jittered instruction samples. Keep the first
           * gate and the evidence lifetime. For each later start, vary
           * the minimum separation around one trace length in regular
           * samples. Reuse the existing phase without advancing it. */
          s->circuit_wait = CIRCUIT_LENGTH / 2 + (d->locality.phase >> 24);
          s->circuit_changes = s->sum.changes;
          s->guard_sites = 0;
          s->circuit_next = 1;
          s->repeating = false;
          s->variable_fragment = false;
        }
        if (s->periodic_pending || predictable)
          ++s->sum.periodic_changes;
        else if (s->compare_pending && last != pc && last != slot->to) {
          /* On two far moves the computed load already consumed its
           * address allowance. A changing outcome can expose another
           * wait. Keep the same taper as for a direct comparison. */
          unsigned n = s->deferred_count;
          if (pair) {
            add_load_delay(s, ACT_BRANCH_WINDOW - n, n);
          } else {
            unsigned extra = (128 * 4 * (ACT_BRANCH_WINDOW - n) + n / 2) / n;
            s->sum.pressure_x128 += s->successor_pressure < extra ? s->successor_pressure : extra;
          }
        } else if (!s->exit_word) {
          s->sum.pressure_x128 += s->successor_pressure;
          if (last == pc && s->stream_word)
            s->stream_room -= s->successor_pressure;
          /* Charge the changed exit first. An unchanged or periodic
           * outcome leaves the whole allowance for a guarded return. */
          if (s->probe.room) {
            unsigned left = s->probe.room - s->successor_pressure;
            if (s->probe.value > left)
              s->probe.value = left;
          }
        }
      }
    }
    s->compare_pending = false;
    s->periodic_pending = false;
    slot->from = last;
    slot->to = pc;
    s->exit_word = 0;
    s->successor_pressure = 0;
  }
  bool same = last == pc && s->stream_word && (desc & ACT_BRANCH);
  if (!due && !same)
    return;
  uint32_t entry_desc = desc;
  uint32_t input = boundary_reads(d);
  bool neighbor = neighbor_pair(input, desc);
  uint32_t encoded = path_encoding(input, &desc);
  uint32_t word = path_reads(encoded, desc);
  uint32_t raw = word;
  if (count < ACT_BRANCH_WINDOW && register_loop(word) && !divides_in(desc))
    word = 0;
  bool carried = count < ACT_BRANCH_WINDOW && word == ACT_CARRIED_READ;
  if (carried)
    word = 1;
  if (count <= 255 && !divides_in(desc) && (word & ~ACT_ADDRESS_MASK) == (ACT_EXIT_UPDATE | 1u))
    word = ACT_EXIT | (word & ACT_ADDRESS_MASK) | 1u;
  if (count <= 7 && !divides_in(desc) && forward_read(word))
    word = 1;
  bool fill = count <= 255 && (word & ~ACT_FIRST_STREAM) == ACT_FILL &&
              (word & ACT_FIRST_STREAM) && !divides_in(desc);
  if (fill)
    word &= ACT_FIRST_STREAM;
  unsigned split = 0;
  bool exchange = count == 5 && ((desc >> ACT_DIV) & 3) == 1;
  if (count <= 255 && (desc & ACT_BRANCH) && guarded_compute(word) &&
      (!divides_in(desc) || exchange)) {
    split = exchange ? PRESSURE_LIMIT : ((word >> ACT_DENSE_SHIFT) & 127) * ACT_DENSE_UNIT;
    word &= ~ACT_FIRST_STREAM;
  }
  bool indexable = count <= 255 && !divides_in(desc) && (word & ACT_DENSE_MASK) == ACT_LOOKUP;
  /* A pair uses the same pressure and one observation as a surviving
   * vector operand. Its subcode is not an index or shift count. */
  bool two_reads = indexable && two_compared_reads(word);
  if (two_reads)
    word = (word & ~(ACT_FIRST_STREAM | ACT_EXIT)) | ACT_LOOKUP;
  unsigned offset_code = indexable ? (word >> ACT_DENSE_SHIFT) & 127 : 0;
  bool next_pointer = indexable && (word & (ACT_TABLE | ACT_FIRST_STREAM)) == ACT_NEXT;
  bool next_row = indexable && (fixed_row(word) || (word & (ACT_TABLE | ACT_FIRST_STREAM)) == ACT_ROW);
  if (next_pointer || next_row) {
    word &= 255;
    offset_code = 0;
    indexable = false;
  }
  bool paired = indexable && (word & ACT_TABLE) == ACT_EXIT;
  bool vector = indexable && (word & ACT_TABLE) == ACT_COMPUTE;
  bool lookup = indexable && !offset_code && !vector;
  /* An identical low field in a dividing block is a divider cost. */
  uint32_t table_tag = indexable ? word & (ACT_TABLE | ACT_FIRST_STREAM) : 0;
  bool twin = table_tag == ACT_TWIN;
  bool indirect_cmp = table_tag == ACT_INDIRECT_CMP;
  bool traversal = indirect_cmp || table_tag == ACT_TRAVERSAL;
  bool scatter = indexable && scatter_sample(word);
  unsigned rotations = vector ? offset_code & 63 : scatter ? offset_code & 15 : 0;
  if (vector || twin || traversal || scatter)
    offset_code = 0;
  bool jump = count < ACT_BRANCH_WINDOW && direct_jump(word);
  if (count < ACT_BRANCH_WINDOW && (word == ACT_CALL || word == (ACT_RETURN | 1)))
    word &= 1;
  if (indexable)
    word &= ~ACT_FIRST_STREAM;
  if (jump)
    word &= 1;
  unsigned dense = 0;
  bool record = false, lookups = false;
  if (count <= 255 && divides_in(desc)) {
    unsigned shift = (word & ACT_DENSE_MASK) == ACT_DENSE ? 0 : 12;
    if ((!shift || (word & ACT_FIRST_STREAM)) &&
        ((word >> shift) & ACT_DENSE_MASK) == ACT_DENSE) {
      dense = ((word >> (ACT_DENSE_SHIFT + shift)) & 127) * ACT_DENSE_UNIT;
      record = shift && !dense;
      lookups = !shift && !dense;
      if (lookups) {
        unsigned origin = (word >> ACT_BASE) & 15;
        if (origin != STREAM_NULL)
          offset_code = origin;
        word &= 255;
      }
      word &= ~((uint32_t)ACT_FIRST_STREAM << shift);
      if (!shift && (word & ~ACT_DIV_BASE) == ACT_DIV_TAIL) {
        unsigned base = ((word & ACT_DIV_BASE) >> 20) * ACT_DENSE_UNIT;
        split = dense - base;
        dense = base;
        word = 0;
      }
    }
  } else if (count == 2 && word == ACT_LATCH) {
    word = 0;
  }
  bool update = count <= 255 && (word & ~(255u | ACT_SIMD_DEPTH)) == ACT_SIMD_UPDATE;
  bool store = count <= 255 && word == ACT_LOOP_STORE;
  bool special = count <= 255 && !(word & ACT_FIRST_STREAM);
  uint32_t late = (vector || (special && (word & ACT_EXIT))) ? word : 0;
  uint32_t compute = special && !late && (word & ACT_COMPUTE) ? word : 0;
  bool scaled = special && (word & ~255u) == ACT_SCALED_READ;
  if (special && (word == ACT_REMAINDER || word == ACT_DIV_INPUTS || word == ACT_DIV_INPUTS32)) {
    /* Long recurrences cannot be discharged by a small quotient. */
    if (!dense) {
      late = ACT_REMAINDER;
      s->input_pair = word != ACT_REMAINDER;
      if (s->input_pair) {
        /* Compute a/b == 1 without a divide, even when 2*b overflows.
         * Keep just the predicate until the block completes. */
        uint64_t a = sampled_reg(d, 0), b = sampled_reg(d, DR_REG_RDX - DR_REG_RAX);
        if (word == ACT_DIV_INPUTS32) {
          a = (uint32_t)a;
          b = (uint32_t)b;
        }
        s->input_pair_unit = a >= b && a - b < b;
      }
    }
    word = 0;
  }
  bool trip = count <= 255 && (word & ~(ACT_TRIP_RDX | ACT_TRIP_EARLY)) == ACT_TRIP;
  if (trip)
    word = 0;
  bool parity = special && (word & ~255u) == ACT_PARITY;
  if (store || update || late || compute || scaled || parity)
    word &= 255;
  if (same && pc == s->stream_pc && word == s->stream_word && count == s->stream_count)
    finish_stream(d);
  if (!due)
    return;
  ++s->sum.blocks;
  s->carried_pressure = 0;
  s->carried_excess = 0;
  if (next_row) {
    uint64_t width = row_width(d, raw);
    if (width) {
      s->link.site = (activity_site_t){pc, desc, raw};
      s->link.row_bytes = width;
      s->link.origin = sampled_reg(d, (raw >> ACT_BASE) & 15) * width;
      s->link.gap = 0;
    }
  }
  /* Instruction-spaced sampling sees long blocks more often. Normalize
   * one entry, two units per read and the loop excess by block length.
   * The real count was checked by charge_block_state(). The cap also
   * keeps this sum below the instructions limit at the shortest gap. */
  unsigned excess = (desc >> ACT_EXCESS) & 127;
  uint64_t loads = count <= 255 ? (word & 255) : word;
  if (is_write_pair(word, count))
    loads &= 3;
  else if (is_indexed_update(word, count))
    loads = 2;
  else if (count < ACT_COMPARE_BASES && (loads & ACT_COMPARE_BASES) &&
      (word & ACT_FIRST_STREAM) && (word >> 20)) {
    /* Both expressions have the same varying index and scale. The
     * two saved sums differ exactly when the invariant bases do. */
    if (stream_address(d, word >> 8) != stream_address(d, word >> 20))
      excess = word & 127;
    loads = 1;
  } else if (count < ACT_READ_PAIR && loads == (ACT_READ_PAIR | 2) &&
             (word & ACT_FIRST_STREAM) && (word >> 20)) {
    /* On a confirmed co-directional pair of short strides, the two
     * streams can overlap. Restore the real count on every other path. */
    loads = 2;
    if (pc == s->stream_pc && word == s->completed_stream && count == s->stream_count &&
        s->sum.blocks - s->stream_tick <= 8 && s->stream_step[0] &&
        s->stream_step[0] == s->stream_step[1] && stream_distance(s->stream_step[0], 0) <= 8)
      --loads;
  }
  /* A prior complete observation confirms a dense traversal.
   * Overlap the record reads and the residual divide window,
   * keeping the actual divide count and full loop recurrence. */
  bool streaming = record && pc == s->stream_pc && word == s->completed_stream &&
      count == s->stream_count && s->sum.blocks - s->stream_tick <= 8 &&
      s->stream_step[0] && stream_distance(s->stream_step[0], 0) <= 32;
  unsigned overlap = 0;
  bool recent = recent_loop(&s->division, pc, desc, raw, s->sum.blocks);
  loop_history_t *period = branch_period(s, pc);
  bool periodic = recent_loop(period, pc, desc, raw, s->sum.blocks);
  if (periodic && period == &s->restarted) {
    periodic = period->stable;
    if (period->overlap) {
      /* At most two independent recurrences in the same pair of
       * 160-instruction windows as the divider overlap calculation. */
      unsigned window = period->mean * count;
      unsigned spare = window >= 320 ? 0 : window > 160 ? 320 - window : 160;
      excess -= (excess * spare + 160) / 320;
    }
  }
  if (late == ACT_REMAINDER) {
    s->long_division = recent;
    if (!recent && s->quotient_pc == pc && s->quotient_run >= 2 &&
        count + excess > 4 * ACT_DIVIDE_CYCLES && !(d->locality.phase & 15)) {
      s->probe = (loop_probe_t){ .pc = pc, .desc = desc, .word = raw, .checking = true,
                                 .gap = 1, .visits = 1 };
    }
  }
  if (trip && recent)
    overlap = division_overlap(&s->division, count, &excess);
  bool defer = late == ACT_REMAINDER || select_sample(late);
  bool live_paths = s->paths.sites.head.pc && s->sum.blocks - s->paths.at <= 512 &&
                    count < ACT_BRANCH_WINDOW;
  bool overlap_read = live_paths && s->paths.paired_reads &&
                      matching_site(s->paths.sites.path[0], pc, desc, raw);
  /* A short repeated route can overlap the base transfer cost.
   * Keep every read, recurrence and divider term. */
  bool circuit = circuit_member(s, pc, desc, raw);
  bool cycle = circuit && s->repeating;
  unsigned entry = cycle && !defer && !divides_in(desc) && count < ACT_BRANCH_WINDOW ? 0 : 1;
  s->check_pending = false;
  s->check_read = encoded == (ACT_LOOKUP | 1u) && count == 2 &&
                  read_check(boundary_reads(d), desc) ? desc : 0;
  if (s->check_read || straight_check(encoded, desc)) {
    /* A memory comparison records its exact fall-through distance.
     * Other checks exclude taken edges and impossibly long gaps.
     * Keep the reads and all successor observations. */
    const branch_slot_t *h = &s->tables->history[branch_slot(pc)];
    ptr_uint_t gap = (ptr_uint_t)h->to - (ptr_uint_t)pc;
    bool straight = s->check_read ? gap == ((boundary_reads(d) >> ACT_BASE) & ACT_CHECK_SPAN)
                                  : gap <= 15 * count &&
                                    gap + ACT_TARGET_BIAS != (encoded >> ACT_BASE);
    s->check_pending = h->from == pc && gap && straight;
    if (s->check_pending && h->checks >= 16)
      entry = 0;
  }
  uint64_t numerator = UINT64_C(128) *
      (entry + (streaming || overlap_read ? 0 : 2 * loads) + (defer ? 0 : excess - overlap));
  uint64_t pressure = (numerator + count / 2) / count;
  unsigned extra_pressure = offset_code
      ? index_pressure(d, pc, desc, raw, offset_code, count) : dense;
  pressure += extra_pressure;
  if (rotations)
    pressure += (128 * 4 * rotations + count / 2) / count;
  if (compute)
    pressure += (compute & ACT_ADDRESS_MASK) >> ACT_BASE;
  live_paths &= !s->paths.paired_reads;
  bool guard = false;
  bool header = live_paths && matching_site(&s->paths.sites.head, pc, desc, raw);
  if (live_paths && (header || path_member(&s->paths.sites, pc, desc, raw))) {
    pressure += s->paths.pressure;
    if (jump)
      pressure += (128 * ((raw >> 1) & 127) + count / 2) / count;
  } else if (s->guard_sites && !s->circuit_next && s->sum.blocks - s->circuit_at <= CIRCUIT_GAP) {
    for (unsigned k = 0; k < s->guard_sites; ++k)
      if (matching_site(s->tables->circuit + s->guards[k], pc, desc, raw)) {
        pressure += s->guard_pressure;
        guard = true;
        periodic |= (s->guard_regular >> k) & 1;
        break;
      }
  }
  if (s->irregular_cycles && !guard && !live_paths && !cycle && !periodic &&
      s->sum.blocks - s->circuit_at <= CIRCUIT_GAP &&
      matching_site(&s->candidate, pc, desc, raw))
    pressure += (128 * 4 * s->irregular_cycles + count / 2) / count;
  if (update && (desc & ACT_ADDRESS_MASK) != ACT_NO_ADDRESS) {
    /* Track the last two distinct destinations. A third breaks the
     * evidence for two independent forwarding chains. */
    uint64_t value = read_base(d, desc);
    bool same_update = s->sum.blocks - s->update_tick <= 8 &&
                       matching_site(&s->update, pc, desc, raw);
    /* A sweep may become stationary. Check both consecutive
     * sample locations and an adjacent iteration in the same run. */
    if (!same_update || s->update_at != value)
      s->update_still = 0;
    else if (s->update_still < UPDATE_PAIRS)
      ++s->update_still;
    if (!same_update) {
      s->update_moved = false;
      s->update_run = s->update_span = 0;
      s->update_other = value;
    } else {
      if (value != s->update_at) {
        if (value != s->update_other)
          s->update_span = 0;
        s->update_other = s->update_at;
      }
      if (s->update_span < UPDATE_PAIRS)
        ++s->update_span;
    }
    unsigned bound = count + excess;
    unsigned depth = (raw & ACT_SIMD_DEPTH) >> ACT_SIMD_SHIFT;
    unsigned target = 0;
    if (s->update_run >= UPDATE_PAIRS || s->update_moved) {
      /* Allow the issue and read costs to overlap forwarding. A
       * changing destination can hide the latency entirely unless
       * we see just two words over a sustained interval. */
      unsigned work = 4 * (14 + depth);
      if (s->update_run < UPDATE_PAIRS && s->update_still < UPDATE_PAIRS)
        work = s->update_span >= UPDATE_PAIRS ? work / 2 : 0;
      if (work > 2 * loads)
        target = work - 2 * loads;
    } else if (same_update && stream_distance(value, s->update_at) <= 64) {
      target = (value == s->update_at && loads < 8 ? 56 - 2 * loads : 40) + 4 * depth;
    }
    if (bound < target)
      pressure += (128 * (target - bound) + count / 2) / count;
    s->update = (activity_site_t){pc, desc, raw};
    s->update_tick = s->sum.blocks;
    s->update_at = value;
    if ((desc & ACT_BRANCH) && !divides_in(desc) &&
        (!(d->locality.phase & 15) || confirm_update(s)))
      s->update_wait = 2;
  }
  if (carried) {
    /* A search can repeatedly fall through the conditional block
     * without ever following its self-edge. Keep the base work even
     * then. Reserve only the difference of rounded, capped costs. */
    unsigned full = (numerator + count / 2) / count;
    unsigned base = (numerator - 128 * excess + count / 2) / count;
    uint64_t without = pressure - (full - base);
    if (without < PRESSURE_LIMIT)
      s->carried_pressure = (pressure < PRESSURE_LIMIT ? pressure : PRESSURE_LIMIT) - without;
  }
  if (neighbor) {
    /* The other input is the ordinary read. The adjacent input
     * warms the row now being written. Account for its first visit
     * at the same rate as a second dense stream. */
    uint64_t value = read_base(d, desc);
    uint64_t output = read_base(d, input);
    observe_region(s, value, false);
    if ((output >> 12) != (value >> 12) &&
        touch_region(s->tables->tags, REGION_SETS, output, false, &s->sum.write_evictions))
      pressure += 256;
  }
  if (pressure > PRESSURE_LIMIT)
    pressure = PRESSURE_LIMIT;

  /* A recurring branch sequence may still wait for the address
   * feeding its comparison. In this case use the computed-address
   * allowance and a separate page history. */
  if (traversal) {
    bool matched = cycle && s->fragment_head.pc && s->fragment_at == s->circuit_at;
    late = matched ? late & ~ACT_COMPUTE : 0;
  }
  bool computed = (late & ACT_TABLE) == ACT_EXIT && !excess &&
                  (desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS;
  s->traversal = traversal && late;
  s->exit_divides = computed ? (desc >> ACT_DIV) & 3 : 0;
  s->exit_word = (paired || vector || twin || scatter) ? raw : late;
  s->successor_pressure = 0;
  if (late)
    s->deferred_count = count;
  if (defer) {
    s->successor_pressure = pressure;
    s->deferred_excess = excess;
  } else if (!scatter && (late & ACT_TABLE) == ACT_TABLE && loads >= 2 && loads <= count && !excess) {
    /* Reuse can hide one read. Divider and index motion contributions
     * can saturate either rounded total independently. */
    /* A strongly biased conditional can overlap multiple independent
     * visits to a short table. Keep the indirect count and only remove
     * the two ordinary read costs after a long run of equal outcomes.
     * The immediate successor must still confirm a local lookup. */
    branch_slot_t *slot = &s->tables->history[branch_slot(pc)];
    unsigned hidden = lookup && slot->from == pc && slot->streak >= 16 ? 4 : 2;
    unsigned reduced = (numerator - hidden * 128 + count / 2) / count + extra_pressure;
    if (reduced > PRESSURE_LIMIT)
      reduced = PRESSURE_LIMIT;
    s->successor_pressure = pressure - reduced;
    pressure = reduced;
  } else if (s->exit_divides || vector || paired) {
    s->successor_pressure = PRESSURE_LIMIT - pressure;
  } else if (late && !scatter) {
    /* A nominal 16 cycles, on the same four-wide scale as excess. */
    unsigned extra = (128 * 64 + count / 2) / count;
    unsigned room = PRESSURE_LIMIT - pressure;
    s->successor_pressure = extra < room ? extra : room;
  }
  s->sum.pressure_x128 += pressure - s->carried_pressure;
  unsigned base = (desc >> ACT_BASE) & 15, index = (desc >> ACT_INDEX) & 15;
  bool no_address = base == DR_REG_RSP - DR_REG_RAX && index == base;
  /* Only a change of successor spends this allowance. Use a fixed
   * twelve cycles for a short low-bit test. For an isolated direct
   * read or a variable branch on a confirmed indirect path, taper
   * the allowance as the block gets longer. Do not replace the
   * allowance for an address observation at the successor. */
  bool single = !(word >> 8) ||
                ((word & ACT_FIRST_STREAM) && !(word >> 20) && !divides_in(desc));
  bool variable = circuit && s->variable_fragment && !s->exit_word && count < ACT_BRANCH_WINDOW;
  bool bare = (desc & ACT_BRANCH) && count == 1 && !loads && !excess && !late;
  if (parity || variable || bare || ((desc & ACT_BRANCH) && !no_address && loads == 1 && !excess &&
                             count < ACT_BRANCH_WINDOW && !late && !update && single)) {
    unsigned cycles = parity ? 12 : ACT_BRANCH_WINDOW - count;
    unsigned extra = (128 * 4 * cycles + count / 2) / count;
    unsigned room = PRESSURE_LIMIT - pressure;
    s->successor_pressure = extra < room ? extra : room;
  }
  /* Keep this observation even without a matching trace. Do not
   * let it suppress the ordinary variable-branch allowance above. */
  if (indirect_cmp && !late) {
    s->exit_word = raw;
    s->deferred_count = count;
  }
  /* A full pressure budget must not suppress address observations. */
  if (count <= 255 && (word >> 8) && (desc & ACT_BRANCH)) {
    start_stream(d, pc, word, count, PRESSURE_LIMIT - pressure, fill);
    s->stream_needs_address = no_address;
  } else {
    s->stream_word = 0;
  }
  if (!desc)
    return;
  if (split && pressure < PRESSURE_LIMIT) {
    unsigned room = PRESSURE_LIMIT - pressure;
    s->probe.room = room;
    s->probe.pc = pc;
    s->probe.desc = desc;
    s->probe.word = raw;
    s->probe.value = split < room ? split : room;
    if (exchange && (desc & ACT_BRANCH))
      s->probe.divisor = exchange_value(d, raw, (raw >> ACT_DENSE_SHIFT) & 15);
    s->probe.gap = 1;
  }
  if (desc & ACT_BRANCH) {
    unsigned i = branch_slot(pc);
    bool loop = !divides_in(desc) && count < ACT_BRANCH_WINDOW &&
                s->tables->history[i].from == pc && s->tables->history[i].to == pc;
    if ((trip || loop) && !(d->locality.phase & 7)) {
      s->probe.pc = pc;
      s->probe.desc = desc;
      s->probe.word = raw;
      s->probe.first_visits = 0;
      s->probe.other = NULL;
    }
    if (!s->probe.pc && !excess && !divides_in(desc) && count < ACT_BRANCH_WINDOW &&
        ((loads <= 1 && !store) || encoded != raw) && !late && !compute &&
        !(word >> 8) && !(d->locality.phase & 15)) {
      if (s->paths.paired_reads && matching_site(&s->paths.sites.head, pc, desc, raw))
        s->paths.sites.head.pc = NULL;
      start_path(&s->scan, pc, desc, encoded);
    }
    /* The path term already includes a miss allowance. */
    s->compare_pending = !guard && computed_compare(raw) &&
                         count < ACT_BRANCH_WINDOW && !divides_in(desc);
    if (header || (guard && !computed_compare(raw)))
      s->successor_pressure = 0;
    s->periodic_pending = cycle || periodic || (header && s->paths.regular) ||
        (s->regular_branch && s->sum.blocks - s->circuit_at <= CIRCUIT_GAP &&
         matching_site(&s->candidate, pc, desc, raw));
    branch_slot_t *h = &s->tables->history[i];
    s->pending_reg = 0;
    s->jump_pressure = 0;
    if (h->from == pc && !divides_in(desc) && count < ACT_BRANCH_WINDOW && !excess) {
      if (h->index_reg && s->sum.blocks - h->indexed_at <= 2 * CIRCUIT_GAP) {
        s->pending_reg = h->index_reg;
        s->pending_index = (uint32_t)sampled_reg(d, h->index_reg - 1);
      }
      /* A predictable conditional can still transfer through a direct
       * jump. Charge both only if the successor confirms the jump,
       * sharing this sample's cap with the miss or lookup allowance. */
      if (!cycle && !guard && !header && !defer && (!late || lookup) &&
          (s->pending_reg || indexed_lookup(h, pc, desc, raw))) {
        unsigned jump_cost = (128 * 2 * ACT_TRANSFER_X4 + count / 2) / count;
        unsigned room = PRESSURE_LIMIT - pressure;
        s->jump_pressure = jump_cost < room ? jump_cost : room;
        s->jump_room = room - s->jump_pressure;
      }
    }
    s->lookup_active = lookup;
    if (!lookup) {
      const reg_t *slots = (const reg_t *)(d->raw_tls_base + raw_tls_offset);
      s->lookup_key = (uint32_t)slots[RAW_TLS_SAVED_RSP];
    }
    s->pending = pc;
  }
  /* A long block contains more targets even if it has just one DIV.
   * Bound the weight of a per-entry cost by the position of the target.
   * Pressure already includes the normalized recurrence for every sample.
   * Count its residual over one issue cycle. Start with four issue
   * cycles for divisions, reducing to two as excess reaches eight
   * quarter cycles. Avoid an eight-position jump at zero excess. */
  uint64_t before = d->instructions - count;
  uint64_t offset = d->locality.next > before ? d->locality.next - before : 0;
  /* Instruction sampling otherwise overweights a branch at the
   * end of a long recursive block. Keep the first observation,
   * self-loops and every deferred address or stream callback. */
  if (s->pending && raw <= 255 && offset >= ACT_BRANCH_WINDOW && !divides_in(desc)) {
    const branch_slot_t *h = &s->tables->history[branch_slot(pc)];
    if (h->from == pc && h->to != pc && h->nested)
      s->pending = NULL;
  }
  unsigned divide_window = excess >= 8 ? 8 : 16 - excess;
  if (offset < divide_window) {
    unsigned divides = (desc >> ACT_DIV) & 3;
    s->sum.divides += divides;
    if (streaming)
      s->sum.overlapped_divides += divides;
    else if (lookups && (raw & ACT_DIV_INDEPENDENT) &&
             count >= 4 * ACT_DIVIDE_INTERVAL * divides && offset < ACT_DIVIDE_INTERVAL)
      ++s->sum.overlapped_divides;
  }
  if (defer)
    s->deferred_window = offset < 4;
  else if (offset < 4) {
    if (carried)
      s->carried_excess = excess;
    else
      s->sum.excess_x4 += excess;
  }
  s->sum.indirect += (desc >> ACT_INDIRECT) & 3;
  if (neighbor)
    return;
  if (no_address) {
    if (entry_desc != desc) {
      uint64_t base_value = sampled_reg(d, (entry_desc >> ACT_BASE) & 15);
      uint32_t low = (uint32_t)sampled_reg(d, (entry_desc >> ACT_INDEX) & 15);
      bool sign = recovered_index(boundary_reads(d), entry_desc) == ACT_ENTRY_SIGN;
      uint64_t index_value = sign ? (uint64_t)(int64_t)(int32_t)low : low;
      observe_region(s, base_value + (index_value << ((entry_desc >> ACT_SCALE) & 3)), false);
    }
    return;
  }
  uint64_t value = read_base(d, desc);
  if (two_reads) {
    /* Either load can overwrite its own address register. */
    s->first_compare = read_base(d, raw);
    s->pending_base = value;
    return;
  }
  if (store) {
    /* Require two successive page insertions at the same store in
     * eight sample intervals. A hit interrupts the run. Keep this
     * separate from read addresses and both self-loop histories. */
    bool cold = insert_region(s->tables->stores, STRIDE_SETS, value);
    if (cold && pc == s->store_pc && s->sum.blocks - s->store_tick <= 8)
      s->sum.pressure_x128 += PRESSURE_LIMIT - pressure;
    s->store_pc = cold ? pc : NULL;
    s->store_tick = s->sum.blocks;
    return;
  }
  if (next_pointer) {
    s->link.site = (activity_site_t){pc, desc, raw};
    s->link.row_bytes = 0;
    s->link.origin = value;
    s->link.gap = 0;
  }
  if (lookup)
    s->lookup_key = (uint32_t)value;
  uint64_t prior_regions = s->sum.regions;
  observe_region(s, value, false);
  /* Only attribute a shared history insertion to a single read.
   * A self-edge or an advancing pointer can be a dense scan. */
  if (s->pending && (desc & ACT_BRANCH) && !excess && !divides_in(desc) &&
      !((desc >> ACT_INDIRECT) & 3) && raw == 1 && index == STREAM_NULL &&
      count && (desc & 255) == count) {
    s->base_desc = desc;
    s->pending_base = value;
    s->base_cold = s->sum.regions != prior_regions;
  }
  if (scaled) {
    /* The scaled lookup may overwrite its own address. Use the first
     * direct read as a proxy and require four successive long moves. */
    if (s->scaled_pc != pc || stream_distance(value, s->scaled_at) < 32768)
      s->scaled_run = 0;
    else if (s->scaled_run < 4)
      ++s->scaled_run;
    s->scaled_pc = pc;
    s->scaled_at = value;
    if (s->scaled_run >= 4) {
      unsigned extra = (128 * 64 + count / 2) / count;
      unsigned room = PRESSURE_LIMIT - pressure;
      s->sum.pressure_x128 += extra < room ? extra : room;
    }
  }
}

/* Bound the first visits in a chain independently of the region LRU.
 * The bucket depends only on the changing address component. */
SCALAR static bool first_chain_page(activity_tables_t *t, uint64_t address) {
  unsigned page = (address >> 12) & 4095;
  uint64_t bit = UINT64_C(1) << (page % 64);
  uint64_t *slot = &t->chain_pages[page / 64];
  bool first = !(*slot & bit);
  *slot |= bit;
  return first;
}

/* Hash just the page offset so relocating the executable cannot
 * change which sites compete. Two interleaved walks can keep both
 * histories even if the offsets collide. Forget idle histories. */
SCALAR static hop_window_t *recent_hops(activity_tables_t *t, app_pc pc, int tag,
                                        uint64_t index, uint64_t tick) {
  uint64_t hash = ((ptr_uint_t)pc & 4095) * UINT64_C(0x9e3779b97f4a7c15);
  hop_window_t *pair = t->hop[hash >> (64 - HOP_SET_BITS)];
  hop_window_t *w = pair;
  if (pair[0].pc != pc && (pair[1].pc == pc ||
      (pair[0].pc && (!pair[1].pc || pair[1].tick < pair[0].tick))))
    ++w;
  if (w->pc != pc || w->tag != tag || tick - w->tick > HOP_AGE) {
    w->pc = pc;
    w->tag = tag;
    w->origin = index;
    w->start = tick;
    w->span_16k = w->span_64k = w->span_256k = w->span_512k = w->span_1m = 0;
    w->span_8m = 1u << 4;
    w->prior_pair = false;
  }
  if (tick - w->tick > 8)
    w->prior_pair = false;
  w->tick = tick;
  return w;
}

/* Use the sampled register only while on the private boundary stack. A
 * fixed base and displacement cancel, so no application address is exposed
 * or dereferenced. Compare the byte distance on the 64-bit address ring. */
SCALAR static bool locality_sample(thread_data_t *d, int tag, app_pc pc, uint32_t desc) {
  locality_state_t *s = &d->locality;
  app_pc pending = s->pending_pc;
  s->pending_pc = NULL;
  if (d->restart_pc || invalid_thread_work(d))
    return false;
  if (pending && s->pending_tag > 0) {
    if (!pc)
      return false;
    /* Compare pointers at the same displacement. Use a longer
     * allowance for each of the two dependent reads as their
     * observed separation grows. Adjacent nodes add no delay. */
    unsigned word = s->pending_tag;
    uint64_t link = sampled_reg(d, (word >> ACT_BASE) & 15);
    uint64_t delta = stream_distance(link, s->pending_index);
    unsigned cycles = delta >= 16777216 ? 256 : delta >= 8388608 ? 128 :
                      delta >= 4194304 ? 32 : delta >= 524288 ? 16 :
                      delta >= 32768 ? 8 : delta > 64 ? 4 : 0;
    /* Large gaps alone are insufficient: two distant hot nodes
     * can be revisited indefinitely. Use a separate page history
     * and account for each newly seen end independently. */
    activity_tables_t *t = d->activity.tables;
    unsigned cold = insert_region(t->links, LINK_SETS, s->pending_index);
    cold += insert_region(t->links, LINK_SETS, link);
    add_load_delay(&d->activity, cycles * cold, word & 255);
    return false;
  }
  if (pending && pc && ((0u - (uint32_t)s->pending_tag) & LOCALITY_UNROLLED)) {
    /* The second read ran before the branch. Its index was saved in
     * this block, so even a loop exit with no further read completes
     * the first hop. Relocation, replay and signal transfers cancel it. */
    tag = s->pending_tag;
  } else if (tag >= 0) {
    if (!pending && pc && desc && !(desc & ACT_BRANCH)) {
      uint32_t word = boundary_reads(d);
      if ((word & ~(15u << ACT_BASE)) != (LOCALITY_LINK | 2))
        return false;
      /* Positive pending tags hold the second register and the
       * block length. Only one successor is needed, even at a call. */
      s->pending_pc = pc;
      s->pending_tag = (word & ~255u) | (desc & 255);
      s->pending_index = sampled_reg(d, (desc >> ACT_BASE) & 15);
      return true;
    }
    /* A one-trip loop can consume its last pointer just after the
     * branch. Require a read using the same entry base, index and scale.
     * Never extend the window beyond the immediate successor. */
    if (!pending || !pc || pc == pending || !desc || !(boundary_reads(d) & 255u))
      return false;
    uint32_t prev = 0u - (uint32_t)s->pending_tag;
    /* A narrowed successor can use the same register numbers
     * without consuming the full-width pointer from this chain. */
    uint32_t reads = boundary_reads(d);
    if (recovered_index(reads, desc) ||
        (prev & (LOCALITY_STACK | LOCALITY_PARALLEL)) ||
        !matches_read_address(prev, desc, reads))
      return false;
    tag = s->pending_tag;
  } else if (pending && (pc != pending || s->pending_tag != tag)) {
    /* A second same-chain entry can be shorter by precisely the
     * known prefix. Only the excess depends on having a direct back
     * edge to this entry. Keep the true PCs and instruction counts. */
    unsigned prefix = s->pending_prefix;
    uint32_t prev = 0u - (uint32_t)s->pending_tag;
    uint32_t now = 0u - (uint32_t)tag;
    unsigned skipped = (prefix >> 9) << LOCALITY_COUNT_SHIFT;
    if (!pc || !skipped || (ptr_uint_t)pc - (ptr_uint_t)pending != (prefix & 511) ||
        (now & 255) + skipped != (prev & 255) ||
        ((prev ^ now) & ~(255u | (127u << ACT_EXCESS))))
      return false;
  }
  uint32_t payload = 0u - (uint32_t)tag;
  bool scaled = (payload & LOCALITY_INDEX) != 0;
  unsigned reg = (payload >> (scaled ? ACT_INDEX : ACT_BASE)) & 15;
  if (!pending) {
    const reg_t *slots = (const reg_t *)(d->raw_tls_base + raw_tls_offset);
    unsigned prefix = slots[RAW_TLS_BOUNDARY_COUNT] >> 40;
    /* Never give the first hop extra weight for alignment alone. */
    if (prefix && d->locality.next < d->entry_base + (prefix >> 9))
      return false;
    s->pending_pc = pc;
    s->pending_tag = tag;
    s->pending_prefix = prefix;
    s->pending_index = sampled_reg(d, reg);
    return true;
  }
  /* A loop unrolled by an even factor can return to its starting index,
   * hiding all the intervening long hops. Use the first hop in that case. */
  uint64_t index = payload & LOCALITY_UNROLLED
                       ? ((reg_t *)(d->raw_tls_base + raw_tls_offset))[RAW_TLS_SECOND_INDEX]
                       : sampled_reg(d, reg);
  /* Only the index is scaled, even when the base is the chain. */
  unsigned shift = scaled ? (payload >> ACT_SCALE) & 3 : 0;
  uint64_t delta = (index - s->pending_index) << shift;
  bool far = delta > 64 && 0 - delta > 64;
  if (payload & LOCALITY_PARALLEL) {
    ++s->counts.parallel_pairs;
    s->counts.parallel_far += far;
  } else {
    ++s->counts.serial_pairs;
    s->counts.serial_far += far;
    /* A long traversal may stay within one small part of a large
     * allocation at a time. Track the largest range in the last eight
     * completed hops at this site, including near ones. Require four
     * observations after a reset before discounting a distant hop. */
    uint64_t distance = delta < 0 - delta ? delta : 0 - delta;
    uint64_t tick = d->activity.sum.blocks;
    activity_tables_t *t = d->activity.tables;
    hop_window_t *w = recent_hops(t, pending, s->pending_tag, s->pending_index, tick);
    w->span_16k = (w->span_16k << 1) | (distance >= 16384);
    w->span_64k = (w->span_64k << 1) | (distance >= 65536);
    w->span_256k = (w->span_256k << 1) | (distance >= 262144);
    w->span_512k = (w->span_512k << 1) | (distance >= 524288);
    w->span_1m = (w->span_1m << 1) | (distance >= 1048576);
    w->span_8m = (w->span_8m << 1) | (distance >= 8388608);
    /* A pair of hot nodes can be far apart. Compare both addresses
     * at the same instruction, in either order. Include the invariant
     * register so equal indices in different arrays do not alias.
     * At a direct back edge the displacement cancels, and the other
     * address register has not changed. */
    bool hot = false;
    bool reused = false;
    if (pending == pc && !(payload & (LOCALITY_UNROLLED | LOCALITY_STACK))) {
      uint64_t to = sampled_reg(d, (payload >> ACT_BASE) & 15) +
                    (sampled_reg(d, (payload >> ACT_INDEX) & 15) << ((payload >> ACT_SCALE) & 3));
      uint64_t from = to - delta;
      hot = w->prior_pair && ((w->prior_from == from && w->prior_to == to) ||
                              (w->prior_from == to && w->prior_to == from));
      /* Hash relative lines so relocating the array does not change
       * collisions. Require the complete source address before treating
       * a short rotation as local. A collision can only lose a hit. */
      uint64_t line = ((s->pending_index - w->origin) << shift) >> 6;
      unsigned slot = line * UINT64_C(0x9e3779b97f4a7c15) >> (64 - CHAIN_LINE_BITS);
      /* Two walks with the same shape produce identical relative
       * lines. Retain their histories without sharing reuse credit. */
      hop_line_t *pair = t->chain_lines[slot], *entry = pair;
      if ((pair[0].pc != pending || pair[0].source != from) &&
          ((pair[1].pc == pending && pair[1].source == from) || pair[1].tick < pair[0].tick))
        ++entry;
      if (entry->pc == pending && entry->source == from && entry->tick >= w->start) {
        hot |= tick - entry->tick <= 8;
        reused = tick - entry->tick <= HOP_AGE;
      }
      entry->pc = pending;
      entry->source = from;
      entry->tick = tick;
      w->prior_from = from;
      w->prior_to = to;
      w->prior_pair = true;
    } else {
      w->prior_pair = false;
    }
    if (far && !w->span_8m) {
      if (!w->span_16k) {
        ++d->activity.sum.bounded_hops;
      } else if (!(payload & LOCALITY_UNROLLED)) {
        /* One dependent load per block. Use an instruction-normalized
         * delay instead of multiplying by unrelated region insertions. */
        ++d->activity.sum.bounded_hops;
        if (!hot) {
          unsigned cycles = w->span_1m ? 64 : w->span_512k ? 48 : w->span_256k ? 32 :
                            w->span_64k ? 16 : 8;
          if (reused && cycles > 8)
            cycles = 8;
          add_load_delay(&d->activity, cycles, 1 + ((payload & 255) >> LOCALITY_COUNT_SHIFT));
        }
      }
    }
    /* A sparse chain can span more than the 16 MiB page history
     * before the region count captures its reach. Remember both
     * ends of every hop, including short hops and repeated pages. */
    unsigned cold = first_chain_page(d->activity.tables, s->pending_index << shift);
    cold += first_chain_page(d->activity.tables, index << shift);
    if (cold && delta >= 16777216 && 0 - delta >= 16777216)
      add_load_delay(&d->activity, 256 * cold, 1 + ((payload & 255) >> LOCALITY_COUNT_SHIFT));
  }
  return false;
}

/* Up to the next publication, an ordinary BB only clears the write checkpoint
 * and charges its count. REP disarms the window when a byte delta is due,
 * replay when instructions can roll back or restart. A syscall flush
 * publishes early and can only move the boundary later. */
SCALAR static void charge_boundary_state(thread_data_t *d, int count, app_pc first_pc) {
  /* Recover the actual count before any work, replay or clock accounting. */
  uint32_t desc = tls_live && ((unsigned)count >> 30) == 2 ? (unsigned)count : 0;
  if (desc)
    count = desc & 255;
  int tag = count;
  if (tag < 0 && tls_live) {
    uint32_t payload = 0u - (uint32_t)tag;
    count = 1 + (int)((payload & 255) >> LOCALITY_COUNT_SHIFT);
    desc = ACT_TAG | ACT_BRANCH | (unsigned)count | (payload & LOCALITY_OPS) |
           (payload & LOCALITY_STACK ? ACT_NO_ADDRESS : (payload >> ACT_BASE) << ACT_BASE);
  }
  if (d) {
    /* Raw TLS tested the countdown after subtracting this block. Return
     * its provisional charge so that only earlier work can be published.
     * charge_block_state handles this entry once, including any restart. */
    if (tls_live)
      store_live_room(d, live_room(d) + count);
    settle_live_count(d);
  }
  uint64_t base = d ? d->instructions : 0;
  d = charge_block_state(d, count, first_pc);
  if (!d)
    return;
  /* A flat live entry leaves its charge to this callback. Keep the count it
   * started from, so that relocation can undo exactly this charge. */
  d->entry_base = base;
  d->entry_room = ENTRY_ROOM_CHARGED;
  /* No application entry runs inside this callback. Set the deadline once. */
  if (d->restart_pc || d->instructions > UINT64_MAX - INT32_MAX - 2 * LIVE_WORK_BATCH)
    goto blocked;
  /* A target is a zero-based instruction position. Sampling the entry
   * after a crossing weights blocks by their predecessors' lengths. */
  bool sample = tls_live && d->instructions > d->locality.next;
  if (tls_live && d->activity.circuit_next) {
    if (sample || tag < 0 || !first_pc || invalid_thread_work(d)) {
      d->activity.guard_sites = 0;
      d->activity.circuit_next = 0;
      d->activity.candidate_periods = 0;
      d->activity.irregular_candidate = false;
    } else {
      follow_circuit(d, first_pc, desc);
    }
  }
  if (tls_live && d->activity.scan.active) {
    if (sample || tag < 0 || !first_pc || invalid_thread_work(d))
      d->activity.scan.active = false;
    else
      follow_path(d, first_pc, desc);
  }
  if (tls_live && d->activity.probe.gap) {
    if (sample || !first_pc || invalid_thread_work(d))
      stop_probe(&d->activity.probe);
    else
      follow_loop(d, first_pc, desc);
  }
  if (tls_live && d->activity.link.site.pc)
    follow_link(d, tag < 0 ? NULL : first_pc, desc, sample);
  if (tls_live && d->activity.update_wait)
    follow_update(d, first_pc, desc, sample);
  if (tls_live && (sample || d->activity.pending))
    observe_activity(d, desc, first_pc, sample, (unsigned)count);
  /* Keep the sampling cadence independent of whether syscall/REP work
   * published early. A forced second observation must not advance it. */
  if (tls_live && (sample || d->locality.pending_pc)) {
    bool follow = locality_sample(d, tag, first_pc, desc);
    if (sample) {
      /* A fixed period can sample just one phase of a periodic chain.
       * Vary the gap around a batch with a deterministic per-thread
       * xorshift32 stream. Keep the sample targets independent of publication. */
      /* Advance from the target. Rounding down to the containing block
       * on every step would sample more often in longer blocks. Consume
       * any additional targets in a single oversized block only once. */
      uint64_t next = d->locality.next < base ? base : d->locality.next;
      uint32_t x = d->locality.phase;
      do {
        if (x) {
          x ^= x << 13;
          x ^= x >> 17;
          x ^= x << 5;
          uint64_t gap = LIVE_WORK_BATCH - 512 + (x >> 22);
          if (d->locality.align_steps) {
            /* Leave a feasible gap for every remaining step. On the
             * final step, both constraints select the exact target. */
            unsigned left = --d->locality.align_steps;
            uint64_t span = d->locality.align_target - next;
            if (span >= (left + 1) * (LIVE_WORK_BATCH - 512) &&
                span <= (left + 1) * (LIVE_WORK_BATCH + 511)) {
              if (gap + left * (LIVE_WORK_BATCH + 511) < span)
                gap = span - left * (LIVE_WORK_BATCH + 511);
              if (gap + left * (LIVE_WORK_BATCH - 512) > span)
                gap = span - left * (LIVE_WORK_BATCH - 512);
              if (!left) {
                x = 1;
                /* Count the first trace's gaps from the same place as
                 * the aligned samples. A variable number of startup
                 * branch changes must not shift every later probe.
                 * Leave an established observation schedule alone. */
                if (!d->activity.circuit_wait) {
                  d->activity.circuit_at = d->activity.sum.blocks;
                  d->activity.circuit_changes = d->activity.sum.changes;
                }
              }
            } else {
              d->locality.align_steps = 0; /* A skipped target exhausted the slack. */
            }
          }
          next += gap;
        } else {
          x = 1;
          next += LIVE_WORK_BATCH;
        }
      } while (next < d->instructions);
      d->locality.phase = x;
      d->locality.next = next;
    }
    if (follow)
      goto blocked;
  }
  if (tls_live && (d->activity.pending || d->activity.probe.gap || d->activity.scan.active ||
                   d->activity.circuit_next || d->activity.update_wait || d->activity.link.site.pc))
    goto blocked;
  /* A permanently invalid thread can no longer publish. Other threads sharing
   * its page still publish their own deltas. Reserve room for the largest BB. */
  uint64_t until = tls_live ? d->locality.next + 1 : UINT64_MAX - INT32_MAX;
  if (live_work && !invalid_thread_work(d)) {
    if (d->published_instructions > d->instructions)
      goto blocked;
    /* TLS tests the room after subtraction. A block ending exactly
     * at the boundary cannot publish itself. Leave zero room so the
     * next positive charge publishes it at that entry. The non-TLS
     * entry tests before subtraction and keeps its original deadline. */
    uint64_t publish = d->published_instructions + LIVE_WORK_BATCH + (tls_live ? 1 : 0);
    if (publish < until)
      until = publish;
  }
  set_settled_deadline(d, until);
  return;
blocked:
  set_settled_deadline(d, 0);
}

static void charge_boundary(int count, app_pc first_pc) {
  charge_boundary_state(accounting_thread_data(), count, first_pc);
}

static opnd_t raw_slot(uint slot) {
  return opnd_create_far_base_disp(raw_tls_register, DR_REG_NULL, DR_REG_NULL, 0,
                                   (int)(raw_tls_offset + slot * sizeof(void *)), OPSZ_PTR);
}

static opnd_t raw_word_half(int offset) {
  opnd_t half = raw_slot(RAW_TLS_WRITE);
  opnd_set_disp(&half, opnd_get_disp(half) + offset);
  opnd_set_size(&half, OPSZ_4);
  return half;
}

static opnd_t state_field(size_t offset) {
  return opnd_create_base_disp(DR_REG_R11, DR_REG_NULL, 0, (int)offset, OPSZ_8);
}

#include "meter_protect.h"

/* MOV, MOVZX, LEA and these branches preserve all arithmetic flags. The
 * scratch registers are restored before the first application instruction.
 * Both guard paths precede the charge store and the final RCX restore, so
 * restore_state() can recognize partial entries by those two instructions. */
enum { FLAT_PREFIX = 1, FLAT_BODY = 2, FLAT_SUFFIX = 4, FLAT_ALL = 7 };

/* With live, the prefix leaves ECX zero unless live_room is negative, which
 * the caller branches on, and the body counts live_room down instead of
 * adding to instructions. */
static void emit_flat_parts(void *ctx, instrlist_t *bb, instr_t *where, int count, int parts,
                            bool live) {
  opnd_t value = opnd_create_reg(DR_REG_RCX), state = opnd_create_reg(DR_REG_R11);
  opnd_t low_reg = opnd_create_reg(DR_REG_ECX);
#define INSERT(i) \
  (where ? instrlist_meta_preinsert(bb, where, (i)) : instrlist_meta_append(bb, (i)))
  if (parts & FLAT_PREFIX) {
  INSERT(INSTR_CREATE_mov_st(ctx, raw_slot(RAW_TLS_SPILL_RCX), value));
  INSERT(INSTR_CREATE_mov_st(ctx, raw_slot(RAW_TLS_SPILL_R11), state));
  INSERT(INSTR_CREATE_mov_ld(ctx, state, raw_slot(RAW_TLS_STATE)));
  if (!live) {
  instr_t *wrapped = INSTR_CREATE_label(ctx), *checked = INSTR_CREATE_label(ctx);
  /* A block adds at most INT_MAX. On x86-64 its most significant byte
   * can increase by at most one, and goes from nonzero to zero only on wrap.
   * Check the completed entry before replacing its base. This keeps the new
   * charge reversible if restore_state() relocates this thread mid-entry. */
  INSERT(INSTR_CREATE_movzx(ctx, low_reg,
                            OPND_CREATE_MEM8(DR_REG_R11, offsetof(thread_data_t, entry_base) + 7)));
  INSERT(INSTR_CREATE_jecxz(ctx, opnd_create_instr(checked)));
  INSERT(INSTR_CREATE_movzx(ctx, low_reg,
                            OPND_CREATE_MEM8(DR_REG_R11, offsetof(thread_data_t, instructions) + 7)));
  INSERT(INSTR_CREATE_jecxz(ctx, opnd_create_instr(wrapped)));
  INSERT(INSTR_CREATE_jmp_short(ctx, opnd_create_instr(checked)));
  INSERT(wrapped);
  INSERT(INSTR_CREATE_mov_st(ctx, state_field(offsetof(thread_data_t, counter_overflows)),
                             OPND_CREATE_INT32(1)));
  INSERT(checked);
  } else {
    /* Either the boundary callback or the inline body charges this entry.
     * Save the countdown before taking either branch so relocation can undo
     * the charge even immediately after returning from the callback. The
     * callback and settle_live_count() check the count for overflow. */
    INSERT(INSTR_CREATE_mov_ld(ctx, value, state_field(offsetof(thread_data_t, live_room))));
    INSERT(INSTR_CREATE_mov_st(ctx, state_field(offsetof(thread_data_t, entry_room)), value));
    /* live_room is below 2^56 in magnitude, so its top byte is zero exactly
     * when it is non-negative and 0xff when it is negative. */
    INSERT(INSTR_CREATE_movzx(ctx, low_reg,
                              OPND_CREATE_MEM8(DR_REG_R11, offsetof(thread_data_t, live_room) + 7)));
  }
  }
  if (parts & FLAT_BODY) {
  if (live) {
    /* The countdown is the only counter a live entry updates. */
    INSERT(INSTR_CREATE_mov_ld(ctx, value, state_field(offsetof(thread_data_t, live_room))));
    INSERT(INSTR_CREATE_lea(ctx, value,
                            opnd_create_base_disp(DR_REG_RCX, DR_REG_NULL, 0, -count, OPSZ_lea)));
    INSERT(INSTR_CREATE_mov_st(ctx, state_field(offsetof(thread_data_t, live_room)), value));
  } else {
    INSERT(INSTR_CREATE_mov_ld(ctx, value, state_field(offsetof(thread_data_t, instructions))));
    INSERT(INSTR_CREATE_mov_st(ctx, state_field(offsetof(thread_data_t, entry_base)), value));
    INSERT(INSTR_CREATE_lea(ctx, value,
                            opnd_create_base_disp(DR_REG_RCX, DR_REG_NULL, 0, count, OPSZ_lea)));
    INSERT(INSTR_CREATE_mov_st(ctx, state_field(offsetof(thread_data_t, instructions)), value));
  }
  INSERT(INSTR_CREATE_mov_st(ctx, raw_slot(RAW_TLS_WRITE), OPND_CREATE_INT32(0)));
  }
  if (parts & FLAT_SUFFIX) {
  INSERT(INSTR_CREATE_mov_ld(ctx, state, raw_slot(RAW_TLS_SPILL_R11)));
  INSERT(INSTR_CREATE_mov_ld(ctx, value, raw_slot(RAW_TLS_SPILL_RCX)));
  }
#undef INSERT
}

static void emit_flat_charge(void *ctx, instrlist_t *bb, instr_t *where, int count) {
  emit_flat_parts(ctx, bb, where, count, FLAT_ALL, false);
}

/* With -latency_bound a flat entry also charges the block's bound, as
 * count_block_latency() does, after its count and after the write word is
 * cleared, with R11 holding the state and RCX free. It records the block's
 * count and bound for a replay of one of its writes, and saves the bound's
 * prior value in latency_entry_base, which restore_state() recognizes. A
 * bound above INT32_MAX (an unanalyzable block) charges nothing here; the
 * caller adds the error callback. Like the count's, a wrap is latched by the
 * next entry or by check_flat_counter(): a block adds at most INT32_MAX. imm
 * receives the two uses of the bound. */
enum { LATENCY_ADD, LATENCY_BLOCK_BOUND, LATENCY_IMMEDIATES };

static void emit_flat_latency(void *ctx, instrlist_t *bb, instr_t *where, int count,
                              uint32_t bound, instr_t **imm) {
  opnd_t value = opnd_create_reg(DR_REG_RCX), low_reg = opnd_create_reg(DR_REG_ECX);
#define INSERT(i) \
  (where ? instrlist_meta_preinsert(bb, where, (i)) : instrlist_meta_append(bb, (i)))
  instr_t *wrapped = INSTR_CREATE_label(ctx), *checked = INSTR_CREATE_label(ctx);
  INSERT(INSTR_CREATE_movzx(ctx, low_reg,
                            OPND_CREATE_MEM8(DR_REG_R11,
                                             offsetof(thread_data_t, latency_entry_base) + 7)));
  INSERT(INSTR_CREATE_jecxz(ctx, opnd_create_instr(checked)));
  INSERT(INSTR_CREATE_movzx(ctx, low_reg,
                            OPND_CREATE_MEM8(DR_REG_R11,
                                             offsetof(thread_data_t, latency_bound_x16) + 7)));
  INSERT(INSTR_CREATE_jecxz(ctx, opnd_create_instr(wrapped)));
  INSERT(INSTR_CREATE_jmp_short(ctx, opnd_create_instr(checked)));
  INSERT(wrapped);
  INSERT(INSTR_CREATE_mov_st(ctx, state_field(offsetof(thread_data_t, counter_overflows)),
                             OPND_CREATE_INT32(1)));
  INSERT(checked);
  if (bound <= INT32_MAX) {
    INSERT(INSTR_CREATE_mov_ld(ctx, value, state_field(offsetof(thread_data_t, latency_bound_x16))));
    INSERT(INSTR_CREATE_mov_st(ctx, state_field(offsetof(thread_data_t, latency_entry_base)),
                               value));
    instr_t *add = INSTR_CREATE_lea(
        ctx, value, opnd_create_base_disp(DR_REG_RCX, DR_REG_NULL, 0, (int)bound, OPSZ_lea));
    INSERT(add);
    if (imm)
      imm[LATENCY_ADD] = add;
    INSERT(INSTR_CREATE_mov_st(ctx, state_field(offsetof(thread_data_t, latency_bound_x16)),
                               value));
  }
  INSERT(INSTR_CREATE_mov_st(ctx,
                             OPND_CREATE_MEM32(DR_REG_R11, offsetof(thread_data_t, block_instructions)),
                             OPND_CREATE_INT32(count)));
  instr_t *block_bound = INSTR_CREATE_mov_st(
      ctx, OPND_CREATE_MEM32(DR_REG_R11, offsetof(thread_data_t, block_bound_x16)),
      OPND_CREATE_INT32((int)bound));
  INSERT(block_bound);
  if (imm)
    imm[LATENCY_BLOCK_BOUND] = block_bound;
#undef INSERT
}

static void emit_flat_latency_entry(void *ctx, instrlist_t *bb, instr_t *where, int count,
                                    uint32_t bound, instr_t **imm) {
  emit_flat_parts(ctx, bb, where, count, FLAT_PREFIX | FLAT_BODY, false);
  emit_flat_latency(ctx, bb, where, count, bound, imm);
  emit_flat_parts(ctx, bb, where, count, FLAT_SUFFIX, false);
}

/* The runtime re-encodes every meta instruction of each new block, which
 * dominates block building for interpreters and generated code. These
 * sequences depend only on the block size or on a write's immediates, so they
 * are encoded once and inserted as one raw copy. A valid opcode and an empty
 * operand list keep the runtime from decoding the bundle; restore_state()
 * decodes the code cache itself. */
enum { FLAT_ENTRY_CACHE = 1024, SEQUENCE_BYTES = 256 };
typedef struct {
  uint length;
  byte bytes[SEQUENCE_BYTES];
} encoded_sequence_t;
static encoded_sequence_t *flat_entries[FLAT_ENTRY_CACHE + 1];

static uint encode_sequence(void *ctx, instrlist_t *ilist, byte *buf) {
  byte *end = instrlist_encode(ctx, ilist, buf, true);
  if (!end || end - buf > SEQUENCE_BYTES)
    fail("cannot pre-encode instrumentation");
  return (uint)(end - buf);
}

static byte *insert_bundle(void *ctx, instrlist_t *bb, instr_t *where, const byte *bytes,
                           uint length) {
  instr_t *bundle = instr_build_bits(ctx, OP_mov_st, length);
  instr_set_raw_bytes(bundle, (byte *)bytes, length);
  /* No operands: mangling's RIP-relative scan must not decode the bundle,
   * which would cut its raw bits down to the first instruction. */
  instr_set_operands_valid(bundle, true);
  instrlist_meta_preinsert(bb, where, bundle);
  return instr_get_raw_bits(bundle);
}

/* Every patch covers the last field of its instruction. TLS entries
 * can start with an 8-bit debit. All other patches are 32 bits. */
enum { TEMPLATE_IMMEDIATES = 5 };
typedef struct {
  encoded_sequence_t code;
  uint immediates, immediate[TEMPLATE_IMMEDIATES];
  bool byte_first;
} patched_template_t;

static patched_template_t *publish_template(void *ctx, patched_template_t **slot,
                                            instrlist_t *ilist, instr_t *const *imm,
                                            uint immediates, bool byte_first, const char *failure) {
  if (immediates > TEMPLATE_IMMEDIATES)
    fail(failure);
  patched_template_t *fresh = dr_global_alloc(sizeof(*fresh));
  fresh->code.length = encode_sequence(ctx, ilist, fresh->code.bytes);
  fresh->immediates = immediates;
  fresh->byte_first = byte_first;
  uint offset = 0, index = 0;
  for (instr_t *in = instrlist_first(ilist); in; in = instr_get_next(in)) {
    offset += instr_length(ctx, in);
    if (index < immediates && in == imm[index]) {
      uint width = byte_first && !index ? 1 : 4;
      if (offset < width)
        fail(failure);
      fresh->immediate[index++] = offset - width;
    }
  }
  instrlist_clear_and_destroy(ctx, ilist);
  if (index != immediates || offset != fresh->code.length)
    fail(failure);
  patched_template_t *t = NULL;
  if (__atomic_compare_exchange_n(slot, &t, fresh, false, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE))
    return fresh;
  dr_global_free(fresh, sizeof(*fresh));
  return t;
}

static void insert_patched(void *ctx, instrlist_t *bb, instr_t *where,
                           const patched_template_t *t, const uint32_t *value, uint values) {
  if (values != t->immediates)
    fail("patched template does not match its immediates");
  /* instr_build_bits allocates private storage. Patch this copy in
   * place, leaving the published template immutable. */
  byte *code = insert_bundle(ctx, bb, where, t->code.bytes, t->code.length);
  uint i = 0;
  if (t->byte_first) {
    code[t->immediate[0]] = (byte)value[0];
    i = 1;
  }
  for (; i < values; ++i)
    memcpy(code + t->immediate[i], &value[i], sizeof(value[i]));
}

static encoded_sequence_t *cached_flat_parts(void *ctx, encoded_sequence_t **slot, int count,
                                             int parts, bool live) {
  encoded_sequence_t *entry = __atomic_load_n(slot, __ATOMIC_ACQUIRE);
  if (entry)
    return entry;
  encoded_sequence_t *fresh = dr_global_alloc(sizeof(*fresh));
  instrlist_t *ilist = instrlist_create(ctx);
  emit_flat_parts(ctx, ilist, NULL, count, parts, live);
  fresh->length = encode_sequence(ctx, ilist, fresh->bytes);
  instrlist_clear_and_destroy(ctx, ilist);
  if (__atomic_compare_exchange_n(slot, &entry, fresh, false, __ATOMIC_ACQ_REL,
                                  __ATOMIC_ACQUIRE))
    return fresh;
  dr_global_free(fresh, sizeof(*fresh));
  return entry;
}

static void insert_flat_charge(void *ctx, instrlist_t *bb, instr_t *where, int count) {
  if (count <= 0 || count > FLAT_ENTRY_CACHE) {
    emit_flat_charge(ctx, bb, where, count);
    return;
  }
  encoded_sequence_t *entry = cached_flat_parts(ctx, &flat_entries[count], count, FLAT_ALL,
                                                false);
  insert_bundle(ctx, bb, where, entry->bytes, entry->length);
}

/* After an unanalyzable block's flat entry, as count_block_latency() does
 * for a bound it cannot charge. */
static void unanalyzable_block_entry(void) {
  thread_data_t *d = thread_state(dr_get_current_drcontext());
  if (!d)
    fail("latency bound without valid thread state");
  counter_error(&d->latency_error);
}

static void insert_unanalyzable_call(void *ctx, instrlist_t *bb, instr_t *where) {
  dr_insert_clean_call(ctx, bb, where, (void *)unanalyzable_block_entry, false, 0);
}

/* One encoded latency entry per block size, with the bound patched. The
 * placeholder keeps the bound's displacement 32 bits wide. */
static patched_template_t *flat_latency_entries[FLAT_ENTRY_CACHE + 1];

static void insert_flat_latency_charge(void *ctx, instrlist_t *bb, instr_t *where, int count,
                                       uint32_t bound) {
  if (count <= 0 || count > FLAT_ENTRY_CACHE || bound > INT32_MAX) {
    emit_flat_latency_entry(ctx, bb, where, count, bound, NULL);
    if (bound > INT32_MAX)
      insert_unanalyzable_call(ctx, bb, where);
    return;
  }
  const patched_template_t *t = __atomic_load_n(&flat_latency_entries[count], __ATOMIC_ACQUIRE);
  if (!t) {
    instrlist_t *ilist = instrlist_create(ctx);
    instr_t *imm[LATENCY_IMMEDIATES];
    emit_flat_latency_entry(ctx, ilist, NULL, count, INT32_MAX, imm);
    t = publish_template(ctx, &flat_latency_entries[count], ilist, imm, LATENCY_IMMEDIATES, false,
                         "cannot lay out the latency entry");
  }
  const uint32_t value[LATENCY_IMMEDIATES] = {bound, bound};
  insert_patched(ctx, bb, where, t, value, LATENCY_IMMEDIATES);
}

/* The runtime encodes every inserted instruction when it builds a block, so
 * live entries share one routine that makes the boundary callback. An entry
 * stores the arguments through R11 and the address to resume at in RCX, and
 * jumps through the thread's boundary_routine.
 *
 * The routine is this client's own context switch, not a runtime clean call.
 * The callback reads and writes only this thread's accounting state, so the
 * switch keeps what the C calling convention lets it change and nothing more:
 * the flags and the nine caller-saved general registers. charge_boundary_state()
 * and everything it calls are compiled for the general registers only (SCALAR),
 * so vector and x87 state is never touched and needs no save. The application's
 * stack may be invalid or hold a red zone, so the callback runs on a private
 * per-thread stack, with the flags cleared as a C function expects (direction
 * and alignment-check included).
 *
 * The routine is client memory outside the code cache: like a callback, the
 * runtime defers asynchronous signals that arrive there and does not translate
 * a thread stopped there. */
static byte *boundary_routine;

static void emit_boundary_routine(void *ctx, instrlist_t *ilist) {
  static const reg_id_t saved[] = {DR_REG_RAX, DR_REG_RCX, DR_REG_RDX, DR_REG_RSI, DR_REG_RDI,
                                   DR_REG_R8,  DR_REG_R9,  DR_REG_R10, DR_REG_R11};
  enum { SAVED = sizeof(saved) / sizeof(saved[0]) };
  /* With the flags that is ten pushes from a 16-byte aligned top, which leaves
   * the stack aligned at the call. */
  _Static_assert((SAVED + 1) % 2 == 0, "the boundary callback needs an aligned stack");
#define APPEND(i) instrlist_meta_append(ilist, (i))
#define FIELD(field) OPND_CREATE_MEMPTR(DR_REG_R11, offsetof(thread_data_t, field))
  APPEND(INSTR_CREATE_mov_st(ctx, FIELD(boundary_rsp), opnd_create_reg(DR_REG_RSP)));
  APPEND(INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RSP), FIELD(boundary_stack_top)));
  APPEND(INSTR_CREATE_pushf(ctx));
  APPEND(INSTR_CREATE_push_imm(ctx, OPND_CREATE_INT8(0)));
  APPEND(INSTR_CREATE_popf(ctx));
  for (int i = 0; i < SAVED; ++i)
    APPEND(INSTR_CREATE_push(ctx, opnd_create_reg(saved[i])));
  APPEND(XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_RDI), opnd_create_reg(DR_REG_R11)));
  APPEND(INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_ESI),
                             OPND_CREATE_MEM32(DR_REG_R11, offsetof(thread_data_t, boundary_count))));
  APPEND(INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RDX), FIELD(boundary_pc)));
  APPEND(INSTR_CREATE_mov_imm(ctx, opnd_create_reg(DR_REG_RAX),
                              OPND_CREATE_INTPTR((ptr_int_t)(void *)charge_boundary_state)));
  APPEND(INSTR_CREATE_call_ind(ctx, opnd_create_reg(DR_REG_RAX)));
  for (int i = SAVED - 1; i >= 0; --i)
    APPEND(INSTR_CREATE_pop(ctx, opnd_create_reg(saved[i])));
  APPEND(INSTR_CREATE_popf(ctx));
  APPEND(INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RSP), FIELD(boundary_rsp)));
  APPEND(INSTR_CREATE_jmp_ind(ctx, opnd_create_reg(DR_REG_RCX)));
#undef FIELD
#undef APPEND
}

/* The tls_live routine keeps its arguments and saved state in raw TLS. It
 * enters with the application's RCX spilled and RCX holding the end of the
 * entry, and leaves with every register restored, directly at that end: the
 * application code of the block. Its fragment therefore holds no code that
 * runs after a callback charge (see restore_state()). */
static void emit_tls_boundary_routine(void *ctx, instrlist_t *ilist) {
  static const reg_id_t saved[] = {DR_REG_RAX, DR_REG_RCX, DR_REG_RDX, DR_REG_RSI, DR_REG_RDI,
                                   DR_REG_R8,  DR_REG_R9,  DR_REG_R10, DR_REG_R11,
                                   DR_REG_RBX, DR_REG_RBP, DR_REG_R12, DR_REG_R13, DR_REG_R14, DR_REG_R15};
  enum { SAVED = sizeof(saved) / sizeof(saved[0]) };
  _Static_assert((SAVED + 1) % 2 == 0, "the boundary callback needs an aligned stack");
#define APPEND(i) instrlist_meta_append(ilist, (i))
  APPEND(INSTR_CREATE_mov_st(ctx, raw_slot(RAW_TLS_RESUME), opnd_create_reg(DR_REG_RCX)));
  APPEND(INSTR_CREATE_mov_st(ctx, raw_slot(RAW_TLS_SAVED_RSP), opnd_create_reg(DR_REG_RSP)));
  APPEND(INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RSP), raw_slot(RAW_TLS_STACK_TOP)));
  APPEND(INSTR_CREATE_pushf(ctx));
  APPEND(INSTR_CREATE_push_imm(ctx, OPND_CREATE_INT8(0)));
  APPEND(INSTR_CREATE_popf(ctx));
  for (int i = 0; i < SAVED; ++i)
    APPEND(INSTR_CREATE_push(ctx, opnd_create_reg(saved[i])));
  APPEND(INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RDI), raw_slot(RAW_TLS_STATE)));
  opnd_t count = raw_slot(RAW_TLS_BOUNDARY_COUNT);
  opnd_set_size(&count, OPSZ_4);
  APPEND(INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_ESI), count));
  APPEND(INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RDX), raw_slot(RAW_TLS_BOUNDARY_PC)));
  APPEND(INSTR_CREATE_mov_imm(ctx, opnd_create_reg(DR_REG_RAX),
                              OPND_CREATE_INTPTR((ptr_int_t)(void *)charge_boundary_state)));
  APPEND(INSTR_CREATE_call_ind(ctx, opnd_create_reg(DR_REG_RAX)));
  for (int i = SAVED - 1; i >= 0; --i)
    APPEND(INSTR_CREATE_pop(ctx, opnd_create_reg(saved[i])));
  APPEND(INSTR_CREATE_popf(ctx));
  APPEND(INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RSP), raw_slot(RAW_TLS_SAVED_RSP)));
  APPEND(INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RCX), raw_slot(RAW_TLS_SPILL_RCX)));
  APPEND(INSTR_CREATE_jmp_ind(ctx, raw_slot(RAW_TLS_RESUME)));
#undef APPEND
}

static byte *live_boundary_routine(void *ctx) {
  byte *routine = __atomic_load_n(&boundary_routine, __ATOMIC_ACQUIRE);
  if (routine)
    return routine;
  size_t size = dr_page_size();
  byte *fresh = dr_nonheap_alloc(size, DR_MEMPROT_READ | DR_MEMPROT_WRITE);
  if (!fresh)
    fail("cannot allocate the live boundary routine");
  instrlist_t *ilist = instrlist_create(ctx);
  if (tls_live)
    emit_tls_boundary_routine(ctx, ilist);
  else
    emit_boundary_routine(ctx, ilist);
  byte *end = instrlist_encode_to_copy(ctx, ilist, fresh, fresh, fresh + size, true);
  instrlist_clear_and_destroy(ctx, ilist);
  if (!end || !dr_memory_protect(fresh, size, DR_MEMPROT_READ | DR_MEMPROT_EXEC))
    fail("cannot generate the live boundary routine");
  if (__atomic_compare_exchange_n(&boundary_routine, &routine, fresh, false, __ATOMIC_ACQ_REL,
                                  __ATOMIC_ACQUIRE))
    return fresh;
  dr_nonheap_free(fresh, size);
  return routine;
}

/* Give a thread what its live entries need to reach the boundary callback. */
static void set_boundary_state(void *ctx, thread_data_t *d) {
  if (!flat_inline || (!live_work && !tls_live))
    return;
  d->boundary_routine = live_boundary_routine(ctx);
  if (!d->boundary_stack) {
    d->boundary_stack = dr_thread_alloc(ctx, boundary_allocation_size());
    if (!d->boundary_stack)
      fail("cannot allocate the live boundary stack");
  }
  d->boundary_stack_top =
      (byte *)(((ptr_uint_t)d->boundary_stack + BOUNDARY_STACK_BYTES) & ~(ptr_uint_t)15);
  /* The entry stores its block's first address, which is the block's tag, in
   * boundary_pc before it jumps to the routine. A signal that arrives in the
   * routine or the callback then unlinks that block, so it is delivered when the
   * thread leaves the block rather than when it next leaves the code cache. */
  if (tls_live) {
    reg_t *slots = (reg_t *)(d->raw_tls_base + raw_tls_offset);
    d->activity.tables = (activity_tables_t *)(d->boundary_stack + BOUNDARY_STACK_BYTES);
    memset(d->activity.tables, 0, sizeof(*d->activity.tables));
    slots[RAW_TLS_ROUTINE] = (reg_t)d->boundary_routine;
    slots[RAW_TLS_STACK_TOP] = (reg_t)d->boundary_stack_top;
    slots[RAW_TLS_BOUNDARY_PC] = 0;
    dr_durante_set_return_tag(ctx, (app_pc *)&slots[RAW_TLS_BOUNDARY_PC]);
  } else {
    dr_durante_set_return_tag(ctx, &d->boundary_pc);
  }
}

/* Live clock: the flag-free entry also counts live_room down and takes the
 * existing boundary callback when it is negative. On this non-TLS path
 * publication follows the original batch threshold. The prefix checkpoints
 * the count while the scratch registers are spilled. Relocation can roll
 * either path back until the suffix restores RCX. The slow path passes this
 * block's arguments to the boundary routine, which resumes at the suffix.
 * Every branch is relative to the entry itself or goes through the thread's
 * state, so the entry can be copied to any address. imm receives the two
 * stores of the block's first address. With the latency bound, both paths
 * charge it at the resume point, after the count and after the write word
 * is cleared (by the body or by the callback); imm then also receives the
 * bound's two uses, at ENTRY_IMMEDIATES + LATENCY_ADD and
 * ENTRY_IMMEDIATES + LATENCY_BLOCK_BOUND. */
enum { ENTRY_PC_LOW, ENTRY_PC_HIGH, ENTRY_IMMEDIATES };
_Static_assert(ENTRY_IMMEDIATES + LATENCY_IMMEDIATES <= TEMPLATE_IMMEDIATES,
               "live latency entry immediates");

/* The first immediate patches the SUB or LEA. Both TLS entries spill
 * RCX before reaching the four arguments of this slow path. */
enum { TLS_IMMEDIATES = 3 + ENTRY_IMMEDIATES };
_Static_assert((int)TLS_IMMEDIATES <= (int)TEMPLATE_IMMEDIATES, "TLS entry immediates");
/* Analyze the original block before inserting the countdown or
 * spill. Otherwise our own meta instructions can look like an
 * emulation region and suppress the call or return descriptor.
 * Templates without a PC just need the placeholder count. */
static int tls_entry_tag(void *ctx, instrlist_t *bb, int count, app_pc pc,
                         const locality_site_t *site, uint32_t *loads) {
  if (!site)
    return (int)activity_tag(ctx, bb, count, pc, true, loads);
  *loads = site->loads;
  return locality_tag(count, site);
}

static void emit_tls_slow_path(void *ctx, instrlist_t *bb, instr_t *where, int tag,
                               app_pc first_pc, instr_t **imm, uint32_t loads,
                               instr_t *end) {
#define INSERT(i) \
  (where ? instrlist_meta_preinsert(bb, where, (i)) : instrlist_meta_append(bb, (i)))
  opnd_t rcx = opnd_create_reg(DR_REG_RCX);
  opnd_t arg = raw_slot(RAW_TLS_BOUNDARY_COUNT);
  opnd_set_size(&arg, OPSZ_4);
  instr_t *message = INSTR_CREATE_mov_st(ctx, arg, OPND_CREATE_INT32(tag));
  INSERT(message);
  if (imm)
    *imm++ = message;
  opnd_set_disp(&arg, opnd_get_disp(arg) + 4);
  instr_t *read_count = INSTR_CREATE_mov_st(ctx, arg, OPND_CREATE_INT32((int)loads));
  INSERT(read_count);
  if (imm)
    *imm++ = read_count;
  for (int i = 0; i < ENTRY_IMMEDIATES; ++i) {
    arg = raw_slot(RAW_TLS_BOUNDARY_PC);
    opnd_set_disp(&arg, opnd_get_disp(arg) + 4 * i);
    opnd_set_size(&arg, OPSZ_4);
    instr_t *half = INSTR_CREATE_mov_st(
        ctx, arg, OPND_CREATE_INT32((int)(uint32_t)((ptr_uint_t)first_pc >> (32 * i))));
    INSERT(half);
    if (imm)
      imm[i] = half;
  }
  INSERT(INSTR_CREATE_lea(ctx, rcx, opnd_create_mem_instr(end, 0, OPSZ_lea)));
  INSERT(INSTR_CREATE_jmp_ind(ctx, raw_slot(RAW_TLS_ROUTINE)));
#undef INSERT
}

/* The tls_live entry. Only the segment register addresses its state, and the
 * stores of the slow path never touch the slots restore_state() follows:
 *
 *   mov gs:SPILL_RCX, rcx         spilled
 *   mov ecx, dword gs:WRITE
 *   lea ecx, [rcx - count]        zeroes the high 32 bits
 *   mov qword gs:WRITE, rcx       charged and checkpoint cleared
 *   bswap ecx
 *   movzx ecx, cl                 top byte, zero iff nonnegative
 *   jecxz fast
 *   mov dword gs:BOUNDARY_COUNT, count
 *   mov dword gs:BOUNDARY_COUNT+4, reads
 *   mov dword gs:BOUNDARY_PC, pc low / high
 *   lea rcx, [end]
 *   jmp gs:ROUTINE                charges, restores RCX, returns to end
 * fast:
 *   mov rcx, gs:SPILL_RCX         complete
 * end:
 *
 * The callback takes back the provisional charge before accounting for
 * the block. The sign check uses only registers and preserves the flags. */
static void emit_tls_live_entry(void *ctx, instrlist_t *bb, instr_t *where, int count,
                                app_pc first_pc, instr_t **imm, const locality_site_t *site) {
#define INSERT(i) \
  (where ? instrlist_meta_preinsert(bb, where, (i)) : instrlist_meta_append(bb, (i)))
  opnd_t rcx = opnd_create_reg(DR_REG_RCX);
  instr_t *fast = INSTR_CREATE_label(ctx), *end = INSTR_CREATE_label(ctx);
  uint32_t loads;
  int tag = tls_entry_tag(ctx, bb, count, first_pc, site, &loads);
  opnd_t ecx = opnd_create_reg(DR_REG_ECX);
  INSERT(INSTR_CREATE_mov_st(ctx, raw_slot(RAW_TLS_SPILL_RCX), rcx));
  INSERT(INSTR_CREATE_mov_ld(ctx, ecx, raw_word_half(0)));
  instr_t *debit = INSTR_CREATE_lea(
      ctx, ecx, opnd_create_base_disp(DR_REG_RCX, DR_REG_NULL, 0, -count, OPSZ_lea));
  INSERT(debit);
  if (imm)
    *imm++ = debit;
  INSERT(INSTR_CREATE_mov_st(ctx, raw_slot(RAW_TLS_WRITE), rcx));
  INSERT(INSTR_CREATE_bswap(ctx, ecx));
  INSERT(INSTR_CREATE_movzx(ctx, ecx, opnd_create_reg(DR_REG_CL)));
  INSERT(INSTR_CREATE_jecxz(ctx, opnd_create_instr(fast)));
  emit_tls_slow_path(ctx, bb, where, tag, first_pc, imm, loads, end);
  INSERT(fast);
  INSERT(INSTR_CREATE_mov_ld(ctx, rcx, raw_slot(RAW_TLS_SPILL_RCX)));
  INSERT(end);
#undef INSERT
}

static void emit_live_entry(void *ctx, instrlist_t *bb, instr_t *where, int count,
                            app_pc first_pc, bool latency, uint32_t bound, instr_t **imm) {
#define INSERT(i) \
  (where ? instrlist_meta_preinsert(bb, where, (i)) : instrlist_meta_append(bb, (i)))
  instr_t *fast = INSTR_CREATE_label(ctx), *resume = INSTR_CREATE_label(ctx);
  emit_flat_parts(ctx, bb, where, 1, FLAT_PREFIX, true);
  INSERT(INSTR_CREATE_jecxz(ctx, opnd_create_instr(fast)));
  INSERT(INSTR_CREATE_mov_st(ctx,
                             OPND_CREATE_MEM32(DR_REG_R11, offsetof(thread_data_t, boundary_count)),
                             OPND_CREATE_INT32(count)));
  for (int i = 0; i < ENTRY_IMMEDIATES; ++i) {
    instr_t *half = INSTR_CREATE_mov_st(
        ctx, OPND_CREATE_MEM32(DR_REG_R11, (int)offsetof(thread_data_t, boundary_pc) + 4 * i),
        OPND_CREATE_INT32((int)(uint32_t)((ptr_uint_t)first_pc >> (32 * i))));
    INSERT(half);
    if (imm)
      imm[i] = half;
  }
  INSERT(INSTR_CREATE_lea(ctx, opnd_create_reg(DR_REG_RCX),
                          opnd_create_mem_instr(resume, 0, OPSZ_lea)));
  INSERT(INSTR_CREATE_jmp_ind(
      ctx, OPND_CREATE_MEMPTR(DR_REG_R11, offsetof(thread_data_t, boundary_routine))));
  INSERT(fast);
  emit_flat_parts(ctx, bb, where, count, FLAT_BODY, true);
  INSERT(resume);
  if (latency)
    emit_flat_latency(ctx, bb, where, count, bound, imm ? imm + ENTRY_IMMEDIATES : NULL);
  emit_flat_parts(ctx, bb, where, 1, FLAT_SUFFIX, true);
#undef INSERT
}

/* One encoded entry per block size, with the block's first address (and the
 * bound) patched. */
static patched_template_t *flat_live_entries[FLAT_ENTRY_CACHE + 1];
static patched_template_t *flat_live_latency_entries[FLAT_ENTRY_CACHE + 1];

static void insert_live_entry(void *ctx, instrlist_t *bb, instr_t *where, int count,
                              app_pc first_pc, bool latency, uint32_t bound) {
  if (count <= 0 || count > FLAT_ENTRY_CACHE || (latency && bound > INT32_MAX)) {
    emit_live_entry(ctx, bb, where, count, first_pc, latency, bound, NULL);
    if (latency && bound > INT32_MAX)
      insert_unanalyzable_call(ctx, bb, where);
    return;
  }
  patched_template_t **slot = latency ? &flat_live_latency_entries[count] : &flat_live_entries[count];
  const uint immediates = ENTRY_IMMEDIATES + (latency ? LATENCY_IMMEDIATES : 0);
  const patched_template_t *t = __atomic_load_n(slot, __ATOMIC_ACQUIRE);
  if (!t) {
    instrlist_t *ilist = instrlist_create(ctx);
    instr_t *imm[ENTRY_IMMEDIATES + LATENCY_IMMEDIATES];
    emit_live_entry(ctx, ilist, NULL, count, NULL, latency, INT32_MAX, imm);
    t = publish_template(ctx, slot, ilist, imm, immediates, false, "cannot lay out the live entry");
  }
  const uint32_t value[ENTRY_IMMEDIATES + LATENCY_IMMEDIATES] = {
      (uint32_t)(ptr_uint_t)first_pc, (uint32_t)((ptr_uint_t)first_pc >> 32), bound, bound};
  insert_patched(ctx, bb, where, t, value, immediates);
}

/* An application instruction that can neither fault, trap nor transfer
 * control, nor access memory: integer moves and arithmetic on registers and
 * immediates. */
static bool entry_window_instruction(instr_t *in) {
  if (!instr_is_app(in))
    return false;
  switch (instr_get_opcode(in)) {
    case OP_mov_ld: case OP_mov_st: case OP_mov_imm: case OP_movzx: case OP_movsx:
    case OP_movsxd: case OP_lea: case OP_add: case OP_sub: case OP_and: case OP_or:
    case OP_xor: case OP_cmp: case OP_test: case OP_inc: case OP_dec: case OP_neg:
    case OP_not: case OP_xchg: case OP_nop: case OP_bswap: case OP_cwde: case OP_cdq:
      return !instr_reads_memory(in) && !instr_writes_memory(in);
    default:
      return false;
  }
}

/* Whether a block's entry may overwrite the arithmetic flags unobserved:
 * from the block's first instruction, every instruction is one of the above
 * and reads no flag, up to one among the first four that overwrites all six
 * (ADD, SUB, CMP, NEG, AND, OR, XOR or TEST). Nothing in between can fault or
 * leave the block, so no handler, translation or successor sees the entry's
 * flags. The logical operations leave AF architecturally undefined; they
 * still write it (AMD Zen 2 and Zen 3 clear it), so no defined application
 * result depends on the value the entry left there. */
enum { ENTRY_WINDOW_LIMIT = 4 }; /* Instructions examined; most blocks decide sooner. */
static bool entry_flags_dead(instrlist_t *bb) {
  uint examined = 0;
  for (instr_t *in = instrlist_first(bb); in != NULL && examined++ < ENTRY_WINDOW_LIMIT;
       in = instr_get_next(in)) {
    if (!entry_window_instruction(in))
      return false;
    uint flags = instr_get_arith_flags(in, DR_QUERY_INCLUDE_ALL);
    if (flags & EFLAGS_READ_6)
      return false;
    int op = instr_get_opcode(in);
    if ((op == OP_add || op == OP_sub || op == OP_cmp || op == OP_neg || op == OP_and ||
         op == OP_or || op == OP_xor || op == OP_test) &&
        (flags & EFLAGS_WRITE_6) == EFLAGS_WRITE_6)
      return true;
  }
  return false;
}

/* The tls_live entry of a block whose flags are dead at entry:
 *
 *   sub dword gs:WRITE, count     charged
 *   jns fast
 *   mov gs:SPILL_RCX, rcx         slow path only
 *   mov dword gs:BOUNDARY_COUNT, count
 *   mov dword gs:BOUNDARY_COUNT+4, reads
 *   mov dword gs:BOUNDARY_PC, pc low / high
 *   lea rcx, [end]
 *   jmp gs:ROUTINE                charges, restores RCX, returns to end
 * fast:
 *   mov dword gs:WRITE+4, 0       complete
 * end:
 *
 * The callback runs at the same entries as on the flag-free entry. */
static void emit_tls_dead_entry(void *ctx, instrlist_t *bb, instr_t *where, int count,
                                app_pc first_pc, instr_t **imm, const locality_site_t *site) {
#define INSERT(i) \
  (where ? instrlist_meta_preinsert(bb, where, (i)) : instrlist_meta_append(bb, (i)))
  opnd_t rcx = opnd_create_reg(DR_REG_RCX);
  instr_t *fast = INSTR_CREATE_label(ctx), *end = INSTR_CREATE_label(ctx);
  uint32_t loads;
  int tag = tls_entry_tag(ctx, bb, count, first_pc, site, &loads);
  opnd_t delta = count <= INT8_MAX ? OPND_CREATE_INT8(count) : OPND_CREATE_INT32(count);
  instr_t *debit = INSTR_CREATE_sub(ctx, raw_word_half(0), delta);
  INSERT(debit);
  if (imm)
    *imm++ = debit;
  INSERT(INSTR_CREATE_jcc(ctx, OP_jns_short, opnd_create_instr(fast)));
  INSERT(INSTR_CREATE_mov_st(ctx, raw_slot(RAW_TLS_SPILL_RCX), rcx));
  emit_tls_slow_path(ctx, bb, where, tag, first_pc, imm, loads, end);
  INSERT(fast);
  INSERT(INSTR_CREATE_mov_st(ctx, raw_word_half(4), OPND_CREATE_INT32(0)));
  INSERT(end);
#undef INSERT
}

/* SUB consumes a positive immediate, LEA a negative displacement.
 * Cache by instruction and field width instead of encoding every size. */
static patched_template_t *flat_tls_entries[2][2];

static void insert_flat_live_charge(void *ctx, instrlist_t *bb, instr_t *where, int count,
                                    app_pc first_pc, bool flags_dead) {
  if (!tls_live) {
    insert_live_entry(ctx, bb, where, count, first_pc, false, 0);
    return;
  }
  if (count <= 0 || count > FLAT_ENTRY_CACHE) {
    if (flags_dead)
      emit_tls_dead_entry(ctx, bb, where, count, first_pc, NULL, NULL);
    else
      emit_tls_live_entry(ctx, bb, where, count, first_pc, NULL, NULL);
    return;
  }
  bool small = flags_dead ? count <= INT8_MAX : -count >= INT8_MIN;
  patched_template_t **slot = &flat_tls_entries[!!flags_dead][!!small];
  const patched_template_t *t = __atomic_load_n(slot, __ATOMIC_ACQUIRE);
  if (!t) {
    instrlist_t *ilist = instrlist_create(ctx);
    instr_t *imm[TLS_IMMEDIATES];
    int seed = small ? 1 : 256;
    if (flags_dead)
      emit_tls_dead_entry(ctx, ilist, NULL, seed, NULL, imm, NULL);
    else
      emit_tls_live_entry(ctx, ilist, NULL, seed, NULL, imm, NULL);
    t = publish_template(ctx, slot, ilist, imm, TLS_IMMEDIATES, small,
                         "cannot lay out the live entry");
  }
  uint32_t loads;
  instr_t *save = NULL;
  uint32_t desc = activity_tag_impl(ctx, bb, count, first_pc, true, &loads, &save);
  if (loads == 2 && (desc & ACT_TAG) && !(desc & ACT_BRANCH) && !divides_in(desc) &&
      (desc & (3u << ACT_INDIRECT)) && (desc & ACT_ADDRESS_MASK) != ACT_NO_ADDRESS)
    loads |= linked_update(bb);
  /* A flat entry cannot also be a self-fed load chain. Its
   * second-index slot is therefore free through the successor. */
  if (save) {
    unsigned index = (loads >> ACT_INDEX) & 15;
    instrlist_meta_preinsert(bb, save, INSTR_CREATE_mov_st(
        ctx, raw_slot(RAW_TLS_SECOND_INDEX), opnd_create_reg(DR_REG_RAX + index)));
  }
  const uint32_t value[TLS_IMMEDIATES] = {
      (uint32_t)(flags_dead ? count : -count), desc, loads,
      (uint32_t)(ptr_uint_t)first_pc, (uint32_t)((ptr_uint_t)first_pc >> 32)};
  insert_patched(ctx, bb, where, t, value, TLS_IMMEDIATES);
}

static bool is_raw_slot_at(opnd_t opnd, uint slot, int displacement) {
  int offset = (int)(raw_tls_offset + slot * sizeof(void *)) + displacement;
  if (!opnd_is_far_memory_reference(opnd) || opnd_get_segment(opnd) != raw_tls_register)
    return false;
  if (opnd_is_far_base_disp(opnd))
    return opnd_get_base(opnd) == DR_REG_NULL && opnd_get_index(opnd) == DR_REG_NULL &&
           opnd_get_disp(opnd) == offset;
  return opnd_is_abs_addr(opnd) && opnd_get_addr(opnd) == (void *)(ptr_int_t)offset;
}

static bool is_raw_slot(opnd_t opnd, uint slot) {
  return is_raw_slot_at(opnd, slot, 0);
}

static bool is_reg(opnd_t opnd, reg_id_t reg) {
  return opnd_is_reg(opnd) && opnd_get_reg(opnd) == reg;
}

/* tls_live (see emit_tls_live_entry()): a stop after the entry spilled RCX
 * restores it from its slot. A stop after the countdown store and before the
 * final reload is charged by the inline body, which re-entry would charge
 * again, so the count the body subtracted is returned. In the flag-dead entry
 * (emit_tls_dead_entry()) the subtraction charges and the write-word clear
 * completes it, and only its slow path spills RCX: the fast body continues
 * from the state at the branch. A callback returns past either entry. */
static bool restore_tls_live(void *drcontext, thread_data_t *d, bool restore_memory,
                             dr_restore_state_info_t *info) {
  byte *pc = info->fragment_info.cache_start_pc, *stop = info->raw_mcontext->pc;
  bool spilled = false, charged = false, subtracted = false, spilled_at_branch = false;
  int64_t count = 0;
  instr_t ins;
  instr_init(drcontext, &ins);
  for (uint n = 0; pc != NULL && pc < stop && n < 4096; ++n) {
    instr_reset(drcontext, &ins);
    byte *next = decode(drcontext, pc, &ins);
    if (next == NULL)
      break;
    int op = instr_get_opcode(&ins);
    if (instr_num_dsts(&ins) == 1 && instr_num_srcs(&ins) == 1) {
      opnd_t dst = instr_get_dst(&ins, 0), src = instr_get_src(&ins, 0);
      if (op == OP_mov_st && is_raw_slot(dst, RAW_TLS_SPILL_RCX) && is_reg(src, DR_REG_RCX)) {
        spilled = true;
        /* The flag-dead entry spills only after the SUB on its slow
         * path. Relocation there must undo both the charge and spill. */
        if (!subtracted) {
          charged = false;
          count = 0;
        }
      } else if (op == OP_lea && spilled && is_reg(dst, DR_REG_ECX) && opnd_is_base_disp(src) &&
                 opnd_get_base(src) == DR_REG_RCX && opnd_get_index(src) == DR_REG_NULL) {
        count = -(int64_t)opnd_get_disp(src);
      } else if (op == OP_mov_st && spilled && is_raw_slot(dst, RAW_TLS_WRITE) &&
                 is_reg(src, DR_REG_RCX)) {
        charged = true;
      } else if (op == OP_mov_ld && is_raw_slot(src, RAW_TLS_SPILL_RCX) &&
                 is_reg(dst, DR_REG_RCX)) {
        spilled = charged = false; /* The entry is complete. */
      } else if (op == OP_mov_st && subtracted && is_raw_slot_at(dst, RAW_TLS_WRITE, 4) &&
                 opnd_is_immed_int(src) && opnd_get_immed_int(src) == 0) {
        charged = subtracted = false; /* The flag-dead entry is complete. */
      }
    } else if (op == OP_sub && instr_num_dsts(&ins) == 1 && instr_num_srcs(&ins) == 2 &&
               is_raw_slot(instr_get_dst(&ins, 0), RAW_TLS_WRITE) &&
               opnd_is_immed_int(instr_get_src(&ins, 0))) {
      count = (int64_t)opnd_get_immed_int(instr_get_src(&ins, 0));
      charged = subtracted = true;
    }
    /* The fast body follows the slow path's jump: its state is the branch's. */
    if (instr_is_cbr(&ins))
      spilled_at_branch = spilled;
    else if (op == OP_jmp_ind && is_raw_slot(instr_get_target(&ins), RAW_TLS_ROUTINE))
      spilled = spilled_at_branch;
    pc = next;
  }
  instr_free(drcontext, &ins);
  reg_t *slots = (reg_t *)(d->raw_tls_base + raw_tls_offset);
  if (spilled)
    info->mcontext->xcx = slots[RAW_TLS_SPILL_RCX];
  if (!charged || !restore_memory || count <= 0)
    return true;
  settle_live_count(d);
  if (d->undo_stop == stop && d->undo_instructions == d->instructions &&
      live_room(d) == d->undo_room)
    return true; /* Already returned for this stop. */
  if (d->instructions < (uint64_t)count) {
    counter_error(&d->replay_error);
    return true;
  }
  d->instructions -= (uint64_t)count;
  if (d->restart_pc && d->restart_rep && d->instructions == d->restart_base)
    d->restart_entered = false;
  set_fast_until(d, 0);
  d->undo_stop = stop;
  d->undo_instructions = d->instructions;
  d->undo_room = live_room(d);
  return true;
}

static void clear_pending_samples(thread_data_t *d) {
  d->locality.pending_pc = NULL;
  if (d->activity.tables) {
    for (unsigned i = 0; i < (1 << HOP_SET_BITS); ++i)
      d->activity.tables->hop[i][0].pc = d->activity.tables->hop[i][1].pc = NULL;
    for (unsigned i = 0; i < LINK_SETS; ++i)
      d->activity.tables->distributed[i].pc = NULL;
  }
  d->activity.pending = NULL;
  d->activity.link.site.pc = NULL;
  d->activity.stream_word = 0;
  d->activity.completed_stream = 0;
  d->activity.fill_tick = 0;
  d->activity.exit_word = 0;
  d->activity.base_desc = 0;
  d->activity.traversal = false;
  d->activity.successor_pressure = 0;
  d->activity.exit_seen = d->activity.exit_near = d->activity.exit_far = 0;
  d->activity.index_site.pc = NULL;
  d->activity.update.pc = NULL;
  d->activity.update_wait = 0;
  d->activity.store_pc = NULL;
  d->activity.quotient_pc = NULL;
  d->activity.check_pending = false;
  d->activity.compare_pending = false;
  d->activity.periodic_pending = false;
  d->activity.lookup_active = false;
  d->activity.guard_sites = 0;
  d->activity.fragment_head.pc = NULL;
  d->activity.circuit_next = 0;
  d->activity.repeating = false;
  d->activity.variable_fragment = false;
  d->activity.regular_branch = false;
  d->activity.irregular_cycles = 0;
  d->activity.irregular_candidate = false;
  d->activity.candidate_periods = 0;
  d->activity.paths.sites.head.pc = NULL;
  d->activity.scan.active = false;
  stop_probe(&d->activity.probe);
  d->activity.period.pc = d->activity.division.pc = d->activity.companion.pc = NULL;
  d->activity.restarted.pc = NULL;
  d->activity.scaled_pc = NULL;
}

/* The runtime can translate a thread stopped inside this client's inline
 * sequences (synchronization, relocation). Recover rcx/r11 from the private
 * spill slots. If a relocated thread will re-enter a flat block whose charge
 * has already been made, take that charge back: the re-entry charges the
 * block again. Restoration is idempotent, and a query (!restore_memory)
 * changes nothing. */
static bool restore_state(void *drcontext, bool restore_memory, dr_restore_state_info_t *info) {
  if (!raw_tls_enabled || !info || !info->raw_mcontext || !info->mcontext ||
      !info->fragment_info.cache_start_pc)
    return true;
  thread_data_t *d = drmgr_get_tls_field(drcontext, tls_index);
  if (!d || !d->raw_tls_base)
    return true;
  if (tls_live) {
    /* A relocated fragment may stop before recording the next index.
     * A translation query leaves the pending observations untouched. */
    if (restore_memory)
      clear_pending_samples(d);
    return restore_tls_live(drcontext, d, restore_memory, info);
  }
  byte *pc = info->fragment_info.cache_start_pc, *stop = info->raw_mcontext->pc;
  bool spilled_rcx = false, spilled_r11 = false, checkpointed = false, live_entry = false;
  bool latency_checkpointed = false;
  instr_t ins;
  instr_init(drcontext, &ins);
  for (uint n = 0; pc != NULL && pc < stop && n < 4096; ++n) {
    instr_reset(drcontext, &ins);
    byte *next = decode(drcontext, pc, &ins);
    if (next == NULL)
      break;
    int op = instr_get_opcode(&ins);
    if (op == OP_mov_st && instr_num_dsts(&ins) == 1 && instr_num_srcs(&ins) == 1) {
      opnd_t dst = instr_get_dst(&ins, 0), src = instr_get_src(&ins, 0);
      if (is_raw_slot(dst, RAW_TLS_SPILL_RCX) && is_reg(src, DR_REG_RCX))
        spilled_rcx = true;
      else if (is_raw_slot(dst, RAW_TLS_SPILL_R11) && is_reg(src, DR_REG_R11))
        spilled_r11 = true;
      else if (flat_inline && spilled_rcx && spilled_r11 && is_reg(src, DR_REG_RCX) &&
               opnd_is_base_disp(dst) && opnd_get_base(dst) == DR_REG_R11 &&
               opnd_get_index(dst) == DR_REG_NULL &&
               (opnd_get_disp(dst) == (int)offsetof(thread_data_t, entry_base) ||
                opnd_get_disp(dst) == (int)offsetof(thread_data_t, entry_room))) {
        checkpointed = true;
        live_entry = opnd_get_disp(dst) == (int)offsetof(thread_data_t, entry_room);
      } else if (flat_inline && checkpointed && is_reg(src, DR_REG_RCX) &&
                 opnd_is_base_disp(dst) && opnd_get_base(dst) == DR_REG_R11 &&
                 opnd_get_index(dst) == DR_REG_NULL &&
                 opnd_get_disp(dst) == (int)offsetof(thread_data_t, latency_entry_base)) {
        /* The entry's latency charge follows its count's checkpoint. */
        latency_checkpointed = true;
      }
    } else if (op == OP_mov_ld && instr_num_dsts(&ins) == 1 && instr_num_srcs(&ins) == 1) {
      opnd_t dst = instr_get_dst(&ins, 0), src = instr_get_src(&ins, 0);
      if (is_raw_slot(src, RAW_TLS_SPILL_RCX) && is_reg(dst, DR_REG_RCX)) {
        spilled_rcx = false;
        checkpointed = latency_checkpointed = false; /* The entry sequence is complete. */
      } else if (is_raw_slot(src, RAW_TLS_SPILL_R11) && is_reg(dst, DR_REG_R11)) {
        spilled_r11 = false;
      }
    }
    pc = next;
  }
  instr_free(drcontext, &ins);
  reg_t *slots = (reg_t *)(d->raw_tls_base + raw_tls_offset);
  if (spilled_rcx)
    info->mcontext->xcx = slots[RAW_TLS_SPILL_RCX];
  if (spilled_r11)
    info->mcontext->r11 = slots[RAW_TLS_SPILL_R11];
  if (!checkpointed || !restore_memory)
    return true;
  /* The latency charge is undone with the count's: re-entry charges both. */
  if (latency_checkpointed)
    d->latency_bound_x16 = d->latency_entry_base;
  if (!live_entry) {
    if (d->instructions != d->entry_base)
      d->instructions = d->entry_base;
    return true;
  }
  /* A live entry is charged by its inline body, which moves live_room away
   * from the saved entry_room, or by the boundary callback, which marks the
   * entry and keeps the count it started from. */
  settle_live_count(d);
  if (d->entry_room == ENTRY_ROOM_CHARGED) {
    if (d->instructions == d->entry_base)
      return true;
    d->instructions = d->entry_base;
  } else if (d->entry_room >= 0 && d->live_room != d->entry_room) {
    d->instructions -= (uint64_t)d->entry_room - (uint64_t)d->live_room;
  } else {
    return true; /* Not charged yet. */
  }
  d->entry_room = -1;
  /* The boundary callback may have admitted a pending REP retry before
   * relocation. Its first resumed block will enter again. Keep already
   * published prior work and re-evaluate the boundary for this entry. */
  if (d->restart_pc && d->restart_rep && d->instructions == d->restart_base)
    d->restart_entered = false;
  set_fast_until(d, 0);
  return true;
}

static void restore_charge_state(void *ctx, instrlist_t *bb, instr_t *where) {
  dr_restore_reg(ctx, bb, where, DR_REG_R11, SPILL_SLOT_2);
  dr_restore_reg(ctx, bb, where, DR_REG_R10, SPILL_SLOT_1);
  dr_restore_arith_flags(ctx, bb, where, SPILL_SLOT_3);
}

static void insert_read_accounting_state(void *ctx, instrlist_t *bb, instr_t *where,
                                         reg_id_t reg) {
  if (raw_tls_enabled)
    instrlist_meta_preinsert(bb, where,
                             INSTR_CREATE_mov_ld(ctx, opnd_create_reg(reg),
                                                 raw_slot(RAW_TLS_STATE)));
  else if (!drmgr_insert_read_tls_field(ctx, tls_index, bb, where, reg))
    fail("cannot load accounting TLS");
}

static void insert_charge(void *ctx, instrlist_t *bb, instr_t *where, int count,
                          app_pc first_pc) {
  instr_t *slow = INSTR_CREATE_label(ctx), *done = INSTR_CREATE_label(ctx);
  opnd_t tmp = opnd_create_reg(DR_REG_R10);
  opnd_t boundary = opnd_create_base_disp(DR_REG_R11, DR_REG_NULL, 0,
                                          offsetof(thread_data_t, fast_until), OPSZ_8);
  opnd_t instructions = opnd_create_base_disp(DR_REG_R11, DR_REG_NULL, 0,
                                              offsetof(thread_data_t, instructions), OPSZ_8);
  opnd_t checkpoint = opnd_create_base_disp(DR_REG_R11, DR_REG_NULL, 0,
                                            offsetof(thread_data_t, write_pc), OPSZ_8);
  /* The spills and both branches are confined to this instruction's meta IR.
   * Preserve the application's six arithmetic flags, including on the slow path. */
  dr_save_arith_flags(ctx, bb, where, SPILL_SLOT_3);
  dr_save_reg(ctx, bb, where, DR_REG_R10, SPILL_SLOT_1);
  dr_save_reg(ctx, bb, where, DR_REG_R11, SPILL_SLOT_2);
#define INSERT(i) instrlist_meta_preinsert(bb, where, (i))
  insert_read_accounting_state(ctx, bb, where, DR_REG_R11);
  INSERT(INSTR_CREATE_mov_ld(ctx, tmp, instructions));
  INSERT(INSTR_CREATE_cmp(ctx, tmp, boundary));
  INSERT(INSTR_CREATE_jcc(ctx, OP_jae, opnd_create_instr(slow)));
  INSERT(INSTR_CREATE_add(ctx, tmp, OPND_CREATE_INT32(count)));
  INSERT(INSTR_CREATE_mov_st(ctx, instructions, tmp));
  INSERT(INSTR_CREATE_mov_st(ctx, checkpoint, OPND_CREATE_INT32(0)));
  restore_charge_state(ctx, bb, where);
  INSERT(INSTR_CREATE_jmp(ctx, opnd_create_instr(done)));
  INSERT(slow);
  restore_charge_state(ctx, bb, where);
  dr_insert_clean_call(ctx, bb, where, (void *)charge_boundary, false, 2,
                       OPND_CREATE_INT32(count), OPND_CREATE_INTPTR(first_pc));
  INSERT(done);
#undef INSERT
}

/* The bound is charged at the same point as the count, so a block's bound is
 * counted exactly when its instructions are. */
__attribute__((target("general-regs-only")))
static thread_data_t *charge_block_latency_state(thread_data_t *data, int instructions,
                                                 app_pc first_pc, int bound_x16) {
  data = charge_block_state(data, instructions, first_pc);
  if (data == NULL)
    return NULL;
  data->block_instructions = (uint32_t)instructions;
  data->block_bound_x16 = (uint32_t)bound_x16;
  if (bound_x16 < 0)
    counter_error(&data->latency_error);
  else if (UINT64_MAX - data->latency_bound_x16 < (uint64_t)bound_x16)
    data->counter_overflows = 1;
  else
    data->latency_bound_x16 += (uint64_t)bound_x16;
  return data;
}

SCALAR static void count_block_latency(int instructions, app_pc first_pc, int bound_x16) {
  charge_block_latency_state(accounting_thread_data(), instructions, first_pc, bound_x16);
}

/* Keep the incremental charge scalar even if the compiler coalesces adjacent
 * counters. The standard clean call also preserves application XMM/YMM/ZMM,
 * including across helpers. save_fpstate is only needed for x87/MMX. */
__attribute__((target("general-regs-only")))
static void count_block_memory(thread_data_t *d, int instructions, app_pc pc,
                               int bound_x16, uint32_t bytes) {
  if (d)
    settle_live_count(d);
  else
    d = accounting_thread_data();
  d = charge_block_latency_state(d, instructions, pc, bound_x16);
  if (d != NULL) {
    if (bytes == UINT32_MAX || UINT64_MAX - d->memory_operand_bytes < bytes)
      counter_error(&d->latency_error);
    else
      d->memory_operand_bytes += bytes;
  }
}

/* A fault can leave the middle of a BB whose entire length was charged at
 * entry. Save its unexecuted suffix at the write, not a whole-counter snapshot:
 * already executed prefixes and intervening signal work must remain charged.
 */
__attribute__((target("general-regs-only")))
static thread_data_t *before_write(app_pc pc, app_pc next_pc, int suffix) {
  thread_data_t *data = accounting_thread_data();
  if (data == NULL)
    fail("write checkpoint without thread state");
  clear_write_checkpoint(data);
  record_write_checkpoint(data, pc, next_pc, suffix);
  return data;
}

__attribute__((target("general-regs-only")))
static void before_write_memory(app_pc pc, app_pc next_pc, int suffix,
                                uint32_t suffix_bytes, uint32_t operand_bytes) {
  thread_data_t *d = before_write(pc, next_pc, suffix);
  d->write_suffix_bytes = suffix_bytes;
  d->write_operand_bytes = operand_bytes;
}

/* The ordinary clock has no latency share at replay. Save its checkpoint
 * directly with flag-neutral moves. The scratch register is always restored
 * before the application instruction, even when normal liveness treats it
 * as dead: a synchronous signal handler may read every saved register. */
/* Raw-TLS write checkpoint: a fixed layout whose five 32-bit immediates are
 * patched per write. Both pointers always use two 32-bit stores. */
enum { CHECKPOINT_PC_LO, CHECKPOINT_PC_HI, CHECKPOINT_NEXT_LO, CHECKPOINT_NEXT_HI,
       CHECKPOINT_SUFFIX, CHECKPOINT_IMMEDIATES };
_Static_assert((int)CHECKPOINT_IMMEDIATES <= (int)TEMPLATE_IMMEDIATES, "checkpoint immediates");
static patched_template_t *checkpoint_template;

static const patched_template_t *write_checkpoint_template(void *ctx) {
  patched_template_t *t = __atomic_load_n(&checkpoint_template, __ATOMIC_ACQUIRE);
  if (t)
    return t;
  const reg_id_t data = DR_REG_R11;
  instrlist_t *ilist = instrlist_create(ctx);
  instr_t *imm[CHECKPOINT_IMMEDIATES];
  instrlist_meta_append(ilist, INSTR_CREATE_mov_st(ctx, raw_slot(RAW_TLS_SPILL_R11),
                                                    opnd_create_reg(data)));
  instrlist_meta_append(ilist, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(data),
                                                    raw_slot(RAW_TLS_STATE)));
  static const size_t fields[CHECKPOINT_IMMEDIATES] = {
      offsetof(thread_data_t, write_pc), offsetof(thread_data_t, write_pc) + 4,
      offsetof(thread_data_t, write_next_pc), offsetof(thread_data_t, write_next_pc) + 4,
      offsetof(thread_data_t, write_suffix)};
  for (int i = 0; i < CHECKPOINT_IMMEDIATES; ++i) {
    opnd_t dst = i == CHECKPOINT_SUFFIX ? OPND_CREATE_MEM64(data, (int)fields[i])
                                        : OPND_CREATE_MEM32(data, (int)fields[i]);
    imm[i] = INSTR_CREATE_mov_st(ctx, dst, OPND_CREATE_INT32(0x7fffffff));
    instrlist_meta_append(ilist, imm[i]);
  }
  instrlist_meta_append(ilist, INSTR_CREATE_mov_st(ctx, OPND_CREATE_MEM8(data,
                                                    offsetof(thread_data_t, write_rep)),
                                                    OPND_CREATE_INT8(0)));
  instrlist_meta_append(ilist, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(data),
                                                    raw_slot(RAW_TLS_SPILL_R11)));
  return publish_template(ctx, &checkpoint_template, ilist, imm, CHECKPOINT_IMMEDIATES, false,
                          "cannot lay out the write checkpoint");
}

/* The packed checkpoint, stored straight to raw TLS by flag-neutral moves: in
 * operand-byte mode the two widths, then the identity word. The plain
 * counter writes only the upper half to preserve the countdown. Every store
 * completes before the application write and needs no scratch register, so restore_state()
 * has nothing to recover inside it. */
enum { PACKED_BYTE_WIDTHS = 2, PACKED_BYTE_IMMEDIATES = 3 };
static patched_template_t *packed_checkpoint_template;

static const patched_template_t *packed_write_template(void *ctx) {
  patched_template_t *t = __atomic_load_n(&packed_checkpoint_template, __ATOMIC_ACQUIRE);
  if (t)
    return t;
  instrlist_t *ilist = instrlist_create(ctx);
  instr_t *imm[PACKED_BYTE_IMMEDIATES];
  uint count = packed_memory_writes ? PACKED_BYTE_IMMEDIATES : 1;
  for (uint i = 0; i < count; ++i) {
    opnd_t slot;
    if (i + 1 < count) {
      slot = raw_slot(RAW_TLS_WRITE_BYTES);
      opnd_set_disp(&slot, opnd_get_disp(slot) + 4 * (int)i);
      opnd_set_size(&slot, OPSZ_4);
    } else {
      slot = tls_live ? raw_word_half(4) : raw_slot(RAW_TLS_WRITE);
    }
    imm[i] = INSTR_CREATE_mov_st(ctx, slot, OPND_CREATE_INT32(0x7fffffff));
    instrlist_meta_append(ilist, imm[i]);
  }
  return publish_template(ctx, &packed_checkpoint_template, ilist, imm, count, false,
                          "cannot lay out the packed write checkpoint");
}

/* Whether the low bits of a packed word identify each write of this block:
 * its application code, as rewritten for the client, spans less than
 * WRITE_WORD_PACKED_SPAN bytes (see the packed word above). */
static bool packed_checkpoints_fit(void *ctx, instrlist_t *bb) {
  app_pc low = NULL, high = NULL;
  for (instr_t *ins = instrlist_first_app(bb); ins != NULL; ins = instr_get_next_app(ins)) {
    app_pc pc = instr_get_app_pc(ins);
    if (pc == NULL)
      continue; /* Its write, if any, cannot be packed. */
    app_pc end = pc + instr_length(ctx, ins);
    if (low == NULL || pc < low)
      low = pc;
    if (high == NULL || end > high)
      high = end;
  }
  return low == NULL || (uint64_t)(high - low) < WRITE_WORD_PACKED_SPAN;
}

/* Returns false when this write needs the callback instead: inline code only
 * stores checkpoints that fit the packed word, in blocks where it fits. */
static bool insert_packed_write(void *ctx, instrlist_t *bb, instr_t *where,
                                app_pc pc, app_pc next_pc, int suffix, bool packed_fit,
                                uint32_t suffix_bytes, uint32_t operand_bytes) {
  uint64_t word;
  if (!packed_fit || !pack_write_checkpoint(pc, next_pc, suffix, &word))
    return false;
  const uint32_t values[PACKED_BYTE_IMMEDIATES] = {suffix_bytes, operand_bytes, (uint32_t)word};
  uint start = packed_memory_writes ? 0 : PACKED_BYTE_WIDTHS;
  insert_patched(ctx, bb, where, packed_write_template(ctx), values + start,
                 PACKED_BYTE_IMMEDIATES - start);
#ifdef DURANTE_TEST_CHECKPOINT_IDENTITY
  for (int half = 0; half < 2; ++half)
    instrlist_meta_preinsert(
        bb, where,
        INSTR_CREATE_mov_st(
            ctx,
            opnd_create_far_base_disp(raw_tls_register, DR_REG_NULL, DR_REG_NULL, 0,
                                      (int)(raw_tls_offset + RAW_TLS_WRITE_PC * sizeof(void *) +
                                            4 * half),
                                      OPSZ_4),
            OPND_CREATE_INT32((int)(uint32_t)((ptr_uint_t)pc >> (32 * half)))));
#endif
  return true;
}

/* Writes that do not fit a packed checkpoint retain the callback. */
static bool insert_write_checkpoint(void *ctx, instrlist_t *bb, instr_t *where,
                                    app_pc pc, app_pc next_pc, int suffix, bool packed_fit) {
  if (flat_inline)
    return insert_packed_write(ctx, bb, where, pc, next_pc, suffix, packed_fit, 0, 0);
  if (raw_tls_enabled) {
    const uint32_t value[CHECKPOINT_IMMEDIATES] = {
        (uint32_t)(ptr_uint_t)pc, (uint32_t)((ptr_uint_t)pc >> 32),
        (uint32_t)(ptr_uint_t)next_pc, (uint32_t)((ptr_uint_t)next_pc >> 32),
        (uint32_t)suffix};
    insert_patched(ctx, bb, where, write_checkpoint_template(ctx), value,
                   CHECKPOINT_IMMEDIATES);
    return true;
  }
  const reg_id_t data = DR_REG_R11;
  if (raw_tls_enabled)
    instrlist_meta_preinsert(bb, where, INSTR_CREATE_mov_st(ctx, raw_slot(RAW_TLS_SPILL_R11),
                                                            opnd_create_reg(data)));
  else
    dr_save_reg(ctx, bb, where, data, SPILL_SLOT_1);
  insert_read_accounting_state(ctx, bb, where, data);
  opnd_t address = opnd_create_base_disp(data, DR_REG_NULL, 0,
                                         offsetof(thread_data_t, write_pc), OPSZ_PTR);
  instrlist_insert_mov_immed_ptrsz(ctx, (ptr_int_t)pc, address, bb, where, NULL, NULL);
  opnd_set_disp(&address, offsetof(thread_data_t, write_next_pc));
  instrlist_insert_mov_immed_ptrsz(ctx, (ptr_int_t)next_pc, address, bb, where, NULL, NULL);
  opnd_set_disp(&address, offsetof(thread_data_t, write_suffix));
  instrlist_meta_preinsert(bb, where,
                          INSTR_CREATE_mov_st(ctx, address, OPND_CREATE_INT32(suffix)));
  opnd_set_disp(&address, offsetof(thread_data_t, write_rep));
  opnd_set_size(&address, OPSZ_1);
  instrlist_meta_preinsert(bb, where, INSTR_CREATE_mov_st(ctx, address, OPND_CREATE_INT8(0)));
  if (raw_tls_enabled)
    instrlist_meta_preinsert(bb, where, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(data),
                                                            raw_slot(RAW_TLS_SPILL_R11)));
  else
    dr_restore_reg(ctx, bb, where, data, SPILL_SLOT_1);
  return true;
}

static void code_replay(void *ctx, int reason, app_pc source_pc,
                        app_pc target_pc) {
#ifdef DURANTE_L1D_PROBE
  if (probe_l1d && reason != DR_DURANTE_REPLAY_ENTRY)
    probe_partial_block = true;
#endif
  thread_data_t *d = thread_state(ctx);
  if (!d) {
    invalidate_live_work();
    __atomic_store_n(&replay_without_tls, 1, __ATOMIC_RELAXED);
    return;
  }
  clear_pending_samples(d);
  check_flat_counter(d);
  settle_restart(d);
  /* A retry names the write; a completed write names where it continues. */
#ifdef DURANTE_TEST_CHECKPOINT_IDENTITY
  note_checkpoint_identity(write_word(d), reason == DR_DURANTE_REPLAY_RETRY ? IDENTITY_RETRY
                                          : reason == DR_DURANTE_REPLAY_AFTER_WRITE
                                              ? IDENTITY_AFTER_WRITE
                                              : IDENTITY_OTHER);
#endif
  settle_write_checkpoint(d, reason == DR_DURANTE_REPLAY_RETRY ? source_pc : NULL,
                          reason == DR_DURANTE_REPLAY_AFTER_WRITE ? target_pc : NULL);
  set_fast_until(d, 0);
  if (reason == DR_DURANTE_REPLAY_ENTRY) {
    /* Cache validation ran before client entry instrumentation. Nothing was
     * charged; a pending retry still belongs to the same logical instruction. */
    if (d->restart_pc && d->restart_pc != target_pc) {
      counter_error(&d->replay_error);
      d->restart_pc = NULL;
    }
    d->write_pc = NULL;
    return;
  }
  bool retry = reason == DR_DURANTE_REPLAY_RETRY;
  bool completed = reason == DR_DURANTE_REPLAY_AFTER_WRITE;
  if ((!retry && !completed) || !d->write_pc || !d->write_suffix ||
      d->restart_pc || d->counter_overflows ||
      (retry && (source_pc != d->write_pc || target_pc != source_pc)) ||
      (completed && target_pc != d->write_next_pc)) {
    counter_error(&d->replay_error);
    d->restart_pc = d->write_pc = NULL;
    return;
  }
  uint64_t rollback = d->write_suffix - (completed ? 1 : 0);
  if (d->instructions < rollback) {
    counter_error(&d->replay_error);
    d->write_pc = NULL;
    return;
  }
  if (latency_bound_enabled) {
    /* The unexecuted suffix returns its proportional share of the block's
     * bound, rounded down, so every block keeps at least issue cost. */
    uint64_t share = 0;
    if (d->write_block_instructions == 0 || rollback > d->write_block_instructions)
      counter_error(&d->latency_error);
    else
      share = (uint64_t)d->write_block_bound_x16 * rollback / d->write_block_instructions;
    if (d->latency_bound_x16 < share)
      counter_error(&d->latency_error);
    else
      d->latency_bound_x16 -= share;
  }
  if (memory_operand_bytes_enabled) {
    uint32_t suffix = d->write_suffix_bytes;
    uint32_t retain = completed ? d->write_operand_bytes : 0;
    if (suffix == UINT32_MAX || retain > suffix || d->memory_operand_bytes < suffix - retain)
      counter_error(&d->latency_error);
    else
      d->memory_operand_bytes -= suffix - retain;
  }
  d->instructions -= rollback;
#ifdef DURANTE_TEST_COUNT_LOCATIONS
  profile_replay(rollback);
#endif
  if (retry) {
    d->restart_pc = target_pc;
    d->restart_base = d->instructions;
    d->restart_entered = false;
    d->restart_rep = d->write_rep;
    d->restart_rep_opcode = d->write_rep_opcode;
    d->restart_rep_bytes = d->write_rep_bytes;
    d->restart_rep_count_reg = d->write_rep_count_reg;
    d->restart_rep_request = d->write_rep_request;
  }
  d->write_pc = NULL;
}

static void kernel_xfer(void *ctx, const dr_kernel_xfer_info_t *info) {
  (void)info;
  thread_data_t *d = thread_state(ctx);
  if (!d)
    return;
  clear_pending_samples(d);
  settle_restart(d);
  /* Signal handlers can call the same code at the same PC with another BB
   * suffix. PC equality cannot authenticate an interrupted TLS checkpoint.
   * An unrelated earlier signal does not make later JIT work invalid. */
  clear_write_checkpoint(d);
  if (d->restart_pc) {
    counter_error(&d->replay_error);
    d->restart_pc = NULL;
  }
}

/* The analysis and insertion passes visit the same original instructions.
 * Moving this cursor before inserting any metadata gives an inclusive suffix
 * for every write without rescanning the instrumented prefix. Physical writes
 * inside emulation have no exact logical suffix. */
static uint next_write_suffix(instr_t *where, uint *remaining, bool *in_emulation) {
  uint suffix = *in_emulation ? 0 : *remaining;
  if (consume_logical_instruction(where, in_emulation))
    --*remaining;
  return suffix;
}

static void cpu_feature_violation(int feature) {
  if (feature == CPU_POLICY_UNDECODED) {
    dr_fprintf(STDERR, "durante: instruction unsupported by native CPU policy decoder\n");
    cpu_policy_exit();
  }
  void *ctx = dr_get_current_drcontext();
  thread_data_t *d = thread_state(ctx);
  if (!d || (feature != CPU_POLICY_AVX && feature != CPU_POLICY_SIMD))
    fail("CPU policy observation without valid thread state");
  /* route_event keeps a shared-VM/vfork child's report out of its parent's
   * stream. No parent counter or terminal state is modified here. */
  dr_mutex_lock(state_lock);
  route_event(d, "cpu_feature_violation", feature == CPU_POLICY_AVX
              ? ",\"feature\":\"avx\"" : ",\"feature\":\"simd\"");
  dr_mutex_unlock(state_lock);
  /* This bounded event invalidates the whole measurement before termination. */
  cpu_policy_exit();
}

/* The profile has no defined value for this request. Charge the instruction
 * as usual but make the whole measurement unusable. */
static void cpuid_request_invalid(void *ctx) {
  thread_data_t *d = thread_state(ctx);
  if (!d)
    fail("CPUID profile observation without valid thread state");
  counter_error(&d->cpuid_error);
}

#ifndef DURANTE_TEST_COUNT_LOCATIONS
/* A block that branches to its own entry can amortize inline instrumentation
 * immediately. Other startup blocks use compact callbacks. Keep the address
 * translations for blocks inlined based on the live count: on a later
 * translating=true callback DR is recreating a block with a static layout. */
static bool select_inline_block(void *ctx, instrlist_t *bb, bool translating,
                                dr_emit_flags_t *flags) {
  instr_t *tail = instrlist_last_app(bb);
  bool self_loop = false;
  if (tail && (instr_is_cbr(tail) || instr_is_ubr(tail))) {
    opnd_t target = instr_get_target(tail);
    self_loop = opnd_is_pc(target) &&
                opnd_get_pc(target) == instr_get_app_pc(instrlist_first_app(bb));
  }
  if (self_loop)
    return true;
  if (translating)
    return false;
  thread_data_t *d = thread_state(ctx);
  if (!d)
    return false;
  /* Static programs commonly enter their main loop after parsing input. Keep
   * the longer startup period for other programs and for the cache probe. */
  unsigned batches = d->received_stdin ? 4 : 32;
  if (d->instructions < batches * LIVE_WORK_BATCH)
    return false;
  *flags = DR_EMIT_STORE_TRANSLATIONS;
  return true;
}

#endif

typedef enum { PACK_UNCHECKED, PACK_DISABLED, PACK_FITS } pack_state_t;

static dr_emit_flags_t instrument_block(void *drcontext, void *tag,
                                        instrlist_t *bb, instr_t *where,
                                        bool first_in_block, bool translating,
                                        void *user_data, protect_block_t *protect,
                                        pack_state_t *packing, uint suffix, bool flags_dead) {
  (void)tag;
  dr_emit_flags_t flags = DR_EMIT_DEFAULT;
#ifdef DURANTE_TEST_COUNT_LOCATIONS
  (void)translating;
  bool inline_block = false;
#else
  /* The flat layout is independent of thread progress. Asking the old
   * selector would store translations even though its choice is unused. */
  bool inline_block = first_in_block &&
                      (cache_probe_enabled() || (!flat_inline && static_text_site(tag))) &&
                      select_inline_block(drcontext, bb, translating, &flags);
#endif
#ifdef DURANTE_L1D_PROBE
  if (probe_l1d && first_in_block)
    probe_inline_block = inline_block;
#endif
  if (instr_is_app(where) && instr_is_syscall(where) &&
      (instr_get_opcode(where) != OP_syscall ||
       instr_get_isa_mode(where) != DR_ISA_AMD64)) {
    /* This is a runtime clean call at the actual instruction. Merely having
     * unreachable compatibility bytes in a module must not taint a run. */
    dr_insert_clean_call_ex(drcontext, bb, where, (void *)unsupported_syscall_abi,
                           DR_CLEANCALL_READS_APP_CONTEXT |
                               DR_CLEANCALL_WRITES_APP_CONTEXT, 0);
  }
  if (first_in_block && user_data != NULL) {
    /* Preserve complete application state even when a signal handler reads
     * registers/flags that linear liveness analysis considers dead. */
    instr_t *first = instrlist_first_app(bb);
    uint64_t packed = (uint64_t)(ptr_uint_t)user_data;
    int count = (int)(uint32_t)packed;
    if (memory_operand_bytes_enabled)
      dr_insert_clean_call(drcontext, bb, where, (void *)count_block_memory, false, 5,
                           packed_memory_writes ? raw_slot(RAW_TLS_STATE) : OPND_CREATE_INTPTR(NULL),
                           OPND_CREATE_INT32(count),
                           OPND_CREATE_INTPTR(first ? instr_get_app_pc(first) : NULL),
                           OPND_CREATE_INT32((int)(uint32_t)(packed >> 32)),
                           OPND_CREATE_INT32((int)suffix_memory_bytes(where)));
    else if (latency_bound_enabled && flat_inline && live_work)
      insert_live_entry(drcontext, bb, where, count, first ? instr_get_app_pc(first) : NULL, true,
                        (uint32_t)(packed >> 32));
    else if (latency_bound_enabled && flat_inline)
      insert_flat_latency_charge(drcontext, bb, where, count, (uint32_t)(packed >> 32));
    else if (latency_bound_enabled)
      dr_insert_clean_call(drcontext, bb, where, (void *)count_block_latency, false, 3,
                           OPND_CREATE_INT32(count),
                           OPND_CREATE_INTPTR(first ? instr_get_app_pc(first) : NULL),
                           OPND_CREATE_INT32((int)(uint32_t)(packed >> 32)));
    else if (flat_inline && (live_work || tls_live)) {
      app_pc pc = first ? instr_get_app_pc(first) : NULL;
      locality_site_t site;
      if (tls_live && pc && locality_site(drcontext, bb, count, &site)) {
        if (flags_dead)
          emit_tls_dead_entry(drcontext, bb, where, count, pc, NULL, &site);
        else
          emit_tls_live_entry(drcontext, bb, where, count, pc, NULL, &site);
        if (site.second)
          instrlist_meta_preinsert(bb, site.second, INSTR_CREATE_mov_st(
              drcontext, raw_slot(RAW_TLS_SECOND_INDEX), opnd_create_reg(site.reg)));
      } else
        insert_flat_live_charge(drcontext, bb, where, count, pc, flags_dead);
    } else if (flat_inline)
      insert_flat_charge(drcontext, bb, where, count);
    else if (inline_block) {
      insert_charge(drcontext, bb, where, count, first ? instr_get_app_pc(first) : NULL);
      if (!cache_probe_enabled())
        flags = DR_EMIT_STORE_TRANSLATIONS;
    } else
      dr_insert_clean_call(drcontext, bb, where, (void *)count_block, false, 2,
                           OPND_CREATE_INT32(count),
                           OPND_CREATE_INTPTR(first ? instr_get_app_pc(first) : NULL));
  }
  if (instr_is_app(where) && (deny_avx || deny_simd)) {
    enum cpu_policy_decision decision = cpu_policy_classify(where, deny_avx, deny_simd);
    if (decision != CPU_POLICY_ALLOW)
      dr_insert_clean_call_ex(drcontext, bb, where, (void *)cpu_feature_violation,
                           DR_CLEANCALL_READS_APP_CONTEXT |
                               DR_CLEANCALL_WRITES_APP_CONTEXT,
                           1, OPND_CREATE_INT32(decision));
  }
  bool checkpoint = instr_is_app(where) && instr_writes_memory(where);
#ifdef DURANTE_L1D_PROBE
  if (probe_l1d && probe_instrument(drcontext, bb, where, checkpoint, first_in_block, suffix) &&
      !memory_operand_bytes_enabled)
    checkpoint = false;
#endif
  if (checkpoint) {
    /* Only writes consume a packed checkpoint. Earlier inserted meta
     * instructions are skipped by the app-only span walk. */
    if (*packing == PACK_UNCHECKED)
      *packing = packed_checkpoints_fit(drcontext, bb) ? PACK_FITS : PACK_DISABLED;
    bool packed_fit = *packing == PACK_FITS;
    app_pc pc = instr_get_app_pc(where);
    app_pc next_pc = pc ? pc + instr_length(drcontext, where) : NULL;
    bool inline_write = cache_probe_enabled() || flat_inline;
#ifndef DURANTE_TEST_COUNT_LOCATIONS
    if (!inline_write && !latency_bound_enabled && static_text_site(pc))
      inline_write = select_inline_block(drcontext, bb, translating, &flags);
#endif
    if (memory_operand_bytes_enabled) {
      uint32_t suffix_bytes = suffix_memory_bytes(where);
      uint32_t operand_bytes = instruction_memory_bytes(where);
      if (!packed_memory_writes || !insert_packed_write(drcontext, bb, where, pc, next_pc, suffix,
                                                        packed_fit, suffix_bytes, operand_bytes))
        dr_insert_clean_call(drcontext, bb, where, (void *)before_write_memory, false, 5,
                             OPND_CREATE_INTPTR(pc), OPND_CREATE_INTPTR(next_pc),
                             OPND_CREATE_INT32(suffix), OPND_CREATE_INT32((int)suffix_bytes),
                             OPND_CREATE_INT32((int)operand_bytes));
    } else if ((!latency_bound_enabled || flat_inline) && inline_write &&
               insert_write_checkpoint(drcontext, bb, where, pc, next_pc, suffix, packed_fit)) {
      /* A flat checkpoint takes its block's bound when it is settled. */
      /* Flat layouts depend only on the block, so retranslation reproduces them. */
      if (!cache_probe_enabled() && !flat_inline)
        flags = DR_EMIT_STORE_TRANSLATIONS;
    } else
      dr_insert_clean_call(drcontext, bb, where, (void *)before_write, false, 3,
                           OPND_CREATE_INTPTR(pc), OPND_CREATE_INTPTR(next_pc),
                           OPND_CREATE_INT32(suffix));
  }
  if (rep_bytes_enabled && instr_is_app(where)) {
    const int op = instr_get_opcode(where);
    if (op == OP_rep_movs || op == OP_rep_stos) {
      int bytes = -1;
      reg_id_t count_reg = DR_REG_NULL;
      for (int i = 0; i < instr_num_dsts(where); ++i) {
        opnd_t dst = instr_get_dst(where, i);
        if (opnd_is_memory_reference(dst))
          bytes = opnd_size_in_bytes(opnd_get_size(dst));
      }
      for (int i = 0; i < instr_num_srcs(where); ++i) {
        opnd_t src = instr_get_src(where, i);
        if (opnd_is_reg(src) && (opnd_get_reg(src) == DR_REG_RCX ||
                                 opnd_get_reg(src) == DR_REG_ECX))
          count_reg = opnd_get_reg(src);
      }
      if (bytes != 1 && bytes != 2 && bytes != 4 && bytes != 8)
        fail("unknown REP MOVS/STOS element width");
#ifndef DURANTE_TEST_CHECKPOINT_IDENTITY
      if (tls_live && (count_reg == DR_REG_ECX || count_reg == DR_REG_RCX)) {
        unsigned spec = (unsigned)bytes | (op == OP_rep_stos ? REP_STORE : 0) |
                        (count_reg == DR_REG_ECX ? REP_ADDR32 : 0);
        dr_insert_clean_call_ex(drcontext, bb, where, (void *)observe_rep_tls,
                                DR_CLEANCALL_READS_APP_CONTEXT | DR_CLEANCALL_NOSAVE_XMM, 6,
                                opnd_create_reg(DR_REG_RDI), opnd_create_reg(DR_REG_RSI),
                                OPND_CREATE_INTPTR(instr_get_app_pc(where)), opnd_create_reg(DR_REG_RCX),
                                raw_slot(RAW_TLS_STATE), OPND_CREATE_INT32(spec));
      } else
#endif
      {
        dr_insert_clean_call_ex(drcontext, bb, where, (void *)observe_rep,
                                DR_CLEANCALL_READS_APP_CONTEXT, 7,
                                opnd_create_reg(DR_REG_RDI), opnd_create_reg(DR_REG_RSI),
                                OPND_CREATE_INTPTR(instr_get_app_pc(where)), opnd_create_reg(DR_REG_RCX),
                                OPND_CREATE_INT32(op), OPND_CREATE_INT32(bytes),
                                OPND_CREATE_INT32(count_reg));
      }
    } else if (op == OP_rep_cmps || op == OP_repne_cmps || op == OP_rep_scas ||
               op == OP_repne_scas || op == OP_rep_lods || op == OP_rep_ins ||
               op == OP_rep_outs) {
      dr_insert_clean_call_ex(drcontext, bb, where, (void *)observe_rep,
                              DR_CLEANCALL_READS_APP_CONTEXT, 7,
                              OPND_CREATE_INT32(0), OPND_CREATE_INT32(0),
                              OPND_CREATE_INTPTR(instr_get_app_pc(where)), OPND_CREATE_INT32(0),
                              OPND_CREATE_INT32(op),
                              OPND_CREATE_INT32(0),
                              OPND_CREATE_INT32(DR_REG_NULL));
    }
  }
  /* Last, so the store check is the final instrumentation before the store. */
  if (protect_meter) {
    if (instr_is_app(where))
      protect_instrument(drcontext, bb, where, translating, protect);
    else if (!instr_is_label(where))
      protect_forget_all(protect);
  }
  return flags;
}

/* drmgr.h hides DR's basic-block event so that drmgr can order the phases of
 * several users.  This client is drmgr's only basic-block user: it links no
 * other extension.  One DR event therefore runs drmgr's phases in drmgr's
 * order: the CPUID rewrite (app2app), then the analysis of the rewritten
 * block, then the insertion at each instruction, with the auto-predication
 * drmgr applies, and the first instruction taken when insertion starts.  This
 * avoids drmgr's per-block work: copying its callback lists under a lock,
 * allocating the analysis result, and calling through it per phase and
 * instruction.  drmgr's final pass marks application branches to instruction
 * targets as meta; the client inserts no such branch, so it is not needed.
 * Every other event stays with drmgr. */
#undef dr_register_bb_event
#undef dr_unregister_bb_event
static bool cpuid_rewrite;

static dr_emit_flags_t durante_bb_event(void *drcontext, void *tag, instrlist_t *bb,
                                        bool for_trace, bool translating) {
  dr_emit_flags_t flags = DR_EMIT_DEFAULT;
  if (cpuid_rewrite)
    flags |= durante_cpuid_app2app(drcontext, tag, bb, for_trace, translating);
  void *user_data = NULL;
  flags |= analyze_block(drcontext, tag, bb, for_trace, translating, &user_data);
  protect_block_t protect;
  protect_forget_all(&protect);
  bool packed = flat_inline || packed_memory_writes;
  pack_state_t packing = packed ? PACK_UNCHECKED : PACK_DISABLED;
  /* Decided on the application code before any instrumentation is inserted. */
  bool flags_dead = tls_live && entry_flags_dead(bb);
  uint remaining = (uint)(ptr_uint_t)user_data;
  bool in_emulation = false;
  instr_t *first = instrlist_first(bb), *next;
  for (instr_t *where = first; where != NULL; where = next) {
    next = instr_get_next(where);
    uint suffix = next_write_suffix(where, &remaining, &in_emulation);
    instrlist_set_auto_predicate(bb, instr_get_predicate(where));
    flags |= instrument_block(drcontext, tag, bb, where, where == first, translating,
                              user_data, &protect, &packing, suffix, flags_dead);
    instrlist_set_auto_predicate(bb, DR_PRED_NONE);
  }
#ifdef DURANTE_TEST_CHECKPOINT_IDENTITY
  if (packed && !translating) {
    /* The test also reports the span of blocks with no writes. */
    bool fits = packed_checkpoints_fit(drcontext, bb);
    if (packing != PACK_UNCHECKED && (packing == PACK_FITS) != fits)
      fail("packed checkpoint eligibility changed during instrumentation");
    __atomic_fetch_add(fits ? &identity_packed_blocks : &identity_unfit_blocks, 1,
                       __ATOMIC_RELAXED);
  }
#endif
  return flags;
}

static bool lifecycle_syscall(int number) {
  return x32_syscall(number) ||
         number == SYS_fork || number == SYS_vfork || number == SYS_clone ||
         number == SYS_execve || number == SYS_exit || number == SYS_exit_group
#ifdef SYS_clone3
         || number == SYS_clone3
#endif
#ifdef SYS_execveat
         || number == SYS_execveat
#endif
      ;
}
static bool input_syscall(int number) {
  return (tls_live || static_text_end) && (number == SYS_read || number == SYS_readv);
}
static bool filter_syscall(void *ctx, int number) {
  (void)ctx;
  return protect_meter || live_work || input_syscall(number) || lifecycle_syscall(number);
}
static bool pre_syscall_body(void *ctx, int number) {
  if (static_text_end && !__atomic_load_n(&static_text_revoked, __ATOMIC_ACQUIRE) &&
      (x32_syscall(number) || changes_static_text(ctx, number)))
    __atomic_store_n(&static_text_revoked, true, __ATOMIC_RELEASE);
  thread_data_t *d = thread_state(ctx);
  if (!d)
    fail("syscall without TLS");
  if (input_syscall(number) || (live_work && !lifecycle_syscall(number))) {
    if (input_syscall(number) && !d->received_stdin)
      d->pending_stdin_read = !d->child_pid && (uint32_t)dr_syscall_get_param(ctx, 0) == STDIN_FILENO;
    /* An intercepted syscall terminates its basic block. All prior charges
     * have passed replay correction and the syscall itself has been reached.
     * Flush before it can block indefinitely, even below the usual batch size.
     * Ordinary syscalls have no process lifecycle state to update. */
    if (live_work)
      publish_live_work(d, true);
    return true;
  }
  /* These transitions can escape the native x86-64 client. Reject them before
   * kernel entry or lifecycle bookkeeping; no process/image was created. */
  if ((deny_avx || deny_simd) && (x32_syscall(number) || number == SYS_execve
#ifdef SYS_execveat
                                || number == SYS_execveat
#endif
                                )) {
    dr_syscall_set_result(ctx, (reg_t)-EPERM);
    return false;
  }
  if (x32_syscall(number))
    unsupported_syscall_abi();
  bool unsupported = false;
  bool spawn = number == SYS_fork || number == SYS_vfork;
  bool exec = number == SYS_execve;
#ifdef SYS_execveat
  exec = exec || number == SYS_execveat;
#endif
  uint64_t flags = 0;
  if (number == SYS_clone)
    flags = (uint64_t)dr_syscall_get_param(ctx, 0);
#ifdef SYS_clone3
  if (number == SYS_clone3) {
    const void *args = (const void *)dr_syscall_get_param(ctx, 0);
    size_t size = (size_t)dr_syscall_get_param(ctx, 1);
    if (size < sizeof(flags) ||
        !dr_safe_read(args, sizeof(flags), &flags, NULL))
      unsupported = true;
  }
#endif
  if (number == SYS_clone
#ifdef SYS_clone3
      || number == SYS_clone3
#endif
  ) {
    spawn = (flags & CLONE_THREAD_FLAG) == 0;
    /* Non-thread shared-address-space clones have no isolated TLS accounting.
     */
    if (spawn && (flags & CLONE_VM_FLAG) && !(flags & CLONE_VFORK_FLAG))
      unsupported = true;
    /* The runtime fix restores cleared handlers for shared-VM spawn children.
     * Fork-style clone3 uses a separate signal initialization path. */
    if (spawn && (flags & CLONE_CLEAR_SIGHAND_FLAG) && !(flags & CLONE_VM_FLAG))
      unsupported = true;
  }
  if (d->child_pid && spawn)
    unsupported = true;
#ifdef DURANTE_L1D_PROBE
  if (probe_l1d && (spawn || exec))
    fail("cache probe requires a single process and image");
#endif
  if (spawn && (flags & CLONE_FILES_FLAG))
    unsupported = true;
  if ((deny_avx || deny_simd || protect_meter) && unsupported) {
    dr_syscall_set_result(ctx, (reg_t)-EPERM);
    return false;
  }
  if (unsupported)
    invalidate_live_work();
  d->pending_unsupported = unsupported;
  d->pending_syscall = number;
  d->pending_clone_flags = flags;
  d->pending_spawn = spawn;
  d->pending_exec = exec;
  dr_mutex_lock(state_lock);
  if (live_work) {
    /* At exit_group the runtime still runs each other thread's exit event,
     * which publishes that thread's remainder. Exec keeps the stricter rule. */
    if (exec && !d->child_pid && threads_started != threads_ended + 1)
      invalidate_live_work();
    publish_live_work(d, true);
  }
  if (number == SYS_exit_group ||
      (number == SYS_exit &&
       (d->child_pid || threads_started == threads_ended + 1))) {
    if (d->child_pid) {
      d->child_exit_seen = true;
      d->child_exit_code = (int)dr_syscall_get_param(ctx, 0) & 255;
    } else {
      app_exit_seen = true;
      app_exit_code = (int)dr_syscall_get_param(ctx, 0) & 255;
    }
  }
  if (exec)
    snapshot_event("exec_attempt", ctx, true);
  if (d->child_pid && d->child_exit_seen && !d->child_policy_exit)
    snapshot_event("end", ctx, false);
  if (d->child_pid && (exec || d->child_exit_seen) && d->child_file >= 0) {
    dr_close_file(d->child_file);
    d->child_file = -1;
  }
  dr_mutex_unlock(state_lock);
  return true;
}
/* Meter protection validates (and may refuse) the call before the lifecycle
 * bookkeeping, and replaces a parameter with its validated copy only once the
 * call will run. */
static bool pre_syscall(void *ctx, int number) {
  thread_data_t *d = protect_meter ? thread_state(ctx) : NULL;
  if (protect_meter) {
    if (!d)
      fail("syscall without TLS");
    if (!protect_pre_syscall(ctx, number, d))
      return false;
  }
  bool run = pre_syscall_body(ctx, number);
  if (d) {
    if (run)
      protect_apply_rewrite(ctx, d);
    else
      d->protect_param = -1;
  }
  return run;
}
static void post_syscall(void *ctx, int number) {
  if (protect_meter) {
    thread_data_t *protected_state = thread_state(ctx);
    if (!protected_state)
      fail("post syscall without TLS");
    protect_post_syscall(ctx, protected_state);
  }
  bool input = input_syscall(number);
  if (live_work && !input && !lifecycle_syscall(number))
    return;
  thread_data_t *d = thread_state(ctx);
  if (!d)
    fail("post syscall without TLS");
  ptr_int_t result = (ptr_int_t)dr_syscall_get_result(ctx);
  if (input) {
    if (d->pending_stdin_read && result > 0) {
      d->received_stdin = true;
      /* Align targets to the first successful stdin read, independently
       * of loader startup work. Keep the original grid for reads during
       * the initial fixed period. Leave the next sample and live publication
       * untouched. The following five or six gaps have room to reach the
       * same target without exceeding either limit on sampling density. */
      locality_state_t *s = &d->locality;
      if (tls_live && d->instructions >= LIVE_WORK_BATCH && !d->restart_pc &&
          !invalid_thread_work(d) &&
          d->instructions <= UINT64_MAX - 6 * LIVE_WORK_BATCH &&
          s->next - d->instructions <= LIVE_WORK_BATCH + 511) {
        s->align_target = d->instructions + 6 * LIVE_WORK_BATCH;
        s->align_steps = s->next - d->instructions <= LIVE_WORK_BATCH / 2 ? 6 : 5;
      }
    }
    d->pending_stdin_read = false;
    return;
  }
  dr_mutex_lock(state_lock);
  if (d->pending_spawn && result > 0) {
    char fields[192];
    dr_snprintf(fields, sizeof(fields),
                ",\"child_pid\":%d,\"syscall\":%d,\"supported\":%s",
                (int)result, number, d->pending_unsupported ? "false" : "true");
    route_event(d, "spawn", fields);
  }
  if (d->pending_exec) {
    char fields[96];
    dr_snprintf(fields, sizeof(fields), ",\"syscall\":%d,\"result\":%lld",
                number, (long long)result);
    route_event(d, "exec_failed", fields);
  }
  d->pending_syscall = -1;
  d->pending_spawn = false;
  d->pending_exec = false;
  d->pending_unsupported = false;
  dr_mutex_unlock(state_lock);
}
static dr_signal_action_t signal_event(void *ctx, dr_siginfo_t *info) {
  if (live_work_require_eligible)
    invalidate_live_work();
  thread_data_t *d = thread_state(ctx);
  if (protect_meter && d)
    protect_signal(ctx, d, info);
  if (!d || d->signals == UINT64_MAX)
    fail("signal accounting overflow");
  clear_pending_samples(d);
  ++d->signals;
  return DR_SIGNAL_DELIVER;
}
static void fork_init(void *ctx) {
  thread_data_t *inherited = thread_state(ctx);
  if (inherited && (inherited->pending_clone_flags & CLONE_FILES_FLAG))
    fail("shared-descriptor process clones are unsupported");
  if (inherited)
    inherited->protect_robust_head = 0; /* A new task has no robust list. */
  process_id_t parent = owner_pid;
  char previous[80];
  memcpy(previous, segment, sizeof(previous));
  if (report_file >= 0)
    dr_close_file(report_file);
  report_file = -1;
  /* DR synchronizes threads before fork, and pre_syscall releases our mutex
   * before the syscall. Keep the inherited mutex so process_exit frees it;
   * replacing it leaks its allocation in every forked child. Completed and
   * other-thread counters must still be reset. DR restores surviving TLS. */
  owner_pid = dr_get_process_id();
  total_instructions = total_signals = total_rep_bytes = total_rep_entries =
      total_unsupported_rep_entries = total_latency_bound_x16 = total_memory_operand_bytes = 0;
  total_rep_movs_bytes = total_rep_stos_bytes = total_rep_movs_entries =
      total_rep_stos_entries = 0;
  total_activity = (activity_counts_t){0};
  total_locality = (locality_counts_t){0};
  threads_started = 1;
  threads_ended = event_sequence = 0;
  accounting_error = app_exit_seen = report_written = false;
  __atomic_store_n(&replay_without_tls, 0, __ATOMIC_RELAXED);
  app_exit_code = 0;
  thread_data_t *d = thread_state(ctx);
  if (!d)
    fail("fork without surviving TLS");
  byte *stack = d->boundary_stack; /* The child inherits the thread's allocations. */
  memset(d, 0, sizeof(*d));
  d->boundary_stack = stack;
  d->protect_param = -1;
  d->child_file = -1;
  set_raw_accounting_state(d);
  clear_write_checkpoint(d); /* The slot still holds the parent's word. */
  set_boundary_state(ctx, d);
  set_fast_until(d, 0);
  open_stream("fork", parent, previous);
}
static void pre_detach(void) {
  invalidate_live_work();
  dr_mutex_lock(state_lock);
  event("detached", "");
  dr_mutex_unlock(state_lock);
}
static void process_exit(void) {
#ifdef DURANTE_TEST_CHECKPOINT_IDENTITY
  report_checkpoint_identity();
#endif
  if (dr_get_process_id() != owner_pid)
    return;
  dr_mutex_lock(state_lock);
  if (!report_written) {
    snapshot_event("end", NULL, false);
    report_written = true;
  }
  if (report_file >= 0) {
    dr_close_file(report_file);
    report_file = -1;
  }
  dr_mutex_unlock(state_lock);
#ifdef DURANTE_TEST_COUNT_LOCATIONS
  profile_dump();
  drmgr_unregister_module_unload_event(profile_module_unload);
#endif
  dr_unregister_bb_event(durante_bb_event);
  drmgr_unregister_thread_init_event(thread_init);
  drmgr_unregister_thread_exit_event(thread_exit);
  drmgr_unregister_pre_syscall_event(pre_syscall);
  drmgr_unregister_post_syscall_event(post_syscall);
  drmgr_unregister_signal_event(signal_event);
  drmgr_unregister_kernel_xfer_event(kernel_xfer);
  dr_unregister_durante_code_replay_event(code_replay);
  if (raw_tls_enabled) {
    drmgr_unregister_restore_state_ex_event(restore_state);
    dr_raw_tls_cfree(raw_tls_offset, raw_tls_slots);
  }
  drmgr_unregister_tls_field(tls_index);
#ifdef DURANTE_L1D_PROBE
  if (probe_l1d) {
    if (probe_partial_block || total_signals || !app_exit_seen || accounting_error)
      dr_fprintf(STDERR, "durante: incomplete cache probe measurement\n");
    else
      probe_exit();
  }
#endif
  drmgr_exit();
  dr_mutex_destroy(state_lock);
  for (int i = 0; i <= FLAT_ENTRY_CACHE; ++i) {
    if (flat_entries[i])
      dr_global_free(flat_entries[i], sizeof(*flat_entries[i]));
  }
  for (int i = 0; i <= FLAT_ENTRY_CACHE; ++i) {
    if (flat_live_entries[i])
      dr_global_free(flat_live_entries[i], sizeof(*flat_live_entries[i]));
    if (flat_latency_entries[i])
      dr_global_free(flat_latency_entries[i], sizeof(*flat_latency_entries[i]));
    if (flat_live_latency_entries[i])
      dr_global_free(flat_live_latency_entries[i], sizeof(*flat_live_latency_entries[i]));
  }
  for (int i = 0; i < 2; ++i)
    for (int j = 0; j < 2; ++j)
      if (flat_tls_entries[i][j])
        dr_global_free(flat_tls_entries[i][j], sizeof(*flat_tls_entries[i][j]));
  if (checkpoint_template)
    dr_global_free(checkpoint_template, sizeof(*checkpoint_template));
  if (packed_checkpoint_template)
    dr_global_free(packed_checkpoint_template, sizeof(*packed_checkpoint_template));
  if (boundary_routine)
    dr_nonheap_free(boundary_routine, dr_page_size());
  if (live_work)
    dr_unmap_file(live_work, sizeof(*live_work));
  if (cpu_policy_exit_pc)
    dr_raw_mem_free(cpu_policy_exit_pc, dr_page_size());
}
DR_EXPORT void dr_client_main(client_id_t id, int argc, const char *argv[]) {
  (void)id;
  dr_set_client_name("Durante process-tree BB work",
                     "https://dynamorio.org/");
  if (dr_durante_runtime_abi_version() != DR_DURANTE_RUNTIME_ABI_VERSION)
    fail("prepared runtime with code replay ABI 1 required");
  uint64 ignore_eflags;
  if (!dr_get_integer_option("cleancall_ignore_eflags", &ignore_eflags) || ignore_eflags)
    fail("prepared runtime with full clean-call flag preservation required");
  if (argc < 3 || strcmp(argv[1], "-outdir"))
    fail("usage: -c libdurante.so -outdir NEW_PRIVATE_DIRECTORY [-rep_bytes] "
         "[-disallow_cpu_feature avx|simd] [-cpuid_profile x86-64-v1|x86-64-v2] "
         "[-latency_bound [-memory_operand_bytes]] "
         "[-live_work_v1 OWNER_FILE [-live_work_require_eligible]] [-protect_meter] -- program");
  if (strlen(argv[2]) >= sizeof(outdir) || argv[2][0] != '/')
    fail("report directory must be absolute");
  memcpy(outdir, argv[2], strlen(argv[2]) + 1);
  const char *live_path = NULL;
  enum durante_cpuid_profile cpuid_profile = DURANTE_CPUID_NONE;
  for (int i = 3; i < argc; ++i) {
    if (strcmp(argv[i], "-rep_bytes") == 0 && !rep_bytes_enabled) {
      rep_bytes_enabled = true;
#ifdef DURANTE_L1D_PROBE
    } else if (strcmp(argv[i], "-probe_l1d") == 0 && !probe_l1d) {
      probe_l1d = true;
    } else if (strcmp(argv[i], "-probe_outer") == 0 && !probe_outer_requested) {
      probe_outer_requested = true;
#endif
    } else if (strcmp(argv[i], "-live_work_v1") == 0 && !live_path && i + 1 < argc) {
      live_path = argv[++i];
    } else if (strcmp(argv[i], "-live_work_require_eligible") == 0 && !live_work_require_eligible) {
      live_work_require_eligible = true;
    } else if (strcmp(argv[i], "-latency_bound") == 0 && !latency_bound_enabled) {
      latency_bound_enabled = true;
    } else if (strcmp(argv[i], "-memory_operand_bytes") == 0 && !memory_operand_bytes_enabled) {
      memory_operand_bytes_enabled = true;
    } else if (strcmp(argv[i], "-protect_meter") == 0 && !protect_meter) {
      protect_meter = true;
    } else if (strcmp(argv[i], "-protect_file") == 0 && i + 1 < argc &&
               protect_files < PROTECT_MAX_FILES) {
      char *end;
      const char *text = argv[++i];
      protect_file_dev[protect_files] = strtoull(text, &end, 10);
      if (end == text || *end != ':')
        fail("-protect_file takes DEV:INO");
      text = end + 1;
      protect_file_ino[protect_files] = strtoull(text, &end, 10);
      if (end == text || *end)
        fail("-protect_file takes DEV:INO");
      ++protect_files;
    } else if (strcmp(argv[i], "-disallow_cpu_feature") == 0 && i + 1 < argc) {
      const char *feature = argv[++i];
      if (strcmp(feature, "avx") == 0 && !deny_avx)
        deny_avx = true;
      else if (strcmp(feature, "simd") == 0 && !deny_simd)
        deny_simd = true;
      else
        fail("unknown or duplicate disallowed CPU feature");
    } else if (strcmp(argv[i], "-cpuid_profile") == 0 && i + 1 < argc &&
               cpuid_profile == DURANTE_CPUID_NONE) {
      cpuid_profile = durante_cpuid_profile_parse(argv[++i]);
      if (cpuid_profile == DURANTE_CPUID_NONE)
        fail("unknown CPUID profile");
    } else {
      fail("unknown or duplicate client option");
    }
  }
  if (memory_operand_bytes_enabled && !latency_bound_enabled)
    fail("memory operand bytes require -latency_bound");
#ifdef DURANTE_L1D_PROBE
#ifdef DURANTE_ML4_FIVE
  if (!probe_l1d || !probe_outer_requested || !rep_bytes_enabled || !latency_bound_enabled)
    fail("the five-feature probe requires -probe_l1d -probe_outer -rep_bytes -latency_bound");
#endif
  if (probe_outer_requested && (!probe_l1d || !probe_outer_init()))
    fail("-probe_outer requires -probe_l1d and its storage");
#endif
  if (live_work_require_eligible && !live_path)
    fail("-live_work_require_eligible requires -live_work_v1");
  if (protect_files && !protect_meter)
    fail("-protect_file requires -protect_meter");
  if (protect_meter) {
    if (memory_operand_bytes_enabled)
      fail("-protect_meter is incompatible with -memory_operand_bytes");
    protect_init();
  }
  if (live_path) {
    if (!rep_bytes_enabled)
      fail("live work requires -rep_bytes");
    open_live_work(live_path);
  }
  owner_pid = dr_get_process_id();
  if (cpuid_profile != DURANTE_CPUID_NONE) {
    /* Check the real processor before the first application instruction. */
    const char *missing = durante_cpuid_enable(cpuid_profile, cpuid_request_invalid);
    if (missing)
      fail(missing);
  }
  if (deny_avx || deny_simd) {
    cpu_policy_exit_pc = dr_raw_mem_alloc(dr_page_size(),
                                         DR_MEMPROT_READ | DR_MEMPROT_WRITE, NULL);
    if (!cpu_policy_exit_pc)
      fail("cannot allocate CPU policy exit");
    /* syscall; ud2. This page is translated as application code so the runtime
     * observes SYS_exit_group and restores shared-VM child lifecycle state. */
    memcpy(cpu_policy_exit_pc, "\x0f\x05\x0f\x0b", 4);
    if (!dr_memory_protect(cpu_policy_exit_pc, dr_page_size(),
                          DR_MEMPROT_READ | DR_MEMPROT_EXEC))
      fail("cannot protect CPU policy exit");
  }
  if (!drmgr_init())
    fail("extension initialization failed");
#ifdef DURANTE_TEST_COUNT_LOCATIONS
  if (!drmgr_register_module_unload_event(profile_module_unload))
    fail("test module lifetime registration failed");
#endif
  state_lock = dr_mutex_create();
#ifdef DURANTE_TEST_COUNT_LOCATIONS
  const bool flat_candidate = false; /* The location profile needs entry callbacks. */
#elif defined(DURANTE_TEST_FLAT_CACHE) && defined(DURANTE_L1D_PROBE)
  const bool flat_candidate = !memory_operand_bytes_enabled;
#elif defined(DURANTE_TEST_LATENCY_CALLBACK) && defined(DURANTE_L1D_PROBE)
  /* Isolate the existing non-flat accounting path in the graph cost experiment. */
  const bool flat_candidate = false;
#else
  /* Operand bytes still charge each block in the full entry callback. */
  const bool flat_candidate = !memory_operand_bytes_enabled && !cache_probe_enabled();
#endif
  bool memory_candidate = memory_operand_bytes_enabled && !cache_probe_enabled();
  raw_tls_slots = memory_candidate ? RAW_TLS_SLOTS : RAW_TLS_WRITE_BYTES;
  if (protect_meter)
    raw_tls_slots = RAW_TLS_PROTECT_SLOTS;
#ifdef DURANTE_TEST_CHECKPOINT_IDENTITY
  raw_tls_slots = RAW_TLS_IDENTITY_SLOTS;
#endif
  const bool tls_live_candidate = flat_candidate && !latency_bound_enabled && !protect_meter &&
                                  !cache_probe_enabled();
  if (tls_live_candidate)
    raw_tls_slots = RAW_TLS_LIVE_SLOTS;
  bool need_slots = flat_candidate || memory_candidate;
  raw_tls_enabled = need_slots &&
                    dr_raw_tls_calloc(&raw_tls_register, &raw_tls_offset, raw_tls_slots, 0);
  flat_inline = flat_candidate && raw_tls_enabled;
  /* Only the adaptive fallback selects entries by static text. */
  if (!flat_inline && live_work && !latency_bound_enabled && !cache_probe_enabled()) {
    module_data_t *main = dr_get_main_module();
    if (main) {
      find_static_text(main);
      dr_free_module_data(main);
    }
    if (static_text_end && !need_slots)
      raw_tls_enabled = dr_raw_tls_calloc(&raw_tls_register, &raw_tls_offset, raw_tls_slots, 0);
  }
  tls_live = tls_live_candidate && flat_inline;
  packed_memory_writes = memory_candidate && raw_tls_enabled;
  if (protect_meter && !flat_inline)
    fail("-protect_meter requires the flat inline client");
#ifdef DURANTE_TEST_FLAT_CACHE
  if (flat_candidate && cache_probe_enabled() && !flat_inline)
    fail("flat cache experiment requires raw TLS");
#endif
  tls_index = drmgr_register_tls_field();
  cpuid_rewrite = cpuid_profile != DURANTE_CPUID_NONE;
  if (!state_lock || tls_index < 0 ||
      !drmgr_register_thread_init_event(thread_init) ||
      !drmgr_register_thread_exit_event(thread_exit) ||
      !drmgr_register_pre_syscall_event(pre_syscall) ||
      !drmgr_register_post_syscall_event(post_syscall) ||
      !drmgr_register_signal_event(signal_event) ||
      !drmgr_register_kernel_xfer_event(kernel_xfer) ||
      (raw_tls_enabled && !drmgr_register_restore_state_ex_event(restore_state)))
    fail("event registration failed");
  dr_register_bb_event(durante_bb_event);
  dr_register_durante_code_replay_event(code_replay);
  open_stream("initial", 0, "");
  dr_register_filter_syscall_event(filter_syscall);
  dr_register_fork_init_event(fork_init);
  dr_register_pre_detach_event(pre_detach);
  dr_register_exit_event(process_exit);
  if (protect_meter)
    protect_audit_layout();
  if (live_work)
    __atomic_store_n(&live_work->ready, 1, __ATOMIC_RELEASE);
}
