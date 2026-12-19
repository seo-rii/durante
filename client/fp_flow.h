/* A short FP loop can be one stage of a longer integer recurrence.
 * Keep only transfers which can be followed through register names alone.
 * No memory or FP value is read by the boundary routine. */
#ifndef DURANTE_FP_FLOW_H
#define DURANTE_FP_FLOW_H

enum {
  FP_OUT = 1u << 28, FP_IN = 2u << 28, FP_LOOP = 3u << 28,
  FP_LEAF = 4u << 28, FP_GUARD = 5u << 28, FP_HEAD = 6u << 28, FP_KIND = 7u << 28,
  FP_SINGLE = 1u << 31,
  FP_REG = 16, FP_NEXT = 20, FP_EXTRA = 24
};

static unsigned fp_xmm(opnd_t operand) {
  if (!opnd_is_reg(operand))
    return 0;
  reg_id_t r = opnd_get_reg(operand);
  return r >= DR_REG_XMM0 && r <= DR_REG_XMM15 ? 1u << (r - DR_REG_XMM0) : 0;
}

static bool fp_zero(instr_t *in) {
  int op = instr_get_opcode(in);
  return (op == OP_pxor || op == OP_xorps || op == OP_xorpd ||
          op == OP_vpxor || op == OP_vxorps || op == OP_vxorpd) &&
         instr_num_srcs(in) == 2 && instr_num_dsts(in) == 1 &&
         opnd_same(instr_get_src(in, 0), instr_get_src(in, 1));
}

static bool fp_copy(int op) {
  return op == OP_movapd || op == OP_movaps || op == OP_movsd || op == OP_movss ||
         op == OP_vmovapd || op == OP_vmovaps;
}

/* A packed operation or a different lane width can mix in unrelated
 * state. Only follow scalar values of one precision through the round. */
static bool fp_scalar(int op, bool *single) {
  switch (op) {
  case OP_addss: case OP_subss: case OP_mulss: case OP_divss: case OP_sqrtss:
  case OP_vaddss: case OP_vsubss: case OP_vmulss: case OP_vdivss: case OP_vsqrtss:
    *single = true;
    return true;
  case OP_addsd: case OP_subsd: case OP_mulsd: case OP_divsd: case OP_sqrtsd:
  case OP_vaddsd: case OP_vsubsd: case OP_vmulsd: case OP_vdivsd: case OP_vsqrtsd:
    *single = false;
    return true;
  default:
    return false;
  }
}

/* Require one carried result and at most one temporary. Propagate
 * only inputs that actually traverse the expensive instruction and
 * reach the last definition of the result. */
static uint32_t fp_body(instr_t *first, instr_t *last, bool loop) {
  unsigned inputs[16], through[16] = {0};
  for (unsigned i = 0; i < 16; ++i)
    inputs[i] = 1u << i;
  unsigned written = 0, interval = 0, latency = 0;
  bool single = false, scalar = false;
  if (!loop && instr_get_next_app(first) != last)
    return 0;
  for (instr_t *in = first; in && in != last; in = instr_get_next_app(in)) {
    int op = instr_get_opcode(in);
    if (op == OP_dec || op == OP_inc || op == OP_sub || op == OP_add ||
        op == OP_cmp || op == OP_test || instr_is_nop(in)) {
      if (!loop || instr_reads_memory(in) || instr_writes_memory(in))
        return 0;
      continue;
    }
    if (instr_num_dsts(in) != 1)
      return 0;
    unsigned dst = fp_xmm(instr_get_dst(in, 0));
    if (!dst)
      return 0;
    unsigned deps = 0, slow = 0;
    if (!fp_zero(in)) {
      bool narrow;
      if (fp_scalar(op, &narrow)) {
        if (scalar && single != narrow)
          return 0;
        scalar = true;
        single = narrow;
      } else if (!fp_copy(op)) {
        return 0;
      }
      unsigned sources = 0;
      for (int i = 0; i < instr_num_srcs(in); ++i) {
        unsigned src = fp_xmm(instr_get_src(in, i));
        if (!src)
          return 0;
        sources |= src;
        deps |= inputs[__builtin_ctz(src)];
        slow |= through[__builtin_ctz(src)];
      }
      /* VEX scalar square root has a second source which only
       * supplies the high lane. Require an unambiguous low input. */
      if ((op == OP_vsqrtss || op == OP_vsqrtsd) && (sources & (sources - 1)))
        return 0;
      durante_fp_cost_t cost = durante_fp_unit(op);
      if (cost.interval) {
        if (interval)
          return 0;
        interval = cost.interval;
        latency = cost.latency;
        slow = deps;
      }
    }
    written |= dst;
    inputs[__builtin_ctz(dst)] = deps;
    through[__builtin_ctz(dst)] = slow;
  }
  unsigned carried = 0;
  for (unsigned i = 0; i < 16; ++i)
    carried |= through[i] & (1u << i);
  if (!carried || (carried & (carried - 1)))
    return 0;
  unsigned result = __builtin_ctz(carried);
  unsigned live = through[result];
  unsigned scratch = written & ~carried;
  if ((scratch & (scratch - 1)) || (scratch & inputs[result]))
    return 0;
  unsigned tag = live | (result << FP_REG) | (single ? FP_SINGLE : 0);
  if (!loop)
    return !scratch && live == carried ? tag | FP_LEAF | (latency << FP_NEXT) : 0;
  return tag | FP_LOOP | ((scratch ? (unsigned)__builtin_ctz(scratch) : result) << FP_NEXT) |
         (interval << FP_EXTRA);
}

/* From a conversion to integer, propagate a label and its path length
 * forward. Before conversion to FP, propagate the initial GPR masks.
 * An unsupported use, partial definition or ambiguous memory path
 * ends the observation. */
static uint32_t fp_bridge(instrlist_t *bb, instr_t *conversion, bool to_float, instr_t *stop) {
  int conv = instr_get_opcode(conversion);
  unsigned format = (conv == OP_cvtsi2ss || conv == OP_vcvtsi2ss ||
                     conv == OP_cvttss2si || conv == OP_vcvttss2si ||
                     conv == OP_cvtss2si || conv == OP_vcvtss2si) ? FP_SINGLE : 0;
  unsigned deps[16], latency[16] = {0}, carry = 0, carry_latency = 0;
  bool carry_known = false;
  for (unsigned i = 0; i < 16; ++i)
    deps[i] = to_float ? 1u << i : 0;
  unsigned xmm = 0, feed = 0, reset = 0, seed = 0, cleared = 0;
  for (instr_t *in = instrlist_first_app(bb); in && in != stop; in = instr_get_next_app(in)) {
    int op = instr_get_opcode(in);
    if (instr_is_cti(in))
      break;
    if (instr_is_nop(in))
      continue;
    if (in == conversion) {
      if (instr_num_dsts(in) != 1)
        return 0;
      opnd_t dst = instr_get_dst(in, 0);
      if (to_float) {
        xmm = fp_xmm(dst);
        for (int i = 0; i < instr_num_srcs(in); ++i) {
          unsigned reg = gpr_bit(instr_get_src(in, i));
          if (reg)
            feed |= deps[__builtin_ctz(reg)];
        }
        if (!xmm || !feed || (feed & activity_reg_bit(DR_REG_RSP)))
          return 0;
      } else {
        unsigned reg = gpr_bit(dst);
        xmm = fp_xmm(instr_get_src(in, 0));
        if (!xmm || !reg || reg == activity_reg_bit(DR_REG_RSP))
          return 0;
        deps[__builtin_ctz(reg)] = 1;
        latency[__builtin_ctz(reg)] = 4;
      }
      continue;
    }
    if (to_float && fp_zero(in)) {
      unsigned dst = fp_xmm(instr_get_dst(in, 0));
      if (!dst || xmm)
        return 0;
      cleared |= dst;
      continue;
    }
    if (to_float && fp_copy(op) && instr_num_srcs(in) == 1 && instr_num_dsts(in) == 1) {
      if (reset)
        return 0;
      seed = fp_xmm(instr_get_src(in, 0));
      reset = fp_xmm(instr_get_dst(in, 0));
      if (!seed || !reset || (seed & reset))
        return 0;
      continue;
    }
    switch (op) {
    case OP_mov_st: case OP_mov_ld: case OP_mov_imm: case OP_lea:
    case OP_movzx: case OP_movsx: case OP_movsxd:
    case OP_imul: case OP_mul: case OP_add: case OP_sub: case OP_sbb:
    case OP_adc: case OP_and: case OP_or: case OP_xor: case OP_neg:
    case OP_not: case OP_inc: case OP_dec: case OP_cmp: case OP_test:
    case OP_shl: case OP_shr: case OP_sar:
      break;
    default:
      return 0;
    }
    /* A simple stack spill in the caller or reload after a return
     * must not become an inferred path from the FP result. */
    if (instr_writes_memory(in)) {
      if (!to_float || op != OP_mov_st || instr_num_dsts(in) != 1)
        return 0;
      opnd_t slot = instr_get_dst(in, 0);
      if (!opnd_is_base_disp(slot) || opnd_get_base(slot) != DR_REG_RSP ||
          opnd_get_index(slot) != DR_REG_NULL)
        return 0;
      continue;
    }
    if (instr_reads_memory(in)) {
      if (to_float || xmm || op != OP_mov_ld || instr_num_srcs(in) != 1)
        return 0;
      opnd_t slot = instr_get_src(in, 0);
      if (!opnd_is_base_disp(slot) || opnd_get_base(slot) != DR_REG_RSP ||
          opnd_get_index(slot) != DR_REG_NULL)
        return 0;
    }
    unsigned f = instr_get_arith_flags(in, DR_QUERY_INCLUDE_ALL);
    unsigned mask = 0, ready = 0;
    if (!durante_clears_gpr(in) && !instr_reads_memory(in)) {
      if (f & EFLAGS_READ_CF) {
        if (!carry_known)
          return 0;
        mask = carry;
        ready = carry_latency;
      }
      /* For SBB r,r the previous register values cancel. */
      int sources = durante_carry_mask(in) ? 0 : instr_num_srcs(in);
      for (int i = 0; i < sources; ++i) {
        opnd_t src = instr_get_src(in, i);
        for (int j = 0; j < opnd_num_regs_used(src); ++j) {
          reg_id_t r = opnd_get_reg_used(src, j);
          if (!reg_is_gpr(r) || scalar_slot(r) >= 16)
            return 0;
          unsigned k = scalar_slot(r);
          mask |= deps[k];
          if (latency[k] > ready)
            ready = latency[k];
        }
      }
    }
    ready = mask ? ready + durante_latency_cycles(in, true) : 0;
    if (f & EFLAGS_WRITE_CF) {
      /* INC and DEC preserve CF. Logical instructions clear it,
       * whereas a register-count shift might preserve it. */
      carry_known = op != OP_shl && op != OP_shr && op != OP_sar;
      bool clear = op == OP_test || op == OP_xor || op == OP_and || op == OP_or ||
                   (op == OP_cmp && opnd_same(instr_get_src(in, 0), instr_get_src(in, 1)));
      carry = clear ? 0 : mask;
      carry_latency = clear ? 0 : ready;
    }
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      opnd_t dst = instr_get_dst(in, i);
      unsigned bit = gpr_bit(dst);
      if (!bit || bit == activity_reg_bit(DR_REG_RSP) ||
          (opnd_get_size(dst) != OPSZ_4 && opnd_get_size(dst) != OPSZ_8))
        return 0;
      deps[__builtin_ctz(bit)] = mask;
      latency[__builtin_ctz(bit)] = ready;
    }
  }
  if (!xmm)
    return 0;
  unsigned reg = __builtin_ctz(xmm);
  if (to_float) {
    if ((cleared & ~xmm) || (reset & xmm) || (seed & xmm))
      return 0;
    /* Do not label a delayed copy into the next iteration's
     * source register as a fresh start. */
    for (unsigned i = 0; i < 16; ++i)
      if ((feed & (1u << i)) && (deps[i] & ~feed))
        return 0;
    return (stop ? FP_HEAD : FP_IN) | format | feed | (reg << FP_REG) |
           ((reset ? (unsigned)__builtin_ctz(reset) : reg) << FP_NEXT) |
           ((seed ? (unsigned)__builtin_ctz(seed) : reg) << FP_EXTRA);
  }
  /* The caller may consume just one of several results. A longer
   * independent tail cannot extend the guaranteed return path. */
  unsigned outputs = 0, depth = 255;
  for (unsigned i = 0; i < 16; ++i) {
    if (deps[i])
      outputs |= 1u << i;
    if (deps[i] && latency[i] < depth)
      depth = latency[i];
  }
  return outputs ? FP_OUT | format | outputs | (reg << FP_REG) | (depth << FP_NEXT) : 0;
}

static uint32_t fp_flow(instrlist_t *bb, int count, app_pc pc, uint32_t flow) {
  if (!pc || count < 1 || count > 48 || (flow != UINT32_MAX && (flow || count > 2)))
    return 0;
  instr_t *last = instrlist_last_app(bb);
  if (!last || !(instr_is_cbr(last) || instr_is_ubr(last) ||
                 instr_is_return(last) || instr_is_call_direct(last)))
    return 0;
  bool guard = instr_is_cbr(last) || instr_is_ubr(last);
  bool to_float = false, unit = false;
  unsigned cleared = 0;
  instr_t *conversion = NULL;
  for (instr_t *in = instrlist_first_app(bb); in && in != last; in = instr_get_next_app(in)) {
    int op = instr_get_opcode(in);
    bool to = op == OP_cvtsi2sd || op == OP_cvtsi2ss || op == OP_vcvtsi2sd || op == OP_vcvtsi2ss;
    if (to || op == OP_cvttsd2si || op == OP_cvttss2si || op == OP_cvtsd2si || op == OP_cvtss2si ||
        op == OP_vcvttsd2si || op == OP_vcvttss2si || op == OP_vcvtsd2si || op == OP_vcvtss2si) {
      if (conversion)
        return 0;
      conversion = in;
      to_float = to;
    }
    if (guard && fp_zero(in)) {
      unsigned dst = fp_xmm(instr_get_dst(in, 0));
      if (!dst)
        return 0;
      cleared |= dst;
    } else if (!(op == OP_cmp || op == OP_test || op == OP_ucomisd || op == OP_ucomiss ||
               op == OP_vucomisd || op == OP_vucomiss || instr_is_nop(in)))
      guard = false;
    unit |= durante_fp_unit(op).interval != 0;
  }
  if (guard)
    return FP_GUARD | cleared;
  if (conversion && !unit)
    return fp_bridge(bb, conversion, to_float, NULL);
  /* At the entrance to an inner loop its first trip can share a
   * block with the conversion. Require the backedge to name an
   * actual instruction boundary after that conversion. */
  if (conversion && to_float && unit && instr_is_cbr(last) && opnd_is_pc(instr_get_target(last))) {
    app_pc start = opnd_get_pc(instr_get_target(last));
    for (instr_t *in = instr_get_next_app(conversion); in && in != last; in = instr_get_next_app(in)) {
      if (instr_get_app_pc(in) == start && fp_body(in, last, true))
        return fp_bridge(bb, conversion, true, in);
    }
  }
  if (unit && !conversion) {
    bool loop = instr_is_cbr(last) && opnd_is_pc(instr_get_target(last)) &&
                opnd_get_pc(instr_get_target(last)) == pc;
    if (loop || instr_is_return(last))
      return fp_body(instrlist_first_app(bb), last, loop);
  }
  return 0;
}

#endif
