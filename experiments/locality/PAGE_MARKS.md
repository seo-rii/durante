# Counting the same keys with two ways to update memory

One [static x86-64 executable](page_marks.S) counts visits to 2,048
keys. It varies the instruction that updates each counter, the spacing
between counters and whether the program first clears the whole table.
The logical keys, their order and all returned counts stay identical
at a fixed number of visits.

## Input and output

Supply four ASCII digits, each 0 or 1, with no newline.

| Position | 0 | 1 |
| --- | --- | --- |
| First | 32,768 visits | 131,072 visits |
| Second | Dense, 4 bytes between counters | Sparse, 4,100 bytes between counters |
| Third | Fresh BSS | Cleared by explicit vector stores |
| Fourth | Separate load, subtraction and store | Single memory subtraction |

The 32-bit generator starts at `0xa2c79f65`. Each visit applies
xorshift32 with a left shift of 13, a right shift of 17 and a left
shift of 5. The upper 11 bits of the resulting state select a key.
For example, `0101` requests the shorter run with sparse counters
in fresh memory and a single `subl` per update.

Each visit subtracts one modulo 2³² from a zero-initialized 32-bit
word. At the end a shared loop reads and negates every counter.
The program writes exactly 8,192 bytes containing 2,048 unsigned
little-endian counts in key order. The [oracle](page_marks.py)
increments counts in a compact list and checks the entire output.

| Visits | Least frequent key count | Most frequent key count | Dense pages | Sparse pages |
| ---: | ---: | ---: | ---: | ---: |
| 32,768 | 4 | 29 | 2 | 2,048 |
| 131,072 | 39 | 91 | 2 | 2,048 |

## What the comparisons isolate

The table occupies 8,396,800 bytes starting at a 4 KiB boundary.
Sparse key K has offset 4,100 × K bytes, so it lies on page
K + ⌊K / 1,024⌋. Both layouts place the word at the same offset
within its page, 4 × (K mod 1,024). Every key appears in both runs.
Page counts describe touched 4 KiB virtual regions during updates.
Physical page size, allocation and faults depend on the host.

The two loops start on 64-byte boundaries. Their first 12 instructions
generate the same key and word index. The split form uses a load,
register subtraction and store. The memory form uses one subtraction
at the same indexed address. Both keep the base and index registers
intact until the next iteration. There are 17 instructions per split
visit and 15 per memory visit. The fixed setup and readback cost is
14,370 instructions.

On cleared inputs the same executable first zeros the entire table
with four aligned vector stores per cache line. This adds three setup
instructions and 131,200 iterations of seven instructions each.
Clearing time is included in the native CPU measurement. The cleared
cases test whether the model charges again for pages already written.
Short and long runs on the same key set help distinguish a one-time
cost from repeated updates.

The [registration](page_marks-inputs.json.gz) contains 16 inputs and
eight matched pairs along each of the four axes. The [tests](test_page_marks.py)
check the registration, exact instruction counts, disassembled loops,
invalid inputs and output of every case. Run from the Durante root.

```sh
python3 -B -m unittest experiments.locality.test_page_marks
```
