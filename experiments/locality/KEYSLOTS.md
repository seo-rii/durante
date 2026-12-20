# Hold the request sequence fixed and move the counters

## Question and protocol before measurement

The [room key example](CHANGE_PRESSURE.md) underestimated the cost of
updating a list in a large array. Its local and global inputs also
changed the issue rate, branches and number of updates. Here the
request sequence, number of updates, output and size of the allocated
arrays stay fixed within each comparison. Only the mapping from a
logical key to a physical slot changes. Keep the original worker,
default dispatch, price table and conversion. Apply no correction
learned from the new data.

For 1,048,576 requests compute the sum of distances between all pairs
of equal keys. On request i for a key seen c times at positions with
sum s, add ic − s. Increment c and add i to s. The [oracle](keyslots.py)
instead weights the j-th occurrence of a key with frequency f by
2j − (f − 1), counting occurrences from zero. It uses logical keys
only. Even the single-key total (N³ − N) / 6 fits in 64 bits.

Use a table of 524,288 slots and two unsigned 64-bit counters per
slot. The [C++](keyslots.cpp) and [Rust](keyslots.rs) builds either
pack both counters in each record or split them between two arrays.
All four allocate 8 MiB of table space. First touch, initialization
and page faults are part of the observed cost. The test cannot
attribute the whole difference to a particular level of cache.

Use the high 19 bits of xorshift32 with seed `0x3af17d69` and mask
the result by A − 1. For A of 256, 4,096, 32,768, 131,072 and 524,288,
compare multipliers 1 and 2,654,435,761. Multiply the logical key and
mask by 524,287 to get the physical slot. Both multipliers are odd,
so distinct logical keys remain distinct. Send both as ten decimal
digits. The same executable handles both mappings. At full width
the two mappings can reach the same set of slots.

## Comparisons

Keep all 20 spread versus dense pairs. For each of the 40 cases use
native Aonohako on CPUs 0 and 2 at eight limits doubling from 2 to
256 ms. With three runs per limit and CPU that gives 1,920 launches.
Reserve the first run as a baseline. Require the four later votes
to agree for an input verdict. One such timeout is sufficient to fail
a submission. All its inputs must pass unanimously for acceptance.
Use the four later times at 256 ms for the native mean. Keep all 160
installed v15r1 reports and use the first estimate per CPU for timing
comparisons. Check both repetitions for verdicts.

For each pair report the spread to dense time ratio. Count a clear
order if the same layout costs at least 1.25 times as much on both
native CPUs. Check the direction and the 1.25 threshold separately
on both first predictions. Measure changes in instruction counts and
sampled regions. Compare the same builds under the original direct
client and the signed loop client, keeping their local native times
separate from the worker. This is a targeted diagnostic selected
after seeing the LRU failure. Keep it separate from the three-problem
test and the [selected limits](WINDOWS.md).
