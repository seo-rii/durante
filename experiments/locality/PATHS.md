# Counting paths on a square grid

How does a single reading reflect the dependency between adjacent cells?
Both [solutions](paths.cpp) update exactly N² interior cells, with one
modular addition per cell. The innermost loop of the row traversal carries
a value into the next iteration. The diagonal traversal updates independent
cells within each diagonal.

## Problem

Read an ASCII integer N with 0 ≤ N ≤ 6,144. Start at (0, 0) and take
unit steps right or up until reaching (N, N). Print the number of
possible paths modulo 1,000,000,007 followed by LF. The empty path is the
unique solution when N is zero. For N = 2, there are six orders for two
right steps and two up steps.

The [oracle](paths.py) chooses N positions for the right steps among all
2N steps. It computes the exact binomial coefficient before reducing it.

## Traversals

On the axes each point has one path. Every interior point has predecessors
immediately below it and immediately to its left. Their path counts add.
The largest sum of two residues is 2,000,000,012, which fits in an unsigned
32-bit integer. At most one subtraction restores the residue.

* `row` overwrites one row in place, reading the value below each point
  and carrying the updated value at the left.
* `diagonal` alternates two arrays. On a diagonal with x + y = d ≤ N,
  the endpoints lie on the axes. Interior entry i uses entries i − 1 and
  i from the preceding diagonal. When d > N, the minimum x increases
  by one, so entry i uses entries i and i + 1. The two sets of diagonals
  perform N(N − 1)/2 and N(N + 1)/2 additions respectively.

At most 49,160 bytes of path counts are live. The diagonal traversal has
two input streams overlapping by one element, changes loop length at each
diagonal, and may allow vectorization. The experiment includes all of
these effects and compiler choices.

## Cases

| N | Interior cells | Answer |
| ---: | ---: | ---: |
| 2,048 | 4,194,304 | 7,047,899 |
| 4,096 | 16,777,216 | 581,365,164 |
| 6,144 | 37,748,736 | 875,839,796 |

Each input runs through both methods built by GCC and Clang as static
C++20 at `-O2`. Six comparisons change only the method and eight change
only N between consecutive sizes. Each of the 12 executable and input
pairs has eight native child launches and two launches per client on
each CPU. Run the correctness checks from the Durante root with
`python3 -B -m unittest experiments.locality.test_paths`.
