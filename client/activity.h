#ifndef DURANTE_ACTIVITY_H
#define DURANTE_ACTIVITY_H

/* Ordinary entry counts are positive. The smaller negative magnitudes
 * belong to self-fed load chains (top two bits 11). A short block can
 * carry a static description in the existing immediate (top bits 10). */
enum {
  ACT_BRANCH = 1u << 8, ACT_DIV = 9, ACT_INDIRECT = 11, ACT_EXCESS = 13,
  ACT_BASE = 20, ACT_INDEX = 24, ACT_SCALE = 28, ACT_TAG = 0x80000000u,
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

static uint32_t activity_address(opnd_t a) {
  int scale = opnd_get_scale(a);
  unsigned shift = scale == 8 ? 3 : scale == 4 ? 2 : scale == 2 ? 1 : 0;
  return (address_reg(opnd_get_base(a)) << ACT_BASE) |
         (address_reg(opnd_get_index(a)) << ACT_INDEX) | (shift << ACT_SCALE);
}

/* For a loop with a direct back edge, keep two distinct base/index
 * expressions for the next iteration. Differences cancel the displacement.
 * Track full GPR copies back to their values at block entry, preserving
 * 32-bit truncation. Exclude RSP and unknown definitions. Each field
 * uses four bits for the GPR and one bit for zero extension. */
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

static unsigned stream_operands(instrlist_t *bb, unsigned modified) {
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
     * register write or any other definition invalidates the whole origin. */
    unsigned from = STREAM_UNKNOWN;
    int op = instr_get_opcode(in);
    if ((op == OP_mov_ld || op == OP_mov_st) && instr_num_srcs(in) == 1 &&
        instr_num_dsts(in) == 1) {
      opnd_t src = instr_get_src(in, 0);
      if (gpr_bit(src) && !durante_partial_gpr(opnd_get_reg(src))) {
        reg_id_t parent = reg_resize_to_opsz(opnd_get_reg(src), OPSZ_8);
        from = stream_operand(parent, origins);
        if (from != STREAM_UNKNOWN && opnd_get_size(src) == OPSZ_4)
          from |= STREAM_NARROW;
      }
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

/* The low byte of a short block's read word holds the number of reads.
 * Two 12-bit stream descriptors fit above it. Longer blocks use all 32
 * bits for the count.
 * Count app instructions with at least one read, including implicit reads,
 * once each. Prefetch hints affect the address proxy but add no read cost. */
static uint32_t activity_tag(void *ctx, instrlist_t *bb, int count, app_pc first_pc,
                             bool streams, uint32_t *loads) {
  *loads = 0;
  if (!first_pc || count <= 0)
    return (uint32_t)count;
  /* Each address must still have its block-entry value. Also count
   * intra-block uses of a memory instruction's result as an address. */
  unsigned divs = 0, indirect = 0, modified = 0, loaded = 0;
  bool partial = false;
  uint32_t address = ACT_NO_ADDRESS;
  instr_t *last = instrlist_last_app(bb);
  bool conditional = last && instr_is_cbr(last);
  for (instr_t *in = instrlist_first(bb); in; in = instr_get_next(in)) {
    if (!instr_is_app(in)) {
      /* An emulation region can redefine registers in a clean call.
       * Never sample an address across one. */
      modified = UINT32_MAX;
      loaded = 0;
      continue;
    }
    bool reads = instr_reads_memory(in);
    *loads += reads && !instr_is_prefetch(in);
    if (count > 255)
      continue;
    int op = instr_get_opcode(in);
    divs += op == OP_div || op == OP_idiv;
    if (reads) {
      for (int j = 0; j < instr_num_srcs(in); ++j) {
        opnd_t a = instr_get_src(in, j);
        if (!opnd_is_near_base_disp(a) || opnd_is_disp_short_addr(a) ||
            opnd_get_segment(a) != DR_REG_NULL)
          continue;
        reg_id_t b = opnd_get_base(a), x = opnd_get_index(a);
        if ((b != DR_REG_NULL && (b < DR_REG_RAX || b > DR_REG_R15)) ||
            (x != DR_REG_NULL && (x < DR_REG_RAX || x > DR_REG_R15)))
          continue;
        unsigned bits = activity_reg_bit(b) | activity_reg_bit(x);
        indirect += (loaded & bits) != 0;
        if (address == ACT_NO_ADDRESS && bits && !(bits & modified) &&
            b != DR_REG_RSP && x != DR_REG_RSP)
          address = activity_address(a);
      }
    }
    for (int j = 0; j < instr_num_dsts(in); ++j) {
      opnd_t dst = instr_get_dst(in, j);
      unsigned bit = gpr_bit(dst);
      if (!bit)
        continue;
      bool narrow = durante_partial_gpr(opnd_get_reg(dst));
      partial |= narrow;
      modified |= bit;
      /* A full register copy can carry a load to the next address.
       * Query the source before replacing the destination, including
       * when they alias. Other register-only writes end the chain. */
      bool from_load = reads;
      if (!reads && loaded && !narrow && (op == OP_mov_ld || op == OP_mov_st) &&
          instr_num_srcs(in) == 1)
        from_load = (loaded & gpr_bit(instr_get_src(in, 0))) != 0;
      loaded = (loaded & ~bit) | (from_load ? bit : 0);
    }
  }
  if (count > 255 || (!conditional && !divs && !indirect && address == ACT_NO_ADDRESS))
    return (uint32_t)count;
  uint32_t excess = 0;
  if (conditional && opnd_is_pc(instr_get_target(last)) &&
      opnd_get_pc(instr_get_target(last)) == first_pc) {
    /* Meta instructions can change register values invisibly. Chains
     * already account for their own motion in the locality counters. */
    if (streams && modified && modified != UINT32_MAX)
      *loads |= stream_operands(bb, modified) << 8;
    /* The four-wide proxy also limits overlap to four integer divides
     * in flight. Use all divides before capping their reported count.
     * Both bounds below are in sixteenths of a cycle. */
    uint32_t issue = (uint32_t)count * 4;
    uint32_t divider = divs * INTEGER_DIVIDE_CYCLES * 4;
    durante_gpr_bytes_t bytes[DR_REG_R15 - DR_REG_RAX + 1] = {0};
    uint32_t value = durante_self_loop_bound_x16(ctx, bb, divider > issue ? divider : issue,
                                                 true, partial ? bytes : NULL);
    if (value != UINT32_MAX)
      excess = (value - issue) / 4;
  }
  return ACT_TAG | (unsigned)count | (conditional ? ACT_BRANCH : 0) |
         ((divs > 3 ? 3 : divs) << ACT_DIV) | ((indirect > 3 ? 3 : indirect) << ACT_INDIRECT) |
         ((excess > 127 ? 127 : excess) << ACT_EXCESS) | address;
}

#endif
