# Repeat an accumulator program

How much does the order of instructions matter when every operation
depends on the previous result and the frequencies stay fixed?

## Problem

Read `R X CODE` separated by whitespace. R and X are unsigned
decimal integers. R is 1 through 96, and X is the initial value of a
32-bit unsigned accumulator. CODE consists of 1 through 32,768 ASCII
digits from 0 through 7.

Read CODE from left to right R times. Each digit replaces X according
to the table. Arithmetic wraps modulo 2³² and shifts fill with zeroes.
Keep the final X of one pass as the starting X of the next.

| Digit | New value |
| --- | --- |
| 0 | Add 0x9e3779b9 to X |
| 1 | Exclusive OR of X and 0xa5a5a5a5 |
| 2 | Multiply X by 33 |
| 3 | Rotate X left by seven bits |
| 4 | Subtract 0x6d2b79f5 from X |
| 5 | Complement all 32 bits of X |
| 6 | Exclusive OR of X and X shifted right by 16 bits |
| 7 | Reverse the order of the four bytes of X |

Print the final X in decimal followed by a newline. For input
`2 0 5`, the first pass leaves the word 4,294,967,295. The second
pass complements all its bits again, so the answer is `0`.

## Solvers

The [C++](opcodes.cpp) and [Rust](opcodes.rs) programs validate the
entire tape before running it. The switch build selects an operation
with a C++ switch or a Rust match. The table build uses the digit
as an index into a fixed array of eight function pointers. Each
handler takes an unsigned word and returns its replacement.

Inspecting the local builds with `objdump -dC` showed an indirect
jump to inlined operations in both switch builds and an indexed
indirect call to one of eight distinct handlers in both table builds.
The compiler can change this choice. Both variants take O(R × |CODE|)
time and O(|CODE|) storage.

## Matched inputs

The [generator](opcodes.py) starts X at 0x89abcdef. The repeating
tape is 4,096 copies of `01234567`. The shuffled tape takes this same
sequence and shuffles it once with Python's `Random(0x265fe13a)`.
Both programs receive the complete tape on stdin. Each size uses the
same two tapes, changing R to 1, 16 or 96. This gives 32,768, 524,288
or 3,145,728 operations. Every digit accounts for exactly one eighth
of each program.

The [tests](test_opcodes.py) check all eight single instructions,
overflow, state across passes, the histogram, invalid inputs and the
four builds on all six samples. The Python reference truncates an
arbitrary-precision integer to its low 32 bits after every step.
The [schedule](TRIALS.md) compares dispatch methods within each
compiler, both orders at a fixed size and adjacent sizes at a fixed
order. The two methods in both languages use the same
[Branches clock](BRANCHES.md).

## First measurement with [Branches](BRANCHES.md)

The GCC switch took 2.47–2.87 times as long on the shuffled tape as
on the repeating tape at 96 passes. The first estimate rose by just
0.0105 ms. The table gives the later worker means and first estimates
in milliseconds. Both estimates agree at the displayed precision.

| Order | Dispatch | CPU 0 | CPU 2 | Branches |
| --- | --- | ---: | ---: | ---: |
| Repeating | Switch | 13.242 | 12.229 | 4.678 |
| Repeating | Table | 36.889 | 36.011 | 4.363 |
| Shuffled | Switch | 32.660 | 35.060 | 4.689 |
| Shuffled | Table | 31.190 | 30.985 | 4.372 |

Branches reversed three of five clear worker orders. All three came
from the repeating tape in GCC. The charge for [conditional branch
patterns](GATES.md) does not capture this indirect dispatch cost.
Six of 12 method ratios and none of 24 individual times were within
a factor of 1.30 on both CPUs. The [direct runs](TRIAL_CLOCK.md)
gave 3/5 clear orders, 6/12 ratios and 5/24 times.
