# Independent reads through one base pointer

The [assembly control](fanout.S) compares two ways to obtain the base
address of several reads. Both loops load the same pointer from the
same read-only slot into `r14` on every iteration. The held loop uses
the copy saved in `r15` before the loop. The loaded loop uses the value
just read into `r14`. The two registers always contain the same address.

For a given width, the loops have the same alignment, instruction
lengths, data addresses and read order. Only the base register in the
data loads changes. The index comes from an integer induction variable.
A value read from the array never selects another address. A single
pointer load can therefore feed several independent reads without
forming a chain from one iteration to the next.

## Inputs and outputs

The [generator](fanout.py) supplies four ASCII digits without a newline.
All 24 combinations use one Linux x86-64 ELF.

| Digit | `0` | `1` | `2` |
| --- | --- | --- | --- |
| 1 | One data read | Two data reads | Four data reads |
| 2 | 4 KiB index range | 1 MiB index range | — |
| 3 | Step one word | Step 73 words | — |
| 4 | Held base | Loaded base | — |

Word `i` stores `i + 1`. For each of 2,097,169 iterations, update
one sum per active lane with a 64-bit read at index offsets 0, 8, 16
and 24 words, in that order. Only the starting index wraps. It starts
at zero and advances by the selected step modulo the number of words
in the index range. Each allocation includes 24 initialized padding
words to keep the last lane in bounds. The output consists of four
little-endian unsigned 64-bit sums with zeros for unused lanes.

Both odd steps cover every index exactly once per full period. The
final 17 iterations give different checksums for the two strides.
For `N` words and `W` active lanes, the instruction oracle includes
28 setup instructions, `4 × (N + 24)` for initialization, eight for
loop selection, `(5 + 2 × W) × 2,097,169` in the loop, one jump and
14 instructions for output and exit.

Compare loaded time divided by held time within each of the 12 matched
pairs. Check the effect of width at each size and stride separately.
A wider loop also performs more loads and additions. Size changes the
cost of initialization. This control uses a fixed pointer and does
not establish the cost of traversing a linked structure or reading
a changing sequence of pointers.

## Replaying the shared pointer

In the [Phase replay](PHASE.md) the control charged a new indirect
dependency for each use. Counting the shared dependency once improved
the loaded-to-held ratios within 1.30× of both CPU medians from 3/12
to 9/12. The remaining three misses all combined the largest buffer
with stride 73. Their estimates still put loaded time at 1.46 to
1.58 times held time. Neither CPU showed a difference of that size.
The corresponding counts remained 12/16 for changes of width, 4/12
for changes of size and 8/12 for changes of stride.
