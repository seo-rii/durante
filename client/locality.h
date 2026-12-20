/* Observe consecutive uses of a self-fed address register. The sampler
 * never reads the application's memory. Independent chains change the
 * bucket but the first chain supplies both addresses. */
#ifndef DURANTE_LOCALITY_H
#define DURANTE_LOCALITY_H

typedef struct {
  uint64_t serial_pairs, serial_far, parallel_pairs, parallel_far;
} locality_counts_t;

/* After a sampled exit, compare two complete traversals. A gap
 * includes the outer loop, any remainder loop and the next preheader.
 * Two histories keep an unrolled body and its tail independent. */
enum { CHAIN_GAP = 16, CHAIN_RECHECK = 32, CHAIN_WINDOW = 160 };
/* Each return includes a load and a latch. Two complete issue
 * windows thus fit at most CHAIN_WINDOW returns, plus one to reject. */
_Static_assert(CHAIN_WINDOW < UINT8_MAX, "visit counters must include overflow check");
typedef struct {
  app_pc pc;
  uint64_t at, fixed, checked_at;
  uint32_t flow;
  int tag;
  uint16_t guard, span;
  uint8_t repeats, visits;
  bool independent, stack_store;
} chain_history_t;

typedef struct {
  app_pc path[CHAIN_GAP];
  uint64_t start;
  uint16_t live, result, period;
  uint8_t slot, gap, first_gap, visits;
  bool middle, check, verifying;
} chain_probe_t;

enum { FIELD_CURSORS = 4 };

/* One short probe across a back edge or repeated calls. The index
 * supplying a field must come from the previous record at this site. */
typedef struct {
  app_pc pc;
  uint64_t base, index, result, paid, state[FIELD_CURSORS];
  uint32_t word;
  uint8_t count, steps, lanes;
  bool returning;
} field_probe_t;

typedef struct {
  locality_counts_t counts;
  field_probe_t fields;
  chain_history_t history[2];
  chain_probe_t probe;
  app_pc pending_pc;
  uint64_t pending_index, pending_from, pending_fixed, pending_delay;
  uint64_t next;
  uint32_t phase, pending_flow;
  int pending_tag;
  uint16_t pending_prefix, pending_phase, overlap;
  bool periodic;
  uint8_t align_steps, pending_repeats, pending_depth;
  uint8_t pending_lanes;
  bool route_paid;
  uint64_t align_target;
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
  unsigned depth;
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

/* A row pointer read followed by one indexed load. Save the result
 * register only when it survives to the next boundary. The ordinary
 * descriptor (including the actual read count) remains recoverable. */
enum { LOCALITY_LAYER = ACT_LOOKUP | (13u << ACT_DENSE_SHIFT) | 2u };
static uint32_t layered_result(instrlist_t *bb, uint32_t desc, uint32_t word) {
  unsigned code = word >> ACT_DENSE_SHIFT;
  if (code < 32 || code > 127 || word != (ACT_LOOKUP | (code << ACT_DENSE_SHIFT) | 2u) ||
      (desc & ~(ACT_ADDRESS_MASK | ACT_BRANCH | 255u)) != (ACT_TAG | (1u << ACT_INDIRECT)) ||
      (desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS || (desc & 255) >= ACT_BRANCH_WINDOW)
    return word;
  reg_id_t pointer = DR_REG_NULL, result = DR_REG_NULL;
  unsigned changed = 0;
  for (instr_t *in = instrlist_first(bb); in; in = instr_get_next(in)) {
    if (!instr_is_app(in) || instr_writes_memory(in))
      return word;
    if (instr_reads_memory(in)) {
      reg_id_t base, index;
      reg_id_t dst = scalar_load(in, &base, &index);
      if (dst == DR_REG_NULL)
        return word;
      opnd_t src = instr_get_src(in, 0);
      if (pointer == DR_REG_NULL) {
        if (opnd_get_size(src) != OPSZ_8 || activity_address(src) != (desc & ACT_ADDRESS_MASK) ||
            (address_bits(src) & (changed | activity_reg_bit(DR_REG_RSP))))
          return word;
        pointer = dst;
      } else {
        if (base != pointer || result != DR_REG_NULL || opnd_get_scale(src) < 2 ||
            index == DR_REG_NULL || index == pointer || entry_index(in, src) != code)
          return word;
        result = dst;
      }
    } else {
      for (int i = 0; i < instr_num_dsts(in); ++i) {
        unsigned bits = gpr_bit(instr_get_dst(in, i));
        if (bits & (activity_reg_bit(result) | activity_reg_bit(pointer)))
          return word;
        changed |= bits;
      }
    }
  }
  if (result == DR_REG_NULL)
    return word;
  return LOCALITY_LAYER | ((unsigned)(result - DR_REG_RAX) << ACT_BASE) | (code << ACT_INDEX);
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

/* ACT_TARGET has at most two reads. On short, otherwise plain branches
 * encode a verified guard or body in its low byte. boundary_reads restores
 * the original word for the other observations. A guard with a distant
 * target originally has word zero, so its displacement field is free. */
enum {
  LOCALITY_CHECK = 4, LOCALITY_CHECK_INDEX = 5,
  LOCALITY_CHECK_LONG = 6, LOCALITY_CHECK_BASE = 7,
  LOCALITY_TRANSFER = 16, LOCALITY_GAP_MASK = 63, LOCALITY_ROLE_SHIFT = 6,
  /* A padding prefix uses at most 14 bits. A checked chain instead
   * saves a 6-bit gap and the load role through two successors. */
  LOCALITY_CHECK_WAIT = 1u << 15, LOCALITY_CHECK_SEEN = 1u << 14,
  LOCALITY_NARROW = 1u << 22, LOCALITY_REPEAT_SHIFT = 23, LOCALITY_DEPTH = 1u << 31
};

/* Encode whole-register copies including MOV r32,r32. RSP is never a
 * participant. XOR leaves two nonzero nibbles, disjoint from ordinary
 * read counts, empty guards and the long-target escape. */
static unsigned locality_copy(instr_t *in) {
  int op = instr_get_opcode(in);
  if ((op != OP_mov_ld && op != OP_mov_st) || instr_num_srcs(in) != 1 || instr_num_dsts(in) != 1)
    return 0;
  opnd_t src = instr_get_src(in, 0), dst = instr_get_dst(in, 0);
  if ((opnd_get_size(src) != OPSZ_4 && opnd_get_size(src) != OPSZ_8) ||
      opnd_get_size(src) != opnd_get_size(dst))
    return 0;
  unsigned from = gpr_bit(src), to = gpr_bit(dst);
  if (!from || !to || ((from | to) & activity_reg_bit(DR_REG_RSP)))
    return 0;
  return ((__builtin_ctz(to) ^ STREAM_NULL) << 4) | (__builtin_ctz(from) ^ STREAM_NULL);
}

/* Exactly one read. Its address still has the entry value and the load
 * result survives to the back edge. For an independent destination, the
 * guard must copy that value into the index or the sole address register. */
static unsigned locality_load_role(instr_t *head, uint32_t desc) {
  unsigned modified = 0, role = 0;
  for (instr_t *in = head; in; in = instr_get_next(in)) {
    if (!instr_is_app(in) || instr_writes_memory(in))
      return 0;
    if (instr_reads_memory(in)) {
      reg_id_t base, index;
      reg_id_t dst = scalar_load(in, &base, &index);
      if (role || dst == DR_REG_NULL || base == index || base == DR_REG_RSP ||
          (desc & ACT_ADDRESS_MASK) != activity_address(instr_get_src(in, 0)))
        return 0;
      unsigned address = activity_reg_bit(base) | activity_reg_bit(index);
      if (!address || (modified & address))
        return 0;
      modified = address | activity_reg_bit(dst);
      if (dst == index)
        role = LOCALITY_CHECK_INDEX;
      else if (dst == base)
        role = LOCALITY_CHECK_BASE;
      else
        role = LOCALITY_TRANSFER | (dst - DR_REG_RAX);
    } else {
      if (!role && !entry_window_instruction(in))
        return 0;
      for (int i = 0; i < instr_num_dsts(in); ++i) {
        unsigned bits = gpr_bit(instr_get_dst(in, i));
        if (role && (bits & modified))
          return 0;
        if (!role)
          modified |= bits;
      }
    }
  }
  return role;
}

static uint32_t locality_checked_reads(instrlist_t *bb, uint32_t desc, uint32_t word) {
  unsigned count = desc & 255;
  if (count < 2 || count >= ACT_BRANCH_WINDOW ||
      (desc & ~(ACT_ADDRESS_MASK | 255u)) != (ACT_TAG | ACT_BRANCH))
    return word;
  uint32_t kind = word & ~ACT_ADDRESS_MASK;
  instr_t *head = instrlist_first(bb);
  if (!head || !instr_is_app(head))
    return word;
  if ((count == 2 || count == 3) && (desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS &&
      (!word || kind == ACT_TARGET)) {
    unsigned copy = count == 3 ? locality_copy(head) : 0;
    if (count == 3 && !copy)
      return word;
    instr_t *test = copy ? instr_get_next(head) : head;
    instr_t *last = instrlist_last(bb);
    if (test && last && instr_get_next(test) == last && instr_is_app(test) &&
        instr_is_app(last) && instr_is_cbr(last) &&
        (instr_get_opcode(test) == OP_cmp || instr_get_opcode(test) == OP_test) &&
        !instr_reads_memory(test) && !instr_num_dsts(test) && !instr_num_dsts(last) &&
        (instr_get_arith_flags(last, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6))
      return word ? word | (copy ? copy : LOCALITY_CHECK)
                  : ACT_TARGET | LOCALITY_CHECK_LONG | (copy << ACT_BASE);
  }
  if (kind != (ACT_TARGET | 1u) || (desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS)
    return word;
  unsigned gap = ACT_TARGET_BIAS - (word >> ACT_BASE);
  if (gap >= 2 && gap <= 45) {
    unsigned role = locality_load_role(head, desc);
    if (role)
      return (word & ~255u) | role;
  }
  return word;
}

/* A short loop can choose the address of its next record from two
 * pointer fields, either with a conditional move or in a successor.
 * Codes 14 and 15 also encode extended entry indices on a route.
 * A route has one or two reads and zero excess. The two-read node
 * requires positive excess, and the selection packs two nonzero
 * register codes. Restore the plain word before ordinary accounting. */
enum {
  LOCALITY_NODE = ACT_LOOKUP | (14u << ACT_DENSE_SHIFT),
  LOCALITY_SELECT = ACT_LOOKUP | (15u << ACT_DENSE_SHIFT)
};

/* Trace the last assignment back across intervening full-width MOVs.
 * Keep the original backwards target for ordinary boundary accounting. */
static unsigned node_selection(instr_t *first, instr_t *last, unsigned count) {
  instr_t *test = instr_get_prev(last);
  if (count > 6 || !test || !instr_is_app(test) ||
      (instr_get_opcode(test) != OP_cmp && instr_get_opcode(test) != OP_test) ||
      instr_reads_memory(test) || instr_num_dsts(test))
    return 0;
  unsigned dst = 0, src = 0;
  for (instr_t *in = instr_get_prev(test); in; in = instr_get_prev(in)) {
    unsigned copy = locality_copy(in);
    if (!copy || !instr_is_app(in) || opnd_get_size(instr_get_dst(in, 0)) != OPSZ_8)
      return 0;
    if (!dst) {
      dst = copy >> 4;
      src = copy & 15;
    } else if ((copy >> 4) == src) {
      src = copy & 15;
    }
    if (in == first)
      return count == 3 && src != dst ? (dst << 4) | src : 0;
    --count;
  }
  return 0;
}

/* A comparison may select one of two adjacent pointers by setting
 * the low byte of an otherwise zero index. Require a full pointer
 * load back into the original register and a self edge on nonzero. */
static bool indexed_choice(instr_t *first, instr_t *last, unsigned origin) {
  int op = instr_get_opcode(last);
  opnd_t target = instr_get_target(last);
  if ((op != OP_jne && op != OP_jne_short) || !opnd_is_pc(target) ||
      !instr_get_app_pc(first) || opnd_get_pc(target) != instr_get_app_pc(first) ||
      !instr_is_app(first) || !durante_clears_gpr(first))
    return false;
  instr_t *cmp = instr_get_next(first);
  instr_t *bit = cmp ? instr_get_next(cmp) : NULL;
  instr_t *test = instr_get_prev(last);
  instr_t *read = test ? instr_get_prev(test) : NULL;
  if (!bit || !read || !instr_is_app(cmp) || !instr_is_app(bit) ||
      !instr_is_app(read) || !instr_is_app(test) || instr_get_opcode(cmp) != OP_cmp ||
      instr_num_srcs(cmp) != 2 || instr_get_opcode(bit) < OP_seto ||
      instr_get_opcode(bit) > OP_setnle || instr_num_dsts(bit) != 1 ||
      instr_get_opcode(test) != OP_test || instr_num_srcs(test) != 2)
    return false;
  reg_id_t base, index;
  reg_id_t dst = scalar_load(read, &base, &index);
  if (dst != DR_REG_RAX + origin || base != dst || index == DR_REG_NULL ||
      index == base || index == DR_REG_RSP || instr_get_opcode(read) != OP_mov_ld ||
      opnd_get_scale(instr_get_src(read, 0)) != 8 || opnd_get_size(instr_get_src(read, 0)) != OPSZ_8)
    return false;
  opnd_t clear = instr_get_dst(first, 0);
  if ((opnd_get_size(clear) != OPSZ_4 && opnd_get_size(clear) != OPSZ_8) ||
      gpr_bit(clear) != activity_reg_bit(index) ||
      !opnd_same(instr_get_dst(bit, 0), opnd_create_reg(reg_resize_to_opsz(index, OPSZ_1))) ||
      !opnd_same(instr_get_src(test, 0), opnd_create_reg(base)) ||
      !opnd_same(instr_get_src(test, 1), opnd_create_reg(base)))
    return false;
  unsigned mem = opnd_is_memory_reference(instr_get_src(cmp, 0)) ? 0 : 1;
  opnd_t field = instr_get_src(cmp, mem);
  unsigned key = gpr_bit(instr_get_src(cmp, 1 - mem));
  unsigned live = activity_reg_bit(base) | activity_reg_bit(index) | activity_reg_bit(DR_REG_RSP);
  if (!key || (key & live) || !address_bits(field) || opnd_get_index(field) != DR_REG_NULL ||
      opnd_get_base(field) != base)
    return false;
  instr_t *save = instr_get_next(bit);
  if (save == read)
    return true;
  if (!save || !instr_is_app(save) || instr_get_next(save) != read ||
      instr_get_opcode(save) < OP_cmovo || instr_get_opcode(save) > OP_cmovnle ||
      instr_num_dsts(save) != 1 || !instr_num_srcs(save) ||
      !opnd_same(instr_get_src(save, 0), opnd_create_reg(base)))
    return false;
  unsigned saved = gpr_bit(instr_get_dst(save, 0));
  return saved && !(saved & live);
}

static uint32_t locality_node(instrlist_t *bb, uint32_t desc, uint32_t word) {
  unsigned count = desc & 255, loads = word & 255;
  bool latch = (word & ~ACT_ADDRESS_MASK) == ACT_TARGET;
  if (count < 4 || count >= ACT_BRANCH_WINDOW ||
      (desc & ~(ACT_ADDRESS_MASK | (127u << ACT_EXCESS) | 255u)) != (ACT_TAG | ACT_BRANCH) ||
      (!latch && (loads < 2 || loads > 4 || (word >> 8) > 15)))
    return word;
  instr_t *first = instrlist_first(bb), *last = instrlist_last(bb);
  if (!first || !last || !instr_is_app(last) || !instr_is_cbr(last) || instr_num_dsts(last))
    return word;
  if (latch) {
    if (desc != (ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | count))
      return word;
    unsigned pick = node_selection(first, last, count);
    return pick ? (word & ACT_ADDRESS_MASK) | LOCALITY_SELECT | pick : word;
  }
  unsigned origin = (word >> 8) ? (word >> 8) ^ STREAM_NULL : (desc >> ACT_BASE) & 15;
  uint32_t address = (origin << ACT_BASE) | (STREAM_NULL << ACT_INDEX);
  if (origin == STREAM_NULL)
    return word;
  if (loads == 2) {
    if (!(word >> 8) || !(desc & (127u << ACT_EXCESS)) || (desc & ACT_ADDRESS_MASK) != address ||
        (count != 6 && count != 7) || !indexed_choice(first, last, origin))
      return word;
    return LOCALITY_NODE | loads | (origin << ACT_BASE) | (origin << ACT_INDEX) | (origin << ACT_SCALE);
  }
  /* A conditional child selection via a temporary can leave the
   * same original address in both descriptors. Check the copy below. */
  bool picked = loads == 3 && (word >> 8) && (desc & ACT_ADDRESS_MASK) == address;
  if ((!picked && (desc & ACT_ADDRESS_MASK) != ((word >> 8) ? ACT_NO_ADDRESS : address)) ||
      (loads == 4 && (word >> 8)))
    return word;
  reg_id_t base = DR_REG_RAX + origin;
  unsigned out[2] = {0}, pointers = 0, reads = 0, written = 0;
  int64_t offset = 0;
  unsigned field = 0;
  bool select = false;
  for (instr_t *in = first; in && in != last; in = instr_get_next(in)) {
    if (!instr_is_app(in) || instr_writes_memory(in))
      return word;
    int op = instr_get_opcode(in);
    if (instr_is_nop(in))
      continue;
    if (in == first && locality_copy(in) && opnd_get_size(instr_get_dst(in, 0)) == OPSZ_8 &&
        opnd_get_reg(instr_get_src(in, 0)) == base) {
      base = opnd_get_reg(instr_get_dst(in, 0));
      continue;
    }
    bool conditional = op >= OP_cmovo && op <= OP_cmovnle;
    if (op != OP_mov_ld && op != OP_mov_st && op != OP_cmp && op != OP_test && !conditional)
      return word;
    if (!instr_reads_memory(in)) {
      if (!instr_num_dsts(in))
        continue;
      /* The selected child can live in a temporary while an
       * independent conditional move retains the best ancestor. */
      if (loads != 3 || !select || out[1] == origin || instr_num_dsts(in) != 1)
        return word;
      opnd_t dst = instr_get_dst(in, 0);
      unsigned bits = gpr_bit(dst);
      if (conditional && bits && instr_num_srcs(in) == 1 &&
          opnd_same(instr_get_src(in, 0), opnd_create_reg(base)) &&
          !(bits & (written | (1u << origin) | (1u << STREAM_NULL)))) {
        written |= bits;
        continue;
      }
      if (!locality_copy(in) || opnd_get_size(dst) != OPSZ_8 || bits != (1u << origin) ||
          gpr_bit(instr_get_src(in, 0)) != (1u << out[1]))
        return word;
      out[0] = out[1] = origin;
      continue;
    }
    int i = 0;
    while (i < instr_num_srcs(in) && !opnd_is_memory_reference(instr_get_src(in, i)))
      ++i;
    if (i == instr_num_srcs(in))
      return word;
    opnd_t src = instr_get_src(in, i);
    /* The query key can also reside in memory. Its address must
     * be independent of the record and every register we loaded. */
    if (loads == 4 && op == OP_cmp && instr_get_next(in) == last) {
      unsigned query = address_bits(src);
      if (!field || instr_num_srcs(in) != 2 || gpr_bit(instr_get_src(in, 1 - i)) != field ||
          opnd_get_size(src) != OPSZ_4 || !query ||
          (query & (written | activity_reg_bit(base) | (1u << origin) | activity_reg_bit(DR_REG_RSP))))
        return word;
      ++reads;
      break;
    }
    if (!opnd_is_near_base_disp(src) || opnd_is_disp_short_addr(src) ||
        opnd_get_segment(src) != DR_REG_NULL || opnd_get_index(src) != DR_REG_NULL ||
        opnd_get_base(src) != base || (written & activity_reg_bit(base)))
      return word;
    ++reads;
    if (op == OP_cmp || op == OP_test) {
      if (loads == 4)
        return word;
      continue;
    }
    if (instr_num_dsts(in) != 1)
      return word;
    unsigned dst = gpr_bit(instr_get_dst(in, 0));
    if (!dst || dst == (1u << STREAM_NULL) || (!conditional && (dst & written)))
      return word;
    written |= dst;
    if (opnd_get_size(src) != OPSZ_8) {
      if (conditional || (loads == 4 && (field || opnd_get_size(src) != OPSZ_4)))
        return word;
      field = dst;
      continue;
    }
    if (pointers == 2 || (conditional && (!pointers || out[0] != (unsigned)__builtin_ctz(dst))))
      return word;
    int64_t disp = opnd_get_disp(src);
    if (pointers && (disp == offset || disp - offset > 64 || offset - disp > 64))
      return word;
    offset = disp;
    out[pointers++] = __builtin_ctz(dst);
    select = conditional;
  }
  if (reads != loads || pointers != 2 || (select && (out[1] != origin || loads == 4)) ||
      (picked && !select))
    return word;
  return LOCALITY_NODE | loads | (origin << ACT_BASE) | (out[0] << ACT_INDEX) | (out[1] << ACT_SCALE);
}

/* Two read addresses fit alongside the conditional target. In both
 * forms, codes below 32 cannot be a scaled entry index. The ten spare
 * bits hold the second address. For a final MOV/CMP with no entry
 * address, the first address is also available at the successor when
 * the MOV did not overwrite one of its own registers. */
enum { LOCALITY_SPLIT = ACT_LOOKUP | (20u << ACT_DENSE_SHIFT),
       LOCALITY_COMPARE = ACT_LOOKUP | (24u << ACT_DENSE_SHIFT),
       LOCALITY_SPLIT_HI = 3u << ACT_DENSE_SHIFT };

static inline uint32_t pack_reads(uint32_t kind, uint32_t target, uint32_t address) {
  unsigned other = address >> ACT_BASE;
  return kind | (target & ACT_ADDRESS_MASK) | (other & 255) |
         ((other >> 8) << ACT_DENSE_SHIFT);
}

/* A compare of two values can extend an address dependency through
 * an ordered branch. Keep a plain key for equality, sign and constant
 * tests. Code six with ACT_EXIT is free between the table tags and
 * scaled indices. Preserve the exit address and the real read count. */
enum { LOCALITY_ORDER = ACT_EXIT | ACT_LOOKUP | (6u << ACT_DENSE_SHIFT) };

static uint32_t ordered_reads(instrlist_t *bb, uint32_t desc, uint32_t word) {
  if ((desc & ~(ACT_ADDRESS_MASK | (3u << ACT_INDIRECT) | 255u)) != (ACT_TAG | ACT_BRANCH) ||
      (desc & 255) < 2 || (desc & 255) >= ACT_BRANCH_WINDOW)
    return word;
  if ((desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS) {
    if ((word & ~(15u << ACT_BASE)) != (ACT_EXIT | ACT_EXACT_BASE | 1u))
      return word;
  } else if ((word & ~(ACT_ADDRESS_MASK | 255u)) != (ACT_TABLE | ACT_LOOKUP) ||
             (word & 255) < 2 || (word & 255) > (desc & 255)) {
    return word;
  }
  instr_t *last = instrlist_last(bb);
  instr_t *cmp = last ? instr_get_prev(last) : NULL;
  if (!cmp || !instr_is_app(last) || !instr_is_cbr(last) || instr_num_dsts(last) ||
      !instr_is_app(cmp) || instr_get_opcode(cmp) != OP_cmp || instr_num_srcs(cmp) != 2)
    return word;
  unsigned flags = instr_get_arith_flags(last, DR_QUERY_INCLUDE_ALL);
  unsigned sign = EFLAGS_READ_OF | EFLAGS_READ_SF;
  if (!(flags & EFLAGS_READ_CF) && (flags & sign) != sign)
    return word;
  opnd_t a = instr_get_src(cmp, 0), b = instr_get_src(cmp, 1);
  unsigned x = gpr_bit(a), y = gpr_bit(b);
  if ((x && y && x != y) || (x && address_bits(b)) || (y && address_bits(a)))
    return word | LOCALITY_ORDER;
  return word;
}

static uint32_t split_addresses(instrlist_t *bb, uint32_t *descriptor, uint32_t word) {
  uint32_t desc = *descriptor;
  if ((word & ~ACT_ADDRESS_MASK) != (ACT_TARGET | 2u) ||
      (desc & ~(ACT_ADDRESS_MASK | 255u)) != (ACT_TAG | ACT_BRANCH) ||
      (desc & 255) >= ACT_BRANCH_WINDOW)
    return word;
  if ((desc & ACT_ADDRESS_MASK) == ACT_NO_ADDRESS) {
    instr_t *last = instrlist_last(bb);
    instr_t *cmp = last ? instr_get_prev(last) : NULL;
    instr_t *load = cmp ? instr_get_prev(cmp) : NULL;
    reg_id_t base, index;
    if (!load || !instr_is_app(last) || !instr_is_cbr(last) || instr_num_dsts(last) ||
        !(instr_get_arith_flags(last, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6) ||
        !instr_is_app(cmp) || instr_get_opcode(cmp) != OP_cmp || instr_num_srcs(cmp) != 2 ||
        !instr_is_app(load) || instr_get_opcode(load) != OP_mov_ld ||
        scalar_load(load, &base, &index) == DR_REG_NULL || base == DR_REG_RSP || index == DR_REG_RSP)
      return word;
    opnd_t result = instr_get_dst(load, 0), first = instr_get_src(load, 0);
    unsigned side = opnd_same(result, instr_get_src(cmp, 0)) ? 1 : 0;
    opnd_t second = instr_get_src(cmp, side);
    unsigned bits = address_bits(second);
    if (!opnd_same(result, instr_get_src(cmp, 1 - side)) || !bits ||
        (bits & (gpr_bit(result) | (1u << STREAM_NULL))) ||
        opnd_same_address(first, second) || opnd_get_size(first) != opnd_get_size(result) ||
        opnd_get_size(second) != opnd_get_size(result))
      return word;
    if (!(address_bits(first) & gpr_bit(result)))
      *descriptor = (desc & ~ACT_ADDRESS_MASK) | activity_address(first);
    return pack_reads(LOCALITY_COMPARE, word, activity_address(second));
  }
  /* Two entry addresses on a backwards edge may also feed a
   * separate bounds check. Require both to survive from entry. */
  if ((word >> ACT_BASE) >= ACT_TARGET_BIAS)
    return word;
  unsigned seen = 0, written = 1u << STREAM_NULL, other = 0;
  for (instr_t *in = instrlist_first(bb); in; in = instr_get_next(in)) {
    if (!instr_is_app(in) || instr_writes_memory(in) || instr_is_prefetch(in))
      return word;
    if (instr_reads_memory(in)) {
      for (int j = 0; j < instr_num_srcs(in); ++j) {
        opnd_t a = instr_get_src(in, j);
        if (!opnd_is_memory_reference(a))
          continue;
        unsigned bits = address_bits(a);
        if (!bits || (bits & written))
          return word;
        unsigned code = activity_address(a);
        if (++seen == 1 && code != (desc & ACT_ADDRESS_MASK))
          return word;
        other = code;
      }
    }
    for (int j = 0; j < instr_num_dsts(in); ++j)
      written |= gpr_bit(instr_get_dst(in, j));
  }
  if (seen != 2 || other == (desc & ACT_ADDRESS_MASK))
    return word;
  return pack_reads(LOCALITY_SPLIT, word, other);
}

/* A stream of records may read the payload as well as the link.
 * Retain the entry address and a link result that survives to exit.
 * A dynamic check below must still see that result used as the next
 * index. The high nibble is distinct from FP and indexed writes. */
enum {
  FIELD_FLOW = 15u << 28, FIELD_MASK = ~0x1ffffu, FIELD_SINGLE = 1u << 16,
  FIELD_DEST = 10, FIELD_CALL = 1u << 14, FIELD_GROUP = 1u << 15
};

/* A loop can split a conditional reduction across a comparison
 * and a store. Match the register that accumulates the result, the
 * table and its natural stride. The index may advance in the store
 * block. Validate the next entry before charging a recurrence. */
enum {
  REDUCE_BIT = 1u << 17,
  REDUCE_HEAD = FIELD_FLOW | REDUCE_BIT,
  REDUCE_STORE = FIELD_FLOW | (2u << 17)
};

static unsigned reduction_field(opnd_t a, opnd_t value) {
  unsigned bits = address_bits(a);
  int scale = opnd_get_size(value) == OPSZ_4 ? 4 : opnd_get_size(value) == OPSZ_8 ? 8 : 0;
  if (!bits || !scale || opnd_get_size(a) != opnd_get_size(value) || !gpr_bit(value) ||
      (bits & gpr_bit(value)) || ((bits | gpr_bit(value)) & activity_reg_bit(DR_REG_RSP)) ||
      opnd_get_base(a) == DR_REG_NULL || opnd_get_index(a) == DR_REG_NULL ||
      opnd_get_base(a) == opnd_get_index(a) || opnd_get_scale(a) != scale || opnd_get_disp(a))
    return 0;
  return (activity_address(a) >> ACT_BASE) | (__builtin_ctz(gpr_bit(value)) << FIELD_DEST);
}

/* A selected value can flow into either load at the next visit.
 * Recover element indices from the entry registers, including one
 * addition by LEA. Keep an adjacent pair as one index plus one.
 * No application memory is read by the probe. */
enum {
  PAIR_SUM = 1u << 8, PAIR_NARROW = 1u << 9, PAIR_ADJACENT = 1u << 10,
  /* Four base bits, ten destination bits and eleven input bits.
   * Without PAIR_ADJACENT both input nibbles are independent. */
  PAIR_DEST = 4, PAIR_INPUT = 14, PAIR_FLOW = FIELD_FLOW | (1u << 27),
  PAIR_MASK = ~((1u << 25) - 1), REDUCE_GUARD = FIELD_FLOW | (3u << 17)
};

static int pair_index(instr_t *access, opnd_t a, reg_id_t base, int width) {
  unsigned bits = address_bits(a);
  if (!bits || (bits & activity_reg_bit(DR_REG_RSP)) || opnd_get_base(a) != base ||
      opnd_get_index(a) == DR_REG_NULL || opnd_get_scale(a) != width)
    return -1;
  unsigned index = address_reg(opnd_get_index(a));
  for (instr_t *in = instr_get_prev_app(access); in; in = instr_get_prev_app(in)) {
    for (int j = 0; j < instr_num_dsts(in); ++j) {
      opnd_t dst = instr_get_dst(in, j);
      unsigned write = gpr_bit(dst);
      if (!(bits & write))
        continue;
      if ((write & activity_reg_bit(base)) || (index & PAIR_SUM) ||
          instr_get_opcode(in) != OP_lea || instr_num_srcs(in) != 1 ||
          (opnd_get_size(dst) != OPSZ_8 && opnd_get_size(dst) != OPSZ_4))
        return -1;
      opnd_t src = instr_get_src(in, 0);
      unsigned used = address_bits(src);
      if (!used || (used & activity_reg_bit(DR_REG_RSP)) || opnd_get_scale(src) != 1 ||
          opnd_get_index(src) == DR_REG_NULL || opnd_get_base(src) == DR_REG_NULL ||
          opnd_get_disp(src))
        return -1;
      bits = used | activity_reg_bit(base);
      index = PAIR_SUM | address_reg(opnd_get_base(src)) | (address_reg(opnd_get_index(src)) << 4);
      if (opnd_get_size(dst) == OPSZ_4)
        index |= PAIR_NARROW;
    }
  }
  return (int)index;
}

static uint32_t pair_reduction(instr_t *first, instr_t *last) {
  instr_t *in = first;
  while (in && (instr_get_opcode(in) == OP_lea || instr_get_opcode(in) == OP_cmp ||
                instr_get_opcode(in) == OP_test)) {
    if (instr_reads_memory(in))
      return 0;
    in = instr_get_next_app(in);
  }
  opnd_t reg[2];
  reg_id_t base = DR_REG_NULL;
  unsigned inputs = 0;
  int width = 0;
  for (int i = 0; i < 2; ++i, in = instr_get_next_app(in)) {
    if (!in || instr_get_opcode(in) != OP_mov_ld || instr_num_srcs(in) != 1 ||
        instr_num_dsts(in) != 1)
      return 0;
    opnd_t a = instr_get_src(in, 0);
    reg[i] = instr_get_dst(in, 0);
    if (!address_bits(a) || !gpr_bit(reg[i]) || opnd_get_size(a) != opnd_get_size(reg[i]))
      return 0;
    if (!i) {
      base = opnd_get_base(a);
      width = opnd_get_size(a) == OPSZ_8 ? 8 : opnd_get_size(a) == OPSZ_4 ? 4 : 0;
      if (!width || base == DR_REG_NULL || opnd_get_disp(a))
        return 0;
    } else if (opnd_get_size(a) != opnd_get_size(reg[0]) || opnd_same(reg[0], reg[1]))
      return 0;
    int key = pair_index(in, a, base, width);
    if (key < 0)
      return 0;
    if (!i)
      inputs = key;
    else if (opnd_get_disp(a) == width && inputs == (unsigned)key)
      inputs |= PAIR_ADJACENT;
    else if (!opnd_get_disp(a) && !((inputs | key) & PAIR_SUM))
      inputs |= key << 4;
    else
      return 0;
  }
  instr_t *cmp = in;
  if (!cmp || instr_get_opcode(cmp) != OP_cmp || instr_num_srcs(cmp) != 2)
    return 0;
  instr_t *pick = instr_get_next_app(cmp);
  if (!pick || instr_get_opcode(pick) < OP_cmovo || instr_get_opcode(pick) > OP_cmovnle ||
      instr_num_srcs(pick) != 1 || instr_num_dsts(pick) != 1)
    return 0;
  opnd_t src = instr_get_src(pick, 0), dst = instr_get_dst(pick, 0);
  for (unsigned i = 0; i < 2; ++i)
    if (!(opnd_same(reg[i], src) || opnd_same(reg[i], dst)) ||
        !(opnd_same(reg[i], instr_get_src(cmp, 0)) || opnd_same(reg[i], instr_get_src(cmp, 1))))
      return 0;
  instr_t *out = instr_get_next_app(pick);
  if (!out || instr_get_opcode(out) != OP_mov_st || instr_num_srcs(out) != 1 ||
      instr_num_dsts(out) != 1 || !opnd_same(dst, instr_get_src(out, 0)))
    return 0;
  opnd_t a = instr_get_dst(out, 0);
  int dest = pair_index(out, a, base, width);
  if (dest < 0 || opnd_get_disp(a) || opnd_get_size(a) != opnd_get_size(dst))
    return 0;
  for (in = instr_get_next_app(out); in != last; in = instr_get_next_app(in))
    if (!in || instr_reads_memory(in) || instr_writes_memory(in) || activity_fence(instr_get_opcode(in)))
      return 0;
  return PAIR_FLOW | (inputs << PAIR_INPUT) | (dest << PAIR_DEST) | address_reg(base);
}

static uint32_t reduction_flow(instrlist_t *bb, int count, app_pc pc) {
  if (!pc || count < 3 || count >= ACT_BRANCH_WINDOW)
    return 0;
  instr_t *first = instrlist_first_app(bb), *last = instrlist_last_app(bb);
  if (!last || !instr_is_cbr(last) || !opnd_is_pc(instr_get_target(last)))
    return 0;
  app_pc target = opnd_get_pc(instr_get_target(last));
  if ((ptr_uint_t)target <= (ptr_uint_t)pc && count >= 6 && instr_get_opcode(first) != OP_mov_st)
    return pair_reduction(first, last);
  if ((ptr_uint_t)target < (ptr_uint_t)pc) {
    if (instr_get_opcode(first) != OP_mov_st || instr_num_dsts(first) != 1 ||
        instr_num_srcs(first) != 1)
      return 0;
    opnd_t a = instr_get_dst(first, 0), value = instr_get_src(first, 0);
    unsigned field = reduction_field(a, value);
    if (!field)
      return 0;
    unsigned live = gpr_bit(value) | activity_reg_bit(opnd_get_base(a));
    for (instr_t *in = instr_get_next_app(first); in != last; in = instr_get_next_app(in)) {
      if (instr_reads_memory(in) || instr_writes_memory(in))
        return 0;
      for (int j = 0; j < instr_num_dsts(in); ++j)
        if (gpr_bit(instr_get_dst(in, j)) & live)
          return 0;
    }
    return REDUCE_STORE | field;
  }
  if (target == pc)
    return 0;
  bool guard = true;
  unsigned modified = 0, field = 0, live = 0;
  for (instr_t *in = first; in != last; in = instr_get_next_app(in)) {
    if (instr_writes_memory(in))
      return 0;
    unsigned writes = 0;
    for (int j = 0; j < instr_num_dsts(in); ++j)
      writes |= gpr_bit(instr_get_dst(in, j));
    if (writes & live)
      return 0;
    int op = instr_get_opcode(in);
    guard &= !instr_reads_memory(in) && !activity_fence(op);
    if (op >= OP_cmovo && op <= OP_cmovnle) {
      instr_t *cmp = instr_get_prev_app(in);
      instr_t *load = cmp ? instr_get_prev_app(cmp) : NULL;
      if (field || !load || instr_get_opcode(load) != OP_mov_ld || !instr_reads_memory(load) ||
          instr_get_opcode(cmp) != OP_cmp || !writes || (modified & writes) ||
          instr_num_srcs(cmp) != 2 || instr_num_srcs(in) != 1 || instr_num_dsts(in) != 1)
        return 0;
      opnd_t src = instr_get_src(in, 0), dst = instr_get_dst(in, 0);
      opnd_t x = instr_get_src(cmp, 0), y = instr_get_src(cmp, 1);
      if (!opnd_same(src, instr_get_dst(load, 0)) || !gpr_bit(src) ||
          !((opnd_same(src, x) && opnd_same(dst, y)) || (opnd_same(src, y) && opnd_same(dst, x))))
        return 0;
      opnd_t a = instr_get_src(load, 0);
      field = reduction_field(a, dst);
      if (!field || (address_bits(a) & modified))
        return 0;
      live = writes | address_bits(a);
    }
    modified |= writes;
  }
  if (guard)
    return REDUCE_GUARD;
  return count >= 5 && field ? REDUCE_HEAD | field : 0;
}

/* A checked row walk may load the next index into a different GPR.
 * Keep the normal ACT_TARGET displacement for path accounting. The
 * auxiliary word identifies the expected copy and table base. Extend
 * a register-only reduction guard only in its unused low bits. */
enum {
  ROW_READ = (7u << 28) | (1u << 26), ROW_COPY = 1u << 12,
  ROW_BASE = 8, ROW_WIDTH = 12, ROW_BASE_MASK = 15u << ROW_BASE
};

static uint32_t copied_row_flow(instrlist_t *bb, uint32_t desc, uint32_t word,
                                uint32_t auxiliary) {
  if (auxiliary && auxiliary != REDUCE_GUARD)
    return auxiliary;
  if ((desc & ~255u) != (ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS))
    return auxiliary;
  unsigned n = desc & 255, kind = word & ~ACT_ADDRESS_MASK;
  bool latch = n == 4 && (!word || kind == ACT_TARGET);
  if (!latch && (auxiliary || n < 4 || n >= ACT_BRANCH_WINDOW || kind != (ACT_TARGET | 1u) ||
                 (word >> ACT_BASE) >= ACT_TARGET_BIAS))
    return auxiliary;
  instr_t *last = instrlist_last(bb), *test = last ? instr_get_prev(last) : NULL;
  if (!test || !instr_is_app(last) || !instr_is_cbr(last) || instr_num_dsts(last) ||
      !(instr_get_arith_flags(last, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6) ||
      !instr_is_app(test) || (instr_get_opcode(test) != OP_cmp && instr_get_opcode(test) != OP_test) ||
      instr_num_dsts(test) || instr_reads_memory(test) || instr_num_srcs(test) != 2)
    return auxiliary;
  instr_t *step = instr_get_prev(test);
  instr_t *first = step ? instr_get_prev(step) : NULL;
  if (!first || !instr_is_app(first) || !instr_is_app(step))
    return auxiliary;
  if (latch) {
    /* A loop counter can change independently of the copy. Preserve
     * its register so the return check can exclude the table base. */
    unsigned copy = locality_copy(first);
    if (!copy || first != instrlist_first(bb) ||
        (instr_get_opcode(step) != OP_dec && instr_get_opcode(step) != OP_inc) ||
        instr_num_dsts(step) != 1)
      return auxiliary;
    opnd_t dst = instr_get_dst(step, 0);
    unsigned counter = gpr_bit(dst);
    if (!counter || durante_partial_gpr(opnd_get_reg(dst)) ||
        (counter & (activity_reg_bit(DR_REG_RSP) | gpr_bit(instr_get_src(first, 0)) |
                    gpr_bit(instr_get_dst(first, 0)))))
      return auxiliary;
    return auxiliary | ROW_COPY | (__builtin_ctz(counter) << ROW_BASE) | copy;
  }
  /* Require a single zero-extending row index read through a full
   * width LEA. The input and table must still have their entry values. */
  reg_id_t ptr, column;
  reg_id_t out = scalar_load(step, &ptr, &column);
  if (out == DR_REG_NULL || instr_get_opcode(step) != OP_mov_ld ||
      opnd_get_size(instr_get_dst(step, 0)) != OPSZ_4 ||
      instr_get_opcode(first) != OP_lea || instr_num_srcs(first) != 1 ||
      instr_num_dsts(first) != 1 || ptr == DR_REG_NULL || ptr == DR_REG_RSP ||
      !opnd_is_reg(instr_get_dst(first, 0)) || opnd_get_reg(instr_get_dst(first, 0)) != ptr)
    return 0;
  opnd_t address = instr_get_src(first, 0), read = instr_get_src(step, 0);
  unsigned bits = address_bits(address), result = activity_reg_bit(out);
  if (!bits || !(bits & (bits - 1)) ||
      (bits & (activity_reg_bit(DR_REG_RSP) | activity_reg_bit(ptr) | result)) ||
      opnd_get_disp(address) || opnd_get_disp(read) || opnd_get_scale(address) < 4 ||
      (column != DR_REG_NULL && (column == ptr || column == DR_REG_RSP ||
        (bits & activity_reg_bit(column)) || opnd_get_scale(read) != 4)) ||
      (gpr_bit(instr_get_src(test, 0)) != result && gpr_bit(instr_get_src(test, 1)) != result))
    return 0;
  for (instr_t *in = instrlist_first(bb); in != first; in = instr_get_next(in)) {
    if (!instr_is_app(in) || instr_reads_memory(in) || instr_writes_memory(in))
      return 0;
    for (int i = 0; i < instr_num_dsts(in); ++i)
      if (gpr_bit(instr_get_dst(in, i)) & bits)
        return 0;
  }
  unsigned input = address_reg(opnd_get_index(address)), base = address_reg(opnd_get_base(address));
  unsigned copy = ((input ^ STREAM_NULL) << 4) | (address_reg(out) ^ STREAM_NULL);
  return ROW_READ | (opnd_get_scale(address) << ROW_WIDTH) | (base << ROW_BASE) | copy;
}

/* Follow a 32-bit table entry through an address calculation. The
 * low byte names the address index and carried register. The next
 * byte counts bytes from a guard to its fallthrough. A self-loop
 * instead saves its computed element index immediately before MOV. */
enum {
  FEEDBACK_LOOP = (7u << 28) | (1u << 25), FEEDBACK_LOAD = (7u << 28) | (1u << 24),
  FEEDBACK_KIND = ~0xfffffu, FEEDBACK_BASE = 16, FEEDBACK_GUARD = REDUCE_GUARD | (1u << 16)
};

/* Return the carried source of index = offset + state * scale.
 * A zero-extending identity copy can follow narrow arithmetic. */
static unsigned feedback_source(instr_t *in, unsigned index, bool narrow) {
  if (in && narrow && locality_copy(in) && opnd_get_size(instr_get_dst(in, 0)) == OPSZ_4 &&
      gpr_bit(instr_get_dst(in, 0)) == index && gpr_bit(instr_get_src(in, 0)) == index)
    in = instr_get_prev(in);
  if (!in || !instr_is_app(in) || instr_num_dsts(in) != 1)
    return 0;
  opnd_t dst = instr_get_dst(in, 0);
  if (gpr_bit(dst) != index ||
      (opnd_get_size(dst) != OPSZ_8 && !(narrow && opnd_get_size(dst) == OPSZ_4)))
    return 0;
  unsigned state = 0;
  if (instr_get_opcode(in) == OP_lea && instr_num_srcs(in) == 1) {
    opnd_t a = instr_get_src(in, 0);
    unsigned bits = address_bits(a);
    if (!bits || !(bits & (bits - 1)) || (bits & (1u << STREAM_NULL)) || opnd_get_disp(a))
      return 0;
    state = activity_reg_bit(opnd_get_index(a));
  } else if (instr_get_opcode(in) == OP_add && instr_num_srcs(in) == 2 &&
             opnd_same(dst, instr_get_src(in, 1))) {
    opnd_t other = instr_get_src(in, 0);
    if (opnd_get_size(other) == opnd_get_size(dst))
      state = gpr_bit(other);
  }
  return state & ~(index | (1u << STREAM_NULL));
}

/* Only the fallthrough from a register-only unsigned guard can supply
 * the next index. Retain its original reduction role in the high bits. */
static uint32_t feedback_guard(void *ctx, instrlist_t *bb, app_pc pc) {
  instr_t *last = instrlist_last(bb);
  if (!last || !instr_is_app(last) || !instr_is_cbr(last) ||
      !opnd_is_pc(instr_get_target(last)))
    return REDUCE_GUARD;
  int op = instr_get_opcode(last);
  if ((op != OP_jnb && op != OP_jnb_short) || !instr_get_app_pc(last))
    return REDUCE_GUARD;
  instr_t *cmp = instr_get_prev(last);
  if (!cmp || !instr_is_app(cmp) || instr_get_opcode(cmp) != OP_cmp || instr_num_srcs(cmp) != 2)
    return REDUCE_GUARD;
  opnd_t index = instr_get_src(cmp, 0);
  unsigned bit = gpr_bit(index);
  if (!bit || bit == (1u << STREAM_NULL) || opnd_get_size(index) != OPSZ_8 ||
      !gpr_bit(instr_get_src(cmp, 1)) || gpr_bit(instr_get_src(cmp, 1)) == bit)
    return REDUCE_GUARD;
  unsigned state = feedback_source(instr_get_prev(cmp), bit, false);
  if (!state)
    return REDUCE_GUARD;
  for (instr_t *in = instrlist_first(bb); in != last; in = instr_get_next(in)) {
    if (!instr_is_app(in))
      return REDUCE_GUARD;
    for (int j = 0; j < instr_num_dsts(in); ++j)
      if (gpr_bit(instr_get_dst(in, j)) & state)
        return REDUCE_GUARD;
  }
  ptr_uint_t next = (ptr_uint_t)instr_get_app_pc(last) + instr_length(ctx, last);
  ptr_uint_t gap = next - (ptr_uint_t)pc;
  if (!gap || gap > 255 || (ptr_uint_t)opnd_get_pc(instr_get_target(last)) <= next)
    return REDUCE_GUARD;
  return FEEDBACK_GUARD | (gap << 8) | (__builtin_ctz(bit) << 4) | __builtin_ctz(state);
}

static uint32_t feedback_flow(void *ctx, instrlist_t *bb, app_pc pc, uint32_t desc,
                              uint32_t reads, uint32_t prior, instr_t **save) {
  if (!pc || *save || (desc & (ACT_TAG | ACT_BRANCH)) != (ACT_TAG | ACT_BRANCH) ||
      (desc & 255) < 2 || (desc & 255) > LOCALITY_MAX_BLOCK)
    return prior;
  if (prior == REDUCE_GUARD)
    return feedback_guard(ctx, bb, pc);
  if (prior)
    return prior;
  instr_t *first = instrlist_first(bb), *last = instrlist_last(bb);
  if (!last || !instr_is_app(last) || !instr_is_cbr(last) || instr_num_dsts(last) ||
      !opnd_is_pc(instr_get_target(last)) ||
      !(instr_get_arith_flags(last, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6))
    return 0;
  ptr_uint_t back = (ptr_uint_t)pc - (ptr_uint_t)opnd_get_pc(instr_get_target(last));
  if (back > 255 || (!back && reads != 1))
    return 0;
  instr_t *load = first;
  if (!back) {
    while (load != last && !instr_reads_memory(load))
      load = instr_get_next(load);
  }
  reg_id_t base, index;
  reg_id_t result = scalar_load(load, &base, &index);
  if (result == DR_REG_NULL || instr_get_opcode(load) != OP_mov_ld ||
      opnd_get_size(instr_get_dst(load, 0)) != OPSZ_4 ||
      base == DR_REG_NULL || index == DR_REG_NULL || base == index || base == result ||
      base == DR_REG_RSP || index == DR_REG_RSP)
    return 0;
  opnd_t addr = instr_get_src(load, 0);
  if (opnd_get_disp(addr) || opnd_get_scale(addr) != 4)
    return 0;
  unsigned state = activity_reg_bit(result);
  instr_t *definition = load;
  if (!back) {
    instr_t *copy = instr_get_next(load);
    if (!locality_copy(copy) || gpr_bit(instr_get_src(copy, 0)) != state)
      return 0;
    definition = copy;
    state = gpr_bit(instr_get_dst(copy, 0));
    if (feedback_source(instr_get_prev(load), activity_reg_bit(index), true) != state)
      return 0;
  }
  unsigned stable = activity_reg_bit(base) | (1u << STREAM_NULL);
  if (state & (stable | activity_reg_bit(index)))
    return 0;
  /* A checked access may spill its result or accumulator to the
   * stack. Reject other memory traffic and any clobber of the link. */
  for (instr_t *in = first; in != last; in = instr_get_next(in)) {
    if (!instr_is_app(in) || (in != load && instr_reads_memory(in)) ||
        activity_fence(instr_get_opcode(in)))
      return 0;
    if (instr_writes_memory(in)) {
      if (!back || instr_get_opcode(in) != OP_mov_st || instr_num_dsts(in) != 1 ||
          address_bits(instr_get_dst(in, 0)) != (1u << STREAM_NULL) ||
          opnd_get_base(instr_get_dst(in, 0)) != DR_REG_RSP)
        return 0;
    }
    for (int j = 0; j < instr_num_dsts(in); ++j) {
      unsigned writes = gpr_bit(instr_get_dst(in, j));
      if ((writes & stable) || (in != definition && (writes & state)))
        return 0;
    }
  }
  if (!back)
    *save = load;
  return (back ? FEEDBACK_LOAD : FEEDBACK_LOOP) | (address_reg(base) << FEEDBACK_BASE) |
         (back << 8) | (address_reg(index) << 4) | __builtin_ctz(state);
}

/* A row can contain several records with two 32-bit fields. Retain
 * the register names of both fields until the next block selects one.
 * A stack spill instead selects one now and names its four-byte slot.
 * At the boundary the selector must still be inside this row. */
enum {
  RECORD_PAIR = 0x73000000u, RECORD_RELOAD = 0x75000000u, RECORD_SPILL = 0x76000000u,
  RECORD_DIRECT = 0x77000000u, RECORD_KIND = 0xff000000u, RECORD_COPY = REDUCE_GUARD | (1u << 15),
  RECORD_ROW = 8, RECORD_TABLE = 12, RECORD_SHIFT = 16, RECORD_AUX = 18
};

static bool record_slot(opnd_t a) {
  return address_bits(a) == (1u << STREAM_NULL) && opnd_get_base(a) == DR_REG_RSP &&
         opnd_get_index(a) == DR_REG_NULL && opnd_get_size(a) == OPSZ_4 &&
         (unsigned)opnd_get_disp(a) <= 252 && !(opnd_get_disp(a) & 3);
}

/* A register guard must copy directly to the next row. A reload
 * latch may first adjust counters. It cannot modify the stack.
 * Keep the exact fallthrough or back edge in both cases. */
static uint32_t record_latch(void *ctx, instrlist_t *bb, app_pc pc, unsigned n,
                             uint32_t prior) {
  instr_t *last = instrlist_last(bb), *test = instr_get_prev(last);
  if (!test || !instr_is_app(test) || (instr_get_opcode(test) != OP_cmp &&
      instr_get_opcode(test) != OP_test) || instr_num_dsts(test))
    return prior;
  instr_t *move = instr_get_prev(test);
  if (!move || !instr_is_app(move))
    return prior;
  ptr_uint_t target = (ptr_uint_t)opnd_get_pc(instr_get_target(last));
  if (prior == REDUCE_GUARD) {
    unsigned copy = locality_copy(move);
    if (n != 3 || move != instrlist_first(bb) || !copy || !instr_get_app_pc(last))
      return prior;
    ptr_uint_t next = (ptr_uint_t)instr_get_app_pc(last) + instr_length(ctx, last);
    ptr_uint_t gap = next - (ptr_uint_t)pc;
    if (gap && gap <= 127 && target > next)
      return RECORD_COPY | (gap << 8) | copy;
    return prior;
  }
  ptr_uint_t back = (ptr_uint_t)pc - target;
  if (!back || back > 255 || instr_get_opcode(move) != OP_mov_ld ||
      instr_num_srcs(move) != 1 || instr_num_dsts(move) != 1)
    return 0;
  for (int i = 0; i < instr_num_srcs(test); ++i) {
    opnd_t input = instr_get_src(test, i);
    if (opnd_is_memory_reference(input) && !record_slot(input) && !fixed_stack_reload(input))
      return 0;
  }
  opnd_t src = instr_get_src(move, 0), dst = instr_get_dst(move, 0);
  unsigned reg = gpr_bit(dst);
  if (!reg || reg == (1u << STREAM_NULL) || opnd_get_size(dst) != OPSZ_4 || !record_slot(src))
    return 0;
  for (instr_t *in = instrlist_first(bb); in != move; in = instr_get_next(in)) {
    if (!instr_is_app(in) || instr_reads_memory(in) || instr_writes_memory(in) ||
        activity_fence(instr_get_opcode(in)))
      return 0;
    for (int j = 0; j < instr_num_dsts(in); ++j)
      if (gpr_bit(instr_get_dst(in, j)) == (1u << STREAM_NULL))
        return 0;
  }
  return RECORD_RELOAD | (back << 16) | (opnd_get_disp(src) << 8) | __builtin_ctz(reg);
}

static unsigned record_field(instr_t *in, reg_id_t *base, reg_id_t *index) {
  if (!instr_is_app(in) || instr_get_opcode(in) != OP_mov_ld)
    return 0;
  reg_id_t reg = scalar_load(in, base, index);
  if (reg == DR_REG_NULL || opnd_get_size(instr_get_dst(in, 0)) != OPSZ_4)
    return 0;
  opnd_t addr = instr_get_src(in, 0);
  if (*base == *index || *base == DR_REG_NULL || *index == DR_REG_NULL ||
      *base == DR_REG_RSP || *index == DR_REG_RSP || opnd_get_scale(addr) != 8 ||
      (opnd_get_disp(addr) && opnd_get_disp(addr) != 4))
    return 0;
  return activity_reg_bit(reg);
}

static uint32_t record_flow(void *ctx, instrlist_t *bb, app_pc pc, uint32_t desc,
                            uint32_t word, uint32_t prior) {
  unsigned n = desc & 255;
  if ((prior && (prior != REDUCE_GUARD || n != 3)) || !pc || n < 3 || n > LOCALITY_MAX_BLOCK ||
      (desc & (ACT_TAG | ACT_BRANCH)) != (ACT_TAG | ACT_BRANCH))
    return prior;
  unsigned kind = word & ~ACT_ADDRESS_MASK;
  bool pair = n >= 5 && ((word >= 2 && word <= 5) || kind == (ACT_TARGET | 2u));
  bool latch = n <= 6 && (prior || word == 1 || word == 2 ||
                           kind == (ACT_TARGET | 1u) || kind == (ACT_TARGET | 2u));
  if (!pair && !latch)
    return prior;
  instr_t *last = instrlist_last(bb);
  if (!last || !instr_is_app(last) || !instr_is_cbr(last) || instr_num_dsts(last) ||
      !opnd_is_pc(instr_get_target(last)))
    return prior;
  if (latch) {
    uint32_t mark = record_latch(ctx, bb, pc, n, prior);
    if (mark || !pair)
      return mark;
  }
  /* Locate an adjacent pair in either field order. Neither a fixed
   * stack operand nor a byte comparison can supply an address link. */
  instr_t *first = instrlist_first(bb), *a = first;
  reg_id_t ptr = DR_REG_NULL, col = DR_REG_NULL;
  unsigned x = 0;
  for (; a != last; a = instr_get_next(a))
    if ((x = record_field(a, &ptr, &col)))
      break;
  if (!x || (x & (activity_reg_bit(ptr) | activity_reg_bit(col))))
    return 0;
  instr_t *b = instr_get_next(a);
  reg_id_t other, index;
  unsigned y = record_field(b, &other, &index);
  if (!y || y == x || other != ptr || index != col || y == activity_reg_bit(col) ||
      opnd_get_disp(instr_get_src(a, 0)) == opnd_get_disp(instr_get_src(b, 0)))
    return 0;
  unsigned row = activity_reg_bit(ptr), selector = activity_reg_bit(col);
  unsigned shift = 0, table = 0, written = 1u << STREAM_NULL;
  for (instr_t *in = first; in != a; in = instr_get_next(in)) {
    int op = instr_get_opcode(in);
    if (!instr_is_app(in) || activity_fence(op) || instr_writes_memory(in))
      return 0;
    if (instr_reads_memory(in)) {
      bool known = false;
      for (int j = 0; j < instr_num_srcs(in); ++j) {
        opnd_t src = instr_get_src(in, j);
        if (!opnd_is_memory_reference(src))
          continue;
        if (known || (!fixed_stack_reload(src) && !(op == OP_cmp && opnd_get_size(src) == OPSZ_1)))
          return 0;
        known = true;
      }
      if (!known)
        return 0;
    }
    for (int j = 0; j < instr_num_dsts(in); ++j) {
      opnd_t dst = instr_get_dst(in, j);
      unsigned reg = gpr_bit(dst);
      if (reg & (table | (1u << STREAM_NULL)))
        return 0;
      if (reg == row) {
        if (opnd_get_size(dst) != OPSZ_8 || instr_num_srcs(in) != 2 ||
            !opnd_same(dst, instr_get_src(in, 1)))
          return 0;
        opnd_t src = instr_get_src(in, 0);
        if (op == OP_shl && !shift && opnd_is_immed_int(src)) {
          shift = opnd_get_immed_int(src);
          if (shift < 3 || shift > 6)
            return 0;
        } else if (op == OP_add && shift && !table) {
          table = gpr_bit(src);
          if (!table || (table & (written | selector | x | y)))
            return 0;
        } else
          return 0;
      }
      written |= reg;
    }
  }
  if (!table)
    return 0;
  unsigned payload = (address_reg(ptr) << RECORD_ROW) | (__builtin_ctz(table) << RECORD_TABLE) |
                     ((shift - 3) << RECORD_SHIFT) | (address_reg(col) << 4);
  unsigned fields = x | y, spill = 0;
  for (instr_t *in = instr_get_next(b); in != last; in = instr_get_next(in)) {
    int op = instr_get_opcode(in);
    if (!instr_is_app(in) || activity_fence(op) || instr_get_prefix_flag(in, PREFIX_LOCK))
      return 0;
    if (instr_writes_memory(in)) {
      if (spill || instr_num_dsts(in) != 1 || !instr_num_srcs(in))
        return 0;
      opnd_t dst = instr_get_dst(in, 0);
      if ((op == OP_dec || op == OP_inc) && fixed_stack_reload(dst))
        continue;
      unsigned source = gpr_bit(instr_get_src(in, 0));
      if (op != OP_mov_st || !record_slot(dst) || !(source & fields))
        return 0;
      spill = RECORD_SPILL | ((opnd_get_disp(dst) / 4) << RECORD_AUX) | __builtin_ctz(source);
    } else if (instr_reads_memory(in)) {
      return 0;
    }
    for (int j = 0; j < instr_num_dsts(in); ++j)
      if (gpr_bit(instr_get_dst(in, j)) & (table | fields | selector | (1u << STREAM_NULL)))
        return 0;
  }
  if (spill)
    return payload | spill;
  /* A self-edge cannot lead to a copy preceding this block. Leave
   * an in-place state update to the direct loop check. */
  if (opnd_get_pc(instr_get_target(last)) == pc)
    return 0;
  return payload | RECORD_PAIR | __builtin_ctz(x) | (__builtin_ctz(y) << RECORD_AUX);
}

/* Two 32-bit fields can use separate table bases or share a record.
 * Track a stable base, a shifted entry row, and one bounded column.
 * The column id names its defining instruction. An empty expression
 * is unknown, including any unmodelled write to part of a register. */
typedef struct {
  uint16_t base, row;
  byte shift, column, scale, limit;
} table_term_t;

static table_term_t table_join(table_term_t a, table_term_t b, unsigned scale) {
  if (!(a.base | a.row | a.column) || !(b.base | b.row | b.column) ||
      (a.base && b.base) || (a.row && b.row) || (a.column && b.column) ||
      (scale != 1 && (b.base || b.row)) || !scale || scale * b.scale > 64)
    return (table_term_t){0};
  return (table_term_t){a.base | b.base, a.row | b.row, a.shift | b.shift,
                        a.column | b.column, a.scale | (scale * b.scale), a.limit | b.limit};
}

static table_term_t table_address(opnd_t a, const table_term_t reg[16]) {
  if (!address_bits(a) || opnd_get_base(a) == DR_REG_NULL || opnd_get_index(a) == DR_REG_NULL)
    return (table_term_t){0};
  return table_join(reg[address_reg(opnd_get_base(a))], reg[address_reg(opnd_get_index(a))],
                    opnd_get_scale(a));
}

static table_term_t table_step(instr_t *in, unsigned id, const table_term_t reg[16]) {
  table_term_t unknown = {0};
  if (instr_num_dsts(in) != 1 || !instr_num_srcs(in))
    return unknown;
  opnd_t dst = instr_get_dst(in, 0), src = instr_get_src(in, 0);
  unsigned bit = gpr_bit(dst), source = gpr_bit(src);
  bool wide = opnd_get_size(dst) == OPSZ_8;
  if (!bit || (!wide && opnd_get_size(dst) != OPSZ_4))
    return unknown;
  int op = instr_get_opcode(in);
  if (locality_copy(in)) {
    table_term_t v = reg[__builtin_ctz(source)];
    if (!wide) {
      /* A 32-bit copy may carry a row number but never a table pointer. */
      if (v.shift || (v.base && (v.row || v.column)))
        return unknown;
      v.row |= v.base;
      v.base = 0;
    }
    return v;
  }
  if (wide && op == OP_lea && address_bits(src) && !opnd_get_disp(src))
    return table_address(src, reg);
  if (instr_num_srcs(in) != 2 || !opnd_same(dst, instr_get_src(in, 1)))
    return unknown;
  table_term_t v = reg[__builtin_ctz(bit)];
  if (wide && op == OP_add && source)
    return table_join(v, reg[__builtin_ctz(source)], 1);
  if (!opnd_is_immed_int(src))
    return unknown;
  ptr_uint_t amount = opnd_get_immed_int(src);
  unsigned bits = wide ? 64 : 32;
  if (op == OP_shr && amount < bits && bits - amount <= 4)
    return (table_term_t){.column = id, .scale = 1, .limit = (1u << (bits - amount)) - 1};
  if (op == OP_and && amount && amount < 16)
    return (table_term_t){.column = id, .scale = 1, .limit = amount};
  if (op != OP_shl || amount > 6 || v.shift)
    return unknown;
  /* Even a narrow shift preserves a column bounded by 15 * 64. */
  if (v.column && !v.base && !v.row && (v.scale << amount) <= 64) {
    v.scale <<= amount;
    return v;
  }
  if (wide && !v.column && amount >= 3 && (!!v.base != !!v.row))
    return (table_term_t){.row = v.base | v.row, .shift = amount};
  return unknown;
}

/* The two reads must use the same row and bounded column. Follow
 * either result through whole-register copies to that row at exit.
 * A fixed spill cannot stand in for the register. */
static uint32_t table_loop(instrlist_t *bb, app_pc pc, uint32_t desc, uint32_t word) {
  unsigned n = desc & 255;
  if (n < 5 || n > LOCALITY_MAX_BLOCK || !pc ||
      (desc & ~(255u | (127u << ACT_EXCESS))) != (ACT_TAG | ACT_NO_ADDRESS | ACT_BRANCH) ||
      (word != 2 && (word & ~ACT_ADDRESS_MASK) != (ACT_TARGET | 2u) &&
       (word & ~ACT_ADDRESS_MASK) != (ACT_COMPUTE | 2u)))
    return 0;
  instr_t *last = instrlist_last(bb);
  if (!last || !instr_is_app(last) || !instr_is_cbr(last) || instr_num_dsts(last) ||
      !opnd_is_pc(instr_get_target(last)) ||
      !(instr_get_arith_flags(last, DR_QUERY_INCLUDE_ALL) & EFLAGS_READ_6))
    return 0;
  ptr_uint_t back = (ptr_uint_t)pc - (ptr_uint_t)opnd_get_pc(instr_get_target(last));
  if (back > 60)
    return 0;
  table_term_t reg[16] = {0}, fields[2] = {0};
  byte carries[16] = {0};
  for (unsigned i = 0; i < 16; ++i)
    if (i != STREAM_NULL)
      reg[i].base = 1u << i;
  unsigned count = 0, written = 0, id = 0, offset[2] = {0};
  for (instr_t *in = instrlist_first(bb); in != last; in = instr_get_next(in)) {
    int op = instr_get_opcode(in);
    if (!instr_is_app(in) || activity_fence(op) || instr_get_prefix_flag(in, PREFIX_LOCK))
      return 0;
    ++id;
    unsigned carry = 0;
    if (instr_reads_memory(in)) {
      reg_id_t base, index;
      if (count == 2 || op != OP_mov_ld || scalar_load(in, &base, &index) == DR_REG_NULL ||
          opnd_get_size(instr_get_dst(in, 0)) != OPSZ_4)
        return 0;
      opnd_t src = instr_get_src(in, 0);
      table_term_t a = table_address(src, reg);
      unsigned displacement = opnd_get_disp(src);
      if (!a.base || !a.row || (a.row & (a.row - 1)) || !a.shift || !a.column || a.scale < 4 ||
          (displacement && displacement != 4) ||
          a.scale * a.limit + displacement + 4 > (1u << a.shift))
        return 0;
      fields[count] = a;
      offset[count] = displacement;
      carry = ++count;
    } else if (instr_writes_memory(in)) {
      if (count != 2 || op != OP_mov_st || instr_num_dsts(in) != 1 ||
          !fixed_stack_reload(instr_get_dst(in, 0)))
        return 0;
    } else if (locality_copy(in)) {
      carry = carries[__builtin_ctz(gpr_bit(instr_get_src(in, 0)))];
    }
    table_term_t next = table_step(in, id, reg);
    for (int j = 0; j < instr_num_dsts(in); ++j) {
      unsigned bit = gpr_bit(instr_get_dst(in, j));
      if (!bit)
        continue;
      if (bit == (1u << STREAM_NULL))
        return 0;
      written |= bit;
      reg[__builtin_ctz(bit)] = next;
      carries[__builtin_ctz(bit)] = carry;
    }
  }
  if (count != 2)
    return 0;
  table_term_t a = fields[0], b = fields[1];
  if (a.row != b.row || a.shift != b.shift || a.column != b.column || a.scale != b.scale ||
      ((a.base | b.base) & written))
    return 0;
  if (a.base == b.base ? a.scale < 8 || offset[0] == offset[1] : offset[0] || offset[1])
    return 0;
  unsigned row = __builtin_ctz(a.row), selected = carries[row];
  if (!selected)
    return 0;
  return RECORD_DIRECT | (row << RECORD_ROW) | (__builtin_ctz(fields[selected - 1].base) << RECORD_TABLE) |
         ((a.shift - 3u) << RECORD_SHIFT) | (back << RECORD_AUX);
}

/* A binary table can use a signed link. The sign branch either
 * returns to the next read or exits to a leaf. Keep exact branch
 * distances and track registers preserved across the range checks. */
enum {
  TREE_READ = 0x79000000u, TREE_LATCH = 0x7a000000u,
  TREE_GUARD = 0x7b000000u, TREE_LOOP = 0x7c000000u
};

/* Find the definition of the row pointer at the only load. It may
 * use a scratch register, leaving the original row free to hold the
 * selector. In that case we need a bound before the load overwrites
 * the selector. Otherwise check its full value on the successor. */
static uint32_t tree_link(instrlist_t *bb, instr_t *test) {
  instr_t *load = instr_get_prev(test);
  while (load && !instr_reads_memory(load))
    load = instr_get_prev(load);
  if (!load || !instr_is_app(load))
    return 0;
  reg_id_t base, column;
  reg_id_t row = scalar_load(load, &base, &column);
  if (row == DR_REG_NULL || base == DR_REG_NULL || column == DR_REG_NULL ||
      base == DR_REG_RSP || column == DR_REG_RSP || base == column)
    return 0;
  int op = instr_get_opcode(load);
  opnd_t src = instr_get_src(load, 0), dst = instr_get_dst(load, 0);
  opnd_t check = instr_get_src(test, 0);
  unsigned result = activity_reg_bit(row), pointer = activity_reg_bit(base);
  if (opnd_get_size(src) != OPSZ_4 || opnd_get_scale(src) != 4 || opnd_get_disp(src) ||
      !((op == OP_movsxd && opnd_get_size(dst) == OPSZ_8) ||
        (op == OP_mov_ld && opnd_get_size(dst) == OPSZ_4)) ||
      !opnd_same(check, instr_get_src(test, 1)) || gpr_bit(check) != result ||
      (opnd_get_size(check) != OPSZ_4 && !opnd_same(check, dst)))
    return 0;
  if (column == row) {
    instr_t *mask = instr_get_prev(load);
    if (!mask || instr_get_opcode(mask) != OP_and || instr_num_srcs(mask) != 2 ||
        instr_num_dsts(mask) != 1 || !opnd_is_immed_int(instr_get_src(mask, 0)) ||
        opnd_get_immed_int(instr_get_src(mask, 0)) != 1)
      return 0;
    opnd_t reg = instr_get_dst(mask, 0);
    if (gpr_bit(reg) != result || !opnd_same(reg, instr_get_src(mask, 1)) ||
        (opnd_get_size(reg) != OPSZ_4 && opnd_get_size(reg) != OPSZ_8))
      return 0;
  }

  unsigned written = 1u << STREAM_NULL, table = 0;
  bool scaled = false, loaded = false;
  for (instr_t *in = instrlist_first(bb); in != test; in = instr_get_next(in)) {
    int code = instr_get_opcode(in);
    if (!instr_is_app(in) || instr_is_cti(in) || activity_fence(code) || instr_writes_memory(in) ||
        instr_get_prefix_flag(in, PREFIX_LOCK) || (in != load && instr_reads_memory(in)))
      return 0;
    unsigned writes = 0;
    for (int j = 0; j < instr_num_dsts(in); ++j)
      writes |= gpr_bit(instr_get_dst(in, j));
    if (writes & (1u << STREAM_NULL))
      return 0;
    written |= writes;
    if (in == load) {
      if (!scaled || !table)
        return 0;
      loaded = true;
    } else if (loaded) {
      if (writes & (result | activity_reg_bit(column)))
        return 0;
    } else if (writes & pointer) {
      if (instr_num_dsts(in) != 1 || opnd_get_size(instr_get_dst(in, 0)) != OPSZ_8)
        return 0;
      if (!scaled && code == OP_lea && instr_num_srcs(in) == 1) {
        opnd_t addr = instr_get_src(in, 0);
        if (!address_bits(addr) || opnd_get_index(addr) != row || opnd_get_scale(addr) != 8 ||
            opnd_get_disp(addr))
          return 0;
        table = activity_reg_bit(opnd_get_base(addr));
        scaled = true;
      } else if (scaled && !table && code == OP_add && instr_num_srcs(in) == 2 &&
                 opnd_same(instr_get_dst(in, 0), instr_get_src(in, 1))) {
        table = gpr_bit(instr_get_src(in, 0));
        if (!table)
          return 0;
      } else
        return 0;
    } else if (!scaled && (writes & result))
      return 0;
  }
  if (!table || (table & (written | activity_reg_bit(column))))
    return 0;
  return (__builtin_ctz(table) << RECORD_TABLE) | (address_reg(row) << RECORD_ROW) |
         (address_reg(column) << 4);
}

static uint32_t tree_flow(void *ctx, instrlist_t *bb, app_pc pc, uint32_t desc, uint32_t word) {
  unsigned n = desc & 255;
  if (!pc || n < 2 || n > LOCALITY_MAX_BLOCK || (word & 255) > 1 ||
      (desc & ~(255u | ACT_ADDRESS_MASK | (127u << ACT_EXCESS))) != (ACT_TAG | ACT_BRANCH))
    return 0;
  instr_t *last = instrlist_last(bb);
  if (!last || !instr_is_app(last) || !instr_is_cbr(last) || instr_num_dsts(last) ||
      !opnd_is_pc(instr_get_target(last)) || !instr_get_app_pc(last))
    return 0;
  int op = instr_get_opcode(last);
  bool loop = op == OP_jns || op == OP_jns_short;
  bool read = loop || op == OP_js || op == OP_js_short;
  bool latch = op == OP_jb || op == OP_jb_short;
  if (!read && !latch && op != OP_jnb && op != OP_jnb_short)
    return 0;
  instr_t *test = instr_get_prev(last);
  if (!test || !instr_is_app(test) || instr_get_opcode(test) != (read ? OP_test : OP_cmp) ||
      instr_num_srcs(test) != 2 || !gpr_bit(instr_get_src(test, 0)) || !gpr_bit(instr_get_src(test, 1)))
    return 0;
  ptr_uint_t target = (ptr_uint_t)opnd_get_pc(instr_get_target(last));
  ptr_uint_t next = (ptr_uint_t)instr_get_app_pc(last) + instr_length(ctx, last);
  ptr_uint_t distance = loop || latch ? (ptr_uint_t)pc - target : next - (ptr_uint_t)pc;
  if ((word & 255) != !latch || (loop ? distance > 127 : !distance || distance > 255 ||
      (!latch && target <= next)))
    return 0;

  unsigned bits = distance << 16;
  if (read) {
    unsigned link = tree_link(bb, test);
    return link ? (loop ? TREE_LOOP : TREE_READ) | bits | link : 0;
  }
  unsigned written = 0;
  bool input = false, spill = false;
  for (instr_t *in = instrlist_first(bb); in != test; in = instr_get_next(in)) {
    int code = instr_get_opcode(in);
    if (!instr_is_app(in) || instr_is_cti(in) || activity_fence(code) || instr_get_prefix_flag(in, PREFIX_LOCK))
      return 0;
    if (instr_reads_memory(in)) {
      reg_id_t base, index;
      if (latch || input || scalar_load(in, &base, &index) == DR_REG_NULL ||
          opnd_get_size(instr_get_src(in, 0)) != OPSZ_1)
        return 0;
      input = true;
    }
    if (instr_writes_memory(in)) {
      if (latch || spill || code != OP_mov_st || instr_num_dsts(in) != 1 ||
          !fixed_stack_reload(instr_get_dst(in, 0)))
        return 0;
      spill = true;
    }
    for (int j = 0; j < instr_num_dsts(in); ++j)
      written |= gpr_bit(instr_get_dst(in, j));
  }
  if ((written & (1u << STREAM_NULL)) || (!latch && !input))
    return 0;
  return (latch ? TREE_LATCH : TREE_GUARD) | bits | written;
}

static bool field_address(opnd_t a, unsigned modified) {
  unsigned bits = address_bits(a);
  return bits && !(bits & (modified | activity_reg_bit(DR_REG_RSP))) &&
         opnd_get_base(a) != DR_REG_NULL && opnd_get_index(a) != DR_REG_NULL &&
         opnd_get_base(a) != opnd_get_index(a) && opnd_get_scale(a) == 8;
}

static bool field_word(opnd_t src) {
  return opnd_get_size(src) == OPSZ_4 && (opnd_get_disp(src) == 0 || opnd_get_disp(src) == 4);
}

/* Follow a leaf that advances a cursor in memory. Save the input
 * before the LEA and the link before the store, since either register
 * can be reused before the return. Require the same cursor field. */
static uint32_t cursor_fields(instrlist_t *bb, instr_t *last, instr_t **address,
                              instr_t **store) {
  instr_t *first = instrlist_first_app(bb);
  reg_id_t state, x;
  reg_id_t index = scalar_load(first, &state, &x);
  if (index == DR_REG_NULL || state == DR_REG_NULL || state == DR_REG_RSP ||
      state == index || x != DR_REG_NULL || opnd_get_size(instr_get_src(first, 0)) != OPSZ_4)
    return 0;
  instr_t *lea = instr_get_next_app(first);
  if (!lea || instr_get_opcode(lea) != OP_lea || instr_num_dsts(lea) != 1 ||
      !gpr_bit(instr_get_dst(lea, 0)) || opnd_get_size(instr_get_dst(lea, 0)) != OPSZ_8)
    return 0;
  opnd_t a = instr_get_src(lea, 0);
  reg_id_t ptr = opnd_get_reg(instr_get_dst(lea, 0));
  if (!field_address(a, 0) || opnd_get_index(a) != index || opnd_get_disp(a) ||
      opnd_get_base(a) == state || ptr == state || ptr == DR_REG_RSP)
    return 0;
  unsigned fields = 0, links = 0;
  for (instr_t *in = instr_get_next_app(lea); in && in != last; in = instr_get_next_app(in)) {
    if (instr_writes_memory(in)) {
      if (fields != 3 || instr_get_opcode(in) != OP_mov_st ||
          instr_num_srcs(in) != 1 || instr_num_dsts(in) != 1 ||
          !(gpr_bit(instr_get_src(in, 0)) & links) ||
          !opnd_same(instr_get_dst(in, 0), instr_get_src(first, 0)))
        return 0;
      *address = lea;
      *store = in;
      return FIELD_FLOW | FIELD_CALL | (activity_address(a) >> ACT_BASE) |
             (address_reg(state) << FIELD_DEST);
    }
    unsigned writes = 0;
    for (int i = 0; i < instr_num_dsts(in); ++i)
      writes |= gpr_bit(instr_get_dst(in, i));
    if (writes & activity_reg_bit(state))
      return 0;
    links &= ~writes;
    if (instr_reads_memory(in)) {
      for (int i = 0; i < instr_num_srcs(in); ++i) {
        opnd_t src = instr_get_src(in, i);
        if (!opnd_is_memory_reference(src))
          continue;
        if (!address_bits(src) || opnd_get_index(src) != DR_REG_NULL)
          return 0;
        if (opnd_get_base(src) == state)
          continue;
        if (ptr == DR_REG_NULL || opnd_get_base(src) != ptr || !field_word(src))
          return 0;
        unsigned bit = 1u << (opnd_get_disp(src) / 4);
        if (fields & bit)
          return 0;
        fields |= bit;
        reg_id_t b;
        links |= activity_reg_bit(scalar_load(in, &b, &x));
      }
    }
    if (writes & activity_reg_bit(ptr))
      ptr = DR_REG_NULL;
  }
  return 0;
}

static uint32_t field_flow(instrlist_t *bb, int count, app_pc pc, instr_t **address,
                           instr_t **store) {
  if (!pc || count < 3 || count > LOCALITY_MAX_BLOCK)
    return 0;
  instr_t *last = instrlist_last_app(bb);
  if (last && instr_is_return(last))
    return cursor_fields(bb, last, address, store);
  if (!last || !instr_is_cbr(last) || !opnd_is_pc(instr_get_target(last)))
    return 0;
  unsigned modified = 0, live = 0, seen[2] = {0, 0};
  bool stack_write = false;
  reg_id_t base = DR_REG_NULL, ptr = DR_REG_NULL;
  opnd_t split = opnd_create_null();
  uint32_t candidate[16];
  for (instr_t *in = instrlist_first_app(bb); in && in != last; in = instr_get_next_app(in)) {
    unsigned writes = 0;
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      opnd_t dst = instr_get_dst(in, i);
      if (opnd_is_memory_reference(dst)) {
        if (!address_bits(dst) || opnd_get_base(dst) != DR_REG_RSP ||
            (modified & activity_reg_bit(DR_REG_RSP)))
          return 0;
        stack_write = true;
      }
      writes |= gpr_bit(dst);
    }
    live &= ~writes;
    if (instr_reads_memory(in)) {
      for (int i = 0; i < instr_num_srcs(in); ++i) {
        opnd_t src = instr_get_src(in, i);
        if (!opnd_is_memory_reference(src))
          continue;
        /* A fixed stack sentinel can control exit without supplying
         * either the address or the link. Exclude a stack spill. */
        if (!stack_write && instr_get_opcode(in) == OP_cmp && instr_get_next_app(in) == last &&
            !(modified & activity_reg_bit(DR_REG_RSP)) && address_bits(src) == activity_reg_bit(DR_REG_RSP) &&
            opnd_get_base(src) == DR_REG_RSP && opnd_get_index(src) == DR_REG_NULL)
          continue;
        if (!address_bits(src) || !field_word(src))
          return 0;
        opnd_t addr = src;
        if (ptr != DR_REG_NULL && opnd_get_base(src) == ptr && opnd_get_index(src) == DR_REG_NULL)
          addr = split;
        else if (!field_address(src, modified))
          return 0;
        if (base != DR_REG_NULL && base != opnd_get_base(addr))
          return 0;
        base = opnd_get_base(addr);
        unsigned off = opnd_get_disp(src) / 4;
        unsigned lane = activity_reg_bit(opnd_get_index(addr));
        if (seen[off] & lane)
          return 0;
        seen[off] |= lane;
        reg_id_t b, x;
        reg_id_t dst = scalar_load(in, &b, &x);
        if (dst != DR_REG_NULL) {
          candidate[address_reg(dst)] = (activity_address(addr) >> ACT_BASE) |
                                        (address_reg(dst) << FIELD_DEST);
          live |= activity_reg_bit(dst);
        }
      }
    }
    if (writes & activity_reg_bit(ptr))
      ptr = DR_REG_NULL;
    if (instr_get_opcode(in) == OP_lea && writes &&
        opnd_get_size(instr_get_dst(in, 0)) == OPSZ_8) {
      opnd_t a = instr_get_src(in, 0);
      if (field_address(a, modified) && !opnd_get_disp(a)) {
        split = a;
        ptr = opnd_get_reg(instr_get_dst(in, 0));
      }
    }
    modified |= writes;
  }
  unsigned pairs = seen[0] & seen[1];
  if (!live || (modified & activity_reg_bit(base)))
    return 0;
  if (!pairs) {
    /* A path cache can read only the parent link. The exit test
     * must compare this very load. Verify the next index at run
     * time, including alternating sites in an unrolled walk. */
    if (seen[1] || !seen[0] || (seen[0] & (seen[0] - 1)) || (live & (live - 1)))
      return 0;
    instr_t *test = instr_get_prev_app(last);
    if (!test || instr_get_opcode(test) != OP_cmp)
      return 0;
    unsigned dst = __builtin_ctz(live);
    uint32_t link = candidate[dst];
    if (opnd_get_pc(instr_get_target(last)) == pc && dst != ((link >> 4) & 15))
      return 0;
    for (int i = 0; i < instr_num_srcs(test); ++i) {
      opnd_t src = instr_get_src(test, i);
      if (gpr_bit(src) == live && (opnd_get_size(src) == OPSZ_4 || opnd_get_size(src) == OPSZ_8))
        return FIELD_FLOW | FIELD_SINGLE | link;
    }
    return 0;
  }
  if ((ptr_uint_t)opnd_get_pc(instr_get_target(last)) > (ptr_uint_t)pc)
    return 0;
  /* Prefer a self-fed index. Across a guard there may be a copy
   * or a spill. In that case verify the value on re-entry. */
  uint32_t copied = 0;
  uint32_t mode = FIELD_FLOW | ((pairs & (pairs - 1)) ? FIELD_GROUP : 0);
  for (unsigned i = 0; i < 16; ++i) {
    if (!(live & (1u << i)))
      continue;
    unsigned idx = (candidate[i] >> 4) & 15;
    if (!(pairs & (1u << idx)))
      continue;
    if (i == idx)
      return mode | candidate[i];
    copied = mode | candidate[i];
  }
  return opnd_get_pc(instr_get_target(last)) != pc ? copied : 0;
}

/* Only scale the first-hop delay if every memory operation after the
 * entry prefix is an identical load. A second address expression or an
 * independent chain keeps the ordinary first-hop observation alone. */
static unsigned uniform_loads(instr_t *first) {
  unsigned n = 0;
  for (instr_t *in = first; in; in = instr_get_next(in)) {
    if (instr_writes_memory(in))
      return 0;
    if (!instr_reads_memory(in))
      continue;
    if (!instr_same(first, in))
      return 0;
    ++n;
  }
  return n;
}

/* Each independent register must carry the same number of identical
 * loads. The interleaving order does not determine the critical path.
 * Only called after direct_chains excluded other writes to a lane or
 * its fixed address components. */
static unsigned parallel_depth(instr_t *first) {
  instr_t *lanes[16] = { NULL };
  unsigned depths[16] = { 0 };
  for (instr_t *in = first; in; in = instr_get_next(in)) {
    if (instr_writes_memory(in))
      return 0;
    if (!instr_reads_memory(in))
      continue;
    reg_id_t other, reg = chain_load(in, &other);
    if (reg == DR_REG_NULL || other == DR_REG_RSP)
      return 0;
    unsigned i = reg - DR_REG_RAX;
    if (lanes[i] && !instr_same(lanes[i], in))
      return 0;
    lanes[i] = in;
    ++depths[i];
  }
  unsigned depth = 0;
  for (unsigned i = 0; i < 16; ++i) {
    if (!depths[i])
      continue;
    if (depth && depth != depths[i])
      return 0;
    depth = depths[i];
  }
  return depth;
}

/* Follow a carried address across a short gap. Summarize changes as
 * a conservative relation between input and output registers. Registers
 * depending only on their former value pass through. Merge the remaining
 * outputs so ambiguous dependencies can veto overlap but never prove it.
 * The RSP bit stands for all memory. The stack pointer itself must remain
 * unchanged. No guest addresses or data are dereferenced. */
static uint32_t locality_flow(instrlist_t *bb, int count) {
  if (count < 1 || count > LOCALITY_MAX_BLOCK)
    return UINT32_MAX;
  /* These terminators always invalidate the register flow below.
   * Avoid decoding every operand in a prefix we would discard. */
  instr_t *last = instrlist_last(bb);
  if (!last || !instr_is_app(last))
    return UINT32_MAX;
  switch (instr_get_opcode(last)) {
  case OP_call: case OP_call_ind: case OP_ret: case OP_syscall:
    return UINT32_MAX;
  }
  unsigned deps[16], changed = 0;
  bool stack_only = true;
  for (unsigned i = 0; i < 16; ++i)
    deps[i] = 1u << i;
  const unsigned memory = 1u << STREAM_NULL;
  for (instr_t *in = instrlist_first(bb); in; in = instr_get_next(in)) {
    if (!instr_is_app(in))
      return UINT32_MAX;
    int op = instr_get_opcode(in);
    if ((instr_is_cbr(in) || instr_is_ubr(in)) && !instr_num_dsts(in))
      continue;
    if (op == OP_cmp || op == OP_test || instr_is_nop(in))
      continue;
    switch (op) {
    case OP_mov_ld: case OP_mov_st: case OP_mov_imm:
    case OP_movzx: case OP_movsx: case OP_movsxd: case OP_lea:
    case OP_add: case OP_sub: case OP_inc: case OP_dec:
    case OP_and: case OP_or: case OP_xor: case OP_not: case OP_neg:
    case OP_shl: case OP_shr: case OP_sar:
    case OP_mul: case OP_imul: case OP_div: case OP_idiv:
      break;
    default:
      return UINT32_MAX;
    }
    unsigned before = 0;
    for (int i = 0; i < instr_num_srcs(in); ++i) {
      opnd_t src = instr_get_src(in, i);
      unsigned reg = gpr_bit(src);
      if (reg) {
        before |= reg & ~memory;
      } else if (opnd_is_memory_reference(src)) {
        unsigned address = address_bits(src);
        if (!address)
          return UINT32_MAX;
        before |= (address & ~memory) | (op == OP_lea ? 0 : memory);
        if (op != OP_lea)
          stack_only = false;
      } else if (!opnd_is_immed_int(src)) {
        return UINT32_MAX;
      }
    }
    if ((op == OP_xor || op == OP_sub) && instr_num_srcs(in) == 2 &&
        opnd_same(instr_get_src(in, 0), instr_get_src(in, 1)))
      before = 0;
    unsigned source = 0;
    for (; before; before &= before - 1)
      source |= deps[__builtin_ctz(before)];
    for (int i = 0; i < instr_num_dsts(in); ++i) {
      opnd_t dst = instr_get_dst(in, i);
      unsigned reg = gpr_bit(dst);
      if (reg && reg != memory) {
        unsigned id = __builtin_ctz(reg);
        if (opnd_get_size(dst) == OPSZ_4 || opnd_get_size(dst) == OPSZ_8)
          deps[id] = source;
        else
          deps[id] |= source;
        changed |= reg;
      } else if (opnd_is_memory_reference(dst)) {
        unsigned addr = address_bits(dst);
        if (!addr)
          return UINT32_MAX;
        if (opnd_get_base(dst) != DR_REG_RSP || opnd_get_index(dst) != DR_REG_NULL)
          stack_only = false;
        for (addr &= ~memory; addr; addr &= addr - 1)
          source |= deps[__builtin_ctz(addr)];
        deps[STREAM_NULL] |= source;
        changed |= memory;
      } else {
        return UINT32_MAX;
      }
    }
  }
  unsigned inputs = 0, outputs = 0;
  for (; changed; changed &= changed - 1) {
    unsigned id = __builtin_ctz(changed);
    if (deps[id] != (1u << id)) {
      inputs |= deps[id];
      outputs |= 1u << id;
    }
  }
  /* A store normally preserves an unknown part of memory. Reserve
   * the write-only code for fixed offsets from the unchanged RSP.
   * It still propagates through every subsequent reload. */
  if (stack_only && (outputs & memory))
    inputs &= ~memory;
  return (inputs << 16) | outputs;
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
  bool narrow = false;
  if (!sampled) {
    unsigned copy = locality_copy(head);
    if (copy && (copy >> 4) == (copy & 15) && opnd_get_size(instr_get_dst(head, 0)) == OPSZ_4) {
      /* A zero-extension at the head can only change the initial
       * sample. Every subsequent load writes at least the low word.
       * Require a single chain with a 32-bit result. */
      sampled = direct_chains(instr_get_next(head), site);
      if (sampled && !site->parallel && gpr_bit(instr_get_dst(head, 0)) == activity_reg_bit(site->reg) &&
          opnd_get_size(instr_get_dst(sampled, 0)) == OPSZ_4)
        narrow = true;
      else
        sampled = NULL;
    }
  }
  if (!sampled)
    sampled = transferred_chain(bb, site);
  if (!sampled)
    return false;
  /* Keep the first chain's registers even if its stack base excludes
   * the address from activity. The distance still needs its index. */
  site->activity = (activity_tag(ctx, bb, count, instr_get_app_pc(first), false, &site->loads) & LOCALITY_OPS) |
                   activity_address(instr_get_src(sampled, 0));
  if (narrow)
    site->loads |= LOCALITY_NARROW;
  site->depth = 0;
  if (!site->stack_address && (site->second || site->parallel)) {
    if (site->parallel)
      site->depth = parallel_depth(sampled);
    else
      site->loads |= uniform_loads(sampled) << LOCALITY_REPEAT_SHIFT;
  }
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
