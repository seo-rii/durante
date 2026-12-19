# Making one square per day

Does a meter see the cost of waiting for yesterday's square root?
The reuse policy makes the next area depend on the previous root.
The discard policy allows a CPU to overlap roots on successive days.

## Problem

Read four ASCII integers N, S, A and R. There are N days. The initial
state is S and the initial inventory is empty. Each day, in this order,

1. Receive 2²⁸ + state unit tiles.
2. Build the largest filled square that fits the inventory. If its
   side is k, use k² tiles and add k to the answer.
3. Keep the unused tiles if R = 1. Discard them if R = 0.
4. Replace state with (A × state + 1) modulo 2²⁹.

Print the sum of all side lengths in decimal followed by LF. The
bounds are 1 ≤ N ≤ 500,000, 0 ≤ S, A < 2²⁹ and R in {0, 1}.

For input `2 32768 0 1`, day one provides 16,385² − 1 tiles. A side
of 16,384 leaves 32,768 tiles. Day two provides 16,384² + 1 new tiles,
so the inventory reaches exactly 16,385². The answer is `32769`.
Changing R to zero gives `32768`.

## Two ways to take the root

Both versions of [newton.cpp](newton.cpp) use a binary64 estimate x
of the square root of today's inventory T. One uses `std::sqrt`. The
other starts at 32,768 and applies x ← (x + T/x)/2 four times. Both
truncate x, subtract one if the resulting square is too large, then
add one if the next larger square fits. These checks matter. With
T = 16,385² − 1 the four updates still give a truncated value of 16,385.

The reuse decision selects a loop once, outside the day loop. In both
builds the multiplier comes from stdin. With the registered static
C++20 commands at `-O2`, disassembly of `main` on this host showed the
following per policy.

| Compiler | Newton calculation | Library expression |
| --- | --- | --- |
| GCC | One `divsd` in the four-step loop | Call to `__sqrt` |
| Clang | Unrolled updates with three `divsd` instructions | One `sqrtsd` |

Division by the initial power of two can become multiplication. The
remaining Newton divisions depend on the preceding updates. These
comparisons include the compiler's loop structure, function calls,
integer corrections and the recurrence that generates the input.

## Bounds and termination

Assume the preceding day left at most 65,534 tiles. Then
2²⁸ ≤ T ≤ 3 × 2²⁸ − 1 + 65,534 < 2³⁰. Hence the exact side k is at
most 32,767 and T − k² ≤ 2k ≤ 65,534. This also holds on the first
day, which starts empty. The largest possible total fits in 64 bits.
The state update stays below 2⁵⁸ before reduction. The estimate and
both neighboring squares used for corrections fit in 32 bits.

Write r = √T and f(x) = (x + T/x)/2. In exact arithmetic the ratio
(x − r)/(x + r) starts between zero and 1/3. Each update squares this
ratio. After four steps the absolute error is bounded by
2r/(3¹⁶ − 1) < 0.002.

For round-to-nearest binary64, T is exact. On the interval
[r/2, 2r + 1], the quotient is at most 65,536 and the sum is below
2¹⁸. Division and addition together introduce less than 10⁻⁹ absolute
error per update. Halving is exact in this range. Since
r ≤ f(x) ≤ 2r + 1/2, all four rounded iterates stay in the interval.
The absolute derivative of f there is at most 1.5, giving less than
10⁻⁸ additional error across four steps. A correctly rounded square
root is also within one unit. Each truncated estimate therefore
differs from the integer floor by at most one. Two integer comparisons
suffice and the number of operations is bounded even at an exact square.

## Inputs and checks

The [generator](newton.py) uses S = 0, with A = 1 for consecutive
supplies and A = 1,664,525 for mixed supplies. It takes each prefix
length with both policies. Only the four input integers need parsing.

| Days | Ordered, discard | Ordered, reuse | Mixed, discard | Mixed, reuse |
| ---: | ---: | ---: | ---: | ---: |
| 65,536 | 1,073,774,591 | 1,073,807,356 | 1,501,613,700 | 1,501,647,194 |
| 196,608 | 3,221,716,937 | 3,221,815,220 | 4,505,635,186 | 4,505,735,830 |
| 393,216 | 6,444,613,126 | 6,444,809,656 | 9,013,505,175 | 9,013,706,538 |

The Python oracle uses integer square roots. The [tests](test_newton.py)
also search an integer square table and track cumulative deliveries and
consumption. They check all four executables on all 12 inputs, additional
seeds and sizes, perfect squares and their neighbors, malformed input,
the comparison axes and the [two CPU schedules](TRIALS.md).

```sh
python3 -B -m unittest experiments.locality.test_newton
```
