# Counting distinct subset sums

Given n nonnegative weights, count the distinct positive totals at most
L obtainable by choosing any subset of the n items. Each position can
be used once, even when several weights are equal. Input contains n
and L followed by n decimal integers. The count n is at most 448.
Weights and L range from 0 to 65,599. Print the answer and a newline.
For weights 1, 63 and 64 with L = 65, the possible positive totals
are 1, 63, 64 and 65. The two ways to make 64 contribute one total.

## Representations

Both [C++](reach.cpp) and [Rust](reach.rs) build two solutions.
Initially only sum zero is reachable. For each item of weight w,
retain the old sums and add w to each of them. Scanning down from
the high end preserves the previous states needed by that iteration.
Both implementations process every item and remove sum zero from
the final count.

* **Byte** keeps one byte per sum. At each destination i from L down
  to w it takes the bitwise OR with the byte at i − w.
* **Word** keeps one bit per sum. Writing w = 64q + r gives a shift
  by q words and r bits. With r = 0 each update needs one source word.
  Otherwise it merges a left shift with the carry from the preceding
  word where available. This separate path avoids shifting by 64.
  Higher sums cannot feed lower sums, so the final word needs masking
  only before counting the set bits.

## Controlled inputs

The [generator](reach.py) starts with seven pairs of weight 64k for
each k from 1 to 32. Each pair either stays aligned or changes to
64k − 1 and 64k + 1. All four layouts use a common initial shuffle
with seed `0xF30A26D1`. Each input has 448 four-digit fields summing
to 473,088. Changing L keeps every weight in its original position.

| Layout | Pairs changed | Switches between whole and split shifts | Answer at L = 65,573 |
| --- | --- | ---: | ---: |
| Aligned | None | 0 | 1,024 |
| Skew | All | 0 | 63,494 |
| Mixed | Even k | 218 | 61,385 |
| Grouped | Even k, aligned items first | 1 | 61,385 |

Grouped is a stable partition of mixed. These two inputs have the
same answer, the same counts of each type of shift and the same
number of state updates. The order of accesses and intermediate
reachable sums can change.

At each size the byte loop performs exactly 448(L + 1) − 473,088
updates because all weights fit. The word loop updates
⌊L / 64⌋ + 1 − ⌊w / 64⌋ words for weight w. Each changed pair adds
one destination word across the two items. These counts describe
the algorithms before compiler transformations.

| L | Valid bits in final word | Byte updates | Aligned word updates | Skew word updates | Mixed or grouped word updates |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 8,191 | 64 | 3,196,928 | 49,952 | 50,176 | 50,064 |
| 32,768 | 1 | 14,207,424 | 222,432 | 222,656 | 222,544 |
| 65,573 | 38 | 28,904,064 | 451,808 | 452,032 | 451,920 |

## Checks and comparisons

The Python oracle shifts one arbitrary-precision integer and masks it
after each item. The [tests](test_reach.py) compare it with direct
enumeration of every subset of 1,555 short lists at 13 limits. They
also check each native build on 15 small or boundary cases, all four
layouts at the first size and ten malformed inputs.

The [common schedule](walk_measure.py) covers 48 executable and input
pairs, 768 native runs and 384 metered runs. The 24 method comparisons
use word divided by byte. The 36 layout comparisons use skew divided
by aligned, mixed divided by aligned and grouped divided by mixed.
There are 32 adjacent-size comparisons. A separate 24 comparisons
pair Rust with GCC on the same method and input.
