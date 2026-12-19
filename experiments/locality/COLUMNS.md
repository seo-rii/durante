# Row stride at a fixed read count

In [dense matrix multiplication](BILINEAR.md) a column access can
overlap with arithmetic and reads from a second matrix. This
[static executable](columns.S) reads just one matrix. It performs
16,777,216 logical 32-bit reads in every case. Compare row and
column traversal, then add a single word of padding to each row.
The packed and padded cases execute exactly the same instructions
for a given width, direction and unroll factor.

## Workload

Four input bytes select the width (0, 1 or 2), layout (0 packed or
1 padded), order (0 row or 1 column) and loop (0 scalar or 1 unrolled).
Each width N gives an N by N square. Initialise it with the integers
1 through N² in logical row order at a page-aligned base. The padding
word, if present, stays zero and never participates in the sum.

| Width N | Logical bytes | Packed row bytes | Padded row bytes | Complete sweeps |
| ---: | ---: | ---: | ---: | ---: |
| 128 | 65,536 | 512 | 516 | 1,024 |
| 256 | 262,144 | 1,024 | 1,028 | 256 |
| 512 | 1,048,576 | 2,048 | 2,052 | 64 |

Two conditional moves interchange the row stride and the four-byte
column stride before dispatch. Each inner loop starts at a 64-byte
boundary. The scalar loop reads a single word per trip. The unrolled
loop visits the same addresses in groups of four, adding each word
to a separate 64-bit accumulator. Emit the combined sum as a single
little-endian 64-bit integer. For P complete sweeps the answer is
P × N² × (N² + 1) / 2. All eight treatments of one width agree.

For L equal to 1 or 4 loads per trip, the [fixture](columns.py)
expects the following dynamic instruction count on success.

```text
52 + 5N(N + 1) + P(4 + 6N) + (2L + 3) × 16,777,216 / L
```

The count includes the fill, dispatch, input and output. A jump
over alignment bytes keeps padding instructions out of the loop.
The [tests](test_columns.py) enumerate the physical addresses using
poisoned padding, check the actual results, and inspect the emitted
code. The final sum alone cannot distinguish traversal orders.

## Comparisons

The [registered plan](columns-inputs.json.gz) has 24 cases. Compare
12 packed and padded pairs, 12 row and column pairs, 12 scalar and
unrolled pairs and 16 adjacent widths. The [schedule](assembly_clock.py)
balances order and unrolling within each width and layout. Each CPU
runs every case eight times natively and twice per client. Each run
includes matrix setup, so size comparisons also vary the initial fill
and the number of loop restarts. A padding difference alone cannot
identify a particular cache level.

```sh
python3 -B -m unittest experiments.locality.test_columns
python3 -B -m experiments.locality.columns
```

## Timing control with fixed read counts

All loops visit 16,777,216 elements. In the [Traversal](TRAVERSAL.md)
capture the scalar column sweep at width 512 had medians of 28.93
and 28.88 ms when packed, and 14.74 and 14.98 ms with one extra
word. For the unrolled loop, the medians were 36.17 and 35.98 ms
when packed and 9.37 and 9.73 ms with padding. Traversal gave
29.13 vs 29.14 ms for scalar and 18.90 vs 19.35 ms for unrolled.
An increment measured across four reads can hide both their spacing
within a group and the effect of continually revisiting the same
small set of offsets.

On the same width and both CPUs [Layout](LAYOUT.md) estimated
29.13 vs 19.49 ms for the scalar loop and 31.18 vs 10.12 ms for
the unrolled loop. The comparison reuses the native timings above.
All four estimates agreed for each case to the displayed precision.

[Address](ADDRESS.md) preserved both orderings. The estimates
were 29.13 vs 19.01 ms for scalar and 31.18 vs 9.66 ms for
unrolled at width 512. The padded scalar estimate remained
higher than both native medians.
