# Sparse reads and first writes

A table can occupy a large address range before any of its pages
have received data. A program that reads a zero word and moves on
can have a very different cost from one that also writes to that word.
This control uses an irregular sequence of addresses. The earlier
[sweeps](SWEEPS.md) cover contiguous stores.

## Program

One [static Linux x86-64 executable](touches.S) reserves a page-aligned
64 MiB table in BSS. It accepts exactly four ASCII digits without a
newline. Each digit indexes the corresponding list starting at zero.

| Digit | Values in order |
| --- | --- |
| 1 | 65,536 or 262,144 visits |
| 2 | 256 KiB, 8 MiB or 64 MiB span |
| 3 | Low sixteenth of the span (`hot`), entire span (`spread`) |
| 4 | Read only, read and write back |

The initial 32-bit state is `0xcab00d1e`. Each visit first replaces
it by (1,664,525 × state + 1,013,904,223) modulo 2³². Discard its
low byte, then mask to the selected number of 32-bit words. Both
loops read the selected word and add one to the value in a register.
The last move sends that result to a register or back to the same
address. Address generation never consumes the table value. Neither
path pre-fills the table.

Each successful request executes 29 setup instructions, 12 instructions
per visit, one jump out of the loop and 15 instructions for output
and exit. The two totals are 786,477 and 3,145,773. The two loop
heads are aligned to 64 bytes. The [tests](test_touches.py) check the
loop bodies and branch targets, alignment and table extent.

The result contains the final generator state and final word at
the last address (two little-endian 32-bit integers), followed by
the sums of all word indices and of the values seen before increment
(two little-endian 64-bit integers). The [oracle](touches.py) counts
visits independently of the updates. A word visited C times contributes
C(C − 1)/2 to the old-value sum in the write case. The read-only path
returns zero for both table-dependent fields. A second implementation
in the tests accumulates the values one visit at a time.

## Address coverage

These counts are distinct 4 KiB **virtual** pages touched in the table.
They follow directly from the generated indices. Physical allocation,
page faults and page size depend on the operating system. No such host
observations enter the estimates.

| Span | Hot, both lengths | Spread, 65,536 visits | Spread, 262,144 visits |
| --- | ---: | ---: | ---: |
| 256 KiB | 4 | 64 | 64 |
| 8 MiB | 128 | 2,048 | 2,048 |
| 64 MiB | 1,024 | 16,091 | 16,384 |

The 24 inputs yield 12 read vs write comparisons, 12 hot vs spread
comparisons, 16 adjacent span comparisons and 12 visit-count
comparisons. Only the last group changes the instruction count.
The two larger spans reach almost as many distinct pages
at the shorter length as at the longer one, even though the longer loop performs
four times as many updates. This separates cost proportional to
the number of distinct pages from work paid on every visit.

## Reproduction

Run the [child timer](TRIAL_CLOCK.md) protocol using the control and
[Rotation](ROTATION.md) clients. The four treatments for each length
and span share a balanced order. Each CPU supplies eight native and
two metered runs per client on each input, 576 launches across both
CPUs. Offline replay of the archive uses no assembler or linker.

```sh
python3 -B -m unittest experiments.locality.test_touches
python3 -B -m experiments.locality.touches --register new-touches-inputs.json.gz
```

## Recorded results

At 262,144 visits across 64 MiB, the two later native medians for
writes were 58.735 and 56.702 ms. Restricting the addresses to the
low sixteenth reduced them to 4.598 and 5.011 ms. Rotation predicted
1.433 ms in both cases on CPU 0. [Traffic](TRAFFIC.md) predicted
48.964 and 4.402 ms. Reading across the whole span still cost only
1.433 ms in the model, against 2.191 and 2.220 ms on the CPUs.

Eight read versus write comparisons had disjoint native time ranges
in the same order on both CPUs. Rotation tied all eight. Traffic got
all eight orders right. It detected all six write penalties of at
least 2× but only six of ten such gaps between adjacent spans.
Each candidate returned identical estimates across all four readings
on every input. The [access study](ACCESS.md) includes the replay.
[Scattered writes](SCATTER.md) vary the number of distinct pages
while keeping the virtual range wide.
