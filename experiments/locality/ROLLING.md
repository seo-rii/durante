# Summing the peak of each moving window

This problem compares two linear algorithms over long prefixes of a
single stream. One keeps a decreasing deque and branches on each new
value. The other scans consecutive blocks in both directions.

## Problem

Read two ASCII integers N and S. N ranges from 1,024 to 14,000,000 and S
is an unsigned 32-bit seed. Set x₀ = S, then generate N words in total
using xᵢ₊₁ = (1,664,525 xᵢ + 1,013,904,223) modulo 2³².

For each of the N − 1,023 consecutive windows of exactly 1,024 words,
add its unsigned maximum to a 64-bit accumulator. Print the decimal sum
followed by a newline. The largest possible sum is below 2⁵⁶. For
example, `1024 4294967295` gives `4294967295` because the only window
starts with the largest unsigned word.

## Two implementations

The [deque implementation](rolling.cpp) discards an expired head and
removes tail entries dominated by the incoming value. Every word is
inserted once and removed at most once. A circular buffer holds the
surviving values and their expiry positions.

The block implementation splits the stream into groups of 1,024.
After the first complete window, every next maximum is the larger
of a suffix maximum from the preceding block and a prefix maximum
from the current block. The current block can overwrite earlier
suffixes as soon as they stop contributing. A final short block
still contributes one complete window per new word.

Both methods use memory proportional to one window. Both compile as
static C++20 programs with GCC and Clang at `-O2`. The four builds give
six pairs of methods at a fixed compiler and size, and eight comparisons
of adjacent sizes within one build.

## Exact answers

The [generator](rolling.py) uses S = 12,648,430. The checked answers
let the ordinary tests and worker packet generator avoid repeating the
full scan. An independent oracle stores a window and rescans it whenever
the previous maximum expires and the incoming word is smaller.

| Words | Complete windows | Sum |
| ---: | ---: | ---: |
| 500,000 | 498,977 | 2,140,740,526,582,555 |
| 3,000,000 | 2,998,977 | 12,867,630,091,655,556 |
| 14,000,000 | 13,998,977 | 60,066,078,755,370,262 |

The [short tests](test_rolling.py) compare every complete window by brute
force around the first expiry, block boundaries and a partial last block.
They check all four builds, malformed input and the paired schedules.

```sh
python3 -B -m unittest experiments.locality.test_rolling
```

To recompute all three long answers from the Durante root, run

```sh
python3 -B - <<'PY'
from experiments.locality import rolling
for n in rolling.SIZES:
    observed = rolling.total_maxima(n, rolling.SEED)
    assert observed == rolling.ANSWERS[n], (n, observed)
    print(n, observed)
PY
```
