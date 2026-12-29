"""Exercise actual client REP accounting and replay with minimal DR host stubs.

No replay implementation is copied or extracted. The temporary C translation
unit includes client/durante.c; section GC removes unrelated instrumentation.
Requires SDK headers (DURANTE_TEST_SDK or the normal repository SDK directory),
GCC and prlimit. The flat-entry test uses the SDK to encode and execute the
actual block instrumentation. No prepared runtime bundle is required.
"""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import tempfile
import unittest

from concurrent_spawn import cleanup_orphans, own_subreaper
from runtime_compat import run_process

ROOT = Path(__file__).resolve().parents[1]
# Leave wall time for the optimizer and assembler on a shared build host.
# run_process still caps CPU at 40 seconds. Execution deadlines are separate.
COMPILE_TIMEOUT_MS = 120_000

HARNESS = r'''
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define DURANTE_TEST_BLOCK_LATENCY_BOUND test_latency_bound
#include CLIENT_SOURCE

static uint32_t latency_bound_result;
static uint32_t test_latency_bound(void *drcontext, void *tag, instrlist_t *bb, uint instructions) {
    (void)drcontext; (void)tag; (void)bb; (void)instructions;
    return latency_bound_result;
}

static thread_data_t state, parent_state, child_state;
static thread_data_t *active = &state;
static int context_token;
static reg_t supplied_rcx;
static unsigned diagnostics;
static char record[4096];
/* Only IR representation/accessors are stubbed: the actual client's analysis
 * and suffix functions still decide how app/meta/emulation nodes are counted. */
typedef struct test_ir {
    int kind; /* 0 meta, 1 application, 2 emulation start, 3 emulation end */
    struct test_ir *next;
} test_ir;
#define CTX ((void *)&context_token)
#define PC(value) ((app_pc)(ptr_uint_t)(value))
#define START PC(0x1000)
#define WRITE PC(0x1010)
#define NEXT PC(0x1012)

instr_t *instrlist_first(instrlist_t *list) { return (instr_t *)list; }
instr_t *instr_get_next(instr_t *instruction) {
    return (instr_t *)((test_ir *)instruction)->next;
}
bool instr_is_app(instr_t *instruction) { return ((test_ir *)instruction)->kind == 1; }
bool instr_is_label(instr_t *instruction) { return ((test_ir *)instruction)->kind >= 2; }
bool drmgr_is_emulation_start(instr_t *instruction) { return ((test_ir *)instruction)->kind == 2; }
bool drmgr_is_emulation_end(instr_t *instruction) { return ((test_ir *)instruction)->kind == 3; }

void *dr_get_current_drcontext(void) { return CTX; }
void *drmgr_get_tls_field(void *ctx, int index) {
    (void)index;
    assert(ctx == CTX);
    return active;
}
bool dr_get_mcontext(void *ctx, dr_mcontext_t *mc) {
    assert(ctx == CTX);
    (void)mc;
    return false;
}
static void supply_rep(app_pc pc, int op, int bytes, int count_reg) {
    observe_rep(0, 0, pc, bytes ? supplied_rcx : 0, op, bytes, count_reg);
}
ssize_t dr_fprintf(file_t file, const char *format, ...) {
    (void)file;
    (void)format;
    ++diagnostics;
    return -1;
}
void dr_abort(void) { abort(); }
void dr_abort_with_code(int code) { (void)code; abort(); }
bool dr_set_mcontext(void *ctx, dr_mcontext_t *mc) { assert(ctx == CTX); (void)mc; return true; }
void reg_set_value(reg_id_t reg, dr_mcontext_t *mc, reg_t value) { (void)reg; (void)mc; (void)value; }
int dr_snprintf(char *buffer, size_t size, const char *format, ...) {
    va_list args;
    va_start(args, format);
    int length = vsnprintf(buffer, size, format, args);
    va_end(args);
    return length;
}
ssize_t dr_write_file(file_t file, const void *buffer, size_t length) {
    assert(file == 123 && length < sizeof(record));
    memcpy(record, buffer, length);
    record[length] = 0;
    return (ssize_t)length;
}
file_t dr_open_file(const char *path, uint flags) {
    (void)path;
    (void)flags;
    /* Snapshot tests supply an already-open child descriptor. */
    abort();
}

static reg_t syscall_result;
reg_t dr_syscall_get_result(void *ctx) {
    assert(ctx == CTX);
    return syscall_result;
}
void dr_mutex_lock(void *mutex) { assert(mutex == state_lock); }
void dr_mutex_unlock(void *mutex) { assert(mutex == state_lock); }

/* The scope fixture supplies its own ELF header and syscall arguments. */
bool dr_safe_read(const void *src, size_t size, void *dst, size_t *read) {
    memcpy(dst, src, size);
    if (read) *read = size;
    return true;
}
static reg_t syscall_args[6];
reg_t dr_syscall_get_param(void *ctx, int index) {
    assert(ctx == CTX && index >= 0 && index < 6);
    return syscall_args[index];
}

static void check_static_text_scope(void) {
    struct elf_fixture { Elf64_Ehdr header; Elf64_Phdr ph[2]; } image = {0};
    app_pc page = PC(0x401000), entry = page + 16;
    module_segment_data_t segments[] = {
        { (app_pc)&image, (app_pc)&image + sizeof(image), DR_MEMPROT_READ, 0 },
        { page, page + 4096, DR_MEMPROT_READ | DR_MEMPROT_EXEC, 4096 }
    };
    module_data_t main = { .start = segments[0].start, .entry_point = entry,
                           .num_segments = 2, .segments = segments };
    memcpy(image.header.e_ident, ELFMAG, SELFMAG);
    image.header.e_ident[EI_CLASS] = ELFCLASS64;
    image.header.e_ident[EI_DATA] = ELFDATA2LSB;
    image.header.e_machine = EM_X86_64;
    image.header.e_entry = (uintptr_t)entry;
    image.header.e_phoff = offsetof(struct elf_fixture, ph);
    image.header.e_phentsize = sizeof(Elf64_Phdr);
    image.header.e_phnum = 2;
    image.ph[0] = (Elf64_Phdr){ .p_type = PT_LOAD, .p_flags = PF_R | PF_X,
                                .p_vaddr = (uintptr_t)entry, .p_filesz = 64, .p_memsz = 64 };
    image.header.e_type = ET_DYN;
    find_static_text(&main);
    assert(!static_text_site(entry));
    image.header.e_type = ET_EXEC;
    unsigned dynamic_headers[] = { PT_INTERP, PT_DYNAMIC };
    for (size_t i = 0; i < 2; i++) {
        image.ph[1].p_type = dynamic_headers[i];
        find_static_text(&main);
        assert(!static_text_site(entry));
    }
    image.ph[1].p_type = PT_NULL;
    find_static_text(&main);
    assert(!static_text_site(page) && static_text_site(entry));
    assert(static_text_site(entry + 63) && !static_text_site(entry + 64));
    syscall_args[0] = (reg_t)page + 4096;
    syscall_args[1] = 4096;
    assert(!changes_static_text(CTX, SYS_mprotect));
    syscall_args[0] = (reg_t)page;
    assert(changes_static_text(CTX, SYS_mprotect));
    static_text_revoked = true;
    assert(!static_text_site(entry));
}

static void reset(void) {
    memset(&state, 0, sizeof(state));
    memset(&parent_state, 0, sizeof(parent_state));
    memset(&child_state, 0, sizeof(child_state));
    active = &state;
    supplied_rcx = diagnostics = 0;
    record[0] = 0;
    total_instructions = total_signals = total_rep_bytes = total_rep_entries = 0;
    total_unsupported_rep_entries = 0;
    total_rep_movs_bytes = total_rep_stos_bytes = 0;
    total_rep_movs_entries = total_rep_stos_entries = 0;
    rep_bytes_enabled = true;
    flat_inline = false;
    latency_bound_enabled = false;
    total_latency_bound_x16 = 0;
    latency_bound_result = 0;
    threads_started = 1;
    threads_ended = event_sequence = file_bytes = 0;
    accounting_error = false;
    app_exit_seen = true;
    app_exit_code = 0;
    owner_pid = 100;
    report_file = 123;
    strcpy(segment, "parent");
    __atomic_store_n(&replay_without_tls, 0, __ATOMIC_RELAXED);
}

static void snapshot(bool expected_valid) {
    snapshot_event("exec_attempt", CTX, true);
    assert(strstr(record, expected_valid ? "\"valid\":true" : "\"valid\":false"));
    assert(strstr(record, expected_valid ? "\"accounting_error\":false" :
                                         "\"accounting_error\":true"));
}

static void assert_rep_counts(const thread_data_t *data, uint64_t movs_bytes,
                              uint64_t stos_bytes, uint64_t movs_entries,
                              uint64_t stos_entries) {
    assert(data->rep_movs_bytes == movs_bytes && data->rep_stos_bytes == stos_bytes);
    assert(data->rep_movs_entries == movs_entries && data->rep_stos_entries == stos_entries);
    assert(data->rep_bytes == movs_bytes + stos_bytes);
    assert(data->rep_entries == movs_entries + stos_entries);
}

static void assert_record_breakdown(uint64_t movs_bytes, uint64_t stos_bytes,
                                   uint64_t movs_entries, uint64_t stos_entries) {
    char expected[256];
    int length = snprintf(expected, sizeof(expected),
        "\"rep_movs_bytes\":%llu,\"rep_stos_bytes\":%llu,"
        "\"rep_movs_entries\":%llu,\"rep_stos_entries\":%llu,",
        (unsigned long long)movs_bytes, (unsigned long long)stos_bytes,
        (unsigned long long)movs_entries, (unsigned long long)stos_entries);
    assert(length > 0 && (size_t)length < sizeof(expected));
    assert(strstr(record, expected));
    assert(!strstr(record, "\"rep_breakdown\":"));
}

static void assert_rep_unchanged(const thread_data_t *before) {
    assert(state.rep_bytes == before->rep_bytes && state.rep_entries == before->rep_entries);
    assert(state.rep_movs_bytes == before->rep_movs_bytes);
    assert(state.rep_stos_bytes == before->rep_stos_bytes);
    assert(state.rep_movs_entries == before->rep_movs_entries);
    assert(state.rep_stos_entries == before->rep_stos_entries);
    assert(state.unsupported_rep_entries == before->unsupported_rep_entries);
}

static void arm_rep(void) {
    state.instructions = 100;
    count_block(7, START);
    before_write(WRITE, NEXT, 3);
    supplied_rcx = 10;
    supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
    assert(state.rep_bytes == 10 && state.rep_entries == 1);
    assert_rep_counts(&state, 10, 0, 1, 0);
    code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
    assert(state.instructions == 104 && state.restart_pc == WRITE);
    assert(!state.replay_error && !state.restart_entered);
}

/* Flat code keeps its write checkpoint in the raw TLS word: an entry stores
 * zero and a write stores the packed word. Callbacks settle it. */
static reg_t flat_slots[RAW_TLS_SLOTS];
static void flat_mode(void) {
    flat_inline = raw_tls_enabled = true;
    raw_tls_offset = 0;
    memset(flat_slots, 0, sizeof(flat_slots));
    state.raw_tls_base = (byte *)flat_slots;
}
static void flat_write(app_pc pc, app_pc next_pc, int suffix) {
    uint64_t word;
    assert(pack_write_checkpoint(pc, next_pc, suffix, &word));
    flat_slots[RAW_TLS_WRITE] = word;
}

/* Model the completed-entry latch and charge for state-callback tests. */
static void flat_enter(uint64_t count) {
    check_flat_counter(active);
    active->entry_base = active->instructions;
    active->instructions += count;
    assert(write_word(active));
    *write_word(active) = 0;
}

/* The live flat entry: the prefix saves the countdown, a negative one takes
 * the boundary callback, and otherwise the inline body only counts it down.
 * The count itself lags until a callback settles it. */
static void flat_live_enter(int count, app_pc pc) {
    active->entry_room = active->live_room;
    if (active->live_room < 0) {
        charge_boundary(count, pc);
        return;
    }
    active->live_room -= count;
    assert(write_word(active));
    *write_word(active) = 0;
}

static void enter_rep(void) {
    count_block(3, WRITE);
    assert(state.restart_entered && state.restart_pc == WRITE);
    before_write(WRITE, NEXT, 3);
    supplied_rcx = 6;
}

static void check_dispatch_history(void) {
    enum { PRIOR = 2, MISS = 35, HIT = 8, LAST_TWO = 19, CONSTANT = 3 };
    activity_tables_t tables = {0};
    thread_data_t d = {.activity.tables = &tables};
    activity_state_t *s = &d.activity;
    dispatch_state_t *t = &s->dispatch;
    *t = (dispatch_state_t){.pc = START, .first = PC(0x2013), .second = PC(0x3027)};
    app_pc third = PC(0x4031);
    for (unsigned i = 0; i < PRIOR; ++i)
        assert(dispatch_cycles(&tables, t, third) == MISS);
    /* Different addresses with the same offsets train the same pair.
     * Swapping those offsets selects a different history slot. */
    t->first = PC(0x5067);
    t->second = PC(0x60c3);
    assert(dispatch_cycles(&tables, t, third) == MISS);
    t->first = PC(0x5063);
    t->second = PC(0x60c7);
    for (unsigned i = 0; i < 512; ++i)
        assert(dispatch_cycles(&tables, t, third) == HIT);
    /* The origin and predicted third target still require full PC equality. */
    assert(dispatch_cycles(&tables, t, PC(0x4041)) == MISS);
    for (unsigned i = 0; i < PRIOR; ++i)
        assert(dispatch_cycles(&tables, t, third) == MISS);
    assert(dispatch_cycles(&tables, t, third) == HIT);
    t->pc = WRITE;
    assert(dispatch_cycles(&tables, t, third) == MISS);
    assert(dispatch_cycles(&tables, t, t->second) == LAST_TWO);
    t->first = t->second;
    assert(dispatch_cycles(&tables, t, t->second) == CONSTANT);

    /* A reset cancels a partial trace and any learned predictions, but
     * preserves the delay from previously completed observations. */
    t->first = PC(0x201f);
    t->second = PC(0x302f);
    for (unsigned i = 0; i < PRIOR; ++i)
        assert(dispatch_cycles(&tables, t, third) == MISS);
    t->delay_x4 = 7;
    clear_pending_samples(&d);
    assert(!t->pc && t->delay_x4 == 7);
    for (unsigned i = 0; i < DISPATCH_SLOTS; ++i)
        assert(!tables.dispatch[i].pc);
    t->pc = WRITE;
    t->first = PC(0x201f);
    t->second = PC(0x302f);
    assert(dispatch_cycles(&tables, t, third) == MISS);

    /* Use the dispatch block's length even for a one-instruction destination. */
    t->at_target = true;
    t->count = 5;
    follow_dispatch(&d, PC(0x5072), 1, false);
    assert(!t->pc && t->delay_x4 == 7 + load_charge(MISS, 5));
    s->sum.blocks = 1;
    s->sum.load_delay_x4 = 41;
    s->chain_extra_x4 = 11;
    s->buffer_delay_x4 = 13;
    activity_counts_t total = {0};
    assert(add_thread_activity(&total, s) && total.load_delay_x4 == 41 + 11 + 13 + t->delay_x4);
    assert(s->sum.load_delay_x4 == 41);
    *t = (dispatch_state_t){.pc = START, .count = 5, .at_target = true, .first = WRITE,
                            .second = NEXT, .delay_x4 = UINT64_MAX - 1};
    follow_dispatch(&d, third, 1, false);
    assert(!t->pc && t->delay_x4 == UINT64_MAX && !d.counter_overflows);
    total = (activity_counts_t){0};
    assert(add_thread_activity(&total, s) && total.load_delay_x4 == PRESSURE_LIMIT);
    assert(s->sum.load_delay_x4 == 41 && t->delay_x4 == UINT64_MAX);
}

static void check_dispatch_interruptions(void) {
    activity_tables_t tables = {0};
    reg_t slots[RAW_TLS_LIVE_SLOTS] = {0};
    const uint64_t transfer = (uint64_t)DISPATCH_TARGET << 32;
    enum { MISSING, WRONG_COUNT, WRONG_AUX, NEW_SAMPLE, NEW_TRANSFER, NO_PC,
           ZERO_COUNT, NO_TABLE, INVALID, CLEARED, LAST_STEP };
    for (int mode = MISSING; mode <= LAST_STEP; ++mode) {
        thread_data_t d = {.raw_tls_base = (byte *)slots, .activity.tables = &tables};
        dispatch_state_t *t = &d.activity.dispatch;
        slots[RAW_TLS_FLOW] = transfer;
        follow_dispatch(&d, START, 5, true);
        assert(t->pc == START && t->at_target && !t->first && !t->second);
        follow_dispatch(&d, WRITE, 1, false);
        assert(t->first == WRITE && !t->at_target);
        /* A transfer at a different PC cannot stand in for a return.
         * The first destination consumes one step of each gap. */
        for (unsigned i = 1; i < DISPATCH_LIMIT - 1; ++i)
            follow_dispatch(&d, NEXT, 5, false);
        assert(t->pc == START && !t->at_target && t->first == WRITE && !t->second && !t->delay_x4);
        if (mode == MISSING) {
            follow_dispatch(&d, NEXT, 5, false);
            assert(!t->pc && !t->delay_x4);
            continue;
        }
        follow_dispatch(&d, START, 5, false);
        assert(t->at_target && !t->steps && !t->delay_x4);
        follow_dispatch(&d, NEXT, 3, false);
        assert(t->second == NEXT && !t->delay_x4);
        if (mode == WRONG_AUX)
            slots[RAW_TLS_FLOW] = transfer | (UINT64_C(1) << 32);
        follow_dispatch(&d, START, mode == WRONG_COUNT ? 6 : 5, false);
        if (mode == WRONG_COUNT || mode == WRONG_AUX) {
            assert(!t->pc && !t->delay_x4);
            continue;
        }
        assert(t->pc == START && t->at_target && !t->delay_x4);
        if (mode == NO_TABLE)
            d.activity.tables = NULL;
        if (mode == INVALID)
            d.replay_error = 1;
        if (mode == NEW_SAMPLE)
            slots[RAW_TLS_FLOW] = 0;
        if (mode == CLEARED)
            clear_pending_samples(&d);
        else
            follow_dispatch(&d, mode == NO_PC ? NULL : WRITE, mode == ZERO_COUNT ? 0 : 2,
                            mode == NEW_SAMPLE || mode == NEW_TRANSFER);
        if (mode == NEW_TRANSFER)
            assert(t->pc == WRITE && t->count == 2 && t->at_target && !t->first && !t->second);
        else
            assert(!t->pc);
        assert((t->delay_x4 != 0) == (mode == LAST_STEP));
    }
}

int main(int argc, char **argv) {
    assert(argc == 2);
    reset();
    const char *test = argv[1];
    if (!strcmp(test, "static-text-scope")) {
        check_static_text_scope();
    } else if (!strcmp(test, "dispatch-history")) {
        check_dispatch_history();
    } else if (!strcmp(test, "dispatch-interruptions")) {
        check_dispatch_interruptions();
    } else if (!strcmp(test, "buffer-transfers")) {
        assert(!filter_syscall(CTX, SYS_write));
        tls_live = true;
        assert(filter_syscall(CTX, SYS_writev) && filter_syscall(CTX, SYS_pread64));
        assert(!filter_syscall(CTX, SYS_getpid));
        syscall_result = (reg_t)-9;
        post_syscall(CTX, SYS_readv);
        syscall_result = 0;
        post_syscall(CTX, SYS_write);
        assert(!state.activity.buffer_seen);
        syscall_result = 1;
        post_syscall(CTX, SYS_read);
        post_syscall(CTX, SYS_writev);
        assert(!state.activity.buffer_delay_x4);
        syscall_result = 256;
        post_syscall(CTX, SYS_pread64);
        post_syscall(CTX, SYS_pwrite64);
        assert(state.activity.buffer_delay_x4 == 23);
        state.instructions = 40960;
        state.activity.sum.blocks = 10;
        state.activity.sum.load_delay_x4 = 1;
        state.pending_syscall = SYS_execve;
        state.pending_exec = true;
        snapshot(true);
        assert(strstr(record, "\"activity_load_delay_x4\":24,"));
        syscall_result = (reg_t)-2;
        post_syscall(CTX, SYS_execve);
        assert(!state.pending_exec && state.activity.sum.load_delay_x4 == 1);
        syscall_result = 1;
        post_syscall(CTX, SYS_readv);
        assert(add_thread(&state));
        assert(total_activity.load_delay_x4 == 33);
        activity_counts_t dst = {0};
        activity_state_t full = {.buffer_delay_x4 = UINT64_MAX};
        assert(add_thread_activity(&dst, &full) && !dst.load_delay_x4);
        full.sum.blocks = 1;
        full.sum.load_delay_x4 = 2011;
        assert(add_thread_activity(&dst, &full) && dst.load_delay_x4 == 2048);
        full.sum.load_delay_x4 = 2049;
        assert(!add_thread_activity(&dst, &full) && dst.load_delay_x4 == 2048);
        state.activity.buffer_delay_x4 = UINT64_MAX - 13;
        note_transfer(&state, BUFFER_WRITE);
        assert(state.counter_overflows && !add_thread(&state));
    } else if (!strcmp(test, "indexed-first-write")) {
        tls_live = true;
        activity_state_t *s = &state.activity;
        reg_t stack[17] = {0};
        state.boundary_stack_top = (void *)(stack + 17);
        stack[15] = 0x200000; /* RAX */
        const uint32_t flow = INDEXED_UPDATE | (2u << 4) | (2u << 8); /* [RAX + RDX * 4] */
        stack[13] = UINT32_MAX;
        track_indexed_write(&state, START, flow, 0);
        track_indexed_write(&state, START, flow, 49);
        track_indexed_write(&state, NULL, flow, 12);
        assert(!s->indexed[0].pc);
        track_indexed_write(&state, START, flow, 12);
        assert(s->indexed[0].pc == START && !s->indexed[0].visits);
        /* Ignore the first entry and an index too large for a table. */
        stack[13] = (uint64_t)UINT32_MAX + 1;
        track_indexed_write(&state, START, flow, 12);
        for (unsigned i = 0; i < 16; ++i) {
            stack[13] = ((i * 7) % 16) * 1024;
            assert(!indexed_floor(s));
            track_indexed_write(&state, START, flow, 12);
        }
        indexed_site_t *p = &s->indexed[0];
        assert(p->visits == 16 && p->first == 0 && p->last == 15);
        assert(indexed_floor(s) == 48 * 16);
        indexed_site_t saved = *p;
        p->occupied = 11;
        assert(!indexed_floor(s));
        p->occupied = 12;
        assert(indexed_floor(s) == 48 * 16);
        p->rising = 1;
        assert(!indexed_floor(s));
        p->rising = 2;
        p->falling = 1;
        assert(!indexed_floor(s));
        p->falling = 2;
        p->last = 65535;
        assert(indexed_floor(s) == 48 * (16 * LIVE_WORK_BATCH / 12));
        p->probes = 199;
        p->hits = 5;
        assert(indexed_floor(s) == 48 * 99);
        p->hits = 4;
        assert(indexed_floor(s) == 48 * 199);
        p->hits = 3;
        assert(indexed_floor(s) == 48 * (16 * LIVE_WORK_BATCH / 12));
        p->count = 0;
        assert(!indexed_floor(s));
        p->count = 12;
        s->sum.blocks = 17;
        activity_counts_t counts = {0};
        assert(add_thread_activity(&counts, s) && counts.load_delay_x4 == 17 * PRESSURE_LIMIT);
        *p = saved;
        /* A new table at the same code site never extends the old span.
         * Occupied slots keep their evidence even when the table fills. */
        for (unsigned i = 1; i <= INDEXED_SITES; ++i) {
            stack[15] += 1 << 24;
            track_indexed_write(&state, START, flow, 12);
        }
        assert(p->pc == saved.pc && p->base == saved.base && p->visits == saved.visits &&
               p->probes == saved.probes && p->first == saved.first && p->last == saved.last);
        s->indexed[1] = saved;
        s->indexed[1].pc = WRITE;
        s->indexed[1].last = 14;
        assert(indexed_floor(s) == 48 * 16);
        s->swept_lo = p->base + 16 * 4096;
        s->swept_hi = s->swept_lo + 4096;
        assert(indexed_floor(s) == 48 * 16);
        --s->swept_lo;
        assert(indexed_floor(s) == 48 * 15);
        s->swept_lo -= 4096;
        assert(!indexed_floor(s));
        s->swept_lo = s->swept_hi = 0;
        s->sum.addresses = 3;
        s->sum.regions = 2;
        s->sum.write_evictions = 1;
        assert(indexed_floor(s) == 723);
        s->sum.load_delay_x4 = 724;
        s->buffer_delay_x4 = 9;
        counts = (activity_counts_t){0};
        assert(add_thread_activity(&counts, s) && counts.load_delay_x4 == 733);
        s->sum.load_delay_x4 = 0;
        state.instructions = 17 * LIVE_WORK_BATCH;
        state.pending_syscall = SYS_execve;
        state.pending_exec = true;
        snapshot(true);
        assert(strstr(record, "\"activity_load_delay_x4\":732,"));
        syscall_result = (reg_t)-2;
        post_syscall(CTX, SYS_execve);
        assert(!s->sum.load_delay_x4);
        assert(add_thread(&state) && total_activity.load_delay_x4 == 732);
    } else if (!strcmp(test, "short-indexed")) {
        assert(!touched_pages(0, 1) && !touched_pages(64, 0));
        assert(touched_pages(4096, 4096) == 2589);
        assert(touched_pages(128, 4096) == 128);
        assert(touched_pages(1u << 23, 20) == 20);
        tls_live = true;
        reg_t slots[RAW_TLS_LIVE_SLOTS] = {0}, stack[17] = {0};
        state.raw_tls_base = (byte *)slots;
        state.boundary_stack_top = (void *)(stack + 17);
        stack[15] = 0x200000;
        unsigned guard = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 8;
        uint64_t flow = INDEXED_UPDATE | (2u << 4) | (2u << 8);
        indexed_trace_t *t = &state.activity.short_writes;
        /* Enter from a register-only bounds check. Extra visits do not
         * advance the ordinary clock, even when a target coincides. */
        for (int stop = 0; stop < 7; ++stop) {
            memset(t, 0, sizeof(*t));
            state.instructions = 100;
            slots[RAW_TLS_FLOW] = 0;
            slots[RAW_TLS_BOUNDARY_COUNT] = guard | ((uint64_t)ACT_COMPUTE << 32);
            follow_short_writes(&state, START, guard, 8, true);
            assert(t->after_guard && !t->active);
            state.instructions = 103;
            slots[RAW_TLS_FLOW] = flow << 32;
            follow_short_writes(&state, WRITE, 0, 3, false);
            assert(!t->after_guard && t->active == 1 && !t->next);
            state.instructions = 111;
            slots[RAW_TLS_FLOW] = 0;
            follow_short_writes(&state, START, guard, 8, false);
            assert(t->period == 11 && t->next == 114);
            slots[RAW_TLS_FLOW] = flow << 32;
            state.instructions = t->next;
            if (stop == 0)
                ++state.instructions;
            if (stop == 1)
                ++stack[15];
            if (stop == 2)
                slots[RAW_TLS_FLOW] = 0;
            if (stop == 3)
                clear_pending_samples(&state);
            if (stop == 4)
                stack[13] = (uint64_t)UINT32_MAX + 1;
            follow_short_writes(&state, stop == 5 ? NEXT : WRITE, 0, 3, true);
            stack[15] = 0x200000;
            stack[13] = 0;
            if (stop < 6)
                assert(!t->active && !t->iterations[0] && !t->sites[0].visits);
        }
        assert(t->iterations[0] == 1 && t->sites[0].visits == 1);
        for (unsigned i = 1; i < 256; ++i) {
            assert(t->active && t->step >= 16 && t->step <= 47);
            state.instructions = t->next;
            stack[13] = ((i * 73) % 257) * 16384;
            follow_short_writes(&state, WRITE, 0, 3, false);
            assert(103 + 11u * t->iterations[0] == state.instructions);
        }
        assert(!t->active && t->sites[0].visits == 256 && !state.activity.sum.blocks);
        follow_short_writes(&state, WRITE, 0, 3, true);
        assert(!t->active && !t->sites[1].pc);
        assert(indexed_floor(&state.activity) > 30000);
        activity_counts_t counts = {0};
        state.activity.sum.blocks = 1;
        assert(add_thread_activity(&counts, &state.activity) && counts.load_delay_x4 == 2048);
        state.activity.swept_lo = stack[15];
        state.activity.swept_hi = stack[15] + (1u << 24);
        assert(!indexed_floor(&state.activity));
        state.activity.swept_hi = 0;
        /* A longer ordinary history can reveal that the table was hot. */
        state.activity.indexed[0] = t->sites[0];
        state.activity.indexed[0].occupied = 2;
        assert(!indexed_floor(&state.activity));
    } else if (!strcmp(test, "sweep-settlement")) {
        /* Pressure is in x128 units. Load delay and the floor use x4.
         * Include both sides of the conversion boundary and a prior
         * delay larger than the remaining shortfall. */
        for (unsigned pressure = 31; pressure <= 33; ++pressure) {
            for (unsigned delay = 12; delay <= 19; ++delay) {
                activity_state_t s = {.sweep_floor_x4 = 46, .sweep_regions = 1,
                                      .sweep_pressure_x128 = pressure};
                s.sum = (activity_counts_t){.blocks = 4, .addresses = 2, .regions = 1,
                    .write_evictions = 1, .pressure_x128 = pressure + 512, .load_delay_x4 = delay};
                settle_sweep(&s);
                unsigned due = 16 - pressure / 32;
                assert(s.sum.load_delay_x4 == (delay > due ? delay : due));
                activity_counts_t saved = s.sum;
                settle_sweep(&s);
                assert(!memcmp(&s.sum, &saved, sizeof(saved)));
            }
        }

        /* The fallback can exceed, tie or fall below the matched
         * insertion credit. Never add both, or refund a hot page twice. */
        for (unsigned regions = 6; regions <= 14; ++regions) {
            for (unsigned hits = 0; hits <= 3; ++hits) {
                activity_state_t s = {.sweep_floor_x4 = 192, .sweep_regions = hits};
                s.sum = (activity_counts_t){.blocks = 24, .addresses = 20, .regions = regions,
                                             .pressure_x128 = 8192};
                unsigned credit = 2 * regions > 13 * hits ? 2 * regions : 13 * hits;
                settle_sweep(&s);
                assert(s.sum.load_delay_x4 == 192 - 40 - credit);
            }
        }
        tls_live = true;
        state.instructions = 40960;
        state.activity.sum.blocks = 10;
        note_sweep(&state.activity, 4096, 4096 + 65536);
        state.pending_syscall = SYS_execve;
        state.pending_exec = true;
        snapshot(true);
        assert(strstr(record, "\"activity_load_delay_x4\":512,"));
        syscall_result = (reg_t)-2;
        post_syscall(CTX, SYS_execve);
        assert(!state.pending_exec && strstr(record, "\"event\":\"exec_failed\""));
        threads_started = 2;
        state.activity.sum.pressure_x128 = 32768;
        state.instructions += 40960;
        state.activity.sum.blocks += 10;
        assert(add_thread(&state));
        assert(total_activity.load_delay_x4 == 512);
        ++threads_ended;

        /* No exec checkpoint. Settle the second thread independently,
         * before the existing pressure can cover its shortfall. */
        thread_data_t other = {.instructions = 8192};
        other.activity.sum.blocks = 2;
        note_sweep(&other.activity, 4096, 4096 + 65536);
        assert(add_thread(&other));
        ++threads_ended;
        assert(total_activity.load_delay_x4 == 1024);
        snapshot_event("end", NULL, false);
        assert(strstr(record, "\"valid\":true") && strstr(record, "\"activity_load_delay_x4\":1024,"));
    } else if (!strcmp(test, "returning-lifecycle")) {
        state.pending_syscall = SYS_fork;
        state.pending_spawn = true;
        syscall_result = 201;
        post_syscall(CTX, SYS_fork);
        assert(strstr(record, "\"event\":\"spawn\"") && strstr(record, "\"child_pid\":201,"));
        assert(!state.pending_spawn && state.pending_syscall == -1);
    } else if (!strcmp(test, "suffix")) {
        test_ir nodes[6] = {{1, NULL}, {0, NULL}, {1, NULL},
                            {0, NULL}, {1, NULL}, {0, NULL}};
        for (unsigned i = 0; i + 1 < sizeof(nodes) / sizeof(nodes[0]); ++i)
            nodes[i].next = &nodes[i + 1];
        void *count = NULL;
        analyze_block(CTX, START, (instrlist_t *)nodes, false, false, &count);
        assert((ptr_uint_t)count == 3);
        uint remaining = (uint)(ptr_uint_t)count;
        bool in_emulation = false;
        for (unsigned i = 0; i < 6; ++i) {
            const uint expected[] = {3, 2, 2, 1, 1, 0};
            assert(next_write_suffix((instr_t *)&nodes[i], &remaining, &in_emulation) == expected[i]);
        }
        assert(remaining == 0 && !in_emulation);
        /* A physical write inside a one-instruction emulation region cannot
         * borrow the count of an unrelated following application instruction. */
        nodes[0].kind = 2;
        nodes[3].kind = 3;
        analyze_block(CTX, START, (instrlist_t *)nodes, false, false, &count);
        assert((ptr_uint_t)count == 2);
        remaining = (uint)(ptr_uint_t)count;
        for (unsigned i = 0; i < 6; ++i) {
            const uint expected[] = {2, 0, 0, 0, 1, 0};
            assert(next_write_suffix((instr_t *)&nodes[i], &remaining, &in_emulation) == expected[i]);
        }
        assert(remaining == 0 && !in_emulation);
        /* DR_EMULATE_REST_OF_BLOCK can leave the physical tail without an end marker. */
        nodes[3].kind = 0;
        analyze_block(CTX, START, (instrlist_t *)nodes, false, false, &count);
        assert((ptr_uint_t)count == 1);
        remaining = (uint)(ptr_uint_t)count;
        for (unsigned i = 0; i < 6; ++i)
            assert(next_write_suffix((instr_t *)&nodes[i], &remaining, &in_emulation) == (i == 0));
        assert(remaining == 0 && in_emulation);
    } else if (!strcmp(test, "rep-breakdown-mixed")) {
        state.instructions = 1;
        supplied_rcx = 7;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        supplied_rcx = 3;
        supply_rep(NEXT, OP_rep_stos, 4, DR_REG_RCX);
        supplied_rcx = 0;
        supply_rep(WRITE, OP_rep_movs, 8, DR_REG_RCX);
        supply_rep(NEXT, OP_rep_stos, 2, DR_REG_ECX);
        assert_rep_counts(&state, 7, 12, 2, 2);
        const int unsupported[] = {OP_rep_cmps, OP_repne_cmps, OP_rep_scas,
            OP_repne_scas, OP_rep_lods, OP_rep_ins, OP_rep_outs};
        for (unsigned i = 0; i < sizeof(unsupported) / sizeof(unsupported[0]); ++i)
            supply_rep(WRITE, unsupported[i], 0, DR_REG_NULL);
        assert(!state.rep_error && state.unsupported_rep_entries == 7);
        assert_rep_counts(&state, 7, 12, 2, 2);
        snapshot(true);
        assert_record_breakdown(7, 12, 2, 2);
    } else if (!strcmp(test, "rep-breakdown-widths")) {
        const int opcodes[] = {OP_rep_movs, OP_rep_stos};
        const int widths[] = {1, 2, 4, 8};
        const int registers[] = {DR_REG_RCX, DR_REG_ECX};
        for (unsigned op = 0; op < 2; ++op) {
            for (unsigned width = 0; width < 4; ++width) {
                for (unsigned reg = 0; reg < 2; ++reg) {
                    reset();
                    state.instructions = 1;
                    supplied_rcx = UINT64_C(0x100000005);
                    supply_rep(WRITE, opcodes[op], widths[width], registers[reg]);
                    uint64_t bytes = (reg ? 5 : UINT64_C(0x100000005)) * widths[width];
                    assert(!state.rep_error);
                    assert_rep_counts(&state, op ? 0 : bytes, op ? bytes : 0,
                                      op ? 0 : 1, op ? 1 : 0);
                    snapshot(true);
                    assert_record_breakdown(op ? 0 : bytes, op ? bytes : 0,
                                            op ? 0 : 1, op ? 1 : 0);
                }
            }
        }
    } else if (!strcmp(test, "rep-breakdown-disabled")) {
        rep_bytes_enabled = false;
        char parent_segment[80];
        memset(parent_segment, 'p', sizeof(parent_segment) - 1);
        parent_segment[sizeof(parent_segment) - 1] = 0;
        start_record(NULL, "exec", 999, parent_segment);
        assert(strstr(record, "\"rep_breakdown_version\":1"));
        assert(strstr(record, "\"rep_bytes_enabled\":false"));
        assert(strstr(record, "\"sdk_version\":\"11.3.0\""));
        state.instructions = 1;
        snapshot(true);
        assert_record_breakdown(0, 0, 0, 0);
        assert(add_thread(&state));
        threads_ended = 1;
        snapshot_event("end", NULL, false);
        assert(strstr(record, "\"valid\":true"));
        assert_record_breakdown(0, 0, 0, 0);
    } else if (!strcmp(test, "rep-breakdown-overflow")) {
        const int opcodes[] = {OP_rep_movs, OP_rep_stos};
        for (unsigned op = 0; op < 2; ++op) {
            for (unsigned variant = 0; variant < 5; ++variant) {
                reset();
                state.instructions = 7;
                supplied_rcx = 5;
                supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
                supplied_rcx = 7;
                supply_rep(NEXT, OP_rep_stos, 1, DR_REG_RCX);
                uint64_t *kind_bytes = op ? &state.rep_stos_bytes : &state.rep_movs_bytes;
                uint64_t *kind_entries = op ? &state.rep_stos_entries : &state.rep_movs_entries;
                if (variant == 0) state.rep_bytes = UINT64_MAX - 1;
                if (variant == 1) state.rep_entries = UINT64_MAX;
                if (variant == 2) *kind_bytes = UINT64_MAX - 1;
                if (variant == 3) *kind_entries = UINT64_MAX;
                thread_data_t before = state;
                supplied_rcx = variant == 4 ? UINT64_MAX : 2;
                supply_rep(WRITE, opcodes[op], variant == 4 ? 8 : 1, DR_REG_RCX);
                assert(state.rep_error && !add_thread(&state));
                assert_rep_unchanged(&before);
                snapshot(false);
            }
            reset();
            state.instructions = 7;
            supplied_rcx = UINT64_MAX;
            supply_rep(WRITE, opcodes[op], 1, DR_REG_RCX);
            supplied_rcx = 0;
            supply_rep(WRITE, opcodes[op], 1, DR_REG_RCX);
            assert(!state.rep_error);
            assert_rep_counts(&state, op ? 0 : UINT64_MAX, op ? UINT64_MAX : 0,
                              op ? 0 : 2, op ? 2 : 0);
            snapshot(true);
            thread_data_t before = state;
            supplied_rcx = 1;
            supply_rep(WRITE, opcodes[op], 1, DR_REG_RCX);
            assert(state.rep_error);
            assert_rep_unchanged(&before);
        }
    } else if (!strcmp(test, "rep-breakdown-aggregation")) {
        state.instructions = 5;
        supplied_rcx = 5;
        supply_rep(WRITE, OP_rep_movs, 2, DR_REG_RCX);
        supplied_rcx = 3;
        supply_rep(NEXT, OP_rep_stos, 4, DR_REG_RCX);
        assert(add_thread(&state));
        threads_started = 2;
        threads_ended = 1;
        active = &parent_state;
        parent_state.instructions = 9;
        supplied_rcx = 0;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        supplied_rcx = 2;
        supply_rep(NEXT, OP_rep_stos, 8, DR_REG_RCX);
        for (unsigned i = 0; i < 2; ++i) {
            snapshot(true);
            assert_record_breakdown(10, 28, 2, 2);
            assert(total_rep_bytes == 22 && total_rep_entries == 2);
            assert(total_rep_movs_bytes == 10 && total_rep_stos_bytes == 12);
            assert(total_rep_movs_entries == 1 && total_rep_stos_entries == 1);
        }
        assert(add_thread(&parent_state));
        threads_ended = 2;
        snapshot_event("end", NULL, false);
        assert(strstr(record, "\"valid\":true"));
        assert_record_breakdown(10, 28, 2, 2);
        assert(total_rep_bytes == 38 && total_rep_entries == 4);
    } else if (!strcmp(test, "rep-breakdown-aggregate-overflow")) {
        for (unsigned variant = 0; variant < 6; ++variant) {
            reset();
            state.instructions = 5;
            supplied_rcx = 2;
            supply_rep(WRITE, OP_rep_movs, 4, DR_REG_RCX);
            supplied_rcx = 3;
            supply_rep(NEXT, OP_rep_stos, 2, DR_REG_RCX);
            total_instructions = 10;
            total_rep_bytes = 30;
            total_rep_entries = 3;
            total_rep_movs_bytes = 10;
            total_rep_stos_bytes = 20;
            total_rep_movs_entries = 1;
            total_rep_stos_entries = 2;
            uint64_t *fields[] = {&total_rep_bytes, &total_rep_entries,
                &total_rep_movs_bytes, &total_rep_stos_bytes,
                &total_rep_movs_entries, &total_rep_stos_entries};
            *fields[variant] = UINT64_MAX;
            uint64_t before[6];
            for (unsigned i = 0; i < 6; ++i) before[i] = *fields[i];
            assert(!add_thread(&state));
            assert(total_instructions == 10);
            for (unsigned i = 0; i < 6; ++i) assert(*fields[i] == before[i]);
            snapshot(false);
            assert_record_breakdown(before[2], before[3], before[4], before[5]);
            assert(total_instructions == 10);
            for (unsigned i = 0; i < 6; ++i) assert(*fields[i] == before[i]);
            assert_rep_counts(&state, 8, 6, 1, 1);
        }
    } else if (!strcmp(test, "rep-breakdown-replay-kinds")) {
        const int opcodes[] = {OP_rep_movs, OP_rep_stos};
        for (unsigned op = 0; op < 2; ++op) {
            reset();
            supplied_rcx = 3;
            supply_rep(NEXT, opcodes[1 - op], 2, DR_REG_RCX);
            state.instructions = 100;
            count_block(7, START);
            before_write(WRITE, NEXT, 3);
            supplied_rcx = 10;
            supply_rep(WRITE, opcodes[op], 4, DR_REG_RCX);
            code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
            const unsigned remaining[] = {6, 2, 0};
            for (unsigned retry = 0; retry < 3; ++retry) {
                code_replay(CTX, DR_DURANTE_REPLAY_ENTRY, NULL, WRITE);
                count_block(3, WRITE);
                before_write(WRITE, NEXT, 3);
                supplied_rcx = remaining[retry];
                supply_rep(WRITE, opcodes[op], 4, DR_REG_RCX);
                assert(state.write_rep_request == 10 && !state.restart_pc);
                assert_rep_counts(&state, op ? 6 : 40, op ? 40 : 6, 1, 1);
                code_replay(CTX, retry == 2 ? DR_DURANTE_REPLAY_AFTER_WRITE :
                            DR_DURANTE_REPLAY_RETRY, retry == 2 ? NULL : WRITE,
                            retry == 2 ? NEXT : WRITE);
            }
            count_block(2, NEXT);
            count_block(3, WRITE);
            before_write(WRITE, NEXT, 3);
            supplied_rcx = 4;
            supply_rep(WRITE, opcodes[op], 4, DR_REG_RCX);
            assert(!state.rep_error && !state.replay_error);
            assert_rep_counts(&state, op ? 6 : 56, op ? 56 : 6,
                              op ? 1 : 2, op ? 2 : 1);
            snapshot(true);
            assert_record_breakdown(op ? 6 : 56, op ? 56 : 6,
                                    op ? 1 : 2, op ? 2 : 1);
        }
    } else if (!strcmp(test, "rep-breakdown-vfork")) {
        total_instructions = 50;
        total_rep_bytes = total_rep_movs_bytes = 900;
        total_rep_entries = total_rep_movs_entries = 9;
        threads_started = 2;
        threads_ended = 1;
        active = &parent_state;
        parent_state.instructions = 77;
        supplied_rcx = 7;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        active = &child_state;
        child_state.instructions = 20;
        child_state.child_pid = 200;
        child_state.child_file = 123;
        child_state.child_exit_seen = true;
        strcpy(child_state.child_segment, "child");
        start_record(&child_state, "fork", owner_pid, segment);
        assert(strstr(record, "\"rep_breakdown_version\":1"));
        assert(strstr(record, "\"rep_bytes_enabled\":true"));
        supplied_rcx = 4;
        supply_rep(WRITE, OP_rep_stos, 8, DR_REG_RCX);
        supplied_rcx = 0;
        supply_rep(NEXT, OP_rep_movs, 1, DR_REG_RCX);
        snapshot_event("end", CTX, false);
        assert(strstr(record, "\"pid\":200") && strstr(record, "\"valid\":true"));
        assert_record_breakdown(0, 32, 1, 1);
        assert(total_rep_bytes == 900 && total_rep_entries == 9);
        assert_rep_counts(&parent_state, 7, 0, 1, 0);
        active = &parent_state;
        snapshot(true);
        assert_record_breakdown(907, 0, 10, 0);
    } else if (!strcmp(test, "prefix")) {
        state.instructions = 100;
        count_block(10, START);
        before_write(WRITE, NEXT, 4);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.instructions == 106 && state.restart_pc == WRITE);
        count_block(4, WRITE);
        assert(state.instructions == 110 && !state.restart_pc && !state.replay_error);
        assert(state.rep_bytes == 0 && state.rep_entries == 0);
        snapshot(true);
    } else if (!strcmp(test, "partial-rep-twice")) {
        arm_rep();
        code_replay(CTX, DR_DURANTE_REPLAY_ENTRY, NULL, WRITE);
        assert(state.instructions == 104 && state.restart_pc == WRITE);
        enter_rep();
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.rep_bytes == 10 && state.rep_entries == 1 && !state.restart_pc);
        assert(state.write_rep_request == 10);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.instructions == 104 && state.restart_rep_request == 10);
        enter_rep();
        supplied_rcx = 2;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.rep_bytes == 10 && state.rep_entries == 1);
        code_replay(CTX, DR_DURANTE_REPLAY_AFTER_WRITE, NULL, NEXT);
        assert(state.instructions == 105 && !state.restart_pc && !state.replay_error);
        count_block(2, NEXT);
        assert(state.instructions == 107);
        /* A genuine later iteration at the same PC must charge a new request. */
        count_block(3, WRITE);
        before_write(WRITE, NEXT, 3);
        supplied_rcx = 4;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.rep_bytes == 14 && state.rep_entries == 2);
        assert_rep_counts(&state, 14, 0, 2, 0);
        snapshot(true);
        assert_record_breakdown(14, 0, 2, 0);
    } else if (!strcmp(test, "latency-pack")) {
        test_ir nodes[3] = {{1, NULL}, {0, NULL}, {1, NULL}};
        nodes[0].next = &nodes[1];
        nodes[1].next = &nodes[2];
        void *packed = NULL;
        latency_bound_result = 77; /* Ignored while the option is off. */
        analyze_block(CTX, START, (instrlist_t *)nodes, false, false, &packed);
        assert((ptr_uint_t)packed == 2);
        latency_bound_enabled = true;
        analyze_block(CTX, START, (instrlist_t *)nodes, false, false, &packed);
        assert((ptr_uint_t)packed == (2 | (UINT64_C(77) << 32)));
        latency_bound_result = UINT32_MAX;
        analyze_block(CTX, START, (instrlist_t *)nodes, false, false, &packed);
        assert((uint32_t)(ptr_uint_t)packed == 2 && (ptr_uint_t)packed >> 32 == UINT32_MAX);
    } else if (!strcmp(test, "latency-records")) {
        start_record(NULL, "initial", 0, "");
        assert(!strstr(record, "latency_bound"));
        state.instructions = 1;
        snapshot(true);
        assert(!strstr(record, "latency_bound"));
        latency_bound_enabled = true;
        start_record(NULL, "initial", 0, "");
        assert(strstr(record, "\"latency_bound_version\":1"));
        count_block_latency(4, START, 16);
        assert(state.instructions == 5 && state.latency_bound_x16 == 16);
        snapshot(true);
        assert(strstr(record, "\"latency_bound_x16\":16"));
        assert(add_thread(&state) && total_latency_bound_x16 == 16);
        threads_ended = 1;
        snapshot_event("end", NULL, false);
        assert(strstr(record, "\"valid\":true") && strstr(record, "\"latency_bound_x16\":16"));
    } else if (!strcmp(test, "latency-replay")) {
        latency_bound_enabled = true;
        /* A retried write returns its whole unexecuted suffix: 3 of 7. */
        state.instructions = 100;
        state.latency_bound_x16 = 1000;
        count_block_latency(7, START, 70);
        before_write(WRITE, NEXT, 3);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.instructions == 104 && state.latency_bound_x16 == 1040);
        count_block_latency(3, WRITE, 13);
        assert(state.instructions == 107 && state.latency_bound_x16 == 1053);
        /* A completed write keeps its own charge: 2 of 3, rounded down. */
        before_write(WRITE, NEXT, 3);
        code_replay(CTX, DR_DURANTE_REPLAY_AFTER_WRITE, NULL, NEXT);
        assert(state.instructions == 105 && state.latency_bound_x16 == 1045);
        assert(!state.replay_error && !state.latency_error);
        snapshot(true);
        assert(strstr(record, "\"latency_bound_x16\":1045"));
    } else if (!strcmp(test, "operand-bytes-replay")) {
        latency_bound_enabled = memory_operand_bytes_enabled = true;
        /* The prefix charges 4 + 0 + 32 bytes. The remaining three
         * instructions charge a 1-byte store, a 16-byte load and a 2-byte load. */
        count_block_memory(&state, 6, START, 24, 55);
        before_write_memory(WRITE, NEXT, 3, 19, 1);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.instructions == 3 && state.memory_operand_bytes == 36);
        count_block_memory(NULL, 3, WRITE, 12, 19);
        before_write_memory(WRITE, NEXT, 3, 19, 1);
        code_replay(CTX, DR_DURANTE_REPLAY_AFTER_WRITE, NULL, NEXT);
        assert(state.instructions == 4 && state.memory_operand_bytes == 37);
        count_block_memory(&state, 2, NEXT, 8, 18);
        assert(state.instructions == 6 && state.memory_operand_bytes == 55);
        snapshot(true);
    } else if (!strcmp(test, "latency-invalid")) {
        latency_bound_enabled = true;
        state.instructions = 1;
        count_block_latency(2, START, -1); /* UINT32_MAX: unanalyzable block. */
        assert(state.latency_error && state.instructions == 3);
        snapshot(false);
        reset();
        latency_bound_enabled = true;
        state.instructions = 1;
        state.latency_bound_x16 = UINT64_MAX - 1;
        count_block_latency(1, START, 2);
        assert(state.counter_overflows && state.latency_bound_x16 == UINT64_MAX - 1);
        snapshot(false);
        reset();
        latency_bound_enabled = true;
        /* A share larger than the charged bound cannot be returned. */
        state.instructions = 10;
        state.write_pc = WRITE;
        state.write_next_pc = NEXT;
        state.write_suffix = 2;
        state.write_block_instructions = 2;
        state.write_block_bound_x16 = 50;
        state.latency_bound_x16 = 10;
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.latency_error && state.latency_bound_x16 == 10);
        snapshot(false);
    } else if (!strcmp(test, "after-write")) {
        state.instructions = 100;
        count_block(8, START);
        before_write(WRITE, NEXT, 3);
        code_replay(CTX, DR_DURANTE_REPLAY_AFTER_WRITE, NULL, NEXT);
        assert(state.instructions == 106 && !state.restart_pc && !state.write_pc);
        count_block(2, NEXT);
        assert(state.instructions == 108 && !state.replay_error);
        snapshot(true);
    } else if (!strcmp(test, "entry")) {
        state.instructions = 42;
        before_write(WRITE, NEXT, 3);
        code_replay(CTX, DR_DURANTE_REPLAY_ENTRY, NULL, START);
        assert(state.instructions == 42 && !state.write_pc && !state.replay_error);
        reset();
        arm_rep();
        code_replay(CTX, DR_DURANTE_REPLAY_ENTRY, NULL, WRITE);
        assert(state.instructions == 104 && state.restart_pc == WRITE);
        code_replay(CTX, DR_DURANTE_REPLAY_ENTRY, NULL, NEXT);
        assert(state.instructions == 104 && !state.restart_pc && state.replay_error);
        snapshot(false);
    } else if (!strncmp(test, "mismatch-", 9)) {
        arm_rep();
        if (!strcmp(test, "mismatch-block")) {
            count_block(3, NEXT);
        } else if (!strcmp(test, "mismatch-reentered")) {
            enter_rep();
            count_block(3, WRITE); /* Observer was never consumed. */
        } else {
            enter_rep();
            app_pc pc = WRITE;
            int op = OP_rep_movs, width = 1, reg = DR_REG_RCX;
            if (!strcmp(test, "mismatch-pc")) pc = NEXT;
            else if (!strcmp(test, "mismatch-opcode")) op = OP_rep_stos;
            else if (!strcmp(test, "mismatch-width")) width = 2;
            else if (!strcmp(test, "mismatch-register")) reg = DR_REG_ECX;
            else if (!strcmp(test, "mismatch-rcx")) supplied_rcx = 11;
            else assert(!"unknown mismatch test");
            supply_rep(pc, op, width, reg);
        }
        assert(state.replay_error && !state.restart_pc);
        assert(state.rep_bytes == 10 && state.rep_entries == 1);
        assert_rep_counts(&state, 10, 0, 1, 0);
        snapshot(false);
    } else if (!strcmp(test, "bad-checkpoints")) {
        for (int variant = 0; variant < 5; ++variant) {
            reset();
            state.instructions = 20;
            if (variant != 0)
                before_write(WRITE, NEXT, variant == 1 ? 0 : 3);
            int reason = variant == 4 ? DR_DURANTE_REPLAY_UNKNOWN : DR_DURANTE_REPLAY_RETRY;
            app_pc source = variant == 2 ? NEXT : WRITE;
            app_pc target = variant == 3 ? NEXT : WRITE;
            code_replay(CTX, reason, source, target);
            assert(state.replay_error && state.instructions == 20);
            snapshot(false);
        }
        reset();
        state.instructions = 2;
        before_write(WRITE, NEXT, 3);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.replay_error && state.instructions == 2);
        snapshot(false);
    } else if (!strcmp(test, "signals")) {
        dr_kernel_xfer_info_t info = {0};
        state.instructions = 20;
        before_write(WRITE, NEXT, 3);
        info.type = DR_XFER_SIGNAL_DELIVERY;
        state.locality.pending_pc = WRITE;
        state.activity.pending = WRITE;
        kernel_xfer(CTX, &info);
        assert(!state.locality.pending_pc && !state.activity.pending);
        assert(!state.write_pc && !state.replay_error);
        before_write(WRITE, NEXT, 2); /* Handler calls the SAME PC with another suffix. */
        info.type = DR_XFER_SIGNAL_RETURN;
        kernel_xfer(CTX, &info);
        assert(!state.write_pc && !state.replay_error);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.replay_error && state.instructions == 20);
        reset();
        kernel_xfer(CTX, &info); /* An unrelated earlier signal is harmless. */
        count_block(5, START);
        before_write(WRITE, NEXT, 2);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        count_block(2, WRITE);
        assert(!state.replay_error && state.instructions == 5);
        snapshot(true);
        reset();
        arm_rep();
        kernel_xfer(CTX, &info);
        assert(state.replay_error && !state.restart_pc && !state.write_pc);
        snapshot(false);
    } else if (!strcmp(test, "live-replay")) {
        live_work_t page = {0};
        live_work = &page;
        count_block(4096, START);
        assert(page.instructions == 0);
        before_write(WRITE, NEXT, 6);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        count_block(6, WRITE);
        assert(page.instructions == 0);
        count_block(3, NEXT);
        assert(page.instructions == 4096);
        publish_live_work(&state, true);
        publish_live_work(&state, true);
        assert(page.instructions == 4099 && page.invalid == 0);
        live_work = NULL;
    } else if (!strcmp(test, "rep-deadline")) {
        live_work_t page = {0};
        flat_mode();
        live_work = &page;
        set_fast_until(&state, 0);
        flat_live_enter(4, START);
        assert(state.live_room == 4091);
        /* Independent short requests need no extra publication, even
         * when the combined byte count exceeds a batch. */
        for (int op = 0; op < 2; ++op) {
            supplied_rcx = 4095;
            supply_rep(WRITE, op ? OP_rep_stos : OP_rep_movs, 1, DR_REG_RCX);
            assert(state.live_room == 4091);
        }
        flat_live_enter(8, NEXT);
        supplied_rcx = 0;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.instructions == 12 && state.live_room == 4083);
        supplied_rcx = 1;
        supply_rep(WRITE, OP_rep_stos, 1, DR_REG_RCX);
        assert(state.live_room == -1 && !page.stos && !page.movs);
        flat_live_enter(4, START);
        assert(page.instructions == 12 && page.stos == 4096 && page.movs == 4095);
        assert(state.live_room == 4091);
        /* Count from the previous publication. */
        supplied_rcx = 4095;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.live_room == 4091);
        supplied_rcx = 1;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.live_room == -1 && page.movs == 4095);
        flat_live_enter(4, NEXT);
        assert(page.instructions == 16 && page.stos == 4096 && page.movs == 8191);
        assert(!page.invalid);
        live_work = NULL;
        supplied_rcx = 1u << 24;
        supply_rep(WRITE, OP_rep_stos, 1, DR_REG_RCX);
        assert(state.live_room == 4091);
        set_fast_until(&state, 0);
        supply_rep(WRITE, OP_rep_stos, 1, DR_REG_RCX);
        assert(state.live_room == -1);
        snapshot(true);
    } else if (!strcmp(test, "flat-live")) {
        live_work_t page = {0};
        live_work = &page;
        flat_mode();
        set_fast_until(&state, 0); /* as at thread start */
        flat_live_enter(100, START);
        assert(state.instructions == 100 && state.entry_base == 0 && page.instructions == 0);
        assert(state.fast_until == 4096 && state.live_room == 3995);
        for (int i = 0; i < 4; ++i)
            flat_live_enter(1000, START);
        /* Inline entries moved only the countdown; settling adds their charge once. */
        assert(state.instructions == 100 && state.live_room == -5 && state.entry_room == 995);
        settle_live_count(&state);
        settle_live_count(&state);
        assert(state.instructions == 4100 && state.live_room == -5 && page.instructions == 0);
        /* The next entry publishes every earlier block, but not its own. */
        flat_live_enter(7, START);
        assert(page.instructions == 4100 && state.instructions == 4107);
        assert(state.entry_base == 4100 && state.fast_until == 8196 && state.live_room == 4088);
        /* Replay forces the callback, which settles the retry at the next entry. */
        flat_live_enter(4, START);
        flat_write(WRITE, NEXT, 2);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.instructions == 4109 && state.restart_pc == WRITE && state.live_room == -1);
        flat_live_enter(2, WRITE);
        assert(!state.restart_pc && !state.replay_error && state.instructions == 4111);
        assert(state.live_room >= 0 && page.instructions == 4100);
        publish_live_work(&state, true);
        assert(page.instructions == 4111 && !page.invalid);
        snapshot(true);
        /* A thread that can no longer publish keeps a countdown whose top
         * byte still reads as non-negative. */
        thread_data_t far = {.instructions = 5};
        set_fast_until(&far, UINT64_MAX - INT32_MAX);
        assert(far.live_room == LIVE_ROOM_MAX && far.live_room >> 56 == 0);
        live_work = NULL;
    } else if (!strcmp(test, "live-settle")) {
        live_work_t page = {0};
        live_work = &page;
        flat_mode();
        set_fast_until(&state, 0);
        flat_live_enter(10, START); /* callback: 10 charged, window opens */
        assert(state.instructions == 10 && state.entry_base == 0 &&
               state.entry_room == ENTRY_ROOM_CHARGED && state.live_room == 4085);
        /* Every way a callback obtains the state settles the inline charges. */
        flat_live_enter(3, START);
        flat_live_enter(4, START);
        assert(state.instructions == 10 && state.live_room == 4078);
        assert(thread_state(CTX) == &state && state.instructions == 17 &&
               state.room_settled == 4078);
        flat_live_enter(5, START);
        publish_live_work(&state, false);
        assert(state.instructions == 22 && page.instructions == 0);
        flat_live_enter(6, START);
        set_fast_until(&state, 0); /* replaces the countdown only after settling it */
        assert(state.instructions == 28 && state.live_room == -1 && state.room_settled == -1);
        /* Publication at a syscall sees inline charges. */
        set_fast_until(&state, 4096);
        flat_live_enter(7, START);
        publish_live_work(&state, true);
        assert(state.instructions == 35 && page.instructions == 35 && !page.invalid);
        /* A replay refund applies to the settled count. */
        flat_live_enter(9, START);
        flat_write(WRITE, NEXT, 4);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.instructions == 40 && state.restart_pc == WRITE && !state.replay_error);
        flat_live_enter(4, WRITE);
        assert(state.instructions == 44 && !state.restart_pc && !state.replay_error);
        snapshot(true);
        /* A settled charge that would wrap the count is sticky invalidity. */
        reset();
        flat_mode();
        live_work = &page;
        page = (live_work_t){0};
        state.instructions = UINT64_MAX - 5;
        state.live_room = state.room_settled = 100;
        flat_live_enter(5, START);
        settle_live_count(&state);
        assert(state.instructions == UINT64_MAX && !state.counter_overflows && !page.invalid);
        flat_live_enter(1, START);
        settle_live_count(&state);
        assert(state.counter_overflows && page.invalid && state.instructions == 0);
        /* Entries only count down: a countdown that rose is not a charge. */
        reset();
        flat_mode();
        page = (live_work_t){0};
        state.instructions = 50;
        state.live_room = 9;
        state.room_settled = 4;
        settle_live_count(&state);
        assert(state.counter_overflows && page.invalid && state.instructions == 50 &&
               state.room_settled == 9);
        live_work = NULL;
    } else if (!strcmp(test, "live-saturation")) {
        live_work_t page = {.instructions = UINT64_MAX - 1, .movs = UINT64_MAX};
        live_work = &page;
        state.instructions = state.rep_movs_bytes = 1;
        state.rep_stos_bytes = UINT64_MAX;
        publish_live_work(&state, true);
        assert(page.instructions == UINT64_MAX && page.movs == UINT64_MAX &&
               page.stos == UINT64_MAX && page.overflow == 2 && !page.invalid);
        state.instructions = 2;
        publish_live_work(&state, true);
        assert(page.instructions == UINT64_MAX && page.overflow == 3);
        live_work = NULL;
    } else if (!strcmp(test, "overflow")) {
        state.instructions = UINT64_MAX - 1;
        count_block(2, START);
        assert(state.counter_overflows && state.instructions == UINT64_MAX - 1);
        before_write(WRITE, NEXT, 1);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.counter_overflows && state.replay_error);
        assert(state.instructions == UINT64_MAX - 1);
        count_block(1, WRITE);
        assert(state.counter_overflows && !add_thread(&state));
        snapshot(false);
        reset();
        state.instructions = 7;
        state.rep_bytes = UINT64_MAX - 2;
        before_write(WRITE, NEXT, 3);
        supplied_rcx = 4;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.rep_error && state.rep_entries == 0);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        count_block(3, WRITE);
        before_write(WRITE, NEXT, 3);
        supplied_rcx = 1;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.rep_error && !add_thread(&state));
        snapshot(false);
    } else if (!strcmp(test, "pending-publication")) {
        arm_rep();
        assert(!add_thread(&state));
        snapshot(false);
        state.child_pid = 200;
        state.child_file = 123;
        state.child_exit_seen = true;
        snapshot_event("end", CTX, false);
        assert(strstr(record, "\"valid\":false"));
    } else if (!strcmp(test, "vfork-local")) {
        parent_state.instructions = 77;
        child_state.instructions = 20;
        child_state.child_pid = 200;
        child_state.child_file = 123;
        child_state.child_exit_seen = true;
        active = &child_state;
        code_replay(CTX, DR_DURANTE_REPLAY_UNKNOWN, NULL, NEXT);
        assert(child_state.replay_error && !parent_state.replay_error);
        assert(!accounting_error && !add_thread(&child_state));
        snapshot_event("end", CTX, false);
        assert(strstr(record, "\"instructions\":20") && strstr(record, "\"valid\":false"));
        active = &parent_state;
        snapshot(true);
        assert(strstr(record, "\"instructions\":77") && add_thread(&parent_state));
    } else if (!strcmp(test, "flat-prefix")) {
        flat_mode();
        state.instructions = 100;
        flat_enter(10);
        flat_write(WRITE, NEXT, 4);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.instructions == 106 && state.restart_pc == WRITE);
        assert(state.restart_base == 106);
        /* A signal before the resumed entry still invalidates the retry. */
        thread_data_t pending = state;
        flat_enter(4);
        kernel_xfer(CTX, NULL);
        assert(state.instructions == 110 && !state.restart_pc && !state.replay_error);
        snapshot(true);
        state = pending;
        kernel_xfer(CTX, NULL);
        assert(state.replay_error && !state.restart_pc);
        snapshot(false);
    } else if (!strcmp(test, "flat-first-write")) {
        /* A fault at the first instruction returns the whole entry charge. */
        flat_mode();
        state.instructions = 100;
        flat_enter(4);
        flat_write(START, START + 4, 4);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, START, START);
        assert(state.instructions == 100 && state.entry_base == 100);
        assert(state.restart_base == 100 && state.restart_pc == START);
        snapshot(false); /* Still pending: no block has been entered. */
        flat_enter(4);
        snapshot(true);
        assert(!state.restart_pc && state.instructions == 104);
    } else if (!strcmp(test, "flat-rep")) {
        flat_mode();
        state.instructions = 100;
        flat_enter(7);
        flat_write(WRITE, NEXT, 3);
        supplied_rcx = 10;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.instructions == 104 && state.restart_pc == WRITE);
        code_replay(CTX, DR_DURANTE_REPLAY_ENTRY, NULL, WRITE);
        assert(state.restart_pc == WRITE && !state.replay_error);
        flat_enter(3);
        flat_write(WRITE, NEXT, 3);
        supplied_rcx = 6;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.rep_bytes == 10 && state.rep_entries == 1 && !state.restart_pc);
        assert(state.write_rep_request == 10);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.instructions == 104 && state.restart_rep_request == 10);
        flat_enter(3);
        flat_write(WRITE, NEXT, 3);
        supplied_rcx = 2;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.rep_bytes == 10 && state.rep_entries == 1);
        code_replay(CTX, DR_DURANTE_REPLAY_AFTER_WRITE, NULL, NEXT);
        assert(state.instructions == 105 && !state.restart_pc && !state.replay_error);
        flat_enter(2);
        flat_enter(3);
        flat_write(WRITE, NEXT, 3);
        supplied_rcx = 4;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.instructions == 110 && state.rep_bytes == 14 && state.rep_entries == 2);
        assert_rep_counts(&state, 14, 0, 2, 0);
        snapshot(true);
        assert_record_breakdown(14, 0, 2, 0);
    } else if (!strcmp(test, "flat-rep-missed")) {
        flat_mode();
        state.instructions = 100;
        flat_enter(7);
        flat_write(WRITE, NEXT, 3);
        supplied_rcx = 10;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        /* The resumed REP block must observe its REP before another entry. */
        flat_enter(3);
        flat_enter(2);
        supplied_rcx = 6;
        supply_rep(WRITE, OP_rep_movs, 1, DR_REG_RCX);
        assert(state.replay_error && state.rep_bytes == 16 && state.rep_entries == 2);
        assert(!add_thread(&state));
        snapshot(false);
    } else if (!strcmp(test, "flat-overflow")) {
        flat_mode();
        state.instructions = UINT64_MAX - 1;
        flat_enter(5);
        assert(state.instructions == 3);
        flat_enter(2);
        assert(state.instructions == 5 && state.entry_base == 3);
        snapshot(false);
        assert(state.counter_overflows && !add_thread(&state));
        reset();
        flat_mode();
        state.instructions = UINT64_MAX - 5;
        flat_enter(5);
        snapshot(true);
        assert(add_thread(&state) && total_instructions == UINT64_MAX);
        reset();
        flat_mode();
        state.instructions = UINT64_MAX - 1;
        flat_enter(5);
        flat_write(START, START + 3, 2);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, START, START);
        assert(state.counter_overflows && state.replay_error && !state.restart_pc);
    } else if (!strcmp(test, "flat-write-word")) {
        flat_mode();
        uint64_t *word = write_word(&state), packed;
        assert(word == (uint64_t *)&flat_slots[RAW_TLS_WRITE]);
        /* An entry since the last settle discards a stale checkpoint. */
        state.write_pc = START;
        *word = 0;
        settle_write_checkpoint(&state, START, NULL);
        assert(!state.write_pc && *word == WRITE_WORD_SETTLED);
        /* A packed word restores what the write stored, given the write. */
        state.write_rep = true;
        flat_write(WRITE, NEXT, 3);
        settle_write_checkpoint(&state, WRITE, NULL);
        assert(state.write_pc == WRITE && state.write_next_pc == NEXT && state.write_suffix == 3);
        assert(!state.write_rep && *word == WRITE_WORD_SETTLED);
        /* Or given where it continues. */
        flat_write(WRITE, NEXT, 3);
        settle_write_checkpoint(&state, NULL, NEXT);
        assert(state.write_pc == WRITE && state.write_next_pc == NEXT && state.write_suffix == 3);
        /* Settled fields are current and are not rewritten. */
        state.write_suffix = 9;
        settle_write_checkpoint(&state, WRITE, NULL);
        assert(state.write_pc == WRITE && state.write_suffix == 9);
        /* Byte-mode entries remain callbacks. Only their writes publish these words. */
        flat_inline = false;
        packed_memory_writes = true;
        flat_write(WRITE, NEXT, 3);
        flat_slots[RAW_TLS_WRITE_BYTES] = (UINT64_C(17) << 32) | 113;
        settle_write_checkpoint(&state, WRITE, NULL);
        assert(state.write_pc == WRITE && state.write_suffix == 3);
        assert(state.write_suffix_bytes == 113 && state.write_operand_bytes == 17);
        packed_memory_writes = false;
        flat_inline = true;
        /* One move stores the word: its immediate is a non-negative int32. */
        app_pc high = PC((UINT64_C(1) << 47) - 16);
        assert(pack_write_checkpoint(high, high + 15, 1023, &packed));
        assert(packed <= INT32_MAX);
        *word = packed;
        settle_write_checkpoint(&state, high, NULL);
        assert(state.write_pc == high && state.write_next_pc == high + 15 &&
               state.write_suffix == 1023);
        assert(pack_write_checkpoint(WRITE, NEXT, -1, &packed));
        *word = packed;
        settle_write_checkpoint(&state, WRITE, NULL);
        assert(state.write_pc == WRITE && state.write_suffix == 0);
        /* A word stored by another write leaves no checkpoint. */
        flat_write(WRITE, NEXT, 3);
        settle_write_checkpoint(&state, WRITE + 1, NULL);
        assert(!state.write_pc && *word == WRITE_WORD_SETTLED);
        flat_write(WRITE, NEXT, 3);
        settle_write_checkpoint(&state, NULL, NEXT + 1);
        assert(!state.write_pc);
        flat_write(WRITE, NEXT, 3);
        settle_write_checkpoint(&state, NULL, NULL);
        assert(!state.write_pc);
        /* Checkpoints that do not fit take the callback instead. */
        assert(!pack_write_checkpoint(NULL, NEXT, 1, &packed));
        assert(!pack_write_checkpoint(WRITE, WRITE, 1, &packed));
        assert(!pack_write_checkpoint(WRITE, WRITE + 16, 1, &packed));
        assert(!pack_write_checkpoint(PC(UINT64_C(1) << 48), PC((UINT64_C(1) << 48) + 2), 1, &packed));
        assert(!pack_write_checkpoint(WRITE, NEXT, 1024, &packed));
        flat_write(START, START + 2, 5);
        before_write(WRITE, WRITE + 16, 7);
        assert(*word == WRITE_WORD_SETTLED);
        settle_write_checkpoint(&state, WRITE, NULL);
        assert(state.write_pc == WRITE && state.write_next_pc == WRITE + 16 && state.write_suffix == 7);
        /* A discarded checkpoint cannot return at a later settle. */
        flat_write(WRITE, NEXT, 3);
        kernel_xfer(CTX, NULL);
        assert(!state.write_pc && *word == WRITE_WORD_SETTLED);
        settle_write_checkpoint(&state, WRITE, NULL);
        assert(!state.write_pc);
        flat_write(WRITE, NEXT, 3);
        clear_write_checkpoint(&state);
        settle_write_checkpoint(&state, WRITE, NULL);
        assert(!state.write_pc);
        /* The boundary callback is a block entry. */
        live_work_t page = {0};
        live_work = &page;
        state.instructions = 100;
        flat_write(WRITE, NEXT, 3);
        charge_boundary(4, START);
        assert(state.instructions == 104 && !state.write_pc && *word == WRITE_WORD_SETTLED);
        live_work = NULL;
        /* Replay and the REP observer read the inline word. */
        flat_enter(6);
        flat_write(WRITE, NEXT, 3);
        supplied_rcx = 8;
        supply_rep(WRITE, OP_rep_stos, 1, DR_REG_RCX);
        assert(state.write_pc == WRITE && state.write_rep && state.write_rep_request == 8);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.instructions == 107 && state.restart_pc == WRITE && state.restart_rep);
        assert(!state.write_pc && !state.replay_error);
        /* A replay with no write since the entry has no checkpoint. */
        reset();
        flat_mode();
        state.instructions = 50;
        flat_write(WRITE, NEXT, 3);
        flat_enter(5);
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(state.replay_error && state.instructions == 55);
        /* Without flat code the fields are used directly. */
        reset();
        flat_inline = false;
        assert(!write_word(&state));
        before_write(WRITE, NEXT, 3);
        settle_write_checkpoint(&state, WRITE, NULL);
        assert(state.write_pc == WRITE && state.write_suffix == 3);
    } else if (!strcmp(test, "missing-tls")) {
        active = NULL;
        code_replay(CTX, DR_DURANTE_REPLAY_RETRY, WRITE, WRITE);
        assert(__atomic_load_n(&replay_without_tls, __ATOMIC_RELAXED) && diagnostics == 0);
        active = &state;
        state.instructions = 10;
        snapshot(false);
        state.child_pid = 200;
        state.child_file = 123;
        state.child_exit_seen = true;
        snapshot_event("end", CTX, false);
        assert(strstr(record, "\"valid\":false"));
    } else {
        assert(!"unknown test case");
    }
    assert(diagnostics == 0);
    puts("client-replay-ok");
    return 0;
}
'''


FLAT_ENTRY_HARNESS = r'''
#include <asm/prctl.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>
#include CLIENT_SOURCE

static thread_data_t *restoring;
void *drmgr_get_tls_field(void *ctx, int index) {
    (void)ctx; (void)index;
    return restoring;
}
/* Only the non-flat write checkpoint reads the drmgr slot; it is not emitted here. */
bool drmgr_insert_read_tls_field(void *ctx, int index, instrlist_t *list, instr_t *where,
                                 reg_id_t reg) {
    (void)ctx; (void)index; (void)list; (void)where; (void)reg;
    return false;
}

/* Decode the actual live prefix at a relocation before the fast-body store.
 * A completed slow callback has already charged the block at this point.
 * A register-only translation must leave the clock unchanged; relocation
 * followed by re-entry must charge exactly once. */
static void check_boundary_relocation(void *ctx, byte *start, byte *stop) {
    reg_t slots[RAW_TLS_SLOTS] = {0, 11, 12};
    thread_data_t d = {.instructions = 4100, .live_room = -1, .room_settled = -1,
                       .entry_room = -1, /* as the prefix saved it */
                       .published_instructions = 4100, .raw_tls_base = (byte *)slots,
                       .restart_pc = (app_pc)1, .restart_rep = true, .restart_base = 4100};
    dr_mcontext_t raw = {.pc = stop}, app = {0};
    dr_restore_state_info_t info = { .raw_mcontext = &raw, .mcontext = &app };
    info.fragment_info.cache_start_pc = start;
    live_work_t page = {.ready = 1, .instructions = 4100};
    restoring = &d;
    live_work = &page;
    flat_inline = raw_tls_enabled = true;
    charge_boundary(7, d.restart_pc);
    assert(d.instructions == 4107 && d.restart_entered && !d.replay_error);
    assert(d.entry_base == 4100 && d.entry_room == ENTRY_ROOM_CHARGED);
    raw.pc = decode_next_pc(ctx, start); /* first spill, before the new checkpoint */
    assert(restore_state(ctx, true, &info) && d.instructions == 4107);
    raw.pc = stop;
    assert(restore_state(ctx, false, &info) && d.instructions == 4107 && d.restart_entered);
    assert(app.xcx == 11 && app.r11 == 12);
    for (int i = 0; i < 2; ++i) {
        assert(restore_state(ctx, true, &info));
        assert(d.instructions == 4100 && !d.restart_entered && d.live_room < 0);
        assert(d.published_instructions == 4100 && page.instructions == 4100 && !page.invalid);
    }
    charge_boundary(7, d.restart_pc);
    assert(d.instructions == 4107 && d.restart_entered && !d.replay_error);
    assert(page.instructions == 4100 && !page.invalid);
    restoring = NULL;
    live_work = NULL;
}

/* Relocating a thread stopped at the slow path's jump to the boundary
 * routine recovers both scratch registers and leaves the entry uncharged. */
static void check_slow_path_relocation(void *ctx, byte *start, byte *stop) {
    reg_t slots[RAW_TLS_SLOTS] = {0, 21, 22};
    thread_data_t d = {.instructions = 60, .live_room = -3, .room_settled = -3,
                       .entry_room = -3, .raw_tls_base = (byte *)slots};
    dr_mcontext_t raw = {.pc = stop}, app = {0};
    dr_restore_state_info_t info = { .raw_mcontext = &raw, .mcontext = &app };
    info.fragment_info.cache_start_pc = start;
    restoring = &d;
    flat_inline = raw_tls_enabled = true;
    assert(restore_state(ctx, true, &info));
    assert(app.xcx == 21 && app.r11 == 22 && d.instructions == 60);
    assert(d.live_room == -3 && d.entry_room == -3);
    restoring = NULL;
}

/* Relocating a thread stopped after the inline body charged the entry, at
 * the suffix, takes back exactly that charge whether or not a callback has
 * settled it, and keeps the earlier inline charges. A query changes nothing. */
static void check_fast_path_relocation(void *ctx, byte *start, byte *resume) {
    for (int settled = 0; settled < 2; ++settled) {
        reg_t slots[RAW_TLS_SLOTS] = {0, 31, 32};
        /* Settled at 20; one earlier entry charged 11; this one charged 5. */
        thread_data_t d = {.instructions = 70, .room_settled = 20, .entry_room = 9,
                           .live_room = 4, .raw_tls_base = (byte *)slots};
        dr_mcontext_t raw = {.pc = resume}, app = {0};
        dr_restore_state_info_t info = { .raw_mcontext = &raw, .mcontext = &app };
        info.fragment_info.cache_start_pc = start;
        live_work_t page = {.ready = 1};
        restoring = &d;
        live_work = &page;
        flat_inline = raw_tls_enabled = true;
        if (settled) {
            settle_live_count(&d);
            assert(d.instructions == 86);
        }
        assert(restore_state(ctx, false, &info));
        assert(d.instructions == (settled ? 86 : 70) && d.live_room == 4 && d.entry_room == 9);
        assert(app.xcx == 31 && app.r11 == 32);
        for (int i = 0; i < 2; ++i) {
            assert(restore_state(ctx, true, &info));
            assert(d.instructions == 81 && d.live_room == -1 && d.room_settled == -1);
            assert(d.entry_room == -1 && !d.counter_overflows && !page.invalid);
        }
        restoring = NULL;
        live_work = NULL;
    }
}

/* Call an emitted sequence that returns its final RCX in RAX and R11 in RDX.
 * The call steps over the red zone; the sequence itself uses no stack. */
static void run_entry(byte *code, reg_t rcx, reg_t r11, reg_t *out_rcx, reg_t *out_r11) {
    register reg_t c asm("rcx") = rcx;
    register reg_t s asm("r11") = r11;
    reg_t a, d;
    __asm__ volatile("lea -128(%%rsp), %%rsp\n\tcall *%4\n\tlea 128(%%rsp), %%rsp"
                     : "=a"(a), "=d"(d), "+r"(c), "+r"(s)
                     : "r"(code)
                     : "rsi", "rdi", "r8", "r9", "r10", "memory");
    *out_rcx = a;
    *out_r11 = d;
}

#define ENTRY_PC ((app_pc)(ptr_uint_t)UINT64_C(0x123456789abc))

/* The complete register state an emitted sequence starts from and ends with:
 * RAX RBX RCX RDX RSI RDI RBP R8-R15, then the flags and, on return, RSP. */
typedef struct {
    reg_t gpr[15], flags, rsp;
} machine_t;
/* CF PF AF ZF SF DF OF AC: every flag an application can set and read back. */
#define MACHINE_FLAGS UINT64_C(0x40cd5)
/* Call code on the stack ending at stack_top with all of *in loaded, and
 * report what it leaves. C code never runs with the loaded flags. */
void run_machine(byte *code, const machine_t *in, machine_t *out, byte *stack_top);
/* The assembly-only boundary_probe writes this symbol by name. Keep
 * those writes visible to GCC under -fwhole-program. */
struct {
    thread_data_t *state;
    reg_t count;
    app_pc pc;
    reg_t rsp, flags, calls;
} probe __attribute__((externally_visible));
/* Stands in for the callback: records its arguments, stack and flags, then
 * overwrites every register and status flag the ABI lets a callee change. */
void boundary_probe(void);
__asm__(
    ".text\n"
    ".local machine_rsp\n.comm machine_rsp,8,8\n"
    ".local machine_code\n.comm machine_code,8,8\n"
    ".local machine_seen_rsp\n.comm machine_seen_rsp,8,8\n"
    ".type run_machine, @function\n"
    "run_machine:\n"
    "    push %rbx\n    push %rbp\n    push %r12\n    push %r13\n    push %r14\n    push %r15\n"
    "    push %rdx\n"
    "    mov %rsp, machine_rsp(%rip)\n"
    "    mov %rdi, machine_code(%rip)\n"
    "    mov %rcx, %rsp\n"
    /* The call's return address replaces this copy of the flags. */
    "    pushq 120(%rsi)\n"
    "    popfq\n"
    "    mov 0(%rsi), %rax\n    mov 8(%rsi), %rbx\n    mov 16(%rsi), %rcx\n    mov 24(%rsi), %rdx\n"
    "    mov 40(%rsi), %rdi\n    mov 48(%rsi), %rbp\n    mov 56(%rsi), %r8\n    mov 64(%rsi), %r9\n"
    "    mov 72(%rsi), %r10\n    mov 80(%rsi), %r11\n    mov 88(%rsi), %r12\n    mov 96(%rsi), %r13\n"
    "    mov 104(%rsi), %r14\n    mov 112(%rsi), %r15\n    mov 32(%rsi), %rsi\n"
    "    call *machine_code(%rip)\n"
    "    mov %rsp, machine_seen_rsp(%rip)\n"
    "    mov machine_rsp(%rip), %rsp\n"
    "    pushfq\n"
    "    push %rax\n"
    "    mov 16(%rsp), %rax\n"
    "    popq (%rax)\n"
    "    popq 120(%rax)\n"
    "    mov %rbx, 8(%rax)\n    mov %rcx, 16(%rax)\n    mov %rdx, 24(%rax)\n    mov %rsi, 32(%rax)\n"
    "    mov %rdi, 40(%rax)\n    mov %rbp, 48(%rax)\n    mov %r8, 56(%rax)\n    mov %r9, 64(%rax)\n"
    "    mov %r10, 72(%rax)\n    mov %r11, 80(%rax)\n    mov %r12, 88(%rax)\n    mov %r13, 96(%rax)\n"
    "    mov %r14, 104(%rax)\n    mov %r15, 112(%rax)\n"
    "    mov machine_seen_rsp(%rip), %rcx\n"
    "    mov %rcx, 128(%rax)\n"
    "    pushq $0\n    popfq\n"
    "    pop %rdx\n"
    "    pop %r15\n    pop %r14\n    pop %r13\n    pop %r12\n    pop %rbp\n    pop %rbx\n"
    "    ret\n"
    ".size run_machine, .-run_machine\n"
    ".type boundary_probe, @function\n"
    "boundary_probe:\n"
    "    mov %rdi, probe(%rip)\n"
    "    mov %rsi, probe+8(%rip)\n"
    "    mov %rdx, probe+16(%rip)\n"
    "    mov %rsp, probe+24(%rip)\n"
    "    pushfq\n"
    "    popq probe+32(%rip)\n"
    "    incq probe+40(%rip)\n"
    "    movabs $0x5a5a5a5a5a5a5a5a, %rcx\n"
    "    mov %rcx, %rdx\n    mov %rcx, %rsi\n    mov %rcx, %rdi\n    mov %rcx, %r8\n"
    "    mov %rcx, %r9\n    mov %rcx, %r10\n    mov %rcx, %r11\n"
    /* ZF and PF set; CF, SF and OF clear. */
    "    xor %eax, %eax\n"
    "    ret\n"
    ".size boundary_probe, .-boundary_probe\n");

/* One 32-bit half of the raw TLS write word. */
static bool is_raw_write_word(opnd_t opnd) {
    return opnd_is_far_base_disp(opnd) && opnd_get_segment(opnd) == raw_tls_register &&
           opnd_get_base(opnd) == DR_REG_NULL && opnd_get_index(opnd) == DR_REG_NULL &&
           opnd_get_size(opnd) == OPSZ_8 &&
           opnd_get_disp(opnd) == (int)(raw_tls_offset + RAW_TLS_WRITE * sizeof(void *));
}

/* The emitted sequences address raw TLS through GS. Point it at slots only
 * while one runs: the standalone runtime still decodes between runs. */
static void run_with_slots(byte *code, reg_t *slots) {
    reg_t original, rcx, r11;
    assert(syscall(SYS_arch_prctl, ARCH_GET_GS, &original) == 0);
    assert(syscall(SYS_arch_prctl, ARCH_SET_GS, slots) == 0);
    run_entry(code, 0x1111, 0x2222, &rcx, &r11);
    assert(syscall(SYS_arch_prctl, ARCH_SET_GS, original) == 0);
}

/* One block entry before a ret. Returns the address of the ret. */
static byte *encode_latency_entry(void *ctx, byte *code, size_t room, bool live, int count,
                                  uint32_t bound) {
    instrlist_t *bb = instrlist_create(ctx);
    instr_t *ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    if (live)
        insert_live_entry(ctx, bb, ret, count, ENTRY_PC, true, bound);
    else
        insert_flat_latency_charge(ctx, bb, ret, count, bound);
    /* A cached entry is one raw copy; a larger block is emitted directly. */
    assert((instr_get_next(instrlist_first(bb)) == ret) == (count <= FLAT_ENTRY_CACHE));
    byte *end = instrlist_encode(ctx, bb, code, true);
    assert(end && end <= code + room && end[-1] == 0xc3);
    instrlist_clear_and_destroy(ctx, bb);
    /* No instruction reads or writes a flag. Only a live entry leaves it, and
     * only through the thread's boundary routine. */
    int jumps = 0;
    for (byte *pc = code; pc < end - 1;) {
        instr_t in;
        instr_init(ctx, &in);
        byte *next = decode(ctx, pc, &in);
        assert(next);
        assert(!(instr_get_arith_flags(&in, DR_QUERY_DEFAULT) & (EFLAGS_READ_6 | EFLAGS_WRITE_6)));
        assert(instr_get_opcode(&in) != OP_call && instr_get_opcode(&in) != OP_jmp &&
               instr_get_opcode(&in) != OP_ret);
        if (instr_get_opcode(&in) == OP_jmp_ind) {
            opnd_t target = instr_get_target(&in);
            assert(opnd_is_base_disp(target) && opnd_get_base(target) == DR_REG_R11 &&
                   opnd_get_disp(target) == (int)offsetof(thread_data_t, boundary_routine));
            ++jumps;
        }
        instr_free(ctx, &in);
        pc = next;
    }
    assert(jumps == (live ? 1 : 0));
    return end - 1;
}

/* The latency entries execute against an isolated state. */
enum { LATENCY_PAGES = 4 };
static byte *latency_page;
static byte private_latency_stack[16384] __attribute__((aligned(16)));

static void set_executable(bool executable) {
    const size_t size = LATENCY_PAGES * (size_t)sysconf(_SC_PAGESIZE);
    assert(mprotect(latency_page, size, executable ? PROT_READ | PROT_EXEC
                                                   : PROT_READ | PROT_WRITE) == 0);
}

/* Relocate a thread stopped at every instruction boundary of an entry, and
 * let it re-enter the block: whichever path it takes, it is charged its count
 * and its bound exactly once. A query changes nothing and recovers the
 * scratch registers wherever they are spilled. */
static void sweep_latency_relocation(void *ctx, byte *code, byte *end, byte *copy,
                                     const thread_data_t *initial, int count, uint32_t bound,
                                     bool live) {
    const size_t length = (size_t)(end - code) + 1; /* with the ret */
    live_work_t page = {.ready = 1, .instructions = initial->published_instructions};
    int stops = 0;
    for (byte *stop = code;; stop = decode_next_pc(ctx, stop)) {
        size_t at = (size_t)(stop - code);
        set_executable(false);
        memcpy(copy, code, length);
        memset(copy + at, 0xc3, length - at); /* every path stops at or after stop */
        set_executable(true);
        thread_data_t d = *initial;
        reg_t slots[RAW_TLS_SLOTS] = {(reg_t)&d, 0x51, 0x52, 77};
        d.raw_tls_base = (byte *)slots;
        live_work = live ? &page : NULL;
        run_with_slots(copy, slots);
        thread_data_t stopped = d;
        dr_mcontext_t raw = {.pc = copy + at}, app = {.xcx = 0x99, .r11 = 0x98};
        dr_restore_state_info_t info = {.raw_mcontext = &raw, .mcontext = &app};
        info.fragment_info.cache_start_pc = copy;
        restoring = &d;
        assert(restore_state(ctx, false, &info));
        assert(!memcmp(&d, &stopped, sizeof(d)));
        assert(app.xcx == 0x99 || app.xcx == 0x1111);
        assert(app.r11 == 0x98 || app.r11 == 0x2222);
        /* Each spill and each reload is one 9-byte segment-relative move. */
        if (at >= 18 && stop <= end - 18)
            assert(app.xcx == 0x1111 && app.r11 == 0x2222);
        for (int i = 0; i < 2; ++i)
            assert(restore_state(ctx, true, &info));
        if (stop < end)
            run_with_slots(code, slots); /* re-entry at the block's start */
        if (live)
            settle_live_count(&d);
        assert(d.instructions == initial->instructions + (uint64_t)count);
        assert(d.latency_bound_x16 == initial->latency_bound_x16 + bound);
        assert(d.latency_entry_base == initial->latency_bound_x16);
        assert(d.block_instructions == (uint32_t)count && d.block_bound_x16 == bound);
        assert(!d.counter_overflows && !d.latency_error && !page.invalid);
        assert(slots[RAW_TLS_WRITE] == 0 || slots[RAW_TLS_WRITE] == WRITE_WORD_SETTLED);
        restoring = NULL;
        live_work = NULL;
        ++stops;
        if (stop == end)
            break;
    }
    assert(stops > 20);
}

/* Charge the same blocks and writes through the entry callbacks and through
 * the emitted flat entry, and settle the same replays: both keep the same
 * instructions and bound. */
static void check_latency_replay_equivalence(void *ctx, byte *entry_7_70, byte *entry_3_13) {
    (void)ctx;
    thread_data_t callback = {.instructions = 100, .latency_bound_x16 = 1000};
    thread_data_t flat = callback;
    reg_t slots[RAW_TLS_SLOTS] = {(reg_t)&flat, 0, 0, WRITE_WORD_SETTLED};
    flat.raw_tls_base = (byte *)slots;
    const app_pc start = (app_pc)0x1000, write = (app_pc)0x1010, next = (app_pc)0x1012;
    uint64_t packed;
    assert(pack_write_checkpoint(write, next, 3, &packed));
    for (int path = 0; path < 2; ++path) {
        thread_data_t *d = path ? &flat : &callback;
        restoring = d;
        flat_inline = raw_tls_enabled = path;
        /* A retried write returns its whole unexecuted suffix: 3 of 7. */
        if (path) {
            run_with_slots(entry_7_70, slots);
            slots[RAW_TLS_WRITE] = packed;
        } else {
            count_block_latency(7, start, 70);
            before_write(write, next, 3);
        }
        code_replay(ctx, DR_DURANTE_REPLAY_RETRY, write, write);
        assert(d->instructions == 104 && d->latency_bound_x16 == 1040 && d->restart_pc == write);
        /* The resumed block, then a completed write that keeps 1 of its 3. */
        if (path) {
            run_with_slots(entry_3_13, slots);
            slots[RAW_TLS_WRITE] = packed;
        } else {
            count_block_latency(3, write, 13);
            before_write(write, next, 3);
        }
        code_replay(ctx, DR_DURANTE_REPLAY_AFTER_WRITE, NULL, next);
        assert(d->instructions == 105 && d->latency_bound_x16 == 1045);
        assert(!d->replay_error && !d->latency_error && !d->restart_pc && !d->counter_overflows);
        check_flat_counter(d);
        assert(!d->counter_overflows);
    }
    restoring = NULL;
    flat_inline = raw_tls_enabled = false;
}

static void check_latency_entries(void *ctx) {
    const bool saved_flat = flat_inline, saved_raw = raw_tls_enabled;
    const size_t page = (size_t)sysconf(_SC_PAGESIZE);
    latency_page = mmap(NULL, LATENCY_PAGES * page, PROT_READ | PROT_WRITE,
                        MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(latency_page != MAP_FAILED);
    byte *flat = latency_page, *live = latency_page + page / 2, *large = latency_page + page;
    byte *odd = large + page / 2, *small = latency_page + 2 * page, *other = small + page / 4;
    byte *routine = small + page / 2, *copy = latency_page + 3 * page;
    latency_bound_enabled = true;
    byte *flat_end = encode_latency_entry(ctx, flat, page / 2, false, 5, 1000);
    byte *live_end = encode_latency_entry(ctx, live, page / 2, true, 5, 1000);
    byte *large_end = encode_latency_entry(ctx, large, page / 2, false, FLAT_ENTRY_CACHE + 1, 4100);
    /* The largest cached entries, with 32-bit count displacements, fit. */
    encode_latency_entry(ctx, small, page / 4, false, FLAT_ENTRY_CACHE, INT32_MAX);
    encode_latency_entry(ctx, small, page / 4, true, FLAT_ENTRY_CACHE, INT32_MAX);
    encode_latency_entry(ctx, small, page / 4, false, 7, 70);
    encode_latency_entry(ctx, other, page / 4, false, 3, 13);
    /* The patched copy equals the entry emitted directly for the same bound. */
    {
        byte direct[2 * SEQUENCE_BYTES];
        instrlist_t *list = instrlist_create(ctx);
        emit_flat_latency_entry(ctx, list, NULL, 5, 1000, NULL);
        byte *direct_end = instrlist_encode(ctx, list, direct, true);
        instrlist_clear_and_destroy(ctx, list);
        assert(direct_end && direct_end - direct == flat_end - flat);
        assert(!memcmp(direct, flat, (size_t)(direct_end - direct)));
        list = instrlist_create(ctx);
        emit_live_entry(ctx, list, NULL, 5, ENTRY_PC, true, 1000, NULL);
        direct_end = instrlist_encode(ctx, list, direct, true);
        instrlist_clear_and_destroy(ctx, list);
        assert(direct_end && direct_end - direct == live_end - live);
        assert(!memcmp(direct, live, (size_t)(direct_end - direct)));
    }
    /* An unanalyzable block charges its count, keeps no bound and records
     * the block as the callback does; its callback makes the error. */
    {
        instrlist_t *bb = instrlist_create(ctx);
        instr_t *ret = INSTR_CREATE_ret(ctx);
        instrlist_append(bb, ret);
        emit_flat_latency_entry(ctx, bb, ret, 2, UINT32_MAX, NULL);
        byte *end = instrlist_encode(ctx, bb, odd, true);
        assert(end && end <= odd + page / 2);
        instrlist_clear_and_destroy(ctx, bb);
    }
    instrlist_t *boundary = instrlist_create(ctx);
    emit_boundary_routine(ctx, boundary);
    byte *routine_end = instrlist_encode(ctx, boundary, routine, true);
    assert(routine_end && routine_end <= small + page);
    instrlist_clear_and_destroy(ctx, boundary);
    set_executable(true);
    flat_inline = raw_tls_enabled = true;
    /* The flat entry charges count and bound, records the block and clears
     * the write word. The next entry latches a wrap of either counter before
     * it replaces their bases; check_flat_counter() latches the last. */
    const uint64_t starts[] = {0, (UINT64_C(1) << 56) - 4, (UINT64_C(1) << 63) - 4,
                               UINT64_MAX - 2999, UINT64_MAX - 1000, UINT64_MAX - 999,
                               UINT64_MAX - 1, UINT64_MAX};
    for (size_t i = 0; i < sizeof(starts) / sizeof(starts[0]); ++i) {
        thread_data_t d = {.instructions = 7, .latency_bound_x16 = starts[i]};
        reg_t slots[RAW_TLS_SLOTS] = {(reg_t)&d};
        d.raw_tls_base = (byte *)slots;
        for (int j = 0; j < 3; ++j) {
            uint64_t before = d.latency_bound_x16;
            slots[RAW_TLS_WRITE] = 77;
            run_with_slots(flat, slots);
            assert(slots[RAW_TLS_WRITE] == 0);
            assert(d.instructions == 7 + 5 * (uint64_t)(j + 1) && d.entry_base == 2 + 5 * (uint64_t)(j + 1));
            assert(d.latency_entry_base == before && d.latency_bound_x16 == before + 1000);
            assert(d.block_instructions == 5 && d.block_bound_x16 == 1000 && !d.latency_error);
            assert(d.counter_overflows == (before < starts[i]));
        }
        thread_data_t last = {.instructions = 7, .latency_bound_x16 = starts[i]};
        slots[RAW_TLS_STATE] = (reg_t)&last;
        last.raw_tls_base = (byte *)slots;
        run_with_slots(flat, slots);
        check_flat_counter(&last);
        assert(last.counter_overflows == (starts[i] > UINT64_MAX - 1000));
    }
    {
        thread_data_t d = {.instructions = 1, .latency_bound_x16 = 50};
        reg_t slots[RAW_TLS_SLOTS] = {(reg_t)&d};
        d.raw_tls_base = (byte *)slots;
        run_with_slots(large, slots);
        assert(d.instructions == 2 + FLAT_ENTRY_CACHE && d.latency_bound_x16 == 4150);
        assert(d.block_instructions == FLAT_ENTRY_CACHE + 1 && d.block_bound_x16 == 4100);
        d.latency_entry_base = 9; /* the unanalyzable entry keeps the base */
        run_with_slots(odd, slots);
        assert(d.instructions == 4 + FLAT_ENTRY_CACHE && d.latency_bound_x16 == 4150);
        assert(d.latency_entry_base == 9 && d.entry_base == 2 + FLAT_ENTRY_CACHE);
        assert(d.block_instructions == 2 && d.block_bound_x16 == UINT32_MAX);
        assert(!d.latency_error && !d.counter_overflows);
        restoring = &d;
        unanalyzable_block_entry();
        assert(d.latency_error && !d.counter_overflows);
        restoring = NULL;
    }
    /* The live entry charges the bound on both paths, after the count. */
    for (int slow = 0; slow < 2; ++slow) {
        live_work_t page_seen = {.ready = 1, .instructions = 4100};
        thread_data_t d = {.instructions = 4100, .published_instructions = 4100,
                           .live_room = slow ? -1 : 9, .room_settled = slow ? -1 : 9,
                           .latency_bound_x16 = 300, .boundary_routine = routine,
                           .boundary_stack_top = private_latency_stack + sizeof(private_latency_stack)};
        reg_t slots[RAW_TLS_SLOTS] = {(reg_t)&d, 0, 0, 77};
        d.raw_tls_base = (byte *)slots;
        live_work = &page_seen;
        run_with_slots(live, slots);
        settle_live_count(&d);
        assert(d.instructions == 4105 && d.latency_bound_x16 == 1300 && d.latency_entry_base == 300);
        assert(d.block_instructions == 5 && d.block_bound_x16 == 1000);
        assert(d.entry_room == (slow ? ENTRY_ROOM_CHARGED : 9));
        assert(slots[RAW_TLS_WRITE] == (slow ? WRITE_WORD_SETTLED : 0));
        assert(!d.counter_overflows && !page_seen.invalid);
        live_work = NULL;
    }
    /* Relocation at every boundary of the flat, uncached and live entries,
     * and on both live paths. */
    thread_data_t initial = {.instructions = 4100, .latency_bound_x16 = 300};
    sweep_latency_relocation(ctx, flat, flat_end, copy, &initial, 5, 1000, false);
    sweep_latency_relocation(ctx, large, large_end, copy, &initial, FLAT_ENTRY_CACHE + 1, 4100,
                             false);
    for (int slow = 0; slow < 2; ++slow) {
        thread_data_t live_initial = {
            .instructions = 4100, .published_instructions = 4100, .latency_bound_x16 = 300,
            .live_room = slow ? -1 : 9, .room_settled = slow ? -1 : 9, .boundary_routine = routine,
            .boundary_stack_top = private_latency_stack + sizeof(private_latency_stack)};
        sweep_latency_relocation(ctx, live, live_end, copy, &live_initial, 5, 1000, true);
    }
    check_latency_replay_equivalence(ctx, small, other);
    latency_bound_enabled = false;
    flat_inline = saved_flat;
    raw_tls_enabled = saved_raw;
    assert(munmap(latency_page, LATENCY_PAGES * page) == 0);
}

/* The segment-relative live clock (tls_live): its entry, its routine, both
 * paths against real slots and relocation at every reachable stop. */
enum { TLS_PAGES = 3 };
static byte *tls_page;
static byte tls_private_stack[16384] __attribute__((aligned(16)));

static void tls_executable(bool executable) {
    const size_t size = TLS_PAGES * (size_t)sysconf(_SC_PAGESIZE);
    assert(mprotect(tls_page, size, executable ? PROT_READ | PROT_EXEC
                                               : PROT_READ | PROT_WRITE) == 0);
}

static void tls_slots_for(reg_t *slots, thread_data_t *d, int64_t room, byte *routine) {
    memset(slots, 0, RAW_TLS_LIVE_SLOTS * sizeof(*slots));
    slots[RAW_TLS_STATE] = (reg_t)d;
    uint64_t previous;
    assert(pack_write_checkpoint(ENTRY_PC, ENTRY_PC + 7, 9, &previous));
    slots[RAW_TLS_WRITE] = (previous << 32) | (uint32_t)room;
    slots[RAW_TLS_ROUTINE] = (reg_t)routine;
    d->boundary_stack_top = tls_private_stack + sizeof(tls_private_stack);
    slots[RAW_TLS_STACK_TOP] = (reg_t)d->boundary_stack_top;
    d->raw_tls_base = (byte *)slots;
    d->room_settled = room;
}

/* Force a callback and model the raw entry's provisional subtraction.
 * Give the true block length separately to check the tag decoder. */
static void tls_callback(thread_data_t *d, int tag, int count, app_pc pc) {
    set_fast_until(d, 0);
    store_live_room(d, -1 - count);
    charge_boundary_state(d, tag, pc);
}

/* Both raw entry layouts must select the block containing a zero-based
 * target, even when the target is the last instruction in the block. */
static void check_tls_targets(byte *entry, byte *routine) {
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    activity_tables_t tables = {0};
    assert(!live_work);
    for (unsigned target = 0; target < 10; ++target) {
        thread_data_t d = {.activity.tables = &tables, .locality.next = target};
        tls_slots_for(slots, &d, target, routine);
        run_with_slots(entry, slots);
        settle_live_count(&d);
        assert(d.instructions == 5 && d.activity.sum.blocks == (target < 5));
        run_with_slots(entry, slots);
        settle_live_count(&d);
        assert(d.instructions == 10 && d.activity.sum.blocks == 1);
        assert(d.locality.next == LIVE_WORK_BATCH + target);
        assert(!d.counter_overflows && !d.replay_error);
    }
    /* A publication and sampling deadline in the same block: the sample
     * belongs here, but this charge may be published only at the next entry. */
    thread_data_t d = {.activity.tables = &tables, .instructions = LIVE_WORK_BATCH - 3,
                       .locality.next = LIVE_WORK_BATCH};
    live_work_t page = {.ready = 1};
    live_work = &page;
    tls_slots_for(slots, &d, 2, routine);
    run_with_slots(entry, slots);
    assert(d.instructions == LIVE_WORK_BATCH + 2 && d.activity.sum.blocks == 1);
    assert(!page.instructions && !d.published_instructions && live_room(&d) < 0);
    run_with_slots(entry, slots);
    settle_live_count(&d);
    assert(page.instructions == LIVE_WORK_BATCH + 2 && !page.invalid);
    assert(d.published_instructions == page.instructions && d.instructions == LIVE_WORK_BATCH + 7);
    assert(d.activity.sum.blocks == 1 && d.locality.next == 2 * LIVE_WORK_BATCH);
    assert(!d.counter_overflows && !d.replay_error);
    /* Keep exact equality inline. One instruction either side must
     * produce the same publication as checking at every block entry. */
    for (int delta = -1; delta <= 1; ++delta) {
        uint64_t end = LIVE_WORK_BATCH + delta;
        d = (thread_data_t){.activity.tables = &tables, .instructions = end - 10,
                            .locality.next = LIVE_WORK_BATCH + 30};
        page = (live_work_t){.ready = 1};
        tls_slots_for(slots, &d, -1, routine);
        tls_callback(&d, 5, 5, ENTRY_PC);
        run_with_slots(entry, slots);
        assert(!page.instructions && !d.published_instructions);
        if (delta <= 0) {
            assert(d.instructions == end - 5 && live_room(&d) == -delta);
            assert(slots[RAW_TLS_WRITE] == (uint64_t)-delta);
        } else
            assert(d.instructions == end && live_room(&d) < 0);
        run_with_slots(entry, slots);
        if (delta < 0) {
            assert(!page.instructions && d.instructions == end + 5);
            run_with_slots(entry, slots);
            end += 5;
        }
        assert(d.instructions == end + 5 && page.instructions == end);
        assert(d.published_instructions == end && !page.invalid && !d.activity.sum.blocks);
    }
    /* A sampling deadline overrides the optimization even at equality. */
    page = (live_work_t){.ready = 1};
    d = (thread_data_t){.activity.tables = &tables, .instructions = LIVE_WORK_BATCH - 10,
                        .locality.next = LIVE_WORK_BATCH - 1};
    tls_slots_for(slots, &d, -1, routine);
    tls_callback(&d, 5, 5, ENTRY_PC);
    run_with_slots(entry, slots);
    assert(d.instructions == LIVE_WORK_BATCH && d.activity.sum.blocks == 1);
    assert(!page.instructions && !live_room(&d));
    run_with_slots(entry, slots);
    assert(page.instructions == LIVE_WORK_BATCH && !page.invalid && d.activity.sum.blocks == 1);
    live_work = NULL;
}

/* Opportunistic publication uses the completed prefix only. Exercise
 * both raw entry layouts, the lowest eligible delta, exact batch
 * boundaries and a sample at the end of the current entry. */
static void check_sample_publication(byte *entry, byte *routine) {
    const unsigned deltas[] = {0, 255, 256, 257, 3973, 4090, 4091, 4092, 4095, 4096};
    activity_tables_t tables = {0};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    assert(!live_work);
    for (unsigned i = 0; i < sizeof(deltas)/sizeof(deltas[0]); ++i) {
        unsigned delta = deltas[i];
        for (unsigned pos = 0; pos <= 5; ++pos) {
            unsigned before = 17 + delta;
            unsigned target = before + pos;
            thread_data_t d = {.activity.tables = &tables,
                               .instructions = before, .published_instructions = 17,
                               .rep_movs_bytes = 33, .published_movs = 3,
                               .rep_stos_bytes = 55, .published_stos = 5,
                               .locality.next = target};
            live_work_t page = {.ready = 1, .instructions = 17, .movs = 3, .stos = 5};
            live_work = &page;
            tls_slots_for(slots, &d, -1, routine);
            run_with_slots(entry, slots);
            bool due = pos < 5;
            bool publish = delta >= 4096 || (due && delta >= 256 && delta + 5 < 4096);
            assert(!page.invalid && page.instructions == (publish ? before : 17));
            assert(page.movs == (publish ? 33u : 3u) && page.stos == (publish ? 55u : 5u));
            assert(d.published_instructions == page.instructions && d.instructions == before + 5);
            assert(d.published_movs == page.movs && d.published_stos == page.stos);
            assert(d.activity.sum.blocks == (unsigned)due && d.entry_base == before);
            assert(d.locality.next == target + (due ? 4096 : 0));
            uint64_t stop = d.published_instructions + 4097;
            if (d.locality.next + 1 < stop)
                stop = d.locality.next + 1;
            assert(d.fast_until == stop);
            if (delta < 4096 && delta + 5 >= 4096) {
                run_with_slots(entry, slots);
                assert(page.instructions == before + 5);
            }
            publish_live_work(&d, true);
            assert(!page.invalid && page.instructions == d.instructions);
            assert(page.movs == 33 && page.stos == 55);
            live_work = NULL;
        }
    }
    /* An outstanding REP restart can still need correction. The
     * sample will be retried and must not force a flush here. */
    thread_data_t d = {.instructions = 3990, .published_instructions = 17,
                       .locality.next = 3990, .activity.tables = &tables,
                       .restart_base = 3990, .restart_pc = ENTRY_PC, .restart_rep = true};
    live_work_t page = {.ready = 1, .instructions = 17};
    live_work = &page;
    tls_slots_for(slots, &d, -1, routine);
    tls_callback(&d, 5, 5, ENTRY_PC);
    assert(d.restart_entered && !page.invalid && page.instructions == 17);
    assert(d.instructions == 3995 && d.locality.next == 3990 && !d.activity.sum.blocks);
    assert(!d.fast_until && !d.replay_error);
    live_work = NULL;
}

/* Relocate a thread stopped at each boundary the taken path reaches, then
 * let it enter the block again: it is charged exactly once. A query changes
 * nothing, every restore recovers RCX while it is spilled, and restoring the
 * same stop twice returns the charge once. */
static void sweep_tls_relocation(void *ctx, byte *code, byte *end, byte *copy, byte *branch,
                                 byte *fast, byte *jump, byte *routine, int phase, byte *spill,
                                 int count) {
    /* A forced callback, a crossing on the last instruction, and the
     * fast path leaving exactly zero room for the next entry. */
    int initial[] = {-1, count - 1, count};
    bool slow = initial[phase] < count;
    const size_t length = (size_t)(end - code) + 1; /* with the ret */
    int stops = 0;
    for (byte *stop = code;; stop = decode_next_pc(ctx, stop)) {
        /* The fast path takes the branch to fast; the slow one leaves at the jump. */
        bool reached = slow ? stop <= jump || stop == end : stop <= branch || stop >= fast;
        if (reached) {
            size_t at = (size_t)(stop - code);
            tls_executable(false);
            memcpy(copy, code, length);
            memset(copy + at, 0xc3, length - at);
            tls_executable(true);
            thread_data_t d;
            memset(&d, 0, sizeof(d));
            d.instructions = d.published_instructions = 4100;
            activity_tables_t tables = {0};
            d.activity.tables = &tables;
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, initial[phase], routine);
            reg_t before = slots[RAW_TLS_WRITE];
            live_work_t page = {.ready = 1, .instructions = 4100};
            live_work = &page;
            restoring = &d;
            run_with_slots(copy, slots);
            settle_live_count(&d);
            d.locality.pending_pc = ENTRY_PC;
            d.activity.pending = ENTRY_PC;
            d.activity.guard_sites = 4;
            d.activity.link.site.pc = ENTRY_PC;
            d.activity.fill_tick = 1;
            d.activity.completed_stream = 1;
            d.activity.fragment_head.pc = ENTRY_PC;
            d.activity.variable_fragment = true;
            d.activity.traversal = true;
            d.activity.circuit_next = 32;
            d.activity.repeating = true;
            d.activity.regular_branch = true;
            d.activity.candidate_periods = 2;
            d.activity.index_site.pc = ENTRY_PC;
            d.activity.periodic_pending = true;
            d.activity.period.pc = d.activity.division.pc = d.activity.companion.pc = ENTRY_PC;
            d.activity.probe = (loop_probe_t){.pc = ENTRY_PC, .gap = 1, .value = 77};
            thread_data_t stopped = d;
            reg_t stopped_word = slots[RAW_TLS_WRITE];
            /* The last fast instruction reloads RCX or clears the upper half.
             * Only the latter can still have the previous write after charging. */
            if (!slow && stop < end && decode_next_pc(ctx, stop) == end) {
                assert((int32_t)stopped_word == 0 && d.instructions == 4100u + count);
                assert((stopped_word >> 32) == (spill == code ? 0 : before >> 32));
            }
            dr_mcontext_t raw = {.pc = copy + at}, app = {.xcx = 0x99};
            dr_restore_state_info_t info = {.raw_mcontext = &raw, .mcontext = &app};
            info.fragment_info.cache_start_pc = copy;
            assert(restore_state(ctx, false, &info));
            assert(!memcmp(&d, &stopped, sizeof(d)) && slots[RAW_TLS_WRITE] == stopped_word);
            /* RCX is spilled from its spill until the final reload or, in the
             * flag-dead entry, until the slow path leaves for the routine. */
            bool spilled = spill == code ? stop > code && stop < end : slow && stop > spill && stop <= jump;
            assert(app.xcx == (spilled ? 0x1111 : 0x99));
            for (int i = 0; i < 2; ++i)
                assert(restore_state(ctx, true, &info));
            assert(!d.locality.pending_pc && !d.activity.pending);
            assert(!d.activity.circuit_next && !d.activity.repeating && !d.activity.index_site.pc);
            assert(!d.activity.guard_sites && !d.activity.traversal && !d.activity.fragment_head.pc);
            assert(!d.activity.variable_fragment);
            assert(!d.activity.regular_branch && !d.activity.candidate_periods);
            assert(!d.activity.periodic_pending && !d.activity.period.pc && !d.activity.division.pc);
            assert(!d.activity.companion.pc && !d.activity.link.site.pc);
            assert(!d.activity.fill_tick && !d.activity.completed_stream);
            assert(!d.activity.probe.gap && !d.activity.probe.value && !d.activity.probe.pc);
            assert(d.instructions == (stop < end ? 4100u : 4100u + count));
            if (stop < end)
                run_with_slots(code, slots); /* re-entry at the block's start */
            settle_live_count(&d);
            assert(d.instructions == 4100u + count);
            assert(!d.counter_overflows && !d.replay_error && !page.invalid);
            assert((slots[RAW_TLS_WRITE] >> 32) == 0 || (slots[RAW_TLS_WRITE] >> 32) == WRITE_WORD_SETTLED);
            restoring = NULL;
            live_work = NULL;
            ++stops;
        }
        if (stop == end)
            break;
    }
    /* Count the decoded instructions on the fast path, excluding its final ret. */
    if (!slow)
        assert(stops - 1 == (spill == code ? 8 : 3));
    else
        assert(stops >= (spill == code ? 7 : 9));
}

/* A block of the given application instructions, each built by its caller. */
static bool flags_dead_for(void *ctx, instr_t *const *code, int count) {
    instrlist_t *bb = instrlist_create(ctx);
    for (int i = 0; i < count; ++i)
        instrlist_append(bb, code[i]);
    bool dead = entry_flags_dead(bb);
    instrlist_clear_and_destroy(ctx, bb);
    return dead;
}

/* The flag-dead entry: where it applies, its two paths and relocation. */
static void check_tls_dead_entries(void *ctx, byte *routine, byte *copy) {
#define RAX opnd_create_reg(DR_REG_RAX)
#define RBX opnd_create_reg(DR_REG_RBX)
#define RCX opnd_create_reg(DR_REG_RCX)
#define JNE(c) INSTR_CREATE_jcc(c, OP_jne, opnd_create_pc((app_pc)0x1000))
    {
        instr_t *a[] = {INSTR_CREATE_add(ctx, RAX, OPND_CREATE_INT8(1)), JNE(ctx)};
        assert(flags_dead_for(ctx, a, 2));
        instr_t *b[] = {INSTR_CREATE_lea(ctx, RAX, opnd_create_base_disp(DR_REG_RBX, DR_REG_NULL, 0, 8, OPSZ_lea)),
                        INSTR_CREATE_inc(ctx, RBX), INSTR_CREATE_test(ctx, RAX, RAX), JNE(ctx)};
        assert(flags_dead_for(ctx, b, 4));
        instr_t *c[] = {INSTR_CREATE_xor(ctx, opnd_create_reg(DR_REG_EAX), opnd_create_reg(DR_REG_EAX)),
                        INSTR_CREATE_ret(ctx)};
        assert(flags_dead_for(ctx, c, 2));
        /* A load can fault before the flags are written. */
        instr_t *d[] = {INSTR_CREATE_mov_ld(ctx, RAX, OPND_CREATE_MEMPTR(DR_REG_RBX, 0)),
                        INSTR_CREATE_cmp(ctx, RAX, RBX), JNE(ctx)};
        assert(!flags_dead_for(ctx, d, 3));
        /* So can the writer itself. */
        instr_t *e[] = {INSTR_CREATE_cmp(ctx, OPND_CREATE_MEMPTR(DR_REG_RBX, 0), RAX), JNE(ctx)};
        assert(!flags_dead_for(ctx, e, 2));
        /* A read of the incoming carry, a partial writer, a shift whose count
         * can be zero, a conditional move and a division. */
        instr_t *f[] = {INSTR_CREATE_adc(ctx, RAX, RBX), JNE(ctx)};
        assert(!flags_dead_for(ctx, f, 2));
        instr_t *g[] = {INSTR_CREATE_inc(ctx, RAX), JNE(ctx)};
        assert(!flags_dead_for(ctx, g, 2));
        instr_t *h[] = {INSTR_CREATE_shl(ctx, RAX, opnd_create_reg(DR_REG_CL)), JNE(ctx)};
        assert(!flags_dead_for(ctx, h, 2));
        instr_t *i[] = {INSTR_CREATE_cmovcc(ctx, OP_cmovz, RAX, RBX), INSTR_CREATE_add(ctx, RAX, RBX)};
        assert(!flags_dead_for(ctx, i, 2));
        instr_t *j[] = {INSTR_CREATE_div_1(ctx, opnd_create_reg(DR_REG_BL)),
                        INSTR_CREATE_add(ctx, RAX, RBX)};
        assert(!flags_dead_for(ctx, j, 2));
        /* A block that leaves before writing every flag. */
        instr_t *k[] = {INSTR_CREATE_mov_ld(ctx, RAX, RBX), JNE(ctx)};
        assert(!flags_dead_for(ctx, k, 2));
        /* Inserted code ahead of the application (an emulation label). */
        instr_t *l[] = {INSTR_CREATE_label(ctx), INSTR_CREATE_add(ctx, RAX, RBX)};
        assert(!flags_dead_for(ctx, l, 2));
    }
#undef JNE
#undef RAX
#undef RBX
#undef RCX
    const size_t page = (size_t)sysconf(_SC_PAGESIZE);
    byte *code = mmap(NULL, page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(code != MAP_FAILED);
    byte *entry = code, *reporting = code + page / 2;
    instrlist_t *bb = instrlist_create(ctx);
    instr_t *ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    insert_flat_live_charge(ctx, bb, ret, 5, ENTRY_PC, true);
    assert(instr_get_next(instrlist_first(bb)) == ret);
    byte *end = instrlist_encode(ctx, bb, entry, true);
    assert(end && end <= reporting && end[-1] == 0xc3);
    end -= 1;
    instrlist_clear_and_destroy(ctx, bb);
    bb = instrlist_create(ctx);
    ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    instr_t *report = XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_RAX), opnd_create_reg(DR_REG_RCX));
    instrlist_meta_preinsert(bb, ret, report);
    instrlist_meta_preinsert(bb, ret, XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_RDX),
                                                        opnd_create_reg(DR_REG_R11)));
    insert_flat_live_charge(ctx, bb, report, 5, ENTRY_PC, true);
    assert(instrlist_encode(ctx, bb, reporting, true) <= code + page);
    instrlist_clear_and_destroy(ctx, bb);
    /* The patched copy equals the entry emitted directly. */
    {
        byte direct[SEQUENCE_BYTES];
        instrlist_t *list = instrlist_create(ctx);
        instr_t *read = INSTR_CREATE_ret(ctx); /* Include the same implicit stack read. */
        instrlist_append(list, read);
        emit_tls_dead_entry(ctx, list, read, 5, ENTRY_PC, NULL, NULL);
        instrlist_remove(list, read);
        instr_destroy(ctx, read);
        byte *direct_end = instrlist_encode(ctx, list, direct, true);
        instrlist_clear_and_destroy(ctx, list);
        assert(direct_end && direct_end - direct == end - entry);
        assert(!memcmp(direct, entry, (size_t)(direct_end - direct)));
    }
    /* Only the segment reaches its state; only the countdown's compare and
     * subtraction write flags and only the branch reads them. */
    byte *branch = NULL, *fast = NULL, *jump = NULL, *spill = NULL;
    int writers = 0;
    for (byte *pc = entry; pc < end;) {
        instr_t in;
        instr_init(ctx, &in);
        byte *next = decode(ctx, pc, &in);
        assert(next && !instr_uses_reg(&in, DR_REG_R11));
        int op = instr_get_opcode(&in);
        uint flags = instr_get_arith_flags(&in, DR_QUERY_DEFAULT);
        if (flags & EFLAGS_WRITE_6) {
            assert(op == OP_sub);
            opnd_t room = instr_get_src(&in, 1);
            assert(is_raw_slot(room, RAW_TLS_WRITE) && opnd_get_size(room) == OPSZ_4);
            ++writers;
        }
        if (flags & EFLAGS_READ_6) {
            assert(op == OP_jns_short && !branch);
            branch = pc;
            fast = opnd_get_pc(instr_get_target(&in));
        }
        if (op == OP_mov_st && is_raw_slot(instr_get_dst(&in, 0), RAW_TLS_SPILL_RCX))
            spill = pc;
        if (next == end) {
            assert(op == OP_mov_st && is_raw_slot_at(instr_get_dst(&in, 0), RAW_TLS_WRITE, 4));
            assert(opnd_get_size(instr_get_dst(&in, 0)) == OPSZ_4);
        }
        if (op == OP_jmp_ind) {
            assert(!jump && is_raw_slot(instr_get_target(&in), RAW_TLS_ROUTINE));
            jump = pc;
        }
        assert(op != OP_jmp && op != OP_call);
        instr_free(ctx, &in);
        pc = next;
    }
    assert(writers == 1 && branch && spill && jump && branch < spill && spill < jump && jump < fast);
    assert(mprotect(code, page, PROT_READ | PROT_EXEC) == 0);
    for (int slow = 0; slow < 2; ++slow) {
        thread_data_t d;
        memset(&d, 0, sizeof(d));
        d.instructions = d.published_instructions = 4100;
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, slow ? -1 : 9, routine);
        live_work_t page_seen = {.ready = 1, .instructions = 4100};
        live_work = &page_seen;
        reg_t original, rcx, r11;
        assert(syscall(SYS_arch_prctl, ARCH_GET_GS, &original) == 0);
        assert(syscall(SYS_arch_prctl, ARCH_SET_GS, slots) == 0);
        run_entry(reporting, 0x1111, 0x2222, &rcx, &r11);
        assert(syscall(SYS_arch_prctl, ARCH_SET_GS, original) == 0);
        assert(rcx == 0x1111 && r11 == 0x2222);
        settle_live_count(&d);
        assert(d.instructions == 4105 && !d.counter_overflows && !page_seen.invalid);
        assert((slots[RAW_TLS_WRITE] >> 32) == (slow ? WRITE_WORD_SETTLED : 0));
        assert(slow ? slots[RAW_TLS_BOUNDARY_COUNT] == (UINT64_C(1) << 32 | 5) : (int32_t)slots[RAW_TLS_WRITE] == 4);
        live_work = NULL;
    }
    for (int phase = 0; phase < 3; ++phase)
        sweep_tls_relocation(ctx, entry, end, copy, branch, fast, jump, routine, phase, spill, 5);
    check_tls_targets(entry, routine);
    check_sample_publication(entry, routine);
    assert(munmap(code, page) == 0);
}

/* Check real DynamoRIO operands, including a partial-register clobber and
 * a second apparent chain whose base changes in the same iteration. */
static void check_guarded_chain(void *ctx, byte *routine) {
    instrlist_t *bb = instrlist_create(ctx);
    instr_t *cmp = INSTR_CREATE_cmp(ctx, opnd_create_reg(DR_REG_RCX), opnd_create_reg(DR_REG_RDI));
    instr_set_translation(cmp, ENTRY_PC);
    instrlist_append(bb, cmp);
    instr_t *exit = INSTR_CREATE_jcc(ctx, OP_jnb, opnd_create_pc(ENTRY_PC + 64));
    instrlist_append(bb, exit);
    uint32_t check_reads, reads;
    uint32_t guard = activity_tag(ctx, bb, 2, ENTRY_PC, true, &check_reads);
    assert(guard == (ACT_TAG | ACT_NO_ADDRESS | ACT_BRANCH | 2));
    uint32_t mark = locality_checked_reads(bb, guard, check_reads);
    assert(mark == (check_reads | LOCALITY_CHECK) && check_reads == (ACT_TARGET | (576u << ACT_BASE)));
    instr_set_target(exit, opnd_create_pc(ENTRY_PC + 4096));
    assert(activity_tag(ctx, bb, 2, ENTRY_PC, true, &reads) == guard && !reads);
    uint32_t distant = locality_checked_reads(bb, guard, reads);
    assert(distant == (ACT_TARGET | LOCALITY_CHECK_LONG));
    instrlist_clear(ctx, bb);

    app_pc pc = ENTRY_PC + 9;
    opnd_t src = opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 4, 16, OPSZ_4);
    instr_t *read = INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_ECX), src);
    instr_set_translation(read, pc);
    instrlist_append(bb, read);
    instrlist_append(bb, INSTR_CREATE_dec(ctx, opnd_create_reg(DR_REG_EDX)));
    instr_t *jump = INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC));
    instrlist_append(bb, jump);
    uint32_t body = activity_tag(ctx, bb, 3, pc, true, &reads);
    assert(reads == (ACT_TARGET | (503u << ACT_BASE) | 1u));
    uint32_t word = locality_checked_reads(bb, body, reads);
    assert(word == (reads | LOCALITY_CHECK_INDEX));
    for (unsigned back = 1; back <= 46; ++back) {
        instr_set_target(jump, opnd_create_pc(pc - back));
        uint32_t ordinary;
        assert(activity_tag(ctx, bb, 3, pc, true, &ordinary) == body);
        assert(locality_checked_reads(bb, body, ordinary) ==
               (back < 2 || back > 45 ? ordinary : ordinary | LOCALITY_CHECK_INDEX));
    }
    instrlist_clear_and_destroy(ctx, bb);

    enum { EXACT, LONG, OFFSET, NOT_GUARD, EXIT, CHANGED, NO_PC, RESTART, CUT, WRONG_TARGET,
           PLAIN_CHAIN, TWICE, UNMARKED };
    for (int mode = EXACT; mode <= UNMARKED; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.entry_base = 300, .locality.next = 301, .activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | body;
        assert(boundary_reads(&d) == reads);
        slots[RAW_TLS_SPILL_RCX] = 37;
        assert(locality_sample(&d, 3, pc, body));
        assert(d.locality.pending_pc == pc && !d.locality.counts.serial_pairs);
        uint32_t middle = mode == LONG ? distant : mode == NOT_GUARD ? check_reads : mark;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)middle << 32 | guard;
        assert(boundary_reads(&d) == (mode == LONG ? 0 : check_reads));
        slots[RAW_TLS_SPILL_RCX] += 17;
        bool follow = locality_sample(&d, 2, ENTRY_PC + (mode == OFFSET), guard);
        assert(!d.locality.counts.serial_pairs);
        if (mode == OFFSET || mode == NOT_GUARD) {
            assert(!follow && !d.locality.pending_pc);
            continue;
        }
        assert(follow && d.locality.pending_pc == pc);
        if (mode == CUT) {
            clear_pending_samples(&d);
            assert(!d.locality.pending_pc);
            continue;
        }
        if (mode == RESTART)
            d.restart_pc = pc;
        app_pc next = mode == NO_PC ? NULL : mode == EXIT ? pc + 10 : pc;
        unsigned desc = mode == TWICE ? guard : mode == CHANGED ? body ^ (1u << ACT_SCALE) : body;
        unsigned end = mode == TWICE ? mark : mode == WRONG_TARGET ? word + (1u << ACT_BASE)
                                            : mode == UNMARKED ? reads : word;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)end << 32 | desc;
        assert(!locality_sample(&d, mode == PLAIN_CHAIN ? -12 : 3, next, desc));
        assert(!d.locality.pending_pc && d.locality.counts.serial_pairs == (mode <= LONG));
        assert(d.locality.counts.serial_far == (mode <= LONG));
        assert(!d.locality.counts.parallel_pairs && !d.locality.counts.parallel_far);
    }

    /* mov rax, [rcx] leaves rcx unchanged until the guard copies
     * rax back to rcx. A distributed single-read observation at
     * the guard and a confirmed hop are evidence of the same wait. */
    body = ACT_TAG | ACT_BRANCH | 3 | activity_address(OPND_CREATE_MEM64(DR_REG_RCX, 0));
    word = ACT_TARGET | (503u << ACT_BASE) | LOCALITY_TRANSFER;
    uint32_t copy = ACT_TARGET | (576u << ACT_BASE) | ((1 ^ STREAM_NULL) << 4) | STREAM_NULL;
    for (int large = 0; large <= 1; ++large) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        slots[RAW_TLS_SPILL_RCX] = 8192;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | body;
        tables.distributed[branch_slot(pc) % LINK_SETS] =
            (sparse_base_t){.pc = pc, .address = 5u << 20, .direction = 1};
        observe_activity(&d, body, pc, true, 3);
        assert(d.activity.base_desc == body && d.activity.base_cold);
        assert(locality_sample(&d, 3, pc, body));
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)copy << 32 | (guard + 1);
        observe_activity(&d, guard + 1, ENTRY_PC, false, 3);
        assert(d.activity.sum.load_delay_x4 == (128 * 16 + 1) / 3);
        assert(locality_sample(&d, 3, ENTRY_PC, guard + 1));
        slots[RAW_TLS_SPILL_RCX] = large ? 32u << 20 : 8256;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | body;
        assert(!locality_sample(&d, 3, pc, body));
        assert(d.locality.counts.serial_pairs == 1);
        assert(d.activity.sum.load_delay_x4 == (large ? PRESSURE_LIMIT : (128 * 16 + 1) / 3));
    }
}

static void check_restart_traces(void) {
    const unsigned a = 1u << (DR_REG_RAX - DR_REG_RAX);
    const unsigned b = 1u << (DR_REG_RBX - DR_REG_RAX);
    const unsigned c = 1u << (DR_REG_RCX - DR_REG_RAX);
    const unsigned mem = 1u << STREAM_NULL;
    const unsigned body = ((b | c | mem) << 16) | c;
    const unsigned reset = c;
    locality_site_t site = {.reg = DR_REG_RCX, .uses_index = true,
        .activity = activity_address(opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 4, 0, OPSZ_4))};
    enum { RESET, CARRY, DELAYED, REBASE, THROUGH_MEMORY, RELOAD, FAR_STACK, RELOAD_STACK,
           UNROLLED_STACK, UNKNOWN,
           CHANGED_PATH, CHANGED_TRIPS, INTERRUPTED, NEAR_STACK, LONGER, WITHIN, OUTSIDE };
    for (int mode = RESET; mode <= OUTSIDE; ++mode) {
        int visits = mode == LONGER ? 36 : mode == WITHIN ? 78 : mode == OUTSIDE ? 79 : 5;
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, NULL);
        d.activity.sum.blocks = 1;
        int tag = locality_tag(4, &site);
        if (mode == UNROLLED_STACK) {
            /* The second of two self-fed reads can point at a spill
             * even when the entry address is on another allocation. */
            tag -= LOCALITY_UNROLLED;
            d.locality.pending_repeats = 2;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(2u << LOCALITY_REPEAT_SHIFT) << 32;
        }
        d.locality.pending_pc = ENTRY_PC;
        d.locality.pending_tag = tag;
        d.locality.pending_flow = body;
        d.locality.pending_fixed = sampled_reg(&d, DR_REG_RBX - DR_REG_RAX);
        unsigned flow[] = {0, reset, 0};
        if (mode == CARRY)
            flow[1] = c << 16 | c;
        if (mode == DELAYED) {
            /* Keep the previous result in A for a full traversal. */
            flow[0] = a << 16 | b;
            flow[1] = c << 16 | a;
            flow[2] = b << 16 | c;
        }
        if (mode == REBASE)
            flow[0] = c << 16 | b;
        if (mode == THROUGH_MEMORY || mode == RELOAD)
            flow[0] = (c | mem) << 16 | mem;
        if (mode == NEAR_STACK || mode == FAR_STACK || mode == RELOAD_STACK || mode == UNROLLED_STACK) {
            flow[0] = c << 16 | mem;
            slots[RAW_TLS_SAVED_RSP] = d.locality.pending_fixed + (UINT64_C(1) << 32)
                                      + (mode == NEAR_STACK ? 64 : 65);
        }
        if (mode == RELOAD || mode == RELOAD_STACK)
            flow[1] = mem << 16 | c;
        if (mode == UNKNOWN)
            flow[1] = UINT32_MAX;
        for (int lap = 0; lap <= 2; ++lap) {
            for (int gap = 0; gap < (lap == 2 ? 1 : 3); ++gap) {
                if (lap == 1 && mode == INTERRUPTED)
                    clear_pending_samples(&d);
                app_pc pc = ENTRY_PC + 12 + 8 * gap + (mode == CHANGED_PATH && lap && gap == 2);
                slots[RAW_TLS_FLOW] = flow[gap];
                chain_restart(&d, pc, 2, 0, false);
                d.locality.pending_pc = NULL;
                d.entry_base += 2;
            }
            if (lap == 2)
                break;
            slots[RAW_TLS_FLOW] = body;
            for (int i = 0; i < visits + (mode == CHANGED_TRIPS && lap); ++i) {
                chain_restart(&d, ENTRY_PC, tag, ACT_TAG | 4, false);
                d.entry_base += 4;
            }
        }
        assert(!d.locality.probe.slot);
        slots[RAW_TLS_FLOW] = body;
        chain_restart(&d, ENTRY_PC, tag, ACT_TAG | 4, true);
        assert(d.locality.periodic == (mode < UNKNOWN || mode == LONGER || mode == WITHIN));
        unsigned expected = mode == RESET || mode == FAR_STACK ? 26 :
                            mode == LONGER ? 150 : mode == WITHIN ? 318 : 0;
        assert(d.locality.overlap == expected);
        if (mode != RESET)
            continue;
        /* A padded first trip and a plain trip represent the same
         * traversal only when the exact byte gap and lengths agree. */
        uint32_t prefix = (6 | (2u << 9)) << 8;
        int long_tag = locality_tag(6, &site);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(prefix | 1) << 32 | (uint32_t)long_tag;
        chain_restart(&d, ENTRY_PC - 6, long_tag, ACT_TAG | 6, true);
        assert(d.locality.overlap == 26);
        chain_restart(&d, ENTRY_PC - 5, long_tag, ACT_TAG | 6, true);
        assert(!d.locality.overlap);
        slots[RAW_TLS_BOUNDARY_COUNT] = (UINT64_C(1) << 32) | (uint32_t)tag;
        /* A phase shift to a long uninterrupted traversal at the
         * same PC and base cannot retain the old overlap indefinitely. */
        d.activity.sum.blocks += 32;
        chain_restart(&d, ENTRY_PC, tag, ACT_TAG | 4, true);
        assert(d.locality.probe.slot);
        for (int i = 0; i < 5; ++i) {
            d.entry_base += 4;
            chain_restart(&d, ENTRY_PC, tag, ACT_TAG | 4, false);
        }
        assert(!d.locality.probe.slot);
        chain_restart(&d, ENTRY_PC, tag, ACT_TAG | 4, true);
        assert(!d.locality.periodic && !d.locality.overlap);
    }
}

/* The parallel depth is a cost bound, never a TLS index. Refuse
 * inconsistent widths, stack descriptors and serial count aliases. */
static void check_parallel_depth(void *ctx) {
    enum { PAIR, GROUPED, SINGLE, UNEVEN, CHANGED, STACK, SIDE_READ, SIDE_WRITE };
    for (unsigned mode = PAIR; mode <= SIDE_WRITE; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        unsigned reads = mode == SINGLE ? 2 : mode == UNEVEN ? 3 : 4;
        for (unsigned i = 0; i < reads; ++i) {
            unsigned lane = mode == GROUPED ? i / 2 : i % 2;
            reg_id_t reg = lane ? DR_REG_R11 : DR_REG_RCX;
            reg_id_t base = mode == STACK && lane ? DR_REG_RSP : DR_REG_RBX;
            opnd_t src = opnd_create_base_disp(base, reg, 4, mode == CHANGED && i == 3 ? 32 : 0, OPSZ_4);
            instr_t *in = INSTR_CREATE_mov_ld(ctx, opnd_create_reg(lane ? DR_REG_R11D : DR_REG_ECX), src);
            instr_set_translation(in, ENTRY_PC + 4 * i);
            instrlist_append(bb, in);
        }
        unsigned n = reads + 1;
        if (mode == SIDE_READ || mode == SIDE_WRITE) {
            opnd_t mem = opnd_create_base_disp(DR_REG_RBX, DR_REG_NULL, 0, 4, OPSZ_4);
            opnd_t val = opnd_create_reg(DR_REG_EDX);
            instrlist_append(bb, mode == SIDE_READ ? INSTR_CREATE_mov_ld(ctx, val, mem)
                                                   : INSTR_CREATE_mov_st(ctx, mem, val));
            ++n;
        }
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        locality_site_t site;
        assert(locality_site(ctx, bb, n, &site) && site.parallel);
        assert(site.depth == (mode == SINGLE ? 1u : mode <= GROUPED ? 2u : 0u));
        assert(!(site.loads >> LOCALITY_REPEAT_SHIFT));
        uint32_t word;
        int tag = tls_entry_tag(ctx, bb, n, ENTRY_PC, &site, &word);
        assert(tag == locality_tag(n, &site));
        assert((word & (LOCALITY_DEPTH - 1)) >> LOCALITY_REPEAT_SHIFT == site.depth);
        assert(!!(word & LOCALITY_DEPTH) == !!site.depth);
        instrlist_clear_and_destroy(ctx, bb);
    }
    activity_tables_t tables = {0};
    thread_data_t d = {.activity.tables = &tables};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, -1, NULL);
    locality_site_t site = {.uses_index = true, .reg = DR_REG_RCX, .parallel = true,
        .activity = activity_address(opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 4, 0, OPSZ_4))};
    int single = locality_tag(8, &site);
    int tag = single - LOCALITY_UNROLLED;
    const unsigned counts[] = {0, 1, 2, 3, 4, 15, 255};
    for (unsigned i = 0; i < sizeof(counts) / sizeof(*counts); ++i) {
        unsigned depth = counts[i];
        for (unsigned n = 0; n <= 9; ++n) {
            uint32_t word = LOCALITY_DEPTH | (depth << LOCALITY_REPEAT_SHIFT) | n;
            for (int mode = 0; mode <= 4; ++mode) {
                int desc = mode == 1 ? single : mode == 2 ? tag - LOCALITY_STACK :
                           mode == 3 ? tag + LOCALITY_PARALLEL : tag;
                slots[RAW_TLS_BOUNDARY_COUNT] =
                    (uint64_t)(word | (mode == 4 ? LOCALITY_NARROW : 0)) << 32 | (uint32_t)desc;
                bool ok = depth && n <= 7 && n >= 2 * depth && !(n % depth) &&
                          ((mode == 1 && depth == 1) || (!mode && depth > 1));
                assert(locality_sample(&d, desc, ENTRY_PC, 0) == ok);
                if (ok) {
                    assert(!d.locality.pending_repeats && d.locality.pending_depth == depth);
                    assert(d.locality.pending_lanes == n / depth);
                }
                clear_pending_samples(&d);
            }
        }
    }
}

/* A branchless search can keep the best ancestor in another
 * register while moving the chosen child back to the original one. */
static void check_selected_node(void *ctx, byte *routine) {
    enum { COLD, HOT, STALE, WRONG_COPY, NARROW, WRONG_CHILD, OVERWRITE };
    for (int mode = COLD; mode <= OVERWRITE; ++mode) {
        byte code[] = {
            0x39, 0x78, 0x20,               /* cmp %edi, 32(%rax) */
            0x48, 0x8b, 0x48, 0x18,         /* mov 24(%rax), %rcx */
            0x48, 0x0f, 0x43, 0x48, 0x10,   /* cmovae 16(%rax), %rcx */
            0x48, 0x0f, 0x43, 0xd0,         /* cmovae %rax, %rdx */
            0x48, 0x89, 0xc8,               /* mov %rcx, %rax */
            0x48, 0x85, 0xc0, 0x75, 0xe8    /* test and repeat */
        };
        if (mode == WRONG_COPY)
            code[18] = 0xd0;
        if (mode == NARROW)
            code[16] = 0x40;
        if (mode == WRONG_CHILD)
            code[11] = 0x18;
        if (mode == OVERWRITE)
            code[15] = 0xc8;
        instrlist_t *bb = instrlist_create(ctx);
        for (byte *pc = code; pc < code + sizeof code; ) {
            instr_t *in = instr_create(ctx);
            pc = decode(ctx, pc, in);
            assert(pc);
            instrlist_append(bb, in);
        }
        uint32_t raw;
        instr_t *saved = NULL;
        uint32_t desc = activity_tag_impl(ctx, bb, 7, code, true, &raw, &saved);
        raw = layered_result(bb, desc, locality_checked_reads(bb, desc, raw));
        uint32_t word = locality_node(bb, desc, raw);
        instrlist_clear_and_destroy(ctx, bb);
        assert(node_site(desc, word) == (mode <= STALE));
        if (mode > STALE)
            continue;
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *rax = (reg_t *)d.boundary_stack_top - 2;
        *rax = 4096;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
        t.records[branch_slot(ENTRY_PC) % EXIT_SLOTS] = (node_history_t){
            .site = {ENTRY_PC, desc, word}, .disordered = true, .cold = mode == HOT ? 0 : 16,
            .total = 32, .regular = mode == HOT, .delay = index_cycles(LOOKUP_RANGE)
        };
        observe_activity(&d, desc, ENTRY_PC, true, 7);
        *rax += 128;
        if (mode == STALE)
            d.activity.sum.blocks += CIRCUIT_GAP + 1;
        follow_link(&d, ENTRY_PC, desc, false);
        assert(d.activity.sum.load_delay_x4 == (mode == COLD ? load_charge(64, 7) : 0));
    }
}

/* The second load may kill its own index. Reusing the selected
 * register, a partial alias, or a different buffer is insufficient. */
static void check_pair_reduction(void *ctx, byte *routine) {
    enum { FIRST, SECOND, CHECKED, GUARDED, PARTLY_PAID, FULLY_PAID, ADJACENT,
           CONSECUTIVE, DISJOINT, OTHER_BASE, OTHER_PC, BLOCKED, TOO_LATE,
           STORE_ADDRESS, MISMATCH, OVERWRITE, MISALIGNED, OTHER_ROW, STACK,
           OTHER_COMPARE, OTHER_STORE, AGAIN, MODIFIED };
    for (unsigned mode = FIRST; mode <= MODIFIED; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t lhs = opnd_create_reg(DR_REG_RCX), rhs = opnd_create_reg(DR_REG_RDX);
        opnd_t index = opnd_create_reg(DR_REG_RSI);
        bool adjacent = mode == ADJACENT;
        if (adjacent) {
            opnd_t twice = opnd_create_base_disp(DR_REG_RCX, DR_REG_RCX, 1, 0, OPSZ_lea);
            instrlist_append(bb, INSTR_CREATE_lea(ctx, opnd_create_reg(DR_REG_R8D), twice));
        }
        opnd_t left = opnd_create_base_disp(DR_REG_RAX, adjacent ? DR_REG_R8 : DR_REG_RCX,
                                            8, 0, OPSZ_8);
        reg_id_t right_index = adjacent ? DR_REG_R8 : mode == OVERWRITE ? DR_REG_RCX : DR_REG_RDX;
        opnd_t right = opnd_create_base_disp(mode == OTHER_ROW ? DR_REG_RBX : DR_REG_RAX,
                                              right_index, mode == MISMATCH ? 4 : 8,
                                              adjacent ? 8 : mode == MISALIGNED ? 1 : 0, OPSZ_8);
        opnd_t dest = opnd_create_base_disp(mode == STACK ? DR_REG_RSP : DR_REG_RAX,
                                           mode == STORE_ADDRESS ? DR_REG_RCX : DR_REG_RSI, 8, 0, OPSZ_8);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, lhs, left));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rhs, right));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, mode == OTHER_COMPARE ? index : lhs, rhs));
        instrlist_append(bb, INSTR_CREATE_cmovcc(ctx, OP_cmovl, lhs, rhs));
        instrlist_append(bb, INSTR_CREATE_mov_st(ctx, dest, mode == OTHER_STORE ? rhs : lhs));
        if (mode == AGAIN)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, dest, lhs));
        if (mode == MODIFIED)
            instrlist_prepend(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_SI)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        unsigned count = 6 + adjacent + (mode == AGAIN || mode == MODIFIED);
        uint32_t head = reduction_flow(bb, count, ENTRY_PC + 16);
        instrlist_clear(ctx, bb);
        instrlist_append(bb, INSTR_CREATE_inc(ctx, index));
        if (mode == BLOCKED)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, dest, lhs));
        else
            instrlist_append(bb, INSTR_CREATE_cmp(ctx, index, lhs));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jae, opnd_create_pc(ENTRY_PC + 32)));
        uint32_t guard = reduction_flow(bb, 3, ENTRY_PC);
        assert(guard == (mode == BLOCKED ? 0 : REDUCE_GUARD));
        instrlist_clear_and_destroy(ctx, bb);
        if (mode >= STORE_ADDRESS) {
            assert(!head);
            continue;
        }
        assert((head & PAIR_MASK) == PAIR_FLOW);
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *stack = (reg_t *)d.boundary_stack_top;
        stack[-2] = 8192;
        stack[-5] = adjacent ? 13 : 12;
        slots[RAW_TLS_FLOW] = (uint64_t)head << 32;
        follow_fields(&d, ENTRY_PC + 16, count, true);
        assert(d.locality.fields.pc);
        if (mode == GUARDED || mode == CHECKED || mode == BLOCKED || mode == TOO_LATE) {
            unsigned steps = mode == TOO_LATE ? CHAIN_GAP : 1;
            slots[RAW_TLS_FLOW] = (uint64_t)(mode == CHECKED ? FP_GUARD : guard) << 32;
            for (unsigned k = 0; k < steps; ++k)
                follow_fields(&d, ENTRY_PC, 3, false);
        }
        unsigned paid = mode == PARTLY_PAID ? 3 : mode == FULLY_PAID ? 18 : 0;
        d.activity.sum.load_delay_x4 = paid;
        if (d.locality.fields.pc) {
            slots[RAW_TLS_FLOW] = (uint64_t)head << 32;
            slots[RAW_TLS_SPILL_RCX] = adjacent ? UINT64_C(0x100000006) : mode == FIRST ? 12 : 13;
            stack[-4] = mode == DISJOINT ? 14 : 12;
            stack[-5] = mode == CONSECUTIVE ? 11 : 6;
            stack[-2] += mode == OTHER_BASE;
            follow_fields(&d, ENTRY_PC + 16 + (mode == OTHER_PC), count, false);
        }
        assert(!d.locality.fields.pc);
        unsigned expected = mode <= ADJACENT ? load_charge(4, count) : 0;
        assert(d.activity.sum.load_delay_x4 == (paid > expected ? paid : expected));
    }
}

/* A lone record index must actually supply the comparison, and
 * the selected value must still be present at the next lookup. */
static void check_carried_selection(void *ctx, byte *routine) {
    enum { CHAIN, PAID, WRONG_INDEX, WRONG_STORE, WRONG_BASE, WRONG_EDGE, UNRELATED, NARROW, KILL };
    for (int mode = CHAIN; mode <= KILL; ++mode) {
        opnd_t ecx = opnd_create_reg(DR_REG_ECX), edx = opnd_create_reg(DR_REG_EDX);
        opnd_t acc = opnd_create_reg(DR_REG_ESI), zero = OPND_CREATE_INT32(0);
        opnd_t cell = opnd_create_base_disp(DR_REG_RAX, DR_REG_RCX, 4, 0, OPSZ_4);
        instrlist_t *bb = instrlist_create(ctx);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx, cell));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, mode == UNRELATED ? ecx : acc, edx));
        instrlist_append(bb, INSTR_CREATE_cmovcc(ctx, OP_cmovl, acc, edx));
        if (mode == KILL)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, acc, ecx));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, ecx, zero));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + 16)));
        uint32_t head = reduction_flow(bb, 5 + (mode == KILL), ENTRY_PC);
        instrlist_clear(ctx, bb);
        instrlist_append(bb, INSTR_CREATE_mov_st(ctx, cell, mode == WRONG_STORE ? edx : acc));
        instrlist_append(bb, INSTR_CREATE_inc(ctx, ecx));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jb, opnd_create_pc(ENTRY_PC)));
        uint32_t tail = reduction_flow(bb, 3, ENTRY_PC + 16);
        instrlist_clear_and_destroy(ctx, bb);
        assert((tail & FIELD_MASK) == REDUCE_STORE);
        if (mode == UNRELATED || mode == KILL) {
            assert(!head);
            continue;
        }
        assert((head & FIELD_MASK) == REDUCE_HEAD);
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *rax = (reg_t *)d.boundary_stack_top - 2;
        *rax = 8192;
        slots[RAW_TLS_SPILL_RCX] = 12;
        if (mode == NARROW)
            head &= ~(3u << 8);
        slots[RAW_TLS_FLOW] = (uint64_t)head << 32;
        follow_fields(&d, ENTRY_PC, 5, true);
        assert(!!d.locality.fields.pc == (mode != NARROW));
        if (mode == NARROW)
            continue;
        if (mode == PAID)
            d.activity.sum.load_delay_x4 = 7;
        slots[RAW_TLS_FLOW] = (uint64_t)tail << 32;
        follow_fields(&d, ENTRY_PC + 16, 3, false);
        if (d.locality.fields.pc) {
            slots[RAW_TLS_FLOW] = (uint64_t)head << 32;
            slots[RAW_TLS_SPILL_RCX] += 1 + (mode == WRONG_INDEX);
            *rax += mode == WRONG_BASE;
            follow_fields(&d, ENTRY_PC + (mode == WRONG_EDGE), 5, false);
        }
        assert(!d.locality.fields.pc);
        assert(d.activity.sum.load_delay_x4 == (mode <= PAID ? load_charge(4, 5) : 0));
    }
    hop_window_t w = {0};
    for (unsigned i = 0; i < 64 * HOP_AGE; ++i) {
        observe_field_reuse(&w, true);
        assert(w.reuse_q16 <= ((2 * HOP_AGE) << 16));
    }
    assert(w.reuse_q16 > (HOP_AGE << 16) && !w.unseen);
    for (unsigned i = 1; i <= HOP_AGE; ++i) {
        unsigned prev = w.reuse_q16;
        observe_field_reuse(&w, false);
        assert(w.reuse_q16 < prev && !!w.reuse_q16 == (i < HOP_AGE));
    }
    observe_field_reuse(&w, true);
    assert(w.reuse_q16 == (1u << 16) && !w.unseen);
}

static void check_single_field(void *ctx) {
    enum { DIRECT, ACROSS, CLOBBERED, SPILL, UNUSED, BYTE_TEST, WRONG_LINK };
    uint32_t direct = 0;
    for (int mode = DIRECT; mode <= WRONG_LINK; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        instr_t *address = NULL, *store = NULL;
        opnd_t ecx = opnd_create_reg(DR_REG_ECX), edx = opnd_create_reg(DR_REG_EDX);
        opnd_t link = opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 8, 0, OPSZ_4);
        opnd_t slot = OPND_CREATE_MEM32(DR_REG_RSP, 0);
        opnd_t dst = mode == ACROSS || mode == WRONG_LINK ? edx : ecx;
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, dst, link));
        if (mode == SPILL)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, slot, edx));
        if (mode == CLOBBERED)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, ecx, edx));
        if (mode == BYTE_TEST)
            instrlist_append(bb, INSTR_CREATE_cmp(ctx, opnd_create_reg(DR_REG_CL), OPND_CREATE_INT8(0)));
        else
            instrlist_append(bb, INSTR_CREATE_cmp(ctx, mode == UNUSED ? edx : dst, slot));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + (mode == ACROSS ? 64 : 0))));
        uint32_t word = field_flow(bb, 3 + (mode == SPILL || mode == CLOBBERED), ENTRY_PC, &address, &store);
        assert(!!(word & FIELD_SINGLE) == (mode <= ACROSS));
        if (mode == DIRECT)
            direct = word;
        instrlist_clear_and_destroy(ctx, bb);
    }
    activity_tables_t t = {0};
    thread_data_t d = {.activity.tables = &t};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, -1, NULL);
    for (unsigned mode = 0; mode < 3; ++mode) {
        slots[RAW_TLS_FLOW] = (uint64_t)(direct | (mode == 1 ? FIELD_CALL : mode == 2 ? FIELD_GROUP : 0)) << 32;
        follow_fields(&d, ENTRY_PC, 3, true);
        assert(!!d.locality.fields.pc == !mode);
    }
}

static void check_field_metadata(void *ctx) {
    opnd_t ecx = opnd_create_reg(DR_REG_ECX), edx = opnd_create_reg(DR_REG_EDX);
    opnd_t sum = opnd_create_reg(DR_REG_EAX);
    uint32_t loop = 0, helper = 0;
    enum { DIRECT, CLOBBER, MOVED, HELPER, WRONG_STORE };
    for (unsigned mode = DIRECT; mode <= WRONG_STORE; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        instr_t *address = NULL, *store = NULL;
        int n = 3;
        if (mode < HELPER) {
            opnd_t payload = opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 8, 4, OPSZ_4);
            opnd_t link = opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 8, 0, OPSZ_4);
            instrlist_append(bb, INSTR_CREATE_add(ctx, sum, payload));
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, ecx, link));
            if (mode != DIRECT) {
                opnd_t dst = mode == MOVED ? opnd_create_reg(DR_REG_EBX) : ecx;
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, dst, edx));
                ++n;
            }
            instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        } else {
            opnd_t cursor = opnd_create_base_disp(DR_REG_RDI, DR_REG_NULL, 0, 0, OPSZ_4);
            opnd_t at = opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 8, 0, OPSZ_lea);
            opnd_t link = opnd_create_base_disp(DR_REG_RCX, DR_REG_NULL, 0, 0, OPSZ_4);
            opnd_t payload = opnd_create_base_disp(DR_REG_RCX, DR_REG_NULL, 0, 4, OPSZ_4);
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, ecx, cursor));
            instrlist_append(bb, INSTR_CREATE_lea(ctx, opnd_create_reg(DR_REG_RCX), at));
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx, link));
            instrlist_append(bb, INSTR_CREATE_add(ctx, sum, payload));
            if (mode == WRONG_STORE)
                opnd_set_disp(&cursor, 4);
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, cursor, edx));
            instrlist_append(bb, INSTR_CREATE_ret(ctx));
            n = 6;
        }
        uint32_t word = field_flow(bb, n, ENTRY_PC, &address, &store);
        assert(!!word == (mode == DIRECT || mode == HELPER));
        assert(!!address == (mode == HELPER) && !!store == (mode == HELPER));
        if (mode == DIRECT)
            loop = word;
        if (mode == HELPER)
            helper = word;
        instrlist_clear_and_destroy(ctx, bb);
    }
    activity_tables_t tables = {0};
    thread_data_t d = {.activity.tables = &tables};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, -1, NULL);
    slots[RAW_TLS_FLOW] = (uint64_t)INDEXED_UPDATE << 32 | loop;
    follow_fields(&d, ENTRY_PC, 3, true);
    assert(!d.locality.fields.pc);
    slots[RAW_TLS_FLOW] = (uint64_t)loop << 32;
    follow_fields(&d, ENTRY_PC, 3, true);
    assert(d.locality.fields.pc == ENTRY_PC);
    clear_pending_samples(&d);
    assert(!d.locality.fields.pc);
    /* Alternating two helpers with identical register assignments cannot
     * pool their cold observations. The fourth hop is local to each PC. */
    slots[RAW_TLS_FLOW] = (uint64_t)helper << 32;
    for (unsigned i = 0; i < 8; ++i) {
        app_pc pc = ENTRY_PC + (i % 2) * 64;
        ++d.activity.sum.blocks;
        uint64_t before = d.activity.sum.load_delay_x4;
        follow_fields(&d, pc, 6, true);
        slots[RAW_TLS_SECOND_INDEX] = i * 64;
        slots[RAW_TLS_MORE_INDICES] = i * 64 + (1u << 21);
        follow_fields(&d, pc + 32, 2, false);
        follow_fields(&d, pc, 6, false);
        slots[RAW_TLS_SECOND_INDEX] = slots[RAW_TLS_MORE_INDICES];
        follow_fields(&d, pc + 32, 2, false);
        assert(!d.locality.fields.pc);
        assert((d.activity.sum.load_delay_x4 > before) == (i >= 6));
    }
    slots[RAW_TLS_FLOW] = (uint64_t)(loop | (1u << 23)) << 32;
    follow_fields(&d, ENTRY_PC, 3, true);
    assert(!d.locality.fields.pc);
}

static void check_unrolled_metadata(void) {
    /* A corrupt count must never address an unrelated raw TLS slot,
     * even if truncation to uint8_t would give a valid value. */
    activity_tables_t tables = {0};
    thread_data_t d = {.activity.tables = &tables};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, -1, NULL);
    locality_site_t site = {.uses_index = true, .reg = DR_REG_RCX,
        .activity = activity_address(opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 4, 0, OPSZ_4))};
    int base = locality_tag(4, &site);
    const int unrolled = base - LOCALITY_UNROLLED;
    const unsigned words[] = {1, 2, 3, 4, 31, 32, 255, 256, 258, 511};
    const int tags[] = {base, unrolled, unrolled - LOCALITY_PARALLEL, unrolled - LOCALITY_STACK};
    for (unsigned i = 0; i < sizeof(tags) / sizeof(tags[0]); ++i)
        for (unsigned j = 0; j < sizeof(words) / sizeof(words[0]); ++j) {
            unsigned repeats = words[j];
            uint32_t word = (repeats << LOCALITY_REPEAT_SHIFT) | 2;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | (uint32_t)tags[i];
            bool allowed = tags[i] == unrolled && repeats >= 2 && repeats <= 3;
            assert(locality_sample(&d, tags[i], ENTRY_PC, 0) == allowed);
            assert(!!d.locality.pending_pc == allowed);
            clear_pending_samples(&d);
        }
    assert(chain_slot(1) == RAW_TLS_SECOND_INDEX);
    assert(chain_slot(LOCALITY_MAX_BLOCK - 2) == RAW_TLS_LIVE_SLOTS - 1);
    /* At phase 65535, the selected source of the longest chain is
     * the very last saved index. Only the successor can supply its
     * target. An exit uses the penultimate saved position instead. */
    int longest = locality_tag(LOCALITY_MAX_BLOCK, &site) - LOCALITY_UNROLLED;
    uint32_t word = (31u << LOCALITY_REPEAT_SHIFT) | 31u;
    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | (uint32_t)longest;
    d.locality.phase = 65535;
    slots[chain_slot(29)] = 888;
    slots[chain_slot(30)] = 889;
    slots[RAW_TLS_SPILL_RCX] = 0;
    assert(locality_sample(&d, longest, ENTRY_PC, 0));
    assert(!locality_sample(&d, longest, ENTRY_PC, 0));
    assert(d.locality.counts.serial_pairs == 1 && d.locality.counts.serial_far == 1);
    assert(locality_sample(&d, longest, ENTRY_PC, 0));
    assert(!locality_sample(&d, 3, ENTRY_PC + 32, 0));
    assert(d.locality.counts.serial_pairs == 2 && d.locality.counts.serial_far == 1);
    /* The first two probes warmed the history. Drive the last
     * selected hop across 8 MiB with a different source each time. */
    d.activity.sum.blocks = 2;
    for (unsigned i = 0; i < 4; ++i) {
        ++d.activity.sum.blocks;
        slots[chain_slot(30)] = i * 64;
        slots[RAW_TLS_SPILL_RCX] = i * 64 + (1u << 21);
        assert(locality_sample(&d, longest, ENTRY_PC, 0));
        assert(!locality_sample(&d, longest, ENTRY_PC, 0));
    }
    uint64_t total = d.activity.sum.load_delay_x4 + d.activity.chain_extra_x4;
    /* This dense walk consumes the entire available budget. Extra
     * samples without a wait can expose the remainder on a later
     * snapshot. Neither snapshot should spend that credit twice. */
    assert(d.activity.chain_extra_x4 && total > d.activity.sum.blocks * PRESSURE_LIMIT);
    activity_counts_t dense = {0};
    assert(add_thread_activity(&dense, &d.activity));
    assert(dense.load_delay_x4 == d.activity.sum.blocks * PRESSURE_LIMIT);
    d.activity.sum.blocks += 8;
    assert(total < d.activity.sum.blocks * PRESSURE_LIMIT);
    for (unsigned i = 0; i < 2; ++i) {
        activity_counts_t fresh = {0};
        assert(add_thread_activity(&fresh, &d.activity) && fresh.load_delay_x4 == total);
    }
    d.activity.chain_extra_x4 = UINT64_MAX;
    activity_counts_t full = {0};
    assert(add_thread_activity(&full, &d.activity));
    assert(full.load_delay_x4 == d.activity.sum.blocks * PRESSURE_LIMIT);
}

static void check_narrow_origin(void) {
    /* The first register copy discards a different upper half at every
     * visit. Only that component should be narrowed, in both observers. */
    for (unsigned scaled = 0; scaled <= 1; ++scaled) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, NULL);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        locality_site_t site = {.uses_index = scaled, .reg = scaled ? DR_REG_RCX : DR_REG_RBX,
            .activity = activity_address(opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 4, 0, OPSZ_4))};
        int tag = locality_tag(4, &site);
        uint32_t desc = ACT_TAG | ACT_BRANCH | site.activity | 4;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(LOCALITY_NARROW | 1u) << 32 | (uint32_t)tag;
        uint64_t fixed = (UINT64_C(11) << 32) + 8192;
        uint64_t address = scaled ? fixed + 4 * 1234 : 4 * fixed + 1234;
        for (unsigned i = 1; i <= 9; ++i) {
            uint64_t poisoned = ((uint64_t)i << 32) + 1234;
            top[-11] = scaled ? fixed : poisoned;
            slots[RAW_TLS_SPILL_RCX] = scaled ? poisoned : fixed;
            observe_activity(&d, desc, ENTRY_PC, true, 4);
            assert(locality_sample(&d, tag, ENTRY_PC, desc));
            assert(d.locality.pending_index == 1234);
            assert(d.activity.sum.addresses == i && d.activity.sum.regions == 1);
            uint64_t region = (address >> 12) + 1;
            assert(tables.tags[region % REGION_SETS][0] == region);
            top[-11] = scaled ? fixed : 1235;
            slots[RAW_TLS_SPILL_RCX] = scaled ? 1235 : fixed;
            observe_activity(&d, desc, ENTRY_PC, false, 4);
            assert(!locality_sample(&d, tag, ENTRY_PC, desc));
        }
        assert(d.locality.counts.serial_pairs == 9 && !d.locality.counts.serial_far);
        top[-11] = 0;
    }
}

static void check_chain_prefix(void *ctx, byte *routine) {
    /* Two alignment instructions, six bytes. Only the three-instruction
     * body can start a pair. It must resume at the known loop target. */
    instrlist_t *bb = instrlist_create(ctx);
    for (int i = 0; i != 2; ++i) {
        instr_t *nop = INSTR_CREATE_nop(ctx);
        instr_set_translation(nop, ENTRY_PC + i);
        instrlist_append(bb, nop);
    }
    opnd_t src = opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 4, 16, OPSZ_4);
    instr_t *read = INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_ECX), src);
    instr_set_translation(read, ENTRY_PC + 6);
    instrlist_append(bb, read);
    instrlist_append(bb, INSTR_CREATE_dec(ctx, opnd_create_reg(DR_REG_EDX)));
    instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + 6)));
    locality_site_t padded, body;
    assert(locality_site(ctx, bb, 5, &padded));
    uint32_t prefix = 6 | (2u << 9);
    assert(padded.loads == (prefix << 8 | 1));
    while (instrlist_first(bb) != read) {
        instr_t *nop = instrlist_first(bb);
        instrlist_remove(bb, nop);
        instr_destroy(ctx, nop);
    }
    assert(locality_site(ctx, bb, 3, &body) && body.loads == 1);
    assert((padded.activity ^ body.activity) == (unsigned)(body.activity & (127u << ACT_EXCESS)));
    int first = locality_tag(5, &padded), next = locality_tag(3, &body);
    enum { EXACT, NOT_AT_TARGET, DIFFERENT_LENGTH, MOVED_INDEX, DIFFERENT_SCALE, PARALLEL, OMITTED };
    for (int mode = EXACT; mode <= OMITTED; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.entry_base = 300, .locality.next = 301, .activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)padded.loads << 32 | (uint32_t)first;
        assert(boundary_reads(&d) == 1);
        assert(!locality_sample(&d, first, ENTRY_PC, 0) && !d.locality.pending_pc);
        ++d.locality.next;
        if (mode == OMITTED)
            slots[RAW_TLS_BOUNDARY_COUNT] = (UINT64_C(1) << 32 | (uint32_t)first);
        slots[RAW_TLS_SPILL_RCX] = 37;
        assert(locality_sample(&d, first, ENTRY_PC, 0));
        assert(d.locality.pending_prefix == (mode == OMITTED ? 0 : prefix));
        app_pc pc = ENTRY_PC + (mode == NOT_AT_TARGET ? 5 : 6);
        int actual = mode == DIFFERENT_LENGTH ? locality_tag(4, &body) : next;
        if (mode == MOVED_INDEX || mode == DIFFERENT_SCALE || mode == PARALLEL) {
            unsigned mask = mode == MOVED_INDEX ? 1u << ACT_INDEX
                            : mode == DIFFERENT_SCALE ? 1u << ACT_SCALE : LOCALITY_PARALLEL;
            actual = -((-next) ^ mask);
        }
        slots[RAW_TLS_BOUNDARY_COUNT] = (UINT64_C(1) << 32 | (uint32_t)actual);
        slots[RAW_TLS_SPILL_RCX] += 17;
        assert(!locality_sample(&d, actual, pc, 0) && !d.locality.pending_pc);
        assert(d.locality.counts.serial_pairs == (mode == EXACT));
        assert(d.locality.counts.serial_far == (mode == EXACT));
        assert(!d.locality.counts.parallel_pairs && !d.locality.counts.parallel_far);
        slots[RAW_TLS_BOUNDARY_COUNT] = ((uint64_t)padded.loads << 32) | ACT_TAG | 5;
        assert(boundary_reads(&d) == padded.loads);
    }
    /* An equal pair of loads can enter through the same prefix.
     * Only the hop into the next trip is far. A missing back edge
     * must keep the apparent loop sentinel out of the sample. */
    instr_t *second = instr_clone(ctx, read);
    instr_set_translation(second, ENTRY_PC + 9);
    instrlist_postinsert(bb, read, second);
    assert(locality_site(ctx, bb, 4, &body));
    for (int i = 1; i >= 0; --i) {
        instr_t *nop = INSTR_CREATE_nop(ctx);
        instr_set_translation(nop, ENTRY_PC + i);
        instrlist_prepend(bb, nop);
    }
    assert(locality_site(ctx, bb, 6, &padded));
    assert((padded.loads >> LOCALITY_REPEAT_SHIFT) == 2);
    first = locality_tag(6, &padded);
    next = locality_tag(4, &body);
    for (int hit = 0; hit < 2; ++hit) {
        activity_tables_t tables = {0};
        thread_data_t d = {.locality = {.next = 2, .phase = 0xffff}, .activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)padded.loads << 32 | (uint32_t)first;
        slots[RAW_TLS_SPILL_RCX] = 0;
        assert(locality_sample(&d, first, ENTRY_PC, 0));
        slots[RAW_TLS_SECOND_INDEX] = 1;
        slots[RAW_TLS_SPILL_RCX] = 8192;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)body.loads << 32 | (uint32_t)next;
        assert(!locality_sample(&d, next, ENTRY_PC + (hit ? 6 : 5), 0));
        assert(d.locality.counts.serial_pairs == 1 && d.locality.counts.serial_far == (unsigned)hit);
    }
    instrlist_clear_and_destroy(ctx, bb);
}

/* Sample a scaled self-dependent index. The address difference is
 * always one MiB. Independent arrays can have identical indices. */
static void check_bounded_hops(void) {
    activity_tables_t tables = {0};
    thread_data_t d = {.activity.tables = &tables};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, -1, NULL);
    reg_t *top = (reg_t *)d.boundary_stack_top;
    locality_site_t site = {.uses_index = true, .reg = DR_REG_RCX,
        .activity = activity_address(opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 4, 0, OPSZ_4))};
    const unsigned step = 1u << 18;
    unsigned hits = 0, cost = 0;
    for (unsigned i = 0; i < 24; ++i) {
        /* Reuse a hot pair across eight samples. Preserve the range
         * across 256 but reset on 257, a new site, another tag or replay. */
        d.activity.sum.blocks += i == 4 ? 8 : i == 8 ? 256 : i == 9 ? 257 : 1;
        if (i == 21)
            clear_pending_samples(&d);
        app_pc pc = i < 13 ? ENTRY_PC : ENTRY_PC + 8;
        int tag = locality_tag(i < 17 ? 4 : 8, &site);
        top[-11] = (reg_t)(i < 5 ? 0 : i) << 24; /* saved RBX */
        slots[RAW_TLS_SPILL_RCX] = i & 1 ? 0 : step;
        assert(locality_sample(&d, tag, pc, 0));
        slots[RAW_TLS_SPILL_RCX] ^= step;
        assert(!locality_sample(&d, tag, pc, 0));
        if ((i >= 3 && i < 9) || i == 12 || i == 16 || i == 20) {
            ++hits;
            if (i >= 5)
                cost += i < 17 ? 256 : 128;
        }
        assert(d.locality.counts.serial_pairs == i + 1 && d.locality.counts.serial_far == i + 1);
        assert(d.activity.sum.bounded_hops == hits && d.activity.sum.load_delay_x4 == cost);
    }
    top[-11] = 0;
}

/* Verify both sides of each distance threshold, including when
 * the last large step ages out. Distinct invariant bases keep the
 * address pair cold even though the same indices are reused. */
static void check_chain_ranges(void) {
    const unsigned limits[] = {16384, 65536, 262144, 524288, 1048576, 8388608};
    const unsigned cycles[] = {0, 8, 16, 32, 48, 64, 0};
    locality_site_t site = {.uses_index = true, .reg = DR_REG_RCX,
        .activity = activity_address(opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 4, 0, OPSZ_4))};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    for (unsigned k = 0; k < sizeof(limits)/sizeof(limits[0]); ++k) {
        for (unsigned exact = 0; exact <= 1; ++exact) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables};
            tls_slots_for(slots, &d, -1, NULL);
            reg_t *top = (reg_t *)d.boundary_stack_top;
            unsigned gap = limits[k] - (exact ? 0 : 4);
            unsigned n = 3 + k;
            int tag = locality_tag(n, &site);
            for (unsigned i = 0; i <= 8; ++i) {
                ++d.activity.sum.blocks;
                top[-11] = (reg_t)i << 24;
                slots[RAW_TLS_SPILL_RCX] = 0;
                assert(locality_sample(&d, tag, ENTRY_PC, 0));
                slots[RAW_TLS_SPILL_RCX] = (i ? 4096 : gap) / 4;
                assert(!locality_sample(&d, tag, ENTRY_PC, 0));
                unsigned hits = i < 3 ? 0 : i < 8 ? i - 2 : 5;
                unsigned unit = (16 * cycles[k + exact] + n/2) / n;
                assert(d.activity.sum.load_delay_x4 == hits * unit);
                if (gap >= 8388608)
                    hits = 0;
                assert(d.activity.sum.bounded_hops == hits + (i == 8));
                assert(d.locality.counts.serial_far == i + 1);
            }
            top[-11] = 0;
        }
    }
    /* A 24 KiB working set has long individual hops but can fit
     * entirely in L1. The same distances in a larger array cannot.
     * Crossing the limit or changing bases ends a compact run. */
    for (unsigned wide = 0; wide < 3; ++wide) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        tls_slots_for(slots, &d, -1, NULL);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        int tag = locality_tag(4, &site);
        for (unsigned i = 0; i < 16; ++i) {
            ++d.activity.sum.blocks;
            unsigned start = 8 * i + (wide == 1 && (i & 1) ? 5000 : 0);
            top[-11] = wide == 2 && i >= 8 ? 32768 : 0;
            slots[RAW_TLS_SPILL_RCX] = start;
            assert(locality_sample(&d, tag, ENTRY_PC, 0));
            slots[RAW_TLS_SPILL_RCX] += 5120;
            assert(!locality_sample(&d, tag, ENTRY_PC, 0));
            assert(d.activity.sum.bounded_hops == (i >= 3 ? i - 2 : 0));
            unsigned paid = wide == 0 ? 0 : wide == 1 ? (i >= 3 ? i - 2 : 0)
                                                  : i < 8 ? 0 : i < 11 ? i - 7 : 3;
            assert(d.activity.sum.load_delay_x4 == 32 * paid);
        }
        top[-11] = 0;
    }
    /* Only repeated equal signed strides in a wide working set
     * compete for a small group of sets. Do not alias fixed bases or
     * transfer history across a pause. All hops remain below 16 KiB. */
    enum { FORWARD, BACKWARD, SMALL, OFF_BY_ONE, MIXED, SWITCH, IDLE, REUSED };
    for (int mode = FORWARD; mode <= REUSED; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        tls_slots_for(slots, &d, -1, NULL);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        int tag = locality_tag(4, &site);
        for (unsigned i = 0; i < 8; ++i) {
            d.activity.sum.blocks += mode == IDLE ? 9 : 1;
            top[-11] = mode == SWITCH ? (reg_t)i << 24 : 0;
            unsigned from = (mode == REUSED ? i % 2 : i) * (mode == SMALL ? 256 : 8192);
            unsigned step = mode == OFF_BY_ONE ? 257 : mode == MIXED && (i & 1) ? 512 : 256;
            slots[RAW_TLS_SPILL_RCX] = from + (mode == BACKWARD ? step : 0);
            assert(locality_sample(&d, tag, ENTRY_PC, 0));
            slots[RAW_TLS_SPILL_RCX] = from + (mode == BACKWARD ? 0 : step);
            assert(!locality_sample(&d, tag, ENTRY_PC, 0));
        }
        assert(d.locality.counts.serial_pairs == 8 && d.locality.counts.serial_far == 8);
        assert(d.activity.sum.bounded_hops == 5);
        assert(d.activity.sum.load_delay_x4 == (mode <= BACKWARD ? 5 * 32 : 0));
        top[-11] = 0;
    }
    /* A rotation can revisit a source without repeating the last
     * pair. Test a hot source, a longer reuse interval, a different
     * source on the same line and replacement of an old site. */
    enum { REPEAT, SAME_LINE, OTHER_ARRAY, NEW_SITE };
    const unsigned ages[] = {8, 9, 256, 257};
    int tag = locality_tag(4, &site);
    for (unsigned j = 0; j < sizeof(ages)/sizeof(ages[0]); ++j) {
        unsigned age = ages[j];
        for (unsigned mode = REPEAT; mode <= NEW_SITE; ++mode) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables};
            tls_slots_for(slots, &d, -1, NULL);
            reg_t *top = (reg_t *)d.boundary_stack_top;
            for (unsigned i = 0; i <= age; ++i) {
                ++d.activity.sum.blocks;
                bool end = i == age;
                top[-11] = end && mode == OTHER_ARRAY ? 1u << 24 : 0;
                unsigned from = i == 0 ? 0 : end ? (mode == SAME_LINE) : 16;
                slots[RAW_TLS_SPILL_RCX] = from;
                app_pc pc = ENTRY_PC + (mode == NEW_SITE && i ? 16 : 0);
                assert(locality_sample(&d, tag, pc, 0));
                slots[RAW_TLS_SPILL_RCX] = from + (1u << 18);
                assert(!locality_sample(&d, tag, pc, 0));
            }
            unsigned delay = mode != REPEAT || age > 256 ? 64 : age > 8 ? 8 : 0;
            assert(d.activity.sum.load_delay_x4 == 4 * delay);
            assert(d.activity.sum.bounded_hops == age - 2 - (mode == NEW_SITE));
            top[-11] = 0;
        }
    }
}

static void check_locality_sites(void *ctx) {
    enum { SERIAL, PARALLEL, ORDINARY, CLOBBER, MOVING_BASE, COUPLED, OTHER_ADDRESS, META, NO_LOOP };
    for (int shape = SERIAL; shape <= NO_LOOP; ++shape) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t src = opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 4, 16, OPSZ_4);
        instr_t *first = INSTR_CREATE_mov_ld(ctx, opnd_create_reg(
            shape == ORDINARY ? DR_REG_EAX : DR_REG_ECX), src);
        instr_set_translation(first, ENTRY_PC);
        instrlist_append(bb, first);
        if (shape == META)
            instrlist_meta_append(bb, INSTR_CREATE_label(ctx));
        bool repeated = shape == SERIAL || shape == OTHER_ADDRESS || shape == META;
        reg_id_t index = repeated ? DR_REG_RCX : DR_REG_R11;
        src = opnd_create_base_disp(shape == COUPLED ? DR_REG_RCX : DR_REG_RBX, index, 4,
                                    shape == OTHER_ADDRESS ? 32 : 16, OPSZ_4);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(
            repeated ? DR_REG_ECX : DR_REG_R11D), src));
        reg_id_t changed = shape == CLOBBER ? DR_REG_CL : shape == MOVING_BASE ? DR_REG_EBX : DR_REG_EDX;
        instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(changed)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(
            shape == NO_LOOP ? ENTRY_PC + 1 : ENTRY_PC)));
        locality_site_t site;
        assert(locality_site(ctx, bb, 4, &site) == (shape == SERIAL || shape == PARALLEL));
        if (shape <= PARALLEL) {
            assert(site.reg == DR_REG_RCX && site.uses_index && (site.activity >> ACT_SCALE) == 2);
            assert(site.parallel == (shape == PARALLEL) && !site.stack_address);
            assert((site.second != NULL) == (shape == SERIAL));
            if (shape == SERIAL) {
                /* A round trip returns to the same RCX but the first hop is 68 bytes. */
                activity_tables_t tables = {0};
                thread_data_t d = {.activity.tables = &tables};
                reg_t slots[RAW_TLS_LIVE_SLOTS];
                tls_slots_for(slots, &d, -1, NULL);
                int tag = locality_tag(4, &site);
                slots[RAW_TLS_SPILL_RCX] = 19;
                assert(locality_sample(&d, tag, ENTRY_PC, 0));
                slots[RAW_TLS_SECOND_INDEX] = 36;
                assert(!locality_sample(&d, tag, ENTRY_PC, 0));
                assert(d.locality.counts.serial_pairs == 1 && d.locality.counts.serial_far == 1);
                assert(locality_sample(&d, tag, ENTRY_PC, 0));
                slots[RAW_TLS_SECOND_INDEX] = 21;
                assert(!locality_sample(&d, 3, ENTRY_PC + 16, 0));
                assert(d.locality.counts.serial_pairs == 2 && d.locality.counts.serial_far == 1);
                assert(locality_sample(&d, tag, ENTRY_PC, 0));
                clear_pending_samples(&d);
                assert(!locality_sample(&d, 3, ENTRY_PC + 16, 0));
                assert(d.locality.counts.serial_pairs == 2);
                /* Scaled unrolled hops use the saved first load. The short
                 * hops above populated page zero. Empty page buckets pay
                 * once, irrespective of travel direction. Separation by
                 * exactly one whole span maps both ends to one bucket. */
                enum { PAGE = 4096 / 4, SPAN = 4096 * PAGE };
                static const struct { reg_t from, to; unsigned cost; } hops[] = {
                    {0, SPAN - 1, 0}, {0, SPAN, 0},
                    {PAGE, SPAN + PAGE, 1024},
                    {2 * PAGE, SPAN + 3 * PAGE, 2048},
                    {SPAN + 3 * PAGE, 2 * PAGE, 0},
                    {SPAN + 4 * PAGE, 2 * PAGE, 1024},
                    {SPAN + 5 * PAGE, 0, 1024},
                    {0, SPAN + 5 * PAGE, 0},
                    {0, (reg_t)0 - 32, 0}
                };
                unsigned cost = 0;
                for (size_t i = 0; i < sizeof(hops) / sizeof(*hops); ++i) {
                    slots[RAW_TLS_SPILL_RCX] = hops[i].from;
                    assert(locality_sample(&d, tag, ENTRY_PC, 0));
                    slots[RAW_TLS_SECOND_INDEX] = hops[i].to;
                    assert(!locality_sample(&d, tag, ENTRY_PC, 0));
                    cost += hops[i].cost;
                    assert(d.activity.sum.load_delay_x4 == cost);
                    assert(d.locality.counts.serial_pairs == i + 3);
                }
            }
            assert(!locality_site(ctx, bb, LOCALITY_MAX_BLOCK + 1, &site));
        }
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* Repeat the full relocation sweep on a tagged entry. */
static void sweep_tagged_entry(void *ctx, byte *code, byte *end, byte *routine, int count) {
    byte *branch = NULL, *fast = NULL, *jump = NULL, *spill = NULL, *resume = NULL;
    for (byte *pc = code; pc < end;) {
        instr_t ins;
        instr_init(ctx, &ins);
        byte *next = decode(ctx, pc, &ins);
        assert(next);
        if (instr_is_cbr(&ins)) {
            branch = pc;
            fast = opnd_get_pc(instr_get_target(&ins));
        }
        if (instr_get_opcode(&ins) == OP_mov_st && is_raw_slot(instr_get_dst(&ins, 0), RAW_TLS_SPILL_RCX))
            spill = pc;
        if (instr_get_opcode(&ins) == OP_jmp_ind)
            jump = pc;
        if (instr_get_opcode(&ins) == OP_lea && opnd_is_rel_addr(instr_get_src(&ins, 0)))
            resume = opnd_get_addr(instr_get_src(&ins, 0));
        instr_free(ctx, &ins);
        pc = next;
    }
    assert(branch && fast && jump && spill && resume && resume < end);
    /* The sweep expects an immediate return at the end of the entry. */
    byte saved = *resume;
    tls_executable(false);
    *resume = 0xc3;
    tls_executable(true);
    for (int phase = 0; phase < 3; ++phase)
        sweep_tls_relocation(ctx, code, resume, code + 512, branch, fast, jump, routine, phase, spill, count);
    tls_executable(false);
    *resume = saved;
    tls_executable(true);
}

/* Classify real application instructions, then run just the generated entry.
 * The 32-instruction block saturates the divide, indirect and recurrence
 * fields. The two-instruction chains have a five-cycle load recurrence. */
static void check_locality_entries(void *ctx, byte *routine, byte *code) {
    enum { INDEX_CHAIN, PARALLEL_CHAIN, BASE_CHAIN, STACK_CHAIN };
    for (int shape = INDEX_CHAIN; shape <= STACK_CHAIN; ++shape) {
        bool parallel = shape == PARALLEL_CHAIN;
        bool base = shape == BASE_CHAIN, stack = shape == STACK_CHAIN;
        int count = parallel ? 32 : 2;
        reg_id_t reg = parallel ? DR_REG_R11 : DR_REG_RCX;
        opnd_t src = opnd_create_base_disp(base ? DR_REG_RCX : stack ? DR_REG_RSP : DR_REG_NULL,
                                           base ? DR_REG_R11 : reg, base ? 8 : 4, 4096, OPSZ_4);
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t eax = opnd_create_reg(DR_REG_EAX);
        if (parallel)
            instrlist_append(bb, INSTR_CREATE_test(ctx, eax, eax));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(
            parallel ? DR_REG_R11D : DR_REG_ECX), src));
        if (parallel) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_ECX),
                                                     OPND_CREATE_MEM32(DR_REG_RCX, 0)));
            for (int i = 0; i < 14; ++i) {
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_ESI),
                                                         OPND_CREATE_MEM32(DR_REG_R11, 0)));
                instrlist_append(bb, INSTR_CREATE_div_4(ctx, opnd_create_reg(DR_REG_EBX)));
            }
        }
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        locality_site_t site;
        assert(locality_site(ctx, bb, count, &site) && entry_flags_dead(bb) == parallel);
        assert(site.reg == reg && site.uses_index == !base && site.stack_address == stack);
        assert(site.parallel == parallel && !site.second);
        int tag = locality_tag(count, &site);
        assert(((uint32_t)tag >> 30) == 3);
        instrlist_clear_and_destroy(ctx, bb);

        tls_executable(false);
        instrlist_t *list = instrlist_create(ctx);
        if (parallel)
            emit_tls_dead_entry(ctx, list, NULL, count, ENTRY_PC, NULL, &site);
        else
            emit_tls_live_entry(ctx, list, NULL, count, ENTRY_PC, NULL, &site);
        instrlist_append(list, XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_RAX),
                                                   opnd_create_reg(DR_REG_RCX)));
        instrlist_append(list, XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_RDX),
                                                   opnd_create_reg(DR_REG_R11)));
        instrlist_append(list, INSTR_CREATE_ret(ctx));
        byte *end = instrlist_encode(ctx, list, code, true);
        assert(end && end - code < 512);
        instrlist_clear_and_destroy(ctx, list);
        tls_executable(true);
        sweep_tagged_entry(ctx, code, end, routine, count);
        int limit = base ? 64 : 16; /* RCX + R11*8 scales only the invariant index. */
        for (int delta = -limit - 1; delta <= limit + 1; ++delta) {
            activity_tables_t tables = {0};
            unsigned h = branch_slot(ENTRY_PC);
            tables.history[h].from = ENTRY_PC;
            tables.history[h].to = ENTRY_PC + 16;
            thread_data_t d = {.activity.tables = &tables};
            reg_t slots[RAW_TLS_LIVE_SLOTS], original, rcx, r11;
            tls_slots_for(slots, &d, -1, routine);
            assert(syscall(SYS_arch_prctl, ARCH_GET_GS, &original) == 0);
            assert(syscall(SYS_arch_prctl, ARCH_SET_GS, slots) == 0);
            for (int step = 0; step < 3; ++step) {
                reg_t a = 5123 + (parallel ? 0 : step * delta);
                reg_t b = 8701 + (parallel ? step * delta : 0);
                run_entry(code, a, b, &rcx, &r11);
                assert(a == rcx && b == r11);
                if (step == 0) {
                    assert((uint32_t)slots[RAW_TLS_BOUNDARY_COUNT] == (uint32_t)tag);
                    assert(d.activity.pending == ENTRY_PC && d.locality.pending_index == (parallel ? b : a));
                    assert(d.locality.pending_pc == ENTRY_PC && (int32_t)slots[RAW_TLS_WRITE] < 0);
                }
            }
            assert(syscall(SYS_arch_prctl, ARCH_SET_GS, original) == 0);
            settle_live_count(&d);
            assert(d.instructions == 3u * count && !d.locality.pending_pc && !d.counter_overflows);
            assert(d.locality.next == LIVE_WORK_BATCH && d.fast_until == LIVE_WORK_BATCH + 1);
            activity_counts_t s = d.activity.sum;
            assert(!d.activity.pending && s.blocks == 1 && s.branch_pairs == 1 && s.changes == 1);
            assert(s.divides == (parallel ? 3u : 0u) && s.indirect == s.divides);
            assert(s.excess_x4 == (parallel ? 127u : 18u));
            assert(site.loads == (parallel ? 16u : 1u));
            assert(slots[RAW_TLS_BOUNDARY_COUNT] >> 32 == site.loads);
            assert(s.pressure_x128 == (parallel ? 640u : 1344u));
            assert(s.addresses == !stack && s.regions == !stack);
            if (!stack) {
                uint64_t value = base ? 5123 + 8701 * 8 : (parallel ? 8701 : 5123) * 4;
                uint64_t region = (value >> 12) + 1; /* Exclude the 4096 displacement. */
                assert(tables.tags[region % REGION_SETS][0] == region);
            }
            locality_counts_t c = d.locality.counts;
            bool far = delta < -limit || delta > limit;
            assert(c.serial_pairs == !parallel && c.serial_far == (!parallel && far));
            assert(c.parallel_pairs == (uint64_t)parallel && c.parallel_far == (parallel && far));
        }
    }
    activity_tables_t tables = {0};
    thread_data_t d = {.activity.tables = &tables};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, -1, routine);
    locality_site_t site = {.reg = DR_REG_RCX,
                            .activity = activity_address(OPND_CREATE_MEMPTR(DR_REG_RCX, 0))};
    int tag = locality_tag(7, &site);
    tls_callback(&d, tag, 7, ENTRY_PC);
    tls_callback(&d, tag, 7, ENTRY_PC + 1);
    assert(d.instructions == 14 && !d.locality.pending_pc && d.fast_until == LIVE_WORK_BATCH + 1);
    assert(!d.locality.counts.serial_pairs);
    /* Same PC, count and address expression, but a different chain register. */
    locality_site_t changed = site;
    changed.activity = activity_address(opnd_create_base_disp(DR_REG_RCX, DR_REG_R11, 8, 0, OPSZ_8));
    assert(locality_sample(&d, locality_tag(7, &changed), ENTRY_PC, 0));
    changed.reg = DR_REG_R11;
    changed.uses_index = true;
    assert(!locality_sample(&d, locality_tag(7, &changed), ENTRY_PC, 0));
    assert(!d.locality.pending_pc && !d.locality.counts.serial_pairs);
    /* Wraparound is a short distance in either direction. */
    slots[RAW_TLS_SPILL_RCX] = UINT64_MAX - 31;
    assert(locality_sample(&d, tag, ENTRY_PC, 0));
    slots[RAW_TLS_SPILL_RCX] = 32;
    assert(!locality_sample(&d, tag, ENTRY_PC, 0));
    assert(d.locality.counts.serial_pairs == 1 && !d.locality.counts.serial_far);
    /* A narrow copy can consume just the low word of the successor
     * index even when the register numbers and scale still match. */
    locality_site_t scaled = {.reg = DR_REG_RCX, .uses_index = true,
        .activity = activity_address(opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 8, 0, OPSZ_8))};
    for (unsigned mode = 0; mode < 3; ++mode) {
        slots[RAW_TLS_SPILL_RCX] = 0;
        slots[RAW_TLS_BOUNDARY_COUNT] = 0;
        assert(locality_sample(&d, locality_tag(4, &scaled), ENTRY_PC, 0));
        slots[RAW_TLS_SPILL_RCX] = UINT64_C(0x100000001);
        uint32_t word = mode == 0 ? ACT_ENTRY_ZERO : mode == 1 ? ACT_ENTRY_SIGN | ACT_ENTRY_TARGET : 0;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(word | 1) << 32;
        assert(!locality_sample(&d, 4, ENTRY_PC + 12, ACT_TAG | ACT_BRANCH | scaled.activity | 4));
        assert(!d.locality.pending_pc);
        assert(d.locality.counts.serial_pairs == 1u + (mode == 2));
        assert(d.locality.counts.serial_far == (unsigned)(mode == 2));
    }
    /* Each address of a two-load comparison can consume the pointer
     * from the preceding chain. Two matching addresses still count once. */
    for (unsigned j = 0; j < 5; ++j) {
        uint32_t other = activity_address(OPND_CREATE_MEMPTR(DR_REG_RSI, 0));
        uint32_t left = j & 1 ? scaled.activity : other;
        uint32_t right = j & 2 ? scaled.activity : other;
        uint32_t word = ACT_TWO_READS | 2u | (j == 4 ? scaled.activity : left);
        slots[RAW_TLS_SPILL_RCX] = 0;
        slots[RAW_TLS_BOUNDARY_COUNT] = 0;
        assert(locality_sample(&d, locality_tag(4, &scaled), ENTRY_PC, 0));
        slots[RAW_TLS_SPILL_RCX] = UINT64_C(0x100000001);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        uint32_t desc = ACT_TAG | ACT_BRANCH | right | 4;
        if (j == 4)
            desc |= 1u << ACT_DIV;
        assert(!locality_sample(&d, 4, ENTRY_PC + 12, desc));
        assert(!d.locality.pending_pc);
        unsigned pairs = j < 4 ? j : 3;
        assert(d.locality.counts.serial_pairs == 2 + pairs);
        assert(d.locality.counts.serial_far == 1 + pairs);
    }
    locality_counts_t total = {.serial_pairs = UINT64_MAX};
    assert(!add_locality(&total, &d.locality.counts) && total.serial_pairs == UINT64_MAX);
}

/* Run the emitted transfer entries, replacing the guest instructions with
 * RET. Each destination below is supplied by a separate boundary callback. */
static void check_dispatch_entries(void *ctx, byte *routine, byte *code) {
    enum { REGISTER, TABLE, EARLY, FIXED, LONG_BLOCK, DIRECT };
    for (int mode = REGISTER; mode <= DIRECT; ++mode) {
        int n = mode == LONG_BLOCK ? 33 : mode == TABLE ? 32 : 5;
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t reg = opnd_create_reg(DR_REG_RAX);
        instr_t *first = mode == TABLE ? INSTR_CREATE_test(ctx, reg, reg) : INSTR_CREATE_nop(ctx);
        instr_set_translation(first, ENTRY_PC);
        instrlist_append(bb, first);
        for (int i = 2; i < n; ++i)
            instrlist_append(bb, INSTR_CREATE_nop(ctx));
        if (mode == DIRECT)
            instrlist_append(bb, INSTR_CREATE_jmp(ctx, opnd_create_pc(ENTRY_PC + 64)));
        else if (mode == TABLE || mode == FIXED) {
            opnd_t target = mode == TABLE ? opnd_create_base_disp(DR_REG_RBX, DR_REG_RAX, 8, 0, OPSZ_8)
                                          : OPND_CREATE_MEMPTR(DR_REG_RBX, 0);
            instrlist_append(bb, INSTR_CREATE_call_ind(ctx, target));
        } else
            instrlist_append(bb, INSTR_CREATE_jmp_ind(ctx, reg));
        insert_flat_live_charge(ctx, bb, first, n, ENTRY_PC, entry_flags_dead(bb));
        while ((first = instrlist_first_app(bb)) != NULL) {
            instrlist_remove(bb, first);
            instr_destroy(ctx, first);
        }
        instrlist_append(bb, INSTR_CREATE_ret(ctx));
        tls_executable(false);
        byte *end = instrlist_encode(ctx, bb, code, true);
        assert(end && end - code < 512);
        instrlist_clear_and_destroy(ctx, bb);
        tls_executable(true);

        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .instructions = LIVE_WORK_BATCH - n,
                           .locality.next = LIVE_WORK_BATCH - 1 + (mode == EARLY)};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        live_work_t page = {.ready = 1};
        live_work = &page;
        run_with_slots(code, slots);
        dispatch_state_t *t = &d.activity.dispatch;
        assert((fp_boundary(&d) == DISPATCH_TARGET) == (mode <= EARLY));
        assert((t->pc == ENTRY_PC) == (mode == REGISTER || mode == TABLE));
        assert(d.activity.sum.blocks == (mode != EARLY));
        assert(d.instructions == LIVE_WORK_BATCH && !page.instructions && !d.published_instructions);
        if (t->pc) {
            /* Hitting the publication boundary forces a callback even when
             * no sample is due. Only the first visit starts a sample. */
            for (int i = 1; i <= 3; ++i) {
                assert(t->pc == ENTRY_PC && t->at_target && live_room(&d) < 0 && !t->delay_x4);
                slots[RAW_TLS_FLOW] = 0;
                slots[RAW_TLS_BOUNDARY_COUNT] = i;
                tls_callback(&d, i, i, ENTRY_PC + i * 16);
                assert(page.instructions == LIVE_WORK_BATCH && d.published_instructions == page.instructions);
                assert(d.activity.sum.blocks == 1 && d.locality.next == 2 * LIVE_WORK_BATCH - 1);
                if (i < 3) {
                    assert(t->pc == ENTRY_PC && !t->at_target && live_room(&d) < 0 && !t->delay_x4);
                    run_with_slots(code, slots);
                }
            }
            assert(!t->pc && t->delay_x4 && !d.activity.sum.load_delay_x4 && live_room(&d) >= 0);
            assert(d.instructions == LIVE_WORK_BATCH + 2u * n + 6 && !invalid_thread_work(&d));
            assert(!page.invalid && !page.movs && !page.stos);
        }
        live_work = NULL;
    }
}

/* Keep the count fixed while changing the descriptor and both halves of the
 * PC in each cached layout. Give every saved register a distinct page. */
static void check_activity_entries(void *ctx, byte *routine, byte *code) {
    static const reg_id_t regs[] = {DR_REG_RAX, DR_REG_RBX, DR_REG_RCX, DR_REG_RDX, DR_REG_RSI,
        DR_REG_RDI, DR_REG_RBP, DR_REG_R8, DR_REG_R9, DR_REG_R10, DR_REG_R11,
        DR_REG_R12, DR_REG_R13, DR_REG_R14, DR_REG_R15};
    static byte stack[4096] __attribute__((aligned(16)));
    machine_t in = {.flags = MACHINE_FLAGS}, out;
    for (int i = 0; i < 15; ++i) {
        /* Vary low bits too, so a stale frame or page-only sample cannot pass. */
        for (int j = 0; j < 15; ++j)
            in.gpr[j] = UINT64_C(0x123400000001) + j * 8193 + i * 16;
        bool dead = i & 1;
        app_pc pc = (app_pc)((ptr_uint_t)ENTRY_PC + (i + 1) * UINT64_C(0x100000010));
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t a = opnd_create_reg(DR_REG_RAX), b = opnd_create_reg(DR_REG_RDX);
        instr_t *first = dead ? INSTR_CREATE_test(ctx, a, a) : INSTR_CREATE_nop(ctx);
        instr_set_translation(first, pc);
        instrlist_append(bb, first);
        opnd_t src = opnd_create_base_disp(regs[i], DR_REG_RCX, 4, 4096, OPSZ_8);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, a, src));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, b, OPND_CREATE_MEMPTR(DR_REG_RAX, 0)));
        instrlist_append(bb, INSTR_CREATE_inc(ctx, b));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(pc + 16)));
        assert(entry_flags_dead(bb) == dead);
        uint32_t reads;
        uint32_t desc = activity_tag(ctx, bb, 5, pc, true, &reads);
        uint32_t expected_reads = ACT_EXIT | ACT_COMPUTE | (STREAM_NULL << ACT_INDEX) | 2;
        assert(reads == expected_reads);
        assert((desc >> 30) == 2 && (desc & 255) == 5);
        insert_flat_live_charge(ctx, bb, first, 5, pc, dead);
        assert(instr_get_next(instrlist_first(bb)) == first);
        /* Execute just the generated entry. No application address is mapped. */
        while ((first = instrlist_first_app(bb)) != NULL) {
            instrlist_remove(bb, first);
            instr_destroy(ctx, first);
        }
        instrlist_append(bb, INSTR_CREATE_ret(ctx));
        tls_executable(false);
        byte *end = instrlist_encode(ctx, bb, code, true);
        assert(end && end - code < 512);
        instrlist_clear_and_destroy(ctx, bb);
        tls_executable(true);
        if (i < 2)
            sweep_tagged_entry(ctx, code, end, routine, 5);

        thread_data_t d = {0};
        activity_tables_t tables = {0};
        d.activity.tables = &tables;
        reg_t slots[RAW_TLS_LIVE_SLOTS], original;
        tls_slots_for(slots, &d, -1, routine);
        assert(syscall(SYS_arch_prctl, ARCH_GET_GS, &original) == 0);
        assert(syscall(SYS_arch_prctl, ARCH_SET_GS, slots) == 0);
        run_machine(code, &in, &out, stack + sizeof(stack));
        assert(syscall(SYS_arch_prctl, ARCH_SET_GS, original) == 0);
        assert(!memcmp(in.gpr, out.gpr, sizeof(in.gpr)) && out.rsp == (reg_t)(stack + sizeof(stack)));
        assert(!((out.flags ^ in.flags) & (dead ? 0x40400 : MACHINE_FLAGS))); /* DF, AC always live. */
        /* The return target takes RCX in the private frame. Its application value lives in TLS. */
        assert(slots[RAW_TLS_SPILL_RCX] == in.gpr[2]);
        for (int j = 0; j < 15; ++j)
            assert(sampled_reg(&d, regs[j] - DR_REG_RAX) == in.gpr[j]);
        assert(sampled_reg(&d, DR_REG_RSP - DR_REG_RAX) == 0);
        assert(slots[RAW_TLS_BOUNDARY_COUNT] == ((uint64_t)expected_reads << 32 | desc));
        assert(slots[RAW_TLS_BOUNDARY_PC] == (reg_t)pc && d.activity.sum.pressure_x128 == 77);
        assert(d.instructions == 5 && d.activity.pending == pc && live_room(&d) < 0);
        assert(d.activity.successor_pressure == 51 && d.activity.exit_word == expected_reads);
        observe_activity(&d, 0, pc + 16, false, 1);
        assert(d.activity.sum.pressure_x128 == 128 && !d.activity.pending);
        activity_counts_t s = d.activity.sum;
        assert(s.blocks == 1 && s.indirect == 1 && s.addresses == 1 && s.regions == 1);
        uint64_t region = ((in.gpr[i] + 4 * in.gpr[2]) >> 12) + 1; /* No displacement. */
        assert(tables.tags[region % REGION_SETS][0] == region);
    }
}

/* The address may be computed after the sample. Read the full saved
 * registers once at the successor, even if that entry is sampled too. */
static void check_paired_regions(byte *routine) {
    enum { LOOP, EXIT, AGAIN, CUT, RESTART, NO_PC, DISPATCH, SINGLE, ORDINARY, PRESENT };
    for (int mode = LOOP; mode <= PRESENT; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .instructions = 16};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        activity_state_t *s = &d.activity;
        uint32_t addr = activity_address(opnd_create_base_disp(DR_REG_RAX, DR_REG_RCX, 4, 0, OPSZ_8));
        uint32_t desc = ACT_TAG | ACT_BRANCH | 16 | (mode == PRESENT ? addr : ACT_NO_ADDRESS);
        uint32_t code = addr >> ACT_BASE;
        uint32_t flow = mode == DISPATCH ? DISPATCH_TARGET : mode == SINGLE ? INDEXED_UPDATE
                           : mode == ORDINARY ? 0 : PAIRED_UPDATE | code | (code << PAIRED_SECOND);
        slots[RAW_TLS_FLOW] = (uint64_t)flow << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = (UINT64_C(2) << 32) | desc;
        reg_t *top = (reg_t *)d.boundary_stack_top;
        top[-2] = 8192;
        slots[RAW_TLS_SPILL_RCX] = 0;
        observe_activity(&d, desc, ENTRY_PC, true, 16);
        assert(s->pending == ENTRY_PC && s->sum.blocks == 1);
        assert(s->sum.addresses == (mode == PRESENT));
        assert(s->paired.pending == (mode < DISPATCH || mode == PRESENT ? flow : 0));
        if (mode == CUT)
            clear_pending_samples(&d);
        if (mode == RESTART)
            d.restart_pc = ENTRY_PC;
        if (mode == EXIT)
            slots[RAW_TLS_FLOW] = 0;
        top[-2] = 0x200000;
        slots[RAW_TLS_SPILL_RCX] = (UINT64_C(1) << 32) + 3072;
        app_pc next = mode == NO_PC ? NULL : mode == EXIT ? ENTRY_PC + 64 : ENTRY_PC;
        observe_activity(&d, desc, next, mode == AGAIN, 16);
        assert(s->sum.addresses == (mode <= AGAIN || mode == PRESENT));
        assert(s->sum.regions == s->sum.addresses);
        assert(s->sum.blocks == 1u + (mode == AGAIN));
        if (mode <= AGAIN) {
            uint64_t region = ((top[-2] + 4 * slots[RAW_TLS_SPILL_RCX]) >> 12) + 1;
            assert(tables.tags[region % REGION_SETS][0] == region);
        }
        assert(s->paired.pending == (mode == AGAIN ? flow : 0));
        d.restart_pc = NULL;
        observe_activity(&d, desc, ENTRY_PC, false, 16);
        assert(!s->paired.pending && s->sum.addresses <= s->sum.blocks);
        assert(s->sum.addresses == (mode <= AGAIN || mode == PRESENT) + (unsigned)(mode == AGAIN));
        assert(s->sum.regions == (mode <= AGAIN || mode == PRESENT));
    }
}

/* Two shifts on a backward edge reserve compute pressure in the read
 * word. Neither the pair tag nor the successor may consume that cost. */
static void check_paired_compute(void *ctx, byte *routine, byte *code) {
    const uint32_t cost = ACT_COMPUTE | (128u << ACT_BASE);
    assert(update_reads(1, 8) && update_reads(2, 8) && update_reads(8, 8));
    assert(update_reads(cost | 1, 8) && update_reads(cost | 8, 8));
    const uint32_t rejected[] = {
        0, 9, cost, cost | 9, ACT_COMPUTE | 2, (1u << ACT_BASE) | 2,
        cost | (1u << 8) | 2, cost | ACT_LOOKUP | 2, cost | ACT_EXIT | 2,
        ACT_TARGET | 2, ACT_SIMD_UPDATE | 2, ACT_TWO_READS | 2, ACT_EXIT | 2
    };
    for (unsigned i = 0; i < sizeof(rejected) / sizeof(*rejected); ++i)
        assert(!update_reads(rejected[i], 8));

    instrlist_t *bb = instrlist_create(ctx);
    opnd_t index = opnd_create_reg(DR_REG_RCX);
    opnd_t a = opnd_create_reg(DR_REG_EDX), b = opnd_create_reg(DR_REG_EBX);
    opnd_t x = opnd_create_base_disp(DR_REG_RAX, DR_REG_RCX, 8, 0, OPSZ_4);
    opnd_t y = opnd_create_base_disp(DR_REG_RAX, DR_REG_RCX, 8, 4, OPSZ_4);
    instrlist_append(bb, INSTR_CREATE_shr(ctx, index, OPND_CREATE_INT8(4)));
    instrlist_append(bb, INSTR_CREATE_shr(ctx, index, OPND_CREATE_INT8(8)));
    instrlist_append(bb, INSTR_CREATE_add(ctx, a, x));
    instrlist_append(bb, INSTR_CREATE_add(ctx, b, y));
    instrlist_append(bb, INSTR_CREATE_mov_st(ctx, x, a));
    instrlist_append(bb, INSTR_CREATE_mov_st(ctx, y, b));
    instrlist_append(bb, INSTR_CREATE_cmp(ctx, a, b));
    instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC - 64)));
    instr_t *first = instrlist_first_app(bb);
    instr_set_translation(first, ENTRY_PC);
    insert_flat_live_charge(ctx, bb, first, 8, ENTRY_PC, entry_flags_dead(bb));
    /* Execute only the real entry and supply the shifted index at the successor. */
    while ((first = instrlist_first_app(bb)) != NULL) {
        instrlist_remove(bb, first);
        instr_destroy(ctx, first);
    }
    instrlist_append(bb, INSTR_CREATE_ret(ctx));
    tls_executable(false);
    byte *end = instrlist_encode(ctx, bb, code, true);
    assert(end && end - code < 512);
    instrlist_clear_and_destroy(ctx, bb);
    tls_executable(true);

    activity_tables_t tables = {0};
    thread_data_t d = {.activity.tables = &tables};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, -1, routine);
    run_with_slots(code, slots);
    activity_state_t *s = &d.activity;
    uint32_t addr = activity_address(x) >> ACT_BASE;
    uint32_t flow = PAIRED_UPDATE | addr | (addr << PAIRED_SECOND);
    assert(boundary_reads(&d) == (cost | 2) && fp_boundary(&d) == flow);
    assert(s->paired.pending == flow && s->paired.missing && !s->sum.addresses);
    /* (one entry + two units per read) * 128 / 8, plus the two shifts. */
    assert(s->sum.pressure_x128 == 80 + 128 && !s->stream_word);
    ((reg_t *)d.boundary_stack_top)[-2] = 8192;
    slots[RAW_TLS_SPILL_RCX] = 1024;
    slots[RAW_TLS_FLOW] = 0;
    observe_activity(&d, 0, ENTRY_PC - 64, false, 1);
    assert(!s->paired.pending && s->paired.first == 16384 && s->paired.second == 16384);
    observe_activity(&d, 0, ENTRY_PC, false, 1);
    assert(s->sum.blocks == 1 && s->sum.addresses == 1 && s->sum.regions == 1);
    assert(s->sum.pressure_x128 == 80 + 128);
}

static void check_paired_motion(byte *routine) {
    enum { PACKED, SPLIT, CLOSE, HOT, ONCE, PC, GAP, CUT, CHANGED, ENTRY };
    for (int mode = PACKED; mode <= ENTRY; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        activity_state_t *s = &d.activity;
        uint32_t addr = activity_address(OPND_CREATE_MEM64(DR_REG_RAX, 0));
        uint32_t other = activity_address(OPND_CREATE_MEM64(DR_REG_RBX, 0));
        uint32_t desc = ACT_TAG | ACT_BRANCH | 16 | (mode == ENTRY ? addr : ACT_NO_ADDRESS);
        slots[RAW_TLS_BOUNDARY_COUNT] = (UINT64_C(2) << 32) | desc;
        for (unsigned i = 0; i < 3; ++i) {
            uint32_t second = mode == PACKED || (mode == CHANGED && i == 2) ? addr : other;
            uint32_t flow = PAIRED_UPDATE | (addr >> ACT_BASE) | ((second >> ACT_BASE) << PAIRED_SECOND);
            slots[RAW_TLS_FLOW] = (uint64_t)flow << 32;
            unsigned step = mode == HOT && i == 2 ? 0 : mode == ONCE && i == 1 ? 0 : i;
            top[-2] = 0x100000 + step * 524288;
            top[-11] = mode == CLOSE ? top[-2] + 63 : 0x2000000 + step * 4194304;
            if (mode == GAP && i == 2)
                s->sum.blocks += 8;
            if (mode == CUT && i == 2)
                clear_pending_samples(&d);
            d.instructions += 4096;
            app_pc pc = mode == PC && i == 2 ? ENTRY_PC + 16 : ENTRY_PC;
            observe_activity(&d, desc, pc, true, 16);
            assert(s->paired.pending == flow && !s->sum.load_delay_x4);
            observe_activity(&d, desc, pc, false, 16);
            assert(!s->paired.pending && s->sum.addresses == i + 1);
        }
        unsigned expected = mode == SPLIT || mode == ENTRY ? 48 : mode == PACKED || mode == CLOSE ? 16 : 0;
        assert(s->sum.load_delay_x4 == expected && s->sum.regions <= s->sum.addresses);
    }
}

/* A short self-loop can use two slots in the read count's high bits.
 * Check register provenance and the actual decoding of each slot. */
static void check_entry_copies(void *ctx, byte *routine) {
    opnd_t eax = opnd_create_reg(DR_REG_EAX);
    opnd_t ecx = opnd_create_reg(DR_REG_ECX), rcx = opnd_create_reg(DR_REG_RCX);
    opnd_t edx = opnd_create_reg(DR_REG_EDX), rdx = opnd_create_reg(DR_REG_RDX);
    opnd_t rbx = opnd_create_reg(DR_REG_RBX);
    enum { WIDE, ZERO, SIGN, TRUNCATE, PARTIAL, ARITHMETIC, STACK };
    for (unsigned mode = WIDE; mode <= STACK; ++mode) {
        for (unsigned indirect = 0; indirect <= 1; ++indirect) {
            instrlist_t *bb = instrlist_create(ctx);
            if (indirect)
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rbx, OPND_CREATE_MEM64(DR_REG_R15, 0)));
            instr_t *copy = NULL;
            switch (mode) {
            case WIDE: copy = INSTR_CREATE_mov_ld(ctx, rdx, rcx); break;
            case ZERO: copy = INSTR_CREATE_mov_ld(ctx, edx, ecx); break;
            case SIGN: copy = INSTR_CREATE_movsxd(ctx, rdx, ecx); break;
            case TRUNCATE: copy = INSTR_CREATE_mov_ld(ctx, rdx, rcx); break;
            case PARTIAL: copy = INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_DL),
                                                          opnd_create_reg(DR_REG_CL)); break;
            case ARITHMETIC: copy = INSTR_CREATE_inc(ctx, rdx); break;
            case STACK: copy = INSTR_CREATE_mov_ld(ctx, rdx, opnd_create_reg(DR_REG_RSP)); break;
            }
            instrlist_append(bb, copy);
            instrlist_append(bb, mode == TRUNCATE ? INSTR_CREATE_mov_st(ctx, edx, edx)
                                                   : INSTR_CREATE_mov_ld(ctx, rdx, rdx));
            instrlist_append(bb, INSTR_CREATE_inc(ctx, rcx));
            opnd_t mem = opnd_create_base_disp(DR_REG_RBX, DR_REG_RDX, 4, 20, OPSZ_4);
            instr_t *read = INSTR_CREATE_mov_ld(ctx, eax, mem);
            instrlist_append(bb, read);
            instrlist_append(bb, INSTR_CREATE_inc(ctx, rdx));
            instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + 80)));
            instr_set_translation(instrlist_first(bb), ENTRY_PC);
            uint32_t word;
            uint32_t desc = activity_tag(ctx, bb, 6 + indirect, ENTRY_PC, true, &word);
            unsigned narrow = mode != WIDE ? STREAM_NARROW : 0;
            unsigned code = ((DR_REG_RCX - DR_REG_RAX) | narrow);
            unsigned origin = code | (mode == SIGN ? ENTRY_SIGN : 0);
            assert(entry_origin(read, DR_REG_RDX) == (mode <= TRUNCATE ? origin : STREAM_UNKNOWN));
            assert(entry_origin(read, DR_REG_NULL) == STREAM_NULL);
            if (indirect) {
                assert(((desc >> ACT_INDIRECT) & 3) == 1);
                assert((word & ACT_FIRST_STREAM) == (mode <= TRUNCATE ?
                       (ACT_LOOKUP | ((code | (2u << 5)) << ACT_DENSE_SHIFT)) : 0));
            } else {
                uint32_t address = (DR_REG_RBX - DR_REG_RAX) << ACT_BASE |
                                   (DR_REG_RCX - DR_REG_RAX) << ACT_INDEX | 2u << ACT_SCALE;
                assert((desc & ACT_ADDRESS_MASK) == (mode <= TRUNCATE ? address : ACT_NO_ADDRESS));
            }
            instrlist_clear_and_destroy(ctx, bb);
        }
    }
    /* A row check cannot replace a recoverable earlier address.
     * The first index may be copied at full width, zero or sign extended. */
    for (unsigned mode = WIDE; mode <= SIGN; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t ix = opnd_create_reg(DR_REG_R9D), copy = opnd_create_reg(DR_REG_R11);
        instrlist_append(bb, mode == SIGN ? INSTR_CREATE_movsxd(ctx, copy, ix) :
                            mode == WIDE ? INSTR_CREATE_mov_ld(ctx, copy, opnd_create_reg(DR_REG_R9)) :
                            INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_R11D), ix));
        opnd_t a = opnd_create_base_disp(DR_REG_RSI, DR_REG_R11, 4, 0, OPSZ_4);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_R10D), a));
        opnd_t stride = opnd_create_base_disp(DR_REG_RCX, DR_REG_RCX, 2, 0, OPSZ_lea);
        instrlist_append(bb, INSTR_CREATE_lea(ctx, rdx, stride));
        opnd_t b = opnd_create_base_disp(DR_REG_RDI, DR_REG_RDX, 8, 0, OPSZ_8);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rcx, b));
        instrlist_append(bb, INSTR_CREATE_test(ctx, rcx, rcx));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + 64)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, 6, ENTRY_PC, true, &word);
        unsigned ext = mode == WIDE ? 0 : mode == ZERO ? ACT_ENTRY_ZERO : ACT_ENTRY_SIGN;
        assert((desc & ACT_ADDRESS_MASK) == ((DR_REG_RSI - DR_REG_RAX) << ACT_BASE |
                (DR_REG_R9 - DR_REG_RAX) << ACT_INDEX | 2u << ACT_SCALE));
        assert(recovered_index(word, desc) == ext && (word & 255) == 2);
        instrlist_clear_and_destroy(ctx, bb);
    }
    /* The original register value is available at entry only. Include
     * an overwriting stack read and a later direct read, which takes
     * priority. The address proxy omits the constant displacement. */
    for (unsigned mode = WIDE; mode <= PARTIAL; ++mode) {
        for (int extra = 0; extra <= 3; ++extra) {
            instrlist_t *bb = instrlist_create(ctx);
            instrlist_append(bb, mode == SIGN ? INSTR_CREATE_movsxd(ctx, rdx, ecx) :
                                 mode == WIDE ? INSTR_CREATE_mov_ld(ctx, rdx, rcx) :
                                                INSTR_CREATE_mov_ld(ctx, edx, ecx));
            if (mode == PARTIAL)
                instrlist_append(bb, INSTR_CREATE_mov_imm(ctx, opnd_create_reg(DR_REG_DL),
                                                          OPND_CREATE_INT8(1)));
            if (mode == TRUNCATE)
                instrlist_append(bb, INSTR_CREATE_movsxd(ctx, rdx, edx));
            instrlist_append(bb, INSTR_CREATE_inc(ctx, rcx));
            opnd_t source = opnd_create_base_disp(DR_REG_RBX, DR_REG_RDX, 4, 20, OPSZ_4);
            instrlist_append(bb, INSTR_CREATE_add(ctx, eax, source));
            if (extra)
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx,
                    OPND_CREATE_MEM32(extra == 2 ? DR_REG_R10 : DR_REG_RSP, 0)));
            else
                instrlist_append(bb, INSTR_CREATE_inc(ctx, rdx));
            instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + (extra == 3 ? 900 : 100))));
            instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
            unsigned n = 5 + (mode >= TRUNCATE);
            uint32_t word;
            uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
            bool recover = extra != 2 && mode != PARTIAL && mode != WIDE;
            unsigned code = mode == ZERO ? ACT_ENTRY_ZERO : ACT_ENTRY_SIGN;
            assert(recovered_index(word, desc) == (recover ? code : 0));
            uint32_t original = desc;
            uint32_t path = path_encoding(word, &original);
            assert(original == (recover ? (desc & ~ACT_ADDRESS_MASK) | ACT_NO_ADDRESS : desc));
            assert(!recover || !straight_check(word, desc));
            assert(path == ((extra == 3 ? 0u : ACT_TARGET | (612u << ACT_BASE)) | (1u + !!extra)));
            assert(path_reads(path, desc) == 1u + !!extra);
            assert(!recovered_index(word, desc | (1u << ACT_DIV)));
            activity_tables_t t = {0};
            thread_data_t d = {.activity.tables = &t, .instructions = n};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
            assert(boundary_reads(&d) == word && !node_site(desc, word) && !node_copy(desc, word));
            slots[RAW_TLS_SPILL_RCX] = UINT64_C(0x98765432fffffc00);
            reg_t *stack = (reg_t *)d.boundary_stack_top;
            stack[-11] = 0x2000;  /* RBX */
            stack[-9] = 0x8000;   /* R10 */
            d.locality.phase = 1;
            observe_activity(&d, desc, ENTRY_PC, true, n);
            bool observed = mode != PARTIAL || extra == 2;
            assert(d.activity.sum.addresses == (unsigned)observed && d.activity.sum.regions == (unsigned)observed);
            if (observed) {
                uint64_t idx = mode == WIDE ? slots[RAW_TLS_SPILL_RCX] :
                               mode == ZERO ? UINT64_C(0xfffffc00) : UINT64_MAX - 1023;
                uint64_t expected = extra == 2 ? 0x8000 : 0x2000 + 4 * idx;
                assert(!insert_region(t.tags, REGION_SETS, expected));
            }
            uint32_t off;
            activity_tag(ctx, bb, n, ENTRY_PC, false, &off);
            assert(off == 1u + !!extra);
            instrlist_clear_and_destroy(ctx, bb);
        }
    }
    /* Two consecutive large motions of the same scaled entry index.
     * Include wrap, the inclusive gap, both scale thresholds and the
     * unobserved second dependency. Never double a lone index. */
    for (unsigned i = 0; i < 12; ++i) {
        thread_data_t d = {0};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        bool narrow = i != 4 && i != 5;
        unsigned code = (2u << 5) | (narrow ? STREAM_NARROW : 0) | (DR_REG_RCX - DR_REG_RAX);
        uint32_t word = ACT_LOOKUP | (code << ACT_DENSE_SHIFT) | 2;
        uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 8 | ((i == 3 ? 2u : 1u) << ACT_INDIRECT);
        uint64_t step = i == 1 ? 1u << 17 : i == 2 ? 1u << 20 : i == 6 ? 8191 : 8192;
        uint64_t origin = (narrow ? (UINT64_C(1) << 32) : 0) - step / 2;
        for (unsigned j = 0; j < 3; ++j) {
            slots[RAW_TLS_SPILL_RCX] = origin + (i == 5 ? -step : step) * j;
            if (narrow)
                slots[RAW_TLS_SPILL_RCX] ^= ((uint64_t)j * 11) << 32;
            if (i == 10 && j == 2)
                slots[RAW_TLS_SPILL_RCX] -= step;
            d.activity.sum.blocks += 8 + (i == 7 && j == 1);
            unsigned cost = index_pressure(&d, ENTRY_PC + (i == 8 && j == 1), desc ^ (i == 9 && j == 1),
                                           word ^ (i == 11 && j == 1), code, 8);
            unsigned cycles = i == 2 ? 32 : i == 1 ? 16 : 8;
            assert(cost == (j == 2 && i < 6 ? 64 * cycles : 0));
        }
    }
}

static void check_paired_reads(void *ctx, byte *routine) {
    opnd_t eax = opnd_create_reg(DR_REG_EAX), ebx = opnd_create_reg(DR_REG_EBX);
    opnd_t rcx = opnd_create_reg(DR_REG_RCX), rdx = opnd_create_reg(DR_REG_RDX);
    uint32_t pair = 0;
    enum { MATCH, READ_WRITE, IMMOBILE, DUPLICATE, EXTRA, LAST_SHORT, LONG };
    for (unsigned mode = MATCH; mode <= LONG; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t src = OPND_CREATE_MEM32(DR_REG_RCX, 0);
        opnd_t right = OPND_CREATE_MEM32(mode == DUPLICATE ? DR_REG_RCX : DR_REG_RDX, 8);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, src));
        if (mode == READ_WRITE)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, right, eax));
        else
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, ebx, right));
        if (mode == READ_WRITE || mode == EXTRA)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, ebx, OPND_CREATE_MEM32(DR_REG_R15, 0)));
        instrlist_append(bb, INSTR_CREATE_inc(ctx, rcx));
        if (mode != IMMOBILE)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, rdx));
        unsigned count = 5 + (mode == READ_WRITE || mode == EXTRA) - (mode == IMMOBILE);
        if (mode >= LAST_SHORT)
            while (count < 63u + (mode == LONG)) {
                instrlist_append(bb, INSTR_CREATE_nop(ctx));
                ++count;
            }
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        uint32_t word;
        activity_tag(ctx, bb, (int)count, ENTRY_PC, true, &word);
        bool recognized = mode == MATCH || mode == LAST_SHORT;
        if (mode == READ_WRITE)
            assert(mixed_writes(word, count) == 2 && mixed_reads(word) == 2);
        else
            assert((word & 255) == (recognized ? ACT_READ_PAIR | 2u : mode == EXTRA ? 3u : 2u));
        if (recognized) {
            assert((word & ACT_FIRST_STREAM) && (word >> 20));
            pair = word;
        }
        activity_tag(ctx, bb, (int)count, ENTRY_PC, false, &word);
        assert(word == (mode == EXTRA ? 3u : 2u));
        instrlist_clear_and_destroy(ctx, bb);
    }
    enum { STEP, REVERSE, OPPOSITE, UNEQUAL, ZERO, WIDE, OLD, NEW_PC, NEW_SIZE, NEW_PAIR, EXIT };
    for (unsigned mode = STEP; mode <= EXIT; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        reg_t *stack = (reg_t *)d.boundary_stack_top;
        slots[RAW_TLS_SPILL_RCX] = stack[-4] = 4096;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)pair << 32;
        uint32_t tag = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 5;
        observe_activity(&d, tag, ENTRY_PC, true, 5);
        int step = mode == ZERO ? 0 : mode == REVERSE ? -8 : mode == WIDE ? 9 : 8;
        slots[RAW_TLS_SPILL_RCX] += step;
        stack[-4] += mode == OPPOSITE ? -step : mode == UNEQUAL ? 4 : step;
        observe_activity(&d, tag, ENTRY_PC + (mode == EXIT), false, 5);
        d.activity.sum.blocks += 7 + (mode == OLD);
        slots[RAW_TLS_BOUNDARY_COUNT] ^= (uint64_t)(mode == NEW_PAIR) << 41;
        observe_activity(&d, tag + (mode == NEW_SIZE), ENTRY_PC + (mode == NEW_PC),
                         true, 5 + (mode == NEW_SIZE));
        unsigned second = mode == STEP || mode == REVERSE ? 77 : mode == NEW_SIZE ? 107 : 128;
        assert(d.activity.sum.pressure_x128 == 128 + second);
    }
}

/* A computed read/modify/write address survives at the next entry.
 * A short branch to another block can use a valid entry address instead. */
static void check_writeback(void *ctx, byte *routine) {
    /* A short guard can copy R15 to RAX. In the smallest negative
     * displacement slot the whole read word fits in 20 bits and the
     * copy matches the low byte of the split-update marker. */
    instrlist_t *alias = instrlist_create(ctx);
    instr_t *copy = INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RAX), opnd_create_reg(DR_REG_R15));
    instr_set_translation(copy, ENTRY_PC);
    instrlist_append(alias, copy);
    instrlist_append(alias, INSTR_CREATE_cmp(ctx, opnd_create_reg(DR_REG_RDI), opnd_create_reg(DR_REG_RSI)));
    instrlist_append(alias, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC - ACT_TARGET_BIAS)));
    uint32_t raw;
    uint32_t guard = activity_tag(ctx, alias, 3, ENTRY_PC, true, &raw);
    assert(raw == ACT_TARGET);
    raw = locality_checked_reads(alias, guard, raw);
    assert(raw == (ACT_TARGET | ACT_POST_UPDATE));
    assert(!post_update(guard, raw));
    instrlist_clear_and_destroy(ctx, alias);

    uint32_t post_desc = 0, post_word = 0, guard_desc = 0, guard_word = 0;
    enum { SELF, GUARDED, CHANGED_BEFORE, CHANGED_AFTER, NARROW, DIFFERENT_DISP,
           STACK, FENCE, SECOND_READ, MAX_SHORT, LONG, BIT_OFFSET, GUARDED_CLOBBER };
    for (int mode = SELF; mode <= GUARDED_CLOBBER; ++mode) {
        bool guarded = mode == GUARDED || mode == GUARDED_CLOBBER;
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t eax = opnd_create_reg(DR_REG_EAX), ecx = opnd_create_reg(DR_REG_ECX);
        opnd_t edx = opnd_create_reg(DR_REG_EDX), dl = opnd_create_reg(DR_REG_DL);
        reg_id_t base = mode == STACK ? DR_REG_RSP : DR_REG_RBX;
        opnd_t src = opnd_create_base_disp(base, DR_REG_RDX, 4, 8, OPSZ_4);
        opnd_t dst = opnd_create_base_disp(base, DR_REG_RDX, 4, mode == DIFFERENT_DISP ? 0 : 8,
                                           mode == NARROW ? OPSZ_2 : OPSZ_4);
        if (!guarded) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx, ecx));
            instrlist_append(bb, INSTR_CREATE_imul(ctx, edx, opnd_create_reg(DR_REG_EDI)));
            instrlist_append(bb, INSTR_CREATE_inc(ctx, ecx));
        }
        instrlist_append(bb, mode == BIT_OFFSET ? INSTR_CREATE_bt(ctx, src, ecx)
                                                : INSTR_CREATE_add(ctx, eax, src));
        if (mode == CHANGED_BEFORE)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, dl));
        if (mode == FENCE)
            instrlist_append(bb, INSTR_CREATE_mfence(ctx));
        if (mode == SECOND_READ)
            instrlist_append(bb, INSTR_CREATE_add(ctx, eax, src));
        instrlist_append(bb, INSTR_CREATE_mov_st(ctx, dst, mode == NARROW ? opnd_create_reg(DR_REG_AX) : eax));
        if (mode == CHANGED_AFTER || mode == GUARDED_CLOBBER)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, dl));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, ecx, opnd_create_reg(DR_REG_ESI)));
        unsigned n = 1;
        for (instr_t *p = instrlist_first_app(bb); p; p = instr_get_next_app(p))
            ++n;
        if (mode == MAX_SHORT || mode == LONG)
            while (n < 63u + (mode == LONG)) {
                instrlist_append(bb, INSTR_CREATE_nop(ctx));
                ++n;
            }
        opnd_t target = opnd_create_pc(ENTRY_PC + (guarded ? 16 : 0));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, target));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
        assert(((word & ~ACT_FIRST_STREAM) == ACT_POST_UPDATE) == (mode == SELF || mode == MAX_SHORT));
        assert(((word & ~ACT_ADDRESS_MASK) == ACT_TARGET_UPDATE) == (mode == GUARDED));
        if (mode == SELF) {
            assert((desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS && (word & ACT_FIRST_STREAM));
            assert(post_update(desc, word));
            assert(!post_update(desc | (1u << 30), word)); /* a load-chain descriptor */
            post_desc = desc;
            post_word = word;
        } else if (mode == GUARDED) {
            assert(desc == (ACT_TAG | ACT_BRANCH | activity_address(src) | n));
            assert(word == (ACT_TARGET_UPDATE | ((ACT_TARGET_BIAS + 16u) << ACT_BASE)));
            guard_desc = desc;
            guard_word = word;
        }
        activity_tag(ctx, bb, n, ENTRY_PC, false, &word);
        assert(word == 1u + (mode == SECOND_READ));
        instrlist_clear_and_destroy(ctx, bb);
    }

    enum { RETURN, NEW_PC, NEW_WORD, NEW_SIZE, RESET, TWO_GUARDS, TOO_MANY, GUARD_READ, NEW_TARGET };
    for (int mode = RETURN; mode <= NEW_TARGET; ++mode) {
        bool guarded = mode >= TWO_GUARDS;
        uint32_t desc = guarded ? guard_desc : post_desc;
        uint32_t word = guarded ? guard_word : post_word;
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *saved = (reg_t *)d.boundary_stack_top;
        saved[-11] = 0x10000; /* RBX */
        saved[-4] = guarded ? 8 : 0xdead; /* RDX is stale before IMUL. */
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
        tls_callback(&d, (int)desc, desc & 255, ENTRY_PC);
        assert(d.activity.write_wait && live_room(&d) == -1);
        if (!guarded) {
            assert(!d.activity.stream_word && !d.activity.sum.addresses);
            saved[-4] = 8;
            tls_callback(&d, (int)desc, desc & 255, ENTRY_PC);
        }
        assert(d.activity.stream_word && !d.activity.completed_stream);
        assert(d.activity.stream_base[0] == 0x10000 + 4 * 8 && live_room(&d) == -1);
        if (mode == RESET)
            clear_pending_samples(&d);
        if (guarded) {
            uint32_t guard = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(mode == GUARD_READ) << 32 | guard;
            for (int i = 1; i <= 2 + (mode == TOO_MANY); ++i)
                tls_callback(&d, (int)guard, 2, ENTRY_PC + i * 16);
        }
        saved[-4] += 1024;
        if (mode == NEW_WORD || mode == NEW_TARGET)
            word ^= 1u << (guarded ? ACT_BASE : 8);
        if (mode == NEW_SIZE)
            ++desc;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
        tls_callback(&d, (int)desc, desc & 255, ENTRY_PC + (mode == NEW_PC ? 16 : 0));
        bool matched = mode == RETURN || mode == TWO_GUARDS;
        assert(!d.activity.write_wait && !d.activity.stream_word);
        assert(!!d.activity.completed_stream == matched && d.activity.stream_step[0] == (matched ? 4096u : 0));
        assert(d.activity.sum.blocks == 1 && !d.replay_error);
    }

    /* Two sampled pairs must agree on signed step. A changed branch
     * can spend part of this sample's pressure budget before the
     * guarded update returns. No later charge can spend it again. */
    for (int guarded = 0; guarded <= 1; ++guarded) {
        uint32_t desc = guarded ? guard_desc : post_desc;
        uint32_t word = guarded ? guard_word : post_word;
        int steps[] = {1024, 2048, -1024, -2048};
        for (unsigned j = 0; j < sizeof(steps) / sizeof(steps[0]); ++j) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            reg_t *saved = (reg_t *)d.boundary_stack_top;
            saved[-11] = 0x100000;
            for (unsigned pass = 0; pass < 2; ++pass) {
                saved[-4] = 4096 + pass * 16384;
                d.locality.next = d.instructions;
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
                assert(boundary_reads(&d) == (guarded ? ((word & ACT_ADDRESS_MASK) | ACT_TARGET | 1u) : 1u));
                tls_callback(&d, (int)desc, desc & 255, ENTRY_PC);
                if (guarded) {
                    uint32_t guard = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
                    slots[RAW_TLS_BOUNDARY_COUNT] = guard;
                    tls_callback(&d, (int)guard, 2, ENTRY_PC + (pass + 1) * 16);
                } else
                    tls_callback(&d, (int)desc, desc & 255, ENTRY_PC);
                assert(d.activity.stream_active == pass);
                uint64_t prior = d.activity.sum.pressure_x128;
                unsigned room = d.activity.stream_room;
                saved[-4] += pass ? steps[j] : 1024;
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
                tls_callback(&d, (int)desc, desc & 255, ENTRY_PC);
                uint64_t delta = d.activity.sum.pressure_x128 - prior;
                assert(room && delta <= room && !!delta == (pass && steps[j] == 1024));
                assert(d.activity.sum.pressure_x128 <= (pass + 1) * PRESSURE_LIMIT);
                assert(d.activity.completed_stream && !d.replay_error);
            }
        }
    }
}

static void check_stream_tags(void *ctx, byte *routine) {
    thread_data_t d = {0};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, 0, routine);
    reg_t *saved = (reg_t *)d.boundary_stack_top;
    slots[RAW_TLS_SPILL_RCX] = UINT64_C(0xf123456700000011);
    saved[-11] = 64; /* RBX */
    saved[-16] = 29; /* R15 */
    instrlist_t *bb = instrlist_create(ctx);
    opnd_t eax = opnd_create_reg(DR_REG_EAX), ecx = opnd_create_reg(DR_REG_ECX);
    opnd_t rdx = opnd_create_reg(DR_REG_RDX), edx = opnd_create_reg(DR_REG_EDX);
    opnd_t addr = opnd_create_base_disp(DR_REG_RBX, DR_REG_RDX, 1, 17, OPSZ_4);
    instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx, ecx));
    /* Copy again at full width, and overwrite the original. */
    instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rdx, rdx));
    instrlist_append(bb, INSTR_CREATE_inc(ctx, ecx));
    instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, addr));
    /* Same expression, different displacement, order and access type. */
    addr = opnd_create_base_disp(DR_REG_RDX, DR_REG_RBX, 1, 123, OPSZ_4);
    instrlist_append(bb, INSTR_CREATE_mov_st(ctx, addr, eax));
    addr = opnd_create_base_disp(DR_REG_RBX, DR_REG_R15, 8, 0, OPSZ_4);
    instrlist_append(bb, INSTR_CREATE_mov_st(ctx, addr, eax));
    instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_R15)));
    instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
    instr_set_translation(instrlist_first(bb), ENTRY_PC);
    uint32_t word;
    uint32_t tag = activity_tag(ctx, bb, 8, ENTRY_PC, true, &word);
    assert((tag & ACT_BRANCH) && mixed_writes(word, 8) == 2 && mixed_reads(word) == 1 && (word >> 31));
    assert(stream_address(&d, word >> 8) == 64 + 17);
    assert(stream_address(&d, word >> 20) == 64 + 8 * 29);
    assert(activity_tag(ctx, bb, 8, ENTRY_PC, false, &word) == tag && word == 1);
    tag = activity_tag(ctx, bb, 8, ENTRY_PC + 1, true, &word);
    assert(recovered_index(word, tag) == ACT_ENTRY_ZERO);
    assert(path_encoding(word, &tag) == (ACT_TARGET | (511u << ACT_BASE) | 1u));
    instrlist_meta_preinsert(bb, instrlist_first(bb), INSTR_CREATE_nop(ctx));
    activity_tag(ctx, bb, 8, ENTRY_PC, true, &word);
    assert(word == 1);
    instrlist_clear_and_destroy(ctx, bb);

    /* INC contributes a constant displacement. A partial INC cannot
     * be folded, and a 32-bit INC must discard the upper bits. */
    const reg_id_t partial[] = {DR_REG_DL, DR_REG_DH, DR_REG_DX, DR_REG_EDX, DR_REG_RDX};
    for (unsigned i = 0; i < sizeof(partial) / sizeof(partial[0]); ++i) {
        bb = instrlist_create(ctx);
        instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(partial[i])));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, OPND_CREATE_MEM32(DR_REG_RDX, 0)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        activity_tag(ctx, bb, 3, ENTRY_PC, true, &word);
        unsigned code = (DR_REG_RDX - DR_REG_RAX) ^ STREAM_NULL;
        /* Canonical order puts a narrowed register after the empty base. */
        unsigned origin = i < 3 ? 0 : i == 3 ? (code | STREAM_NARROW) << 5 : code;
        /* Partial increments have a one-cycle recurrence but no
         * usable stream. Only charge it across a taken self-edge. */
        assert(word == (i < 3 ? ACT_CARRIED_READ : (1u | (origin << 8))));
        instrlist_clear_and_destroy(ctx, bb);
    }

    /* A fixed stack slot contributes no register to the proxy. Keep
     * the changing index, even across another 32-bit copy of the base.
     * Reject an overwritten slot, a moving stack or a partial reload. */
    for (int i = 0; i < 6; ++i) {
        bb = instrlist_create(ctx);
        opnd_t slot = OPND_CREATE_MEM64(DR_REG_RSP, 16);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, i == 4 ? edx : rdx,
            i == 4 ? OPND_CREATE_MEM32(DR_REG_RSP, 16) : slot));
        if (i == 1)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx, edx));
        instrlist_append(bb, INSTR_CREATE_sub(ctx, ecx, i == 5 ? edx : OPND_CREATE_INT8(4)));
        opnd_t cell = opnd_create_base_disp(DR_REG_RDX, DR_REG_RCX, 4, 0, OPSZ_4);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, cell));
        if (i == 2)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, slot, rdx));
        if (i == 3)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_RSP)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        activity_tag(ctx, bb, i == 0 || i >= 4 ? 4 : 5, ENTRY_PC, true, &word);
        unsigned index = ((DR_REG_RCX - DR_REG_RAX) ^ STREAM_NULL) | STREAM_NARROW;
        unsigned expected = (index << 5) | (2u << 10);
        assert(word == (2u | ((i <= 1 ? expected : 0) << 8)));
        instrlist_clear_and_destroy(ctx, bb);
    }

    byte origins[16];
    for (unsigned i = 0; i < 16; ++i)
        origins[i] = i;
    unsigned rcx = activity_reg_bit(DR_REG_RCX);
    addr = opnd_create_base_disp(DR_REG_RCX, DR_REG_RCX, 1, 0, OPSZ_4);
    opnd_t twice = opnd_create_base_disp(DR_REG_NULL, DR_REG_RCX, 2, 20, OPSZ_4);
    assert(stream_expression(addr, origins, rcx) == stream_expression(twice, origins, rcx));
    assert(!stream_expression(addr, origins, 0));
    addr = opnd_create_base_disp(DR_REG_RSP, DR_REG_RCX, 4, 0, OPSZ_4);
    assert(!stream_expression(addr, origins, rcx));
    addr = opnd_create_far_base_disp(DR_SEG_FS, DR_REG_RCX, DR_REG_NULL, 0, 0, OPSZ_4);
    assert(!stream_expression(addr, origins, rcx));
    addr = opnd_create_base_disp(DR_REG_ECX, DR_REG_NULL, 0, 0, OPSZ_4);
    assert(!stream_expression(addr, origins, rcx));
}

/* The update marker shares the upper read word with moving streams.
 * Match the first eligible address and trace the value to the store. */
static void check_update_tags(void *ctx) {
    const opnd_t x0 = opnd_create_reg(DR_REG_XMM0), x1 = opnd_create_reg(DR_REG_XMM1);
    const opnd_t cell = OPND_CREATE_MEM32(DR_REG_RDI, 0);
    enum { DIRECT, FORWARDED, DISPLACED, WIDER, UNRELATED, CLEARED, CHANGED_BASE,
           EARLIER_READ, META, OVERWRITTEN, MOVING };
    assert(ACT_SIMD_UPDATE == (1u << 20));
    /* A legacy self-clear leaves the high half from the YMM load.
     * A VEX clear or an additional VZEROUPPER removes it. */
    const opnd_t y0 = opnd_create_reg(DR_REG_YMM0);
    const opnd_t wide = opnd_create_base_disp(DR_REG_RDI, DR_REG_NULL, 0, 0, OPSZ_32);
    for (unsigned mode = 0; mode < 6; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        instr_t *read = INSTR_CREATE_vmovdqu(ctx, y0, wide);
        instr_t *write = INSTR_CREATE_vmovdqu(ctx, wide, y0);
        instrlist_append(bb, read);
        if (mode == 0 || mode == 2)
            instrlist_append(bb, INSTR_CREATE_psubd(ctx, x0, x0));
        if (mode == 1)
            instrlist_append(bb, INSTR_CREATE_vpsubd(ctx, x0, x0, x0));
        if (mode == 2 || mode == 3)
            instrlist_append(bb, INSTR_CREATE_vzeroupper(ctx));
        if (mode == 4)
            instrlist_append(bb, INSTR_CREATE_vzeroall(ctx));
        if (mode == 5)
            instrlist_append(bb, INSTR_CREATE_pxor(ctx, x0, x0));
        instrlist_append(bb, write);
        assert(vector_update(read, write) == (mode == 0 || mode == 3 || mode == 5));
        instrlist_clear_and_destroy(ctx, bb);
    }
    const opnd_t x2 = opnd_create_reg(DR_REG_XMM2), x3 = opnd_create_reg(DR_REG_XMM3);
    for (int depth = 0; depth <= 5; ++depth) {
        /* Unrelated adds and copies must not extend the dependency.
         * Clobber the original after copying. Kill the copied value
         * independently, or store a copy from a third register. */
        for (int clear = 0; clear < 2; ++clear) {
            instrlist_t *bb = instrlist_create(ctx);
            instrlist_append(bb, INSTR_CREATE_movd(ctx, x0, cell));
            instrlist_append(bb, INSTR_CREATE_movdqa(ctx, x1, x0));
            instrlist_append(bb, INSTR_CREATE_pxor(ctx, x0, x0));
            instrlist_append(bb, INSTR_CREATE_paddd(ctx, x2, x3));
            for (int i = 0; i < depth; ++i)
                instrlist_append(bb, INSTR_CREATE_paddd(ctx, x1, x2));
            if (clear)
                instrlist_append(bb, INSTR_CREATE_pxor(ctx, x1, x1));
            instrlist_append(bb, INSTR_CREATE_movdqa(ctx, x3, x1));
            instrlist_append(bb, INSTR_CREATE_movd(ctx, cell, x3));
            instr_set_translation(instrlist_first(bb), ENTRY_PC);
            uint32_t word;
            activity_tag(ctx, bb, 6 + depth + clear, ENTRY_PC, true, &word);
            unsigned extra = depth < 2 ? 0 : depth == 2 ? 1 : 2;
            assert(word == (clear ? 1u : ACT_SIMD_UPDATE | (extra << ACT_SIMD_SHIFT) | 1u));
            instrlist_clear_and_destroy(ctx, bb);
        }
    }
    for (int test = DIRECT; test <= MOVING; ++test) {
        instrlist_t *bb = instrlist_create(ctx);
        if (test == EARLIER_READ)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_EAX),
                                                     OPND_CREATE_MEM32(DR_REG_RBX, 0)));
        instrlist_append(bb, INSTR_CREATE_movd(ctx, x0, cell));
        if (test == FORWARDED)
            instrlist_append(bb, INSTR_CREATE_paddd(ctx, x1, x0));
        else if (test == CLEARED)
            instrlist_append(bb, INSTR_CREATE_pxor(ctx, x0, x0));
        else if (test == CHANGED_BASE)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_EDI)));
        else
            instrlist_append(bb, INSTR_CREATE_paddd(ctx, x0, x1));
        if (test == WIDER)
            instrlist_append(bb, INSTR_CREATE_movq(ctx, OPND_CREATE_MEM64(DR_REG_RDI, 0), x0));
        else {
            opnd_t dst = OPND_CREATE_MEM32(DR_REG_RDI, test == DISPLACED ? 64 : 0);
            opnd_t src = test == FORWARDED || test == UNRELATED ? x1 : x0;
            instrlist_append(bb, INSTR_CREATE_movd(ctx, dst, src));
        }
        if (test == META)
            instrlist_meta_preinsert(bb, instrlist_last(bb), INSTR_CREATE_nop(ctx));
        if (test == OVERWRITTEN)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, cell, OPND_CREATE_INT32(0)));
        if (test == MOVING) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_EAX),
                                                     OPND_CREATE_MEM32(DR_REG_RCX, 0)));
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_RCX)));
            instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        }
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        int count = 3 + (test == EARLIER_READ || test == OVERWRITTEN) + 3 * (test == MOVING);
        uint32_t word;
        activity_tag(ctx, bb, count, ENTRY_PC, true, &word);
        assert((word & 255) == (test == EARLIER_READ || test == MOVING ? 2u : 1u));
        if (test == MOVING)
            assert((word >> 8) == ((DR_REG_RCX - DR_REG_RAX) ^ STREAM_NULL));
        else
            assert((word & ~255u) == (test == DIRECT || test == FORWARDED ? ACT_SIMD_UPDATE : 0));
        if (test == DIRECT) {
            activity_tag(ctx, bb, count, ENTRY_PC, false, &word);
            assert(word == 1);
            for (; count < 255; ++count)
                instrlist_append(bb, INSTR_CREATE_nop(ctx));
            activity_tag(ctx, bb, 255, ENTRY_PC, true, &word);
            assert(word == (ACT_SIMD_UPDATE | 1u));
            instrlist_append(bb, INSTR_CREATE_nop(ctx));
            assert(activity_tag(ctx, bb, 256, ENTRY_PC, true, &word) == 256 && word == 1);
        }
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_condition_values(void *ctx) {
    enum { MERGE, HIGH, EXTEND64, OTHER_RESULT, MULTIPLE, DIFFERENT_BYTE,
           SIGN_EXTEND, PARTIAL, GAP, NOT_SET, META, NON_LOOP, CARRIED, DISABLED };
    for (int mode = MERGE; mode <= DISABLED; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t edi = opnd_create_reg(DR_REG_EDI);
        opnd_t value = opnd_create_reg(mode == HIGH ? DR_REG_AH : DR_REG_AL);
        opnd_t result = opnd_create_reg(mode == PARTIAL ? DR_REG_AX :
            mode == OTHER_RESULT ? DR_REG_EDX : mode == EXTEND64 ? DR_REG_RAX : DR_REG_EAX);
        int pairs = mode == MULTIPLE ? 3 : 1;
        for (int i = 0; i < pairs; ++i) {
            instrlist_append(bb, INSTR_CREATE_cmp(ctx, edi, OPND_CREATE_INT32(i)));
            if (mode == NOT_SET)
                instrlist_append(bb, INSTR_CREATE_mov_imm(ctx, value, OPND_CREATE_INT8(1)));
            else
                instrlist_append(bb, INSTR_CREATE_setcc(ctx, i ? OP_setnle : OP_setnz, value));
            if (mode == GAP)
                instrlist_append(bb, INSTR_CREATE_nop(ctx));
            if (mode == META)
                instrlist_meta_append(bb, INSTR_CREATE_label(ctx));
            if (mode == DIFFERENT_BYTE)
                value = opnd_create_reg(DR_REG_DL);
            instrlist_append(bb, mode == SIGN_EXTEND ? INSTR_CREATE_movsx(ctx, result, value)
                                                      : INSTR_CREATE_movzx(ctx, result, value));
        }
        if (mode == CARRIED)
            instrlist_append(bb, INSTR_CREATE_imul(ctx, edi, opnd_create_reg(DR_REG_ESI)));
        for (int j = mode == CARRIED; j < 5; ++j)
            instrlist_append(bb, INSTR_CREATE_nop(ctx));
        instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_RSI)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne,
                                             opnd_create_pc(ENTRY_PC + (mode == NON_LOOP ? 64 : 0))));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        int n = 7 + 3 * pairs + (mode == GAP);
        uint32_t reads;
        uint32_t tag = activity_tag(ctx, bb, n, ENTRY_PC, mode != DISABLED, &reads);
        unsigned expected = mode == CARRIED ? 12 - n : mode <= MULTIPLE ? pairs : 0;
        assert(((tag >> ACT_EXCESS) & 127) == expected);
        assert(!(reads & 255) && (tag & 255) == (unsigned)n);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* Swapping direct loads with a shared induction variable must not
 * choose a different region stream. Keep both stride observations.
 * Bases have to be invariant and the index must still be visible. */
static void check_compact_reads(void *ctx) {
    enum { BYTE, HALF, SIGNED, LARGE_INDEX, THIRD, LOST_BASE, LOST_INDEX, OTHER,
           FIXED_INDEX, PADDED, MODIFY_BASE, OTHER_EDGE, NO_STREAM, META };
    for (int mode = BYTE; mode <= META; ++mode) {
        uint32_t saved = 0, saved_desc = 0;
        for (unsigned reverse = 0; reverse <= 1; ++reverse) {
            instrlist_t *bb = instrlist_create(ctx);
            reg_id_t key = mode == LARGE_INDEX ? DR_REG_R15 : DR_REG_RCX;
            opnd_t big = opnd_create_base_disp(DR_REG_RSI, key, 4, 0, OPSZ_4);
            opnd_t small = opnd_create_base_disp(DR_REG_RDI, mode == OTHER ? DR_REG_R8 : key,
                mode == HALF || mode == PADDED ? 2 : 1, 17, mode == HALF ? OPSZ_2 : OPSZ_1);
            opnd_t eax = opnd_create_reg(mode == LOST_BASE ? DR_REG_EDI :
                                         mode == LOST_INDEX ? DR_REG_ECX : DR_REG_EAX);
            opnd_t edx = opnd_create_reg(DR_REG_EDX);
            instr_t *wide = INSTR_CREATE_mov_ld(ctx, eax, big);
            instr_t *narrow = mode == SIGNED ? INSTR_CREATE_movsx(ctx, edx, small)
                                             : INSTR_CREATE_movzx(ctx, edx, small);
            instrlist_append(bb, reverse ? narrow : wide);
            if (mode == META)
                instrlist_meta_append(bb, INSTR_CREATE_label(ctx));
            if (mode == THIRD && !reverse)
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx,
                    opnd_create_base_disp(DR_REG_R9, key, 4, 0, OPSZ_4)));
            instrlist_append(bb, reverse ? wide : narrow);
            if (mode == THIRD && reverse)
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax,
                    opnd_create_base_disp(DR_REG_R9, key, 4, 0, OPSZ_4)));
            if (mode == MODIFY_BASE)
                instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_RSI)));
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(mode == FIXED_INDEX ? DR_REG_R9 : key)));
            instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + (mode == OTHER_EDGE ? 16 : 0))));
            uint32_t reads;
            int n = 4 + (mode == THIRD || mode == MODIFY_BASE);
            instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
            uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, mode != NO_STREAM, &reads);
            if (!reverse) {
                assert((desc & ACT_ADDRESS_MASK) == activity_address(mode <= THIRD ? small : big));
                saved_desc = desc;
                saved = reads;
            } else if (mode <= THIRD) {
                assert(desc == saved_desc && reads == saved && (reads >> 20));
                assert((reads & (ACT_READ_PAIR - 1)) == (unsigned)(2 + (mode == THIRD)));
            }
            instrlist_clear_and_destroy(ctx, bb);
        }
    }
}

/* A write to the same indexed word can feed the next visit even if
 * the value was updated in a register. The address must survive. */
static void check_fill_prefix(void *ctx) {
    enum { PLAIN, COMPUTED, SIMD, CHANGE_BASE, CHANGE_INDEX, PARTIAL, LOAD, FENCE, OFFSET, EXTRA };
    for (int mode = PLAIN; mode <= EXTRA; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t key = opnd_create_reg(DR_REG_RCX);
        opnd_t value = opnd_create_reg(mode == SIMD ? DR_REG_XMM0 : DR_REG_EAX);
        opnd_t dst = opnd_create_base_disp(DR_REG_RBX, DR_REG_RCX, 1, mode == OFFSET ? 1 : 0,
                                            mode == SIMD ? OPSZ_16 : OPSZ_4);
        if (mode == COMPUTED) {
            instrlist_append(bb, INSTR_CREATE_imul_imm(ctx, value, opnd_create_reg(DR_REG_ECX),
                                                        OPND_CREATE_INT32(7)));
            instrlist_append(bb, INSTR_CREATE_add(ctx, value, OPND_CREATE_INT8(11)));
        }
        if (mode == CHANGE_BASE || mode == CHANGE_INDEX || mode == PARTIAL) {
            reg_id_t reg = mode == CHANGE_BASE ? DR_REG_RBX : mode == PARTIAL ? DR_REG_CH : DR_REG_ECX;
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(reg)));
        }
        if (mode == LOAD)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, value, OPND_CREATE_MEM32(DR_REG_RSI, 0)));
        if (mode == FENCE)
            instrlist_append(bb, INSTR_CREATE_mfence(ctx));
        if (mode == EXTRA)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, OPND_CREATE_MEM32(DR_REG_RSP, 0), value));
        if (mode == SIMD) {
            instrlist_append(bb, INSTR_CREATE_movdqa(ctx, value, opnd_create_reg(DR_REG_XMM1)));
            instrlist_append(bb, INSTR_CREATE_pslld(ctx, value, OPND_CREATE_INT8(3)));
            instrlist_append(bb, INSTR_CREATE_movdqu(ctx, dst, value));
            opnd_set_disp(&dst, 16);
            instrlist_append(bb, INSTR_CREATE_movdqu(ctx, dst, value));
        } else
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, dst, value));
        instrlist_append(bb, INSTR_CREATE_add(ctx, key, OPND_CREATE_INT8(mode == SIMD ? 32 : 4)));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, key, opnd_create_reg(DR_REG_RSI)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        int n = 0;
        for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next_app(in))
            ++n;
        uint32_t word;
        activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
        assert(((word & ~ACT_FIRST_STREAM) == ACT_FILL && (word & ACT_FIRST_STREAM)) == (mode <= SIMD));
        activity_tag(ctx, bb, n, ENTRY_PC, false, &word);
        assert((word & ~ACT_FIRST_STREAM) != ACT_FILL);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_indexed_pointer(void *ctx) {
    enum { LEA, ALIAS, COMPARE, SWAP, FIXED, CHANGED, PARTIAL, OVERWRITE, CLOBBER, LOST_BASE,
           REDEFINED_BASE, OFFSET, DIFFERENT, NARROW, SP, NO_INDEX, NON_LOOP, WRITTEN };
    for (int mode = LEA; mode <= WRITTEN; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        reg_id_t pointer = mode == ALIAS ? DR_REG_RCX : DR_REG_RDX;
        reg_id_t base = mode == SP ? DR_REG_RSP : mode == OVERWRITE ? pointer : DR_REG_R13;
        opnd_t reg = opnd_create_reg(mode == NARROW ? DR_REG_EDX : pointer);
        opnd_t index = opnd_create_reg(DR_REG_ECX);
        opnd_t data = opnd_create_reg(DR_REG_EAX);
        opnd_t addr = opnd_create_base_disp(base, mode == NO_INDEX ? DR_REG_NULL : DR_REG_RCX,
                                           mode == NO_INDEX ? 0 : 4, mode == OFFSET ? 1 : 0, OPSZ_lea);
        opnd_t slot = OPND_CREATE_MEM32(pointer, mode == DIFFERENT ? 8 : 0);
        if (mode == REDEFINED_BASE)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_R13W)));
        if (mode != FIXED)
            instrlist_append(bb, INSTR_CREATE_lea(ctx, reg, addr));
        if (mode != ALIAS)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, index));
        if (mode == CHANGED || mode == PARTIAL)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(
                mode == PARTIAL ? DR_REG_DL : DR_REG_RDX)));
        if (mode == COMPARE || mode == SWAP)
            instrlist_append(bb, INSTR_CREATE_cmp(ctx, mode == SWAP ? data : slot,
                                                   mode == SWAP ? slot : data));
        else
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, data, slot));
        if (mode == WRITTEN)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, reg));
        instrlist_append(bb, INSTR_CREATE_mov_st(ctx, slot, data));
        if (mode == LOST_BASE || mode == CLOBBER)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, mode == CLOBBER ? reg : opnd_create_reg(base)));
        app_pc pc = ENTRY_PC + 8;
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(mode == NON_LOOP ? ENTRY_PC : pc)));
        int n = 0;
        for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next_app(in))
            ++n;
        uint32_t code = INDEXED_UPDATE | INDEXED_POINTER | (2u << 8) | (address_reg(pointer) << 4) | 13u;
        assert(indexed_write_flow(bb, n, pc) == (mode <= SWAP ? code : 0));
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_indexed_write_flow(void *ctx) {
    enum { DIRECT, SPILL, CARRIED, WIDE, INITIALIZED_INDEX, LOST_INDEX, LOST_BASE, LOST_SOURCE,
           CHANGED_SCALE, CHANGED_DISP, EXTRA_STORE, EXTRA_LOAD, STACK, NOT_A_LOOP, NO_STORE };
    for (int mode = DIRECT; mode <= NO_STORE; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        reg_id_t base = mode == STACK ? DR_REG_RSP : DR_REG_R13;
        opnd_t key = opnd_create_reg(DR_REG_ECX);
        opnd_t value = opnd_create_reg(mode == WIDE ? DR_REG_RAX : DR_REG_EAX);
        opnd_size_t width = mode == WIDE ? OPSZ_8 : OPSZ_4;
        opnd_t src = opnd_create_base_disp(base, DR_REG_RCX, 4, 12, width);
        opnd_t dst = opnd_create_base_disp(base, DR_REG_RCX, mode == CHANGED_SCALE ? 1 : 4,
                                           mode == CHANGED_DISP ? 8 : 12, width);
        if (mode == INITIALIZED_INDEX || mode == CARRIED)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, key));
        if (mode == LOST_BASE)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_R13D)));
        if (mode == EXTRA_LOAD)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, value, src));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, mode == LOST_SOURCE ? key : value, src));
        instrlist_append(bb, INSTR_CREATE_inc(ctx, value));
        if (mode == SPILL)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, OPND_CREATE_MEM32(DR_REG_RSP, 12), value));
        if (mode == EXTRA_STORE)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, dst, value));
        if (mode != NO_STORE)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, dst, value));
        if (mode == LOST_INDEX)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, key));
        app_pc pc = ENTRY_PC + 16;
        opnd_t to = opnd_create_pc(mode == NOT_A_LOOP ? pc + 16 : mode == CARRIED ? pc : ENTRY_PC);
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, to));
        int n = 0;
        for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next_app(in))
            ++n;
        uint32_t expected = mode <= WIDE ? INDEXED_UPDATE | (2u << 8) | (1u << 4) | 13u : 0;
        assert(indexed_write_flow(bb, n, pc) == expected);
        assert(!indexed_write_flow(bb, n, NULL) && !indexed_write_flow(bb, 49, pc));
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* Execute both entries and the application update between them. RCX
 * holds a scaled index or feeds a temporary pointer in R11. */
static void check_saved_entry(void *ctx, byte *routine, byte *code) {
    static byte stack[4096] __attribute__((aligned(16)));
    for (int indexed = 0; indexed <= 1; ++indexed) {
        instrlist_t *bb = instrlist_create(ctx);
        reg_id_t saved = indexed ? DR_REG_RCX : DR_REG_R11;
        opnd_t index = opnd_create_reg(DR_REG_RCX);
        opnd_t a = opnd_create_reg(DR_REG_EDX), b = opnd_create_reg(DR_REG_EBX);
        opnd_t x = indexed ? opnd_create_base_disp(DR_REG_RAX, DR_REG_RCX, 4, 0, OPSZ_4)
                           : OPND_CREATE_MEM32(DR_REG_R11, 0);
        instrlist_append(bb, INSTR_CREATE_shr(ctx, index, OPND_CREATE_INT8(4)));
        instrlist_append(bb, INSTR_CREATE_shr(ctx, index, OPND_CREATE_INT8(8)));
        if (!indexed) {
            opnd_t addr = opnd_create_base_disp(DR_REG_RAX, DR_REG_RCX, 4, 0, OPSZ_lea);
            instrlist_append(bb, INSTR_CREATE_lea(ctx, opnd_create_reg(saved), addr));
        }
        instrlist_append(bb, INSTR_CREATE_add(ctx, a, x));
        instrlist_append(bb, INSTR_CREATE_mov_st(ctx, x, a));
        if (indexed) {
            opnd_t y = opnd_create_base_disp(DR_REG_RAX, DR_REG_RCX, 4, 4, OPSZ_4);
            instrlist_append(bb, INSTR_CREATE_add(ctx, b, y));
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, y, b));
        }
        opnd_t low = opnd_create_reg(reg_resize_to_opsz(saved, OPSZ_4));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, low, a));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, a, a));
        instr_t *branch = INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC - 64));
        instrlist_append(bb, branch);
        instr_t *first = instrlist_first_app(bb);
        instr_set_translation(first, ENTRY_PC);
        unsigned n = 8 + indexed;
        insert_flat_live_charge(ctx, bb, first, n, ENTRY_PC, entry_flags_dead(bb));
        unsigned copies = 0;
        for (instr_t *in = first; in; in = instr_get_next(in)) {
            if (instr_is_app(in))
                continue;
            assert(instr_get_opcode(in) == OP_mov_st);
            assert(is_raw_slot(instr_get_dst(in, 0), RAW_TLS_SECOND_INDEX));
            assert(is_reg(instr_get_src(in, 0), saved));
            ++copies;
        }
        assert(copies == 1);

        /* Keep both paths local after classifying the backward branch. */
        instr_t *exit = INSTR_CREATE_label(ctx);
        instr_set_target(branch, opnd_create_instr(exit));
        instrlist_meta_append(bb, exit);
        tls_executable(false);
        byte *end = instrlist_encode(ctx, bb, code, true);
        assert(end && end - code < 512);
        instrlist_clear_and_destroy(ctx, bb);
        bb = instrlist_create(ctx);
        instr_t *ret = INSTR_CREATE_ret(ctx);
        instrlist_append(bb, ret);
        insert_flat_live_charge(ctx, bb, ret, 1, ENTRY_PC + 64, false);
        end = instrlist_encode(ctx, bb, end, true);
        assert(end && end - code < 1024);
        instrlist_clear_and_destroy(ctx, bb);
        tls_executable(true);

        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS], original;
        tls_slots_for(slots, &d, -1, routine);
        slots[RAW_TLS_SECOND_INDEX] = UINT64_MAX;
        uint32_t cells[1027] = {[1025] = 9, [1026] = 11};
        machine_t in = {.gpr = {(reg_t)cells, 7, 1025u << 12, 4, [10] = 123},
                        .flags = MACHINE_FLAGS}, out;
        assert(syscall(SYS_arch_prctl, ARCH_GET_GS, &original) == 0);
        assert(syscall(SYS_arch_prctl, ARCH_SET_GS, slots) == 0);
        run_machine(code, &in, &out, stack + sizeof(stack));
        assert(syscall(SYS_arch_prctl, ARCH_SET_GS, original) == 0);
        assert(cells[1025] == 13 && cells[1026] == (indexed ? 18 : 11));
        in.gpr[1] = indexed ? 18 : 7;
        in.gpr[2] = indexed ? 13 : 1025;
        in.gpr[3] = 13;
        in.gpr[10] = indexed ? 123 : 13;
        assert(!memcmp(in.gpr, out.gpr, sizeof(in.gpr)) && out.rsp == (reg_t)(stack + sizeof(stack)));
        assert((out.flags & MACHINE_FLAGS) == 0x40444); /* CMP sets PF and ZF, keeps DF and AC. */

        reg_t address = (reg_t)&cells[1025];
        assert(slots[RAW_TLS_SECOND_INDEX] == (indexed ? 1025 : address));
        assert(sampled_reg(&d, saved - DR_REG_RAX) == 13);
        uint32_t flow = SAVED_UPDATE | (indexed ? SAVED_INDEX : 0) | (activity_address(x) >> ACT_BASE);
        activity_state_t *s = &d.activity;
        assert(d.instructions == n + 1 && !s->pending && !s->paired.pending);
        assert(s->paired.previous == flow && s->paired.first == address);
        assert(s->sum.blocks == 1 && s->sum.addresses == 1 && s->sum.regions == 1);
        uint64_t region = (address >> 12) + 1;
        assert(tables.tags[region % REGION_SETS][0] == region);
    }
}

/* Run the real zero test with an entry record or two separate arrays.
 * The latter overwrite both the first base and the common index. */
static void check_tested_entry(void *ctx, byte *routine, byte *code) {
    static reg_t stack[512] __attribute__((aligned(16)));
    byte *top = (byte *)&stack[510];
    for (int layout = 0; layout < 4; ++layout) {
        bool split = layout & 1, second = layout & 2;
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t a = opnd_create_reg(DR_REG_R11D), b = opnd_create_reg(DR_REG_R10D);
        opnd_t x = split ? opnd_create_base_disp(DR_REG_R11, DR_REG_R10, 1, 0, OPSZ_4)
                         : opnd_create_base_disp(DR_REG_R13, DR_REG_RDI, 8, 0, OPSZ_4);
        opnd_t y = split ? opnd_create_base_disp(DR_REG_R14, DR_REG_R10, 1, 0, OPSZ_4)
                         : opnd_create_base_disp(DR_REG_R13, DR_REG_RDI, 8, 4, OPSZ_4);
        if (split) {
            opnd_t scaled = opnd_create_base_disp(DR_REG_NULL, DR_REG_RDI, 4, 0, OPSZ_lea);
            instrlist_append(bb, INSTR_CREATE_lea(ctx, b, scaled));
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_R11),
                                                    OPND_CREATE_MEM64(DR_REG_RSP, 8)));
        }
        instr_t *one = INSTR_CREATE_mov_ld(ctx, a, x);
        instr_t *two = INSTR_CREATE_mov_ld(ctx, b, y);
        instrlist_append(bb, one);
        instrlist_append(bb, two);
        opnd_t flag = second ? b : a;
        instr_t *test = INSTR_CREATE_test(ctx, flag, flag);
        instrlist_append(bb, test);
        instr_t *branch = INSTR_CREATE_jcc(ctx, OP_je, opnd_create_pc(ENTRY_PC + 43));
        instrlist_append(bb, branch);
        instr_t *first = instrlist_first_app(bb);
        instr_set_translation(first, ENTRY_PC);
        unsigned n = split ? 6 : 4;
        uint32_t addr = split ? ACT_NO_ADDRESS : activity_address(x);
        uint32_t desc = ACT_TAG | ACT_BRANCH | addr | n;
        uint32_t flow = (split ? TESTED_SAVED : TESTED_PAIR) | (activity_address(x) >> ACT_BASE) |
                        ((activity_address(y) >> ACT_BASE) << PAIRED_SECOND) |
                        (second ? TESTED_SECOND : 0);
        instr_t *save = NULL;
        assert(tested_pair_flow(bb, n, desc, &save) == flow && save == (split ? one : NULL));
        if (split)
            assert(!tested_pair_flow(bb, n, desc, NULL));
        else
            assert(!tested_pair_flow(bb, n, desc ^ (1u << ACT_BASE), &save));
        save = NULL;
        opnd_t other = opnd_create_reg(DR_REG_EDX);
        instr_set_src(test, 0, other);
        instr_set_src(test, 1, other);
        assert(!tested_pair_flow(bb, n, desc, &save) && !save);
        instr_set_src(test, 0, flag);
        instr_set_src(test, 1, flag);
        /* Clean calls can change a live address or flags. An app-only
         * walk would accept an emulated instruction as a plain NOP. */
        instr_t *nop = INSTR_CREATE_nop(ctx);
        instrlist_preinsert(bb, test, nop);
        if (split)
            assert(tested_pair_flow(bb, n + 1, desc + 1, &save) == flow && save == one);
        save = NULL;
        instr_t *label = INSTR_CREATE_label(ctx);
        instrlist_meta_preinsert(bb, nop, label);
        assert(!tested_pair_flow(bb, n + 1, desc + 1, &save) && !save);
        instrlist_remove(bb, nop);
        instr_destroy(ctx, nop);
        instrlist_remove(bb, label);
        instrlist_meta_preinsert(bb, branch, label);
        assert(!tested_pair_flow(bb, n, desc, &save) && !save);
        instrlist_remove(bb, label);
        instr_destroy(ctx, label);
        instr_set_src(two, 0, split ? opnd_create_base_disp(DR_REG_R11, DR_REG_R10, 1, 0, OPSZ_4)
                                    : opnd_create_base_disp(DR_REG_R13, DR_REG_RDI, 8, 8, OPSZ_4));
        assert(!tested_pair_flow(bb, n, desc, &save) && !save);
        instr_set_src(two, 0, y);
        insert_flat_live_charge(ctx, bb, first, n, ENTRY_PC, entry_flags_dead(bb));
        unsigned copies = 0;
        for (instr_t *in = first; in; in = instr_get_next(in)) {
            if (instr_is_app(in))
                continue;
            assert(instr_get_opcode(in) == OP_mov_st && instr_get_next_app(in) == one);
            opnd_t slot = instr_get_dst(in, 0), reg = instr_get_src(in, 0);
            if (is_raw_slot(slot, RAW_TLS_SECOND_INDEX) && is_reg(reg, DR_REG_R10))
                copies |= 1;
            else if (is_raw_slot(slot, RAW_TLS_MORE_INDICES) && is_reg(reg, DR_REG_R11))
                copies |= 2;
            else
                assert(0);
        }
        assert(copies == (split ? 3 : 0));
        instr_t *exit = INSTR_CREATE_label(ctx);
        instr_set_target(branch, opnd_create_instr(exit));
        instrlist_meta_append(bb, exit);
        tls_executable(false);
        byte *end = instrlist_encode(ctx, bb, code, true);
        assert(end && end - code < 512);
        instrlist_clear_and_destroy(ctx, bb);
        bb = instrlist_create(ctx);
        instr_t *ret = INSTR_CREATE_ret(ctx);
        instrlist_append(bb, ret);
        insert_flat_live_charge(ctx, bb, ret, 1, ENTRY_PC + 43, false);
        end = instrlist_encode(ctx, bb, end, true);
        assert(end && end - code < 1024);
        instrlist_clear_and_destroy(ctx, bb);
        tls_executable(true);
        for (int nonzero = 0; nonzero <= 1; ++nonzero) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables};
            reg_t slots[RAW_TLS_LIVE_SLOTS], original;
            tls_slots_for(slots, &d, -1, routine);
            slots[RAW_TLS_SECOND_INDEX] = slots[RAW_TLS_MORE_INDICES] = UINT64_MAX;
            uint32_t cells[32] = {0};
            uint32_t value = nonzero ? 3 : 0;
            cells[split ? 1 : 2] = second ? 7 : value;
            cells[split ? 17 : 3] = second ? value : 7;
            stack[510] = (reg_t)cells;
            machine_t in = {.gpr = {[5] = 1, [9] = 99, [10] = 123,
                                     [12] = (reg_t)cells, [13] = (reg_t)(cells + 16)},
                            .flags = MACHINE_FLAGS}, out;
            assert(syscall(SYS_arch_prctl, ARCH_GET_GS, &original) == 0);
            assert(syscall(SYS_arch_prctl, ARCH_SET_GS, slots) == 0);
            run_machine(code, &in, &out, top);
            assert(syscall(SYS_arch_prctl, ARCH_SET_GS, original) == 0);
            in.gpr[9] = second ? value : 7;
            in.gpr[10] = second ? 7 : value;
            assert(!memcmp(in.gpr, out.gpr, sizeof(in.gpr)) && out.rsp == (reg_t)top);
            /* TEST leaves AF undefined. PF, DF and AC remain set. */
            assert((out.flags & (MACHINE_FLAGS & ~0x10u)) == (nonzero ? 0x40404 : 0x40444));
            assert(slots[RAW_TLS_SECOND_INDEX] == (split ? 4 : UINT64_MAX));
            assert(slots[RAW_TLS_MORE_INDICES] == (split ? (reg_t)cells : UINT64_MAX));
            activity_state_t *s = &d.activity;
            assert(d.instructions == n + 1 && !s->pending && !s->paired.pending);
            assert(s->paired.previous == flow && s->paired.missing == !!split);
            assert(s->paired.first == (reg_t)&cells[split ? 1 : 2]);
            assert(s->paired.second == (reg_t)&cells[split ? 17 : 2]);
            assert(s->sum.blocks == 1 && s->sum.addresses == 1 && s->sum.regions == 1);
            assert(!s->sum.load_delay_x4);
        }
    }
}

static void check_gather_capture(void *ctx, instrlist_t *bb, unsigned n, instr_t *lookup) {
    insert_flat_live_charge(ctx, bb, instrlist_first(bb), n, ENTRY_PC, entry_flags_dead(bb));
    instr_t *capture = instr_get_prev(lookup);
    assert(!instr_is_app(capture) && instr_get_opcode(capture) == OP_mov_st &&
           is_raw_slot(instr_get_dst(capture, 0), RAW_TLS_SECOND_INDEX) &&
           is_reg(instr_get_src(capture, 0), DR_REG_RAX));
}

/* The lookup can overwrite its key before updating a counter, or
 * supply an index for another read from the same table. In both
 * cases the sampler needs the index just before the second load. */
static void check_gather_terminal(void *ctx) {
    enum { READ, UPDATE, INCREMENT, DECREMENT, SUBTRACT, LOCKED, MOVING_BASE,
           LATE_CHANGE, STACK, OFFSET, SCALE, WIDE, OLD_KEY, INDEPENDENT, PARTIAL, EXTRA_STORE };
    for (int mode = READ; mode <= EXTRA_STORE; ++mode) {
        bool update = mode >= UPDATE && mode <= LATE_CHANGE;
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t cursor = opnd_create_reg(DR_REG_R13), key = opnd_create_reg(DR_REG_EAX);
        opnd_t src = OPND_CREATE_MEM32(DR_REG_R13, 0);
        opnd_t table = opnd_create_base_disp(DR_REG_RSI,
            mode == INDEPENDENT ? DR_REG_R10 : DR_REG_RAX, 4, 0, OPSZ_4);
        reg_id_t base = mode == STACK ? DR_REG_RSP : update ? DR_REG_RCX : DR_REG_RSI;
        reg_id_t index = update || mode == OLD_KEY ? DR_REG_RAX : DR_REG_R8;
        opnd_t last = opnd_create_base_disp(base, index, mode == SCALE ? 2 : 4,
            mode == OFFSET ? 4 : 0, mode == WIDE ? OPSZ_8 : OPSZ_4);
        instr_t *first = INSTR_CREATE_mov_ld(ctx, key, src);
        instr_t *lookup = INSTR_CREATE_mov_ld(ctx, update ? key : opnd_create_reg(DR_REG_R8D), table);
        instr_set_translation(first, ENTRY_PC);
        instrlist_append(bb, first);
        instrlist_append(bb, INSTR_CREATE_add(ctx, cursor, OPND_CREATE_INT8(4)));
        instrlist_append(bb, lookup);
        if (mode == PARTIAL || mode == MOVING_BASE)
            instrlist_append(bb, INSTR_CREATE_inc(ctx,
                opnd_create_reg(mode == PARTIAL ? DR_REG_R8L : DR_REG_ECX)));
        instr_t *access;
        if (!update)
            access = INSTR_CREATE_mov_ld(ctx, opnd_create_reg(mode == WIDE ? DR_REG_R8 : DR_REG_R8D), last);
        else if (mode == INCREMENT)
            access = INSTR_CREATE_inc(ctx, last);
        else if (mode == DECREMENT)
            access = INSTR_CREATE_dec(ctx, last);
        else if (mode == SUBTRACT)
            access = INSTR_CREATE_sub(ctx, last, OPND_CREATE_INT8(1));
        else
            access = INSTR_CREATE_add(ctx, last, OPND_CREATE_INT8(1));
        if (mode == LOCKED)
            instr_set_prefix_flag(access, PREFIX_LOCK);
        instrlist_append(bb, access);
        if (mode == READ) {
            opnd_t delta = opnd_create_reg(DR_REG_RAX);
            instrlist_append(bb, INSTR_CREATE_sub(ctx, delta, opnd_create_reg(DR_REG_R8)));
            instrlist_append(bb, INSTR_CREATE_imul(ctx, delta, delta));
            instrlist_append(bb, INSTR_CREATE_add(ctx, opnd_create_reg(DR_REG_RDX), delta));
        }
        if (mode == LATE_CHANGE)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_ECX)));
        if (mode == EXTRA_STORE)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, last, key));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, cursor, opnd_create_reg(DR_REG_R9)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));

        unsigned n = 0;
        for (instr_t *in = first; in; in = instr_get_next(in))
            ++n;
        uint32_t word, desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
        instr_t *save = NULL;
        uint32_t flow = gather_flow(bb, ENTRY_PC, desc, word, &save);
        if (mode <= SUBTRACT) {
            assert(word == ((0x120u << 8) | 3u) && (desc & ACT_ADDRESS_MASK) == activity_address(src));
            assert(flow == (GATHER_LOOP | (activity_address(table) >> ACT_BASE)) && save == lookup);
            check_gather_capture(ctx, bb, n, lookup);
        } else
            assert(!flow && !save);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* A branch can follow a gather and a store while the ordinary
 * input stream still owns its address slot. Test the two separately. */
static void check_gather(void *ctx, byte *routine) {
    for (unsigned variant = 0; variant < 6; ++variant) {
        bool indexed = variant >= 3;
        unsigned mode = variant % 3;
        unsigned step = indexed ? 1 : 4;
        reg_id_t cursor = indexed ? DR_REG_R12 : DR_REG_R13;
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t a = opnd_create_reg(DR_REG_EAX), b = opnd_create_reg(DR_REG_R8D);
        opnd_t src = indexed ? opnd_create_base_disp(DR_REG_R13, DR_REG_R12, 4, 0, OPSZ_4)
                             : OPND_CREATE_MEM32(DR_REG_R13, 0);
        opnd_t dst = opnd_create_base_disp(DR_REG_RCX, DR_REG_R8, 4, 0, OPSZ_4);
        opnd_t table = opnd_create_base_disp(DR_REG_RSI, DR_REG_RAX, 4, 0, OPSZ_4);
        instr_t *first = INSTR_CREATE_mov_ld(ctx, a, src);
        instr_t *advance = INSTR_CREATE_add(ctx, opnd_create_reg(cursor), OPND_CREATE_INT8(step));
        instr_t *gather = INSTR_CREATE_mov_ld(ctx, b, table);
        instr_t *store = INSTR_CREATE_mov_st(ctx, dst, a);
        instr_t *back = INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC));
        instrlist_append(bb, first);
        instrlist_append(bb, advance);
        instrlist_append(bb, gather);
        if (mode)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, a,
                opnd_create_base_disp(DR_REG_RCX, DR_REG_RAX, 4, 0, OPSZ_4)));
        instrlist_append(bb, store);
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, opnd_create_reg(cursor), opnd_create_reg(DR_REG_R9)));
        instrlist_append(bb, back);
        instr_set_translation(first, ENTRY_PC);
        unsigned n = mode ? 7 : 6;
        uint32_t word = ((indexed ? 0x909u : 0x120u) << 8) | (mode ? 3 : 2);
        uint32_t desc = ACT_TAG | ACT_BRANCH | n | activity_address(src);
        uint32_t flow = GATHER_LOOP | (activity_address(table) >> ACT_BASE);
        instr_t *save = NULL;
        assert(gather_flow(bb, ENTRY_PC, desc, word, &save) == flow && save == gather);
        save = NULL;
        assert(!gather_flow(bb, ENTRY_PC + 1, desc, word, &save) && !save);
        assert(!gather_flow(bb, ENTRY_PC, desc, word ^ (1 << 8), &save) && !save);
        instr_set_dst(store, 0, opnd_create_base_disp(DR_REG_RCX, DR_REG_RDX, 4, 0, OPSZ_4));
        assert(!gather_flow(bb, ENTRY_PC, desc, word, &save) && !save);
        instr_set_dst(store, 0, dst);
        if (mode) {
            /* An unrelated table indexed by the same key cannot
             * establish the dependency for the first sample. */
            instr_t *extra = instr_get_prev(store);
            instr_set_dst(store, 0, opnd_create_base_disp(DR_REG_RCX, DR_REG_RAX, 4, 0, OPSZ_4));
            assert(!gather_flow(bb, ENTRY_PC, desc, word, &save) && !save);
            instr_set_dst(store, 0, dst);
            instr_set_dst(extra, 0, b);
            assert(!gather_flow(bb, ENTRY_PC, desc, word, &save) && !save);
            instr_set_dst(extra, 0, a);
        }
        if (indexed) {
            instr_t *clobber = INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_R13D));
            instrlist_preinsert(bb, back, clobber);
            assert(!gather_flow(bb, ENTRY_PC, desc, word, &save) && !save);
            instrlist_remove(bb, clobber);
            instr_destroy(ctx, clobber);
            opnd_t other = opnd_create_base_disp(DR_REG_R13, DR_REG_R12, 2, 0, OPSZ_4);
            instr_set_src(first, 0, other);
            uint32_t wrong_desc = (desc & ~ACT_ADDRESS_MASK) | activity_address(other);
            uint32_t wrong_word = (word & 255) | (0x509u << 8);
            assert(!gather_flow(bb, ENTRY_PC, wrong_desc, wrong_word, &save) && !save);
            /* A changed cursor cannot double as the fixed base.
             * Keep both tags exact so this reaches the alias check. */
            other = opnd_create_base_disp(DR_REG_R13, DR_REG_R13, 4, 0, OPSZ_4);
            instr_set_src(first, 0, other);
            wrong_desc = (desc & ~ACT_ADDRESS_MASK) | activity_address(other);
            wrong_word = (word & 255) | (0x929u << 8);
            assert(!gather_flow(bb, ENTRY_PC, wrong_desc, wrong_word, &save) && !save);
            instr_set_src(first, 0, src);
        }
        instr_t *loop = INSTR_CREATE_loop(ctx, opnd_create_pc(ENTRY_PC));
        instrlist_replace(bb, back, loop);
        assert(!gather_flow(bb, ENTRY_PC, desc, word, &save) && !save);
        instrlist_replace(bb, loop, back);
        instr_destroy(ctx, loop);
        instr_t *bad[] = {INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_AL)),
                          INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_ESI)),
                          INSTR_CREATE_label(ctx)};
        for (int i = 0; i < 3; ++i) {
            if (i == 2)
                instrlist_meta_preinsert(bb, gather, bad[i]);
            else
                instrlist_preinsert(bb, i ? back : gather, bad[i]);
            assert(!gather_flow(bb, ENTRY_PC, desc, word, &save) && !save);
            instrlist_remove(bb, bad[i]);
            instr_destroy(ctx, bad[i]);
        }
        check_gather_capture(ctx, bb, n, gather);
        instrlist_clear_and_destroy(ctx, bb);

        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .instructions = 32};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        activity_state_t *s = &d.activity;
        slots[RAW_TLS_FLOW] = (uint64_t)flow << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
        reg_t *top = (reg_t *)d.boundary_stack_top;
        top[-14] = 8192; /* R13 */
        top[-13] = 8;    /* R12 */
        reg_t *position = &top[indexed ? -13 : -14];
        top[-5] = 4096;  /* RSI */
        reg_t indices[] = {0, 1048576, 32, 1048576};
        uint64_t delay = 0;
        for (unsigned pass = 0; pass < 4; ++pass) {
            observe_activity(&d, desc, ENTRY_PC, true, n);
            assert(s->stream_word == word && s->paired.pending == flow);
            slots[RAW_TLS_SECOND_INDEX] = indices[pass];
            top[-2] = 31; /* the current RAX no longer holds the index */
            *position += mode == 2 ? 2 * step : step;
            d.instructions += n;
            observe_activity(&d, desc, ENTRY_PC, false, n);
            assert(!s->paired.pending && s->sum.addresses == pass + 1);
            if (mode != 2)
                assert(s->paired.first == 4096 + slots[RAW_TLS_SECOND_INDEX] * 4);
            if (mode != 2 && pass == 1)
                delay += load_charge(128, n);
            assert(s->sum.load_delay_x4 == delay);
        }
        observe_activity(&d, desc, ENTRY_PC, true, n);
        assert(s->paired.pending == flow);
        slots[RAW_TLS_SECOND_INDEX] = 2097152;
        *position += step;
        d.instructions += n;
        observe_activity(&d, desc, ENTRY_PC + 1, false, n);
        assert(!s->paired.pc && !s->paired.pending && s->sum.load_delay_x4 == delay);
        observe_activity(&d, desc, ENTRY_PC, true, n);
        assert(s->paired.pending == flow);
        clear_pending_samples(&d);
        assert(!s->paired.pc && !s->paired.pending);
        observe_activity(&d, desc, ENTRY_PC, true, n);
        slots[RAW_TLS_SECOND_INDEX] = 3145728;
        *position -= step;
        d.instructions += n;
        observe_activity(&d, desc, ENTRY_PC, false, n);
        assert(s->paired.first == 4096 + 3145728 * 4 && s->sum.load_delay_x4 == delay);
    }
}

/* The second array converges on the first. Its selected line can
 * still be new even when both addresses are less than 64 bytes apart. */
static void check_tested_delay(byte *routine) {
    enum { FIRST, SECOND, SAME_LINE, PAGE_HIT, CHANGED, OTHER_SITE, HOT_LINE,
           PERIODIC, STALE, NEW_SITE, COLD, OVERLAP, INTERRUPT, REPLAY };
    for (int mode = FIRST; mode <= REPLAY; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .instructions = 16};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        activity_state_t *s = &d.activity;
        reg_t *top = (reg_t *)d.boundary_stack_top;
        uint32_t x = activity_address(OPND_CREATE_MEM64(DR_REG_RAX, 0)) >> ACT_BASE;
        uint32_t y = activity_address(OPND_CREATE_MEM64(DR_REG_RDX, 0)) >> ACT_BASE;
        uint32_t flow = TESTED_PAIR | x | (y << PAIRED_SECOND) | (mode == FIRST ? 0 : TESTED_SECOND);
        uint64_t a = mode == SAME_LINE ? 0x2010 : mode >= COLD ? 0x1000 : 0x1ff0;
        uint64_t b = 0x2000;
        top[-2] = a;
        top[-4] = b;
        s->sum.blocks = mode == STALE ? 9 : 8;
        s->paired = (paired_update_t){.pc = mode == NEW_SITE ? ENTRY_PC + 2 : ENTRY_PC,
            .first = a, .second = b + 4194304, .previous = flow, .pending = flow,
            .count = 16, .far = mode == OVERLAP ? 2 : 0};
        s->pending = ENTRY_PC;
        s->periodic_pending = mode == PERIODIC;
        if (mode == PAGE_HIT || mode == CHANGED || mode == OTHER_SITE) {
            assert(insert_region(tables.tested_pages, LINK_SETS, b + 512));
            tables.history[branch_slot(ENTRY_PC)] = (branch_slot_t){
                .from = mode == OTHER_SITE ? ENTRY_PC + 1 : ENTRY_PC,
                .to = mode == PAGE_HIT ? ENTRY_PC + 5 : ENTRY_PC + 7};
        }
        if (mode == HOT_LINE || mode == SAME_LINE)
            assert(touch_tag(tables.paired_lines, LINK_SETS, (b >> 6) + 1, false, NULL));
        if (mode == INTERRUPT)
            clear_pending_samples(&d);
        if (mode == REPLAY)
            d.restart_pc = ENTRY_PC;
        observe_activity(&d, 16, ENTRY_PC + 5, false, 16);
        unsigned expected = mode == SECOND || mode == COLD || mode == OVERLAP ? 128 :
                            mode == CHANGED ? 16 : 0;
        assert(!s->paired.pending && s->sum.load_delay_x4 == expected);
        d.restart_pc = NULL;
        observe_activity(&d, 16, ENTRY_PC + 7, false, 16);
        assert(s->sum.load_delay_x4 == expected);
    }
}

/* Lose one component only after the last store. Changing an address
 * before either store must still reject the entire sample. */
static void check_saved_update_flow(void *ctx) {
    enum { SINGLE, INDEX, BASE, REVERSE, REVERSE_LIVE, PARTIAL_REUSE, WIDE,
           BEFORE_STORE, BETWEEN_FIELDS, CHANGED_BOTH, NO_DEFINITION, FORWARD,
           GAP, MIXED_WIDTH, OTHER_BASE, OTHER_SCALE, TWO_OFFSETS, ALIAS, WRONG_LOAD,
           SINGLE_OFFSET, WRONG_REGISTER, LOCKED, REUSED_BEFORE_LOAD };
    for (int mode = SINGLE; mode <= REUSED_BEFORE_LOAD; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        bool single = mode == SINGLE || mode == SINGLE_OFFSET;
        bool reverse = mode == REVERSE || mode == REVERSE_LIVE;
        reg_id_t target = mode == BASE ? DR_REG_R13 : DR_REG_RCX;
        reg_id_t base = mode == ALIAS ? DR_REG_RCX : DR_REG_R13;
        opnd_size_t width = mode == WIDE ? OPSZ_8 : OPSZ_4;
        opnd_size_t second = mode == MIXED_WIDTH ? OPSZ_8 : width;
        opnd_t a = opnd_create_reg(reg_resize_to_opsz(DR_REG_RAX, width));
        opnd_t b = opnd_create_reg(reg_resize_to_opsz(DR_REG_RDX, second));
        opnd_t x = opnd_create_base_disp(base, DR_REG_RCX, 8,
            mode == TWO_OFFSETS || mode == SINGLE_OFFSET ? 8 : 0, width);
        opnd_t y = opnd_create_base_disp(mode == OTHER_BASE ? DR_REG_R14 : base,
            DR_REG_RCX, mode == OTHER_SCALE ? 4 : 8, mode == WIDE || mode == GAP ? 8 : 4, second);
        if (mode != NO_DEFINITION)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(
                mode == WRONG_REGISTER ? DR_REG_RDI : target)));
        if (reverse)
            instrlist_append(bb, INSTR_CREATE_add(ctx, b, y));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, a, mode == WRONG_LOAD ? y : x));
        if (mode == BEFORE_STORE)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_CL)));
        if (reverse)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, y, b));
        instr_t *store = INSTR_CREATE_mov_st(ctx, x, a);
        instrlist_append(bb, store);
        if (!single && !reverse) {
            if (mode == BETWEEN_FIELDS)
                instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_CX)));
            if (mode == REUSED_BEFORE_LOAD)
                instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_R13D)));
            instrlist_append(bb, INSTR_CREATE_add(ctx, b, y));
            store = INSTR_CREATE_mov_st(ctx, y, b);
            instrlist_append(bb, store);
        }
        if (mode == LOCKED)
            instr_set_prefix_flag(store, PREFIX_LOCK);
        if (mode != REVERSE_LIVE)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(
                mode == PARTIAL_REUSE ? DR_REG_CL : target)));
        if (mode == CHANGED_BOTH)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(base)));
        opnd_t to = opnd_create_pc(mode == FORWARD ? ENTRY_PC + 1 : ENTRY_PC);
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, to));
        int n = 0;
        for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next_app(in))
            ++n;
        instr_t *save = NULL;
        uint32_t code = activity_address(x) >> ACT_BASE;
        uint32_t live = mode == REVERSE_LIVE ? PAIRED_UPDATE | code | (code << PAIRED_SECOND) : 0;
        assert(paired_update_flow(bb, n, ENTRY_PC, NULL) == live);
        uint32_t expected = mode <= WIDE && !live ?
            SAVED_UPDATE | code | (mode == BASE ? 0 : SAVED_INDEX) : live;
        assert(paired_update_flow(bb, n, ENTRY_PC, &save) == expected);
        assert(save == (mode <= WIDE && !live ? store : NULL));
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_paired_update_flow(void *ctx) {
    enum { PACKED, SPLIT, COMPUTED, EXTRA_LOAD, SUB_READ, ADD_WRITE, BOTH, LOGIC, CARRY, MAX_LENGTH,
           DUPLICATE, OFFSET, STACK, NO_BASE, NARROW, WRONG_WIDTH, WRONG_DISP, LATE_LOAD, LOST_BASE,
           PARTIAL, LOCKED, THIRD, JUMP, RMW_ONLY, RMW_LOCK, RMW_IMM, RMW_LOST, RMW_PARTIAL, RMW_ALIAS };
    for (int mode = PACKED; mode <= RMW_ALIAS; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_size_t width = mode == NARROW ? OPSZ_2 : mode == SPLIT ? OPSZ_4 : OPSZ_8;
        opnd_t a = opnd_create_reg(reg_resize_to_opsz(DR_REG_RAX, width));
        opnd_t b = opnd_create_reg(reg_resize_to_opsz(DR_REG_RDX, width));
        reg_id_t base = mode == STACK ? DR_REG_RSP : mode == NO_BASE ? DR_REG_NULL : DR_REG_R13;
        int scale = mode == SPLIT ? 4 : 8;
        opnd_t first = opnd_create_base_disp(base, DR_REG_RCX, scale, mode == OFFSET ? 8 : 0, width);
        opnd_t second = opnd_create_base_disp(DR_REG_R14, DR_REG_RCX, scale, 0, width);
        if (mode == PACKED) {
            first = OPND_CREATE_MEM64(base, 0);
            second = OPND_CREATE_MEM64(base, 8);
        } else if (mode == DUPLICATE)
            second = first;
        if (mode == COMPUTED)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_ECX)));
        if (mode == EXTRA_LOAD)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, a, OPND_CREATE_MEM64(DR_REG_RSI, 0)));
        /* Reverse the loads so the first store must select the reported address. */
        opnd_t dst = mode == LOST_BASE ? opnd_create_reg(DR_REG_R14) : b;
        if (mode == LOGIC)
            instrlist_append(bb, INSTR_CREATE_xor(ctx, dst, second));
        else if (mode != LATE_LOAD)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, dst, second));
        opnd_t src = mode == RMW_ALIAS ? second : first;
        if (mode == WRONG_WIDTH)
            opnd_set_size(&src, OPSZ_4);
        if (mode == WRONG_DISP)
            opnd_set_disp(&src, 8);
        dst = mode == WRONG_WIDTH ? opnd_create_reg(DR_REG_EAX) :
              mode == RMW_LOST ? opnd_create_reg(base) : a;
        /* A read-modify-write cannot supply its own preceding read.
         * Keep the block at five instructions even when omitting it. */
        if (mode == RMW_ONLY)
            instrlist_append(bb, INSTR_CREATE_nop(ctx));
        else if (mode == SUB_READ || mode == BOTH || mode >= RMW_LOCK)
            instrlist_append(bb, INSTR_CREATE_sub(ctx, dst, src));
        else if (mode == LOGIC)
            instrlist_append(bb, INSTR_CREATE_and(ctx, dst, src));
        else if (mode == CARRY)
            instrlist_append(bb, INSTR_CREATE_adc(ctx, dst, src));
        else
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, dst, src));
        if (mode == RMW_PARTIAL)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_R13W)));
        instr_t *store;
        if (mode == ADD_WRITE || mode == BOTH || mode >= RMW_ONLY)
            store = INSTR_CREATE_add(ctx, first, mode == RMW_IMM ? OPND_CREATE_INT8(1) : a);
        else if (mode == LOGIC)
            store = INSTR_CREATE_or(ctx, first, a);
        else if (mode == CARRY)
            store = INSTR_CREATE_sbb(ctx, first, a);
        else
            store = INSTR_CREATE_mov_st(ctx, first, a);
        if (mode == LOCKED || mode == RMW_LOCK)
            instr_set_prefix_flag(store, PREFIX_LOCK);
        instrlist_append(bb, store);
        instrlist_append(bb, mode == BOTH ? INSTR_CREATE_sub(ctx, second, b) :
                                           INSTR_CREATE_mov_st(ctx, second, b));
        if (mode == LATE_LOAD)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, b, second));
        if (mode == PARTIAL)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_CL)));
        if (mode == THIRD)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, OPND_CREATE_MEM64(DR_REG_RSI, 0), a));
        int n = 1;
        for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next_app(in))
            ++n;
        while (mode == MAX_LENGTH && n < 48) {
            instrlist_append(bb, INSTR_CREATE_nop(ctx));
            ++n;
        }
        opnd_t to = opnd_create_pc(mode == SPLIT ? ENTRY_PC + 32 : ENTRY_PC);
        instrlist_append(bb, mode == JUMP ? INSTR_CREATE_jmp(ctx, to) : INSTR_CREATE_jcc(ctx, OP_jne, to));
        uint32_t expected = mode <= MAX_LENGTH ? PAIRED_UPDATE | (activity_address(first) >> ACT_BASE) |
            ((activity_address(second) >> ACT_BASE) << PAIRED_SECOND) : 0;
        assert(paired_update_flow(bb, n, ENTRY_PC, NULL) == expected);
        assert(!paired_update_flow(bb, n, NULL, NULL) && !paired_update_flow(bb, 4, ENTRY_PC, NULL) &&
               !paired_update_flow(bb, 49, ENTRY_PC, NULL));
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_indexed_updates(void *ctx, byte *routine) {
    uint32_t tag = 0, update = 0;
    enum { MATCH, IN_PLACE, ADDRESS, WIDE, HIGH_KEY, SPILLED_KEY, TWICE, EIGHT, MAX_SHORT, LONG, LOCKED,
           DIFFERENT_DISP, DIFFERENT_REG, LOST_KEY, UPDATED_BASE, REPLACE, COPY, SUBWORD,
           INDEPENDENT_FLAGS, DEPENDENT_FLAGS, NON_LOOP, META };
    for (int mode = MATCH; mode <= META; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t eax = opnd_create_reg(DR_REG_EAX), rax = opnd_create_reg(DR_REG_RAX);
        opnd_t rsi = opnd_create_reg(DR_REG_RSI);
        opnd_t data = opnd_create_reg(mode == SUBWORD ? DR_REG_DX :
                                      mode == WIDE ? DR_REG_RDX : DR_REG_EDX);
        opnd_size_t size = mode == SUBWORD ? OPSZ_2 : mode == WIDE ? OPSZ_8 : OPSZ_4;
        reg_id_t key = mode == HIGH_KEY ? DR_REG_R15 : mode == SPILLED_KEY ? DR_REG_RCX : DR_REG_RAX;
        opnd_t index = opnd_create_reg(reg_resize_to_opsz(key, OPSZ_4));
        int scale = mode == TWICE ? 2 : mode == EIGHT ? 8 : 4;
        opnd_t src = opnd_create_base_disp(DR_REG_R10, key, scale, 8, size);
        opnd_t dst = opnd_create_base_disp(DR_REG_R11, mode == DIFFERENT_REG ? DR_REG_R9 : key,
                                           scale, mode == DIFFERENT_DISP ? 4 : 8, size);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, index, OPND_CREATE_MEM32(DR_REG_RSI, 0)));
        if (mode == ADDRESS) {
            instrlist_append(bb, INSTR_CREATE_lea(ctx, rax,
                opnd_create_base_disp(DR_REG_R10, DR_REG_RAX, 4, 8, OPSZ_lea)));
            src = dst = OPND_CREATE_MEM32(DR_REG_RAX, 0);
        }
        if (mode == IN_PLACE || mode == LOCKED) {
            instr_t *op = INSTR_CREATE_inc(ctx, src);
            if (mode == LOCKED)
                instr_set_prefix_flag(op, PREFIX_LOCK);
            instrlist_append(bb, op);
        } else {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, data, src));
            if (mode != COPY)
                instrlist_append(bb, INSTR_CREATE_inc(ctx, data));
            if (mode == INDEPENDENT_FLAGS || mode == DEPENDENT_FLAGS) {
                opnd_t out = opnd_create_reg(DR_REG_EDI);
                if (mode == INDEPENDENT_FLAGS)
                    instrlist_append(bb, INSTR_CREATE_xor(ctx, out, out));
                instrlist_append(bb, INSTR_CREATE_cmovcc(ctx, OP_cmovnz, out, data));
                data = out;
            }
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, dst, mode == REPLACE ? eax : data));
        }
        if (mode == LOST_KEY || mode == UPDATED_BASE)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, mode == LOST_KEY ? eax : opnd_create_reg(DR_REG_R11)));
        if (mode == META)
            instrlist_meta_append(bb, INSTR_CREATE_label(ctx));
        instrlist_append(bb, INSTR_CREATE_add(ctx, rsi, OPND_CREATE_INT8(4)));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, rsi, opnd_create_reg(DR_REG_R9)));
        unsigned n = 1;
        for (instr_t *p = instrlist_first_app(bb); p; p = instr_get_next_app(p))
            ++n;
        if (mode == MAX_SHORT || mode == LONG)
            while (n < 23u + (mode == LONG)) {
                instrlist_append(bb, INSTR_CREATE_nop(ctx));
                ++n;
            }
        opnd_t target = opnd_create_pc(ENTRY_PC + (mode == NON_LOOP ? 32 : 0));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, target));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
        bool enabled = mode <= MAX_SHORT;
        assert(is_indexed_update(word, n) == enabled);
        if (enabled) {
            assert((word >> 28) == (unsigned)(key - DR_REG_RAX) && (word & ACT_FIRST_STREAM));
            assert((1 << ((word >> 1) & 3)) == (mode == ADDRESS ? 1 : scale));
            assert(((word >> ACT_BASE) & 15) == (mode == ADDRESS ? STREAM_NULL : 10));
            assert(((word >> ACT_INDEX) & 15) ==
                   (mode == ADDRESS ? STREAM_NULL : mode == IN_PLACE ? 10 : 11));
            assert(((desc >> ACT_INDIRECT) & 3) == 1);
        }
        if (mode == MATCH) {
            tag = desc;
            update = word;
        }
        activity_tag(ctx, bb, n, ENTRY_PC, false, &word);
        assert(word == 2);
        instrlist_clear_and_destroy(ctx, bb);
    }
    assert(!is_indexed_update(65, 65));
    for (unsigned code = 0; code < 256; ++code)
        assert(is_indexed_update(code, 23) == (code >= 65 && code <= 71 && (code & 1)));
    /* At seven instructions one entry and both reads cost 91. The
     * sixth consecutive match adds round(128 * (24 - 7) / 7) = 311. */
    enum { HIT, WRAPPED, DISTINCT, DISJOINT, CHANGED, EXIT, BREAK, NEW_PC, NEW_SIZE, TIMEOUT, NEW_WORD, REPLAY };
    for (unsigned mode = HIT; mode <= REPLAY; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        reg_t *stack = (reg_t *)d.boundary_stack_top;
        stack[-9] = 4096;  /* R10 */
        stack[-10] = 4096 + (mode == DISJOINT);  /* R11 */
        stack[-2] = 7;  /* RAX */
        unsigned total = 0;
        for (unsigned i = 0; i < 7; ++i) {
            bool last = i >= 5;
            app_pc pc = ENTRY_PC + (last && mode == NEW_PC ? 32 : 0);
            unsigned n = 7 + (last && mode == NEW_SIZE);
            uint32_t desc = tag + (n - 7);
            uint32_t word = update ^ (last && mode == NEW_WORD ? (1u << ACT_INDEX) : 0);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            if (i == 5 && mode == REPLAY) {
                restoring = &d;
                code_replay(ctx, DR_DURANTE_REPLAY_ENTRY, NULL, ENTRY_PC);
                restoring = NULL;
            }
            if (i == 5)
                d.activity.sum.blocks += 7 + (mode == TIMEOUT);
            d.locality.phase = 1;
            observe_activity(&d, desc, pc, true, n);
            total += (128 * 5 + n / 2) / n;
            assert(d.activity.sum.pressure_x128 == total);
            ++stack[-5];  /* RSI */
            if (mode == CHANGED || (i == 4 && mode == BREAK))
                ++stack[-2];
            /* A four-byte stride discards the high two bits only. */
            if (mode == WRAPPED || mode == DISTINCT)
                stack[-2] ^= UINT64_C(1) << (mode == WRAPPED ? 62 : 61);
            observe_activity(&d, desc, pc + (i == 4 && mode == EXIT ? 16 : 0), false, n);
            if (last && (mode == HIT || mode == WRAPPED))
                total += 311;
            assert(d.activity.sum.pressure_x128 == total && !d.activity.second_unseen);
        }
        assert(d.activity.sum.addresses == 7 && !d.activity.stream_step[1]);
    }
}

static void check_update_samples(void *ctx, byte *routine) {
    uint32_t tag = ACT_TAG | ACT_BRANCH | ((DR_REG_RCX - DR_REG_RAX) << ACT_BASE) |
                   ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX);
    /* One read. At n=8 a nearby update adds (40-8)*128/8 = 512.
     * An exact match adds (56-2-8)*128/8 = 736. Test the pressure cap
     * separately from the issue and recurrence floors. */
    const struct { unsigned n, excess, reads, initial, extra, stationary; } cases[] = {
        {8, 0, 1, 48, 512, 736}, {8, 16, 1, 304, 256, 480}, {8, 32, 1, 560, 0, 224},
        {2, 0, 1, 192, 1856, 1856}, {40, 0, 1, 10, 0, 45}, {54, 0, 1, 7, 0, 0},
        {8, 0, 3, 112, 512, 672}, {16, 0, 8, 136, 192, 192}, {16, 0, 9, 152, 192, 192}
    };
    activity_tables_t tables = {0};
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        unsigned n = cases[i].n;
        uint32_t desc = tag | n | (cases[i].excess << ACT_EXCESS);
        for (int delta = -65; delta <= 65; ++delta) {
            thread_data_t d = {.activity.tables = &tables};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_SIMD_UPDATE | cases[i].reads) << 32;
            slots[RAW_TLS_SPILL_RCX] = UINT64_MAX - 16;
            observe_activity(&d, desc, ENTRY_PC, true, n);
            assert(!d.activity.stream_word && d.activity.sum.pressure_x128 == cases[i].initial);
            /* A forced successor never consumes an update. A different
             * regular block can intervene in a multi-block loop. */
            observe_activity(&d, desc, ENTRY_PC, false, n);
            slots[RAW_TLS_BOUNDARY_COUNT] = 0;
            observe_activity(&d, 0, ENTRY_PC + 4, true, 4);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_SIMD_UPDATE | cases[i].reads) << 32;
            slots[RAW_TLS_SPILL_RCX] += delta;
            observe_activity(&d, desc, ENTRY_PC, true, n);
            activity_counts_t s = d.activity.sum;
            unsigned extra = !delta ? cases[i].stationary :
                             delta >= -64 && delta <= 64 ? cases[i].extra : 0;
            assert(s.pressure_x128 == 2 * cases[i].initial + 32 + extra);
            assert(s.blocks == 3 && s.addresses == 2);
            observe_activity(&d, desc, ENTRY_PC + 8, true, n);
            assert(d.activity.sum.pressure_x128 == s.pressure_x128 + cases[i].initial);
            restoring = &d;
            code_replay(ctx, DR_DURANTE_REPLAY_ENTRY, NULL, ENTRY_PC + 8);
            restoring = NULL;
            assert(!d.activity.update.pc && !d.activity.pending && !d.activity.update_wait);
        }
    }
    for (unsigned depth = 1; depth <= 3; ++depth) {
        for (int stationary = 0; stationary < 2; ++stationary) {
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            thread_data_t d = {.activity.tables = &tables};
            tls_slots_for(slots, &d, 0, routine);
            uint32_t word = ACT_SIMD_UPDATE | ((depth - 1) << ACT_SIMD_SHIFT) | 1;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            slots[RAW_TLS_SPILL_RCX] = 1024;
            observe_activity(&d, tag | 8, ENTRY_PC, true, 8);
            observe_activity(&d, 0, ENTRY_PC + 4, false, 2);
            slots[RAW_TLS_SPILL_RCX] += stationary ? 0 : 64;
            observe_activity(&d, tag | 8, ENTRY_PC, true, 8);
            assert(!d.activity.stream_word && d.activity.sum.addresses == 2);
            assert(d.activity.sum.pressure_x128 == 2 * 48 + (stationary ? 736 : 512) +
                   (depth - 1) * 64);
        }
    }
    /* Visit adjacent updates, optionally separated by a short index
     * block. A new sample or a second intervening block cancels a pair. */
    for (unsigned mode = 0; mode < 8; ++mode) {
        memset(&tables, 0, sizeof(tables));
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        uint32_t raw = ACT_SIMD_UPDATE | 1u;
        d.locality.phase = 16;
        for (unsigned j = 0; j < UPDATE_PAIRS; ++j) {
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)raw << 32;
            observe_activity(&d, tag | 8, ENTRY_PC, true, 8);
            assert(d.activity.update_wait == 2);
            if (mode) {
                slots[RAW_TLS_BOUNDARY_COUNT] = 0;
                follow_update(&d, ENTRY_PC + 16, ACT_TAG | ACT_BRANCH | 5, false);
                assert(d.activity.update_wait == 1);
            }
            bool end = j + 1 == UPDATE_PAIRS;
            if (end && mode == 2)
                ++slots[RAW_TLS_SPILL_RCX];
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(raw + (end && mode == 5)) << 32;
            follow_update(&d, ENTRY_PC + 16 * (end && mode == 3), tag | 8, end && mode == 4);
            assert(!d.activity.update_wait);
            if (!end || mode < 2 || mode > 5)
                assert(d.activity.update_run == j + 1 && !d.activity.update_moved);
            else if (mode == 2)
                assert(!d.activity.update_run && d.activity.update_moved);
            else
                assert(!d.activity.update_run && !d.activity.update_moved);
            observe_activity(&d, 0, ENTRY_PC + 8, false, 2);
        }
        if (mode >= 6)
            d.activity.sum.blocks += mode == 6 ? 7 : 8;
        uint64_t initial = d.activity.sum.pressure_x128;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)raw << 32;
        d.locality.phase = 1;
        observe_activity(&d, tag | 8, ENTRY_PC, true, 8);
        unsigned extra = mode == 7 || mode == 2 ? 0 : 736;
        assert(d.activity.sum.pressure_x128 == initial + 48 + extra);
        assert(!d.activity.update_wait && d.activity.update_run ==
               ((mode < 2 || mode == 6) ? UPDATE_PAIRS : 0));
        assert(d.activity.update_moved == (mode == 2));
    }
    /* Two interleaved words can overlap half the path. A third word
     * breaks this history on either a sample or the adjacent visit. */
    for (unsigned probe = 0; probe < 2; ++probe) {
        memset(&tables, 0, sizeof(tables));
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_SIMD_UPDATE | 1) << 32;
        d.locality.phase = 16;
        for (unsigned j = 0; j <= UPDATE_PAIRS + 1; ++j) {
            uint64_t old = d.activity.sum.pressure_x128;
            bool last = j > UPDATE_PAIRS;
            slots[RAW_TLS_SPILL_RCX] = last && !probe ? 384 : 128 * (j % 2);
            observe_activity(&d, tag | 8, ENTRY_PC, true, 8);
            assert(d.activity.sum.pressure_x128 == old + 48 + (j == UPDATE_PAIRS ? 288 : 0));
            slots[RAW_TLS_SPILL_RCX] = j == UPDATE_PAIRS && probe ? 384 : 128 * (1 - j % 2);
            follow_update(&d, ENTRY_PC, tag | 8, false);
            observe_activity(&d, 0, ENTRY_PC + 8, false, 2);
        }
    }
    /* Credit a carried read only on its immediate self-edge. A replay
     * to that very address still breaks the observation. */
    for (unsigned clear = 0; clear < 2; ++clear) {
        memset(&tables, 0, sizeof(tables));
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)ACT_CARRIED_READ << 32;
        uint32_t desc = tag | 8 | (16u << ACT_EXCESS);
        observe_activity(&d, desc, ENTRY_PC, true, 8);
        assert(d.activity.pending == ENTRY_PC && d.activity.carried_pressure == 256);
        assert(d.activity.sum.pressure_x128 == 48 && !d.activity.sum.excess_x4);
        if (clear)
            clear_pending_samples(&d);
        observe_activity(&d, desc, ENTRY_PC, false, 8);
        assert(d.activity.sum.pressure_x128 == (clear ? 48 : 304));
        assert(d.activity.sum.excess_x4 == (clear ? 0 : 16));
    }

    /* After an initial sweep, confirm three regular visits to one
     * destination with a probe of the immediately adjacent iteration.
     * A known pair needs the longer window. */
    for (unsigned mode = 0; mode < 5; ++mode) {
        memset(&tables, 0, sizeof(tables));
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_SIMD_UPDATE | 1) << 32;
        d.locality.phase = 16;
        slots[RAW_TLS_SPILL_RCX] = 0;
        observe_activity(&d, tag | 8, ENTRY_PC, true, 8);
        slots[RAW_TLS_SPILL_RCX] = 128;
        follow_update(&d, ENTRY_PC, tag | 8, false);
        observe_activity(&d, 0, ENTRY_PC + 8, false, 2);
        d.locality.phase = 1;
        if (mode == 3)
            d.activity.update_span = UPDATE_PAIRS;
        if (mode == 4)
            d.activity.update_run = UPDATE_PAIRS;
        for (unsigned j = 0; j <= (mode == 3 ? UPDATE_PAIRS : 3); ++j) {
            slots[RAW_TLS_SPILL_RCX] = mode == 2 && j == 3 ? 0 : 128;
            uint64_t old = d.activity.sum.pressure_x128;
            observe_activity(&d, tag | 8, ENTRY_PC, true, 8);
            bool full = (mode == 0 && j == 3) || j == UPDATE_PAIRS || mode == 4;
            assert(d.activity.sum.pressure_x128 - old == 48 + (full ? 736 : mode == 3 ? 288 : 0));
            assert(d.activity.update_wait == (j == 2 && mode < 3 ? 2 : 0));
            if (d.activity.update_wait) {
                if (mode == 1)
                    slots[RAW_TLS_SPILL_RCX] = 0;
                follow_update(&d, ENTRY_PC, tag | 8, false);
            }
            observe_activity(&d, 0, ENTRY_PC + 8, false, 2);
        }
    }
    /* A changing successor and a stationary update share one cap. */
    {
        memset(&tables, 0, sizeof(tables));
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_SIMD_UPDATE | 1) << 32;
        d.locality.phase = 1;
        tables.member[branch_slot(ENTRY_PC)] = 1;
        tables.circuit[0] = (activity_site_t){ENTRY_PC, tag | 4, ACT_SIMD_UPDATE | 1};
        d.activity.variable_fragment = true;
        observe_activity(&d, tag | 4, ENTRY_PC, true, 4);
        observe_activity(&d, 0, ENTRY_PC + 4, false, 1);
        assert(d.activity.sum.pressure_x128 == 96);
        observe_activity(&d, tag | 4, ENTRY_PC, true, 4);
        assert(d.activity.sum.pressure_x128 == 96 + 1696 && d.activity.successor_pressure == 352);
        observe_activity(&d, 0, ENTRY_PC + 8, false, 1);
        assert(d.activity.sum.pressure_x128 == 96 + PRESSURE_LIMIT);
    }
    /* Bit 20 above the low byte of a long block is part of the count. */
    thread_data_t d = {.activity.tables = &tables};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, 0, routine);
    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)ACT_SIMD_UPDATE << 32;
    observe_activity(&d, 0, ENTRY_PC, true, ACT_SIMD_UPDATE);
    assert(!d.activity.update.pc && !d.activity.stream_word && d.activity.sum.pressure_x128 == 256);
}

static void check_compute_tags(void *ctx, byte *routine) {
    opnd_t eax = opnd_create_reg(DR_REG_EAX), edx = opnd_create_reg(DR_REG_EDX);
    opnd_t ebx = opnd_create_reg(DR_REG_EBX), esi = opnd_create_reg(DR_REG_ESI);
    opnd_t target = opnd_create_pc(ENTRY_PC + 64);
    enum { LIVE_IN, NEW_VALUE, QUOTIENT, COPY, CLOBBER, PARTIAL, NOT_FLAGS,
           BYTE_DIV, READ, META, BOTH, MULTIPLY, PAIR };
    for (int mode = LIVE_IN; mode <= PAIR; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        instrlist_append(bb, mode == NEW_VALUE ? INSTR_CREATE_mov_ld(ctx, eax, ebx)
                                               : INSTR_CREATE_nop(ctx));
        if (mode == MULTIPLY || mode == PAIR)
            instrlist_append(bb, INSTR_CREATE_imul(ctx, esi, ebx));
        else if (mode == BYTE_DIV)
            instrlist_append(bb, INSTR_CREATE_div_1(ctx, opnd_create_reg(DR_REG_BL)));
        else if (mode == READ)
            instrlist_append(bb, INSTR_CREATE_div_4(ctx, OPND_CREATE_MEM32(DR_REG_RCX, 0)));
        else
            instrlist_append(bb, INSTR_CREATE_idiv_4(ctx, ebx));
        if (mode == META)
            instrlist_meta_preinsert(bb, instrlist_last(bb), INSTR_CREATE_nop(ctx));
        instrlist_append(bb, mode == BOTH || mode == PAIR ? INSTR_CREATE_bsf(ctx, esi, ebx)
                                                          : INSTR_CREATE_nop(ctx));
        if (mode == COPY)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, esi, edx));
        else if (mode == CLOBBER)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx, esi));
        else if (mode == PARTIAL)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_DL),
                                                     opnd_create_reg(DR_REG_BL)));
        else if (mode == BOTH)
            instrlist_append(bb, INSTR_CREATE_imul(ctx, esi, ebx));
        else
            instrlist_append(bb, INSTR_CREATE_nop(ctx));
        opnd_t reg = mode == COPY ? esi : mode == QUOTIENT ? eax : edx;
        instrlist_append(bb, INSTR_CREATE_test(ctx, reg, reg));
        instrlist_append(bb, mode == NOT_FLAGS ? INSTR_CREATE_jecxz(ctx, target)
                                               : INSTR_CREATE_jcc(ctx, OP_jne, target));
        uint32_t word;
        activity_tag(ctx, bb, 6, ENTRY_PC, false, &word);
        assert(word == (mode == READ));
        uint32_t desc = activity_tag(ctx, bb, 6, ENTRY_PC, true, &word);
        unsigned extra = mode == PAIR ? 171 : mode == NEW_VALUE ? 214 :
                         (mode == LIVE_IN || mode == QUOTIENT || mode == COPY || mode == BOTH)
                         ? 427 : 0;
        assert(path_reads(word, desc) ==
               (extra ? (ACT_COMPUTE | (extra << ACT_BASE)) : (unsigned)(mode == READ)));
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        observe_activity(&d, desc, ENTRY_PC, true, 6);
        assert(!d.activity.stream_word && !d.activity.exit_word);
        assert(d.activity.sum.pressure_x128 == (mode == READ ? 64 : 21) + extra);
        if (mode == PAIR || mode == LIVE_IN) {
            for (int n = 7; n <= 256; ++n) {
                instrlist_prepend(bb, INSTR_CREATE_nop(ctx));
                uint32_t tag = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
                if (n == 256)
                    assert(tag == 256 && !word);
                else if (mode == LIVE_IN && n >= 12)
                    assert(!word);
                else {
                    unsigned cost = mode == PAIR ? (1024 + n/2) / n : (5120 + n/2) / n - 426;
                    assert(word == (ACT_COMPUTE | (cost << ACT_BASE)));
                }
            }
        }
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* The raw excess crosses 127 at 16 instructions. The pressure for
 * the issue slots must survive the change of encoding, including
 * when the second window carries just one remaining quarter cycle. */
static void check_integer_issue(void *ctx, byte *routine) {
    opnd_t a = opnd_create_reg(DR_REG_RAX), b = opnd_create_reg(DR_REG_RBX);
    opnd_t x = opnd_create_reg(DR_REG_RCX);
    for (unsigned n = 15; n <= 18; ++n) {
        instrlist_t *bb = instrlist_create(ctx);
        for (unsigned i = 0; i < 12; ++i)
            instrlist_append(bb, INSTR_CREATE_imul(ctx, a, b));
        for (unsigned i = 14; i < n; ++i)
            instrlist_append(bb, INSTR_CREATE_nop(ctx));
        instrlist_append(bb, INSTR_CREATE_dec(ctx, x));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        uint32_t word;
        uint32_t tag = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
        instrlist_clear_and_destroy(ctx, bb);
        unsigned excess = 144 - n;
        unsigned issue = 88 - (128 + n/2) / n;
        uint32_t expected = excess > 127 ? ACT_LONG_ALU | ((excess - 127) << ACT_BASE)
                                        : ACT_COMPUTE | (issue << ACT_BASE);
        assert(word == expected && !recovered_index(word, tag));
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .instructions = n};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        for (unsigned offset = 0; offset <= 4; offset += 4) {
            d.locality.next = offset;
            observe_activity(&d, tag, ENTRY_PC, true, n);
        }
        assert(d.activity.sum.excess_x4 == excess);
        assert(d.activity.sum.pressure_x128 == 2 * (((1 + excess) * 128 + n/2) / n + issue));
        assert(!d.activity.sum.addresses);
    }
    /* Only a base-only LEA to another full register transfers
     * the value. All other forms pay the ordinary latency. */
    for (int mode = 0; mode <= 5; ++mode) {
        opnd_t dst = mode == 0 ? a : mode == 1 ? opnd_create_reg(DR_REG_EAX) :
                     mode == 2 ? b : mode == 3 ? opnd_create_reg(DR_REG_AX) : a;
        reg_id_t idx = mode == 4 ? DR_REG_RCX : DR_REG_NULL;
        opnd_t src = opnd_create_base_disp(DR_REG_RBX, idx, mode == 4, mode == 5, OPSZ_lea);
        instr_t *lea = INSTR_CREATE_lea(ctx, dst, src);
        assert(durante_register_copy(lea) == (mode < 2));
        instr_destroy(ctx, lea);
    }
}

static void check_loop_copies(void *ctx) {
    /* MOV (1), IMUL (3), ADD (1). Independent copies consume the
     * same allowance as the ones on the recurrence. */
    enum { COPY32, COPY64, TWO, UNRELATED, SELF, BYTE_COPY, WORD_COPY, LOAD, PREFIX,
           ELEVEN, TWELVE, TWO_LONG, THIRD, FOURTH, FIFTEEN, SIXTEEN };
    for (int mode = COPY32; mode <= SIXTEEN; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t a = opnd_create_reg(mode == COPY32 ? DR_REG_EAX : DR_REG_RAX);
        opnd_t b = opnd_create_reg(mode == COPY32 ? DR_REG_EBX : DR_REG_RBX);
        opnd_t c = opnd_create_reg(mode == COPY32 ? DR_REG_ECX : DR_REG_RCX);
        bool two = mode == TWO || mode == TWO_LONG;
        unsigned before = mode >= FOURTH ? 3 : mode == THIRD ? 2 : two || mode == UNRELATED;
        for (unsigned i = 0; i < before; ++i)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RDX), a));
        if (mode == PREFIX) {
            /* Ineligible copies must leave the rename available. */
            opnd_t d = opnd_create_reg(DR_REG_RDX);
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, d, OPND_CREATE_MEMPTR(DR_REG_RSI, 0)));
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, d, d));
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_DL), opnd_create_reg(DR_REG_CL)));
        }
        if (mode == COPY32)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, b, a));
        else if (mode == BYTE_COPY || mode == WORD_COPY)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(mode == BYTE_COPY ? DR_REG_BL : DR_REG_BX),
                                                     opnd_create_reg(mode == BYTE_COPY ? DR_REG_AL : DR_REG_AX)));
        else {
            if (mode == SELF)
                b = a;
            opnd_t src = two ? opnd_create_reg(DR_REG_RDX) :
                         mode == LOAD ? OPND_CREATE_MEMPTR(DR_REG_RAX, 0) : a;
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, b, src));
        }
        instrlist_append(bb, INSTR_CREATE_imul(ctx, b, c));
        instrlist_append(bb, INSTR_CREATE_add(ctx, a, b));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        unsigned n = mode == PREFIX ? 7 : 4 + before;
        if (mode >= ELEVEN) {
            unsigned size = mode == ELEVEN ? 11 : mode == FIFTEEN ? 15 : mode == SIXTEEN ? 16 : 12;
            while (n < size) {
                instrlist_prepend(bb, INSTR_CREATE_nop(ctx));
                ++n;
            }
        }
        unsigned legacy = mode == LOAD ? 9 : two ? 6 : 5;
        assert(durante_latency_bound_x16(ctx, ENTRY_PC, bb, n) == 16 * legacy);
        unsigned renamed = mode == TWO_LONG ? 2 :
                           mode == COPY32 || mode == COPY64 || mode == TWO || mode == PREFIX ||
                           mode == ELEVEN || mode == TWELVE || mode == THIRD || mode == SIXTEEN;
        unsigned cycles = legacy - renamed;
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
        assert(((desc >> ACT_EXCESS) & 127) == 4 * cycles - n);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_computed_vectors(void *ctx, byte *routine) {
    enum { SURVIVES, KILLED, LOW_BYTE, BASE, ALIAS, STACK, EMULATED, DWORD, QWORD, DIRECT, BOTH_READS };
    for (int mode = SURVIVES; mode <= BOTH_READS; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t index = opnd_create_reg(DR_REG_RCX);
        reg_id_t base = mode == ALIAS ? DR_REG_RCX : mode == STACK ? DR_REG_RSP : DR_REG_RDX;
        opnd_size_t size = mode == DWORD ? OPSZ_4 : mode == QWORD ? OPSZ_8 : OPSZ_16;
        opnd_t src = opnd_create_base_disp(base, DR_REG_RCX, 4, 32, size);
        if (mode == BOTH_READS)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_EAX),
                                                     OPND_CREATE_MEM32(DR_REG_RBX, 0)));
        if (mode != DIRECT)
            instrlist_append(bb, INSTR_CREATE_and(ctx, index, OPND_CREATE_INT32(0xffff)));
        if (mode == EMULATED)
            instrlist_meta_append(bb, INSTR_CREATE_label(ctx));
        opnd_t xmm = opnd_create_reg(DR_REG_XMM1);
        instr_t *read = mode == DWORD ? INSTR_CREATE_movd(ctx, xmm, src) :
                        mode == QWORD ? INSTR_CREATE_movq(ctx, xmm, src) :
                        INSTR_CREATE_movdqu(ctx, xmm, src);
        instrlist_append(bb, read);
        reg_id_t dst = mode == SURVIVES ? DR_REG_EAX : mode == BASE ? DR_REG_EDX :
                       mode == LOW_BYTE ? DR_REG_CL : DR_REG_ECX;
        instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(dst)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + 64)));
        int n = 4 + (mode == BOTH_READS) - (mode == DIRECT);
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        instr_t *save = NULL;
        uint32_t word;
        uint32_t desc = activity_tag_impl(ctx, bb, n, ENTRY_PC, true, &word, &save);
        bool vector = mode <= LOW_BYTE;
        bool spill = mode == KILLED || mode == LOW_BYTE;
        assert((word & 255) == (unsigned)(1 + (mode == BOTH_READS)));
        assert(((desc & ACT_ADDRESS_MASK) != ACT_NO_ADDRESS) == (mode >= DIRECT));
        assert(!!(word & ACT_SAVED_INDEX) == spill);
        assert(save == (spill ? read : NULL));
        if (mode == BOTH_READS)
            assert(word == (ACT_TARGET | ((512u + 64u) << ACT_BASE) | 2u));
        if (!vector) {
            assert(!(path_reads(word, desc) & (ACT_LOOKUP | ACT_COMPUTE)));
            instrlist_clear_and_destroy(ctx, bb);
            continue;
        }
        assert(word == (ACT_LOOKUP | ACT_COMPUTE | activity_address(src) |
                        (spill ? ACT_SAVED_INDEX : 0) | 1u));
        uint32_t without_copy;
        activity_tag(ctx, bb, n, ENTRY_PC, true, &without_copy);
        assert(path_reads(without_copy, desc) == (spill ? 1 : word));
        instr_t *prev = instr_get_prev(read);
        insert_flat_live_charge(ctx, bb, instrlist_first_app(bb), n, ENTRY_PC, true);
        instr_t *copy = instr_get_prev(read);
        if (spill) {
            assert(instr_get_prev(copy) == prev && !instr_is_app(copy));
            assert(is_raw_slot(instr_get_dst(copy, 0), RAW_TLS_SECOND_INDEX));
            assert(is_reg(instr_get_src(copy, 0), DR_REG_RCX));
        } else
            assert(copy == prev);
        instrlist_clear_and_destroy(ctx, bb);
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
        ((reg_t *)d.boundary_stack_top)[-4] = 3 * 4096;  /* RDX */
        for (unsigned j = 0; j != 3; ++j) {
            observe_activity(&d, desc, ENTRY_PC, true, n);
            assert(d.activity.exit_word == word && !d.activity.lookup_active);
            assert(d.activity.sum.addresses == j && !d.activity.stream_word);
            slots[RAW_TLS_SECOND_INDEX] = spill ? 8192 * j : UINT64_MAX;
            slots[RAW_TLS_SPILL_RCX] = spill ? UINT64_MAX : 8192 * j;
            observe_activity(&d, 0, ENTRY_PC + 64, false, 3);
            assert(!d.activity.exit_word && d.activity.sum.addresses == j + 1);
            assert(t.tags[4 + 8 * j][0] == 4 + 8 * j);
            assert(d.activity.sum.regions == j + 1);
            /* One read per sample. The second consecutive 32 KiB
             * move reaches the pressure cap. */
            assert(d.activity.sum.pressure_x128 == 96 * (j + 1) + (j == 2 ? 1952 : 0));
        }
        observe_activity(&d, desc, ENTRY_PC, true, n);
        clear_pending_samples(&d);
        observe_activity(&d, 0, ENTRY_PC + 64, false, 3);
        assert(!d.activity.exit_word && d.activity.sum.addresses == 3);
    }
}

/* An index derived from a key must be exactly zero or one. The
 * selected record only contributes after a verified return. */
static void check_indexed_choice(void *ctx, byte *routine) {
    opnd_t rdi = opnd_create_reg(DR_REG_RDI), rcx = opnd_create_reg(DR_REG_RCX);
    opnd_t eax = opnd_create_reg(DR_REG_EAX), edx = opnd_create_reg(DR_REG_EDX);
    instrlist_t *bb = instrlist_create(ctx);
    enum { DIRECT, KEEP, LEAF, EXIT, OFFSET, NEVER, HIGH, OTHER, MODIFIED,
           WRONG_SOURCE, NARROW, SCALE, PARTIAL, FORWARD };
    for (int k = DIRECT; k <= FORWARD; ++k) {
        unsigned count = k == DIRECT ? 6 : 7;
        instrlist_append(bb, INSTR_CREATE_xor(ctx, edx, k == NEVER ? eax : edx));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, eax, OPND_CREATE_MEM32(DR_REG_RCX, 32)));
        reg_id_t bit = k == HIGH ? DR_REG_DH : k == OTHER ? DR_REG_AL : DR_REG_DL;
        instrlist_append(bb, INSTR_CREATE_setcc(ctx, OP_setnb, opnd_create_reg(bit)));
        if (k != DIRECT)
            instrlist_append(bb, INSTR_CREATE_cmovcc(ctx, OP_cmovb, k == MODIFIED ? rcx : rdi, rcx));
        opnd_t ptr = opnd_create_base_disp(k == WRONG_SOURCE ? DR_REG_RSI : DR_REG_RCX,
                                          DR_REG_RDX, k == SCALE ? 4 : 8, 16,
                                          k == NARROW ? OPSZ_4 : OPSZ_8);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, k == NARROW ? opnd_create_reg(DR_REG_ECX) : rcx, ptr));
        instrlist_append(bb, INSTR_CREATE_test(ctx, rcx, k == PARTIAL ? rdi : rcx));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jnz, opnd_create_pc(ENTRY_PC + (k == FORWARD ? 64 : 0))));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        uint32_t raw;
        uint32_t desc = activity_tag(ctx, bb, count, ENTRY_PC, true, &raw);
        uint32_t word = locality_node(bb, desc, raw);
        instrlist_clear(ctx, bb);
        if (k >= NEVER) {
            assert(raw == word);
            continue;
        }
        assert(node_site(desc, word));
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
        assert(boundary_reads(&d) == raw && (raw & 255) == 2);
        slots[RAW_TLS_SPILL_RCX] = 4096;
        observe_activity(&d, desc, ENTRY_PC, true, count);
        assert(d.activity.link.origin == 4096 && d.activity.link.site.pc == ENTRY_PC);
        slots[RAW_TLS_SPILL_RCX] = k == LEAF ? 0 : 1u << 20;
        if (k == OFFSET)
            slots[RAW_TLS_BOUNDARY_COUNT] ^= UINT64_C(1) << (32 + ACT_INDEX);
        follow_link(&d, ENTRY_PC + (k == EXIT), desc, false);
        assert(!d.activity.link.site.pc);
        assert(d.activity.sum.load_delay_x4 == (k <= KEEP ? load_charge(64, count) : 0));
    }
    instrlist_destroy(ctx, bb);
}

/* Two possible links and an independent compare input. Follow
 * all full-width copies of the selected value at the latch. */
static void check_record_key(void *ctx, byte *routine) {
    opnd_t rax = opnd_create_reg(DR_REG_RAX), rdx = opnd_create_reg(DR_REG_RDX);
    opnd_t rsi = opnd_create_reg(DR_REG_RSI), rdi = opnd_create_reg(DR_REG_RDI);
    opnd_t ecx = opnd_create_reg(DR_REG_ECX);
    instrlist_t *bb = instrlist_create(ctx);
    enum { LEFT, RIGHT, MISSED, TRUNCATED, ALIAS, CLOBBER, CHANGED, STACK, UNUSED, KEY };
    for (int k = LEFT; k <= KEY; ++k) {
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rdx, OPND_CREATE_MEM64(DR_REG_RAX, 16)));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rsi, OPND_CREATE_MEM64(DR_REG_RAX, 24)));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, ecx, OPND_CREATE_MEM32(DR_REG_RAX, 32)));
        reg_id_t base = k == STACK ? DR_REG_RSP : k == CHANGED ? DR_REG_RSI :
                        k == KEY ? DR_REG_RAX : DR_REG_RBP;
        opnd_t value = opnd_create_base_disp(base, DR_REG_R13, 4, 0, OPSZ_4);
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, value, k == UNUSED ? opnd_create_reg(DR_REG_EBX) : ecx));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jb, opnd_create_pc(ENTRY_PC + 24)));
        uint32_t raw;
        uint32_t desc = activity_tag(ctx, bb, 5, ENTRY_PC, true, &raw);
        uint32_t word = locality_node(bb, desc, raw);
        instrlist_clear(ctx, bb);
        if (k >= CHANGED) {
            assert(raw == word);
            continue;
        }
        assert(node_site(desc, word));
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        top[-2] = 4096;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
        assert(boundary_reads(&d) == raw && (raw & 255) == 4);
        observe_activity(&d, desc, ENTRY_PC, true, 5);
        assert(d.activity.link.origin == 4096 && d.activity.link.site.pc == ENTRY_PC);
        if (k != LEFT) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, k == CLOBBER ? rsi : rax, rdi));
            if (k == TRUNCATED)
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_EDX),
                                                         opnd_create_reg(DR_REG_ESI)));
            else
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rdx, k == ALIAS ? rax : rsi));
        }
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rdi, rax));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rax, rdx));
        instrlist_append(bb, INSTR_CREATE_test(ctx, rax, rax));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jnz, opnd_create_pc(ENTRY_PC)));
        uint32_t plain;
        uint32_t latch = activity_tag(ctx, bb, k == LEFT ? 4 : 6, ENTRY_PC + 24, true, &plain);
        uint32_t pick = locality_node(bb, latch, locality_checked_reads(bb, latch, plain));
        instrlist_clear(ctx, bb);
        top[-4] = 1u << 20;
        top[-5] = 2u << 20;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)pick << 32 | latch;
        assert(boundary_reads(&d) == plain);
        follow_link(&d, ENTRY_PC + 24, latch, false);
        if (k >= TRUNCATED) {
            assert(!d.activity.link.site.pc);
            continue;
        }
        assert(d.activity.link.target == (k == LEFT ? top[-4] : top[-5]));
        top[-2] = d.activity.link.target + (k == MISSED);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
        follow_link(&d, ENTRY_PC, desc, false);
        assert(!d.activity.link.site.pc);
        assert(d.activity.sum.load_delay_x4 == (k == MISSED ? 0 : load_charge(64, 5)));
    }
    instrlist_destroy(ctx, bb);
}

/* Observe two alternative child pointers without reading the record.
 * One loop selects in a CMOV. The other returns through a copy and
 * a test, which must deliver the chosen value on the next entry. */
static void check_record_links(void *ctx, byte *routine) {
    opnd_t rax = opnd_create_reg(DR_REG_RAX), rbx = opnd_create_reg(DR_REG_RBX);
    opnd_t rcx = opnd_create_reg(DR_REG_RCX), rsi = opnd_create_reg(DR_REG_RSI);
    opnd_t edx = opnd_create_reg(DR_REG_EDX);
    instrlist_t *bb = instrlist_create(ctx);
    enum { MOVE, DIRECT, KEEP, NEARBY, WRONG, OTHER, RESET, NO_COPY, MISMATCH, BAD_BASE, BAD_SIZE, FAR_FIELD };
    for (int kind = MOVE; kind <= FAR_FIELD; ++kind) {
        unsigned n = kind == MOVE ? 7 : 4;
        if (kind == MOVE) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rbx, rax));
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx, OPND_CREATE_MEM32(DR_REG_RBX, 32)));
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rax, OPND_CREATE_MEM64(DR_REG_RBX, 24)));
            instrlist_append(bb, INSTR_CREATE_cmp(ctx, edx, opnd_create_reg(DR_REG_ECX)));
            instrlist_append(bb, INSTR_CREATE_cmovcc(ctx, OP_cmovnle, rax, OPND_CREATE_MEM64(DR_REG_RBX, 16)));
            instrlist_append(bb, INSTR_CREATE_test(ctx, rax, rax));
        } else {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rcx, OPND_CREATE_MEM64(DR_REG_RAX, 16)));
            opnd_t src = opnd_create_base_disp(kind == BAD_BASE ? DR_REG_RSI : DR_REG_RAX,
                               DR_REG_NULL, 0, kind == FAR_FIELD ? 4096 : 24, kind == BAD_SIZE ? OPSZ_4 : OPSZ_8);
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, kind == BAD_SIZE ? opnd_create_reg(DR_REG_ESI) : rsi,
                                                    src));
            instrlist_append(bb, INSTR_CREATE_cmp(ctx, edx, OPND_CREATE_MEM32(DR_REG_RAX, 32)));
        }
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne,
                               opnd_create_pc(kind == MOVE ? ENTRY_PC : ENTRY_PC + 64)));
        uint32_t raw;
        uint32_t body = activity_tag(ctx, bb, n, ENTRY_PC, true, &raw);
        uint32_t word = locality_node(bb, body, raw);
        instrlist_clear(ctx, bb);
        if (kind >= BAD_BASE) {
            assert(raw == word);
            continue;
        }
        assert(node_site(body, word));
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | body;
        assert(boundary_reads(&d) == raw);
        top[-2] = 4096;
        observe_activity(&d, body, ENTRY_PC, true, n);
        assert(d.activity.link.site.pc == ENTRY_PC && d.activity.link.origin == 4096);
        unsigned address = kind == NEARBY ? 8192 : 1u << 20;
        if (kind != MOVE) {
            bool keep = kind == KEEP || kind == RESET;
            if (keep)
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, kind == RESET ? rcx : rbx, rax));
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rax, kind == NO_COPY ? rbx : rcx));
            instrlist_append(bb, INSTR_CREATE_test(ctx, rax, rax));
            instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
            uint32_t plain;
            uint32_t desc = activity_tag(ctx, bb, 3 + keep, ENTRY_PC + 64, true, &plain);
            uint32_t mark = locality_node(bb, desc, locality_checked_reads(bb, desc, plain));
            instrlist_clear(ctx, bb);
            slots[RAW_TLS_SPILL_RCX] = address;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)mark << 32 | desc;
            assert(boundary_reads(&d) == plain);
            follow_link(&d, ENTRY_PC + 64, desc, false);
            if (kind == NO_COPY || kind == RESET) {
                assert(!d.activity.link.site.pc);
                continue;
            }
            assert(d.activity.link.site.pc && d.activity.link.target == address);
        }
        top[-2] = address + (kind == WRONG);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | body;
        if (kind == MISMATCH)
            slots[RAW_TLS_BOUNDARY_COUNT] ^= UINT64_C(1) << (32 + ACT_SCALE);
        follow_link(&d, ENTRY_PC + (kind == OTHER), body, false);
        assert(!d.activity.link.site.pc);
        unsigned delay = kind <= KEEP ? load_charge(64, n) : 0;
        assert(d.activity.sum.load_delay_x4 == delay);
        if (kind == MOVE) {
            /* The same signed displacement at this site is evidence
             * of a repeated stride, even across two fresh pages. */
            top[-2] = 8192;
            observe_activity(&d, body, ENTRY_PC, true, n);
            top[-2] = address + 4096;
            follow_link(&d, ENTRY_PC, body, false);
            assert(d.activity.sum.load_delay_x4 == delay);
            d.activity.sum.blocks += HOP_AGE;
            top[-2] = 12288;
            observe_activity(&d, body, ENTRY_PC, true, n);
            top[-2] = address + 8192;
            follow_link(&d, ENTRY_PC, body, false);
            assert(d.activity.sum.load_delay_x4 > delay);
        }
        top[-2] = 0;
    }
    instrlist_clear_and_destroy(ctx, bb);
}

static void check_row_transfers(void *ctx) {
    const unsigned code = 1 | (2u << 5);
    const unsigned indexed = ACT_LOOKUP | (code << ACT_DENSE_SHIFT) | 2u;
    const unsigned annotation = LOCALITY_LAYER | (2u << ACT_BASE) | (code << ACT_INDEX);
    const unsigned desc = ACT_TAG | (1u << ACT_INDIRECT) | 3 |
                          activity_address(OPND_CREATE_MEM64(DR_REG_RBX, 8));
    /* Identical row-pointer and element reads may precede either
     * a conditional back edge or a direct jump to a shared latch. */
    for (unsigned kind = 0; kind < 4; ++kind) {
        instrlist_t *bb = instrlist_create(ctx);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RDI),
                                                  OPND_CREATE_MEM64(DR_REG_RBX, 8)));
        opnd_t src = opnd_create_base_disp(DR_REG_RDI, DR_REG_RCX, 4, 0, OPSZ_4);
        reg_id_t output = kind ? DR_REG_EDX : DR_REG_ECX;
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(output), src));
        if (kind == 2)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_EDX)));
        if (kind == 3)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, OPND_CREATE_MEM32(DR_REG_RBX, 0),
                                                     opnd_create_reg(DR_REG_EDX)));
        opnd_t target = opnd_create_pc(ENTRY_PC + 32);
        instrlist_append(bb, kind == 0 ? INSTR_CREATE_jcc(ctx, OP_jne, target) : INSTR_CREATE_jmp(ctx, target));
        uint32_t word;
        uint32_t actual = activity_tag(ctx, bb, 3 + (kind >= 2), ENTRY_PC, true, &word);
        unsigned marked = layered_result(bb, actual, word);
        if (kind < 2) {
            assert(actual == (desc | (kind == 0 ? ACT_BRANCH : 0)));
            assert(word == indexed);
            assert(marked == (kind ? annotation : annotation - (1u << ACT_BASE)));
        } else {
            assert(word == marked);
            if (kind == 3)
                assert(word == 2);
        }
        instrlist_clear_and_destroy(ctx, bb);
    }

    enum { SEQUENTIAL, SHUFFLED, SAME_LEVEL, RESET, WRONG_VALUE, OTHER_SITE, UNSTABLE,
           MIXED_OUTPUTS, MIXED_INPUTS, VIA_MEMORY, CONSTANT };
    for (int kind = SEQUENTIAL; kind <= CONSTANT; ++kind) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, NULL);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        unsigned pos = 0;
        for (unsigned lap = 0; lap < 6; ++lap)
            for (unsigned j = 0; j < 3; ++j) {
                /* Levels are far apart even when successive accesses
                 * within each one are four bytes apart. */
                top[-11] = kind == SAME_LEVEL ? 0 : j * 24;
                if (kind == UNSTABLE && lap == 4 && j == 1)
                    ++top[-11];
                uint64_t step = kind == SHUFFLED ? 1u << 18 : kind == CONSTANT ? 0 : 1;
                uint64_t index = lap * step + (j << 21);
                slots[RAW_TLS_SPILL_RCX] = index;
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)annotation << 32 | desc;
                assert(boundary_reads(&d) == indexed);
                trace_layer(&d, ENTRY_PC + (kind == OTHER_SITE && j == 1), desc, indexed, pos++);
                /* The gap may copy the loaded result, replace it by a
                 * numerically equal value, or transform it. */
                top[-4] = index + (1u << 21) + (kind == WRONG_VALUE);
                slots[RAW_TLS_FLOW] = (j == 2 || kind == RESET ? 0 : (4u << 16)) | 2;
                /* mov eax, edx followed by mov ecx, esi. The
                 * independent ESI happens to hold the same value. */
                if (kind == MIXED_OUTPUTS)
                    slots[RAW_TLS_FLOW] = j == 2 ? 2 : ((4u | 64u) << 16) | 3u;
                if (kind == MIXED_INPUTS)
                    slots[RAW_TLS_FLOW] = j == 2 ? 2 : ((4u | 64u) << 16) | 2u;
                if (kind == VIA_MEMORY)
                    slots[RAW_TLS_FLOW] = j == 2 ? 2 : (4u << 16) | 16u;
                slots[RAW_TLS_BOUNDARY_COUNT] = ACT_TAG | 2;
                trace_layer(&d, ENTRY_PC + 16, ACT_TAG | 2, 0, pos++);
                if (kind == VIA_MEMORY) {
                    /* A store and load need not alias. */
                    slots[RAW_TLS_FLOW] = (16u << 16) | 2u;
                    trace_layer(&d, ENTRY_PC + 24, ACT_TAG | 2, 0, pos++);
                }
            }
        layer_probe_t *p = &d.activity.layer;
        finish_layers(p);
        unsigned cycles = kind == SHUFFLED ? 20 : kind == SEQUENTIAL ? 4 : 0;
        assert(p->pressure == (128 * 4 * cycles * 2 + 4) / 9);
        clear_pending_samples(&d);
        assert(!p->pressure);
        top[-11] = top[-4] = 0;
    }
}

/* The two reads have different indices and share a base loaded in
 * this block. The second can destroy that base. The first page, not
 * the later value of either index, supplies the independent tag. */
static void check_layered_reads(void *ctx, byte *routine) {
    enum { KEPT, LOST, KEPT_LAST, COMPARE, NARROW, SIGNED, MIXED, SAME, DIFFERENT,
           REPLACED, MODIFIED, DISPLACED, LABEL };
    for (int mode = KEPT; mode <= LABEL; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t rdi = opnd_create_reg(DR_REG_RDI);
        opnd_t ecx = opnd_create_reg(DR_REG_ECX);
        opnd_t eax = opnd_create_reg(DR_REG_EAX);
        int n = 4;
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rdi, OPND_CREATE_MEM64(DR_REG_RBX, 8)));
        if (mode == DIFFERENT) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RSI),
                                                     OPND_CREATE_MEM64(DR_REG_RBX, 16)));
            ++n;
        }
        if (mode == NARROW || mode == SIGNED || mode == MIXED) {
            opnd_t r9d = opnd_create_reg(DR_REG_R9D), r10d = opnd_create_reg(DR_REG_R10D);
            instrlist_append(bb, mode == NARROW ? INSTR_CREATE_mov_ld(ctx, ecx, r9d) :
                             INSTR_CREATE_movsxd(ctx, opnd_create_reg(DR_REG_RCX), r9d));
            instrlist_append(bb, mode == SIGNED ?
                             INSTR_CREATE_movsxd(ctx, opnd_create_reg(DR_REG_RDX), r10d) :
                             INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_EDX), r10d));
            n += 2;
        }
        opnd_t first = opnd_create_base_disp(DR_REG_RDI, DR_REG_RCX, 4, 16, OPSZ_4);
        instr_t *read = INSTR_CREATE_mov_ld(ctx, mode == SAME ? eax : ecx, first);
        instrlist_append(bb, read);
        if (mode == REPLACED) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rdi, OPND_CREATE_MEM64(DR_REG_RBX, 24)));
            ++n;
        }
        if (mode == MODIFIED) {
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_EDX)));
            ++n;
        }
        if (mode == LABEL)
            instrlist_meta_append(bb, INSTR_CREATE_label(ctx));
        reg_id_t base = mode == DIFFERENT ? DR_REG_RSI : DR_REG_RDI;
        reg_id_t index = mode == SAME ? DR_REG_RCX : DR_REG_RDX;
        reg_id_t dst = mode == LOST ? DR_REG_EDI : mode == SAME ? DR_REG_ECX :
                       mode == KEPT_LAST || mode == COMPARE ? DR_REG_EAX : DR_REG_EDX;
        /* With unequal displacements, even indices separated by a
         * page can select exactly the same word. */
        opnd_t second = opnd_create_base_disp(base, index, 4, mode == DISPLACED ? 4112 : 16, OPSZ_4);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(dst), second));
        if (mode == COMPARE) {
            instrlist_append(bb, INSTR_CREATE_test(ctx, eax, eax));
            ++n;
        }
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + 64)));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        instr_t *save = NULL;
        uint32_t word, other;
        uint32_t desc = activity_tag_impl(ctx, bb, n, ENTRY_PC, true, &word, &save);
        const unsigned mask = ACT_DENSE_MASK | ACT_TABLE;
        bool paired = mode <= SIGNED;
        assert(((word & mask) == (ACT_LOOKUP | ACT_EXIT)) == paired);
        assert(save == (mode == LOST ? read : NULL));
        activity_tag(ctx, bb, n, ENTRY_PC, true, &other);
        assert((other & mask) != (ACT_LOOKUP | ACT_EXIT));
        if (!paired) {
            instrlist_clear_and_destroy(ctx, bb);
            continue;
        }
        bool narrow = mode == NARROW || mode == SIGNED;
        unsigned code = (2u << 5) | (narrow ? (9u | STREAM_NARROW) : 1u);
        assert(word == (ACT_LOOKUP | ACT_EXIT | (code << ACT_DENSE_SHIFT) |
                        ((narrow ? 10u : 2u) << ACT_BASE) | (7u << ACT_INDEX) |
                        (mode == SIGNED ? ACT_SIGNED_PAIR : 0) |
                        (mode == LOST ? ACT_SAVED_BASE : 0) | 3u));
        instr_t *prev = instr_get_prev(read);
        insert_flat_live_charge(ctx, bb, instrlist_first_app(bb), n, ENTRY_PC, true);
        instr_t *copy = instr_get_prev(read);
        if (mode == LOST) {
            assert(!instr_is_app(copy) && instr_get_prev(copy) == prev);
            assert(is_raw_slot(instr_get_dst(copy, 0), RAW_TLS_SECOND_INDEX));
            assert(is_reg(instr_get_src(copy, 0), DR_REG_RDI));
        } else
            assert(copy == prev);
        instrlist_clear_and_destroy(ctx, bb);

        if (narrow) {
            /* Two jumps across the discontinuity of the *actual*
             * extension are large, despite a one-word modular step.
             * The other two jumps are in fact adjacent. */
            for (unsigned sign = 0; sign < 2; ++sign) {
                thread_data_t d = {0};
                reg_t slots[RAW_TLS_LIVE_SLOTS];
                tls_slots_for(slots, &d, 0, routine);
                reg_t *regs = (reg_t *)d.boundary_stack_top;
                uint64_t start = sign ? INT32_MAX : UINT32_MAX;
                for (unsigned j = 0; j < 3; ++j) {
                    regs[-8] = (uint32_t)(start + (j & 1));
                    regs[-9] = (uint32_t)start;
                    ++d.activity.sum.blocks;
                    unsigned cost = index_pressure(&d, ENTRY_PC, desc, word, code, n);
                    bool large = sign == (mode == SIGNED);
                    assert(cost == (j == 2 && large ? (128u * 4 * 32 + n / 2) / n : 0));
                }
            }
        }
        enum { COLD, HIT, FIXED, SMALL, OLD, EQUAL, SHARED, ONE, REVERSE, RESET };
        for (unsigned variant = COLD; variant <= RESET; ++variant) {
            activity_tables_t t = {0};
            thread_data_t d = {.activity.tables = &t, .locality.phase = 1};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            reg_t *regs = (reg_t *)d.boundary_stack_top;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
            for (unsigned j = 0; j != 3; ++j) {
                uint64_t table = 1048576 + (variant == FIXED ? 0 : 32768 * j);
                uint64_t at = (variant == HIT ? 2 - j : j) * (variant == SMALL ? 8191 : 8192);
                uint64_t other = at + (variant == EQUAL ? 0 : variant == SHARED ? 1 : 2048);
                if (variant == ONE)
                    other = 2048;
                if (variant == REVERSE)
                    at = 0;
                if (mode == SIGNED) {
                    at -= 32768;
                    other -= 32768;
                }
                if (j == 2 && variant == OLD)
                    d.activity.sum.blocks += 8;
                slots[RAW_TLS_SPILL_RCX] = narrow ? 0 : at;
                regs[-4] = narrow ? 0 : other; /* RDX */
                regs[-8] = (uint32_t)at | ((uint64_t)(j + 1) << 32); /* R9D */
                regs[-9] = (uint32_t)other | ((uint64_t)(j + 2) << 32); /* R10D */
                observe_activity(&d, desc, ENTRY_PC, true, n);
                assert(d.activity.exit_word == word && !d.activity.sum.load_delay_x4);
                slots[RAW_TLS_SPILL_RCX] = regs[-4] = regs[-8] = regs[-9] = 0;
                slots[RAW_TLS_SECOND_INDEX] = mode == LOST ? table : UINT64_MAX;
                regs[-6] = mode == LOST ? 0 : table;
                if (variant == RESET && j == 2)
                    clear_pending_samples(&d);
                observe_activity(&d, 0, ENTRY_PC + 64, false, 1);
                assert(!d.activity.exit_word);
                if (variant != RESET || j != 2) {
                    uint64_t first = ((table + 4 * at) >> 12) + 1;
                    uint64_t next = ((table + 4 * other) >> 12) + 1;
                    assert(t.layers[first % STRIDE_SETS][0] == first);
                    assert(t.layers[next % STRIDE_SETS][0] == next);
                }
                unsigned cold = variant == COLD ? 2 : variant >= EQUAL && variant <= REVERSE;
                unsigned cost = j == 2 ? (1024 * cold + n / 2) / n : 0;
                assert(d.activity.sum.load_delay_x4 == cost);
                assert(d.activity.sum.addresses == j + 1);
            }
        }
    }
}

static void check_linked_updates(void *ctx, byte *routine) {
    enum { SAME, SHADOW, EARLY, REPLACE, INDEX, STACK, DIFFERENT, STORE, PARTIAL, AFTER, META };
    for (unsigned mode = SAME; mode <= META; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        reg_id_t base = mode == STACK ? DR_REG_RSP : DR_REG_RBX;
        opnd_t rax = opnd_create_reg(DR_REG_RAX), rdi = opnd_create_reg(DR_REG_RDI);
        if (mode == EARLY)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_EBX)));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rdi, OPND_CREATE_MEM64(base, 8)));
        if (mode == REPLACE)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_DIL)));
        if (mode == META)
            instrlist_meta_append(bb, INSTR_CREATE_label(ctx));
        opnd_t second = opnd_create_base_disp(DR_REG_RDI, mode == INDEX ? DR_REG_RDX : DR_REG_NULL,
                                              mode == INDEX ? 8 : 0, mode == DIFFERENT ? 0 : 8, OPSZ_8);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rax, second));
        if (mode == PARTIAL)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_AH)));
        opnd_t dest = OPND_CREATE_MEM64(base, mode == SHADOW ? 0 : 8);
        instrlist_append(bb, INSTR_CREATE_mov_st(ctx, dest, mode == STORE ? rdi : rax));
        if (mode == AFTER)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_RDI)));
        instrlist_append(bb, INSTR_CREATE_call(ctx, opnd_create_pc(ENTRY_PC + 64)));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        uint32_t high = linked_update(bb);
        if (mode > SHADOW) {
            assert(!high);
            instrlist_clear_and_destroy(ctx, bb);
            continue;
        }
        assert(high == (LOCALITY_LINK | (7u << ACT_BASE)));
        uint32_t reads;
        uint32_t desc = activity_tag(ctx, bb, 4, ENTRY_PC, true, &reads);
        assert(reads == 2 && (desc & ACT_TAG) && !(desc & ACT_BRANCH));
        assert((desc & ACT_ADDRESS_MASK) == activity_address(OPND_CREATE_MEM64(base, 8)));
        instrlist_clear_and_destroy(ctx, bb);

        static const unsigned delta[] = {0, 64, 65, 32767, 32768, 524288, 4194304, 8388608, 16777216};
        static const unsigned delay[] = {0, 0, 16, 32, 64, 128, 256, 1024, 2048};
        for (unsigned k = 0; k != sizeof(delta) / sizeof(delta[0]); ++k) {
            activity_tables_t t = {0};
            thread_data_t d = {.activity.tables = &t, .locality.phase = 1};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            reg_t *regs = (reg_t *)d.boundary_stack_top;
            slots[RAW_TLS_BOUNDARY_COUNT] = ((uint64_t)(reads | high) << 32) | desc;
            regs[-11] = 128;
            observe_activity(&d, desc, ENTRY_PC, true, 4);
            assert(!d.activity.sum.load_delay_x4 && d.activity.sum.addresses == 1);
            assert(locality_sample(&d, 4, ENTRY_PC, desc));
            assert(d.locality.pending_tag > 0);
            regs[-6] = mode == SHADOW ? 128u + delta[k] : UINT64_C(128) - delta[k];
            assert(!locality_sample(&d, 1, ENTRY_PC + 64, 0));
            assert(!d.locality.pending_pc && d.activity.sum.load_delay_x4 == delay[k]);
            assert(!d.locality.counts.serial_pairs && !d.locality.counts.parallel_pairs);
            /* Even a very large displacement is free on repeat. */
            assert(locality_sample(&d, 4, ENTRY_PC, desc));
            assert(!locality_sample(&d, 1, ENTRY_PC + 64, 0));
            assert(!d.locality.pending_pc && d.activity.sum.load_delay_x4 == delay[k]);
            assert(locality_sample(&d, 4, ENTRY_PC, desc));
            assert(!locality_sample(&d, 0, NULL, 0));
            assert(!d.locality.pending_pc && d.activity.sum.load_delay_x4 == delay[k]);
            assert(locality_sample(&d, 4, ENTRY_PC, desc));
            clear_pending_samples(&d);
            assert(!locality_sample(&d, 1, ENTRY_PC + 64, 0));
            assert(d.activity.sum.load_delay_x4 == delay[k]);
        }
    }
}

static void check_rotation_paths(void *ctx) {
    /* Same histogram and branch. Four rotations are the issue floor.
     * A single accumulator also serializes the ADDs on the same path. */
    for (int parallel = 0; parallel <= 1; ++parallel) {
        instrlist_t *bb = instrlist_create(ctx);
        for (int i = 0; i < 4; ++i) {
            opnd_t reg = opnd_create_reg(DR_REG_R8 + (parallel ? i : 0));
            instrlist_append(bb, INSTR_CREATE_rol(ctx, reg, OPND_CREATE_INT8(13)));
            instrlist_append(bb, INSTR_CREATE_add(ctx, reg, OPND_CREATE_INT32(123)));
        }
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + 128)));
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, 9, ENTRY_PC, true, &word);
        assert(desc == (ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 9));
        assert(word == (ACT_COMPUTE | ((parallel ? 228u : 455u) << ACT_BASE)));
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* A single moving narrow operand feeds an accumulator. The prior
 * accumulator must reach the update, and the updated value must
 * survive to the next iteration. */
static void check_vector_reductions(void *ctx) {
    enum { MIN, SUM, XOR, THREE_REGS, WIDE, INVARIANT, DISCARD, KILL_INPUT,
           RESET_BEFORE, RESET_AFTER, UNRELATED, NOT_LOOP };
    opnd_t index = opnd_create_reg(DR_REG_RCX);
    opnd_t input = opnd_create_reg(DR_REG_XMM1), acc = opnd_create_reg(DR_REG_XMM0);
    opnd_t other = opnd_create_reg(DR_REG_XMM2);
    for (unsigned mode = MIN; mode <= NOT_LOOP; ++mode) {
        for (unsigned n = 5; n <= 8; ++n) {
            instrlist_t *bb = instrlist_create(ctx);
            if (mode == SUM)
                instrlist_append(bb, INSTR_CREATE_movq(ctx, input, OPND_CREATE_MEM64(DR_REG_RCX, 0)));
            else if (mode == WIDE)
                instrlist_append(bb, INSTR_CREATE_movdqu(ctx, input,
                    opnd_create_base_disp(DR_REG_RCX, DR_REG_NULL, 0, 0, OPSZ_16)));
            else {
                reg_id_t base = mode == INVARIANT ? DR_REG_RDX : DR_REG_RCX;
                instrlist_append(bb, INSTR_CREATE_movd(ctx, input, OPND_CREATE_MEM32(base, 0)));
            }
            instrlist_append(bb, INSTR_CREATE_add(ctx, index, OPND_CREATE_INT8(4)));
            if (mode == RESET_BEFORE)
                instrlist_append(bb, INSTR_CREATE_pxor(ctx, acc, acc));
            if (mode == KILL_INPUT)
                instrlist_append(bb, INSTR_CREATE_pxor(ctx, input, input));
            if (mode == SUM)
                instrlist_append(bb, INSTR_CREATE_paddd(ctx, acc, input));
            else if (mode == THREE_REGS || mode == DISCARD)
                instrlist_append(bb, INSTR_CREATE_vpxor(ctx, acc, mode == DISCARD ? other : acc, input));
            else if (mode == XOR || mode == UNRELATED)
                instrlist_append(bb, INSTR_CREATE_pxor(ctx, acc, mode == UNRELATED ? other : input));
            else
                instrlist_append(bb, INSTR_CREATE_pminsd(ctx, acc, input));
            if (mode == RESET_AFTER)
                instrlist_append(bb, INSTR_CREATE_pxor(ctx, acc, acc));
            unsigned used = 4 + (mode == RESET_AFTER || mode == RESET_BEFORE || mode == KILL_INPUT);
            while (used++ < n)
                instrlist_append(bb, INSTR_CREATE_nop(ctx));
            app_pc target = mode == NOT_LOOP ? ENTRY_PC + 64 : ENTRY_PC;
            instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(target)));
            instr_set_translation(instrlist_first(bb), ENTRY_PC);
            uint32_t reads;
            uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &reads);
            assert((reads & 255) == 1);
            /* The independent v1 latency counter keeps the old false
             * dependency through self-XOR. */
            if (mode == RESET_BEFORE || mode == RESET_AFTER)
                assert(durante_latency_bound_x16(ctx, ENTRY_PC, bb, n) == 32);
            unsigned expected = mode <= THREE_REGS && n >= 6 ? 8 - n : 0;
            assert(((desc >> ACT_EXCESS) & 127) == expected);
            instrlist_clear_and_destroy(ctx, bb);
        }
    }
}

static void check_shift_tags(void *ctx, byte *routine) {
    opnd_t dst = opnd_create_reg(DR_REG_EAX), src = opnd_create_reg(DR_REG_EDX);
    opnd_t amount = OPND_CREATE_INT8(5), target = opnd_create_pc(ENTRY_PC + 64);
    enum { ONE, PAIR, READ, META, ALL, BRANCH, FORWARD_ROL, SELF, SELF_ROL,
           BACK, BACK_ONE, BACK_DIV, BACK_META };
    for (int mode = ONE; mode <= BACK_META; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        if (mode == BACK_DIV)
            instrlist_append(bb, INSTR_CREATE_div_4(ctx, opnd_create_reg(DR_REG_ECX)));
        instrlist_append(bb, INSTR_CREATE_rol(ctx, dst, amount));
        if (mode == FORWARD_ROL || mode == SELF_ROL)
            instrlist_append(bb, INSTR_CREATE_ror(ctx, dst, amount));
        else if (mode != ONE && mode != BACK_ONE)
            instrlist_append(bb, INSTR_CREATE_shr(ctx, dst, amount));
        if (mode == ALL) {
            instrlist_append(bb, INSTR_CREATE_shl(ctx, dst, amount));
            instrlist_append(bb, INSTR_CREATE_sar(ctx, dst, amount));
            instrlist_append(bb, INSTR_CREATE_ror(ctx, dst, amount));
            instrlist_append(bb, INSTR_CREATE_shlx(ctx, dst, dst, src));
            instrlist_append(bb, INSTR_CREATE_shrx(ctx, dst, dst, src));
            instrlist_append(bb, INSTR_CREATE_sarx(ctx, dst, dst, src));
            instrlist_append(bb, INSTR_CREATE_rorx(ctx, dst, dst, amount));
        }
        if (mode == META || mode == BACK_META)
            instrlist_meta_preinsert(bb, instrlist_last(bb), INSTR_CREATE_nop(ctx));
        if (mode == READ)
            instrlist_append(bb, INSTR_CREATE_ret(ctx));
        else if (mode >= BRANCH) {
            opnd_t dest = mode <= FORWARD_ROL ? target
                          : opnd_create_pc(mode <= SELF_ROL ? ENTRY_PC : ENTRY_PC - 64);
            instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, dest));
        } else
            instrlist_append(bb, INSTR_CREATE_jmp(ctx, target));
        unsigned n = mode == ONE || mode == BACK_ONE ? 2 : mode == ALL ? 10 : mode == BACK_DIV ? 4 : 3;
        uint32_t word;
        activity_tag(ctx, bb, n, ENTRY_PC, false, &word);
        assert(word == (mode == READ));
        uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
        unsigned extra = mode == ALL ? 461
                         : mode == PAIR || mode == READ || mode == BACK || mode == FORWARD_ROL ? 341 : 0;
        uint32_t expected = extra ? ACT_COMPUTE | (extra << ACT_BASE)
                                   : mode == SELF ? ACT_REGISTER_LOOP
                                   : mode == ONE ? ACT_DIRECT_JUMP : 0;
        assert(path_reads(word, desc) == (expected | (mode == READ)));
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        observe_activity(&d, desc, ENTRY_PC, true, n);
        unsigned base = mode == SELF || mode == SELF_ROL ? 6 : mode == READ ? 3 : 1;
        assert(d.activity.sum.pressure_x128 == (128 * base + n/2) / n + extra);
        assert(!d.activity.stream_word && !d.activity.exit_word);
        assert(!!d.activity.pending == (mode >= BRANCH));
        if (mode == READ) {
            while (n < 255) {
                instrlist_prepend(bb, INSTR_CREATE_nop(ctx));
                ++n;
            }
            activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
            assert(word == (ACT_COMPUTE | (4u << ACT_BASE) | 1));
            instrlist_prepend(bb, INSTR_CREATE_nop(ctx));
            assert(activity_tag(ctx, bb, n + 1, ENTRY_PC, true, &word) == 256 && word == 1);
        }
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_parity_branches(void *ctx, byte *routine) {
    /* Compare the real successors of each tagged block. The shortest
     * branches saturate at 2048 including their entry and read costs. */
    const struct { reg_id_t reg; int mask, branch; unsigned n, reads, extra; } cases[] = {
        {DR_REG_AL, 1, OP_je, 2, 0, 1984}, {DR_REG_EAX, 1, OP_jne, 3, 1, 1920},
        {DR_REG_RAX, 1, OP_je_short, 4, 1, 1536}, {DR_REG_AL, 1, OP_jne_short, 11, 0, 559},
        {DR_REG_AL, 1, OP_jne, 12, 0, 0}, {DR_REG_AH, 1, OP_je, 2, 0, 0},
        {DR_REG_EAX, 2, OP_je, 2, 0, 0}, {DR_REG_AL, 3, OP_jne, 2, 0, 0},
        {DR_REG_AL, 1, OP_js, 2, 0, 0}, {DR_REG_EAX, 1, OP_jne, 4, 2, 0},
        {DR_REG_EAX, 1, OP_js, 4, 1, 1024} /* ordinary short-read charge */
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        instrlist_t *bb = instrlist_create(ctx);
        unsigned n = cases[i].n, reads = cases[i].reads;
        for (unsigned j = 0; j < n - 2; ++j) {
            opnd_t reg = opnd_create_reg(j ? DR_REG_EDX : DR_REG_EAX);
            instrlist_append(bb, j < reads ? INSTR_CREATE_mov_ld(ctx, reg, OPND_CREATE_MEM32(DR_REG_RCX, 4 * j))
                                           : INSTR_CREATE_nop(ctx));
        }
        reg_id_t reg = cases[i].reg;
        opnd_t mask = reg == DR_REG_AL || reg == DR_REG_AH ? OPND_CREATE_INT8(cases[i].mask)
                                                           : OPND_CREATE_INT32(cases[i].mask);
        instrlist_append(bb, INSTR_CREATE_test(ctx, opnd_create_reg(reg), mask));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, cases[i].branch, opnd_create_pc(ENTRY_PC + 64)));
        uint32_t word;
        activity_tag(ctx, bb, n, ENTRY_PC, false, &word);
        assert(word == reads);
        uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        unsigned base = (128 * (1 + 2 * reads) + n/2) / n;
        for (unsigned j = 0; j < 4; ++j) {
            observe_activity(&d, desc, ENTRY_PC, true, n);
            assert(!d.activity.stream_word && !d.activity.exit_word);
            assert(d.activity.sum.pressure_x128 == (j + 1) * base + (j > 2 ? cases[i].extra : 0));
            observe_activity(&d, 0, ENTRY_PC + (j < 2 ? 8 : 64), false, 1);
            assert(d.activity.sum.pressure_x128 == (j + 1) * base + (j >= 2 ? cases[i].extra : 0));
        }
        assert(d.activity.sum.branch_pairs == 3 && d.activity.sum.changes == 1);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_changed_reads(byte *routine) {
    activity_tables_t tables = {0};
    uint32_t tag = ACT_TAG | ACT_BRANCH | ((DR_REG_RCX - DR_REG_RAX) << ACT_BASE) |
                   ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX);
    /* A real second stream can set the cost bit. A long block uses all
     * 32 bits as a read count. Neither one carries a static charge. */
    const struct { uint32_t word; unsigned n, excess, base, change; } tests[] = {
        {1, 2, 0, 192, 1856}, {1, 3, 0, 128, 1536}, {1, 11, 0, 35, 47},
        {1, 12, 0, 32, 0}, {1, 4, 1, 128, 0}, {2, 4, 0, 160, 0},
        {ACT_COMPUTE | 0x0a000501, 4, 0, 96, 0}, /* RCX and 2 * RCX */
        {ACT_COMPUTE, ACT_COMPUTE, 0, 256, 0}
    };
    for (unsigned i = 0; i < sizeof(tests) / sizeof(tests[0]); ++i) {
        memset(&tables, 0, sizeof(tables));
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)tests[i].word << 32;
        unsigned n = tests[i].n;
        uint32_t desc = n > 255 ? 0 : tag | n | (tests[i].excess << ACT_EXCESS);
        for (unsigned j = 0; j < 3; ++j) {
            observe_activity(&d, desc, ENTRY_PC, true, n);
            assert(d.activity.sum.pressure_x128 == (j + 1) * tests[i].base);
            if (tests[i].word == (ACT_COMPUTE | 0x0a000501))
                assert(d.activity.stream_word == tests[i].word);
            observe_activity(&d, 0, ENTRY_PC + (j == 2 ? 8 : 4), false, 1);
        }
        assert(d.activity.sum.pressure_x128 == 3 * tests[i].base + tests[i].change);
        assert(d.activity.sum.changes == (n <= 255));
        observe_activity(&d, desc, ENTRY_PC, true, n);
        clear_pending_samples(&d);
        observe_activity(&d, 0, ENTRY_PC + 4, false, 1);
        assert(d.activity.sum.pressure_x128 == 4 * tests[i].base + tests[i].change);
    }
}

static void check_sparse_read_groups(byte *routine) {
    /* The first stream uses RCX and the second uses RDX. Warm their
     * histories so that the cold-page cap cannot mask the stride cost.
     * Cost is in pressure units before division by block length. */
    const struct {
        unsigned reads, streams, count;
        int step, previous, second;
        unsigned separation, cost;
    } cases[] = {
        {1, 1, 5, 1024, 1024, 0, 0, 2032},
        {1, 1, 5, 1028, 1028, 0, 0, 1017},
        {1, 1, 5, -1028, -1028, 0, 0, 1017},
        {1, 1, 5, 1028, 1024, 0, 0, 2034},
        {1, 1, 5, 1028, -1028, 0, 0, 0},
        {1, 1, 5, 508, 508, 0, 0, 1774},
        {0, 1, 5, 1028, 1028, 0, 0, 2034}, /* write */
        {8, 2, 16, 8192, 8192, 0, 0, 4 * 2544},
        {8, 2, 16, 8192, 4096, 0, 0, 3568},
        {8, 2, 16, 8192, 8192, 8192, 8, 8 * 2544},
        {8, 1, 16, 8192, 8192, 0, 0, 3568}, /* no second expression */
        {4, 2, 11, 4100, 4100, 4100, 1025, 1784},
        {4, 2, 11, 4100, 4100, 4100, 4100, 3568},
        {4, 2, 11, 4100, 64, 4100, 4, 3568 + 1784},
        {ACT_READ_PAIR | 2, 2, 8, 1028, 1028, 0, 0, 1017},
    };
    activity_tables_t tables = {0};
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        thread_data_t d = {.activity.tables = &tables};
        tls_slots_for(slots, &d, 0, routine);
        activity_state_t *s = &d.activity;
        s->stream_word = cases[i].reads | (((DR_REG_RCX - DR_REG_RAX) ^ STREAM_NULL) << 8);
        if (cases[i].streams == 2)
            s->stream_word |= ((DR_REG_RDX - DR_REG_RAX) ^ STREAM_NULL) << 20;
        s->stream_count = cases[i].count;
        s->stream_active = 3;
        s->stream_room = PRESSURE_LIMIT;
        s->stream_base[0] = UINT64_C(1) << 32;
        s->stream_base[1] = s->stream_base[0] + cases[i].separation;
        s->stream_step[0] = cases[i].previous;
        s->stream_step[1] = cases[i].second;
        slots[RAW_TLS_SPILL_RCX] = s->stream_base[0] + cases[i].step;
        ((reg_t *)d.boundary_stack_top)[-4] = s->stream_base[1] + cases[i].second;
        for (unsigned j = 0; j < cases[i].streams; ++j)
            insert_region(tables.strided[j], STRIDE_SETS, s->stream_base[j]);
        finish_stream(&d);
        unsigned expected = (cases[i].cost + s->stream_count / 2) / s->stream_count;
        assert(s->sum.pressure_x128 == expected);
    }
}

/* A transformed copy is not a lockstep transfer. Its output can be
 * the first moving expression, the second or the only one. Only a
 * moving read can earn the smaller cost for a change of line offset. */
static void check_mixed_stream_offsets(void *ctx, byte *routine) {
    /* Code 0x7f is the last representable mask and count. An
     * extra read or instruction must preserve the actual count. */
    for (unsigned n = 16; n <= 17; ++n) {
        for (unsigned count = 63; count <= 64; ++count) {
            instrlist_t *bb = instrlist_create(ctx);
            opnd_t eax = opnd_create_reg(DR_REG_EAX);
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, OPND_CREATE_MEM32(DR_REG_RCX, 0), eax));
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, OPND_CREATE_MEM32(DR_REG_RDX, 0), eax));
            for (unsigned k = 0; k < n; ++k)
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, OPND_CREATE_MEM32(DR_REG_R15, 0)));
            for (unsigned k = n + 5; k < count; ++k)
                instrlist_append(bb, INSTR_CREATE_nop(ctx));
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_RCX)));
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_RDX)));
            instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
            instr_set_translation(instrlist_first(bb), ENTRY_PC);
            uint32_t word;
            activity_tag(ctx, bb, count, ENTRY_PC, true, &word);
            bool packed = count == 63 && n == 16;
            assert((word & ACT_FIRST_STREAM) && (word >> 20));
            assert((word & 255) == (packed ? 127 : n));
            assert(mixed_writes(word, count) == (packed ? 3 : 0));
            assert(!packed || mixed_reads(word) == n);
            activity_state_t s = {.stream_word = word, .stream_count = count};
            unsigned shifted = 0;
            for (unsigned i = 0; i < 2; ++i)
                assert(read_group_pressure(&s, i, 4100, &shifted) == stride_pressure(4100));
            assert(!shifted);
            instrlist_clear_and_destroy(ctx, bb);
        }
    }
    enum { OUTPUT_SECOND, OUTPUT_FIRST, ONLY_OUTPUT, TWO_INPUTS, SPARSE_INPUT,
           TRANSFER, TWO_READS };
    for (unsigned mode = 0; mode <= TWO_READS; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t rcx = opnd_create_reg(DR_REG_RCX), rdx = opnd_create_reg(DR_REG_RDX);
        opnd_t eax = opnd_create_reg(DR_REG_EAX), ebx = opnd_create_reg(DR_REG_EBX);
        opnd_t input = OPND_CREATE_MEM32(DR_REG_RCX, 0);
        opnd_t output = OPND_CREATE_MEM32(DR_REG_RDX, 0);
        int stride = mode == SPARSE_INPUT ? 4 : 4100;
        if (mode == OUTPUT_FIRST)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, output, ebx));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, input));
        if (mode == TWO_INPUTS)
            instrlist_append(bb, INSTR_CREATE_add(ctx, eax, OPND_CREATE_MEM32(DR_REG_RCX, 64)));
        if (mode != TRANSFER)
            instrlist_append(bb, INSTR_CREATE_xor(ctx, eax, OPND_CREATE_INT8(1)));
        if (mode == TWO_READS)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, ebx, output));
        else if (mode != OUTPUT_FIRST)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, output, eax));
        if (mode != ONLY_OUTPUT)
            instrlist_append(bb, INSTR_CREATE_add(ctx, rcx,
                OPND_CREATE_INT32(mode == SPARSE_INPUT ? 4100 : 4)));
        instrlist_append(bb, INSTR_CREATE_add(ctx, rdx, OPND_CREATE_INT32(stride)));
        instrlist_append(bb, INSTR_CREATE_dec(ctx, opnd_create_reg(DR_REG_R8D)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        unsigned count = 0;
        for (instr_t *in = instrlist_first(bb); in; in = instr_get_next(in))
            ++count;
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, count, ENTRY_PC, true, &word);
        instrlist_clear_and_destroy(ctx, bb);
        assert((desc & ACT_BRANCH) && (word & ACT_FIRST_STREAM));
        assert(!!(word >> 20) == (mode != ONLY_OUTPUT));
        assert(is_write_pair(word, count) == (mode == TRANSFER));
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_SPILL_RCX] = 8192;
        reg_t *stack = (reg_t *)d.boundary_stack_top;
        stack[-4] = 65536;
        start_stream(&d, ENTRY_PC, word, count, 1800, false);
        activity_state_t *s = &d.activity;
        s->stream_active = 3;
        unsigned sparse = mode == ONLY_OUTPUT || mode == OUTPUT_FIRST || mode == SPARSE_INPUT ? 0 : 1;
        s->stream_step[sparse] = 4100;
        slots[RAW_TLS_SPILL_RCX] += mode == SPARSE_INPUT ? 4100 : 4;
        stack[-4] += stride;
        finish_stream(&d);
        unsigned expected = mode == SPARSE_INPUT || mode == TWO_READS ? 900 : 1800;
        assert(s->sum.pressure_x128 == expected);
    }
}

static void check_cold_stream_offsets(byte *routine) {
    /* Ordinary cold streams retain all the pressure. A fixed offset
     * change can share pressure even if it appears in the second slot.
     * Mixed steps, writes and small strides do not qualify. */
    const struct {
        unsigned reads;
        int step, previous, second;
        unsigned room, expected;
    } tests[] = {
        {1, 4096, 4096, 0, 1800, 1800},
        {1, 4100, 4100, 0, 1800, 900},
        {1, -4100, -4100, 0, 1800, 900},
        {1, 4100, 4096, 0, 1800, 1800},
        {1, 508, 508, 0, 1800, 1800},
        {0, 4100, 4100, 0, 1800, 1800},
        {2, 4100, 4100, 4100, 1800, 900},
        {2, 4100, 4100, 4096, 1800, 1800},
        {2, 4096, 4096, 4100, 1800, 1800},
        {2, 0, 0, 4100, 1800, 900},
        {1, 4100, 4100, 0, 350, 223}, /* warm pressure above half */
        {1, 4100, 4100, 0, 100, 100}, /* cap still applies */
    };
    for (unsigned i = 0; i < sizeof(tests) / sizeof(tests[0]); ++i) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        activity_state_t *s = &d.activity;
        s->stream_word = tests[i].reads | (((DR_REG_RCX - DR_REG_RAX) ^ STREAM_NULL) << 8);
        if (tests[i].second)
            s->stream_word |= ((DR_REG_RDX - DR_REG_RAX) ^ STREAM_NULL) << 20;
        s->stream_count = 8;
        s->stream_active = 3;
        s->stream_room = tests[i].room;
        s->stream_base[0] = 8192;
        s->stream_base[1] = 8192 + 16;
        s->stream_step[0] = tests[i].previous;
        s->stream_step[1] = tests[i].second;
        slots[RAW_TLS_SPILL_RCX] = s->stream_base[0] + tests[i].step;
        ((reg_t *)d.boundary_stack_top)[-4] = s->stream_base[1] + tests[i].second;
        finish_stream(&d);
        assert(s->sum.pressure_x128 == tests[i].expected);
    }
}

/* Save a killed index at the comparison. A surviving index needs no
 * slot, and a killed base cannot be repaired with this one slot. */
static void check_selection_index(void *ctx, byte *routine) {
    enum { INDEX, KEPT, BASE, SAME, LATE_BASE, LATE_INDEX };
    for (unsigned mode = INDEX; mode <= LATE_INDEX; ++mode) {
        for (unsigned wide = 0; wide < 2; ++wide) {
            instrlist_t *bb = instrlist_create(ctx);
            reg_id_t base = mode == SAME ? DR_REG_RDX : DR_REG_RCX;
            reg_id_t dst = mode == BASE ? DR_REG_RCX : mode == KEPT ? DR_REG_RAX : DR_REG_RDX;
            opnd_size_t size = wide ? OPSZ_8 : OPSZ_4;
            opnd_t slot = opnd_create_base_disp(base, DR_REG_RDX, wide ? 8 : 4, 0, size);
            opnd_t key = opnd_create_reg(wide ? DR_REG_RBX : DR_REG_EBX);
            instr_t *cmp = INSTR_CREATE_cmp(ctx, slot, key);
            instrlist_append(bb, cmp);
            instrlist_append(bb, INSTR_CREATE_cmovcc(ctx, OP_cmova,
                opnd_create_reg(reg_resize_to_opsz(dst, size)), key));
            if (mode == LATE_BASE || mode == LATE_INDEX)
                instrlist_append(bb, INSTR_CREATE_inc(ctx,
                    opnd_create_reg(mode == LATE_BASE ? DR_REG_CL : DR_REG_DL)));
            instr_t *last = INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC));
            instrlist_append(bb, last);
            instr_t *save = NULL;
            uint32_t address = activity_address(slot);
            uint32_t actual = select_address(last, &save);
            if (mode == INDEX || mode == LATE_INDEX) {
                assert(save == cmp && actual == (ACT_SELECT_INDEX | address));
                assert(!select_address(last, NULL));
            } else if (mode == KEPT) {
                assert(!save && actual == (ACT_TABLE | address));
                assert(select_address(last, NULL) == actual);
            } else
                assert(!save && !actual);
            instrlist_clear_and_destroy(ctx, bb);
        }
    }

    /* The conditional move can choose a different value every time.
     * Observe the saved index, including the address scale, on both
     * outcomes. A slot must not leak into an ordinary selection. */
    for (unsigned scale = 0; scale < 4; ++scale) {
        activity_tables_t tables = {0};
        thread_data_t d = {.instructions = 8, .activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        uint32_t tag = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 8 | (10u << ACT_EXCESS);
        uint32_t address = ((DR_REG_RCX - DR_REG_RAX) << ACT_BASE) |
                           ((DR_REG_RDX - DR_REG_RAX) << ACT_INDEX) | (scale << ACT_SCALE);
        for (unsigned i = 0; i < 5; ++i) {
            uint32_t kind = i == 4 ? ACT_TABLE : ACT_SELECT_INDEX;
            uint32_t raw = kind | address | 1;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)raw << 32;
            d.locality.next = 4;
            observe_activity(&d, tag, ENTRY_PC, true, 8);
            assert(d.activity.exit_word == raw);
            slots[RAW_TLS_SPILL_RCX] = 4096;
            slots[RAW_TLS_SECOND_INDEX] = (uint64_t)i << (20 - scale);
            ((reg_t *)d.boundary_stack_top)[-4] = 3;
            observe_activity(&d, 0, ENTRY_PC + 8, false, 1);
            uint64_t expected = 4096 + (i == 4 ? (3u << scale) : (i << 20));
            unsigned entry = ((ptr_uint_t)ENTRY_PC >> 2) % EXIT_SLOTS;
            assert(tables.exits[entry].address == expected);
            assert(!d.activity.exit_word);
        }
        assert(d.activity.sum.load_delay_x4 == 2 * 2 * (64 - 20));
    }
}

static void check_deferred_activity(byte *routine) {
    activity_tables_t tables = {0};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    const uint32_t address = ((DR_REG_RCX - DR_REG_RAX) << ACT_BASE) |
                             ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX);
    uint32_t tag = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 8 | (10u << ACT_EXCESS);
    thread_data_t d = {.instructions = 8, .activity.tables = &tables};
    tls_slots_for(slots, &d, 0, routine);
    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_TABLE | address | 1) << 32;
    /* A comparison using a computed address. Charge only the base cost
     * at entry. Two long moves restore the recurrence. Exercise both
     * size thresholds, the residual window, and a wrap through zero. */
    const uint64_t distances[] = {0, 32768, 32768, 524287, 524288, 1048575, 1048576, 32767, 32768};
    const unsigned extras[] = {0, 0, 160, 160, 416, 416, 1440, 0, 0};
    /* Cold-page latency is separate from the already paid 4 or 20
     * cycles. The block has eight instructions, hence two units/cycle. */
    const unsigned delay[] = {0, 0, 0, 0, 56, 112, 200, 200, 200};
    uint64_t pressure = 0, excess = 0, position = UINT64_MAX - 40960;
    for (unsigned i = 0; i < sizeof(distances) / sizeof(distances[0]); ++i) {
        d.locality.next = i % 2 ? 4 : 3;
        observe_activity(&d, tag, ENTRY_PC, true, 8);
        pressure += 48;
        assert(d.activity.sum.pressure_x128 == pressure && d.activity.sum.excess_x4 == excess);
        slots[RAW_TLS_SPILL_RCX] = position += distances[i];
        observe_activity(&d, 0, ENTRY_PC + 8, false, 1);
        if (extras[i] && i % 2 == 0)
            excess += 10;
        pressure += extras[i];
        assert(d.activity.sum.pressure_x128 == pressure && d.activity.sum.excess_x4 == excess);
        assert(!d.activity.exit_word && !d.activity.sum.addresses);
        assert(d.activity.sum.load_delay_x4 == delay[i]);
    }
    /* Alternate between the two most recent pages. Large jumps within
     * this hot pair must never accumulate another cold delay. */
    for (unsigned i = 0; i < 6; ++i) {
        observe_activity(&d, tag, ENTRY_PC, true, 8);
        slots[RAW_TLS_SPILL_RCX] = position + (i % 2 == 0 ? 4194304 : 0);
        observe_activity(&d, 0, ENTRY_PC + 8, false, 1);
        assert(d.activity.sum.load_delay_x4 == 200 + 2 * (128 - 20));
    }
    pressure = d.activity.sum.pressure_x128;
    excess = d.activity.sum.excess_x4;
    observe_activity(&d, tag, ENTRY_PC, true, 8);
    clear_pending_samples(&d);
    slots[RAW_TLS_SPILL_RCX] = position + 1048576;
    observe_activity(&d, 0, ENTRY_PC, false, 1);
    assert(d.activity.sum.pressure_x128 == pressure + 48 && d.activity.sum.excess_x4 == excess);

    /* Multi-read comparisons after division use the last address.
     * At 32 instructions the per-cycle increment is exactly 16.
     * Probe both sides of each cutoff and interrupt the streak. */
    const uint64_t steps[] = {0, 32768, 524287, 524288, 1048575, 1048576, 4194303, 4194304, 1, 4194304};
    const unsigned costs[] = {0, 0, 0, 736, 736, 992, 992, 1504, 0, 0};
    memset(&tables, 0, sizeof(tables));
    thread_data_t lookup = {.instructions = 32, .activity.tables = &tables};
    reg_t lookup_slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(lookup_slots, &lookup, 0, routine);
    lookup_slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_EXIT | address | 2) << 32;
    uint32_t divided = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 32 | (3u << ACT_DIV);
    uint64_t total = 0, at = UINT64_MAX - 100000;
    for (unsigned i = 0; i < sizeof(steps) / sizeof(steps[0]); ++i) {
        observe_activity(&lookup, divided, ENTRY_PC, true, 32);
        total += 20;
        assert(lookup.activity.sum.pressure_x128 == total && lookup.activity.sum.divides == 3 * (i + 1));
        lookup_slots[RAW_TLS_SPILL_RCX] = at += steps[i];
        observe_activity(&lookup, 0, ENTRY_PC + 32, false, 1);
        total += costs[i];
        assert(lookup.activity.sum.pressure_x128 == total && !lookup.activity.sum.addresses);
    }
    observe_activity(&lookup, divided, ENTRY_PC, true, 32);
    clear_pending_samples(&lookup);
    lookup_slots[RAW_TLS_SPILL_RCX] = at + 4194304;
    observe_activity(&lookup, 0, ENTRY_PC, false, 1);
    assert(lookup.activity.sum.pressure_x128 == total + 20);

    /* Only the current and preceding two samples at one PC count.
     * A different PC, any non-unit quotient, or relocation breaks the run. */
    d = (thread_data_t){.instructions = 8, .activity.tables = &tables};
    tls_slots_for(slots, &d, 0, routine);
    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)ACT_REMAINDER << 32;
    const uint64_t quotients[] = {1, 1, 1, UINT64_C(0x100000001), 1, 1, 1, 1, 1, 1, 1, 1};
    pressure = excess = 0;
    for (unsigned i = 0; i < sizeof(quotients) / sizeof(quotients[0]); ++i) {
        if (i == 9)
            clear_pending_samples(&d);
        app_pc pc = ENTRY_PC + (i >= 6 ? 4 : 0);
        observe_activity(&d, tag | (1u << ACT_DIV), pc, true, 8);
        ((reg_t *)d.boundary_stack_top)[-2] = quotients[i];
        observe_activity(&d, 0, pc + 8, false, 1);
        pressure += 16;
        if (i != 2 && i != 8 && i != 11) {
            pressure += 160;
            excess += 10;
        }
        assert(d.activity.sum.pressure_x128 == pressure && d.activity.sum.excess_x4 == excess);
        assert(d.activity.sum.divides == i + 1 && !d.activity.exit_word);
    }
    /* A long remainder recurrence can overflow the seven-bit excess
     * field. Even if a remainder tag accompanies it, never subtract
     * a previous charge or discharge the longer recurrence. */
    const unsigned extensions[] = {13, 127};
    for (unsigned j = 0; j < 2; ++j) {
        d = (thread_data_t){.instructions = 105, .activity.tables = &tables};
        tls_slots_for(slots, &d, 0, routine);
        uint32_t word = ACT_REMAINDER | ACT_DENSE | (extensions[j] << ACT_DENSE_SHIFT);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        tag = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | (1u << ACT_DIV) | (127u << ACT_EXCESS) | 105;
        pressure = 0;
        for (unsigned i = 0; i < 5; ++i) {
            observe_activity(&d, tag, ENTRY_PC, true, 105);
            assert(!d.activity.exit_word);
            ((reg_t *)d.boundary_stack_top)[-2] = i < 3;
            if (i == 4)
                clear_pending_samples(&d);
            observe_activity(&d, 0, ENTRY_PC + 8, false, 1);
            pressure += j ? PRESSURE_LIMIT : 156 + 208;
            assert(d.activity.sum.pressure_x128 == pressure);
            assert(d.activity.sum.excess_x4 == 127 * (i + 1));
        }
    }
    /* A small-table discount defers only one of two reads. It cannot
     * consume pressure for a fourth division or exceed the cap. */
    for (unsigned j = 0; j < 2; ++j) {
        d = (thread_data_t){.instructions = 16, .activity.tables = &tables};
        tls_slots_for(slots, &d, 0, routine);
        uint32_t word = ACT_TABLE | address | 2 | ACT_DENSE | ((j ? 127u : 16u) << ACT_DENSE_SHIFT);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        tag = ACT_TAG | ACT_BRANCH | address | (3u << ACT_DIV) | 16;
        for (unsigned i = 0; i < 3; ++i) {
            observe_activity(&d, tag, ENTRY_PC, true, 16);
            assert(d.activity.successor_pressure == (j ? 0 : 16));
            observe_activity(&d, 0, ENTRY_PC + 8, false, 1);
            assert(d.activity.sum.pressure_x128 ==
                   (j ? PRESSURE_LIMIT * (i + 1) : 296 * (i + 1) - 16 * (i == 2)));
        }
    }
    /* The low bit of the divider allowance has the same position
     * as the marker for two distinct loaded bases. A dividing block
     * never borrows the second-index scratch slot. */
    d = (thread_data_t){.instructions = 16, .activity.tables = &tables};
    tls_slots_for(slots, &d, 0, routine);
    uint32_t table = ACT_TABLE | address | 2;
    slots[RAW_TLS_BOUNDARY_COUNT] =
        (uint64_t)(table | ACT_DENSE | (1u << ACT_DENSE_SHIFT)) << 32;
    tag = ACT_TAG | ACT_BRANCH | address | (1u << ACT_DIV) | 16;
    for (unsigned i = 0; i < 3; ++i) {
        slots[RAW_TLS_SPILL_RCX] = (i + 1) * 1048576;
        observe_activity(&d, tag, ENTRY_PC, true, 16);
        assert(d.activity.exit_word == table);
        observe_activity(&d, 0, ENTRY_PC + 8, false, 1);
        assert(!d.activity.sum.load_delay_x4);
    }
    /* Repeated large moves of the source of a scaled indirect read.
     * Require four moves even after an interruption, a close pair, or
     * a change of PC. */
    d = (thread_data_t){.instructions = 8, .activity.tables = &tables};
    tls_slots_for(slots, &d, 0, routine);
    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_SCALED_READ | 2) << 32;
    tag = ACT_TAG | ACT_BRANCH | address | 8 | (1u << ACT_INDIRECT);
    pressure = 0;
    position = 0;
    for (unsigned i = 0; i < 20; ++i) {
        if (i == 10)
            clear_pending_samples(&d);
        slots[RAW_TLS_SPILL_RCX] = position += (i == 5 ? 32767 : 32768);
        app_pc pc = ENTRY_PC + (i >= 15 ? 8 : 0);
        observe_activity(&d, tag, pc, true, 8);
        observe_activity(&d, 0, pc + 8, false, 1);
        pressure += 80 + (i % 5 == 4 ? 1024 : 0);
        assert(d.activity.sum.pressure_x128 == pressure && d.activity.sum.indirect == i + 1);
        assert(d.activity.sum.addresses == i + 1 && !d.activity.stream_word);
    }
}

/* A common page shift changes the indices, never the hits. */
static void check_comparison_pages(void) {
    const uint64_t step = (uint64_t)LINK_SETS << 12;
    const uint64_t strides[] = {step, (uint64_t)COMPARISON_SLOTS << 12, step + 4096};
    for (unsigned j = 0; j < sizeof(strides) / sizeof(strides[0]); ++j) {
        for (unsigned shift = 0; shift <= 1; ++shift) {
            activity_tables_t t = {0};
            uint64_t start = shift ? UINT64_MAX - 63 * strides[j] - 4095 : 0;
            for (unsigned i = 0; i < 64; ++i)
                assert(comparison_page(&t, start + i * strides[j]));
            for (unsigned i = 0; i < 64; ++i)
                assert(!comparison_page(&t, start + i * strides[j] + 4095));
            assert(comparison_page(&t, shift ? 0 : UINT64_MAX));
            assert(!comparison_page(&t, shift ? 4095 : UINT64_MAX - 4095));
        }
    }

    /* Make both indices collide. Refreshing page zero displaces one
     * first. Four has replaced one in the alternate slot. */
    activity_tables_t t = {0};
    const uint64_t stride = step * COMPARISON_SLOTS;
    for (unsigned i = 0; i < 4; ++i)
        assert(comparison_page(&t, i * stride));
    assert(!comparison_page(&t, 17));
    assert(comparison_page(&t, 4 * stride));
    assert(comparison_page(&t, stride));
    assert(comparison_page(&t, 5 * stride));
    assert(!comparison_page(&t, 0));
    assert(comparison_page(&t, 2 * stride));

    /* A primary hit should refresh recency without overwriting a
     * different alternate entry. Only a primary miss writes there. */
    activity_tables_t u = {0};
    assert(comparison_page(&u, 0));
    assert(comparison_page(&u, (uint64_t)COMPARISON_SLOTS << 12));
    assert(!comparison_page(&u, 0));
    for (unsigned i = 1; i <= 4; ++i)
        assert(comparison_page(&u, i * step));
    assert(comparison_page(&u, 0));
    /* An alternate hit also promotes to the main set. */
    assert(!comparison_page(&u, step));
    assert(comparison_page(&u, step + ((uint64_t)COMPARISON_SLOTS << 12)));
    assert(!comparison_page(&u, step));
}

/* Two long address moves can still refer to a handful of pages.
 * Reused pages retain any separate allowance for an outcome change. */
static void check_comparison_reuse(byte *routine) {
    enum { STEADY, CHANGED, UPDATE, LONG };
    for (unsigned mode = STEADY; mode <= LONG; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        unsigned n = mode == LONG ? ACT_BRANCH_WINDOW : 8;
        uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | n;
        uint32_t word = mode == UPDATE ? ACT_EXIT_UPDATE : ACT_EXIT;
        word |= ((DR_REG_RCX - DR_REG_RAX) << ACT_BASE) | (STREAM_NULL << ACT_INDEX) | 1u;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        for (unsigned j = 0; j < 21; ++j) {
            unsigned start = d.activity.sum.pressure_x128;
            observe_activity(&d, desc, ENTRY_PC, true, n);
            slots[RAW_TLS_SPILL_RCX] = (reg_t)(j == 18 ? 16 : 8 * (j & 1)) << 12;
            bool changed = mode == CHANGED && j >= 19;
            observe_activity(&d, 0, ENTRY_PC + (changed ? 16 : 8), false, 1);
            bool wait = j >= 2 && (j < 17 || j == 18 || (changed && j > 19) ||
                                   mode == UPDATE || mode == LONG);
            unsigned extra = wait ? (128 * 64 + n / 2) / n : changed && j == 19 ? 256 : 0;
            assert(d.activity.sum.pressure_x128 == start + (128 * 3 + n / 2) / n + extra);
            assert(!d.activity.sum.load_delay_x4);
        }
        assert(d.activity.sum.changes == (mode == CHANGED));
    }
}

/* A neighboring value already came from the destination row.
 * Keep one ordinary address sample. A later observation can read
 * that same row without a second charge for a new page. */
static void check_neighbor_read(void *ctx, byte *routine) {
    enum { PREV, NEXT, REVERSED, INDEX, OVERFLOW, REMOTE, SAME, PARTIAL, STACK,
           WIDTH, CLOBBER, SECOND_STORE, SELF, DIVIDE, MISSING };
    for (unsigned mode = PREV; mode <= MISSING; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t eax = opnd_create_reg(DR_REG_EAX), ebx = opnd_create_reg(DR_REG_EBX);
        reg_id_t base = mode == STACK ? DR_REG_RSP : DR_REG_RDX;
        reg_id_t index = mode == INDEX ? DR_REG_RSI : DR_REG_NULL;
        int scale = mode == INDEX ? 4 : 0;
        int disp = mode == NEXT ? 4 : mode == REMOTE ? -8 : mode == SAME ? 0 : -4;
        if (mode == OVERFLOW)
            disp = INT32_MAX - 3;
        opnd_t a = opnd_create_base_disp(DR_REG_RCX, index, scale, 0, OPSZ_4);
        opnd_t b = opnd_create_base_disp(base, index, scale, disp, mode == WIDTH ? OPSZ_2 : OPSZ_4);
        opnd_t out = opnd_create_base_disp(base, index, scale,
                                            mode == OVERFLOW ? INT32_MIN : 0, OPSZ_4);
        instr_t *x = INSTR_CREATE_mov_ld(ctx, eax, a);
        instr_t *y = INSTR_CREATE_mov_ld(ctx, mode == WIDTH ? opnd_create_reg(DR_REG_BX) : ebx, b);
        bool change = mode == PARTIAL || mode == CLOBBER;
        if (change)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(
                mode == PARTIAL ? DR_REG_DL : DR_REG_RCX)));
        instrlist_append(bb, mode == REVERSED ? y : x);
        instrlist_append(bb, mode == REVERSED ? x : y);
        if (mode == DIVIDE)
            instrlist_append(bb, INSTR_CREATE_div_4(ctx, ebx));
        if (mode == SECOND_STORE)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, out, eax));
        if (mode != MISSING)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, out, eax));
        unsigned count = 4 + change + (mode == SECOND_STORE) + (mode == DIVIDE) - (mode == MISSING);
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne,
            opnd_create_pc(mode == SELF ? ENTRY_PC : ENTRY_PC + 64)));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, count, ENTRY_PC, true, &word);
        instrlist_clear_and_destroy(ctx, bb);
        if (mode > INDEX) {
            assert((word & ~ACT_ADDRESS_MASK) != (ACT_NEIGHBOR | 2));
            continue;
        }
        assert(desc == (ACT_TAG | ACT_BRANCH | activity_address(a) | count));
        assert(word == (ACT_NEIGHBOR | activity_address(out) | 2u));
        /* The second address is never a branch target. The path and
         * circuit matchers must see the same two ordinary reads. */
        uint32_t path_desc = desc;
        assert(path_encoding(word, &path_desc) == 2 && path_desc == desc);
        path_desc |= 1u << ACT_DIV;
        assert(path_encoding(word, &path_desc) == word);
        /* Either MOV may consume a pointer from the preceding loop.
         * A different expression or divider tag cannot confirm the hop. */
        const struct {
            opnd_t operand;
            uint32_t next;
            unsigned pairs;
        } cases[] = {
            {a, desc, 1}, {b, desc, 1},
            {OPND_CREATE_MEMPTR(DR_REG_RDI, 0), desc, 0}, {b, path_desc, 0},
        };
        for (unsigned j = 0; j < sizeof(cases) / sizeof(*cases); ++j) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            reg_t *stack = (reg_t *)d.boundary_stack_top;
            locality_site_t chain = {.reg = opnd_get_base(cases[j].operand),
                                     .activity = activity_address(cases[j].operand)};
            /* Equal values do not make two register expressions match. */
            slots[RAW_TLS_SPILL_RCX] = stack[-4] = stack[-6] = 4096;
            assert(locality_sample(&d, locality_tag(3, &chain), ENTRY_PC, 0));
            slots[RAW_TLS_SPILL_RCX] = stack[-4] = stack[-6] = 8192;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            assert(!locality_sample(&d, count, ENTRY_PC + 16, cases[j].next));
            assert(!d.locality.pending_pc);
            assert(d.locality.counts.serial_pairs == cases[j].pairs);
            assert(d.locality.counts.serial_far == cases[j].pairs);
        }
        for (unsigned overlap = 0; overlap <= 1; ++overlap) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            reg_t *stack = (reg_t *)d.boundary_stack_top;
            /* An index can carry both positions across a page boundary. */
            stack[-5] = mode == INDEX ? 1024 : 0;
            unsigned base_pressure = (128 * 5 + count / 2) / count;
            for (unsigned j = 0; j < 3; ++j) {
                unsigned src = overlap ? 7 : 7 + j;
                unsigned dst = overlap ? 7 : 8 + j;
                slots[RAW_TLS_SPILL_RCX] = ((reg_t)src << 12) - 4 * stack[-5];
                stack[-4] = ((reg_t)dst << 12) - 4 * stack[-5];
                d.locality.phase = 16;
                observe_activity(&d, desc, ENTRY_PC, true, count);
                assert(!d.activity.scan.active);
                observe_activity(&d, 0, ENTRY_PC + 20, false, 1);
                assert(d.activity.sum.addresses == j + 1 && d.activity.sum.regions == 1);
                assert(tables.tags[(dst + 1) % REGION_SETS][0] == dst + 1);
                assert(d.activity.sum.pressure_x128 == (j + 1) * (base_pressure + (!overlap ? 256 : 0)));
            }
        }
    }
}

/* The second stream gets a write-allocate observation only when
 * the successor confirms the same dense step for both streams. */
static void check_store_pair(void *ctx, byte *routine) {
    enum { ONE, TWO, STILL, REVERSE, WIDE, OVERLAP, DIFFERENT, EXIT, PENDING, CLIPPED,
           SATURATED, EARLY_STEP, OTHER, TOO_LONG, OMITTED, CHANGED,
           PARTIAL, COPIED_BASE, FAR, LATE_PAIR };
    for (unsigned mode = ONE; mode <= LATE_PAIR; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t eax = opnd_create_reg(DR_REG_EAX);
        opnd_t rcx = opnd_create_reg(DR_REG_RCX), rdx = opnd_create_reg(DR_REG_RDX);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, OPND_CREATE_MEM32(DR_REG_RCX, 0)));
        opnd_t out = OPND_CREATE_MEM32(DR_REG_RDX, 0);
        if (mode == TWO || mode == FAR)
            instrlist_append(bb, INSTR_CREATE_xor(ctx, eax,
                OPND_CREATE_MEM32(DR_REG_RCX, mode == TWO ? -4 : -64)));
        if (mode == CHANGED || mode == PARTIAL)
            instrlist_append(bb, INSTR_CREATE_inc(ctx,
                mode == PARTIAL ? opnd_create_reg(DR_REG_AH) : eax));
        if (mode == COPIED_BASE) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_R8), rdx));
            out = OPND_CREATE_MEM32(DR_REG_R8, 0);
        }
        if (mode == EARLY_STEP) {
            instrlist_append(bb, INSTR_CREATE_add(ctx, rdx, OPND_CREATE_INT8(4)));
            out = OPND_CREATE_MEM32(DR_REG_RDX, -4);
        }
        if (mode == OMITTED) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_R8),
                OPND_CREATE_MEM64(DR_REG_RSP, 8)));
            out = opnd_create_base_disp(DR_REG_R8, DR_REG_RDX, 1, 0, OPSZ_4);
        }
        instrlist_append(bb, INSTR_CREATE_mov_st(ctx, out, eax));
        int delta = mode == WIDE ? 64 : mode == REVERSE ? -4 : 4;
        int other = mode == STILL ? 0 : mode == DIFFERENT ? 2 : delta;
        instrlist_append(bb, INSTR_CREATE_add(ctx, rcx, OPND_CREATE_INT8(delta)));
        if (mode == LATE_PAIR)
            instrlist_append(bb, INSTR_CREATE_xor(ctx, eax, OPND_CREATE_MEM32(DR_REG_RCX, -4)));
        if (mode != EARLY_STEP)
            instrlist_append(bb, INSTR_CREATE_add(ctx, rdx, OPND_CREATE_INT8(other)));
        unsigned count = 5 + (mode == TWO || mode >= OMITTED);
        if (mode == TOO_LONG) {
            while (count < 64) {
                instrlist_append(bb, INSTR_CREATE_nop(ctx));
                ++count;
            }
        }
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne,
            opnd_create_pc(mode == OTHER ? ENTRY_PC + 24 : ENTRY_PC)));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, count, ENTRY_PC, true, &word);
        instrlist_clear_and_destroy(ctx, bb);
        if (mode >= OTHER) {
            assert(!is_write_pair(word, count));
            continue;
        }
        assert(is_write_pair(word, count) && !is_indexed_update(word, count));
        assert((word & 255) == (ACT_WRITE_PAIR | (1 + (mode == TWO))));
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        reg_t *stack = (reg_t *)d.boundary_stack_top;
        bool pending = mode == PENDING || mode == CLIPPED || mode == SATURATED;
        if (pending) {
            observe_region(&d.activity, 8192, true);
            assert(tables.tags[3][0] == ((UINT64_C(1) << 63) | 3));
        }
        for (int visit = 0; visit < 2; ++visit) {
            slots[RAW_TLS_SPILL_RCX] = 4096;
            stack[-4] = mode == OVERLAP ? 4096 : 8192;
            observe_activity(&d, desc, ENTRY_PC, true, count);
            uint64_t pressure = d.activity.sum.pressure_x128;
            unsigned due = mode == CLIPPED ? 13 : mode == SATURATED ? 0 : 256;
            if (due < 256)
                d.activity.stream_room = due;
            slots[RAW_TLS_SPILL_RCX] += delta;
            stack[-4] += other;
            observe_activity(&d, desc, mode == EXIT ? ENTRY_PC + 24 : ENTRY_PC, false, count);
            bool dense = mode == ONE || mode == TWO || mode == REVERSE || mode == EARLY_STEP || pending;
            assert(tables.tags[3][0] == (dense ? 3 : 0));
            assert(d.activity.sum.pressure_x128 == pressure + (dense && !visit ? due : 0));
            assert(d.activity.sum.regions == 1 && d.activity.sum.addresses == (unsigned)visit + 1);
        }
        if (pending) {
            observe_region(&d.activity, 8192, false);
            assert(d.activity.sum.regions == 1 && d.activity.sum.addresses == 3);
            assert(d.activity.sum.write_evictions == 0);
        }
    }
}

/* Swapping either the loads or the comparison operands must
 * preserve the sampled page, including the first visit and ties. */
static void check_comparison_order(void *ctx, byte *routine) {
    for (unsigned order = 0; order < 24; ++order) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t x = opnd_create_reg(DR_REG_EAX), y = opnd_create_reg(DR_REG_ESI);
        bool scaled = order & 4;
        opnd_t lhs = opnd_create_base_disp(DR_REG_RCX, scaled ? DR_REG_RDI : DR_REG_NULL,
                                           scaled ? 4 : 0, 0, OPSZ_4);
        opnd_t rhs = opnd_create_base_disp(DR_REG_RDX, scaled ? DR_REG_RBX : DR_REG_NULL,
                                           scaled ? 8 : 0, 8, OPSZ_4);
        bool lea = order >= 8, narrow = order >= 16;
        unsigned count = lea ? 6 : 4;
        opnd_t first = lhs, second = rhs;
        if (lea) {
            opnd_set_size(&lhs, OPSZ_lea);
            opnd_set_size(&rhs, OPSZ_lea);
            instrlist_append(bb, INSTR_CREATE_lea(ctx, opnd_create_reg(narrow ? DR_REG_R8D : DR_REG_R8), lhs));
            instrlist_append(bb, INSTR_CREATE_lea(ctx, opnd_create_reg(DR_REG_R9), rhs));
            first = OPND_CREATE_MEM32(DR_REG_R8, 0);
            second = OPND_CREATE_MEM32(DR_REG_R9, 0);
        }
        instr_t *a = INSTR_CREATE_mov_ld(ctx, x, first);
        instr_t *b = INSTR_CREATE_mov_ld(ctx, y, second);
        instrlist_append(bb, order & 1 ? b : a);
        instrlist_append(bb, order & 1 ? a : b);
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, order & 2 ? y : x, order & 2 ? x : y));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jnbe, opnd_create_pc(ENTRY_PC + 32)));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, count, ENTRY_PC, true, &word);
        uint32_t u = activity_address(lhs), v = activity_address(rhs);
        if (narrow) {
            assert(!two_compared_reads(word));
            instrlist_clear_and_destroy(ctx, bb);
            continue;
        }
        assert(desc == (ACT_TAG | ACT_BRANCH | (order & 2 ? u : v) | count));
        assert(word == (ACT_TWO_READS | 2u | (order & 2 ? v : u)));
        instrlist_clear_and_destroy(ctx, bb);
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        unsigned left[] = {42, 42, 42, 42, 44, 56, 70};
        unsigned right[] = {1000, 1010, 1020, 1030, 1032, 1032, 1032};
        for (unsigned j = 0; j < sizeof(left)/sizeof(left[0]); ++j) {
            reg_t *stack = (reg_t *)d.boundary_stack_top;
            stack[-6] = scaled ? (j + 1) * 2048 : 0;  /* RDI */
            stack[-11] = scaled ? (j + 2) * 1024 : 0; /* RBX */
            slots[RAW_TLS_SPILL_RCX] = ((uint64_t)left[j] << 12) - 4 * stack[-6];
            stack[-4] = ((uint64_t)right[j] << 12) - 8 * stack[-11];
            observe_activity(&d, desc, ENTRY_PC, true, count);
            slots[RAW_TLS_SPILL_RCX] = stack[-4] = 0;
            assert(d.activity.sum.addresses == j);
            observe_activity(&d, 0, ENTRY_PC + 8, false, 1);
            unsigned page = j >= 1 && j <= 3 ? right[j] : left[j];
            assert(d.activity.sum.addresses == j + 1 && d.activity.sum.regions == j + 1);
            assert(tables.tags[(page + 1) % REGION_SETS][0] == page + 1);
            unsigned waits = (j >= 2) + (j >= 3) + (j >= 6);
            unsigned base = (128 * 5 + count / 2) / count;
            unsigned wait = (128 * 4 * 16 + count / 2) / count;
            if (wait > PRESSURE_LIMIT - base)
                wait = PRESSURE_LIMIT - base;
            assert(d.activity.sum.pressure_x128 == (j + 1) * base + waits * wait);
        }
    }
}

/* Folding one load into CMP preserves the two entry operands. */
static void check_memory_comparison(void *ctx) {
    enum { MEMORY_FIRST, MEMORY_SECOND, LITERAL, STACK, STALE, PARTIAL, DIFFERENT, DEPENDENT };
    for (int k = MEMORY_FIRST; k <= DEPENDENT; ++k) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t first = opnd_create_base_disp(DR_REG_R8, DR_REG_RDX, 4, 0, OPSZ_4);
        opnd_t second = opnd_create_base_disp(k == STACK ? DR_REG_RSP :
                             k == DEPENDENT ? DR_REG_RAX : DR_REG_RDI, DR_REG_RDX, 4, 8, OPSZ_4);
        opnd_t value = opnd_create_reg(DR_REG_EAX);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, value, first));
        int count = 3;
        if (k == STALE || k == PARTIAL || k == LITERAL) {
            reg_id_t dest = k == STALE ? DR_REG_EAX : k == PARTIAL ? DR_REG_EDI : DR_REG_R10D;
            instrlist_append(bb, INSTR_CREATE_mov_imm(ctx, opnd_create_reg(dest), OPND_CREATE_INT32(1)));
            ++count;
        }
        if (k == DIFFERENT)
            value = opnd_create_reg(DR_REG_ECX);
        bool swap = k == MEMORY_FIRST;
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, swap ? second : value, swap ? value : second));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jb, opnd_create_pc(ENTRY_PC - 25)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, count, ENTRY_PC, true, &word);
        if (k <= LITERAL) {
            assert(word == (ACT_TWO_READS | 2u | activity_address(swap ? second : first)));
            assert((desc & ACT_ADDRESS_MASK) == activity_address(swap ? first : second));
        } else {
            assert(!two_compared_reads(word));
        }
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* Keep the lookup when a two-instruction compare falls through to
 * another test. Only the first transfer is eligible for overlap. */
static void check_read_guards(void *ctx, byte *routine) {
    enum { SAME, TAIL, CLOSE, FAR, TAKEN, LATCH, MEMORY_LATCH, DIFF, UNKNOWN, DIRECT_TARGET, WRITES, CHANGE };
    for (unsigned mode = SAME; mode <= CHANGE; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t src = OPND_CREATE_MEM32(DR_REG_RCX, 4);
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, src, opnd_create_reg(DR_REG_EAX)));
        app_pc to = ENTRY_PC + (mode == DIRECT_TARGET ? 9 : 60);
        instr_t *branch = mode == WRITES ? INSTR_CREATE_loopne(ctx, opnd_create_pc(to)) :
                            INSTR_CREATE_jcc(ctx, OP_je, opnd_create_pc(to));
        instrlist_append(bb, branch);
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        if (mode != UNKNOWN)
            instr_set_translation(branch, ENTRY_PC + 3);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, 2, ENTRY_PC, true, &word);
        assert(desc == (ACT_TAG | ACT_BRANCH | activity_address(src) | 2));
        assert(path_encoding(word, &desc) == (ACT_LOOKUP | 1));
        bool tagged = mode != UNKNOWN && mode != DIRECT_TARGET && mode != WRITES;
        assert(word == (tagged ? (ACT_CHECK_READ | 1u | (9u << ACT_BASE)) : (ACT_LOOKUP | 1u)));
        uint32_t tail = word;
        if (mode == MEMORY_LATCH || mode == CLOSE || mode == FAR) {
            /* The second check can branch back to the first, to
             * another nearby block, or far beyond a 5-bit span. */
            app_pc successor = ENTRY_PC + 9;
            app_pc back = mode == MEMORY_LATCH ? ENTRY_PC :
                          mode == CLOSE ? ENTRY_PC - 4 : ENTRY_PC - 32;
            instr_set_translation(instrlist_first_app(bb), successor);
            instr_set_translation(branch, successor + 3);
            instr_set_target(branch, opnd_create_pc(back));
            assert(activity_tag(ctx, bb, 2, successor, true, &tail) == desc);
            assert(path_encoding(tail, &desc) == (ACT_LOOKUP | 1));
        }
        instrlist_clear_and_destroy(ctx, bb);
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        uint32_t next = desc;
        if (mode == DIFF)
            next ^= 2u << ACT_BASE;
        app_pc pc = ENTRY_PC + (mode == TAKEN ? 60 : 9);
        if (mode == TAIL || mode == LATCH) {
            next = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 3;
            tail = ACT_TARGET | ((ACT_TARGET_BIAS + (mode == LATCH ? -9 : 20)) << ACT_BASE);
        }
        branch_slot_t *slot = &tables.history[branch_slot(ENTRY_PC)];
        for (unsigned j = 0; j < 20; ++j) {
            unsigned start = d.activity.sum.pressure_x128;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            observe_activity(&d, desc, ENTRY_PC, true, 2);
            bool discount = (j >= 17 && mode <= FAR) || (j == 17 && mode == CHANGE);
            assert(d.activity.sum.pressure_x128 == start + (discount ? 128 : 192));
            if (mode == CHANGE && j == 17)
                tail = 0;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)tail << 32;
            observe_activity(&d, next, pc, false, next & 255);
            if (mode == CHANGE && j >= 17)
                assert(!slot->checks);
        }
        assert(d.activity.sum.addresses == 20 && d.activity.sum.branch_pairs == 19);
    }
}

/* Align the first circuit probe and its branch-change threshold with
 * a completed input adjustment. Leave later probes and skipped targets
 * alone. Account for every pre-input sample and change in all cases. */
static void check_startup_probe(byte *routine) {
    enum { FIRST, ACTIVE, PENDING, SKIP };
    for (unsigned mode = FIRST; mode <= SKIP; ++mode) {
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        activity_tables_t tables = {0};
        thread_data_t d = {.instructions = 600000, .locality.next = 600000, .locality.phase = 17,
                           .activity.tables = &tables};
        d.locality.align_steps = mode == PENDING ? 2 : 1;
        d.locality.align_target = d.instructions + (mode == SKIP ? 1 : d.locality.align_steps * 4096);
        activity_state_t *s = &d.activity;
        s->sum.blocks = 143;
        s->sum.changes = 7;
        if (mode == ACTIVE) {
            s->sum.blocks += CIRCUIT_GAP;
            s->sum.changes += CIRCUIT_CHANGES;
            s->circuit_at = CIRCUIT_GAP;
            s->circuit_changes = CIRCUIT_CHANGES;
            s->circuit_wait = 300;
        }
        tls_slots_for(slots, &d, 0, routine);
        tls_callback(&d, 3, 3, ENTRY_PC);
        assert(d.instructions == 600003 && d.locality.align_steps == (mode == PENDING));
        assert(s->sum.blocks == 144 + (mode == ACTIVE ? CIRCUIT_GAP : 0));
        assert(s->sum.changes == 7 + (mode == ACTIVE ? CIRCUIT_CHANGES : 0));
        assert(s->circuit_at == (mode == FIRST ? 144 : mode == ACTIVE ? CIRCUIT_GAP : 0));
        assert(s->circuit_changes == (mode == FIRST ? 7 : mode == ACTIVE ? CIRCUIT_CHANGES : 0));
        assert(s->circuit_wait == (mode == ACTIVE ? 300 : 0));
        assert((d.locality.phase == 1) == (mode == FIRST || mode == ACTIVE));
    }
}

/* Compare two values from one record. The two independent loads may
 * use the original pointer, the computed one, or one of each. A short
 * jump also fits ACT_TARGET, but the address has priority. */
/* Equivalent base-plus-index forms are recoverable at entry.
 * A partial, nonconstant, or unrepresentable definition is not. */
static void check_comparison_arithmetic(void *ctx) {
    enum { PLAIN, ADJUST, OFFSET, PLUS, SCALED, REVERSED, REPEATED, MASKED,
           TOO_LARGE, VARIABLE, DIFFERENCE, NARROW, STACK, THREE, BOTH };
    for (unsigned mode = PLAIN; mode <= BOTH; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t base = opnd_create_reg(DR_REG_RBX), tmp = opnd_create_reg(DR_REG_RDI);
        opnd_t idx = opnd_create_reg(DR_REG_R10);
        bool reverse = mode == REVERSED;
        bool scaled = mode >= SCALED && mode != DIFFERENCE && mode != NARROW &&
                      mode != STACK && mode != THREE;
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, tmp, reverse ? idx : base));
        if (mode == ADJUST) {
            instrlist_append(bb, INSTR_CREATE_inc(ctx, tmp));
            instrlist_append(bb, INSTR_CREATE_dec(ctx, tmp));
        } else if (mode == OFFSET) {
            instrlist_append(bb, INSTR_CREATE_add(ctx, tmp, OPND_CREATE_INT8(33)));
            instrlist_append(bb, INSTR_CREATE_sub(ctx, tmp, OPND_CREATE_INT8(1)));
        } else if (mode >= PLUS) {
            opnd_t shift = reverse || mode == BOTH ? tmp : idx;
            if (scaled) {
                opnd_t amount = mode == VARIABLE ? opnd_create_reg(DR_REG_CL) :
                    OPND_CREATE_INT8(mode == TOO_LARGE ? 4 : mode == REPEATED ? 1 :
                                     mode == MASKED ? 66 : 2);
                instrlist_append(bb, INSTR_CREATE_shl(ctx, shift, amount));
                if (mode == REPEATED)
                    instrlist_append(bb, INSTR_CREATE_shl(ctx, shift, OPND_CREATE_INT8(1)));
            }
            if (mode == NARROW)
                instrlist_append(bb, INSTR_CREATE_add(ctx, opnd_create_reg(DR_REG_EDI),
                                                      opnd_create_reg(DR_REG_R10D)));
            else if (mode == DIFFERENCE)
                instrlist_append(bb, INSTR_CREATE_sub(ctx, tmp, idx));
            else {
                opnd_t extra = reverse ? base : mode == STACK ? opnd_create_reg(DR_REG_RSP) :
                               mode == BOTH ? tmp : idx;
                instrlist_append(bb, INSTR_CREATE_add(ctx, tmp, extra));
            }
        }
        opnd_t source = opnd_create_base_disp(DR_REG_RDI, mode == THREE ? DR_REG_R9 : DR_REG_NULL,
                                               mode == THREE ? 1 : 0, 8, OPSZ_8);
        instr_t *read = INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RAX), source);
        instrlist_append(bb, read);
        uint32_t key = ACT_NO_ADDRESS;
        bool known = comparison_address(read, &key);
        assert(known == (mode <= MASKED));
        if (known) {
            opnd_t want = opnd_create_base_disp(DR_REG_RBX, mode < PLUS ? DR_REG_NULL : DR_REG_R10,
                                                mode < PLUS ? 0 : scaled ? 4 : 1, 0, OPSZ_8);
            assert(key == activity_address(want));
        } else
            assert(key == ACT_NO_ADDRESS);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_compared_values(void *ctx) {
    enum { DIRECT, COMPUTED, MIXED, REVERSED, SCALED, ONE_CLOBBER, TWO_CLOBBERS,
           FALLBACK, BOTH_LOST, NARROW_CMP, CLOBBER, STORE, STACK, IMMEDIATE, WRITE_BRANCH, NO_FLAGS, SHARED };
    for (unsigned mode = DIRECT; mode <= SHARED; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t rax = opnd_create_reg(DR_REG_RAX), rdx = opnd_create_reg(DR_REG_RDX);
        opnd_t rdi = opnd_create_reg(DR_REG_RDI), rbx = opnd_create_reg(DR_REG_RBX);
        bool first = mode != DIRECT && mode != MIXED;
        bool second = mode != DIRECT && mode != REVERSED;
        bool unknown = mode == FALLBACK || mode == BOTH_LOST;
        bool late = unknown || mode == ONE_CLOBBER || mode == TWO_CLOBBERS;
        reg_id_t index = mode == SCALED ? DR_REG_R9 : DR_REG_NULL;
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rdi, rbx));
        /* A register subtraction cannot be undone at entry. Check
         * the surviving address at the successor in that case. */
        instrlist_append(bb, unknown ? INSTR_CREATE_sub(ctx, rdi, opnd_create_reg(DR_REG_R8)) :
                                       INSTR_CREATE_add(ctx, rdi, OPND_CREATE_INT8(32)));
        opnd_t a = opnd_create_base_disp(mode == STACK ? DR_REG_RSP : first ? DR_REG_RDI : DR_REG_RBX,
                                         index, mode == SCALED ? 4 : 0, first ? -32 : 0, OPSZ_8);
        if (late) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_RSI), rdi));
        }
        opnd_t b = opnd_create_base_disp(late ? DR_REG_RSI : second ? DR_REG_RDI : DR_REG_RBX,
                                         index, mode == SCALED ? 4 : 0, second ? -24 : 8, OPSZ_8);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rax, a));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rdx, b));
        unsigned n = 6;
        if (late) {
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_ESI)));
            n += 2;
        }
        if (mode == BOTH_LOST || mode == TWO_CLOBBERS || mode == CLOBBER) {
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(
                mode == CLOBBER ? DR_REG_AL : DR_REG_DIL)));
            ++n;
        }
        if (mode == STORE) {
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, b, rdx));
            ++n;
        }
        opnd_t x = mode == NARROW_CMP ? opnd_create_reg(DR_REG_EAX) : rax;
        opnd_t y = mode == NARROW_CMP ? opnd_create_reg(DR_REG_EDX) :
                   mode == IMMEDIATE ? OPND_CREATE_INT32(8) : mode == SHARED ? rax : rdx;
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, x, y));
        opnd_t to = opnd_create_pc(ENTRY_PC + 64);
        instrlist_append(bb, mode == WRITE_BRANCH ? INSTR_CREATE_loopne(ctx, to) :
                             mode == NO_FLAGS ? INSTR_CREATE_jecxz(ctx, to) :
                                                INSTR_CREATE_jcc(ctx, OP_jne, to));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
        if (mode <= TWO_CLOBBERS) {
            /* The two constant adjustments cancel. Both loads are based on
             * RBX at entry even if both temporaries are killed later. */
            uint32_t expected = activity_address(opnd_create_base_disp(
                DR_REG_RBX, index, mode == SCALED ? 4 : 0, 0, OPSZ_8));
            assert((desc & ACT_ADDRESS_MASK) == expected);
            assert(word == (ACT_TWO_READS | expected | 2u));
        } else if (mode == FALLBACK) {
            assert((desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS);
            assert(word == (ACT_COMPUTE | ACT_LOOKUP | activity_address(a) | 2u));
        } else {
            assert((word & (ACT_TABLE | ACT_DENSE_MASK)) != (ACT_COMPUTE | ACT_LOOKUP));
        }
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* Only opposite large steps between the same plain, stationary
 * read site can reveal an independent page wait. */
static void check_distributed_samples(byte *routine) {
    enum { SMALLEST, LARGE, REVISIT, SHORT, SAME, SELF, MOVED, TWO, OLD, LIMIT,
           SKIP, CLEARED, RESET, ALIAS, WRAP, INDEXED };
    enum { STEP = 524288 };
    for (unsigned mode = SMALLEST; mode <= INDEXED; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 1, .instructions = 8};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        unsigned base = DR_REG_RCX - DR_REG_RAX;
        unsigned index = mode == INDEXED ? base : STREAM_NULL;
        uint32_t addr = (base << ACT_BASE) | (index << ACT_INDEX);
        uint32_t tag = ACT_TAG | ACT_BRANCH | addr | 8;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(mode == TWO ? 2 : 1) << 32;
        reg_t values[] = {0, 10 * STEP, 9 * STEP};
        if (mode == LARGE)
            values[2] = 2 * STEP;
        if (mode == REVISIT)
            values[2] = 0;
        if (mode == SAME)
            values[2] = 11 * STEP;
        if (mode == WRAP) {
            values[0] = (reg_t)0 - STEP;
            values[1] = 0;
            values[2] = STEP;
        }
        if (mode == SHORT)
            ++values[2];
        for (unsigned i = 0; i < 3; ++i) {
            if (i == 2 && mode == RESET)
                clear_pending_samples(&d);
            if (i == 2 && (mode == OLD || mode == LIMIT))
                d.activity.sum.blocks += HOP_AGE - (mode == LIMIT);
            app_pc from = ENTRY_PC + (mode == ALIAS && i == 2 ? 2 * LINK_SETS : 0);
            slots[RAW_TLS_SPILL_RCX] = values[i];
            observe_activity(&d, tag, from, true, 8);
            assert(!d.activity.sum.load_delay_x4);
            if (mode == MOVED && i == 1)
                ++slots[RAW_TLS_SPILL_RCX];
            if (mode == CLEARED && i == 2)
                clear_pending_samples(&d);
            app_pc to = mode == SELF && i == 2 ? from : ENTRY_PC + 40;
            observe_activity(&d, 0, mode == SKIP && i == 2 ? NULL : to, false, 1);
            assert(!d.activity.base_desc);
        }
        unsigned cost = mode == LARGE ? 256 : mode == SMALLEST || mode == LIMIT ? 128 : 0;
        assert(d.activity.sum.load_delay_x4 == cost);
    }
}

/* A pair of reads may use the same key stream even when an LEA
 * separates it from the entry registers. Do not infer the key from
 * a partial definition, a spill, or a sum needing three registers. */
static void check_comparison_keys(void *ctx) {
    enum { DIRECT, DISPLACED, SCALED, MOVED, ADJUST, SPILL, WRITTEN, ALIAS, NARROW, THIRD, NO_FLAGS };
    for (unsigned mode = DIRECT; mode <= NO_FLAGS; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t rax = opnd_create_reg(DR_REG_RAX);
        opnd_t rdi = opnd_create_reg(DR_REG_RDI);
        opnd_t rsi = opnd_create_reg(DR_REG_RSI);
        opnd_t spill = OPND_CREATE_MEM64(DR_REG_RSP, 16);
        unsigned count = 3;
        bool scaled = mode == SCALED || mode == MOVED || mode == THIRD;
        opnd_t key = opnd_create_base_disp(DR_REG_RSI, scaled ? DR_REG_R8 : DR_REG_NULL,
                                          scaled ? 4 : 0, 8, OPSZ_lea);
        opnd_t cell = opnd_create_base_disp(DR_REG_RBX, DR_REG_RAX, 1, 0, OPSZ_1);
        bool stack = mode == SPILL || mode == WRITTEN || mode == ALIAS;
        if (mode == ADJUST) {
            instrlist_append(bb, INSTR_CREATE_lea(ctx, opnd_create_reg(DR_REG_RSP),
                opnd_create_base_disp(DR_REG_RSP, DR_REG_NULL, 0, -16, OPSZ_lea)));
            ++count;
        } else if (mode == ALIAS) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_R11),
                                                     opnd_create_reg(DR_REG_RSP)));
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, OPND_CREATE_MEM64(DR_REG_R11, 16), rsi));
            count += 2;
        } else if (mode == WRITTEN) {
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, spill, rsi));
            ++count;
        }
        if (stack) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rax, spill));
        } else {
            if (mode != DIRECT) {
                opnd_t to = mode == NARROW ? opnd_create_reg(DR_REG_EDI) : rdi;
                instrlist_append(bb, INSTR_CREATE_lea(ctx, to, key));
                ++count;
            }
            if (mode == MOVED) {
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, rsi, rdi));
                ++count;
            }
            opnd_t src = opnd_create_base_disp(mode == DIRECT || mode == MOVED ? DR_REG_RSI : DR_REG_RDI,
                                              mode == THIRD ? DR_REG_R9 : DR_REG_NULL,
                                              mode == THIRD ? 1 : 0, -8, OPSZ_4);
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_EAX), src));
        }
        instrlist_append(bb, INSTR_CREATE_test(ctx, cell, OPND_CREATE_INT8(1)));
        opnd_t to = opnd_create_pc(ENTRY_PC + 32);
        instrlist_append(bb, mode == NO_FLAGS ? INSTR_CREATE_jecxz(ctx, to) :
                                                INSTR_CREATE_jcc(ctx, OP_jne, to));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, count, ENTRY_PC, true, &word);
        bool known = mode <= ADJUST;
        assert((desc & ACT_ADDRESS_MASK) == (known ? activity_address(key) : ACT_NO_ADDRESS));
        uint32_t kind = known ? ACT_TABLE | ACT_LOOKUP :
                        mode == SPILL || mode == NO_FLAGS ? ACT_TRAVERSAL : ACT_INDIRECT_CMP;
        assert(word == (kind | activity_address(cell) | 2));
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* An unkeyed comparison gets one allowance after two far moves,
 * a half-megabyte step, and insertion in the comparison history. */
static void check_unkeyed_samples(byte *routine) {
    uint32_t address = ((DR_REG_RCX - DR_REG_RAX) << ACT_BASE) | (STREAM_NULL << ACT_INDEX);
    uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | (1u << ACT_INDIRECT) | 8;
    for (unsigned ordinary = 0; ordinary <= 1; ++ordinary) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        uint32_t kind = ordinary ? ACT_TRAVERSAL : ACT_INDIRECT_CMP;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(kind | address | 2) << 32;
        unsigned steps[] = {0, 32767, 524288, 524287, 524288, 1048576, 0, 524288, 524288};
        unsigned misses[] = {0, 0, 0, 0, 1, 2, 2, 2, 3};
        reg_t value = 0;
        for (unsigned j = 0; j < sizeof(steps)/sizeof(steps[0]); ++j) {
            observe_activity(&d, desc, ENTRY_PC, true, 8);
            assert(!d.activity.traversal);
            slots[RAW_TLS_SPILL_RCX] = value += steps[j];
            observe_activity(&d, 0, ENTRY_PC + 8, false, 1);
            assert(d.activity.sum.load_delay_x4 == (ordinary ? 0 : 32 * misses[j]));
            assert(d.activity.sum.pressure_x128 == 80 * (j + 1));
        }
        /* Freshly revisiting the previous page or clearing the pending
         * observation must not introduce another wait. */
        observe_activity(&d, desc, ENTRY_PC, true, 8);
        slots[RAW_TLS_SPILL_RCX] = value - 524288;
        observe_activity(&d, 0, ENTRY_PC + 8, false, 1);
        observe_activity(&d, desc, ENTRY_PC, true, 8);
        clear_pending_samples(&d);
        slots[RAW_TLS_SPILL_RCX] = value + 4194304;
        observe_activity(&d, 0, ENTRY_PC + 8, false, 1);
        assert(d.activity.sum.load_delay_x4 == (ordinary ? 0 : 96));
    }
}

/* Each short conditional jump owns its outcome, including the
 * one-instruction block that reuses the preceding flags. */
static void check_adjacent_jumps(byte *routine) {
    for (unsigned off = 0; off < 4; ++off) {
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 1;
        for (unsigned j = 0; j < 3; ++j) {
            for (unsigned k = 0; k < 2; ++k) {
                app_pc pc = ENTRY_PC + off + 2 * k;
                slots[RAW_TLS_BOUNDARY_COUNT] = 0;
                observe_activity(&d, desc, pc, true, 1);
                observe_activity(&d, 0, pc + (j == 2 && k ? 8 : 2), false, 1);
            }
            assert(d.activity.sum.branch_pairs == j * 2);
            assert(d.activity.sum.changes == (j == 2));
            assert(d.activity.sum.pressure_x128 == 2 * (j + 1) * 128 +
                   (j == 2 ? PRESSURE_LIMIT - 128 : 0));
        }
    }
}

/* The displacement must agree with the dynamic instruction count,
 * including direction. Never let an address wrap bridge two areas. */
static void check_fill_extent(void) {
    activity_state_t s = {.stream_count = 8, .fill_gap = 4096, .sum.blocks = 1};
    s.fill_from = 8192;
    s.stream_base[0] = 8192 + 32768;
    extend_fill(&s, (uint64_t)-64, 64);
    assert(!s.fill_tick);
    --s.fill_gap;
    extend_fill(&s, 64, 64);
    assert(!s.fill_tick);
    ++s.fill_gap;
    extend_fill(&s, 128, 128);
    assert(!s.fill_tick);
    extend_fill(&s, 64, 64);
    assert(recent_fill(&s, 8192));
    assert(!recent_fill(&s, 8191) && !recent_fill(&s, 8192 + 32769));
    s.fill_from = s.stream_base[0];
    s.stream_base[0] = 8192;
    ++s.sum.blocks;
    extend_fill(&s, -64, 64);
    assert(s.fill_tick == 2);
    /* A second pass over a short prefix must not keep the whole
     * range alive. It can start a new, smaller range after expiry. */
    ++s.sum.blocks;
    s.fill_gap = 2048;
    s.fill_from = 8192;
    s.stream_base[0] = 8192 + 16384;
    extend_fill(&s, 64, 64);
    assert(s.fill_tick == 2);
    s.sum.blocks = 2 + REGION_SETS * REGION_WAYS;
    assert(recent_fill(&s, 8192 + 32768));
    ++s.sum.blocks;
    assert(!recent_fill(&s, 8192 + 32768));
    extend_fill(&s, 64, 64);
    assert(recent_fill(&s, 8192) && !recent_fill(&s, 8192 + 32768));
    ++s.sum.blocks;
    s.fill_from = s.stream_base[0];
    s.stream_base[0] = 8192 + 32768;
    extend_fill(&s, 64, 64);
    assert(recent_fill(&s, 8192) && recent_fill(&s, 8192 + 32768));
    assert(s.fill_tick + 1 == s.sum.blocks);
    s.fill_gap = 4096;
    s.fill_from = UINT64_MAX - 32767;
    s.stream_base[0] = 0;
    extend_fill(&s, 64, 64);
    assert(!recent_fill(&s, 0));
    s.fill_from = 0;
    s.stream_base[0] = 257 * 512;
    extend_fill(&s, 257, 257);
    assert(!recent_fill(&s, 0));
    assert(s.sweep_floor_x4 == 256);
    assert(s.swept_lo == 8192 && s.swept_hi == 8192 + 32768);
    /* Disjoint intervals leave the hole unpaid. Revisiting a buffer
     * or later filling that hole does not re-open the range. */
    thread_data_t d = {0};
    note_sweep(&d.activity, 16384, 32768);
    note_sweep(&d.activity, 65536, 81920);
    assert(d.activity.sweep_floor_x4 == 256);
    clear_pending_samples(&d);
    note_sweep(&d.activity, 32768, 65536);
    note_sweep(&d.activity, 16384, 32768);
    assert(d.activity.sweep_floor_x4 == 256);
    note_sweep(&d.activity, 8192, 90112);
    assert(d.activity.sweep_floor_x4 == 384);
    note_sweep(&d.activity, 0, 16384);
    note_sweep(&d.activity, 81920, 98304);
    assert(d.activity.sweep_floor_x4 == 512);
    note_sweep(&d.activity, 98304, 98304 + 127);
    assert(d.activity.sweep_floor_x4 == 512);
    note_sweep(&d.activity, UINT64_MAX - (1u << 20), UINT64_MAX);
    assert(d.activity.sweep_floor_x4 == 512 + PRESSURE_LIMIT);
    note_sweep(&d.activity, 0, UINT64_MAX);
    assert(d.activity.sweep_floor_x4 == 512 + PRESSURE_LIMIT);
    /* Large strides can hit the charge cap without shortening the
     * actual prefix. Rolling over a boundary must price both pieces
     * and ignore a sampled interval that has already been covered. */
    const uint64_t page = 2u << 20;
    activity_state_t capped = {0};
    note_sweep(&capped, 0, page / 2);
    assert(capped.sweep_floor_x4 == PRESSURE_LIMIT);
    for (unsigned j = 4; j < 8; ++j)
        note_sweep(&capped, j * page / 8, (j + 1) * page / 8);
    note_sweep(&capped, page, page + 512);
    assert(capped.sweep_floor_x4 == 5 * PRESSURE_LIMIT + 1);
    activity_state_t mixed = {0};
    note_sweep(&mixed, 0, page - 128);
    note_sweep(&mixed, page - 512, page + 512);
    assert(mixed.sweep_floor_x4 == PRESSURE_LIMIT + 2);
    activity_state_t small = {0};
    note_sweep(&small, 0, page - 128);
    note_sweep(&small, page - 128, page - 1);
    note_sweep(&small, page - 1, page + 511);
    assert(small.sweep_floor_x4 == PRESSURE_LIMIT);
    note_sweep(&small, page + 511, page + 1023);
    assert(small.sweep_floor_x4 == PRESSURE_LIMIT + 1);
    /* A dense stride can charge a write. It cannot mark the region
     * as warm for a distant comparison. */
    for (unsigned step = 1; step <= 32; step *= 2) {
        activity_state_t dense = {.stream_count = 4, .fill_gap = 4096, .sum.blocks = 2};
        dense.stream_base[0] = 1024 * step;
        extend_fill(&dense, step, step);
        assert(!dense.fill_tick && dense.sweep_floor_x4 == 8 * step);
    }
    for (unsigned n = 7; n <= 10; ++n) {
        activity_state_t p = {.stream_count = n, .sum.blocks = 1};
        p.fill_gap = 4096 / n * n;
        p.stream_base[0] = 64 * (4096 / n);
        extend_fill(&p, 64, 64);
        assert(recent_fill(&p, 0) && recent_fill(&p, p.stream_base[0]));
    }
}

/* The write range can only shorten a distant comparison. It cannot
 * turn an update or a comparison on an unrelated page into a hit. */
static void check_fill_comparisons(byte *routine) {
    enum { WARM, BOUNDARY, LARGER, DISPLACED, UPDATE, UNSEEN, OUTSIDE, EXPIRED, NO_FILL };
    const unsigned mib = 1u << 20;
    const uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 3;
    const unsigned steps[] = {32768, 65536, mib / 4, mib / 2 - 1, mib / 2, mib, 2 * mib, 4 * mib};
    for (unsigned mode = WARM; mode <= NO_FILL; ++mode) {
        for (unsigned setup = 0; setup < 4; ++setup) {
            unsigned changed = setup & 1, cached = setup & 2;
            for (unsigned j = 0; j < sizeof(steps) / sizeof(steps[0]); ++j) {
                unsigned step = steps[j];
                activity_tables_t tables = {0};
                thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
                reg_t slots[RAW_TLS_LIVE_SLOTS];
                tls_slots_for(slots, &d, 0, routine);
                uint32_t addr = (1u << ACT_BASE) | (STREAM_NULL << ACT_INDEX);
                uint32_t tag = mode == UPDATE ? ACT_EXIT_UPDATE : ACT_EXIT;
                if (mode != DISPLACED && mode != UPDATE)
                    addr |= ACT_EXACT_BASE;
                uint32_t word = tag | addr | 1;
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
                unsigned i = branch_slot(ENTRY_PC), k = ((ptr_uint_t)ENTRY_PC >> 2) % EXIT_SLOTS;
                tables.history[i].from = ENTRY_PC;
                tables.history[i].to = ENTRY_PC + 32;
                activity_state_t *s = &d.activity;
                unsigned age = REGION_SETS * REGION_WAYS;
                s->fill_tick = mode == NO_FILL ? 0 : 41;
                s->sum.blocks = 40 + (mode == EXPIRED ? age + 1 : mode == BOUNDARY ? age : 1);
                s->fill_lo = mib;
                s->fill_hi = s->fill_lo + (mode == LARGER ? 16 : 8) * mib;
                uint64_t x = mode == UNSEEN ? s->fill_lo - 1 : mode == OUTSIDE ? s->fill_hi : s->fill_lo;
                tables.exits[k].pc = ENTRY_PC;
                tables.exits[k].address = x;
                slots[RAW_TLS_SPILL_RCX] = x + step;
                if (cached)
                    assert(comparison_page(&tables, x + step));
                s->exit_seen = s->exit_far = 1u << k;
                observe_activity(&d, desc, ENTRY_PC, true, 3);
                assert(s->compare_pending == (mode != UPDATE));
                observe_activity(&d, 0, ENTRY_PC + (changed ? 64 : 32), false, 1);
                unsigned cycles = step >= 4 * mib ? 128 : step >= mib ? 64 : step >= mib / 2 ? 32 : 16;
                if (mode == WARM || mode == BOUNDARY)
                    cycles = 16;
                if (mode == LARGER && cycles > 32)
                    cycles = 32;
                bool local = cached && step < mib / 2 &&
                             (mode == WARM || mode == BOUNDARY || mode == LARGER);
                unsigned delay = cached ? 0 : (16 * (cycles - 16) + 1) / 3;
                if (changed && mode != UPDATE && !local)
                    delay += 48;
                /* When no wait consumes the pressure budget, charge
                 * the changing branch there instead of in load delay. */
                unsigned pressure = local ? 128 + (changed ? 1536 : 0) : PRESSURE_LIMIT;
                assert(s->sum.pressure_x128 == pressure && s->sum.changes == changed);
                assert(s->sum.load_delay_x4 == delay);
            }
        }
    }
}

/* A memory update may precede an unrelated branch on a register.
 * Preserve the memory observation without treating it as CMP. */
/* A SIB without an index can carry ignored scale bits. Only a true
 * zero-displacement base may acquire the fill-comparison tag. */
static void check_comparison_base(void *ctx) {
    byte code[][4] = {
        {0x39, 0x00},               /* (%rax) */
        {0x39, 0x04, 0x60},         /* (%rax) with ignored scale */
        {0x39, 0x40, 0x04},         /* 4(%rax) */
        {0x39, 0x44, 0x60, 0x04},   /* 4(%rax) with ignored scale */
        {0x39, 0x04, 0x50},         /* (%rax,%rdx,2) */
    };
    for (unsigned i = 0; i < sizeof(code) / sizeof(code[0]); ++i) {
        instrlist_t *bb = instrlist_create(ctx);
        instr_t *cmp = instr_create(ctx);
        assert(decode(ctx, code[i], cmp) && instr_get_opcode(cmp) == OP_cmp);
        instrlist_append(bb, cmp);
        instr_t *branch = INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + 32));
        instrlist_append(bb, branch);
        uint32_t word = exit_address(branch, NULL, true, false, false);
        assert(word & ACT_EXIT);
        assert(((word & (63u << ACT_INDEX)) == ACT_EXACT_BASE) == (i < 2));
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* Derive both exit forms from actual instructions. An address-only
 * or equality key keeps its normal page, lookup and branch history. */
static void check_ordered_keys(void *ctx, byte *routine) {
    enum { SIGNED, UNSIGNED, REVERSE, REGISTER, CLOBBER, EQUAL, CONSTANT, ZERO, SIGN, TEST };
    for (unsigned table = 0; table < 2; ++table) {
        for (unsigned mode = SIGNED; mode <= TEST; ++mode) {
            bool split = mode == REGISTER || mode == CLOBBER;
            if (split && !table)
                continue;
            instrlist_t *bb = instrlist_create(ctx);
            opnd_t eax = opnd_create_reg(DR_REG_EAX), ecx = opnd_create_reg(DR_REG_ECX);
            opnd_t cell = OPND_CREATE_MEM32(DR_REG_RAX, 0);
            if (table) {
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, OPND_CREATE_MEM32(DR_REG_RDI, 0)));
                cell = opnd_create_base_disp(DR_REG_RSI, DR_REG_RAX, 4, 0, OPSZ_4);
            } else {
                opnd_t addr = opnd_create_base_disp(DR_REG_RDI, DR_REG_NULL, 0, 4, OPSZ_lea);
                instrlist_append(bb, INSTR_CREATE_lea(ctx, opnd_create_reg(DR_REG_RAX), addr));
            }
            if (split) {
                opnd_t value = mode == CLOBBER ? eax : opnd_create_reg(DR_REG_EDX);
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, value, cell));
                cell = value;
            }
            if (mode == TEST)
                instrlist_append(bb, INSTR_CREATE_test(ctx, cell, ecx));
            else if (mode == CONSTANT || mode == ZERO)
                instrlist_append(bb, INSTR_CREATE_cmp(ctx, cell, OPND_CREATE_INT32(0)));
            else
                instrlist_append(bb, mode == REVERSE ? INSTR_CREATE_cmp(ctx, cell, ecx) :
                                                        INSTR_CREATE_cmp(ctx, ecx, cell));
            int op = mode == EQUAL || mode == ZERO ? OP_jne : mode == SIGN ? OP_js :
                     mode == UNSIGNED ? OP_jb : OP_jl;
            instrlist_append(bb, INSTR_CREATE_jcc(ctx, op, opnd_create_pc(ENTRY_PC + 32)));
            instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
            unsigned n = 3 + split;
            uint32_t word;
            uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
            uint32_t marked = ordered_reads(bb, desc, word);
            bool eligible = mode <= REGISTER;
            assert(ordered_key(desc, marked) == eligible);
            assert(marked == (eligible ? word | LOCALITY_ORDER : word));
            assert(ordered_reads(bb, desc | (1u << ACT_DIV), word) == word);
            assert(ordered_reads(bb, desc | (1u << ACT_EXCESS), word) == word);
            assert(ordered_reads(bb, desc | 16, word) == word);
            assert(!ordered_key(desc | (1u << ACT_DIV), marked));
            assert(!ordered_key(desc | (1u << ACT_EXCESS), marked));
            assert(!ordered_key(desc, word));
            activity_tables_t t = {0};
            thread_data_t d = {.activity.tables = &t, .locality.phase = 1u << 15};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)marked << 32 | desc;
            assert(boundary_reads(&d) == word);
            observe_activity(&d, desc, ENTRY_PC, true, n);
            assert(!!d.activity.node.left == eligible);
            if (eligible) {
                assert(d.activity.node.site.word == marked);
                assert(d.activity.node.kind == (table ? NODE_LOOKUP : NODE_EXACT));
            }
            instrlist_clear_and_destroy(ctx, bb);
        }
    }
}

static void check_exit_update_tag(void *ctx) {
    for (unsigned update = 0; update <= 1; ++update) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t eax = opnd_create_reg(DR_REG_EAX), ecx = opnd_create_reg(DR_REG_ECX);
        opnd_t addr = opnd_create_base_disp(DR_REG_RDI, DR_REG_NULL, 0, 4, OPSZ_lea);
        opnd_t cell = OPND_CREATE_MEM32(DR_REG_RAX, 0);
        instrlist_append(bb, INSTR_CREATE_lea(ctx, opnd_create_reg(DR_REG_RAX), addr));
        if (update) {
            instrlist_append(bb, INSTR_CREATE_inc(ctx, cell));
            instrlist_append(bb, INSTR_CREATE_test(ctx, ecx, ecx));
        } else {
            instrlist_append(bb, INSTR_CREATE_cmp(ctx, eax, cell));
        }
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + 32)));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, 3 + update, ENTRY_PC, true, &word);
        assert((desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS);
        uint32_t cmp = ACT_EXIT | ACT_EXACT_BASE;
        assert(word == ((update ? ACT_EXIT_UPDATE : cmp) | activity_address(cell) | 1u));
        assert(computed_compare(word) == !update);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* The common path of adjacent tests can be straight-line code. Keep
 * the reads, training period and negative controls independent. */
static void check_straight_guards(byte *routine) {
    enum { GOOD, TAKEN, BACK, FAR, SINGLE, HIDDEN, DIVISION, NOT_BRANCH, LONG, STORE, LATCH, COLLISION,
           CHANGED_TARGET, CHANGED_WORD, CHANGED_HEAD, CHANGED_SUCCESSOR };
    for (unsigned both = 0; both <= 3; ++both) {
        for (unsigned mode = GOOD; mode <= CHANGED_SUCCESSOR; ++mode) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            unsigned i = branch_slot(ENTRY_PC);
            branch_slot_t *slot = &tables.history[i];
            uint32_t target = ACT_TARGET | ((ACT_TARGET_BIAS + 32u) << ACT_BASE);
            uint32_t addr = (1u << ACT_BASE) | (4u << ACT_INDEX);
            uint32_t head = ACT_TAG | ACT_BRANCH | ((both & 1) ? addr : ACT_NO_ADDRESS) | 4;
            uint32_t desc = ACT_TAG | ACT_BRANCH | ((both & 2) ? addr : ACT_NO_ADDRESS) | 4;
            if (mode == HIDDEN)
                desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 4;
            if (mode == DIVISION)
                desc |= 1u << ACT_DIV;
            if (mode == NOT_BRANCH)
                desc &= ~ACT_BRANCH;
            if (mode == LONG)
                desc += ACT_BRANCH_WINDOW - 4;
            for (unsigned n = 0; n <= 19; ++n) {
                uint32_t first = target | ((both & 1) ? 2 : 0);
                if (mode == CHANGED_HEAD && n == 17)
                    first &= 255;
                if (mode == CHANGED_TARGET && n == 17)
                    first -= 20u << ACT_BASE;
                if (mode == COLLISION && n == 17)
                    slot->from = ENTRY_PC + 2 * BRANCH_SLOTS;
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)first << 32;
                unsigned start = d.activity.sum.pressure_x128;
                observe_activity(&d, head, ENTRY_PC, true, 4);
                bool saving = (mode == GOOD && n >= 17) ||
                              (mode == CHANGED_WORD && n == 17) ||
                              (mode == CHANGED_SUCCESSOR && n == 17);
                unsigned expected = (saving ? 0 : 32) + ((both & 1) ? 128 : 0);
                assert(d.activity.sum.pressure_x128 == start + expected);
                uint32_t word = target | ((both & 2) ? 2 : 0);
                if (mode == LATCH)
                    word -= 44u << ACT_BASE;
                if (mode == SINGLE)
                    word = target | 1;
                if (mode == HIDDEN)
                    word = target | 2;
                if (mode == STORE)
                    word = ACT_TARGET_STORE;
                if (mode == CHANGED_WORD && n == 17)
                    word = 0;
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
                app_pc to = ENTRY_PC + (mode == TAKEN ? 32 : mode == BACK ? -4 :
                            mode == FAR ? 61 : mode == CHANGED_SUCCESSOR && n == 17 ? 16 : 12);
                observe_activity(&d, desc, to, false, desc & 255);
                if (mode == GOOD)
                    assert(slot->checks == (n < 16 ? n : 16));
                if (mode >= CHANGED_TARGET && n == 17)
                    assert(!slot->checks);
            }
            assert(d.activity.sum.blocks == 20 && d.activity.sum.branch_pairs == 19u - (mode == COLLISION));
        }
    }
}

/* At an isolated comparison the address and the outcome must not
 * both spend the same room. A guarded comparison keeps its separate
 * memory charge even when the trace already priced a change. */
static void check_comparison_window(byte *routine) {
    uint32_t address = (1u << ACT_BASE) | (4u << ACT_INDEX);
    enum { CHANGED, OLD_SELF, NOW_SELF, STEADY, PERIODIC, DIVIDED, RMW, RMW_FAR, FAR,
           FAR_STEADY, FAR_PERIODIC, FAR_SELF, GUARDED, GUARDED_FAR };
    for (unsigned n = 3; n <= ACT_BRANCH_WINDOW + 1; ++n) {
        for (int mode = CHANGED; mode <= GUARDED_FAR; ++mode) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            uint32_t word = (mode == RMW || mode == RMW_FAR ? ACT_EXIT_UPDATE : ACT_EXIT) | address | 1;
            uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | n;
            if (mode == DIVIDED)
                desc |= 1u << ACT_DIV;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            slots[RAW_TLS_SPILL_RCX] = 0;
            unsigned i = branch_slot(ENTRY_PC);
            tables.history[i].from = ENTRY_PC;
            tables.history[i].to = ENTRY_PC + (mode == OLD_SELF ? 0 : 32);
            bool far = (RMW_FAR <= mode && mode <= FAR_SELF) || mode == GUARDED_FAR;
            if (far) {
                unsigned k = ((ptr_uint_t)ENTRY_PC >> 2) % EXIT_SLOTS;
                tables.exits[k].pc = ENTRY_PC;
                tables.exits[k].address = 32768;
                d.activity.exit_seen = d.activity.exit_far = 1u << k;
            }
            if (mode == GUARDED || mode == GUARDED_FAR) {
                d.activity.guard_sites = 1;
                d.activity.guard_pressure = 32;
                tables.circuit[0] = (activity_site_t){ENTRY_PC, desc, word};
            }
            observe_activity(&d, desc, ENTRY_PC, true, n);
            unsigned start = d.activity.sum.pressure_x128;
            unsigned room = PRESSURE_LIMIT - start;
            bool periodic = mode == PERIODIC || mode == FAR_PERIODIC;
            bool steady = mode == STEADY || mode == FAR_STEADY;
            if (periodic)
                d.activity.periodic_pending = true;
            app_pc to = ENTRY_PC + (mode == NOW_SELF || mode == FAR_SELF ? 0 : steady ? 32 : 64);
            observe_activity(&d, 0, to, false, 1);
            unsigned extra = far ? (128 * 64 + n/2) / n :
                mode == CHANGED && n < ACT_BRANCH_WINDOW ?
                    (512 * (ACT_BRANCH_WINDOW - n) + n/2) / n : 0;
            assert(d.activity.sum.pressure_x128 == start + (extra < room ? extra : room));
            assert(d.activity.sum.branch_pairs == 1 && d.activity.sum.changes == !steady);
            assert(d.activity.sum.periodic_changes == (unsigned)periodic);
            unsigned exposed = mode == FAR && n < ACT_BRANCH_WINDOW ?
                               (16 * (ACT_BRANCH_WINDOW - n) + n / 2) / n : 0;
            assert(d.activity.sum.load_delay_x4 == exposed);
        }
    }
    /* Retain the initial observation, non-recursive and self branches
     * and callbacks needed to finish a stream or a memory comparison. */
    enum { NESTED, FIRST, FLAT, SELF, COLLISION, ADDRESS, DIVISION, STREAM };
    for (unsigned offset = ACT_BRANCH_WINDOW - 1; offset < ACT_BRANCH_WINDOW + 2; ++offset) {
        for (unsigned mode = NESTED; mode <= STREAM; ++mode) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables, .instructions = 24,
                               .locality = {.next = offset, .phase = 1}};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 24;
            if (mode == DIVISION)
                desc |= 1u << ACT_DIV;
            uint32_t word = mode == ADDRESS ? ACT_EXIT | address | 1 :
                            mode == STREAM ? (4u << 8) | 1 : 3;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            branch_slot_t *h = tables.history + (branch_slot(ENTRY_PC));
            h->from = mode == FIRST ? NULL : ENTRY_PC + (mode == COLLISION ? 2 * BRANCH_SLOTS : 0);
            h->to = ENTRY_PC + (mode == SELF ? 0 : 32);
            h->nested = mode != FLAT;
            observe_activity(&d, desc, ENTRY_PC, true, 24);
            bool skip = mode == NESTED && offset >= ACT_BRANCH_WINDOW;
            assert(d.activity.pending == (skip ? NULL : ENTRY_PC));
            assert(d.activity.sum.blocks == 1 && !d.activity.sum.branch_pairs);
            assert(d.activity.sum.divides == (mode == DIVISION));
        }
    }
}

static void check_exit_samples(byte *routine) {
    /* A memory compare may use a single computed address or a keyed
     * table. The latter lacks the initial sixteen-cycle allowance.
     * An unkeyed lookup, a hit or one isolated jump adds no wait. */
    for (unsigned mode = 0; mode < 3; ++mode) {
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        uint32_t address = (1u << ACT_BASE) | ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX);
        uint32_t word = mode ? ACT_TABLE | address | 2 : ACT_EXIT | address | 1;
        if (mode == 1)
            word |= ACT_LOOKUP;
        uint32_t desc = ACT_TAG | ACT_BRANCH | 7 | (mode ? address : ACT_NO_ADDRESS);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
        const unsigned delta[] = {0, 4194304, 524287, 524288, 1048575, 1048576,
                                  4194303, 4194304, 32767, 4194304, 4194304, 4194304};
        const unsigned cycles[] = {0, 0, 0, 32, 32, 64, 64, 128, 0, 0, 128, 0};
        uint64_t position = 0, delay = 0;
        for (unsigned j = 0; j < sizeof(delta) / sizeof(*delta); ++j) {
            observe_activity(&d, desc, ENTRY_PC, true, 7);
            position = j == 11 ? position - delta[j] : position + delta[j];
            slots[RAW_TLS_SPILL_RCX] = position;
            observe_activity(&d, 0, ENTRY_PC + 16, false, 1);
            if (cycles[j] && mode != 2)
                delay += (16 * (cycles[j] - (mode ? 0 : 16)) + 3) / 7;
            assert(d.activity.sum.load_delay_x4 == delay);
        }
    }
    /* Use every history slot. The Linux SDK may typedef bool as char,
     * so narrowing a high bit of an unsigned mask would erase it. */
    const uint32_t word = ACT_EXIT | ((DR_REG_RCX - DR_REG_RAX) << ACT_BASE) |
                          ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX) | 2;
    for (unsigned slot = 0; slot < EXIT_SLOTS; ++slot) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        app_pc pc = ENTRY_PC + 4 * slot;
        const uint64_t positions[] = {0, 32768, 65536, 98303, 131071, 163839};
        uint64_t total = 0;
        for (unsigned i = 0; i < 6; ++i) {
            slots[RAW_TLS_SPILL_RCX] = 0;
            observe_activity(&d, ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 8, pc, true, 8);
            total += 80;
            assert(!d.activity.stream_word && d.activity.sum.pressure_x128 == total);
            slots[RAW_TLS_SPILL_RCX] = positions[i];
            observe_activity(&d, 0, pc + 4, false, 1);
            if (i == 2 || i == 5)
                total += 1024;
            assert(!d.activity.exit_word && d.activity.sum.pressure_x128 == total);
        }
        assert(d.activity.sum.blocks == 6 && !d.activity.sum.addresses && !d.activity.sum.regions);
        /* Reuse the slot with a different PC, then cancel a pending
         * successor. Neither can spend an earlier sample's budget. */
        pc += 4 * EXIT_SLOTS;
        for (unsigned i = 0; i < 3; ++i) {
            observe_activity(&d, ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 4, pc, true, 4);
            if (i == 2)
                clear_pending_samples(&d);
            slots[RAW_TLS_SPILL_RCX] += 65536;
            observe_activity(&d, 0, pc + 4, false, 1);
        }
        assert(d.activity.sum.pressure_x128 == total + 3 * 160);
        assert(!d.activity.exit_word && !d.activity.exit_seen &&
               !d.activity.exit_near && !d.activity.exit_far);
        /* The combined marker defers one read. Only two uninterrupted
         * short moves can hide it, even when the position wraps. */
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(word | ACT_COMPUTE) << 32;
        const uint64_t steps[] = {UINT64_MAX, 32766, 65533, 98301, 98301, 98301};
        total = d.activity.sum.pressure_x128;
        for (unsigned i = 0; i < 6; ++i) {
            observe_activity(&d, ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 8, pc, true, 8);
            total += 48;
            assert(!d.activity.stream_word && d.activity.sum.pressure_x128 == total);
            slots[RAW_TLS_SPILL_RCX] = steps[i];
            observe_activity(&d, 0, pc + (i & 1 ? 4 : 8), false, 1);
            if (i != 2 && i != 5)
                total += 32;
            assert(!d.activity.exit_word && d.activity.sum.pressure_x128 == total);
        }
        pc += 4 * EXIT_SLOTS;
        observe_activity(&d, ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 8, pc, true, 8);
        observe_activity(&d, 0, pc + 4, false, 1);
        assert(d.activity.sum.pressure_x128 == total + 80);
    }
}

static void check_store_samples(void *ctx, byte *routine) {
    const uint32_t desc = ACT_TAG | ACT_BRANCH | 4 |
                          ((DR_REG_RCX - DR_REG_RAX) << ACT_BASE) |
                          ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX);
    for (unsigned gap = 1; gap <= 9; ++gap) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)ACT_LOOP_STORE << 32;
        slots[RAW_TLS_SPILL_RCX] = 0;
        observe_activity(&d, desc, ENTRY_PC, true, 4);
        assert(!d.activity.stream_word && d.activity.sum.pressure_x128 == 32);
        slots[RAW_TLS_SPILL_RCX] += 4096;
        observe_activity(&d, desc, ENTRY_PC, false, 4);
        slots[RAW_TLS_BOUNDARY_COUNT] = 0;
        for (unsigned i = 1; i < gap; ++i)
            observe_activity(&d, 0, ENTRY_PC + 4, true, 4);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)ACT_LOOP_STORE << 32;
        observe_activity(&d, desc, ENTRY_PC, true, 4);
        unsigned expected = 32 * gap + (gap <= 8 ? PRESSURE_LIMIT : 32);
        assert(d.activity.sum.pressure_x128 == expected);
        slots[RAW_TLS_SPILL_RCX] += 4096;
        observe_activity(&d, desc, ENTRY_PC + 8, true, 4);
        /* Same page, then new page. A hit breaks the run. */
        observe_activity(&d, desc, ENTRY_PC + 8, true, 4);
        assert(!d.activity.store_pc);
        slots[RAW_TLS_SPILL_RCX] += 4096;
        observe_activity(&d, desc, ENTRY_PC + 8, true, 4);
        assert(d.activity.sum.pressure_x128 == expected + 96);
        assert(!d.activity.sum.addresses && !d.activity.sum.regions);
        assert(insert_region(tables.strided[0], STRIDE_SETS, 0));
        assert(d.activity.store_pc == ENTRY_PC + 8);
        restoring = &d;
        code_replay(ctx, DR_DURANTE_REPLAY_ENTRY, NULL, ENTRY_PC + 8);
        restoring = NULL;
        assert(!d.activity.store_pc && !d.activity.pending);
    }
}

static void check_tls_rep_deadline(byte *routine) {
    live_work_t page = {0};
    live_work = &page;
    for (unsigned kind = 0; kind < 2; ++kind) {
        page = (live_work_t){0};
        thread_data_t d = {.fast_until = 4096};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 4095, routine);
        store_live_room(&d, 4095 - 17);
        unsigned spec = 1 | REP_ADDR32 | (kind ? REP_STORE : 0);
        observe_rep_tls(UINT64_C(1) << 32, UINT64_C(1) << 33, ENTRY_PC,
                        (UINT64_C(1) << 32) + 4095, &d, spec);
        assert(d.instructions == 17 && d.fast_until == 4096 && live_room(&d) == 4095 - 17);
        assert(d.write_pc == ENTRY_PC && d.write_rep_request == 4095);
        assert(d.write_rep_count_reg == DR_REG_ECX && d.write_rep_bytes == 1);
        assert(d.write_rep_opcode == (kind ? OP_rep_stos : OP_rep_movs));
        store_live_room(&d, live_room(&d) - 11);
        observe_rep_tls(0, 0, ENTRY_PC + 4, 1, &d, spec);
        assert(d.instructions == 28 && !d.fast_until && live_room(&d) == -1);
        assert(!page.instructions && !page.movs && !page.stos && d.rep_entries == 2);
        assert(!d.activity.sum.movs_wide_bytes && !d.activity.sum.stos_wide_bytes);
        /* The next block alone remains speculative. */
        tls_callback(&d, 7, 7, ENTRY_PC);
        assert(page.instructions == 28 && d.instructions == 35);
        assert(page.movs == (kind ? 0 : 4096) && page.stos == (kind ? 4096 : 0));
        assert(!page.invalid && !invalid_thread_work(&d));
    }
    live_work = NULL;
}

static void check_rep_spans(void) {
    const uint64_t m = UINT64_C(1) << 20, page = 4096;
    activity_state_t a = {0};
    observe_rep_span(&a, true, UINT64_MAX, UINT64_MAX, 0);
    assert(!a.movs.wide.initialized && !a.movs.stream.initialized);
    observe_rep_span(&a, true, m, 8*m, page);
    observe_rep_span(&a, true, page, 8*m, page);
    assert(!a.sum.movs_wide_bytes);
    observe_rep_span(&a, true, page-1, 8*m, page);
    assert(a.sum.movs_wide_bytes == page && !a.sum.movs_stream_bytes);
    /* The crossing includes this operation, then exactly the remaining
     * window even if it ends part way through a later request. */
    observe_rep_span(&a, true, page-1, 8*m, m-page+1);
    assert(a.sum.movs_wide_bytes == m && !a.sum.movs_stream_bytes);
    observe_rep_span(&a, true, page-1, 8*m, 17);
    assert(a.sum.movs_wide_bytes == m);
    observe_rep_span(&a, true, page-1, 24*m, page);
    assert(a.sum.movs_stream_bytes == page && a.sum.movs_wide_bytes == m+page);
    observe_rep_span(&a, true, page-1, 24*m, 2*m);
    assert(a.sum.movs_stream_bytes == 2*m+page && a.sum.movs_wide_bytes == 3*m+page);
    /* STOS ignores RSI and uses its own history. */
    observe_rep_span(&a, false, 0, 123, m);
    observe_rep_span(&a, false, UINT64_MAX, 123, m);
    assert(!a.sum.stos_wide_bytes);
    observe_rep_span(&a, false, 0, 123, 16*m);
    assert(a.sum.stos_wide_bytes == 16*m && !a.sum.stos_stream_bytes);
    observe_rep_span(&a, false, 0, 123, 16*m+1);
    assert(a.sum.stos_wide_bytes == 32*m+1 && a.sum.stos_stream_bytes == 16*m+1);
    activity_state_t large = {0};
    observe_rep_span(&large, false, 0, 0, UINT64_MAX);
    assert(large.sum.stos_wide_bytes == UINT64_MAX && large.sum.stos_stream_bytes == UINT64_MAX);
    activity_counts_t total = a.sum;
    assert(!add_activity(&total, &large.sum) && !memcmp(&total, &a.sum, sizeof(total)));
    large.sum.movs_stream_bytes = 1;
    total = (activity_counts_t){0};
    assert(!add_activity(&total, &large.sum));
}

static void check_rep_span_equal(const rep_span_t *a, const rep_span_t *b) {
    assert(a->from_min == b->from_min && a->from_max == b->from_max);
    assert(a->to_min == b->to_min && a->to_max == b->to_max);
    assert(a->remaining == b->remaining && a->initialized == b->initialized);
}

static void check_rep_reuse(void) {
    /* Compare the shortcut to always updating both spans. Include
     * repeated oversized requests, both countdowns, shrinks, growth,
     * zero lengths and changes of only one of the start addresses. */
    const uint64_t m = UINT64_C(1) << 20;
    const uint64_t lengths[] = {0, 1, 16, 4096, m-1, m, m+1, 16*m-1, 16*m, 16*m+1};
    activity_state_t a = {0};
    rep_span_t wide[2] = {0}, stream[2] = {0};
    uint64_t from[2] = {0}, to[2] = {0}, bytes[2] = {0};
    uint64_t total[2] = {0}, large[2] = {0};
    uint32_t state = 1;
    unsigned hits[2] = {0};
    for (unsigned i = 0; i < 100000; ++i) {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        unsigned k = state & 1;
        if (state & 2)
            bytes[k] = lengths[(state >> 4) % (sizeof(lengths) / sizeof(lengths[0]))];
        if (!(state & 0x70))
            to[k] += (state & 4 ? 1 : -1) * m;
        if (!(state & 0x380))
            from[k] += (state & 8 ? 1 : -1) * (16*m - 1);
        rep_history_t *h = k ? &a.movs : &a.stos;
        uint64_t source = k ? from[k] : 0;
        if (bytes[k]) {
            hits[k] += bytes[k] <= h->reusable_bytes && source == h->last_from && to[k] == h->last_to;
            uint64_t w = rep_span_bytes(&wide[k], m, source, to[k], bytes[k]);
            uint64_t s = rep_span_bytes(&stream[k], 16*m, source, to[k], bytes[k]);
            total[k] += w > s ? w : s;
            large[k] += s;
        }
        observe_rep_span(&a, k, k ? from[k] : state, to[k], bytes[k]);
        check_rep_span_equal(&wide[k], &h->wide);
        check_rep_span_equal(&stream[k], &h->stream);
        assert(a.sum.movs_wide_bytes == total[1] && a.sum.stos_wide_bytes == total[0]);
        assert(a.sum.movs_stream_bytes == large[1] && a.sum.stos_stream_bytes == large[0]);
    }
    assert(hits[0] > 1000 && hits[1] > 1000);
}

static void check_secondary_pages(byte *routine) {
    /* Two stream operands, RCX and RDX. The ordinary page sample
     * can come from either stream or a third address in RAX. */
    const unsigned rcx = DR_REG_RCX - DR_REG_RAX;
    const unsigned rdx = DR_REG_RDX - DR_REG_RAX;
    const unsigned word = 3 | ((rcx ^ STREAM_NULL) << 8) | ((rdx ^ STREAM_NULL) << 20);
    enum { FAST, BACK, OPPOSED, LIMIT, ELSEWHERE, WARM, SAME_PAGE, COLD, EQUAL, SLOW, STOP,
           LARGE, RIGHT, EXIT, MISSING };
    for (int mode = FAST; mode <= MISSING; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        reg_t *stack = (reg_t *)d.boundary_stack_top;
        reg_t first = 0x10000, second = mode == SAME_PAGE ? first + 64 : 0x40000;
        slots[RAW_TLS_SPILL_RCX] = first;
        stack[-4] = second;
        stack[-2] = 0x80000;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        unsigned base = mode == RIGHT ? rdx : mode == ELSEWHERE ? 0 : rcx;
        unsigned addr = mode == MISSING ? ACT_NO_ADDRESS : (base << ACT_BASE) | (STREAM_NULL << ACT_INDEX);
        unsigned desc = ACT_TAG | ACT_BRANCH | addr | 8;
        reg_t sampled = mode == RIGHT ? second : mode == ELSEWHERE ? stack[-2] : first;
        if (mode != COLD)
            assert(insert_region(tables.tags, REGION_SETS, sampled));
        if (mode == WARM)
            assert(insert_region(tables.strided[1], STRIDE_SETS, second));
        observe_activity(&d, desc, ENTRY_PC, true, 8);
        slots[RAW_TLS_SPILL_RCX] += mode == SLOW ? 8 : mode == BACK || mode == OPPOSED ? -2 : 2;
        stack[-4] += mode == BACK ? -4 : mode == LIMIT ? 32 : mode == LARGE ? 33 :
                     mode == STOP ? 0 : mode == EQUAL || mode == ELSEWHERE ? 2 : 4;
        observe_activity(&d, desc, ENTRY_PC + (mode == EXIT), false, 8);
        bool extra = mode <= ELSEWHERE || mode == MISSING;
        assert(d.activity.sum.blocks == 1 && d.activity.sum.addresses == 1);
        assert(d.activity.sum.regions == (mode == COLD));
        assert(d.activity.sum.pressure_x128 == 112 + (extra ? 256 : 0));
        assert(insert_region(tables.strided[1], STRIDE_SETS, second) == !(extra || mode == WARM));
    }
}

static void check_stream_samples(byte *routine) {
    /* One read through RCX in a four-instruction self-loop. First
     * confirm the stride on two separate, sufficiently distant pairs. */
    const uint32_t tag = ACT_TAG | ACT_NO_ADDRESS | ACT_BRANCH | 4;
    const unsigned rcx = (DR_REG_RCX - DR_REG_RAX) ^ STREAM_NULL;
    const uint32_t reads = 1 | (rcx << 8);
    const struct { uint64_t gap, first, second, price; } tests[] = {
        {32767, 128, 128, 0}, {32768, 128, 128, 396}, {32768, 128, -128, 0},
        {65536, 32, 32, 0}, {65536, 33, 33, 4}, {65536, -128, -128, 396},
        {65536, 0, 0, 0}, {65536, 1, -1, 0}, {65536, -64, -64, 132},
        {65536, 64, 65, 136}, {65536, 65, 65, 136}, {65536, 32, 128, 0},
        {65536, -64, -65, 136}, {65536, 65, -128, 0},
        {65536, 4096, 4096, 892}, {65536, 65536, 65536, 892},
    };
    for (unsigned j = 0; j < 2 * sizeof(tests) / sizeof(tests[0]); ++j) {
        unsigned i = j / 2;
        bool warm = (j & 1u) != 0;
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)reads << 32;
        uint64_t start = UINT64_MAX - 15;
        uint64_t second = start + tests[i].gap;
        if (warm)
            assert(insert_region(tables.strided[0], STRIDE_SETS, second));
        slots[RAW_TLS_SPILL_RCX] = start;
        observe_activity(&d, tag, ENTRY_PC, true, 4);
        slots[RAW_TLS_SPILL_RCX] += tests[i].first;
        observe_activity(&d, tag, ENTRY_PC, false, 4);
        assert(d.activity.sum.pressure_x128 == 96);
        slots[RAW_TLS_SPILL_RCX] = second;
        observe_activity(&d, tag, ENTRY_PC, true, 4);
        slots[RAW_TLS_SPILL_RCX] += tests[i].second;
        observe_activity(&d, tag, ENTRY_PC, false, 4);
        assert(d.activity.sum.blocks == 2 && d.activity.sum.branch_pairs == 1);
        bool inserted = !warm && tests[i].price != 0;
        assert(d.activity.sum.pressure_x128 == (inserted ? 96 + 2048 : 192 + tests[i].price));
        assert(insert_region(tables.strided[0], STRIDE_SETS, second) == !(inserted || warm));
        unsigned addresses = (stream_distance(tests[i].first, 0) - 1 < 64)
                             + (stream_distance(tests[i].second, 0) - 1 < 64);
        assert(d.activity.sum.addresses == addresses && d.activity.sum.regions == addresses);
    }
    /* A single directly addressed read can also describe a stream.
     * A changed successor shares the same pressure cap as the stride.
     * Prime a large stride, then force a miss in the branch history
     * independently of the stream history. */
    const unsigned slot = branch_slot(ENTRY_PC);
    const uint32_t direct = ACT_TAG | ACT_BRANCH | 4 | (1u << ACT_BASE) |
                            (STREAM_NULL << ACT_INDEX);
    enum { STEP, EXIT, BOTH, TWO_STREAMS, DIVIDER };
    for (unsigned kind = STEP; kind <= DIVIDER; ++kind) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        uint32_t desc = direct | (kind == DIVIDER ? 1u << ACT_DIV : 0);
        uint32_t word = reads | (kind == TWO_STREAMS ? rcx << 20 : 0);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        if (kind == BOTH) {
            slots[RAW_TLS_SPILL_RCX] = 0;
            observe_activity(&d, desc, ENTRY_PC, true, 4);
            slots[RAW_TLS_SPILL_RCX] = 4096;
            observe_activity(&d, desc, ENTRY_PC, false, 4);
        }
        uint64_t base = d.activity.sum.pressure_x128;
        slots[RAW_TLS_SPILL_RCX] = 65536;
        tables.history[slot].from = ENTRY_PC;
        tables.history[slot].to = kind == EXIT ? ENTRY_PC : ENTRY_PC + 4;
        observe_activity(&d, desc, ENTRY_PC, true, 4);
        slots[RAW_TLS_SPILL_RCX] += kind == BOTH ? 4096 : 4;
        observe_activity(&d, desc, kind == EXIT ? ENTRY_PC + 4 : ENTRY_PC, false, 4);
        assert(d.activity.sum.changes == 1);
        unsigned expected = kind == BOTH ? PRESSURE_LIMIT :
                            kind == TWO_STREAMS || kind == DIVIDER ? 96 : 96 + 1024;
        assert(d.activity.sum.pressure_x128 == base + expected);
    }
    /* A read can make two unequal advances in the same direction.
     * Preserve one observation over unrelated non-stream blocks, but
     * expire it after eight intervals or an accounting restart. A
     * store with the same motion still requires an exact stride. */
    for (unsigned variant = 0; variant < 5; ++variant) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        uint64_t word = (uint64_t)(variant >= 3 ? reads - 1 : reads) << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = word;
        slots[RAW_TLS_SPILL_RCX] = 0;
        observe_activity(&d, tag, ENTRY_PC, true, 4);
        slots[RAW_TLS_SPILL_RCX] = 128;
        observe_activity(&d, tag, ENTRY_PC, false, 4);
        slots[RAW_TLS_BOUNDARY_COUNT] = 0;
        for (unsigned gap = 0; gap < (variant == 1 ? 8 : 7); ++gap)
            observe_activity(&d, 0, ENTRY_PC + 4, true, 4);
        if (variant == 2)
            clear_pending_samples(&d);
        uint64_t before = d.activity.sum.pressure_x128;
        slots[RAW_TLS_BOUNDARY_COUNT] = word;
        slots[RAW_TLS_SPILL_RCX] = 32768;
        observe_activity(&d, tag, ENTRY_PC, true, 4);
        slots[RAW_TLS_SPILL_RCX] += variant == 4 ? 128 : 256;
        observe_activity(&d, tag, ENTRY_PC, false, 4);
        unsigned extra = variant == 0 || variant == 4 ? 2048 : variant == 3 ? 32 : 96;
        assert(d.activity.sum.pressure_x128 == before + extra);
    }
    /* A missing successor, changed PC, changed operand or changed length
     * breaks the chain. A saturated sample must leave no room to charge. */
    for (int i = 0; i < 6; ++i) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)reads << 32;
        observe_activity(&d, tag, ENTRY_PC, true, 4);
        slots[RAW_TLS_SPILL_RCX] = 4096;
        observe_activity(&d, tag, ENTRY_PC, false, 4);
        slots[RAW_TLS_SPILL_RCX] = 32768;
        observe_activity(&d, tag | ((i == 4 ? 127u : 56u) << ACT_EXCESS), ENTRY_PC, true, 4);
        if (i == 0)
            d.activity.pending = NULL;
        if (i == 1)
            slots[RAW_TLS_BOUNDARY_COUNT] ^= UINT64_C(1) << 40;
        slots[RAW_TLS_SPILL_RCX] += 4096;
        observe_activity(&d, tag, ENTRY_PC + (i == 2), false, i == 3 ? 5 : 4);
        assert(d.activity.sum.pressure_x128 == 96 + (i >= 4 ? 2048 : 1888));
    }
}

static void check_write_regions(byte *routine) {
    activity_tables_t tables = {0};
    thread_data_t d = {.activity.tables = &tables};
    activity_state_t *s = &d.activity;
    const uint64_t stride = (uint64_t)REGION_SETS << 12;
    /* Four write-only tags, including a repeat. A read of the
     * second tag makes it an ordinary tag. Writes to a read page
     * refresh it without making it pending again. */
    for (unsigned i = 0; i < REGION_WAYS; ++i) {
        observe_region(s, i * stride, true);
        observe_region(s, i * stride + 4095, true);
    }
    assert(!s->sum.addresses && !s->sum.regions && !s->sum.write_evictions);
    observe_region(s, stride, false);
    observe_region(s, stride + 1, true);
    observe_region(s, stride + 2, false);
    assert(s->sum.addresses == 2 && s->sum.regions == 1);
    for (unsigned i = 4; i < 8; ++i) {
        observe_region(s, i * stride, i & 1);
        assert(s->sum.write_evictions == (i == 7 ? 3 : i - 3));
    }
    assert(s->sum.addresses == 4 && s->sum.regions == 3);
    observe_region(s, UINT64_MAX, true);
    observe_region(s, UINT64_MAX - 4095, false);
    assert(tables.tags[0][0] == (UINT64_C(1) << 52));
    assert(s->sum.addresses == 5 && s->sum.regions == 4 && s->sum.write_evictions == 3);

    /* A writer can fill the history only on the next iteration.
     * The first stream is the only candidate. An entry address
     * (including a prefetch) already spent the sample's allowance. */
    enum { DENSE, BACK, TOO_WIDE, STATIONARY, PREFETCH, LEAVE, DOUBLE, READ };
    for (unsigned mode = DENSE; mode <= READ; ++mode) {
        uint32_t desc = ACT_TAG | ACT_BRANCH | 4;
        desc |= mode == PREFETCH ? (STREAM_NULL << ACT_INDEX) : ACT_NO_ADDRESS;
        uint32_t word = ((DR_REG_RCX - DR_REG_RAX) ^ STREAM_NULL) << 8;
        if (mode == DOUBLE)
            word |= (uint32_t)((DR_REG_RBX - DR_REG_RAX) ^ STREAM_NULL) << 20;
        if (mode == READ)
            word |= 1;
        memset(&tables, 0, sizeof(tables));
        *s = (activity_state_t){.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        reg_t *saved = (reg_t *)d.boundary_stack_top;
        saved[-2] = 4096;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        for (int i = 0; i < 5; ++i) {
            slots[RAW_TLS_SPILL_RCX] = i * stride;
            saved[-11] = i * stride + 8192;
            observe_activity(&d, desc, ENTRY_PC, true, 4);
            slots[RAW_TLS_SPILL_RCX] += mode == STATIONARY ? 0 : mode == BACK ? -32 :
                                       mode == TOO_WIDE ? 33 : mode == READ ? 64 : 32;
            saved[-11] += 4;
            observe_activity(&d, desc, ENTRY_PC + (mode == LEAVE), false, 4);
        }
        assert(s->sum.blocks == 5);
        assert(s->sum.write_evictions == (mode == DENSE || mode == BACK || mode == DOUBLE));
        assert(s->sum.addresses == (mode == PREFETCH || mode == READ ? 5u : 0u));
        assert(s->sum.regions == (mode == READ ? 5u : mode == PREFETCH));
    }
    activity_counts_t total = {0};
    activity_counts_t one = {.blocks = UINT64_MAX, .addresses = 1, .write_evictions = UINT64_MAX};
    assert(!add_activity(&total, &one) && !total.blocks);
    --one.write_evictions;
    assert(add_activity(&total, &one) && total.write_evictions == UINT64_MAX - 1);
    total = (activity_counts_t){.write_evictions = 2};
    assert(!add_activity(&total, &one) && !total.blocks && total.write_evictions == 2);
    total = (activity_counts_t){0};
    one = (activity_counts_t){.blocks = 1, .load_delay_x4 = PRESSURE_LIMIT + 1};
    assert(!add_activity(&total, &one) && !total.blocks);
    --one.load_delay_x4;
    assert(add_activity(&total, &one) && total.load_delay_x4 == PRESSURE_LIMIT);
    one = (activity_counts_t){.blocks = UINT64_MAX / PRESSURE_LIMIT + 1,
                              .load_delay_x4 = UINT64_MAX - PRESSURE_LIMIT + 1};
    assert(!add_activity(&total, &one) && total.blocks == 1 && total.load_delay_x4 == PRESSURE_LIMIT);
    --one.load_delay_x4;
    assert(add_activity(&total, &one) && total.load_delay_x4 == UINT64_MAX);
    total = (activity_counts_t){0};
    one = (activity_counts_t){.blocks = 1, .divides = 2, .overlapped_divides = 3};
    assert(!add_activity(&total, &one) && !total.blocks && !total.overlapped_divides);
    --one.overlapped_divides;
    assert(add_activity(&total, &one) && total.divides == 2 && total.overlapped_divides == 2);
    total = (activity_counts_t){0};
    one = (activity_counts_t){.blocks = 1, .bounded_hops = 2};
    assert(!add_activity(&total, &one) && !total.bounded_hops);
    one.bounded_hops = 1;
    assert(add_activity(&total, &one) && total.bounded_hops == 1);
}

static void check_activity_regions(void) {
    activity_tables_t tables = {0};
    const uint64_t stride = (uint64_t)REGION_SETS << 12;
    /* Fill set 1 starting at page zero, then promote its second-oldest page. */
    for (int i = 0; i < 4; ++i)
        assert(insert_region(tables.tags, REGION_SETS, i * stride));
    assert(!insert_region(tables.tags, REGION_SETS, stride + 4095));
    /* The highest page needs a full-width tag and belongs to set 0. */
    assert(insert_region(tables.tags, REGION_SETS, UINT64_MAX));
    assert(tables.tags[0][0] == (UINT64_C(1) << 52));
    assert(insert_region(tables.tags, REGION_SETS, 4 * stride));
    const uint64_t expected[] = {1 + 4 * REGION_SETS, 1 + REGION_SETS,
                                 1 + 3 * REGION_SETS, 1 + 2 * REGION_SETS};
    assert(!memcmp(tables.tags[1], expected, sizeof(expected)));
    assert(insert_region(tables.tags, REGION_SETS, 0)); /* The fifth page evicted page zero. */
    assert(!insert_region(tables.tags, REGION_SETS, 4095));
    assert(!insert_region(tables.tags, REGION_SETS, UINT64_MAX - 4095));
    /* An ordinary region cannot warm the separate stride history.
     * Only the fifth distinct page in one set evicts page zero. */
    for (unsigned i = 0; i <= REGION_WAYS; ++i)
        assert(insert_region(tables.strided[0], STRIDE_SETS, (uint64_t)i * STRIDE_SETS << 12));
    assert(insert_region(tables.strided[0], STRIDE_SETS, 0));
    assert(!insert_region(tables.strided[0], STRIDE_SETS, 4095));
    assert(insert_region(tables.strided[1], STRIDE_SETS, 4095));
    assert(!insert_region(tables.strided[1], STRIDE_SETS, 0));
    assert(!insert_region(tables.tags, REGION_SETS, 0));
}

static void check_activity_windows(byte *routine) {
    /* A regular sample always contributes pressure and indirects.
     * Only the DIV and residual counters have a bounded window. */
    const unsigned widths[] = {4, 5, 8, 9, 16, 17, 32, 255};
    for (unsigned j = 0; j < sizeof(widths)/sizeof(*widths); ++j) {
        unsigned n = widths[j];
        for (unsigned excess = 0; excess <= 9; ++excess) {
            uint32_t tag = ACT_TAG | ACT_NO_ADDRESS | (3u << ACT_DIV) |
                           (2u << ACT_INDIRECT) | (excess << ACT_EXCESS) | n;
            thread_data_t d = {0};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            slots[RAW_TLS_BOUNDARY_COUNT] = 0;
            d.instructions = UINT64_MAX - 65536;
            unsigned window = excess > 8 ? 8 : 16 - excess;
            for (unsigned i = 0; i < n; ++i) {
                d.locality.next = d.instructions - n + i;
                observe_activity(&d, tag, ENTRY_PC, true, n);
                activity_counts_t s = d.activity.sum;
                assert(s.blocks == i+1 && s.indirect == 2*(i+1));
                assert(s.excess_x4 == excess * (i < 4 ? i+1 : 4));
                assert(s.divides == 3 * (i < window ? i+1 : window));
                assert(s.pressure_x128 == (i+1) * ((128*(1+excess)+n/2)/n));
            }
        }
    }
}

/* A whole path need not repeat for one conditional to have a short
 * period. The two filler sites differ on every visit. */
static void feed_branch_pattern(thread_data_t *d, app_pc pc, uint32_t desc, uint32_t bits) {
    activity_state_t *s = &d->activity;
    s->circuit_next = 1;
    s->regular_branch = false;
    for (unsigned i = 0; i < CIRCUIT_LENGTH && s->circuit_next; ++i) {
        unsigned pos = i % 4;
        app_pc site = !pos ? pc : pos == 1 ? pc + 4 + 4 * ((bits >> (i / 4 % 32)) & 1)
                                            : pc + 16 + 4 * i;
        follow_circuit(d, site, pos ? 0 : desc);
    }
    assert(!s->circuit_next && !s->repeating);
}

static void check_branch_patterns_replay(byte *routine) {
    uint32_t branch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
    activity_tables_t tables = {0};
    thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
    activity_state_t *s = &d.activity;
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, -1, routine);
    /* At lag 16 these two halves differ by two bits. The second
     * observation has a different phase and the same lag. */
    feed_branch_pattern(&d, ENTRY_PC, branch, 0x43434b4b);
    assert(!s->regular_branch && s->candidate_periods == 0x8080);
    feed_branch_pattern(&d, ENTRY_PC, branch, 0x831c831c);
    assert(s->regular_branch && s->candidate_periods == 0x8000);
    assert(!circuit_member(s, ENTRY_PC, branch, 0));
    s->sum.blocks = CIRCUIT_GAP - 1;
    unsigned index = branch_slot(ENTRY_PC);
    tables.history[index].from = ENTRY_PC;
    tables.history[index].to = ENTRY_PC + 4;
    observe_activity(&d, branch, ENTRY_PC, true, 2);
    assert(s->periodic_pending && s->sum.pressure_x128 == 64);
    observe_activity(&d, 0, ENTRY_PC + 8, false, 2);
    assert(s->sum.changes == 1 && s->sum.periodic_changes == 1);
    observe_activity(&d, branch, ENTRY_PC, true, 2);
    assert(!s->periodic_pending); /* the previous observation has expired */
    s->sum.blocks = 0;
    s->pending = NULL;
    /* A different word, descriptor, or PC cannot carry over a match. */
    slots[RAW_TLS_BOUNDARY_COUNT] = UINT64_C(1) << 32;
    feed_branch_pattern(&d, ENTRY_PC, branch, 0x831c831c);
    assert(!s->regular_branch);
    feed_branch_pattern(&d, ENTRY_PC, branch + 1, 0x831c831c);
    assert(!s->regular_branch);
    feed_branch_pattern(&d, ENTRY_PC + 4, branch + 1, 0x831c831c);
    assert(!s->regular_branch);
    /* Seven or fewer minority visits, or no qualifying lag. */
    feed_branch_pattern(&d, ENTRY_PC, branch, 0x10101010);
    assert(!s->candidate_periods && !s->regular_branch);
    feed_branch_pattern(&d, ENTRY_PC, branch, 0x83b7c95b);
    assert(!s->candidate_periods && !s->regular_branch);
    feed_branch_pattern(&d, ENTRY_PC, branch, 0x11111111);
    assert(!s->regular_branch && s->candidate_periods == 0x8888);
    activity_site_t *a = tables.circuit;
    /* A second frequent conditional on the route must have at
     * least one compatible lag. An unrelated shuffle vetoes it. */
    for (unsigned pass = 0; pass < 2; ++pass) {
        unsigned bits = pass ? 0x83b7c95b : 0x43434b4b;
        for (unsigned j = 0; j < 32; ++j) {
            a[4*j+2] = (activity_site_t){ENTRY_PC + 16, branch, 0};
            a[4*j+3].pc = ENTRY_PC + 20 + 4 * ((bits >> j) & 1);
        }
        check_branch_patterns(s, 128);
        if (pass)
            assert(!s->regular_branch && !s->candidate_periods);
        else
            assert(s->regular_branch && s->candidate_periods == 0x8080);
    }
    app_pc successor = a[1].pc;
    a[1].pc = ENTRY_PC;
    assert(branch_periods(a, &tables, 128, NULL) == UINT64_MAX);
    a[1].pc = ENTRY_PC + 12;
    assert(branch_periods(a, &tables, 128, NULL) == UINT64_MAX);
    a[1].pc = successor;
    a[124].word ^= 1;
    assert(branch_periods(a, &tables, 128, NULL) == UINT64_MAX);
    a[124].pc = ENTRY_PC + 2 * BRANCH_SLOTS;
    check_branch_patterns(s, 128);
    assert(!s->candidate_periods && !s->regular_branch);

    /* Dense changes get an allowance only for a confirmed, short
     * single read. Replaying a compatible period drops it immediately. */
    for (unsigned visits = 31; visits <= 64; visits += visits < 32 ? 1 : 16) {
        for (unsigned mode = 0; mode < 9; ++mode) {
            memset(&tables, 0, sizeof(tables));
            memset(s, 0, sizeof(*s));
            s->tables = &tables;
            app_pc pc = ENTRY_PC;
            unsigned tag = ACT_TAG | ACT_BRANCH | 4;
            if (mode == 1) tag |= ACT_NO_ADDRESS;
            if (mode == 2) tag |= 1u << ACT_EXCESS;
            if (mode == 3) tag |= 1u << ACT_INDIRECT;
            if (mode == 4) tag |= 1u << ACT_DIV;
            unsigned word = mode == 5 ? 2 : 1;
            if (mode == 7) word |= ACT_SIMD_UPDATE;
            if (mode == 8) word |= ACT_EXIT;
            for (unsigned pass = 0; pass < 3; ++pass) {
                uint64_t bits = pass == 0 ? UINT64_C(0x8b399c7a612e42b5) :
                                pass == 1 ? UINT64_C(0xe1cd7345cb8294d6) :
                                            UINT64_C(0x5555555555555555);
                if (mode == 6 && pass == 1)
                    pc += 2 * BRANCH_SLOTS;
                for (unsigned k = 0; k < visits; ++k) {
                    a[2*k] = (activity_site_t){pc, tag, word};
                    a[2*k+1].pc = pc + 4 + 4 * ((bits >> k) & 1);
                }
                check_branch_patterns(s, 128);
                unsigned cycles = visits >= 32 && !mode && pass == 1 ? 12 : 0;
                const branch_pattern_t *pattern = &s->patterns[branch_slot(pc) % PATTERN_SLOTS];
                assert(!s->regular_branch && pattern->penalty == cycles);
                if (cycles) {
                    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
                    observe_activity(&d, tag, pc, true, 4);
                    assert(s->sum.pressure_x128 == 96 + 1536);
                    s->sum.blocks = CIRCUIT_GAP;
                    observe_activity(&d, tag, pc, true, 4);
                    assert(s->sum.pressure_x128 == 2 * 96 + 1536);
                    slots[RAW_TLS_BOUNDARY_COUNT] = 0;
                }
            }
        }
    }
    memset(s, 0, sizeof(*s));
    s->tables = &tables;

    /* At three blocks per visit the complete trace contains two
     * repetitions. Its first 128 edges alone cannot prove lag 32. */
    memset(s, 0, sizeof(*s));
    memset(&tables, 0, sizeof(tables));
    s->tables = &tables;
    unsigned load_tag = ACT_TAG | ACT_BRANCH | 2;
    for (unsigned i = 0; i < 64; ++i) {
        a[3*i] = (activity_site_t){ENTRY_PC, load_tag, 1};
        a[3*i+1].pc = ENTRY_PC + 4 + 4 * ((0x9a3ec14eu >> (i % 32)) & 1);
        a[3*i+2].pc = ENTRY_PC + 12;
    }
    uint64_t lag = UINT64_C(1) << 31;
    assert(!(branch_periods(a, &tables, 128, NULL) & lag));
    assert(branch_periods(a, &tables, 192, NULL) & lag);
    branch_pattern_t *direct = &s->patterns[branch_slot(ENTRY_PC) % PATTERN_SLOTS];
    check_branch_patterns(s, 192);
    assert(!direct->regular && !direct->penalty && (direct->periods & lag));
    s->sum.blocks += 2 * CIRCUIT_GAP;
    check_branch_patterns(s, 192);
    assert(direct->regular && !direct->penalty);
    s->sum.blocks += 2 * CIRCUIT_GAP + 1;
    check_branch_patterns(s, 192);
    assert(!direct->regular && !direct->penalty);
    a[3*60].word = 2;
    check_branch_patterns(s, 192);
    assert(!direct->site.pc);

    /* Two interleaved loads can have opposite behavior. Losing a
     * slot to the other site must never carry over confirmation. */
    for (unsigned collide = 0; collide <= 1; ++collide) {
        memset(s, 0, sizeof(*s));
        memset(&tables, 0, sizeof(tables));
        s->tables = &tables;
        app_pc other = ENTRY_PC + 2 * PATTERN_SLOTS + (collide ? 0 : 2);
        for (unsigned i = 0; i < 32; ++i) {
            a[4*i] = (activity_site_t){ENTRY_PC, load_tag, 1};
            a[4*i+1].pc = ENTRY_PC + 32 + 4 * ((0xcb8294d6u >> i) & 1);
            a[4*i+2] = (activity_site_t){other, load_tag, 1};
            a[4*i+3].pc = ENTRY_PC + 64 + 4 * (i & 1);
        }
        check_branch_patterns(s, 128);
        s->sum.blocks += CIRCUIT_GAP;
        check_branch_patterns(s, 128);
        assert(!s->regular_branch && !s->candidate_periods);
        const branch_pattern_t *alternate = &s->patterns[branch_slot(other) % PATTERN_SLOTS];
        assert(alternate->regular == !collide && alternate->site.pc == other);
        assert(direct->penalty == (collide ? 0 : 12));
    }
    memset(s, 0, sizeof(*s));
    s->tables = &tables;

    /* The first 32 visits alternate perfectly. A disordered suffix
     * contradicts every short lag, even across two matching traces. */
    memset(&tables, 0, sizeof(tables));
    memset(s, 0, sizeof(*s));
    s->tables = &tables;
    for (unsigned k = 0; k < 64; ++k) {
        unsigned arm = (UINT64_C(0x8b399c7a55555555) >> k) & 1;
        a[2*k] = (activity_site_t){ENTRY_PC, branch, 0};
        a[2*k+1].pc = ENTRY_PC + 4 + 4 * arm;
        if (k == 31)
            assert(branch_periods(a, &tables, 128, NULL) & 2);
    }
    assert(!branch_periods(a, &tables, 128, NULL));
    check_branch_patterns(s, 128);
    check_branch_patterns(s, 128);
    assert(!s->regular_branch && !s->candidate_periods);

    /* A period can appear to match when all changes are in
     * the gap between the two compared runs. Both ends here
     * contain only zeros. The middle has eight ones in twelve. */
    for (unsigned pass = 0; pass < 2; ++pass) {
        memset(a, 0, sizeof(tables.circuit));
        uint64_t bits = (pass ? UINT64_C(0xdb6) : UINT64_C(0xeec)) << 20;
        for (unsigned k = 0; k < 52; ++k) {
            a[2*k] = (activity_site_t){ENTRY_PC, branch, 0};
            a[2*k+1].pc = ENTRY_PC + 4 + 4 * ((bits >> k) & 1);
        }
        uint64_t periods = branch_periods(a, &tables, 128, NULL);
        assert(periods != UINT64_MAX && !(periods & (UINT64_C(1) << 31)));
    }

    /* Both heads occur at least 40 times. The first head's irregular
     * outcomes must veto the second's lag even when they occupy
     * the same branch history slot. */
    for (unsigned collide = 0; collide <= 1; ++collide) {
        app_pc second = ENTRY_PC + 2 * BRANCH_SLOTS + 4 * (1 - collide);
        unsigned j = 0, first_b = 0;
        memset(a, 0, sizeof(tables.circuit));
        for (unsigned k = 0; j < 128; ++k) {
            a[j++] = (activity_site_t){ENTRY_PC, branch, 0};
            if ((UINT64_C(0xb672d8de42) >> k) & 1)
                a[j++].pc = ENTRY_PC + 16;
            if (!k)
                first_b = j;
            a[j++] = (activity_site_t){second, branch, 0};
            if ((0xb361u >> (k % 17)) & 1)
                a[j++].pc = ENTRY_PC + 20;
        }
        if (j == 128)
            a[j].pc = ENTRY_PC;
        assert(!branch_periods(a, &tables, 128, NULL));
        assert(branch_periods(a + first_b, &tables, 128, NULL) & (UINT64_C(1) << 16));
        for (unsigned probe = 0; probe < 2; ++probe) {
            check_branch_patterns(s, 128);
            assert(!s->candidate_periods && !s->regular_branch);
        }
    }

    /* Twenty pairs are required beyond lag 16. Cover the first,
     * last and a high-bit lag, both sides of a tolerance transition
     * and a site which changes shape after the first 32 visits. */
    const unsigned lags[] = {17, 24, 31, 32, 33, 40, 44};
    const unsigned lengths[] = {19, 20, 23, 24, 35, 36, 47};
    for (unsigned i = 0; i < sizeof(lags) / sizeof(lags[0]); ++i) {
        unsigned lag = lags[i];
        uint64_t mask = UINT64_C(1) << (lag - 1);
        for (unsigned j = 0; j < sizeof(lengths) / sizeof(lengths[0]); ++j) {
            unsigned pairs = lengths[j], visits = lag + pairs;
            if (visits > 64)
                continue;
            for (unsigned errors = 0; errors <= pairs / 12 + 1; ++errors) {
                memset(a, 0, sizeof(tables.circuit));
                for (unsigned k = 0; k < visits; ++k) {
                    unsigned bit = (0x94c7b361u >> (k % lag % 32)) & 1u;
                    bit ^= k + errors >= visits;
                    a[2*k] = (activity_site_t){ENTRY_PC, branch, 0};
                    a[2*k+1].pc = ENTRY_PC + 4 + 4 * bit;
                }
                uint64_t observed = branch_periods(a, &tables, 128, NULL);
                assert(observed != UINT64_MAX);
                assert(!!(observed & mask) == (pairs >= 20 && errors <= pairs / 12));
                if (pairs == 20 && !errors) {
                    s->candidate_periods = 0;
                    check_branch_patterns(s, 128);
                    assert(!s->regular_branch && (s->candidate_periods & mask));
                    check_branch_patterns(s, 128);
                    assert(s->regular_branch && (s->candidate_periods & mask));
                }
                a[2*visits-2].word ^= 1;
                assert(branch_periods(a, &tables, 128, NULL) == UINT64_MAX);
            }
        }
    }
}

/* A load branches to one of two arithmetic blocks, then a common
 * conditional latch. The probe contains 85 complete visits. */
static void check_guarded_branches(byte *routine) {
    enum { VARIABLE, REGULAR, EXTRA_READ, LOST_ADDRESS, CHANGED_DESC, CHANGED_WORD,
           SELF_EDGE, LARGE_BLOCK, EXTRA_WORK, TOO_MANY, INTERRUPTED };
    uint32_t head = ACT_TAG | ACT_BRANCH | 3;
    uint32_t jump = ACT_TAG | ACT_NO_ADDRESS | 2;
    uint32_t latch = jump | ACT_BRANCH;
    for (unsigned mode = VARIABLE; mode <= INTERRUPTED; ++mode) {
        thread_data_t d = {.locality.phase = 1};
        activity_tables_t tables = {0};
        activity_state_t *s = &d.activity;
        s->tables = &tables;
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        s->circuit_next = 1;
        live_work = NULL;
        uint64_t bits = mode == REGULAR ? UINT64_C(0xaaaaaaaaaaaaaaaa)
                                        : UINT64_C(0x7c3d095d33a013bc);
        unsigned flips = 0, previous = 0;
        for (unsigned j = 0; j < CIRCUIT_LENGTH && s->circuit_next; ++j) {
            unsigned visit = j / 3;
            unsigned bit = (bits >> (visit & 63)) & 1;
            app_pc pc = ENTRY_PC;
            uint32_t desc = head, word = 1;
            if (j % 3 == 1) {
                if (visit && previous != bit)
                    ++flips;
                previous = bit;
                pc += 4 + 4 * bit;
                desc = jump;
                word = ACT_DIRECT_JUMP;
                if (mode == TOO_MANY)
                    pc += 32 * visit;
                if (mode == SELF_EDGE)
                    pc = ENTRY_PC;
            } else if (j % 3 == 2) {
                pc += 20;
                desc = latch;
                word = 0;
                if (mode == EXTRA_READ) {
                    desc = ACT_TAG | ACT_BRANCH | 2;
                    word = 1;
                }
                if (mode == EXTRA_WORK)
                    desc |= 1u << ACT_EXCESS;
                if (mode == LARGE_BLOCK)
                    desc += ACT_BRANCH_WINDOW - 2;
            } else if (mode == LOST_ADDRESS) {
                desc |= ACT_NO_ADDRESS;
            } else if (j == 240) {
                desc += mode == CHANGED_DESC;
                if (mode == CHANGED_WORD)
                    word = 0;
                if (mode == INTERRUPTED) {
                    assert(s->guard_sites && s->circuit_next);
                    d.locality.next = d.instructions;
                    tls_callback(&d, (int)latch, 2, pc);
                    break;
                }
            }
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            follow_circuit(&d, pc, desc);
        }
        assert(!s->circuit_next);
        if (mode > REGULAR) {
            assert(!s->guard_sites);
            continue;
        }
        unsigned same = 84 - flips;
        unsigned cost = mode == REGULAR ? 0 : flips >= same ? 12 : (12 * flips + same/2) / same;
        unsigned work = ACT_TRANSFER_X4 * 255 + 4 * 85 * cost;
        unsigned pressure = (128 * work + 297) / 595;
        assert(s->guard_sites == 4 && s->guard_pressure == pressure);
        assert(s->guard_regular == (unsigned)(mode == REGULAR));
        slots[RAW_TLS_BOUNDARY_COUNT] = UINT64_C(1) << 32;
        s->sum.blocks = CIRCUIT_GAP - 1;
        observe_activity(&d, head, ENTRY_PC, true, 3);
        assert(s->sum.pressure_x128 == 128 + pressure && !s->successor_pressure);
        assert(s->periodic_pending == (mode == REGULAR));
        observe_activity(&d, jump, ENTRY_PC + 4, false, 2);
        observe_activity(&d, head, ENTRY_PC, true, 3);
        assert(s->sum.pressure_x128 == 256 + pressure && s->successor_pressure);
        assert(!s->periodic_pending);
    }
}

/* Extend only the block with the observed read. A long comparison
 * keeps transfers and regularity, without another miss allowance. */
static void check_observed_guards(void) {
    for (unsigned computed = 0; computed <= 1; ++computed) {
        for (unsigned n = ACT_BRANCH_WINDOW - 1; n <= ACT_BRANCH_WINDOW + 1; ++n) {
            activity_tables_t t = {0};
            activity_state_t s = {.tables = &t};
            uint32_t desc = ACT_TAG | ACT_BRANCH | (computed ? ACT_NO_ADDRESS : 0) | n;
            unsigned word = computed ? ACT_EXIT | (1u << ACT_BASE) | 1 : 1;
            unsigned flips = 0, prev = 0;
            for (unsigned i = 0; i < CIRCUIT_LENGTH; ++i) {
                unsigned bit = (UINT64_C(0x7c3d095d33a013bc) >> ((i/3) & 63)) & 1;
                uint32_t two = ACT_TAG | ACT_NO_ADDRESS | 2;
                if (i % 3 == 0) {
                    t.circuit[i] = (activity_site_t){ENTRY_PC, desc, word};
                } else if (i % 3 == 1) {
                    flips += i > 1 && bit != prev;
                    prev = bit;
                    t.circuit[i] = (activity_site_t){ENTRY_PC + 8 + 4 * bit, two, ACT_DIRECT_JUMP};
                } else {
                    t.circuit[i] = (activity_site_t){ENTRY_PC + 32, two | ACT_BRANCH, 0};
                }
            }
            guard_trace(&s, CIRCUIT_LENGTH);
            unsigned cost = n < ACT_BRANCH_WINDOW ? branch_penalty(85, flips) : 0;
            unsigned work = ACT_TRANSFER_X4 * 255 + 4 * 85 * cost;
            unsigned span = 85 * (n + 4);
            assert(s.guard_sites == 4 && !s.guard_regular);
            assert(s.guard_pressure == (128 * work + span/2) / span);
        }
    }
}

/* Two separate loaded values behind bounds checks. Both address
 * expressions are computed within their respective blocks. */
static void check_two_read_guards(void) {
    uint32_t branch = ACT_TAG | ACT_NO_ADDRESS | ACT_BRANCH | 4;
    uint32_t jump = ACT_TAG | ACT_NO_ADDRESS | 2;
    enum { VARIABLE, PERIODIC, STORED, SEPARATE, KEYED, SINGLE, THREE, MIXED, CHANGED };
    for (unsigned mode = VARIABLE; mode <= CHANGED; ++mode) {
        activity_tables_t t = {0};
        activity_state_t s = {.tables = &t};
        /* Five blocks per visit. Either the third or fourth block
         * follows the comparison. A final site supplies the last edge. */
        uint64_t bits = mode == PERIODIC ? UINT64_C(0xaaaaaaaaaaaaaaaa)
                                        : UINT64_C(0x7c3d095d33a013bc);
        unsigned changes = 0;
        for (unsigned i = 0; i < 51; ++i) {
            unsigned arm = (bits >> i) & 1;
            if (i && arm != ((bits >> (i-1)) & 1))
                ++changes;
            activity_site_t *a = t.circuit + 5*i;
            a[0] = (activity_site_t){ENTRY_PC, branch, mode == THREE};
            a[1] = (activity_site_t){ENTRY_PC+4, mode == KEYED ? branch & ~ACT_ADDRESS_MASK : branch, 1};
            a[2] = (activity_site_t){ENTRY_PC+8, branch, mode != SINGLE};
            if (mode == SEPARATE) {
                activity_site_t tmp = a[0];
                a[0] = a[1];
                a[1] = tmp;
            }
            if (mode == MIXED && arm) {
                activity_site_t tmp = a[1];
                a[1] = a[2];
                a[2] = tmp;
            }
            if (mode == CHANGED && i == 49)
                a[2].desc++;
            a[3] = (activity_site_t){ENTRY_PC+12+4*arm, mode == STORED ? branch : jump,
                                    mode == STORED ? ACT_LOOP_STORE : ACT_DIRECT_JUMP};
            a[4] = (activity_site_t){ENTRY_PC+20, branch, 0};
        }
        t.circuit[255] = t.circuit[0];
        guard_trace(&s, CIRCUIT_LENGTH);
        if (mode > STORED) {
            assert(!s.guard_sites);
            continue;
        }
        unsigned miss = mode == PERIODIC ? 0 : branch_penalty(51, changes);
        unsigned work = 4 * miss + (mode == STORED ? 0 : ACT_TRANSFER_X4);
        unsigned count = mode == STORED ? 20 : 18;
        assert(s.guard_sites == 6 && s.guard_regular == (mode == PERIODIC ? 4u : 0u));
        assert(s.guard_pressure == (128 * work + count/2) / count);
    }
}

static void check_indirect_fragments(byte *routine) {
    uint32_t branch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 8;
    uint32_t indirect = branch | (1u << ACT_INDIRECT);
    /* A replayed group of four sites, including two distinct forks.
     * These are the first 128 transitions of an interrupted circuit. */
    enum { VALID, IRREGULAR, FEW_READS, ONE_FORK, SELF, LONG, DIVIDE, EXCESS, PLAIN };
    for (unsigned mode = VALID; mode <= PLAIN; ++mode) {
        activity_tables_t t = {0};
        activity_state_t s = {.tables = &t};
        s.sum.blocks = CIRCUIT_GAP;
        for (unsigned j = 0; j <= CIRCUIT_LENGTH/2; ++j) {
            unsigned arm = j / 4;
            if (mode == IRREGULAR)
                arm = (UINT64_C(0x9e3779b97f4a7c15) >> (2 * (arm % 32))) & 3;
            unsigned slot = j % 4 == 0 ? 0 : j % 4 == 1 ? 1 + (arm & 1)
                          : j % 4 == 2 ? 3 : 4u + (mode != ONE_FORK && (arm & 2));
            bool read = j % 4 == 0 && (mode != FEW_READS || j < 60);
            unsigned desc = read ? indirect : branch;
            t.circuit[j] = (activity_site_t){ENTRY_PC + 4 * slot, desc, read ? 2 : 0};
        }
        activity_site_t *site = t.circuit + 127;
        if (mode == SELF)
            site->pc = site[1].pc;
        if (mode == LONG)
            site->desc += ACT_BRANCH_WINDOW - 8;
        if (mode == DIVIDE)
            site->desc |= 1u << ACT_DIV;
        if (mode == EXCESS)
            site->desc |= 1u << ACT_EXCESS;
        if (mode == PLAIN)
            site->desc &= ~ACT_BRANCH;
        /* One strong trace seeds the history. Only the following
         * trace at the same site may make the route predictable. */
        assert(!recurring_fragments(&s));
        assert(s.variable_fragment == (mode == IRREGULAR));
        assert((s.fragment_head.pc != NULL) == (mode == VALID));
        s.variable_fragment = false;
        s.sum.blocks += 2 * CIRCUIT_GAP;
        assert(recurring_fragments(&s) == (mode == VALID));
        if (mode == VALID) {
            assert(s.fragment_head.pc == ENTRY_PC && s.fragment_at == s.sum.blocks);
            s.sum.blocks += 2 * CIRCUIT_GAP + 1;
            assert(!recurring_fragments(&s));
            assert(s.fragment_at == s.sum.blocks);
            s.sum.blocks += CIRCUIT_GAP;
            s.fragment_head.word ^= 1;
            assert(!recurring_fragments(&s));
            s.sum.blocks += CIRCUIT_GAP;
            assert(recurring_fragments(&s));
            site->pc = site[1].pc;
            assert(!recurring_fragments(&s) && !s.fragment_head.pc);
        }
    }

    /* A comparison on a dependent address can pay a wait only
     * on the recurring traversal, never on a different circuit.
     * Force five pages into one set to check both reuse and eviction. */
    enum { MATCH, EXACT_CIRCUIT, STALE, NO_MATCH, VARIABLE, EXPIRED };
    for (unsigned mode = MATCH; mode <= EXPIRED; ++mode) {
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t, .locality.phase = 1};
        activity_state_t *s = &d.activity;
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        uint32_t address = (1u << ACT_BASE) | ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX);
        uint32_t word = ACT_TRAVERSAL | address | 2;
        t.circuit[0] = (activity_site_t){ENTRY_PC, indirect, word};
        t.member[branch_slot(ENTRY_PC)] = 1;
        s->repeating = mode < NO_MATCH;
        s->variable_fragment = mode == VARIABLE || mode == EXPIRED;
        s->circuit_at = s->sum.blocks = CIRCUIT_GAP;
        /* A change on the last eligible sample pays four cycles.
         * The same change one sample later pays no allowance. */
        if (s->variable_fragment)
            s->circuit_at = mode == VARIABLE ? 1 : 0;
        if (mode != EXACT_CIRCUIT)
            s->fragment_head = t.circuit[0];
        s->fragment_at = s->circuit_at - (mode == STALE);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        uint64_t total = 0;
        unsigned pos[] = {0, 32768, 65536, 0, 131072, 196608, 262144, 327680, 0,
                          32767, 65535, 98303};
        unsigned miss[] = {0, 0, 1, 0, 1, 1, 1, 1, 1, 0, 0, 1};
        for (unsigned j = 0; j < sizeof(pos)/sizeof(pos[0]); ++j) {
            observe_activity(&d, indirect, ENTRY_PC, true, 8);
            assert(s->traversal == (mode == MATCH));
            total += mode >= NO_MATCH ? 80 : 64;
            assert(s->sum.pressure_x128 == total);
            slots[RAW_TLS_SPILL_RCX] = pos[j];
            if (s->variable_fragment && j <= 1) {
                branch_slot_t *slot = &t.history[branch_slot(ENTRY_PC)];
                slot->from = ENTRY_PC;
                slot->to = ENTRY_PC + 8;
            }
            observe_activity(&d, 0, ENTRY_PC + 4, false, 1);
            total += mode == MATCH ? 1024 * miss[j] : 0;
            total += mode == VARIABLE && !j ? 256 : 0;
            assert(s->sum.pressure_x128 == total);
        }
        assert(!s->sum.addresses && !s->sum.regions && !s->sum.load_delay_x4);
    }
}

/* A burst reuses the current phase. It must not consume a target,
 * lower the evidence threshold, or give another thread a head start. */
static void check_circuit_spacing(byte *routine) {
    uint32_t branch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
    app_pc trigger = ENTRY_PC + 900;
    unsigned slot = branch_slot(trigger);
    for (unsigned top = 0; top <= 255; top += 85) {
        for (unsigned test = 0; test != 3; ++test) {
            activity_tables_t tables = {0};
            thread_data_t d = {.instructions = 4094, .activity.tables = &tables,
                               .locality = {.next = 4094, .phase = 1}};
            activity_state_t *s = &d.activity;
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            live_work_t page = {.ready = 1};
            live_work = &page;
            for (unsigned first = 1;; first = 0) {
                unsigned wait = first ? CIRCUIT_GAP : CIRCUIT_LENGTH / 2 + top;
                s->variable_fragment = true;
                s->sum.blocks = s->circuit_at + wait - 1 - (!first && test == 1);
                s->sum.changes = s->circuit_changes + CIRCUIT_CHANGES - 1 - (!first && test == 2);
                s->sum.branch_pairs = s->sum.changes;
                tables.history[slot].from = trigger;
                tables.history[slot].to = trigger + 4;
                d.locality.next = d.instructions;
                tls_callback(&d, (int)branch, 2, trigger);
                uint64_t target = d.locality.next;
                uint32_t phase = d.locality.phase = (top << 24) | 7;
                tls_callback(&d, 2, 2, trigger + 8);
                assert(d.locality.next == target && d.locality.phase == phase);
                assert(s->circuit_next == (first || !test));
                assert(s->variable_fragment == !(first || !test));
                if (!first)
                    break;
            }
        }
    }
    live_work = NULL;
}

static void check_branch_circuits(byte *routine) {
    enum { SHORT, EXACT, LONGER, ONE_BRANCH, SELF, ALTERED_WORD, ALTERED_DESC,
           COLLISION, EARLY_SAMPLE, TOO_FEW, TOO_SOON, SINGLE, SINGLE_SHORT,
           SINGLE_LONG, SINGLE_WIDE, SINGLE_DIV, SINGLE_EXCESS, SINGLE_SELF, SINGLE_ALIAS,
           SINGLE_REWRITTEN };
    uint32_t branch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
    uint32_t plain = ACT_TAG | ACT_NO_ADDRESS | 2;
    for (unsigned kind = SHORT; kind <= SINGLE_REWRITTEN; ++kind) {
        activity_tables_t tables = {0};
        thread_data_t d = {.instructions = 4094, .activity.tables = &tables,
                           .locality = {.next = 4094, .phase = 1}};
        activity_state_t *s = &d.activity;
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        live_work_t page = {.ready = 1};
        live_work = &page;
        s->sum.blocks = CIRCUIT_GAP - 1 - (kind == TOO_SOON);
        s->sum.branch_pairs = s->sum.changes = CIRCUIT_CHANGES - 1 - (kind == TOO_FEW);
        app_pc trigger = ENTRY_PC + 900;
        unsigned slot = branch_slot(trigger);
        tables.history[slot].from = trigger;
        tables.history[slot].to = trigger + 4;
        tls_callback(&d, (int)branch, 2, trigger);
        tls_callback(&d, 2, 2, trigger + 8);
        assert(s->circuit_next == (kind != TOO_FEW && kind != TOO_SOON));
        if (!s->circuit_next)
            continue;
        uint64_t target = d.locality.next;
        uint32_t phase = d.locality.phase;
        if (kind == EARLY_SAMPLE)
            s->candidate_periods = 1;
        unsigned period = kind == SHORT ? 6 : 128 + (kind == LONGER);
        /* Four complete copies suffice for A alone. Give B just one
         * successor. Keep A at the 11/12 instruction boundary. */
        bool single = kind >= SINGLE;
        uint32_t head = branch;
        if (single) {
            period = kind == SINGLE_SHORT ? 6 : 64 + (kind == SINGLE_LONG);
            head = (branch & ~255u) | (kind == SINGLE_WIDE ? 12u : 11u);
            if (kind == SINGLE_DIV)
                head |= 1u << ACT_DIV;
            if (kind == SINGLE_EXCESS)
                head |= 1u << ACT_EXCESS;
        }
        /* A B A C B D followed by unique sites. A and B each
         * have two non-self targets. The minimal route needs no
         * filler and 256 ends halfway through its final copy. */
        for (unsigned j = 0; j < CIRCUIT_LENGTH && s->circuit_next; ++j) {
            unsigned pos = j % period;
            unsigned site = pos == 2 ? 0 : pos == 4 && !single ? 1 : pos;
            if ((kind == SELF || kind == SINGLE_SELF) && pos == 3)
                site = 0;
            if (kind == COLLISION && pos == 3)
                site = 1 + BRANCH_SLOTS / 2;
            if (kind == SINGLE_ALIAS && pos == 5)
                site = BRANCH_SLOTS / 2; /* evict A after its two successors */
            uint32_t desc = site == 0 || (site == 1 && kind != ONE_BRANCH) ? head : plain;
            if (kind == SINGLE_REWRITTEN && pos == 5) {
                site = 0;
                desc = branch; /* same PC, different block */
            }
            if (kind == ALTERED_DESC && j == 255)
                desc |= ACT_BRANCH;
            if (kind == ALTERED_WORD && j == 255)
                slots[RAW_TLS_BOUNDARY_COUNT] = UINT64_C(1) << 32;
            if (kind == EARLY_SAMPLE && j == 10)
                d.locality.next = d.instructions;
            tls_callback(&d, (int)desc, desc & 255, ENTRY_PC + 4 * site);
            if (s->circuit_next)
                assert(live_room(&d) == -1);
        }
        assert(!s->circuit_next && !page.invalid && page.instructions == 4096);
        if (kind == EARLY_SAMPLE) {
            assert(!s->repeating && !s->candidate_periods && s->sum.blocks == CIRCUIT_GAP + 1);
            continue;
        }
        assert(d.locality.next == target && d.locality.phase == phase);
        assert(s->sum.blocks == CIRCUIT_GAP && s->sum.changes == CIRCUIT_CHANGES);
        if (single) {
            assert(!s->repeating && !s->candidate_periods);
            assert(s->regular_branch == (kind == SINGLE || kind == SINGLE_SHORT));
            if (!s->regular_branch)
                continue;
            /* Only the exact site earns periodic credit. Its ordinary
             * block cost remains even when the successor changes. */
            enum { MATCH, OTHER_SITE, OTHER_DESC, OTHER_WORD };
            for (unsigned test = MATCH; test <= OTHER_WORD; ++test) {
                app_pc pc = ENTRY_PC + (test == OTHER_SITE ? 4 : 0);
                uint32_t tag = test == OTHER_DESC ? branch : head;
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(test == OTHER_WORD) << 32;
                slot = branch_slot(pc);
                tables.history[slot].from = pc;
                tables.history[slot].to = pc + 4;
                uint64_t pressure = s->sum.pressure_x128;
                d.locality.next = d.instructions;
                tls_callback(&d, (int)tag, tag & 255, pc);
                assert(s->periodic_pending == (test == MATCH));
                tls_callback(&d, 2, 2, ENTRY_PC + 12);
                if (test == MATCH)
                    assert(s->sum.pressure_x128 - pressure == (128 + 5) / 11);
                assert(s->sum.changes == CIRCUIT_CHANGES + test + 1 && s->sum.periodic_changes == 1);
            }
            continue;
        }
        bool regular = kind == SHORT || kind == EXACT;
        assert(s->repeating == regular);
        assert(circuit_member(s, ENTRY_PC, branch, 0) == regular);
        assert(!circuit_member(s, ENTRY_PC, plain, 0));
        assert(!circuit_member(s, ENTRY_PC, branch, 1));
        assert(!circuit_member(s, ENTRY_PC + 2 * BRANCH_SLOTS, branch, 0));
        slot = branch_slot(ENTRY_PC);
        tables.history[slot].from = ENTRY_PC;
        tables.history[slot].to = ENTRY_PC + 4;
        d.locality.next = d.instructions;
        slots[RAW_TLS_BOUNDARY_COUNT] = 0;
        uint64_t pressure = s->sum.pressure_x128;
        tls_callback(&d, (int)branch, 2, ENTRY_PC);
        assert(s->periodic_pending == regular);
        tls_callback(&d, 2, 2, ENTRY_PC + 12);
        assert(s->sum.pressure_x128 - pressure == (regular ? 0u : 64u));
        assert(s->sum.changes == CIRCUIT_CHANGES + 1 && s->sum.periodic_changes == (unsigned)regular);
        s->sum.blocks = s->circuit_at + CIRCUIT_GAP;
        assert(circuit_member(s, ENTRY_PC, branch, 0) == regular);
        ++s->sum.blocks;
        assert(!circuit_member(s, ENTRY_PC, branch, 0));
    }
    live_work = NULL;
}

/* Exercise the same bounded observation on a pointer available at
 * entry and a base computed by the block itself. Put zero in the
 * other register snapshot so a read at the wrong point must fail. */
static void check_record_trace(byte *routine) {
    enum { HOT, CONFLICT, SCATTERED, STRIDE, BACKWARD, NO_FLIPS, TOO_FEW,
           WRONG_DESC, WRONG_WORD, NULL_VALUE, RESTART, NEXT_TARGET, LOST_PC };
    const unsigned order[] = {1, 5, 3, 6};
    for (unsigned computed = 0; computed < 2; ++computed) {
        unsigned n = computed ? 5 : 4;
        uint32_t desc = ACT_TAG | ACT_BRANCH | n |
                        (computed ? ACT_NO_ADDRESS : STREAM_NULL << ACT_INDEX);
        uint32_t word = computed ? LOCALITY_ORDER | ACT_EXACT_BASE | 1u :
                        LOCALITY_NODE | 3u | (1u << ACT_INDEX) | (6u << ACT_SCALE);
        activity_site_t site = {ENTRY_PC, desc, word};
        for (int mode = HOT; mode <= LOST_PC; ++mode) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables, .locality.next = 4096};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            reg_t *rax = (reg_t *)d.boundary_stack_top - 2;
            node_probe_t *q = &d.activity.node;
            start_nodes(&d, &site, computed ? NODE_EXACT : NODE_POINTER);
            assert(!q->left);
            /* A node probe must not force any of the ten gap bits. */
            d.locality.phase = (1u << 15) | (3u << 22);
            start_nodes(&d, &site, computed ? NODE_EXACT : NODE_POINTER);
            assert(q->left == NODE_STEPS);
            for (unsigned i = 0; i < NODE_STEPS / 2 && q->left; ++i) {
                uint64_t index = mode <= CONFLICT ? order[i % 4] :
                                 mode == STRIDE ? i : mode == BACKWARD ? NODE_STEPS - i : i * i;
                uint64_t address = mode == NULL_VALUE && i == 30 ? 0 : 0x1000 + 128 * index;
                *rax = computed ? 0 : address;
                uint32_t given = desc + (i == 30 && mode == WRONG_DESC);
                uint32_t raw = word ^ (i == 30 && mode == WRONG_WORD);
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)raw << 32 | given;
                tls_callback(&d, (int)given, given & 255,
                             mode == TOO_FEW && i >= 20 ? ENTRY_PC + 8 : ENTRY_PC);
                if (!q->left)
                    break;
                if (mode == RESTART && i == 30) {
                    clear_pending_samples(&d);
                    break;
                }
                if (mode == NEXT_TARGET && i == 30)
                    d.locality.next = d.instructions;
                unsigned dir = mode == NO_FLIPS ? 0 : (i ^ (mode == CONFLICT ? i / 4 : 0)) & 1;
                *rax = computed ? address : 0;
                slots[RAW_TLS_BOUNDARY_COUNT] = 0;
                app_pc next = mode == LOST_PC && i == 30 ? NULL : ENTRY_PC + 24 + dir * 24;
                /* The intervening block may itself carry a chain tag. */
                int tag = i == 23 ? -(2 << LOCALITY_COUNT_SHIFT) : 3;
                tls_callback(&d, tag, 3, next);
            }
            assert(!q->left && !q->pending);
            if (mode == NEXT_TARGET) {
                assert(d.activity.sum.blocks == 1 && d.locality.next > d.instructions);
            } else {
                assert(!d.activity.sum.blocks && d.locality.next == 4096 &&
                       d.locality.phase == ((1u << 15) | (3u << 22)));
            }
            if (mode >= TOO_FEW) {
                assert(!recent_nodes(&d.activity, &site));
                continue;
            }
            const node_history_t *r = recent_nodes(&d.activity, &site);
            assert(r && r->total == NODE_STEPS * 3 / 8);
            assert(r->cold == (mode <= CONFLICT ? 0 : r->total));
            assert(r->regular == (mode == HOT));
            assert(r->scattered == (mode <= SCATTERED));
            assert((r->penalty == 0) == (mode == HOT || mode == NO_FLIPS));
            assert(r->penalty <= 12 * r->total);
            unsigned penalty = r->penalty;
            start_nodes(&d, &site, computed ? NODE_EXACT : NODE_POINTER);
            stop_nodes(q);
            assert(recent_nodes(&d.activity, &site) && r->penalty == penalty);
            activity_site_t other = site;
            other.pc += 2 * EXIT_SLOTS;
            assert(!recent_nodes(&d.activity, &other));
            other = site;
            ++other.word;
            assert(!recent_nodes(&d.activity, &other));
            other = site;
            ++other.desc;
            assert(!recent_nodes(&d.activity, &other));
            other = site;
            other.pc += 2;
            node_history_t *adj = &tables.records[branch_slot(other.pc) % EXIT_SLOTS];
            *adj = *r;
            adj->site = other;
            assert(recent_nodes(&d.activity, &other) == adj);
            assert(recent_nodes(&d.activity, &site) == r);
            d.activity.sum.blocks += CIRCUIT_GAP;
            assert(recent_nodes(&d.activity, &site));
            ++d.activity.sum.blocks;
            assert(!recent_nodes(&d.activity, &site));
            clear_pending_samples(&d);
            assert(!r->total);
        }
    }
}

/* Completed traces replace one branch allowance within the same
 * pressure budget. Stale results cannot change a later observation. */
static void check_record_cost(byte *routine) {
    enum { UNKNOWN, EXPIRED, COLD, HALF, HOT, ALREADY_PAID };
    for (unsigned computed = 0; computed < 2; ++computed) {
        unsigned n = computed ? 5 : 4;
        uint32_t desc = ACT_TAG | ACT_BRANCH | n |
                        (computed ? ACT_NO_ADDRESS : STREAM_NULL << ACT_INDEX);
        uint32_t word = computed ? LOCALITY_ORDER | ACT_EXACT_BASE | 1u :
                        LOCALITY_NODE | 3u | (1u << ACT_INDEX) | (6u << ACT_SCALE);
        unsigned normal = 0;
        for (int mode = UNKNOWN; mode <= ALREADY_PAID; ++mode) {
            activity_tables_t t = {0};
            thread_data_t d = {.activity.tables = &t, .locality.phase = 1};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            ((reg_t *)d.boundary_stack_top)[-2] = 4096;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
            activity_state_t *s = &d.activity;
            unsigned misses = mode == HOT ? 0 : mode == HALF ? 8 : 16;
            t.records[branch_slot(ENTRY_PC) % EXIT_SLOTS] = (node_history_t){
                .site = {ENTRY_PC, desc, word}, .regular = mode == HOT,
                .cold = misses, .total = mode == UNKNOWN ? 0 : 16, .penalty = 8 * misses,
                .scattered = true};
            if (mode == EXPIRED)
                s->sum.blocks = CIRCUIT_GAP + 1;
            if (mode == ALREADY_PAID) {
                branch_pattern_t *p = &s->patterns[branch_slot(ENTRY_PC) % PATTERN_SLOTS];
                p->site = (activity_site_t){ENTRY_PC, desc, boundary_reads(&d)};
                p->penalty = 6;
            }
            observe_activity(&d, desc, ENTRY_PC, true, n);
            if (mode == UNKNOWN)
                normal = s->sum.pressure_x128;
            unsigned branch = mode < COLD ? 0 : mode == ALREADY_PAID ? 6 : misses / 2;
            unsigned wait = computed && mode >= COLD ? (mode == HOT ? 4 : misses / 4) : 0;
            unsigned expected = normal;
            if (mode == ALREADY_PAID) {
                expected += (128 * 4 * branch + n / 2) / n;
                branch = 0;
            }
            expected += (128 * 4 * (wait + branch) + n / 2) / n;
            assert(s->sum.pressure_x128 == expected);
            if (computed) {
                assert(s->exit_word == (word & ~ACT_FIRST_STREAM));
                if (mode == COLD || mode == HALF) {
                    /* This branch already paid for its changing successor.
                     * The exact address still belongs to a recent fill.
                     * Check a hot page and the capped cold delay. */
                    unsigned i = branch_slot(ENTRY_PC);
                    unsigned slot = ((ptr_uint_t)ENTRY_PC >> 2) % EXIT_SLOTS;
                    t.history[i].from = ENTRY_PC;
                    t.history[i].to = ENTRY_PC + 4;
                    s->fill_tick = s->sum.blocks;
                    s->fill_lo = 4096;
                    s->fill_hi = s->fill_lo + (4u << 20);
                    t.exits[slot].pc = ENTRY_PC;
                    t.exits[slot].address = 4096 + (mode == COLD ? 1048576 : 65536);
                    s->exit_seen = s->exit_far = 1u << slot;
                    if (mode == HALF)
                        assert(comparison_page(&t, 4096));
                    unsigned wait_room = s->successor_pressure;
                    slots[RAW_TLS_BOUNDARY_COUNT] = 0;
                    observe_activity(&d, 0, ENTRY_PC + 32, false, 3);
                    assert(s->sum.changes == 1 && !s->sum.load_delay_x4);
                    assert(s->sum.pressure_x128 == expected + (mode == COLD ? wait_room : 0));
                    assert(!s->compare_pending);
                    continue;
                }
            } else {
                assert((s->successor_pressure != 0) == (mode < COLD));
            }
            assert(s->sum.pressure_x128 + s->successor_pressure <= PRESSURE_LIMIT);
            assert(s->periodic_pending == (mode == HOT));
        }
    }
    /* A line with the same page as the previous one can still miss.
     * A signed 64-bit wrap in a delta must not truncate the tag. */
    activity_tables_t t = {0};
    activity_state_t s = {.tables = &t};
    s.link.origin = 0x1000;
    s.link.target = 0x11000;
    unsigned cost = link_cycles(&s, true);
    assert(cost > 4);
    s.link.target += 32;
    assert(link_cycles(&s, true) == 0);
    s.link.target += 64;
    assert(link_cycles(&s, true) == cost);
    s.link.target += 64;
    assert(link_cycles(&s, true) == cost);
    s.link.target = 0x11000;
    assert(link_cycles(&s, true) == 4);
    assert(touch_tag(t.node_lines, LINK_SETS, ((UINT64_MAX - 63) >> 6) + 1, false, NULL));
}

static void check_link_deadlines(byte *routine) {
    /* Test a pointer at [rax], with the result in RCX. A load from
     * [rcx] can confirm it at once. A visit through another register
     * must come back to this same load and supply the expected base. */
    enum { DIRECT, CARRIED, ZERO, UNCHANGED, WRONG_PC, WRONG_DESC, WRONG_WORD,
           NO_LOAD, EARLY, DEAD };
    uint32_t head = ACT_TAG | ACT_BRANCH | (STREAM_NULL << ACT_INDEX) | 3;
    uint32_t read = head | (1u << ACT_BASE);
    uint32_t word = ACT_NEXT | (1u << ACT_INDEX) | 1;
    for (int mode = DIRECT; mode <= DEAD; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *rax = (reg_t *)d.boundary_stack_top - 2;
        *rax = 0x1000;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        tls_callback(&d, (int)head, 3, ENTRY_PC);
        assert(d.activity.link.site.pc == ENTRY_PC && live_room(&d) == -1);
        assert(!d.activity.sum.load_delay_x4 && d.activity.sum.blocks == 1);
        uint64_t target = d.locality.next;
        uint32_t phase = d.locality.phase;
        slots[RAW_TLS_SPILL_RCX] = mode == ZERO ? 0 : 0x81000;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(mode != NO_LOAD) << 32;
        if (mode == EARLY)
            d.locality.next = d.instructions;
        uint32_t desc = mode == DIRECT || mode == NO_LOAD ? read : mode == DEAD ? 3 : head;
        tls_callback(&d, (int)desc, 3, ENTRY_PC + 8);
        if (mode != DIRECT && mode != ZERO && mode != EARLY && mode != DEAD) {
            assert(d.activity.link.site.pc == ENTRY_PC && live_room(&d) == -1);
            assert(!d.activity.sum.load_delay_x4);
            *rax = mode == UNCHANGED ? 0x1000 : 0x81000;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(mode == WRONG_WORD || mode == NO_LOAD ? 1 : word) << 32;
            tls_callback(&d, (int)(mode == WRONG_DESC ? read : head), 3,
                         ENTRY_PC + (mode == WRONG_PC ? 8 : 0));
        }
        assert(!d.activity.link.site.pc);
        assert(d.activity.sum.load_delay_x4 ==
               (mode == DIRECT || mode == CARRIED ? (16 * 64 + 1) / 3 : 0));
        if (mode != EARLY)
            assert(d.locality.next == target && d.locality.phase == phase && d.activity.sum.blocks == 1);
    }
    /* A tested pointer in RCX can feed either read of the next
     * conditional. An unrelated or dividing tag cannot add a second
     * address, and the extra expression must match the full base. */
    enum { FIRST_READ, SECOND_READ, UNRELATED, DIVIDING, INDEXED, AFTER_GAP };
    for (unsigned kind = 0; kind < 2; ++kind) {
        for (unsigned mode = FIRST_READ; mode <= AFTER_GAP; ++mode) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            slots[RAW_TLS_SPILL_RCX] = 0x81000;
            d.activity.link.site = (activity_site_t){ENTRY_PC, head, word};
            d.activity.link.origin = 0x1000;
            d.activity.link.gap = mode == AFTER_GAP ? 4 : 0;
            uint32_t rcx = read & ACT_ADDRESS_MASK;
            uint32_t rdx = (2u << ACT_BASE) | (STREAM_NULL << ACT_INDEX);
            uint32_t primary = mode == FIRST_READ ? rcx : rdx;
            uint32_t second = mode == FIRST_READ ? rdx : mode == UNRELATED ? (head & ACT_ADDRESS_MASK) : rcx;
            if (mode == INDEXED)
                second = (1u << ACT_BASE) | (2u << ACT_INDEX);
            uint32_t desc = ACT_TAG | ACT_BRANCH | primary | (4u + kind);
            if (mode == DIVIDING)
                desc |= 1u << ACT_DIV;
            uint32_t pair = (kind ? ACT_NEIGHBOR : ACT_TWO_READS) | second | 2u;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)pair << 32;
            follow_link(&d, ENTRY_PC + 8, desc, false);
            bool direct = mode == FIRST_READ || mode == SECOND_READ;
            assert(d.activity.sum.load_delay_x4 == (direct ? (16 * 64 + 1) / 3 : 0));
            assert((d.activity.link.site.pc == NULL) == (direct || mode == AFTER_GAP));
        }
    }
    /* Separate arrays can occupy distant regions even when the
     * targets all lie on a few neighboring pages. Exercise both
     * boundaries of the recent span. */
    const uint64_t spans[] = { 32768 - 64, 32768, 524288 - 64, 524288 };
    const unsigned delays[] = { 32, 64, 64, 128 };
    for (unsigned i = 0; i < 4; ++i) {
        activity_tables_t tables = {0};
        activity_state_t s = {.tables = &tables};
        s.link.origin = 0x1000;
        s.link.target = 0x801000 - spans[i];
        assert(link_cycles(&s, false) == 128);
        s.link.target = 0x800000;
        assert(link_cycles(&s, false) == 128);
        s.link.target = 0x801000;
        assert(link_cycles(&s, false) == delays[i]);
        s.link.target += 32;
        assert(!link_cycles(&s, false));
        s.link.target += 128;
        assert(link_cycles(&s, false) == 4);
    }
}

/* A constant record width can survive a chain of LEA, MOV and ADD.
 * Require an unchanged result across the comparison and the branch. */
static void check_fixed_rows(void *ctx) {
    enum { SIMPLE, DOUBLE, LINE, COPY, TWO_INPUTS, WRITE_BRANCH, PREDICATED,
           CHANGED, PARTIAL, LARGER, WRONG_TEST, STACK, NO_FLAGS };
    for (unsigned mode = SIMPLE; mode <= NO_FLAGS; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t row = opnd_create_reg(DR_REG_RCX), addr = opnd_create_reg(DR_REG_RAX);
        opnd_t other = opnd_create_reg(DR_REG_RDX);
        unsigned stride = (mode == LINE || mode == LARGER) ? 8 : 2;
        opnd_t key = opnd_create_base_disp(DR_REG_NULL, DR_REG_RCX, stride, 0, OPSZ_lea);
        instrlist_append(bb, INSTR_CREATE_lea(ctx, addr, key));
        unsigned n = 4;
        if (mode == PREDICATED) {
            /* Both the original and replacement row base can reach the load. */
            instrlist_append(bb, INSTR_CREATE_cmovcc(ctx, OP_cmovnz, addr, other));
            ++n;
        }
        if (mode == COPY) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, other, addr));
            addr = other;
            ++n;
        } else if (mode == CHANGED) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, addr, other));
            ++n;
        } else if (mode == PARTIAL) {
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_AL)));
            ++n;
        }
        if (mode == DOUBLE || mode == LARGER || mode == PREDICATED || mode == TWO_INPUTS) {
            instrlist_append(bb, INSTR_CREATE_add(ctx, addr, mode == TWO_INPUTS ? addr : row));
            ++n;
        }
        opnd_t a = opnd_create_base_disp(mode == STACK ? DR_REG_RSP : DR_REG_RDI,
                                         opnd_get_reg(addr), 8, 0, OPSZ_8);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, row, a));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, mode == WRONG_TEST ? other : row, OPND_CREATE_INT8(1)));
        opnd_t target = opnd_create_pc(ENTRY_PC + 64);
        instr_t *branch = mode == WRITE_BRANCH ? INSTR_CREATE_loopne(ctx, target) :
                          mode == NO_FLAGS ? INSTR_CREATE_jecxz(ctx, target) :
                                             INSTR_CREATE_jcc(ctx, OP_jne, target);
        instrlist_append(bb, branch);
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        unsigned width[] = {16, 24, 64, 16, 32};
        uint32_t expect = mode <= TWO_INPUTS ? ACT_FIXED_ROW | (1u << ACT_BASE) |
                          ((width[mode] - 1) << ACT_INDEX) : 0;
        assert(constant_row(bb, branch) == expect);
        uint32_t reads;
        activity_tag(ctx, bb, n, ENTRY_PC, true, &reads);
        assert(fixed_row(reads) == !!expect);
        if (expect) {
            assert(reads == (expect | 1u) && row_width(NULL, reads) == width[mode]);
        }
        activity_tag(ctx, bb, n, ENTRY_PC, false, &reads);
        assert(reads == 1);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* Read a row with RDI, load one of its two children into R13D,
 * then copy it to EDI on the taken edge. Keep the path tag intact. */
static void check_copied_rows(void *ctx, byte *routine) {
    const uint32_t copy = ((7u ^ STREAM_NULL) << 4) | (13u ^ STREAM_NULL);
    const uint32_t read = ROW_READ | (8u << ROW_WIDTH) | (15u << ROW_BASE) | copy;
    const uint32_t move = ROW_COPY | (5u << ROW_BASE) | copy;
    const uint32_t branch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS;
    const uint32_t word = ACT_TARGET | ((ACT_TARGET_BIAS - 19u) << ACT_BASE) | 1;
    enum { BODY, REPLACED, TRUNCATED, OTHER_TEST, FORWARD, LATCH, OUTER, PARTIAL };
    for (unsigned mode = BODY; mode <= PARTIAL; ++mode) {
        byte code[] = {
            0x44, 0x89, 0xef,                    /* mov %r13d, %edi */
            0xff, 0xcd, 0x83, 0xfd, 0x01,        /* dec %ebp; cmp $1, %ebp */
            0x76, 0x21,                          /* jbe done */
            0x4c, 0x39, 0xe7, 0x0f, 0x83, 24, 0, 0, 0, /* bounds check */
            0x8d, 0x4d, 0xfe, 0x31, 0xc0,        /* lea -2(%rbp), %ecx; xor %eax, %eax */
            0x0f, 0xa3, 0xcb, 0x0f, 0x92, 0xc0,  /* bt %ecx, %ebx; setb %al */
            0x49, 0x8d, 0x0c, 0xff,              /* lea (%r15,%rdi,8), %rcx */
            0x44, 0x8b, 0x2c, 0x81,              /* mov (%rcx,%rax,4), %r13d */
            0x45, 0x85, 0xed, 0x75, 0xd5         /* test %r13d, %r13d; jne latch */
        };
        byte *body = code + 19;
        if (mode == REPLACED) body[4] = 0xff;    /* xor %edi, %edi */
        if (mode == TRUNCATED) body[11] = 0x41;  /* lea into ECX */
        if (mode == OTHER_TEST) body[21] = 0xe4; /* test %r12d, %r12d */
        if (mode == FORWARD) body[23] = 4;
        if (mode == OUTER) code[9] = 0xca;       /* jbe outer_loop */
        if (mode == PARTIAL) code[1] = 0x88;     /* mov %r13b, %dil */
        unsigned count = mode >= LATCH ? 4 : 8;
        byte *start = mode >= LATCH ? code : body;
        byte *pc = start;
        instrlist_t *bb = instrlist_create(ctx);
        for (unsigned i = 0; i < count; ++i) {
            instr_t *in = instr_create(ctx);
            pc = decode(ctx, pc, in);
            assert(pc);
            instrlist_append(bb, in);
        }
        uint32_t reads;
        uint32_t desc = activity_tag(ctx, bb, count, start, true, &reads);
        reads = locality_checked_reads(bb, desc, reads);
        if (mode == BODY)
            assert(desc == (branch | 8) && reads == word);
        uint32_t prior = reduction_flow(bb, count, start);
        uint32_t marked = copied_row_flow(bb, desc, reads, prior);
        assert(marked == (mode == BODY ? read : mode == LATCH || mode == OUTER ? prior | move : prior));
        if (mode == LATCH)
            assert(prior == REDUCE_GUARD && (marked & FIELD_MASK) == prior);
        if (mode == OUTER)
            assert(!prior);
        assert(copied_row_flow(bb, desc, reads, FP_GUARD) == FP_GUARD);
        instrlist_clear_and_destroy(ctx, bb);
    }

    /* Only a verified recurrence adds delay. A counterfactual reading
     * with no auxiliary tag must make the same branch observation. */
    enum { PLAIN, DIRECT, GUARDED, DISTANT, WRONG_EDGE, WRONG_COPY, WRONG_BASE,
           HIGH_BITS, EXTRA, RESAMPLED, RESTART, CHANGED };
    activity_counts_t reference = {0};
    for (unsigned k = PLAIN; k <= CHANGED; ++k) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        tables.history[branch_slot(ENTRY_PC)].from = ENTRY_PC;
        tables.history[branch_slot(ENTRY_PC)].to = ENTRY_PC + 24;
        reg_t *top = (reg_t *)d.boundary_stack_top;
        top[-16] = 4096;       /* R15 */
        top[-6] = 1u << 20;   /* RDI */
        slots[RAW_TLS_FLOW] = (uint64_t)(k == PLAIN ? 0 : read) << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | (branch | 8);
        tls_callback(&d, (int)(branch | 8), 8, ENTRY_PC);
        assert(!!d.activity.link.site.pc == (k != PLAIN));
        top[-14] = 1;         /* R13 */
        uint32_t latch = k == WRONG_COPY ? move ^ 1u : k == GUARDED ? move | REDUCE_GUARD : move;
        slots[RAW_TLS_FLOW] = (uint64_t)latch << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_TARGET | (555u << ACT_BASE)) << 32 | (branch | 4);
        tls_callback(&d, (int)(branch | 4), 4, ENTRY_PC - 19 + (k == WRONG_EDGE));
        assert(!d.activity.sum.load_delay_x4);
        top[-6] = 1;
        if (k >= GUARDED && d.activity.link.site.pc) {
            uint32_t check = k == DISTANT ? LOCALITY_CHECK_LONG : LOCALITY_CHECK | (545u << ACT_BASE);
            slots[RAW_TLS_FLOW] = 0;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_TARGET | check) << 32 | (branch | 2);
            if (k == RESTART)
                d.restart_pc = ENTRY_PC;
            follow_link(&d, ENTRY_PC - 9, branch | 2, k == RESAMPLED);
            if (k == EXTRA)
                follow_link(&d, ENTRY_PC - 4, branch | 2, false);
        }
        if (d.activity.link.site.pc) {
            if (k == WRONG_BASE) top[-16] += UINT64_C(1) << 32;
            if (k == HIGH_BITS) top[-6] += UINT64_C(1) << 61;
            slots[RAW_TLS_FLOW] = (uint64_t)(k == CHANGED ? 0 : read) << 32;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | (branch | 8);
            follow_link(&d, ENTRY_PC, branch | 8, false);
        }
        assert(!d.activity.link.site.pc && !d.replay_error);
        activity_counts_t s = d.activity.sum;
        assert(s.load_delay_x4 == (k >= DIRECT && k <= DISTANT ? 256u : 0u));
        if (k == PLAIN)
            reference = s;
        assert(s.branch_pairs == 1 && s.changes == 1 && s.periodic_changes == reference.periodic_changes);
        assert(s.pressure_x128 == reference.pressure_x128 && s.blocks == 1);
    }
}

/* Check both motion limits and expiration. One bad observation
 * must prevent a match at the next visit. A different hop can
 * replace the history only on a collision. */
static void check_row_progress(byte *routine) {
    const uint32_t head = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 8;
    const uint32_t word = ACT_ROW | (1u << ACT_INDEX) | 1;
    const uint64_t distance = UINT64_C(1) << 20;
    enum { FORWARD, BACKWARD, WRAP, EXACT_AGE, EXACT_STEP, STOP, TURN, TOO_OLD,
           TOO_FAST, TOO_LARGE, SAME_TICK, WIDTH, SITE, WORD, DESC, COLLISION };
    for (unsigned mode = FORWARD; mode <= COLLISION; ++mode) {
        activity_tables_t tables = {0};
        activity_state_t s = {.tables = &tables};
        activity_site_t site = {ENTRY_PC, head, word};
        s.link.row_bytes = 16;
        s.link.origin = mode == WRAP ? UINT64_MAX - 12287 : distance;
        uint64_t step = mode == EXACT_STEP ? 65536 : mode == BACKWARD ? -UINT64_C(4096) : 4096;
        for (unsigned j = 0; j < 3; ++j) {
            uint64_t age = mode == EXACT_AGE ? 256 : mode == EXACT_STEP ? 16 : 1;
            if (j == 2) {
                if (mode == STOP) step = 0;
                if (mode == TURN) step = -step;
                if (mode == TOO_OLD) age = 257;
                if (mode == SAME_TICK) age = 0;
                if (mode == TOO_FAST) ++step;
                if (mode == TOO_LARGE) { age = 17; step = 65537; }
                if (mode == WIDTH) s.link.row_bytes *= 2;
                if (mode == SITE) site.pc += 4;
                if (mode == WORD) ++site.word;
                if (mode == DESC) ++site.desc;
                if (mode == COLLISION) {
                    /* The hash is over all bits, including the sign. */
                    s.link.origin += step;
                    uint64_t hop = -distance;
                    uint64_t salt = UINT64_C(0x9e3779b97f4a7c15);
                    uint64_t high = hop * salt >> (64 - ROW_BITS);
                    do { ++hop; } while (hop * salt >> (64 - ROW_BITS) != high);
                    s.link.target = s.link.origin - hop;
                    ++s.sum.blocks;
                    assert(!row_progress(&s, &site));
                }
            }
            s.sum.blocks += age;
            s.link.origin += step;
            s.link.target = s.link.origin + distance;
            assert(row_progress(&s, &site) == (j == 2 && mode <= EXACT_STEP));
        }
    }
    /* Exercise both routes. Cap only the confirmed distance.
     * The six-instruction latch leaves six cycles of arithmetic. */
    for (unsigned split = 0; split <= 1; ++split) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        uint64_t charge = 0;
        for (unsigned j = 0; j < 3; ++j) {
            uint64_t src = distance + j * 4096;
            d.activity.link = (link_probe_t){.site = {ENTRY_PC, head, word},
                .row_bytes = 16, .origin = src};
            ++d.activity.sum.blocks;
            slots[RAW_TLS_SPILL_RCX] = 16;
            ((reg_t *)d.boundary_stack_top)[-2] = (src + distance) / 16;
            if (split) {
                slots[RAW_TLS_BOUNDARY_COUNT] = 0;
                follow_link(&d, ENTRY_PC + 128, ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 6, false);
                assert(d.activity.link.gap == 6 && d.activity.link.site.pc == ENTRY_PC);
            }
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            follow_link(&d, ENTRY_PC, head, false);
            charge += 2 * ((j == 2 ? 4 : 64) + 6 * split);
            assert(!d.activity.link.site.pc && d.activity.sum.load_delay_x4 == charge);
        }
    }
}

static unsigned visit_row(activity_state_t *s, const activity_site_t *site, uint64_t origin,
                          uint64_t distance, unsigned age) {
    s->sum.blocks += age;
    s->link.origin = origin;
    s->link.target = origin + distance;
    return row_delay(s, site, s->sum.blocks * 8192);
}

static void check_link_reuse(void) {
    for (unsigned row = 0; row <= 1; ++row) {
        activity_tables_t tables = {0};
        activity_state_t s = {.tables = &tables, .link = {.row_bytes = row, .row_base = 63}};
        /* Use a different line each time. Row offsets are relative to
         * the table, even if the base is unaligned. Ordinary pointers
         * track the target instead and reach a cold page at 4096. */
        s.link.target = 512;
        assert(link_cycles(&s, false) == 8);
        s.link.origin = 128;
        s.link.target = 4095;
        assert(link_cycles(&s, false) == (row ? 0 : 4));
        s.link.origin = 256;
        s.link.target = 4096;
        assert(link_cycles(&s, false) == (row ? 4 : 8));

        /* Evict page zero only from the smaller history. The first
         * return keeps a short hop's cost or caps a long hop at 16.
         * The next line has a nearby hit in both histories. */
        for (unsigned far = 0; far <= 1; ++far) {
            for (unsigned i = 1; i <= REGION_WAYS; ++i) {
                s.link.origin = (far * REGION_WAYS + i) * NEAR_SETS * 4096;
                s.link.target = s.link.origin + 128;
                assert(link_cycles(&s, false) == 8);
            }
            unsigned distance = far ? 32768 : 128;
            s.link.origin = row ? 0 : distance;
            s.link.target = row ? distance : 0;
            assert(link_cycles(&s, false) == (far ? 16 : 8));
            s.link.origin += 128;
            s.link.target += 128;
            assert(link_cycles(&s, false) == (row && !far ? 0 : 4));
        }
    }
}

static void check_row_delay(void) {
    const uint64_t mib = UINT64_C(1) << 20;
    const activity_site_t site = {ENTRY_PC, ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 8,
                                  ACT_ROW | (1u << ACT_INDEX) | 1};
    /* The first two distant origins cost the original amount. A new
     * line on the third page is still warm after a cold row read. */
    const unsigned distances[] = {64, 4080, 4096, 32752, 32768, 524272, 524288, 4194288, 4194304};
    const unsigned expected[] = {0, 8, 16, 16, 64, 64, 192, 192, 512};
    for (unsigned i = 0; i < sizeof(distances) / sizeof(distances[0]); ++i) {
        activity_tables_t t = {0};
        activity_state_t s = {.tables = &t, .link.row_bytes = 16};
        assert(visit_row(&s, &site, 0, 8 * mib, 1) == 128);
        assert(visit_row(&s, &site, 4 * mib, 8 * mib, 1) == 128);
        unsigned cost = visit_row(&s, &site, 10 * mib, distances[i], 1);
        assert(cost == expected[i]);
        if (cost) {
            assert(visit_row(&s, &site, 10 * mib + 64, 8 * mib, 1) == 4);
            assert(visit_row(&s, &site, 10 * mib + 80, 8 * mib, 1) == 0);
        }
    }
    assert(load_charge(512, 3) == PRESSURE_LIMIT && load_charge(512, 8) == 1024);

    /* Seed the shared link history independently. Neither that seed
     * nor two offsets in the same line can supply the row pair. */
    enum { LIMIT, OLD_FIRST, OLD_SECOND, SAME_TICK, SAME_LINE, PC_CHANGE, WORD_CHANGE,
           DESC_CHANGE, WIDTH_CHANGE };
    for (unsigned mode = LIMIT; mode <= WIDTH_CHANGE; ++mode) {
        activity_tables_t t = {0};
        activity_state_t s = {.tables = &t};
        s.link.origin = 1;
        s.link.target = 12 * mib;
        assert(link_cycles(&s, false) == 128);
        s.link.row_bytes = 16;
        activity_site_t other = site;
        if (mode == PC_CHANGE) ++other.pc;
        if (mode == WORD_CHANGE) ++other.word;
        if (mode == DESC_CHANGE) ++other.desc;
        assert(visit_row(&s, &site, 0, 8 * mib, 1) == 128);
        if (mode == WIDTH_CHANGE) s.link.row_bytes = 32;
        unsigned age = mode == SAME_TICK ? 0 : HOP_AGE + (mode == OLD_FIRST);
        uint64_t origin = mode == SAME_LINE ? 32 : 4 * mib;
        assert(visit_row(&s, &other, origin, 8 * mib, age) == (mode == SAME_LINE ? 0 : 128));
        s.link.row_bytes = 16;
        unsigned cost = visit_row(&s, &site, 10 * mib, 8 * mib, HOP_AGE + (mode == OLD_SECOND));
        assert(cost == (mode == LIMIT ? 512 : 128));
    }

    /* Alternate increasing and decreasing offsets, changing every
     * signed hop. A slot collision cannot join the two streams. */
    for (unsigned collide = 0; collide <= 1; ++collide) {
        activity_tables_t t = {0};
        activity_state_t s = {.tables = &t, .link.row_bytes = 16};
        uint64_t high = (collide ? 1 << ROW_BITS : 8) * mib + 3 * 8192;
        for (unsigned i = 0; i < 6; ++i) {
            uint64_t step = (i / 2) * 8192;
            unsigned cost = visit_row(&s, &site, i % 2 ? high - step : step, (8 + i) * mib, 1);
            assert(cost == (i < 2 ? 128 : i < 4 || collide ? 512 : 4));
        }
    }
    /* Within one band a repeated period can cross the signed hop
     * ceiling. An offset between rows cannot continue a scan. */
    for (unsigned fast = 0; fast <= 1; ++fast) {
        activity_tables_t t = {0};
        activity_state_t s = {.tables = &t, .link.row_bytes = 16};
        assert(visit_row(&s, &site, 0, 8 * mib, 1) == 128);
        assert(visit_row(&s, &site, 131072, 9 * mib, 32) == 128);
        assert(visit_row(&s, &site, 262144 + fast, 10 * mib, 32) == (fast ? 192 : 4));
    }
}

static void check_band_progress(void) {
    /* A 14-instruction read and a two-instruction latch. The spacing
     * of samples can change while the instructions per row stay fixed.
     * A 60-byte row can move more than one page in either interval. */
    enum { REGULAR, REVERSE_SCAN, EXACT_AGE, EXACT_PERIOD, DIFFERENT_PERIOD, REMAINDER,
           ABOVE_LIMIT, FRACTIONAL, TOO_FAST, STOP, TURN, ZERO_TICK, TOO_OLD, BACK, GAP,
           WIDTH, HUGE_WIDTH, ZERO_WIDTH, SITE, DESC, WORD, OTHER_BAND };
    for (unsigned mode = REGULAR; mode <= OTHER_BAND; ++mode) {
        activity_tables_t t = {0};
        activity_state_t s = {.tables = &t, .link = {.row_bytes = 60, .gap = 2}};
        activity_site_t site = {ENTRY_PC, ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 14,
                                ACT_ROW | (1u << ACT_INDEX) | 1};
        uint64_t at = 1000, period = mode == EXACT_PERIOD ? HOP_AGE : 2;
        if (mode == HUGE_WIDTH) s.link.row_bytes = UINT64_MAX;
        if (mode == ZERO_WIDTH) s.link.row_bytes = 0;
        s.link.origin = 60000;
        s.sum.blocks = 1;
        assert(band_progress(&s, &site, at) == ROW_UNKNOWN);
        uint64_t delta = mode == REVERSE_SCAN ? -UINT64_C(60) : 60;
        s.link.origin += 128 * delta;
        s.sum.blocks += period;
        at += 16 * period * 128;
        assert(band_progress(&s, &site, at) == ROW_UNKNOWN);
        uint64_t elapsed = 16 * period * 144;
        if (mode == DIFFERENT_PERIOD) elapsed /= 2;
        if (mode == REMAINDER) ++elapsed;
        if (mode == ABOVE_LIMIT) elapsed = 16 * (HOP_AGE + 1) * 144;
        if (mode == FRACTIONAL) elapsed += 16;
        if (mode == TOO_FAST) elapsed = 16 * 143;
        if (mode == STOP) delta = 0;
        if (mode == TURN) delta = -delta;
        if (mode == BACK) elapsed = UINT64_MAX;
        if (mode == GAP) ++s.link.gap;
        if (mode == WIDTH) s.link.row_bytes = 16;
        if (mode == SITE) ++site.pc;
        if (mode == DESC) site.desc ^= ACT_BRANCH;
        if (mode == WORD) ++site.word;
        if (mode == OTHER_BAND) s.link.origin += UINT64_C(1) << (20 + ROW_BITS);
        s.link.origin += 144 * delta;
        s.sum.blocks += mode == ZERO_TICK ? 0 : mode == TOO_OLD ? HOP_AGE + 1 :
                        mode == EXACT_AGE ? HOP_AGE : period;
        unsigned expected = mode <= EXACT_PERIOD ? ROW_SCAN : mode <= FRACTIONAL ? ROW_LOCAL : ROW_UNKNOWN;
        assert(band_progress(&s, &site, at + elapsed) == expected);
    }
}

/* Decode both forms of address generation. An unrelated register
 * can carry the very same values without closing the dependency. */
static instrlist_t *decode_row_block(void *ctx, byte *start, byte *end, unsigned *count) {
    instrlist_t *bb = instrlist_create(ctx);
    unsigned n = 0;
    for (byte *at = start; at < end; ++n) {
        instr_t *in = instr_create(ctx);
        byte *next = decode(ctx, at, in);
        assert(next && next <= end);
        instr_set_translation(in, at);
        instrlist_append(bb, in);
        at = next;
    }
    *count = n;
    return bb;
}

typedef struct {
    app_pc pc;
    uint32_t desc, word, marker;
} checked_block_t;

static checked_block_t decode_checked_block(void *ctx, byte *start, byte *end) {
    unsigned n;
    instrlist_t *bb = decode_row_block(ctx, start, end, &n);
    instr_t *save = NULL;
    uint32_t word, desc = activity_tag_impl(ctx, bb, n, start, true, &word, &save);
    word = locality_checked_reads(bb, desc, word);
    word = layered_result(bb, desc, word);
    word = locality_node(bb, desc, word);
    word = split_addresses(bb, &desc, word);
    word = ordered_reads(bb, desc, word);
    uint32_t marker = checked_access_flow(ctx, bb, start, desc, word, 0);
    assert(!checked_access_flow(ctx, bb, start + 1, desc, word, 0));
    assert(!checked_access_flow(ctx, bb, start, desc, word ^ (1u << ACT_BASE), 0));
    instrlist_clear_and_destroy(ctx, bb);
    return (checked_block_t){start, desc, word, marker};
}

static void checked_entry(thread_data_t *d, checked_block_t block, bool due) {
    reg_t *slots = (reg_t *)(d->raw_tls_base + raw_tls_offset);
    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)block.word << 32 | block.desc;
    slots[RAW_TLS_FLOW] = (uint64_t)block.marker << 32;
    if (due)
        d->locality.next = d->instructions + 1;
    d->instructions += block.desc & 255;
    observe_activity(d, block.desc, block.pc, due, block.desc & 255);
    if (!due)
        assert(!d->activity.pending && !d->activity.checked_gather.pending);
}

/* The same RDI first indexes the table and then supplies the store
 * index. A sample after the second bounds check sees the wrong value. */
static void check_guarded_gather(void *ctx, byte *routine) {
    byte code[320] = {
        0x41,0x8b,0x3c,0xb4, 0x48,0x39,0xf9, 0x0f,0x86,0x0d,1,0,0,  /* mov edi,[r12+4*rsi]; cmp rcx,rdi; jbe */
        0x41,0x8b,0x3c,0xb9, 0x49,0x39,0xff, 0x0f,0x86,0xf8,0,0,0,  /* mov edi,[r9+4*rdi]; cmp r15,rdi; jbe */
        0x4c,0x8d,0x46,1, 0xff,0xc6, 0x41,0x89,0x34,0xbe,             /* r8=rsi+1; inc esi; mov [r14+4*rdi],esi */
        0x4c,0x89,0xc6, 0x4c,0x39,0xc1, 0x75,0xd4                   /* mov rsi,r8; cmp rcx,r8; jne start */
    };
    checked_block_t head = decode_checked_block(ctx, code, code + 13);
    checked_block_t read = decode_checked_block(ctx, code + 13, code + 26);
    checked_block_t tail = decode_checked_block(ctx, code + 26, code + 44);
    assert(head.marker == (CHECKED_KEY | (13u << 4) | 7));
    assert(read.marker == head.marker);
    assert(tail.marker == (CHECKED_TAIL | (1u << 6) | (1u << 8)));
    code[6] = 0xf1; /* compare RSI instead */
    assert(!decode_checked_block(ctx, code, code + 13).marker);
    code[6] = 0xf9;
    code[8] = 0x87; /* opposite branch */
    assert(!decode_checked_block(ctx, code, code + 13).marker);
    code[8] = 0x86;
    code[3] = 0x74; /* scale two */
    assert(!decode_checked_block(ctx, code, code + 13).marker);
    code[3] = 0xb4;
    code[35] = 0xb6; /* store through the modified RSI */
    assert(!decode_checked_block(ctx, code + 26, code + 44).marker);
    code[35] = 0xbe;

    enum { COMPLETE, NO_HEAD, NO_BACK, OTHER_KEY, CHANGED_BASE, SKIP, CLASH, STALE,
           FAILED_HEAD, FAILED_LOOKUP, LOOP_EXIT, WRONG_STORE, WRONG_TARGET, NO_MARKER,
           RESTART, INVALID };
    for (unsigned mode = COMPLETE; mode <= INVALID; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .instructions = 32, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        activity_state_t *s = &d.activity;
        reg_t *top = (reg_t *)d.boundary_stack_top;
        top[-13] = 0x10000000; /* input */
        top[-8] = 0x30000000;  /* table */
        top[-15] = 0x50000000; /* output */
        top[-5] = 16;
        if (mode != NO_HEAD) {
            checked_block_t next = read;
            if (mode == OTHER_KEY) next.desc ^= 1u << ACT_INDEX;
            if (mode == FAILED_HEAD) next.pc = code + 282;
            checked_entry(&d, head, true);
            checked_entry(&d, next, false);
        }
        if (mode != NO_BACK) {
            checked_block_t back = tail, target = head;
            if (mode == CLASH) back.marker |= 1u << 9;
            if (mode == LOOP_EXIT) target.pc = code + 44;
            checked_entry(&d, back, true);
            top[-5] += mode == SKIP ? 2 : 1;
            if (mode == CHANGED_BASE) top[-13] += 4096;
            checked_entry(&d, target, false);
        }
        if (mode == STALE) s->sum.blocks += 9;
        if (mode == RESTART || mode == INVALID) {
            d.restart_pc = mode == RESTART ? read.pc : NULL;
            d.replay_error = mode == INVALID;
            checked_entry(&d, read, true);
            d.restart_pc = NULL;
            d.replay_error = false;
        }
        checked_block_t after = tail;
        if (mode == WRONG_STORE) after.desc ^= 1u << ACT_INDEX;
        if (mode == WRONG_TARGET) after.word ^= 1u << ACT_BASE;
        if (mode == NO_MARKER) after.marker = 0;
        if (mode == FAILED_LOOKUP) after.pc = code + 274;
        const reg_t keys[] = {0, 1048576, 1048579, 0, 1048577};
        for (unsigned i = 0; i < sizeof(keys) / sizeof(*keys); ++i) {
            top[-6] = keys[i];
            checked_entry(&d, read, true);
            top[-6] = 33;
            checked_entry(&d, after, false);
            if (mode == COMPLETE) {
                assert(s->paired.pc == read.pc && s->paired.first == top[-8] + 4 * keys[i]);
                assert(s->sum.blocks == i + 3 && s->sum.addresses == i + 2 && !s->sum.indirect);
            } else {
                assert(!s->paired.pc);
            }
            assert(s->sum.load_delay_x4 == (mode == COMPLETE && i ? load_charge(128, 3) : 0));
        }
        activity_counts_t total = {0};
        assert(add_activity(&total, &s->sum));
    }
}

/* Replay the original probe on the identical tail as a control. The
 * calculation may add a lookup wait but must not lose any counters. */
static void check_byte_edges(byte *routine, checked_block_t head, checked_block_t read,
                             checked_block_t tail, unsigned prior) {
    const reg_t keys[] = {0, 1048576, 1048577, 1048640, 0};
    activity_counts_t ordinary[sizeof(keys) / sizeof(*keys)] = {0};
    /* The two register allocations use R11/RDX or R13/RBP for
     * the table and byte cursor, respectively. */
    bool rdx = ((read.desc >> ACT_BASE) & 15) == 11;
    enum { CONTROL, COMPLETE, ONE_BYTE, SKIP, UNSCALED_TABLE, BAD_INDEX, CHANGED_TABLE, EXIT };
    for (unsigned mode = CONTROL; mode <= EXIT; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .instructions = 32, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        memset(top - 16, 0, 16 * sizeof(*top));
        top[rdx ? -15 : -8] = 0x10000000; /* R14 or R9 */
        top[rdx ? -10 : -14] = 0x30000000;
        top[rdx ? -8 : -15] = 0x50000000;
        top[rdx ? -4 : -12] = 32;
        checked_block_t first = head, second = read, last = tail, back = head;
        if (mode == CONTROL) {
            first.marker = second.marker = back.marker = 0;
            last.marker = prior;
        }
        if (mode == UNSCALED_TABLE) second.desc &= ~(3u << ACT_SCALE);
        if (mode == BAD_INDEX) last.desc ^= 1u << ACT_INDEX;
        if (mode == CHANGED_TABLE) last.marker |= 1u << (rdx ? 11 : 13);
        if (mode == EXIT) back.pc = head.pc + 40;
        checked_entry(&d, first, true);
        checked_entry(&d, second, false);
        checked_entry(&d, last, true);
        if (mode == COMPLETE && prior)
            assert(fp_boundary(&d) == prior);
        top[rdx ? -4 : -12] += mode == ONE_BYTE ? 1 : mode == SKIP ? 8 : 4;
        checked_entry(&d, back, false);
        for (unsigned i = 0; i < sizeof(keys) / sizeof(*keys); ++i) {
            top[-6] = keys[i]; /* RDI at entry to the lookup */
            checked_entry(&d, second, true);
            top[-6] = 33;
            checked_entry(&d, last, false);
            activity_counts_t counts = d.activity.sum;
            assert(counts.load_delay_x4 == (mode == COMPLETE && i ? load_charge(128, 3) : 0));
            if (mode == CONTROL)
                ordinary[i] = counts;
            if (mode == COMPLETE) {
                assert(d.activity.paired.pc == read.pc);
                assert(d.activity.paired.first == 0x30000000 + 4 * keys[i]);
                counts.load_delay_x4 = 0;
                assert(!memcmp(&counts, &ordinary[i], sizeof(counts)));
            }
        }
    }
}

/* An unsigned bounds check separates a read from the lookup that
 * rewrites that same word. Only the sampled lookup owns the delay. */
static void check_guarded_rewrite(void *ctx, byte *routine) {
    byte code[512] = {
        0x41,0x8b,0x3c,0x00, 0x48,0x39,0xfe, 0x0f,0x86,0xb1,1,0,0, /* edi=[r8+rax]; cmp rsi,rdi; jbe */
        0x41,0x8b,0x0c,0xb9, 0x41,0x89,0x0c,0x00,                   /* ecx=[r9+4*rdi]; [r8+rax]=ecx */
        0x48,0x83,0xc0,4, 0x48,0x39,0xc2, 0x75,0xe2                /* rax+=4; cmp rdx,rax; jne */
    };
    checked_block_t head = decode_checked_block(ctx, code, code + 13);
    checked_block_t body = decode_checked_block(ctx, code + 13, code + 30);
    assert(head.marker == (CHECKED_KEY | (13u << 4) | 7));
    assert(body.marker == (CHECKED_REWRITE | 8));
    code[0] = 0x42; /* [rax+r8] instead of [r8+rax] */
    checked_block_t reverse = decode_checked_block(ctx, code, code + 13);
    assert(reverse.marker == head.marker && reverse.desc != head.desc);
    code[0] = 0x41;
    const byte bad[][2] = {
        {16,0x79}, /* table scale two */
        {16,0x81}, /* table indexed by cursor */
        {16,0xb8}, /* table uses the input base */
        {18,0x88}, /* store a byte */
        {19,0x14}, /* store EDX */
        {20,0x40}, /* scaled cursor */
        {20,0x08}, /* result register used by the store */
        {20,0x38}, /* key used by the store */
        {21,0x40}, /* add EAX */
        {23,0xc2}, /* advance RDX */
        {24,8},    /* skip a word */
        {27,0xf2}, /* compare two unrelated registers */
        {28,0x74}  /* je */
    };
    for (unsigned i = 0; i < sizeof(bad) / sizeof(*bad); ++i) {
        byte *p = code + bad[i][0], saved = *p;
        *p = bad[i][1];
        assert(!decode_checked_block(ctx, code + 13, code + 30).marker);
        *p = saved;
    }
    byte other[256] = {
        0x41,0x8b,0x7c,0x05,0, 0x49,0x39,0xff, 0x0f,0x86,0xa7,0,0,0,
        0x8b,0x0c,0xba, 0x41,0x89,0x4c,0x05,0, /* ecx=[rdx+4*rdi]; [r13+rax]=ecx */
        0x48,0x83,0xc0,4, 0x49,0x39,0xc4, 0x75,0xe1
    };
    checked_block_t h2 = decode_checked_block(ctx, other, other + 14);
    checked_block_t b2 = decode_checked_block(ctx, other + 14, other + 31);
    assert(h2.marker == (CHECKED_KEY | (14u << 4) | 7));
    assert((b2.marker & CHECKED_KIND) == (body.marker & CHECKED_KIND));
    assert(b2.marker != body.marker);
    other[21] = 4; /* offset store */
    assert(!decode_checked_block(ctx, other + 14, other + 31).marker);

    const reg_t keys[] = {0, 1048576, 1048577, 1048640, 0};
    activity_counts_t ordinary[sizeof(keys) / sizeof(*keys)] = {0};
    enum { CONTROL, COMPLETE, REVERSE, NO_HEAD, NO_BODY, FAILED, EXIT, OTHER_INPUT, WRONG_KEY,
           WRONG_TARGET, WRONG_SPAN, STALE, SKIP, MOVED_INPUT, MOVED_TABLE, SAME_BASE,
           NEW_INPUT, NEW_TABLE, SAME_WORD, SAME_LINE, RESTART };
    for (unsigned mode = CONTROL; mode <= RESTART; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .instructions = 32, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        memset(top - 16, 0, 16 * sizeof(*top));
        top[-7] = 0x10000000;
        top[-8] = mode == SAME_BASE ? top[-7] : 0x30000000;
        top[-2] = 32;
        checked_block_t first = mode == REVERSE ? reverse : head, second = body;
        bool matched = mode == COMPLETE || mode == REVERSE;
        if (mode == CONTROL) first.marker = second.marker = 0;
        if (mode == OTHER_INPUT) first.desc ^= 1u << ACT_BASE;
        if (mode == WRONG_KEY) first.marker ^= 1;
        if (mode == WRONG_TARGET) second.word ^= 1u << ACT_BASE;
        if (mode == WRONG_SPAN) first.marker ^= 1u << 4;
        for (unsigned i = 0; i < sizeof(keys) / sizeof(*keys); ++i) {
            if (mode == NEW_INPUT) top[-7] += 4096;
            if (mode == NEW_TABLE) top[-8] += 4096;
            if (mode == SAME_WORD || mode == SAME_LINE)
                top[-2] = top[-8] - top[-7] + 4 * keys[i] + (mode == SAME_LINE ? 8 : 0);
            if (mode != NO_HEAD) {
                checked_block_t next = second;
                if (mode == FAILED) next.pc = code + 446;
                checked_entry(&d, first, true);
                checked_entry(&d, next, false);
            }
            if (mode == NO_BODY) continue;
            if (mode == STALE) d.activity.sum.blocks += 9;
            checked_block_t back = first;
            if (mode == EXIT) back.pc = code + 30;
            top[-6] = keys[i];
            checked_entry(&d, second, true);
            top[-2] += mode == SKIP ? 8 : 4;
            if (mode == MOVED_INPUT) top[-7] += 4096;
            if (mode == MOVED_TABLE) top[-8] += 4096;
            if (mode == RESTART) d.restart_pc = first.pc;
            checked_entry(&d, back, false);
            d.restart_pc = NULL;
            activity_counts_t counts = d.activity.sum;
            assert(counts.load_delay_x4 == (matched && i ? load_charge(128, 5) : 0));
            if (mode == CONTROL) ordinary[i] = counts;
            if (matched) {
                assert(d.activity.paired.pc == second.pc);
                assert(d.activity.paired.first == 0x30000000 + 4 * keys[i]);
                counts.load_delay_x4 = 0;
                assert(!memcmp(&counts, &ordinary[i], sizeof(counts)));
            }
        }
        if (mode == NO_BODY) assert(!d.activity.sum.load_delay_x4);
    }
    /* An unrelated rewrite-shaped block lacks an observed guard.
     * Leave the current three-block probe alone. */
    thread_data_t d = {0};
    checked_gather_t *g = &d.activity.checked_gather;
    g->head = (activity_site_t){head.pc, head.desc, head.marker};
    g->lookup = (activity_site_t){h2.pc, h2.desc, h2.marker};
    d.activity.paired.pc = h2.pc;
    d.activity.paired.previous = CHECKED_KEY;
    start_checked_gather(&d, body.pc, body.desc, body.marker, body.word, 0);
    assert(!g->pending && g->head.pc == head.pc && d.activity.paired.pc == h2.pc);
}

/* The table load can overwrite its key. Only the input word just
 * consumed by the cursor receives that value. */
static void check_gather_rewrite(void *ctx) {
    const byte pattern[] = {
        0x8b,0x0a, 0x48,0x83,0xc2,4, /* ecx=[rdx]; rdx+=4 */
        0x8b,0x0c,0x88,              /* ecx=[rax+4*rcx] */
        0x89,0x4a,0xfc,              /* [rdx-4]=ecx */
        0x48,0x39,0xd6, 0x75,0xef    /* cmp rsi,rdx; jne */
    };
    enum { FORWARD, REVERSE, ADVANCE_LAST, OTHER_RESULT, BAD_DISP, OTHER_BASE,
           NARROW_STEP, OLD_KEY, BYTE_STORE, SCALE, PARTIAL, MORE_STORES, MORE_READS };
    for (unsigned mode = FORWARD; mode <= MORE_READS; ++mode) {
        byte code[32];
        memcpy(code, pattern, sizeof(pattern));
        unsigned length = sizeof(pattern);
        if (mode == REVERSE) {
            code[4] = 0xea; code[11] = 4; /* sub rdx,4; [rdx+4] */
        } else if (mode == ADVANCE_LAST) {
            memcpy(code + 2, pattern + 6, 6);
            code[7] = 0;
            memcpy(code + 8, pattern + 2, 4);
        } else if (mode == OTHER_RESULT || mode == OLD_KEY) {
            code[7] = 0x34; /* load into ESI */
            if (mode == OTHER_RESULT) code[10] = 0x72; /* store ESI */
        } else if (mode == BAD_DISP) code[11] = 0xf8;
        else if (mode == OTHER_BASE) code[10] = 0x4f; /* [rdi-4] */
        else if (mode == NARROW_STEP) code[2] = 0x40; /* add edx,4 */
        else if (mode == BYTE_STORE) code[9] = 0x88;
        else if (mode == SCALE) code[8] = 0x48;
        else if (mode >= PARTIAL) {
            unsigned offset = mode == MORE_STORES ? 12 : 9;
            memmove(code + offset + 2, code + offset, length - offset);
            code[offset] = mode == PARTIAL ? 0xfe : mode == MORE_STORES ? 0x89 : 0x8b;
            code[offset + 1] = mode == PARTIAL ? 0xc1 : 0x0a; /* inc cl or an extra [rdx] */
            length += 2;
            code[length - 1] = (byte)-length;
        }
        unsigned n;
        instrlist_t *bb = decode_row_block(ctx, code, code + length, &n);
        uint32_t word, desc = activity_tag(ctx, bb, n, code, true, &word);
        instr_t *lookup = instr_get_next(instrlist_first(bb)), *save = NULL;
        if (mode != ADVANCE_LAST) lookup = instr_get_next(lookup);
        uint32_t flow = gather_flow(bb, code, desc, word, &save);
        if (mode <= OTHER_RESULT) {
            opnd_t table = instr_get_src(lookup, 0);
            assert(flow == (GATHER_LOOP | (activity_address(table) >> ACT_BASE)) && save == lookup);
            insert_flat_live_charge(ctx, bb, instrlist_first(bb), n, code, entry_flags_dead(bb));
            instr_t *capture = instr_get_prev(lookup);
            assert(!instr_is_app(capture) && instr_get_opcode(capture) == OP_mov_st &&
                   is_raw_slot(instr_get_dst(capture, 0), RAW_TLS_SECOND_INDEX) &&
                   is_reg(instr_get_src(capture, 0), DR_REG_RCX));
        } else
            assert(!flow && !save);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* A final lookup supplies a comparison. Its scalar accumulator is
 * written to a fixed stack slot before the back edge. */
static void check_spilled_gather(void *ctx, byte *routine) {
    byte code[384] = {
        0x41,0x8b,0x3c,0x16, 0x48,0x39,0xf8, 0x0f,0x86,0x93,0,0,0, /* edi=[r14+rdx]; cmp rax,rdi */
        0x41,0x8b,0x3c,0xbb, 0x49,0x39,0xfd, 0x0f,0x86,0x98,0,0,0, /* edi=[r11+4*rdi]; cmp r13,rdi */
        0x41,0x8b,0x3c,0xb9, 0x45,0x31,0xc0, 0x39,0xf7,           /* edi=[r9+4*rdi]; xor r8d,r8d; cmp edi,esi */
        0x41,0x0f,0x95,0xc0, 0x44,0x01,0xc1, 0x89,0x4c,0x24,0x28, /* setne r8b; add ecx,r8d; [rsp+40]=ecx */
        0x48,0x83,0xc2,4, 0x89,0xfe, 0x49,0x39,0xd2, 0x75,0xc7    /* rdx+=4; esi=edi; cmp r10,rdx */
    };
    checked_block_t head = decode_checked_block(ctx, code, code + 13);
    checked_block_t read = decode_checked_block(ctx, code + 13, code + 26);
    checked_block_t tail = decode_checked_block(ctx, code + 26, code + 57);
    assert(head.marker == (CHECKED_KEY | (13u << 4) | 7) && read.marker == head.marker);
    assert(tail.marker == (CHECKED_TAIL | CHECKED_READ | CHECKED_SPILL | (7u << CHECKED_REG) | 0x1c6));
    checked_gather_t g = {.head = {head.pc, head.desc, head.marker},
                          .lookup = {read.pc, read.desc, read.marker}};
    assert(checked_tail(&g, tail.pc, tail.desc, tail.marker, tail.word));
    unsigned n;
    instrlist_t *bb = decode_row_block(ctx, tail.pc, code + 57, &n);
    uint32_t conflict = REDUCE_STORE | ((tail.desc & ACT_ADDRESS_MASK) >> ACT_BASE) | (15u << FIELD_DEST);
    assert(checked_access_flow(ctx, bb, tail.pc, tail.desc, tail.word, conflict) == conflict);
    instrlist_clear_and_destroy(ctx, bb);

    check_byte_edges(routine, head, read, tail, 0);

    const struct { unsigned n; byte bytes[8]; } bad[] = {
        {4, {0x89,0x4c,0x84,0x28}}, /* indexed */
        {8, {0x89,0x4c,0x24,0x28,0x89,0x4c,0x24,0x2c}}, /* two stores */
        {4, {0x89,0x44,0x24,0x28}}, /* untouched EAX */
        {4, {0x88,0x4c,0x24,0x28}}, /* byte */
        {5, {0x48,0x89,0x4c,0x24,0x28}}, /* qword */
        {5, {0x67,0x89,0x4c,0x24,0x28}}, /* shortened address */
        {5, {0x64,0x89,0x4c,0x24,0x28}}, /* FS */
        {8, {0xc7,0x44,0x24,0x28,1,0,0,0}}, /* immediate */
        {8, {0x48,0x83,0xc4,4,0x89,0x4c,0x24,0x28}}, /* RSP changed */
    };
    byte variant[96];
    for (unsigned i = 0; i < sizeof(bad) / sizeof(*bad); ++i) {
        memcpy(variant, code, 42);
        memcpy(variant + 42, bad[i].bytes, bad[i].n);
        memcpy(variant + 42 + bad[i].n, code + 46, 11);
        unsigned size = 53 + bad[i].n;
        variant[size - 1] = (byte)-size;
        assert(!decode_checked_block(ctx, variant + 26, variant + size).marker);
    }
    code[27] = 0xff; code[28] = 0x04; /* inc [r9+4*rdi] instead of MOV */
    assert(!decode_checked_block(ctx, code + 26, code + 57).marker);
    memcpy(code + 26, code + 42, 4);
    memcpy(code + 42, (byte[]){0x41,0x8b,0x3c,0xb9}, 4); /* spill before lookup */
    assert(!decode_checked_block(ctx, code + 26, code + 57).marker);
}

/* Byte offsets advance by four even if a bound is only 32 bits wide. */
static void check_byte_gather(void *ctx, byte *routine) {
    byte code[384] = {
        0x41,0x8b,0x3c,0x29, 0x49,0x39,0xfb, 0x0f,0x86,0x55,1,0,0,   /* edi=[r9+rbp]; cmp r11,rdi; jbe */
        0x41,0x8b,0x7c,0xbd,0, 0x41,0x39,0xfc, 0x0f,0x86,0x25,1,0,0, /* edi=[r13+4*rdi]; cmp r12d,edi; jbe */
        0x45,0x89,0x14,0xbe, 0x48,0x83,0xc5,4, 0x48,0x39,0xeb, 0x75,0xd8 /* [r14+4*rdi]=r10d; rbp+=4 */
    };
    checked_block_t head = decode_checked_block(ctx, code, code + 13);
    checked_block_t read = decode_checked_block(ctx, code + 13, code + 27);
    assert(head.marker == (CHECKED_KEY | (13u << 4) | 7));
    assert(read.marker == (CHECKED_KEY | (14u << 4) | 7));
    assert(forward_read(read.word));
    code[20] = 0xf4; /* compare ESI instead */
    assert(!decode_checked_block(ctx, code + 13, code + 27).marker);
    code[20] = 0xfc;
    code[18] = 0x66; /* 16-bit comparison ignores high bits */
    assert(!decode_checked_block(ctx, code + 13, code + 27).marker);
    code[18] = 0x41;
    static const byte access[][4] = {
        {0x45,0x89,0x14,0xbe}, /* store r10d */
        {0x41,0xff,0x04,0xbe}, /* inc */
        {0x45,0x8b,0x14,0xbe}, /* load r10d */
        {0x41,0x8b,0x3c,0xbe}, /* load edi, replacing its own index */
    };
    for (unsigned i = 0; i < sizeof(access) / sizeof(*access); ++i) {
        memcpy(code + 27, access[i], 4);
        checked_block_t tail = decode_checked_block(ctx, code + 27, code + 40);
        unsigned changed = (1u << 5) | (i == 2 ? 1u << 10 : i == 3 ? 1u << 7 : 0);
        const unsigned result[] = {0, STREAM_NULL, 10, 7};
        assert(tail.marker == (CHECKED_TAIL | (i ? CHECKED_READ : 0) | changed |
                               (result[i] << CHECKED_REG)));
        unsigned n;
        instrlist_t *bb = decode_row_block(ctx, tail.pc, code + 40, &n);
        instr_t *save = NULL;
        unsigned prior = indexed_write_flow(bb, n, tail.pc);
        if (!prior) prior = reduction_flow(bb, n, tail.pc);
        prior = feedback_flow(ctx, bb, tail.pc, tail.desc, tail.word, prior, &save);
        assert(!save && (!!prior == (i != 3)));
        tail.marker = checked_access_flow(ctx, bb, tail.pc, tail.desc, tail.word, prior);
        const unsigned shared[] = {CHECKED_REDUCE, CHECKED_UPDATE, CHECKED_FEEDBACK, 0};
        assert((tail.marker & CHECKED_SHARED) == shared[i]);
        assert(checked_access_flow(ctx, bb, tail.pc, tail.desc, tail.word, FP_GUARD) == FP_GUARD);
        if (prior) {
            unsigned conflict = prior ^ (i == 2 ? 1u << FEEDBACK_BASE : 1u);
            assert(checked_access_flow(ctx, bb, tail.pc, tail.desc, tail.word, conflict) == conflict);
        }
        instrlist_clear_and_destroy(ctx, bb);
        check_byte_edges(routine, head, read, tail, prior);
    }
    code[30] = 0x7e; /* terminal scale two */
    assert(!decode_checked_block(ctx, code + 27, code + 40).marker);
    code[30] = 0xbe;
    code[27] = 0x49; /* terminal load of eight bytes */
    assert(!decode_checked_block(ctx, code + 27, code + 40).marker);
    /* A loaded value that happens to equal the previous offset + 4
     * does not establish an independent input stream. */
    const byte dependent[] = {
        0x41,0x8b,0x2c,0xbe, 0x48,0x39,0xeb, 0x75,0xdc /* ebp=[r14+4*rdi]; cmp rbx,rbp; jne */
    };
    memcpy(code + 27, dependent, sizeof(dependent));
    checked_block_t bad = decode_checked_block(ctx, code + 27, code + 36);
    checked_gather_t g = {.head = {head.pc, head.desc, head.marker},
                          .lookup = {read.pc, read.desc, read.marker}};
    uint32_t input = (bad.word & ACT_ADDRESS_MASK) | ACT_TARGET | 1u;
    assert(!checked_tail(&g, bad.pc, bad.desc, bad.marker, input));

    /* With a scale of one either register can be the byte cursor.
     * Encoding RBP as the base requires a zero displacement. */
    byte flipped[384] = {0x42,0x8b,0x7c,0x0d,0}; /* edi=[rbp+r9] */
    memcpy(flipped + 5, code + 4, 23);
    const byte store[] = {0x45,0x89,0x14,0xbe, 0x48,0x83,0xc5,4, 0x48,0x39,0xeb, 0x75,0xd7};
    memcpy(flipped + 28, store, sizeof(store));
    check_byte_edges(routine, decode_checked_block(ctx, flipped, flipped + 14),
                     decode_checked_block(ctx, flipped + 14, flipped + 28),
                     decode_checked_block(ctx, flipped + 28, flipped + 41), 0);
}

/* Replay the three independently sampled edges. The lookup index is
 * live at entry, but its stack-sourced base is only available on exit. */
static void check_reloaded_edges(byte *routine, checked_block_t first, checked_block_t second,
                                 checked_block_t last) {
    /* Three cold steps of four MiB, then the same line, another line
     * on a known page and a return to the first line. */
    const reg_t keys[] = {0, 1048576, 2097152, 3145728, 3145731, 128, 0};
    activity_counts_t ordinary[sizeof(keys) / sizeof(*keys)] = {0};
    enum { UNMARKED, COMPLETE, STALE, SKIP, MIXED, ALIAS, CHANGED_INPUT, CHANGED_TABLE, WRONG_STORE };
    for (int mode = UNMARKED; mode <= WRONG_STORE; ++mode) {
        checked_block_t head = first, read = second, tail = last;
        if (mode == UNMARKED) head.marker = read.marker = tail.marker = 0;
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .instructions = 32, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        const reg_t input = 0x10000000, table = mode == ALIAS ? input : 0x30000000;
        memset(top - 16, 0, 16 * sizeof(*top));
        top[-5] = 16;          /* RSI */
        top[-6] = 33;          /* RDI */
        top[-15] = 0x50000000; /* R14 */
        checked_block_t next = read;
        if (mode == MIXED) next.marker ^= CHECKED_RELOAD;
        checked_entry(&d, head, true);
        slots[RAW_TLS_SECOND_INDEX] = input;
        top[-6] = 5;
        checked_entry(&d, next, false);
        checked_entry(&d, tail, true);
        top[-5] += mode == SKIP ? 2 : 1;
        top[-14] = top[-5];    /* The tail can reuse R13. */
        checked_entry(&d, head, false);
        if (mode == STALE) d.activity.sum.blocks += 9;

        unsigned samples = mode <= COMPLETE ? sizeof(keys) / sizeof(*keys) : 2;
        for (unsigned i = 0; i < samples; ++i) {
            if (i == 1 && (mode <= COMPLETE || mode == CHANGED_INPUT)) {
                checked_entry(&d, head, true);
                slots[RAW_TLS_SECOND_INDEX] = input + (mode == CHANGED_INPUT ? 4096 : 0);
                top[-6] = 17;
                checked_entry(&d, read, false);
            }
            top[-6] = keys[i];
            top[-14] = 17 + i;
            checked_entry(&d, read, true);
            top[-14] = table + (mode == CHANGED_TABLE && i ? 4096 : 0);
            top[-6] = 33;
            checked_block_t after = tail;
            if (mode == WRONG_STORE) after.desc ^= 1u << ACT_INDEX;
            checked_entry(&d, after, false);
            unsigned waits = mode == COMPLETE ? (i < 3 ? i : 3) : 0;
            assert(d.activity.sum.load_delay_x4 == waits * load_charge(128, 4));
            if (mode == UNMARKED) {
                ordinary[i] = d.activity.sum;
                assert(ordinary[i].indirect == i + 2 + (i != 0));
                if (i == 3)
                    assert(ordinary[i].pressure_x128 - ordinary[i - 1].pressure_x128 == PRESSURE_LIMIT);
            } else if (mode == COMPLETE) {
                assert(d.activity.paired.pc == read.pc);
                assert(d.activity.paired.first == table + 4 * keys[i]);
                activity_counts_t counted = d.activity.sum;
                counted.load_delay_x4 = 0;
                assert(!memcmp(&counted, &ordinary[i], sizeof(counted)));
            }
        }
    }
}

/* Both guards reload a pointer from the stack. The first indexed load
 * overwrites that pointer, while the second leaves R13 live. */
static void check_reloaded_gather(void *ctx, byte *routine) {
    byte code[320] = {
        0x48,0x8b,0x7c,0x24,0x20, 0x8b,0x3c,0xb7,       /* rdi=[rsp+32]; edi=[rdi+4*rsi] */
        0x48,0x39,0xf9, 0x0f,0x86,0x26,1,0,0,           /* cmp rcx,rdi; jbe */
        0x4c,0x8b,0x6c,0x24,0x18, 0x41,0x8b,0x7c,0xbd,0, /* r13=[rsp+24]; edi=[r13+4*rdi] */
        0x49,0x39,0xfc, 0x0f,0x86,2,1,0,0,              /* cmp r12,rdi; jbe */
        0x4c,0x8d,0x6e,1, 0xff,0xc6, 0x41,0x89,0x34,0xbe,
        0x4c,0x89,0xee, 0x4d,0x39,0xea, 0x75,0xca
    };
    checked_block_t head = decode_checked_block(ctx, code, code + 17);
    checked_block_t read = decode_checked_block(ctx, code + 17, code + 36);
    checked_block_t tail = decode_checked_block(ctx, code + 36, code + 54);
    assert(head.desc == (ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | (1u << ACT_INDIRECT) | 4));
    assert(read.desc == head.desc && head.word == 0x8d002 && read.word == 0x8f002);
    uint32_t key = CHECKED_KEY | CHECKED_RELOAD | 7;
    assert(head.marker == (key | (17u << 4) | (7u << CHECKED_BASE) | (6u << CHECKED_INDEX)));
    assert(read.marker == (key | (19u << 4) | (13u << CHECKED_BASE) | (7u << CHECKED_INDEX)));
    assert(tail.marker == (CHECKED_TAIL | (1u << 6) | (1u << 13)));
    unsigned n;
    instrlist_t *bb = decode_row_block(ctx, code, code + 17, &n);
    instr_t *first = instrlist_first(bb), *load = instr_get_next(first);
    insert_flat_live_charge(ctx, bb, first, n, code, entry_flags_dead(bb));
    instr_t *copy = instr_get_next(first);
    assert(!instr_is_app(copy) && instr_get_opcode(copy) == OP_mov_st && instr_get_next(copy) == load);
    assert(is_raw_slot(instr_get_dst(copy, 0), RAW_TLS_SECOND_INDEX));
    assert(is_reg(instr_get_src(copy, 0), DR_REG_RDI));
    instrlist_clear_and_destroy(ctx, bb);
    code[7] = 0xbf; /* base also supplies index */
    assert(!decode_checked_block(ctx, code, code + 17).marker);
    code[7] = 0xb7;
    code[3] = 0x20; /* non-stack reload */
    assert(!decode_checked_block(ctx, code, code + 17).marker);
    code[3] = 0x24;
    code[26] = 4; /* displaced lookup */
    assert(!decode_checked_block(ctx, code + 17, code + 36).marker);
    code[26] = 0;
    check_reloaded_edges(routine, head, read, tail);
    checked_gather_t g = {.head = {head.pc, head.desc, head.marker},
                          .lookup = {read.pc, read.desc, read.marker}};
    uint32_t input = (tail.word & ACT_ADDRESS_MASK) | ACT_TARGET | 1u;
    uint32_t marker = tail.marker | CHECKED_READ | (7u << CHECKED_REG);
    assert(checked_tail(&g, tail.pc, tail.desc, marker, input));
    assert(!checked_tail(&g, tail.pc, tail.desc, marker | CHECKED_SPILL, input));
}

static uint32_t decode_feedback(void *ctx, byte *start, byte *end, bool expect_save) {
    unsigned n;
    instrlist_t *bb = decode_row_block(ctx, start, end, &n);
    uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | n;
    uint32_t prior = reduction_flow(bb, n, start);
    instr_t *save = instrlist_first(bb);
    assert(feedback_flow(ctx, bb, start, desc, 1, prior, &save) == prior && save == instrlist_first(bb));
    save = NULL;
    assert(feedback_flow(ctx, bb, start, desc, 1, FP_GUARD, &save) == FP_GUARD && !save);
    assert(feedback_flow(ctx, bb, start, desc, 1, ROW_READ, &save) == ROW_READ && !save);
    uint32_t tagged = feedback_flow(ctx, bb, start, desc, 1, prior, &save);
    assert(!!save == expect_save);
    if (save) {
        assert(instr_get_opcode(save) == OP_mov_ld && instr_reads_memory(save));
        assert(opnd_get_index(instr_get_src(save, 0)) == DR_REG_RAX);
    }
    instrlist_clear_and_destroy(ctx, bb);
    return tagged;
}

static void check_feedback_shapes(void *ctx) {
    enum { VALID, INDEPENDENT, PARTIAL, CHANGED_BASE, CHANGED_STATE, WIDTH, COLUMN, FORWARD };
    for (int mode = VALID; mode <= FORWARD; ++mode) {
        byte loop[] = {
            0x89, 0xc8, 0xc1, 0xe8, 30,           /* mov eax,ecx; shr eax,30 */
            0x42, 0x8d, 0x04, 0xa0,               /* lea eax,[rax+r12*4] */
            0x41, 0x8b, 0x04, 0x87,               /* mov eax,[r15+rax*4] */
            0x49, 0x89, 0xc4, 0x48, 0x01, 0xc6,   /* mov r12,rax; add rsi,rax */
            0x45, 0x39, 0xee, 0x75, 0xe8          /* cmp r14d,r13d; jne loop */
        };
        if (mode == INDEPENDENT) loop[8] = 0xa8; /* R13 */
        if (mode == PARTIAL) loop[14] = 0x88;    /* only R12B */
        if (mode == CHANGED_BASE || mode == CHANGED_STATE) {
            loop[16] = 0x49;
            loop[18] = mode == CHANGED_BASE ? 0xc7 : 0xc4;
        }
        if (mode == WIDTH) loop[12] = 0x47;
        if (mode == COLUMN) loop[12] = 0x8f;    /* RCX */
        if (mode == FORWARD) loop[23] = 1;
        uint32_t code = FEEDBACK_LOOP | (15u << FEEDBACK_BASE) | 12;
        assert(decode_feedback(ctx, loop, loop + sizeof(loop), mode == VALID) == (mode == VALID ? code : 0));
    }
    byte add[] = {
        0x89, 0xc8, 0x0f, 0xaf, 0xc5, 0x44, 0x01, 0xe0, 0x89, 0xc0, /* add eax,r12d; mov eax,eax */
        0x41, 0x8b, 0x04, 0x86, 0x49, 0x89, 0xc4, 0x48, 0x01, 0xc6,
        0x45, 0x39, 0xef, 0x75, 0xe7
    };
    assert(decode_feedback(ctx, add, add + sizeof(add), true) ==
           (FEEDBACK_LOOP | (14u << FEEDBACK_BASE) | 12));
    add[9] = 0xc8; /* mov eax,ecx severs the dependency */
    assert(!decode_feedback(ctx, add, add + sizeof(add), false));
    byte pair[] = {
        0x89, 0xcf, 0x83, 0xe7, 3,                 /* mov edi,ecx; and edi,3 */
        0x48, 0x8d, 0x3c, 0x97,                    /* lea rdi,[rdi+rdx*4] */
        0x48, 0x39, 0xf7, 0x73, 0x15,              /* cmp rdi,rsi; jae exit */
        0x8b, 0x14, 0xbb,                          /* mov edx,[rbx+rdi*4] */
        0x48, 0x89, 0x54, 0x24, 0x18, 0x48, 1, 0xd0,
        0x48, 0x89, 0x44, 0x24, 0x20, 0x41, 0xff, 0xcc, 0x75, 0xdd
    };
    uint32_t route = (14u << 8) | (7u << 4) | 2;
    assert(decode_feedback(ctx, pair, pair + 14, false) == (FEEDBACK_GUARD | route));
    assert(decode_feedback(ctx, pair + 14, pair + sizeof(pair), false) ==
           (FEEDBACK_LOAD | (3u << FEEDBACK_BASE) | route));
    pair[11] = 0xf0; /* compare RAX */
    assert(decode_feedback(ctx, pair, pair + 14, false) == REDUCE_GUARD);
    pair[11] = 0xf7;
    pair[12] = 0x72; /* reversed condition */
    assert(decode_feedback(ctx, pair, pair + 14, false) == REDUCE_GUARD);
    pair[20] = 0x23; /* store through RBX */
    assert(!decode_feedback(ctx, pair + 14, pair + sizeof(pair), false));
}

static void check_feedback_reads(byte *routine) {
    const uint32_t branch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS;
    const uint32_t route = (14u << 8) | (7u << 4) | 2;
    enum { LONG_HOP, SHORT_HOP, BAD_BASE, LOST_STATE, LOST_INDEX, OTHER_PC,
           OTHER_WORD, CHANGED_SITE, SAMPLE, RETRY, WRONG_ROUTE, WRONG_EDGE, EXTRA_BLOCK };
    for (unsigned split = 0; split <= 1; ++split) {
        uint32_t flow = split ? FEEDBACK_LOAD | (3u << FEEDBACK_BASE) | route :
                                FEEDBACK_LOOP | (15u << FEEDBACK_BASE) | 12;
        unsigned n = split ? 6 : 8;
        for (int mode = LONG_HOP; mode <= (split ? EXTRA_BLOCK : RETRY); ++mode) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            reg_t *top = (reg_t *)d.boundary_stack_top;
            top[-11] = top[-16] = 4096; /* RBX and R15 */
            top[-6] = 1u << 21;        /* RDI */
            top[-4] = top[-13] = 1;    /* RDX and R12 */
            slots[RAW_TLS_FLOW] = (uint64_t)flow << 32;
            slots[RAW_TLS_BOUNDARY_COUNT] = (UINT64_C(1) << 32) | (branch | n);
            tls_callback(&d, (int)(branch | n), n, ENTRY_PC);
            assert(d.activity.link.site.pc && !d.activity.sum.load_delay_x4);
            slots[RAW_TLS_SECOND_INDEX] = top[-6];
            if (split)
                slots[RAW_TLS_FLOW] = (uint64_t)(FEEDBACK_GUARD | (route ^ (mode == WRONG_ROUTE))) << 32;
            follow_link(&d, split ? ENTRY_PC - 14 + (mode == WRONG_EDGE) : ENTRY_PC,
                        branch | (split ? 5 : n), false);
            assert(!d.activity.sum.load_delay_x4);
            if (mode == BAD_BASE) top[split ? -11 : -16] += UINT64_C(1) << 32;
            if (mode == LOST_STATE) top[split ? -4 : -13] += split ? 1 : UINT64_C(1) << 32;
            top[-6] = mode == SHORT_HOP ? top[-6] + 16 : mode == LOST_INDEX ? UINT64_C(1) << 32 : 1;
            slots[RAW_TLS_SECOND_INDEX] = top[-6];
            if (mode == EXTRA_BLOCK)
                follow_link(&d, ENTRY_PC - 14, branch | 5, false);
            if (mode == RETRY) d.restart_pc = ENTRY_PC;
            slots[RAW_TLS_FLOW] = (uint64_t)(flow ^ (mode == WRONG_ROUTE || mode == OTHER_WORD)) << 32;
            if (d.activity.link.site.pc)
                follow_link(&d, ENTRY_PC + (mode == OTHER_PC), branch | (n + (mode == CHANGED_SITE)),
                            mode == SAMPLE);
            assert(!d.activity.link.site.pc && !d.replay_error);
            assert(d.activity.sum.load_delay_x4 == (mode == LONG_HOP ? load_charge(128, n) : 0));
            assert(d.activity.sum.blocks == 1);
        }
    }
}

static uint32_t decode_record(void *ctx, byte *start, byte *end) {
    unsigned n;
    instrlist_t *bb = decode_row_block(ctx, start, end, &n);
    uint32_t word, desc = activity_tag(ctx, bb, n, start, true, &word);
    word = locality_checked_reads(bb, desc, word);
    uint32_t prior = reduction_flow(bb, n, start);
    assert(record_flow(ctx, bb, start, desc, word, FEEDBACK_LOOP) == FEEDBACK_LOOP);
    assert(record_flow(ctx, bb, start, desc, word, ROW_READ) == ROW_READ);
    assert(record_flow(ctx, bb, start, desc & ~ACT_BRANCH, word, prior) == prior);
    uint32_t tagged = record_flow(ctx, bb, start, desc, word, prior);
    if (!tagged)
        tagged = table_loop(bb, start, desc, word);
    instrlist_clear_and_destroy(ctx, bb);
    return tagged;
}

static void check_record_shapes(void *ctx) {
    /* An indexed pair can overwrite the address register with its
     * second field. Both latch entries reload the same stack slot. */
    byte spill[] = {
        0x48, 0xc1, 0xe0, 4, 0x31, 0xff, 0x48, 1, 0xc8,   /* rax = (rax << 4) + rcx */
        0x41, 0x80, 0x3c, 0x11, 0x52, 0x40, 0x0f, 0x94, 0xc7,
        0x48, 0x83, 0xc2, 1, 0x44, 0x8b, 0x54, 0xf8, 4, 0x8b, 4, 0xf8,
        0x4c, 1, 0xd6, 0x89, 0x44, 0x24, 8, 0x4c, 0x39, 0xc2, 0x75, 2,
        0x31, 0xd2, 0x41, 0x83, 0xc7, 1, 0x8b, 0x44, 0x24, 8,
        0x44, 0x39, 0x7c, 0x24, 12, 0x75, 0xc5
    };
    uint32_t code = RECORD_SPILL | (2u << RECORD_AUX) | (1u << RECORD_SHIFT) |
                    (1u << RECORD_TABLE) | (7u << 4);
    assert(decode_record(ctx, spill, spill + 42) == code);
    for (unsigned off = 42; off <= 44; off += 2)
        assert(decode_record(ctx, spill + off, spill + sizeof(spill)) ==
               (RECORD_RELOAD | (off << 16) | (8u << 8)));
    spill[36] = 10; /* unaligned stack slot */
    assert(!decode_record(ctx, spill, spill + 42));
    spill[36] = 8;
    spill[26] = 0; /* both read the same field */
    assert(!decode_record(ctx, spill, spill + 42));
    spill[26] = 4;
    spill[3] = 2; /* row shorter than one record */
    assert(!decode_record(ctx, spill, spill + 42));

    /* Guard, stack-based counter and a branch back to the copy. */
    byte direct[] = {
        0x44, 0x89, 0xe7, 0x48, 0x39, 0xf9, 0x0f, 0x82, 0xb4, 0, 0, 0,
        0x4d, 0x39, 0xc1, 0x4c, 0x0f, 0x44, 0x44, 0x24, 0x50, 0x4c, 0x0f, 0x44, 0xcd,
        0x45, 0x31, 0xd2, 0x41, 0x80, 0x39, 0x52, 0x4d, 0x8d, 0x49, 1, 0x41, 0x0f, 0x94, 0xc2,
        0x48, 0xc1, 0xe7, 4, 0x48, 1, 0xd7, 0x46, 0x8b, 0x24, 0xd7, 0x42, 0x8b, 0x7c, 0xd7, 4,
        0x48, 1, 0xf8, 0x48, 0xff, 0x4c, 0x24, 0x30, 0x75, 0xbe
    };
    assert(decode_record(ctx, direct, direct + 12) ==
           (RECORD_COPY | (12u << 8) | ((7u ^ STREAM_NULL) << 4) | (12u ^ STREAM_NULL)));
    code = RECORD_PAIR | (7u << RECORD_AUX) | (1u << RECORD_SHIFT) | (2u << RECORD_TABLE) |
           (7u << RECORD_ROW) | (10u << 4) | 12;
    assert(decode_record(ctx, direct + 12, direct + sizeof(direct)) == code);
    direct[54] = 0xcf; /* different selector */
    assert(!decode_record(ctx, direct + 12, direct + sizeof(direct)));
    direct[54] = 0xd7;
    direct[58] = 0xfa; /* change table base */
    assert(!decode_record(ctx, direct + 12, direct + sizeof(direct)));
}

static void check_record_returns(byte *routine) {
    const uint32_t branch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS;
    enum { MATCH, BELOW, TARGET, TABLE, SLOT, CHANGED_SITE, WRONG_EDGE, SAMPLE, RETRY, EXTRA_BLOCK };
    for (unsigned spill = 0; spill <= 1; ++spill) {
        uint32_t flow = (1u << RECORD_SHIFT) | (15u << RECORD_TABLE) | (8u << RECORD_ROW) |
                        (1u << 4) | 13u | (spill ? RECORD_SPILL | (2u << RECORD_AUX) :
                                                   RECORD_PAIR | (9u << RECORD_AUX));
        uint32_t latch = spill ? RECORD_RELOAD | (30u << 16) | (8u << 8) | 8u :
                                 RECORD_COPY | (12u << 8) | ((8u ^ STREAM_NULL) << 4) | (13u ^ STREAM_NULL);
        for (int mode = MATCH; mode <= EXTRA_BLOCK; ++mode) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            reg_t *top = (reg_t *)d.boundary_stack_top;
            top[-7] = slots[RAW_TLS_SPILL_RCX] = 1; /* row and selector */
            top[-16] = 4096;
            slots[RAW_TLS_FLOW] = (uint64_t)flow << 32;
            slots[RAW_TLS_BOUNDARY_COUNT] = (UINT64_C(2) << 32) | (branch | 8);
            tls_callback(&d, (int)(branch | 8), 8, ENTRY_PC);
            assert(d.activity.link.site.pc && !d.activity.sum.load_delay_x4);
            /* From row one, a hop of 2^18 rows is exactly 4 MiB. */
            top[-14] = (1u << 18) + (mode != BELOW);
            slots[RAW_TLS_FLOW] = (uint64_t)(latch ^ (mode == SLOT ? (spill ? 4u << 8 : 1u) : 0)) << 32;
            app_pc next = spill ? ENTRY_PC + 30 : ENTRY_PC - 12;
            follow_link(&d, next + (mode == WRONG_EDGE), branch | 3, false);
            assert(!d.activity.sum.load_delay_x4);
            if (mode == TABLE) top[-16] += UINT64_C(1) << 32;
            top[-7] = top[-14] + (mode == TARGET ? UINT64_C(1) << 32 : 0);
            if (mode == RETRY) d.restart_pc = ENTRY_PC;
            if (mode == EXTRA_BLOCK) follow_link(&d, next, branch | 3, false);
            slots[RAW_TLS_FLOW] = (uint64_t)flow << 32;
            if (d.activity.link.site.pc)
                follow_link(&d, ENTRY_PC + (mode == CHANGED_SITE), branch | 8, mode == SAMPLE);
            assert(!d.activity.link.site.pc && !d.replay_error && d.activity.sum.blocks == 1);
            unsigned cycles = mode == MATCH ? 128 : mode == BELOW ? 64 : 0;
            assert(d.activity.sum.load_delay_x4 == load_charge(cycles, 8));
        }
    }
}

static void check_table_loop_shapes(void *ctx) {
    /* Both table addresses combine the same shifted row and bounded
     * selector. Only the first load feeds the row through a register
     * copy after the independent score sum and two stack spills. */
    byte code[] = {
        0x45, 0x89, 0xf1, 0x41, 0xc1, 0xe9, 30,       /* mov r9d,r14d; shr r9d,30 */
        0x48, 0xc1, 0xe2, 4, 0x4e, 0x8d, 0x14, 0x2a,  /* shl rdx,4; lea r10,[rdx+r13] */
        0x41, 0xc1, 0xe1, 2, 0x47, 0x8b, 0x14, 0x11,  /* shl r9d,2; mov r10d,[r9+r10] */
        0x48, 1, 0xda, 0x41, 0x8b, 0x14, 0x11,          /* add rdx,rbx; mov edx,[r9+rdx] */
        0x48, 1, 0xd7, 0x48, 0x89, 0x7c, 0x24, 0x30, 0x4c, 0x89, 0x54, 0x24, 0x40,
        0x4c, 0x89, 0xd2, 0x41, 0xff, 0xcc, 0x75, 0xbb  /* mov rdx,r10; dec r12d; jne guard */
    };
    uint32_t tag = RECORD_DIRECT | (18u << RECORD_AUX) | (1u << RECORD_SHIFT) |
                   (13u << RECORD_TABLE) | (2u << RECORD_ROW);
    assert(decode_record(ctx, code, code + sizeof(code)) == tag);
    /* A mask provides the same column limit as an unsigned shift. */
    code[4] = 0x83;
    code[5] = 0xe1;
    code[6] = 3;
    assert(decode_record(ctx, code, code + sizeof(code)) == tag);
    code[6] = 4;
    assert(!decode_record(ctx, code, code + sizeof(code)));
    code[6] = 3;
    code[18] = 3; /* column scaling too wide */
    assert(!decode_record(ctx, code, code + sizeof(code)));
    code[18] = 2;
    code[7] = 0x40; /* truncate the row while shifting */
    assert(!decode_record(ctx, code, code + sizeof(code)));
    code[7] = 0x48;
    code[45] = 0xda; /* copy R11 instead of R10 */
    assert(!decode_record(ctx, code, code + sizeof(code)));
    code[45] = 0xd2;
    code[50] = 1; /* forward target */
    assert(!decode_record(ctx, code, code + sizeof(code)));
}

static void check_table_loop_returns(byte *routine) {
    const uint32_t branch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS;
    const uint32_t test = ACT_TARGET | LOCALITY_CHECK | ((ACT_TARGET_BIAS + 80u) << ACT_BASE);
    enum { MATCH, WRONG_ENTRY, LOST_BASE, LOST_ROW, WRONG_TEST, COPY, THIRD, RESAMPLE, RETRY };
    for (int mode = MATCH; mode <= RETRY; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        top[-4] = 1;      /* RDX */
        top[-14] = 4096;  /* R13 */
        uint32_t tag = RECORD_DIRECT | (18u << RECORD_AUX) | (1u << RECORD_SHIFT) |
                       (13u << RECORD_TABLE) | (2u << RECORD_ROW);
        slots[RAW_TLS_FLOW] = (uint64_t)tag << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = (UINT64_C(2) << 32) | (branch | 14);
        tls_callback(&d, (int)(branch | 14), 14, ENTRY_PC);
        assert(d.activity.link.site.pc && !d.activity.sum.load_delay_x4);
        top[-4] += 1u << 18;
        slots[RAW_TLS_FLOW] = (uint64_t)FP_GUARD << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = ((uint64_t)test << 32) | (branch | 2);
        follow_link(&d, ENTRY_PC - 18 + (mode == WRONG_ENTRY), branch | 2, false);
        if (mode == LOST_BASE) top[-14] += UINT64_C(1) << 32;
        if (mode == LOST_ROW) top[-4]++;
        if (mode == WRONG_TEST) slots[RAW_TLS_FLOW] = 0;
        if (mode == COPY) slots[RAW_TLS_BOUNDARY_COUNT] |= UINT64_C(8) << 32;
        if (d.activity.link.site.pc) follow_link(&d, ENTRY_PC - 9, branch | 2, false);
        if (mode == THIRD) follow_link(&d, ENTRY_PC - 3, branch | 2, false);
        assert(!d.activity.sum.load_delay_x4);
        if (mode == RETRY) d.restart_pc = ENTRY_PC;
        slots[RAW_TLS_FLOW] = (uint64_t)tag << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = (UINT64_C(2) << 32) | (branch | 14);
        if (d.activity.link.site.pc) follow_link(&d, ENTRY_PC, branch | 14, mode == RESAMPLE);
        assert(!d.activity.link.site.pc && !d.replay_error && d.activity.sum.blocks == 1);
        assert(d.activity.sum.load_delay_x4 == (mode == MATCH ? load_charge(128, 14) : 0));
    }
}

typedef struct { uint32_t desc, word, flow; } tree_block_t;

static tree_block_t decode_tree(void *ctx, byte *start, byte *end) {
    unsigned n;
    instrlist_t *bb = decode_row_block(ctx, start, end, &n);
    uint32_t word, desc = activity_tag(ctx, bb, n, start, true, &word);
    word = locality_checked_reads(bb, desc, word);
    assert(!tree_flow(ctx, bb, start, desc & ~ACT_BRANCH, word));
    uint32_t flow = tree_flow(ctx, bb, start, desc, word);
    instrlist_clear_and_destroy(ctx, bb);
    return (tree_block_t){desc, word, flow};
}

static void check_tree_returns(byte *routine, tree_block_t body, tree_block_t latch, tree_block_t guard) {
    enum { HIGH_START, MAX_START, LEFT, RIGHT, LEAF, COLUMN, HIGH_COLUMN, EXIT, LATCH_WRITE, BAD_BACK, BAD_GUARD,
           GUARD_WRITE, LOST_ROW, LOST_BASE, WRONG_PC, OTHER_LOAD, EXTRA, SAMPLE, RETRY };
    for (int mode = HIGH_START; mode <= RETRY; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        top[-2] = mode == HIGH_START ? UINT32_C(0x80000000) : mode == MAX_START ? INT32_MAX : 1;
        top[-6] = 4096; /* RDI, table */
        slots[RAW_TLS_FLOW] = (uint64_t)body.flow << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)body.word << 32 | body.desc;
        tls_callback(&d, (int)body.desc, 11, ENTRY_PC);
        if (mode == HIGH_START) {
            assert(!d.activity.link.site.pc && !d.activity.sum.load_delay_x4 && !d.replay_error);
            continue;
        }
        assert(d.activity.link.site.pc && !d.activity.sum.load_delay_x4);
        if (mode == MAX_START) continue;
        top[-2] = mode == LEAF ? UINT64_MAX : (1u << 19) + 1; /* 4 MiB from row one */
        top[-4] = mode == LEFT ? 0 : mode == COLUMN ? 2 : 1;  /* RDX, after SETB DL */
        if (mode == HIGH_COLUMN) top[-4] |= UINT64_C(1) << 32;
        /* Writes sever the dependency even when the observed values agree. */
        uint32_t back = latch.flow | (mode == LATCH_WRITE ? 1u : 0);
        if (mode == BAD_BACK) back ^= 1u << 16;
        slots[RAW_TLS_FLOW] = (uint64_t)back << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)latch.word << 32 | latch.desc;
        follow_link(&d, ENTRY_PC + 35 + (mode == EXIT), latch.desc, false);
        assert(!d.activity.sum.load_delay_x4);
        uint32_t next = guard.flow | (mode == GUARD_WRITE ? 1u << 7 : 0);
        if (mode == BAD_GUARD) next ^= 1u << 16;
        slots[RAW_TLS_FLOW] = (uint64_t)next << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)guard.word << 32 | guard.desc;
        if (d.activity.link.site.pc) follow_link(&d, ENTRY_PC - 27, guard.desc, false);
        if (mode == EXTRA && d.activity.link.site.pc) follow_link(&d, ENTRY_PC - 27, guard.desc, false);
        if (mode <= RIGHT) assert(d.activity.link.site.pc && d.activity.link.gap == 10);
        assert(!d.activity.sum.load_delay_x4);
        if (mode == LOST_ROW) ++top[-2];
        if (mode == LOST_BASE) top[-6] += UINT64_C(1) << 32;
        if (mode == RETRY) d.restart_pc = ENTRY_PC;
        slots[RAW_TLS_FLOW] = (uint64_t)(body.flow ^ (mode == OTHER_LOAD ? 1u << 4 : 0)) << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)body.word << 32 | body.desc;
        if (d.activity.link.site.pc)
            follow_link(&d, ENTRY_PC + (mode == WRONG_PC), body.desc, mode == SAMPLE);
        assert(!d.activity.link.site.pc && !d.replay_error && d.activity.sum.blocks == 1);
        assert(d.activity.sum.load_delay_x4 == (mode <= RIGHT ? load_charge(128, 11) : 0));
    }
}

/* A packed input byte and a stack spill separate consecutive signed
 * links. The row register doubles as the address of its pair of children. */
static void check_tree_shapes(void *ctx, byte *routine) {
    byte code[] = {
        0x47, 0x0f, 0xb6, 0x5c, 0x1e, 8,              /* movzx r11d,byte [r14+r11+8] */
        0x4d, 0x8d, 0x50, 1, 0x4c, 0x89, 0x94, 0x24, 0xa0, 0, 0, 0,
        0x48, 0x39, 0xc8, 0x0f, 0x83, 0x9b, 1, 0, 0,  /* cmp rax,rcx; jae exit */
        0x44, 0x89, 0xc6, 0x40, 0xf6, 0xd6, 0x40, 0x0f, 0xb6, 0xf6, 0x83, 0xe6, 7,
        0x31, 0xd2, 0x41, 0x0f, 0xa3, 0xf3, 0x0f, 0x92, 0xc2, /* xor edx,edx; bt r11d,esi; setb dl */
        0x48, 0x8d, 4, 0xc7, 0x48, 0x63, 4, 0x90,    /* lea rax,[rdi+rax*8]; movsxd rax,[rax+rdx*4] */
        0x48, 0x85, 0xc0, 0x78, 0x14,                 /* test rax,rax; js leaf */
        0x4d, 0x89, 0xd3, 0x49, 0xc1, 0xeb, 3, 0x4d, 0x89, 0xd0,
        0x49, 0x39, 0xdb, 0x72, 0xb3                  /* cmp r11,rbx; jb guard */
    };
    byte *body = code + 27, *latch = body + 35, *end = code + sizeof(code);
    tree_block_t a = decode_tree(ctx, body, latch);
    tree_block_t b = decode_tree(ctx, latch, end);
    tree_block_t c = decode_tree(ctx, code, body);
    assert(a.flow == (TREE_READ | (35u << 16) | (7u << RECORD_TABLE) | (0u << RECORD_ROW) | (2u << 4)));
    assert(b.flow == (TREE_LATCH | (62u << 16) | (1u << 8) | (1u << 11)));
    assert(c.flow == (TREE_GUARD | (27u << 16) | (1u << 10) | (1u << 11)));
    check_tree_returns(routine, a, b, c);
    const struct { unsigned offset; byte replacement; } changes[] = {
        {2, 0xb7},   /* read a word */
        {13, 0x23},  /* spill outside the stack */
        {29, 0xc7},  /* write EDI */
        {32, 0xd0},  /* write AL */
        {49, 0x40},  /* truncate the address */
        {52, 0xcf},  /* take the row from RCX */
        {52, 0x87},  /* use a four-byte row */
        {55, 0x0c},  /* return the link in RCX */
        {56, 0x50},  /* scale the column by two */
        {56, 0x80},  /* column aliases the row */
        {59, 0xd0},  /* test RAX against RDX */
        {60, 0x79},  /* continue on a negative value */
        {64, 0x13},  /* write through R11 */
        {76, 1}      /* branch forward */
    };
    for (unsigned i = 0; i < sizeof(changes) / sizeof(changes[0]); ++i) {
        byte *at = code + changes[i].offset;
        byte saved = *at;
        *at = changes[i].replacement;
        assert(!decode_tree(ctx, at < body ? code : at < latch ? body : latch,
                            at < body ? body : at < latch ? latch : end).flow);
        *at = saved;
    }
}

static void check_tree_loop_returns(byte *routine, tree_block_t body, uint32_t copy) {
    enum { HIGH_START, MAX_START, MATCH, LEAF, BASE, EXIT, HIGH_COLUMN, SOURCE, DEST, LENGTH, EDGE, WIDTH, CHANGED_ROW };
    unsigned n = body.desc & 255;
    for (int mode = HIGH_START; mode <= (copy ? CHANGED_ROW : EXIT); ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *top = (reg_t *)d.boundary_stack_top;
        reg_t *row = top - (copy ? 6 : 2);   /* RDI or RAX */
        reg_t *base = top - (copy ? 13 : 4); /* R12 or RDX */
        *row = mode == HIGH_START ? UINT32_C(0x80000000) : mode == MAX_START ? INT32_MAX : 1;
        *base = 4096;
        slots[RAW_TLS_FLOW] = (uint64_t)body.flow << 32;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)body.word << 32 | body.desc;
        tls_callback(&d, (int)body.desc, n, ENTRY_PC);
        if (mode == HIGH_START) {
            assert(!d.activity.link.site.pc && !d.activity.sum.load_delay_x4 && !d.replay_error);
            continue;
        }
        assert(d.activity.link.site.pc && d.activity.link.row_bytes == 8);
        if (mode == MAX_START) continue;
        *row = mode == LEAF ? UINT32_C(0x80000000) : (1u << 19) + 1;
        if (mode == BASE) *base += UINT64_C(1) << 32;
        if (copy) {
            top[-10] = 1; /* R11 survives the load */
            if (mode == HIGH_COLUMN) top[-10] |= UINT64_C(1) << 32;
            uint32_t guard = copy ^ (mode == SOURCE ? 1 : mode == DEST ? 16 : mode == LENGTH ? 256 : 0);
            slots[RAW_TLS_FLOW] = (uint64_t)guard << 32;
            uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | (mode == WIDTH ? 4 : 3);
            slots[RAW_TLS_BOUNDARY_COUNT] = desc;
            follow_link(&d, ENTRY_PC - 11 + (mode == EDGE), desc, false);
            assert(!d.activity.sum.load_delay_x4);
            if (mode == MATCH) assert(d.activity.link.site.pc && d.activity.link.gap == 3);
            if (mode == CHANGED_ROW) ++*row;
            slots[RAW_TLS_FLOW] = (uint64_t)body.flow << 32;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)body.word << 32 | body.desc;
        }
        if (d.activity.link.site.pc) follow_link(&d, ENTRY_PC + (mode == EXIT), body.desc, false);
        assert(!d.activity.link.site.pc && !d.replay_error && d.activity.sum.blocks == 1);
        assert(d.activity.sum.load_delay_x4 == (mode == MATCH ? load_charge(128, n) : 0));
    }
}

static void check_tree_loops(void *ctx, byte *routine) {
    /* RAX supplies the row, then the masked column, then the next row. */
    byte direct[] = {
        0x4c, 0x8d, 0x14, 0xc2, 0x83, 0xe9, 1, 0x44, 0x89, 0xc8, 0xd3, 0xe8,
        0x83, 0xe0, 1, 0x49, 0x63, 4, 0x82, 0x85, 0xc0, 0x79, 0xe9
    };
    /* The extra prefix makes MOV DI,DI for the partial-copy control. */
    byte checked[] = {
        0x66, 0x89, 0xff, 0x48, 0x39, 0xfd, 0x0f, 0x86, 0xac, 0, 0, 0,
        0x47, 0x8d, 0x14, 6, 0x45, 0x31, 0xdb, 0x45, 0x0f, 0xa3, 0xd1, 0x41, 0x0f, 0x92, 0xc3,
        0x49, 0x8d, 0x3c, 0xfc, 0x42, 0x8b, 0x3c, 0x9f, /* RDI = [R12 + RDI*8 + R11*4] */
        0x41, 0xff, 0xc8, 0x85, 0xff, 0x79, 0xd7
    };
    byte offset[] = {
        0x89, 0xff, 0x48, 0x39, 0xfe, 0x0f, 0x86, 0xb4, 0, 0, 0,
        0x47, 0x8d, 0x1c, 0x0e, 0x45, 0x31, 0xe4, 0x45, 0x0f, 0xa3, 0xda, 0x41, 0x0f, 0x92, 0xc4,
        0x48, 0x8d, 0x3c, 0xfd, 0, 0, 0, 0, 0x48, 1, 0xef, /* lea rdi,[rdi*8]; add rdi,rbp */
        0x42, 0x8b, 0x3c, 0xa7, 0x41, 0xff, 0xc9, 0x85, 0xff, 0x79, 0xd0
    };
    byte *starts[] = {direct, checked + 12, offset + 11};
    byte *ends[] = {direct + sizeof(direct), checked + sizeof(checked), offset + sizeof(offset)};
    uint32_t copy = decode_record(ctx, checked + 1, starts[1]);
    assert(copy == (RECORD_COPY | (11u << 8) | 0x33));
    assert(decode_record(ctx, offset, starts[2]) == copy);
    assert(decode_record(ctx, checked, starts[1]) == REDUCE_GUARD);
    tree_block_t a = decode_tree(ctx, starts[0], ends[0]), b = decode_tree(ctx, starts[1], ends[1]);
    uint32_t guarded = TREE_LOOP | (11u << 16) | (7u << RECORD_ROW);
    assert(a.flow == (TREE_LOOP | (2u << RECORD_TABLE)));
    assert(b.flow == (guarded | (12u << RECORD_TABLE) | (11u << 4)));
    assert(decode_tree(ctx, starts[2], ends[2]).flow == (guarded | (5u << RECORD_TABLE) | (12u << 4)));
    check_tree_loop_returns(routine, a, 0);
    check_tree_loop_returns(routine, b, copy);
    const struct { unsigned block, at; byte value; } bad[] = {
        {0, 0, 0x44}, {0, 3, 0xca}, {0, 5, 0xea}, /* narrow pointer, wrong row, clobbered table */
        {0, 12, 0x80}, {0, 13, 0xc0}, {0, 13, 0xe1}, {0, 14, 3}, /* AL, ADD, ECX, two bits */
        {0, 18, 0x83}, {0, 19, 0x84}, {0, 22, 1}, /* wrong base, test AL, forward edge */
        {1, 21, 0x34}, {1, 22, 0xa7}, {1, 25, 0xcb}, /* load ESI, alias R12, overwrite R11 */
        {2, 15, 0x40}, {2, 19, 4}, {2, 23, 0x40}, {2, 25, 0xff} /* narrow or displaced offset, bad ADD */
    };
    for (unsigned i = 0; i < sizeof(bad) / sizeof(bad[0]); ++i) {
        unsigned bno = bad[i].block;
        byte *at = starts[bno] + bad[i].at;
        byte saved = *at;
        *at = bad[i].value;
        assert(!decode_tree(ctx, starts[bno], ends[bno]).flow);
        *at = saved;
    }
}

static void check_path_deadlines(void *ctx, byte *routine) {
    uint32_t branch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
    uint32_t jump = ACT_TAG | ACT_NO_ADDRESS | 2;
    for (unsigned clock = 0; clock <= 1; ++clock) {
        activity_tables_t tables = {0};
        thread_data_t d = {.instructions = 4094, .activity.tables = &tables,
                           .locality = {.next = 4094, .phase = UINT32_C(0xc0000000)}};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        live_work_t page = {.ready = 1};
        live_work = clock ? &page : NULL;
        tls_callback(&d, (int)branch, 2, ENTRY_PC);
        assert(d.activity.pending == ENTRY_PC && d.activity.scan.active && !d.activity.probe.pc);
        assert(!page.instructions && d.instructions == 4096 && d.locality.next == 8446);
        uint32_t phase = d.locality.phase;
        /* Two arms, a shared direct jump, then a conditional latch.
         * Exercise all 128 permitted callbacks and only one target. */
        for (unsigned i = 0; i < 32; ++i) {
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)ACT_DIRECT_JUMP << 32;
            tls_callback(&d, (int)jump, 2, ENTRY_PC + (i % 2 ? 16 : 8));
            assert(d.activity.scan.active && live_room(&d) == -1);
            assert(page.instructions == clock * 4096 && !page.invalid);
            tls_callback(&d, (int)(jump | 1), 3, ENTRY_PC + 24);
            assert(d.activity.scan.active && live_room(&d) == -1);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)ACT_LATCH << 32;
            tls_callback(&d, (int)branch, 2, ENTRY_PC + 32);
            assert(d.activity.scan.active && live_room(&d) == -1);
            slots[RAW_TLS_BOUNDARY_COUNT] = 0;
            tls_callback(&d, (int)branch, 2, ENTRY_PC);
            assert(!!d.activity.scan.active == (i < 31));
        }
        assert(d.instructions == 4384 && d.published_instructions == 4096 * clock);
        assert(page.instructions == d.published_instructions && !page.invalid);
        assert(d.locality.phase == phase && d.locality.next == 8446);
        assert(live_room(&d) == (clock ? 3808 : 4062));
        assert(!d.activity.pending && !d.activity.probe.pc);
        assert(d.activity.sum.blocks == 1 && d.activity.sum.pressure_x128 == 64);
        assert(d.activity.paths.sites.head.pc == ENTRY_PC && d.activity.paths.at == 1);
        assert(d.activity.paths.regular && d.activity.paths.pressure == 398);
        /* A later regular target can use the estimate. Changing
         * either static word at a path member excludes that member. */
        d.locality.next = d.instructions;
        d.locality.phase = 1;
        tls_callback(&d, (int)branch, 2, ENTRY_PC);
        assert(d.activity.periodic_pending && !d.activity.scan.active);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)ACT_DIRECT_JUMP << 32;
        tls_callback(&d, (int)jump, 2, ENTRY_PC + 16);
        assert(d.activity.sum.blocks == 2 && d.activity.sum.pressure_x128 == 526);
        assert(d.activity.sum.changes == 1 && d.activity.sum.periodic_changes == 1);
        for (unsigned j = 0; j < 4; ++j) {
            if (j == 3)
                d.activity.paths.at = d.activity.sum.blocks - 512;
            unsigned word = ACT_DIRECT_JUMP | (j == 2 ? 2 : 0);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            d.locality.next = d.instructions;
            tls_callback(&d, (int)(jump | (j == 1)), 2 + (j == 1), ENTRY_PC + 16);
            assert(d.activity.sum.pressure_x128 == 526 + 398 + (j + 1) * 64 - (j ? 21 : 0));
        }
        d.activity.paths.at = d.activity.sum.blocks;
        d.activity.scan.active = d.activity.lookup_active = true;
        restoring = &d;
        if (clock)
            kernel_xfer(ctx, NULL);
        else
            code_replay(ctx, DR_DURANTE_REPLAY_ENTRY, NULL, ENTRY_PC);
        restoring = NULL;
        assert(!d.activity.paths.sites.head.pc && !d.activity.scan.active && !d.activity.lookup_active);
        assert(!d.replay_error && !page.invalid);
        live_work = NULL;
    }
}

/* Replay real flat entry tags. Both load orders have the same
 * operands at the successor, even when the scaled index is zero.
 * A lookup may span a longer path but can never fill a 129th slot. */
static void check_late_comparisons(byte *routine) {
    enum { LEFT, RIGHT, SINGLE, MEET_A, MEET_B, TABLE, SELF, QUIET, ONE_CHANGE, INFREQUENT, INTERRUPTED };
    node_probe_t probe = {.kind = NODE_LOOKUP, .n = PATH_VISITS};
    unsigned hops = PATH_VISITS - 1;
    probe.cycles = 8 * hops - hops / 2;
    assert(!lookup_overlap(&probe));
    --probe.cycles;
    assert(lookup_overlap(&probe));
    ++probe.flips;
    assert(!lookup_overlap(&probe));
    probe.flips = probe.cycles = 0;
    --probe.n;
    assert(!lookup_overlap(&probe));
    ++probe.n;
    probe.kind = NODE_COMPARE;
    assert(!lookup_overlap(&probe));
    uint32_t a = activity_address(OPND_CREATE_MEM32(DR_REG_RAX, 0));
    uint32_t b = activity_address(OPND_CREATE_MEM32(DR_REG_RCX, 0));
    node_history_t left = {0};
    unsigned moves = 0;
    for (unsigned mode = LEFT; mode <= INTERRUPTED; ++mode) {
        bool table = mode >= TABLE;
        uint32_t desc = ACT_TAG | ACT_BRANCH | 5u |
            (table ? a | (1u << ACT_INDIRECT) : mode == SINGLE ? ACT_NO_ADDRESS : a);
        uint32_t target = ACT_TARGET | 2u | ((ACT_TARGET_BIAS + 8u) << ACT_BASE);
        uint32_t word = table ? ACT_TABLE | LOCALITY_ORDER | b | 2u :
                               pack_reads(LOCALITY_COMPARE, target, b);
        activity_site_t site = {ENTRY_PC, desc, word};
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t, .locality.phase = 1u << 15};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *rax = (reg_t *)d.boundary_stack_top - 2;
        node_probe_t *q = &d.activity.node;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
        *rax = 0x9000;
        assert(boundary_reads(&d) == (table ? (word & ~ACT_FIRST_STREAM) | ACT_LOOKUP : target));
        tls_callback(&d, (int)desc, 5, ENTRY_PC);
        assert(q->left == (table ? NODE_LOOKUP_STEPS : NODE_STEPS));
        if (!table)
            assert(!d.activity.scan.split && !d.activity.base_desc);
        uint64_t next = d.locality.next;
        uint32_t phase = d.locality.phase;
        for (unsigned i = 0; i <= NODE_LOOKUP_STEPS && q->left; ++i) {
            unsigned path = mode == SELF ? 1 : mode == INFREQUENT ? 32 : table ? 4 : 2;
            unsigned j = i / path;
            uint64_t far = j == 30 || j == 32 ? 0 : (j & 1) * 1048576u + 128u * j * j;
            if (mode == QUIET || mode == ONE_CHANGE)
                far = ((119u * j) % 251) * 256u;
            uint64_t near = 0x60000000u + 4 * j;
            if (mode == INTERRUPTED && i == 45) {
                clear_pending_samples(&d);
                break;
            }
            bool head = i % path == 0;
            if (mode == MEET_A || mode == MEET_B) {
                /* Converge at the same address from opposite directions.
                 * Both the chosen address and the signed step must agree. */
                far = j % 5 == 1 ? 4096 : 4096 - 128;
                near = j % 5 ? far : 4096 + 128;
            }
            bool forward = mode == LEFT || mode == MEET_A;
            *rax = forward ? far : near;
            slots[RAW_TLS_SPILL_RCX] = forward ? near : far;
            if (head && mode != SELF)
                *rax = slots[RAW_TLS_SPILL_RCX] = 0;
            slots[RAW_TLS_BOUNDARY_COUNT] = head ? (uint64_t)word << 32 | desc : 0;
            unsigned edge = mode == QUIET ? 0 : mode == ONE_CHANGE ? j >= PATH_VISITS - 1 : j & 1;
            tls_callback(&d, head ? (int)desc : 2, head ? 5 : 2,
                         head ? ENTRY_PC : ENTRY_PC + 8 + edge * 8);
        }
        assert(!q->left && !q->pending);
        assert(d.locality.next == next && d.locality.phase == phase && d.activity.sum.blocks == 1);
        const node_history_t *r = recent_nodes(&d.activity, &site);
        if (mode >= INFREQUENT) {
            assert(!r);
            continue;
        }
        if (mode == QUIET || mode == ONE_CHANGE) {
            assert(q->n == (mode == QUIET ? PATH_VISITS : NODE_STEPS));
            assert(r && r->total == q->n - 4 && r->disordered && r->delay < 8);
            assert(r->overlap == (mode == QUIET));
            bool paid = false, periodic = false;
            unsigned cost = comparison_pressure(&d, &site, NODE_LOOKUP, 5, true, &paid, &periodic);
            assert((cost == 0) == (mode == QUIET) && !paid && !periodic);
            continue;
        }
        assert(q->n == (table ? NODE_STEPS : NODE_STEPS / 2));
        assert(r && r->total == (table ? NODE_STEPS - 4 : NODE_STEPS * 3 / 8));
        /* In SELF the next head is the successor. RAX advances four
         * bytes at every visit. The other table traces reset it. */
        assert(r->overlap == (mode == SELF));
        assert(r->service == (mode == SELF ? LOOKUP_STREAM : LOOKUP_SERIAL));
        if (mode == MEET_A || mode == MEET_B) {
            if (mode == MEET_A) {
                left = *r;
                moves = q->moves;
            } else {
                assert(q->moves == moves && r->disordered == left.disordered);
                assert(left.delay == r->delay && left.cold == r->cold && left.penalty == r->penalty);
            }
            continue;
        }
        assert(r->disordered && r->delay && r->cold < r->total && !r->regular);
        assert(r->scattered == (mode != SELF));
        if (mode == LEFT)
            left = *r;
        if (mode == RIGHT)
            assert(left.delay == r->delay && left.cold == r->cold && left.penalty == r->penalty);
    }
}

/* The table targets can move independently of the address of each key.
 * Give the successor a different key register so reading it one block
 * too late cannot confirm the stride. */
static void check_key_stream(byte *routine) {
    enum { FORWARD, CHANGING, BACKWARD, STALLED, STEP_CHANGED, LONG_STEP, SHORT_RANGE, WARM, INTERRUPTED };
    uint32_t a = activity_address(OPND_CREATE_MEM32(DR_REG_RAX, 0));
    uint32_t b = activity_address(OPND_CREATE_MEM32(DR_REG_RCX, 0));
    uint32_t desc = ACT_TAG | ACT_BRANCH | 5u | a | (1u << ACT_INDIRECT);
    uint32_t word = ACT_TABLE | LOCALITY_ORDER | b | 2u;
    activity_site_t site = {ENTRY_PC, desc, word};
    for (unsigned mode = FORWARD; mode <= INTERRUPTED; ++mode) {
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t, .locality.phase = 1u << 15};
        activity_state_t *s = &d.activity;
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *rax = (reg_t *)d.boundary_stack_top - 2;
        uint64_t stride = mode == STALLED ? 0 : mode == LONG_STEP ? 65 :
                          mode == BACKWARD ? 0 - (uint64_t)64 : 4;
        for (unsigned pass = 0; pass < 3; ++pass) {
            if (pass == 2)
                s->sum.blocks += CIRCUIT_GAP + 1;
            start_nodes(&d, &site, NODE_LOOKUP);
            for (unsigned i = 0; i < NODE_STEPS; ++i) {
                *rax = 0x20000000u + (pass << 22) + i * stride + (mode == STEP_CHANGED && i == 9);
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
                trace_nodes(&d, site.pc, desc);
                *rax = i & 1;
                slots[RAW_TLS_BOUNDARY_COUNT] = 0;
                slots[RAW_TLS_SPILL_RCX] = mode == WARM ? 4 * i : (i & 1) * ((mode == SHORT_RANGE ? 2u : 16u) << 20) +
                                                128 * i * i;
                if (mode == INTERRUPTED && i == 7) {
                    clear_pending_samples(&d);
                    break;
                }
                trace_nodes(&d, ENTRY_PC + 8 + ((mode == WARM || mode == CHANGING) && (i & 1)) * 8, 0);
            }
            const node_history_t *r = recent_nodes(s, &site);
            if (mode == INTERRUPTED) {
                assert(!r && !s->node.left && !s->node.pending);
                continue;
            }
            assert(r && !s->node.left && !s->node.pending);
            bool ordered = mode <= BACKWARD || mode == SHORT_RANGE || mode == WARM;
            bool wide = pass == 1 && mode <= CHANGING;
            lookup_service_t expected = mode == CHANGING ? LOOKUP_WIDE_BRANCH : LOOKUP_WIDE;
            assert(r->service == (wide ? expected : ordered ? LOOKUP_STREAM : LOOKUP_SERIAL));
            bool paid = false, periodic = false;
            d.locality.phase = 0;
            unsigned cost = comparison_pressure(&d, &site, NODE_LOOKUP, 5, false, &paid, &periodic);
            assert(s->lookup_service == r->service);
            assert((cost == 0) == (ordered && mode != WARM && mode != CHANGING));
            if (mode == WARM)
                assert(paid && !periodic && !r->disordered);
            activity_site_t other = site;
            other.word ^= 1u << ACT_BASE;
            assert(!comparison_pressure(&d, &other, NODE_LOOKUP, 5, false, &paid, &periodic));
            assert(s->lookup_service == LOOKUP_SERIAL);
            d.locality.phase = 1u << 15;
        }
        s->lookup_service = LOOKUP_WIDE;
        clear_pending_samples(&d);
        assert(!recent_nodes(s, &site) && s->lookup_service == LOOKUP_SERIAL);
    }
}

/* A variable circuit may contain the same two-read comparison.
 * Its changed successor must not spend the trace's branch twice. */
static void check_comparison_cost(byte *routine) {
    enum { UNKNOWN, VARIABLE, REGULAR, STALE, HOT, SATURATED };
    const unsigned n = 8;
    for (unsigned table = 0; table < 2; ++table) {
        uint32_t desc = ACT_TAG | ACT_BRANCH | n | (table ?
            ((1u << ACT_INDIRECT) | (STREAM_NULL << ACT_INDEX)) : ACT_NO_ADDRESS);
        unsigned off = (ACT_TARGET_BIAS + 32) << ACT_BASE;
        uint32_t word = table ? ACT_TABLE | LOCALITY_ORDER | 2u |
                        (1u << ACT_BASE) | (STREAM_NULL << ACT_INDEX) :
                        LOCALITY_COMPARE | off | 1u | (STREAM_NULL << 4);
        unsigned base = 0;
        for (unsigned mode = UNKNOWN; mode <= SATURATED; ++mode) {
            activity_tables_t t = {0};
            thread_data_t d = {.activity.tables = &t, .locality.phase = 1};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            ((reg_t *)d.boundary_stack_top)[-2] = 4096;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
            uint32_t plain = (word & ~ACT_FIRST_STREAM) | ACT_LOOKUP;
            assert(boundary_reads(&d) == (table ? plain : ACT_TARGET | off | 2u));
            activity_state_t *s = &d.activity;
            unsigned i = branch_slot(ENTRY_PC);
            t.records[i % EXIT_SLOTS] = (node_history_t){.site = {ENTRY_PC, desc, word},
                .regular = mode == HOT, .disordered = true, .scattered = true,
                .cold = mode == HOT ? 0 : 16, .total = mode == UNKNOWN ? 0 : 16,
                .penalty = mode == HOT ? 0 : 128, .delay = mode == SATURATED ? 1024 : 8};
            t.history[i].from = ENTRY_PC;
            t.history[i].to = ENTRY_PC + 4;
            s->candidate = (activity_site_t){ENTRY_PC, desc, table ? plain : 2};
            if (mode == VARIABLE) {
                s->variable_fragment = true;
                t.member[i] = 1;
                t.circuit[0] = s->candidate;
            }
            if (mode == REGULAR || mode == STALE) {
                s->regular_branch = true;
                if (mode == STALE)
                    s->sum.blocks = t.records[i % EXIT_SLOTS].at = CIRCUIT_GAP + 1;
            }
            observe_activity(&d, desc, ENTRY_PC, true, n);
            unsigned paid = s->sum.pressure_x128 + s->successor_pressure;
            if (mode == UNKNOWN)
                base = paid;
            unsigned wait = mode == HOT ? (table ? 0 : 4) : table ? 16 : 12;
            unsigned branch = mode == REGULAR || mode == HOT ? 0 : 8;
            unsigned expected = base + (128 * 4 * (wait + branch) + n / 2) / n;
            if (mode == SATURATED)
                assert(paid == PRESSURE_LIMIT);
            else if (mode != UNKNOWN)
                assert(paid == expected);
            if (!table) {
                assert(!s->successor_pressure);
                slots[RAW_TLS_BOUNDARY_COUNT] = 0;
                observe_activity(&d, 0, ENTRY_PC + 32, false, 3);
                assert(s->sum.changes == 1 && s->sum.pressure_x128 == paid);
            }
        }
    }
}

/* Keep a packed index live across immediate shifts only. Use the
 * descriptor produced for a real block, including its exit word. */
static void check_shifted_indices(void *ctx) {
    enum { LEFT, RIGHT, SIGNED, WRAPPED, VARIABLE, OVERWRITTEN, PARTIAL };
    for (unsigned mode = LEFT; mode <= PARTIAL; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t ecx = opnd_create_reg(DR_REG_ECX);
        opnd_t eax = opnd_create_reg(DR_REG_EAX);
        opnd_t key = OPND_CREATE_MEM32(DR_REG_RDX, 0);
        opnd_t cell = opnd_create_base_disp(DR_REG_RBX, DR_REG_RAX, 4, 0, OPSZ_4);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, ecx, key));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, ecx));
        opnd_t amount = mode == VARIABLE ? opnd_create_reg(DR_REG_CL) :
                        OPND_CREATE_INT8(mode == WRAPPED ? 32 : 1);
        opnd_t dst = mode == PARTIAL ? opnd_create_reg(DR_REG_AX) : eax;
        instrlist_append(bb, mode == LEFT ? INSTR_CREATE_shl(ctx, dst, amount) :
                             mode == SIGNED ? INSTR_CREATE_sar(ctx, dst, amount) :
                                              INSTR_CREATE_shr(ctx, dst, amount));
        if (mode == OVERWRITTEN)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, opnd_create_reg(DR_REG_ESI)));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, opnd_create_reg(DR_REG_EDI), cell));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jnb, opnd_create_pc(ENTRY_PC + 32)));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, 5 + (mode == OVERWRITTEN), ENTRY_PC, true, &word);
        bool indirect = mode <= WRAPPED;
        assert(((desc >> ACT_INDIRECT) & 3) == (unsigned)indirect);
        if (indirect) {
            assert((desc & ACT_ADDRESS_MASK) == activity_address(key));
            assert(word == (ACT_TABLE | ACT_LOOKUP | activity_address(cell) | 2));
        }
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* The register for the final comparison is available at the next
 * boundary. Do not mistake a shared base or an unrelated load for it. */
static void check_split_comparisons(void *ctx) {
    enum { FORWARD, BACKWARD, REVERSE, WIDE, REUSED, INDIRECT, STACK, ALIAS,
           CLOBBER, OTHER, NARROW, GAP, NO_FLAGS, FIRST_STACK };
    for (unsigned mode = FORWARD; mode <= FIRST_STACK; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_size_t width = mode == WIDE ? OPSZ_8 : mode == NARROW ? OPSZ_2 : OPSZ_4;
        opnd_t value = opnd_create_reg(reg_resize_to_opsz(DR_REG_RDX, width));
        opnd_t first = opnd_create_base_disp(mode == FIRST_STACK ? DR_REG_RSP :
                                             mode == REUSED ? DR_REG_RDX : DR_REG_RCX,
                                             DR_REG_NULL, 0, 0, width);
        opnd_t second = mode == ALIAS ? first :
            opnd_create_base_disp(mode == STACK ? DR_REG_RSP : mode == CLOBBER ? DR_REG_RDX :
                                  DR_REG_RAX, mode == INDIRECT ? DR_REG_R11 : DR_REG_NULL,
                                  mode == INDIRECT ? 8 : 0, 28, width);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, value, first));
        if (mode == GAP)
            instrlist_append(bb, INSTR_CREATE_nop(ctx));
        if (mode == OTHER)
            value = opnd_create_reg(DR_REG_ESI);
        instrlist_append(bb, mode == REVERSE ? INSTR_CREATE_cmp(ctx, second, value) :
                                              INSTR_CREATE_cmp(ctx, value, second));
        opnd_t target = opnd_create_pc(ENTRY_PC + 8);
        instrlist_append(bb, mode == NO_FLAGS ? INSTR_CREATE_jecxz(ctx, target) :
                                                INSTR_CREATE_jcc(ctx, OP_jne, target));
        uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 5;
        unsigned delta = mode == BACKWARD ? ACT_TARGET_BIAS - 8 : ACT_TARGET_BIAS + 8;
        uint32_t word = ACT_TARGET | (delta << ACT_BASE) | 2u;
        uint32_t marked = split_addresses(bb, &desc, word);
        if (mode <= INDIRECT) {
            assert(packed_reads(desc, marked) == LOCALITY_COMPARE);
            assert(!packed_reads(desc | (1u << ACT_DIV), marked));
            assert(other_address(marked) == activity_address(second));
            assert((desc & ACT_ADDRESS_MASK) ==
                   (mode == REUSED ? ACT_NO_ADDRESS : activity_address(first)));
            assert(split_address(desc, marked) == ACT_NO_ADDRESS);
            assert((marked & ACT_ADDRESS_MASK) == (word & ACT_ADDRESS_MASK));
            assert(split_address(desc | (1u << ACT_DIV), marked) == ACT_NO_ADDRESS);
        } else {
            assert(marked == word);
        }
        assert(split_addresses(bb, &desc, word - 1) == word - 1);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_split_strides(void *ctx, byte *routine) {
    uint32_t first = activity_address(OPND_CREATE_MEM32(DR_REG_RCX, 0));
    uint32_t other = activity_address(OPND_CREATE_MEM32(DR_REG_RAX, 0));
    uint32_t head = ACT_TAG | ACT_BRANCH | first | 5;
    uint32_t code = ACT_TARGET | ((ACT_TARGET_BIAS - 8u) << ACT_BASE) | 2u;
    uint32_t leg = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
    uint32_t marked = 0;
    /* The second address must use the register values at entry.
     * Try all scales and both entry and clobbered forms. */
    for (int j = 0; j < 8; ++j) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t a = OPND_CREATE_MEM32(DR_REG_RCX, 0);
        opnd_t b = j == 0 ? OPND_CREATE_MEM32(DR_REG_RAX, 0) :
            opnd_create_base_disp(j == 5 ? DR_REG_RDX : j == 6 ? DR_REG_RSP : DR_REG_RAX,
                                  DR_REG_R11, 1 << ((j - 1) % 4), 24, OPSZ_4);
        opnd_t edx = opnd_create_reg(DR_REG_EDX);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx, a));
        instrlist_append(bb, INSTR_CREATE_imul(ctx, edx, j == 7 ? a : b));
        instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_RCX)));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, edx, opnd_create_reg(DR_REG_ESI)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC - 8)));
        uint32_t saved = split_addresses(bb, &head, code);
        if (j < 5) {
            assert(split_address(head, saved) == activity_address(b));
            assert((saved & ACT_ADDRESS_MASK) == (code & ACT_ADDRESS_MASK));
            assert(split_address(head | (1u << ACT_DIV), saved) == ACT_NO_ADDRESS);
        } else {
            assert(saved == code);
        }
        assert(split_addresses(bb, &head, code - 1) == code - 1);
        assert(split_addresses(bb, &head, code + (16u << ACT_BASE)) == code + (16u << ACT_BASE));
        if (!j)
            marked = saved;
        instrlist_clear_and_destroy(ctx, bb);
    }
    assert(split_address(head, marked) == other);
    enum { FORWARD, REVERSE, BOTH, DENSE, VARIED, TAIL, DIFFERENT_PC, MISSED, EARLY };
    for (int mode = FORWARD; mode <= EARLY; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 16};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *rax = (reg_t *)d.boundary_stack_top - 2;
        *rax = 65536;
        slots[RAW_TLS_SPILL_RCX] = 131072;
        slots[RAW_TLS_BOUNDARY_COUNT] = ((uint64_t)marked << 32) | head;
        assert(boundary_reads(&d) == code);
        activity_state_t *s = &d.activity;
        observe_activity(&d, head, ENTRY_PC, true, 2);
        assert(s->scan.active && s->scan.split == marked);
        for (int i = 0; i < PATH_VISITS - (mode == EARLY); ++i) {
            slots[RAW_TLS_BOUNDARY_COUNT] = leg;
            follow_path(&d, ENTRY_PC - (mode == DIFFERENT_PC ? 10 : 8), leg);
            if (!s->scan.active)
                break;
            *rax += mode == REVERSE ? -256 : mode == DENSE ? 32 : 256;
            slots[RAW_TLS_SPILL_RCX] += mode == BOTH ? 128 : 4;
            if (mode == VARIED && i + 1 == PATH_VISITS)
                ++*rax;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(mode == TAIL && i == 27 ? code : marked) << 32 | head;
            follow_path(&d, ENTRY_PC, head + (mode == MISSED && i == 23));
            if (!s->scan.active)
                break;
        }
        const unsigned span = 16 * (128 - 32);
        const unsigned extra = span + (256 - 32) / 2 + (mode == BOTH ? span + 48 : 0);
        assert(s->scan.active == (mode == EARLY));
        assert(s->paths.pressure == (mode <= BOTH ? (extra + 3) / 7 : 0));
        assert(!s->paths.paired_reads && s->paths.regular == (mode <= BOTH));
    }
}

/* In a partially unrolled scan both routes can end in the same
 * longer conditional. The extra arm is a jump with no memory access. */
static void check_shared_read_latch(byte *routine) {
    enum { MIXED, REGULAR, REVERSED, BAD_INDEX, REPLACED, NO_COMMON, SIDE, READ,
           EXIT, WIDE, LOST, DIFFERENT, EARLY };
    uint32_t code = ACT_TWO_READS | 2u | (STREAM_NULL << ACT_INDEX);
    uint32_t head = ACT_TAG | ACT_BRANCH | (STREAM_NULL << ACT_INDEX) | (1u << ACT_BASE) | 4u;
    uint32_t jump = ACT_TAG | ACT_NO_ADDRESS | 7u;
    uint32_t latch = ACT_TAG | ACT_BRANCH | (STREAM_NULL << ACT_INDEX) | 14u;
    for (int mode = MIXED; mode <= EARLY; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 16};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *rax = (reg_t *)d.boundary_stack_top - 2;
        *rax = 32768;
        slots[RAW_TLS_SPILL_RCX] = 65536;
        activity_state_t *s = &d.activity;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)code << 32 | head;
        observe_activity(&d, head, ENTRY_PC, true, 4);
        assert(s->scan.active);
        int step = mode == REVERSED ? -8 : 8;
        for (unsigned i = 0; i < PATH_VISITS - (mode == EARLY) && s->scan.active; ++i) {
            bool taken = mode == REGULAR ? i & 1 : (UINT32_C(0x2936b271) >> i) & 1;
            if (taken) {
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_BACK_JUMP | (mode == READ)) << 32 | jump;
                follow_path(&d, ENTRY_PC + 16, jump);
                if (!s->scan.active)
                    break;
            }
            *rax += mode == REPLACED;
            uint32_t tail = latch + ((mode == BAD_INDEX ? 2u : 0) << ACT_BASE) +
                            (mode == WIDE ? 10 : mode == DIFFERENT && i == 27);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(mode == LOST ? 1 : 2) << 32 | tail;
            follow_path(&d, ENTRY_PC - (mode == NO_COMMON && taken ? 40 : 48), tail);
            if (!s->scan.active)
                break;
            if (mode == SIDE && taken) {
                follow_path(&d, ENTRY_PC - 16, tail);
                break;
            }
            *rax += step - (mode == REPLACED);
            slots[RAW_TLS_SPILL_RCX] += step;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)code << 32 | head;
            follow_path(&d, ENTRY_PC + (mode == EXIT && i == 24), head);
        }
        assert((s->paths.sites.head.pc == ENTRY_PC) == (mode <= REVERSED));
        assert(s->paths.regular == (mode == REGULAR));
        assert((s->paths.pressure != 0) == (mode == MIXED || mode == REVERSED));
        if (mode <= REVERSED) {
            uint64_t before = s->sum.pressure_x128;
            slots[RAW_TLS_BOUNDARY_COUNT] = (UINT64_C(2) << 32) | latch;
            s->pending = NULL;
            observe_activity(&d, latch, ENTRY_PC - 48, true, 14);
            assert(s->sum.pressure_x128 - before == (5 * 128 + 7) / 14 + s->paths.pressure);
        }
    }
}

static void check_comparison_streams(byte *routine) {
    enum { ASC, DESC, PERIODIC, STATIC, WIDE, DIVERGE, LAST_CHANGE, OTHER, DIV, STOP };
    uint32_t code = ACT_TWO_READS | 2u | (STREAM_NULL << ACT_INDEX);
    for (unsigned mode = ASC; mode <= STOP; ++mode) {
        uint32_t head = ACT_TAG | ACT_BRANCH | (STREAM_NULL << ACT_INDEX) |
                        (1u << ACT_BASE) | 4u | ((mode == DIV) << ACT_DIV);
        uint32_t latch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 4u;
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 16};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *rax = (reg_t *)d.boundary_stack_top - 2;
        *rax = 4096;
        slots[RAW_TLS_SPILL_RCX] = 65536;
        activity_state_t *s = &d.activity;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)code << 32;
        observe_activity(&d, head, ENTRY_PC, true, 1);
        if (mode == DIV) {
            assert(!s->scan.active);
            continue;
        }
        assert(s->scan.active && s->exit_word == code);
        int step = mode == DESC ? -4 : mode == WIDE ? 9 : mode == STATIC ? 0 : 4;
        for (unsigned i = 0; i < PATH_VISITS - (mode == STOP) && s->scan.active; ++i) {
            bool taken = mode == PERIODIC ? i & 1 : (UINT32_C(0x2936b271) >> i) & 1;
            slots[RAW_TLS_BOUNDARY_COUNT] = 0;
            follow_path(&d, ENTRY_PC + (taken ? 48 : 16), latch + (mode == OTHER && i == 24));
            if (!s->scan.active)
                break;
            *rax += step;
            slots[RAW_TLS_SPILL_RCX] += (mode == DIVERGE ? -step : step) +
                                        (mode == LAST_CHANGE && i == PATH_VISITS - 1);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)code << 32;
            follow_path(&d, ENTRY_PC, head);
        }
        assert(s->scan.active == (mode == STOP));
        assert((s->paths.sites.head.pc == ENTRY_PC) == (mode <= PERIODIC));
        assert((s->paths.pressure > 0) == (mode <= DESC));
        assert(!s->paths.paired_reads && s->paths.regular == (mode == PERIODIC));
    }
}

static void check_split_reads(byte *routine) {
    enum { FORWARD, REVERSE, SAME, AFTER_STORE, TOO_WIDE, OTHER_WAY, STOPPED,
           FINAL_CHANGE, DIFFERENT_PC, TAKEN, SHORT };
    uint32_t latch = ACT_TAG | ACT_BRANCH | (STREAM_NULL << ACT_INDEX) | 8;
    uint32_t head = (latch & ~255u) | 3 | (1u << ACT_BASE);
    uint32_t word = ACT_FORWARD | (32u << ACT_BASE) | 1;
    for (int mode = FORWARD; mode <= SHORT; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        activity_state_t *s = &d.activity;
        start_path(&s->scan, ENTRY_PC, head, word);
        reg_t *rax = (reg_t *)d.boundary_stack_top - 2;
        int step = mode == REVERSE ? -4 : mode == TOO_WIDE ? 9 : 8;
        for (int i = 0; i < PATH_VISITS - (mode == SHORT) && s->scan.active; ++i) {
            *rax = 4096 + (mode == STOPPED ? 0 : i * step);
            slots[RAW_TLS_BOUNDARY_COUNT] = UINT64_C(1) << 32;
            follow_path(&d, ENTRY_PC + (mode == TAKEN ? 32 : mode == DIFFERENT_PC && i == 29 ? 16 : 8), latch);
            if (!s->scan.active)
                break;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            unsigned start = mode == SAME ? 4096 : mode == AFTER_STORE ? 4096 - step : 65536;
            slots[RAW_TLS_SPILL_RCX] = start + (i + 1) * (mode == OTHER_WAY ? -step : step) +
                                       (mode == FINAL_CHANGE && i == PATH_VISITS - 1);
            follow_path(&d, ENTRY_PC, head);
        }
        bool pair = mode == FORWARD || mode == REVERSE;
        assert(s->paths.paired_reads == pair);
        assert(s->scan.active == (mode == SHORT));
        if (!pair)
            continue;
        /* Only the matching latch overlaps a read. Preserve its
         * address count and entry pressure, then expire the result. */
        s->sum.blocks = 511;
        slots[RAW_TLS_BOUNDARY_COUNT] = UINT64_C(1) << 32;
        for (unsigned i = 0; i < 2; ++i) {
            d.locality.next = d.instructions;
            d.locality.phase = 1;
            tls_callback(&d, (int)latch, 8, ENTRY_PC + 8);
            tls_callback(&d, 3, 3, ENTRY_PC);
            assert(s->sum.pressure_x128 == 16 + 48 * i);
            assert(s->sum.addresses == i + 1);
        }
    }
}

static void check_jump_pairs(void *ctx, byte *routine) {
    uint32_t head = 0, word = 0, latch = 0, jump = 0;
    enum { FORWARD, CURVED, MINIMUM, MAXIMUM, SELF, INDIRECT, LONG, META, UNDER, OVER, FAR };
    for (unsigned mode = FORWARD; mode <= FAR; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t eax = opnd_create_reg(DR_REG_EAX);
        opnd_t edx = opnd_create_reg(DR_REG_EDX);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, OPND_CREATE_MEM32(DR_REG_RBX, 0)));
        reg_id_t src = mode == INDIRECT ? DR_REG_RAX : DR_REG_RDI;
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx, OPND_CREATE_MEM32(src, 0)));
        int n = 3;
        if (mode == LONG)
            for (; n < ACT_BRANCH_WINDOW; ++n)
                instrlist_append(bb, INSTR_CREATE_nop(ctx));
        if (mode == META)
            instrlist_meta_append(bb, INSTR_CREATE_label(ctx));
        app_pc dest = mode == SELF ? ENTRY_PC : mode == CURVED ? ENTRY_PC - 16 :
                      mode == MINIMUM ? ENTRY_PC - 512 : mode == MAXIMUM ? ENTRY_PC + 511 :
                      mode == UNDER ? ENTRY_PC - 513 : mode == OVER ? ENTRY_PC + 512 :
                      mode == FAR ? ENTRY_PC + 1024 : ENTRY_PC + 32;
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(dest)));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        uint32_t code;
        uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &code);
        bool enc = (code & ~ACT_ADDRESS_MASK) == (ACT_TARGET | 2u);
        assert(enc == (mode <= MAXIMUM));
        if (enc)
            assert((code >> ACT_BASE) == (ptr_uint_t)dest - (ptr_uint_t)ENTRY_PC + 512);
        if (mode == CURVED)
            assert(code >> ACT_BASE == 512 - 16);
        if (mode == FORWARD) {
            head = desc;
            word = code;
            assert(word >> ACT_BASE == 512 + 32);
        }
        activity_tag(ctx, bb, n, ENTRY_PC, false, &code);
        assert(code == 2);
        instrlist_clear_and_destroy(ctx, bb);
    }
    for (int mode = 0; mode < 4; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        if (mode == 3)
            instrlist_meta_append(bb, INSTR_CREATE_label(ctx));
        opnd_t target = opnd_create_pc(mode == 2 ? NULL : mode == 1 ? ENTRY_PC + 32 : ENTRY_PC);
        instrlist_append(bb, INSTR_CREATE_jmp(ctx, target));
        uint32_t code;
        uint32_t desc = activity_tag(ctx, bb, 1, ENTRY_PC + 32, true, &code);
        assert(code == (mode == 0 ? ACT_BACK_JUMP : 0));
        if (!mode) {
            latch = desc;
            jump = code;
        }
        instrlist_clear_and_destroy(ctx, bb);
    }
    assert(path_reads(ACT_TARGET_STORE, head) == ACT_LOOP_STORE);
    assert(path_reads(ACT_TARGET | (511u << ACT_BASE), head) == 0);
    assert(path_reads(ACT_TARGET | 1, head) == 1);
    assert(path_reads(ACT_TARGET | 65, head) == (ACT_TARGET | 65));
    assert(path_reads(word, head | (1u << ACT_DIV)) == word);
    assert(path_reads(word, head & ~ACT_BRANCH) == word);
    assert(path_reads(word, head - 3 + ACT_BRANCH_WINDOW) == word);
    assert(!direct_jump(ACT_CALL) && !direct_jump(ACT_RETURN) && !direct_jump(ACT_LATCH));
    enum { TAKEN, FALL, MISSING, CONDITIONAL, EXTRA, CHANGED, RETARGET, SECOND_ARM, SHORT };
    for (unsigned mode = TAKEN; mode <= SHORT; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        activity_state_t *s = &d.activity;
        d.locality.phase = 16;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        observe_activity(&d, head, ENTRY_PC, true, 3);
        assert(s->sum.pressure_x128 == 213 && s->scan.active);
        for (unsigned i = 0; i < PATH_VISITS - (mode == SHORT); ++i) {
            slots[RAW_TLS_BOUNDARY_COUNT] = mode == MISSING ? 0 : (uint64_t)jump << 32;
            bool fall = mode == FALL;
            uint32_t desc = mode == CONDITIONAL ? latch | ACT_BRANCH : latch;
            follow_path(&d, ENTRY_PC + (fall || (mode == SECOND_ARM && i) ? 8 : 32), desc);
            if (mode == EXTRA)
                follow_path(&d, ENTRY_PC + 48, latch);
            if (!s->scan.active)
                break;
            uint32_t current = word ^ ((mode == RETARGET && i == 2) ? (1u << ACT_BASE) : 0);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)current << 32;
            follow_path(&d, ENTRY_PC, head + (mode == CHANGED && i + 1 == PATH_VISITS));
        }
        if (mode == TAKEN || mode == FALL) {
            unsigned transfers = mode == TAKEN ? 2 : 1;
            assert(s->paths.regular);
            assert(s->paths.pressure == (transfers * ACT_TRANSFER_X4 - 4) * 128 / 4);
            assert(s->paths.sites.head.pc == ENTRY_PC);
        } else
            assert(!s->paths.sites.head.pc);
    }
}

/* Same read and two conditional latches. A predictable taken forward
 * branch adds one transfer. A random sequence must not earn the period
 * discount even if older scans of that site repeated many fragments. */
/* Ordinary unit costs leave the separate latency-bound version intact. */
static void check_arithmetic_units(void *ctx) {
    opnd_t x = opnd_create_reg(DR_REG_XMM0), y = opnd_create_reg(DR_REG_XMM1);
    instr_t *cases[] = {
        INSTR_CREATE_divss(ctx, x, y), INSTR_CREATE_divsd(ctx, x, y),
        INSTR_CREATE_sqrtsd(ctx, x, y), INSTR_CREATE_mulsd(ctx, x, y),
        INSTR_CREATE_divpd(ctx, x, y), INSTR_CREATE_sqrtpd(ctx, x, y),
        INSTR_CREATE_vsqrtss(ctx, x, y, x), INSTR_CREATE_vdivps(ctx, x, x, y),
        INSTR_CREATE_vdivsd(ctx, x, x, y), INSTR_CREATE_vaddss(ctx, x, y, x),
    };
    int cost[] = {10, 13, 20, 3, 13, 20, 14, 10, 13, 3};
    for (unsigned i = 0; i < sizeof(cases) / sizeof(*cases); ++i) {
        int old = i < 3 ? 14 : i == 3 ? 4 : instr_is_floating(cases[i]) ? 4 : 1;
        assert(durante_latency_cycles(cases[i], false) == old);
        assert(durante_latency_cycles(cases[i], true) == cost[i]);
        instr_destroy(ctx, cases[i]);
    }

    instrlist_t *bb = instrlist_create(ctx);
    enum { CARRIED, INDEPENDENT, INTEGER, ADDRESS, SHORT, LONG };
    for (unsigned mode = CARRIED; mode <= LONG; ++mode) {
        unsigned n = mode == SHORT ? 1 : mode == LONG ? 24 : 4;
        for (unsigned i = 0; i < n; ++i)
            instrlist_append(bb, INSTR_CREATE_sqrtpd(ctx, x, mode == INDEPENDENT ? y : x));
        if (mode == INTEGER)
            instrlist_append(bb, INSTR_CREATE_div_4(ctx, opnd_create_reg(DR_REG_EBX)));
        if (mode == ADDRESS)
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_EDX),
                                                     OPND_CREATE_MEM32(DR_REG_RDI, 0)));
        unsigned count = mode == LONG ? 32 : 12;
        for (unsigned i = n + (mode == ADDRESS || mode == INTEGER); i < count - 2; ++i)
            instrlist_append(bb, INSTR_CREATE_nop(ctx));
        instrlist_append(bb, INSTR_CREATE_dec(ctx, opnd_create_reg(DR_REG_ECX)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, count, ENTRY_PC, true, &word);
        assert(((desc >> ACT_DIV) & 3) == (mode == INTEGER));
        assert(((desc >> ACT_EXCESS) & 127) == (mode == SHORT ? 68u : 127u));
        if (mode == INTEGER || mode == ADDRESS || mode == SHORT) {
            assert((word & ~ACT_ADDRESS_MASK) != ACT_LONG_COST);
            if (mode == ADDRESS)
                assert((word & 255) == 1);
        } else {
            /* Four consecutive results, four independent issues or
             * a recurrence longer than the ten available bits. */
            unsigned tail = mode == CARRIED ? 181 : mode == INDEPENDENT ? 5 : ACT_COST_LIMIT;
            assert(word == (ACT_LONG_COST | (tail << ACT_BASE)));
        }
        instrlist_clear(ctx, bb);
    }
    /* A short leaf can issue a square root without any self-edge.
     * Charge the issue interval above ordinary work once and preserve
     * the implicit stack read of RET. */
    instrlist_append(bb, INSTR_CREATE_sqrtsd(ctx, x, x));
    instrlist_append(bb, INSTR_CREATE_ret(ctx));
    uint32_t word;
    uint32_t desc = activity_tag(ctx, bb, 2, ENTRY_PC, true, &word);
    assert(desc == (ACT_TAG | ACT_NO_ADDRESS | 2));
    assert(word == (ACT_COMPUTE | (ACT_COST_LIMIT << ACT_BASE) | 1u));
    instrlist_clear_and_destroy(ctx, bb);
}

static void check_conditional_destinations(void *ctx) {
    instrlist_t *bb = instrlist_create(ctx);
    /* DR lists only the selected source. A false predicate keeps
     * the old destination, including a value from the last pass. */
    for (int i = 0; i <= 4; ++i) {
        opnd_t dst = opnd_create_reg(i == 3 ? DR_REG_AX : DR_REG_EAX);
        opnd_t src = opnd_create_reg(i == 3 ? DR_REG_DX : DR_REG_EDX);
        instrlist_append(bb, INSTR_CREATE_cmovcc(ctx, i == 2 ? OP_cmovnle : OP_cmovo, dst, src));
        uint32_t ready[DURANTE_LATENCY_SLOTS] = {0};
        durante_gpr_bytes_t bytes[DR_REG_R15 - DR_REG_RAX + 1] = {0};
        ready[DR_REG_RAX] = 20;
        ready[DR_REG_RDX] = i == 2 ? 32 : 4;
        ready[DURANTE_LATENCY_FLAGS_SLOT] = i == 1 ? 24 : 2;
        bytes[0].high = 26;
        unsigned cost = durante_latency_pass(bb, ready, i != 4, false, i == 3 ? bytes : NULL);
        assert(cost == (i == 0 ? 21u : i == 1 ? 25u : i == 2 ? 33u : i == 3 ? 27u : 5u));
        instrlist_clear(ctx, bb);
    }
    for (int i = 0; i < 4; ++i) {
        instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_EAX)));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, opnd_create_reg(DR_REG_EDX), opnd_create_reg(DR_REG_ECX)));
        instrlist_append(bb, INSTR_CREATE_cmovcc(ctx, OP_cmovb, opnd_create_reg(DR_REG_EAX),
                                                opnd_create_reg(DR_REG_EBX)));
    }
    assert(durante_self_loop_bound_x16(ctx, bb, 48, true, NULL) == 8 * 16);
    assert(durante_self_loop_bound_x16(ctx, bb, 48, false, NULL) == 48);
    instrlist_clear_and_destroy(ctx, bb);
}

/* Exercise both orders and both stride directions with real saved
 * registers. Renew the estimate only after a completed stream. */
static void check_overlap_direction(byte *routine, uint32_t desc, uint32_t word, unsigned expected) {
    enum { NEAR, EDGE, AT_LIMIT, AHEAD, EXPIRED, DIFFERENT, TOO_WIDE, SAME };
    unsigned count = desc & 255;
    for (unsigned reverse = 0; reverse < 2; ++reverse) {
        for (unsigned mode = NEAR; mode <= SAME; ++mode) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables, .instructions = count};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            reg_t *stack = (reg_t *)d.boundary_stack_top;
            int delta = mode == EDGE ? 32764 : mode == AT_LIMIT ? 32768 :
                        mode == AHEAD ? -64 : mode == SAME ? 0 : 64;
            if (reverse)
                delta = -delta;
            int direction = reverse ? -1 : 1;
            stack[-7] = 0x20000; /* R8, first source */
            stack[-5] = stack[-7] + (word & ACT_FIRST_UPDATE ? -delta : delta); /* RSI */
            stack[-2] = 0; /* RAX, common offset */
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
            observe_activity(&d, desc, ENTRY_PC, true, count);
            assert(d.activity.sum.excess_x4 == expected);
            stack[-2] += direction * (mode == TOO_WIDE ? 16 : 4);
            if (mode == DIFFERENT)
                stack[-7] += direction * 4;
            observe_activity(&d, desc, ENTRY_PC, false, count);
            d.activity.sum.blocks += mode == EXPIRED ? 8 : 7;
            unsigned before = d.activity.sum.pressure_x128;
            observe_activity(&d, desc, ENTRY_PC, true, count);
            bool reuse = mode == NEAR || mode == EDGE || mode == SAME;
            unsigned cost = reuse ? 3 : 5 + expected;
            assert(d.activity.sum.pressure_x128 - before == (128 * cost + count / 2) / count);
            assert(d.activity.sum.excess_x4 == (reuse ? expected : 2 * expected));
        }
    }
}

/* A scalar selection still occupies execution resources when it
 * feeds a write. A store alone, a second store or a side exit does
 * not qualify. Exercise co-directional reads and reverse strides. */
static void check_select_store(void *ctx, byte *routine) {
    enum { MINIMUM, MAXIMUM, REVERSE, CARRY, FIRST, ADVANCE, GAP, UNRELATED, COPY, MULTIPLE, FORWARD };
    for (unsigned mode = MINIMUM; mode <= FORWARD; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t edx = opnd_create_reg(DR_REG_EDX), ecx = opnd_create_reg(DR_REG_ECX);
        opnd_t rax = opnd_create_reg(DR_REG_RAX);
        opnd_t a = opnd_create_base_disp(DR_REG_R8, DR_REG_RAX, 1, 0, OPSZ_4);
        opnd_t b = opnd_create_base_disp(DR_REG_RSI, DR_REG_RAX, 1, mode == GAP ? 8 : 0, OPSZ_4);
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, edx, a));
        instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, ecx, b));
        instrlist_append(bb, INSTR_CREATE_add(ctx, edx, opnd_create_reg(DR_REG_EDI)));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, edx, ecx));
        if (mode == CARRY)
            instrlist_append(bb, INSTR_CREATE_sbb(ctx, edx, edx));
        else if (mode != COPY)
            instrlist_append(bb, INSTR_CREATE_cmovcc(ctx, mode == MAXIMUM ? OP_cmovl : OP_cmovnle, edx, ecx));
        if (mode == ADVANCE) {
            instrlist_append(bb, INSTR_CREATE_add(ctx, rax, OPND_CREATE_INT8(4)));
            b = opnd_create_base_disp(DR_REG_RSI, DR_REG_RAX, 1, -4, OPSZ_4);
        } else if (mode == UNRELATED) {
            b = opnd_create_base_disp(DR_REG_R9, DR_REG_RAX, 1, 0, OPSZ_4);
        }
        instrlist_append(bb, INSTR_CREATE_mov_st(ctx, mode == FIRST ? a : b, edx));
        if (mode == MULTIPLE)
            instrlist_append(bb, INSTR_CREATE_mov_st(ctx, a, ecx));
        if (mode != ADVANCE)
            instrlist_append(bb, INSTR_CREATE_add(ctx, rax, OPND_CREATE_INT8(mode == REVERSE ? -4 : 4)));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, opnd_create_reg(DR_REG_RBX), rax));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(
            mode == FORWARD ? ENTRY_PC + 32 : ENTRY_PC)));
        instr_set_translation(instrlist_first_app(bb), ENTRY_PC);
        unsigned count = 9 + (mode == MULTIPLE) - (mode == COPY);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, count, ENTRY_PC, true, &word);
        unsigned expected = mode == CARRY ? 4 : mode <= UNRELATED ? 2 : 0;
        assert(((desc >> ACT_EXCESS) & 127) == expected);
        if (mode <= ADVANCE) {
            assert((word & 255) == (ACT_READ_PAIR | 2u | (mode == FIRST ? ACT_FIRST_UPDATE : 0)));
            check_overlap_direction(routine, desc, word, expected);
        } else if (expected) {
            assert((word & 255) == 2);
        }
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_carry_and_products(void *ctx) {
    opnd_t eax = opnd_create_reg(DR_REG_EAX), edx = opnd_create_reg(DR_REG_EDX);
    instrlist_t *bb = instrlist_create(ctx);
    for (unsigned i = 0; i < 4; ++i) {
        /* SBB r,r still waits for CF. An unrelated source or
         * the separate v1 counter keeps the old dependency. */
        instr_t *mask = INSTR_CREATE_sbb(ctx, eax, i == 2 ? edx : eax);
        instrlist_append(bb, mask);
        uint32_t ready[DURANTE_LATENCY_SLOTS] = {0};
        ready[DR_REG_RAX] = 20;
        ready[DURANTE_LATENCY_FLAGS_SLOT] = i == 1 ? 31 : 4;
        unsigned cost = durante_latency_pass(bb, ready, i != 3, false, NULL);
        assert(cost == (i == 0 ? 5u : i == 1 ? 32u : 21u));
        instrlist_clear(ctx, bb);
    }
    for (int mode = 0; mode < 6; ++mode) {
        opnd_t x = opnd_create_reg(DR_REG_XMM0);
        opnd_t src = opnd_create_base_disp(DR_REG_RBX, DR_REG_NULL, 0, 0, OPSZ_16);
        instrlist_append(bb, INSTR_CREATE_movdqa(ctx, x, src));
        for (int i = 0; i < mode % 4; ++i) {
            instrlist_append(bb, INSTR_CREATE_pmuludq(ctx, x, x));
        }
        if (mode == 5)
            instrlist_append(bb, INSTR_CREATE_pcmpgtd(ctx, x, x));
        instrlist_append(bb, INSTR_CREATE_cmp(ctx, edx, eax));
        if (mode >= 4)
            instrlist_append(bb, INSTR_CREATE_cmovcc(ctx, OP_cmovb, eax, edx));
        else
            instrlist_append(bb, INSTR_CREATE_sbb(ctx, eax, eax));
        instrlist_append(bb, INSTR_CREATE_add(ctx, opnd_create_reg(DR_REG_RBX), OPND_CREATE_INT8(16)));
        instrlist_append(bb, INSTR_CREATE_dec(ctx, edx));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        uint32_t word;
        unsigned desc = activity_tag(ctx, bb, 6 + mode % 4 + (mode == 5), ENTRY_PC, true, &word);
        const unsigned expected[] = {4, 4, 4, 6, 2, 4};
        assert(((desc >> ACT_EXCESS) & 127) == expected[mode]);
        assert((word & 255) == 1);
        instrlist_clear(ctx, bb);
    }
    instrlist_clear_and_destroy(ctx, bb);
}

static void check_repeated_comparisons(void) {
    enum { ALTERNATE, RANDOM, OTHER, STORE, DIFFERENT, SIDE, FEW };
    uint32_t word = ACT_LOOKUP | 1u;
    uint32_t desc = ACT_TAG | ACT_BRANCH | (1u << ACT_BASE) | (2u << ACT_INDEX) | 2u;
    for (unsigned mode = ALTERNATE; mode <= FEW; ++mode) {
        activity_tables_t t = {0};
        activity_state_t s = {.tables = &t};
        /* The first comparison can go straight to the second,
         * or do some work before reaching the same conditional. */
        const activity_site_t path[] = {
            {ENTRY_PC, desc, word},
            {ENTRY_PC + 16, desc + 3, word},
            {ENTRY_PC + 32, desc + (mode == OTHER ? 1u << ACT_BASE : 0), word},
            {ENTRY_PC + 64, ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 3, mode == STORE ? ACT_LOOP_STORE : 0},
            {ENTRY_PC + 80, ACT_TAG | ACT_NO_ADDRESS | 2, ACT_BACK_JUMP}
        };
        unsigned i = 0;
        uint32_t bits = 1234567;
        while (i + 3 < CIRCUIT_LENGTH) {
            bits ^= bits << 13;
            bits ^= bits >> 17;
            bits ^= bits << 5;
            unsigned a = mode == ALTERNATE ? (i / 3) % 2 : bits & 1;
            unsigned b = mode == ALTERNATE ? (i / 6) % 2 : bits >> 1 & 1;
            t.circuit[i++] = path[0];
            t.circuit[i] = path[mode == FEW ? (i == 1 ? 2 : 1) : a + 1];
            ++i;
            t.circuit[i++] = path[b + 3];
        }
        t.circuit[i] = path[0];
        if (mode == DIFFERENT)
            t.circuit[30].desc += 1;
        if (mode == SIDE)
            t.circuit[47] = (activity_site_t){ENTRY_PC + 48, desc, ACT_FORWARD | 1u};
        guard_trace(&s, CIRCUIT_LENGTH / 2 + 1);
        assert((s.guard_sites == 5) == (mode <= RANDOM));
        assert(!s.guard_pressure);
        s.guard_sites = 0;
        guard_trace(&s, CIRCUIT_LENGTH);
        if (mode > RANDOM) {
            assert(!s.guard_sites);
            continue;
        }
        assert(s.guard_sites == 5);
        if (mode == ALTERNATE) {
            assert(s.guard_pressure && s.guard_pressure < 128 && s.guard_regular != 0);
        } else {
            unsigned first = s.guard_pressure;
            assert(first > 512 && !s.guard_regular);
            s.guard_sites = 0;
            guard_trace(&s, CIRCUIT_LENGTH);
            assert(s.guard_pressure < first && s.guard_regular);
        }
    }
}

static void check_scan_history(void) {
    activity_tables_t tables = {0};
    activity_state_t s = {.tables = &tables};
    s.scan.sites.head = (activity_site_t){ENTRY_PC, ACT_TAG | ACT_BRANCH | 3, ACT_FORWARD | 1};
    s.paths.sites.head = s.scan.sites.head;
    s.scan.history = 0x136ee2cb;
    s.scan.flips = 16;
    s.scan.visits = PATH_VISITS;
    assert(!recurrent_scan(&s));
    /* Reversing both arms preserves all transitions. A second
     * observation may use the earlier probe, never its own writes. */
    s.scan.history ^= UINT32_MAX;
    assert(recurrent_scan(&s));
    assert(s.paths.predict == 75);
    s.scan.history = 1;
    s.scan.flips = 1;
    for (int i = 0; i < 16; ++i)
        recurrent_scan(&s);
    assert(!s.paths.predict);
    s.scan.history = 0x136ee2cb;
    s.scan.flips = 16;
    assert(recurrent_scan(&s));
    s.sum.blocks = 513;
    assert(!recurrent_scan(&s) && !s.paths.predict);
    s.paths.at = s.sum.blocks;
    assert(recurrent_scan(&s));
    s.paths.sites.head.pc += 4096;
    assert(!recurrent_scan(&s) && !s.paths.predict);
    s.paths.sites.head = s.scan.sites.head;
    s.paths.sites.head.desc++;
    assert(!recurrent_scan(&s));
    s.paths.sites.head = s.scan.sites.head;
    /* Many identical windows in one probe must not suffice. */
    s.scan.history = 0x55555555;
    s.scan.flips = 31;
    assert(!recurrent_scan(&s));
    assert(recurrent_scan(&s));
}

static void check_forward_paths(void *ctx, byte *routine) {
    instrlist_t *bb = instrlist_create(ctx);
    opnd_t eax = opnd_create_reg(DR_REG_EAX);
    instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, OPND_CREATE_MEM32(DR_REG_RBX, 0)));
    instrlist_append(bb, INSTR_CREATE_cmp(ctx, eax, OPND_CREATE_INT32(0)));
    instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jl, opnd_create_pc(ENTRY_PC + 32)));
    uint32_t word;
    uint32_t head = activity_tag(ctx, bb, 3, ENTRY_PC, true, &word);
    instrlist_clear_and_destroy(ctx, bb);
    assert(word == (ACT_FORWARD | (32u << ACT_BASE) | 1));
    const uint32_t latch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 5;
    enum { FALL, TAKEN, HALF, RANDOM };
    for (unsigned mode = FALL; mode <= RANDOM; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        activity_state_t *s = &d.activity;
        start_path(&s->scan, ENTRY_PC, head, word);
        s->paths.sites.head = s->scan.sites.head;
        s->paths.confidence = 255;
        for (unsigned i = 0; i < PATH_VISITS; ++i) {
            unsigned side = mode == RANDOM ? (UINT32_C(0x1234567e) >> i) & 1 :
                            mode == HALF ? i & 1 : mode == TAKEN;
            slots[RAW_TLS_BOUNDARY_COUNT] = 0;
            follow_path(&d, ENTRY_PC + (side ? 32 : 8), latch);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            follow_path(&d, ENTRY_PC, head);
        }
        unsigned taken = mode == RANDOM ? 15 : mode == HALF ? 16 : mode == TAKEN ? 32 : 0;
        unsigned misses = mode == RANDOM ? 12 * 32 : 0;
        assert(!s->scan.active && s->scan.visits == PATH_VISITS);
        assert(s->paths.regular == (mode != RANDOM));
        assert(s->paths.pressure == 128 * 4 * (taken + misses) / (8 * PATH_VISITS));
    }
}

/* A byte comparison selects one of two six-instruction conditional
 * latches. Both return directly to the comparison, without a jump. */
static void check_conditional_paths(void *ctx, byte *routine) {
    instrlist_t *bb = instrlist_create(ctx);
    instrlist_append(bb, INSTR_CREATE_cmp(ctx, OPND_CREATE_MEM8(DR_REG_RAX, 0), OPND_CREATE_INT8(0)));
    instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC - 32)));
    uint32_t keyed;
    uint32_t cmp = activity_tag(ctx, bb, 2, ENTRY_PC, true, &keyed);
    instrlist_clear_and_destroy(ctx, bb);
    assert(cmp == (ACT_TAG | ACT_BRANCH | ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX) | 2));
    assert(keyed == (ACT_LOOKUP | 1));
    const uint32_t latch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 6;
    enum { RUNS, IRREGULAR, ONE_ARM, INCOMPLETE, NO_READ, UNKEYED };
    for (unsigned clock = 0; clock <= 1; ++clock) {
        for (int mode = RUNS; mode <= UNKEYED; ++mode) {
            uint32_t head = mode == NO_READ ? ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2 : cmp;
            uint32_t word = mode == NO_READ ? 0 : mode == UNKEYED ? 1 : keyed;
            activity_tables_t tables = {0};
            thread_data_t d = {.instructions = 4094, .activity.tables = &tables,
                               .locality = {.next = 4094, .phase = UINT32_C(0xc0000000)}};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            live_work_t page = {.ready = 1};
            live_work = clock ? &page : NULL;
            reg_t *frame = (reg_t *)d.boundary_stack_top;
            frame[-2] = 4096;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            tls_callback(&d, (int)head, 2, ENTRY_PC);
            assert(d.activity.scan.active && d.instructions == 4096);
            uint32_t phase = d.locality.phase;
            for (unsigned i = 0; i < 32; ++i) {
                /* Both full patterns take the backward arm 15 times.
                 * Runs of five repeat, the irregular pattern flips 16 times. */
                unsigned bit = mode == IRREGULAR ? (UINT32_C(0x1234567e) >> i) & 1 : (i / 5) & 1;
                slots[RAW_TLS_BOUNDARY_COUNT] = 0;
                tls_callback(&d, (int)latch, 6, bit && mode != ONE_ARM ? ENTRY_PC - 32 : ENTRY_PC + 8);
                assert(d.activity.scan.active && live_room(&d) == -1);
                ++frame[-2];
                if (mode == INCOMPLETE && i == 31) {
                    tls_callback(&d, 2, 2, ENTRY_PC + 64);
                } else {
                    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
                    tls_callback(&d, (int)head, 2, ENTRY_PC);
                }
                assert(!!d.activity.scan.active == (i < 31));
            }
            assert(d.instructions == 4352 && d.published_instructions == 4096 * clock);
            assert(page.instructions == d.published_instructions && !page.invalid);
            assert(d.locality.phase == phase && d.locality.next == 8446);
            assert(live_room(&d) == (clock ? 3840 : 4094));
            assert(!d.activity.pending && !d.activity.sum.branch_pairs);
            assert(d.activity.sum.blocks == 1 && d.activity.sum.addresses == (mode != NO_READ));
            assert(d.activity.sum.pressure_x128 == (mode == NO_READ ? 64u : 192u));
            assert(!!d.activity.paths.sites.head.pc == (mode <= IRREGULAR));
            if (mode <= IRREGULAR) {
                /* Only the miss term, at most twelve cycles over eight instructions.
                 * A later changed successor must not spend that allowance twice. */
                unsigned miss = mode == RUNS ? 0 : 128 * 4 * 12 / 8;
                assert(d.activity.paths.regular == (mode == RUNS) && d.activity.paths.pressure == miss);
                d.locality.next = d.instructions;
                d.locality.phase = 1;
                tls_callback(&d, (int)head, 2, ENTRY_PC);
                slots[RAW_TLS_BOUNDARY_COUNT] = 0;
                tls_callback(&d, (int)latch, 6, ENTRY_PC - 32);
                assert(d.activity.sum.blocks == 2 && d.activity.sum.pressure_x128 == 384 + miss);
                assert(d.activity.sum.changes == 1 && d.activity.sum.periodic_changes == (mode == RUNS));
                /* The same density applies to a sampled arm. */
                d.locality.next = d.instructions;
                d.locality.phase = 1;
                tls_callback(&d, (int)latch, 6, ENTRY_PC + 8);
                assert(d.activity.sum.pressure_x128 == 384 + 21 + 2 * miss);
            }
            live_work = NULL;
        }
    }
}

static void check_path_limits(byte *routine) {
    enum { EARLY, MINIMUM, IRREGULAR, NO_JUMP, TOO_MANY, NEW_TARGET, NEW_PC, NEW_DESC,
           NEW_WORD, DIFFERENT_HEAD, INDIRECT, LEAF, ONE_LEAF, BARE_RETURN, NO_RETURN, NESTED, LAST };
    const uint32_t head = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
    const uint32_t jump = ACT_TAG | ACT_NO_ADDRESS | 2;
    for (int mode = EARLY; mode < LAST; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 16};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        tls_callback(&d, (int)head, 2, ENTRY_PC);
        assert(d.activity.scan.active);
        for (unsigned i = 0; i < 32 && d.activity.scan.active; ++i) {
            unsigned bit = mode == IRREGULAR ? (UINT32_C(0x12345678) >> i) & 1 : i % 2;
            if (mode == ONE_LEAF)
                bit = 0;
            if (mode != NO_JUMP) {
                uint32_t desc = jump | (mode == NEW_DESC && i == 2);
                unsigned word = mode == INDIRECT ? 0 : ACT_DIRECT_JUMP | (mode == NEW_WORD && i == 2);
                if (mode >= LEAF)
                    word = mode == BARE_RETURN ? ACT_RETURN | 1 : ACT_CALL;
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
                if (mode == NEW_TARGET)
                    d.locality.next = d.instructions;
                app_pc arm = ENTRY_PC + (mode == NEW_PC && i == 2 ? 24 : bit ? 16 : 8);
                tls_callback(&d, (int)desc, desc & 255, arm);
                if (!d.activity.scan.active)
                    break;
                if (mode == LEAF || mode == ONE_LEAF || mode == NESTED) {
                    unsigned callee = mode == NESTED ? ACT_CALL : ACT_RETURN | 1;
                    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)callee << 32;
                    tls_callback(&d, (int)jump, 2, arm + 64);
                    if (!d.activity.scan.active)
                        break;
                }
                if (mode == TOO_MANY) {
                    for (unsigned j = 1; j <= 3; ++j)
                        tls_callback(&d, (int)jump, 2, arm + 8 * j);
                    break;
                }
            }
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)ACT_LATCH << 32;
            tls_callback(&d, (int)head, 2, ENTRY_PC + 40);
            if (!d.activity.scan.active)
                break;
            slots[RAW_TLS_BOUNDARY_COUNT] = mode == DIFFERENT_HEAD ? (uint64_t)ACT_PARITY << 32 : 0;
            if ((mode == EARLY && i == 15) || (mode == MINIMUM && i == 16))
                tls_callback(&d, 2, 2, ENTRY_PC + 48);
            else
                tls_callback(&d, (int)head, 2, ENTRY_PC);
        }
        assert(!d.activity.scan.active && !d.activity.pending && !d.activity.probe.gap);
        assert(d.activity.sum.blocks == 1u + (mode == NEW_TARGET));
        assert(!d.activity.sum.changes && !d.activity.sum.branch_pairs);
        assert(!!d.activity.paths.sites.head.pc == (mode == MINIMUM || mode == IRREGULAR ||
                                                     mode == LEAF));
        if (mode == LEAF) {
            assert(d.activity.paths.regular && d.activity.scan.visits == 32);
            assert(d.activity.paths.pressure == 448);
        }
        if (mode == MINIMUM) {
            assert(d.activity.paths.regular && d.activity.scan.visits == 16);
            assert(d.activity.paths.pressure == 448);
        }
        if (mode == IRREGULAR)
            assert(!d.activity.paths.regular && d.activity.paths.pressure > 448);
    }
}

static void check_indexed_outcomes(byte *routine) {
    /* Establish the same live index across an indirect lookup
     * and a different branch. Only train on later regular samples. */
    const unsigned rcx = DR_REG_RCX - DR_REG_RAX;
    const unsigned root = ACT_TAG | ACT_BRANCH | (1 << ACT_INDIRECT) | (rcx << ACT_INDEX) | 4;
    const unsigned next = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 3;
    const app_pc child = ENTRY_PC + 16;
    enum { REPEAT, WRAP, UNSTABLE, STALE, DIFFERENT, COLD, SWITCH, ONCE, SELF, FRAME, PLAIN };
    for (int mode = REPEAT; mode <= PLAIN; ++mode) {
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        branch_slot_t *h = &t.history[branch_slot(ENTRY_PC)];
        branch_slot_t *g = &t.history[branch_slot(child)];
        h->from = ENTRY_PC;
        h->to = child;
        h->lookup = true;
        h->stable = mode == COLD ? 63 : 64;
        g->from = child;
        g->to = mode == SELF ? child : child + 32;
        reg_t origin = mode == WRAP ? UINT32_MAX : 64;
        slots[RAW_TLS_SPILL_RCX] = origin;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_LOOKUP | 2 | (mode == PLAIN ? 0 : ACT_TABLE)) << 32;
        d.activity.circuit_next = 1;
        follow_circuit(&d, ENTRY_PC, root);
        slots[RAW_TLS_SPILL_RCX] += mode == DIFFERENT;
        slots[RAW_TLS_BOUNDARY_COUNT] = 0;
        /* A plain intermediate entry may have no descriptor. A
         * changed stack frame must break the association. */
        if (mode == FRAME)
            slots[RAW_TLS_SAVED_RSP] -= 8;
        follow_circuit(&d, ENTRY_PC + 8, 0);
        if (mode == FRAME)
            slots[RAW_TLS_SAVED_RSP] += 8;
        follow_circuit(&d, child, next);
        d.activity.circuit_next = 0;
        if (mode == STALE)
            d.activity.sum.blocks = 2 * CIRCUIT_GAP + 1;
        if (mode == SWITCH)
            g->from = ENTRY_PC;
        for (unsigned j = 0; j < 72; ++j) {
            slots[RAW_TLS_SPILL_RCX] = origin + (mode == ONCE ? j :
                                                 mode == UNSTABLE ? (j >> 1) & 1 : j & 1);
            observe_activity(&d, next, child, true, 3);
            /* The successor can overwrite the index. */
            slots[RAW_TLS_SPILL_RCX] = 0;
            observe_activity(&d, 0, child + (j & 1 ? 16 : 32), false, 2);
            unsigned expected = mode <= WRAP && j >= 17 ? j - 16 : 0;
            assert(d.activity.sum.periodic_changes == expected);
        }
        if (mode != REPEAT)
            continue;
        /* Same index, contradictory successor. A short direct jump
         * still pays for two transfers. With a simultaneous low-bit
         * miss, their combined charge must stop at the sample cap. */
        uint64_t hits = d.activity.sum.periodic_changes;
        for (int parity = 0; parity < 2; ++parity) {
            uint64_t start = d.activity.sum.pressure_x128;
            slots[RAW_TLS_SPILL_RCX] = origin + !parity;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(parity ? ACT_PARITY : 0) << 32;
            observe_activity(&d, next, child, true, 3);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)ACT_DIRECT_JUMP << 32;
            observe_activity(&d, ACT_TAG | ACT_NO_ADDRESS | 2,
                             child + (parity ? 16 : 32), false, 2);
            assert(d.activity.sum.periodic_changes == hits);
            assert(d.activity.sum.pressure_x128 - start == (parity ? PRESSURE_LIMIT : 43 + 597));
        }
    }
}

static void check_recursive_branches(byte *routine) {
    /* An alternating outcome is predictable only with the matching
     * depth. Shift the stack through a low-word wrap on the second run. */
    uint32_t desc = ACT_TAG | ACT_NO_ADDRESS | ACT_BRANCH | 6;
    unsigned i = branch_slot(ENTRY_PC);
    enum { PAIR, WRAP, CONSTANT, CONTRADICTION, EVER_DEEPER };
    for (int mode = PAIR; mode <= EVER_DEEPER; ++mode) {
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        uint64_t origin = mode == WRAP ? UINT64_C(0x100000010) : 0x7ffff000;
        branch_slot_t *slot = t.history + i;
        for (unsigned j = 0; j != 80; ++j) {
            unsigned level = mode == CONSTANT ? 0 : mode == CONTRADICTION ? (j >> 1) & 1
                            : mode == EVER_DEEPER ? j : j & 1;
            slots[RAW_TLS_SAVED_RSP] = origin - 64 * level;
            observe_activity(&d, desc, ENTRY_PC, true, 6);
            assert(d.activity.pending == ENTRY_PC && !d.activity.lookup_active);
            /* The successor may already have returned to the caller. */
            slots[RAW_TLS_SAVED_RSP] = origin;
            observe_activity(&d, 0, ENTRY_PC + (j % 2 ? 32 : 16), false, 3);
            assert(slot->from == ENTRY_PC && slot->origin == (uint32_t)origin);
            assert(d.activity.sum.changes == j && d.activity.sum.branch_pairs == j);
            /* The unchanged origin needs no slot. Two cold observations
             * precede the first hit. The 16th hit is the first credit. */
            assert(d.activity.sum.periodic_changes ==
                   (mode <= WRAP && j >= 18 ? j - 17 : 0));
        }
        assert(slot->stable == (mode <= WRAP ? 64 : 0));
        assert(slot->nested == (mode != CONSTANT));
        if (mode > WRAP)
            continue;
        /* Same frame, opposite result. The next occurrence of the
         * same successor supplies no new evidence either way. */
        for (int j = 0; j != 2; ++j) {
            slots[RAW_TLS_SAVED_RSP] = origin - 64;
            observe_activity(&d, desc, ENTRY_PC, true, 6);
            observe_activity(&d, 0, ENTRY_PC + 16, false, 3);
            assert(slot->stable == 62 && d.activity.sum.periodic_changes == 62);
        }
        app_pc replacement = ENTRY_PC + 2 * BRANCH_SLOTS;
        observe_activity(&d, desc, replacement, true, 6);
        observe_activity(&d, 0, replacement + 32, false, 3);
        assert(slot->from == replacement && !slot->nested && !slot->stable);
        assert(d.activity.sum.branch_pairs == 81 && d.activity.sum.changes == 80);
    }
}

static void check_lookup_history(byte *routine) {
    /* A long run of equal successors can hide a second read only on
     * a keyed conditional and only on a confirmed local lookup. A
     * change, an intervening nonlookup or a slot eviction ends the run. */
    enum { STABLE, CHANGE, EVICT, NOT_KEYED, REMOTE, MIXED };
    for (unsigned mode = STABLE; mode <= MIXED; ++mode) {
        activity_tables_t t = {0};
        thread_data_t d = {.activity.tables = &t, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 0, routine);
        uint32_t desc = ACT_TAG | ACT_BRANCH | (1u << ACT_INDIRECT) | 4 |
                        ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX);
        uint32_t exit_addr = (1u << ACT_BASE) | ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX);
        uint64_t expected = 0;
        for (unsigned j = 0; j < 38; ++j) {
            bool keyed = mode != NOT_KEYED && !(mode == MIXED && j == 16);
            uint32_t word = ACT_TABLE | exit_addr | 2 | (keyed ? ACT_LOOKUP : 0);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
            app_pc pc = ENTRY_PC + (mode == EVICT && j == 16 ? 2 * BRANCH_SLOTS : 0);
            observe_activity(&d, desc, pc, true, 4);
            slots[RAW_TLS_SPILL_RCX] = (mode == REMOTE ? 32768 : 8) * j;
            observe_activity(&d, 0, pc + (mode == CHANGE && j == 16 ? 32 : 16), false, 2);
            unsigned first = mode == CHANGE || mode == EVICT ? 34 : mode == MIXED ? 33 : 17;
            bool miss = mode == REMOTE || j < 2 || (mode == EVICT && j >= 16 && j <= 18);
            expected += miss ? 160 : mode != NOT_KEYED && j >= first ? 32 : 96;
            assert(d.activity.sum.pressure_x128 == expected);
            assert(d.activity.sum.indirect == j + 1 && d.activity.sum.addresses == j + 1);
        }
    }
    /* Exactly two successors. With two keys, each key always leads to
     * the same successor. With a single key it changes on every visit. */
    uint32_t desc = ACT_TAG | ACT_BRANCH | 2 | ((DR_REG_RCX - DR_REG_RAX) << ACT_BASE) |
                    ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX);
    unsigned i = branch_slot(ENTRY_PC);
    enum { TWO, WRAP, FIXED, UNRELATED };
    for (int mode = TWO; mode <= UNRELATED; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables, .locality.phase = 1};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        uint64_t start = mode == WRAP ? UINT32_MAX - 3 : 123;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(1 | (mode == UNRELATED ? 0 : ACT_LOOKUP)) << 32;
        for (unsigned j = 0; j < 24; ++j) {
            slots[RAW_TLS_SPILL_RCX] = start + (mode != FIXED && j % 2 ? 8 : 0);
            observe_activity(&d, desc, ENTRY_PC, true, 2);
            assert(!d.activity.exit_word && !d.activity.stream_word);
            assert(d.activity.lookup_active == (mode != UNRELATED));
            observe_activity(&d, 0, ENTRY_PC + (j % 2 ? 32 : 16), false, 2);
            assert(d.activity.sum.periodic_changes ==
                   ((mode == TWO || mode == WRAP) && j > 16 ? j - 16 : 0));
        }
        unsigned priced = mode == TWO || mode == WRAP ? 16 : 23;
        assert(d.activity.sum.pressure_x128 == 24 * 192 + 1856 * priced);
        assert(d.activity.sum.addresses == 24 && d.activity.sum.regions == 1u + (mode == WRAP));
        assert(d.activity.sum.changes == 23 && d.activity.sum.branch_pairs == 23);
        /* An opposite outcome loses eight matches. A different branch
         * mapping to this slot must start with a new origin. */
        if (priced == 16) {
            slots[RAW_TLS_SPILL_RCX] = start + 8;
            observe_activity(&d, desc, ENTRY_PC, true, 2);
            observe_activity(&d, 0, ENTRY_PC + 16, false, 2);
            assert(d.activity.sum.changes == 24 && d.activity.sum.periodic_changes == 7);
            assert(tables.history[i].stable == 56);
            app_pc other = ENTRY_PC + 2 * BRANCH_SLOTS;
            observe_activity(&d, desc, other, true, 2);
            observe_activity(&d, 0, other + 16, false, 2);
            assert(tables.history[i].from == other && !tables.history[i].stable);
            assert(tables.history[i].origin == (uint32_t)(start + 8));
            assert(d.activity.sum.branch_pairs == 24);
        }
    }
}

/* Decode the actual DIV and CMP operand order, including implicit sources. */
static void check_remainder_input_tag(void *ctx, byte *code, uint32_t expected) {
    instrlist_t *bb = instrlist_create(ctx);
    byte *pc = code;
    for (int i = 0; i < 6; ++i) {
        instr_t *in = instr_create(ctx);
        pc = decode(ctx, pc, in);
        assert(pc);
        instrlist_append(bb, in);
    }
    instr_t *last = instrlist_last_app(bb);
    assert(instr_is_cbr(last));
    uint32_t word;
    uint32_t desc = activity_tag(ctx, bb, 6, code, true, &word);
    assert(divides_in(desc) == 1 && (desc & ACT_BRANCH));
    if (expected) {
        assert(opnd_get_pc(instr_get_target(last)) == code);
        assert(word == expected);
        activity_tag(ctx, bb, 6, code, false, &word);
        assert(!word);
    } else {
        /* Other division observations can still apply. */
        assert(word != ACT_DIV_INPUTS && word != ACT_DIV_INPUTS32);
    }
    instrlist_clear_and_destroy(ctx, bb);
}

static void check_remainder_inputs(void *ctx) {
    /* Save DX in CX, clear EDX, divide by CX and copy CX to AX.
     * Exercise both MOV encodings, TEST and both CMP immediate widths.
     * x86 encodes CMP with an immediate only as the second operand. */
#define BODY64 "\x48\x89\xd1\x31\xd2\x48\xf7\xf1\x48\x89\xc8"
#define BODY32 "\x8b\xca\x29\xd2\xf7\xf1\x8b\xc1"
    byte wide[][25] = {
        BODY64 "\x48\x85\xd2\x75\xf0",
        BODY64 "\x48\x83\xfa\x00\x75\xef",
        BODY64 "\x48\x81\xfa\x00\x00\x00\x00\x0f\x85\xe8\xff\xff\xff",
    };
    byte narrow[][21] = {
        BODY32 "\x85\xd2\x75\xf4",
        BODY32 "\x83\xfa\x00\x75\xf3",
        BODY32 "\x81\xfa\x00\x00\x00\x00\x0f\x85\xec\xff\xff\xff",
    };
#undef BODY64
#undef BODY32
    for (unsigned i = 0; i < 3; ++i) {
        check_remainder_input_tag(ctx, wide[i], ACT_DIV_INPUTS);
        check_remainder_input_tag(ctx, narrow[i], ACT_DIV_INPUTS32);
    }
    /* Change a single byte of the wide TEST loop without changing its length. */
    const struct { unsigned offset; byte value; } changes[] = {
        {1, 0x01},  /* ADD instead of saving the remainder */
        {2, 0xc1},  /* save RAX */
        {3, 0x30},  /* clear DL only */
        {4, 0xc0},  /* clear EAX */
        {5, 0x40},  /* 32-bit divide */
        {7, 0xf9},  /* signed divide */
        {7, 0xf3},  /* different divisor */
        {9, 0x01},  /* ADD instead of replacing RAX */
        {10, 0xd0}, /* copy the new remainder */
        {10, 0xcb}, /* copy to RBX */
        {11, 0x40}, /* test EDX only */
        {13, 0xd0}, {13, 0xc2}, /* TEST against RAX in either order */
        {14, 0x74}, /* JE */
        {15, 0xf3}, /* back edge skips the save */
    };
    for (unsigned i = 0; i < sizeof(changes)/sizeof(changes[0]); ++i) {
        byte code[sizeof(wide[0])];
        memcpy(code, wide[0], sizeof(code));
        code[changes[i].offset] = changes[i].value;
        check_remainder_input_tag(ctx, code, 0);
    }
    for (unsigned temp = 0; temp <= 2; temp += 2) {
        /* The saved divisor aliases RAX or RDX. */
        wide[0][2] = 0xd0 | temp;
        wide[0][7] = 0xf0 | temp;
        wide[0][10] = 0xc0 | (temp << 3);
        check_remainder_input_tag(ctx, wide[0], 0);
    }
    wide[1][14] = 1; /* CMP against one */
    check_remainder_input_tag(ctx, wide[1], 0);
}

static void check_division_tags(void *ctx) {
    opnd_t a = opnd_create_reg(DR_REG_EAX), c = opnd_create_reg(DR_REG_ECX);
    opnd_t d = opnd_create_reg(DR_REG_EDX), tmp = opnd_create_reg(DR_REG_R8D);
    const uint32_t early = ACT_TRIP | ACT_TRIP_EARLY;
    const uint32_t expected[] = {ACT_TRIP, early, ACT_TRIP, early, 0, 0, 0, 0, 0};
    for (unsigned k = 0; k < sizeof(expected)/sizeof(expected[0]); ++k) {
        instrlist_t *bb = instrlist_create(ctx);
        instrlist_append(bb, INSTR_CREATE_xor(ctx, d, d));
        instrlist_append(bb, INSTR_CREATE_div_4(ctx, opnd_create_reg(DR_REG_EBX)));
        if (k == 8) {
            /* The exit depends on the previous quotient via tmp. */
            instrlist_append(bb, XINST_CREATE_move(ctx, c, tmp));
            instrlist_append(bb, XINST_CREATE_move(ctx, tmp, a));
        }
        instrlist_append(bb, INSTR_CREATE_dec(ctx, c));
        if (k == 2 || k == 3) {
            instrlist_append(bb, XINST_CREATE_move(ctx, tmp, k == 2 ? a : c));
            instrlist_append(bb, INSTR_CREATE_test(ctx, tmp, tmp));
            /* Reusing the scratch register cannot change the flags. */
            if (k == 2)
                instrlist_append(bb, XINST_CREATE_move(ctx, tmp, c));
        } else if (k != 8) {
            if (k == 4)
                instrlist_append(bb, XINST_CREATE_move(ctx, a, c));
            if (k == 5)
                instrlist_append(bb, INSTR_CREATE_mov_st(ctx, OPND_CREATE_MEM32(DR_REG_RSI, 0), c));
            if (k == 6)
                instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_BL)));
            opnd_t predicate = k == 7 ? tmp : k ? c : a;
            instrlist_append(bb, INSTR_CREATE_test(ctx, predicate, predicate));
        }
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        unsigned n = 0;
        for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next_app(in))
            ++n;
        uint32_t word;
        activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
        assert((word & (ACT_TRIP | ACT_TRIP_EARLY)) == expected[k]);
        activity_tag(ctx, bb, n, ENTRY_PC, false, &word);
        assert(!word);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

static void check_loop_deadlines(void *ctx, byte *routine) {
    const uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 5 |
                          (1u << ACT_DIV) | (35u << ACT_EXCESS);
    for (int clock = 0; clock < 2; ++clock) {
        activity_tables_t tables = {0};
        thread_data_t d = {.instructions = 4091, .activity.tables = &tables,
                          .locality = {.next = 4094, .phase = UINT32_C(0xc0000000)}};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *frame = (reg_t *)d.boundary_stack_top;
        live_work_t page = {.ready = 1};
        live_work = clock ? &page : NULL;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_TRIP | ACT_TRIP_EARLY) << 32;
        tls_callback(&d, (int)desc, 5, ENTRY_PC);
        assert(d.instructions == 4096 && !page.instructions && !d.published_instructions);
        assert(d.activity.pending == ENTRY_PC && d.locality.next == 8446 && live_room(&d) == -1);
        uint32_t phase = d.locality.phase;
        frame[-2] = 0;
        tls_callback(&d, 1, 1, ENTRY_PC + 16);
        assert(page.instructions == 4096u * clock && !page.invalid);
        assert(!d.activity.pending && d.activity.probe.gap == 1);
        for (int visit = 0; visit < 2; ++visit) {
            frame[-2] = 12;
            for (int j = 0; j < 4; ++j) {
                assert(live_room(&d) == -1);
                tls_callback(&d, (int)desc, 5, ENTRY_PC);
            }
            assert(live_room(&d) == -1);
            frame[-2] = 0;
            tls_callback(&d, 1, 1, ENTRY_PC + 16);
        }
        assert(d.instructions == 4139 && page.instructions == 4096u * clock);
        assert(d.activity.division.pc == ENTRY_PC && d.activity.division.mean == 4);
        assert(!d.activity.probe.pc && !d.activity.probe.value && !d.activity.probe.gap);
        assert(!d.activity.pending && d.activity.sum.blocks == 1);
        assert(!d.activity.sum.changes && !d.activity.sum.branch_pairs);
        assert(d.activity.sum.divides == 1 && d.activity.sum.excess_x4 == 35);
        assert(d.activity.sum.pressure_x128 == 922);
        assert(d.locality.phase == phase && d.locality.next == 8446);
        assert(live_room(&d) == (clock ? 4053 : 4307));
        /* A fresh sample at the same PC can now use the measured mean. */
        d.locality.next = d.instructions;
        tls_callback(&d, (int)desc, 5, ENTRY_PC);
        assert(d.activity.sum.excess_x4 == 50 && d.activity.sum.pressure_x128 == 999);
        assert(d.activity.sum.divides == 2 && d.activity.sum.blocks == 2);
        frame[-2] = 42;
        tls_callback(&d, 1, 1, ENTRY_PC + 16);
        assert(d.activity.probe.gap && d.activity.probe.value == 42);
        restoring = &d;
        if (clock)
            kernel_xfer(ctx, NULL);
        else
            code_replay(ctx, DR_DURANTE_REPLAY_ENTRY, NULL, ENTRY_PC);
        restoring = NULL;
        assert(!d.activity.probe.pc && !d.activity.probe.gap && !d.activity.probe.value);
        assert(!d.activity.division.pc && !d.activity.period.pc && !d.replay_error);
        live_work = NULL;
    }
}

static void check_loop_probes(byte *routine) {
    const uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 5 |
                          (1u << ACT_DIV) | (35u << ACT_EXCESS);
    enum { FULL, GAP, VISITS, SAME, NEW_WORD, NEW_DESC, NEW_TARGET, NULL_PC, SKIP, LAST };
    for (int k = FULL; k < LAST; ++k) {
        for (unsigned rdx = 0; rdx < 2; ++rdx) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables, .locality.phase = k == SKIP ? 1 : 8};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            reg_t *frame = (reg_t *)d.boundary_stack_top;
            const unsigned word = ACT_TRIP | (rdx ? ACT_TRIP_RDX : 0);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            tls_callback(&d, (int)desc, 5, ENTRY_PC);
            assert(d.activity.pending == ENTRY_PC && !!d.activity.probe.pc == (k != SKIP));
            frame[-2] = frame[-4] = 7;
            tls_callback(&d, 1, 1, k == NULL_PC ? NULL : ENTRY_PC + 16);
            if (k == SKIP || k == NULL_PC) {
                assert(!d.activity.probe.gap && !d.activity.probe.pc && !d.activity.pending);
                continue;
            }
            assert(d.activity.probe.gap == 1 && d.activity.probe.value == 7);
            for (int pass = 0; pass < 2 && d.activity.probe.pc; ++pass) {
                for (int j = 1; j < 8 + (k == GAP); ++j)
                    tls_callback(&d, 1, 1, ENTRY_PC + 16);
                /* Changing only the high half is insufficient evidence. */
                frame[-2] = frame[-4] = UINT64_C(0x100000007);
                if (k != SAME)
                    frame[rdx ? -4 : -2] = 8;
                if (k == NEW_TARGET)
                    d.locality.next = d.instructions;
                if (k == NEW_WORD)
                    slots[RAW_TLS_BOUNDARY_COUNT] ^= (uint64_t)ACT_TRIP_EARLY << 32;
                int limit = k == NEW_TARGET ? 1 : 32 + (k == VISITS);
                for (int j = 0; j < limit && d.activity.probe.pc; ++j)
                    tls_callback(&d, (int)(desc ^ ((k == NEW_DESC) << ACT_EXCESS)), 5, ENTRY_PC);
                if (k == NEW_TARGET) {
                    assert(d.activity.sum.blocks == 2 && d.activity.pending == ENTRY_PC);
                    assert(!d.activity.probe.gap && !d.activity.probe.value);
                    break;
                }
                frame[-2] = frame[-4] = 7;
                if (d.activity.probe.pc)
                    tls_callback(&d, 1, 1, ENTRY_PC + 16);
            }
            loop_history_t h = d.activity.division;
            assert(!d.activity.probe.gap && !d.activity.probe.value);
            assert(d.activity.sum.blocks == 1u + (k == NEW_TARGET));
            assert(!!h.pc == (k == FULL));
            if (k != FULL)
                continue;
            assert(h.mean == 32 && h.stable && h.at == 1);
            assert(recent_loop(&h, ENTRY_PC, desc, word, 513));
            assert(!recent_loop(&h, ENTRY_PC, desc, word, 514) && !h.pc);
            h = d.activity.division;
            assert(!recent_loop(&h, ENTRY_PC, desc, 0, 2) && !h.pc);
            /* There need not be a sampled exit during a long second
             * phase. Do not reuse the discount after 33 self visits. */
            d.locality.next = d.instructions;
            d.locality.phase = 8;
            for (unsigned j = 0; j < 32; ++j) {
                tls_callback(&d, (int)desc, 5, ENTRY_PC);
                assert(d.activity.division.pc == ENTRY_PC);
                assert(j == 0 || d.activity.probe.checking);
            }
            tls_callback(&d, (int)desc, 5, ENTRY_PC);
            assert(!d.activity.division.pc && !d.activity.probe.gap && !d.activity.probe.checking);
            assert(d.activity.sum.blocks == 2 && d.activity.sum.branch_pairs == 1);
        }
    }
    for (unsigned mean = 19; mean <= 21; ++mean) {
        loop_history_t h = {.mean = mean, .word = ACT_TRIP};
        unsigned excess = 32;
        assert(!division_overlap(&h, 8, &excess) && excess == 32);
        h.word |= ACT_TRIP_EARLY;
        unsigned discount = division_overlap(&h, 8, &excess);
        assert(excess == 12 + (mean == 21) && discount == (mean == 19));
        h.word = ACT_TRIP | ACT_TRIP_RDX;
        h.stable = 1;
        excess = 32;
        discount = division_overlap(&h, 8, &excess);
        assert(excess == 12 + (mean == 21) && discount == 12);
    }
    for (unsigned mean = 16; mean <= 32; ++mean) {
        loop_history_t h = {.word = ACT_TRIP | ACT_TRIP_RDX, .mean = mean, .stable = 1};
        unsigned excess = 34;
        unsigned discount = division_overlap(&h, 10, &excess);
        assert(excess == (20 * mean + 8) / 16 - 10);
        assert(discount == (excess * (32 - mean) + 8) / 16);
    }
}

/* A second, correlated loop can be proved in a separate observation.
 * A contrary length pair removes only the affected record. */
static void check_register_restarts(byte *routine) {
    const uint32_t tag = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 6 | (10u << ACT_EXCESS);
    const uint32_t word = ACT_REGISTER_LOOP | (1u << ACT_INDEX);
    enum { FRESH, KEEP_A, KEEP_C, KEEP_FIRST, ADD, IRREGULAR, TOO_SHORT, DIFFERENT_GAP,
           OTHER_EXIT, EXPIRED, LONG_RUN, LIMIT };
    for (int mode = FRESH; mode < LIMIT; ++mode) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *frame = (reg_t *)d.boundary_stack_top;
        loop_history_t *h = &d.activity.restarted;
        for (unsigned run = 0; run < 2; ++run) {
            if (mode == EXPIRED && run)
                d.activity.sum.blocks += 512;
            unsigned i = branch_slot(ENTRY_PC);
            tables.history[i].from = tables.history[i].to = ENTRY_PC;
            d.locality.next = d.instructions;
            d.locality.phase = 0;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            tls_callback(&d, (int)tag, 6, ENTRY_PC);
            assert(d.activity.probe.pc == ENTRY_PC && !d.activity.periodic_pending);
            frame[-2] = 123;
            slots[RAW_TLS_SPILL_RCX] = 0;
            slots[RAW_TLS_BOUNDARY_COUNT] = 0;
            tls_callback(&d, 3, 3, ENTRY_PC + 16);
            for (int pass = 0; pass < 2 && d.activity.probe.pc; ++pass) {
                if (mode != DIFFERENT_GAP || !pass)
                    tls_callback(&d, 2, 2, ENTRY_PC + 20);
                unsigned visits = mode == TOO_SHORT ? 3 : mode == LONG_RUN ? 31 :
                                  pass ? (mode == IRREGULAR ? 10 : 9) : 8;
                frame[-2] = mode == KEEP_A || (mode == KEEP_FIRST && !run) ? 123 :
                            mode == ADD ? 123 + visits : 7;
                slots[RAW_TLS_SPILL_RCX] = mode == KEEP_C ? 0 : visits;
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
                for (unsigned j = 0; j < visits; ++j)
                    tls_callback(&d, (int)tag, 6, ENTRY_PC);
                frame[-2] = 123;
                slots[RAW_TLS_SPILL_RCX] = 0;
                slots[RAW_TLS_BOUNDARY_COUNT] = 0;
                tls_callback(&d, 3, 3, ENTRY_PC + (mode == OTHER_EXIT && pass ? 32 : 16));
            }
            assert(!d.activity.probe.pc && !d.activity.probe.gap);
            assert(h->pc == (mode <= IRREGULAR || mode == EXPIRED ? ENTRY_PC : NULL));
            assert(h->stable == (run && mode < IRREGULAR));
            assert(h->overlap == (run && (mode == FRESH || mode == IRREGULAR)));
        }
        /* Both samples include the issue floor, paid even if
         * the next loop starts with a different register value. */
        assert(d.activity.sum.excess_x4 == 20 && d.activity.sum.pressure_x128 == 604);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        d.locality.next = d.instructions;
        tls_callback(&d, (int)tag, 6, ENTRY_PC);
        assert(d.activity.periodic_pending == (mode < IRREGULAR));
        unsigned extra = mode == FRESH || mode == IRREGULAR ? 5 : 10;
        assert(d.activity.sum.excess_x4 == 20 + extra);
        assert(d.activity.sum.pressure_x128 == 604 + ((1 + extra) * 128 + 3) / 6 + 67);
        assert(!d.activity.sum.addresses && !d.activity.stream_word && !d.activity.exit_word);

        /* A new observation of an overlong gap at this PC invalidates
         * the prior result immediately. Preserve an unrelated entry. */
        if (mode == FRESH) {
            d.activity.period.pc = ENTRY_PC + 32;
            d.activity.probe = (loop_probe_t){.pc = ENTRY_PC, .desc = tag,
                                              .word = word, .gap = 9};
            follow_loop(&d, ENTRY_PC, tag);
            assert(!h->pc && !d.activity.probe.pc && d.activity.period.pc == ENTRY_PC + 32);
        }
    }
}

static void check_period_companion(byte *routine) {
    thread_data_t d = {0};
    activity_state_t *s = &d.activity;
    uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 5;
    app_pc first = ENTRY_PC, second = first + 16;
    for (unsigned step = 0; step < 4; ++step) {
        app_pc pc = step == 0 || step == 2 ? first : second;
        s->sum.blocks = 10 + step;
        s->probe = (loop_probe_t){ .pc = pc, .other = pc == first ? second : first,
            .desc = desc, .first_visits = 4, .first_repeats = 5, .first_gap = 6,
            .visits = step == 2 ? 8 : 6, .repeats = 3, .gap = 4 };
        follow_loop(&d, pc + 4, desc);
        assert(!s->probe.pc);
        assert(s->period.pc == pc || step == 2);
        assert(recent_loop(branch_period(s, first), first, desc, 0, 20) == (step <= 1));
        assert(recent_loop(branch_period(s, second), second, desc, 0, 20) == (step >= 1));
    }
    assert(s->period.pc == second && !s->companion.pc);
    assert(recent_loop(&s->period, second, desc, 0, 13 + 512));
    assert(!recent_loop(&s->period, second, desc, 0, 13 + 513));
    s->period = (loop_history_t){.pc = first, .desc = desc};
    s->companion = (loop_history_t){.pc = second, .desc = desc};
    s->probe = (loop_probe_t){.pc = second, .desc = desc, .gap = 1, .first_gap = 1,
                              .visits = 32, .checking = true};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, -1, routine);
    follow_loop(&d, second, desc);
    assert(!s->companion.pc && s->period.pc == first && !s->probe.pc);

    /* A tie in both traversals is neutral. Do not start a pair, extend
     * its lifetime, or keep it across a conflicting path or partner. */
    for (unsigned j = 0; j < 6; ++j) {
        s->sum.blocks = 350;
        s->period = (loop_history_t){ .pc = j ? first : NULL, .desc = desc,
            .partner = second, .word = 1, .at = 100 };
        s->probe = (loop_probe_t){ .pc = first, .other = j == 2 ? second + 32 : second,
            .desc = desc, .word = j == 3 ? 2 : 1, .first_visits = 4,
            .visits = 4, .first_gap = 6, .gap = j == 4 ? 7 : 6,
            .first_repeats = 4, .repeats = j == 5 ? 3 : 4 };
        follow_loop(&d, first + 4, desc);
        assert(!s->probe.pc && s->period.pc == (j == 1 ? first : NULL));
        if (j == 1) {
            assert(recent_loop(&s->period, first, desc, 1, 612));
            assert(!recent_loop(&s->period, first, desc, 1, 613));
        }
    }
    /* The current pair cannot reuse evidence for a third loop. */
    s->period.partner = second + 16;
    s->probe = (loop_probe_t){.pc = second, .other = first, .desc = desc,
                              .first_visits = 3, .first_repeats = 4, .first_gap = 5,
                              .visits = 4, .repeats = 3, .gap = 4};
    follow_loop(&d, second + 4, desc);
    assert(s->period.pc == second && s->period.partner == first && !s->companion.pc);
}

static void check_loop_periods(byte *routine) {
    const uint32_t desc = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 5;
    enum { PAIRED, EQUAL, FIXED, OTHER, NO_SELF, VARY_PATH, LIMIT, OVER, LAST };
    for (int k = PAIRED; k < LAST; ++k) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        unsigned i = branch_slot(ENTRY_PC);
        tables.history[i].from = tables.history[i].to = ENTRY_PC;
        tls_callback(&d, (int)desc, 5, ENTRY_PC);
        assert(d.activity.probe.pc == ENTRY_PC);
        for (int pass = 0; pass < 2 && d.activity.probe.pc; ++pass) {
            app_pc other = ENTRY_PC + (pass && k == OTHER ? 32 : 16);
            int gap = 3 + pass * (k == PAIRED ? -1 : k == FIXED ? 0 : 1);
            int length = (k >= LIMIT ? 27 + (k == OVER) : 5) + pass * (k != FIXED);
            for (int j = 0; j < gap && d.activity.probe.pc; ++j) {
                bool extra = k == VARY_PATH && j == 3;
                tls_callback(&d, k == NO_SELF ? 5 : (int)desc, 5, extra ? other + 4 : other);
            }
            for (int j = 0; j < length && d.activity.probe.pc; ++j)
                tls_callback(&d, (int)desc, 5, ENTRY_PC);
        }
        if (d.activity.probe.pc)
            tls_callback(&d, 1, 1, ENTRY_PC + 16);
        bool periodic = k == PAIRED || k == EQUAL || k == LIMIT;
        assert(!!d.activity.period.pc == periodic && !d.activity.probe.pc);
        assert(d.activity.sum.blocks == 1 && d.activity.sum.changes == 1);
        assert(d.activity.sum.branch_pairs == 1 && !d.activity.sum.periodic_changes);
        /* Only the next regular sample can use the observed period.
         * Both raw branch counts must be the same in all arms. */
        d.locality.next = d.instructions;
        tls_callback(&d, (int)desc, 5, ENTRY_PC);
        assert(d.activity.periodic_pending == periodic);
        tls_callback(&d, (int)desc, 5, ENTRY_PC);
        assert(d.activity.sum.blocks == 2 && d.activity.sum.changes == 2);
        assert(d.activity.sum.branch_pairs == 2 && d.activity.sum.periodic_changes == (unsigned)periodic);
        assert(!d.activity.periodic_pending && !d.activity.pending);
    }
    activity_counts_t total = {0}, one = {.blocks=1, .branch_pairs=1, .periodic_changes=1};
    assert(!add_activity(&total, &one) && !total.blocks);
    one.changes = 1;
    assert(add_activity(&total, &one) && total.periodic_changes == 1);
    total.periodic_changes = UINT64_MAX;
    assert(!add_activity(&total, &one) && total.blocks == 1 && total.changes == 1);
}

/* A long block can issue independent divide and table operations.
 * Compare every position of the divide window, including its end. */
static void check_division_lookups(void *ctx, byte *routine) {
    enum { MATCH, LEA, COMPLEX, THREE, SHORT, CHAIN, SIGNED, STALE_HIGH, NO_READ, KILLED,
           STACK, CLOBBER, PARTIAL, FENCE, RMW, META };
    for (int mode = MATCH; mode <= META; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        unsigned divs = mode == THREE ? 3 : 2;
        unsigned count = 4 * ACT_DIVIDE_INTERVAL * divs - (mode == SHORT);
        opnd_t eax = opnd_create_reg(DR_REG_EAX), edx = opnd_create_reg(DR_REG_EDX);
        opnd_t divisor = opnd_create_reg(DR_REG_EBX);
        opnd_t out = opnd_create_reg(DR_REG_R9D);
        for (unsigned i = 0; i < divs; ++i) {
            opnd_t src = opnd_create_reg(i && mode == CHAIN ? DR_REG_EDX : DR_REG_ECX);
            if (mode == LEA || mode == COMPLEX)
                instrlist_append(bb, INSTR_CREATE_lea(ctx, eax,
                    opnd_create_base_disp(DR_REG_RSI, i || mode == COMPLEX ? DR_REG_RCX : DR_REG_NULL,
                                          i || mode == COMPLEX ? 2 : 0, 8*(i+1), OPSZ_lea)));
            else
                instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, eax, src));
            if (!i || mode != STALE_HIGH)
                instrlist_append(bb, INSTR_CREATE_xor(ctx, edx, edx));
            instrlist_append(bb, mode == SIGNED ? INSTR_CREATE_idiv_4(ctx, divisor)
                                                 : INSTR_CREATE_div_4(ctx, divisor));
            if (i && mode == KILLED)
                instrlist_append(bb, INSTR_CREATE_inc(ctx, edx));
            opnd_t mem = opnd_create_base_disp(mode == STACK ? DR_REG_RSP : DR_REG_R8,
                                                i && mode == NO_READ ? DR_REG_RAX : DR_REG_RDX,
                                                4, 0, OPSZ_4);
            instrlist_append(bb, mode == RMW ? INSTR_CREATE_inc(ctx, mem)
                                              : INSTR_CREATE_add(ctx, out, mem));
            if (mode == FENCE)
                instrlist_append(bb, INSTR_CREATE_lfence(ctx));
        }
        if (mode == CLOBBER)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, divisor));
        if (mode == PARTIAL)
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_DL)));
        if (mode == META)
            instrlist_meta_append(bb, INSTR_CREATE_label(ctx));
        unsigned n = 2;
        for (instr_t *p = instrlist_first_app(bb); p; p = instr_get_next_app(p))
            ++n;
        for (; n < count; ++n)
            instrlist_append(bb, INSTR_CREATE_nop(ctx));
        instrlist_append(bb, INSTR_CREATE_dec(ctx, opnd_create_reg(DR_REG_R10D)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + 128)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, count, ENTRY_PC, true, &word);
        assert(((desc >> ACT_DIV) & 3) == divs);
        bool qualifies = mode <= THREE;
        assert(((word & ACT_FIRST_STREAM) == ACT_DENSE) == (mode <= CHAIN));
        if (mode <= CHAIN) {
            unsigned origin = (mode == LEA || mode == COMPLEX) ? STREAM_NULL : DR_REG_RCX - DR_REG_RAX;
            assert(word == (ACT_DENSE | divs | ACT_MOD32 | (2u << ACT_SCALE) |
                            (origin << ACT_BASE) | ((DR_REG_RBX - DR_REG_RAX) << ACT_INDEX) |
                            (mode == CHAIN ? 0 : ACT_DIV_INDEPENDENT)));
            for (unsigned k = 0; k <= 16; ++k) {
                activity_tables_t t = {0};
                thread_data_t d = {.activity.tables = &t, .instructions = count, .locality.next = k,
                                   .locality.phase = 1};
                reg_t slots[RAW_TLS_LIVE_SLOTS];
                tls_slots_for(slots, &d, 0, routine);
                slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
                observe_activity(&d, desc, ENTRY_PC, true, count);
                assert(d.activity.sum.divides == (k < 16 ? divs : 0));
                assert(d.activity.sum.overlapped_divides == (unsigned)(k < ACT_DIVIDE_INTERVAL && qualifies));
                assert(d.activity.sum.pressure_x128 == (128*(1+2*divs)+count/2)/count);
                assert(!d.activity.sum.excess_x4 && !d.activity.sum.addresses && !d.activity.stream_word);
            }
        }
        if (mode == LEA) {
            /* When LEA wraps, ignoring its displacement can make a
             * one-element hop look wider than the entire table. */
            activity_tables_t t = {0};
            thread_data_t d = {.activity.tables = &t, .instructions = count, .locality.phase = 1};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            reg_t *saved = (reg_t *)d.boundary_stack_top;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            saved[-11] = 196608;
            for (unsigned k = 0; k < 4; ++k) {
                saved[-5] = k & 1 ? 0 : UINT32_MAX;  /* RSI */
                observe_activity(&d, desc, ENTRY_PC, true, count);
                assert(!d.activity.index_site.pc);
            }
        }
        if (mode == MATCH || mode == CHAIN) {
            /* The first two displacements confirm a run. Moving past
             * a multiple of the divisor alone is a one-element step. */
            activity_tables_t t = {0};
            thread_data_t d = {.activity.tables = &t, .instructions = count, .locality.phase = 1};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            reg_t *saved = (reg_t *)d.boundary_stack_top;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            unsigned rem[] = {0,8192,16384,32767,32768,40960,49152,57344,65536,73728,81920};
            unsigned cycles[] = {0,0,8,8,0,0,8,0,0,0,0};
            for (unsigned k = 0; k < sizeof(rem)/sizeof(rem[0]); ++k) {
                saved[-11] = UINT64_C(0x100000000) | (k == 7 ? 0u : k == 8 ? 1u << 16 : 1u << 15);
                slots[RAW_TLS_SPILL_RCX] = UINT64_C(0x1234567800000000) | rem[k];
                if (k == 10)
                    d.activity.sum.blocks += 8;
                uint64_t before = d.activity.sum.pressure_x128;
                observe_activity(&d, desc, ENTRY_PC, true, count);
                assert(d.activity.sum.pressure_x128 - before ==
                       (128*5 + count/2)/count + (128 * 4 * cycles[k] + count/2)/count);
                assert(!d.activity.sum.addresses && !d.activity.stream_word);
            }
        }
        activity_tag(ctx, bb, count, ENTRY_PC, false, &word);
        assert(word == divs);
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* A sampled unsigned division may exchange its two inputs through a
 * range check. Both the data and the instruction sequence must agree. */
static void check_exchange(void *ctx, byte *routine) {
    const uint32_t body = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | (1u << ACT_DIV) | 5;
    const uint32_t head = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 5;
    enum { NARROW, WIDE, SIGNED, REPLACED, QUOTIENT, INVERTED, SELF, PARTIAL, LOST_HIGH };
    for (unsigned mode = NARROW; mode <= LOST_HIGH; ++mode) {
        /* Clear EDX, divide by R15D or R15, copy R15 to RAX, test RDX. */
        byte text[32] = {0};
        byte *code = text + 16;
        memcpy(code, "\x31\xd2\x41\xf7\xf7\x4c\x89\xf8\x48\x85\xd2\x75\xe4", 13);
        if (mode == WIDE || mode == LOST_HIGH) code[2] = 0x49;
        if (mode == SIGNED) code[4] = 0xff;
        if (mode == REPLACED) code[7] = 0xf0;
        if (mode == QUOTIENT) code[10] = 0xc0;
        if (mode == INVERTED) code[11] = 0x74;
        if (mode == SELF) code[12] = 0xf3;
        if (mode == PARTIAL) code[0] = 0x30;
        if (mode == LOST_HIGH) code[5] = 0x44;
        instrlist_t *bb = instrlist_create(ctx);
        byte *pc = code;
        for (unsigned j = 0; j < 5; ++j) {
            instr_t *in = instr_create(ctx);
            pc = decode(ctx, pc, in);
            assert(pc);
            instrlist_append(bb, in);
        }
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, 5, code, true, &word);
        instrlist_clear_and_destroy(ctx, bb);
        if (mode > WIDE) {
            assert(!guarded_compute(word));
            continue;
        }
        unsigned reg = mode == NARROW ? 31u : 15u;
        assert(desc == body);
        assert(word == (ACT_COMPUTE | (598u << ACT_BASE) | ACT_DENSE | (reg << ACT_DENSE_SHIFT)));
        enum { RETURN, HIGH, ZERO, RESET, WRONG, ABOVE, READ, INTERRUPT, OTHER };
        for (unsigned k = RETURN; k <= OTHER; ++k) {
            activity_tables_t tables = {0};
            thread_data_t d = {.activity.tables = &tables};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, -1, routine);
            reg_t *top = (reg_t *)d.boundary_stack_top;
            top[-16] = 13;
            top[-2] = 21;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            tls_callback(&d, (int)body, 5, ENTRY_PC);
            assert(d.activity.sum.pressure_x128 == 624 && d.activity.sum.divides == 1);
            assert(d.activity.probe.gap == 1 && d.activity.probe.divisor == 13);
            top[-2] = 13;
            top[-4] = k == ZERO ? 0 : k == ABOVE ? 14 : 8;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(k == READ) << 32;
            if (k == INTERRUPT)
                d.locality.next = d.instructions;
            tls_callback(&d, (int)head, 5, ENTRY_PC + 48);
            if (k == ZERO || k == ABOVE || k == READ || k == INTERRUPT) {
                assert(!d.activity.probe.gap && !d.activity.probe.value);
                continue;
            }
            assert(d.activity.probe.gap == 2 && d.activity.probe.value == 426);
            top[-16] = k == WRONG ? 7 : k == HIGH ? 8 + (UINT64_C(1) << 32) : 8;
            if (k == RESET)
                top[-2] = 21;
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
            tls_callback(&d, (int)body, 5, k == OTHER ? ENTRY_PC + 96 : ENTRY_PC);
            unsigned value = k == RETURN || (k == HIGH && mode == NARROW) ? 1050 : 624;
            assert(!d.activity.probe.gap && !d.activity.probe.value);
            assert(d.activity.sum.pressure_x128 == value && d.activity.sum.blocks == 1);
            assert(d.activity.sum.divides == 1 && !d.activity.sum.addresses && !d.replay_error);
        }
    }
}

/* The residual belongs to one sampled block. A second site, another
 * observation or a changed descriptor cancels it, even with the same PC. */
static void check_guarded_returns(byte *routine) {
    const uint32_t body = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 3;
    const uint32_t guard = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
    const uint32_t word = ACT_COMPUTE | (341u << ACT_BASE) | ACT_DENSE | (29u << ACT_DENSE_SHIFT);
    assert(register_compute(word) && register_compute(ACT_COMPUTE | (341u << ACT_BASE)));
    assert(!register_compute(word | 1) && !register_compute(word | ACT_EXIT));
    assert(!guarded_compute(word & ~ACT_FIRST_STREAM));
    enum { BACK, CHANGED, NEW_SITE, NEW_WORD, WRONG_GUARD, SELF, INTERRUPTED, UNCHANGED, PERIODIC, SATURATED };
    for (int k = BACK; k <= SATURATED; ++k) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        if (k >= UNCHANGED) {
            /* A changed exit uses 1536 more units, leaving just 128. */
            unsigned i = branch_slot(ENTRY_PC);
            d.activity.variable_fragment = true;
            tables.circuit[0] = (activity_site_t){ENTRY_PC, body, word};
            tables.member[i] = 1;
            tables.history[i].from = ENTRY_PC;
            tables.history[i].to = ENTRY_PC + (k == UNCHANGED ? 16 : 128);
        }
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        tls_callback(&d, (int)body, 3, ENTRY_PC);
        assert(d.activity.sum.pressure_x128 == 384 && d.activity.pending == ENTRY_PC);
        assert(d.activity.probe.gap == 1 && live_room(&d) == -1);
        if (k == PERIODIC)
            d.activity.periodic_pending = true;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(k == WRONG_GUARD ? ACT_LATCH : ACT_PARITY) << 32;
        if (k == INTERRUPTED)
            d.locality.next = d.instructions;
        tls_callback(&d, (int)guard, 2, k == SELF ? ENTRY_PC : ENTRY_PC + 16);
        if (k == WRONG_GUARD || k == SELF || k == INTERRUPTED) {
            assert(!d.activity.probe.gap && !d.activity.probe.value);
            assert(d.activity.sum.blocks == 1u + (k == INTERRUPTED));
            continue;
        }
        assert(d.activity.probe.gap == 2 && live_room(&d) == -1);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(k == NEW_WORD ? word ^ (1u << ACT_BASE) : word) << 32;
        tls_callback(&d, (int)(k == CHANGED ? body ^ (1u << ACT_BASE) : body), 3,
                     k == NEW_SITE ? ENTRY_PC + 32 : ENTRY_PC);
        assert(!d.activity.probe.gap && !d.activity.probe.pc && !d.activity.probe.value);
        unsigned expected = k == SATURATED ? PRESSURE_LIMIT :
                            (k == BACK || k == UNCHANGED || k == PERIODIC) ? 384 + 464 : 384;
        assert(d.activity.sum.pressure_x128 == expected && d.activity.sum.blocks == 1);
        assert(d.instructions == 8 && !d.activity.sum.addresses && !d.replay_error);
    }
}

/* Changing upper bits can leave an identical scaled offset. The
 * incoming and outgoing row numbers must agree before multiplication. */
static void check_fixed_returns(byte *routine) {
    const uint32_t body = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 8;
    const uint32_t guard = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
    const uint32_t word = ACT_FIXED_ROW | (15u << ACT_BASE) | (63u << ACT_INDEX) | 1;
    enum { VALID, SHORT, WRAPPED, LOST, EXTRA, OTHER, READ, RESAMPLED, RESTART };
    for (unsigned k = VALID; k <= RESTART; ++k) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        reg_t *row = (reg_t *)d.boundary_stack_top - 16;
        *row = 1u << 18;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        tls_callback(&d, (int)body, 8, ENTRY_PC);
        assert(d.activity.link.site.pc == ENTRY_PC && d.activity.link.row_bytes == 64);
        assert(d.activity.link.origin == (1u << 24) && d.activity.sum.pressure_x128 == 48);
        *row = 0;
        slots[RAW_TLS_BOUNDARY_COUNT] = 0;
        tls_callback(&d, (int)(guard + 1), 3, ENTRY_PC + 64);
        assert(d.activity.link.gap == 3 && d.activity.link.site.pc == ENTRY_PC);
        if (k == LOST)
            *row = UINT64_C(1) << 58;
        if (k == RESTART)
            d.restart_pc = ENTRY_PC;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(k == READ) << 32;
        if (k != SHORT)
            follow_link(&d, ENTRY_PC + 32, guard, k == RESAMPLED);
        if (k == EXTRA)
            follow_link(&d, ENTRY_PC + 48, guard, false);
        if (k == LOST || k == READ || k >= RESAMPLED || k == EXTRA) {
            assert(!d.activity.link.site.pc && !d.activity.sum.load_delay_x4);
            continue;
        }
        assert(d.activity.link.gap == (k == SHORT ? 3u : 5u));
        *row = k == WRAPPED ? UINT64_C(1) << 58 : 0;
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(k == OTHER ? word ^ (1u << ACT_INDEX) : word) << 32;
        follow_link(&d, ENTRY_PC, body, false);
        assert(!d.activity.link.site.pc && !d.replay_error);
        assert(d.activity.sum.load_delay_x4 == (k == VALID || k == SHORT ? 256u : 0u));
    }
}

static void check_divide_latch(void *ctx, byte *routine) {
    /* Neither a fresh dividend nor a branch using old flags proves
     * that the body is followed by a plain counter latch. */
    for (unsigned i = 0; i < 6; ++i) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t c = opnd_create_reg(i == 2 ? DR_REG_EAX : i == 3 ? DR_REG_EDX : DR_REG_ECX);
        if (i == 1)
            instrlist_append(bb, INSTR_CREATE_sub(ctx, c, OPND_CREATE_INT8(3)));
        else if (i == 4)
            instrlist_append(bb, XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_EAX), c));
        else
            instrlist_append(bb, INSTR_CREATE_dec(ctx, c));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, i == 5 ? OP_jl : OP_jne, opnd_create_pc(ENTRY_PC)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC + 16);
        uint32_t mark;
        activity_tag(ctx, bb, 2, ENTRY_PC + 16, true, &mark);
        assert(mark == (i < 2 ? ACT_LATCH : (ACT_TARGET | (496u << ACT_BASE))));
        instrlist_clear_and_destroy(ctx, bb);
    }
    const uint32_t body = ACT_TAG | ACT_NO_ADDRESS | (1u << ACT_DIV) | 5;
    const uint32_t latch = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
    const uint32_t word = ACT_DIV_TAIL | ACT_DENSE | (127u << ACT_DENSE_SHIFT) | (4u << 20);
    enum { BACK, EXIT, CHANGED, CHANGED_WORD, WRONG_LATCH, REPLACED, INTERRUPTED, MISSING, LAST };
    for (int k = BACK; k < LAST; ++k) {
        activity_tables_t tables = {0};
        thread_data_t d = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, -1, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32;
        tls_callback(&d, (int)body, 5, ENTRY_PC);
        assert(d.activity.probe.pc == ENTRY_PC && d.activity.probe.gap == 1);
        assert(d.activity.sum.pressure_x128 == 90 && !d.activity.pending && live_room(&d) == -1);
        slots[RAW_TLS_BOUNDARY_COUNT] = k == REPLACED ? 0 : (uint64_t)ACT_LATCH << 32;
        if (k == INTERRUPTED)
            d.locality.next = d.instructions;
        tls_callback(&d, k == WRONG_LATCH ? 2 : (int)latch, 2, k == MISSING ? NULL : ENTRY_PC + 16);
        if (k >= WRONG_LATCH) {
            assert(!d.activity.probe.gap && !d.activity.probe.value);
            assert(d.activity.sum.blocks == 1u + (k == INTERRUPTED));
            continue;
        }
        assert(d.activity.probe.gap == 2 && live_room(&d) == -1);
        slots[RAW_TLS_BOUNDARY_COUNT] = k == CHANGED_WORD ? 0 : (uint64_t)word << 32;
        uint32_t ret = k == CHANGED ? body | (2u << ACT_DIV) : body;
        tls_callback(&d, (int)ret, 5, k == EXIT ? ENTRY_PC + 32 : ENTRY_PC);
        assert(!d.activity.probe.pc && !d.activity.probe.gap && !d.activity.probe.value);
        assert(d.instructions == 12 && d.activity.sum.blocks == 1 && d.activity.sum.divides == 1);
        assert(d.activity.sum.pressure_x128 == (k == BACK ? PRESSURE_LIMIT : 90u));
        assert(!d.activity.sum.branch_pairs && !d.activity.sum.addresses && !d.replay_error);
    }
    /* A single moving input leaves room in the second field. Preserve
     * its address and the fourth division's pressure independently. */
    {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t a = opnd_create_reg(DR_REG_EAX), d = opnd_create_reg(DR_REG_EDX);
        for (unsigned i = 0; i < 4; ++i) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, a, OPND_CREATE_MEM32(DR_REG_RSI, 4*i)));
            instrlist_append(bb, INSTR_CREATE_xor(ctx, d, d));
            instrlist_append(bb, INSTR_CREATE_div_4(ctx, opnd_create_reg(DR_REG_EBX)));
        }
        instrlist_append(bb, INSTR_CREATE_add(ctx, opnd_create_reg(DR_REG_RSI), OPND_CREATE_INT8(16)));
        instrlist_append(bb, INSTR_CREATE_dec(ctx, opnd_create_reg(DR_REG_ECX)));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        uint32_t mark;
        uint32_t tag = activity_tag(ctx, bb, 15, ENTRY_PC, true, &mark);
        assert((mark & 255) == 4 && (mark & ACT_FIRST_STREAM));
        assert(((mark >> 12) & ACT_DENSE_MASK) == ACT_DENSE);
        activity_tables_t tables = {0};
        thread_data_t d1 = {.activity.tables = &tables};
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d1, -1, routine);
        slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)mark << 32;
        tls_callback(&d1, (int)tag, 15, ENTRY_PC);
        assert(d1.activity.stream_word == (mark & 0xfffff));
        assert(d1.activity.sum.addresses == 1 && d1.activity.sum.divides == 3);
        assert(d1.activity.sum.excess_x4 == 65 && d1.activity.sum.pressure_x128 == 807);
        instrlist_clear_and_destroy(ctx, bb);
    }
    /* Even a two-stream descriptor with a high bit in each five-bit
     * register field cannot have a zero-extended null base. */
    byte origins[16];
    for (int i = 0; i < 16; ++i)
        origins[i] = STREAM_NARROW | i;
    for (reg_id_t r = DR_REG_RAX; r <= DR_REG_R15; ++r) {
        if (r == DR_REG_RSP)
            continue;
        opnd_t op = opnd_create_base_disp(r, r, 4, 0, OPSZ_4);
        unsigned stream = stream_expression(op, origins, UINT32_MAX);
        assert(stream && ((stream << 8) & ACT_DENSE_MASK) != ACT_DENSE);
    }
}

static void check_activity_counts(void *ctx, byte *routine) {
    instrlist_t *bb = instrlist_create(ctx);
    for (int i = 0; i < 250; ++i)
        instrlist_append(bb, INSTR_CREATE_nop(ctx));
    for (int i = 0; i < 4; ++i)
        instrlist_append(bb, INSTR_CREATE_div_1(ctx, opnd_create_reg(DR_REG_BL)));
    instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC + 16)));
    instr_set_translation(instrlist_first(bb), ENTRY_PC);
    uint32_t reads;
    uint32_t desc = activity_tag(ctx, bb, 255, ENTRY_PC, true, &reads);
    /* The fourth divide adds 32 quarter cycles spread over 255
     * instructions. It consumes one step of 16 in the pressure sum. */
    const uint32_t dense = ACT_DENSE | (1u << ACT_DENSE_SHIFT);
    assert(reads == dense && !(reads & 255));
    assert((desc >> 30) == 2 && (desc & 255) == 255);
    assert(activity_tag(ctx, bb, 255, NULL, true, &reads) == 255 && !reads);
    /* Long blocks still contribute to pressure. Prefetch hints may supply
     * an address but only the load and RET count as reads here. */
    instrlist_prepend(bb, INSTR_CREATE_prefetcht0(ctx, OPND_CREATE_MEM8(DR_REG_RAX, 0)));
    assert(activity_tag(ctx, bb, 256, ENTRY_PC, true, &reads) == 256 && !reads);
    instrlist_prepend(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_EAX),
                                             OPND_CREATE_MEM32(DR_REG_RDX, 0)));
    instrlist_append(bb, INSTR_CREATE_ret(ctx));
    assert(activity_tag(ctx, bb, 258, ENTRY_PC, true, &reads) == 258 && reads == 2);
    instrlist_clear_and_destroy(ctx, bb);
    thread_data_t d = {0};
    activity_tables_t tables = {0};
    d.activity.tables = &tables;
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, -1, routine);
    /* Two equal successors then one change. A forced successor consumes
     * the pending branch without starting a second sample. */
    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)dense << 32;
    for (int i = 0; i < 3; ++i) {
        d.locality.next = 0;
        tls_callback(&d, (int)desc, 255, ENTRY_PC);
        assert(d.activity.pending == ENTRY_PC && live_room(&d) < 0);
        tls_callback(&d, 1, 1, ENTRY_PC + (i < 2 ? 16 : 32));
        assert(!d.activity.pending && live_room(&d) >= 0);
    }
    tls_callback(&d, 256, 256, ENTRY_PC);
    assert(d.instructions == 1024 && !d.counter_overflows && !d.locality.pending_pc);
    activity_counts_t s = d.activity.sum;
    assert(s.blocks == 3 && s.branch_pairs == 2 && s.changes == 1);
    assert(s.divides == 9 && !s.indirect && !s.addresses && !s.excess_x4);
    assert(s.pressure_x128 == 3 * 17);
    slots[RAW_TLS_BOUNDARY_COUNT] = 0;

    /* One cycle per loop iteration, two instructions of issue cost. */
    bb = instrlist_create(ctx);
    instrlist_append(bb, INSTR_CREATE_add(ctx, opnd_create_reg(DR_REG_RAX), OPND_CREATE_INT8(1)));
    instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
    instr_set_translation(instrlist_first(bb), ENTRY_PC);
    desc = activity_tag(ctx, bb, 2, ENTRY_PC, true, &reads);
    assert(reads == ACT_REGISTER_LOOP);
    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)reads << 32;
    instrlist_clear_and_destroy(ctx, bb);
    d.locality.next = 0;
    tls_callback(&d, (int)desc, 2, ENTRY_PC);
    assert(d.activity.sum.excess_x4 == 2 && d.activity.pending == ENTRY_PC);
    assert(d.activity.sum.pressure_x128 == 3 * 17 + 192);
    restoring = &d;
    code_replay(ctx, DR_DURANTE_REPLAY_ENTRY, NULL, ENTRY_PC);
    restoring = NULL;
    assert(!d.activity.pending && !d.replay_error && d.instructions == 1026);

    /* This sampled branch reaches 4096. Its forced successor publishes only
     * the completed work and must arm the earlier of the next two deadlines. */
    memset(&tables, 0, sizeof(tables));
    d = (thread_data_t){.instructions = 4094, .activity.tables = &tables,
                        .locality = {.next = 4094, .phase = UINT32_C(0xc0000000)}};
    tls_slots_for(slots, &d, -1, routine);
    live_work_t page = {.ready = 1};
    live_work = &page;
    tls_callback(&d, (int)desc, 2, ENTRY_PC);
    assert(d.instructions == 4096 && !page.instructions && !d.published_instructions);
    assert(d.activity.pending == ENTRY_PC && live_room(&d) < 0 && d.locality.next == 8446);
    uint32_t phase = d.locality.phase;
    tls_callback(&d, 1, 1, ENTRY_PC + 16);
    assert(page.instructions == 4096 && d.published_instructions == 4096 && !page.invalid);
    assert(d.instructions == 4097 && d.fast_until == 8193 && live_room(&d) == 4095);
    assert(!d.activity.pending && d.activity.sum.blocks == 1);
    assert(d.locality.next == 8446 && d.locality.phase == phase);
    live_work = NULL;

    activity_counts_t total = {.blocks = UINT64_MAX / 2, .excess_x4 = UINT64_MAX}, before = total;
    activity_counts_t next = {.blocks = 1, .excess_x4 = 1};
    assert(!add_activity(&total, &next) && !memcmp(&total, &before, sizeof(total)));
    next = (activity_counts_t){.blocks = 1, .pressure_x128 = PRESSURE_LIMIT + 1};
    assert(!add_activity(&total, &next) && !memcmp(&total, &before, sizeof(total)));
    next.pressure_x128 = PRESSURE_LIMIT;
    assert(add_activity(&total, &next) && total.pressure_x128 == PRESSURE_LIMIT);
    total.pressure_x128 = UINT64_MAX;
    before = total;
    assert(!add_activity(&total, &next) && !memcmp(&total, &before, sizeof(total)));

    /* Saturate a two-instruction descriptor, then sample an untagged
     * block with a nonzero load count (the upper half is independent). */
    d = (thread_data_t){.activity.tables = &tables};
    tls_slots_for(slots, &d, -1, routine);
    tls_callback(&d, (int)(desc | (127u << ACT_EXCESS)), 2, ENTRY_PC);
    assert(d.activity.sum.pressure_x128 == PRESSURE_LIMIT);
    d.locality.next = 0;
    slots[RAW_TLS_BOUNDARY_COUNT] = UINT64_C(1) << 32;
    tls_callback(&d, 3, 3, ENTRY_PC + 16);
    assert(d.activity.sum.pressure_x128 == PRESSURE_LIMIT + 128);
}

/* Exercise both halves through actual stores, including an unsettled charge
 * when a write completes and replay gives back its two trailing instructions. */
static void check_tls_word(void *ctx, byte *entry, byte *routine, byte *copy) {
    byte *write = copy + 2 * SEQUENCE_BYTES;
    tls_executable(false);
    packed_checkpoint_template = NULL; /* This harness switches layouts. */
    for (int i = 0; i < 3; ++i) {
        instrlist_t *bb = instrlist_create(ctx);
        instr_t *ret = INSTR_CREATE_ret(ctx);
        instrlist_append(bb, ret);
        byte *start = copy + i * SEQUENCE_BYTES;
        if (start == write)
            assert(insert_write_checkpoint(ctx, bb, ret, ENTRY_PC + 2, ENTRY_PC + 7, 3, true));
        else
            insert_flat_live_charge(ctx, bb, ret, INT32_MAX, ENTRY_PC, i == 1);
        byte *end = instrlist_encode(ctx, bb, start, true);
        assert(end && end <= start + SEQUENCE_BYTES && end[-1] == 0xc3);
        if (start == write)
            assert(decode_next_pc(ctx, start) == end - 1);
        instrlist_clear_and_destroy(ctx, bb);
    }
    packed_checkpoint_template = NULL;
    tls_executable(true);
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    for (int dead = 0; dead < 2; ++dead) {
        for (int room = -1; room <= 0; ++room) {
            thread_data_t d = {0};
            live_work_t page = {.ready = 1};
            live_work = &page;
            tls_slots_for(slots, &d, room, routine);
            run_with_slots(copy + dead * SEQUENCE_BYTES, slots);
            assert(d.instructions == INT32_MAX && live_room(&d) == -1);
            assert(d.locality.next >= d.instructions && d.locality.next - d.instructions < 4607);
            assert(d.activity.sum.blocks == 1 && !page.instructions);
            run_with_slots(entry, slots);
            assert(d.instructions == (uint64_t)INT32_MAX + 5 && !d.counter_overflows);
            uint32_t tag = ACT_TAG | ACT_NO_ADDRESS | 5;
            assert(slots[RAW_TLS_BOUNDARY_COUNT] == ((uint64_t)(ACT_RETURN | 1) << 32 | tag));
            assert(page.instructions == INT32_MAX && !page.invalid);
            live_work = NULL;
        }
    }
    thread_data_t d = {0};
    tls_slots_for(slots, &d, 0, routine);
    reg_t previous = slots[RAW_TLS_WRITE] >> 32;
    store_live_room(&d, INT32_MIN);
    assert(live_room(&d) == INT32_MIN && (slots[RAW_TLS_WRITE] >> 32) == previous);
    store_live_room(&d, INT32_MAX);
    assert(live_room(&d) == INT32_MAX && (slots[RAW_TLS_WRITE] >> 32) == previous);
    store_live_room(&d, 0);
    set_fast_until(&d, UINT64_MAX - INT32_MAX);
    assert(live_room(&d) == 0xffffff && (slots[RAW_TLS_WRITE] >> 32) == previous);
    run_with_slots(entry, slots);
    assert(slots[RAW_TLS_WRITE] == 0xffffff - 5);
    set_fast_until(&d, 6); /* Five already charged, one until the boundary. */
    run_with_slots(entry, slots);
    run_with_slots(write, slots);
    uint64_t expected;
    assert(pack_write_checkpoint(ENTRY_PC + 2, ENTRY_PC + 7, 3, &expected));
    assert((slots[RAW_TLS_WRITE] >> 32) == expected && d.instructions == 10 && live_room(&d) >= 0);
    restoring = &d;
    code_replay(ctx, DR_DURANTE_REPLAY_AFTER_WRITE, NULL, ENTRY_PC + 7);
    restoring = NULL;
    assert(d.instructions == 8 && !d.counter_overflows && !d.replay_error);
    assert((slots[RAW_TLS_WRITE] >> 32) == WRITE_WORD_SETTLED && live_room(&d) == -1);
}

static void check_tls_debit_widths(void *ctx) {
    /* A template is shared across block lengths and PCs. Compare to
     * fresh encodings at both signed-byte limits and in both orders. */
    const int counts[] = {1, 128, 129, 127, 255, 2, 256, FLAT_ENTRY_CACHE, 5};
    for (int dead = 0; dead < 2; ++dead) {
        for (unsigned i = 0; i < sizeof(counts) / sizeof(counts[0]); ++i) {
            int n = counts[i];
            app_pc pc = (app_pc)(ptr_uint_t)(UINT64_C(0x1234abcdef00) + 7 * n);
            byte bytes[2][SEQUENCE_BYTES];
            uint length[2];
            for (int side = 0; side < 2; ++side) {
                instrlist_t *bb = instrlist_create(ctx);
                instr_t *ret = INSTR_CREATE_ret(ctx);
                instrlist_append(bb, ret);
                if (side == 0) {
                    insert_flat_live_charge(ctx, bb, ret, n, pc, dead);
                    assert(instr_get_next(instrlist_first(bb)) == ret);
                } else if (dead) {
                    emit_tls_dead_entry(ctx, bb, ret, n, pc, NULL, NULL);
                } else {
                    emit_tls_live_entry(ctx, bb, ret, n, pc, NULL, NULL);
                }
                length[side] = encode_sequence(ctx, bb, bytes[side]);
                instrlist_clear_and_destroy(ctx, bb);
            }
            assert(length[0] == length[1] && !memcmp(bytes[0], bytes[1], length[0]));
        }
    }
}

static void check_tls_live_entries(void *ctx) {
    const bool saved_flat = flat_inline, saved_raw = raw_tls_enabled, saved_tls = tls_live;
    flat_inline = raw_tls_enabled = tls_live = true;
    flat_live_entries[5] = NULL; /* Each process uses one entry layout. */
    const size_t page = (size_t)sysconf(_SC_PAGESIZE);
    tls_page = mmap(NULL, TLS_PAGES * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS,
                    -1, 0);
    assert(tls_page != MAP_FAILED);
    byte *entry = tls_page, *large = tls_page + page / 2, *routine = tls_page + page;
    byte *copy = tls_page + 2 * page;
    /* One cached entry before a ret, and an uncached one. */
    instrlist_t *bb = instrlist_create(ctx);
    instr_t *ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    insert_flat_live_charge(ctx, bb, ret, 5, ENTRY_PC, false);
    assert(instr_get_next(instrlist_first(bb)) == ret);
    byte *end = instrlist_encode(ctx, bb, entry, true);
    assert(end && end <= entry + page / 2 && end[-1] == 0xc3);
    end -= 1;
    instrlist_clear_and_destroy(ctx, bb);
    bb = instrlist_create(ctx);
    ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    insert_flat_live_charge(ctx, bb, ret, FLAT_ENTRY_CACHE + 1, ENTRY_PC, false);
    assert(instr_get_next(instrlist_first(bb)) != ret);
    byte *large_end = instrlist_encode(ctx, bb, large, true);
    assert(large_end && large_end <= routine);
    instrlist_clear_and_destroy(ctx, bb);
    /* The same entry reporting its final RCX in RAX and R11 in RDX. */
    byte *reporting = tls_page + page / 4;
    bb = instrlist_create(ctx);
    ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    instr_t *report = XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_RAX), opnd_create_reg(DR_REG_RCX));
    instrlist_meta_preinsert(bb, ret, report);
    instrlist_meta_preinsert(bb, ret, XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_RDX),
                                                        opnd_create_reg(DR_REG_R11)));
    insert_flat_live_charge(ctx, bb, report, 5, ENTRY_PC, false);
    assert(instrlist_encode(ctx, bb, reporting, true) <= large);
    instrlist_clear_and_destroy(ctx, bb);
    /* The patched copy equals the entry emitted directly at another address. */
    {
        byte direct[SEQUENCE_BYTES];
        instrlist_t *list = instrlist_create(ctx);
        instr_t *read = INSTR_CREATE_ret(ctx); /* Include the same implicit stack read. */
        instrlist_append(list, read);
        emit_tls_live_entry(ctx, list, read, 5, ENTRY_PC, NULL, NULL);
        instrlist_remove(list, read);
        instr_destroy(ctx, read);
        byte *direct_end = instrlist_encode(ctx, list, direct, true);
        instrlist_clear_and_destroy(ctx, list);
        assert(direct_end && direct_end - direct == end - entry);
        assert(!memcmp(direct, entry, (size_t)(direct_end - direct)));
    }
    /* Only the segment reaches its state: no instruction names R11 or a flag,
     * and the slow path leaves through the routine slot. */
    byte *jump = NULL, *fast = NULL, *branch = NULL;
    for (byte *pc = entry; pc < end;) {
        instr_t in;
        instr_init(ctx, &in);
        byte *next = decode(ctx, pc, &in);
        assert(next);
        assert(!(instr_get_arith_flags(&in, DR_QUERY_DEFAULT) & (EFLAGS_READ_6 | EFLAGS_WRITE_6)));
        assert(!instr_uses_reg(&in, DR_REG_R11));
        assert(instr_get_opcode(&in) != OP_jmp && instr_get_opcode(&in) != OP_call);
        if (instr_get_opcode(&in) == OP_jecxz) {
            assert(!branch);
            branch = pc;
            fast = opnd_get_pc(instr_get_target(&in));
        }
        if (instr_get_opcode(&in) == OP_jmp_ind) {
            assert(!jump && is_raw_slot(instr_get_target(&in), RAW_TLS_ROUTINE));
            jump = pc;
        }
        instr_free(ctx, &in);
        pc = next;
    }
    assert(branch && jump && fast && branch < jump && fast > jump && fast < end);
    instrlist_t *list = instrlist_create(ctx);
    emit_tls_boundary_routine(ctx, list);
    byte *routine_end = instrlist_encode(ctx, list, routine, true);
    assert(routine_end && routine_end <= copy);
    instrlist_clear_and_destroy(ctx, list);
    int callbacks = 0;
    for (byte *pc = routine; pc < routine_end;) {
        instr_t in;
        instr_init(ctx, &in);
        byte *next = decode(ctx, pc, &in);
        assert(next && !instr_is_floating(&in));
        for (int i = 0; i < instr_num_dsts(&in); ++i) {
            opnd_t dst = instr_get_dst(&in, i);
            assert(!opnd_is_reg(dst) || reg_is_gpr(opnd_get_reg(dst)));
        }
        if (instr_get_opcode(&in) == OP_mov_imm &&
            opnd_get_immed_int(instr_get_src(&in, 0)) == (ptr_int_t)(void *)charge_boundary_state)
            ++callbacks;
        instr_free(ctx, &in);
        pc = next;
    }
    assert(callbacks == 1);
    tls_executable(true);
    check_tls_word(ctx, entry, routine, copy);
    /* Both paths charge once, clear the write word and keep RCX. The slow
     * path runs the callback, which publishes and re-arms the countdown. */
    for (int slow = 0; slow < 2; ++slow) {
        thread_data_t d;
        memset(&d, 0, sizeof(d));
        d.instructions = d.published_instructions = 4100;
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, slow ? -1 : 9, routine);
        live_work_t page_seen = {.ready = 1, .instructions = 4100};
        live_work = &page_seen;
        reg_t original, rcx, r11;
        assert(syscall(SYS_arch_prctl, ARCH_GET_GS, &original) == 0);
        assert(syscall(SYS_arch_prctl, ARCH_SET_GS, slots) == 0);
        run_entry(reporting, 0x1111, 0x2222, &rcx, &r11);
        assert(syscall(SYS_arch_prctl, ARCH_SET_GS, original) == 0);
        assert(rcx == 0x1111 && r11 == 0x2222);
        settle_live_count(&d);
        assert(d.instructions == 4105 && !d.counter_overflows && !page_seen.invalid);
        if (slow) {
            assert((slots[RAW_TLS_WRITE] >> 32) == WRITE_WORD_SETTLED);
            assert(slots[RAW_TLS_BOUNDARY_COUNT] == (UINT64_C(1) << 32 | 5) && slots[RAW_TLS_BOUNDARY_PC] == (reg_t)ENTRY_PC);
            assert((int32_t)slots[RAW_TLS_WRITE] == 4100 + LIVE_WORK_BATCH - 4105);
        } else {
            assert(slots[RAW_TLS_WRITE] == 4);
            assert(slots[RAW_TLS_BOUNDARY_COUNT] == 0 && slots[RAW_TLS_BOUNDARY_PC] == 0);
        }
        live_work = NULL;
    }
    /* The uncached entry charges its own count. */
    {
        thread_data_t d;
        memset(&d, 0, sizeof(d));
        d.instructions = 50;
        reg_t slots[RAW_TLS_LIVE_SLOTS];
        tls_slots_for(slots, &d, 5000, routine);
        run_with_slots(large, slots);
        settle_live_count(&d);
        assert(d.instructions == 50 + FLAT_ENTRY_CACHE + 1);
        assert((int32_t)slots[RAW_TLS_WRITE] == 5000 - (FLAT_ENTRY_CACHE + 1));
    }
    /* A forked child's segment keeps its parent's countdown; attaching the
     * reset state replaces it, so the first settle charges nothing. */
    {
        thread_data_t d;
        memset(&d, 0, sizeof(d));
        reg_t slots[RAW_TLS_LIVE_SLOTS] = {0};
        slots[RAW_TLS_WRITE] = (UINT64_C(77) << 32) | 3000;
        d.raw_tls_base = (byte *)slots;
        store_live_room(&d, d.room_settled);
        settle_live_count(&d);
        assert(d.instructions == 0 && !d.counter_overflows && slots[RAW_TLS_WRITE] == (UINT64_C(77) << 32));
    }
    for (int phase = 0; phase < 3; ++phase)
        sweep_tls_relocation(ctx, entry, end, copy, branch, fast, jump, routine, phase, entry, 5);
    check_tls_targets(entry, routine);
    check_sample_publication(entry, routine);
    check_tls_dead_entries(ctx, routine, copy);
    check_chain_prefix(ctx, routine);
    check_guarded_chain(ctx, routine);
    check_unrolled_metadata();
    check_parallel_depth(ctx);
    check_field_metadata(ctx);
    check_single_field(ctx);
    check_selected_node(ctx, routine);
    check_pair_reduction(ctx, routine);
    check_carried_selection(ctx, routine);
    check_restart_traces();
    check_narrow_origin();
    check_locality_sites(ctx);
    check_bounded_hops();
    check_chain_ranges();
    check_locality_entries(ctx, routine, copy);
    check_dispatch_entries(ctx, routine, copy);
    check_activity_entries(ctx, routine, copy);
    check_writeback(ctx, routine);
    check_stream_tags(ctx, routine);
    check_paired_reads(ctx, routine);
    check_entry_copies(ctx, routine);
    check_paired_regions(routine);
    check_paired_compute(ctx, routine, copy);
    check_saved_entry(ctx, routine, copy);
    check_tested_entry(ctx, routine, copy);
    check_tested_delay(routine);
    check_gather(ctx, routine);
    check_gather_terminal(ctx);
    check_paired_motion(routine);
    check_update_tags(ctx);
    check_condition_values(ctx);
    check_compact_reads(ctx);
    check_indexed_pointer(ctx);
    check_fill_prefix(ctx);
    check_indexed_write_flow(ctx);
    check_paired_update_flow(ctx);
    check_saved_update_flow(ctx);
    check_indexed_updates(ctx, routine);
    check_update_samples(ctx, routine);
    check_compute_tags(ctx, routine);
    check_integer_issue(ctx, routine);
    check_loop_copies(ctx);
    check_vector_reductions(ctx);
    check_shift_tags(ctx, routine);
    check_rotation_paths(ctx);
    check_computed_vectors(ctx, routine);
    check_row_transfers(ctx);
    check_record_links(ctx, routine);
    check_indexed_choice(ctx, routine);
    check_record_key(ctx, routine);
    check_layered_reads(ctx, routine);
    check_linked_updates(ctx, routine);
    check_parity_branches(ctx, routine);
    check_changed_reads(routine);
    check_sparse_read_groups(routine);
    check_cold_stream_offsets(routine);
    check_mixed_stream_offsets(ctx, routine);
    check_selection_index(ctx, routine);
    check_deferred_activity(routine);
    check_comparison_pages();
    check_comparison_reuse(routine);
    check_neighbor_read(ctx, routine);
    check_store_pair(ctx, routine);
    check_comparison_order(ctx, routine);
    check_memory_comparison(ctx);
    check_read_guards(ctx, routine);
    check_startup_probe(routine);
    check_comparison_arithmetic(ctx);
    check_compared_values(ctx);
    check_distributed_samples(routine);
    check_comparison_keys(ctx);
    check_unkeyed_samples(routine);
    check_adjacent_jumps(routine);
    check_comparison_base(ctx);
    check_ordered_keys(ctx, routine);
    check_exit_update_tag(ctx);
    check_fill_extent();
    check_fill_comparisons(routine);
    check_straight_guards(routine);
    check_comparison_window(routine);
    check_exit_samples(routine);
    check_store_samples(ctx, routine);
    check_tls_rep_deadline(routine);
    check_rep_spans();
    check_rep_reuse();
    check_stream_samples(routine);
    check_secondary_pages(routine);
    check_activity_windows(routine);
    check_activity_regions();
    check_write_regions(routine);
    check_activity_counts(ctx, routine);
    check_loop_probes(routine);
    check_tls_debit_widths(ctx);
    check_loop_periods(routine);
    check_register_restarts(routine);
    check_period_companion(routine);
    check_division_lookups(ctx, routine);
    check_divide_latch(ctx, routine);
    check_guarded_returns(routine);
    check_exchange(ctx, routine);
    check_fixed_returns(routine);
    check_division_tags(ctx);
    check_remainder_inputs(ctx);
    check_loop_deadlines(ctx, routine);
    check_path_deadlines(ctx, routine);
    check_conditional_paths(ctx, routine);
    check_jump_pairs(ctx, routine);
    check_arithmetic_units(ctx);
    check_conditional_destinations(ctx);
    check_select_store(ctx, routine);
    check_carry_and_products(ctx);
    check_repeated_comparisons();
    check_scan_history();
    check_forward_paths(ctx, routine);
    check_split_strides(ctx, routine);
    check_comparison_streams(routine);
    check_shared_read_latch(routine);
    check_split_reads(routine);
    check_branch_circuits(routine);
    check_circuit_spacing(routine);
    check_late_comparisons(routine);
    check_key_stream(routine);
    check_comparison_cost(routine);
    check_shifted_indices(ctx);
    check_split_comparisons(ctx);
    check_record_trace(routine);
    check_record_cost(routine);
    check_link_deadlines(routine);
    check_fixed_rows(ctx);
    check_copied_rows(ctx, routine);
    check_row_progress(routine);
    check_link_reuse();
    check_row_delay();
    check_band_progress();
    check_guarded_gather(ctx, routine);
    check_guarded_rewrite(ctx, routine);
    check_byte_gather(ctx, routine);
    check_gather_rewrite(ctx);
    check_spilled_gather(ctx, routine);
    check_reloaded_gather(ctx, routine);
    check_feedback_shapes(ctx);
    check_feedback_reads(routine);
    check_record_shapes(ctx);
    check_record_returns(routine);
    check_table_loop_shapes(ctx);
    check_table_loop_returns(routine);
    check_tree_shapes(ctx, routine);
    check_tree_loops(ctx, routine);
    check_guarded_branches(routine);
    check_observed_guards();
    check_two_read_guards();
    check_indirect_fragments(routine);
    check_branch_patterns_replay(routine);
    check_lookup_history(routine);
    check_recursive_branches(routine);
    check_indexed_outcomes(routine);
    check_path_limits(routine);
    assert(munmap(tls_page, TLS_PAGES * page) == 0);
    flat_live_entries[5] = NULL;
    flat_inline = saved_flat;
    raw_tls_enabled = saved_raw;
    tls_live = saved_tls;
}

int main(void) {
    void *ctx = dr_standalone_init();
    raw_tls_register = DR_SEG_GS;
    const size_t page = (size_t)sysconf(_SC_PAGESIZE);
    byte *code = mmap(NULL, page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(code != MAP_FAILED);
    /* Every instruction the bundles are encoded from is flag-free. */
    for (int live = 0; live < 2; ++live) {
        instrlist_t *parts = instrlist_create(ctx);
        emit_flat_parts(ctx, parts, NULL, 5, FLAT_ALL, live);
        for (instr_t *ins = instrlist_first(parts); ins; ins = instr_get_next(ins))
            assert(!(instr_get_arith_flags(ins, DR_QUERY_DEFAULT) & (EFLAGS_READ_6 | EFLAGS_WRITE_6)));
        instrlist_clear_and_destroy(ctx, parts);
    }
    instrlist_t *bb = instrlist_create(ctx);
    instr_t *ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    insert_flat_charge(ctx, bb, ret, 5);
    for (instr_t *ins = instrlist_first(bb); ins != ret; ins = instr_get_next(ins))
        assert(!(instr_get_arith_flags(ins, DR_QUERY_DEFAULT) & (EFLAGS_READ_6 | EFLAGS_WRITE_6)));
    byte *end = instrlist_encode(ctx, bb, code, true);
    assert(end && end <= code + page);
    instrlist_clear_and_destroy(ctx, bb);
    /* The live prefix, body and suffix without the callback branch. */
    byte *live_code = code + 1024;
    bb = instrlist_create(ctx);
    ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    emit_flat_parts(ctx, bb, ret, 5, FLAT_ALL, true);
    end = instrlist_encode(ctx, bb, live_code, true);
    assert(end && end <= code + 2048);
    instrlist_clear_and_destroy(ctx, bb);
    /* Model the slow-path continuation using the actual prefix's machine
     * code. The skipped fast-body charge has no store in this prefix. */
    byte *continuation_code = code + 3072;
    instrlist_t *prefix = instrlist_create(ctx);
    emit_flat_parts(ctx, prefix, NULL, 1, FLAT_PREFIX, true);
    byte *continuation = instrlist_encode(ctx, prefix, continuation_code, true);
    assert(continuation && continuation < code + page);
    instrlist_clear_and_destroy(ctx, prefix);
    check_boundary_relocation(ctx, continuation_code, continuation);
    /* The live prefix alone, storing the ECX it leaves for the branch. */
    byte *sign_code = code + 2048;
    bb = instrlist_create(ctx);
    ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    emit_flat_parts(ctx, bb, ret, 5, FLAT_PREFIX, true);
    instrlist_meta_preinsert(bb, ret, INSTR_CREATE_mov_st(ctx,
        OPND_CREATE_MEM64(DR_REG_R11, offsetof(thread_data_t, write_suffix)),
        opnd_create_reg(DR_REG_RCX)));
    emit_flat_parts(ctx, bb, ret, 5, FLAT_SUFFIX, true);
    end = instrlist_encode(ctx, bb, sign_code, true);
    assert(end && end <= code + page);
    instrlist_clear_and_destroy(ctx, bb);
    /* The complete live entry. A stand-in for the shared boundary routine
     * records the resume address the entry passes in RCX and returns there. */
    byte *entry = mmap(NULL, page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(entry != MAP_FAILED);
    byte *routine = entry + page / 2;
    instrlist_t *stub = instrlist_create(ctx);
    instrlist_append(stub, INSTR_CREATE_mov_st(ctx,
        OPND_CREATE_MEMPTR(DR_REG_R11, offsetof(thread_data_t, write_next_pc)),
        opnd_create_reg(DR_REG_RCX)));
    instrlist_append(stub, INSTR_CREATE_jmp_ind(ctx, opnd_create_reg(DR_REG_RCX)));
    assert(instrlist_encode(ctx, stub, routine, true));
    instrlist_clear_and_destroy(ctx, stub);
    bb = instrlist_create(ctx);
    ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    instr_t *report = XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_RAX), opnd_create_reg(DR_REG_RCX));
    instrlist_meta_preinsert(bb, ret, report);
    instrlist_meta_preinsert(bb, ret, XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_RDX),
                                                        opnd_create_reg(DR_REG_R11)));
    insert_flat_live_charge(ctx, bb, report, 5, ENTRY_PC, false);
    /* The cached entry is one raw copy. */
    assert(instr_get_next(instrlist_first(bb)) == report);
    byte *entry_end = instrlist_encode(ctx, bb, entry, true);
    assert(entry_end && entry_end <= entry + page / 4);
    instrlist_clear_and_destroy(ctx, bb);
    /* It reaches the routine only through the thread's state, and no
     * instruction of it reads or writes a flag. */
    byte *jump = NULL, *resume = NULL;
    for (byte *pc = entry; pc != NULL && pc < entry_end;) {
        instr_t in;
        instr_init(ctx, &in);
        byte *next = decode(ctx, pc, &in);
        assert(next);
        assert(!(instr_get_arith_flags(&in, DR_QUERY_DEFAULT) & (EFLAGS_READ_6 | EFLAGS_WRITE_6)));
        if (instr_get_opcode(&in) == OP_jmp_ind) {
            opnd_t target = instr_get_target(&in);
            assert(!jump && opnd_is_base_disp(target) && opnd_get_base(target) == DR_REG_R11 &&
                   opnd_get_disp(target) == (int)offsetof(thread_data_t, boundary_routine));
            jump = pc;
        }
        if (instr_get_opcode(&in) == OP_lea && opnd_is_rel_addr(instr_get_src(&in, 0))) {
            assert(!resume);
            resume = opnd_get_addr(instr_get_src(&in, 0));
        }
        assert(instr_get_opcode(&in) != OP_jmp && instr_get_opcode(&in) != OP_call);
        /* A live entry stores only its countdown, never the count. */
        if (instr_get_opcode(&in) == OP_mov_st) {
            opnd_t dst = instr_get_dst(&in, 0);
            assert(!(opnd_is_base_disp(dst) && opnd_get_base(dst) == DR_REG_R11 &&
                     (opnd_get_disp(dst) == (int)offsetof(thread_data_t, instructions) ||
                      opnd_get_disp(dst) == (int)offsetof(thread_data_t, entry_base))));
        }
        instr_free(ctx, &in);
        pc = next;
    }
    assert(jump && resume > jump && resume < entry_end);
    check_slow_path_relocation(ctx, entry, jump);
    check_fast_path_relocation(ctx, entry, resume);
    /* The patched copy equals the entry emitted for this block at another
     * address: nothing in it depends on where it runs. */
    {
        byte direct[SEQUENCE_BYTES];
        instrlist_t *list = instrlist_create(ctx);
        emit_live_entry(ctx, list, NULL, 5, ENTRY_PC, false, 0, NULL);
        byte *direct_end = instrlist_encode(ctx, list, direct, true);
        instrlist_clear_and_destroy(ctx, list);
        assert(direct_end && direct_end - direct < entry_end - entry);
        assert(!memcmp(direct, entry, (size_t)(direct_end - direct)));
    }
    /* A block larger than the cache emits the same entry instruction by instruction. */
    byte *large = entry + page / 4;
    bb = instrlist_create(ctx);
    ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    insert_flat_live_charge(ctx, bb, ret, FLAT_ENTRY_CACHE + 1, ENTRY_PC, false);
    assert(instr_get_next(instrlist_first(bb)) != ret);
    byte *large_end = instrlist_encode(ctx, bb, large, true);
    assert(large_end && large_end <= routine);
    instrlist_clear_and_destroy(ctx, bb);
    /* The packed write checkpoint: one immediate store of the whole raw TLS
     * word that reads or writes no register and no flag. */
    byte *write_code = entry + 3 * page / 4;
    flat_inline = true;
    bb = instrlist_create(ctx);
    ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    report = XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_RAX), opnd_create_reg(DR_REG_RCX));
    instrlist_meta_preinsert(bb, ret, report);
    instrlist_meta_preinsert(bb, ret, XINST_CREATE_move(ctx, opnd_create_reg(DR_REG_RDX),
                                                        opnd_create_reg(DR_REG_R11)));
    assert(insert_write_checkpoint(ctx, bb, report, ENTRY_PC, ENTRY_PC + 7, 9, true));
    byte *write_end = instrlist_encode(ctx, bb, write_code, true);
    assert(write_end && write_end <= entry + page);
    instrlist_clear_and_destroy(ctx, bb);
    int stores = 0;
    for (byte *pc = write_code; pc != NULL && pc < write_end;) {
        instr_t in;
        instr_init(ctx, &in);
        byte *next = decode(ctx, pc, &in);
        assert(next);
        assert(!(instr_get_arith_flags(&in, DR_QUERY_DEFAULT) & (EFLAGS_READ_6 | EFLAGS_WRITE_6)));
        if (instr_get_opcode(&in) == OP_mov_st && opnd_is_immed_int(instr_get_src(&in, 0))) {
            assert(is_raw_write_word(instr_get_dst(&in, 0)));
            ++stores;
        }
        instr_free(ctx, &in);
        pc = next;
    }
    assert(stores == 1);
    /* In operand-byte mode the two widths are stored first, then the same word.
     * Run the sequence against slots to see what it stores. */
    flat_inline = false;
    packed_memory_writes = true;
    packed_checkpoint_template = NULL; /* Each process uses one mode. */
    bb = instrlist_create(ctx);
    ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    assert(insert_packed_write(ctx, bb, ret, ENTRY_PC, ENTRY_PC + 7, 9, true, 113, 17));
    byte *byte_code = mmap(NULL, page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(byte_code != MAP_FAILED);
    write_end = instrlist_encode(ctx, bb, byte_code, true);
    assert(write_end && write_end <= byte_code + page && write_end[-1] == 0xc3);
    instrlist_clear_and_destroy(ctx, bb);
    assert(mprotect(byte_code, page, PROT_READ | PROT_EXEC) == 0);
    stores = 0;
    for (byte *pc = byte_code; pc < write_end - 1;) {
        instr_t in;
        instr_init(ctx, &in);
        byte *next = decode(ctx, pc, &in);
        assert(next && instr_get_opcode(&in) == OP_mov_st && opnd_is_immed_int(instr_get_src(&in, 0)));
        assert(!(instr_get_arith_flags(&in, DR_QUERY_DEFAULT) & (EFLAGS_READ_6 | EFLAGS_WRITE_6)));
        ++stores;
        instr_free(ctx, &in);
        pc = next;
    }
    assert(stores == 3);
    reg_t byte_slots[RAW_TLS_SLOTS];
    memset(byte_slots, 0xa5, sizeof(byte_slots));
    run_with_slots(byte_code, byte_slots);
    munmap(byte_code, page);
    uint64_t expected_word;
    assert(pack_write_checkpoint(ENTRY_PC, ENTRY_PC + 7, 9, &expected_word));
    assert(byte_slots[RAW_TLS_WRITE] == expected_word);
    assert(byte_slots[RAW_TLS_WRITE_BYTES] == ((UINT64_C(17) << 32) | 113));
    assert(byte_slots[RAW_TLS_STATE] == UINT64_C(0xa5a5a5a5a5a5a5a5));
    assert(!insert_packed_write(ctx, bb = instrlist_create(ctx), NULL, ENTRY_PC, ENTRY_PC + 7, 9,
                                false, 113, 17));
    instrlist_clear_and_destroy(ctx, bb);
    packed_memory_writes = false;
    flat_inline = true;
    packed_checkpoint_template = NULL;
    /* A protected scatter's check carries the instruction in the call's
     * immediates: the same words for every build of the block (the original
     * and a rebuild to translate a fault), and they decode to the scatter.
     * vpscatterdd [rdi + zmm1*4]{k1}, zmm0 needs no AVX-512 to decode. */
    {
        static const struct {
            byte bytes[PROTECT_SCATTER_BYTES];
            uint length;
            int displacement;
        } forms[] = {
            {{0x62, 0xf2, 0x7d, 0x49, 0xa0, 0x04, 0x8f}, 7, 0},
            {{0x62, 0xf2, 0x7d, 0x49, 0xa0, 0x84, 0x8f, 0x04, 0x02, 0, 0}, 11, 516},
        };
        for (size_t test = 0; test < sizeof(forms) / sizeof(forms[0]); ++test) {
            instr_t *scatter = instr_create(ctx);
            assert(decode(ctx, (byte *)forms[test].bytes, scatter) == forms[test].bytes + forms[test].length);
            instr_set_translation(scatter, ENTRY_PC);
            assert(instr_get_opcode(scatter) == OP_vpscatterdd);
            uint64_t first[2], again[2];
            uint first_length, again_length;
            assert(protect_scatter_encoding(ctx, scatter, first, &first_length));
            assert(protect_scatter_encoding(ctx, scatter, again, &again_length));
            assert(first_length == forms[test].length && again_length == first_length);
            assert(!memcmp(first, again, sizeof(first)));
            byte copy[PROTECT_SCATTER_BYTES];
            memcpy(copy, first, sizeof(copy));
            assert(!memcmp(copy, forms[test].bytes, forms[test].length));
            for (size_t i = forms[test].length; i < sizeof(copy); ++i)
                assert(copy[i] == 0);
            instr_t decoded;
            instr_init(ctx, &decoded);
            assert(decode_from_copy(ctx, copy, ENTRY_PC, &decoded) == copy + first_length);
            assert(instr_get_opcode(&decoded) == OP_vpscatterdd);
            assert(opnd_get_disp(instr_get_dst(&decoded, 0)) == forms[test].displacement);
            instr_free(ctx, &decoded);
            instr_destroy(ctx, scatter);
        }
    }
    /* A checkpoint that does not pack inserts nothing; the caller uses the callback. */
    bb = instrlist_create(ctx);
    ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    assert(!insert_write_checkpoint(ctx, bb, ret, ENTRY_PC, ENTRY_PC + 16, 9, true));
    assert(!insert_write_checkpoint(ctx, bb, ret, ENTRY_PC, ENTRY_PC + 7, 4096, true));
    /* Nor does one in a block whose code is too far apart for packed words. */
    assert(!insert_write_checkpoint(ctx, bb, ret, ENTRY_PC, ENTRY_PC + 7, 9, false));
    assert(instrlist_first(bb) == ret);
    instrlist_clear_and_destroy(ctx, bb);
    /* Packed words fit a block whose application code, from its lowest
     * address to the end of its highest instruction, spans less than
     * WRITE_WORD_PACKED_SPAN bytes, on either side of its first instruction
     * (a jump the runtime elided can lead backward). */
    bb = instrlist_create(ctx);
    instr_t *first_nop = INSTR_CREATE_nop(ctx), *other_nop = INSTR_CREATE_nop(ctx);
    instr_set_translation(first_nop, ENTRY_PC);
    instrlist_append(bb, first_nop);
    instrlist_meta_append(bb, INSTR_CREATE_nop(ctx)); /* Meta code has no address. */
    instrlist_append(bb, other_nop);
    instr_set_translation(other_nop, ENTRY_PC + WRITE_WORD_PACKED_SPAN - 2);
    assert(packed_checkpoints_fit(ctx, bb));
    instr_set_translation(other_nop, ENTRY_PC + WRITE_WORD_PACKED_SPAN - 1);
    assert(!packed_checkpoints_fit(ctx, bb));
    instr_set_translation(other_nop, ENTRY_PC - WRITE_WORD_PACKED_SPAN + 2);
    assert(packed_checkpoints_fit(ctx, bb));
    instr_set_translation(other_nop, ENTRY_PC - WRITE_WORD_PACKED_SPAN + 1);
    assert(!packed_checkpoints_fit(ctx, bb));
    instrlist_clear_and_destroy(ctx, bb);
    /* A live entry that only returns, and the boundary routine as the client
     * generates it. The routine names the callback once, as an absolute
     * address, and is otherwise independent of where it runs, so a second
     * copy can call the probe instead. */
    byte *machine = mmap(NULL, page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(machine != MAP_FAILED);
    bb = instrlist_create(ctx);
    ret = INSTR_CREATE_ret(ctx);
    instrlist_append(bb, ret);
    insert_flat_live_charge(ctx, bb, ret, 5, ENTRY_PC, false);
    end = instrlist_encode(ctx, bb, machine, true);
    assert(end && end <= machine + page / 4);
    instrlist_clear_and_destroy(ctx, bb);
    byte *real_routine = machine + page / 4, *probe_routine = machine + page / 2;
    instrlist_t *boundary = instrlist_create(ctx);
    emit_boundary_routine(ctx, boundary);
    byte *routine_end = instrlist_encode(ctx, boundary, real_routine, true);
    assert(routine_end && routine_end <= probe_routine);
    instrlist_clear_and_destroy(ctx, boundary);
    memcpy(probe_routine, real_routine, (size_t)(routine_end - real_routine));
    int callbacks = 0;
    for (byte *pc = real_routine; pc < routine_end;) {
        instr_t in;
        instr_init(ctx, &in);
        byte *next = decode(ctx, pc, &in);
        assert(next);
        /* Nothing in the routine can change the vector or x87 state. */
        for (int i = 0; i < instr_num_dsts(&in); ++i) {
            opnd_t dst = instr_get_dst(&in, i);
            assert(!opnd_is_reg(dst) || reg_is_gpr(opnd_get_reg(dst)));
        }
        assert(!instr_is_floating(&in));
        if (instr_get_opcode(&in) == OP_mov_imm) {
            void (*target)(void) = boundary_probe;
            assert(next - pc == 10 && opnd_get_immed_int(instr_get_src(&in, 0)) ==
                                          (ptr_int_t)(void *)charge_boundary_state);
            memcpy(probe_routine + (next - real_routine) - sizeof(target), &target, sizeof(target));
            ++callbacks;
        }
        instr_free(ctx, &in);
        pc = next;
    }
    assert(callbacks == 1);
    check_latency_entries(ctx);
    check_tls_live_entries(ctx);
    dr_standalone_exit();
    assert(mprotect(code, page, PROT_READ | PROT_EXEC) == 0);
    assert(mprotect(entry, page, PROT_READ | PROT_EXEC) == 0);
    assert(mprotect(machine, page, PROT_READ | PROT_EXEC) == 0);

    /* The emitted sequence uses GS-relative raw TLS on x86-64 Linux. Execute
     * it against an isolated slot array, with the same production layout. */
    reg_t original_gs, slots[RAW_TLS_SLOTS] = {0};
    assert(syscall(SYS_arch_prctl, ARCH_GET_GS, &original_gs) == 0);
    assert(syscall(SYS_arch_prctl, ARCH_SET_GS, slots) == 0);
    const uint64_t starts[] = {0, (UINT64_C(1) << 56) - 4, (UINT64_C(1) << 63) - 4,
                               UINT64_MAX - 15, UINT64_MAX - 10, UINT64_MAX - 9,
                               UINT64_MAX - 1, UINT64_MAX};
    for (size_t i = 0; i < sizeof(starts) / sizeof(starts[0]); ++i) {
        thread_data_t d = {.instructions = starts[i]};
        slots[RAW_TLS_STATE] = (reg_t)&d;
        for (int j = 0; j < 3; ++j) {
            uint64_t before = d.instructions;
            slots[RAW_TLS_WRITE] = 77; /* an earlier block's checkpoint */
            ((void (*)(void))code)();
            assert(slots[RAW_TLS_WRITE] == 0);
            assert(d.entry_base == before && d.instructions == before + 5);
            /* The next entry latches the preceding charge before replacing its base. */
            assert(d.counter_overflows == (before < starts[i]));
        }
    }
    /* The live entry counts down and charges. */
    {
        thread_data_t d = {.instructions = 100, .live_room = 7, .room_settled = 7};
        slots[RAW_TLS_STATE] = (reg_t)&d;
        slots[RAW_TLS_WRITE] = 77;
        ((void (*)(void))live_code)();
        assert(slots[RAW_TLS_WRITE] == 0);
        assert(d.instructions == 100 && d.entry_room == 7 && d.live_room == 2);
        settle_live_count(&d);
        assert(d.instructions == 105);
    }
    /* ECX is zero for the branch exactly when the countdown is not negative. */
    const int64_t rooms[] = {INT64_MIN / 256, -4096, -2, -1, 0, 1, 4095, LIVE_ROOM_MAX};
    for (size_t i = 0; i < sizeof(rooms) / sizeof(rooms[0]); ++i) {
        thread_data_t d = {.instructions = 10, .live_room = rooms[i], .write_suffix = 99};
        slots[RAW_TLS_STATE] = (reg_t)&d;
        ((void (*)(void))sign_code)();
        assert((d.write_suffix == 0) == (rooms[i] >= 0));
        assert(d.instructions == 10 && d.live_room == rooms[i] && d.entry_room == rooms[i]);
    }
    /* A negative countdown passes this block to the boundary routine, which
     * resumes at the suffix without the fast body's charge. Otherwise the
     * body counts down and charges. Both paths restore RCX and R11. */
    for (int slow = 0; slow < 2; ++slow) {
        thread_data_t d = {.instructions = 50, .live_room = slow ? -1 : 9,
                           .room_settled = slow ? -1 : 9, .entry_room = 1234,
                           .boundary_routine = routine};
        slots[RAW_TLS_STATE] = (reg_t)&d;
        slots[RAW_TLS_WRITE] = 77;
        reg_t rcx, r11;
        run_entry(entry, 0x1111, 0x2222, &rcx, &r11);
        /* The boundary callback clears the checkpoint on the slow path. */
        assert(slots[RAW_TLS_WRITE] == (slow ? 77 : 0));
        assert(rcx == 0x1111 && r11 == 0x2222 && d.entry_room == (slow ? -1 : 9));
        assert(d.instructions == 50 && d.entry_base == 0);
        if (slow) {
            assert(d.boundary_count == 5 && d.boundary_pc == ENTRY_PC);
            assert(d.write_next_pc == resume && d.live_room == -1);
        } else {
            assert(d.live_room == 4);
            assert(d.boundary_count == 0 && d.boundary_pc == NULL && d.write_next_pc == NULL);
            settle_live_count(&d);
            assert(d.instructions == 55);
        }
    }
    /* The uncached entry charges its own count on the fast path. */
    {
        thread_data_t d = {.instructions = 50, .live_room = 5000, .room_settled = 5000,
                           .boundary_routine = routine};
        slots[RAW_TLS_STATE] = (reg_t)&d;
        ((void (*)(void))large)();
        assert(d.instructions == 50 && d.entry_room == 5000);
        assert(d.live_room == 5000 - (FLAT_ENTRY_CACHE + 1) && d.boundary_pc == NULL);
        settle_live_count(&d);
        assert(d.instructions == 50 + FLAT_ENTRY_CACHE + 1);
    }
    /* The emitted checkpoint stores exactly the packed word, upper half
     * included, and leaves both scratch registers alone; settling it restores
     * the callback's fields. */
    {
        thread_data_t d = {.raw_tls_base = (byte *)slots, .write_rep = true};
        slots[RAW_TLS_STATE] = (reg_t)&d;
        slots[RAW_TLS_WRITE] = ~(reg_t)0;
        reg_t rcx, r11;
        uint64_t expected;
        run_entry(write_code, 0x3333, 0x4444, &rcx, &r11);
        assert(rcx == 0x3333 && r11 == 0x4444);
        assert(pack_write_checkpoint(ENTRY_PC, ENTRY_PC + 7, 9, &expected));
        assert(slots[RAW_TLS_WRITE] == expected);
        settle_write_checkpoint(&d, ENTRY_PC, NULL);
        assert(d.write_pc == ENTRY_PC && d.write_next_pc == ENTRY_PC + 7 && d.write_suffix == 9);
        assert(!d.write_rep && slots[RAW_TLS_WRITE] == WRITE_WORD_SETTLED);
    }
    /* A negative countdown reaches the callback through the client's own
     * boundary routine. The application sees every general register, flag and
     * its stack pointer unchanged, and nothing below its stack pointer is
     * written: the routine runs the callback on the thread's private stack.
     * The callee starts with the ABI's flags and stack alignment, first as a
     * probe that overwrites all it may, then as the callback itself, which
     * leaves the state a direct call leaves. */
    {
        enum { APP_STACK = 4096, PRIVATE_STACK = 16384, GUARD = 64 };
        static byte app_stack[APP_STACK] __attribute__((aligned(16)));
        static byte private_stack[PRIVATE_STACK + GUARD] __attribute__((aligned(16)));
        byte *app_top = app_stack + APP_STACK / 2, *private_top = private_stack + PRIVATE_STACK;
        for (int pass = 0; pass < 4; ++pass) {
            bool real = pass & 1;
            live_work_t page_seen = {.ready = 1, .instructions = 4100}, page_direct = page_seen;
            thread_data_t initial, d, direct;
            memset(&initial, 0, sizeof(initial));
            initial.instructions = initial.published_instructions = 4100;
            initial.live_room = initial.room_settled = -1;
            initial.entry_room = 77;
            initial.raw_tls_base = (byte *)slots;
            initial.boundary_routine = real ? real_routine : probe_routine;
            initial.boundary_stack_top = private_top;
            memcpy(&d, &initial, sizeof(d));
            memset(app_stack, 0xa5, sizeof(app_stack));
            memset(private_stack, 0x5a, sizeof(private_stack));
            machine_t in, out;
            for (int i = 0; i < 15; ++i)
                in.gpr[i] = UINT64_C(0x0101010101010101) * (reg_t)(i + 1) + (reg_t)pass;
            in.flags = pass & 2 ? MACHINE_FLAGS : 0;
            flat_inline = raw_tls_enabled = true;
            live_work = &page_seen;
            slots[RAW_TLS_STATE] = (reg_t)&d;
            slots[RAW_TLS_WRITE] = 77;
            reg_t calls = probe.calls;
            run_machine(machine, &in, &out, app_top);
            reg_t word = slots[RAW_TLS_WRITE];
            assert(!memcmp(in.gpr, out.gpr, sizeof(in.gpr)));
            assert(((in.flags ^ out.flags) & MACHINE_FLAGS) == 0);
            assert(out.rsp == (reg_t)app_top);
            /* The call into the entry wrote its return address; nothing else. */
            for (int i = 0; i < APP_STACK; ++i)
                assert(app_stack[i] == 0xa5 || (i >= APP_STACK / 2 - 8 && i < APP_STACK / 2));
            for (int i = 0; i < GUARD; ++i)
                assert(private_top[i] == 0x5a);
            assert(d.boundary_rsp == (reg_t)app_top - 8);
            assert(d.boundary_count == 5 && d.boundary_pc == ENTRY_PC);
            /* What the prefix and the slow path did before the routine. */
            memcpy(&direct, &initial, sizeof(direct));
            direct.entry_room = -1;
            direct.boundary_count = 5;
            direct.boundary_pc = ENTRY_PC;
            direct.boundary_rsp = (reg_t)app_top - 8;
            if (real) {
                assert(probe.calls == calls);
                live_work = &page_direct;
                slots[RAW_TLS_WRITE] = 77;
                charge_boundary_state(&direct, 5, ENTRY_PC);
                assert(slots[RAW_TLS_WRITE] == word && word != 77);
                assert(direct.instructions == 4105 && direct.entry_base == 4100);
                assert(direct.entry_room == ENTRY_ROOM_CHARGED && direct.live_room >= 0);
            } else {
                assert(probe.calls == calls + 1 && word == 77);
                assert(probe.state == &d && probe.count == 5 && probe.pc == ENTRY_PC);
                assert(probe.rsp % 16 == 8 && probe.rsp > (reg_t)private_stack &&
                       probe.rsp < (reg_t)private_top);
                assert((probe.flags & MACHINE_FLAGS) == 0);
            }
            assert(!memcmp(&d, &direct, sizeof(d)));
            assert(!memcmp(&page_seen, &page_direct, sizeof(page_seen)));
            live_work = NULL;
        }
    }
    assert(syscall(SYS_arch_prctl, ARCH_SET_GS, original_gs) == 0);
    assert(munmap(code, page) == 0);
    assert(munmap(entry, page) == 0);
    assert(munmap(machine, page) == 0);
    puts("flat-charge-ok");
    return 0;
}
'''


class ClientReplayStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if platform.system() != "Linux" or platform.machine() != "x86_64":
            raise unittest.SkipTest("client replay C tests require Linux x86-64")
        configured = os.environ.get("DURANTE_TEST_SDK")
        sdk = Path(configured) if configured else ROOT / "toolkit/sdk/DynamoRIO-Linux-11.3.0-1"
        if not all((sdk / name).is_file() for name in ("include/dr_api.h", "ext/include/drmgr.h")):
            if configured:
                raise RuntimeError("configured DURANTE_TEST_SDK lacks SDK headers")
            raise unittest.SkipTest("build the SDK or set DURANTE_TEST_SDK for actual-client C tests")
        compiler, limiter = (shutil.which(name) for name in ("gcc", "prlimit"))
        if not compiler or not limiter:
            raise RuntimeError("actual-client C tests require gcc and prlimit")
        cls.limiter = str(Path(limiter).absolute())
        cls.temporary = tempfile.TemporaryDirectory(prefix="durante-client-replay-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.directory = Path(cls.temporary.name)
        cls.sources = [ROOT / "client" / name for name in (
            "durante.c", "durante_runtime.h", "locality.h", "activity_types.h", "activity.h", "latency_bound.h", "fp_flow.h",
        )]
        cls.source_hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in cls.sources}
        libc, previous = own_subreaper()
        cls.addClassCleanup(libc.prctl, 36, previous, 0, 0, 0)
        cls.addClassCleanup(cleanup_orphans)
        source = cls.directory / "client-replay.c"
        source.write_text(HARNESS)
        cls.binary = cls.directory / "client-replay"
        compile_dir = cls.directory / "compile"
        compile_dir.mkdir(mode=0o700)
        cls.sdk_lib = sdk.resolve() / "lib64/release"
        # Stream the generated assembly to keep the per-file limit
        # for both harnesses, including the full boundary sampler.
        cls.compile_flags = [
            compiler, "-pipe", "-std=gnu17", "-O2", "-Wall", "-Wextra", "-Werror", "-DLINUX", "-DX86_64",
            "-ffunction-sections", "-Wl,--gc-sections",
            "-DCLIENT_SOURCE=" + json.dumps(str(cls.sources[0])),
            "-I" + str(sdk.resolve() / "include"), "-I" + str(sdk.resolve() / "ext/include"),
        ]
        # This harness stubs only selected SDK calls. Let the linker
        # discard unused client data that would require the other calls.
        command = [*cls.compile_flags, "-fdata-sections", str(source), "-o", str(cls.binary)]
        row = run_process(command, compile_dir, COMPILE_TIMEOUT_MS, cls.limiter)
        if row["exit_code"] != 0 or not row["infrastructure_ok"] or row.get("stderr"):
            raise RuntimeError("actual-client harness compilation failed: " + str(row)[:12000])
        print("client_replay_source_sha256=" + json.dumps(cls.source_hashes, sort_keys=True))

    @classmethod
    def tearDownClass(cls):
        current = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in cls.sources}
        if current != cls.source_hashes:
            raise AssertionError("client sources changed during state-function validation")

    def run_case(self, name):
        directory = Path(tempfile.mkdtemp(prefix=name + "-", dir=self.directory))
        row = run_process([str(self.binary), name], directory, 5000, self.limiter)
        self.assertTrue(row["infrastructure_ok"], row)
        self.assertEqual(row["exit_code"], 0, row)
        self.assertEqual(row.get("stdout"), "client-replay-ok\n", row)
        self.assertEqual(row.get("stderr"), "", row)

    def test_executed_prefix_survives_retry(self):
        self.run_case("prefix")

    def test_transfer_results_and_capped_snapshot_after_failed_exec(self):
        self.run_case("buffer-transfers")

    def test_indexed_write_accounting_is_bounded_and_independent_of_snapshots(self):
        self.run_case("indexed-first-write")

    def test_short_indexed_updates_require_confirmed_progress(self):
        self.run_case("short-indexed")

    def test_dispatch_discounts_require_a_stable_history_and_respect_the_delay_cap(self):
        self.run_case("dispatch-history")

    def test_dispatch_requires_three_destinations_from_the_same_transfer(self):
        self.run_case("dispatch-interruptions")

    def test_sweep_settlement_survives_failed_exec_and_thread_aggregation(self):
        self.run_case("sweep-settlement")

    def test_returning_lifecycle_syscall_clears_pending_number(self):
        self.run_case("returning-lifecycle")

    def test_static_text_scope(self):
        self.run_case("static-text-scope")

    def test_suffix_ignores_meta_and_rejects_ambiguous_emulation_write(self):
        self.run_case("suffix")

    def test_rep_breakdown_mixes_kinds_zero_repeats_and_unsupported_forms(self):
        self.run_case("rep-breakdown-mixed")

    def test_rep_breakdown_uses_each_width_and_architectural_count_register(self):
        self.run_case("rep-breakdown-widths")

    def test_disabled_rep_still_announces_version_and_zero_breakdown(self):
        self.run_case("rep-breakdown-disabled")

    def test_rep_breakdown_overflow_never_partially_updates_counters(self):
        self.run_case("rep-breakdown-overflow")

    def test_rep_breakdown_aggregates_threads_and_preserves_exec_snapshots(self):
        self.run_case("rep-breakdown-aggregation")

    def test_rep_breakdown_aggregate_overflow_invalidates_without_mutation(self):
        self.run_case("rep-breakdown-aggregate-overflow")

    def test_rep_replay_preserves_original_kind_and_charge_across_retries(self):
        self.run_case("rep-breakdown-replay-kinds")

    def test_shared_vm_child_publishes_only_its_own_rep_breakdown(self):
        self.run_case("rep-breakdown-vfork")

    def test_partial_rep_multiple_faults_charge_original_request_once(self):
        self.run_case("partial-rep-twice")

    def test_latency_bound_is_packed_only_when_enabled(self):
        self.run_case("latency-pack")

    def test_latency_bound_capability_and_counter_reach_records(self):
        self.run_case("latency-records")

    def test_latency_bound_replay_returns_proportional_share(self):
        self.run_case("latency-replay")

    def test_operand_bytes_replay_keeps_only_the_completed_prefix(self):
        self.run_case("operand-bytes-replay")

    def test_unanalyzable_overflowing_or_underflowing_latency_bound_is_invalid(self):
        self.run_case("latency-invalid")

    def test_completed_store_retains_its_instruction_charge(self):
        self.run_case("after-write")

    def test_entry_validation_does_not_change_counts(self):
        self.run_case("entry")

    def test_restart_mismatch_never_consumes_an_unrelated_rep(self):
        for kind in ("block", "reentered", "pc", "opcode", "width", "register", "rcx"):
            with self.subTest(kind=kind):
                self.run_case("mismatch-" + kind)

    def test_missing_unknown_and_underflowing_checkpoints_are_invalid(self):
        self.run_case("bad-checkpoints")

    def test_signal_return_clears_same_pc_handler_checkpoint(self):
        self.run_case("signals")

    def test_live_progress_publishes_prior_corrected_block_once(self):
        self.run_case("live-replay")

    def test_live_components_saturate_independently_without_wrapping(self):
        self.run_case("live-saturation")

    def test_flat_live_entry_publishes_at_callback_boundaries(self):
        self.run_case("flat-live")

    def test_instruction_and_rep_overflow_remain_sticky(self):
        self.run_case("overflow")

    def test_pending_restart_prevents_thread_and_child_publication(self):
        self.run_case("pending-publication")

    def test_vfork_child_error_does_not_modify_parent_tls(self):
        self.run_case("vfork-local")

    def test_emitted_flat_entry_latches_wrap_and_preserves_flags(self):
        self.check_emitted_flat_entry("flat-entry")

    def test_emitted_flat_entry_with_inline_ir(self):
        # Only this harness links real SDK objects. The state-function
        # harness supplies its own accessors for a minimal instruction list.
        self.check_emitted_flat_entry("flat-entry-inline", "-DDR_FAST_IR")

    def check_emitted_flat_entry(self, directory, *flags):
        if not (self.sdk_lib / "libdynamorio.so").is_file():
            self.skipTest("encoding flat instrumentation requires the SDK standalone library")
        build = self.directory / directory
        build.mkdir()
        source, binary = build / "emit.c", build / "emit"
        source.write_text(FLAT_ENTRY_HARNESS)
        # Only the stub harness needs per-function linker garbage collection.
        # Here GCC sees the whole program. Keep its live functions in one
        # section so section headers and relocations fit the 1 MiB object limit.
        command = [*self.compile_flags, "-Os", "-fno-asynchronous-unwind-tables", "-fwhole-program",
                   "-fno-function-sections",
                   *flags, str(source), "-L" + str(self.sdk_lib),
                   "-Wl,-rpath," + str(self.sdk_lib), "-ldynamorio", "-o", str(binary)]
        row = run_process(command, build, COMPILE_TIMEOUT_MS, self.limiter)
        self.assertTrue(row["infrastructure_ok"], row)
        self.assertEqual(row["exit_code"], 0, row)
        # Bound the standalone encoder's default virtual-address reservation.
        row = run_process(["env", "DYNAMORIO_OPTIONS=-vm_size 32M -vmheap_size 32M",
                           str(binary)], build, 5000, self.limiter)
        self.assertTrue(row["infrastructure_ok"], row)
        self.assertEqual(row["exit_code"], 0, row)
        self.assertEqual(row["stdout"], "flat-charge-ok\n")

    def test_rep_short_bytes_preserve_the_next_armed_deadline(self):
        self.run_case("rep-deadline")

    def test_flat_entry_settles_non_rep_retry_and_rejects_pending_signal(self):
        self.run_case("flat-prefix")

    def test_flat_first_instruction_retry_waits_for_resumed_entry(self):
        self.run_case("flat-first-write")

    def test_flat_rep_retries_charge_original_request_once(self):
        self.run_case("flat-rep")

    def test_flat_rep_restart_must_observe_in_first_resumed_block(self):
        self.run_case("flat-rep-missed")

    def test_live_entries_settle_their_countdown_into_the_count(self):
        self.run_case("live-settle")

    def test_thread_state_is_fetched_through_the_settling_accessor(self):
        # Live entries leave the instruction count behind the countdown, so a
        # callback that read the drmgr slot directly would see a stale count.
        source = self.sources[0].read_text()
        raw = [line.strip() for line in source.splitlines() if "drmgr_get_tls_field(" in line]
        self.assertEqual(raw, [
            "thread_data_t *d = drmgr_get_tls_field(ctx, tls_index);",  # thread_state()
            "thread_data_t *d = drmgr_get_tls_field(drcontext, tls_index);",  # restore_state()
        ])
        accessor = source.index("static thread_data_t *thread_state(void *ctx) {")
        self.assertIn("settle_live_count(d);", source[accessor:accessor + 200])

    def test_flat_write_word_settles_clears_and_falls_back(self):
        self.run_case("flat-write-word")

    def test_flat_counter_wrap_is_sticky_invalidity(self):
        self.run_case("flat-overflow")

    def test_missing_tls_notification_never_logs_and_invalidates_snapshots(self):
        self.run_case("missing-tls")


if __name__ == "__main__":
    unittest.main()
