/* Replay both versions at the same addresses, including the saved registers,
 * raw TLS and all history tables. The new descriptor cache is private. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
static unsigned stream_decodes;
#include "durante.c"
#define start_stream previous_start_stream
#define follow_writeback previous_follow_writeback
#define observe_activity previous_observe_activity
#include "before.inc"
#undef observe_activity
#undef follow_writeback
#undef start_stream

static struct fixture {
    thread_data_t thread;
    activity_tables_t tables;
    reg_t slots[RAW_TLS_LIVE_SLOTS], frame[16];
} current, initial, reference;
static byte code[128];
static app_pc const head = code + 32;
static reg_t *const saved = current.frame + 16;
static unsigned comparisons, reuses;

static void reset_fixture(void) {
    memset(&current, 0, sizeof(current));
    thread_data_t *d = &current.thread;
    d->raw_tls_base = (byte *)current.slots;
    d->boundary_stack_top = (byte *)saved;
    d->activity.tables = &current.tables;
    d->instructions = 32;
    d->locality.phase = 1;
}

static void message(uint32_t desc, uint32_t word) {
    current.slots[RAW_TLS_BOUNDARY_COUNT] = (uint64_t)word << 32 | desc;
}

static void compare_entry(app_pc pc, uint32_t desc, unsigned count, bool due, bool reuse) {
    thread_data_t *d = &current.thread;
    if (due)
        d->locality.next = d->instructions;
    d->instructions += count;
    memcpy(&initial, &current, sizeof(current));
    stream_decodes = 0;
    if (d->activity.write_wait)
        previous_follow_writeback(d, pc, desc, due);
    if (due || d->activity.pending)
        previous_observe_activity(d, desc, pc, due, count);
    unsigned old = stream_decodes;
    memcpy(&reference, &current, sizeof(current));

    memcpy(&current, &initial, sizeof(current));
    stream_decodes = 0;
    if (d->activity.write_wait)
        follow_writeback(d, pc, desc, due);
    if (due || d->activity.pending)
        observe_activity(d, desc, pc, due, count);
    reference.thread.activity.stream_desc = d->activity.stream_desc;
    ++comparisons;
    if (old != stream_decodes + reuse || memcmp(&reference, &current, sizeof(current))) {
        fprintf(stderr, "entry=%u desc=%08x count=%u due=%d decodes=%u/%u expected_reuse=%d\n",
                comparisons, desc, count, due, old, stream_decodes, reuse);
        abort();
    }
    reuses += reuse;
}

static void check_successors(void) {
    /* One stream uses the saved R13 and another the dedicated RCX spill. */
    const uint32_t desc = ACT_TAG | ACT_BRANCH | (13u << ACT_BASE) | (4u << ACT_INDEX) | 6;
    const uint32_t word = (5u << 20) | (0x120u << 8) | 2;
    enum { MATCH, NEW_PC, NEW_COUNT, NEW_DESC, RAW_DESC, RAW_WORD, DUE, INVALID_WORK, RESTART };
    for (int mode = MATCH; mode <= RESTART; ++mode) {
        reset_fixture();
        saved[-14] = 8192;
        current.slots[RAW_TLS_SPILL_RCX] = 32768;
        message(desc, word);
        compare_entry(head, desc, 6, true, false);
        activity_state_t *s = &current.thread.activity;
        assert(s->stream_desc == desc && s->stream_word == word);
        assert(s->stream_base[0] == 8192 && s->stream_base[1] == 32768);
        saved[-14] += 4;
        current.slots[RAW_TLS_SPILL_RCX] -= 8;
        if (mode == RAW_DESC)
            message(desc ^ (1u << ACT_EXCESS), word);
        if (mode == RAW_WORD)
            message(desc, word ^ (1u << 8));
        current.thread.replay_error = mode == INVALID_WORK;
        current.thread.restart_pc = mode == RESTART ? head : NULL;
        compare_entry(head + (mode == NEW_PC), desc ^ ((unsigned)(mode == NEW_DESC) << ACT_EXCESS),
                      6 + (mode == NEW_COUNT), mode == DUE, mode == MATCH);
        if (mode == MATCH)
            assert(s->completed_stream == word && s->stream_step[0] == 4 &&
                   s->stream_step[1] == (uint64_t)-8);
        if (mode == DUE)
            assert(s->sum.blocks == 2 && s->pending == head);
    }

    /* Different raw words can still decode to the same stream. */
    reset_fixture();
    uint32_t fill = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 6;
    message(fill, ACT_FILL | (0x120u << 8));
    compare_entry(head, fill, 6, true, false);
    assert(!current.thread.activity.stream_desc);
    saved[-14] += 4;
    message(fill, 0x120u << 8);
    compare_entry(head, fill, 6, false, false);
    assert(current.thread.activity.completed_stream == (0x120u << 8));
}

static void check_updates(void) {
    for (int guarded = 0; guarded <= 1; ++guarded) {
        reset_fixture();
        /* RBX + RDX * 4 is available only after the first post-update trip. */
        const uint32_t addr = (3u << ACT_BASE) | (2u << ACT_INDEX) | (2u << ACT_SCALE);
        uint32_t desc = ACT_TAG | ACT_BRANCH | (guarded ? addr : ACT_NO_ADDRESS) | 6;
        uint32_t word = guarded ? ACT_TARGET_UPDATE | ((ACT_TARGET_BIAS + 16u) << ACT_BASE)
                                : ACT_POST_UPDATE | (0x8c7u << 8);
        activity_state_t *s = &current.thread.activity;
        s->stream_desc = desc; /* A synthetic stream must invalidate a previous match. */
        saved[-11] = 65536;
        saved[-4] = guarded ? 8 : 0xdead;
        message(desc, word);
        compare_entry(head, desc, 6, true, false);
        assert(s->write_wait);
        if (guarded) {
            uint32_t guard = ACT_TAG | ACT_BRANCH | ACT_NO_ADDRESS | 2;
            message(guard, 0);
            compare_entry(head + 16, guard, 2, false, false);
        } else {
            saved[-4] = 8;
            compare_entry(head, desc, 6, false, false);
        }
        assert(!s->stream_desc && s->stream_word && s->stream_base[0] == 65568);
        saved[-4] += 1024;
        message(desc, word);
        compare_entry(head, desc, 6, false, false);
        assert(!s->write_wait && s->completed_stream && s->stream_step[0] == 4096);
    }
}

static void check_lookup(void) {
    reset_fixture();
    /* The first read uses R13 + 4*R12. The lookup uses RSI + 4*saved RAX. */
    uint32_t desc = ACT_TAG | ACT_BRANCH | (0x2cdu << ACT_BASE) | 6;
    uint32_t word = (0x909u << 8) | 2;
    uint32_t flow = GATHER_LOOP | 0x206u;
    message(desc, word);
    current.slots[RAW_TLS_FLOW] = (uint64_t)flow << 32;
    saved[-14] = 8192;
    saved[-13] = 8;
    saved[-5] = 4096;
    activity_state_t *s = &current.thread.activity;
    const reg_t indices[] = {0, 1048576, 32, 1048576};
    for (unsigned i = 0; i < sizeof(indices) / sizeof(indices[0]); ++i) {
        compare_entry(head, desc, 6, true, false);
        assert(s->paired.pending == flow);
        current.slots[RAW_TLS_SECOND_INDEX] = indices[i];
        saved[-2] = 31;
        ++saved[-13];
        compare_entry(head, desc, 6, false, true);
        assert(!s->paired.pending && s->paired.first == 4096 + indices[i] * 4);
        assert(s->sum.addresses == i + 1 && s->sum.load_delay_x4 == (i ? load_charge(128, 6) : 0));
    }
}

int main(void) {
    raw_tls_offset = 0;
    check_successors();
    check_updates();
    check_lookup();
    printf("entries=%u reused=%u\n", comparisons, reuses);
    return 0;
}
