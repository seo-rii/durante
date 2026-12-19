# Greatest common divisors in a batch

How does a single CPU estimate respond when the same answers take
different numbers of divisions or subtractions? Each input layout
keeps every individual GCD, field width and output byte fixed at
the same size. A separate size comparison extends each input sequence.

## Problem and solvers

Read an integer n from 1 through 65,536 and n pairs of positive
32-bit unsigned integers. Fields use ASCII decimal with optional
leading zeros and whitespace separators. The complete input fits
within 2 MiB. Print the sum of i × gcd(aᵢ, bᵢ) for i from 1 through n,
followed by LF. The maximum sum is 9,223,512,772,195,614,720 and fits
in an unsigned 64-bit integer. With pairs (120, 36) and (7, 35) the
answer is 12 + 2 × 7 = 26.

Both [C++](divisor.cpp) and [Rust](divisor.rs) read the input into a
buffer and update a running sum. Each builds two ways.

* Euclid replaces (a, b) with (b, a mod b) until b is zero.
* Binary GCD removes the common power of two, reduces each operand
  to its odd part and subtracts the smaller from the larger. The last
  subtraction gives zero. Restoring the common factor gives the GCD.

GCC compiles static C++20 at `-O2`. Rust uses edition 2024, `-O` and
default linkage. The two methods in one language use the same parser.
Reading and parsing cost contribute to the end-to-end comparison.

## Matched inputs

The [generator](divisor.py) selects a sequence of common factors f
from 1 through 2,047 using seed `0x379C24A1`. The sequence is shared
across layouts and extends from 4,096 to 16,384 to 65,536 terms.
A separate random stream supplies coprime multipliers x and y.
The input contains (fx, fy) as two ten-digit fields on each line.
Python's `math.gcd` computes the answer from the actual operands.

| Layout | Multipliers | Remainders at n = 65,536 | Subtractions at n = 65,536 |
| --- | --- | ---: | ---: |
| Shift | A power of two from 2¹⁵ through 2²⁰ and 1 | 65,536 | 65,536 |
| Neighbors | A random 21-bit x and x−1 | 131,072 | 1,015,986 |
| Random | Two random 21-bit integers, retaining coprime pairs in descending order | 844,292 | 1,014,696 |
| Fibonacci | Consecutive Fₖ and Fₖ₋₁ with 25 ≤ k ≤ 31 and F₀ = 0, F₁ = 1 | 1,703,719 | 880,013 |

Each column counts one operation per iteration of its source algorithm.
For example, neighbors and random differ by over sixfold in remainder
count and less than 0.2% in subtraction count. The maximum-size inputs
each have 1,441,798 bytes and yield 2,193,296,120,362.
The [tests](test_divisor.py) reconstruct these operation counts,
verify all individual GCDs against the seeded factors and check all
four executables on small valid and malformed inputs.

## Comparisons

The [common schedule](walk_measure.py) uses 48 cases with 768 native
launches and 384 metered launches across two cores. Compare binary
against Euclid within each compiler on 24 pairs. The 36 layout
comparisons follow consecutive rows of the table. Another 32 pairs
compare consecutive sizes at a fixed layout and build. Each of the
24 Rust versus GCC pairs holds the method and input constant.
