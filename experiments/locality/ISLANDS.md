# Counting connected land cells

Each input has exactly half land. Can one observation follow the effect
of joining the land into one component, long strips or individual cells?
A queue and a disjoint-set forest do different work on each layout.

## Problem and solvers

Read an unsigned little-endian 32-bit side length n, then n² bytes in
row-major order, with no trailing bytes. A 1 means land and a 0 means
water. Print the number of four-neighbor land components followed by LF.
The solvers accept 1 through 1,856 for n.

Both [C++](islands.cpp) and [Rust](islands.rs) store a padded grid with
a one-cell water boundary. BFS clears land when it enters a reusable queue.
The other implementation counts land cells and subtracts one for every
successful union with an upper or left neighbor. It attaches smaller
trees to larger ones and shortens paths during lookup.

GCC uses C++20, `-O2` and static linkage. Rust uses the 2024 edition,
`-O` and its default linkage. A build comparison covers the entire
program, including startup, input, allocation and library behavior.

## Registered inputs

The [generator](islands.py) crosses sides 896, 1,280 and 1,856 with four
layouts. It computes the answer by depth-first search on an unpadded
grid with explicit boundary checks. The [tests](test_islands.py) check
that answer against component merging on all 530 grids of side 1 to 3,
then reproduce the full registration.

| Layout | Construction | Components |
| --- | --- | --- |
| solid | Left half set | 1 |
| stripes | Every other row set | n / 2 |
| checker | Alternating colors | n² / 2 |
| shuffled | Seeded shuffle of n² / 2 ones and the same number of zeros | Computed per grid |

## Comparisons

Use the [common protocol](TRIALS.md) on all 48 build/input combinations.
There are 768 native and 384 metered runs in this panel. Compare the
disjoint-set solver with BFS in 24 pairs. Compare each other layout with
solid in 36 pairs and adjacent sizes in 32 pairs. The 24 comparisons of
Rust with GCC hold the method and input constant. The
[transfer report](TRIAL_REPLAY.md) uses the first execution of each
program and the seven remaining native executions per core.
