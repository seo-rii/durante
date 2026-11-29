/* Count consecutive equal destination addresses at the same scalar MOV store PC.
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
} site_t;

/* This lookup runs at translation only. Multiple translations of one original
 * store share a record. Refuse exhaustion instead of aliasing unrelated stores. */
enum { CAPACITY = 16384 };
static site_t sites[CAPACITY];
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

static void record(site_t *site, uintptr_t base, uintptr_t index, uintptr_t scale, uintptr_t displacement) {
    uintptr_t address = base + index * scale + displacement;
    if (site->visits != 0 && site->last == address)
        ++site->repeats;
    site->last = address;
    if (++site->visits == 0)
        fail("site visit count overflow");
}

static bool full_gpr(reg_id_t reg) {
    return reg == DR_REG_NULL || (reg_is_gpr(reg) && reg_get_size(reg) == OPSZ_8);
}

static opnd_t reg_or_zero(reg_id_t reg) {
    return reg == DR_REG_NULL ? OPND_CREATE_INTPTR(0) : opnd_create_reg(reg);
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
    dr_insert_clean_call(ctx, bb, instr, (void *)record, false, 5,
        OPND_CREATE_INTPTR(site_for(pc)), reg_or_zero(base), reg_or_zero(index),
        OPND_CREATE_INTPTR(opnd_get_scale(dst)), OPND_CREATE_INTPTR((intptr_t)opnd_get_disp(dst)));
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
    output = dr_open_file(argv[2], DR_FILE_WRITE_OVERWRITE);
    if (output == INVALID_FILE || !drmgr_init() || !drmgr_register_thread_init_event(thread_init) ||
        !drmgr_register_bb_instrumentation_event(NULL, insert, NULL))
        fail("unable to initialize diagnostic");
    dr_register_fork_init_event(fork_init);
    dr_register_exit_event(finish);
}
