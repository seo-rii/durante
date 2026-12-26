/* Compare the old and new decoders in one process. The only source
 * difference must be the early return inside boundary_reads. */
#include <assert.h>
#include <stdio.h>
#include CLIENT_SOURCE
#include PREVIOUS_READS

_Static_assert(ACT_LOOKUP == (1u << 12), "unexpected lookup code");
_Static_assert((ACT_LOOKUP & (LOCALITY_ORDER & LOCALITY_SPLIT & LOCALITY_COMPARE &
                              LOCALITY_NODE & LOCALITY_SELECT & LOCALITY_LAYER & ACT_TARGET)) != 0,
               "a later tag does not require the lookup bit");
_Static_assert((ACT_LOOKUP & (ACT_ADDRESS_MASK | LOCALITY_SPLIT_HI | 255u)) == 0,
               "a tag overwrites the lookup bit");

static reg_t slots[RAW_TLS_LIVE_SLOTS];
static thread_data_t d;
static unsigned long total, normalized, post, chain;

static void check(uint32_t desc, uint32_t word) {
    slots[RAW_TLS_BOUNDARY_COUNT] = ((uint64_t)word << 32) | desc;
    uint32_t old = previous_reads(&d);
    uint32_t now = boundary_reads(&d);
    if (old != now) {
        fprintf(stderr, "desc=%08x word=%08x previous=%08x current=%08x\n", desc, word, old, now);
        abort();
    }
    ++total;
    if (old != word) {
        ++normalized;
        if (!(word & ACT_LOOKUP)) {
            if (post_update(desc, word))
                ++post;
            else {
                assert((desc >> 30) == 3);
                ++chain;
            }
        }
    }
}

int main(void) {
    raw_tls_offset = 0;
    d.raw_tls_base = (byte *)slots;
    const uint32_t branch = ACT_TAG | ACT_BRANCH;
    const uint32_t types[] = {
        0, branch, branch | ACT_NO_ADDRESS, branch | (1u << ACT_EXCESS),
        branch | (1u << ACT_EXCESS) | ACT_NO_ADDRESS, ACT_TAG | (1u << ACT_INDIRECT),
        branch | (1u << ACT_INDIRECT), ACT_TAG, 3u << 30
    };
    const uint32_t tags[] = {
        0, 1u << 8, 2u << 13, ACT_LOOKUP, ACT_FIRST_STREAM, ACT_COMPUTE, ACT_EXIT,
        LOCALITY_ORDER, LOCALITY_ORDER | ACT_COMPUTE, LOCALITY_SPLIT, LOCALITY_COMPARE,
        LOCALITY_SPLIT | LOCALITY_SPLIT_HI, LOCALITY_COMPARE | LOCALITY_SPLIT_HI,
        LOCALITY_NODE, LOCALITY_SELECT, LOCALITY_LAYER & ~255u, ACT_TARGET,
        ACT_TARGET | ACT_NO_ADDRESS, ACT_TARGET | (1u << ACT_BASE), ACT_TARGET | ACT_ADDRESS_MASK
    };
    for (unsigned i = 0; i < sizeof(types) / sizeof(*types); ++i)
        for (unsigned n = 0; n <= 255; ++n)
            for (unsigned j = 0; j < sizeof(tags) / sizeof(*tags); ++j)
                for (unsigned low = 0; low <= 255; ++low) {
                    check(types[i] | n, tags[j] | low);
                    check(types[i] | n, (tags[j] & ~ACT_LOOKUP) | low);
                }
    for (unsigned stream = 0; stream < 4096; ++stream)
        for (unsigned low = 0; low <= 255; ++low) {
            uint32_t word = (stream << 8) | low;
            check(branch | ACT_NO_ADDRESS | 4, word);
            check(branch | 7, word);
            check((3u << 30) | 12, word);
        }
    assert(post && chain);
    printf("words=%lu normalized=%lu post_without_lookup=%lu chain_without_lookup=%lu\n",
           total, normalized, post, chain);
    return 0;
}
