# Counting distinct visits

A vertex can be marked with one 32-bit word or with one bit of a
packed table. The word table uses fewer operations per visit. The
packed table uses 32 times less memory. How well does the same
measurement predict which solver is faster as the vertex range grows?

## Problem

Read three unsigned decimal integers N, K and S. The visit count N
is between 1 and 524,288. The number of vertices K is a power of two
between 1 and 16,777,216. The initial state S is between 1 and
4,294,967,295. All bounds are inclusive.

Start with x = S. For each of N visits, update x with the following
xorshift32 operations in order. Keep x as an unsigned 32-bit integer
throughout and discard any bits shifted out of range.

```text
x = x XOR (x << 13)
x = x XOR (x >> 17)
x = x XOR (x << 5)
```

Visit vertex x modulo K after each update. Print the number of distinct
vertices visited, followed by a newline. For example, input `8 8 1`
gives visits 1, 1, 5, 7, 1, 0, 2, 2 and the answer `5`.

## Solvers and checks

The [C++20](visitset.cpp) and [Rust 2024](visitset.rs) solvers both
count first visits as they generate the stream. The `word` method
reads and sets a 32-bit value at index v. The `packed` method tests
and sets bit v modulo 32 of word ⌊v / 32⌋. Both request zeroed storage
through `calloc` or `vec![0u32; words]` and leave page allocation to
the runtime and OS. Measurement includes allocation, stream generation,
processing, cleanup and output.

The [Python oracle](visitset.py) computes the size of a set of visited
IDs. The [tests](test_visitset.py) also use a list of previously visited
vertices on tiny inputs, exercise bits 31 and 32, and check the exact
output of every registered build. Run from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_visitset
```

## Registered comparisons

All cases use seed 3,442,517,205. A run with 65,536 visits is a prefix
of the run with 524,288 visits at the same K. Increasing K reveals
additional low bits of the same stream of states.

| Vertices | Word table | Packed table | Distinct at 65,536 | Distinct at 524,288 |
| ---: | ---: | ---: | ---: | ---: |
| 4,096 | 16 KiB | 512 B | 4,096 | 4,096 |
| 262,144 | 1 MiB | 32 KiB | 58,032 | 226,551 |
| 16,777,216 | 64 MiB | 2 MiB | 65,436 | 516,195 |

The six inputs and four builds give 24 cases. The 12 method comparisons
hold compiler, N and K fixed. Another 16 comparisons increase K one
step for each build and N. The 12 size comparisons increase N eightfold
at fixed build and K. All cases use the same [isolated timer](TRIAL_CLOCK.md).

As K increases, both the allocation size and the number of first visits
change. Elapsed CPU time alone cannot distinguish page allocation,
cache effects and the cost of testing and setting a bit.

## First measurements

With 16,777,216 vertices and 65,536 visits, the packed table won on
both CPUs with both compilers. The following milliseconds compare
the later direct medians with the first [Traffic](TRANSFERS.md)
estimates, in CPU 0 and CPU 2 order.

| Build | Native | Traffic |
| --- | ---: | ---: |
| GCC word | 50.46 · 54.74 | 1.37 · 1.37 |
| GCC packed | 2.69 · 3.10 | 1.35 · 1.35 |
| Rust word | 50.26 · 54.52 | 2.00 · 2.00 |
| Rust packed | 3.07 · 3.05 | 3.45 · 3.45 |

GCC retained the correct order with a very small predicted gap.
Rust reversed it. Across all cases Traffic got six of eight clear
direct comparisons and three of five clear worker comparisons
right. It missed all 12 comparisons where the worker accepted only
one method at a given limit. Counting how often it chose the faster
solver alone would conceal the size of the error.
