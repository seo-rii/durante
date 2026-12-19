# Counting primes with two sieve layouts

Read one decimal integer n from 0 to 80,000,000. Print the number of
primes less than or equal to n and a newline. For n = 11 the answer
is 5. Both zero and one have answer 0.

## Same crossings in a different order

Both [C++ solutions](primes.cpp) count 2 separately. Slot i represents
the odd integer 2i + 3. For each odd prime p up to ⌊√n⌋, crossing
starts at slot (p² − 3) / 2 and advances by p slots. This visits the
odd multiples starting at p², since any smaller composite multiple has
a smaller prime factor.

* **Plain** uses one byte per odd candidate in the entire interval. It
  processes one prime at a time and sums all surviving bytes at the end.
* **Segment** first sieves through ⌊√n⌋ to identify the factors. It
  reuses a 32,768-byte buffer for successive ranges of odd candidates.
  Each factor remembers the next slot to cross in global coordinates.
  Only valid bytes in the last partial range contribute to the sum.

The two main passes make the same number of attempted crossings,
including repeated writes to the same composite. A prime p contributes
1 + ⌊(n − p²) / (2p)⌋ attempts. Segment also pays for the small sieve,
factor bookkeeping and switching ranges. The table excludes that
extra work. Attempt counts describe the algorithms before compilation.

| Limit | Plain bytes | Segments | Attempts in main pass | Prime count |
| ---: | ---: | ---: | ---: | ---: |
| 4,000,000 | 1,999,999 | 62 | 3,446,527 | 283,146 |
| 25,000,000 | 12,499,999 | 382 | 23,041,129 | 1,565,927 |
| 80,000,000 | 39,999,999 | 1,221 | 76,513,569 | 4,669,382 |

## Independent answers

The [Python oracle](primes.py) keeps one count C(q) for each distinct
positive quotient q = ⌊n / d⌋. This takes at most 2⌊√n⌋ entries.
Initially C(q) = q − 1 counts all integers from 2 through q. Before
step p, all composites with a smaller least prime factor have already
been removed. Proceed only when C(p) exceeds C(p − 1), which identifies
p as prime.

For each q ≥ p², remove composites whose least prime factor is p.
Such a composite is p times a surviving number from p through ⌊q / p⌋.
Its contribution to the old count is C(⌊q / p⌋) − C(p − 1). Descending
q order preserves the smaller entries until they are consumed.
All needed arguments are present since ⌊⌊n / d⌋ / p⌋ = ⌊n / (dp)⌋
and the table includes every integer through ⌊√n⌋.

The [tests](test_primes.py) compare the oracle with trial division
through 1,024 and check all three larger answers. Each build runs on
small inputs, values around odd prime squares and segment boundaries,
one million, and malformed inputs. Full-size executable checks are
part of registration.

## Schedule

GCC and Clang each compile both solutions as static C++20 programs
at `-O3`. The [shared schedule](walk_measure.py) covers 12 executable
and input pairs, 192 native runs and 96 metered runs across two CPUs.
Six comparisons use segment divided by plain. Eight compare adjacent
limits for a fixed executable. Another six pair Clang with GCC on the
same method and input.
