# Vertical box filter on a grayscale image

How much does moving down columns cost relative to scanning whole rows
of the same image? Does one extra word at the end of each row change
the answer?

## Problem

Read five unsigned decimal integers `H W K P S`. There are H rows
and W columns. The window height K is between 1 and H inclusive,
H is at most 4,096 and W ranges from 1 through 1,024. P is either 0
or 1. S is a 32-bit seed. Use zero-based row and column coordinates.

To generate a factor F(i), multiply the bitwise XOR of S and i by
2,654,435,769 modulo 2³². Add one to the high byte of the result.
Store pixel (y, x) as F(2y) times F(2x + 1) in a 32-bit word.
Each row occupies W + P words with P unused words at the end.

For every top row t from 0 through H − K, sum the K consecutive
pixels beginning at (t, x) in each column x. Print the sum of all
window sums followed by their weighted sum modulo 2⁶⁴. The weight of
window (t, x) is its one-based output position tW + x + 1. Separate
the two integers with a space and end with a newline.

With input `3 2 2 0 0`, the two rows of the filtered image are
(9,858, 13,578) and (28,938, 39,858). The answer is `92232 283260`.

## Implementations and answer check

Both [C++](screens.cpp) and [Rust](screens.rs) build the image,
initialize partial sums from K − 1 rows and update each window by
including its bottom pixel and dropping its top pixel. Each running
sum fits in 32 bits since 4,096 × 256² = 2²⁸.

* **Column** keeps one running sum and advances by W + P words.
* **Row** keeps W running sums and advances by one word within a row.

The [independent answer](screens.py) counts contributions in O(H + W)
time. Each original row y contributes to windows with top row between
max(0, y − K + 1) and min(y, H − K). Sum the length of this interval
and the sum of its indices separately, each times F(2y). Call the
two totals A and B. Across columns let C be the sum of F(2x + 1)
and D the sum of (x + 1)F(2x + 1). The answers are AC and
(WBC + AD) modulo 2⁶⁴. The [tests](test_screens.py) also recompute
all individual windows of small images.

## Registered pairs

The seed is 1,973,021,715. Every image has 4,096 rows and every
window covers 257 pixels. The two strides at each width share both
answers. The largest weighted sum wraps 64 bits.

| Width | Window count | Sum | Weighted sum modulo 2⁶⁴ |
| ---: | ---: | ---: | ---: |
| 256 | 983,040 | 4,176,621,989,856 | 2,052,701,350,549,441,800 |
| 512 | 1,966,080 | 8,352,101,577,636 | 8,209,679,371,466,575,584 |
| 1,024 | 3,932,160 | 16,678,054,841,088 | 14,340,562,078,657,398,908 |

Four builds and six inputs give 12 method pairs, 12 padding pairs
and 16 adjacent width pairs. The [schedule](walk_measure.py)
assigns eight native runs and two runs per client per CPU to
each case. A change of width affects both work and stride. Padding
holds the number of windows fixed but also changes allocation size.

Run the checks from the Durante root with the registered archives.

```sh
python3 -B -m unittest experiments.locality.test_screens
python3 -B -m experiments.locality.screens
```

## Measured response to padding

[Layout](LAYOUT.md) was fixed before these launches. For a width
of 1,024 the two native medians of the GCC column sweep fell from
51.02 and 49.52 ms to 28.45 and 27.61 ms with padding. The first
estimate changed from 48.87 to 48.11 ms. The Rust column sweep
fell from 46.65 and 44.78 ms to 26.21 and 26.06 ms. The estimate
rose from 50.39 to 50.82 ms. Touching a new page could still
consume the full pressure allowance on either stride.

The row sweeps stayed faster. On the [worker](TRIAL_LIMITS.md)
Layout preserved all 11 method orders with a 25% margin on both
CPUs. Only three of 12 method speed ratios were within 1.30× of
both later CPU references.

On replay with [Address](ADDRESS.md), padding now reduced the
GCC column estimate from 48.87 to 29.81 ms and the Rust estimate
from 50.39 to 32.27 ms. The first row estimates changed by less
than 0.1 ms with padding. These inputs contributed to development.
