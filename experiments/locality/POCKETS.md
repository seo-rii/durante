# Reusing scattered records in a fixed table

A walk can jump almost 16 MiB on its first step and still visit
just 64 distinct cache lines. This control varies how often the
program returns to a line while preserving the address span of every
scattered walk. It also checks whether keeping the trip count on the
stack changes the estimate for the same chain.

## Design

The [static x86-64 executable](pockets.S) reads three ASCII digits
without a newline. Each digit selects a zero-based index in its row.

| Digit | Choice | Values |
| --- | --- | --- |
| 1 | Active lines | 64, 256, 1,024, 4,096, 16,384, 262,144 |
| 2 | Layout | Nearby, scattered |
| 3 | Loop limit | Register, stack |

Every run initializes all 262,144 lines of one 16 MiB table, writing
the same locations in the same order. Each line has two 8-byte
records, one per layout. Each holds a 32-bit next index and a
32-bit payload. The loop checks the index bound, adds the payload
and uses the link as the index for the next access. Both loops
start on 128-byte boundaries and check the same limit. One compares
its step counter with a register and the other reads that limit
from a fixed stack slot.

Let `N = 262144` and let `A` be the number of active lines. Logical
record `j` contributes `j + 1` and links to `(j + 1) mod A`. The
nearby walk puts it in line `j`. The scattered walk puts it in
line `P(j)` defined by

```text
x    = (j * 46445) mod N
P(j) = ((x XOR (x >> 9)) * 61305) mod N
```

Both multipliers are odd. The XOR shift inverts itself on 18-bit
words. Consequently `P` permutes all lines. Its first two values
are 0 and 262,143, so even the smallest scattered walk visits both
ends of the table. The [tests](test_pockets.py) construct the
inverse permutation and verify each active set.

| Active lines | Active line bytes | Complete turns | Remaining steps |
| ---: | ---: | ---: | ---: |
| 64 | 4 KiB | 16,745 | 13 |
| 256 | 16 KiB | 4,186 | 77 |
| 1,024 | 64 KiB | 1,046 | 589 |
| 4,096 | 256 KiB | 261 | 2,637 |
| 16,384 | 1 MiB | 65 | 6,733 |
| 262,144 | 16 MiB | 4 | 23,117 |

## Exact output and work

There are 1,071,693 steps. For `q` complete turns and `r` remaining
steps the [oracle](pockets.py) computes two little-endian 32-bit words.

* The final index in units of eight bytes is `8 * r` for nearby
  records and `8 * P(r)` for scattered records.
* The payload sum is `(q * A * (A + 1) + r * (r + 1)) / 2` modulo
  `2^32`. It is identical for both layouts.

Each case executes exactly 14,841,929 instructions. Setup takes
`24 + 28 * N + 9`, each step takes seven, and the final jump and
output take 13. The tests inspect the compiled dispatch table and
both comparison operands because a wrong loop choice could still
produce the expected output.

## Replay

The [registration](pockets-inputs.json.gz) contains 12 layout
comparisons, 12 loop-limit comparisons, 20 adjacent changes of
active size and four comparisons of the two extremes. The
[four-treatment schedule](assembly_clock.py) runs each input
eight times natively and twice per client on each CPU. That makes
576 launches, including 192 metered runs. Timings include setup
and output. A common initialization cost can diminish the observed
ratio between two walks.

```sh
python3 -B -m unittest experiments.locality.test_pockets
python3 -B -m experiments.locality.pockets
```

## First acquisition

At 4,096 scattered nodes with a register sentinel, [Resident](RESIDENT.md)
estimated 25.95 ms against native medians of 22.42 and 30.49 ms.
Increasing the active set to 16,384 nodes raised these medians to
30.74 and 34.26 ms but the estimate to 87.34 ms. The stack sentinel
gave a similar jump from 26.08 to 87.47 ms. At 262,144 nodes with
a register sentinel the estimate was 95.62 ms for native medians
of 90.55 and 83.43 ms. The short reuse history loses evidence of
a moderately sized subset long before the hardware does.

## Measuring reuse beyond the latest few hops

On the same scattered traversals, [Recurrence](RECURRENCE.md)
estimated 22.13 ms at 4,096 nodes, 36.88 ms at 16,384 and 95.62 ms
at 262,144 with a register sentinel. Retaining a decaying count of
returns to recent sources reduces the jump at 16,384 without changing
the full-ring price in this run. These inputs were used in development.
The separate [phase study](SEASONS.md) changes the active set during
one process to test how long that history persists.
