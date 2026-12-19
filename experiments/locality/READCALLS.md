# Reading a bit stream one byte or one block at a time

The two programs update the same running counters on the same bytes.
Their requests to Linux have different sizes. Can a fixed CPU estimate
recover both the faster method and the size of the speedup?

## Problem and programs

Read one line of 1 through 131,089 ASCII bits, followed by LF and EOF.
Print the length of the longest contiguous string of ones, followed by
LF. An all-zero input gives zero. The line `1101111011` gives four.

Build [readcalls.cpp](readcalls.cpp) as static C++20 with GCC and Clang
at `-O2`. The only source difference is the capacity passed to
`read` on standard input. The **byte** program requests one byte.
The **buffer** program requests 4,096 bytes. Both consume exactly the
number returned by each successful call, retain the current run
between calls, retry on `EINTR` and reject other errors. Each validates
the complete stream, including its length and terminator.

## Inputs and answers

The [generator](readcalls.py) draws one bit at a time using Python's
`Random` with seed `0x451def13`. Each longer line extends the preceding
bit sequence. Place a run of ones between two zeros around each listed
boundary reached so far, with equal halves on either side. All three
boundaries are multiples of 4,096. Splitting the resulting sequence on
zeros and taking the longest field gives the answer.

| Bits | New boundary after bit | Answer | Byte calls | Block calls |
| ---: | ---: | ---: | ---: | ---: |
| 8,192 | 4,096 | 42 | 8,194 | 4 |
| 32,768 | 20,480 | 58 | 32,770 | 10 |
| 131,089 | 69,632 | 74 | 131,091 | 34 |

The call counts assume full reads while enough data remains, no
interrupts and a final check for EOF. These are derived values.
The [direct comparison](benchmark.py) supplies the bytes in a
rewound temporary file. A pipe can produce shorter reads. The native
CPU time includes both user and kernel work. Accounts of the relative
cost should also allow for startup, validation and the code around
each read.

The [tests](test_readcalls.py) verify the unique maximum, registered
input and answer hashes, and prefix relation. All four builds handle
runs ending at and beyond block boundaries and reject malformed inputs.
A test-only wrapper interrupts two reads, limits the others to three
bytes and can substitute an error for the final EOF.

## Schedule

The [schedule](walk_measure.py) includes 12 executable and input pairs
on two CPUs with the child timer. There are 192 native and 96 metered
runs across both clients. Use six buffer-to-byte time ratios within
compilers and eight size comparisons between adjacent inputs of the
same executable. The separate [worker comparison](TRIAL_LIMITS.md)
uses the 2 through 256 ms grid.

## Recorded results

For 131,089 bits the GCC byte reader took 79.145 and 79.275 ms at
the two later native medians. The first estimates on CPU 0 were
1.526 ms with [Rotation](ROTATION.md) and 72.854 ms with
[Traffic](TRAFFIC.md). The buffered reader took 1.015 and 1.063 ms.
Traffic predicted 1.409 ms. It recognized all six faster methods,
but none of the six direct ratios came within a factor of 1.30 on
both cores. An error under half a millisecond on the faster program
can move a large speedup outside that band.

The worker's later CPU means for the long GCC byte reader were
88.302 and 96.597 ms. Across all 12 cases, the first Traffic estimate
on each CPU matched all 94 unanimous worker decisions, up from 70
with Rotation. Each candidate stayed within 1% across four readings
on all 12 cases. See [the replay](ACCESS.md) for the scoring rules
and commands.
