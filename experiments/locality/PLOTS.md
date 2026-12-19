# Largest empty rectangles in a half-occupied grid

Does changing the positions of the occupied cells change the faster
algorithm, even when every row has the same number of empty cells?

## Problem

Read four unsigned decimal integers `H W M S`. The grid has 1 to 2,048
rows and an even number of columns between 2 and 1,024. M is 0 or 1.
S is a 32-bit seed. Number rows and columns from zero.

Generate the first W/2 cells of each row y. For a column x in that
half, let b = floor(x / 32) and j = x mod 32. The cell is empty if
bit j of word b is set, counting from the least significant bit.

* With M = 0 every word is `0x00ff00ff` when floor(y / 8) is even,
  or `0xff00ff00` otherwise.
* With M = 1 each word equals mix(S + 16y + b). Use unsigned 32-bit
  arithmetic throughout, reducing the input and products modulo 2³².

```text
mix(x)
    x = (x xor (x >> 16)) × 0x7feb352d
    x = (x xor (x >> 15)) × 0x846ca68b
    return x xor (x >> 16)
```

The cell in column x + W/2 is empty exactly when the cell in column x
is occupied. Rectangles may cross the midpoint.

For each row y, let A(y) be the largest area of an axis-aligned empty
rectangle whose bottom edge lies on row y. Print max A(y) and the sum
of (y + 1) × A(y), separated by a space and followed by a newline. For
input `3 4 0 0`, the areas are 2, 4 and 6. Print `6 28`.

## Implementations and independent answers

The [C++](plots.cpp) and [Rust](plots.rs) programs maintain the number
of consecutive empty cells above and including each position.

* **Stack** keeps strictly increasing heights and the leftmost column
  where each height can begin. A shorter bar ends taller rectangles.
  A final zero flushes the stack.
* **Bounds** intersects the left and right boundaries of empty runs
  across the vertical extent of each bar. The width of the resulting
  interval times the bar height gives a candidate area.

Both take O(HW) time and O(W) space. The [Python oracle](plots.py)
intersects whole rows as bitsets, working up from each bottom row.
For each nonempty intersection, the longest run of set bits gives
the maximum width at that height. Each intersection with a one-bit
shift shortens all runs by one. The [tests](test_plots.py) also check
every rectangle in small grids with a separate count of occupied cells.

## Registered inputs

W = 1,024 and S = 1,779,033,703. The tiled mask has a 16-cell empty
run at the midpoint every other band of eight rows. In each paired
input the grid dimensions and the count of empty cells stay fixed.
Generating mixed words also contributes to the measured work.

| Rows | Mask | Maximum area | Weighted sum |
| ---: | --- | ---: | ---: |
| 128 | Tiles | 128 | 463,104 |
| 128 | Mixed | 20 | 103,101 |
| 512 | Tiles | 128 | 7,160,832 |
| 512 | Mixed | 20 | 1,571,417 |
| 2,048 | Tiles | 128 | 113,577,984 |
| 2,048 | Mixed | 22 | 25,535,693 |

Four builds and six inputs give 12 method pairs, 12 mask pairs and
16 adjacent height pairs. The [schedule](walk_measure.py) assigns
eight native runs and two runs per client per CPU to every case.

From the Durante root, check the programs and replay the registered data.

```sh
python3 -B -m unittest experiments.locality.test_plots
python3 -B -m experiments.locality.plots
```

## First results with [Address](ADDRESS.md)

The 12 method pairs yielded six agreed orders on the worker. Both
Address predictions got two right. Six estimated speed ratios
were within a factor of 1.30 of both native readings. In contrast,
the same executable on different inputs had 24 clear orders and
both predictions got all 24 right. Only six of the 28 ratios met
the 1.30× bound.

The one clear method order favored bounds on the GCC build with
2,048 tiled rows. Bounds took 7.08 and 16.20 ms against 10.00
and 20.49 ms for the stack in the later worker readings. Address
predicted 13.10 ms against 11.91. The separate direct measurements
had medians of 6.45 and 6.69 ms for bounds. Changing only the mask
to mixed raised those medians to 28.27 and 28.07 ms. The first
estimates rose to just 13.77 ms. A conditional branch can have
similar outcomes at widely spaced samples even when one loop is
much easier to predict.
