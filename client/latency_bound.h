/* Static per-basic-block latency bound, version 1. Include dr_api.h and
 * drmgr.h first.
 *
 * Each block gets one constant, in sixteenths of a cycle, computed from its
 * instructions alone; the counter charges it at block entry, exactly like the
 * instruction count. It is a deliberately generic machine model, not a
 * prediction for any real processor:
 *
 *   - latency: integer multiply 3 cycles, integer divide 20, scalar FP
 *     divide and square root 14, listed FP add/subtract/multiply/convert and
 *     any other instruction DynamoRIO classifies as floating point 4, all
 *     others 1;
 *   - a memory source is ready 4 cycles after its address registers, so an
 *     independent load issues early while pointer chasing accumulates;
 *   - only register and flag dependencies are tracked; memory
 *     dependencies, ports, caches, branch prediction and the front end are not.
 *
 * bound = max(issue, recurrence), where issue = instructions / 4 (a 4-wide
 * machine) and recurrence is the steady-state growth of the critical path per
 * iteration of a block whose final conditional branch targets its own start
 * (measured between the 4th and 8th of eight back-to-back passes). Other
 * blocks have no recurrence. An emulation region (for example a virtualized
 * CPUID) counts as one instruction and contributes its single application
 * placeholder, which has latency 1 and no operands.
 *
 * Applications can still change their own counters, so this is diagnostic
 * input to a time model like the instruction count, never a trusted bound. */
#ifndef DURANTE_LATENCY_BOUND_H
#define DURANTE_LATENCY_BOUND_H

#include <stdint.h>

#define DURANTE_LATENCY_BOUND_VERSION 1
#define DURANTE_LATENCY_SLOTS 1024
#define DURANTE_LATENCY_FLAGS_SLOT (DURANTE_LATENCY_SLOTS - 1)
enum { ACT_DIVIDE_CYCLES = 10, ACT_DIVIDE_INTERVAL = 5 };

/* Nominal cycles for the ordinary activity sampler. The interval
 * limits independent operations on a shared divide/square-root unit.
 * Packed and scalar instructions with the same element precision
 * share the same model. No lane count enters the dependency chain. */
typedef struct {
  unsigned latency, interval;
} durante_fp_cost_t;

static inline durante_fp_cost_t durante_fp_unit(int op) {
  switch (op) {
  case OP_divss: case OP_divps: case OP_vdivss: case OP_vdivps:
    return (durante_fp_cost_t){10, 4};
  case OP_divsd: case OP_divpd: case OP_vdivsd: case OP_vdivpd:
    return (durante_fp_cost_t){13, 5};
  case OP_sqrtss: case OP_sqrtps: case OP_vsqrtss: case OP_vsqrtps:
    return (durante_fp_cost_t){14, 5};
  case OP_sqrtsd: case OP_sqrtpd: case OP_vsqrtsd: case OP_vsqrtpd:
    return (durante_fp_cost_t){20, 9};
  case OP_addss: case OP_addsd: case OP_addps: case OP_addpd:
  case OP_subss: case OP_subsd: case OP_subps: case OP_subpd:
  case OP_mulss: case OP_mulsd: case OP_mulps: case OP_mulpd:
  case OP_vaddss: case OP_vaddsd: case OP_vaddps: case OP_vaddpd:
  case OP_vsubss: case OP_vsubsd: case OP_vsubps: case OP_vsubpd:
  case OP_vmulss: case OP_vmulsd: case OP_vmulps: case OP_vmulpd:
    return (durante_fp_cost_t){3, 0};
  default:
    return (durante_fp_cost_t){0, 0};
  }
}

static inline int durante_latency_cycles(instr_t *ins, bool activity) {
  int op = instr_get_opcode(ins);
  if (activity) {
    unsigned latency = durante_fp_unit(op).latency;
    if (latency)
      return (int)latency;
  }
  switch (op) {
  case OP_imul:
  case OP_mul:
  case OP_mulx:
    return 3;
  case OP_div:
  case OP_idiv:
    return activity ? ACT_DIVIDE_CYCLES : 20;
  case OP_divsd:
  case OP_divss:
  case OP_sqrtsd:
  case OP_sqrtss:
    return 14;
  case OP_addsd: case OP_subsd: case OP_mulsd: case OP_addss: case OP_subss:
  case OP_mulss: case OP_addpd: case OP_subpd: case OP_mulpd: case OP_addps:
  case OP_subps: case OP_mulps: case OP_cvtsi2sd: case OP_cvtsd2si:
  case OP_cvttsd2si: case OP_cvtsi2ss:
    return 4;
  default:
    return instr_is_floating(ins) ? 4 : 1;
  }
}

/* General-purpose subregisters share their full register's slot. */
static inline int durante_latency_slot(reg_id_t reg) {
  if (reg == DR_REG_NULL)
    return -1;
  if (reg_is_gpr(reg))
    reg = reg_to_pointer_sized(reg);
  return reg < DURANTE_LATENCY_FLAGS_SLOT ? (int)reg : -1;
}

/* When a self-loop contains partial GPR writes, track bits 0..7 and
 * 8..15 separately. The ordinary slot then holds the remaining bits.
 * DynamoRIO groups the 16-bit ids from AX to R15W, followed by the
 * byte ids from AL to DIL. Only AH..BH denote the second byte. */
typedef struct {
  uint32_t low, high;
} durante_gpr_bytes_t;

static inline bool durante_partial_gpr(reg_id_t reg) {
  return reg >= DR_REG_AX && reg <= DR_REG_DIL;
}

static inline bool durante_high_byte(reg_id_t reg) {
  return reg >= DR_REG_AH && reg <= DR_REG_BH;
}

static inline uint32_t durante_latency_read(reg_id_t reg, const uint32_t *ready,
                                            const durante_gpr_bytes_t *bytes) {
  int s = durante_latency_slot(reg);
  if (s < 0)
    return 0;
  if (!bytes || s < DR_REG_RAX || s > DR_REG_R15)
    return ready[s];
  const durante_gpr_bytes_t *pair = &bytes[s - DR_REG_RAX];
  if (reg >= DR_REG_AL && reg <= DR_REG_DIL)
    return durante_high_byte(reg) ? pair->high : pair->low;
  uint32_t word = pair->low > pair->high ? pair->low : pair->high;
  return durante_partial_gpr(reg) || word > ready[s] ? word : ready[s];
}

static inline uint32_t durante_latency_start(instr_t *ins, const uint32_t *ready,
                                             const durante_gpr_bytes_t *bytes) {
  uint32_t start = 0;
  int op = instr_get_opcode(ins);
  for (int i = 0; i < instr_num_srcs(ins); ++i) {
    opnd_t o = instr_get_src(ins, i);
    bool memory = opnd_is_memory_reference(o);
    uint32_t address = 0;
    for (int r = 0; r < opnd_num_regs_used(o); ++r) {
      uint32_t value = durante_latency_read(opnd_get_reg_used(o, r), ready, bytes);
      if (memory) {
        if (value > address)
          address = value;
      } else if (value > start) {
        start = value;
      }
    }
    if (memory && op != OP_nop_modrm) {
      /* LEA consumes its address registers. A load also waits for data. */
      uint32_t source_ready = op == OP_lea ? address : address + 4;
      if (source_ready > start)
        start = source_ready;
    }
  }
  /* A store cannot issue before its address registers are ready. */
  for (int i = 0; i < instr_num_dsts(ins); ++i) {
    opnd_t o = instr_get_dst(ins, i);
    if (!opnd_is_memory_reference(o))
      continue;
    for (int r = 0; r < opnd_num_regs_used(o); ++r) {
      uint32_t value = durante_latency_read(opnd_get_reg_used(o, r), ready, bytes);
      if (value > start)
        start = value;
    }
  }
  return start;
}

/* A self XOR or SUB defines the written bits independently of
 * their old contents. An 8- or 16-bit write preserves the other bits.
 * Apply this only to ordinary activity. The separate version-1 latency
 * counter retains its original dependency rules. */
static inline bool durante_clears_gpr(instr_t *ins) {
  int op = instr_get_opcode(ins);
  if ((op != OP_xor && op != OP_sub) || instr_num_srcs(ins) != 2 || instr_num_dsts(ins) != 1)
    return false;
  opnd_t a = instr_get_src(ins, 0), b = instr_get_src(ins, 1);
  return opnd_is_reg(a) && opnd_is_reg(b) && reg_is_gpr(opnd_get_reg(a)) &&
         opnd_get_reg(a) == opnd_get_reg(b);
}

/* Equal vector inputs yield a constant for these bitwise and integer
 * operations. Exclude merged lanes and floating-point arithmetic.
 * The separate version-1 counter stays unchanged. */
static inline bool durante_clears_vector(instr_t *ins) {
  switch (instr_get_opcode(ins)) {
  case OP_pxor: case OP_xorps: case OP_xorpd: case OP_vpxor:
  case OP_vxorps: case OP_vxorpd: case OP_vpxord: case OP_vpxorq:
  case OP_pandn: case OP_vpandn: case OP_vpandnd: case OP_vpandnq:
  case OP_andnps: case OP_andnpd: case OP_vandnps: case OP_vandnpd:
  case OP_psubb: case OP_psubw: case OP_psubd: case OP_psubq:
  case OP_vpsubb: case OP_vpsubw: case OP_vpsubd: case OP_vpsubq:
  case OP_psubsb: case OP_psubsw: case OP_psubusb: case OP_psubusw:
  case OP_vpsubsb: case OP_vpsubsw: case OP_vpsubusb: case OP_vpsubusw:
  case OP_pcmpeqb: case OP_pcmpeqw: case OP_pcmpeqd: case OP_pcmpeqq:
  case OP_vpcmpeqb: case OP_vpcmpeqw: case OP_vpcmpeqd: case OP_vpcmpeqq:
  case OP_pcmpgtb: case OP_pcmpgtw: case OP_pcmpgtd: case OP_pcmpgtq:
  case OP_vpcmpgtb: case OP_vpcmpgtw: case OP_vpcmpgtd: case OP_vpcmpgtq:
    return instr_num_srcs(ins) == 2 && opnd_is_reg(instr_get_src(ins, 0)) &&
           opnd_same(instr_get_src(ins, 0), instr_get_src(ins, 1));
  default:
    return false;
  }
}

/* A full-width copy can be eliminated during register renaming. A
 * base-only LEA with no displacement also copies the value. Partial
 * writes and moves to the same architectural register do not qualify. */
static inline bool durante_register_copy(instr_t *ins) {
  int op = instr_get_opcode(ins);
  if ((op != OP_mov_ld && op != OP_mov_st && op != OP_lea) ||
      instr_num_srcs(ins) != 1 || instr_num_dsts(ins) != 1)
    return false;
  opnd_t dst = instr_get_dst(ins, 0), src = instr_get_src(ins, 0);
  if (op == OP_lea)
    return opnd_is_reg(dst) && reg_is_gpr(opnd_get_reg(dst)) &&
           (opnd_get_size(dst) == OPSZ_4 || opnd_get_size(dst) == OPSZ_8) &&
           opnd_is_near_base_disp(src) && !opnd_is_disp_short_addr(src) && !opnd_get_disp(src) &&
           opnd_get_index(src) == DR_REG_NULL && opnd_get_base(src) >= DR_REG_RAX &&
           opnd_get_base(src) <= DR_REG_R15 &&
           !reg_overlap(opnd_get_reg(dst), opnd_get_base(src));
  return opnd_is_reg(dst) && opnd_is_reg(src) && reg_is_gpr(opnd_get_reg(dst)) &&
         reg_is_gpr(opnd_get_reg(src)) && opnd_get_reg(dst) != opnd_get_reg(src) &&
         (opnd_get_size(dst) == OPSZ_4 || opnd_get_size(dst) == OPSZ_8) &&
         opnd_get_size(dst) == opnd_get_size(src);
}

/* SBB r,r is zero or all ones according to CF. The old GPR
 * value cancels, but the status flags must still be ready. */
static inline bool durante_carry_mask(instr_t *ins) {
  if (instr_get_opcode(ins) != OP_sbb || instr_num_srcs(ins) != 2 || instr_num_dsts(ins) != 1)
    return false;
  opnd_t a = instr_get_src(ins, 0);
  return opnd_is_reg(a) && reg_is_gpr(opnd_get_reg(a)) && opnd_same(a, instr_get_src(ins, 1));
}

/* Persistent ready times carry across passes. A renamed copy still
 * waits for its source and consumes space in the issue bound. */
static inline uint32_t durante_latency_pass(instrlist_t *bb, uint32_t *ready, bool activity,
                                            unsigned rename, durante_gpr_bytes_t *bytes) {
  uint32_t finish = 0;
  for (instr_t *ins = instrlist_first_app(bb); ins; ins = instr_get_next_app(ins)) {
    uint flags = instr_get_eflags(ins, DR_QUERY_DEFAULT);
    bool clear = activity && (durante_clears_gpr(ins) || durante_clears_vector(ins) ||
                              durante_carry_mask(ins));
    uint32_t start = clear ? 0 : durante_latency_start(ins, ready, bytes);
    /* DR exposes the selected source of CMOV. The other input is
     * the old destination, possibly carried from an earlier iteration. */
    int op = instr_get_opcode(ins);
    if (activity && op >= OP_cmovo && op <= OP_cmovnle) {
      opnd_t dst = instr_get_dst(ins, 0);
      uint32_t old = durante_latency_read(opnd_get_reg(dst), ready, bytes);
      if (old > start)
        start = old;
    }
    if ((flags & EFLAGS_READ_ALL) && ready[DURANTE_LATENCY_FLAGS_SLOT] > start)
      start = ready[DURANTE_LATENCY_FLAGS_SLOT];
    uint32_t done = start;
    if (rename && durante_register_copy(ins))
      --rename;
    else
      done += (uint32_t)durante_latency_cycles(ins, activity);
    for (int i = 0; i < instr_num_dsts(ins); ++i) {
      opnd_t o = instr_get_dst(ins, i);
      if (opnd_is_reg(o)) {
        reg_id_t reg = opnd_get_reg(o);
        int s = durante_latency_slot(reg);
        if (s < 0)
          continue;
        if (bytes && s >= DR_REG_RAX && s <= DR_REG_R15) {
          durante_gpr_bytes_t *pair = &bytes[s - DR_REG_RAX];
          if (reg >= DR_REG_AL && reg <= DR_REG_DIL) {
            if (durante_high_byte(reg))
              pair->high = done;
            else
              pair->low = done;
            continue;
          }
          pair->low = pair->high = done;
          if (durante_partial_gpr(reg))
            continue;
        }
        ready[s] = done;
      }
    }
    if (flags & EFLAGS_WRITE_ALL)
      ready[DURANTE_LATENCY_FLAGS_SLOT] = done;
    if (done > finish)
      finish = done;
  }
  return finish;
}

/* Both counters recognize a direct self-loop before calling this helper.
 * The optional full bound requires a real DynamoRIO tag. The plain counter
 * has already resolved its application PC. */
static inline uint32_t durante_self_loop_bound_x16(void *drcontext, instrlist_t *bb,
                                                   uint32_t issue, bool activity,
                                                   durante_gpr_bytes_t *bytes) {
  uint32_t *ready = dr_thread_alloc(drcontext, sizeof(uint32_t) * DURANTE_LATENCY_SLOTS);
  if (!ready)
    return UINT32_MAX;
  memset(ready, 0, sizeof(uint32_t) * DURANTE_LATENCY_SLOTS);
  /* Keep a single rename for short loops. At three or more issue
   * cycles allow one per complete cycle instead of disabling them.
   * Only activity uses this allowance. Preserve the version-1 bound. */
  unsigned copies = activity ? (issue < 3 * 16 ? 1 : issue / 16) : 0;
  uint32_t t4 = 0, t8 = 0;
  for (int i = 0; i < 8; ++i) {
    uint32_t t = durante_latency_pass(bb, ready, activity, copies, bytes);
    if (i == 3)
      t4 = t;
    else if (i == 7)
      t8 = t;
  }
  dr_thread_free(drcontext, ready, sizeof(uint32_t) * DURANTE_LATENCY_SLOTS);
  /* (t8 - t4) cycles over four iterations, in sixteenths: * 16 / 4. */
  uint32_t recurrence = t8 > t4 ? (t8 - t4) * 4 : 0;
  return recurrence > issue ? recurrence : issue;
}

/* The block's bound in sixteenths of a cycle. instructions is the block's
 * logical instruction count (an emulation region counts once). Returns
 * UINT32_MAX when the block cannot be analyzed, which the caller must treat as
 * an accounting failure. Deterministic for identical lists, so translation
 * passes reproduce it. */
static inline uint32_t durante_latency_bound_x16(void *drcontext, void *tag,
                                          instrlist_t *bb, uint instructions) {
  if (instructions == 0 || instructions > (1u << 16))
    return UINT32_MAX;
  uint32_t issue = instructions * 4; /* instructions * 16 / 4 */
  instr_t *last = instrlist_last_app(bb);
  if (last && instr_is_cbr(last) && opnd_is_pc(instr_get_target(last)) &&
      opnd_get_pc(instr_get_target(last)) == dr_fragment_app_pc(tag))
    return durante_self_loop_bound_x16(drcontext, bb, issue, false, NULL);
  return issue;
}

#endif
