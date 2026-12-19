# Reused records and checked exits

[Cursors](CURSORS.md) treated a few repeatedly visited ledger entries
as misses and overlooked a walk that compared its link with a stack
sentinel. On a large ordered tree it also missed the difference
between choosing a distant child and revisiting a familiar path.

Resident has SHA-256
`ee845dfccc070cc1e049edfdafc28dad92b84b87fa0bba39e9243ccee463fefa`.
It counts recent hits at a load site. In a 64-probe history, 2, 4, 8
and 32 hits cap the wait at 48, 32, 16 and 8 cycles respectively.
An eight-byte record can supply a single link. Check that the exit
uses the loaded value and that the next read uses this value as its
index. A fixed stack reference is permitted across a body that
preserves the stack. For two possible child pointers track the selected
address through a full-width register copy. Weight irregular steps by
distance and recent reuse. All problems keep the original [clock and
prices](model.json).

## What changed

The first observation on CPU 0 for [ledger](LEDGER.md) fell from
550.81 to 68.51 ms for GCC walking 16 shuffled families. The Rust
walk with 65,536 families rose from 66.20 to 711.08 ms. The smaller
working set benefits even though both allocations span the same
table. The largest shuffled GCC [tree](NEIGHBORS.md) rose from
61.78 to 155.01 ms. These cases informed the change.

The previously unmeasured [ancestor queries](ANCESTORS.md) add 24
build/input combinations, plus two assembly controls with 24 inputs
each. Resident preserved all six clear method orders on ancestor
queries and predicted 184/186 stable worker decisions. Only three
of 24 elapsed CPU costs were within a factor of 1.30 on both workers.
[Scattered subsets](POCKETS.md) exposed an abrupt jump in predicted
wait at 16,384 active nodes. [Conditional updates](RIBBONS.md)
tested a different bottleneck and did not consistently favor the
same loop on both native CPUs. The [next client](RECURRENCE.md)
uses these observations for development.

## One client on 37 problems

There were 58,944 native worker launches and 4,912 separate installed
receipts. The same [voting rules](TRIAL_LIMITS.md) apply to all
variants. Orders require a lead of at least 25% on both CPUs with
the same winner. Ratios and individual times include close cases
and require a factor of at most 1.30 on each CPU. Verdict columns
give CPU 0 and CPU 2 first observations against the later votes.

| Reading | Orders / 331 | Ratios / 614 | Times / 1,228 | Decisions / 9,492 | Sole winners / 312 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Worker CPU | 328 | 497 | 1,096 | 9,450 · 9,434 | 298 · 294 |
| Installed v15 | 316 | 361 | 373 | 8,892 · 8,892 | 128 · 128 |
| Direct control | 315 | 364 | 362 | 8,893 · 8,891 | 128 · 128 |
| Resident | 331 | 391 | 477 | 9,085 · 9,084 | 210 · 210 |

The first candidate reading missed 384 timeouts and added 23. The
four-build choice finished within 25% of the fastest on both CPUs
for 279/307 inputs. It matched all 25 clear reversals of the winning
method across inputs, covering 13 different input pairs. Whole
[submission sets](SUBMISSIONS.md) agreed on 32/53 split groups.

Of 2,908 direct build/input cases, 1,687 had four identical readings
and 2,847 stayed within 1%. The control used 974.92 host CPU seconds
and Resident 1,033.64 (+6.02%). Resident used 4.36 times native CPU
at equal launch counts. The comparison includes all programs,
including controls and programs outside the worker protocol.

```sh
python3 -B -m experiments.locality.phase_summary --resident --brief
python3 -B -m experiments.locality.trial_view --resident resident.html
python3 -B -m experiments.locality.trial_limits --lineage
python3 -B -m experiments.locality.sapphire_pair --candidate resident
```
