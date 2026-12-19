# Searching for overlapping matches

Read two nonempty words separated by whitespace. The text contains
at most 786,432 uppercase ASCII letters and the pattern at most 128.
Print the number of exact matches and the sum of their one-based
starting positions, separated by one space and followed by a newline.
Include overlaps. For `ABABA ABA`, the starts are 1 and 3, so the
answer is `2 4`. A pattern longer than the text gives `0 0`.

## Algorithms

The [C++](substrings.cpp) and [Rust](substrings.rs) programs each
implement two methods and use a 64-bit sum.

* **KMP** stores the longest proper prefix that is also a suffix for
  every prefix of the pattern. On a mismatch, follow these links
  until the current letter fits or there is no prefix left. After a
  full match, resume at the longest proper border to retain overlaps.
* **Horspool** compares a window from right to left. Shift according
  to the window's last letter, even after a match. Align its rightmost
  occurrence before the last pattern position, or shift by the whole
  pattern length if it has none.

The [oracle](substrings.py) repeatedly calls `bytes.find`, starting
one letter after the previous match. [Tests](test_substrings.py)
check every pair of binary words up to length six by enumerating
starts, then exercise the native builds on overlaps, long runs,
invalid input and a sum exceeding the 32-bit range.

## Matched inputs

Each 4,096-letter block has two copies of `AB` followed by 126 A's.
The copies share one A. In zero-based block i the first starts at
offset 512 + (997i mod 2,048) and the second starts 127 letters later.
The remaining letters are either all A or taken from the [word
generator](common.py) with seed `0x1F123BB5` + i. Both backgrounds
give the same match positions. On the repeated background most
Horspool windows compare a long suffix and advance one letter.
On the diverse background most windows advance 128 letters.

| Text length | Matches | Sum of starts |
| ---: | ---: | ---: |
| 49,152 | 24 | 583,712 |
| 196,608 | 96 | 9,398,848 |
| 786,432 | 384 | 150,824,192 |

The four builds share all six inputs. Compare 12 pairs of methods,
12 pairs of backgrounds and 16 pairs of adjacent lengths. The
[balanced schedule](walk_measure.py) runs each build and input
eight times natively and twice per client on each CPU.
