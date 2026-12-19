# Unrolling a chain of full-width pointers

Can the same pointer walk appear much faster when the compiler puts
more loads between loop branches? This test holds the order and
number of loads fixed within each unroll comparison. The next address
in a lane always depends on the current load. A second comparison
interleaves three independent lanes at each unroll. The
[earlier ring experiment](CHASES.md) uses 32-bit offsets and sums
every loaded value. Here the loop contains only 64-bit pointer loads,
a decrement and a conditional branch.

## Inputs

The [static x86-64 program](spokes.S) consumes three ASCII digits
without a newline. Each digit selects a zero-based index in its row.

| Digit | Quantity | Choices |
| --- | --- | --- |
| 1 | Table extent in KiB | 256, 2,048, 16,384 |
| 2 | Active lanes | 1, 3 |
| 3 | Total loads per loop iteration | 3, 6, 12, 24 |

The entire static image starts at `0x100000000`. Keeping code and
table in one compact span lets DynamoRIO load the program. The initial
layout placed only the table above 4 GiB and the launcher rejected
the ELF before measurement. We moved the whole image, added one
instruction to address the dispatch table and registered fresh
digests and counts before collecting the 24 cases. Every absolute pointer
needs more than 32 bits. There is one pointer at the beginning of
each 64-byte line. For `N` lines, let `x = (i * 0xb56d) mod N` and
`P(i) = ((x XOR (x >> 7)) * 0x594d) mod N`. Both multipliers are
odd, the right XOR shift is invertible and `N` is a power of two.
Consequently `P` permutes the lines. Line `P(i)` holds the address of
line `P((i + 1) mod N)`.

Each run initializes three registers at ring positions `0`, `q` and
`2q` with `q = floor(N / 3)`. The single lane loads through the first
register and leaves the other two untouched. The three lanes visit
the registers in round-robin order. The total count is 786,456
loads. Each active lane advances by 786,456 or 262,152 positions.
This leaves a partial lap of 24 or 8 steps respectively at every
extent. Changing the width therefore also changes which lines receive
the last 24 visits.

## Checks and comparisons

The program writes three little-endian unsigned 64-bit byte offsets
from the start of the table. The [oracle](spokes.py) advances each
start algebraically and returns `64 * P(final position)`. The
[unit tests](test_spokes.py) construct a successor table, check that
it is a single cycle and follow all the links to verify each endpoint.
All four unrolls at a fixed width and extent have identical outputs.
The tests also inspect the dispatch table and loop bodies in the ELF
so a jump to the wrong unroll cannot pass on output alone.

The setup takes `28 + 15 * N + 23` instructions. Each loop starts on
a 128-byte boundary. With `U` loads per iteration the program executes
`786456 / U` iterations of `U + 2` instructions, a jump and 16 final
instructions.

| Loads per iteration | Iterations | Instructions at 256 KiB | 2 MiB | 16 MiB |
| ---: | ---: | ---: | ---: | ---: |
| 3 | 262,152 | 1,372,268 | 1,802,348 | 5,242,988 |
| 6 | 131,076 | 1,110,116 | 1,540,196 | 4,980,836 |
| 12 | 65,538 | 979,040 | 1,409,120 | 4,849,760 |
| 24 | 32,769 | 913,502 | 1,343,582 | 4,784,222 |

The [registration](spokes-inputs.json.gz) compares 18 adjacent
unrolls, six pairs of extreme unrolls, 12 changes of lane count
and 16 adjacent extents. Changing the unroll removes loop overhead.
A real processor can also react to code layout and branch frequency.
Compare the change in each estimate with the corresponding native
ratio. Whole-program timings include setup, page faults and output,
so the ratios can understate differences in the loop itself.

## Replay

The [four-treatment schedule](assembly_clock.py) balances unroll
positions and neighbors within each extent and lane count. On each
CPU the [child timer](TRIAL_CLOCK.md) measures eight native runs
and two runs for each client per input. The 24 inputs across both
CPUs yield 576 launches, including 192 metered runs.

```sh
python3 -B -m unittest experiments.locality.test_spokes
python3 -B -m experiments.locality.spokes
```

## Depth on the registered walks

The [direct capture](spokes.json.gz) shows a speedup for three
lanes at every extent and unroll. The one-lane native median was
at least 1.25× the three-lane median on both CPUs in all 12 pairs.
Depth picked the faster width in all 12, including the nine where
the native ranges were disjoint on both CPUs. Four of the 12 speedup
ratios were within a factor of 1.30 on both CPUs.

The table gives the 16 MiB results in milliseconds. Native times are
medians of eight runs on CPU 0 / CPU 2. For each input all four
Depth readings across the two CPUs agreed exactly.

| Loads per iteration | Native one lane | Depth one lane | Native three lanes | Depth three lanes |
| ---: | ---: | ---: | ---: | ---: |
| 3 | 84.27 / 73.51 | 41.57 | 15.28 / 22.68 | 17.82 |
| 6 | 71.75 / 64.92 | 32.44 | 13.27 / 15.03 | 19.37 |
| 12 | 78.03 / 67.49 | 28.64 | 14.82 / 14.15 | 18.31 |
| 24 | 77.79 / 63.27 | 26.79 | 12.13 / 12.22 | 16.60 |

For one lane at 16 MiB, changing from 3 to 24 loads per iteration
gave a native speedup of 1.08× / 1.16×. Depth predicted 1.55×.
Its `load_delay_x4` fell from 615,006 to 391,642 despite the
identical sequence of pointer reads. For three lanes the native
speedup was 1.26× / 1.86× and Depth predicted 1.07×.

Across all sizes, none of the 18 adjacent unroll comparisons had
disjoint native ranges on both CPUs in the same direction. The two
native medians agreed on a winner in 12 pairs and Depth reversed
six of those. The ratios still fell within a factor of 1.30 on both
CPUs in 17 of 18 pairs. For the 16 changes between adjacent table
sizes, Depth correctly predicted a slowdown every time. None of the
16 ratios met the same 1.30× criterion. Six of the 24 individual
times did.

## Cursors and the unroll

The same 16 MiB serial walk measured 70.69, 65.72, 65.74 and 66.55
ms on CPU 0 under [Cursors](CURSORS.md). The three-lane versions
measured 18.03, 19.40, 18.41 and 16.82 ms. The unroll no longer
turns a fixed walk into an apparent 1.55× speedup. Both repeats
on each CPU keep the first and last serial unrolls within 15% of
one another. They also put the largest three-lane unroll below
half the corresponding serial cost.
