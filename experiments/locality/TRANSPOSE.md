# Transpose a dense rectangular matrix

The same logical matrix can take different times to transpose depending
on the distance between successive reads. Can the meter detect a change
from one extra word per row? Does copying a tile at a time reduce the
effect?

## Problem

Read four unsigned decimal integers R, C, P and S. R and C lie between
1 and 2,048 inclusive, P is 0 or 1 and S fits in 32 bits. Generate an
R by C matrix in row order. Before writing each element, add
2,654,435,761 to S modulo 2³² and store the new S. Each row has P
unused words at the end. Skip them without changing S.

Transpose the matrix into C rows of R words with no padding. Number the
resulting values from 1 in row order. Print the sum of each value times
its position, modulo 2⁶⁴, in decimal followed by a newline.

For example, `2 3 0 0` and `2 3 1 0` both give `47892849014`. The first
row of the transpose contains 2,654,435,761 and 2,027,808,452.

## Programs and oracle

The [C++20](transpose.cpp) and [Rust 2024](transpose.rs) programs each
allocate two arrays, generate the source matrix, copy its transpose and
compute the checksum from the destination. The plain method reads a
source column at a time and writes the corresponding contiguous row. The
blocked method does the same traversal within each 32 by 32 tile. It
clips tiles at the matrix edges. All four [builds](transpose.py) include
allocation, generation, copying and the final reduction.

The Python oracle visits cells in source order. It derives each value
from the source index and weights it by the corresponding destination
position. It uses unbounded accumulation and reduces the result once.
The [tests](test_transpose.py) separately build and transpose small
matrices, including partial tiles, single rows and columns, and a
checksum that exceeds 64 bits.

## Registered comparisons

For S = 1,123,093,411, each shape has one case at each padding.
All six inputs fit in a single line.

| Rows × columns | Logical elements | Bytes between source rows at P = 0 / P = 1 |
| --- | ---: | ---: |
| 192 × 256 | 49,152 | 1,024 / 1,028 |
| 768 × 1,024 | 786,432 | 4,096 / 4,100 |
| 1,536 × 2,048 | 3,145,728 | 8,192 / 8,196 |

The 12 method pairs keep compiler and input fixed. The 12 stride pairs
keep build, matrix values, dimensions and checksum fixed. Padding also
slightly increases the allocation. The 16 adjacent size pairs keep
build and padding fixed. The data alone cannot identify a particular
cache or page translation as the cause of a timing difference.

Run the tests from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_transpose
```

## Recorded results

On the largest matrix the GCC plain loop took 28.203 and 29.115 ms
without padding and 17.866 and 18.222 ms with one extra word per
row. These are the later medians on CPUs 0 and 2. Both [Rotation](ROTATION.md)
and [Traffic](TRAFFIC.md) predicted 30.084 and 28.399 ms respectively
on CPU 0. Padding reduced the estimate by about 6% and the
measured time by more than 36%.

Both candidates selected the faster method for all three clear
direct gaps and matched 11/12 method ratios within a factor of 1.30.
Only 5/24 individual times met that bound. All four estimates stayed
within 1% on 23/24 cases with Rotation and 24/24 with Traffic.
Both candidates matched 176/179 unanimous worker decisions on each
CPU. See [the access study](ACCESS.md) for the replay.
