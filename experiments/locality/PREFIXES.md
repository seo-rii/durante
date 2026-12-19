# Count distinct binary prefixes

See the [installed worker comparison](V15R1.md#rechecking-the-five-largest-remaining-errors)
and the [copied row experiment](ROWS.md) for the Rust trie's change
in cost as the key width grows.

Read three unsigned decimal integers `N B S`. N is between 0 and
262,144 inclusive, B between 1 and 32, and S fits in 32 bits.
For each of N keys, first update S to (1,664,525 × S + 1,013,904,223)
modulo 2³². Take the high B bits of S and prepend 32 − B zeros.
Print the number of distinct **nonempty** prefixes of the resulting
32-bit strings, followed by a newline.

For `3 1 0`, the three high bits are 0, 0 and 1. The keys share 31
nonempty prefixes and have two distinct full-length strings. Print
`33`. With no keys the answer is zero.

## Two algorithms

The [C++](prefixes.cpp) and [Rust](prefixes.rs) implementations use
the same input order.

* **Trie** inserts one key at a time from the most significant bit.
  A new non-root node counts one previously unseen prefix.
* **Sorted** sorts the unsigned keys and counts 32 for the first key,
  if any. Each subsequent key shares its longest existing prefix with
  its immediate predecessor. The number of new prefixes is the bit
  length of their XOR. Equal adjacent keys add zero.

The [independent reference](prefixes.py) counts the set of full keys
and then the distinct strings remaining after each of 31 truncations.
The [tests](test_prefixes.py) also enumerate small cases as strings.

## Input pairs

Each build processes 1,024, 16,384 and 262,144 keys with B at 12
and 32. Both inputs take the same number of trie steps. At the largest
size the narrow keys fill all 4,096 leaves and use 8,210 nodes besides
the root. Wide keys need 3,961,163. These inputs vary duplicates and
the memory footprint together. Compare each algorithm across widths
as well as the two methods on identical data.

## First measurement with [Branches](BRANCHES.md)

Branches got all seven clear worker orders. Yet at 262,144 keys the
Rust trie became cheaper in the estimate when the width rose from
12 to 32 bits. The native cost rose by 6.19× on CPU 0 and 2.50× on
CPU 2. The table shows the later worker means and first estimates
for the Rust builds, in milliseconds.

| Width | Method | CPU 0 | CPU 2 | Branches on CPU 0 | Branches on CPU 2 |
| ---: | --- | ---: | ---: | ---: | ---: |
| 12 | Trie | 30.059 | 30.289 | 20.084 | 20.084 |
| 12 | Sorted | 11.201 | 11.341 | 5.266 | 5.265 |
| 32 | Trie | 186.084 | 75.754 | 14.535 | 14.531 |
| 32 | Sorted | 11.935 | 8.726 | 6.833 | 6.841 |

Across compilers, seven of 12 method ratios and none of 24 individual
times were within a factor of 1.30 on both CPUs. The [direct runs](TRIAL_CLOCK.md)
gave 7/7 clear orders, 6/12 ratios and 8/24 times.
