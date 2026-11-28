/* Inline repeat counting at the same scalar MOV store PC.
 * This experiment accepts uninterrupted, single-thread, single-image executions. */
#include "dr_api.h"
#include "drmgr.h"
#include "../../../client/durante_runtime.h"
#include <stdint.h>
#include <string.h>

typedef struct {
    app_pc pc;
    uintptr_t last;
    uint64_t visits;
    uint64_t repeats;
    uint32_t wrapped;
} site_t;

/* This lookup runs at translation only. Multiple translations of one original
 * store share a record. Refuse exhaustion instead of aliasing unrelated stores. */
enum { CAPACITY = 16384 };
static site_t *sites;
static reg_id_t tls_segment;
static uint tls_offset;
enum { SAVE_RAX, SAVE_R11, TLS_SLOTS };
static volatile int threads;
static file_t output;

static void fail(const char *message) {
    dr_fprintf(STDERR, "store_reuse: %s\n", message);
    dr_abort_with_code(1);
}

static site_t *site_for(app_pc pc) {
    size_t start = (uintptr_t)pc % CAPACITY;
    for (size_t i = 0; i < CAPACITY; ++i) {
        site_t *site = &sites[(start + i) % CAPACITY];
        if (site->pc == NULL)
            site->pc = pc;
        if (site->pc == pc)
            return site;
    }
    fail("store site table full");
    return NULL;
}

static bool full_gpr(reg_id_t reg) {
    return reg == DR_REG_NULL || (reg_is_gpr(reg) && reg_get_size(reg) == OPSZ_8);
}

static void save_reg(void *ctx, instrlist_t *bb, instr_t *at, unsigned slot, reg_id_t reg) {
    dr_insert_write_raw_tls(ctx, bb, at, tls_segment, tls_offset + slot * sizeof(void *), reg);
}

static void restore_reg(void *ctx, instrlist_t *bb, instr_t *at, unsigned slot, reg_id_t reg) {
    dr_insert_read_raw_tls(ctx, bb, at, tls_segment, tls_offset + slot * sizeof(void *), reg);
}

/* Store PCs and their records are bound at translation. The table is allocated
 * in DR's code-cache-reachable heap, so each field uses a RIP-relative operand.
 * No application register or flag changes survive the inserted instructions. */
static void emit(void *ctx, instrlist_t *bb, instr_t *at, opnd_t dst, site_t *site) {
    reg_id_t addr = opnd_get_base(dst);
    bool scratch = addr == DR_REG_NULL || addr == DR_REG_RAX ||
                   opnd_get_index(dst) != DR_REG_NULL || opnd_get_disp(dst) != 0;
    if (scratch) {
        /* Evaluate the original EA before touching RAX for flag preservation.
         * LEA reads its inputs before writing R11, even if it is an input. */
        addr = DR_REG_R11;
        save_reg(ctx, bb, at, SAVE_R11, addr);
        opnd_set_size(&dst, OPSZ_lea);
        instrlist_meta_preinsert(bb, at, INSTR_CREATE_lea(ctx, opnd_create_reg(addr), dst));
    }
    save_reg(ctx, bb, at, SAVE_RAX, DR_REG_RAX);
    dr_save_arith_flags_to_xax(ctx, bb, at);
    opnd_t visits = opnd_create_rel_addr(&site->visits, OPSZ_8);
    opnd_t last = opnd_create_rel_addr(&site->last, OPSZ_8);
    opnd_t address = opnd_create_reg(addr);
    instr_t *store = INSTR_CREATE_label(ctx);
    instr_t *done = INSTR_CREATE_label(ctx);
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_cmp(ctx, address, last));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_jcc(ctx, OP_jnz, opnd_create_instr(store)));
    /* An initial visit to address zero is distinct from an actual repeat. */
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_cmp(ctx, visits, OPND_CREATE_INT8(0)));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_jcc(ctx, OP_jz, opnd_create_instr(store)));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_inc(ctx, opnd_create_rel_addr(&site->repeats, OPSZ_8)));
    instrlist_meta_preinsert(bb, at, store);
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_mov_st(ctx, last, address));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_inc(ctx, visits));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_jcc(ctx, OP_jnz, opnd_create_instr(done)));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_mov_st(ctx, opnd_create_rel_addr(&site->wrapped, OPSZ_4), OPND_CREATE_INT32(1)));
    instrlist_meta_preinsert(bb, at, done);
    dr_restore_arith_flags_from_xax(ctx, bb, at);
    restore_reg(ctx, bb, at, SAVE_RAX, DR_REG_RAX);
    if (scratch)
        restore_reg(ctx, bb, at, SAVE_R11, DR_REG_R11);
}

static dr_emit_flags_t insert(void *ctx, void *tag, instrlist_t *bb, instr_t *instr,
                              bool trace, bool translating, void *data) {
    (void)tag;
    (void)translating;
    (void)data;
    if (trace)
        fail("requires -disable_traces");
    if (!instr_is_app(instr) || instr_get_opcode(instr) != OP_mov_st ||
        instr_num_srcs(instr) != 1 || instr_num_dsts(instr) != 1)
        return DR_EMIT_DEFAULT;
    opnd_t src = instr_get_src(instr, 0), dst = instr_get_dst(instr, 0);
    if (!opnd_is_reg(src) || !reg_is_gpr(opnd_get_reg(src)) || !opnd_is_near_base_disp(dst) ||
        opnd_is_disp_short_addr(dst) || opnd_is_vsib(dst))
        return DR_EMIT_DEFAULT;
    reg_id_t base = opnd_get_base(dst), index = opnd_get_index(dst);
    unsigned bytes = opnd_size_in_bytes(opnd_get_size(dst));
    if (!full_gpr(base) || !full_gpr(index) || (bytes != 1 && bytes != 2 && bytes != 4 && bytes != 8))
        return DR_EMIT_DEFAULT;
    app_pc pc = instr_get_app_pc(instr);
    if (pc == NULL)
        fail("missing original store PC");
    emit(ctx, bb, instr, dst, site_for(pc));
    return DR_EMIT_DEFAULT;
}

static void thread_init(void *ctx) {
    (void)ctx;
    if (dr_atomic_add32_return_sum(&threads, 1) != 1)
        fail("requires a single application thread");
}

static void fork_init(void *ctx) {
    (void)ctx;
    fail("requires a single application process");
}

static void finish(void) {
    uint64_t visits = 0, repeats = 0;
    site_t *hottest = NULL;
    for (size_t i = 0; i < CAPACITY; ++i) {
        site_t *s = &sites[i];
        if (s->wrapped)
            fail("site visit count overflow");
        if (UINT64_MAX - visits < s->visits || UINT64_MAX - repeats < s->repeats)
            fail("total overflow");
        visits += s->visits;
        repeats += s->repeats;
        if (s->repeats && (!hottest || s->repeats > hottest->repeats ||
            (s->repeats == hottest->repeats && (uintptr_t)s->pc < (uintptr_t)hottest->pc)))
            hottest = s;
    }
    dr_fprintf(output, "{\"store_visits\":%llu,\"repeated_destinations\":%llu,\"top_pc\":%llu,\"top_repeats\":%llu}\n",
               (unsigned long long)visits, (unsigned long long)repeats,
               (unsigned long long)(hottest ? (uintptr_t)hottest->pc : 0),
               (unsigned long long)(hottest ? hottest->repeats : 0));
    dr_close_file(output);
    drmgr_unregister_bb_insertion_event(insert);
    drmgr_unregister_thread_init_event(thread_init);
    dr_raw_tls_cfree(tls_offset, TLS_SLOTS);
    dr_global_free(sites, CAPACITY * sizeof(*sites));
    drmgr_exit();
}

DR_EXPORT void dr_client_main(client_id_t id, int argc, const char **argv) {
    (void)id;
    uint64 ignore;
    if (dr_durante_runtime_abi_version() != DR_DURANTE_RUNTIME_ABI_VERSION ||
        !dr_get_integer_option("cleancall_ignore_eflags", &ignore) || ignore)
        fail("requires the prepared runtime and full clean-call flag preservation");
    if (argc != 3 || strcmp(argv[1], "-out") != 0)
        fail("expected -out FILE");
    sites = dr_global_alloc(CAPACITY * sizeof(*sites));
    if (sites == NULL || !dr_raw_tls_calloc(&tls_segment, &tls_offset, TLS_SLOTS, 0))
        fail("unable to allocate reachable site table or private TLS");
    memset(sites, 0, CAPACITY * sizeof(*sites));
    output = dr_open_file(argv[2], DR_FILE_WRITE_OVERWRITE);
    if (output == INVALID_FILE || !drmgr_init() || !drmgr_register_thread_init_event(thread_init) ||
        !drmgr_register_bb_instrumentation_event(NULL, insert, NULL))
        fail("unable to initialize diagnostic");
    dr_register_fork_init_event(fork_init);
    dr_register_exit_event(finish);
}
