# Count palindromic substrings

Two strings can have the same length and character counts and still
contain very different numbers of palindromes. How does the order
of letters affect the relative speeds of two ways to count them?

## Problem

Read a single string of 1 to 262,144 lowercase ASCII letters with
an optional final newline. Print the number of nonempty contiguous
substrings that read the same in either direction. Count each
occurrence, including overlaps. For `abba`, print `6` for the four
single letters, `bb` and `abba`. When every letter is the same, all
N(N + 1)/2 substrings qualify. The largest answer is 34,359,869,440.

## Solvers

The [C++](mirrors.cpp) and [Rust](mirrors.rs) implementations each
visit the gaps before letters for even lengths, then the letters
for odd lengths. A radius r counts all palindromes at that center
of the given parity. Sum the radii using a 64-bit integer.

* **Expand** starts with an empty gap or a single letter and compares
  the next two letters until they differ or an endpoint reaches the
  end of the string. For P palindromes it takes O(N + P) time and
  constant extra space.
* **Manacher** saves each radius. For a center inside the palindrome
  that reaches farthest right, reuse the reflected radius up to
  that boundary. Any further successful comparison extends the
  boundary. Each parity takes O(N) time and the passes share one
  array of N radii.

## Independent answers

The [Python oracle](mirrors.py) builds a palindromic tree. On each
appended letter, find the longest palindromic suffix of the new
prefix. Each node links to its longest proper palindromic suffix.
Store the number of nonempty suffixes at a node as one plus the
count at its link. Adding that count for each prefix counts every
occurrence exactly once at its final character. The [tests](test_mirrors.py)
also enumerate every substring of all strings of length one through
seven over three letters.

## Registered cases

Every block of 512 characters contains 128 copies of each of
`a`, `b`, `c` and `d`. In the runs input they appear in that order.
No palindrome crosses a run boundary, since the reverse of each
letter transition is absent. Each run contributes 128 × 129 / 2.
For the shuffled input, the generator starts with the same blocks,
seeds a Python random generator with `0xB7E15162` and shuffles each
block separately. For either order, the shorter strings are prefixes
of the longer ones.

| Length | Shuffled count | Runs count |
| ---: | ---: | ---: |
| 2,048 | 3,342 | 132,096 |
| 32,768 | 54,409 | 2,113,536 |
| 262,144 | 435,816 | 16,908,288 |

Four builds and six strings give 12 method pairs, 12 order pairs
and 16 adjacent size pairs. The [schedule](walk_measure.py) gives
each case eight native runs and two per client on each CPU.

Run the tests and replay the registered capture from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_mirrors
python3 -B -m experiments.locality.mirrors
```

## First measurement with [Branches](BRANCHES.md)

For the longest strings, expanding from every center won on shuffled
letters and Manacher won on runs in both languages. Branches also
switched the winner. In the GCC builds it estimated that runs slowed
Manacher by 38%. The worker means fell on both CPUs. The table gives
those means and the first estimate in milliseconds. Both estimates
agree at the displayed precision.

| Order | Method | CPU 0 | CPU 2 | Branches |
| --- | --- | ---: | ---: | ---: |
| Shuffled | Expand | 4.305 | 5.063 | 2.908 |
| Shuffled | Manacher | 6.432 | 7.505 | 5.088 |
| Runs | Expand | 18.228 | 18.375 | 15.360 |
| Runs | Manacher | 5.792 | 5.852 | 7.045 |

Branches got 5/5 clear worker orders. Eleven of 12 method ratios and
six of 24 durations were within a factor of 1.30 on both CPUs. The
[direct runs](TRIAL_CLOCK.md) gave 7/7 clear orders, 10/12 ratios
and 11/24 durations.
