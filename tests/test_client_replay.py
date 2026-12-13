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

int main(int argc, char **argv) {
    assert(argc == 2);
    reset();
    const char *test = argv[1];
    if (!strcmp(test, "static-text-scope")) {
        check_static_text_scope();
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
/* What the boundary routine's callee saw on entry. */
struct {
    thread_data_t *state;
    reg_t count;
    app_pc pc;
    reg_t rsp, flags, calls;
} probe;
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
    flat_live_dead_entries[5] = NULL;
    assert(munmap(code, page) == 0);
}

/* Check real DynamoRIO operands, including a partial-register clobber and
 * a second apparent chain whose base changes in the same iteration. */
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
                thread_data_t d = {0};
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
            unsigned h = ((ptr_uint_t)ENTRY_PC >> 2) % BRANCH_SLOTS;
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
    locality_counts_t total = {.serial_pairs = UINT64_MAX};
    assert(!add_locality(&total, &d.locality.counts) && total.serial_pairs == UINT64_MAX);
}

/* Keep the count fixed while changing the descriptor and both halves of the
 * PC in each cached layout. Give every saved register a distinct page. */
static void check_activity_entries(void *ctx, byte *routine, byte *code) {
    static const reg_id_t regs[] = {DR_REG_RAX, DR_REG_RBX, DR_REG_RCX, DR_REG_RDX, DR_REG_RSI,
        DR_REG_RDI, DR_REG_RBP, DR_REG_R8, DR_REG_R9, DR_REG_R10, DR_REG_R11,
        DR_REG_R12, DR_REG_R13, DR_REG_R14, DR_REG_R15};
    static byte stack[4096] __attribute__((aligned(16)));
    machine_t in = {.flags = MACHINE_FLAGS}, out;
    for (int i = 0; i < 15; ++i)
        in.gpr[i] = UINT64_C(0x123400000000) + i * 8192;
    for (int i = 0; i < 15; ++i) {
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

/* A short self-loop can use two slots in the read count's high bits.
 * Check register provenance and the actual decoding of each slot. */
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
    assert((tag & ACT_BRANCH) && (word & 255) == 1 && (word >> 31));
    assert(stream_address(&d, word >> 8) == 64 + 17);
    assert(stream_address(&d, word >> 20) == 64 + 8 * 29);
    assert(activity_tag(ctx, bb, 8, ENTRY_PC, false, &word) == tag && word == 1);
    activity_tag(ctx, bb, 8, ENTRY_PC + 1, true, &word);
    assert(word == 1);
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
        assert(word == (1u | (origin << 8)));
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
           EARLIER_READ, META, MOVING };
    assert(ACT_SIMD_UPDATE == (1u << 20));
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
        if (test == MOVING) {
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, opnd_create_reg(DR_REG_EAX),
                                                     OPND_CREATE_MEM32(DR_REG_RCX, 0)));
            instrlist_append(bb, INSTR_CREATE_inc(ctx, opnd_create_reg(DR_REG_RCX)));
            instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        }
        instr_set_translation(instrlist_first(bb), ENTRY_PC);
        int count = 3 + (test == EARLIER_READ) + 3 * (test == MOVING);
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

static void check_update_samples(void *ctx, byte *routine) {
    uint32_t tag = ACT_TAG | ACT_BRANCH | ((DR_REG_RCX - DR_REG_RAX) << ACT_BASE) |
                   ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX);
    /* One read. For n=8 the initial pressure is 48. A ten-cycle bound
     * adds (40-8)*128/8 = 512 units to the second nearby sample. */
    const struct { unsigned n, excess, initial, extra; } cases[] = {
        {8, 0, 48, 512}, {8, 16, 304, 256}, {8, 32, 560, 0},
        {2, 0, 192, 1856}, {40, 0, 10, 0}
    };
    activity_tables_t tables = {0};
    for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        unsigned n = cases[i].n;
        uint32_t desc = tag | n | (cases[i].excess << ACT_EXCESS);
        for (int delta = -65; delta <= 65; ++delta) {
            thread_data_t d = {.activity.tables = &tables};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_SIMD_UPDATE | 1) << 32;
            slots[RAW_TLS_SPILL_RCX] = UINT64_MAX - 16;
            observe_activity(&d, desc, ENTRY_PC, true, n);
            assert(!d.activity.stream_word && d.activity.sum.pressure_x128 == cases[i].initial);
            /* A forced successor never consumes an update. A different
             * regular block can intervene in a multi-block loop. */
            observe_activity(&d, desc, ENTRY_PC, false, n);
            slots[RAW_TLS_BOUNDARY_COUNT] = 0;
            observe_activity(&d, 0, ENTRY_PC + 4, true, 4);
            slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)(ACT_SIMD_UPDATE | 1) << 32;
            slots[RAW_TLS_SPILL_RCX] += delta;
            observe_activity(&d, desc, ENTRY_PC, true, n);
            activity_counts_t s = d.activity.sum;
            unsigned extra = delta >= -64 && delta <= 64 ? cases[i].extra : 0;
            assert(s.pressure_x128 == 2 * cases[i].initial + 32 + extra);
            assert(s.blocks == 3 && s.addresses == 2);
            observe_activity(&d, desc, ENTRY_PC + 8, true, n);
            assert(d.activity.sum.pressure_x128 == s.pressure_x128 + cases[i].initial);
            restoring = &d;
            code_replay(ctx, DR_DURANTE_REPLAY_ENTRY, NULL, ENTRY_PC + 8);
            restoring = NULL;
            assert(!d.activity.update_pc && !d.activity.pending);
        }
    }
    /* Bit 20 above the low byte of a long block is part of the count. */
    thread_data_t d = {.activity.tables = &tables};
    reg_t slots[RAW_TLS_LIVE_SLOTS];
    tls_slots_for(slots, &d, 0, routine);
    slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)ACT_SIMD_UPDATE << 32;
    observe_activity(&d, 0, ENTRY_PC, true, ACT_SIMD_UPDATE);
    assert(!d.activity.update_pc && !d.activity.stream_word && d.activity.sum.pressure_x128 == 256);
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
        assert(word == (extra ? (ACT_COMPUTE | (extra << ACT_BASE)) : (unsigned)(mode == READ)));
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

static void check_loop_copies(void *ctx) {
    /* The recurrence is MOV (1), IMUL (3), ADD (1). Only the first eligible
     * copy can disappear, even when it is outside the recurrence. */
    enum { COPY32, COPY64, TWO, UNRELATED, SELF, BYTE_COPY, WORD_COPY, LOAD, PREFIX, ELEVEN, TWELVE };
    for (int mode = COPY32; mode <= TWELVE; ++mode) {
        instrlist_t *bb = instrlist_create(ctx);
        opnd_t a = opnd_create_reg(mode == COPY32 ? DR_REG_EAX : DR_REG_RAX);
        opnd_t b = opnd_create_reg(mode == COPY32 ? DR_REG_EBX : DR_REG_RBX);
        opnd_t c = opnd_create_reg(mode == COPY32 ? DR_REG_ECX : DR_REG_RCX);
        if (mode == TWO || mode == UNRELATED)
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
            opnd_t src = mode == TWO ? opnd_create_reg(DR_REG_RDX) :
                         mode == LOAD ? OPND_CREATE_MEMPTR(DR_REG_RAX, 0) : a;
            instrlist_append(bb, INSTR_CREATE_mov_ld(ctx, b, src));
        }
        instrlist_append(bb, INSTR_CREATE_imul(ctx, b, c));
        instrlist_append(bb, INSTR_CREATE_add(ctx, a, b));
        instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
        unsigned n = mode == PREFIX ? 7 : mode == TWO || mode == UNRELATED ? 5 : 4;
        if (mode == ELEVEN || mode == TWELVE) {
            while (n < (mode == ELEVEN ? 11u : 12u)) {
                instrlist_prepend(bb, INSTR_CREATE_nop(ctx));
                ++n;
            }
        }
        unsigned legacy = mode == LOAD ? 9 : mode == TWO ? 6 : 5;
        assert(durante_latency_bound_x16(ctx, ENTRY_PC, bb, n) == 16 * legacy);
        bool renamed = mode == COPY32 || mode == COPY64 || mode == TWO || mode == PREFIX || mode == ELEVEN;
        unsigned cycles = legacy - renamed;
        uint32_t word;
        uint32_t desc = activity_tag(ctx, bb, n, ENTRY_PC, true, &word);
        assert(((desc >> ACT_EXCESS) & 127) == 4 * cycles - n);
        instrlist_clear_and_destroy(ctx, bb);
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
        uint32_t expected = extra ? ACT_COMPUTE | (extra << ACT_BASE) : 0;
        assert(word == (expected | (mode == READ)));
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
    }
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

static void check_exit_samples(byte *routine) {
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
        assert(!d.activity.exit_word && !d.activity.exit_seen && !d.activity.exit_step);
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

static void check_activity_regions(void) {
    activity_tables_t tables = {0};
    const uint64_t stride = (uint64_t)REGION_SETS << 12;
    /* Fill set 1 starting at page zero, then promote its second-oldest page. */
    for (int i = 0; i < 4; ++i)
        assert(region_replacement(&tables, i * stride));
    assert(!region_replacement(&tables, stride + 4095));
    /* The highest page needs a full-width tag and belongs to set 0. */
    assert(region_replacement(&tables, UINT64_MAX));
    assert(tables.tags[0][0] == (UINT64_C(1) << 52));
    assert(region_replacement(&tables, 4 * stride));
    const uint64_t expected[] = {1 + 4 * REGION_SETS, 1 + REGION_SETS,
                                 1 + 3 * REGION_SETS, 1 + 2 * REGION_SETS};
    assert(!memcmp(tables.tags[1], expected, sizeof(expected)));
    assert(region_replacement(&tables, 0)); /* The fifth page evicted page zero. */
    assert(!region_replacement(&tables, 4095));
    assert(!region_replacement(&tables, UINT64_MAX - 4095));
    /* An ordinary region cannot warm the separate stride history.
     * Only the fifth distinct page in one set evicts page zero. */
    for (unsigned i = 0; i <= REGION_WAYS; ++i)
        assert(insert_region(tables.strided[0], STRIDE_SETS, (uint64_t)i * STRIDE_SETS << 12));
    assert(insert_region(tables.strided[0], STRIDE_SETS, 0));
    assert(!insert_region(tables.strided[0], STRIDE_SETS, 4095));
    assert(insert_region(tables.strided[1], STRIDE_SETS, 4095));
    assert(!insert_region(tables.strided[1], STRIDE_SETS, 0));
    assert(!region_replacement(&tables, 0));
}

static void check_activity_windows(byte *routine) {
    /* A regular sample always contributes pressure and indirects.
     * Only the DIV and residual counters have a bounded window. */
    const unsigned widths[] = {4, 5, 8, 9, 16, 17, 32, 255};
    for (unsigned j = 0; j < sizeof(widths)/sizeof(*widths); ++j) {
        unsigned n = widths[j];
        for (unsigned excess = 0; excess <= 1; ++excess) {
            uint32_t tag = ACT_TAG | ACT_NO_ADDRESS | (3u << ACT_DIV) |
                           (2u << ACT_INDIRECT) | (excess << ACT_EXCESS) | n;
            thread_data_t d = {0};
            reg_t slots[RAW_TLS_LIVE_SLOTS];
            tls_slots_for(slots, &d, 0, routine);
            slots[RAW_TLS_BOUNDARY_COUNT] = 0;
            d.instructions = UINT64_MAX - 65536;
            unsigned window = excess ? 8 : 16;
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
    assert(reads == 0);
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
    assert(s.pressure_x128 == 3); /* 3 * round(128/255), no forced-successor charge. */

    /* One cycle per loop iteration, two instructions of issue cost. */
    bb = instrlist_create(ctx);
    instrlist_append(bb, INSTR_CREATE_add(ctx, opnd_create_reg(DR_REG_RAX), OPND_CREATE_INT8(1)));
    instrlist_append(bb, INSTR_CREATE_jcc(ctx, OP_jne, opnd_create_pc(ENTRY_PC)));
    instr_set_translation(instrlist_first(bb), ENTRY_PC);
    desc = activity_tag(ctx, bb, 2, ENTRY_PC, true, &reads);
    assert(!reads);
    instrlist_clear_and_destroy(ctx, bb);
    d.locality.next = 0;
    tls_callback(&d, (int)desc, 2, ENTRY_PC);
    assert(d.activity.sum.excess_x4 == 2 && d.activity.pending == ENTRY_PC);
    assert(d.activity.sum.pressure_x128 == 3 + 192);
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
            assert(slots[RAW_TLS_BOUNDARY_COUNT] == (UINT64_C(1) << 32 | 5));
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
    check_tls_dead_entries(ctx, routine, copy);
    check_locality_sites(ctx);
    check_locality_entries(ctx, routine, copy);
    check_activity_entries(ctx, routine, copy);
    check_stream_tags(ctx, routine);
    check_update_tags(ctx);
    check_update_samples(ctx, routine);
    check_compute_tags(ctx, routine);
    check_loop_copies(ctx);
    check_shift_tags(ctx, routine);
    check_parity_branches(ctx, routine);
    check_changed_reads(routine);
    check_deferred_activity(routine);
    check_exit_samples(routine);
    check_store_samples(ctx, routine);
    check_tls_rep_deadline(routine);
    check_rep_spans();
    check_rep_reuse();
    check_stream_samples(routine);
    check_activity_windows(routine);
    check_activity_regions();
    check_activity_counts(ctx, routine);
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
            "durante.c", "durante_runtime.h", "locality.h", "activity_types.h", "activity.h", "latency_bound.h",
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
        cls.compile_flags = [
            compiler, "-std=gnu17", "-O2", "-Wall", "-Wextra", "-Werror", "-DLINUX", "-DX86_64",
            "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections",
            "-DCLIENT_SOURCE=" + json.dumps(str(cls.sources[0])),
            "-I" + str(sdk.resolve() / "include"), "-I" + str(sdk.resolve() / "ext/include"),
        ]
        command = [*cls.compile_flags, str(source), "-o", str(cls.binary)]
        row = run_process(command, compile_dir, 30000, cls.limiter)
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
        command = [*self.compile_flags, *flags, str(source), "-L" + str(self.sdk_lib),
                   "-Wl,-rpath," + str(self.sdk_lib), "-ldynamorio", "-o", str(binary)]
        row = run_process(command, build, 30000, self.limiter)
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
