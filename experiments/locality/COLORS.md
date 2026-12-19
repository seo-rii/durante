# Count matching colors across two lists

Two teams each bring N cards. Count pairs of cards of the same color,
one card from each team. Cards at different positions count separately.
If a code occurs three times in the first list and twice in the second,
it contributes six pairs.

## Input and output

Read four unsigned decimal integers `N K D S`. Each list has 1 to
262,144 cards. The palette has K ranks from 0 through K − 1, with
1 ≤ K ≤ 4,096. The distance D between successive codes is from
1 to 1,024. S is a 32-bit seed.

Generate all N cards of the first team followed by all N cards of the
second. Carry the state across the boundary. For each card set
S to (1,664,525 × S + 1,013,904,223) modulo 2³². Compute the rank
as ⌊S × K / 2³²⌋ and multiply it by D to obtain the color code.
Print the pair count in decimal followed by a newline. At K = 1 all
N² pairs match. The largest possible answer is 68,719,476,736.

For `6 4 3 0`, the two lists are `0 3 9 6 3 6` and `3 6 6 6 9 6`.
The three shared colors contribute 2, 8 and 1 pairs. Print `11`.

## Two implementations

The [C++](colors.cpp) and [Rust](colors.rs) programs each support
two methods using the same generator and a 64-bit sum.

* **Histogram** allocates K × 1,024 zero-initialized 32-bit counters.
  It increments the counter indexed by each first-team code and adds
  the corresponding counter for each second-team code.
* **Merge** sorts the two lists independently, then consumes all
  occurrences of the smaller current code in either list. The product
  of the two run lengths contributes to the answer. A code missing
  from one list contributes zero.

The [oracle](colors.py) works on the original ranks. Positive D makes
the mapping injective. For each rank it counts unordered pairs in the
combined list and subtracts pairs within each team. [Tests](test_colors.py)
compare this result with every cross-list pair on small inputs, check
the large single-color answer and exercise malformed inputs on every
build.

## Matched palettes

The six registered inputs use K = 4,096 and S = 3,222,937,638.
At each length the two inputs differ only in D. Every key comparison
and equality has the same outcome, and both runs request a 16 MiB
histogram. Initialization cost may differ between C++ and Rust.

| Cards per team | Dense D | Dispersed D | Matching pairs |
| ---: | ---: | ---: | ---: |
| 4,096 | 1 | 1,024 | 4,032 |
| 32,768 | 1 | 1,024 | 262,593 |
| 262,144 | 1 | 1,024 | 16,782,146 |

The dense palette accesses counters in a 16 KiB region. Dispersed
ranks index counters 4,096 bytes apart. This holds the number of
distinct keys and their frequencies fixed, unlike the earlier
[range-size comparison](PAIRCOUNTS.md), where changing the range
also changed the frequency distribution.
