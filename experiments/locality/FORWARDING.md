# Reloading a vector after narrow stores

How much does an aligned 16-byte load cost when the previous two
instructions wrote its low and high halves separately? Can a single
measurement distinguish this pattern from a load in a separate slot
of the same cache line? This matters for generated code that spills
two scalar results and uses them together in a SIMD operation.

The [assembly control](forwarding.S) has one Linux x86-64 executable
with 16 loops. Each run takes four ASCII digits, with no newline.
The [generator](forwarding.py) enumerates every combination.

| Digit | 0 | 1 |
| --- | --- | --- |
| First | Stack via `%rsp` | Static array via `%rdi` |
| Second | Reload immediately after the last store | Move eight independent additions between the stores and the reload |
| Third | Two 8-byte stores using `movsd` and `movhpd` | One 16-byte `movapd` store preceded by a `nop` |
| Fourth | Read the separate slot at offset 32 | Read the written slot at offset 16 |

Both slots are 16-byte aligned within the same 64-byte line. Each loop
begins at a 64-byte boundary. Both storage areas are initialized before
dispatch. Within each **target** pair, the loop instructions differ only
in the displacement of the SIMD load. A **shape** pair keeps the write
size and total instruction count fixed but changes the number of store
instructions. A **distance** pair moves the independent additions
from after the load and accumulation to before the load. This changes
instruction distance without enforcing a hardware delay.

## What to compare

For each fixed storage and spacing, first subtract the separate-slot
time from the written-slot time for each store shape. The difference
between those two gaps measures how the cost of reading the same
bytes changes with store width. This comparison also provides a
control for the additional store instruction in the split variant.
It cannot identify the hardware forwarding path or give the latency of
one isolated load. Multiple iterations can overlap.

The [plan](forwarding.py) uses `storage`, `distances`, `shapes` and
`targets` as comparison keys. Each list contains eight pairs in
the 0 to 1 direction of the corresponding digit. For example, the
first target pair compares `stack/immediate/split/separate` with
`stack/immediate/split/reload`.

## Independent checks

Each run executes 27 setup and dispatch instructions, 1,048,576
iterations of 15 instructions, two readback and jump instructions and
16 instructions for output and exit. This gives **15,728,685**
instructions including system calls, with no REP operations.

Each iteration adds (127, 131) to two 64-bit lanes, starting at
(400001, 700003), and writes the new pair. A separate vector
accumulates every load. The program writes eight little-endian
64-bit integers.

* Words 1 and 2 contain the final values read from the written slot.
* Words 3 and 4 contain the lane sums. Separate loads see the initial
  pair on every iteration. Reloads sum the two progressions starting
  with their first updates.
* Words 5 through 8 contain the four independent accumulators,
  increasing by 5, 8, 11 and 14 on every iteration.

The [unit tests](test_forwarding.py) check input packing, both sets
of sums, the fixed work count and the orientation of every contrast.
Use `prepare(root)` in a private directory to assemble the ELF and
obtain the plan and cases.

```sh
python3 -B -m unittest experiments.locality.test_forwarding
```

## Replaying the overlap

In the [Phase replay](PHASE.md) four of the eight changes of read
target slowed the loop by at least 2× on both CPUs. All four reloaded
the two recently stored halves. The control detected none. Phase
detected all four and kept all four other pairs below 2×.
For changes in store shape and read target the number of ratios
within 1.30× of both native medians rose from 4/8 to 8/8 on each
axis. The other two axes stayed at 8/8. These comparisons reuse
the same 16 runs per CPU and repetition.
