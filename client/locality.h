/* Observe consecutive uses of a self-fed address register. The sampler
 * never reads the application's memory. Independent chains change the
 * bucket but the first chain supplies both addresses. */
#ifndef DURANTE_LOCALITY_H
#define DURANTE_LOCALITY_H

typedef struct {
  uint64_t serial_pairs, serial_far, parallel_pairs, parallel_far;
} locality_counts_t;

typedef struct {
  locality_counts_t counts;
  app_pc pending_pc;
  uint64_t pending_index;
  uint64_t next;
  uint32_t phase;
  int pending_tag;
} locality_state_t;

static bool add_locality(locality_counts_t *to, const locality_counts_t *from) {
  if (from->serial_pairs > UINT64_MAX - to->serial_pairs ||
      from->parallel_pairs > UINT64_MAX - to->parallel_pairs ||
      from->serial_far > from->serial_pairs || from->parallel_far > from->parallel_pairs)
    return false;
  to->serial_pairs += from->serial_pairs;
  to->serial_far += from->serial_far;
  to->parallel_pairs += from->parallel_pairs;
  to->parallel_far += from->parallel_far;
  return true;
}

typedef struct {
  reg_id_t reg;
  bool parallel, uses_index, stack_address;
  uint32_t activity, loads;
  instr_t *second;
} locality_site_t;

/* Only register-width addresses. A chain load must leave a full address
 * register (32-bit writes zero extend), and use that very register again as
 * the base or scaled index. Any other address component must stay invariant. */
static reg_id_t chain_load(instr_t *in, reg_id_t *other) {
  int op = instr_get_opcode(in);
  if ((op != OP_mov_ld && op != OP_movzx && op != OP_movsx && op != OP_movsxd) ||
      instr_num_srcs(in) != 1 || instr_num_dsts(in) != 1)
    return DR_REG_NULL;
  opnd_t src = instr_get_src(in, 0), dst = instr_get_dst(in, 0);
  if (!opnd_is_near_base_disp(src) || opnd_is_disp_short_addr(src) ||
      opnd_get_segment(src) != DR_REG_NULL || !opnd_is_reg(dst) ||
      !reg_is_gpr(opnd_get_reg(dst)) ||
      (opnd_get_size(dst) != OPSZ_4 && opnd_get_size(dst) != OPSZ_8))
    return DR_REG_NULL;
  reg_id_t reg = reg_resize_to_opsz(opnd_get_reg(dst), OPSZ_8);
  reg_id_t base = opnd_get_base(src), index = opnd_get_index(src);
  if (reg < DR_REG_RAX || reg > DR_REG_R15 || reg == DR_REG_RSP ||
      (base == reg) == (index == reg) ||
      (base != DR_REG_NULL && (base < DR_REG_RAX || base > DR_REG_R15)) ||
      (index != DR_REG_NULL && (index < DR_REG_RAX || index > DR_REG_R15)))
    return DR_REG_NULL;
  *other = index == reg ? base : index;
  return reg;
}

/* Every recognized chain ends in a conditional branch. The magnitude of
 * its negative tag keeps the ordinary activity fields in bits 9..29 and
 * uses the branch bit to exclude a stack address from region sampling. */
enum {
  LOCALITY_PARALLEL = 1, LOCALITY_UNROLLED = 2, LOCALITY_INDEX = 4,
  LOCALITY_COUNT_SHIFT = 3, LOCALITY_MAX_BLOCK = 32, LOCALITY_STACK = ACT_BRANCH,
  LOCALITY_OPS = (1u << ACT_BASE) - (1u << ACT_DIV)
};
_Static_assert((LOCALITY_MAX_BLOCK << LOCALITY_COUNT_SHIFT) == LOCALITY_STACK,
               "the chain count minus one fits below the stack bit");

static bool entry_window_instruction(instr_t *in);

/* A register-only prefix may precede the load if the register and address
 * components still have their entry values. Distinct self-fed destinations
 * with no other definitions witness independent recurrences. */
static bool locality_site(void *ctx, instrlist_t *bb, int count, locality_site_t *site) {
  if (count < 2 || count > LOCALITY_MAX_BLOCK)
    return false;
  instr_t *last = instrlist_last_app(bb);
  if (!last || !instr_is_cbr(last))
    return false;
  instr_t *first = instrlist_first_app(bb);
  opnd_t target = instr_get_target(last);
  if (!opnd_is_pc(target) || first != instrlist_first(bb) || !instr_get_app_pc(first) ||
      opnd_get_pc(target) != instr_get_app_pc(first))
    return false;

  instr_t *sampled = NULL;
  unsigned chains = 0, modified = 0, invariant = 0;
  for (instr_t *in = first; in; in = instr_get_next(in)) {
    /* CPUID and XGETBV emulation can write address registers in a
     * clean call. The sole app instruction in that region is a NOP. */
    if (!instr_is_app(in))
      return false;
    reg_id_t other;
    reg_id_t reg = chain_load(in, &other);
    if (reg != DR_REG_NULL) {
      if (!sampled) {
        sampled = in;
        site->reg = reg;
        site->uses_index = opnd_get_index(instr_get_src(in, 0)) == reg;
        site->stack_address = other == DR_REG_RSP;
        site->second = NULL;
      } else if (reg == site->reg && !site->second) {
        /* Only an identical address expression lets us cancel the fixed
         * components between the first two loads of an unrolled chain. */
        if (!opnd_same_address(instr_get_src(sampled, 0), instr_get_src(in, 0)))
          return false;
        site->second = in;
      }
      chains |= 1u << (reg - DR_REG_RAX);
      if (other != DR_REG_NULL)
        invariant |= 1u << (other - DR_REG_RAX);
    } else {
      if (!sampled && !entry_window_instruction(in))
        return false;
      for (int i = 0; i < instr_num_dsts(in); ++i) {
        opnd_t dest = instr_get_dst(in, i);
        if (opnd_is_reg(dest) && reg_is_gpr(opnd_get_reg(dest))) {
          reg_id_t written = reg_resize_to_opsz(opnd_get_reg(dest), OPSZ_8);
          if (written < DR_REG_RAX || written > DR_REG_R15)
            return false;
          modified |= 1u << (written - DR_REG_RAX);
        }
      }
    }
  }
  if (!sampled || (chains & modified) || ((chains | modified) & invariant))
    return false;
  site->parallel = (chains & (chains - 1)) != 0;
  /* Keep the first chain's registers even if its stack base excludes
   * the address from activity. The distance still needs its index. */
  site->activity = (activity_tag(ctx, bb, count, instr_get_app_pc(first), &site->loads) & LOCALITY_OPS) |
                   activity_address(instr_get_src(sampled, 0));
  return true;
}

/* Counts 2..32 give a nonzero magnitude below 2^30, so chain tags start
 * with 11 and cannot alias the ordinary activity tags starting with 10. */
static int locality_tag(int count, const locality_site_t *site) {
  return -(int)(site->activity | ((unsigned)(count - 1) << LOCALITY_COUNT_SHIFT) |
                (site->stack_address ? LOCALITY_STACK : 0) |
                (site->uses_index ? LOCALITY_INDEX : 0) |
                (site->second ? LOCALITY_UNROLLED : 0) |
                (site->parallel ? LOCALITY_PARALLEL : 0));
}

#endif
