/* Per-thread state for the sparse observations made by the plain client.
 * Only the counters can leave this process. */
#ifndef DURANTE_ACTIVITY_TYPES_H
#define DURANTE_ACTIVITY_TYPES_H

typedef struct {
  uint64_t blocks, branch_pairs, changes, divides, indirect, excess_x4, addresses, regions;
  uint64_t pressure_x128, periodic_changes, write_evictions, load_delay_x4, overlapped_divides, bounded_hops;
  uint64_t movs_wide_bytes, movs_stream_bytes, stos_wide_bytes, stos_stream_bytes;
} activity_counts_t;

enum {
  BRANCH_SLOTS = 512, REGION_SETS = 1024, STRIDE_SETS = 256, REGION_WAYS = 4,
  EXIT_SLOTS = 32, LINK_SETS = 64, COMPARISON_SLOTS = 67, NEAR_SETS = 4,
  FRAGMENT_SETS = 16, PRESSURE_LIMIT = 2048,
  CHAIN_LINE_BITS = 7, ROW_BITS = 6, HOP_SET_BITS = 3, HOP_AGE = 256
};
_Static_assert(EXIT_SLOTS <= 32, "successor address history must fit its bit masks");

typedef struct {
  app_pc pc;
  uint64_t address, tick;
  int direction;
} sparse_base_t;

/* The auxiliary word has no floating-point, field or indexed-write
 * interpretation for a sampled indirect transfer. */
enum { DISPATCH_TARGET = (7u << 28) | (1u << 27), DISPATCH_LIMIT = 8, DISPATCH_SLOTS = 256 };

typedef struct {
  app_pc pc, to;
  unsigned hits;
} dispatch_target_t;

typedef struct {
  app_pc pc, first, second;
  uint64_t delay_x4; /* Confirmed delay survives pending-trace resets. */
  unsigned count, steps;
  bool at_target;
} dispatch_state_t;

/* Distribution of the page offsets of in-place indexed writes at a
 * single site. No application address is exported. */
enum { INDEXED_SITES = 4 };
typedef struct {
  app_pc pc;
  uint64_t base, probes;
  uint32_t pages[64]; /* Page numbers plus one, zero for empty. */
  uint32_t first, last, previous, visits, rising, falling, hits;
  uint16_t code;
  uint8_t count, occupied;
} indexed_site_t;

/* Only one sampled pair can be waiting for its branch successor.
 * The previous completed pair is used for a distance comparison. */
typedef struct {
  app_pc pc;
  uint64_t first, second, tick;
  uint32_t pending, previous;
  uint8_t count, far;
  bool missing;
} paired_update_t;

/* A short loop can put the bounds check and update in separate
 * blocks. Keep its follow-up observations off the regular clock. */
typedef struct {
  indexed_site_t sites[INDEXED_SITES];
  uint16_t iterations[INDEXED_SITES];
  uint64_t next;
  app_pc guard;
  uint8_t active, period, step;
  bool after_guard;
} indexed_trace_t;

typedef struct {
  app_pc from, to;
  /* For a lookup use the relative address, otherwise stack depth. */
  app_pc first;
  /* A recently observed table index can also distinguish visits
   * at a downstream branch. Register codes here are one-based. */
  uint64_t indexed_at;
  uint32_t origin, index_origin;
  uint8_t stable, streak, index_reg, index_confidence, checks;
  bool lookup, nested;
} branch_slot_t;

typedef struct {
  app_pc pc;
  uint32_t desc, word;
} activity_site_t;

/* Resolve two or three short branches using existing pairs of observations.
 * The saved address belongs to the entry, before its index is reused. */
typedef struct {
  activity_site_t head, lookup, tail;
  uint64_t seen, stepped, value, cursor;
  uint64_t input_base, table_base;
  uint32_t pending, desc;
} checked_gather_t;

/* A short history of frequent branches. A slot owns the full site
 * identity. Replacing it can only discard evidence. */
enum { PATTERN_SLOTS = 8 };
typedef struct {
  activity_site_t site;
  uint64_t at, periods;
  uint8_t penalty;
  bool changing, regular;
} branch_pattern_t;

typedef struct {
  activity_site_t site;
  uint64_t origin, target, row_bytes, recent[2];
  uint64_t row_base;
  unsigned gap, copy;
  bool checked;
} link_probe_t;

typedef struct {
  activity_site_t site;
  uint64_t width, hop, origin, tick;
  uint8_t direction;
} row_history_t;

typedef struct {
  activity_site_t site;
  uint64_t width, origin, tick, at;
  unsigned loop;
  uint16_t period;
  uint8_t direction;
} row_band_t;

typedef struct {
  activity_site_t site;
  uint64_t width, tick, line;
  bool moved;
} row_pair_t;

/* A single bounded trace runs independently of the last complete
 * observations at other sites. Limit both callbacks and storage. */
typedef enum { NODE_POINTER, NODE_EXACT, NODE_COMPARE, NODE_LOOKUP } node_kind_t;
typedef enum { LOOKUP_SERIAL, LOOKUP_STREAM, LOOKUP_WIDE, LOOKUP_WIDE_BRANCH } lookup_service_t;
enum { NODE_STEPS = 128, NODE_LOOKUP_STEPS = 4 * NODE_STEPS };
_Static_assert((NODE_STEPS & (NODE_STEPS - 1)) == 0, "power of two sampling interval");
typedef struct {
  activity_site_t site;
  uint64_t origin, first, second, step;
  node_kind_t kind;
  unsigned left, n, trials, misses, flips;
  unsigned moves, correct, cycles;
  bool pending, wide;
} node_probe_t;
typedef struct {
  activity_site_t site;
  uint64_t at, key_min, key_max;
  lookup_service_t service;
  unsigned total, cold, penalty, delay;
  bool regular, scattered, disordered, overlap;
} node_history_t;

/* Starting at a short conditional block, record up to two distinct
 * paths back to it. A scan ends at the next regular target or after
 * at most 32 * (3 + 1) additional entries. */
enum { PATH_LENGTH = 3, PATH_VISITS = 32, PATH_MIN = 16, PATH_BITS = 20 };
typedef struct {
  activity_site_t head, path[2][PATH_LENGTH];
  uint8_t length[2];
} branch_paths_t;

typedef struct {
  branch_paths_t sites;
  uint32_t head_word;
  unsigned history, flips, instructions, entries, span;
  uint64_t head_read, latch_read, stride, other_stride;
  uint32_t split;
  uint8_t visits, step, side;
  bool active, latch, jumped;
} path_probe_t;

typedef struct {
  branch_paths_t sites;
  uint64_t at;
  unsigned pressure;
  uint8_t confidence, predict;
  bool regular, paired_reads;
} path_history_t;

/* At most one trace per gap. The prefix function stores lengths up
 * to N-1 and the membership table holds one-based offsets up to N/2. */
enum { GUARD_SITES = 8, CIRCUIT_LENGTH = 256, CIRCUIT_GAP = 1024, CIRCUIT_CHANGES = 32 };
_Static_assert(CIRCUIT_LENGTH - 1 <= UINT8_MAX, "prefix lengths must fit");

typedef struct {
  /* Recent hop ranges and the last completed pair for one chain site. */
  app_pc pc;
  uint64_t start, origin, tick, prior_from, prior_to, prior_fixed;
  uint64_t low, high;
  int tag;
  uint8_t span_16k, span_64k, span_256k, span_512k, span_1m, span_8m, spread_32k;
  uint8_t compact, samples;
  uint32_t reuse_q16;
  uint16_t unseen;
  bool prior_pair;
} hop_window_t;

typedef struct {
  app_pc pc;
  uint64_t source, tick;
} hop_line_t;

typedef struct {
  hop_window_t hop[1 << HOP_SET_BITS][2];
  activity_site_t circuit[CIRCUIT_LENGTH];
  uint8_t prefix[CIRCUIT_LENGTH], member[BRANCH_SLOTS];
  branch_slot_t history[BRANCH_SLOTS];
  dispatch_target_t dispatch[DISPATCH_SLOTS];
  uint16_t pattern[4096], lookup[4096], indexed[4096], fragments[2048];
  uint32_t frames[1024];
  struct { app_pc pc; uint64_t address, second; } exits[EXIT_SLOTS];
  uint64_t tags[REGION_SETS][REGION_WAYS];
  uint64_t strided[2][STRIDE_SETS][REGION_WAYS];
  uint64_t stores[STRIDE_SETS][REGION_WAYS], layers[STRIDE_SETS][REGION_WAYS];
  uint64_t links[LINK_SETS][REGION_WAYS], comparisons[LINK_SETS][REGION_WAYS];
  uint64_t traversal[FRAGMENT_SETS][REGION_WAYS];
  uint64_t pointers[LINK_SETS][REGION_WAYS], nearby[NEAR_SETS][REGION_WAYS];
  row_history_t rows[1 << ROW_BITS];
  row_band_t bands[1 << ROW_BITS];
  row_pair_t last_row;
  node_history_t records[EXIT_SLOTS];
  app_pc edges[NODE_STEPS];
  uint64_t nodes[NODE_STEPS], node_lines[LINK_SETS][REGION_WAYS];
  uint64_t paired_lines[LINK_SETS][REGION_WAYS], tested_pages[LINK_SETS][REGION_WAYS];
  uint64_t chain_pages[64];
  sparse_base_t distributed[LINK_SETS];
  hop_line_t chain_lines[1 << CHAIN_LINE_BITS][2];
  uint64_t alternate[COMPARISON_SLOTS];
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

/* A separate latch takes two entries. After a sampled exit, follow
 * up to two more traversals. Value holds the deferred latch pressure
 * or the low half of a private divide result until reentry. For a
 * register-only loop, operand holds the low halves at exit, then
 * the new entry values until the end of that traversal. */
typedef struct {
  app_pc pc, prev, other, exit;
  uint32_t desc, word, value;
  uint8_t gap, visits, first_gap, first_visits;
  uint8_t repeats, first_repeats;
  uint16_t room;
  union {
    struct { uint32_t operand[2], first_operand[2]; };
    struct { uint64_t divisor, remainder; };
  };
  bool checking, reset;
} loop_probe_t;

typedef struct {
  app_pc pc, partner;
  uint64_t at;
  uint32_t desc, word;
  uint8_t mean, gap;
  bool stable, regular, reset, overlap;
} loop_history_t;

/* A single indexed site can visit a small sequence of row pointers
 * within a regular trace. Discard changing orders or extra sites. */
enum { LAYER_ROWS = 8 };
typedef struct {
  activity_site_t site;
  struct { uint64_t address, index; } rows[LAYER_ROWS];
  uint64_t result;
  unsigned visits, count, cycles, links, moving, pressure;
  uint16_t live;
  uint8_t next, linked;
  bool repeat, invalid;
} layer_probe_t;

/* Follow an integer result until it returns to the FP input. Keep
 * one active probe and one recently confirmed circuit per thread. */
typedef struct {
  app_pc out_pc, in_pc, body_pc;
  uint32_t out, in, body, desc;
  unsigned span, steps, visits, head;
} fp_round_t;

typedef struct {
  fp_round_t pending, last;
  uint64_t at;
  unsigned add, span, issue, first;
} fp_history_t;

typedef struct {
  activity_counts_t sum;
  fp_history_t fp;
  layer_probe_t layer;
  loop_probe_t probe;
  loop_history_t division, period, companion, restarted;
  path_probe_t scan;
  path_history_t paths;
  uint64_t circuit_at, circuit_changes;
  unsigned circuit_next, guard_pressure;
  uint8_t guards[GUARD_SITES], guard_sites, guard_regular;
  uint16_t circuit_wait;
  activity_site_t candidate;
  uint64_t candidate_periods;
  branch_pattern_t patterns[PATTERN_SLOTS];
  bool repeating, regular_branch, variable_fragment;
  activity_site_t fragment_head;
  uint64_t fragment_at;
  bool periodic_pending, lookup_active, compare_pending, compare_paid, check_pending;
  lookup_service_t lookup_service;
  uint32_t check_read;
  uint64_t trace_value, trace_stack;
  uint32_t lookup_key, pending_index;
  uint16_t jump_pressure, jump_room;
  uint8_t trace_reg, pending_reg;
  link_probe_t link;
  node_probe_t node;
  app_pc pending;
  uint32_t exit_word, exit_seen, exit_near, exit_far;
  uint64_t pending_base, first_compare;
  paired_update_t paired;
  uint32_t base_desc;
  bool base_cold;
  uint16_t successor_pressure;
  uint8_t deferred_count, deferred_excess, exit_divides;
  bool deferred_window, input_pair, input_pair_unit, long_division, traversal;
  uint16_t carried_pressure;
  uint8_t carried_excess;
  app_pc quotient_pc, scaled_pc;
  uint64_t scaled_at;
  uint8_t quotient_run, scaled_run;
  /* The previous regular sample and its immediate successor. Never
   * serialize register values, PCs or derived addresses. */
  app_pc stream_pc;
  uint64_t stream_base[2], stream_step[2];
  uint64_t fill_from, fill_lo, fill_hi, fill_tick, fill_entry;
  unsigned fill_gap, sweep_prefix;
  uint64_t swept_lo, swept_hi, sweep_floor_x4;
  uint64_t sweep_pressure_x128, sweep_regions;
  uint32_t stream_word, completed_stream;
  uint64_t stream_tick;
  uint16_t stream_room;
  uint8_t stream_count, stream_active, repeated_updates;
  bool stream_needs_address, second_unseen, sampled_first;
  activity_site_t write_site;
  uint16_t write_room;
  uint8_t write_wait;
  activity_site_t index_site;
  uint64_t index_at, index_value, second_index;
  uint8_t index_far; /* One bit per observed index. */
  activity_site_t update;
  uint64_t update_at, update_other, update_tick;
  uint8_t update_run, update_span, update_wait;
  uint8_t update_still;
  bool update_moved;
  app_pc store_pc;
  uint64_t store_tick;
  activity_tables_t *tables;
  rep_history_t movs, stos;
  uint64_t buffer_delay_x4, chain_extra_x4;
  uint8_t buffer_seen;
  indexed_site_t indexed[INDEXED_SITES];
  indexed_trace_t short_writes;
  dispatch_state_t dispatch;
  checked_gather_t checked_gather;
} activity_state_t;

/* Do not overflow even for an input close to UINT64_MAX. */
static bool within_activity_limit(uint64_t value, uint64_t blocks, unsigned limit) {
  return value / limit + (value % limit != 0) <= blocks;
}

static bool add_activity(activity_counts_t *a, const activity_counts_t *b) {
  if (b->periodic_changes > b->changes || b->changes > b->branch_pairs ||
      b->branch_pairs > b->blocks ||
      b->regions > b->addresses || b->addresses > b->blocks ||
      b->write_evictions > b->blocks - b->addresses || b->bounded_hops > b->blocks ||
      b->movs_stream_bytes > b->movs_wide_bytes || b->stos_stream_bytes > b->stos_wide_bytes ||
      b->overlapped_divides > b->divides || !within_activity_limit(b->divides, b->blocks, 3) ||
      !within_activity_limit(b->indirect, b->blocks, 3) ||
      !within_activity_limit(b->excess_x4, b->blocks, 127) ||
      !within_activity_limit(b->pressure_x128, b->blocks, PRESSURE_LIMIT) ||
      !within_activity_limit(b->load_delay_x4, b->blocks, PRESSURE_LIMIT))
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
  ADD_ACTIVITY(periodic_changes);
  ADD_ACTIVITY(write_evictions);
  ADD_ACTIVITY(load_delay_x4);
  ADD_ACTIVITY(divides);
  ADD_ACTIVITY(overlapped_divides);
  ADD_ACTIVITY(bounded_hops);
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
