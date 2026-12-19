# Sampling carried addresses through short blocks

A loop can contain a long load dependency even when no basic block
contains a complete iteration. For example, the next element of an
array can supply the index for the next trip through a bounds check.
A comparison can also choose a field of a node for the next visit.
Counting instructions alone makes these sequences look similar to a
linear scan. Their response to a change of input layout can differ
by several times.

This experiment changes the observations behind the existing
`locality` and `activity` counters of the ordinary raw TLS client.
The instruction clock, REP accounting, wire fields and v15 prices
stay fixed. There is one client for every language and case. The
experiment does not grant installation status or judging authority.

## What the client observes

* [Translation](../client/locality.h) identifies register and address
  relationships, guard and back edges, scale, and carried loads. The
  short patterns require compatible registers, width and control flow.
  The code rejects ambiguous operands and clobbers. Consecutive loads
  in an unrolled chain can preserve intermediate indices in raw TLS.
* [The callback](../client/durante.c) confirms the successor before
  using an inferred hop. The displacement and unchanged base cancel.
  A restart through other work can overlap part of a chain. A checked
  edge into the body and a new independent traversal have different
  costs. The same accounting works with constant shifts and layered
  reads through arrays of addresses.
* A selection can stay in registers, copy a selected pointer in
  another block, or write back to a stream. [Block analysis](../client/activity.h)
  recognizes two scalar streams and records which one is updated.
  The discount for nearby reuse needs confirmed strides in the same
  direction, a matching destination and a read trailing the update.
  Equal addresses alone cannot identify the stream. A separate
  recurrence can already account for the latency.
* A comparison may consume two addresses that are computed after
  entry. Save only the required registers before the indicated reads.
  At the next boundary these fields identify the comparison. Clear
  the temporary address interpretation before ordinary attribution.
  An ordered comparison of distinct live values can carry information
  about a later branch. An equality check or a test against an
  immediate is insufficient evidence of that pattern.

## Reuse and branch history

A sampled comparison starts a bounded observation when the selected
seven bits of the ordinary phase match and no such probe is active.
The gap uses other bits. The probe leaves the ordinary random sequence
and target positions intact. It can watch up to 128 visits, within
128 consecutive boundaries or 512 for a dependent table lookup.
Another ordinary target interrupts it. The observations use saved
registers and successor PCs. The callback never dereferences a sampled
application address.

The [per-thread state](../client/activity_types.h) keeps a short
history of locations and outcomes. Each summary needs the same PC,
descriptor and read word and expires after 1,024 sampled blocks.
Collisions can discard evidence. An unrelated site cannot use it.
On a revisit the sampler checks whether the same location previously
led to the same successor. This distinguishes a fixed path through
hot records from a changing search through many records.

* For the computed base case, require scattered movement and at least
  four changes of direction in the branch observations. Account for
  the exposed load on a hot recurring path or weight the estimate by
  the share of new records.
* An independent pair can overlap its first load. A dependent table
  lookup must wait for both reads. Distance bands approximate the
  additional delay.
* A guard, path or circuit may already explain a branch. Keep address
  reuse and branch payment separate so a paid branch preserves the
  evidence of recent fills. Charge at most one branch term for the
  comparison.

Packed tags are internal to the generated entries. A read word can
share bits with a different encoding. Recognition must include the
descriptor, width or count restrictions and any required excess cost.
Ordinary attribution must recover the original fields. Signals, restart
and relocation invalidate pending observations.

## Stores, reloads and shared pointers

The Phase client adds three observations to Balanced. None needs a
guest memory read by the client or a new report field.

1. A 16-byte vector read can overlap two earlier stores of eight
   bytes each. Look back at most 16 instructions for both halves of
   the same address. Either order works. Stop at a changed address
   register, an intervening store, a fence or a serialization
   instruction. In eligible conditional blocks reserve a single
   nominal 20-cycle group, even if the read occurs twice. This is an
   estimate of exposed delay. It does not identify the processor's
   actual store forwarding path.
2. Several loads can use one pointer read from memory. Charge a shared
   indirect dependency once while its register is live and its indices
   are unchanged since block entry. A masked index can still depend on
   the last load. A store or fence separates the groups. Keep both
   observations for a paired lookup with two moving indices.
3. A confirmed write sweep can allocate pages. At the end of a thread
   or before an exec checkpoint, keep the larger of the existing
   load delay and the uncovered sweep cost. Only the pressure of
   eligible fills can cover that cost. A following integer multiply
   loop cannot erase the initial writes.

The read allowance in the last rule follows the frozen v15 prices.
A unit of `load_delay_x4` costs about 60.46 ns. Every regular sample
interval spans at least 3,584 instructions, worth about 127 ns.
A region insertion or write eviction is worth about 812 ns. Use two
units per sampled read and 13 per write eviction. For insertions,
use the larger of 13 per new region observed inside the swept span
and two per new region overall. A register-based address can miss
a displacement. The smaller fallback accommodates those misses.

This estimate uses one span per thread, including holes between
buffers. It can mistake an address in a hole for a reused address.
It cannot recognize every library fill or overlap that crosses a
block boundary. Acquiring another sample is also different from
observing every individual memory operation.

## Arithmetic in the ordinary sampler

The Arithmetic build keeps the Phase memory rules. In an ordinary
run it also tracks the short register path through SSE and VEX add,
subtract, multiply, divide and square root. This table defines the
device. It does not describe a particular host. Packed forms use
the same entry as scalar forms with the same element precision.

| Operation | Latency in cycles | Shared unit issue interval in cycles |
| --- | ---: | ---: |
| Add, subtract, multiply | 3 | – |
| Divide, single | 10 | 4 |
| Divide, double | 13 | 5 |
| Square root, single | 14 | 5 |
| Square root, double | 20 | 9 |

For a loop back to the beginning of the same block, take the
larger of the resource demand and the carried dependency estimate.
Independent divides and roots can start before a previous result
is ready. They share capacity with one another. Integer divide
accounting remains separate. A block without that loop edge can
pay for demand above the four-wide issue floor, with no assumption
that its own input depends on its last result. The optional
latency model and the output format are unchanged.

A long register-only recurrence can exceed 127 extra quarter cycles,
the maximum per observation. When the read field, address and
control tags are free, the spare word holds the remaining demand.
The first four instruction positions cover the initial 127, the
next four cover up to another 127 and so on. This preserves the
per-sample bound. Demand beyond the available positions still
saturates. Memory and indirect control observations retain their
original representation.

[FP controls](../tests/locality_fp.py) compare independent registers
and true dependencies, same-width add/multiply controls and loops
wide enough to expose saturation. AVX forms are checked when the
host can execute them.

## Integer results from short scalar loops

The Feedback client follows a scalar result across a conversion to
integer and back. Two runs of the same loop can have different
throughput. A new input independent of the previous answer lets
the next iteration start early. If the answer selects that input,
the consumer has to wait for the result.

[Block analysis](../client/fp_flow.h) stores a second 32-bit label in
the high half of the existing flow slot. It follows the live integer
outputs of a conversion, the carry flag on supported paths and the
integer registers feeding the next conversion. If several outputs
survive, use the shortest path. The scalar body must have a single
result and at most one temporary. A packed operation, ambiguous
memory transfer or unsupported partial write ends this analysis.
The callback uses the labels, without reading guest FP values.

A regular sample at the integer conversion can start a probe. The
sampler watches up to 24 more block boundaries within 160 instructions.
It accepts a conversion back to FP, a matching self-loop or leaf
operation and a return to the same conversion to integer. A comparison
can pass through if it preserves live inputs. A new sample interrupts
the probe. Require two matching trips within 512 sampled blocks,
including the same sites, labels, lengths and iteration counts.
The estimate expires after another 512 sampled blocks.

* When a live integer output feeds the next conversion, add only
  exposed work above the issue floor. A single leaf operation can
  contribute latency here. A self-loop already accounts for its own.
* Independent restarts may overlap within the existing instruction
  window. The repeated block always pays the shared unit issue cost.
* If the first loop iteration shares its block with the setup,
  charge the uncovered part of that iteration once on entry.

The checks include overwritten results, independent integer tails,
carry chains, branch guards, an unrecognized transfer and independent
restarts. A floating-point value that travels through general memory,
variable trip counts or an unsupported register transformation can
still hide a dependency. This bounded observation is a heuristic.

## Independent rotates in a self-loop

A group of independent rotates can use all available shift units
without forming a long register dependency. The activity sampler
models two scalar rotates per cycle in a register-only self-loop.
For R rotates and N instructions, compare 2R quarter cycles with
N plus the existing loop excess. Charge only the larger amount.
A serial rotate chain already has a longer path. With two rotates
or fewer per four instruction slots, the throughput bound adds
nothing.

The check covers ROL, ROR and RORX. It requires a direct backedge
to the block's own start and the unused read word. It skips partial
registers, unresolved register writes, memory accesses, stores and
integer division. The existing extended excess representation can
carry the part above 127. The separate latency-bound mode, exact
instruction count and REP totals are unchanged. The
[rotate controls](../tests/locality_rotate.py) compare equal-work
loops with different dependency lengths and issue demand.

## Successful transfers and scattered updates

The Traffic candidate joins two observations to the existing
`activity.load_delay_x4` counter. The unit has a fixed value of about
60.46 ns in the v15 model. Like the earlier memory corrections, the
combined delay stays within 2,048 units per regular sample. Neither
estimate affects the exact online work count or the timeout signal.

* On a successful nonempty read or write, the client observes one
  transition to the kernel. The launch term covers one transfer in
  each direction per thread. Each further read contributes 9 units
  and each further write contributes 14, independent of file descriptor
  and byte count. These costs come from the excess CPU time of
  unbuffered loops over loops moving the same bytes in blocks of 256.
  The check includes vector and positioned variants. There is no
  allowance for waiting time, EOF or a failed call.
* At translation, a block ending with a backward conditional edge
  can describe one indexed load and store of the same 4- or 8-byte
  word. The base and index must be usable on entry or preserved
  until the next iteration of a self-loop. A stack spill is allowed.
  Floating-point flow takes precedence in the shared auxiliary slot.
  The inline entry gains no new instruction or register spill.
* At ordinary sampling points, each thread keeps four sites with
  fixed bases. Discard the initial observation and count page offsets
  relative to the base in 4 KiB units. Require at least 16 observations,
  12 occupied bins out of 64 and substantial jumps in both directions.
  This rejects a linear traversal and alternating visits to two
  arbitrarily distant pages. No target memory or page table is read.
* Approximate the largest dispersed span in pages, bounded by an
  estimate of the number of visits. A confirmed sequential write
  covering even part of the span suppresses this floor. Allow 48
  units per page using the excess time of dispersed stores over
  reads, less the model's existing address, region and eviction
  charges. Apply the larger of this amount and the existing delay.
  Finally account for the transfers up to the same overall cap.
  Aggregation uses a copy, so a failed exec cannot repeatedly add
  the same cost.

This is a bounded approximation to private page allocation. An
index computed through a separate pointer, unrecognized initialization,
sparse reuse or huge pages can change the actual cost. A very short
loop issuing one system call every few instructions can exhaust
the delay budget. The [transfer](../tests/locality_buffer.py) and
[page](../tests/locality_sparse.py) fixtures check both live and
ordinary measurements, including negative controls.

## Memory arithmetic in indexed loops

The Indexed client also recognizes an unlocked INC, DEC, ADD or SUB
that reads and writes one 32- or 64-bit memory destination. An ADD
with a register destination cannot establish an update. A separate
bounds check may lead into the block containing the update and back
edge. In that case the address registers must already be valid on
block entry. A self-loop can retain the previous iteration's index.
The existing register, width and alias checks apply in both cases.

This affects the translation-time description of the block. The
ordinary sampling schedule, page-history limits and suppression for
initialized tables still apply. The [assembly tests](../tests/locality_sparse.py)
include single-instruction updates, narrow and locked operations,
an overwritten index and a prior clearing pass.

## Short guarded writes

The Short client handles a loop where the bounds check consumes most
of the instructions. At 4,096 visits a three-instruction update can
miss the 16 ordinary observations needed for page history. A burst of
adjacent updates shows diversity, but extrapolating its length from
two or three ordinary observations gives unstable results.

When a regular sample lands on a short register-only conditional
branch, inspect its successor. A sampled update can also start the
trace directly. Require a backward transfer to a short guard and a
return to the same update at the expected instruction position.
Subsequent probes use that period and vary the stride from 16 to 47
iterations. Each successful probe checks position, PC, instruction
count, address description and base register. A mismatch ends the
trace. An interrupted trace keeps only the steps it confirmed.
Each thread has four slots and at most 256 successful observations
per slot. Repeated probes use the existing countdown and leave
ordinary samples and the published instruction count unchanged.

As with the regular history, require page diversity and movement in
both directions, apply the repeated-page bound and exclude pages
covered by a prior clearing pass. For a candidate span of P pages and
N iterations between confirmed positions, the expected number of
pages touched by uniform independent draws is
`P × (1 − (1 − 1/P)^N)`. The client computes this in fixed point
and caps it at N. This models partial coverage. A nonuniform or
periodic stream can still defeat the estimate. Once 16 ordinary
visits identify the same site, their history takes precedence. Use
the largest eligible footprint once and retain the existing delay
cap and credits.

The [short-loop checks](../tests/locality_sparse.py) vary the initial
phase and compare sparse writes with dense, monotone, repeated and
previously cleared destinations. The [replay tests](../tests/test_client_replay.py)
exercise interruption, changed registers, missed positions, the
observation bound and the ordinary history override.

## Repeated pages, initialization and predictable comparisons

Footprint makes three changes to Traffic. The measured program does
not select them. They share the same ordinary sampling positions,
prices, record fields and per-block delay limit.

* A scalar read can be an unconditional mark preceded by a memory
  comparison. On a self-loop the compiler may also leave a pointer
  made with LEA, even if it discards the original index. Use the
  surviving pointer relative to the invariant base when the same
  address is loaded and stored. Require a matching scale, alignment
  and width. A partial overwrite of either surviving register also
  invalidates the observation.
* A large span alone can describe a small ring. Each site keeps one
  tagged page per bin. Count one probe per occupied bin and one hit
  if the page matches its tag. For independent uniform draws over
  P pages, the expected number of hits on a draw is the occupied
  count divided by P. After three hits, cap the estimate at the
  number of probes divided by the remaining hits. This leaves slack
  when there are very few hits. Biased or correlated indices can
  still skew the estimate.
* A dense initialization can compute values before the first store.
  Accept register-only work that leaves the store address unchanged.
  Keep the existing stride and distance requirements. A later pass
  over the initialized area no longer pays a second allocation floor.

For an ordered branch after an indirect table lookup, a branch with
a fixed successor can overlap multiple nearby requests. Use a short
path of 32 visits when all successors agree and the rounded mean
distance penalty falls below the first nonzero band. An earlier
change of successor or a wider scatter keeps the longer observation.
Only the extra comparison wait is suppressed. Ordinary loads and
indirect addresses still count. The observation cannot identify
the actual cache level, and an infrequent change can be missed.

The sparse fixtures include small rings spread over several MiB,
separate and aliased LEA destinations, direct memory comparisons,
a dead pointer and scalar and vector initialization. The replay
harness checks the mean-delay boundary, an observed change at the
last visit, a constant outcome over far addresses and interrupted
probes.

## Independent table reads

Overlap applies only to a recognized lookup feeding an ordered
conditional branch. The first load consumes a key. The second
uses that key as an index. The two loads in one lookup depend on
each other, but the next key might already be available.

Save the key address on entry and consume it when the successor
exposes the target. Require at least 32 visits and a constant nonzero
key step of at most 64 bytes in either direction throughout the
probe. A different step cancels the evidence. A completed observation
can be reused only for the same PC and descriptors within 1,024
samples. Interrupts discard pending work and clear the history.

* A confirmed stream with a constant successor avoids extra comparison
  pressure. An ordered target sequence can still pay for changing
  branches. Keep the usual checks for a branch already charged by
  another observation.
* A cold target still pays 16 cycles. For a wide scatter, use the
  distance charge divided by four with the same floor, or divided by
  two after four or more changes of successor. This models fewer
  independent requests in flight when execution is harder to predict.
* The larger charge requires both a target step of at least 8 MiB
  and enough key span for at least 131,072 steps at the observed
  stride. At one different 64-byte line per step that represents
  8 MiB. At least half the observations must also show irregular
  movement. The model uses span as evidence, so repeated keys and
  interleaved data sets can still mislead it. It has no cache tags
  for the entire working set.

The existing trace supplies all observations. This adds no per-load
callback or guest memory dereference. [Assembly controls](../tests/locality_stream.py)
hold the target sequence and instruction count fixed while changing
where keys are read. A second pair changes only branch outcomes on
a small ordered table. The replay harness checks both directions,
a missing or changed step, a step over 64 bytes, stale evidence,
descriptor changes, an interrupted trace and a large key span with
a compact target.

## Dependent reads in one loop

Depth distinguishes the total number of reads from the number that
must wait for each other. With eight loads into two independent
registers, the longest chain can be four loads, even if a compiler
places the four loads to one register before those to the other.
Charging only once per block would reward unrolling a single chain.

[Translation](../client/locality.h) requires independent registers
that directly supply their own addresses. Every lane must have the
same depth. Within a lane each load must be identical. Other memory
operations, a changing base, stack addresses and uneven lane lengths
disable the new rule. Serial loops retain their existing sample
rotation. Parallel loops observe the first lane's first hop, using
the successor for depth one. The depth marker and read count in the
callback word must agree with the block length and the address flags.
No extra TLS slot, guest memory read or callback is needed.

In Depth the [callback](../client/durante.c) waits for four observations at a
site. In the last eight it looks for at least two hops spanning 1 MiB
or more, including one of at least 8 MiB. This keeps a single distant
transition from setting the price of the next seven hops. On a far
hop in such a window, a fresh source costs 256 cycles for each load
on one chain. A serial hop accounted for here increments
`bounded_hops` and skips the separate first-page charge. Hot and
recently reused sources pay no extra wide delay. Two independent
chains at intermediate distances can still expose half of the 48-
or 64-cycle cost for hops reaching 512 KiB or 1 MiB. Ordinary parallel
costs still apply. The shared cap on `load_delay_x4` remains in force.

[The assembly test](../tests/locality_depth.py) checks four ways to
distribute the same eight reads. All eight registers and the final
sum must agree with the ring construction. A second input alternates
between two hot nodes 12 MiB apart. [Replay tests](../tests/test_client_replay.py)
check the shape and metadata guards. A sample of the first lane
can misrepresent unequal **locality** among equally long chains.
Neither the thresholds nor the modeled memory wait describe the
cache on an arbitrary host.

## Record fields and cursor updates

Cursors also follows a link in a pair of 32-bit fields. A program can
read the payload first, update a running total and then advance to
the next record. Translation checks the address registers, scale,
load widths, offsets and writes. It accepts both indexed reads and
an address split out with LEA. A candidate link must survive until
the next boundary. A sample carries the value over a short path and
verifies the next index, table base, site and descriptor on re-entry.
The next regular sample or a discontinuity discards pending work.

For a leaf function that updates an in-memory cursor, the two existing
index slots can save the input index and the new link before their
registers are overwritten. The link has to be stored to the same
cursor field. The next call on that cursor must use that value.
At most four distinct cursor addresses and 16 intervening boundaries
can participate. This lets several independent calls share one wait.
The ordinary clock still advances on all blocks. The observation
uses the existing high word of the flow descriptor and never reads
application memory or exports a value or address.

Cursors models a fresh wide-range dependency as 384 cycles in series
and 256 cycles when requests overlap. For uniform parallel chains
the middle-tier delay on a critical chain is divided by the lane
count. These are device assumptions shared by every executable. The
same recent-hop and reuse tables serve bare links and linked records.
Only the uncovered part of the wait contributes to `load_delay_x4`.

A serial unroll can exceed the allowance of one short sampled block.
Clipping each block separately would make a longer unroll cheaper
even when it reads the same addresses in the same order. Keep the
excess separately and include it once when computing a thread snapshot,
up to the remaining allowance. The aggregate bound stays at 2,048
units per sampled block. A loop dominated by dependent loads can still
saturate it.

[Record controls](../tests/locality_fields.py) use an adjacent ring,
two hot distant records, a shuffled ring and an independent address
calculation. [Replay tests](../tests/test_client_replay.py) also check
clobbered results, mismatched cursor stores, separate functions and
repeated snapshots. The observation can miss a longer path, a different
record layout or an overwritten result. A coincidental value match
is possible. Short reuse histories approximate a cache.

## A small working set in a large allocation

Resident uses the existing source history to count reuses in the
last 64 probes at the same site. A hit requires the full source and
an age of at most 256 ordinary samples. After 2, 4, 8 or 32 hits the
exposed wait has a ceiling of 48, 32, 16 or 8 cycles respectively.
These bands approximate the cost of a frequently reused subset.
A conflict can lose a hit. A large allocation alone does not imply
that every read misses.

An eight-byte record may supply just its first 32-bit field. The
exit comparison must consume the loaded value. A fixed stack operand
is allowed if the block does not write the stack. An unrolled walk
may continue at a second instruction with different input and output
registers. The table, stride, load type and previous result still have
to match. A helper call or an independent group cannot supply that
confirmation. The controls include a 256-record scattered subset,
alternating instruction addresses and an overwritten link.

A second case occurs when a conditional move chooses a child pointer
in a temporary register and a full-width copy feeds the next iteration.
An independent conditional move can retain an ancestor. The two child
reads must use distinct offsets in the same node. Repeated displacements
alone give little information in a balanced tree. For a single selected
child and a recent irregular trace with changing steps, estimate delay
from observed distances and the fraction of nodes absent from the short
history. A hop spanning 8 MiB qualifies for the upper distance band.
An ordered path that repeatedly visits the same nodes retains its
reuse discount. All observations use the ordinary sampled registers
and counters. No extra guest memory read is required.

## Reuse across phases and conditional updates

Recurrence replaces the 64-probe count above. A full-address hit
still needs a source at most 256 samples old. At every probe of this
site subtract 1/512 of the accumulated count (round up in Q16), then
add one for a hit. Clear the count after 256 consecutive misses. This
keeps infrequent hits from appearing in isolated bursts and bounds the
effect of a previously hot phase. A hit itself still costs at most
eight cycles. Other probes use the following ceilings in addition to
the existing distance and parallelism bounds.

| Rounded count at least | 1 | 2 | 8 | 16 | 32 | 64 | 256 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Maximum cycles | 128 | 96 | 64 | 48 | 32 | 16 | 8 |

There is also a serial dependency when a conditional move combines
a table cell with the previous result, and a branch sometimes replaces
that result. Look for a load, compare and conditional move that shares
the old destination, then a forward branch. The next block must begin
by writing the selected register back to the same table and index.
Require a return to the same comparison with the next consecutive
index. Only then allow four cycles through the ordinary field wait
accounting. An intervening reset, overwritten accumulator, other table
or nonconsecutive index breaks this chain. A different code layout can
still expose a real dependency without meeting these conditions.
[Assembly controls](../tests/locality_fields.py) exercise the passing
and rejected paths with both clock settings.

## One observation per checked hop

A link in a record can select a loop exit and supply the index to
a range check at the start of the next trip. Both the single-field
and the checked-load observers can see the transition. After the
guard succeeds and the same load site recurs, give the checked path
the observation. Inserting the same hop a second time under a field
tag could erase the distance history. Apply the wide-span test to
checked loads too, with the same four samples and earlier pair as for
other links. Failed guards and unrelated sites keep their own paths.

## Eliminating register moves

A full-width move between distinct integer registers can leave its
destination ready as soon as its source. It still occupies an issue
slot. A self-loop used to lose its single elimination opportunity at
three issue cycles. At or above that point, allow one elimination per
complete cycle of the throughput bound. This includes divider
occupancy when it exceeds the four-wide instruction bound. Keep the
single allowance below three cycles. Each pass starts again with the
same budget. Copies off the critical path can consume it. Partial
registers, self-copies and memory reads cannot. Version 1 retains
the original instruction latencies.

In a serial remainder loop the copy can now contribute no extra
delay. Probe for a long sequence of unit quotients even at exactly
ten cycles, so 32 consecutive visits still enforce divider issue
spacing. [Replay controls](../tests/test_client_replay.py) cover the
copy budget up to 16 instructions and [executable tests](../tests/locality_client.py)
cover both orders of the two moves and both dividend widths.

## Fixed sparse reads and conditional selections

Two observations with the same signed step can expose the difference
between sparse reads that repeatedly use the same page offsets and a
stream that advances within a cache line. Keep the existing observation
distance and cold-page checks. At 512 bytes per step or more, halve
the sparse allowance for a constant read stride that is not a multiple
of 64. Two offset positions within one such step share the allowance
only when both streams move together and the first was charged. This
does not discount a changing stride or a write-only stream.

When two address expressions cover an even number of reads, estimate
the width of each group as half the number of reads. For widths two,
four or eight, if the group step is a multiple of width times 1,024
bytes, sum the pressure of that many individual steps. Large aligned
groups can generate several conflicts in one loop trip. This is a
proxy for the spacing of the reads. Displacements, cache indexing
and all read addresses are not available from the two expressions.
The ordinary per-block pressure cap remains in force.

A load feeding a conditional move can also miss outside the immediate
recurrence. Require two successive long address movements at the
same site and a new page in the comparison history. For distances
of at least 512 KiB, 1 MiB and 4 MiB use the existing comparison
cost of 32, 64 and 128 cycles. Deduct the corresponding 4, 20 or 20
cycles of memory pressure already in the recurrence. A hot pair of
pages can alternate without repeatedly paying this new cost.

## Conditional moves that replace the index

In a binary search the comparison can read a pivot and the very
next instruction can replace that same index. Its value at loop exit
then belongs to the next interval. For a single memory comparison
followed immediately by CMOV to the index, save the full register
before the compare in the existing second-index slot. Recover the
scaled address at the successor in the same way as for a surviving
index. This works whether the move kept or replaced the pivot. Use
only a base that survives, with no stack component. A replaced base,
including a register also used as the index, still cancels the probe.
A sample that cannot save a register keeps the original fallback.

[Selection tests](../tests/locality_select.py) force the two forms to
read one address sequence. Check that both expose the same distant
loads, that a short table does not acquire a long delay, and that
live publication leaves the observations unchanged.

Sparse reads can reach new pages at a fixed stride even when they
continually change the offset within each cache line. Keep the
per-stream evidence from the existing offset check through the
cold-page decision. When all newly visited pages come from such
reads, reserve half the remaining pressure capacity, preserving a
larger stride cost if present. Any other miss retains the full
charge. Tests include positive and negative steps, mixed streams,
a stationary first address and the pressure cap.

## Branch history and scattered selections

A dense branch trace can contain more evidence than its first 128
edges. Use those edges to find sites with at least 32 visits, then
check up to 64 visits over all the completed edges. Otherwise a
32-iteration pattern spanning three blocks per iteration can look
irregular. A route can still qualify only on a common lag. For short
conditional reads there are also eight slots per thread, each keeping
the full site identity, the last matching lags and the evidence of
frequent changes. A collision can lose evidence.

For a direct read in fewer than 12 instructions with no extra work,
divide or indirect access, two probes up to 2,048 sampled blocks
apart can confirm a shared lag or repeated irregular behavior. The
latter requires no accepted lag and a change on between one third
and two thirds of transitions. Use the existing branch allowance
for up to 1,024 sampled blocks. A recognized guard, path or regular
circuit takes precedence. A short irregular stream which fits the
hardware predictor can still be overcharged.

For two natural-width loads in one array, a compare and conditional
move, and a store of the selected value, keep a short probe across
the back edge. The next visit must read the actual previous output
index with the same array base. The input may also be an adjacent
pair. Recover one addition of two entry registers by LEA when the
index arithmetic is visible. Check the width on each memory access
and preserve 32-bit truncation. The probe observes registers only.

A register-only forward check or plain comparison guard can separate
the visits. An unknown intervening block cancels the observation.
When output positions are more than one element apart, reserve four
cycles less any load delay already paid. A scan with adjacent outputs
gets no extra delay. A different base, a different selected register,
a new sample or the end of the short probe also prevents a charge.
This misses selections split across function calls.

## Pressure in mixed and register-only loops

A store followed by an unrelated read can still be a sparse write.
For up to 16 reads in fewer than 64 instructions, preserve which of
the two moving expressions were first seen at stores. Keep a full
stride charge for those operands and restore the actual read count.
There are separate codes for a plain transfer. Leave ambiguous
groups at full stride cost. [Stream fixtures](../tests/locality_stream.py)
compare dense and sparse copies with transformed writes.

Independent additions can fill unused issue slots of a carried
integer computation. Previously every such addition removed a
quarter cycle of excess but contributed only the ordinary instruction
price. A longer body could appear to run faster. For full-register
self-loops with at least two live carried registers, cover the
difference in the pressure counter, credit the entry already counted
and keep any larger unit cost. A base-only LEA to a different full
register now shares the same rename allowance as MOV. The separate
version-1 latency bound does not use this allowance.

With the fixed v15 prices for an instruction I, an excess unit E
and a pressure count P, the pressure needed per sample is

```
ceil((128 P + 4 E - 4096 I) / P) = 88
```

The four excess positions occupy the first issue cycle of a block.
The instruction sampler targets a nominal 4,096 instructions. The
same allowance applies when excess crosses the 127-unit field
boundary. The [rotate tests](../tests/locality_rotate.py) cover the
pressure and residual independently. [The copy tests](../tests/locality_select.py)
check that independent work can use the available slots.

## Split memory updates

Some loops load a scalar, combine it with another register and store
a result to exactly the same address. A temporary computed before
the read can be stale at block entry. The Writeback experiment
recognizes one non-stack read and one scalar register store in a
conditional block shorter than 64 instructions. Require matching
widths, displacement, base, index and scale. Reject prefetch, bit-string
tests, fences, locked operations and partial or full address-register
writes from the read through the end of the block.

* A direct self-edge with no known entry address needs two successive
  returns. The first captures the preceding iteration's final address
  from saved registers. The next captures the following address. Never
  evaluate the stale register at the first entry.
* A short branch carrying a target and a valid entry address can
  start immediately. Require the same site, descriptor and target
  when it returns. Allow up to two short intermediate conditionals
  without an observed read or address. A third, a different site
  at the saved PC, an interrupt or a new sample cancels the pair.

The low-byte marker for a self-edge can look like a register copy
on a short bounds check. Exclude the reserved stream base and chain
descriptors before decoding. The target variant uses a spare code
between two reads and the checked-branch codes. Restore the single
read and any target before computing branch or issue costs.

Use the existing stream table and pressure budget. A sparse charge
requires a matching signed step across sampled pairs and movement
beyond the small working set filter. Charge a changing successor
from the same remaining budget. This adds no reads of application
memory or new prices. It cannot distinguish two memory layouts
whose motion is hidden behind other loads or overwritten temporaries.

The [assembly controls](../tests/locality_stream.py) verify every final
word after 4,096 prefix-sum passes with byte steps 4, 8,196 and 8,192.
They check the order of the three costs for computed and guarded
addresses and require equal costs after a clobber or a third guard.
[Callback tests](../tests/test_client_replay.py) exercise the descriptor
collision, signed steps, pressure cap and interrupted observations.

## Checks

Run on Linux x86-64 with the project DynamoRIO SDK and the corresponding
launcher. Use a separate build directory. These commands build a local
untagged client.

```sh
cmake -S client -B "$BUILD" -DCMAKE_BUILD_TYPE=Release -DDynamoRIO_DIR="$SDK/cmake"
cmake --build "$BUILD" --parallel 1
export DURANTE_TEST_SDK="$SDK" DURANTE_TEST_CLIENT="$BUILD/libdurante.so"
PYTHONPATH=.:tests python3 -B -m unittest test_boundary_callback test_client_replay
python3 -B tests/locality_client.py --drrun "$DRRUN" --client "$DURANTE_TEST_CLIENT"
```

[Generated assembly](../tests/locality_guarded.py) walks the same
permutation through multiple layouts. It checks sample positions,
hop counts and the distance subset with the live clock on and off.
[Replay tests](../tests/test_client_replay.py) cover the state
transitions and negative controls, including register aliases, wrong
strides, overlapping tags, changed successors and stale evidence.

[Memory controls](../tests/locality_memory.py) compare whole and split
stores, separate slots on the same line, fences, overwrites and the
two sides of the search limit. Other controls separate sibling reads
from a chain, a fresh base load or a register-derived index. The
[client suite](../tests/locality_client.py) repeats the initial
writes with and without unrelated computation. It observes a later
comparison by itself and then with a full sequential read appended.
This second run exposes comparison delays that would otherwise be
hidden under the minimum write charge. A hot single-page control
checks that the read allowance stays bounded.

For the paired acquisition the control started from
`5d64073ea5b93b946d93f528f6c0e0e454d5f05c`. Both clients were built
with GCC 14.2.0 and the same SDK. The control SHA-256 was
`c3795e647699d47d955f0438094c031fe72df73ad2f8a0fc3a2454c554359eef`.
The candidate called Balanced had SHA-256
`c4bdfc64a61f5bfe200d7e61a7cff1df1a6a37d07b915c50dae843c91eef1f8f`.
The Phase candidate has SHA-256
`f5845e1d2366d515e8d3b87609dfdad3bcc40b7c0ebd451a72d358095d7c2446`.
The Arithmetic candidate has SHA-256
`689974fb0a6af11f3a83ec3a868234c2a8190d09e491ec3d11901ebec601b8a3`.
The Feedback candidate has SHA-256
`54ef2627196a8c26a0620c405288748b0210bc7e1a9197a69cfab4a3a5a0908d`.
The Rotation candidate has SHA-256
`00bcf6ba173b33e88eb337ffa677827f9c27e7bfecfbdd7dfae59f33092522fa`.
The Traffic candidate has SHA-256
`9c94f8e405cd85c990a94833e2a651c99362eca866a88f5ac7f1f1023243fc75`.
The Footprint candidate has SHA-256
`226bacc04d2e7c5b40aefed0d10fde7615122bbd621540a2ca06906938e3d1a7`.
The Overlap candidate has SHA-256
`19183834794e77cf7016741f3f186b5902ca535a2232e5b738a468a4b25497c4`.
The Depth candidate has SHA-256
`d79ab26aa099f8b5d3f6354bc42c1cea1d56076a244ec2e944f20f0f378f3d79`.
The Cursors candidate has SHA-256
`431547246c99be27cfde33722a1a303b8ffd8a99f19bab9e1f416245350ed25a`.
The Resident candidate has SHA-256
`ee845dfccc070cc1e049edfdafc28dad92b84b87fa0bba39e9243ccee463fefa`.
The Recurrence candidate has SHA-256
`5d9efd3fa22d0353ee73f3de295788193ac62760c01a295e2b26a091c491a912`.
The Traversal candidate has SHA-256
`6d4bf517bc8817db9bbf5975c2713c3ec0ce6eb47f507ee58ee0ac0f522a5c51`.
The Layout candidate has SHA-256
`02f27a49b56eec4891e30243764403487eb99018ba05b0d4b6f1088d19bec46c`.
The Address candidate has SHA-256
`4bf99b1cf5b15659f9bbea9102dccced1828c7068ed31db7eaf5d89b9053d270`.
The Branches candidate has SHA-256
`325968a21c0c402e8c22ea5c3970910de820d33ac8264fc82a7b861ee770e670`.
The Writeback candidate has SHA-256
`45b84e571277778fe7e89bd48235897173c665cf73744f4be38a8637de2c0820`.
Keep experimental builds separate from the packaged worker. A new version needs
its own provenance and independent qualification before use in grading.
