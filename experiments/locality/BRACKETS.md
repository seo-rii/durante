# Count balanced substrings

Read a single line of 1 to 1,048,576 ASCII parentheses, with an
optional final LF. Count nonempty contiguous substrings whose running
balance never goes below zero and ends at zero. An opening parenthesis
adds one and a closing parenthesis subtracts one. Count different
positions separately, including overlaps. Print the count in decimal
followed by a newline.

For `)()(()())(` the answer is `6`. The one-based inclusive intervals
are 2–3, 5–6, 7–8, 5–8, 4–9 and 2–9. The whole line may be unbalanced.

## Two linear algorithms

The [C++](brackets.cpp) and [Rust](brackets.rs) programs both sum the
number of balanced suffixes at each position into a 64-bit total.
When a closing parenthesis matches an opening one, the pair and
everything it encloses form one such suffix. Each balanced suffix
ending immediately before the opening parenthesis gives one more.

* **Stack** saves the preceding count at every opening parenthesis.
  A matching close pops the count and adds one. An unmatched close
  leaves no balanced suffix. The live stack grows with nesting depth.
* **Jump** records the start of the longest balanced suffix and the
  count for every prefix. A close skips the preceding balanced suffix
  to look for its match. If found, the table entry just before the
  match supplies the new start and count. Each character appends one
  entry, including when the suffix is empty.

The [reference](brackets.py) counts previous occurrences of the
current prefix balance since the last lower balance. Each marks one
valid start. [Tests](test_brackets.py) compare this to enumerating
substrings of every word through length ten. They also check the four
builds on malformed inputs and a maximum-length word whose answer
exceeds 32 bits.

## Matched inputs

Encode a leaf as `()` and a binary node as an opening parenthesis,
its left and right encodings, then a closing parenthesis. A tree with
k internal nodes has k + 1 leaves and 4k + 2 characters. Each internal
node contributes three balanced substrings from its children, one
per child and one for both together. The full tree adds one, making
the answer 3k + 1. The adjacent pair `()` appears k + 1 times and the
other three pairs each appear k times.

**Chain** always assigns the remaining internal nodes to the left
child. **Split** draws the left child's internal node count uniformly
from zero through the number remaining, giving the rest to the right.
Visit parents before children, left before right, starting each size
with Python's `Random(0x9834C72D)`.

| Characters | Answer | Chain peak depth | Split peak depth |
| ---: | ---: | ---: | ---: |
| 4,094 | 3,070 | 1,024 | 23 |
| 65,534 | 49,150 | 16,384 | 35 |
| 1,048,574 | 786,430 | 262,144 | 48 |

These pairs hold the answer and the adjacent character frequencies
fixed. They vary the longer branch patterns and the distance between
accesses to saved counts together.
