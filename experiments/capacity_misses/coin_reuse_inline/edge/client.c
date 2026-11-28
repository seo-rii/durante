/* Drive the registered emitter with synthetic effective addresses while the
 * real app store always writes to mapped memory. The release client is unmodified. */
#define dr_client_main reuse_original_init
#include "../inline.c"
#undef dr_client_main

static bool seed_overflow;

static dr_emit_flags_t test_insert(void *ctx, void *tag, instrlist_t *bb, instr_t *at,
                                   bool trace, bool translating, void *data) {
    (void)tag;
    (void)trace;
    (void)translating;
    (void)data;
    if (!instr_is_app(at) || instr_get_opcode(at) != OP_mov_st ||
        !opnd_is_memory_reference(instr_get_dst(at, 0)))
        return DR_EMIT_DEFAULT;
    site_t *site = site_for(instr_get_app_pc(at));
    if (seed_overflow && !site->visits && !site->wrapped)
        site->visits = UINT64_MAX;
    emit(ctx, bb, at, opnd_create_base_disp(DR_REG_RDI, DR_REG_NULL, 0, 0, OPSZ_8), site);
    return DR_EMIT_DEFAULT;
}

DR_EXPORT void dr_client_main(client_id_t id, int argc, const char **argv) {
    if (argc != 4 || (strcmp(argv[3], "empty") && strcmp(argv[3], "overflow")))
        fail("expected empty or overflow test state");
    seed_overflow = !strcmp(argv[3], "overflow");
    reuse_original_init(id, 3, argv);
    if (!drmgr_unregister_bb_insertion_event(insert) ||
        !drmgr_register_bb_instrumentation_event(NULL, test_insert, NULL))
        fail("unable to install emitter fixture");
}
