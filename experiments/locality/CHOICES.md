# Counting subsets within a budget

Read N, B and N item costs as unsigned decimal integers. N ranges
from 1 to 40, each cost is at most 2³² − 1 and B is at most
N × (2³² − 1). Count the subsets with total cost at most B and
print the count followed by a newline. Include the empty subset.
Equal costs at different positions are distinct choices.

For example, with `4 3` and costs `0 3 3 7`, one may choose neither
or either of the two threes. Including the free item doubles the
count to six. All sums and the result, at most 2⁴⁰ subsets, fit
in unsigned 64-bit integers.

## Two algorithms

The [C++20](choices.cpp) and [Rust 2024](choices.rs) programs split
the items after the first floor(N/2) positions. Every subset gives
one pair of half-subsets. Both algorithms preserve the multiplicity
of each sum.

* **Search** appends a shifted copy of the existing sums for each
  item. It sorts the right half and uses an upper bound search for
  every affordable left sum. The search includes equality.
* **Merge** merges the old sums and their shifted copy at each step.
  With both halves sorted, visit left sums in increasing order.
  The affordable prefix of the right half can only shrink. Count it
  with one index that moves toward the start.

Let M = 2^ceil(N/2). Search takes O(M log M) comparisons in the
worst case. Merge takes O(M) since successive list sizes double.
Both store O(M) sums. On the largest input each final list occupies
8 MiB. The comparison includes input, allocation, generation and
output in every run.

## Fixed inputs

The [generator](choices.py) starts at 2,738,958,700. At each step
replace x by (1,664,525 × x + 1,013,904,223) modulo 2³². The narrow
input takes the high three bits and the wide input the high 16 bits
as the item value in units. Each larger input extends the preceding
one. Set the budget in units to floor(9 × sum / 20). Multiply both
the budget and every item by 65,537 to form the actual input.
This keeps the answer unchanged and exercises sums beyond 32 bits
in the wide cases. Narrow inputs produce many equal subset sums
and include free items.

| N | Narrow count | Wide count |
| ---: | ---: | ---: |
| 24 | 5,892,064 | 5,724,211 |
| 34 | 5,515,549,856 | 5,271,332,134 |
| 40 | 339,644,061,824 | 319,963,951,962 |

The Python oracle multiplies factors (1 + xᵘ) for values u in units.
The coefficient at degree k counts subsets costing exactly k units.
Terms above the budget can be discarded because all costs are
nonnegative. Evaluating at x = 2^(N+1) packs the coefficients into
an integer without carries. Taking the remainder modulo x − 1 sums
the retained coefficients exactly since their total is at most 2ᴺ.

The [tests](test_choices.py) verify the oracle by enumerating every
subset on small instances. Four builds and six inputs give 12 method
comparisons, 12 comparisons of the value distributions and 16
comparisons between adjacent sizes. The [schedule](walk_measure.py)
runs each case eight times natively and twice per client on each CPU.

## The cost of searching the larger list

For 40 items, changing the distribution from narrow to wide raised
the Rust search medians from 78.44 and 105.17 ms to 276.89 and
308.68 ms. This build compares a table value and uses a conditional
move to form the next index. [Traversal](TRAVERSAL.md) estimated
113.83 and 127.91 ms respectively. GCC used a branch and received
171.75 and 276.12 ms. The merge algorithm stayed ahead on both
compilers for these inputs. Correctly predicting that winner leaves
a large error in the cost of changing the distribution.

With [Layout](LAYOUT.md), the same Rust search went from 129.54
to 218.68 ms on CPU 0. On the two inputs the measured native
slowdowns were 3.53× and 2.94× on the two CPUs. The estimate
recovered a 1.69× slowdown. GCC retained its earlier estimates.
