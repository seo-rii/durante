# Counting overlapping string matches

Can an ordinary estimate follow the cost of searching for a repeated
pattern when long matches, long partial matches or unpredictable failures
dominate? Three texts have the same counts of every letter. Two of those
also have the same answer and the same positions of the letter that
breaks every full match.

## Problem

Read two lines of lowercase ASCII letters, a nonempty pattern of length
m ≤ 65,536 followed by a nonempty text of length n ≤ 4,194,304. Count
all starting positions in the text where the entire pattern occurs.
Occurrences may overlap. Print the count in decimal followed by a
newline. For example, the pattern `abab` occurs three times in
`abababab`.

Compile [border.cpp](border.cpp) with GCC and Clang at `-O2 -static`.
Both implementations read and validate the same two lines.

* KMP builds the prefix table of the pattern and scans the text once.
  On failure, it follows the prefix links until a match is possible or
  it reaches the empty prefix. After a full match it keeps the longest
  proper border to allow overlaps.
* Z joins the two strings with a unique separator. It stores a prefix
  match length at each position, reusing the rightmost matching
  interval. The separator ensures that only a full match in the text
  can contribute a length of m.

Both take linear time. KMP needs an auxiliary table of m entries.
Z allocates a joined string and a table of m + n + 1 entries.

## Inputs

Cross n in {262,144, 1,048,576, 2,097,152} with m in {16, 2,048} and
the four shapes below. The pattern repeats `ab` exactly m/2 times.

| Shape | Text | Count |
| --- | --- | --- |
| dense | Repeat `ab` throughout | (n − m)/2 + 1 |
| near | Replace the final `b` of every m-byte block with `c` | 0 |
| clustered | Start from dense and replace the final n/m copies of `ab` with `ac` | (n − m)/2 + 1 − n/m |
| scrambled | Start from near and independently flip each remaining `ab` to `ba` with probability 1/2 | 0 |

The [generator](border.py) uses one seeded stream of flip decisions.
It leaves the final `ac` of each scrambled block intact. Every window
of m letters in near and scrambled contains a `c`. In near, KMP
reaches the last pattern letter before following a long chain of
prefix links. Scrambling changes how often it can follow those links.

The answer generator collapses disjoint `ab` pairs into single tokens
and counts the windows of m/2 tokens in each uninterrupted run. This
works because `ab` cannot overlap itself. The [tests](test_border.py)
also compare every possible start directly on short strings.

## Planned comparisons

Follow the [common schedule and scoring rules](TRIALS.md) with all
24 inputs and four builds. This gives 96 build/input combinations,
1,536 native and 768 metered launches on two cores combined. Use the
same default clock for every input and both methods. Measure the
whole program including input validation and allocation.

| Group | First → second | Pairs |
| --- | --- | ---: |
| methods | KMP → Z with the same compiler and input | 48 |
| breaks | dense → near | 24 |
| spacing | near → clustered | 24 |
| shuffles | near → scrambled | 24 |
| sizes | Adjacent text lengths at fixed pattern length and shape | 64 |
| lengths | Short → long pattern with identical dense text | 12 |

Keep the build fixed for the last five groups. Report method pairs
by compiler as subsets. Spacing preserves the letter histogram.
Shuffles also preserve the count of matches and the location of
every `c`. Lengths uses dense text because changing m also changes
the placement of `c` in the other shapes.
