/* Histogram for uninterrupted single-threaded Linux x86-64 contest programs. */
#include "dr_api.h"
#include "drmgr.h"
#include "../../client/cpuid_emulation.h"
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum { MAX_SITES = 16384 };
typedef struct {
    uintptr_t offset, target;
    uint64_t visits;
} site_t;

static site_t sites[MAX_SITES];
static unsigned used;
static uintptr_t base, end;
static void *site_lock;
static file_t output;
static process_id_t owner;
static volatile int threads;

static void fail(const char *reason) {
    dr_fprintf(STDERR, "loop_profile: %s\n", reason);
    dr_abort_with_code(1);
}

static void invalid_cpuid(void *ctx) {
    (void)ctx;
    fail("unsupported processor-state request");
}

static void thread_init(void *ctx) {
    (void)ctx;
    if (dr_atomic_add32_return_sum(&threads, 1) != 1)
        fail("multiple application threads");
}

static void fork_init(void *ctx) {
    (void)ctx;
    fail("multiple application processes");
}

/* Stable addresses in the code cache, including after a fragment is rebuilt.
 * Lookups run at translation time. Ordinary execution never takes this lock. */
static site_t *lookup(uintptr_t offset, uintptr_t target) {
    dr_mutex_lock(site_lock);
    unsigned index = 0;
    while (index < used && sites[index].offset != offset)
        ++index;
    if (index == used) {
        if (used == MAX_SITES)
            fail("branch site capacity exceeded");
        sites[used++] = (site_t){ .offset = offset, .target = target };
    } else if (sites[index].target != target) {
        fail("main executable branch changed target");
    }
    dr_mutex_unlock(site_lock);
    return &sites[index];
}

static dr_emit_flags_t insert(void *ctx, void *tag, instrlist_t *bb, instr_t *where,
                              bool trace, bool translating, void *user_data) {
    (void)tag; (void)trace; (void)translating; (void)user_data;
    if (!instr_is_app(where) || !instr_is_cbr(where))
        return DR_EMIT_DEFAULT;
    uintptr_t pc = (uintptr_t)instr_get_app_pc(where);
    opnd_t dest = instr_get_target(where);
    if (pc < base || pc >= end || !opnd_is_pc(dest))
        return DR_EMIT_DEFAULT;
    uintptr_t target = (uintptr_t)opnd_get_pc(dest);
    if (target < base || target >= pc)
        return DR_EMIT_DEFAULT;
    site_t *s = lookup(pc - base, target - base);

    /* The application branch still consumes its original flags and RCX. JRCXZ
     * suppresses the store on wrap. A saturated result is refused at exit. */
    opnd_t rcx = opnd_create_reg(DR_REG_RCX);
    opnd_t counter = opnd_create_rel_addr(&s->visits, OPSZ_8);
    instr_t *restore = INSTR_CREATE_label(ctx);
    dr_save_reg(ctx, bb, where, DR_REG_RCX, SPILL_SLOT_1);
    instrlist_meta_preinsert(bb, where, INSTR_CREATE_mov_ld(ctx, rcx, counter));
    instrlist_meta_preinsert(bb, where, INSTR_CREATE_lea(ctx, rcx,
        opnd_create_base_disp(DR_REG_RCX, DR_REG_NULL, 0, 1, OPSZ_lea)));
    instrlist_meta_preinsert(bb, where, INSTR_CREATE_jecxz(ctx, opnd_create_instr(restore)));
    instrlist_meta_preinsert(bb, where, INSTR_CREATE_mov_st(ctx, counter, rcx));
    instrlist_meta_preinsert(bb, where, restore);
    dr_restore_reg(ctx, bb, where, DR_REG_RCX, SPILL_SLOT_1);
    return DR_EMIT_DEFAULT;
}

static int order_offset(const void *left, const void *right) {
    const site_t *a = left, *b = right;
    return (a->offset > b->offset) - (a->offset < b->offset);
}

static void finish(void) {
    if (threads != 1 || owner != dr_get_process_id())
        fail("invalid single-process run");
    qsort(sites, used, sizeof(sites[0]), order_offset);
    dr_fprintf(output, "{\"schema\":1,\"complete\":true,\"cpuid_profile\":\"%s\","
                       "\"pid\":%u,\"threads\":1,\"sites\":[", durante_cpuid_profile_name(durante_cpuid_active), (unsigned)owner);
    bool comma = false;
    for (unsigned i = 0; i < used; ++i) {
        const site_t *s = &sites[i];
        if (s->visits == UINT64_MAX)
            fail("saturated counter");
        if (s->visits == 0)
            continue;
        dr_fprintf(output, "%s{\"offset\":%llu,\"target\":%llu,\"visits\":%llu}",
                   comma ? "," : "", (unsigned long long)s->offset,
                   (unsigned long long)s->target, (unsigned long long)s->visits);
        comma = true;
    }
    dr_fprintf(output, "]}\n");
    dr_close_file(output);
    drmgr_unregister_bb_insertion_event(insert);
    drmgr_unregister_bb_app2app_event(durante_cpuid_app2app);
    drmgr_unregister_thread_init_event(thread_init);
    dr_mutex_destroy(site_lock);
    drmgr_exit();
}

DR_EXPORT void dr_client_main(client_id_t id, int argc, const char *argv[]) {
    (void)id;
    if (argc != 3 || strcmp(argv[1], "-out"))
        fail("expected -out NEW_FILE");
    output = dr_open_file(argv[2], DR_FILE_WRITE_REQUIRE_NEW | DR_FILE_CLOSE_ON_FORK);
    if (output == INVALID_FILE)
        fail("cannot create output file");
    module_data_t *main = dr_get_main_module();
    if (main == NULL)
        fail("main executable unavailable");
    base = (uintptr_t)main->start;
    end = (uintptr_t)main->end;
    dr_free_module_data(main);
    owner = dr_get_process_id();
    site_lock = dr_mutex_create();
    if (!drmgr_init())
        fail("cannot initialize instrumentation");
    const char *missing = durante_cpuid_enable(durante_cpuid_profile_parse("x86-64-v2"), invalid_cpuid);
    if (missing != NULL)
        fail(missing);
    if (!drmgr_register_thread_init_event(thread_init) ||
        !drmgr_register_bb_app2app_event(durante_cpuid_app2app, NULL) ||
        !drmgr_register_bb_instrumentation_event(NULL, insert, NULL))
        fail("cannot register instrumentation");
    dr_register_fork_init_event(fork_init);
    dr_register_exit_event(finish);
}
