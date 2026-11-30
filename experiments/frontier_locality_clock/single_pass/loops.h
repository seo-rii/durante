/* Two extra fixed branch counters for the single-pass operator. The original
 * locality client is still built without FRONTIER_COUNT_LOOPS. */
enum { QUEUE_SITE = 0x3e8d, FILL_SITE = 0xe0656 };
static app_pc queue_pc, fill_pc;
static uint64_t queue_visits, fill_visits;

static void bind_frontier_loops(const module_data_t *main) {
    /* cmp eax,ebx; jl 0x403e78 and cmp rdx,rdi; jb 0x4e0640. Checking the
     * opcodes and destinations is independent of whether an input visits them. */
    static const byte queue_code[] = {0x39,0xd8,0x7c,0xe9};
    static const byte fill_code[] = {0x48,0x39,0xfa,0x72,0xe8};
    byte queue_bytes[sizeof(queue_code)], fill_bytes[sizeof(fill_code)];
    if ((size_t)(main->end - main->start) < FILL_SITE + 2)
        fail("main executable lacks registered queue or fill site");
    queue_pc = main->start + QUEUE_SITE;
    fill_pc = main->start + FILL_SITE;
    if (!dr_safe_read(queue_pc - 2, sizeof(queue_bytes), queue_bytes, NULL) ||
        memcmp(queue_bytes, queue_code, sizeof(queue_code)) ||
        !dr_safe_read(fill_pc - 3, sizeof(fill_bytes), fill_bytes, NULL) ||
        memcmp(fill_bytes, fill_code, sizeof(fill_code)))
        fail("queue or fill branch does not match registered machine code");
}

static void count_frontier_loop(void *ctx, instrlist_t *bb, instr_t *at) {
    app_pc pc = instr_get_app_pc(at);
    if (pc != queue_pc && pc != fill_pc)
        return;
    /* Count every evaluation of the branch, including its final untaken
     * evaluation. LEA and JRCXZ preserve the application's comparison flags. */
    opnd_t counter = opnd_create_rel_addr(pc == queue_pc ? &queue_visits : &fill_visits, OPSZ_8);
    opnd_t rcx = opnd_create_reg(DR_REG_RCX);
    instr_t *restore = INSTR_CREATE_label(ctx);
    dr_save_reg(ctx, bb, at, DR_REG_RCX, SPILL_SLOT_1);
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_mov_ld(ctx, rcx, counter));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_lea(ctx, rcx,
        opnd_create_base_disp(DR_REG_RCX, DR_REG_NULL, 0, 1, OPSZ_lea)));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_jecxz(ctx, opnd_create_instr(restore)));
    instrlist_meta_preinsert(bb, at, INSTR_CREATE_mov_st(ctx, counter, rcx));
    instrlist_meta_preinsert(bb, at, restore);
    dr_restore_reg(ctx, bb, at, DR_REG_RCX, SPILL_SLOT_1);
}
