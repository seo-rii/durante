# Durante DynamoRIO client

Build `libdurante.so` using the [repository instructions](../README.md).
Release builds inline DynamoRIO's instruction and operand accessors
with `DR_FAST_IR` to reduce translation time. These accessors depend on
the SDK's in-memory layout. Keep the exact SDK and runtime together
and rebuild the client when changing versions. The entry tests exercise
both the inline and library accessors against the SDK.

Launch it with `-outdir ABSOLUTE_PRIVATE_DIRECTORY`, optionally followed by
`-rep_bytes`. Add `-protect_meter` to isolate the counters, code cache and
records from the measured application; this requires the prepared runtime
launched with `-durante_window BASE` (the `durante run --protect-meter` flag
sets both) and reports `meter_protection_version: 1` in each image's start
record. The collector turns a tree whose images all carry it into
`meter_protection: {"version": 1}` in the measurement; `SECURITY.md` lists
every receipt field and its scope. The measurement contract keeps
`counter_integrity: application_mutable` either way. See
`client/meter_protect.h` and `SECURITY.md` for the protected ranges, the
per-store range check, the allow-listed system calls and the compatibility
limits. Add `-disallow_cpu_feature avx` and/or
`-disallow_cpu_feature simd` to stop before selected instructions execute.
Add `-cpuid_profile x86-64-v1` or `x86-64-v2` to report one fixed virtual
processor to application CPUID/XGETBV ([CPUID profiles](../docs/CPUID_PROFILE.md)).
Values are exact lowercase spellings and duplicates are rejected. The earlier
single-file `drmeter -o REPORT` interface is not used.

Each application basic block adds its instruction count to thread-local state.
For ordinary instruction counting, the client can charge every block inline,
including dynamically linked executables, shared libraries and generated code.
This path requires client-owned raw TLS slots and runs with the latency model,
cache probe and count-location profiling disabled. It also supports `-rep_bytes`
and `-live_work_v1`. With `-latency_bound` or its `-memory_operand_bytes`
extension, a callback charges each block, even when the live clock is off.
The inline entry preserves application flags, including values a signal handler
may inspect. Its scratch registers spill to client-owned TLS slots.
A restore-state handler recovers them if the runtime translates a thread inside
the entry. Each memory write records a packed checkpoint with the low 17 bits
of the write's address, its length and its block suffix. One move stores
this 32-bit immediate without a scratch register. With `-memory_operand_bytes`
two moves first store the write's suffix
and operand widths in a further slot, and settling reads them with the word. A
block entry stores zero there, or its callback clears it. Callbacks settle the word into the
checkpoint state before they read or replace it. Each knows the write it
expects (the REP instruction it observes, or the write or continuation the
runtime replays) and takes the full address from it; a word whose low bits do
not match leaves no checkpoint. The low bits identify the write because the word
and the expected write are in the block being executed: every entry clears the
word, and every settling callback names a write of the current block. Traces
are off, and the runtime does not elide jumps or calls for a client, so a block
is about `-max_bb_instrs` (256) contiguous instructions, under 4 KiB. A block whose code still spans 128 KiB
less 16 bytes or more (with `-max_elide_jmp` or `-max_elide_call`) stores no
packed words. A write that does not fit the word (a suffix above 1023
instructions) or such a block takes the callback instead.
The client checks the span only on reaching the first write during
translation. The scan visits application instructions, so inserted meta
instructions leave the result unchanged. Blocks with no writes skip it.
Flat entries also bypass the startup selector used by the adaptive layout.
Their code is independent of thread progress and needs no saved translation
table from that selector.
`tests/checkpoint_identity.py` runs a build that also stores every write's full
address and aborts if a settled word is kept or dropped differently from the
full address; it covers HotSpot, V8, PyPy, PHP's JIT, `tests/jit_stress.py` and
a fixture that writes its own code. The restore-state handler also returns a
stored entry charge when a relocated
thread will enter the same block again. The layout depends only on the block, so
no translations are stored. A retry's first-block checks move from block entry
to the replay, REP, signal and snapshot callbacks. The entry sequence for each
block size and the write checkpoint are encoded once per process and inserted
as raw copies, with only a write's packed word patched. The
runtime otherwise re-encodes every inserted instruction of each new block, which
dominated block building for interpreters and generated code.

With `-live_work_v1`, the inline entry counts down to the thread's next
publication boundary instead of adding to the instruction count: the countdown
is the only counter it updates. Callbacks add the distance the countdown has
moved to the instruction count before they read it, so they always see the full
count. The entry reads the countdown's sign from its top byte with one MOVZX,
so it still never reads or writes the application's flags. A
negative countdown takes the checked callback, which handles the publication
boundary, replay and additions near overflow and charges the block. All blocks
reach it through one routine, generated once per process. An entry stores its
count and first address in the thread's state and jumps there through a pointer
in that state, with its resume address in RCX. Nothing in the entry depends on
where it is placed, so the whole entry is encoded once per block size and copied
with only the block's address patched; building a block encodes no context
switch. The routine moves to a stack the thread owns, saves the flags and the
general registers a C function may change, clears the flags and calls the
callback. It saves no vector or x87 state: the callback and everything it can
reach are compiled to use the general registers only, and
`tests/test_boundary_callback.py` reads the built client to check that. The
runtime defers asynchronous signals and translation while a thread is in the
routine or the callback, as it does inside a clean call. The prepared runtime
finds the block from the first address the entry stores and unlinks it for a
deferred signal, so the signal is delivered when the thread leaves the block.
On the raw TLS path, a regular sample can also publish earlier work if
at least 256 instructions are pending and including this block would
still leave fewer than 4,096. This can avoid a publication-only callback.
Only completed instructions and REP bytes enter the new baseline. A
block ending exactly at the publication threshold can remain inline.
It leaves zero room, so the next entry publishes the completed work.
An earlier sampling or replay deadline still takes precedence. New threads
and replay force a callback at the next entry. An ordinary MOVS or STOS
keeps the instruction deadline until that operation's unpublished bytes
reach 4,096 with a live page. It never cancels an earlier request for a
callback. The prefix saves the pre-entry countdown before choosing the
callback or inline charge, and the callback marks an entry it has charged. If
relocation will re-enter an unfinished entry, the restore-state handler takes
that entry's charge back and re-arms a pending REP retry. Work
already published for earlier blocks remains visible.

The plain counter (no `-latency_bound`, operand bytes or `-protect_meter`)
uses raw TLS with or without `-live_work_v1`. An entry addresses its whole
state through the segment register and needs neither R11 nor the state
pointer. A single 64-bit slot holds the signed countdown in the low half
and the checkpoint in the high half. Each entry subtracts the block's
instruction count before testing the result. The countdown starts in
[−1, 2²⁴−1] and each block subtracts at most 2³¹−1. The result fits in
32 signed bits, with a zero top byte precisely when nonnegative.

The fast path takes eight flag-free instructions. It spills RCX, loads
the countdown into ECX and subtracts the block length with LEA. The
zero-extended 64-bit store also clears the old checkpoint. BSWAP and
MOVZX move the top byte to ECX for JECXZ. The fast path restores RCX.
Application write checkpoints replace only the high half of the slot.

A negative result sends the count and first address to the boundary
routine. It returns this provisional charge before publishing earlier
work. It then charges the block through the checked callback, restores
RCX and jumps directly to the application code. Relocation inside an
entry restores RCX while it is spilled and returns the provisional charge
once, however often the same stop is restored. Fork and new threads reset
the slot with the rest of the thread state.

The plain raw TLS counter also collects [locality](../docs/PROTOCOL.md#load-chain-locality).
A target is a zero-based instruction position. The client starts at zero
and selects the block containing the target. Add each gap to the last
target so block lengths cannot shift later samples. The first gap is
4,096 instructions.
Subsequent gaps vary from 3,584 to 4,607 using a per-thread xorshift32
sequence seeded with 1. This avoids locking onto one phase of a periodic
loop. Loader work can still move all later samples. On a successful
first stdin read after startup, the sampler keeps its next target
and adjusts five or six gaps within the same range. The new sequence
starts 24,576 instructions after that read. Publication keeps its own
deadline. The [protocol](../docs/PROTOCOL.md#block-activity) specifies
which reads qualify and how the adjustment reaches its target.

A candidate self-loop contains a scalar load through its own destination
register, or a single read that reaches the next iteration's address
through copies, zero extensions and invariant bit masks. The latter case
requires whole register definitions (including 32-bit writes), an unchanged
second address component and no writes to memory. Trace the next address
back through its copies so that later changes to a discarded copy have
no effect. Combined immediate masks and zero extensions must preserve
some bit of the read. Register-only instructions
can precede the load if the address stays unchanged. The slow callback gets
the address register from its saved frame or
the RCX spill, recovers the original count before charging and forces
just the following entry through the callback.
If both entries match, the fixed base and displacement cancel in the scaled
register difference. The first trip may start with NOP padding before
the target. A single serial load can also supply a pointer to the next
block on exit. Require that block to describe a read with the same base,
index and scale. The inferred distance ignores any displacement change.
For an unrolled chain, one additional TLS store before the second load
preserves the intermediate index. The first hop counts even if the loop
exits on that iteration or a round trip ends at the original address.
Neither fast entry grows. The sampler reads no target memory. A signal
transfer, code replay or state relocation cancels pending samples.
This telemetry does not enter the live page.

The same deadlines select [block activity](../docs/PROTOCOL.md#block-activity).
Positive immediates in the slow path are ordinary instruction counts. Tags
with the top two bits `11` describe load chains. For other blocks with up
to 255 instructions, a tag with top bits `10` packs the count in the low
byte, a conditional-branch flag, two saturated two-bit counts, a seven-bit
loop cost and two four-bit register indices plus a two-bit scale. The
loop cost accounts for independent register clears, including vector
self-XOR, and two overlapping ten-cycle integer divisions. A short
reduction can combine one moving four- or eight-byte vector load with a
separate accumulator that survives the loop edge. A six- or seven-
instruction body has a nominal lower bound of two cycles. The target's offset limits how much longer
blocks contribute to divide and excess totals. The divide window
narrows from 16 to 8 instructions as the loop excess increases from
zero to eight quarter cycles. Pressure uses the complete
capped loop cost at every regular sample. When a loop writes a byte or word,
its register reads wait for just the parts they use. These assumptions
apply only to the [ordinary sampler](../docs/PROTOCOL.md#block-activity). The
plain entry template patches that immediate, the read word and the two
halves of the PC. The fast path still subtracts the original count.

The upper 32 bits of the slow callback's count slot carry the number
of instructions that read memory. For a block of at most 255 instructions
the count fits in the low byte. A direct self-loop outside the load-chain
path can use the remaining bits for two 12-bit descriptions of moving
read or write operands. Each holds two register numbers, two zero-extension
bits and a scale. In a direct loop over arrays with a common index,
a packed extending byte or word load can precede a wider stream in
both the region and stride observations, regardless of instruction
order. This leaves the wider stream eligible for the dense secondary
page check. A scalar self-loop under 128 instructions with one read
and two streams can use bit 7 of the low byte to select a base comparison.
The other seven bits then hold a second capped excess. If the bases differ
the client uses this alternative. Both costs retain any register recurrence.
The client resolves the operands from the saved registers
on two regular samples and their forced successors, up to eight sample
intervals apart. Two large steps in the same direction across a large
area can raise `pressure_x128`. Write-only loops need a fixed step.
In a block with reads but no eligible entry address, a step of 1 to 64
bytes in the first expression can supply the earlier address once.
This covers register copies and a moving index next to a fixed stack
reload. A dense write-only loop leaves the read footprint unchanged.
For a short self-loop that copies one scalar or reads two fields
and writes a result, codes 73 and 74 retain one and two reads,
respectively. When both streams advance by the same small step,
the sampler remembers the output page in the ordinary region history.
A non-self branch can supply the same observation for two MOV reads
and one MOV store when one read is adjacent to the store. In either
case, a new output page uses the dense second stream allowance.
A later read of that resident page incurs no second insertion.
Outside self-loops, a conditional can recover the first read's index
through register copies. Two spare first-stream codes record zero or
sign extension of a 32-bit index. Each has a separate form carrying
a signed branch target. Decode the original path independently of
the observed region. A narrow index cannot continue a pointer chain.
A 32- or 64-bit indexed scalar update in a short self-loop can use a
free second stream field to save three register numbers. It must
update the loaded operand directly or unconditionally store a result
computed from it. The sampler checks that the read and write
bases agree and that the key repeats on the next iteration. Six
consecutive confirmations at one loop can raise pressure. The first
moving stream, both read costs and the indirect count remain intact.

A conditional block of 5 to 48 instructions can instead carry two
scalar read and write pairs in the spare auxiliary word. Each of
the two stores must have a matching earlier 32- or 64-bit read.
Accept moves between a register and memory, along with the memory
operands of ADD, ADC, SUB, SBB, AND, OR and XOR with a register.
A memory destination in such an instruction counts as a store.
It still needs a distinct preceding instruction reading that location.
Match the width and full address expression, including displacement.
Require a zero displacement on the first store, except when writing
two adjacent fields in reverse order. The latter must share base,
index, scale and width with displacements of zero and one field width.
Reject stack addresses, locked operations and even partial changes
to an address register between the read and the store. Normally both
addresses must remain live through the branch.

On a backward edge the block may compute a pointer or index and
reuse that register after the last store. For a single zero-offset
update or two adjacent fields as above, the client can save this
one component in the spare second-index slot just before the final
store. This adds one TLS write per execution of the matched block.
It requires a missing entry address, a register defined in the block
and no other use of the slot. The other component must remain live
through the branch. The existing successor callback combines the
saved value with that register and counts the record once. It reads
no application memory and requires no additional callback.

The read count may share its word with a nonzero `ACT_COMPUTE`
cost. In that case the pair check uses just the low byte for the
count. The ordinary pressure calculation still uses the whole word.
This interpretation requires an empty first stream and a clear exit
bit. An existing auxiliary tag or a saved element keeps priority.

Two 32- or 64-bit loads followed by a register test for zero and
JE or JNE can use the same successor callback. In a four-instruction
block, accept adjacent fields with the same indexed entry address.
In a longer block of up to 48 instructions, require computed addresses
and no entry address. The loads may overwrite the first base and a
shared index if both registers can be copied to spare TLS slots before
the first load and the second base survives. This costs two extra TLS
stores on each execution of such a block. Skip blocks containing
instrumentation that could change registers, including emulated
instructions. Bits 22 and 23 mark the zero test and which load it uses.

If a regular observation lacked an address, the first pair can supply
one. A read already observed at entry still counts once. Each pair
can incur a delay after two consecutive moves of at least 32 KiB at
the same site, no more than eight regular samples apart. Apply the
indexed distance bands of 8, 16 and 32 cycles at 32 KiB, 512 KiB and
4 MiB only on a miss in a separate 64-set, four-way line history.
Motion uses the register expressions without constant displacements.
Expressions less than 64 bytes apart share one cost. A restart or
interrupted sample breaks the comparison. This uses the ordinary
`load_delay_x4` counter and leaves the report format unchanged.

For a zero test, track the selected operand on its own. Two adjacent
fields still use the record base. Two distinct expressions can point
to different cache lines even when less than 64 bytes apart. At the
same site within eight samples, require a move of more than 64 bytes
to a new line and a nonperiodic branch. A different successor or
an insertion into a separate 256-page history can expose the wait.
Use the pointer bands of 8, 16, 32, 64 and 128 cycles, with transitions
at 4 KiB, 32 KiB, 512 KiB and 4 MiB. Cap this wait at 16 cycles on a
page hit. Charge only the larger of this wait and the ordinary pair
cost. The line and page observations estimate locality from sampled
registers. They do not measure hardware cache misses.

A loop can read a dense stream of 32-bit keys and still wait on
a scattered table. Use bit 23 without bit 22 on a paired update
to identify a single lookup in a conditional self-loop. Require no
conflicting auxiliary or saved element and at most 48 instructions.
The key must directly index a 32- or 64-bit load with a stable base
and no displacement. Its result must supply the index for a later
access, possibly through register copies. A later load using the
original key cannot establish this dependency.

* For one or two plain stores after two or three scalar reads, at
  least one store must use the lookup result as its index.
* A 32-bit lookup can instead supply a third and final memory
  access. Accept a 32-bit read or an unlocked add, subtract,
  increment or decrement of a 32-bit word. Both indexed accesses
  require a four-byte scale, zero displacement and a stable base
  outside the stack pointer. They may share a table. An update
  must read and write the same word and counts as one read.

Exclude blocks with instrumentation, a changed table base or a
branch that writes a register.

Accept either a moving pointer to the next key or a fixed base
plus a distinct element index scaled by four. Match the first read
against both the address and the stream recorded for the block.
In the indexed form the base must survive the entire loop body.
The cursor may move after reading the key. A separate register
holds the loaded key for the table lookup.

Save the key in a spare TLS slot before the first lookup. At the
existing successor callback, require a taken back edge and an
observed four-byte advance or retreat of the key stream. Recover
the lookup address without reading application memory. Keep the
ordinary entry observation and stream accounting. Charge at most
one pointer wait for the lookup when the same site and flow recur
within eight regular samples, the distance exceeds 64 bytes and
both the paired line history and the zero-test page history miss.
A loop exit, different stride or interrupted sample breaks the
comparison. No new report field, callback or history table is needed.

Bounds checks can split this dependency across three blocks. The
first two must each load a 32-bit word, compare the result with a
32-bit register bound or its zero extension with a 64-bit bound,
and branch forward on an unsigned out-of-range index. The second
load indexes a word with the first result. The last block uses the
second result for a single 32-bit load, store or counter update,
advances the input cursor and branches back to the first block.
Require distinct, stable input and lookup bases and no displacement.

The auxiliary word identifies a checked read or final block
(high byte 0x7d or 0x7e). The final block records overwritten
registers in bits 0–15. Bits 16–22 can also preserve an indexed
update, reduction store or feedback load. Use the address and branch
displacement in the existing descriptor to reconstruct that probe.
If any bit would change, keep the original probe alone.

Match the two actual fallthrough edges and the taken back edge
from separate regular samples. At the back edge require a step of
one word. A live input cursor can advance by one with a scale of
four or by four with a scale of one. In the latter case either
register can be the cursor. The other must stay fixed. A final
load directly into the cursor disqualifies the loop even if its
value happens to give the expected step. The first fallthrough
and the step must both have been seen within eight regular samples
of the second fallthrough. These observations can come from different
iterations, so a change between samples can go undetected.

There are two ways to recover the address. Both guards must use the
same form.

* If both bases are live at block entry, require the base registers
  to survive the loop body. Compare the input base across the back
  edge and use the sampled entry address of the second load.
* Both guards may instead begin by loading their respective 64-bit
  bases from fixed stack slots. Bit 10 of the checked read identifies
  this form. Bits 11–14 and 15–18 name the base and index registers.
  Sample the index at entry and recover the base at the successor.
  When the indexed load overwrites the base, copy that register to
  the spare second-index TLS slot immediately before the load.
  Compare input bases only at sampled first fallthroughs and table
  bases at sampled lookups. Reject equal base values. A change to
  either observed base breaks the comparison, even if the same
  registers are used again.

Keep the existing indirect read and index pressure accounting.
Only the second indexed load can incur the lookup wait. Apply
the same distance, line and page checks as for a single-block
lookup. The sampled addresses stay in thread-local state. There is
no extra application memory read or successor callback.

With a single divide and positive excess, repeated adjacent reads
from a moving record can overlap the divider. The client reports
`overlapped_divides` separately and retains the full `divides` count.
For two or three unsigned divisions followed by remainder-indexed
reads, zero units in the first divider field can identify an
independent issue window and a sampled remainder. The second field
holds the first input registers, width, scale and independence flag.
Check the divisor before computing the remainder. Movement uses the
existing two-step index history without reading the table.

For each confirmed step over 32 bytes, look up the second sample's
page in a four-way history of 1,024 pages per expression position. On a miss, raise
that sample's pressure to the cap once. This distinguishes a recurring
stride within a few pages from a longer sweep. Keep both expressions
current even when the first misses. The extra history never increments
the ordinary address or region counters.

A single write stream can also explain why a later memory comparison
sees a new page in its own history. Start from an ordinary MOV store
with a known entry address and no displacement. Confirm the same step at two
consecutive samples and require the instruction count to account for
the whole movement. Remember just the most recent range. A short
computed comparison using a single base and no displacement can cap
the extra delay inside it. On a comparison page hit with both addresses
inside the range, a last move below 512 KiB can also avoid a movement
charge. The store's cost, history insertion and allowance for a change
of branch remain the same.

If no moving expression is encoded, a SIMD read that feeds a store
back to the same operand can describe a dependency across updates.
The sampler follows the low 128 bits and the upper part separately.
It counts up to three dependent operations on the stored value.
It compares destinations at regular samples and occasionally at the
next update. Repeated use of one word can expose the full store delay.
Two alternating words can hide half the delay. A continuing sweep
can hide the whole delay. A short run of equal addresses after a
sweep prompts an adjacent check. No new raw TLS slot or fast-path
instruction is needed.

Another reserved descriptor identifies a store in the final block of a
multi-block loop with no reads in that block. Repeated insertions in a
separate page table at the same PC can increase pressure. They never
contribute read addresses or regions.
One more descriptor can identify an address that is available only
at the successor of a conditional block. A lone memory comparison or
a dependent read with a matching write can qualify. The callback checks
motion of the saved registers at the same PC. It never follows a pointer.
If a dependent read instead ends a series of reads with no further
writes, the callback can defer its cost. Two successive moves of less
than 32 KiB at that PC suppress the deferred cost. The read and indirect
counts still include that instruction. When a division occurs in a
block with no entry address or loop excess, the client can observe
a memory comparison even with other reads. A separate register
load immediately before the comparison also qualifies if the address
survives. These observations use the saved distance to distinguish
wide movements from repeated lookups in a small table. On a local
lookup keyed by the direct read, a long run of identical branch
outcomes can hide a second read. For a keyed lookup or a single
computed comparison or update, repeated large moves to fresh pages
can instead contribute to `load_delay_x4`. A lone read-modify-write
with a computed address also qualifies. Where two indirect MOVs use
different computed record bases and the same displacement, the client
can preserve the second before the load and check both pages at the
successor.

Two scalar MOV loads feeding a register CMP can both lose their
addresses before the comparison. When the entry registers suffice to
recover both expressions, save both values and sample one region at
the successor. Choose the operand that moved farther, with ties going
to the lower address. An isolated load through a stationary base also
has a separate check for repeated switches between distant pages.
Both checks use register values alone.

In direct self-loops without division, SETcc followed immediately by
MOVZX from the same byte into a full register can use an extra issue
slot. A longer register or memory dependency still determines the cost.

The client also checks for a scalar store that supplies the next
iteration's load. It traces the movement of address registers across
the loop edge and the data path from the load through the store.
With two read streams the cost already attributed to extra reads
can overlap store forwarding. An 8- or 16-bit store followed by an
extending reload gets a separate allowance, including an extra cycle
for sign extension.
In a loop with a hot sampled page, a denser first stream can hide
growth of the second. The successor can confirm a wider step and
a new page there without changing the address sample count.

A plain copy can have zero latency. A computed memory comparison
feeding a conditional move can defer recurrence pressure until the
address moves repeatedly. A scaled indirect lookup can use the motion
of the first direct read. A division whose remainder controls the loop
can defer the excess until the successor reveals whether the quotient
continues a run of ones. When the next dividend overwrites the
quotient, a recognized six-instruction loop can use an unsigned
comparison and subtraction on its input pair. A separate check for
32 uninterrupted visits preserves the divider issue interval on
long runs. These observations share the ordinary sample schedule
and never export register values.

For short conditional blocks, a change of successor can raise the cost
of an isolated direct read or a test of the lowest bit. A single
observed stream can share the pressure allowance of a direct read.
Multiple narrow stores from registers in a block with multiple reads
can charge sustained integer pressure. Blocks with no reads can encode
a fixed cost for multiple integer multiplies or
bit scans, multiple packed integer shifts, or a branch that tests
the quotient or remainder of a division. Mixed groups pay the largest
eligible cost once. On a backward conditional edge a register recurrence
may cross a two-instruction test of bit zero. Keep its residual only if
the branch returns immediately to the same body. A five-instruction
unsigned division can also cross one conditional check. Verify both
inputs on return against the previous divisor and remainder. These
returns share the pressure cap with any change of successor.
Static analysis distinguishes
a dividend supplied by the current block from a possible dependency on
the preceding iteration. In blocks without a conditional branch,
multiple shifts and rotates can add pressure even when a load or a RET
also reads memory. This can also apply to an earlier branch target
outside the block. At a forward conditional branch, count only
rotates in this group. These cases reuse the existing read word
and the same per-sample pressure cap. With at least two rotates
a chain of dependent GPR operations can increase their cost.

When the lengths of two adjacent loops vary together or by opposite
amounts, a complete probe can identify a pattern in one loop.
The client remembers both directions only after a separate complete
probe of each. A contradictory measurement cancels that direction.

A single short register loop can also restart regularly. The sampler
compares two traversals in each of two separate probes. Similar lengths
can explain regular branch outcomes. Overlapping two recurrences
additionally requires evidence that all tracked operands are reset.
Changing an accumulator in the intervening code can preserve the
dependency, so a change alone is insufficient.

In a short self-loop with one read and no address or other special
cost, the excess above issue applies only on a confirmed self-edge.
The entry and read costs remain even if the branch exits immediately.

The short path check accepts direct jumps and a direct call followed
by a return block in the same traversal. For a jump straight back to
the head, the client can distinguish whether the preceding conditional
was taken. It retains the target offset and checks the completed path.
A backward jump must be the only intermediate block on a single path.
A nearby head can overlap up to two direct reads with the transfers.
A longer trace can identify a conditional whose outcomes repeat
despite occasional mismatches. This needs a common lag in two
successive traces, and it leaves the base entry cost intact. Use up to
64 outcomes to reject a misleading prefix. Two traces of an irregular
branch with a single direct read can instead expose extra latency.
When an address comparison at a changing branch also incurs a memory
delay, the independent branch cost can use the load delay counter.
An indexed table lookup may share an index register with other
branches in the trace. Those branches need their own history of
correctly predicted changes before receiving a discount. Only the
register and stack pointer samples are compared. The client does
not read through either pointer.

Four complete copies of a short circuit with a single varying
conditional can qualify that site alone. A shorter 32-visit probe
also checks which way an entry load and comparison branch. This
accounts for the extra transfer when a small scan consistently jumps
over one of two conditional latches. When a fall-through path
consistently reads another stream with the same short stride, the
reads can overlap. Equal register addresses or a possible dependency
on a store from the last visit prevent this discount.

When two short conditional blocks occur in sequence, the first may
fall through repeatedly without a transfer. After 16 confirmations
the sampler can omit that block's entry cost. This leaves memory
and branch observations in place. A different successor or loss of
the second check resets the evidence.

A long trace can keep landing on the same part of a repeating
workload even when individual instruction samples move. The first
trace still requires 1,024 regular samples. At a trace start, the next
minimum separation is 128 plus the high byte of the thread's current
sampling phase. Every trace also requires 32 new changes. The phase is
read once, without consuming an extra random number or changing the
underlying instruction targets. An earlier trace can supply evidence
for at most 1,024 samples and is superseded when a new trace starts.

When the stack depth has varied at a branch with a distinct successor,
ordinary successor pairs use only the first 12 instruction positions
of a block. Long blocks otherwise contribute more changes just because
they contain more sampling targets. Address and stream checks retain
their own callbacks.

The longer trace measures how frequently each branch runs for chains
of tests on one loaded value or adjacent comparisons with two locally
computed read addresses. A single comparison can supply its address
at the successor. If no guard covers it, a short comparison can use
an unspent memory allowance for a change of outcome. Individual
outcomes can repeat at different lags. A complete 256-entry trace is required
to apply that estimate. For a longer route with several changing
conditionals and indirect reads, compare overlapping 64-block fragments.
One match may be a single stretch of a large shuffled traversal visited
twice. Require another matching trace before treating the route as
predictable. When too few fragments match, a changed successor at one
of the short sites can incur the ordinary branch allowance. On a
predictable route the client still checks for new pages reached by
distant steps at a dependent comparison.

A computed vector read can use the following entry to observe its
address. When two indexed reads share a loaded base, displacement,
scale and extension, combine the two indices from entry with the
loaded base at the successor.
If one required register would be overwritten, the client can save
it just before the read in the private slot used by unrolled chains.
These observations are mutually exclusive. No client load follows a
guest pointer. The client also recognizes a pair of dependent pointer
reads followed by a write back into the original record. Each of these
two patterns of dependent reads has a separate page history, and only
new pages with evidence of sufficient movement can add `load_delay_x4`.
A null-tested pointer can also feed a read immediately or after one
intervening conditional block. A row number that feeds a multiply,
an optional column offset and an indexed read can carry a similar
dependency. A fixed record width can instead come from a chain of
full-width LEA, ADD and MOV instructions. Check the entire row number
before scaling it, including when a separate bounds check intervenes.

The next row can also arrive in a different register. For a single
32-bit read through a table address formed by LEA, retain the tested
result register, the original table base and the input index register.
On a sampled backward branch, require the exact target to start with
a whole-register MOV from the result to the index. An independent
counter step, comparison and branch may exit to an outer loop.
Allow at most one more comparison and branch before the original read
block. Check the table base on every visit and the full index after
the copy. An insertion path, a restart or a new sample cancels the
observation. The ordinary branch and path counters keep their previous
meaning. A verified copy uses the existing fixed-row delay and cap.

Preserve an earlier read whose address can be recovered from copies.
Compare register values on return to the same site and
track recent lines and pages to distinguish dispersed loads from a
small ring. A series of long row jumps can also move like a scan.
Compare origins for the same signed hop, site and width. Two local
advances in one direction can limit the distance charge to four cycles.

Two scans can also alternate and change the signed hop every time.
For each 1 MiB band of origin offsets, retain the full site, width,
loop length, sample number and instruction count. Divide the elapsed
instructions by the length of the read block and its confirmed latch
to bound the number of trips. Check that an integral number of rows
could have been visited. Two advances in the same direction with the
same exact number of trips per row (1 through 256) get the scan cap.
If the advances fit but their periods differ or either has a remainder,
keep the original distance charge. Expire each observation after 256
samples. Always update both histories, even on a page hit.

For a row, the page tags identify 4 KiB bands of offsets from the
start of the table. They omit the base address and can alias across
tables. If the origin hits both histories and the next offset stays
in that band, add no delay. Cap other hits in both histories at
four cycles. A hit in just the longer history can cost up to 16
cycles, as for a pointer. The scan cap still takes precedence.

For a cold, distant row outside these scans, require two previous row
reads at the same site and width on distinct lines, with each gap
within 256 samples. Raise the 32, 64 and 128 cycle charges to 64, 192
and 512 cycles respectively. The split loop retains its arithmetic
charge. The usual per-sample cap still applies. Page hits, hops below
32 KiB and ordinary pointers cannot receive the extra charge.
These checks can add to the same delay counter. They
cannot identify actual cache contents or confirm arbitrary aliasing.

A table with 32-bit elements can feed the next iteration through a
computed index. The client follows two forms of this dependency.
Both require a stable table base, a scale of four at the read, and
full register definitions. Neither form reads guest memory.

* In a self-loop, LEA or ADD combines a carried register with a
  second offset. A zero-extending load immediately copies its result
  back to that register. One TLS store saves the actual element index
  before the load overwrites it. Use two consecutive completed trips,
  each returning to the same site, to compare the saved indices.
* A separate block can form the index and compare it to an unsigned
  bound. Match the load's back edge to that guard and the guard's
  fallthrough to the start of the load block. Check the state register
  at both boundaries. Only fixed stack spills may accompany the load.
  The two element indices are already visible at entry.

The observation uses the ordinary row charge with a four-byte element
width, including any column motion. Normalize it by the size of the
sampled read block. The guard contributes to the loop period. A new
sample, restart, different edge or register mismatch drops the observation.
Multiple data reads, other element widths and longer paths remain outside
this check.

For adjacent 32-bit fields of an eight-byte record, follow the field
that supplies the next row number. A full-width shift and add must
form the row address from its number and a stable table base. Both
reads must use the same selector, scaled by eight and still inside the
row at the next boundary. Either field may be loaded first. The second
load may overwrite the row address.

The immediate successor can copy a result register before a conditional
fallthrough, or reload a four-byte spill from the same aligned stack
slot before a direct back edge. In both cases require the exact return
to the two reads and check the complete row number against the saved
register value. An unrelated copy with equal bits cannot qualify.
Use the existing row delay with the recovered width (8 through 64
bytes). No guest data, including the stack slot, is read by the client.

Two fields can instead supply a new row in the same block. Follow
the row number through whole-register copies and a full-width shift.
Require both loads to use the same row and column. A mask or logical
right shift must bound the column so every permitted value fits in
the row. A narrow shift of that bounded column is allowed. Neither a
truncated pointer nor a partial copy of a result is a valid link.

The two fields can live in one record or in two separate arrays.
Keep the bases stable and follow the field that defines the next
row at the back edge. Check the return to the read block directly
or after one or two read-only comparisons and branches. Include
those comparisons in the loop period. This probe uses the same row
history and cost as a verified copy. It adds no inline register saves.

A binary tree can store a signed next row in one of two four-byte
slots. A full-width LEA scales the row by eight and can include the
table base or add it separately. A 32-bit MOV or a sign-extending
MOVSXD replaces the row with the selected link. Test the sign on
the low 32 bits or on the full sign-extended result. The starting
row and the returned link must both be in the range 0 to INT32_MAX.
Check the entire selector register for zero or one at the following
boundary. If the load overwrites that register, require an AND with
one immediately before the load.

When JS exits at a leaf, two conditional branches must lead from
the fallthrough back to the read. The first block may update
counters. The second reads one input byte and can spill a value to
a fixed stack slot. A write to any part of the row or table base
breaks the link, even if the register later has the same value.

JNS can jump directly back to the read or to a three-instruction
block immediately before it. That block must copy the row register
to itself with a 32-bit or 64-bit MOV, compare or test, and branch
forward conditionally. Only a complete return with the same table
base and the same nonnegative link can add row delay. Include any
intervening blocks in the loop period. Both paths use the register
snapshot already available at each boundary.

An update combining several narrow stores with a larger one can use
its final address to estimate the cost of fetching a destination line.
On serial chains, a bitmap records the page buckets at both ends of
sampled hops. A new bucket on a hop of at least 16 MiB adds delay.
The separate `bounded_hops` subset distinguishes runs of short
steps and single-load chains with recent steps below 8 MiB. At
16 KiB or more, the delay depends on the largest of the last eight
steps at that site. The client keeps up to sixteen recent site
histories so interleaved traversals can retain different ranges.
A small rotation can revisit distant addresses. The client checks
for a repeated pair or a recent match on the full source address at
that site before charging the delay. Raw distance counts are unchanged.
For a sampled register or indexed indirect transfer, the client can
follow two short returns to the same site. Three observed destinations
let it distinguish a fixed target, a changing target and a repeating
sequence. A 256-entry table indexes the first two offsets within
16-byte boundaries and checks the third PC. Aligned handlers can share
a slot. Neither full addresses nor individual samples leave the thread.
This heuristic adds to the remaining delay budget at aggregation.

The `load_delay_x4` field has its own limit of 2,048 per regular sample. It counts
quarter units of the four-wide instruction equivalent. Table hits,
misses and the sampled delays are approximations.

The protocol gives the [exact conditions and weights](../docs/PROTOCOL.md#block-activity).

With `-rep_bytes`, the same ordinary counter also reports
[REP locality](../docs/PROTOCOL.md#rep-locality). The existing REP callback
tracks the spread of MOVS and STOS operand registers and the requested
length at two scales per thread. The client reports only aggregate byte
counts. No new instrumentation runs at a normal block entry or per byte.
With neither span counting down, the client can skip the range calculations
for a repeated request of at most 1 MiB at the same starts and up to the
previously checked length. Entry, byte, replay and live counts still run.
The x86-64 raw TLS path passes RDI, RSI and RCX in place, together with
the PC, thread state and an immediate describing width, operation and
address size. The callback and its callees use only general registers.
The disassembly check also covers this path, which omits vector saves.
The compatibility callback retains the standard clean-call saves.

For a chain of 2 to 32 instructions, the magnitude of the negative
tag retains the same operation counts, loop cost, registers and scale
in bits 9 to 29. The low three bits record potential parallelism,
unrolling and whether the chain register is the scaled index. Bits 3
to 7 hold the count minus one. The branch is always conditional, so
bit 8 marks a stack-based address to omit from region sampling. Its
index can still supply a distance. The forced successor resolves both
observations without counting a second block sample.

The slow callback can read each address register from the private saved
frame or the RCX spill. RSP marks an absent component. Each thread keeps
512 source and successor pairs, 4,096 ordinary region tags, two tables
of 1,024 stride tags, 1,024 store tags and 32 sites with up to two
comparison addresses each. Version 2 also keeps a 256-entry branch trace,
two 4,096-entry tables for repeating paths and lookups, 1,024 entries
for stack depth, 1,024 pages for indexed pairs and 256 for linked
updates. Calculated comparisons and keyed lookups share another
256 page tags. For each insertion they also check and update a
67-slot table using the incoming tag. This limits false misses for
strides of 64 pages while keeping the history short for scans across
many sets. Each thread also keeps
4,096 bits for serial chain pages, 128 recent chain
sources, 2,048 fragment tags and 64 pages for dependent comparisons
in those traversals. Another 64 sites track isolated reads through a
base register. Row traversal keeps 64 signed hop histories, 64 origin
bands and one recent pair. Paired operations keep 256 line tags and
zero tests keep another 256 page tags. The tables take 169,672 bytes on Linux
x86-64 in addition to the 16 KiB private callback stack.
Each of the 1,024 region sets keeps four tags in most-recent-first
order. A hit promotes its tag. A miss counts one insertion and evicts
the oldest tag if needed. Two hot regions whose addresses differ by a
multiple of 16 MiB can therefore coexist without repeated replacements.
The first successor of a sampled conditional block also takes the slow
path, without advancing the sampling deadline. Fork clears the inherited
tables. Neither the PC nor any register value appears in a report.

In the same mode, a block whose arithmetic flags are dead at its entry takes a
three-instruction fast path that may write them. It subtracts the count
from the low half, branches with `jns` and clears the high half on the
fast path. A negative result takes the same slow path as above. A block
qualifies when one of its first four instructions overwrites
all six arithmetic flags (ADD, SUB, CMP, NEG, AND, OR, XOR or TEST on
registers and immediates) and every instruction before it is a register or
immediate move, LEA or integer operation that reads no flag. None of those
can fault, trap or leave the block, and asynchronous signals are delivered at
fragment boundaries, so no handler, translation or later instruction sees the
entry's flags. AND, OR, XOR and TEST leave AF architecturally undefined; the
processor still writes it, so no defined result depends on the entry's value.
Relocation after the subtraction and before the write-word clear returns the
subtracted count once, as on the flag-free entry.

Without raw TLS, or with the cache probe, the ordinary counter can instead
update that state directly in the original executable text containing a
fixed-address, statically linked program's entry point. It saves and restores
its scratch registers and arithmetic flags even when a signal handler is the
only code that reads them, and other code uses callbacks.

REP MOVS/STOS byte demand is read at the REP instruction after earlier register
updates, with one clean call per REP entry. Conditional REP forms are separately
reported as unsupported byte demand, without inventing a byte charge.

Fork callbacks reset inherited counters. Exec checkpoints preserve work in the
old image and new image records restart counters; failed exec continues its old
cumulative segment. Shared-address-space vfork children use context-local process
state instead of modifying parent globals. The collector selects each completed
segment once and verifies process edges and all terminal records.

Signals remain visible under a basic-block-entry definition; they do not establish
hardware retirement accuracy. Runtime compatibility, process-tree completeness,
counter trust and time-limit semantics are separate questions.

The policy applies at executed instruction boundaries, including generated code,
and is inherited by followed forks and threads. While enabled, application
`execve`/`execveat`, x32 syscalls and unsupported clone forms return `EPERM`;
compatibility syscall instructions stop before execution. Measurement-only
execution retains its existing syscall behavior. A feature violation writes a
`cpu_feature_violation` lifecycle record and exits that process with 126. The
collector returns unavailable work with no partial totals. A normal application
exit 126 does not establish a violation. Policy state and records share the
application's mutable trust domain; this is not tamper-resistant enforcement.
