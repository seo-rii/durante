# Kernel transfers at equal application work

The [one-byte input study](READCALLS.md) includes parsing and library
calls. This control asks whether an ordinary measurement can distinguish
the cost of reading from that of writing when the application executes
the same number of instructions and transfers the same number of bytes.

## Protocol

One [static Linux x86-64 executable](buffer_ops.S) echoes 4, 16 or
48 KiB of binary data. Each run starts with a fixed 4 KiB read from
stdin. The first three ASCII digits select the payload size, direction
and chunk size, followed by LF. The remaining header bytes are zero
padding. The [generator](buffer_ops.py) sets payload byte i to the low
eight bits of `i ^ (i >> 8)`. Short transfers and syscall errors fail
the run. Every successful case must reproduce the entire payload.

All runs transfer N payload bytes in each direction. The selected
direction uses chunks of C = 1 or 256 bytes. The other direction
uses 4,096 bytes per call. For each size, these four combinations
form the positions of the [balanced schedule](assembly_clock.py).
The timed input is a regular temporary file. The output goes to a
drained pipe. Direction comparisons include the cost of these
different endpoints. Neither wall duration nor kernel CPU time
enters the estimate.

| Selected direction | Successful reads, including header | Successful writes |
| --- | ---: | ---: |
| Read | 1 + N / C | N / 4,096 |
| Write | 1 + N / 4,096 | N / C |

The counts are derived from successful full transfers. Both loop
bodies contain seven instructions including the syscall. Setup uses
23 instructions, resetting the pointer and selecting the output
length uses three, and exit uses three. Every metered run therefore
must have exactly `29 + 7 × (N / C + N / 4096)` instructions and
zero MOVS or STOS bytes. Switching direction at fixed C preserves
this total. Changing C at fixed direction changes both the number
of calls and the instructions for issuing them.

The 12 inputs give six chunk-size comparisons, six direction
comparisons and eight adjacent size comparisons. On each CPU each
input gets eight direct launches and two per client. Both the
untagged control and [Rotation](ROTATION.md) use the same live
clock and [child timer](TRIAL_CLOCK.md).

## Reproduce the checks

Run the [tests](test_buffer_ops.py) from the Durante checkout.
They verify all outputs, bad headers and short reads, registration,
instruction layout, pairings and execution order. The assembly
tests require GNU binutils on Linux x86-64.

```sh
python3 -B -m unittest experiments.locality.test_buffer_ops
python3 -B -m experiments.locality.buffer_ops > buffer-ops.json
```

## Recorded results

At 48 KiB, one-byte reads took 27.668 and 26.849 ms at the later
native medians. One-byte writes took 39.576 and 38.438 ms. On CPU 0
Rotation predicted 1.215 ms for reads and 1.216 ms for writes.
[Traffic](TRAFFIC.md) predicted 11.740 ms for both. The seven-instruction
loop exhausted the delay allowance. Both reports had 85 sampled
blocks and 174,080 delay units, exactly 2,048 per sample.

For all six chunk-size comparisons the native medians differed by
at least 2× on both cores. Rotation detected none of these large
gaps. Traffic detected four. Neither candidate matched any of the
six ratios within a factor of 1.30 on both cores. For each candidate,
all four estimates agreed exactly on each of the 12 inputs. See the
[control replay](ACCESS.md) and the [reader with parsing](READCALLS.md).
