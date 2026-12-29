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

static bool fixed_stack_slot(opnd_t slot, opnd_size_t size) {
  return opnd_is_near_base_disp(slot) && !opnd_is_disp_short_addr(slot) &&
         opnd_get_segment(slot) == DR_REG_NULL && opnd_get_size(slot) == size &&
         opnd_get_base(slot) == DR_REG_RSP && opnd_get_index(slot) == DR_REG_NULL;
}

static bool fixed_stack_reload(opnd_t src) {
  return fixed_stack_slot(src, OPSZ_8);
}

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

static unsigned stream_operands(instrlist_t *bb, unsigned modified, bool stack_store,
                                opnd_t preferred, unsigned *write_mask) {
  byte origins[16];
  for (unsigned i = 0; i < 16; ++i)
    origins[i] = i;
  unsigned first = opnd_is_null(preferred) ? 0 : stream_expression(preferred, origins, modified);
  bool read = first != 0;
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
        if (first) {
          *write_mask = (read ? 0u : 1u) | (store << 1);
          return first | (desc << 12);
        }
        read = !store;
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
          fixed_stack_reload(src))
        from = STREAM_NULL;
    } else if (op == OP_lea && instr_num_dsts(in) == 1 && instr_num_srcs(in) == 1) {
      opnd_t off = instr_get_src(in, 0), dst = instr_get_dst(in, 0);
      if (gpr_bit(dst) && opnd_get_size(dst) == OPSZ_8 && address_bits(off) &&
          opnd_get_base(off) == opnd_get_reg(dst) && opnd_get_index(off) == DR_REG_NULL)
        from = stream_origin(dst, origins);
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
  *write_mask = first && !read;
  return first;
}

/* With a moving base, adjacent scalar reads can share a record.
 * Require the same entry registers and scale throughout. Another
 * lookup, a fixed reload or a write cannot receive this allowance. */
static bool record_reads(instrlist_t *bb, unsigned reads) {
  unsigned address = ACT_NO_ADDRESS, changed = 0;
  int64_t lo = INT32_MAX, hi = INT32_MIN;
  for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next_app(in)) {
    if (instr_reads_memory(in) && !instr_is_prefetch(in)) {
      bool found = false;
      for (int j = 0; j < instr_num_srcs(in); ++j) {
        opnd_t src = instr_get_src(in, j);
        if (!opnd_is_memory_reference(src))
          continue;
        unsigned bits = address_bits(src);
        if (!bits || (bits & (changed | activity_reg_bit(DR_REG_RSP))) || found)
          return false;
        unsigned candidate = activity_address(src);
        if (address != ACT_NO_ADDRESS && candidate != address)
          return false;
        address = candidate;
        int size = opnd_size_in_bytes(opnd_get_size(src));
        if (size <= 0 || size > 8)
          return false;
        int64_t disp = opnd_get_disp(src);
        if (disp < lo)
          lo = disp;
        if (disp + size > hi)
          hi = disp + size;
        found = true;
      }
      if (!found || hi - lo > 32)
        return false;
      if (!--reads)
        return true;
    }
    for (int j = 0; j < instr_num_dsts(in); ++j)
      changed |= gpr_bit(instr_get_dst(in, j));
  }
  return false;
}

/* A direct scalar copy or a compact record load feeding one store.
 * Require both reads (if present) before the write. A fixed pointer
 * adjustment is fine, but a reload or register copy may conceal an
 * unrelated base. Do not use it for the shared page history. */
static bool transfer_reads(instrlist_t *bb, instr_t *writer, unsigned reads) {
  if (instr_get_opcode(writer) != OP_mov_st || instr_num_srcs(writer) != 1 ||
      instr_num_dsts(writer) != 1 || (reads != 1 && reads != 2))
    return false;
  opnd_t value = instr_get_src(writer, 0);
  unsigned dst = address_bits(instr_get_dst(writer, 0));
  if (!gpr_bit(value) || !dst || (dst & (1u << STREAM_NULL)) || !record_reads(bb, reads))
    return false;
  bool copy = reads == 1;
  for (instr_t *in = instrlist_first(bb); in != writer; in = instr_get_next(in)) {
    int op = instr_get_opcode(in);
    bool load = instr_reads_memory(in) && !instr_is_prefetch(in);
    if (load) {
      if (copy && (op != OP_mov_ld || instr_num_dsts(in) != 1 ||
                   !opnd_same(value, instr_get_dst(in, 0))))
        return false;
      --reads;
    }
    for (int j = 0; j < instr_num_dsts(in); ++j) {
      unsigned bit = gpr_bit(instr_get_dst(in, j));
      if (copy && !reads && !load && bit == gpr_bit(value))
        return false;
      if ((dst & bit) && op != OP_inc && op != OP_dec &&
          !((op == OP_add || op == OP_sub) && opnd_is_immed_int(instr_get_src(in, 0))))
        return false;
    }
  }
  return reads == 0;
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

/* For a narrow input, look for a separate vector accumulator
 * consuming both that input and its own previous value. Ignore a
 * reset elsewhere in the block, including a self-XOR. */
static bool vector_accumulator(instrlist_t *bb, instr_t *read) {
  unsigned input = vector_bit(instr_get_dst(read, 0));
  unsigned live = 0, written = 0, carry = 0;
  for (instr_t *in = instrlist_first(bb); in; in = instr_get_next(in)) {
    unsigned dst = 0;
    for (int i = 0; i < instr_num_dsts(in); ++i)
      dst |= vector_bit(instr_get_dst(in, i));
    if (!dst)
      continue;
    carry &= ~dst;
    if (live && instr_num_srcs(in) == 2) {
      unsigned src = vector_bit(instr_get_src(in, 0)) | vector_bit(instr_get_src(in, 1));
      if (src & live)
        carry |= src & dst & ~written;
    }
    live = in == read ? input : live & ~dst;
    written |= dst;
  }
  return carry != 0;
}

/* Trace the low 128 bits and, on wide updates, the upper part
 * separately. A legacy SSE write preserves the upper bits. VEX and
 * EVEX writes to an XMM register clear them. This is still a register
 * dependency check and does not try to decode arbitrary shuffles. */
static unsigned vector_path(instr_t *read, instr_t *write, bool upper) {
  unsigned live = vector_bit(instr_get_dst(read, 0));
  /* Track at least one, two or three dependent combines. Register
   * copies propagate each level without extending the path. */
  unsigned one = 0, two = 0, three = 0;
  for (instr_t *in = instr_get_next(read); in != write && live; in = instr_get_next(in)) {
    int opcode = instr_get_opcode(in);
    if (opcode == OP_vzeroall || (upper && opcode == OP_vzeroupper)) {
      /* The operand-free AVX instructions only affect registers 0..15. */
      live &= ~0xffffu;
      one &= live;
      two &= live;
      three &= live;
      continue;
    }
    unsigned dst = 0, zero = 0;
    for (int j = 0; j < instr_num_dsts(in); ++j) {
      opnd_t out = instr_get_dst(in, j);
      unsigned bit = vector_bit(out);
      if (upper && bit && reg_is_strictly_xmm(opnd_get_reg(out))) {
        if (cpu_policy_avx_opcode(in))
          zero |= bit;
      } else
        dst |= bit;
    }
    if (zero) {
      live &= ~zero;
      one &= live;
      two &= live;
      three &= live;
    }
    if (!dst)
      continue;
    unsigned src = 0;
    for (int j = 0; j < instr_num_srcs(in); ++j) {
      opnd_t input = instr_get_src(in, j);
      unsigned bit = vector_bit(input);
      if (!upper || (bit && !reg_is_strictly_xmm(opnd_get_reg(input))))
        src |= bit;
    }
    if (durante_clears_vector(in))
      src = 0;
    bool combine = instr_num_srcs(in) > 1;
    three = (three & ~dst) | ((combine ? two : three) & src ? dst : 0);
    two = (two & ~dst) | ((combine ? one : two) & src ? dst : 0);
    one = (one & ~dst) | ((combine ? live : one) & src ? dst : 0);
    live = (live & ~dst) | (live & src ? dst : 0);
  }
  unsigned stored = vector_bit(instr_get_src(write, 0));
  return (live & stored) ? 1 + !!(two & stored) + !!(three & stored) : 0;
}

static unsigned vector_update(instr_t *read, instr_t *write) {
  unsigned depth = vector_path(read, write, false);
  if (depth < 3 && vector_bit(instr_get_src(write, 0)) &&
      !reg_is_strictly_xmm(opnd_get_reg(instr_get_dst(read, 0))) &&
      !reg_is_strictly_xmm(opnd_get_reg(instr_get_src(write, 0)))) {
    unsigned upper = vector_path(read, write, true);
    if (upper > depth)
      depth = upper;
  }
  return depth;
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
 * for disjoint streams, independently capped like the usual excess.
 * Below 64 instructions, code 66 marks two direct reads in distinct
 * moving streams. If excess is positive, only the cost of selecting
 * their values is present and the second input is updated. Code 70
 * marks the same operation updating the first input. Odd codes 65..71
 * mark an indexed update instead of a second moving stream. Bits
 * 1..2 hold the index shift. Both encodings retain two reads.
 * Codes 73 and 74 mark a moving read followed by a distinct store.
 * The low two bits retain the actual read count. Codes 80..127
 * carry one write bit for each moving expression and the number
 * of reads minus one in the low nibble. Keep dedicated encodings
 * for transfers and comparisons. A read elsewhere in the block
 * says nothing about a stride first observed through a store.
 * Keep the instruction-count thresholds separate from the full-width
 * tags. A bit-31 tag can give the whole enum unsigned type on GCC 14. */
enum {
  ACT_COMPARE_BASES = 1 << 7, ACT_READ_PAIR = 1 << 6,
  ACT_FIRST_UPDATE = 4, ACT_WRITE_PAIR = ACT_READ_PAIR | 8,
  /* With one stream and fewer than 64 instructions, code 75
   * denotes one read computed in the loop and written back. */
  ACT_POST_UPDATE = ACT_WRITE_PAIR | 3,
  ACT_WRITE_SHIFT = 4, ACT_STREAM_READS = 1 << ACT_WRITE_SHIFT,
  ACT_MIXED = ACT_READ_PAIR | ACT_STREAM_READS,
  ACT_INDEXED_UPDATE = ACT_READ_PAIR | 1, ACT_UPDATE_CYCLES = 6, ACT_UPDATE_MATCHES = 6,
  ACT_BRANCH_WINDOW = 12  /* Three issue cycles at four instructions per cycle. */
};

enum {
  ACT_SIMD_SHIFT = 26, ACT_SIMD_DEPTH = 3u << ACT_SIMD_SHIFT,
  ACT_SIMD_UPDATE = 1u << 20, ACT_LOOP_STORE = 1u << 21, ACT_SCALED_READ = 1u << 22,
  ACT_REMAINDER = 1u << 23, ACT_PARITY = 1u << 24, ACT_EXIT = 1u << 31,
  ACT_TRIP = 1u << 25, ACT_TRIP_RDX = 1u << 26, ACT_TRIP_EARLY = 1u << 27,
  ACT_DIV_INPUTS = ACT_REMAINDER | ACT_TRIP_RDX,
  ACT_DIV_INPUTS32 = ACT_DIV_INPUTS | ACT_TRIP_EARLY,
  /* The first stream can never have a zero-extended null base. Use
   * that code and the next seven bits to store extra divider pressure
   * in units of 16, independently of a second-field tag. */
  ACT_DENSE = STREAM_NARROW << 8, ACT_DENSE_MASK = 31u << 8,
  ACT_DENSE_SHIFT = 13, ACT_DENSE_UNIT = 16, ACT_DIV_TAIL = 1u << 28,
  ACT_MOD32 = 1u << 30, ACT_DIV_INDEPENDENT = 1u << 31,
  ACT_SAVED_INDEX = 1u << 19, ACT_SAVED_BASE = 1u << ACT_SCALE,
  ACT_SIGNED_PAIR = 2u << ACT_SCALE,
  ACT_DIV_BASE = 127u << 20, ACT_LATCH = 1u << 29,
  ACT_DIRECT_JUMP = ACT_LATCH | ACT_TRIP, ACT_TRANSFER_X4 = 7,
  ACT_BACK_JUMP = ACT_DIRECT_JUMP | ACT_TRIP_RDX,
  ACT_CALL = ACT_LATCH | ACT_TRIP_RDX, ACT_RETURN = ACT_LATCH | ACT_TRIP_EARLY,
  ACT_CARRIED_READ = ACT_LATCH | ACT_TRIP_RDX | ACT_TRIP_EARLY | 1,
  ACT_REGISTER_LOOP = ACT_LATCH | (1u << 28),
  /* Outside divisions, zero units flag a branch keyed by a direct
   * address. A nonzero scale in the high two bits indicates a loaded
   * base plus an entry index. Preserve any second-field table tag. */
  ACT_LOOKUP = ACT_DENSE,
  /* A second stream cannot use the code for a zero-extended
   * missing base. For a single non-dividing store stream, flag an
   * exact first address. At a computed comparison with no index,
   * use the otherwise ignored scale for an exact base. */
  ACT_FILL = ACT_DENSE << 12,
  ACT_EXACT_BASE = (STREAM_NULL << ACT_INDEX) | (1u << ACT_SCALE),
  ACT_COMPUTE = 1u << 30, ACT_COST_LIMIT = ACT_ADDRESS_MASK >> ACT_BASE,
  ACT_TABLE = ACT_EXIT | ACT_COMPUTE, ACT_FIRST_STREAM = 0xfffu << 8,
  /* A non-dividing table can use code one for two record bases.
   * Direct keys use zero and scaled entry indices start at 32. */
  ACT_TWIN = ACT_TABLE | ACT_LOOKUP | (1u << ACT_DENSE_SHIFT),
  /* A dependent comparison without an entry address. Code three
   * also tracks nonrecurring addresses computed from loaded data. */
  ACT_TRAVERSAL = ACT_TABLE | ACT_LOOKUP | (2u << ACT_DENSE_SHIFT),
  ACT_INDIRECT_CMP = ACT_TABLE | ACT_LOOKUP | (3u << ACT_DENSE_SHIFT),
  /* Two entry addresses in CMP operand order. */
  ACT_TWO_READS = ACT_TABLE | ACT_LOOKUP | (4u << ACT_DENSE_SHIFT),
  ACT_NEIGHBOR = ACT_TABLE | ACT_LOOKUP | (5u << ACT_DENSE_SHIFT),
  /* Save the address index before a comparison that can replace it. */
  ACT_SELECT_INDEX = ACT_TABLE | ACT_LOOKUP | (6u << ACT_DENSE_SHIFT),
  /* For plain conditional loads, use codes below the first scaled
   * index. The high ten bits carry a pointer register, a pair of
   * registers with a scale, or a short forward target distance. */
  ACT_NEXT = ACT_LOOKUP | (3u << ACT_DENSE_SHIFT),
  ACT_ROW = ACT_LOOKUP | (4u << ACT_DENSE_SHIFT),
  ACT_FORWARD = ACT_LOOKUP | (5u << ACT_DENSE_SHIFT),
  ACT_TARGET = ACT_LOOKUP | (6u << ACT_DENSE_SHIFT),
  /* Three is free between the two ordinary reads and LOCALITY_CHECK.
   * Keep the signed branch displacement for the path observations. */
  ACT_TARGET_UPDATE = ACT_TARGET | 3,
  ACT_TARGET_STORE = ACT_LOOKUP | (7u << ACT_DENSE_SHIFT),
  ACT_EXIT_UPDATE = ACT_LOOKUP | (8u << ACT_DENSE_SHIFT),
  ACT_CHECK_READ = ACT_LOOKUP | (9u << ACT_DENSE_SHIFT),
  ACT_CHECK_BACK = ACT_BASE + 5, ACT_CHECK_SPAN = 31,
  ACT_ENTRY_ZERO = ACT_LOOKUP | (10u << ACT_DENSE_SHIFT),
  ACT_ENTRY_SIGN = ACT_LOOKUP | (11u << ACT_DENSE_SHIFT),
  ACT_ENTRY_TARGET = 4u << ACT_DENSE_SHIFT,
  ACT_FIXED_ROW = ACT_LOOKUP | (12u << ACT_DENSE_SHIFT),
  /* Extra quarter cycles for a saturated register-only recurrence.
   * No reads, streams or address may occupy either field. */
  ACT_LONG_COST = ACT_LOOKUP | (13u << ACT_DENSE_SHIFT),
  /* Use a low bit of the same no-read tag. Codes 14 and 15
   * already mean a recovered index with an entry target. */
  ACT_LONG_ALU = ACT_LONG_COST | 1u,
  ACT_TARGET_BIAS = (ACT_COST_LIMIT + 1) / 2,
  /* Codes 16..31 can retain a small group count with a final store. */
  ACT_SCATTER = ACT_TABLE | ACT_LOOKUP | (16u << ACT_DENSE_SHIFT)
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
      if (bits && !(bits & activity_reg_bit(DR_REG_RSP))) {
        if (lone_read && !divided && opnd_get_index(src) == DR_REG_NULL && !opnd_get_disp(src))
          return ACT_EXIT | (address_reg(opnd_get_base(src)) << ACT_BASE) | ACT_EXACT_BASE;
        return ACT_EXIT | activity_address(src);
      }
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
      /* Only CMP or TEST can use the branch allowance for a lone
       * exit address. Keep the memory delay on an update. */
      return (lone_read && !divided ? ACT_EXIT_UPDATE : ACT_EXIT) | activity_address(src);
    if (table)
      return ACT_TABLE | activity_address(src);
  }
  return 0;
}

/* A single memory compare can feed a conditional move long before
 * the back edge. The base must survive. The index may be saved in a
 * flat entry before the conditional move. ACT_TABLE with one read is
 * reserved for a selection. Small-table lookups have at least two. */
static uint32_t select_address(instr_t *branch, instr_t **save) {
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
      if (!bits)
        continue;
      if (!(bits & clobbered))
        return ACT_TABLE | activity_address(src);
      /* The result can feed the next iteration's address. Keep the
       * actual index whether or not this move takes its source. Never
       * read a replaced base or use the stack as a saved index. */
      unsigned index = activity_reg_bit(opnd_get_index(src));
      if (save && index && index != activity_reg_bit(DR_REG_RSP) &&
          !(activity_reg_bit(opnd_get_base(src)) & clobbered) &&
          instr_num_dsts(in) == 1 && gpr_bit(instr_get_dst(in, 0)) == index) {
        *save = cmp;
        return ACT_SELECT_INDEX | activity_address(src);
      }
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

/* An unsigned loop can replace the quotient with the previous
 * divisor before testing the remainder. In a self-loop the first
 * MOV saves the remainder. In a split loop a separate check can
 * select the divisor. Retain its register and width so follow_loop
 * can verify both inputs across the check. */
static unsigned remainder_inputs(instrlist_t *bb, instr_t *last, bool split) {
  int op = instr_get_opcode(last);
  if (op != OP_jne && op != OP_jne_short)
    return 0;
  instr_t *test = instr_get_prev(last);
  instr_t *move = test ? instr_get_prev(test) : NULL;
  instr_t *div = move ? instr_get_prev(move) : NULL;
  instr_t *clear = div ? instr_get_prev(div) : NULL;
  instr_t *save = clear ? instr_get_prev(clear) : NULL;
  if (!clear || (split ? clear : save) != instrlist_first(bb) ||
      (!split && !durante_register_copy(save)) || !durante_clears_gpr(clear) ||
      instr_get_opcode(div) != OP_div || !durante_register_copy(move))
    return 0;
  reg_id_t high = opnd_get_reg(instr_get_dst(clear, 0));
  if (high != DR_REG_EDX && high != DR_REG_RDX)
    return 0;
  opnd_t arg = instr_get_src(div, 0);
  unsigned bit = gpr_bit(arg);
  bool wide = opnd_get_size(arg) == OPSZ_8;
  if (!bit || (!wide && opnd_get_size(arg) != OPSZ_4) ||
      (bit & (activity_reg_bit(DR_REG_RAX) | activity_reg_bit(DR_REG_RDX))) ||
      gpr_bit(instr_get_src(move, 0)) != bit ||
      gpr_bit(instr_get_dst(move, 0)) != activity_reg_bit(DR_REG_RAX))
    return 0;
  int cmp = instr_get_opcode(test);
  if ((cmp != OP_test && cmp != OP_cmp) || instr_num_srcs(test) != 2)
    return 0;
  opnd_t a = instr_get_src(test, 0), b = instr_get_src(test, 1);
  if (gpr_bit(a) != activity_reg_bit(DR_REG_RDX) ||
      (cmp == OP_test ? !opnd_same(a, b) : !opnd_is_immed_int(b) || opnd_get_immed_int(b)))
    return 0;
  if (split) {
    /* DIV r32 clears the top half of RDX. A range check can keep
     * both the copy and the zero test at full register width. */
    unsigned bytes = wide ? 8 : 4;
    if (bit == activity_reg_bit(DR_REG_RSP) ||
        opnd_size_in_bytes(opnd_get_size(instr_get_dst(move, 0))) < bytes ||
        opnd_size_in_bytes(opnd_get_size(a)) < bytes)
      return 0;
    unsigned code = __builtin_ctz(bit) | (wide ? 0 : 16);
    return ACT_DENSE | (code << ACT_DENSE_SHIFT);
  }
  if (!opnd_same(instr_get_dst(save, 0), arg) || !opnd_same(instr_get_src(save, 0), a) ||
      !opnd_same(instr_get_src(move, 0), arg))
    return 0;
  return wide ? ACT_DIV_INPUTS : ACT_DIV_INPUTS32;
}

/* A short register-only loop can start the next traversal before the
 * previous divide has retired. Track one result that is used again as
 * a dividend or divisor. A separate counter can resolve the exit
 * without waiting for the division. */
static unsigned division_loop(instrlist_t *bb, instr_t *last) {
  int jump = instr_get_opcode(last);
  if (jump != OP_je && jump != OP_jne && jump != OP_je_short && jump != OP_jne_short)
    return 0;
  const unsigned a = activity_reg_bit(DR_REG_RAX), d = activity_reg_bit(DR_REG_RDX);
  unsigned q = a, r = d, written = 0, inputs = 0, word = 0;
  unsigned counter = 0, result = a | d;
  enum { OTHER, DIV_RESULT, COUNTER } condition = OTHER;
  for (instr_t *in = instrlist_first_app(bb); in && in != last; in = instr_get_next_app(in)) {
    int op = instr_get_opcode(in);
    unsigned src = 0;
    for (int i = 0; i < instr_num_srcs(in); ++i)
      src |= gpr_bit(instr_get_src(in, i));
    if (op == OP_lea) {
      src = address_bits(instr_get_src(in, 0));
      if (!src)
        return 0;
    }
    if (op == OP_div || op == OP_idiv) {
      if (((src & q) != 0) == ((src & r) != 0))
        return 0;
      inputs |= src & ~written;
      word = ACT_TRIP | (src & r ? ACT_TRIP_RDX : 0);
      continue;
    }
    if (word && (op == OP_test || op == OP_cmp)) {
      /* Classify the flags now. A later copy may reuse the register. */
      condition = src & result ? DIV_RESULT : src && !(src & ~counter) ? COUNTER : OTHER;
      continue;
    }
    if (instr_num_dsts(in) != 1)
      return 0;
    unsigned dst = gpr_bit(instr_get_dst(in, 0));
    if (!dst)
      return 0;
    bool copy = op == OP_lea || durante_register_copy(in);
    if (!word) {
      if (durante_clears_gpr(in))
        src = 0;
      else if (!copy && op != OP_cdq)
        return 0;
      inputs |= src & ~written;
      written |= dst;
      q = (q & ~dst) | (q & src ? dst : 0);
      r = (r & ~dst) | (r & src ? dst : 0);
    } else if (copy) {
      /* A scratch copy must not supply the next iteration's inputs. */
      if ((a | d | counter | inputs) & dst)
        return 0;
      /* It cannot be an independent counter either. A scratch value
       * may carry a previous iteration's result into an INC or DEC. */
      written |= dst;
      result = (result & ~dst) | (result & src ? dst : 0);
      if (src && !(src & ~counter))
        counter |= dst;
    } else {
      if (counter || (dst & (written | result)) ||
          (op != OP_inc && op != OP_dec &&
           !((op == OP_sub || op == OP_add) && opnd_is_immed_int(instr_get_src(in, 0)))))
        return 0;
      counter = dst;
      condition = COUNTER;
    }
  }
  if (condition == DIV_RESULT)
    return word;
  return condition == COUNTER ? word | ACT_TRIP_EARLY : 0;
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

/* An entry load followed by a test of that same register. Keep the
 * register for a potential link only for a full pointer and a null
 * check. Otherwise a short forward edge can supply branch direction. */
static uint32_t tested_load(instrlist_t *bb, instr_t *last, unsigned count,
                            uint32_t address, app_pc pc, app_pc target) {
  instr_t *load = instrlist_first_app(bb);
  if (instr_get_opcode(load) != OP_mov_ld || instr_num_dsts(load) != 1 ||
      instr_num_srcs(load) != 1 || !opnd_is_memory_reference(instr_get_src(load, 0)))
    return 0;
  opnd_t dst = instr_get_dst(load, 0);
  unsigned bit = gpr_bit(dst);
  if (!bit || bit == activity_reg_bit(DR_REG_RSP))
    return 0;
  instr_t *cmp = instr_get_prev(last);
  if (!cmp || (instr_get_opcode(cmp) != OP_cmp && instr_get_opcode(cmp) != OP_test) ||
      instr_num_srcs(cmp) != 2 || !(instr_get_arith_flags(last, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6))
    return 0;
  bool left = opnd_same(instr_get_src(cmp, 0), dst);
  bool right = opnd_same(instr_get_src(cmp, 1), dst);
  if (!left && !right)
    return 0;
  for (instr_t *in = instr_get_next(load); in != cmp; in = instr_get_next(in))
    for (int j = 0; j < instr_num_dsts(in); ++j)
      if (gpr_bit(instr_get_dst(in, j)) & bit)
        return 0;
  int op = instr_get_opcode(last);
  if (left && right && instr_get_opcode(cmp) == OP_test && opnd_get_size(dst) == OPSZ_8 &&
      ((address >> ACT_INDEX) & 15) == STREAM_NULL &&
      (op == OP_je || op == OP_jne || op == OP_je_short || op == OP_jne_short))
    return ACT_NEXT | (address_reg(opnd_get_reg(dst)) << ACT_INDEX);
  ptr_uint_t gap = (ptr_uint_t)target - (ptr_uint_t)pc;
  if (count <= 7 && pc && target && gap && gap <= ACT_COST_LIMIT)
    return ACT_FORWARD | ((unsigned)gap << ACT_BASE);
  return 0;
}

/* Track a row number through a two-operand multiply, an optional
 * column offset, and an indexed load back into the row register.
 * Both the multiplier and row are visible at block entry. */
static uint32_t row_step(instrlist_t *bb, instr_t *last) {
  instr_t *mul = instrlist_first_app(bb);
  if (instr_get_opcode(mul) != OP_imul || instr_num_dsts(mul) != 1 || instr_num_srcs(mul) != 2)
    return 0;
  opnd_t dst = instr_get_dst(mul, 0);
  int src = opnd_same(dst, instr_get_src(mul, 0)) ? 0 : 1;
  opnd_t width = instr_get_src(mul, 1 - src);
  unsigned row = gpr_bit(dst), stride = gpr_bit(width);
  if (!row || !stride || row == stride || opnd_get_size(dst) != OPSZ_8 ||
      !opnd_same(dst, instr_get_src(mul, src)) || ((row | stride) & activity_reg_bit(DR_REG_RSP)))
    return 0;
  unsigned index = row;
  bool offset = false;
  uint32_t result = 0;
  for (instr_t *in = instr_get_next(mul); in != last; in = instr_get_next(in)) {
    int op = instr_get_opcode(in);
    unsigned writes = 0;
    for (int j = 0; j < instr_num_dsts(in); ++j)
      writes |= gpr_bit(instr_get_dst(in, j));
    if (result) {
      if (writes & row)
        return 0;
      continue;
    }
    if (!writes)
      continue;
    opnd_t out = instr_get_dst(in, 0);
    if ((op == OP_mov_ld || op == OP_movsxd) && writes == row && instr_num_srcs(in) == 1 &&
        (opnd_get_size(out) == OPSZ_4 || opnd_get_size(out) == OPSZ_8)) {
      opnd_t a = instr_get_src(in, 0);
      if (!address_bits(a) || activity_reg_bit(opnd_get_index(a)) != index ||
          (activity_reg_bit(opnd_get_base(a)) & (row | index)))
        return 0;
      result = ACT_ROW | (address_reg(opnd_get_reg(dst)) << ACT_BASE) |
               (address_reg(opnd_get_reg(width)) << ACT_INDEX) |
               (activity_address(a) & (3u << ACT_SCALE));
    } else if (!offset && instr_num_dsts(in) == 1 && opnd_get_size(out) == OPSZ_8) {
      if (op == OP_add && writes == row && gpr_bit(instr_get_src(in, 0)) != row) {
        offset = true;
      } else if (op == OP_lea && (address_bits(instr_get_src(in, 0)) & row)) {
        opnd_t a = instr_get_src(in, 0);
        if (opnd_get_scale(a) > 1 || opnd_get_base(a) == opnd_get_index(a))
          return 0;
        index = writes;
        offset = true;
      } else if (writes & row) {
        return 0;
      }
    } else if (writes & (row | index)) {
      return 0;
    }
  }
  return result;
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

/* Only data derived from a tracked register contributes to the path.
 * A memory read breaks a register chain. For store forwarding reject
 * even a dependent address, since an extra load could alias the store. */
static unsigned scalar_inputs(instr_t *in, const unsigned *ready, bool forwarding) {
  unsigned delay = 0;
  if (durante_clears_gpr(in))
    return 0;
  for (int i = 0; i < instr_num_srcs(in); ++i) {
    opnd_t src = instr_get_src(in, i);
    bool memory = opnd_is_memory_reference(src) && instr_get_opcode(in) != OP_lea;
    if (memory && !forwarding)
      continue;
    for (int j = 0; j < opnd_num_regs_used(src); ++j) {
      reg_id_t reg = opnd_get_reg_used(src, j);
      if (!reg_is_gpr(reg))
        continue;
      unsigned dep = ready[scalar_slot(reg)];
      if (dep && (memory || durante_partial_gpr(reg)))
        return UINT32_MAX;
      if (dep > delay)
        delay = dep;
    }
  }
  return delay;
}

static bool scalar_outputs(instr_t *in, unsigned *ready, unsigned delay, unsigned components,
                           unsigned *peak) {
  for (int i = 0; i < instr_num_dsts(in); ++i) {
    opnd_t dst = instr_get_dst(in, i);
    unsigned bits = gpr_bit(dst);
    if (!bits)
      continue;
    if (bits & components)
      return false;
    reg_id_t reg = opnd_get_reg(dst);
    unsigned slot = scalar_slot(reg);
    if (durante_partial_gpr(reg) && (delay || ready[slot]))
      return false;
    ready[slot] = delay;
    if (*peak < delay)
      *peak = delay;
  }
  return true;
}

/* A bounds check often splits a fixed-width traversal at the
 * load of the next row. Track the coefficient of the incoming row
 * through full-width address arithmetic, allowing other independent
 * operands (a base and a column). Never read application memory. */
static unsigned row_scale(opnd_t a, const unsigned *weights) {
  unsigned bits = address_bits(a);
  if (!bits || (bits & activity_reg_bit(DR_REG_RSP)))
    return 0;
  unsigned base = address_reg(opnd_get_base(a)), index = address_reg(opnd_get_index(a));
  return weights[base] + weights[index] * opnd_get_scale(a);
}

static uint32_t constant_row(instrlist_t *bb, instr_t *last) {
  instr_t *test = instr_get_prev(last);
  if (!test || (instr_get_opcode(test) != OP_cmp && instr_get_opcode(test) != OP_test) ||
      instr_num_dsts(last) || !(instr_get_arith_flags(last, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6))
    return 0;
  instr_t *load = instr_get_prev(test);
  if (!load || instr_get_opcode(load) != OP_mov_ld || instr_num_srcs(load) != 1 ||
      instr_num_dsts(load) != 1)
    return 0;
  opnd_t dst = instr_get_dst(load, 0);
  unsigned row = gpr_bit(dst);
  if (!row || row == activity_reg_bit(DR_REG_RSP) || durante_partial_gpr(opnd_get_reg(dst)) ||
      instr_reads_memory(test) || instr_num_srcs(test) != 2 ||
      (gpr_bit(instr_get_src(test, 0)) != row && gpr_bit(instr_get_src(test, 1)) != row))
    return 0;
  unsigned reg = scalar_slot(opnd_get_reg(dst)), weights[16] = {0}, peak = 0;
  weights[reg] = 1;
  for (instr_t *in = instrlist_first_app(bb); in != load; in = instr_get_next(in)) {
    int op = instr_get_opcode(in);
    /* Even an independent conditional source may keep the old destination. */
    if (op >= OP_cmovo && op <= OP_cmovnle)
      return 0;
    unsigned w = scalar_inputs(in, weights, true);
    if (w) {
      if (w == UINT32_MAX || instr_num_dsts(in) != 1 ||
          !gpr_bit(instr_get_dst(in, 0)) || opnd_get_size(instr_get_dst(in, 0)) != OPSZ_8)
        return 0;
      if (op == OP_lea && instr_num_srcs(in) == 1) {
        w = row_scale(instr_get_src(in, 0), weights);
        if (!w)
          return 0;
      } else if (op == OP_add && instr_num_srcs(in) == 2 && gpr_bit(instr_get_src(in, 0))) {
        w = weights[scalar_slot(opnd_get_reg(instr_get_src(in, 0)))] +
            weights[scalar_slot(opnd_get_reg(instr_get_dst(in, 0)))];
      } else if (!durante_register_copy(in)) {
        return 0;
      }
      if (w > 64)
        return 0;
    }
    if (!scalar_outputs(in, weights, w, activity_reg_bit(DR_REG_RSP), &peak))
      return 0;
  }
  unsigned width = row_scale(instr_get_src(load, 0), weights);
  if (width < 2 || width > 64)
    return 0;
  return ACT_FIXED_ROW | (reg << ACT_BASE) | ((width - 1) << ACT_INDEX);
}

/* Packed integer shifts compete for execution capacity even in
 * register-only loops without a scalar recurrence. */
static bool packed_shift(int op) {
  switch (op) {
    case OP_psllw: case OP_pslld: case OP_psllq: case OP_pslldq:
    case OP_psrlw: case OP_psrld: case OP_psrlq: case OP_psrldq:
    case OP_psraw: case OP_psrad:
    case OP_vpsllw: case OP_vpslld: case OP_vpsllq: case OP_vpslldq:
    case OP_vpsrlw: case OP_vpsrld: case OP_vpsrlq: case OP_vpsrldq:
    case OP_vpsraw: case OP_vpsrad: case OP_vpsraq:
    case OP_vpsllvw: case OP_vpsllvd: case OP_vpsllvq:
    case OP_vpsrlvw: case OP_vpsrlvd: case OP_vpsrlvq:
    case OP_vpsravw: case OP_vpsravd: case OP_vpsravq:
      return true;
    default:
      return false;
  }
}

static bool integer_rotate(int op) {
  return op == OP_rol || op == OP_ror || op == OP_rorx;
}

/* A rotate starts a path or extends an existing one. Ignore unrelated
 * arithmetic, stack traffic on return and the closing branch. */
static unsigned rotation_path(instrlist_t *bb) {
  unsigned ready[16] = {0};
  unsigned peak = 0;
  for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next_app(in)) {
    unsigned delay = scalar_inputs(in, ready, false);
    if (delay == UINT32_MAX)
      return 0;
    if (integer_rotate(instr_get_opcode(in)))
      ++delay;
    else if (delay && !durante_register_copy(in))
      delay += durante_latency_cycles(in, true);
    if (!scalar_outputs(in, ready, delay, 0, &peak))
      return 0;
  }
  return peak;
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
    unsigned dep = scalar_inputs(in, ready, true);
    if (dep == UINT32_MAX)
      return 0;
    if (dep > delay)
      delay = dep;
    if (delay && !durante_register_copy(in))
      delay += durante_latency_cycles(in, true);
    if (flags & EFLAGS_WRITE_6) {
      flag_mask = EFLAGS_WRITE_TO_READ(flags & EFLAGS_WRITE_6);
      flag_delay = delay;
    }
    if (!scalar_outputs(in, ready, delay, components, &peak))
      return 0;
  }
  if (!conditional)
    *work = peak - 1;
  return ready[scalar_slot(opnd_get_reg(instr_get_src(write, 0)))];
}

/* Confirm that the selected value overwrites one of two input
 * streams. Their entry sums are comparable only with the same
 * displacement and no intervening address changes. Account for a
 * pointer advanced between the read and the store. */
static unsigned selected_stream(instrlist_t *bb, instr_t *write, unsigned modified, unsigned word) {
  if (instr_get_opcode(write) != OP_mov_st || instr_num_dsts(write) != 1 ||
      instr_num_srcs(write) != 1 || !gpr_bit(instr_get_src(write, 0)))
    return 0;
  opnd_t to = instr_get_dst(write, 0);
  if (!address_bits(to))
    return 0;
  byte origins[16];
  for (unsigned i = 0; i < 16; ++i)
    origins[i] = i;
  unsigned seen = 0, changed = 0, update = 0;
  int disp = 0;
  for (instr_t *in = instrlist_first(bb); in != write; in = instr_get_next(in)) {
    if (instr_reads_memory(in) && !instr_is_prefetch(in)) {
      if (instr_get_opcode(in) != OP_mov_ld || instr_num_srcs(in) != 1)
        return 0;
      opnd_t src = instr_get_src(in, 0);
      unsigned code = stream_expression(src, origins, modified);
      if (!code || (address_bits(src) & changed) || opnd_get_size(src) != opnd_get_size(to) ||
          (seen && disp != opnd_get_disp(src)))
        return 0;
      unsigned which = code == ((word >> 8) & 4095) ? 1 : code == (word >> 20) ? 2 : 0;
      if (!which || (seen & which))
        return 0;
      seen |= which;
      disp = opnd_get_disp(src);
      if (opnd_get_base(src) == opnd_get_base(to) && opnd_get_index(src) == opnd_get_index(to) &&
          opnd_get_scale(src) == opnd_get_scale(to)) {
        int64_t base, index;
        if (loop_step(bb, write, in, opnd_get_base(to), &base) &&
            loop_step(bb, write, in, opnd_get_index(to), &index) &&
            base + index * opnd_get_scale(to) + opnd_get_disp(to) == disp)
          update = which;
      }
    }
    for (int i = 0; i < instr_num_dsts(in); ++i)
      changed |= gpr_bit(instr_get_dst(in, i));
  }
  return seen == 3 ? update : 0;
}

/* A single scalar store may supply the very next load. Measure in
 * quarter cycles. With one read and two distinct invariant bases, use
 * the saved stream values at the sample to resolve equality. */
static unsigned scalar_loop_bound(instrlist_t *bb, instr_t *write, unsigned modified,
                                  unsigned word, bool two_reads, unsigned *disjoint) {
  if (instr_get_opcode(write) != OP_mov_st || instr_num_dsts(write) != 1 ||
      instr_num_srcs(write) != 1 || !gpr_bit(instr_get_src(write, 0)))
    return 0;
  opnd_t to = instr_get_dst(write, 0);
  unsigned components = address_bits(to), stack = activity_reg_bit(DR_REG_RSP);
  bool subword = opnd_get_size(to) == OPSZ_2 || opnd_get_size(to) == OPSZ_1;
  if (!components || (components & stack) ||
      (!subword && opnd_get_size(to) != OPSZ_4 && opnd_get_size(to) != OPSZ_8))
    return 0;
  for (instr_t *in = instrlist_first(bb); in != write; in = instr_get_next(in)) {
    int op = instr_get_opcode(in);
    if ((subword ? op != OP_movzx && op != OP_movsx : op != OP_mov_ld) ||
        instr_num_srcs(in) != 1 || instr_num_dsts(in) != 1 || !gpr_bit(instr_get_dst(in, 0)))
      continue;
    if (subword && durante_partial_gpr(opnd_get_reg(instr_get_dst(in, 0))))
      continue;
    opnd_t src = instr_get_src(in, 0);
    unsigned from = address_bits(src);
    if (!from || (from & stack) || opnd_get_size(to) != opnd_get_size(src) ||
        opnd_get_index(src) != opnd_get_index(to) || opnd_get_scale(src) != opnd_get_scale(to))
      continue;
    reg_id_t r = opnd_get_base(src), w = opnd_get_base(to);
    if (r != w && (r == DR_REG_NULL || w == DR_REG_NULL ||
                   (word & 255) != 1 || !(word >> 20) ||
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
      /* The read terms of two streams can cover the ordinary
       * forwarding allowance. Extending a stored byte or word back
       * to a full register reserves seven cycles for a reload and
       * one more for sign extension. */
      if (r != w)
        *disjoint = independent;
      unsigned overlap = two_reads ? 2 * ((word & 255) - 1) : 0;
      unsigned penalty = overlap < 6 ? 6 - overlap : 0;
      if (subword)
        penalty = 6 + 4 * (op == OP_movsx ? 8 : 7);
      unsigned carried = penalty + 4 * (path - 1);
      return carried > independent ? carried : independent;
    }
    if (independent)
      return independent;
  }
  return 0;
}

static bool counter_arithmetic(int op) {
  return op == OP_inc || op == OP_dec || op == OP_add || op == OP_sub;
}

/* A loaded key may be used directly as an index, or become the whole
 * address through LEA. If that register survives until the next entry,
 * the entry and successor values describe consecutive indexed updates.
 * An independent write to a different table must not count. Require
 * equal displacement, index and scale, then compare invariant bases
 * from the saved registers. The low tag replaces exactly two reads. */
static unsigned indexed_update(instr_t *read, instr_t *write, instr_t *branch,
                               unsigned modified) {
  if (!instr_num_dsts(write) || instr_num_dsts(branch) ||
      instr_get_prefix_flag(write, PREFIX_LOCK))
    return 0;
  opnd_t dst = instr_get_dst(write, 0);
  unsigned to = address_bits(dst);
  if (!to || (to & activity_reg_bit(DR_REG_RSP)) ||
      (opnd_get_size(dst) != OPSZ_4 && opnd_get_size(dst) != OPSZ_8))
    return 0;
  if (read != write) {
    if (instr_get_opcode(read) != OP_mov_ld || instr_get_opcode(write) != OP_mov_st ||
        instr_num_dsts(read) != 1 || instr_num_srcs(write) != 1 ||
        !gpr_bit(instr_get_dst(read, 0)) || !gpr_bit(instr_get_src(write, 0)))
      return 0;
  } else if (!counter_arithmetic(instr_get_opcode(write)))
    return 0;
  for (int k = 0; k < instr_num_srcs(read); ++k) {
    opnd_t src = instr_get_src(read, k);
    unsigned from = address_bits(src);
    if (!from || (from & activity_reg_bit(DR_REG_RSP)) ||
        opnd_get_index(src) != opnd_get_index(dst) || opnd_get_scale(src) != opnd_get_scale(dst) ||
        opnd_get_size(src) != opnd_get_size(dst) || opnd_get_disp(src) != opnd_get_disp(dst))
      continue;
    unsigned base = address_reg(opnd_get_base(src)), store = address_reg(opnd_get_base(dst));
    unsigned key = address_reg(opnd_get_index(dst));
    if (key == STREAM_NULL && base == store) {
      key = base;
      base = store = STREAM_NULL;
    } else if (key == STREAM_NULL || (modified & (activity_reg_bit(opnd_get_base(src)) |
                                                   activity_reg_bit(opnd_get_base(dst)))))
      return 0;
    bool written = false;
    for (instr_t *p = read; p != branch; p = instr_get_next(p)) {
      /* Even a conditional move with independent flags can discard
       * the loaded value before the store. */
      if (!written && (instr_get_arith_flags(p, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6))
        return 0;
      written |= p == write;
      for (int i = 0; i < instr_num_dsts(p); ++i)
        if (gpr_bit(instr_get_dst(p, i)) & (1u << key))
          return 0;
    }
    unsigned work = 0;
    if (!written || (read != write &&
        (stored_path(read, write, to | from, &work) <= 1 || !work)))
      return 0;
    unsigned shift = activity_address(dst) >> ACT_SCALE;
    return ACT_INDEXED_UPDATE | (shift << 1) | (base << ACT_BASE) | (store << ACT_INDEX) |
           (key << 28);
  }
  return 0;
}

static bool activity_fence(int op) {
  return op == OP_lfence || op == OP_mfence || op == OP_sfence || op == OP_serialize ||
         op == OP_cpuid;
}

/* Two or three unsigned divides can launch indexed reads before
 * the next branch. Follow the first remainder from a register copy.
 * Check separately whether all dividends have independent inputs. */
static unsigned division_lookups(instrlist_t *bb, unsigned modified) {
  const unsigned a = activity_reg_bit(DR_REG_RAX), d = activity_reg_bit(DR_REG_RDX);
  const unsigned unavailable = modified | activity_reg_bit(DR_REG_RSP);
  unsigned sources = 0, word = 0, origin = STREAM_NULL;
  bool high = false, wide = false, pending = false, first = true, independent = true;
  for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next(in)) {
    int op = instr_get_opcode(in);
    if (activity_fence(op) || instr_get_prefix_flag(in, PREFIX_LOCK) ||
        (instr_reads_memory(in) && instr_writes_memory(in)))
      return 0;
    if (op == OP_div || op == OP_idiv) {
      if (op != OP_div || !high || pending || instr_num_srcs(in) != 3)
        return 0;
      opnd_t rhs = instr_get_src(in, 0);
      bool narrow = opnd_get_size(rhs) == OPSZ_4;
      if (!gpr_bit(rhs) || (gpr_bit(rhs) & unavailable) || (!narrow && opnd_get_size(rhs) != OPSZ_8))
        return 0;
      independent &= sources && !(sources & unavailable);
      if (first) {
        if (!independent)
          return 0;
        if (!wide && !narrow)
          origin = STREAM_NULL;
        word = ACT_DENSE | (narrow ? ACT_MOD32 : 0) | (origin << ACT_BASE) |
               (address_reg(reg_resize_to_opsz(opnd_get_reg(rhs), OPSZ_8)) << ACT_INDEX);
      }
      sources = 0;
      high = false;
      pending = true;
      continue;
    }
    if (pending && instr_reads_memory(in) && !instr_is_prefetch(in)) {
      for (int i = 0; i < instr_num_srcs(in); ++i) {
        opnd_t src = instr_get_src(in, i);
        if (address_bits(src) && opnd_get_index(src) == DR_REG_RDX &&
            !(activity_reg_bit(opnd_get_base(src)) & unavailable)) {
          if (first)
            word |= activity_address(src) & (3u << ACT_SCALE);
          first = pending = false;
          break;
        }
      }
    }
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      opnd_t dst = instr_get_dst(in, i);
      unsigned writes = gpr_bit(dst);
      if (writes & d) {
        if (pending)
          return 0;
        high = durante_clears_gpr(in);
      }
      if (writes & a) {
        wide = opnd_get_size(dst) == OPSZ_8;
        /* LEA can establish independence, but dropping its constant
         * displacement before a wrapping DIV can change the residue. */
        if (durante_register_copy(in)) {
          opnd_t src = instr_get_src(in, 0);
          sources = gpr_bit(src);
          origin = address_reg(reg_resize_to_opsz(opnd_get_reg(src), OPSZ_8));
        } else {
          sources = op == OP_lea ? address_bits(instr_get_src(in, 0)) : 0;
          origin = STREAM_NULL;
        }
      }
    }
  }
  return pending ? 0 : word | (independent ? ACT_DIV_INDEPENDENT : 0);
}

/* The divide window and the residual count saturate independently.
 * Carry the missing issue or recurrence cost in pressure. For each
 * additional divide, allow one issue interval with recurrence. Without
 * recurrence use two quarter cycles per position of the 16-wide window.
 *
 * A register-only body may end in a jump to a separate loop latch.
 * Include a nominal decrement and branch in its issue floor. The
 * client commits this estimate only after seeing the latch return. */
static unsigned divider_pressure(void *ctx, instrlist_t *bb, unsigned n, unsigned divs,
                                 unsigned excess, bool split, bool partial) {
  unsigned issue = 4 * ACT_DIVIDE_INTERVAL;
  unsigned add = divs > 3 ? (excess ? issue : 32) * (divs - 3) : 0;
  if (excess > 127)
    add += excess - 127;
  unsigned immediate = add;
  if (split) {
    unsigned base = 4 * (n + 2), interval = 4 * issue * divs;
    durante_gpr_bytes_t bytes[DR_REG_R15 - DR_REG_RAX + 1] = {0};
    unsigned value = durante_self_loop_bound_x16(ctx, bb, interval > base ? interval : base,
                                                 true, partial ? bytes : NULL);
    if (value != UINT32_MAX) {
      /* Credit the two quarter cycles already represented at each
       * position of the original sixteen-instruction window. */
      unsigned credit = 2 * (n < 16 ? n : 16) * (divs < 3 ? divs : 3);
      unsigned residual = (value - base) / 4 + issue * divs;
      if (credit + add < residual)
        add = residual - credit;
    }
  }
  unsigned units = (128 / ACT_DENSE_UNIT * add + n / 2) / n;
  if (!units)
    return 0;
  if (units > 127)
    units = 127;
  unsigned word = ACT_DENSE | (units << ACT_DENSE_SHIFT);
  if (split && add > immediate) {
    /* The normal issue credit survives even without a return. A split
     * has no streams or other tags, so the second field can hold it. */
    unsigned base = (128 / ACT_DENSE_UNIT * immediate + n / 2) / n;
    if (base < units)
      word |= ACT_DIV_TAIL | (base << 20);
  }
  return word;
}

/* Recover an entry register even if the load clobbers the address
 * before the conditional transfer. Follow only GPR copies.
 * A 32-bit write leaves only the low half. The last such copy
 * determines whether the address consumes a sign-extended index. */
enum { ENTRY_SIGN = 1u << 7 };
static unsigned entry_origin(instr_t *read, reg_id_t track) {
  if (track == DR_REG_NULL)
    return STREAM_NULL;
  if (track == DR_REG_RSP)
    return STREAM_UNKNOWN;
  bool narrow = false, sign = false;
  for (instr_t *in = instr_get_prev(read); in; in = instr_get_prev(in)) {
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      if (gpr_bit(instr_get_dst(in, i)) != activity_reg_bit(track))
        continue;
      int code = instr_get_opcode(in);
      if ((code != OP_mov_ld && code != OP_mov_st && code != OP_movsxd) ||
          instr_num_srcs(in) != 1 || instr_num_dsts(in) != 1)
        return STREAM_UNKNOWN;
      opnd_t src = instr_get_src(in, 0);
      if (!gpr_bit(src) ||
          (opnd_get_size(src) != OPSZ_4 && opnd_get_size(src) != OPSZ_8))
        return STREAM_UNKNOWN;
      if (!narrow && opnd_get_size(src) == OPSZ_4) {
        narrow = true;
        sign = code == OP_movsxd && opnd_get_size(instr_get_dst(in, i)) == OPSZ_8;
      }
      track = reg_resize_to_opsz(opnd_get_reg(src), OPSZ_8);
      if (track == DR_REG_RSP)
        return STREAM_UNKNOWN;
    }
  }
  return (track - DR_REG_RAX) | (narrow ? STREAM_NARROW : 0) | (sign ? ENTRY_SIGN : 0);
}

/* Recover the address of the key feeding a memory comparison.
 * Full-width copies, LEA or arithmetic can put a base plus scaled index in
 * a register that is overwritten before the successor. As at entry,
 * ignore constant displacements and never fetch application memory.
 *
 * With no output, check the comparison itself. Allow a fixed spill
 * as an invariant component in that case only. The caller must have
 * excluded all stores (including stack aliases) and RSP changes. */
static bool comparison_address(instr_t *read, uint32_t *key) {
  unsigned base = STREAM_NULL, index = STREAM_NULL, scale = 0;
  for (int i = 0; i < instr_num_srcs(read); ++i) {
    opnd_t src = instr_get_src(read, i);
    unsigned bits = address_bits(src);
    if (!bits)
      continue;
    if (bits & (1u << STREAM_NULL))
      return false;
    base = address_reg(opnd_get_base(src));
    index = address_reg(opnd_get_index(src));
    scale = activity_address(src) & (3u << ACT_SCALE);
    break;
  }
  if (base == STREAM_NULL && index == STREAM_NULL)
    return false;
  for (instr_t *in = instr_get_prev(read); in; in = instr_get_prev(in)) {
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      opnd_t dst = instr_get_dst(in, i);
      unsigned bit = gpr_bit(dst);
      if (bit == (1u << STREAM_NULL) || !(bit & ((1u << base) | (1u << index))))
        continue;
      if (opnd_get_size(dst) != OPSZ_8 || instr_num_dsts(in) != 1 || !instr_num_srcs(in))
        return false;
      opnd_t src = instr_get_src(in, 0);
      int op = instr_get_opcode(in);
      /* As with a displacement, a constant adjustment cancels
       * between samples of this site. Never cross a truncation. */
      if (op == OP_inc || op == OP_dec ||
          ((op == OP_add || op == OP_sub) && opnd_is_immed_int(src)))
        continue;
      if (op == OP_add && index == STREAM_NULL && gpr_bit(src) &&
          opnd_get_size(src) == OPSZ_8 && opnd_get_reg(src) != DR_REG_RSP) {
        index = address_reg(opnd_get_reg(src));
        scale = 0;
        continue;
      }
      if (op == OP_shl && opnd_is_immed_int(src)) {
        unsigned shift = opnd_get_immed_int(src) & 63;
        if (!shift)
          continue;
        /* An unscaled pair is commutative. Either operand can
         * supply the shifted index, but never shift both. */
        if (bit == (1u << base) && scale == 0) {
          base = index;
          index = address_reg(opnd_get_reg(dst));
        }
        shift += scale >> ACT_SCALE;
        if (bit == (1u << base) || shift > 3)
          return false;
        scale = shift << ACT_SCALE;
        continue;
      }
      if (instr_num_srcs(in) != 1)
        return false;
      unsigned from;
      if ((op == OP_mov_ld || op == OP_mov_st) && gpr_bit(src) &&
          opnd_get_size(src) == OPSZ_8 && opnd_get_reg(src) != DR_REG_RSP) {
        from = address_reg(opnd_get_reg(src));
      } else if (op == OP_lea) {
        unsigned bits = address_bits(src);
        if (!bits || (bits & (1u << STREAM_NULL)))
          return false;
        if (opnd_get_index(src) != DR_REG_NULL) {
          if (index != STREAM_NULL || bit != (1u << base))
            return false;
          base = address_reg(opnd_get_base(src));
          index = address_reg(opnd_get_index(src));
          scale = activity_address(src) & (3u << ACT_SCALE);
          continue;
        }
        from = address_reg(opnd_get_base(src));
      } else if (!key && op == OP_mov_ld && fixed_stack_reload(src)) {
        from = STREAM_NULL;
      } else {
        return false;
      }
      if (bit == (1u << base))
        base = from;
      if (bit == (1u << index))
        index = from;
    }
  }
  if (key)
    *key = (base << ACT_BASE) | (index << ACT_INDEX) | scale;
  return true;
}

/* Match two scalar loads to the exact operands of a comparison.
 * Recover both addresses at entry, or retain a surviving address
 * for a single observation at the successor. */
static uint32_t compared_read(instr_t *branch, uint32_t *entry, bool paired) {
  instr_t *cmp = instr_get_prev(branch);
  if (instr_num_dsts(branch) || !cmp || instr_get_opcode(cmp) != OP_cmp ||
      instr_num_srcs(cmp) != 2 ||
      !(instr_get_arith_flags(branch, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6))
    return ACT_NO_ADDRESS;
  opnd_t left = instr_get_src(cmp, 0), right = instr_get_src(cmp, 1);
  unsigned a = gpr_bit(left), b = gpr_bit(right);
  if (a == b)
    return ACT_NO_ADDRESS;
  uint32_t survivor[2] = {ACT_NO_ADDRESS, ACT_NO_ADDRESS};
  uint32_t direct[2] = {ACT_NO_ADDRESS, ACT_NO_ADDRESS};
  /* One of the loads may be folded into CMP. Recover it at
   * entry just like the separate MOV. Neither operand can
   * depend on the other load. Keep the old fallback on failure. */
  bool folded = !a || !b;
  if (folded && (!paired || !comparison_address(cmp, &direct[!b])))
    return ACT_NO_ADDRESS;
  unsigned live = a | b, written = 1u << STREAM_NULL;
  for (instr_t *in = instr_get_prev(cmp); in && live; in = instr_get_prev(in)) {
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      opnd_t dst = instr_get_dst(in, i);
      unsigned bit = gpr_bit(dst);
      written |= bit;
      if (!(bit & live))
        continue;
      if (instr_get_opcode(in) != OP_mov_ld || instr_num_srcs(in) != 1 ||
          instr_num_dsts(in) != 1 || !opnd_same(dst, bit == a ? left : right))
        return ACT_NO_ADDRESS;
      opnd_t src = instr_get_src(in, 0);
      unsigned bits = address_bits(src);
      if (!bits || (bits & (1u << STREAM_NULL)))
        return ACT_NO_ADDRESS;
      if (!(bits & written))
        survivor[bit == b] = activity_address(src);
      if (paired)
        comparison_address(in, &direct[bit == b]);
      live &= ~bit;
    }
  }
  if (live)
    return ACT_NO_ADDRESS;
  if (direct[0] != ACT_NO_ADDRESS && direct[1] != ACT_NO_ADDRESS) {
    *entry = direct[1];
    return ACT_TWO_READS | direct[0];
  }
  if (folded)
    return ACT_NO_ADDRESS;
  /* Break ties by CMP operand rather than instruction order. */
  return survivor[0] == ACT_NO_ADDRESS || (survivor[1] != ACT_NO_ADDRESS && survivor[1] == *entry)
             ? survivor[1] : survivor[0];
}

/* Two inputs, one of which is the immediate neighbor of this
 * iteration's store. Observe the destination row as a second
 * stream. Both addresses must be available at entry. */
static uint32_t neighbor_read(instrlist_t *bb, instr_t *writer, uint32_t *entry) {
  if (instr_get_opcode(writer) != OP_mov_st || instr_num_dsts(writer) != 1)
    return 0;
  opnd_t dst = instr_get_dst(writer, 0);
  unsigned bits = address_bits(dst);
  if (!bits || (bits & (1u << STREAM_NULL)))
    return 0;
  int bytes = opnd_size_in_bytes(opnd_get_size(dst));
  if (bytes != 1 && bytes != 2 && bytes != 4 && bytes != 8)
    return 0;
  uint32_t other = ACT_NO_ADDRESS;
  bool neighbor = false;
  unsigned modified = 1u << STREAM_NULL;
  for (instr_t *in = instrlist_first(bb); in != writer; in = instr_get_next(in)) {
    if (instr_reads_memory(in)) {
      if (instr_get_opcode(in) != OP_mov_ld || instr_num_srcs(in) != 1)
        return 0;
      opnd_t src = instr_get_src(in, 0);
      unsigned used = address_bits(src);
      if (!used || (modified & used) || opnd_get_size(src) != opnd_get_size(dst))
        return 0;
      if (activity_address(src) == activity_address(dst)) {
        int64_t delta = (int64_t)opnd_get_disp(src) - opnd_get_disp(dst);
        if (delta != bytes && delta != -bytes)
          return 0;
        neighbor = true;
      } else
        other = activity_address(src);
    }
    for (int j = 0; j < instr_num_dsts(in); ++j)
      modified |= gpr_bit(instr_get_dst(in, j));
  }
  if (!neighbor || other == ACT_NO_ADDRESS || (bits & modified))
    return 0;
  *entry = other;
  return ACT_NEIGHBOR | activity_address(dst);
}

static unsigned entry_index(instr_t *read, opnd_t op) {
  unsigned reg = entry_origin(read, opnd_get_index(op));
  if (reg == STREAM_NULL || reg == STREAM_UNKNOWN)
    return 0;
  unsigned scale = opnd_get_scale(op);
  unsigned shift = scale == 8 ? 3 : scale == 4 ? 2 : 1;
  return reg | (shift << 5);
}

/* An integer recurrence may restart with new operands. Only retain
 * loops where we can compare all loop-carried registers at a gap.
 * There is no memory operand or stream in this word. */
static unsigned carried_registers(instrlist_t *bb, unsigned modified) {
  unsigned written = 0, live = 0, flags = 0;
  for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next_app(in)) {
    unsigned f = instr_get_arith_flags(in, DR_QUERY_INCLUDE_ALL);
    if ((f & EFLAGS_READ_6) & ~flags)
      return 0;
    flags |= EFLAGS_WRITE_TO_READ(f & EFLAGS_WRITE_6);
    if (!durante_clears_gpr(in)) {
      for (int i = 0; i < instr_num_srcs(in); ++i) {
        opnd_t src = instr_get_src(in, i);
        for (int j = 0; j < opnd_num_regs_used(src); ++j) {
          reg_id_t reg = opnd_get_reg_used(src, j);
          if (!reg_is_gpr(reg))
            return 0;
          unsigned slot = scalar_slot(reg);
          if (slot >= 16)
            return 0;
          live |= (1u << slot) & ~written;
        }
      }
    }
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      unsigned bit = gpr_bit(instr_get_dst(in, i));
      if (!bit)
        return 0;
      if (instr_get_opcode(in) >= OP_cmovo && instr_get_opcode(in) <= OP_cmovnle)
        live |= bit & ~written;
      written |= bit;
    }
  }
  live &= modified;
  if (!live || (live & activity_reg_bit(DR_REG_RSP)))
    return 0;
  return live;
}

/* Account for the two instructions in the guard when subtracting
 * the issue floor. Pack the residual like a divider cost, in units of
 * 16 pressure counts at each instruction sampling position. */
static uint32_t guarded_cost(void *ctx, instrlist_t *bb, unsigned count, unsigned extra) {
  unsigned issue = 4 * (count + 2);
  uint32_t bound = durante_self_loop_bound_x16(ctx, bb, issue, true, NULL);
  if (bound == UINT32_MAX || bound <= issue)
    return 0;
  unsigned pressure = (32 * (bound - issue) + count / 2) / count;
  if (pressure <= extra)
    return 0;
  unsigned add = (pressure - extra + ACT_DENSE_UNIT / 2) / ACT_DENSE_UNIT;
  return add ? ACT_DENSE | ((add < 127 ? add : 127) << ACT_DENSE_SHIFT) : 0;
}

/* At the fixed v15 prices one quarter-cycle of recurrence carries
 * 128 pressure counts and four excess counts per sample interval.
 * After the ordinary instruction charge, 88 pressure counts cover
 * the same budget (rounded up). Credit the existing block entry.
 * This prevents additional independent register work from making
 * a register dependency appear cheaper until issue takes over. */
static inline unsigned integer_issue(unsigned count) {
  enum { issue_pressure = 88 };
  unsigned entry = (128 + count / 2) / count;
  return entry < issue_pressure ? issue_pressure - entry : 0;
}

static unsigned loop_operands(unsigned live) {
  if (!live)
    return 0;
  unsigned first = __builtin_ctz(live);
  live &= live - 1;
  if (live & (live - 1))
    return 0;
  unsigned second = live ? (unsigned)__builtin_ctz(live) : first;
  return ACT_REGISTER_LOOP | (first << ACT_BASE) | (second << ACT_INDEX);
}

/* Non-temporal and masked stores do not imply the same reuse. */
static bool cacheable_store(int op) {
  switch (op) {
  case OP_mov_st: case OP_movd: case OP_movq:
  case OP_movss: case OP_movsd: case OP_movups: case OP_movupd:
  case OP_movaps: case OP_movapd: case OP_movdqa: case OP_movdqu:
  case OP_vmovd: case OP_vmovq: case OP_vmovss: case OP_vmovsd:
  case OP_vmovups: case OP_vmovupd: case OP_vmovaps: case OP_vmovapd:
  case OP_vmovdqa: case OP_vmovdqu:
    return true;
  default:
    return false;
  }
}

/* A full-vector reload may have to wait for two narrower stores.
 * Require exact, adjacent halves in either order, with live address
 * registers and no other intervening store. Pay once per block:
 * duplicate reloads can share the wait. */
enum { ACT_SPLIT_RELOAD_CYCLES = 20, ACT_SPLIT_RELOAD_WINDOW = 16 };
static bool split_reload(instrlist_t *bb) {
  for (instr_t *read = instrlist_first(bb); read; read = instr_get_next(read)) {
    if (!instr_is_app(read) || !instr_reads_memory(read) || instr_num_srcs(read) != 1 ||
        !cacheable_store(instr_get_opcode(read)))
      continue;
    opnd_t source = instr_get_src(read, 0);
    unsigned live = address_bits(source);
    if (!live || opnd_get_size(source) != OPSZ_16)
      continue;
    unsigned halves = 0, steps = 0;
    for (instr_t *in = instr_get_prev(read); in && instr_is_app(in); in = instr_get_prev(in)) {
      int op = instr_get_opcode(in);
      if (++steps > ACT_SPLIT_RELOAD_WINDOW || activity_fence(op))
        break;
      for (int j = 0; j < instr_num_dsts(in); ++j)
        if (gpr_bit(instr_get_dst(in, j)) & live)
          live = 0;
      if (!live)
        break;
      if (!instr_writes_memory(in))
        continue;
      if (instr_num_dsts(in) != 1 ||
          (!cacheable_store(op) && op != OP_movhpd && op != OP_movlpd &&
           op != OP_movhps && op != OP_movlps && op != OP_vmovhpd && op != OP_vmovlpd &&
           op != OP_vmovhps && op != OP_vmovlps))
        break;
      opnd_t dst = instr_get_dst(in, 0);
      if (address_bits(dst) != live || opnd_get_size(dst) != OPSZ_8 ||
          activity_address(dst) != activity_address(source))
        break;
      int64_t delta = (int64_t)opnd_get_disp(dst) - opnd_get_disp(source);
      unsigned mask = delta == 0 ? 1 : delta == 8 ? 2 : 0;
      if (!mask || (halves & mask))
        break;
      halves |= mask;
      if (halves == 3)
        return true;
    }
  }
  return false;
}

/* Match an operand whose address registers have their entry values. */
static unsigned entry_stream(opnd_t op, unsigned bits) {
  byte origins[16];
  for (unsigned i = 0; i < 16; ++i)
    origins[i] = i;
  return stream_expression(op, origins, bits);
}

/* A split read/modify/write can leave its address in registers
 * even when the load uses a computed temporary. Preserve an exact
 * match only. The sampler must wait for the block to finish before
 * using that address. */
static uint32_t update_stream(instrlist_t *bb, instr_t *writer) {
  if (instr_get_opcode(writer) != OP_mov_st || instr_num_dsts(writer) != 1 ||
      instr_num_srcs(writer) != 1 || !gpr_bit(instr_get_src(writer, 0)))
    return 0;
  opnd_t dst = instr_get_dst(writer, 0);
  unsigned bits = address_bits(dst);
  if (!bits || (bits & activity_reg_bit(DR_REG_RSP)))
    return 0;
  bool found = false;
  for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next_app(in)) {
    if (activity_fence(instr_get_opcode(in)) || instr_get_prefix_flag(in, PREFIX_LOCK))
      return 0;
    if (in == writer && !found)
      return 0;
    if (instr_reads_memory(in)) {
      /* BT with a register offset can access a different word. */
      if (found || instr_is_prefetch(in) || instr_get_opcode(in) == OP_bt)
        return 0;
      for (int i = 0; i < instr_num_srcs(in); ++i) {
        opnd_t src = instr_get_src(in, i);
        if (opnd_is_memory_reference(src) && address_bits(src) == bits &&
            opnd_get_size(src) == opnd_get_size(dst) && opnd_same_address(src, dst))
          found = true;
      }
      if (!found)
        return 0;
    }
    if (found)
      for (int i = 0; i < instr_num_dsts(in); ++i)
        if (gpr_bit(instr_get_dst(in, i)) & bits)
          return 0;
  }
  return entry_stream(dst, bits);
}

/* The low byte of a short block's read word holds the number of reads
 * or a comparison, read pair or indexed update tag. Two
 * 12-bit stream descriptors fit above it.
 * Count app instructions with at least one read, including implicit reads,
 * once each. Prefetch hints affect the address proxy but add no read cost. */
static uint32_t activity_tag_impl(void *ctx, instrlist_t *bb, int count, app_pc first_pc,
                                  bool streams, uint32_t *loads, instr_t **save) {
  if (save)
    *save = NULL;
  *loads = 0;
  if (!first_pc || count <= 0)
    return (uint32_t)count;
  /* Each address must still have its block-entry value. Also count
   * intra-block uses of a memory instruction's result as an address. */
  unsigned selects = 0, packed_ops = 0, fp_cycles = 0;
  unsigned divs = 0, units = 0, shifts = 0, indirect = 0, modified = 0, loaded = 0;
  unsigned direct_base = 0, seen_base = 0, fanout = 0;
  unsigned scaled = 0, offset_code = 0, rotates = 0, packed = 0;
  unsigned materialized = 0;
  unsigned base = 0, other_index = 0;
  instr_t *base_read = NULL;
  int displacement = 0;
  bool changed = false;
  bool scaled_read = false, partial = false, stack_store = false;
  uint32_t address = ACT_NO_ADDRESS, store = ACT_NO_ADDRESS;
  uint32_t hint = ACT_NO_ADDRESS, copied = ACT_NO_ADDRESS, recovered = 0;
  instr_t *writer = NULL, *key_read = NULL;
  unsigned stores = 0, narrow_writes = 0;
  instr_t *vector_read = NULL;
  instr_t *dependent = NULL, *first_scaled = NULL, *last_scaled = NULL;
  opnd_t selected = opnd_create_null(), compact = opnd_create_null();
  unsigned vector_address = 0, retained_bits = 0, lost = 0;
  instr_t *retained_read = NULL;
  uint32_t retained = ACT_NO_ADDRESS;
  unsigned update = 0;
  instr_t *last = instrlist_last_app(bb);
  bool conditional = last && instr_is_cbr(last);
  bool jump = streams && last && instr_is_ubr(last);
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
    if (seen_base && (activity_fence(op) || instr_writes_memory(in)))
      seen_base = 0;
    /* A later store may replace the result before the next load. */
    if (update && instr_writes_memory(in)) {
      vector_read = NULL;
      update = 0;
    }
    if (streams && (conditional || jump) && instr_writes_memory(in)) {
      ++stores;
      writer = in;
      if (op == OP_mov_st && instr_num_dsts(in) == 1 && instr_num_srcs(in) == 1 &&
          gpr_bit(instr_get_src(in, 0))) {
        opnd_size_t size = opnd_get_size(instr_get_dst(in, 0));
        narrow_writes += size == OPSZ_1 || size == OPSZ_2;
      }
    }
    divs += op == OP_div || op == OP_idiv;
    fp_cycles += durante_fp_unit(op).interval;
    if (streams && target == first_pc && op >= OP_seto && op <= OP_setnle &&
        instr_num_dsts(in) == 1 && gpr_bit(instr_get_dst(in, 0))) {
      instr_t *next = instr_get_next(in);
      if (next && instr_get_opcode(next) == OP_movzx && instr_num_srcs(next) == 1 &&
          instr_num_dsts(next) == 1 && gpr_bit(instr_get_dst(next, 0)) &&
          !durante_partial_gpr(opnd_get_reg(instr_get_dst(next, 0))) &&
          opnd_same(instr_get_dst(in, 0), instr_get_src(next, 0)))
        ++materialized;
    }
    selects += op >= OP_cmovo && op <= OP_cmovnle ? 2 : 0;
    selects += op == OP_sbb && durante_carry_mask(in) ? 4 : 0;
    packed_ops += op == OP_pmuludq || op == OP_pmuldq || op == OP_vpmuludq || op == OP_vpmuldq ||
                  op == OP_pcmpgtd || op == OP_vpcmpgtd || op == OP_pcmpeqd || op == OP_vpcmpeqd;
    units += op == OP_imul || op == OP_mul || op == OP_mulx || op == OP_popcnt ||
             op == OP_bsr || op == OP_bsf || op == OP_tzcnt || op == OP_lzcnt;
    if (conditional && !*loads && packed_shift(op))
      ++packed;
    bool rotate = integer_rotate(op);
    rotates += rotate;
    if (!conditional || backedge)
      shifts += rotate || op == OP_shl ||
                op == OP_shr || op == OP_sar || op == OP_shlx || op == OP_shrx || op == OP_sarx;
    else if (target && target != first_pc)
      shifts += rotate;
    if (reads) {
      for (int j = 0; j < instr_num_srcs(in); ++j) {
        opnd_t a = instr_get_src(in, j);
        unsigned bits = address_bits(a);
        if (!prefetch && (loaded & bits)) {
          ++indirect;
          /* Only share a live pointer when the index is unchanged
           * since entry. Arithmetic can mask a preceding load without
           * removing its dependency from the address calculation. */
          unsigned source = activity_reg_bit(opnd_get_base(a));
          if ((source & direct_base) && !(modified & activity_reg_bit(opnd_get_index(a))) &&
              !instr_writes_memory(in)) {
            fanout += (seen_base & source) != 0;
            seen_base |= source;
          }
          dependent = in;
          if (streams && (conditional || (jump && count < ACT_BRANCH_WINDOW)) &&
              !changed && !other_index &&
              opnd_get_scale(a) > 1 && (loaded & activity_reg_bit(opnd_get_base(a))) &&
              !(loaded & activity_reg_bit(opnd_get_index(a)))) {
            unsigned code = entry_index(in, a);
            if (!offset_code && code) {
              offset_code = code;
              base = address_reg(opnd_get_base(a));
              base_read = in;
              displacement = opnd_get_disp(a);
            } else if (code && base == address_reg(opnd_get_base(a)) &&
                       displacement == opnd_get_disp(a) &&
                       code != offset_code && ((code ^ offset_code) & ~15u) == 0) {
              other_index = code;
            }
          }
          if ((scaled & bits) ||
              (opnd_get_scale(a) > 1 && (loaded & activity_reg_bit(opnd_get_index(a))))) {
            scaled_read = true;
            if (!(bits & stack_bit) && opnd_get_index(a) == DR_REG_NULL &&
                instr_num_srcs(in) == 1 && op == OP_mov_ld) {
              if (!first_scaled) {
                first_scaled = in;
              } else {
                opnd_t first = instr_get_src(first_scaled, 0);
                if (opnd_get_base(first) != opnd_get_base(a) &&
                    opnd_get_disp(first) == opnd_get_disp(a))
                  last_scaled = in;
              }
            }
          }
        }
        /* A scalar MOVD or MOVQ into an XMM register is still a
         * narrow read. Require at least one full vector in memory. */
        if (streams && conditional && !prefetch && (bits & modified) && !(bits & stack_bit) &&
            instr_num_dsts(in) == 1 && vector_bit(instr_get_dst(in, 0)) &&
            (opnd_get_size(a) == OPSZ_16 || opnd_get_size(a) == OPSZ_32 ||
             opnd_get_size(a) == OPSZ_64)) {
          retained = activity_address(a);
          retained_bits = bits;
          retained_read = in;
          lost = 0;
        }
        if (streams && conditional && target != first_pc && !prefetch && *loads == 1 &&
            (bits & modified) && !(bits & (loaded | stack_bit)) && modified != UINT32_MAX) {
          key_read = in;
          unsigned b = entry_origin(in, opnd_get_base(a));
          unsigned x = entry_origin(in, opnd_get_index(a));
          if (b < 16 && x != STREAM_UNKNOWN) {
            copied = (activity_address(a) & (3u << ACT_SCALE)) |
                     (b << ACT_BASE) | ((x & 15) << ACT_INDEX);
            recovered = x & ENTRY_SIGN ? ACT_ENTRY_SIGN :
                        x & STREAM_NARROW ? ACT_ENTRY_ZERO : 0;
          }
        }
        /* With a shared index, observe a densely packed extending
         * read before a wider stream regardless of load scheduling.
         * The second stream can still account for wider page steps. */
        if (streams && target == first_pc && !prefetch && address != ACT_NO_ADDRESS &&
            bits && !(bits & (modified | stack_bit)) && (op == OP_movzx || op == OP_movsx) &&
            opnd_get_index(a) != DR_REG_NULL &&
            address_reg(opnd_get_index(a)) == ((address >> ACT_INDEX) & 15) &&
            (unsigned)opnd_get_scale(a) == opnd_size_in_bytes(opnd_get_size(a)) &&
            opnd_get_scale(a) < (1 << (address >> ACT_SCALE)) &&
            (opnd_is_null(compact) || opnd_get_scale(a) < opnd_get_scale(compact)))
          compact = a;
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
          opnd_same_address(selected, dst))
        update = vector_update(vector_read, in);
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
        } else if ((op == OP_shl || op == OP_shr || op == OP_sar) &&
                   (loaded & bit) && instr_num_srcs(in) == 2) {
          opnd_t amount = instr_get_src(in, 0);
          if (opnd_is_immed_int(amount)) {
            /* An immediate shift still depends on the loaded index.
             * Only a nonzero left shift introduces a scale. */
            unsigned mask = opnd_get_size(dst) == OPSZ_8 ? 63 : 31;
            from_load = true;
            from_scaled = (op == OP_shl && (opnd_get_immed_int(amount) & mask)) ||
                          (scaled & bit);
          }
        }
      }
      direct_base &= ~bit;
      seen_base &= ~bit;
      if (streams && from_load && op == OP_mov_ld && opnd_get_size(dst) == OPSZ_8 &&
          instr_num_srcs(in) == 1) {
        opnd_t pointer = instr_get_src(in, 0);
        unsigned source = address_bits(pointer);
        if (((source && !(loaded & source)) || opnd_is_near_rel_addr(pointer)) &&
            opnd_get_size(pointer) == OPSZ_8)
          direct_base |= bit;
      }
      lost |= bit & retained_bits;
      if (base_read && bit == (1u << base))
        changed = true;
      scaled = (scaled & ~bit) | (from_scaled ? bit : 0);
      loaded = (loaded & ~bit) | (from_load ? bit : 0);
    }
  }
  /* A loaded row pointer followed by a scaled lookup can also end
   * at an unconditional jump to a shared latch. Admit just a single
   * entry index, retaining every other jump's ordinary descriptor. */
  if (jump && (*loads != 2 || indirect != 1 || stores || divs || address == ACT_NO_ADDRESS))
    offset_code = 0;
  /* A prefetch can describe motion only in a block without a real
   * read. Otherwise it could falsely confirm an earlier chain hop. */
  if (!*loads && address == ACT_NO_ADDRESS)
    address = hint;
  /* Repeated rotates can serialize across a forward branch. Include
   * shifts on a backward edge or outside conditional blocks. Leave
   * self-loops to the recurrence calculation below. */
  bool shifting = streams && shifts > 1 && modified != UINT32_MAX && (!conditional || !divs);
  /* A library leaf or one arm of a longer loop has no evidence
   * of a carried result. Only reserve throughput beyond issue.
   * Keep any existing memory observation or integer divide. */
  unsigned fp_extra = streams && target != first_pc && count <= 255 && !divs &&
                      modified != UINT32_MAX && fp_cycles * 4 > (unsigned)count
                          ? fp_cycles * 4 - (unsigned)count : 0;
  /* Two short, direct arms can call separate leaf functions. Keep
   * the implicit stack read of RET and only accept a call followed
   * immediately by a return block in the observed traversal. */
  if (streams && last && !conditional && !jump && !fp_extra && count < ACT_BRANCH_WINDOW && !divs &&
      !shifting && !indirect && address == ACT_NO_ADDRESS && modified != UINT32_MAX) {
    int op = instr_get_opcode(last);
    if ((!*loads && op == OP_call) || (*loads == 1 && op == OP_ret)) {
      *loads |= op == OP_call ? ACT_CALL : ACT_RETURN;
      return ACT_TAG | address | (unsigned)count;
    }
  }
  /* A direct jump can be one arm of a branch. The low
   * bit retains its one possible read. For a register-only body
   * reserve bits 1..7 for serial work above issue and the transfer
   * itself. A sample has to observe the return before pricing it. */
  if (jump && !fp_extra && count < ACT_BRANCH_WINDOW && *loads <= 1 && !stores && !divs && !shifting &&
      (*loads || address == ACT_NO_ADDRESS) && modified != UINT32_MAX &&
      opnd_is_pc(instr_get_target(last)) && first_pc && opnd_get_pc(instr_get_target(last)) &&
      (ptr_uint_t)opnd_get_pc(instr_get_target(last)) != (ptr_uint_t)first_pc) {
    unsigned delay = 0;
    if (count > 4 && !*loads) {
      unsigned base = 4 * count;
      durante_gpr_bytes_t bytes[DR_REG_R15 - DR_REG_RAX + 1] = {0};
      unsigned bound = durante_self_loop_bound_x16(ctx, bb, base, true, partial ? bytes : NULL);
      if (bound != UINT32_MAX && bound > base + 4 * ACT_TRANSFER_X4)
        delay = (bound - base) / 4 - ACT_TRANSFER_X4;
    }
    /* A backward jump can close a two-block loop. Keep it out of
     * the separate forward-arm and conditional-guard counters. */
    bool back = (ptr_uint_t)opnd_get_pc(instr_get_target(last)) < (ptr_uint_t)first_pc;
    *loads |= (back ? ACT_BACK_JUMP : ACT_DIRECT_JUMP) | ((delay > 127 ? 127 : delay) << 1);
    return ACT_TAG | address | (unsigned)count;
  }
  if (count > 255 || (!conditional && !divs && !indirect && !shifting && !fp_extra &&
                      address == ACT_NO_ADDRESS))
    return (uint32_t)count;
  uint32_t excess = 0;
  unsigned stream_writes = 0;
  if (target == first_pc) {
    /* Meta instructions can change register values invisibly. Chains
     * already account for their own motion in the locality counters. */
    bool two_reads = false;
    if (streams && modified && modified != UINT32_MAX) {
      if (!opnd_is_null(compact)) {
        unsigned bases = (1u << ((address >> ACT_BASE) & 15)) |
                         activity_reg_bit(opnd_get_base(compact));
        if (!divs && !indirect && !vector_read && !(modified & bases) &&
            (modified & activity_reg_bit(opnd_get_index(compact))))
          address = activity_address(compact);
        else
          compact = opnd_create_null();
      }
      *loads |= stream_operands(bb, modified, stack_store, compact, &stream_writes) << 8;
      two_reads = (*loads >> 20) && !stream_writes;
    }
    /* The four-wide proxy allows a new integer divide every five
     * cycles. Use all divides before capping their reported count.
     * Both bounds below are in sixteenths of a cycle. */
    uint32_t issue = (uint32_t)count * 4;
    /* Integer and floating-point work may overlap. The floating-
     * point operations share a unit, with no integer divide events. */
    uint32_t divider = divs * ACT_DIVIDE_INTERVAL * 16;
    if (fp_cycles * 16 > divider)
      divider = fp_cycles * 16;
    durante_gpr_bytes_t bytes[DR_REG_R15 - DR_REG_RAX + 1] = {0};
    uint32_t value = durante_self_loop_bound_x16(ctx, bb, divider > issue ? divider : issue,
                                                 true, partial ? bytes : NULL);
    if (value != UINT32_MAX) {
      excess = (value - issue) / 4;
      /* SETcc immediately extended from its byte output can spend
       * an extra issue slot. Preserve independent high bytes and
       * take the maximum with any carried register or store cost. */
      if (!divs && materialized > excess && modified != UINT32_MAX)
        excess = materialized;
    }
    /* A scan may overlap independent iterations. Count two issue
     * slots for a conditional move, packed dword compare or widening
     * product and four for carry masks. A selection that merges
     * two input streams before a store still occupies these slots.
     * A single read and store use the forwarding or copy check below.
     * Overlap with the loop recurrence by taking the larger bound. */
    bool merge = two_reads && (*loads & 255) == 2 && stores == 1 && selects;
    bool overlap = merge && value == issue && !excess && !packed_ops;
    if (streams && (!stores || merge) && !indirect && !divs &&
        (*loads & 255) && modified != UINT32_MAX) {
      unsigned issue_group = selects > 2 * packed_ops ? selects : 2 * packed_ops;
      if (excess < issue_group)
        excess = issue_group;
    }
    if (streams && !divs && count < ACT_COMPARE_BASES && modified != UINT32_MAX &&
        stores == 1 && (*loads & 255) && value != UINT32_MAX) {
      unsigned disjoint = UINT32_MAX;
      unsigned bound = scalar_loop_bound(bb, writer, modified, *loads, two_reads, &disjoint);
      overlap &= bound <= (unsigned)count;
      if (bound > count + excess) {
        if (disjoint != UINT32_MAX) {
          /* Preserve the ordinary register bound on either outcome. */
          unsigned other = disjoint > count + excess ? disjoint - count : excess;
          *loads = (*loads & ~255u) | ACT_COMPARE_BASES | (other > 127 ? 127 : other);
        }
        excess = bound - count;
      }
    }
    /* Reserve two four-wide issue cycles for a six- or seven-
     * instruction reduction with a narrow memory-to-vector load.
     * A compare and latch can share one slot in the shorter bodies.
     * Use the maximum with the ordinary recurrence, never both. */
    if (vector_read && count > 5 && count + excess < 8 && (*loads & ACT_FIRST_STREAM) &&
        (*loads & 255) == 1 && !stores && !divs && !indirect &&
        (opnd_get_size(selected) == OPSZ_4 || opnd_get_size(selected) == OPSZ_8) &&
        vector_accumulator(bb, vector_read))
      excess = 8 - count;
    if (two_reads && count < ACT_READ_PAIR && !divs && !indirect && (*loads & 255) == 2) {
      if (!excess)
        *loads |= ACT_READ_PAIR;
      else if (overlap && excess == selects) {
        unsigned updated = selected_stream(bb, writer, modified, *loads);
        if (updated)
          *loads |= ACT_READ_PAIR | (updated == 1 ? ACT_FIRST_UPDATE : 0);
      }
    }
    if (!two_reads && count < ACT_READ_PAIR && !divs && !indirect && stores == 1 &&
        (*loads & ACT_FIRST_STREAM) && (*loads >> 20) && transfer_reads(bb, writer, *loads & 255))
      *loads |= ACT_WRITE_PAIR;
  }
  if (streams && excess && modified != UINT32_MAX) {
    if (!divs && *loads == 1 && address == ACT_NO_ADDRESS)
      *loads |= select_address(last, save);
    /* A saved remainder can travel through a register copy to
     * the next divide. Allow one extra cycle only for a verified
     * carried remainder. A longer independent path still stands. */
    unsigned latency = 4 * ACT_DIVIDE_CYCLES;
    if (divs == 1 && !*loads && tests_remainder(last) &&
        (count + excess <= latency ||
         (count + excess <= latency + 4 && !stores && !partial && count < ACT_BRANCH_WINDOW &&
          (division_loop(bb, last) & ACT_TRIP_RDX))))
      *loads = ACT_REMAINDER;
    else if (divs == 1 && !*loads && !stores && !partial && count < ACT_BRANCH_WINDOW &&
             count + excess > 4 * ACT_DIVIDE_INTERVAL) {
      if (count == 6 && count + excess <= latency + 4)
        *loads = remainder_inputs(bb, last, false);
      if (!*loads)
        *loads = division_loop(bb, last);
    }
  }
  /* A store at the end of a multi-block loop has no immediate
   * successor stride. Only specialize blocks without reads. */
  if (store != ACT_NO_ADDRESS && address == ACT_NO_ADDRESS && !*loads && modified != UINT32_MAX) {
    address = store;
    *loads = ACT_LOOP_STORE;
  }
  if (update && *loads <= 255 && modified != UINT32_MAX)
    *loads |= ACT_SIMD_UPDATE | ((divs ? 0u : update - 1) << ACT_SIMD_SHIFT);
  /* Prefer two record bases with equal displacements over the
   * last lookup alone. Use the successor registers when available,
   * saving the second base only if a subsequent write kills it.
   * A distinct entry-index observation takes priority. */
  if (streams && conditional && save && !offset_code && last_scaled && !stores && !divs &&
      !excess && *loads <= 255 && modified != UINT32_MAX && address != ACT_NO_ADDRESS &&
      exit_address(last, first_scaled, false, true, false)) {
    unsigned a = address_reg(opnd_get_base(instr_get_src(first_scaled, 0)));
    unsigned b = address_reg(opnd_get_base(instr_get_src(last_scaled, 0)));
    *loads |= ACT_TWIN | (a << ACT_BASE) | (b << ACT_INDEX);
    if (!exit_address(last, last_scaled, false, true, false)) {
      *loads |= ACT_SAVED_BASE;
      *save = last_scaled;
    }
  }
  if (streams && conditional && *loads && *loads <= 255 && modified != UINT32_MAX) {
    bool lone_read = *loads == 1 && address == ACT_NO_ADDRESS;
    bool divided = divs && !excess && address == ACT_NO_ADDRESS;
    /* A computed read-modify-write can use the same address check
     * when no earlier load supplied the address. */
    if (lone_read && (copied == ACT_NO_ADDRESS || recovered) && !divs && !excess && !dependent &&
        stores == 1 && instr_reads_memory(writer))
      dependent = writer;
    /* Try to recover the first read before deferring a comparison
     * to its successor. With only a fixed spill or register copies,
     * require a recurring traversal before charging for movement. */
    bool probe = !excess && !divs && *loads >= 2 && address == ACT_NO_ADDRESS &&
                 dependent && dependent == instr_get_prev(last) &&
                 (instr_get_opcode(dependent) == OP_cmp || instr_get_opcode(dependent) == OP_test);
    bool comparison = probe &&
                      (instr_get_arith_flags(last, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6);
    if (comparison && *loads == 2 && key_read && comparison_address(key_read, &address))
      probe = false;
    if (probe) {
      uint32_t final = exit_address(last, dependent, false, true, false);
      if (final) {
        bool simple = !stores && !(modified & stack_bit) &&
                      comparison_address(dependent, NULL);
        *loads |= (comparison && !simple ? ACT_INDIRECT_CMP : ACT_TRAVERSAL) | final;
      }
    } else if (lone_read || divided || dependent)
      *loads |= exit_address(last, dependent, lone_read,
                             !excess && *loads >= 2 && address != ACT_NO_ADDRESS, divided);
  }
  if (copied != ACT_NO_ADDRESS && !recovered && *loads == 1 && address == ACT_NO_ADDRESS &&
      modified != UINT32_MAX && !divs)
    address = copied;
  /* A retained comparison can also end a two-index lookup. Prefer
   * the two observed indices even when the comparison sets its flags. */
  bool paired = save && other_index && base != STREAM_NULL && address != ACT_NO_ADDRESS;
  /* A comparison can consume the only direct read or the result
   * of a dependent lookup. The latter keeps its exit-address tag.
   * Use the directly observable address as the key for both. */
  if (streams && conditional && !divs && !excess && count < ACT_BRANCH_WINDOW &&
      address != ACT_NO_ADDRESS && modified != UINT32_MAX && !paired &&
      !(*loads & ACT_FIRST_STREAM) &&
      (*loads == 1 || (dependent && (*loads & ACT_TABLE) == ACT_TABLE))) {
    instr_t *cmp = instr_get_prev(last);
    if (cmp && (instr_get_opcode(cmp) == OP_cmp || instr_get_opcode(cmp) == OP_test) &&
        (instr_get_arith_flags(last, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6)) {
      if (instr_reads_memory(cmp) && (!dependent || cmp == dependent)) {
        *loads |= ACT_LOOKUP;
      } else if (dependent && instr_get_prev(cmp) == dependent && instr_num_dsts(dependent) == 1) {
        unsigned result = gpr_bit(instr_get_dst(dependent, 0));
        for (int i = 0; i < instr_num_srcs(cmp); ++i)
          if (result && gpr_bit(instr_get_src(cmp, i)) == result)
            *loads |= ACT_LOOKUP;
      }
    }
  }
  if (offset_code && !divs && !excess && !(*loads & ACT_FIRST_STREAM) &&
      (*loads <= 255 || (*loads & ACT_TABLE) == ACT_TABLE) && modified != UINT32_MAX) {
    /* Two distinct entry indices with the same scale and extension
     * apply to one loaded base. Prefer this pair to a single retained
     * address even when one index survives. ACT_LOOKUP + ACT_EXIT
     * encodes index 2 and the loaded base instead of an exit operand.
     * Borrow the flat copy slot only if a later write kills the base. */
    if (paired) {
      *loads = (*loads & 255) | ACT_EXIT | ((other_index & 15) << ACT_BASE) |
               (base << ACT_INDEX) | (offset_code & ENTRY_SIGN ? ACT_SIGNED_PAIR : 0);
      if (changed) {
        *loads |= ACT_SAVED_BASE;
        *save = base_read;
      }
    }
    *loads |= ACT_LOOKUP | ((offset_code & 127) << ACT_DENSE_SHIFT);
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
   * Repeated narrow stores can also limit a conditional block
   * with multiple reads. Other cases require no reads. A single
   * multiply or bit scan can overlap the other instructions. For a
   * tested division, taper the delay to zero over three issue cycles.
   * Take the larger contribution, once, for this block. */
  if (shifting && rotates > 1 && *loads <= 255 && !divs) {
    unsigned path = rotation_path(bb);
    if (path > shifts)
      shifts = path;
  }
  if (!divs && packed > units)
    units = packed;
  bool narrow = streams && conditional && !divs && !excess && narrow_writes >= 2 &&
                *loads >= 2 && *loads <= 255 && modified != UINT32_MAX;
  unsigned group = shifting ? shifts : 0;
  if (narrow && narrow_writes > group)
    group = narrow_writes;
  if (streams && conditional && stores >= 2 && !divs && !indirect && !excess &&
      *loads && *loads <= 255 && modified != UINT32_MAX &&
      group < ACT_SPLIT_RELOAD_CYCLES && split_reload(bb))
    group = ACT_SPLIT_RELOAD_CYCLES;
  bool compute = streams && conditional && !excess && !*loads && modified != UINT32_MAX;
  if (((group || fp_extra) && *loads <= 255) ||
      (compute && (units > 1 || (divs && count < ACT_BRANCH_WINDOW)))) {
    unsigned ops = compute && units > group ? units : group;
    unsigned demand = ops > 1 ? 4 * ops : 0;
    if (fp_extra > demand)
      demand = fp_extra;
    unsigned extra = (128 * demand + count / 2) / count;
    if (!shifting && divs && count < ACT_BRANCH_WINDOW) {
      unsigned delay = 128 * 4 * division_delay(last);
      unsigned cost = (delay + count / 2) / count - delay / ACT_BRANCH_WINDOW;
      if (cost > extra)
        extra = cost;
    }
    if (extra) {
      extra = extra > ACT_COST_LIMIT ? ACT_COST_LIMIT : extra;
      *loads |= ACT_COMPUTE | (extra << ACT_BASE);
      /* A tested arm can return to this exact register-only body.
       * Keep the ordinary group cost on both paths. Reserve only
       * the rest of the carried cost for a confirmed return. */
      if (compute && backedge && units > 1 && !divs && !partial && !stores &&
          carried_registers(bb, modified))
        *loads |= guarded_cost(ctx, bb, count, extra);
      if (compute && backedge && divs == 1 && count == 5 && !partial && !stores)
        *loads |= remainder_inputs(bb, last, true);
    }
  }
  /* A comparison of two loaded values can expose the same address
   * directly or through arithmetic. Use one common observation at
   * the successor. Preserve a different address already seen at entry. */
  bool retain = !divs && !excess && !offset_code && modified != UINT32_MAX && group < 64 &&
                (*loads <= 255 || (!(*loads & ACT_FIRST_STREAM) &&
                                   (*loads & ACT_TABLE) == ACT_COMPUTE));
  if (retain && streams && conditional && !stores && !indirect && (*loads & 255) == 2) {
    uint32_t pair = compared_read(last, &address, !group);
    unsigned bits = (1u << ((address >> ACT_BASE) & 15)) |
                    (1u << ((address >> ACT_INDEX) & 15));
    if (pair & ACT_EXIT) {
      *loads = pair | 2;
    } else if (pair != ACT_NO_ADDRESS && (address == ACT_NO_ADDRESS ||
                                         (address == pair && !(bits & modified & ~stack_bit)))) {
      address = ACT_NO_ADDRESS;
      retained = pair;
    }
  }
  /* The scalar pair above has two GPR loads, so only a vector
   * address may need a private copy of an overwritten index.
   * Preserve the group cost in bits 13..18. */
  if (retain && retained != ACT_NO_ADDRESS && address == ACT_NO_ADDRESS &&
      (!lost || (save && lost == (1u << ((retained >> ACT_INDEX) & 15)) &&
                 !(lost & (1u << ((retained >> ACT_BASE) & 15)))))) {
    *loads = (*loads & 255) | ACT_LOOKUP | ACT_COMPUTE | retained |
             (group << ACT_DENSE_SHIFT);
    if (lost) {
      *loads |= ACT_SAVED_INDEX;
      *save = retained_read;
    }
  }
  /* A group of narrow stores may also write a larger record.
   * Use the last destination if it survives through the branch.
   * Keep any address already selected for the successor. */
  if (narrow && stores > narrow_writes && group < 16 && address == ACT_NO_ADDRESS &&
      !(*loads & ACT_FIRST_STREAM) && (*loads & ACT_TABLE) == ACT_COMPUTE) {
    for (int i = 0; i < instr_num_dsts(writer); ++i) {
      opnd_t operand = instr_get_dst(writer, i);
      unsigned live = address_bits(operand);
      if (!live || (live & stack_bit) || opnd_size_in_bytes(opnd_get_size(operand)) < 4)
        continue;
      for (instr_t *p = writer; p && live; p = instr_get_next(p))
        for (int j = 0; j < instr_num_dsts(p); ++j)
          if (gpr_bit(instr_get_dst(p, j)) & live)
            live = 0;
      if (live)
        *loads = (*loads & 255) | ACT_SCATTER | activity_address(operand) |
                 (group << ACT_DENSE_SHIFT);
    }
  }
  /* A separate latch may update a counter, but must not replace the
   * dividend or the remainder. Ignore branches consuming earlier flags. */
  if (streams && conditional && target && target != first_pc && count == 2 && !*loads &&
      !stores && !divs && modified != UINT32_MAX && !partial &&
      !(modified & (activity_reg_bit(DR_REG_RAX) | activity_reg_bit(DR_REG_RDX)))) {
    instr_t *step = instrlist_first_app(bb);
    int op = instr_get_opcode(step);
    int branch = instr_get_opcode(last);
    if ((op == OP_inc || op == OP_dec ||
         ((op == OP_add || op == OP_sub) && opnd_is_immed_int(instr_get_src(step, 0)))) &&
        (branch == OP_je || branch == OP_jne || branch == OP_je_short || branch == OP_jne_short))
      *loads = ACT_LATCH;
  }
  if (streams && conditional && !divs && *loads && *loads <= 255 && modified != UINT32_MAX) {
    if (count > 2 && address == ACT_NO_ADDRESS) {
      *loads |= row_step(bb, last);
      /* Keep the first address when it can be recovered below. */
      if (*loads <= 255 && !excess && !stores && !indirect && copied == ACT_NO_ADDRESS &&
          target && target != first_pc)
        *loads |= constant_row(bb, last);
    } else if (count < ACT_BRANCH_WINDOW && *loads == 1 && !stores && !excess &&
             address != ACT_NO_ADDRESS)
      *loads |= tested_load(bb, last, count, address, first_pc, target);
  }
  if (streams && conditional && target == first_pc && !divs && !excess &&
      count < 4 * ACT_UPDATE_CYCLES && stores == 1 && (*loads & 255) == 2 &&
      (*loads & ACT_FIRST_STREAM) && !(*loads >> 20) && (*loads & ACT_DENSE_MASK) != ACT_DENSE &&
      dependent && indirect == 1 && modified != UINT32_MAX) {
    unsigned update_word = indexed_update(dependent, writer, last, modified);
    if (update_word)
      *loads = (*loads & ACT_FIRST_STREAM) | update_word;
  }
  /* Two adjacent tests of one record can repeatedly fall through.
   * Retain the exact end of this two-instruction comparison. */
  if (count == 2 && *loads == (ACT_LOOKUP | 1) && streams && conditional && !divs && !excess &&
      !indirect && first_pc && target && target != first_pc && modified != UINT32_MAX &&
      address != ACT_NO_ADDRESS && !instr_num_dsts(last) && instr_get_app_pc(last)) {
    ptr_uint_t span = (ptr_uint_t)instr_get_app_pc(last) - (ptr_uint_t)first_pc +
                      instr_length(ctx, last);
    if (span && span <= 30 && (ptr_uint_t)target - (ptr_uint_t)first_pc != span) {
      /* A second memory check may close the loop. Two instructions
       * occupy at most 30 bytes, so both distances fit in ten bits. */
      ptr_uint_t back = (ptr_uint_t)first_pc - (ptr_uint_t)target;
      *loads = ACT_CHECK_READ | 1u | ((uint32_t)span << ACT_BASE);
      if (back <= 30)
        *loads |= (uint32_t)back << ACT_CHECK_BACK;
    }
  }
  if (streams && conditional && !divs && !indirect && !excess && stores == 1 &&
      *loads == 2 && target != first_pc && modified != UINT32_MAX)
    *loads |= neighbor_read(bb, writer, &address);
  /* A short route may have a conditional branch to a separate
   * jump back to the head. Retain the signed target displacement,
   * biased by 512. The path check will decide which edges were taken. */
  if (streams && conditional && first_pc && target && target != first_pc && !divs && !indirect &&
      !excess && count < ACT_BRANCH_WINDOW && modified != UINT32_MAX &&
      (*loads <= 2 || *loads == ACT_LOOP_STORE)) {
    ptr_uint_t gap = (ptr_uint_t)target - (ptr_uint_t)first_pc + ACT_TARGET_BIAS;
    if (gap <= ACT_COST_LIMIT)
      *loads = (*loads == ACT_LOOP_STORE ? ACT_TARGET_STORE : ACT_TARGET | *loads) |
               ((unsigned)gap << ACT_BASE);
  }
  /* A copy can carry the first read through a later clobber, even
   * across an additional stack read. Keep the signed displacement
   * and any more specific address or successor observation. */
  if (copied != ACT_NO_ADDRESS && !divs && !excess && address == ACT_NO_ADDRESS &&
      modified != UINT32_MAX && (*loads & 255)) {
    bool route = (*loads & ~(ACT_ADDRESS_MASK | 255u)) == ACT_TARGET;
    if (*loads <= 255 || route) {
      address = copied;
      if (recovered)
        *loads = (*loads & ~ACT_FIRST_STREAM) | recovered | (route ? ACT_ENTRY_TARGET : 0);
    }
  }
  if (streams && divs && modified != UINT32_MAX) {
    /* Preserve the first moving operand when only the second slot is free. */
    unsigned shift = (*loads & ACT_FIRST_STREAM) ? 12 : 0;
    bool split = jump && !*loads && !stores;
    if ((!shift || !(*loads >> 20)) && (divs > 3 || excess > 127 || split))
      *loads |= divider_pressure(ctx, bb, (unsigned)count, divs, excess, split, partial) << shift;
    /* Zero units in the unused second slot mark adjacent reads.
     * A real divider cost always has at least one unit. */
    else if (shift && !(*loads >> 20) && divs == 1 && !stores && excess &&
             (*loads & 255) >= 2 && record_reads(bb, *loads & 255))
      *loads |= ACT_DENSE << 12;
    else if (!shift && conditional && !partial && divs >= 2 && divs <= 3 &&
             !excess && *loads >= divs && *loads <= 255)
      *loads |= division_lookups(bb, modified);
  }
  /* With one read and no other allowance, the self-loop excess is
   * solely a recurrence. Preserve SETcc costs, stores, divider work
   * and every existing address or stream observation. */
  if (streams && target == first_pc && excess && !divs && !stores && !materialized &&
      count < ACT_BRANCH_WINDOW && modified != UINT32_MAX && *loads == 1 &&
      address == ACT_NO_ADDRESS)
    *loads = ACT_CARRIED_READ;
  unsigned live = 0;
  if (streams && target && target == first_pc && !divs && !stores && !materialized &&
      modified != UINT32_MAX && !partial && !indirect && address == ACT_NO_ADDRESS &&
      (!*loads || (*loads & ~ACT_ADDRESS_MASK) == ACT_COMPUTE)) {
    live = carried_registers(bb, modified);
    if (excess && count < ACT_BRANCH_WINDOW && !*loads)
      *loads = loop_operands(live);
  }
  /* Model two integer rotates per cycle, even
   * without a carried dependency. Compare issue and recurrence
   * in quarter cycles. A longer path already pays this cost. */
  if (streams && target && target == first_pc && !*loads && !stores &&
      !divs && !indirect && address == ACT_NO_ADDRESS && !partial &&
      modified != UINT32_MAX && 2 * rotates > (unsigned)count + excess)
    excess = 2 * rotates - (unsigned)count;
  /* A long unrolled chain can exceed the seven-bit field even
   * with only a few operations. Use the spare read word when all
   * its other uses are excluded. Preserve the first 127 as usual. */
  if (streams && target == first_pc && excess > 127 && !divs && !stores && !indirect &&
      modified != UINT32_MAX && !*loads && address == ACT_NO_ADDRESS) {
    unsigned tail = excess - 127;
    *loads = ((live & (live - 1)) ? ACT_LONG_ALU : ACT_LONG_COST) |
             ((tail > ACT_COST_LIMIT ? ACT_COST_LIMIT : tail) << ACT_BASE);
  } else if ((live & (live - 1)) &&
             (!*loads || (*loads & ~ACT_ADDRESS_MASK) == ACT_COMPUTE)) {
    /* Separate issue capacity from the critical path. Keep any
     * larger existing pressure on a functional unit. */
    unsigned extra = integer_issue(count);
    if (((*loads & ACT_ADDRESS_MASK) >> ACT_BASE) < extra)
      *loads = ACT_COMPUTE | (extra << ACT_BASE);
  }
  /* A motion proxy can omit a fixed displacement or lose a
   * component to a reload. Anchor a range only at a real store
   * through entry registers. Scalar and SIMD initialization can
   * compute the value before storing it. Reject earlier writes of
   * either address component, including partial register aliases. */
  if (streams && target == first_pc && !divs && !indirect && stores &&
      (*loads & ACT_FIRST_STREAM) && !(*loads & ~ACT_FIRST_STREAM)) {
    unsigned changed = activity_reg_bit(DR_REG_RSP);
    for (instr_t *in = instrlist_first_app(bb); in; in = instr_get_next_app(in)) {
      int op = instr_get_opcode(in);
      if (instr_reads_memory(in) || activity_fence(op) || instr_get_prefix_flag(in, PREFIX_LOCK))
        break;
      if (instr_writes_memory(in)) {
        if (cacheable_store(op) && instr_num_srcs(in) == 1 && instr_num_dsts(in) == 1) {
          opnd_t dst = instr_get_dst(in, 0);
          unsigned bits = address_bits(dst);
          if ((bits & modified) && !(bits & changed) && !opnd_get_disp(dst))
            *loads |= ACT_FILL;
        }
        break;
      }
      for (int i = 0; i < instr_num_dsts(in); ++i)
        changed |= gpr_bit(instr_get_dst(in, i));
    }
  }
  if (streams && conditional && count < ACT_READ_PAIR && !divs && !indirect &&
      !stack_store && stores == 1 && modified != UINT32_MAX &&
      ((target == first_pc && address == ACT_NO_ADDRESS && *loads == 1) ||
       (address != ACT_NO_ADDRESS && (*loads & ~ACT_ADDRESS_MASK) == (ACT_TARGET | 1u)))) {
    unsigned stream = update_stream(bb, writer);
    if (stream)
      *loads = target == first_pc ? (stream << 8) | ACT_POST_UPDATE
                                  : (*loads & ACT_ADDRESS_MASK) | ACT_TARGET_UPDATE;
  }
  /* The two-index probe follows two distinct page streams through a
   * moving row pointer. Keep its charge for both observations. */
  if (streams && !paired && fanout && modified != UINT32_MAX)
    indirect -= fanout;
  if (stream_writes && count < ACT_READ_PAIR && (*loads & 255) && (*loads & 255) <= ACT_STREAM_READS)
    *loads = (*loads - 1) | ACT_READ_PAIR | (stream_writes << ACT_WRITE_SHIFT);
  return ACT_TAG | (unsigned)count | (conditional ? ACT_BRANCH : 0) |
         ((divs > 3 ? 3 : divs) << ACT_DIV) | ((indirect > 3 ? 3 : indirect) << ACT_INDIRECT) |
         ((excess > 127 ? 127 : excess) << ACT_EXCESS) | address;
}

static unsigned gather_terminal(instr_t *in, unsigned derived, unsigned modified);

/* A bounds check can split a dependent lookup across two reads and
 * a final access. Only describe the individual blocks here. Match actual
 * successors and the induction step before charging a sampled load. */
enum {
  CHECKED_KEY = 0x7d000000u, CHECKED_TAIL = 0x7e000000u, CHECKED_REWRITE = 0x7f000000u,
  CHECKED_KIND = 0xff000000u,
  CHECKED_REG = 16, CHECKED_READ = 1u << 20, CHECKED_SPILL = 1u << 23,
  /* Bits 0..9 already name the result and span. A base reloaded
   * from the stack is absent from the entry address descriptor. */
  CHECKED_RELOAD = 1u << 10, CHECKED_BASE = 11, CHECKED_INDEX = 15,
  CHECKED_RELOAD_DESC = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | (1u << ACT_INDIRECT) | 4
};

/* A checked remap has only two blocks. The second loads a word
 * indexed by the key and stores that result into the input before
 * advancing by four bytes. Encode the two input registers in fixed,
 * cursor order, independent of the SIB encoding of their sum. */
static uint32_t checked_rewrite(instr_t *load, instr_t *last, uint32_t address) {
  int branch = instr_get_opcode(last);
  if (branch != OP_jne && branch != OP_jne_short)
    return 0;
  instr_t *store = instr_get_next(load);
  instr_t *step = store ? instr_get_next(store) : NULL;
  instr_t *cmp = step ? instr_get_next(step) : NULL;
  if (!cmp || instr_get_next(cmp) != last)
    return 0;
  for (instr_t *in = load; in; in = instr_get_next(in)) {
    if (!instr_is_app(in) || instr_get_prefix_flag(in, PREFIX_LOCK))
      return 0;
  }
  if (instr_get_opcode(load) != OP_mov_ld || instr_num_srcs(load) != 1 ||
      instr_num_dsts(load) != 1 || instr_get_opcode(store) != OP_mov_st ||
      instr_num_srcs(store) != 1 || instr_num_dsts(store) != 1 ||
      instr_get_opcode(step) != OP_add || instr_num_srcs(step) != 2 ||
      instr_num_dsts(step) != 1 || instr_get_opcode(cmp) != OP_cmp || instr_num_srcs(cmp) != 2)
    return 0;
  opnd_t from = instr_get_src(load, 0), to = instr_get_dst(store, 0);
  opnd_t result = instr_get_dst(load, 0), value = instr_get_src(store, 0);
  unsigned table = address_bits(from), input = address_bits(to), reg = gpr_bit(result);
  if (!table || activity_address(from) != address || opnd_get_disp(from) ||
      !input || opnd_get_scale(to) != 1 || opnd_get_disp(to) ||
      opnd_get_size(from) != OPSZ_4 || opnd_get_size(to) != OPSZ_4 ||
      !reg || gpr_bit(value) != reg || opnd_get_size(result) != OPSZ_4 ||
      opnd_get_size(value) != OPSZ_4 || (table & input) || (reg & (input | table)) ||
      ((reg | input) & (1u << STREAM_NULL)))
    return 0;
  opnd_t dst = instr_get_dst(step, 0), amount = instr_get_src(step, 0);
  opnd_t a = instr_get_src(cmp, 0), b = instr_get_src(cmp, 1);
  unsigned cursor = gpr_bit(dst), fixed = input & ~cursor;
  unsigned limit = gpr_bit(a) == cursor ? gpr_bit(b) : gpr_bit(b) == cursor ? gpr_bit(a) : 0;
  if (!(input & cursor) || !fixed || opnd_get_size(dst) != OPSZ_8 ||
      !opnd_is_immed_int(amount) || opnd_get_immed_int(amount) != 4 ||
      !limit || (limit & (input | table | reg | (1u << STREAM_NULL))) ||
      opnd_get_size(a) != OPSZ_8 || opnd_get_size(b) != OPSZ_8)
    return 0;
  return CHECKED_REWRITE | (__builtin_ctz(cursor) << 4) | __builtin_ctz(fixed);
}

static uint32_t checked_gather_flow(void *ctx, instrlist_t *bb, app_pc pc, uint32_t desc,
                                    uint32_t word) {
  uint32_t kind = word & ~ACT_ADDRESS_MASK;
  bool reload = desc == CHECKED_RELOAD_DESC && (word & ACT_FIRST_STREAM) &&
                (word & ~ACT_FIRST_STREAM) == 2;
  bool forward = kind == (ACT_FORWARD | 1u);
  if (!reload && !forward && kind != (ACT_TARGET | 1u) && kind != ACT_TARGET_STORE)
    return 0;
  unsigned n = desc & 255;
  instr_t *load = instrlist_first(bb);
  if (!pc || !load || n < 3 || n >= ACT_BRANCH_WINDOW || instr_get_app_pc(load) != pc)
    return 0;
  uint32_t address = desc & ACT_ADDRESS_MASK;
  if (reload) {
    instr_t *prefix = load;
    load = instr_get_next(prefix);
    if (!instr_is_app(prefix) || instr_get_opcode(prefix) != OP_mov_ld ||
        instr_num_srcs(prefix) != 1 || instr_num_dsts(prefix) != 1 ||
        instr_get_prefix_flag(prefix, PREFIX_LOCK) || !fixed_stack_reload(instr_get_src(prefix, 0)) ||
        !load || !instr_is_app(load) || instr_get_opcode(load) != OP_mov_ld || instr_num_srcs(load) != 1)
      return 0;
    opnd_t reg = instr_get_dst(prefix, 0), src = instr_get_src(load, 0);
    if (!address_bits(src) || !gpr_bit(reg) || opnd_get_size(reg) != OPSZ_8 ||
        opnd_get_reg(reg) != opnd_get_base(src))
      return 0;
    address = activity_address(src);
  } else if ((desc & ~(ACT_ADDRESS_MASK | 255u)) != (ACT_TAG | ACT_BRANCH))
    return 0;
  /* A live input cursor can count bytes. The lookup and the last
   * access must still index words with a scale of four. */
  unsigned scale = (address >> ACT_SCALE) & 3;
  if (scale != 2 && (reload || scale != 0))
    return 0;
  unsigned base = (address >> ACT_BASE) & 15, index = (address >> ACT_INDEX) & 15;
  if (base == STREAM_NULL || index == STREAM_NULL || base == index)
    return 0;
  instr_t *last = instrlist_last(bb);
  if (!last || !instr_is_app(last) || !instr_is_cbr(last) || instr_num_dsts(last) ||
      !opnd_is_pc(instr_get_target(last)))
    return 0;
  ptr_uint_t target = (ptr_uint_t)opnd_get_pc(instr_get_target(last));
  /* Comparing the exact load destination may already have encoded
   * an unsigned forward distance instead of a biased displacement. */
  unsigned bias = forward ? 0 : ACT_TARGET_BIAS;
  if (!reload && target - (ptr_uint_t)pc + bias != (word & ACT_ADDRESS_MASK) >> ACT_BASE)
    return 0;
  if (target > (ptr_uint_t)pc) {
    if (kind == ACT_TARGET_STORE || n != (reload ? 4u : 3u) || !instr_get_app_pc(last))
      return 0;
    instr_t *cmp = instr_get_prev(last);
    if (!load || !cmp || !instr_is_app(load) || !instr_is_app(cmp) || instr_get_next(load) != cmp ||
        instr_get_opcode(load) != OP_mov_ld || instr_num_srcs(load) != 1 ||
        instr_num_dsts(load) != 1 || instr_get_prefix_flag(load, PREFIX_LOCK) ||
        instr_get_opcode(cmp) != OP_cmp || instr_num_srcs(cmp) != 2)
      return 0;
    opnd_t src = instr_get_src(load, 0), dst = instr_get_dst(load, 0);
    unsigned key = gpr_bit(dst);
    if (!key || key == (1u << STREAM_NULL) || opnd_get_size(dst) != OPSZ_4 ||
        !address_bits(src) || opnd_get_size(src) != OPSZ_4 || opnd_get_disp(src) ||
        activity_address(src) != address || (!reload && key == (1u << base)))
      return 0;
    int op = instr_get_opcode(last);
    bool below = op == OP_jbe || op == OP_jbe_short;
    if (!below && op != OP_jnb && op != OP_jnb_short)
      return 0;
    opnd_t value = instr_get_src(cmp, below ? 1 : 0), limit = instr_get_src(cmp, below ? 0 : 1);
    if (gpr_bit(value) != key || !gpr_bit(limit) || gpr_bit(limit) == key ||
        (opnd_get_size(value) != OPSZ_8 && opnd_get_size(value) != OPSZ_4) ||
        opnd_get_size(limit) != opnd_get_size(value))
      return 0;
    ptr_uint_t span = (ptr_uint_t)instr_get_app_pc(last) - (ptr_uint_t)pc + instr_length(ctx, last);
    if (!span || span > 15 * n || target <= (ptr_uint_t)pc + span)
      return 0;
    uint32_t source = reload ? CHECKED_RELOAD | (base << CHECKED_BASE) | (index << CHECKED_INDEX) : 0;
    return CHECKED_KEY | source | ((uint32_t)span << 4) |
           address_reg(reg_resize_to_opsz(opnd_get_reg(dst), OPSZ_8));
  }
  if (reload || scale != 2 || target == (ptr_uint_t)pc)
    return 0;
  if (kind == (ACT_TARGET | 1u) && n == 5) {
    uint32_t rewrite = checked_rewrite(load, last, address);
    if (rewrite)
      return rewrite;
  }
  unsigned changed = 0, accesses = 0, result = STREAM_NULL, spill = 0;
  bool read = kind != ACT_TARGET_STORE;
  for (instr_t *in = instrlist_first(bb); in && in != last; in = instr_get_next(in)) {
    if (!instr_is_app(in) || instr_is_cti(in) || instr_get_prefix_flag(in, PREFIX_LOCK))
      return 0;
    if (instr_reads_memory(in)) {
      if (!read || ++accesses != 1 || (changed & (1u << index)) ||
          gather_terminal(in, 1u << index, changed) != (1u << base))
        return 0;
      if (instr_get_opcode(in) == OP_mov_ld)
        result = __builtin_ctz(gpr_bit(instr_get_dst(in, 0)));
    } else if (instr_writes_memory(in)) {
      if (instr_get_opcode(in) != OP_mov_st || instr_num_dsts(in) != 1)
        return 0;
      opnd_t dst = instr_get_dst(in, 0);
      if (read) {
        /* A scalar accumulator can be spilled after the final load.
         * Require that load first, and one fixed slot written from
         * a register defined in this block. */
        if (spill || result == STREAM_NULL || instr_get_opcode(load) != OP_mov_ld ||
            !instr_reads_memory(load) || !fixed_stack_slot(dst, OPSZ_4) || instr_num_srcs(in) != 1)
          return 0;
        opnd_t src = instr_get_src(in, 0);
        if (!(changed & gpr_bit(src)) || opnd_get_size(src) != OPSZ_4)
          return 0;
        spill = CHECKED_SPILL;
      } else if (++accesses != 1 || !address_bits(dst) || opnd_get_disp(dst) ||
                 opnd_get_size(dst) != OPSZ_4 || activity_address(dst) != (desc & ACT_ADDRESS_MASK) ||
                 (changed & address_bits(dst)))
        return 0;
    }
    for (int i = 0; i < instr_num_dsts(in); ++i)
      changed |= gpr_bit(instr_get_dst(in, i));
  }
  if (accesses != 1 || (changed & ((1u << base) | (1u << STREAM_NULL))))
    return 0;
  return CHECKED_TAIL | (read ? CHECKED_READ | (result << CHECKED_REG) : 0) | spill | changed;
}

/* An unused kind of the auxiliary register flow word describes a
 * scalar indexed update. Require one load and its store. An intervening
 * stack spill must not hide a second possible destination. */
enum {
  INDEXED_UPDATE = 7u << 28, INDEXED_POINTER = 1u << 10,
  INDEXED_MASK = (ACT_ADDRESS_MASK >> ACT_BASE) | INDEXED_POINTER,
  PAIRED_UPDATE = INDEXED_UPDATE | (1u << 11), PAIRED_SECOND = 12,
  PAIRED_ADDRESS = ACT_ADDRESS_MASK >> ACT_BASE,
  PAIRED_MASK = PAIRED_ADDRESS | (PAIRED_ADDRESS << PAIRED_SECOND),
  /* Unlike a pair of live expressions, one saved record has only a
   * single address. Its second field identifies the saved component. */
  SAVED_UPDATE = PAIRED_UPDATE | INDEXED_POINTER, SAVED_INDEX = 1u << PAIRED_SECOND,
  /* Two full address codes still fit below bit 22. A tested pair
   * can save the first base and a common index at the first load. */
  TESTED_PAIR = PAIRED_UPDATE | (1u << 22), TESTED_SAVED = TESTED_PAIR | INDEXED_POINTER,
  TESTED_SECOND = 1u << 23, TESTED_MASK = PAIRED_MASK | TESTED_SECOND,
  GATHER_LOOP = PAIRED_UPDATE | TESTED_SECOND
};

/* The optimizer may form a pointer with LEA and reuse the index
 * register immediately. Recover the address from the pointer and a
 * stable base on the next entry. A definition of any width cuts off
 * the backward search, including a partial overwrite of the pointer. */
static uint32_t indexed_pointer(instr_t *read, reg_id_t pointer, unsigned modified,
                                unsigned *used) {
  for (instr_t *in = instr_get_prev_app(read); in; in = instr_get_prev_app(in)) {
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      opnd_t dst = instr_get_dst(in, i);
      if (!(gpr_bit(dst) & *used))
        continue;
      if (instr_get_opcode(in) != OP_lea || opnd_get_reg(dst) != pointer ||
          instr_num_srcs(in) != 1)
        return 0;
      opnd_t addr = instr_get_src(in, 0);
      unsigned bits = address_bits(addr);
      if (!bits || (bits & activity_reg_bit(DR_REG_RSP)) || opnd_get_disp(addr) ||
          opnd_get_base(addr) == DR_REG_NULL || opnd_get_index(addr) == DR_REG_NULL ||
          opnd_get_base(addr) == pointer || opnd_get_base(addr) == opnd_get_index(addr) ||
          (modified & activity_reg_bit(opnd_get_base(addr))))
        return 0;
      *used |= activity_reg_bit(opnd_get_base(addr));
      uint32_t desc = activity_address(addr) >> ACT_BASE;
      return INDEXED_POINTER | (desc & ~(15u << 4)) | (address_reg(pointer) << 4);
    }
  }
  return 0;
}

static uint32_t indexed_write_flow(instrlist_t *bb, int count, app_pc first_pc) {
  if (!first_pc || count < 2 || count > 48)
    return 0;
  instr_t *last = instrlist_last_app(bb);
  if (!last || !instr_is_cbr(last) || !opnd_is_pc(instr_get_target(last)))
    return 0;
  app_pc target = opnd_get_pc(instr_get_target(last));
  if ((ptr_uint_t)target > (ptr_uint_t)first_pc)
    return 0;
  unsigned modified = 0, used = 0;
  uint32_t code = 0;
  opnd_t source = opnd_create_null();
  bool stored = false;
  for (instr_t *in = instrlist_first_app(bb); in && in != last; in = instr_get_next_app(in)) {
    int op = instr_get_opcode(in);
    bool writes = instr_writes_memory(in);
    bool update = writes && counter_arithmetic(op) && !instr_get_prefix_flag(in, PREFIX_LOCK);
    if (instr_reads_memory(in)) {
      if (used)
        return 0;
      /* Memory arithmetic reads its destination. An ADD from memory
       * into a register is just a load and cannot establish a write. */
      if (update && instr_num_dsts(in) == 1)
        source = instr_get_dst(in, 0);
      else if (op == OP_mov_ld && instr_num_srcs(in) == 1)
        source = instr_get_src(in, 0);
      else if (op == OP_cmp && instr_num_srcs(in) == 2) {
        source = instr_get_src(in, 0);
        if (!opnd_is_memory_reference(source))
          source = instr_get_src(in, 1);
      } else
        return 0;
      used = address_bits(source);
      if (!used || (used & activity_reg_bit(DR_REG_RSP)) ||
          opnd_get_base(source) == DR_REG_NULL || opnd_get_base(source) == opnd_get_index(source) ||
          (opnd_get_size(source) != OPSZ_4 && opnd_get_size(source) != OPSZ_8))
        return 0;
      if (opnd_get_index(source) == DR_REG_NULL) {
        if (target != first_pc || opnd_get_disp(source))
          return 0;
        code = indexed_pointer(in, opnd_get_base(source), modified, &used);
        if (!code)
          return 0;
      } else {
        /* A self-loop may still have the previous iteration's index
         * at entry. A different block needs the current index. */
        if ((modified & activity_reg_bit(opnd_get_base(source))) ||
            (target != first_pc && (modified & used)))
          return 0;
        code = activity_address(source) >> ACT_BASE;
      }
    }
    if (writes) {
      if ((!update && op != OP_mov_st) || instr_num_dsts(in) != 1)
        return 0;
      opnd_t dst = instr_get_dst(in, 0);
      if (address_bits(dst) != activity_reg_bit(DR_REG_RSP)) {
        if (!used || stored || !opnd_same_address(source, dst) ||
            opnd_get_size(dst) != opnd_get_size(source))
          return 0;
        stored = true;
      }
    }
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      unsigned written = gpr_bit(instr_get_dst(in, i));
      if (written & used)
        return 0;
      modified |= written;
    }
  }
  return stored ? INDEXED_UPDATE | code : 0;
}

/* In the two-operand integer form DynamoRIO repeats the destination
 * as the second source. Keep the memory operand in either position,
 * but require a register on the other side. */
static bool paired_integer_op(instr_t *in) {
  int op = instr_get_opcode(in);
  return (op == OP_add || op == OP_adc || op == OP_sub || op == OP_sbb ||
          op == OP_and || op == OP_or || op == OP_xor) &&
         instr_num_dsts(in) == 1 && instr_num_srcs(in) == 2 &&
         opnd_same(instr_get_dst(in, 0), instr_get_src(in, 1));
}

/* Match each store to a preceding read of the same width and address.
 * Live pairs need both expressions at the successor. For a single
 * record, a register reused after the final store can be sampled there
 * instead. The address must still survive from the read to the store. */
static uint32_t paired_update_flow(instrlist_t *bb, int count, app_pc first_pc, instr_t **save) {
  if (!first_pc || count < 5 || count > 48)
    return 0;
  instr_t *last = instrlist_last_app(bb);
  if (!last || !instr_is_cbr(last) || !opnd_is_pc(instr_get_target(last)))
    return 0;
  opnd_t stores[2];
  instr_t *final_store = NULL;
  unsigned n = 0, matched = 0, modified = 0, lost = 0;
  for (instr_t *in = last; in; in = instr_get_prev_app(in)) {
    if (instr_get_prefix_flag(in, PREFIX_LOCK))
      return 0;
    for (int i = 0; i < instr_num_dsts(in); ++i)
      modified |= gpr_bit(instr_get_dst(in, i));
    if (instr_writes_memory(in)) {
      /* A read-modify-write is a store here. It cannot serve as its
       * own earlier read, even when it has exactly the right width. */
      if (n == 2 || instr_num_dsts(in) != 1 ||
          (!(instr_get_opcode(in) == OP_mov_st && instr_num_srcs(in) == 1) && !paired_integer_op(in)) ||
          !gpr_bit(instr_get_src(in, 0)))
        return 0;
      opnd_t dst = instr_get_dst(in, 0);
      unsigned bits = address_bits(dst);
      if (!n && (bits & modified)) {
        lost = bits & modified;
        if (!save || (lost & (lost - 1)) || opnd_get_pc(instr_get_target(last)) > first_pc ||
            opnd_get_base(dst) == opnd_get_index(dst))
          return 0;
        /* Ignore only the reuse after this store. A change found
         * earlier in the scan still invalidates a matching read. */
        final_store = in;
        modified &= ~lost;
      }
      if (!bits || (bits & (modified | activity_reg_bit(DR_REG_RSP))) ||
          opnd_get_base(dst) == DR_REG_NULL ||
          (opnd_get_size(dst) != OPSZ_4 && opnd_get_size(dst) != OPSZ_8) ||
          (n && opnd_same_address(stores[0], dst)))
        return 0;
      stores[n++] = dst;
    } else if (n && instr_num_dsts(in) == 1 && gpr_bit(instr_get_dst(in, 0)) &&
               ((instr_get_opcode(in) == OP_mov_ld && instr_num_srcs(in) == 1) || paired_integer_op(in))) {
      opnd_t src = instr_get_src(in, 0);
      unsigned bits = address_bits(src);
      if (!bits || (bits & modified))
        continue;
      for (unsigned i = 0; i < n; ++i)
        if (opnd_same_address(src, stores[i]) && opnd_get_size(src) == opnd_get_size(stores[i]))
          matched |= 1u << i;
    }
  }
  if (!n || matched != (1u << n) - 1)
    return 0;
  uint32_t code = activity_address(stores[0]) >> ACT_BASE;
  if (n == 2) {
    uint32_t first = activity_address(stores[1]) >> ACT_BASE;
    int a = opnd_get_disp(stores[1]), b = opnd_get_disp(stores[0]);
    if (lost || a) {
      /* A saved component or a nonzero first displacement requires
       * adjacent fields of the same record, in either store order. */
      int width = opnd_get_size(stores[0]) == OPSZ_4 ? 4 : 8;
      if (first != code || opnd_get_size(stores[0]) != opnd_get_size(stores[1]) ||
          !((a == 0 && b == width) || (b == 0 && a == width)))
        return 0;
    }
    if (!lost)
      return PAIRED_UPDATE | first | (code << PAIRED_SECOND);
  } else if (opnd_get_disp(stores[0]))
    return 0;
  /* Only save a component computed in this block. An ordinary single
   * update with a live address belongs to indexed_write_flow. */
  if (!(lost & modified))
    return 0;
  *save = final_store;
  return SAVED_UPDATE | code |
         (lost == activity_reg_bit(opnd_get_index(stores[0])) ? SAVED_INDEX : 0);
}

/* Both arms can use the loaded pair after a test for zero. Follow
 * two computed addresses, or a single pair of adjacent fields at
 * the existing entry address. Never read application memory here. */
static uint32_t tested_pair_flow(instrlist_t *bb, int count, uint32_t desc, instr_t **save) {
  bool entry = (desc & ACT_ADDRESS_MASK) != ACT_NO_ADDRESS;
  if (entry ? count != 4 : (count < 5 || count > 48))
    return 0;
  /* An emulated instruction may write registers in a clean call.
   * Check the whole block, including the gap between TEST and Jcc. */
  instr_t *branch = instrlist_last(bb);
  if (!branch || !instr_is_app(branch) || !instr_is_cbr(branch) ||
      !opnd_is_pc(instr_get_target(branch)))
    return 0;
  int op = instr_get_opcode(branch);
  if (op != OP_je && op != OP_jne && op != OP_je_short && op != OP_jne_short)
    return 0;
  instr_t *test = instr_get_prev(branch);
  if (!test || !instr_is_app(test) || instr_get_opcode(test) != OP_test || instr_num_srcs(test) != 2 ||
      !opnd_same(instr_get_src(test, 0), instr_get_src(test, 1)))
    return 0;
  opnd_t flag = instr_get_src(test, 0);
  if (!gpr_bit(flag))
    return 0;
  opnd_t src[2], dst[2];
  instr_t *capture = NULL;
  unsigned used = 0, computed = 0, lost = 0, n = 0;
  for (instr_t *in = instrlist_first(bb); in != test; in = instr_get_next(in)) {
    if (!in || !instr_is_app(in) || instr_writes_memory(in) || instr_get_prefix_flag(in, PREFIX_LOCK))
      return 0;
    unsigned changed = 0;
    for (int i = 0; i < instr_num_dsts(in); ++i)
      changed |= gpr_bit(instr_get_dst(in, i));
    if (changed & activity_reg_bit(DR_REG_RSP))
      return 0;
    if (instr_reads_memory(in)) {
      if (n >= 2 || instr_get_opcode(in) != OP_mov_ld || instr_num_srcs(in) != 1 ||
          instr_num_dsts(in) != 1 || !changed)
        return 0;
      opnd_t a = instr_get_src(in, 0);
      if (!entry && !n && fixed_stack_reload(a)) {
        computed |= changed;
        continue;
      }
      unsigned bits = address_bits(a);
      if (!bits || (!entry && !(bits & computed)) || (bits & (activity_reg_bit(DR_REG_RSP) | lost)) ||
          opnd_get_base(a) == DR_REG_NULL ||
          (opnd_get_size(a) != OPSZ_4 && opnd_get_size(a) != OPSZ_8))
        return 0;
      if (entry && (activity_address(a) != (desc & ACT_ADDRESS_MASK) ||
                    opnd_get_index(a) == DR_REG_NULL || (changed & bits)))
        return 0;
      if (n && ((gpr_bit(dst[0]) & (bits | changed)) || (changed & used & ~bits)))
        return 0;
      if (!n)
        capture = in;
      src[n] = a;
      dst[n++] = instr_get_dst(in, 0);
      used |= bits | changed;
      lost |= changed & bits;
    } else if (entry || (changed & used))
      return 0;
    computed |= changed;
  }
  if (n != 2 || opnd_get_size(src[0]) != opnd_get_size(src[1]) ||
      (!opnd_same(dst[0], flag) && !opnd_same(dst[1], flag)))
    return 0;
  uint32_t a = activity_address(src[0]) >> ACT_BASE;
  uint32_t b = activity_address(src[1]) >> ACT_BASE;
  int x = opnd_get_disp(src[0]), y = opnd_get_disp(src[1]);
  int width = opnd_get_size(src[0]) == OPSZ_4 ? 4 : 8;
  if (a == b ? !((x == 0 && y == width) || (y == 0 && x == width)) : x || y)
    return 0;
  uint32_t pair = a | (b << PAIRED_SECOND) | (opnd_same(dst[1], flag) ? TESTED_SECOND : 0);
  if (!lost)
    return TESTED_PAIR | pair;
  /* Both registers are still intact before the first load. The
   * other base must survive all the way to the successor. */
  reg_id_t index = opnd_get_index(src[1]);
  if (!save || a == b || index == DR_REG_NULL || opnd_get_index(src[0]) != index ||
      opnd_get_scale(src[0]) != opnd_get_scale(src[1]) ||
      opnd_get_base(src[0]) == index || opnd_get_base(src[1]) == index ||
      gpr_bit(dst[0]) != activity_reg_bit(opnd_get_base(src[0])) ||
      gpr_bit(dst[1]) != activity_reg_bit(index))
    return 0;
  *save = capture;
  return TESTED_SAVED | pair;
}

/* The result of the lookup may select one last word to read or
 * update. Return the base that must remain stable through the
 * back edge. Only the lookup, not this last access, is sampled. */
static unsigned gather_terminal(instr_t *in, unsigned derived, unsigned modified) {
  if (instr_num_dsts(in) != 1)
    return 0;
  int op = instr_get_opcode(in);
  opnd_t dst = instr_get_dst(in, 0), access;
  if (op == OP_mov_ld && instr_num_srcs(in) == 1 && gpr_bit(dst) && opnd_get_size(dst) == OPSZ_4) {
    access = instr_get_src(in, 0);
  } else if (counter_arithmetic(op) && instr_writes_memory(in)) {
    bool same = false;
    for (int i = 0; i < instr_num_srcs(in); ++i)
      same |= opnd_same(dst, instr_get_src(in, i));
    if (!same)
      return 0;
    access = dst;
  } else
    return 0;
  unsigned bits = address_bits(access);
  if (!bits || (bits & activity_reg_bit(DR_REG_RSP)) || opnd_get_size(access) != OPSZ_4 ||
      opnd_get_scale(access) != 4 || opnd_get_disp(access) ||
      !(activity_reg_bit(opnd_get_index(access)) & derived))
    return 0;
  unsigned base = activity_reg_bit(opnd_get_base(access));
  return base & modified ? 0 : base;
}

/* The table may replace each input key with its value. Recover the
 * pointer displacement from the first load to this store, including
 * an increment scheduled between them. The successor still has to
 * advance one word. */
static bool gather_rewrite(instrlist_t *bb, instr_t *first, instr_t *table, instr_t *store,
                           unsigned derived) {
  opnd_t input = instr_get_src(first, 0), lookup = instr_get_src(table, 0);
  opnd_t dst = instr_get_dst(store, 0);
  if (opnd_get_index(input) != DR_REG_NULL || opnd_get_base(input) != opnd_get_base(dst) ||
      opnd_get_size(lookup) != OPSZ_4 || opnd_get_scale(lookup) != 4 ||
      opnd_get_size(dst) != OPSZ_4 || instr_num_srcs(store) != 1)
    return false;
  opnd_t value = instr_get_src(store, 0);
  int64_t step;
  return (gpr_bit(value) & derived) && opnd_get_size(value) == OPSZ_4 &&
         loop_step(bb, store, first, opnd_get_base(input), &step) && step + opnd_get_disp(dst) == 0;
}

/* A sequential stream of indices can hide a second address whose
 * value determines another access. Require a stable table base
 * through the back edge and an exact, unmodified index at the load. */
static uint32_t gather_flow(instrlist_t *bb, app_pc pc, uint32_t desc, uint32_t word,
                            instr_t **save) {
  if (!pc || !save || !(desc & ACT_BRANCH) || (desc & 255) > 48 ||
      (word & 255) < 2 || (word & 255) > 3 || !(word & ACT_FIRST_STREAM) || (word >> 20))
    return 0;
  instr_t *branch = instrlist_last(bb);
  if (!branch || !instr_is_app(branch) || !instr_is_cbr(branch) || instr_num_dsts(branch) ||
      !opnd_is_pc(instr_get_target(branch)) || opnd_get_pc(instr_get_target(branch)) != pc)
    return 0;
  instr_t *first = NULL, *load = NULL;
  unsigned reads = 0, writes = 0, modified = 0, key = 0, base = 0, derived = 0;
  unsigned stream_base = 0, terminal = 0;
  bool dependent = false, rewrite = false;
  uint32_t address = 0;
  const unsigned stack = activity_reg_bit(DR_REG_RSP);
  for (instr_t *in = instrlist_first(bb); in && in != branch; in = instr_get_next(in)) {
    if (!instr_is_app(in) || instr_get_prefix_flag(in, PREFIX_LOCK))
      return 0;
    unsigned changed = 0;
    for (int i = 0; i < instr_num_dsts(in); ++i)
      changed |= gpr_bit(instr_get_dst(in, i));
    if (changed & (stream_base | base | terminal | stack))
      return 0;
    unsigned result = 0;
    int op = instr_get_opcode(in);
    if (instr_reads_memory(in)) {
      if (writes || terminal)
        return 0;
      if (reads == 2 && derived) {
        opnd_t table = instr_get_src(load, 0);
        if (opnd_get_size(table) == OPSZ_4 && opnd_get_scale(table) == 4)
          terminal = gather_terminal(in, derived, modified | changed);
        if (terminal) {
          ++reads;
          dependent = true;
          continue;
        }
      }
      if (op != OP_mov_ld || instr_num_srcs(in) != 1 || instr_num_dsts(in) != 1 || !changed)
        return 0;
      opnd_t src = instr_get_src(in, 0);
      unsigned bits = address_bits(src);
      if (!bits || bits & stack || opnd_get_base(src) == DR_REG_NULL || opnd_get_disp(src) != 0)
        return 0;
      reg_id_t reg = opnd_get_base(src);
      if (!reads++) {
        if (opnd_get_size(src) != OPSZ_4 || (bits & (modified | changed)) ||
            activity_address(src) != (desc & ACT_ADDRESS_MASK) || (word >> 8) != entry_stream(src, bits))
          return 0;
        /* A fixed base plus an element index can advance by the same
         * four bytes as a moving pointer. Check the actual step at
         * the successor in either case. */
        if (opnd_get_index(src) != DR_REG_NULL) {
          if (opnd_get_scale(src) != 4 || opnd_get_index(src) == reg)
            return 0;
          stream_base = activity_reg_bit(reg);
        }
        first = in;
        key = changed;
        modified |= changed;
        continue;
      }
      if (!key || activity_reg_bit(opnd_get_index(src)) != key ||
          (opnd_get_size(src) != OPSZ_4 && opnd_get_size(src) != OPSZ_8))
        return 0;
      if (!load) {
        base = activity_reg_bit(reg);
        if (base & (modified | changed))
          return 0;
        load = in;
        address = activity_address(src) >> ACT_BASE;
        result = changed;
      }
    } else if (instr_writes_memory(in)) {
      if (terminal || !load || rewrite || op != OP_mov_st || instr_num_dsts(in) != 1 || ++writes > 2)
        return 0;
      opnd_t dst = instr_get_dst(in, 0);
      unsigned bits = address_bits(dst);
      if (!bits || bits & stack)
        return 0;
      if (opnd_get_index(dst) == DR_REG_NULL) {
        if (reads != 2 || writes != 1 || !gather_rewrite(bb, first, load, in, derived))
          return 0;
        rewrite = true;
      } else
        dependent |= !!(activity_reg_bit(opnd_get_index(dst)) & derived);
    } else if ((op == OP_mov_ld || op == OP_mov_st) && instr_num_srcs(in) == 1 &&
               instr_num_dsts(in) == 1 && (gpr_bit(instr_get_src(in, 0)) & derived) &&
               changed && !durante_partial_gpr(opnd_get_reg(instr_get_dst(in, 0))))
      result = changed;
    key &= ~changed;
    derived = (derived & ~changed) | result;
    modified |= changed;
  }
  if ((!dependent && !rewrite) || reads != (word & 255))
    return 0;
  *save = load;
  return GATHER_LOOP | address;
}

static uint32_t activity_tag(void *ctx, instrlist_t *bb, int count, app_pc first_pc,
                             bool streams, uint32_t *loads) {
  return activity_tag_impl(ctx, bb, count, first_pc, streams, loads, NULL);
}

#endif
