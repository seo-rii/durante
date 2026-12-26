/* Compare the TLS instrumentation for 364 fixed blocks under all four
 * combinations of for_trace and translating. Keep the encoded metadata,
 * including operand saves and packed stores. No guest code is executed. */
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include "durante.c"

enum { MAX_APPS = 512, MAX_ENCODING = 32768 };
enum shape { REGULAR, GAP, NULL_PC, HIGH, EMULATED, META, NULL_ENTRY, NEAR_GAP };
enum fallback_state { NO_CALLBACK, EXPECT_CALLBACK, SAW_CALLBACK };

static instr_t *em_start, *em_end, *apps[MAX_APPS];
static uint32_t expected_word[MAX_APPS], suffix[MAX_APPS];
static enum fallback_state fallback[MAX_APPS];
static unsigned app_count;
static unsigned callbacks, reps, syscalls, packs, saves, store_saves, dead, no_write,
                multi_write, blocks, chain_labels, app_insns;

/* Only the two explicit markers below represent emulation. The raw TLS
 * layout must never ask drmgr for a thread-local field. */
bool drmgr_is_emulation_start(instr_t *ins) { return ins == em_start; }
bool drmgr_is_emulation_end(instr_t *ins) { return ins == em_end; }

void *drmgr_get_tls_field(void *ctx, int idx) {
    (void)ctx;
    (void)idx;
    abort();
}

bool drmgr_insert_read_tls_field(void *ctx, int idx, instrlist_t *list, instr_t *inst, reg_id_t reg) {
    (void)ctx;
    (void)idx;
    (void)list;
    (void)inst;
    (void)reg;
    abort();
}

static unsigned app_index(instr_t *in) {
    unsigned i = 0;
    while (i < app_count && apps[i] != in)
        ++i;
    assert(i < app_count);
    return i;
}

/* The standalone decoder has no running application or clean-call stack.
 * Record each fallback request and insert a NOP in its place. */
void dr_insert_clean_call(void *ctx, instrlist_t *bb, instr_t *where, void *callee,
                          bool save_fp, uint nargs, ...) {
    assert(callee == (void *)before_write && !save_fp && nargs == 3);
    unsigned i = app_index(where);
    assert(fallback[i] == EXPECT_CALLBACK);
    fallback[i] = SAW_CALLBACK;
    uintptr_t pc = (uintptr_t)instr_get_app_pc(where);
    uintptr_t values[] = {pc, pc ? pc + instr_length(ctx, where) : 0, suffix[i]};
    printf(" write:%u", i);
    va_list args;
    va_start(args, nargs);
    for (uint j = 0; j < nargs; ++j) {
        opnd_t arg = va_arg(args, opnd_t);
        assert(opnd_is_immed_int(arg) && (uintptr_t)opnd_get_immed_int(arg) == values[j]);
        printf(":%lx", (unsigned long)values[j]);
    }
    va_end(args);
    ++callbacks;
    instrlist_meta_preinsert(bb, where, INSTR_CREATE_nop(ctx));
}

void dr_insert_clean_call_ex(void *ctx, instrlist_t *bb, instr_t *where, void *callee,
                             dr_cleancall_save_t flags, uint nargs, ...) {
    bool rep = callee == (void *)observe_rep_tls;
    assert(rep || callee == (void *)unsupported_syscall_abi);
    if (rep)
        ++reps;
    else
        ++syscalls;
    printf(" %s:%u:%x:%u", rep ? "rep" : "sys", app_index(where), flags, nargs);
    instrlist_meta_preinsert(bb, where, INSTR_CREATE_nop(ctx));
}

static instrlist_t *decode_block(void *ctx, byte *code, size_t n, app_pc base, enum shape shape) {
    instrlist_t *bb = instrlist_create(ctx);
    app_count = 0;
    em_start = em_end = NULL;
    for (byte *p = code; p < code + n;) {
        instr_t *inst = instr_create(ctx);
        app_pc pc = base + (p - code);
        byte *next = decode_from_copy(ctx, p, pc, inst);
        assert(next && next > p && next <= code + n && instr_is_app(inst));
        if ((shape == NULL_PC && app_count == 1) || (shape == NULL_ENTRY && app_count == 0))
            pc = NULL;
        /* Place the last write exactly at the span limit or one byte inside. */
        if ((shape == GAP || shape == NEAR_GAP) && next == code + n)
            pc = base + WRITE_WORD_PACKED_SPAN - (next - p) - (shape == NEAR_GAP);
        instr_set_translation(inst, pc);
        if (shape == EMULATED && app_count == 1) {
            em_start = INSTR_CREATE_label(ctx);
            instrlist_meta_append(bb, em_start);
        }
        if (shape == EMULATED && app_count == 3) {
            em_end = INSTR_CREATE_label(ctx);
            instrlist_meta_append(bb, em_end);
        }
        if (shape == META && (app_count == 0 || app_count == 2))
            instrlist_meta_append(bb, INSTR_CREATE_nop(ctx));
        instrlist_append(bb, inst);
        assert(app_count < MAX_APPS);
        apps[app_count++] = inst;
        p = next;
    }
    assert(app_count > 0);
    return bb;
}

/* Compute the inclusive suffix before insertion, independently of both
 * the original cursor and the proposed plan. Two physical instructions
 * in an emulation region count as one and have no exact suffix. */
static void expect_writes(void *ctx, enum shape shape) {
    unsigned writes = 0;
    for (unsigned i = 0; i < app_count; ++i) {
        expected_word[i] = 0;
        fallback[i] = NO_CALLBACK;
        if (!instr_writes_memory(apps[i]))
            continue;
        ++writes;
        uintptr_t pc = (uintptr_t)instr_get_app_pc(apps[i]);
        unsigned length = instr_length(ctx, apps[i]);
        assert(length > 0 && length <= 15);
        suffix[i] = app_count - i;
        if (shape == EMULATED) {
            assert(em_start && em_end);
            if (i == 0)
                --suffix[i];
            if (i == 1 || i == 2)
                suffix[i] = 0;
        }
        if (!pc || pc >> 48 || shape == GAP)
            fallback[i] = EXPECT_CALLBACK;
        else
            expected_word[i] = (pc & 0x1ffffu) | (length << 17) | (suffix[i] << 21);
    }
    no_write += writes == 0;
    multi_write += writes >= 2;
}

static void check_metadata(void *ctx, instrlist_t *bb) {
    unsigned i = 0;
    bool has_save = false;
    for (instr_t *in = instrlist_first(bb), *next; in; in = next) {
        next = instr_get_next(in);
        if (instr_is_app(in)) {
            assert(i < app_count && in == apps[i]);
            assert(!expected_word[i] && fallback[i] != EXPECT_CALLBACK);
            ++i;
            /* Mark each original instruction without having to relocate
             * application branches that may be out of range. */
            instrlist_replace(bb, in, INSTR_CREATE_nop(ctx));
            instr_destroy(ctx, in);
            has_save = false;
        } else if (instr_raw_bits_valid(in) && instr_get_opcode(in) == OP_mov_st &&
                   instr_length(ctx, in) == 12) {
            assert(i < app_count && expected_word[i]);
            const byte *raw = instr_get_raw_bits(in);
            static const byte header[] = {0x65, 0xc7, 0x04, 0x25};
            uint32_t offset, word;
            memcpy(&offset, raw + 4, sizeof(offset));
            memcpy(&word, raw + 8, sizeof(word));
            assert(memcmp(raw, header, sizeof(header)) == 0);
            assert(offset == raw_tls_offset + RAW_TLS_WRITE * 8 + 4);
            assert(word == expected_word[i]);
            expected_word[i] = 0;
            ++packs;
            store_saves += has_save;
            printf(" pc%u=%08x", i, word);
        } else if (instr_get_opcode(in) == OP_mov_st && instr_num_dsts(in) == 1 &&
                   (is_raw_slot(instr_get_dst(in, 0), RAW_TLS_SECOND_INDEX) ||
                    is_raw_slot(instr_get_dst(in, 0), RAW_TLS_MORE_INDICES))) {
            ++saves;
            has_save = true;
            printf(" save%u", i);
        } else if (instr_is_label(in) && in != em_start && in != em_end) {
            ++chain_labels;
        }
    }
    assert(i == app_count);
}

static void check_block(void *ctx, const byte *data, size_t n, enum shape shape) {
    byte reference[MAX_ENCODING];
    size_t reference_length = 0;
    for (unsigned pass = 0; pass < 4; ++pass) {
        byte code[4096] = {0};
        assert(n < sizeof(code) - 16);
        memcpy(code, data, n);
        app_pc base = (app_pc)(uintptr_t)(shape == HIGH ? 0x112345679fffeUL : 0x12345679fffeUL);
        instrlist_t *bb = decode_block(ctx, code, n, base, shape);
        expect_writes(ctx, shape);
        ++blocks;
        app_insns += app_count;
        dead += entry_flags_dead(bb);
        printf("%u %u %u %u", blocks, pass, app_count, shape);
        dr_emit_flags_t flags = durante_bb_event(ctx, base, bb, pass & 1, pass & 2);
        assert(flags == DR_EMIT_DEFAULT);
        check_metadata(ctx, bb);

        byte encoded[MAX_ENCODING];
        byte *end = instrlist_encode(ctx, bb, encoded, true);
        assert(end && end > encoded && end < encoded + sizeof(encoded));
        size_t length = end - encoded;
        if (pass == 0) {
            memcpy(reference, encoded, length);
            reference_length = length;
        } else {
            assert(length == reference_length && memcmp(reference, encoded, length) == 0);
        }
        putchar(' ');
        for (byte *p = encoded; p < end; ++p)
            printf("%02x", *p);
        putchar('\n');
        instrlist_clear_and_destroy(ctx, bb);
    }
}

/* Keep each instruction two bytes long so each pattern has the same layout.
 * Vary store density, flag liveness, load/store alternation and final branch. */
static const char *pattern_instruction(unsigned pattern, unsigned i, unsigned count) {
    const char *move = "\x89\xd1";
    const char *store = "\x89\x18";
    const char *clear = "\x31\xc0";
    switch (pattern) {
    case 0: return move;
    case 1: return store;
    case 2: return i == 0 ? store : move;
    case 3: return i == count - 1 ? store : move;
    case 4: return i % 3 == 0 ? store : move;
    case 5: return i % 2 ? clear : "\x01\x18";
    case 6: return i % 2 ? store : clear;
    case 7:
        if (i == count - 1)
            return "\x75\x05";
        return i % 2 ? "\x8b\x18" : "\x89\x08";
    case 8:
        if (i == count - 1)
            return "\xff\xd0";
        return i == 3 ? "\x39\xc3" : move;
    default: abort();
    }
}

static void check_patterns(void *ctx) {
    static const unsigned longer[] = {33, 64, 127, 128, 129, 256};
    for (unsigned n = 1; n <= 32 + sizeof(longer) / sizeof(*longer); ++n) {
        unsigned count = n <= 32 ? n : longer[n - 33];
        for (unsigned pattern = 0; pattern < 9; ++pattern) {
            byte bytes[2 * MAX_APPS];
            assert(count <= MAX_APPS);
            for (unsigned i = 0; i < count; ++i)
                memcpy(bytes + 2 * i, pattern_instruction(pattern, i, count), 2);
            check_block(ctx, bytes, 2 * count, REGULAR);
        }
    }
}

#define CASE(shape, code) check_block(ctx, (const byte *)(code), sizeof(code) - 1, shape)

int main(void) {
    void *ctx = dr_standalone_init();
    assert(ctx);
    raw_tls_register = DR_SEG_GS;
    raw_tls_offset = 128;
    static live_work_t page;
    live_work = &page;
    raw_tls_slots = RAW_TLS_LIVE_SLOTS;
    raw_tls_enabled = flat_inline = tls_live = rep_bytes_enabled = true;

    /* First-instruction store, dead flags and a repeated dependent read. */
    CASE(REGULAR, "\x89\x18\x31\xc0");
    CASE(REGULAR, "\x31\xc0\x89\x18\x48\x89\x07");
    CASE(REGULAR, "\x48\x8b\x00\x48\x8b\x00\x48\x39\xc7\x75\xf5");
    /* Save an address at an indexed store, a base-only store or a lookup. */
    CASE(REGULAR, "\x48\xc1\xe9\x04\x48\xc1\xe9\x08\x03\x14\x88\x89\x14\x88"
                  "\x03\x5c\x88\x04\x89\x5c\x88\x04\x89\xd1\x39\xd2\x75\xa4");
    CASE(REGULAR, "\x48\xc1\xe9\x04\x48\xc1\xe9\x08\x4c\x8d\x1c\x88\x41\x03\x13"
                  "\x41\x89\x13\x41\x89\xd3\x39\xd2\x75\xa7");
    CASE(REGULAR, "\x41\x8b\x45\x00\x49\x83\xc5\x04\x44\x8b\x04\x86"
                  "\x42\x89\x04\x81\x4d\x39\xcd\x75\xeb");
    /* REP, syscall, implicit stack writes, atomic updates and a branch. */
    CASE(REGULAR, "\xf3\xa4");
    CASE(REGULAR, "\xf3\x48\xab");
    CASE(REGULAR, "\x0f\x05");
    CASE(REGULAR, "\xcd\x80");
    CASE(REGULAR, "\x50\x53\x48\x83\xec\x08\xff\xd0");
    CASE(REGULAR, "\x89\x18\xe8\x7f\x00\x00\x00");
    CASE(REGULAR, "\xf0\x48\x01\x18\x87\x18\xc3");
    CASE(REGULAR, "\x89\x18\x0f\x85\xc0\xff\xff\xff");
    for (int shape = REGULAR; shape <= NEAR_GAP; ++shape)
        CASE(shape, "\x89\x18\x89\x08\x89\x10\x31\xc0\x89\x30");
    check_patterns(ctx);

    fprintf(stderr, "blocks=%u apps=%u no_store=%u multiple_stores=%u flags_dead=%u packed=%u "
            "fallback=%u saves=%u same_store=%u rep=%u syscall=%u chain_labels=%u\n",
            blocks, app_insns, no_write, multi_write, dead, packs, callbacks, saves,
            store_saves, reps, syscalls, chain_labels);
    assert(no_write && multi_write && dead && dead < blocks && packs && callbacks &&
           saves && store_saves && reps && syscalls && chain_labels);
    assert(!fflush(stdout));
    dr_standalone_exit();
    return 0;
}
