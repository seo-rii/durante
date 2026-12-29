/* Encode just the callback arguments with the installed SDK. Verify each
 * half, the order of the patch sites, and the fallback for signed disp32. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include CLIENT_SOURCE

static unsigned check(void *ctx, unsigned offset, bool compact) {
    raw_tls_offset = offset;
    raw_tls_register = DR_SEG_GS;
    unsigned slot[] = {RAW_TLS_BOUNDARY_COUNT, RAW_TLS_BOUNDARY_COUNT, RAW_TLS_FLOW,
                       RAW_TLS_FLOW, RAW_TLS_BOUNDARY_PC, RAW_TLS_BOUNDARY_PC};
    uint32_t value[] = {111, 222, 333, 0, 444, 555};
    instr_t *imm[6];
    instrlist_t *bb = instrlist_create(ctx);
    instr_t *end = INSTR_CREATE_label(ctx);
    app_pc pc = (app_pc)((uint64_t)value[5] << 32 | value[4]);
    emit_tls_slow_path(ctx, bb, NULL, value[0], pc, imm, value[1], value[2], end);
    instrlist_meta_append(bb, end);
    uint32_t reg = 0;
    instr_t *in = instrlist_first(bb);
    unsigned length = 0;
    if (compact) {
        assert(instr_get_opcode(in) == OP_mov_imm && is_reg(instr_get_dst(in, 0), DR_REG_ECX));
        reg = (uint32_t)opnd_get_immed_int(instr_get_src(in, 0));
        length += instr_length(ctx, in);
        in = instr_get_next(in);
    }
    for (unsigned i = 0; i < 6; ++i, in = instr_get_next(in)) {
        assert(in == imm[i] && instr_get_opcode(in) == OP_mov_st);
        opnd_t mem = instr_get_dst(in, 0);
        assert(opnd_get_segment(mem) == DR_SEG_GS && opnd_get_size(mem) == OPSZ_4);
        assert(opnd_get_base(mem) == (compact ? DR_REG_RCX : DR_REG_NULL));
        assert(opnd_get_index(mem) == DR_REG_NULL);
        assert((int64_t)reg + opnd_get_disp(mem) ==
               (int32_t)(offset + slot[i] * sizeof(void *) + 4 * (i & 1)));
        assert((uint32_t)opnd_get_immed_int(instr_get_src(in, 0)) == value[i]);
        length += instr_length(ctx, in);
    }
    assert(instr_get_opcode(in) == OP_lea && instr_get_opcode(instr_get_next(in)) == OP_jmp_ind);
    byte buf[512];
    assert(encode_sequence(ctx, bb, buf) ==
           length + instr_length(ctx, in) + instr_length(ctx, instr_get_next(in)));
    instrlist_clear_and_destroy(ctx, bb);
    return length;
}

int main(int argc, char **argv) {
    assert(argc == 2 && (!strcmp(argv[1], "regular") || !strcmp(argv[1], "compact")));
    bool compact = !strcmp(argv[1], "compact");
    void *ctx = dr_standalone_init();
    unsigned normal = check(ctx, 4096, compact);
    unsigned zero = check(ctx, 0, compact);
    unsigned negative = check(ctx, (unsigned)-4096, false);
    unsigned crossing = check(ctx, INT32_MAX - RAW_TLS_BOUNDARY_PC * sizeof(void *), false);
    printf("%s: normal %u zero %u negative %u crossing %u\n", argv[1], normal, zero, negative, crossing);
    assert(normal == zero && normal == (compact ? 52 : 72));
    assert(negative == 72 && crossing == 72);
    dr_standalone_exit();
    return 0;
}
