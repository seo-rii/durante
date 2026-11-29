/* Translation-only loop classification for complete single-thread x86-64 runs. */
#include "dr_api.h"
#include "drmgr.h"
#include "drreg.h"
#include "drx.h"
#include <stdint.h>
#include <string.h>

enum loop_kind { NONE, WORD_LOOP, FEEDBACK };
static uint64_t visits[3];
static int threads;
static file_t output;

static void fail(const char *message) {
    dr_fprintf(STDERR, "narrow_feedback: %s\n", message);
    dr_abort_with_code(1);
}

static void thread_init(void *ctx) {
    (void)ctx;
    if (dr_atomic_add32_return_sum(&threads, 1) != 1)
        fail("multiple application threads");
}

static void fork_init(void *ctx) {
    (void)ctx;
    fail("multiple processes");
}

static uint32_t reg_bit(reg_id_t reg) {
    if (!reg_is_gpr(reg))
        return 0;
    return 1u << (reg_to_pointer_sized(reg) - DR_REG_RAX);
}

static bool near_word(opnd_t operand) {
    if (!opnd_is_near_base_disp(operand) || opnd_is_disp_short_addr(operand) ||
        opnd_get_size(operand) != OPSZ_2)
        return false;
    reg_id_t base = opnd_get_base(operand), index = opnd_get_index(operand);
    return base != DR_REG_NULL && reg_is_64bit(base) &&
           (index == DR_REG_NULL || reg_is_64bit(index));
}

/* Only accept unconditional 64-bit immediate pointer increments/decrements.
 * Unrecognized writes, including truncating subregister writes, reject the pair. */
static bool advance(instr_t *ins, reg_id_t reg, uint64_t *delta) {
    if (reg == DR_REG_NULL || !instr_writes_to_reg(ins, reg, DR_QUERY_INCLUDE_ALL))
        return true;
    if (instr_num_dsts(ins) != 1 || !opnd_is_reg(instr_get_dst(ins, 0)) ||
        opnd_get_reg(instr_get_dst(ins, 0)) != reg)
        return false;
    int op = instr_get_opcode(ins);
    if (op == OP_inc || op == OP_dec) {
        *delta += op == OP_inc ? UINT64_C(1) : UINT64_MAX;
        return true;
    }
    if ((op == OP_add || op == OP_sub) && opnd_is_immed_int(instr_get_src(ins, 0))) {
        uint64_t amount = (uint64_t)opnd_get_immed_int(instr_get_src(ins, 0));
        *delta += op == OP_add ? amount : -amount;
        return true;
    }
    return false;
}

static bool equal_next_address(instrlist_t *bb, instr_t *load, instr_t *store) {
    opnd_t src = instr_get_src(load, 0), dst = instr_get_dst(store, 0);
    reg_id_t base = opnd_get_base(dst), index = opnd_get_index(dst);
    if (!near_word(src) || opnd_get_base(src) != base || opnd_get_index(src) != index ||
        opnd_get_scale(src) != opnd_get_scale(dst))
        return false;
    uint64_t base_delta = 0, index_delta = 0;
    instr_t *ins = instr_get_next_app(store);
    while (ins != load) {
        if (!ins) {
            ins = instrlist_first_app(bb);
            continue;
        }
        if (!advance(ins, base, &base_delta) || !advance(ins, index, &index_delta))
            return false;
        ins = instr_get_next_app(ins);
    }
    uint64_t offset = base_delta + index_delta * (uint64_t)opnd_get_scale(dst);
    return (uint64_t)opnd_get_disp(src) + offset == (uint64_t)opnd_get_disp(dst);
}

/* A syntactic register/condition-code path to the stored value. A full GPR write
 * kills the prior value. Conditional and partial writes can retain it. Memory
 * addresses are not treated as source values. */
static bool feeds_store(instr_t *load, instr_t *store) {
    uint32_t live = reg_bit(opnd_get_reg(instr_get_dst(load, 0)));
    uint flags_live = 0;
    for (instr_t *ins = instr_get_next_app(load); ins != store; ins = instr_get_next_app(ins)) {
        uint flags = instr_get_eflags(ins, DR_QUERY_INCLUDE_ALL);
        bool dependent = (flags & flags_live) != 0;
        for (int i = 0; i < instr_num_srcs(ins); ++i) {
            opnd_t src = instr_get_src(ins, i);
            if (opnd_is_reg(src))
                dependent |= (reg_bit(opnd_get_reg(src)) & live) != 0;
            else if (instr_get_opcode(ins) == OP_lea && opnd_is_base_disp(src))
                dependent |= ((reg_bit(opnd_get_base(src)) | reg_bit(opnd_get_index(src))) & live) != 0;
        }
        /* xor r,r and sub r,r produce a constant even when r was live. */
        int op = instr_get_opcode(ins);
        if ((op == OP_xor || op == OP_sub) && instr_num_srcs(ins) == 2 &&
            opnd_same(instr_get_src(ins, 0), instr_get_src(ins, 1)))
            dependent = false;
        uint written = EFLAGS_WRITE_TO_READ(flags & EFLAGS_WRITE_ALL);
        flags_live = (flags_live & ~written) | (dependent ? written : 0);
        for (int i = 0; i < instr_num_dsts(ins); ++i) {
            opnd_t dst = instr_get_dst(ins, i);
            if (!opnd_is_reg(dst))
                continue;
            reg_id_t reg = opnd_get_reg(dst);
            uint32_t bit = reg_bit(reg);
            if (!instr_is_predicated(ins) && (reg_is_32bit(reg) || reg_is_64bit(reg)))
                live &= ~bit;
            if (dependent)
                live |= bit;
        }
    }
    return (live & reg_bit(opnd_get_reg(instr_get_src(store, 0)))) != 0;
}

static enum loop_kind classify(void *tag, instrlist_t *bb) {
    instr_t *last = instrlist_last_app(bb);
    if (!last || !instr_is_cbr(last) || !opnd_is_pc(instr_get_target(last)) ||
        opnd_get_pc(instr_get_target(last)) != dr_fragment_app_pc(tag))
        return NONE;
    instr_t *store = NULL;
    for (instr_t *ins = instrlist_first(bb); ins; ins = instr_get_next(ins)) {
        if (drmgr_is_emulation_start(ins) || drmgr_is_emulation_end(ins))
            return NONE;
        if (!instr_is_app(ins) || !instr_writes_memory(ins))
            continue;
        if (store || instr_get_opcode(ins) != OP_mov_st || instr_num_dsts(ins) != 1 ||
            instr_num_srcs(ins) != 1 || !near_word(instr_get_dst(ins, 0)) ||
            !opnd_is_reg(instr_get_src(ins, 0)) || !reg_is_gpr(opnd_get_reg(instr_get_src(ins, 0))))
            return NONE;
        store = ins;
    }
    if (!store)
        return NONE;
    enum loop_kind kind = NONE;
    for (instr_t *ins = instrlist_first_app(bb); ins != store; ins = instr_get_next_app(ins)) {
        if (instr_get_opcode(ins) != OP_movzx || !near_word(instr_get_src(ins, 0)))
            continue;
        kind = WORD_LOOP;
        if (equal_next_address(bb, ins, store) && feeds_store(ins, store))
            return FEEDBACK;
    }
    return kind;
}

static dr_emit_flags_t analyze(void *ctx, void *tag, instrlist_t *bb, bool trace,
                               bool translating, void **data) {
    (void)ctx; (void)translating;
    if (trace)
        fail("disable traces for block classification");
    *data = (void *)(ptr_uint_t)classify(tag, bb);
    return DR_EMIT_DEFAULT;
}

static dr_emit_flags_t insert(void *ctx, void *tag, instrlist_t *bb, instr_t *where,
                              bool trace, bool translating, void *data) {
    (void)tag; (void)trace; (void)translating;
    enum loop_kind kind = (enum loop_kind)(ptr_uint_t)data;
    if (kind != NONE && drmgr_is_first_instr(ctx, where) &&
        !drx_insert_counter_update(ctx, bb, where, SPILL_SLOT_MAX + 1,
                                   &visits[kind], 1, DRX_COUNTER_64BIT))
        fail("cannot insert counter");
    return DR_EMIT_DEFAULT;
}

static void finish(void) {
    dr_fprintf(output, "{\"pid\":%u,\"feedback_visits\":%llu,\"other_word_loop_visits\":%llu}\n",
               (unsigned)dr_get_process_id(), (unsigned long long)visits[FEEDBACK],
               (unsigned long long)visits[WORD_LOOP]);
    dr_close_file(output);
    drmgr_unregister_bb_instrumentation_event(analyze);
    drmgr_unregister_thread_init_event(thread_init);
    drx_exit();
    drreg_exit();
    drmgr_exit();
}

DR_EXPORT void dr_client_main(client_id_t id, int argc, const char *argv[]) {
    (void)id;
    if (argc != 3 || strcmp(argv[1], "-out"))
        fail("expected -out NEW_FILE");
    output = dr_open_file(argv[2], DR_FILE_WRITE_REQUIRE_NEW | DR_FILE_CLOSE_ON_FORK);
    drreg_options_t reg = { .struct_size = sizeof(reg), .num_spill_slots = 3 };
    if (output == INVALID_FILE || !drmgr_init() || drreg_init(&reg) != DRREG_SUCCESS ||
        !drx_init() || !drmgr_register_thread_init_event(thread_init) ||
        !drmgr_register_bb_instrumentation_event(analyze, insert, NULL))
        fail("registration failed");
    dr_register_fork_init_event(fork_init);
    dr_register_exit_event(finish);
}
