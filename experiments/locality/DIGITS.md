# Reading a line of decimal numbers

Does a single ordinary estimate rank two parsers correctly? Can it
also predict the cost of making token lengths less predictable when
the input has exactly the same numbers and occupies the same bytes?

## Problem

The first line gives a count n from 1 through 1,048,576. The second
line contains n unsigned decimal integers from 0 through 99,999,999.
Use ASCII digits with no signs or leading zeros except for zero itself.
Put one space between adjacent numbers and end each line with LF.
The whole input must fit in 8 MiB. Print the sum in decimal with LF.
A 64-bit unsigned integer holds even the largest possible sum.

## Methods

Build [digits.cpp](digits.cpp) with GCC and Clang at `-O2 -static`.
Both programs read the complete file into a static buffer with one
`fread`, parse the count and numbers in order, check the field widths
and separators, and accumulate a running sum. The **manual** method
checks for digits and multiplies the running value by ten before
adding each digit. **Chars** calls the standard integer overload of
`std::from_chars`. Both use the returned position to check the next
separator. Startup, bulk input and output count toward the total.

## Controls

Use 65,536, 262,144 and 1,048,576 tokens. In every case a quarter of
the numbers have each of four lengths.

* **Short** fields have 1, 2, 3 and 4 digits. Begin each group with
  its smallest and largest values. Draw the rest uniformly from the
  same range, allowing repeats.
* **Wide** fields have 5, 6, 7 and 8 digits. Prepend a uniformly
  sampled four-digit integer from 1,000 through 9,999 to each short
  token. The corresponding sets differ by exactly four bytes per
  token. The width comparison includes the cost of the extra input.
* **Grouped** places all fields of the same width together in order
  of increasing width. **Cyclic** repeats the four widths in ascending
  order. **Mixed** shuffles this sequence of widths. Draw values from
  each group in their original order. These three orders preserve
  the exact multiset of tokens, separator counts, byte count and sum.
  Use the same order for the short and wide inputs at each size.

The [generator](digits.py) uses Python's `Random` with seed 0x31c56e29
XOR n for short fields. Apply an additional XOR with 0x10000000 for
prefixes or 0x20000000 for shuffling. The [tests](test_digits.py)
recover the original fields by stable grouping, check paired suffixes
and add the digits column by column on small inputs, including a sum
above 2³².

## Measurement

Use the [common four-build schedule](TRIALS.md). Register source,
build commands, binaries, inputs and answers before acquiring timings.
Keep the same v15 prices and runtime options throughout. The 18 inputs
and four builds produce 72 combinations with 1,152 native and 576
metered launches across CPUs 0 and 2. Score these ratios separately.

* 36 method choices compare chars / manual within each compiler.
* 48 order changes compare mixed / grouped and mixed / cyclic.
* 36 width changes compare wide / short in the same order.
* 48 size changes compare adjacent counts, each a fourfold increase.

Break down method choices by compiler and order changes by build.
These subsets overlap the totals. Use the first estimate on each
CPU. For method choices also compare the first native reading and
the estimate against the median of the remaining seven native runs.
