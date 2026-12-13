/* Per-thread state for the sparse observations made by the plain client.
 * Only the counters can leave this process. */
#ifndef DURANTE_ACTIVITY_TYPES_H
#define DURANTE_ACTIVITY_TYPES_H

typedef struct {
  uint64_t blocks, branch_pairs, changes, divides, indirect, excess_x4, addresses, regions;
  uint64_t pressure_x128;
  uint64_t movs_wide_bytes, movs_stream_bytes, stos_wide_bytes, stos_stream_bytes;
} activity_counts_t;

enum {
  BRANCH_SLOTS = 256, REGION_SETS = 1024, STRIDE_SETS = 256, REGION_WAYS = 4,
  EXIT_SLOTS = 32, PRESSURE_LIMIT = 2048
};
_Static_assert(EXIT_SLOTS <= 32, "successor address history must fit its bit masks");

typedef struct {
  struct { app_pc from, to; } history[BRANCH_SLOTS];
  struct { app_pc pc; uint64_t address; } exits[EXIT_SLOTS];
  uint64_t tags[REGION_SETS][REGION_WAYS];
  uint64_t strided[2][STRIDE_SETS][REGION_WAYS];
  uint64_t stores[STRIDE_SETS][REGION_WAYS];
} activity_tables_t;

/* Only aggregate byte counts leave the client. Absolute addresses live
 * in thread-private state and are compared only within one operand. */
typedef struct {
  uint64_t from_min, from_max, to_min, to_max, remaining;
  bool initialized;
} rep_span_t;

typedef struct {
  rep_span_t wide, stream;
  uint64_t last_from, last_to, reusable_bytes;
} rep_history_t;

typedef struct {
  activity_counts_t sum;
  app_pc pending;
  uint32_t exit_word, exit_seen, exit_step;
  uint16_t successor_pressure;
  uint8_t deferred_count, deferred_excess, exit_divides;
  bool deferred_window;
  app_pc quotient_pc, scaled_pc;
  uint64_t scaled_at;
  uint8_t quotient_run, scaled_run;
  /* The previous regular sample and its immediate successor. Never
   * serialize register values, PCs or derived addresses. */
  app_pc stream_pc;
  uint64_t stream_base[2], stream_step[2];
  uint32_t stream_word, completed_stream;
  uint64_t stream_tick;
  uint16_t stream_room;
  uint8_t stream_count, stream_active;
  bool stream_needs_address;
  app_pc update_pc;
  uint64_t update_at;
  app_pc store_pc;
  uint64_t store_tick;
  activity_tables_t *tables;
  rep_history_t movs, stos;
} activity_state_t;

/* Do not overflow even for an input close to UINT64_MAX. */
static bool within_activity_limit(uint64_t value, uint64_t blocks, unsigned limit) {
  return value / limit + (value % limit != 0) <= blocks;
}

static bool add_activity(activity_counts_t *a, const activity_counts_t *b) {
  if (b->changes > b->branch_pairs || b->branch_pairs > b->blocks ||
      b->regions > b->addresses || b->addresses > b->blocks ||
      b->movs_stream_bytes > b->movs_wide_bytes || b->stos_stream_bytes > b->stos_wide_bytes ||
      !within_activity_limit(b->divides, b->blocks, 3) ||
      !within_activity_limit(b->indirect, b->blocks, 3) ||
      !within_activity_limit(b->excess_x4, b->blocks, 127) ||
      !within_activity_limit(b->pressure_x128, b->blocks, PRESSURE_LIMIT))
    return false;
  activity_counts_t sum = *a;
#define ADD_ACTIVITY(name)                            \
  do {                                                \
    if (UINT64_MAX - sum.name < b->name)              \
      return false;                                   \
    sum.name += b->name;                              \
  } while (0)
  ADD_ACTIVITY(blocks);
  ADD_ACTIVITY(branch_pairs);
  ADD_ACTIVITY(changes);
  ADD_ACTIVITY(divides);
  ADD_ACTIVITY(indirect);
  ADD_ACTIVITY(excess_x4);
  ADD_ACTIVITY(addresses);
  ADD_ACTIVITY(regions);
  ADD_ACTIVITY(pressure_x128);
  ADD_ACTIVITY(movs_wide_bytes);
  ADD_ACTIVITY(movs_stream_bytes);
  ADD_ACTIVITY(stos_wide_bytes);
  ADD_ACTIVITY(stos_stream_bytes);
#undef ADD_ACTIVITY
  *a = sum;
  return true;
}

#endif
