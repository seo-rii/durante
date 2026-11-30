/* Cold direct-mapped shadow for the visited[] read of the registered frontier ELF.
 * The runner binds the complete ELF digest. Addresses are relative to the first
 * visited byte, so relocation of the allocation cannot change shadow set indices. */
#include "dr_api.h"
#include "drmgr.h"
#include "../../client/cpuid_emulation.h"
#include <stdint.h>
#include <string.h>

enum { READ_SITE = 0x3e98, LINE_SHIFT = 6, SETS = 512 };
static uint64_t tags[SETS], reads, misses;
static app_pc read_pc;
static file_t output;
static process_id_t owner;
static volatile int threads;

static void fail(const char *reason) {
    dr_fprintf(STDERR, "frontier_locality: %s\n", reason);
    dr_abort_with_code(1);
}

#ifdef FRONTIER_COUNT_LOOPS
#include "single_pass/loops.h"
#endif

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

static dr_emit_flags_t insert(void *ctx, void *tag, instrlist_t *bb, instr_t *at,
                              bool trace, bool translating, void *data) {
    (void)tag; (void)translating; (void)data;
    if (trace)
        fail("requires -disable_traces");
#ifdef FRONTIER_COUNT_LOOPS
    if (instr_is_app(at))
        count_frontier_loop(ctx, bb, at);
#endif
    if (!instr_is_app(at) || instr_get_app_pc(at) != read_pc)
        return DR_EMIT_DEFAULT;

    /* The matched CMP unconditionally defines all arithmetic flags before its
     * JNE. The inline shadow may clobber them before that CMP. Scratch GPRs
     * are saved even when they currently appear dead in the registered image. */
    dr_save_reg(ctx, bb, at, DR_REG_RCX, SPILL_SLOT_1);
    dr_save_reg(ctx, bb, at, DR_REG_RDX, SPILL_SLOT_2);
    dr_save_reg(ctx, bb, at, DR_REG_RDI, SPILL_SLOT_3);
    opnd_t line = opnd_create_reg(DR_REG_RCX);
    opnd_t set = opnd_create_reg(DR_REG_RDX);
    opnd_t slot = opnd_create_base_disp(DR_REG_RDI, DR_REG_RDX, 8, 0, OPSZ_8);
    instr_t *hit = INSTR_CREATE_label(ctx);
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_inc(ctx, opnd_create_rel_addr(&reads, OPSZ_8)));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_mov_ld(ctx, line, opnd_create_reg(DR_REG_RAX)));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_sub(ctx, line, opnd_create_reg(DR_REG_R14)));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_shr(ctx, line, OPND_CREATE_INT8(LINE_SHIFT)));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_mov_ld(ctx, set, line));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_and(ctx, set, OPND_CREATE_INT32(SETS - 1)));
    instrlist_insert_mov_immed_ptrsz(ctx, (ptr_int_t)tags, opnd_create_reg(DR_REG_RDI), bb, at, NULL, NULL);
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_cmp(ctx, line, slot));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_jcc(ctx, OP_jz, opnd_create_instr(hit)));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_mov_st(ctx, slot, line));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_inc(ctx, opnd_create_rel_addr(&misses, OPSZ_8)));
    instrlist_meta_preinsert(bb, at, hit);
    dr_restore_reg(ctx, bb, at, DR_REG_RDI, SPILL_SLOT_3);
    dr_restore_reg(ctx, bb, at, DR_REG_RDX, SPILL_SLOT_2);
    dr_restore_reg(ctx, bb, at, DR_REG_RCX, SPILL_SLOT_1);
    return DR_EMIT_DEFAULT;
}

static void finish(void) {
    /* Each dequeued integer tests at most INT_MAX coins, and the queue holds
     * at most INT_MAX+1 different amounts. Thus 64-bit counts cannot wrap. */
    if (threads != 1 || owner != dr_get_process_id() || reads >= (UINT64_C(1) << 62) || misses > reads)
        fail("invalid single-process counts");
#ifdef FRONTIER_COUNT_LOOPS
    if (reads > queue_visits || queue_visits >= (UINT64_C(1) << 62) || fill_visits == UINT64_MAX)
        fail("invalid queue or fill counts");
    dr_fprintf(output, "{\"queue_site\":%u,\"queue_visits\":%llu,\"fill_site\":%u,\"fill_visits\":%llu,\"locality\":",
               QUEUE_SITE, (unsigned long long)queue_visits, FILL_SITE, (unsigned long long)fill_visits);
#endif
    dr_fprintf(output, "{\"schema\":1,\"complete\":true,\"cpuid_profile\":\"%s\","
                       "\"pid\":%u,\"threads\":1,\"read_site\":%u,\"line_bytes\":%u,\"sets\":%u,"
                       "\"reads\":%llu,\"misses\":%llu}\n",
               durante_cpuid_profile_name(durante_cpuid_active), (unsigned)owner, READ_SITE,
               1U << LINE_SHIFT, SETS, (unsigned long long)reads, (unsigned long long)misses);
#ifdef FRONTIER_COUNT_LOOPS
    dr_fprintf(output, "}\n");
#endif
    dr_close_file(output);
    drmgr_unregister_bb_insertion_event(insert);
    drmgr_unregister_bb_app2app_event(durante_cpuid_app2app);
    drmgr_unregister_thread_init_event(thread_init);
    drmgr_exit();
}

DR_EXPORT void dr_client_main(client_id_t id, int argc, const char *argv[]) {
    (void)id;
    if (argc != 3 || strcmp(argv[1], "-out"))
        fail("expected -out NEW_FILE");
    /* add ebx,r12d; movsxd rax,ebx; add rax,r14; cmp byte [rax],0;
     * jne ...; mov byte [rax],1. Pin register/flags assumptions even when
     * the input never executes the monitored site (e.g. a zero target). */
    static const byte expected[] = {0x44,0x01,0xe3,0x48,0x63,0xc3,0x4c,0x01,0xf0,0x80,0x38,
                                    0x00,0x75,0xdb,0xc6,0x00,0x01};
    byte found[sizeof(expected)];
    module_data_t *main = dr_get_main_module();
    if (main == NULL || (size_t)(main->end - main->start) < READ_SITE + 8)
        fail("main executable lacks registered site");
    read_pc = main->start + READ_SITE;
    if (!dr_safe_read(read_pc - 9, sizeof(found), found, NULL) || memcmp(found, expected, sizeof(found)))
        fail("visited read does not match registered machine code");
#ifdef FRONTIER_COUNT_LOOPS
    bind_frontier_loops(main);
#endif
    dr_free_module_data(main);
    /* No 64-byte line of an unsigned pointer-sized offset can equal UINT64_MAX. */
    memset(tags, 0xff, sizeof(tags));
    owner = dr_get_process_id();
    output = dr_open_file(argv[2], DR_FILE_WRITE_REQUIRE_NEW | DR_FILE_CLOSE_ON_FORK);
    if (output == INVALID_FILE || !drmgr_init())
        fail("cannot initialize output or instrumentation");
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
