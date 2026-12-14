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
  uint16_t pending_prefix;
  uint8_t align_steps;
  uint64_t align_target;
  /* Recent hop ranges and the last completed pair for one serial site. */
  app_pc span_pc;
  uint64_t span_start, span_origin, span_tick, prior_from, prior_to;
  int span_tag;
  uint8_t span_16k, span_64k, span_256k, span_512k, span_1m, span_8m;
  bool prior_pair;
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

/* A scalar load must define the entire GPR. A 32-bit write zero extends. */
static reg_id_t scalar_load(instr_t *in, reg_id_t *base, reg_id_t *index) {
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
  *base = opnd_get_base(src);
  *index = opnd_get_index(src);
  if (reg < DR_REG_RAX || reg > DR_REG_R15 || reg == DR_REG_RSP ||
      (*base != DR_REG_NULL && (*base < DR_REG_RAX || *base > DR_REG_R15)) ||
      (*index != DR_REG_NULL && (*index < DR_REG_RAX || *index > DR_REG_R15)))
    return DR_REG_NULL;
  return reg;
}

/* A link update can consume the second pointer before the next
 * block. Require two reads of the same pointer field, followed by
 * a store of the result into the first record. The first record's
 * base is live at entry, the next record's base at the successor. */
enum { LOCALITY_LINK = ACT_LATCH | ACT_TRIP_EARLY };
static unsigned linked_update(instrlist_t *bb) {
  reg_id_t first = DR_REG_NULL, link = DR_REG_NULL, result = DR_REG_NULL;
  unsigned modified = 0;
  int offset = 0;
  bool stored = false;
  for (instr_t *in = instrlist_first(bb); in; in = instr_get_next(in)) {
    if (!instr_is_app(in))
      return 0;
    bool read = instr_reads_memory(in);
    if (read) {
      reg_id_t base, index;
      reg_id_t dst = scalar_load(in, &base, &index);
      if (dst == DR_REG_NULL || index != DR_REG_NULL || base == DR_REG_NULL ||
          base == DR_REG_RSP || opnd_get_size(instr_get_src(in, 0)) != OPSZ_8)
        return 0;
      int disp = opnd_get_disp(instr_get_src(in, 0));
      if (first == DR_REG_NULL) {
        if (dst == base || (modified & activity_reg_bit(base)))
          return 0;
        first = base;
        link = dst;
        offset = disp;
      } else if (result == DR_REG_NULL && base == link && disp == offset) {
        if (dst == link || dst == first)
          return 0;
        result = dst;
      } else {
        return 0;
      }
    } else if (!stored && instr_writes_memory(in)) {
      if (result == DR_REG_NULL || instr_get_opcode(in) != OP_mov_st ||
          instr_num_srcs(in) != 1 || instr_num_dsts(in) != 1)
        return 0;
      opnd_t src = instr_get_src(in, 0), dst = instr_get_dst(in, 0);
      if (!opnd_is_reg(src) || opnd_get_reg(src) != result ||
          opnd_get_size(dst) != OPSZ_8 || address_bits(dst) != activity_reg_bit(first) ||
          opnd_get_base(dst) != first || opnd_get_index(dst) != DR_REG_NULL)
        return 0;
      stored = true;
    }
    unsigned live = activity_reg_bit(link);
    if (!stored)
      live |= activity_reg_bit(first) | activity_reg_bit(result);
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      unsigned bits = gpr_bit(instr_get_dst(in, i));
      if (!read && (bits & live))
        return 0;
      modified |= bits;
    }
  }
  return stored ? LOCALITY_LINK | ((link - DR_REG_RAX) << ACT_BASE) : 0;
}

static reg_id_t chain_load(instr_t *in, reg_id_t *other) {
  reg_id_t base, index;
  reg_id_t reg = scalar_load(in, &base, &index);
  if (reg == DR_REG_NULL || (base == reg) == (index == reg))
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

/* Follow the final address back to the load. Only masks on that path
 * matter: after a copy, changing the old register cannot change the copy.
 * Keep the bits that can still reach the address through immediate masks
 * and zero extensions. An invariant register mask may be zero at runtime. */
static bool reaches_address(instrlist_t *bb, instr_t *read, unsigned written,
                            reg_id_t dependent) {
  unsigned needed = activity_reg_bit(dependent);
  uint64_t bits = UINT64_MAX;
  for (instr_t *in = instrlist_last(bb); in != read; in = instr_get_prev(in)) {
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      opnd_t dest = instr_get_dst(in, i);
      if (gpr_bit(dest) != needed)
        continue;
      if (instr_num_dsts(in) != 1)
        return false;
      if (opnd_get_size(dest) == OPSZ_4)
        bits &= UINT32_MAX;
      else if (opnd_get_size(dest) != OPSZ_8)
        return false;
      int op = instr_get_opcode(in);
      if ((op == OP_mov_st || op == OP_mov_ld || op == OP_movzx) && instr_num_srcs(in) == 1) {
        opnd_t src = instr_get_src(in, 0);
        needed = gpr_bit(src);
        if (!needed)
          return false;
        if (op == OP_movzx) {
          /* Map surviving output bits back to their source positions. */
          bits &= opnd_get_size(src) == OPSZ_1 ? UINT8_MAX : UINT16_MAX;
          if (durante_high_byte(opnd_get_reg(src)))
            bits <<= 8;
        }
      } else if (op == OP_and && instr_num_srcs(in) == 2) {
        opnd_t mask = instr_get_src(in, 0);
        if (gpr_bit(mask) == needed)
          mask = instr_get_src(in, 1);
        if (opnd_is_immed_int(mask)) {
          bits &= (uint64_t)opnd_get_immed_int(mask);
        } else {
          unsigned reg = gpr_bit(mask);
          if (!reg || (reg != needed && (reg & written)))
            return false;
        }
      } else {
        return false;
      }
    }
  }
  if (gpr_bit(instr_get_dst(read, 0)) != needed)
    return false;
  if (opnd_get_size(instr_get_dst(read, 0)) == OPSZ_4)
    bits &= UINT32_MAX;
  if (instr_get_opcode(read) == OP_movzx) {
    unsigned bytes = opnd_size_in_bytes(opnd_get_size(instr_get_src(read, 0)));
    if (bytes < 8)
      bits &= (UINT64_C(1) << (bytes * 8)) - 1;
  }
  return bits != 0;
}

/* One scalar read can feed the next iteration's address through copies
 * or masks. Track whole-register definitions only. A second read would
 * require distinguishing the two origins and their degree of overlap. */
static instr_t *transferred_chain(instrlist_t *bb, locality_site_t *site) {
  instr_t *read = NULL;
  unsigned written = 0;
  reg_id_t base = DR_REG_NULL, index = DR_REG_NULL;
  for (instr_t *in = instrlist_first(bb); in; in = instr_get_next(in)) {
    if (!instr_is_app(in) || instr_writes_memory(in))
      return NULL;
    if (instr_reads_memory(in)) {
      if (read || scalar_load(in, &base, &index) == DR_REG_NULL || base == index ||
          ((activity_reg_bit(base) | activity_reg_bit(index)) & written))
        return NULL;
      read = in;
    } else if (!read && !entry_window_instruction(in)) {
      return NULL;
    }
    for (int i = 0; i < instr_num_dsts(in); ++i)
      written |= gpr_bit(instr_get_dst(in, i));
  }
  if (!read)
    return NULL;
  bool scaled = (written & activity_reg_bit(index)) != 0;
  reg_id_t dependent = scaled ? index : base, other = scaled ? base : index;
  if (!(written & activity_reg_bit(dependent)) || dependent == DR_REG_RSP ||
      (written & activity_reg_bit(other)) || !reaches_address(bb, read, written, dependent))
    return NULL;
  site->reg = dependent;
  site->parallel = false;
  site->uses_index = scaled;
  site->stack_address = other == DR_REG_RSP;
  site->second = NULL;
  return read;
}

/* A register-only prefix may precede the load if the register and address
 * components still have their entry values. Distinct self-fed destinations
 * with no other definitions witness independent recurrences. */
static instr_t *direct_chains(instr_t *first, locality_site_t *site) {
  instr_t *sampled = NULL;
  unsigned chains = 0, modified = 0, invariant = 0;
  for (instr_t *in = first; in; in = instr_get_next(in)) {
    /* CPUID and XGETBV emulation can write address registers in a
     * clean call. The sole app instruction in that region is a NOP. */
    if (!instr_is_app(in))
      return NULL;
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
          return NULL;
        site->second = in;
      }
      chains |= 1u << (reg - DR_REG_RAX);
      if (other != DR_REG_NULL)
        invariant |= 1u << (other - DR_REG_RAX);
    } else {
      if (!sampled && !entry_window_instruction(in))
        return NULL;
      for (int i = 0; i < instr_num_dsts(in); ++i) {
        opnd_t dest = instr_get_dst(in, i);
        if (opnd_is_reg(dest) && reg_is_gpr(opnd_get_reg(dest))) {
          reg_id_t written = reg_resize_to_opsz(opnd_get_reg(dest), OPSZ_8);
          if (written < DR_REG_RAX || written > DR_REG_R15)
            return NULL;
          modified |= 1u << (written - DR_REG_RAX);
        }
      }
    }
  }
  if (!sampled || (chains & modified) || ((chains | modified) & invariant))
    return NULL;
  site->parallel = (chains & (chains - 1)) != 0;
  return sampled;
}

static bool locality_site(void *ctx, instrlist_t *bb, int count, locality_site_t *site) {
  if (count < 2 || count > LOCALITY_MAX_BLOCK)
    return false;
  instr_t *last = instrlist_last_app(bb);
  if (!last || !instr_is_cbr(last))
    return false;
  instr_t *first = instrlist_first_app(bb);
  opnd_t target = instr_get_target(last);
  if (!opnd_is_pc(target) || !opnd_get_pc(target) || first != instrlist_first(bb) ||
      !instr_get_app_pc(first))
    return false;
  /* The first trip can enter through alignment padding before the
   * branch target. Only skip padding that leaves all entry state intact. */
  instr_t *head = first;
  unsigned skipped = 0;
  while (instr_get_app_pc(head) != opnd_get_pc(target)) {
    int op = instr_get_opcode(head);
    if ((op != OP_nop && op != OP_nop_modrm && op != OP_xchg) ||
        !instr_is_nop(head) || !instr_is_app(head) ||
        (op == OP_xchg && opnd_get_size(instr_get_dst(head, 0)) == OPSZ_4))
      return false;
    ++skipped;
    head = instr_get_next(head);
    if (!head)
      return false;
  }
  instr_t *sampled = direct_chains(head, site);
  if (!sampled)
    sampled = transferred_chain(bb, site);
  if (!sampled)
    return false;
  /* Keep the first chain's registers even if its stack base excludes
   * the address from activity. The distance still needs its index. */
  site->activity = (activity_tag(ctx, bb, count, instr_get_app_pc(first), false, &site->loads) & LOCALITY_OPS) |
                   activity_address(instr_get_src(sampled, 0));
  /* Consecutive chain entries may differ only by leading padding.
   * The chain uses only the low eight bits for reads. At most 31
   * skipped x86 instructions need 5 bits and at most 465 bytes. */
  if (skipped) {
    ptr_uint_t offset = (ptr_uint_t)opnd_get_pc(target) - (ptr_uint_t)instr_get_app_pc(first);
    if (offset >= skipped && offset <= skipped * 15 && skipped < (unsigned)count)
      site->loads |= ((unsigned)offset | (skipped << 9)) << 8;
  }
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
