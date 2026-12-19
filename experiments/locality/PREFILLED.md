# Repeated station charges

Two solvers visit the same stations in the same order. The eager solver
fills a table before the first visit. Its later random updates should
not incur the cost of allocating the same pages again. The lazy solver
asks for zeroed memory and can pay that cost on the first visits.

## Problem

Read three unsigned decimal integers N, V and S. There are 1 to
16,777,216 stations, 1 to 524,288 visits and a seed 0 ≤ S < 2³².
Station i starts at a tariff of 7i + 11 for 0 ≤ i < N.

Set the state to S. On each visit, replace it with
(22,695,477 × state + 1) modulo 2³². The station index is the integer
part of state × N / 2³² using the full product. Pay the station's current
tariff, then increase it by one. Print the total paid followed by a newline.

For input `4 7 0` the stations are 0, 0, 2, 2, 0, 2, 2. The charges
are 11, 12, 25, 26, 13, 27, 28 and the answer is `142`.

## Solvers and checks

The [C++20](prefilled.cpp) and [Rust](prefilled.rs) programs allocate
N 32-bit entries and accumulate a 64-bit total. The `eager` builds
store all N starting tariffs and then increment those entries. The
`lazy` builds use `calloc` or a zeroed vector to store visit counts and
add the starting tariff on each visit.

The [oracle](prefilled.py) groups visits by station. A station visited
r times contributes r times its starting tariff plus one unit for
each unordered pair of visits. The [tests](test_prefilled.py) check
this identity against direct simulation, cover malformed inputs and
compare all four builds with exact outputs. Run from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_prefilled
```

## Registered comparisons

The three [registered inputs](prefilled-inputs.json.gz) share V of
262,147 and S of 1,914,417,937. Larger tables use more high bits of the
same states. Visits reach every 4 KiB block when counted from the
start of each table, even when most entries remain untouched.

| N | Table size | Distinct stations visited | Blocks visited |
| ---: | ---: | ---: | ---: |
| 4,096 | 16 KiB | 4,096 | 4 |
| 1,048,576 | 4 MiB | 231,964 | 1,024 |
| 16,777,216 | 64 MiB | 260,161 | 16,384 |

These counts describe offsets within the table. Allocation alignment,
memory reuse and page policy determine actual page faults. The eager
builds also perform different arithmetic and generate different loops.
In the registered binaries GCC fills one tariff per store and Rust
uses vector stores for most of the fill.

The 12 executable and input pairs provide six comparisons between
methods at fixed compiler and N, plus eight comparisons between
adjacent table sizes at fixed build. All use the same
[isolated timer](TRIAL_CLOCK.md), including allocation, initialization,
visits, output and cleanup.

## First measurements

At 64 MiB, filling the table first was faster in both native builds.
[Traffic](TRANSFERS.md) chose lazy in both. Times below are milliseconds,
in CPU 0 and CPU 2 order. The native readings are the later direct
medians. Traffic uses the first estimate on each CPU.

| Build | Native | Traffic |
| --- | ---: | ---: |
| GCC eager | 18.42 · 24.61 | 16.07 · 16.07 |
| GCC lazy | 56.38 · 61.16 | 1.50 · 1.50 |
| Rust eager | 15.15 · 16.58 | 51.87 · 51.87 |
| Rust lazy | 58.41 · 62.65 | 50.36 · 50.38 |

The first GCC readings reported zero `load_delay_x4` for both
methods. Rust reported over 740,000 units on each, even after the
eager fill. The estimate needs evidence of both the scattered updates
and any earlier writes to the same pages. Across all sizes Traffic
reversed all four clear direct comparisons and both clear worker
comparisons.
