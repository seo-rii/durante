# A bounds check before a serial load

Can a range check hide the cost of the very link it protects? The
[static executable](barriers.S) checks the index on one path and
uses it directly on the other. Both visit exactly the same addresses
in the same order. A load supplies both the exit comparison and the
next index. On the checked path that index also feeds the next range
check. Count each dependent access once.

## Workload

Read three bytes. The first selects 64, 512, 4,096, 16,384, 65,536
or 262,144 active lines, numbered from zero. The second selects the
ordered ring (0) or shuffled ring (1). The last byte selects plain
(0) or checked (1). Each of the 24 treatments writes a 32-bit link
to the start of every 64-byte line in a 16 MiB table, in ascending
physical order. The active portion spans 4 KiB to 16 MiB. Durations
include setup, input and output, which can dilute small differences
between the loops.

For N active lines, line i points to the following line.

```text
ordered     (i + 1) mod N
shuffled    (1664525 × i + 1013904223) mod N
```

Both maps give a full cycle for each power-of-two N. The stored
index counts eight-byte records and is eight times the line number.
Start at line zero and make 1,048,576 / N complete turns. Each turn
reads the first link outside the loop. The other N − 1 loads use
a single indexed instruction with stride eight, comparing the
loaded index to the starting index after every hop. The checked
loop adds a comparison with 8N and an unsigned branch before each
of these loads. Neither path has a payload read or an inner counter.

Mix the first successor and the returned starting index into a
32-bit checksum S, initially zero. Set S to (33S + first) XOR last,
discarding overflow. Begin the next turn one physical line after
the returned index, wrapping at N. Output the next starting index
and S as two little-endian words. The [oracle](barriers.py) uses
the full-period property and computes only the first successor of
each turn. The [tests](test_barriers.py) walk every link and verify
the generated machine code, including dispatch and both back edges.

## Comparisons

The [registration](barriers-inputs.json.gz) fixes 12 guard pairs,
12 layout pairs, 20 adjacent sizes and four comparisons of the two
extremes. The [schedule](assembly_clock.py) interleaves the four
treatments. Each CPU runs each case eight times natively and twice
per client, for 576 launches including 192 metered runs.

```sh
python3 -B -m unittest experiments.locality.test_barriers
python3 -B -m experiments.locality.barriers
```

## Equal traversals

On the 262,144-node shuffled cycle the ordinary CPU medians with
the check were 124.67 and 130.62 ms, very close to the 126.09 and
131.77 ms without it. The direct control gave 4.59 ms and 17.95 ms
respectively. [Traversal](TRAVERSAL.md) gives 90.50 and 91.86 ms.
It recovers the cost of dependent reads without penalizing the
comparison itself. The estimates on both schedules are within 10%
of each other for each of the three largest scattered footprints.
The absolute cost of the largest cycle remains low.
