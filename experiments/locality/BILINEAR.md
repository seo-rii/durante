# Dense matrix products and row stride

Read three unsigned decimal integers N, P and S. N is a dimension
from 1 through 512, P is 0 or 1, and S is a 32-bit seed. Construct
two N × N matrices A and B in row order. A uses offsets 0 through
N² − 1. B uses offsets N² through 2N² − 1. At logical offset t,
compute the entry with unsigned 32-bit operations.

```text
x = (S + t) × 0x9e3779b9
x = (x XOR (x >> 16)) × 0x85ebca6b
entry = x XOR (x >> 13)
```

Use N + P words per physical row of B, leaving P words unused.
A and C have packed rows. Changing P preserves every logical entry.

Compute C = AB modulo 2³². With indices starting at zero, print
the sum of (2i + 1)(2j + 3)Cᵢⱼ over all cells, then the sum of
the diagonal of C. Reduce each sum modulo 2³² and separate the
decimal results by a space. End the line with a newline. For example,
`3 1 4294967295` gives `642756797 917664470`.

## Access patterns

The [C++](bilinear.cpp) and [Rust](bilinear.rs) builds each materialize
C and perform N³ multiply-adds on matrix entries. The **dot** loop
takes one row of A and one column of B for each output cell. The
**row** loop adds a scaled row of B to one row of C at a time.
At N = 512 the dot loop steps through B in increments of 2,048 or
2,052 bytes. The row loop accesses consecutive words in both cases.
These layouts test whether the meter distinguishes two access
patterns with the same arithmetic and answers.

The [oracle](bilinear.py) takes quadratic time. It forms one weighted
sum for each column of A and each row of B. The dot product of these
two vectors gives the first answer by associativity. The second is the
sum of AᵢₖBₖᵢ over all i and k. Python integers retain full precision
until the two final reductions. The [tests](test_bilinear.py) also
form complete products directly on small inputs, including odd row
lengths and seeds that wrap within the generator.

## Registered inputs

S is 3,493,492,193. Each answer is shared by P = 0 and P = 1.

| N | Multiply-adds | Weighted sum | Trace |
| ---: | ---: | ---: | ---: |
| 96 | 884,736 | 737,948,429 | 2,546,131,621 |
| 256 | 16,777,216 | 3,376,848,487 | 2,484,422,197 |
| 512 | 134,217,728 | 3,836,866,632 | 2,295,993,269 |

Four builds and six inputs give 12 method comparisons, 12 padding
comparisons and 16 adjacent size comparisons. The [schedule](walk_measure.py)
uses eight native runs and two runs per client for each build and input
on each CPU. Matrix generation and both checksums are part of each run.

## A layout effect that survives a compiler change unevenly

For N = 512, padding reduced native Rust dot-product medians from
241.58 and 245.16 ms to 103.95 and 93.69 ms. The Rust loop multiplies
four elements per trip in this build. For GCC the two native changes
were smaller, from 225.48 and 214.48 ms to 200.95 and 148.37 ms.
The first [Traversal](TRAVERSAL.md) Rust estimates were 107.42 and
108.26 ms for packed and padded layouts. The GCC estimates were
201.00 and 202.17 ms. The [column controls](COLUMNS.md) remove
multiplication and hold the work and data values fixed.

With [Layout](LAYOUT.md), the first Rust estimates on CPU 0 changed
from 194.80 to 84.38 ms with padding. GCC changed from 201.00 to
142.74 ms. The same read-stride rules apply to both compilers.
These inputs informed the change.
