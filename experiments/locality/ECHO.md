# Convolution across a padding boundary

A single extra input sample can double the size of an FFT. Can one
estimate identify the change in cost when the same edit does almost
nothing to a direct convolution?

## Task

Read n and m on the first line, n signed signal values on the second
and m signed filter coefficients on the third. Use space-separated
decimal integers. Require 1 ≤ n ≤ 65,536, 1 ≤ m ≤ 608 and all signal
and filter values in [−31, 31].

Compute the full discrete convolution in increasing order of time.
The output coefficient at time t is the sum of signal[i] × filter[j]
over i + j = t. Starting with 14695981039346656037, update a checksum
for each of the n + m − 1 coefficients x using

```text
checksum = ((checksum XOR (x mod 2^64)) × 1099511628211) mod 2^64
```

Print the unsigned decimal checksum followed by LF. For example,
the signal [1, −2, 3] and filter [4, 5] yield [4, −3, 2, 15].

## Implementations and oracle

Build [echo.cpp](echo.cpp) with GCC and Clang at `-O2 -static`.

* Direct convolution adds each integer product to the corresponding
  output slot. The largest absolute partial sum is at most 608 × 31²
  = 584,288.
* FFT rounds the output length up to a power of two, pads both series
  with zeros and uses two iterative radix-2 transforms on complex
  doubles. Multiply the spectra pointwise and invert with conjugated
  roots. Divide by the transform length and round to the closest
  integer before computing the same checksum.

The [generator](echo.py) evaluates both polynomials at 2³² using
signed Python integers. Their product has the convolution as signed
coefficients. Adding 2³¹ at each output position moves every coefficient
into one unsigned word, so unpacking has no carries between positions.
The [tests](test_echo.py) compare every coefficient with direct sums for
all pairs of sequences of lengths one to three on {−31, 0, 31}. They
also check both signs at the maximum size. Registration checks the
four executable outputs against the exact checksum on every input.

## Inputs and comparisons

Use capacities C of 16,384, 32,768 and 65,536. Labels include C, the
filter length and the position relative to the boundary. The signal
has n = C − 607 samples before and n = C − 606 after. Use prefixes
of the same two streams for all 12 inputs. Python `Random` draws
uniform signed integers with seed 0xEC402ED1 for the signal and
0xEC402ED0 for the filter.

| Filter length | Output lengths | Transform lengths |
| --- | --- | --- |
| 128 | C − 480 → C − 479 | C → C |
| 608 | C → C + 1 | C → 2C |

The short filter controls for the extra sample. The direct algorithm
adds just one filter's worth of integer products in both comparisons.
The [four-build protocol](TRIALS.md) covers 48 build/input combinations,
768 native runs and 384 metered runs. There are 24 FFT / direct pairs,
24 after / before pairs, 24 long / short filter pairs and 32 adjacent
capacity pairs. Another 24 comparisons change only the compiler.
