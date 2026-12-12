/* Sparse observations of loop-carried scalar loads on the ordinary counter.
 * Only the slow entry takes a sample. No instruction fetches target data.
 * A pair compares the first chain at two consecutive entries of the same
 * self-loop. A second independent chain changes the bucket, not the address.
 */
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
  int scale;
  bool parallel;
} locality_site_t;

/* Only register-width addresses. A chain load must leave a full address
 * register (32-bit writes zero extend), and use that very register again as
 * the base or scaled index. Any other address component must stay invariant. */
static reg_id_t chain_load(instr_t *in, reg_id_t *other, int *scale) {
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
  *scale = index == reg ? opnd_get_scale(src) : 1;
  return reg;
}

enum { LOCALITY_MAX_BLOCK = 32, LOCALITY_TAG_RADIX = 64 };

/* Require the first instruction to be the sampled load. Distinct self-fed
 * destinations with no other definitions witness independent recurrences.
 * Repeated loads through one register (an unrolled chain) still count as one. */
static bool locality_site(instrlist_t *bb, int count, locality_site_t *site) {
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

  unsigned chains = 0, modified = 0, invariant = 0;
  for (instr_t *in = first; in; in = instr_get_next_app(in)) {
    reg_id_t other;
    int scale;
    reg_id_t reg = chain_load(in, &other, &scale);
    if (in == first) {
      if (reg == DR_REG_NULL)
        return false;
      site->reg = reg;
      site->scale = scale;
    }
    if (reg != DR_REG_NULL) {
      chains |= 1u << (reg - DR_REG_RAX);
      if (other != DR_REG_NULL)
        invariant |= 1u << (other - DR_REG_RAX);
    } else {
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
  if ((chains & modified) || ((chains | modified) & invariant))
    return false;
  site->parallel = (chains & (chains - 1)) != 0;
  return true;
}

/* The ordinary count is positive. Reserve negative slow-path immediates
 * for these short blocks. The low six bits of the magnitude encode
 * scale (1/2/4/8), use of the existing RCX spill and the parallel bucket. */
static int locality_tag(int count, const locality_site_t *site) {
  return -(count * LOCALITY_TAG_RADIX + site->scale * 4 +
           (site->reg == DR_REG_RCX ? 2 : 0) + site->parallel);
}

#endif
