# Clearing tables and sorting integers

Footprint got all nine clear method orders right on both the direct
timer and the Aonohako worker. It missed 17 of 307 deadline decisions,
all by allowing a run that timed out. On the largest GCC sort, it
correctly ranked the four byte passes ahead of the comparison sort,
but put both below 64 ms. Only the byte passes finished in time.

## First exposure

We fixed the [Footprint client](trial_meter.py) and [v15 prices](model.json)
before measuring these programs. The client SHA-256 was
`226bacc04d2e7c5b40aefed0d10fde7615122bbd621540a2ca06906938e3d1a7`.

* [Daily visits](EPOCHS.md) holds the sequence of 262,128 visits
  fixed as the table grows from 16 KiB to 16 MiB. One solution
  clears it between days. The other stores the day of each visit.
* [Integer sorting](RADIX.md) grows the input from 4,096 to 1,048,576
  keys. Each compiler's library sort competes with a stable radix
  sort that processes one byte at a time.

Each problem contributes five inputs, two methods and two compilers.
For each of the 40 cases on each logical CPU (0 and 2), the
[direct timer](TRIAL_CLOCK.md) ran eight native processes and two per
client, for 960 launches. The Aonohako worker ran the
[same cases](arrays-requests.json.gz) three times per CPU at eight
limits doubling from 2 to 256 ms, for 1,920 native votes. Every case
completed at the highest limit.

## First readings against later native times

Use the median of the last seven native times on each CPU for the
direct reference and the mean of the last two at 256 ms for the
worker reference. Count a success only if the first reading on each
CPU succeeds against its own reference. Order compares methods
when the two CPUs agree on the winner. Clear orders require
at least a 1.25× gap on each CPU. Ratio and time columns count all
results within a factor of 1.30 in either direction.

| Reference | Reading | Method order | Clear order | Method ratio | Time |
| --- | --- | ---: | ---: | ---: | ---: |
| Direct | First native | 16/18 | 9/9 | 20/20 | 39/40 |
| Direct | Control | 14/18 | 9/9 | 12/20 | 23/40 |
| Direct | Footprint | 14/18 | 9/9 | 14/20 | 24/40 |
| Worker | First worker | 13/16 | 9/9 | 18/20 | 36/40 |
| Worker | First direct native | 14/16 | 9/9 | 15/20 | 8/40 |
| Worker | Control | 14/16 | 9/9 | 13/20 | 5/40 |
| Worker | Footprint | 14/16 | 9/9 | 14/20 | 6/40 |

For adjacent input sizes Footprint reproduced all 26 clear direct
orders and all 21 clear worker orders. Its ratios were within 1.30×
on 20/32 and 22/32 pairs respectively. Changing compiler at fixed
method and input also matters. It recovered only 6/9 clear direct
orders across compilers.

For each time, divide the larger of the reference and prediction by
the smaller and take the worse CPU. Footprint's median error factor
was 1.26× against the direct timer and 1.53× against the worker.
The corresponding 95th percentiles were 1.87× and 1.93×.

These times in milliseconds show why a correct order can still give
the wrong decision. Each cell lists CPU 0 and CPU 2.

| Largest input, GCC | Direct reference | Worker reference | Footprint |
| --- | ---: | ---: | ---: |
| Clear the table | 42.78 · 42.90 | 40.88 · 54.48 | 36.30 · 36.30 |
| Store the day | 21.38 · 18.46 | 19.05 · 24.97 | 13.65 · 13.65 |
| Comparison sort | 81.19 · 87.05 | 89.80 · 84.46 | 42.85 · 42.85 |
| Byte passes | 21.29 · 25.10 | 22.08 · 23.28 | 13.43 · 13.43 |

Footprint used 11.44 host CPU seconds across 160 runs, against
10.86 for the control. Its cost was 7.23× the corresponding mix of
native medians including startup. The four estimates were identical
for 18 cases and within 1% for 32.

## Deadlines

The last two votes on each CPU agreed across both CPUs for 307 of
320 case and limit combinations. In seven comparisons covering five
distinct method pairs, exactly one method finished in time according
to those four votes. Here the two first readings are scored separately.

| Reading | Correct out of 307 | Missed timeouts | Extra timeouts | Sole winners out of 7 |
| --- | ---: | ---: | ---: | ---: |
| Native worker | 306 · 306 | 0 · 0 | 1 · 1 | 6 · 7 |
| Control | 281 · 281 | 26 · 26 | 0 · 0 | 4 · 4 |
| Footprint | 290 · 290 | 17 · 17 | 0 · 0 | 4 · 4 |

All nine additional correct decisions over the control came from
daily visits. Both clients identified the sole winner at 32 ms on
the largest visitor table for both compilers. Both passed the two
GCC sorting methods together at three limits where only radix sort
finished, at 4, 16 and 64 ms on the three largest inputs respectively.

## Separating reads from branches

The [gather control](GATHER.md) adds 24 assembly cases and 576 direct
launches outside the program and worker scores. Each scan reads a
linear list of 32,768 keys. The target order can change independently
of the comparison outcomes. All rows below executed 21,758,257
instructions including setup and 64 scans. Times are in milliseconds.

| Target range and order | Outcomes | Direct reference, CPU 0 · CPU 2 | Footprint on both |
| --- | --- | ---: | ---: |
| 128 KiB ordered | Constant | 6.49 · 7.00 | 5.30 |
| 128 KiB ordered | Mixed | 13.98 · 14.33 | 6.82 |
| 16 MiB shuffled | Constant | 13.52 · 13.39 | 54.41 |
| 16 MiB shuffled | Mixed | 21.96 · 21.89 | 55.70 |

The small ordered case exposes too little cost for changing branch
outcomes. With the wide shuffle the meter also charges a large delay
even when the branch never changes. The recorded `load_delay_x4`
rises from 12,918 to 729,234 between the two layouts and stays
constant across outcomes in each. The targets depend on separate
keys, so the processor can have several reads in flight at once.

Other checks ran on sibling hardware threads during part of the
first collection. We retained those registered readings. A separate
repeat with less sibling load gave 10.82–11.70 ms for the wide
constant case and 18.10–19.64 ms for mixed outcomes. Each of the 24
gather cases retained its exact estimate across all runs. The clear
direct comparisons in the two programs changed to seven method and
25 size pairs. Footprint recovered all of them. The repeat serves
only as a sensitivity check.

## Replay

Run from the Durante root. The last command also includes earlier
studies. Look for `arrays` and `probes` in the direct results.

```sh
python3 -B -m experiments.locality.trial_replay --arrays
python3 -B -m experiments.locality.trial_worker --arrays
python3 -B -m experiments.locality.trial_limits --arrays
python3 -B -m experiments.locality.gather
python3 -B -m experiments.locality.phase_summary --footprint
```
