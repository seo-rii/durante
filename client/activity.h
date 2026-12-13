#ifndef DURANTE_ACTIVITY_H
#define DURANTE_ACTIVITY_H

/* Ordinary entry counts are positive. The smaller negative magnitudes
 * belong to self-fed load chains (top two bits 11). A short block can
 * carry a static description in the existing immediate (top bits 10). */
enum {
  ACT_BRANCH = 1u << 8, ACT_DIV = 9, ACT_INDIRECT = 11, ACT_EXCESS = 13,
  ACT_BASE = 20, ACT_INDEX = 24, ACT_SCALE = 28, ACT_TAG = 0x80000000u,
  ACT_ADDRESS_MASK = (1u << (ACT_SCALE + 2)) - (1u << ACT_BASE),
  ACT_NO_ADDRESS = ((DR_REG_RSP - DR_REG_RAX) << ACT_BASE) |
                   ((DR_REG_RSP - DR_REG_RAX) << ACT_INDEX)
};

static unsigned activity_reg_bit(reg_id_t r) {
  return r == DR_REG_NULL ? 0 : 1u << (r - DR_REG_RAX);
}

static unsigned gpr_bit(opnd_t op) {
  if (!opnd_is_reg(op) || !reg_is_gpr(opnd_get_reg(op)))
    return 0;
  reg_id_t r = reg_resize_to_opsz(opnd_get_reg(op), OPSZ_8);
  return r >= DR_REG_RAX && r <= DR_REG_R15 ? activity_reg_bit(r) : 0;
}

/* RSP is deliberately excluded. Its code denotes an absent component.
 * No application memory is read. The displacement-independent region
 * measures the motion of address registers, not an actual page miss. */
static unsigned address_reg(reg_id_t r) {
  return (r == DR_REG_NULL ? DR_REG_RSP : r) - DR_REG_RAX;
}

static unsigned address_bits(opnd_t a) {
  if (!opnd_is_near_base_disp(a) || opnd_is_disp_short_addr(a) ||
      opnd_get_segment(a) != DR_REG_NULL)
    return 0;
  reg_id_t b = opnd_get_base(a), x = opnd_get_index(a);
  if ((b != DR_REG_NULL && (b < DR_REG_RAX || b > DR_REG_R15)) ||
      (x != DR_REG_NULL && (x < DR_REG_RAX || x > DR_REG_R15)))
    return 0;
  return activity_reg_bit(b) | activity_reg_bit(x);
}

static uint32_t activity_address(opnd_t a) {
  int scale = opnd_get_scale(a);
  unsigned shift = scale == 8 ? 3 : scale == 4 ? 2 : scale == 2 ? 1 : 0;
  return (address_reg(opnd_get_base(a)) << ACT_BASE) |
         (address_reg(opnd_get_index(a)) << ACT_INDEX) | (shift << ACT_SCALE);
}

/* For a loop with a direct back edge, keep two distinct base/index
 * expressions for the next iteration. Differences cancel constant
 * offsets. Track copies back to entry, preserving 32-bit truncation.
 * Exclude RSP and unknown definitions. Each field uses four bits for
 * the GPR and one bit for zero extension. */
enum { STREAM_NULL = DR_REG_RSP - DR_REG_RAX, STREAM_NARROW = 16, STREAM_UNKNOWN = 32 };

static unsigned stream_operand(reg_id_t reg, const byte origins[16]) {
  if (reg == DR_REG_NULL)
    return STREAM_NULL;
  if (reg < DR_REG_RAX || reg > DR_REG_R15 || reg == DR_REG_RSP)
    return STREAM_UNKNOWN;
  return origins[reg - DR_REG_RAX];
}

static unsigned stream_expression(opnd_t op, const byte origins[16], unsigned modified) {
  if (!opnd_is_near_base_disp(op) || opnd_is_disp_short_addr(op) ||
      opnd_get_segment(op) != DR_REG_NULL)
    return 0;
  unsigned base = stream_operand(opnd_get_base(op), origins);
  unsigned index = stream_operand(opnd_get_index(op), origins);
  if (base == STREAM_UNKNOWN || index == STREAM_UNKNOWN)
    return 0;
  /* Constant address components alone cannot move between iterations. */
  unsigned sources = (1u << (base & 15)) | (1u << (index & 15));
  if (!(sources & modified & ~(1u << STREAM_NULL)))
    return 0;
  int scale = opnd_get_scale(op);
  unsigned shift = scale == 8 ? 3 : scale == 4 ? 2 : scale == 2 ? 1 : 0;
  /* With scale one, (%base,%index) and (%index,%base) are equal,
   * including a missing component. Keep only one ordering. */
  if (!shift && base == index) {
    base = STREAM_NULL; /* r+r and 2*r */
    shift = 1;
  } else if (!shift && base > index) {
    unsigned swap = base;
    base = index;
    index = swap;
  }
  /* Two null components encode zero. */
  return (base ^ STREAM_NULL) | ((index ^ STREAM_NULL) << 5) | (shift << 10);
}

static unsigned stream_origin(opnd_t reg, const byte origins[16]) {
  if (!gpr_bit(reg) || durante_partial_gpr(opnd_get_reg(reg)))
    return STREAM_UNKNOWN;
  unsigned source = stream_operand(reg_resize_to_opsz(opnd_get_reg(reg), OPSZ_8), origins);
  if (source != STREAM_UNKNOWN && source != STREAM_NULL && opnd_get_size(reg) == OPSZ_4)
    source |= STREAM_NARROW;
  return source;
}

static unsigned stream_operands(instrlist_t *bb, unsigned modified, bool stack_store) {
  byte origins[16];
  for (unsigned i = 0; i < 16; ++i)
    origins[i] = i;
  unsigned first = 0;
  for (instr_t *in = instrlist_first(bb); in; in = instr_get_next(in)) {
    for (unsigned store = 0; store < 2; ++store) {
      bool access = store ? instr_writes_memory(in) : instr_reads_memory(in) && !instr_is_prefetch(in);
      if (!access)
        continue;
      int n = store ? instr_num_dsts(in) : instr_num_srcs(in);
      for (int j = 0; j < n; ++j) {
        opnd_t op = store ? instr_get_dst(in, j) : instr_get_src(in, j);
        unsigned desc = stream_expression(op, origins, modified);
        if (!desc || desc == first)
          continue;
        if (first)
          return first | (desc << 12);
        first = desc;
      }
    }
    /* Read the source before invalidating the destination. A partial
     * register write invalidates the whole origin. */
    unsigned from = STREAM_UNKNOWN;
    int op = instr_get_opcode(in);
    if ((op == OP_mov_ld || op == OP_mov_st) && instr_num_srcs(in) == 1 &&
        instr_num_dsts(in) == 1) {
      opnd_t src = instr_get_src(in, 0);
      from = stream_origin(src, origins);
      /* A reload from a fixed slot can hide the motion of the other
       * address component. Omit the reloaded value from the proxy.
       * We never fetch the slot and cannot rule out aliased writes. */
      if (!stack_store && !(modified & (1u << STREAM_NULL)) && op == OP_mov_ld &&
          opnd_is_near_base_disp(src) && !opnd_is_disp_short_addr(src) &&
          opnd_get_segment(src) == DR_REG_NULL && opnd_get_size(src) == OPSZ_8 &&
          opnd_get_base(src) == DR_REG_RSP && opnd_get_index(src) == DR_REG_NULL)
        from = STREAM_NULL;
    } else if (instr_num_dsts(in) == 1 &&
               (op == OP_inc || op == OP_dec ||
                ((op == OP_add || op == OP_sub) && opnd_is_immed_int(instr_get_src(in, 0))))) {
      from = stream_origin(instr_get_dst(in, 0), origins);
    }
    for (int j = 0; j < instr_num_dsts(in); ++j) {
      opnd_t dst = instr_get_dst(in, j);
      if (gpr_bit(dst)) {
        reg_id_t reg = reg_resize_to_opsz(opnd_get_reg(dst), OPSZ_8);
        origins[reg - DR_REG_RAX] = from;
      }
    }
  }
  return first;
}

static unsigned vector_bit(opnd_t op) {
  if (!opnd_is_reg(op))
    return 0;
  reg_id_t r = opnd_get_reg(op);
  if (r >= DR_REG_XMM0 && r <= DR_REG_XMM31)
    return 1u << (r - DR_REG_XMM0);
  if (r >= DR_REG_YMM0 && r <= DR_REG_YMM31)
    return 1u << (r - DR_REG_YMM0);
  if (r >= DR_REG_ZMM0 && r <= DR_REG_ZMM31)
    return 1u << (r - DR_REG_ZMM0);
  return 0;
}

/* Only trace a matching read and write. Follow register dependencies
 * through copies and arithmetic, without claiming to resolve individual
 * vector lanes. A self-XOR breaks the dependency. */
static bool vector_update(instr_t *read, instr_t *write) {
  unsigned live = vector_bit(instr_get_dst(read, 0));
  for (instr_t *in = instr_get_next(read); in != write && live; in = instr_get_next(in)) {
    unsigned dst = 0;
    for (int j = 0; j < instr_num_dsts(in); ++j)
      dst |= vector_bit(instr_get_dst(in, j));
    if (!dst)
      continue;
    unsigned src = 0;
    for (int j = 0; j < instr_num_srcs(in); ++j)
      src |= vector_bit(instr_get_src(in, j));
    int op = instr_get_opcode(in);
    if ((op == OP_pxor || op == OP_xorps || op == OP_xorpd || op == OP_vpxor ||
         op == OP_vxorps || op == OP_vxorpd || op == OP_vpxord || op == OP_vpxorq) &&
        instr_num_srcs(in) == 2 && opnd_same(instr_get_src(in, 0), instr_get_src(in, 1)))
      src = 0;
    live = (live & ~dst) | (live & src ? dst : 0);
  }
  return (live & vector_bit(instr_get_src(write, 0))) != 0;
}

/* A second stream without a first is reserved for special samples.
 * Bits 20..29 hold an exit address (bit 31), a static pressure
 * contribution (bit 30) or the address of a possible small table
 * (both bits). A real second stream or a long read count can also
 * have these bits set.
 *
 * A self-loop with fewer than 128 instructions cannot have 128 reads.
 * With two streams and exactly one read, bit 7 can ask the sampler to
 * compare the two bases. In that case the low seven bits are the excess
 * for disjoint streams, independently capped like the usual excess. */
enum {
  ACT_COMPARE_BASES = 1u << 7,
  ACT_SIMD_UPDATE = 1u << 20, ACT_LOOP_STORE = 1u << 21, ACT_SCALED_READ = 1u << 22,
  ACT_REMAINDER = 1u << 23, ACT_PARITY = 1u << 24, ACT_EXIT = 1u << 31,
  ACT_COMPUTE = 1u << 30, ACT_COST_LIMIT = ACT_ADDRESS_MASK >> ACT_BASE,
  ACT_TABLE = ACT_EXIT | ACT_COMPUTE, ACT_FIRST_STREAM = 0xfffu << 8,
  ACT_BRANCH_WINDOW = 12  /* Three issue cycles at four instructions per cycle. */
};

/* At the immediate successor we can still observe the address of a
 * memory compare feeding the branch or of the last dependent
 * load. Distinguish a write back to the same operand from a lookup
 * without a subsequent store. Reject any intervening register change.
 * activity_tag excludes emulation regions and blocks with streams. */
static uint32_t exit_address(instr_t *branch, instr_t *dependent, bool lone_read, bool table,
                             bool divided) {
  instr_t *prev = instr_get_prev(branch);
  if (!prev || instr_num_dsts(branch))
    return 0;
  int op = instr_get_opcode(prev);
  if ((lone_read || divided) && (op == OP_cmp || op == OP_test) &&
      (instr_get_arith_flags(branch, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6)) {
    for (int i = 0; i < instr_num_srcs(prev); ++i) {
      opnd_t src = instr_get_src(prev, i);
      unsigned bits = address_bits(src);
      if (bits && !(bits & activity_reg_bit(DR_REG_RSP)))
        return ACT_EXIT | activity_address(src);
    }
    /* Also recognize a split load and comparison after division.
     * The comparison must read the exact destination and the load
     * must leave all address components available at the branch. */
    instr_t *load = instr_get_prev(prev);
    if (divided && load && instr_get_opcode(load) == OP_mov_ld &&
        instr_num_srcs(load) == 1 && instr_num_dsts(load) == 1) {
      opnd_t value = instr_get_dst(load, 0), src = instr_get_src(load, 0);
      unsigned bits = address_bits(src), dst = gpr_bit(value);
      if (bits && dst && !(bits & (dst | activity_reg_bit(DR_REG_RSP))) &&
          !durante_partial_gpr(opnd_get_reg(value))) {
        for (int i = 0; i < instr_num_srcs(prev); ++i)
          if (opnd_same(value, instr_get_src(prev, i)))
            return ACT_EXIT | activity_address(src);
      }
    }
  }
  if (!dependent)
    return 0;
  for (int i = 0; i < instr_num_srcs(dependent); ++i) {
    opnd_t src = instr_get_src(dependent, i);
    unsigned bits = address_bits(src);
    if (!bits || (bits & activity_reg_bit(DR_REG_RSP)))
      continue;
    bool stored = false;
    for (instr_t *in = dependent; in != branch; in = instr_get_next(in)) {
      if (instr_writes_memory(in))
        table = false;
      for (int j = 0; j < instr_num_dsts(in); ++j) {
        opnd_t dst = instr_get_dst(in, j);
        if (bits & gpr_bit(dst))
          return 0;
        if (opnd_is_near_base_disp(dst) && opnd_get_size(src) == opnd_get_size(dst) &&
            opnd_same_address(src, dst) && instr_writes_memory(in))
          stored = true;
      }
    }
    if (stored)
      return ACT_EXIT | activity_address(src);
    if (table)
      return ACT_TABLE | activity_address(src);
  }
  return 0;
}

/* A single memory compare can feed a conditional move long before
 * the back edge. Its computed address is observable only if none of
 * its components changed after the compare. ACT_TABLE with one read
 * is reserved for this case. Small-table lookups have at least two. */
static uint32_t select_address(instr_t *branch) {
  unsigned clobbered = activity_reg_bit(DR_REG_RSP);
  for (instr_t *in = branch; in; in = instr_get_prev(in)) {
    for (int i = 0; i < instr_num_dsts(in); ++i)
      clobbered |= gpr_bit(instr_get_dst(in, i));
    int op = instr_get_opcode(in);
    if (op < OP_cmovo || op > OP_cmovnle)
      continue;
    instr_t *cmp = instr_get_prev(in);
    if (!cmp || instr_get_opcode(cmp) != OP_cmp)
      continue;
    for (int i = 0; i < instr_num_srcs(cmp); ++i) {
      opnd_t src = instr_get_src(cmp, i);
      unsigned bits = address_bits(src);
      if (bits && !(bits & clobbered))
        return ACT_TABLE | activity_address(src);
    }
  }
  return 0;
}

/* A wide unsigned DIV writes the whole quotient register, even with
 * a 32-bit operand. Inspect it only when a test of the remainder
 * immediately supplies the loop branch. */
static bool tests_remainder(instr_t *branch) {
  instr_t *test = instr_get_prev(branch);
  if (!test || (instr_get_opcode(test) != OP_test && instr_get_opcode(test) != OP_cmp) ||
      !(instr_get_arith_flags(branch, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6))
    return false;
  instr_t *div = instr_get_prev(test);
  if (!div || instr_get_opcode(div) != OP_div)
    return false;
  for (int i = 0; i < instr_num_dsts(div); ++i) {
    opnd_t dst = instr_get_dst(div, i);
    if (!opnd_is_reg(dst) || (opnd_get_reg(dst) != DR_REG_RDX && opnd_get_reg(dst) != DR_REG_EDX))
      continue;
    for (int j = 0; j < instr_num_srcs(test); ++j) {
      opnd_t src = instr_get_src(test, j);
      if (opnd_is_reg(src) && opnd_get_reg(src) == opnd_get_reg(dst))
        return true;
    }
  }
  return false;
}

/* A loop split across branches has no local recurrence bound. Walk
 * back from a flags consumer to a tested quotient or remainder. Follow
 * 32/64-bit copies only. An incoming low dividend may be loop carried.
 * When the block supplies its own dividend use the issue interval. */
static unsigned division_delay(instr_t *branch) {
  instr_t *test = instr_get_prev(branch);
  if (!test || (instr_get_opcode(test) != OP_test && instr_get_opcode(test) != OP_cmp) ||
      !(instr_get_arith_flags(branch, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6))
    return 0;
  unsigned live = 0;
  for (int i = 0; i < instr_num_srcs(test); ++i)
    live |= gpr_bit(instr_get_src(test, i));
  for (instr_t *in = instr_get_prev(test); live && in; in = instr_get_prev(in)) {
    unsigned written = 0;
    for (int i = 0; i < instr_num_dsts(in); ++i)
      written |= gpr_bit(instr_get_dst(in, i));
    if (!(written & live))
      continue;
    int op = instr_get_opcode(in);
    if (op == OP_div || op == OP_idiv) {
      for (instr_t *def = instr_get_prev(in); def; def = instr_get_prev(def))
        for (int i = 0; i < instr_num_dsts(def); ++i)
          if (gpr_bit(instr_get_dst(def, i)) == activity_reg_bit(DR_REG_RAX))
            return ACT_DIVIDE_INTERVAL;
      return ACT_DIVIDE_CYCLES;
    }
    live &= ~written;
    if ((op == OP_mov_ld || op == OP_mov_st) && instr_num_srcs(in) == 1 &&
        instr_num_dsts(in) == 1 && !durante_partial_gpr(opnd_get_reg(instr_get_dst(in, 0))))
      live |= gpr_bit(instr_get_src(in, 0));
  }
  return 0;
}

/* Recover the displacement between the store and the next iteration's
 * read. Across the back edge, follow only exact full-width updates. */
static bool loop_step(instrlist_t *bb, instr_t *read, instr_t *store,
                      reg_id_t start, int64_t *step) {
  *step = 0;
  if (start == DR_REG_NULL)
    return true;
  reg_id_t reg = start;
  instr_t *in = read;
  while (true) {
    instr_t *prev = instr_get_prev(in);
    in = prev ? prev : instrlist_last(bb);
    if (in == store)
      return reg == start;
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      opnd_t dst = instr_get_dst(in, i);
      if (gpr_bit(dst) != activity_reg_bit(reg))
        continue;
      if (instr_num_dsts(in) != 1 || opnd_get_size(dst) != OPSZ_8 || !instr_num_srcs(in))
        return false;
      int op = instr_get_opcode(in);
      opnd_t src = instr_get_src(in, 0);
      if (op == OP_inc || op == OP_dec) {
        *step += op == OP_inc ? 1 : -1;
      } else if ((op == OP_add || op == OP_sub) && opnd_is_immed_int(src)) {
        int64_t immediate = (int32_t)opnd_get_immed_int(src);
        *step += op == OP_add ? immediate : -immediate;
      } else if (durante_register_copy(in)) {
        reg = opnd_get_reg(src);
      } else if (op == OP_lea && address_bits(src) && opnd_get_index(src) == DR_REG_NULL) {
        reg = opnd_get_base(src);
        *step += opnd_get_disp(src);
      } else {
        return false;
      }
    }
  }
}

static unsigned scalar_slot(reg_id_t r) {
  return reg_resize_to_opsz(r, OPSZ_8) - DR_REG_RAX;
}

/* Track only the data originating at this load. Zero means independent,
 * one denotes the loaded value, larger numbers include dependent cycles.
 * Drop ambiguous partial-register and indirect paths. The longest
 * unconditional path also gives a throughput proxy for disjoint streams. */
static unsigned stored_path(instr_t *read, instr_t *write, unsigned components, unsigned *work) {
  if (gpr_bit(instr_get_dst(read, 0)) & components)
    return 0;
  unsigned ready[16] = {0};
  ready[scalar_slot(opnd_get_reg(instr_get_dst(read, 0)))] = 1;
  unsigned flag_mask = 0, flag_delay = 0, peak = 1;
  bool conditional = false;
  for (instr_t *in = instr_get_next(read); in != write; in = instr_get_next(in)) {
    unsigned flags = instr_get_arith_flags(in, DR_QUERY_INCLUDE_ALL);
    unsigned delay = (flags & flag_mask) ? flag_delay : 0;
    conditional |= delay != 0;
    if (!durante_clears_gpr(in)) {
      for (int i = 0; i < instr_num_srcs(in); ++i) {
        opnd_t src = instr_get_src(in, i);
        for (int j = 0; j < opnd_num_regs_used(src); ++j) {
          reg_id_t reg = opnd_get_reg_used(src, j);
          if (!reg_is_gpr(reg))
            continue;
          unsigned dep = ready[scalar_slot(reg)];
          if (dep && (durante_partial_gpr(reg) ||
                      (opnd_is_memory_reference(src) && instr_get_opcode(in) != OP_lea)))
            return 0;
          if (dep > delay)
            delay = dep;
        }
      }
    }
    if (delay && !durante_register_copy(in))
      delay += durante_latency_cycles(in, true);
    if (flags & EFLAGS_WRITE_6) {
      flag_mask = EFLAGS_WRITE_TO_READ(flags & EFLAGS_WRITE_6);
      flag_delay = delay;
    }
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      opnd_t dst = instr_get_dst(in, i);
      unsigned bits = gpr_bit(dst);
      if (!bits)
        continue;
      if (bits & components)
        return 0;
      reg_id_t reg = opnd_get_reg(dst);
      unsigned slot = scalar_slot(reg);
      if (durante_partial_gpr(reg) && (delay || ready[slot]))
        return 0;
      ready[slot] = delay;
      if (peak < delay)
        peak = delay;
    }
  }
  if (!conditional)
    *work = peak - 1;
  return ready[scalar_slot(opnd_get_reg(instr_get_src(write, 0)))];
}

/* A single scalar store may supply the very next load. Measure in
 * quarter cycles. With one read and two distinct invariant bases, use
 * the saved stream values at the sample to resolve equality. */
static unsigned scalar_loop_bound(instrlist_t *bb, instr_t *write, unsigned modified,
                                  unsigned word, unsigned *disjoint) {
  if (instr_get_opcode(write) != OP_mov_st || instr_num_dsts(write) != 1 ||
      instr_num_srcs(write) != 1 || !gpr_bit(instr_get_src(write, 0)))
    return 0;
  opnd_t to = instr_get_dst(write, 0);
  unsigned components = address_bits(to), stack = activity_reg_bit(DR_REG_RSP);
  if (!components || (components & stack) ||
      (opnd_get_size(to) != OPSZ_4 && opnd_get_size(to) != OPSZ_8))
    return 0;
  for (instr_t *in = instrlist_first(bb); in != write; in = instr_get_next(in)) {
    if (instr_get_opcode(in) != OP_mov_ld || instr_num_srcs(in) != 1 ||
        instr_num_dsts(in) != 1 || !gpr_bit(instr_get_dst(in, 0)))
      continue;
    opnd_t src = instr_get_src(in, 0);
    unsigned from = address_bits(src);
    if (!from || (from & stack) || opnd_get_size(to) != opnd_get_size(src) ||
        opnd_get_index(src) != opnd_get_index(to) || opnd_get_scale(src) != opnd_get_scale(to))
      continue;
    reg_id_t r = opnd_get_base(src), w = opnd_get_base(to);
    if (r != w && (r == DR_REG_NULL || w == DR_REG_NULL || (word & 255) != 1 || !(word >> 20) ||
                   (modified & (activity_reg_bit(r) | activity_reg_bit(w)))))
      continue;
    int64_t base, index;
    if (!loop_step(bb, in, write, r, &base) ||
        !loop_step(bb, in, write, opnd_get_index(src), &index))
      continue;
    int64_t step = base + index * opnd_get_scale(src);
    if (!step)
      continue;
    unsigned work = 0, path = stored_path(in, write, components | from, &work);
    /* Without feedback allow two iterations to overlap, with a pair
     * of memory operations per iteration. Exclude plain copies. */
    unsigned independent = work && (word & 255) == 1 && (word & ACT_FIRST_STREAM)
                               ? 8 + 2 * work : 0;
    if (path > 1 && step == (int64_t)opnd_get_disp(to) - opnd_get_disp(src)) {
      /* One and a half cycles for forwarding plus the carried path. */
      if (r != w)
        *disjoint = independent;
      unsigned carried = 6 + 4 * (path - 1);
      return carried > independent ? carried : independent;
    }
    if (independent)
      return independent;
  }
  return 0;
}

/* The low byte of a short block's read word holds the number of reads
 * or the one-read ACT_COMPARE_BASES encoding described above. Two
 * 12-bit stream descriptors fit above it.
 * Count app instructions with at least one read, including implicit reads,
 * once each. Prefetch hints affect the address proxy but add no read cost. */
static uint32_t activity_tag(void *ctx, instrlist_t *bb, int count, app_pc first_pc,
                             bool streams, uint32_t *loads) {
  *loads = 0;
  if (!first_pc || count <= 0)
    return (uint32_t)count;
  /* Each address must still have its block-entry value. Also count
   * intra-block uses of a memory instruction's result as an address. */
  unsigned divs = 0, units = 0, shifts = 0, indirect = 0, modified = 0, loaded = 0;
  unsigned scaled = 0;
  bool scaled_read = false, partial = false, stack_store = false;
  uint32_t address = ACT_NO_ADDRESS, store = ACT_NO_ADDRESS;
  uint32_t hint = ACT_NO_ADDRESS;
  instr_t *writer = NULL;
  unsigned stores = 0;
  instr_t *vector_read = NULL;
  instr_t *dependent = NULL;
  opnd_t selected = opnd_create_null();
  unsigned vector_address = 0;
  bool update = false;
  instr_t *last = instrlist_last_app(bb);
  bool conditional = last && instr_is_cbr(last);
  app_pc target = conditional && opnd_is_pc(instr_get_target(last))
                      ? opnd_get_pc(instr_get_target(last)) : NULL;
  bool backedge = streams && target && (ptr_uint_t)target < (ptr_uint_t)first_pc;
  const unsigned stack_bit = activity_reg_bit(DR_REG_RSP);
  for (instr_t *in = instrlist_first(bb); in; in = instr_get_next(in)) {
    if (!instr_is_app(in)) {
      /* An emulation region can redefine registers in a clean call.
       * Never sample an address across one. */
      modified = UINT32_MAX;
      loaded = scaled = 0;
      continue;
    }
    bool reads = instr_reads_memory(in);
    bool prefetch = reads && instr_is_prefetch(in);
    *loads += reads && !prefetch;
    if (count > 255)
      continue;
    int op = instr_get_opcode(in);
    if (streams && conditional && instr_writes_memory(in)) {
      ++stores;
      writer = in;
    }
    divs += op == OP_div || op == OP_idiv;
    units += op == OP_imul || op == OP_mul || op == OP_mulx || op == OP_popcnt ||
             op == OP_bsr || op == OP_bsf || op == OP_tzcnt || op == OP_lzcnt;
    if (!conditional || backedge)
      shifts += op == OP_rol || op == OP_ror || op == OP_rorx || op == OP_shl ||
                op == OP_shr || op == OP_sar || op == OP_shlx || op == OP_shrx || op == OP_sarx;
    else if (target && target != first_pc)
      shifts += op == OP_rol || op == OP_ror || op == OP_rorx;
    if (reads) {
      for (int j = 0; j < instr_num_srcs(in); ++j) {
        opnd_t a = instr_get_src(in, j);
        unsigned bits = address_bits(a);
        if (!prefetch && (loaded & bits)) {
          ++indirect;
          dependent = in;
          if ((scaled & bits) ||
              (opnd_get_scale(a) > 1 && (loaded & activity_reg_bit(opnd_get_index(a)))))
            scaled_read = true;
        }
        if (address == ACT_NO_ADDRESS && bits && !(bits & (modified | stack_bit))) {
          if (prefetch) {
            if (hint == ACT_NO_ADDRESS)
              hint = activity_address(a);
            continue;
          }
          address = activity_address(a);
          if (streams && instr_num_dsts(in) == 1 && vector_bit(instr_get_dst(in, 0))) {
            vector_read = in;
            selected = a;
            vector_address = bits;
          }
        }
      }
    }
    for (int j = 0; j < instr_num_dsts(in); ++j) {
      opnd_t dst = instr_get_dst(in, j);
      if (streams && conditional && opnd_is_memory_reference(dst) && opnd_uses_reg(dst, DR_REG_RSP))
        stack_store = true;
      if (backedge && store == ACT_NO_ADDRESS && address == ACT_NO_ADDRESS &&
          opnd_is_memory_reference(dst) && instr_writes_memory(in)) {
        unsigned bits = address_bits(dst);
        if (bits && !(bits & (modified | stack_bit)))
          store = activity_address(dst);
      }
      if (vector_read && vector_read != in && !update && !(vector_address & modified) &&
          opnd_is_near_base_disp(dst) && !opnd_is_disp_short_addr(dst) &&
          opnd_get_segment(dst) == DR_REG_NULL && instr_writes_memory(in) &&
          instr_num_srcs(in) == 1 && opnd_get_size(selected) == opnd_get_size(dst) &&
          opnd_same_address(selected, dst) && vector_update(vector_read, in))
        update = true;
      unsigned bit = gpr_bit(dst);
      if (!bit)
        continue;
      bool narrow = durante_partial_gpr(opnd_get_reg(dst));
      partial |= narrow;
      modified |= bit;
      /* Stack and string operations also write their pointers. Only
       * the data destination consumes the load. POP RSP has two
       * overlapping outputs, with the explicit value winning. */
      bool from_load = reads && !prefetch;
      if (reads && (op == OP_push || op == OP_pop || op == OP_popf || op == OP_leave ||
                    op == OP_enter) && bit == stack_bit)
        from_load = op == OP_pop && gpr_bit(instr_get_dst(in, 0)) == stack_bit;
      if (reads && (instr_is_string_op(in) || instr_is_rep_string_op(in)))
        from_load = (op == OP_lods || op == OP_rep_lods) && bit == activity_reg_bit(DR_REG_RAX);
      /* Copies and address arithmetic carry a load to the next
       * address. Query the source before replacing a possible alias. */
      bool from_scaled = false;
      if (!reads && loaded && !narrow) {
        if (instr_num_srcs(in) == 1) {
          opnd_t src = instr_get_src(in, 0);
          if (op == OP_mov_ld || op == OP_mov_st) {
            from_load = (loaded & gpr_bit(src)) != 0;
            from_scaled = (scaled & gpr_bit(src)) != 0;
          } else if (op == OP_lea) {
            unsigned bits = address_bits(src);
            from_load = (loaded & bits) != 0;
            from_scaled = (scaled & bits) || (from_load && opnd_get_scale(src) > 1 &&
                          (loaded & activity_reg_bit(opnd_get_index(src))));
          }
        } else if (op == OP_shl && (loaded & bit) && instr_num_srcs(in) == 2) {
          opnd_t amount = instr_get_src(in, 0);
          if (opnd_is_immed_int(amount)) {
            /* A constant shift preserves a dependence on the low bits
             * of the loaded index. Use the architectural count mask. */
            unsigned mask = opnd_get_size(dst) == OPSZ_8 ? 63 : 31;
            from_load = true;
            from_scaled = (opnd_get_immed_int(amount) & mask) || (scaled & bit);
          }
        }
      }
      scaled = (scaled & ~bit) | (from_scaled ? bit : 0);
      loaded = (loaded & ~bit) | (from_load ? bit : 0);
    }
  }
  /* A prefetch can describe motion only in a block without a real
   * read. Otherwise it could falsely confirm an earlier chain hop. */
  if (!*loads && address == ACT_NO_ADDRESS)
    address = hint;
  /* Repeated rotates can serialize across a forward branch. Include
   * shifts on a backward edge or outside conditional blocks. Leave
   * self-loops to the recurrence calculation below. */
  bool shifting = streams && shifts > 1 && modified != UINT32_MAX && (!conditional || !divs);
  if (count > 255 || (!conditional && !divs && !indirect && !shifting && address == ACT_NO_ADDRESS))
    return (uint32_t)count;
  uint32_t excess = 0;
  if (target == first_pc) {
    /* Meta instructions can change register values invisibly. Chains
     * already account for their own motion in the locality counters. */
    if (streams && modified && modified != UINT32_MAX)
      *loads |= stream_operands(bb, modified, stack_store) << 8;
    /* The four-wide proxy allows a new integer divide every five
     * cycles. Use all divides before capping their reported count.
     * Both bounds below are in sixteenths of a cycle. */
    uint32_t issue = (uint32_t)count * 4;
    uint32_t divider = divs * ACT_DIVIDE_INTERVAL * 16;
    durante_gpr_bytes_t bytes[DR_REG_R15 - DR_REG_RAX + 1] = {0};
    uint32_t value = durante_self_loop_bound_x16(ctx, bb, divider > issue ? divider : issue,
                                                 true, partial ? bytes : NULL);
    if (value != UINT32_MAX)
      excess = (value - issue) / 4;
    if (streams && !divs && count < ACT_COMPARE_BASES && modified != UINT32_MAX &&
        stores == 1 && (*loads & 255) && value != UINT32_MAX) {
      unsigned disjoint = UINT32_MAX;
      unsigned bound = scalar_loop_bound(bb, writer, modified, *loads, &disjoint);
      if (bound > count + excess) {
        if (disjoint != UINT32_MAX) {
          /* Preserve the ordinary register bound on either outcome. */
          unsigned other = disjoint > count + excess ? disjoint - count : excess;
          *loads = (*loads & ~255u) | ACT_COMPARE_BASES | (other > 127 ? 127 : other);
        }
        excess = bound - count;
      }
    }
  }
  if (streams && excess && modified != UINT32_MAX) {
    if (!divs && *loads == 1 && address == ACT_NO_ADDRESS)
      *loads |= select_address(last);
    if (divs == 1 && !*loads && tests_remainder(last))
      *loads = ACT_REMAINDER;
  }
  /* A store at the end of a multi-block loop has no immediate
   * successor stride. Only specialize blocks without reads. */
  if (store != ACT_NO_ADDRESS && address == ACT_NO_ADDRESS && !*loads && modified != UINT32_MAX) {
    address = store;
    *loads = ACT_LOOP_STORE;
  }
  if (update && *loads <= 255 && modified != UINT32_MAX)
    *loads |= ACT_SIMD_UPDATE;
  if (streams && conditional && *loads && *loads <= 255 && modified != UINT32_MAX) {
    bool lone_read = *loads == 1 && address == ACT_NO_ADDRESS;
    bool divided = divs && !excess && address == ACT_NO_ADDRESS;
    if (lone_read || divided || dependent)
      *loads |= exit_address(last, dependent, lone_read,
                             !excess && *loads >= 2 && address != ACT_NO_ADDRESS, divided);
  }
  if (streams && conditional && scaled_read && !excess && *loads >= 2 && *loads <= 255 &&
      modified != UINT32_MAX && address != ACT_NO_ADDRESS)
    *loads |= ACT_SCALED_READ;
  if (streams && conditional && count < ACT_BRANCH_WINDOW && !excess && !divs &&
      modified != UINT32_MAX && *loads <= 1) {
    instr_t *test = instr_get_prev(last);
    int branch = instr_get_opcode(last);
    if (test && instr_get_opcode(test) == OP_test &&
        (branch == OP_je || branch == OP_jne || branch == OP_je_short || branch == OP_jne_short)) {
      opnd_t src = instr_get_src(test, 0), mask = instr_get_src(test, 1);
      if (gpr_bit(src) && !durante_high_byte(opnd_get_reg(src)) &&
          opnd_is_immed_int(mask) && opnd_get_immed_int(mask) == 1)
        *loads |= ACT_PARITY;
    }
  }
  /* Use the vacant stream field for sustained integer pressure. Only
   * count shifts where no stream or special observation was selected.
   * Cases other than shifts require no reads. A single
   * multiply or bit scan can overlap the other instructions. For a
   * tested division, taper the delay to zero over three issue cycles.
   * Take the larger contribution, once, for this block. */
  if ((shifting && *loads <= 255) ||
      (streams && conditional && !excess && !*loads && modified != UINT32_MAX &&
       (units > 1 || (divs && count < ACT_BRANCH_WINDOW)))) {
    unsigned ops = shifting ? shifts : units;
    unsigned extra = ops > 1 ? (128 * 4 * ops + count / 2) / count : 0;
    if (!shifting && divs && count < ACT_BRANCH_WINDOW) {
      unsigned delay = 128 * 4 * division_delay(last);
      unsigned cost = (delay + count / 2) / count - delay / ACT_BRANCH_WINDOW;
      if (cost > extra)
        extra = cost;
    }
    if (extra)
      *loads |= ACT_COMPUTE | ((extra > ACT_COST_LIMIT ? ACT_COST_LIMIT : extra) << ACT_BASE);
  }
  return ACT_TAG | (unsigned)count | (conditional ? ACT_BRANCH : 0) |
         ((divs > 3 ? 3 : divs) << ACT_DIV) | ((indirect > 3 ? 3 : indirect) << ACT_INDIRECT) |
         ((excess > 127 ? 127 : excess) << ACT_EXCESS) | address;
}

#endif
