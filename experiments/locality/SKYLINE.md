# Largest rectangle in a histogram

Read a positive count n (at most 262,144) followed by n decimal heights
between 0 and 999,999, inclusive. Every bar has width one. Find the maximum
over all nonempty contiguous intervals of their length times their minimum
height. Print that integer followed by a newline. For 2, 1, 5, 6, 2, 3,
the best rectangle under the two bars 5 and 6 has area 10.

## Two methods

The [C++](skyline.cpp) and [Rust](skyline.rs) programs both use 64-bit
areas. Each has two linear-time builds and reads only the histogram.

* **Stack** keeps indices of strictly increasing heights. A new bar
  closes all active spans at least as tall. A pop measures the span from
  the first bar after the remaining top to the position before the new
  bar. An equal height replaces the old representative and keeps the
  same left boundary. A final zero closes any remaining spans.
* **Jump** records the closest strictly shorter bar to the left in a
  forward scan, then does the same to the right in reverse. Each jump
  skips a span already known to be tall enough. It also removes one
  index from the chain available to the next bar. The width is the
  distance between the two boundaries minus one.

## Inputs and checks

The [generator](skyline.py) uses n = 24,000, 72,000 and 216,000. A
ramp has 1,000 heights of the form 1001i for i from 0 to 999. Every
layout contains n/1,000 copies of each height. Six decimal digits per
bar keep the input byte counts equal at a given size. The largest
stdin has 1,512,007 bytes.

| Layout | Order | Area at n = 216,000 |
| --- | --- | ---: |
| Plateau | All bars sorted by height | 54,054,000,000 |
| Saw | Repeated increasing ramps | 250,250,000 |
| Reverse | Reversed saw | 250,250,000 |
| Random | Saw shuffled with seed `0x78094A61 ^ n` | 12,582,570 |

Zeros separate ramps. In a single increasing ramp the best rectangle
starting at i has area 1001i(1000−i), maximized at i = 500. Reversing
a histogram preserves its area. Grouping all equal heights together
multiplies the optimum of a single ramp by the number of copies.

The independent oracle activates bars from highest to lowest and
joins their neighboring active intervals. At each step their merged
width times the current height is attainable. When the last bar of
an optimal rectangle becomes active, that entire rectangle is included
in a single interval, so a maximum over these steps gives its area.
The [tests](test_skyline.py) check this oracle by enumerating all
intervals of all 3,279 histograms of lengths one to seven over heights
0, 1 and 2. They also run all four builds on small examples and
malformed inputs.

## Comparisons

The [common schedule](walk_measure.py) covers 48 executable and input
pairs, 768 native runs and 384 metered runs. The 24 implementation
comparisons use jump divided by stack. The 36 layout comparisons use
saw divided by plateau, reverse divided by saw, and random divided by
saw. The 32 adjacent-size comparisons increase n by a factor of three
while preserving the layout. A separate 24 comparisons pair the Rust
build with GCC on the same method and stdin.
