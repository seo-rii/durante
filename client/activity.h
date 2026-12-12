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

/* The read count occupies a separate word and also covers long blocks.
 * Count app instructions with at least one read, including implicit reads,
 * once each. Prefetch hints affect the address proxy but add no read cost. */
static uint32_t activity_tag(void *ctx, instrlist_t *bb, int count, app_pc first_pc,
                             uint32_t *loads) {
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
