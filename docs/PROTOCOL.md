# Durante lifecycle protocol, schema 1

The client is launched with `-outdir DIR [-rep_bytes]`, optionally followed by
one or two `-disallow_cpu_feature avx|simd` pairs, at most one
`-cpuid_profile x86-64-v1|x86-64-v2` pair and at most one `-latency_bound`. DIR must already exist,
be empty, private and writable by the target. `drrun -follow_children` must be
active. The root PID is the launched target/engine PID, preserved through exec.
The caller collects only after the entire tree has stopped and been reaped.

## Files and limits

Each PID writes `process-PID.jsonl`, one complete JSON object plus LF per event.
PID is a positive signed-32-bit-range integer. Exec appends new image segments to
the same process file; PID reuse after a completed process is rejected.

A reader must enforce: at most 256 directory entries; at most 1 MiB per file;
at most 16 MiB total; at most 4,096 events per process; fewer than 3,072 bytes per
line. Enumerate at most 257 entries before rejecting, without an unbounded list.
Reject unexpected names, symlinks, nonregular files, files with multiple hard
links, invalid UTF-8, duplicate JSON keys, nonfinite numbers, truncated lines,
changing size/mtime/ctime/link count, or any field outside its type/range.
Numbers must be integers, never booleans. Counters use unsigned 64-bit bounds.

The client also bounds its writes and opens directory/file leaves with
`O_NOFOLLOW`; collector protections remain necessary. These checks protect the
collector from malformed input, not from a target capable of forging its own
in-process counters or files. `authority` is always `diagnostic_only`.

## Common event fields

Every record contains:

- `schema: 1`, `client_version: 1`, `authority: "diagnostic_only"`.
- `metric: "bb_entry_app_instructions"`.
- `pid`: matching the filename.
- `segment`: a PID-prefixed string, currently `PID-MICROSECONDS`; treat it as an
  opaque unique image ID, not a measurement of duration.
- `seq`: exactly 1, 2, ... within that image, restarting only at a new `start`.
- `event`: one of the events below.

Duplicate segment IDs, sequence gaps/replays or unrecognized events are invalid.

## Lifecycle events

`start` has `origin`, `parent_pid`, `parent_segment`, `rep_bytes_enabled` and
`sdk_version: "11.3.0"`. The root's first start has origin `initial`, parent 0 and
empty parent segment. A child's first start has origin `fork` and the actual
parent image ID. This includes a vfork child's pre-exec work. Each new exec image
has origin `initial`, parent 0 and empty parent segment. All images must agree
on REP mode.

New clients also advertise `rep_breakdown_version: 1` on every `start`.
All images and processes must agree on its presence and version. An absent
capability denotes legacy telemetry with an unspecified operation split; it
does not imply zero MOVS or STOS work. Unknown versions and mixed legacy/new
trees are unavailable to collectors that understand the extension.

Enabled native CPU restrictions add `cpu_policy_version: 1` and `cpu_policy`
to every `start`. The latter is exactly `"avx"`, `"simd"` or `"avx,simd"`;
both fields are absent when disabled. All processes and images must agree on
the capability, version and canonical policy. Partial metadata, unknown
versions and mixed policy trees are unavailable. A successful aggregate adds
the corresponding canonical `disallowed_cpu_features` array. Legacy aggregates
omit it; absence must not satisfy an explicitly requested policy.

A fixed virtual processor (`-cpuid_profile x86-64-v1|x86-64-v2`, CLI
`--cpuid-profile`) adds `cpuid_profile_version: 1` and `cpuid_profile` to every
`start`; both are absent when the host's CPUID is visible. The same agreement
rules apply: every process and image must report the same version and profile,
and partial metadata, unknown versions or names, receipts outside `start`, and
trees mixing profiled and host-visible images are unavailable (`mixed CPUID
profiles`). A successful aggregate adds `cpuid_profile`. Absence never
satisfies a requested profile. An XGETBV index other than 0 or 1, or a failed
register update, sets `accounting_error: true` on its image. See
[CPUID profiles](CPUID_PROFILE.md).

The static latency bound (`-latency_bound`, CLI `--latency-bound`) adds
`latency_bound_version: 1` to every `start`, and `latency_bound_x16` to every
`end` and `exec_attempt` checkpoint; both are absent without it. Every process
and image must agree on the capability. An unknown version, the capability
outside `start`, the counter outside a terminal, a missing or unadvertised
counter, a counter below `4 * instructions`, or an aggregate overflow is
unavailable. See [Static latency bound](LATENCY_BOUND.md).

The optional memory operand metric (`-memory_operand_bytes`, CLI
`--memory-operand-bytes`) requires the latency bound. A participating image
adds `memory_operand_bytes_version: 1` to its start and
`memory_operand_bytes` (an unsigned 64-bit integer) to every end and exec
checkpoint. Collectors require matching capabilities throughout the tree
and a checked sum at each level. A successful measurement includes
`"memory_operand_bytes": {"version": 1, "bytes": N}` on the tree, each
process and each selected image segment. The option and the resulting
field are additive to schema 1. [Counter semantics](LATENCY_BOUND.md#memory-operand-bytes)

### Load-chain locality

The ordinary raw TLS counter automatically adds `locality_version: 1` to
each start. The latency, operand-byte, protection and cache-probe modes
and fallback counters omit this extension. All images must agree. A
selected end or successful exec checkpoint requires four unsigned 64-bit
fields when advertised and none otherwise. Failed exec attempts are
discarded after checking field placement and types.

| Raw field | Collected field | Counts |
| --- | --- | --- |
| `locality_serial_pairs` | `serial_pairs` | Sampled pairs in a loop with one recognized chain |
| `locality_serial_far` | `serial_far` | Serial pairs whose byte displacement exceeds 64 in both directions |
| `locality_parallel_pairs` | `parallel_pairs` | Sampled pairs in a loop with multiple independent chain registers |
| `locality_parallel_far` | `parallel_far` | Parallel pairs passing the same distance test |

Each far count must fit within its pair count. The `locality` object
contains `version: 1` and the four fields at the selected segment, process
and tree levels. Checked sums reject overflow. Explicit zeros mean that
the counter ran and found no matching observations. Absence means it was
unavailable. Counters belong only to completed diagnostics.

In a single-block conditional loop of at most 32 instructions, a scalar
load can feed its own base or scaled index. Repeated loads using that
register count as one chain. A separate self-fed register indicates
potential overlap. In a loop with exactly one memory read and no stores,
the result can also reach the next address through MOV, MOVZX and AND
with 32- or 64-bit destinations. A byte or word MOVZX maps surviving
output bits back to the source, including bits 8–15 for AH through BH.
Trace only the definitions reaching the next address. A self-AND
keeps the operand's bits. Immediate masks and zero extensions must leave
at least one bit from the load. Other register masks must be invariant
through the loop and can still be zero at runtime. Partial writes, a second
address component that changes and unrelated definitions break the
corresponding path. Blocks containing emulation regions are excluded because
the emulated instruction can overwrite the address register. The first
trip may include alignment NOPs before the branch target. A position in
that prefix does not sample the chain. A first visit can pair with a
shorter second block starting at the exact branch target if removing
the prefix accounts for the difference in length. Check the chain
kind, address expression and division and indirect-read counts. The
back edge can change the recurrence term. At
[deterministically varied intervals](../client/README.md) the sampler
compares successive uses of the first chain. It normally requires two
consecutive entries to the same loop. A single serial chain can also
pair with the immediate exit block if that block carries an ordinary
address descriptor with identical base, index and scale, and at least
one counted read. This excludes stack addresses, a successor carrying
another chain tag, and blocks with only prefetches or stores. The
distance still uses the change in the scaled register. The static
displacement may differ and the read may belong to an unexecuted suffix.
No successor can extend the observation by a third block.
When unrolled, the sampler measures the first hop within the iteration.
The second read precedes the branch, so a loop exit completes this pair
even if the next block has no read. Later hops may have different strides.
Signal transfers, state relocation and code replay cancel pending pairs.
It emits neither addresses nor instruction locations. The byte-distance
test can miss cache-line crossings, and a large stride can still hit in
cache. Other loop shapes, other chains' distances and the actual overlap
of loads are unknown. These observations have no weight in the work clock.

### Block activity

An ordinary raw TLS start advertises `activity_version` 2 together
with `locality_version` 1. A version 2 end or exec checkpoint has
all fourteen unsigned 64-bit fields below. Version 1 omits
`activity_periodic_changes`, `activity_write_evictions`,
`activity_load_delay_x4`, `activity_overlapped_divides` and
`activity_bounded_hops`. The
collectors still accept trees without activity, including locality
alone. Every start in one tree must
agree on both capabilities and their versions. Field checks also apply
to discarded exec attempts. The collected `activity` object keeps
`version` and removes the `activity_` prefix from each counter. Collectors
check each segment and use checked sums for the process and tree.

| Raw field | What one thread counts |
| --- | --- |
| `activity_blocks` | Samples at the same deadlines as load-chain locality, including entries without a short block description |
| `activity_branch_pairs` | Sampled conditional successors for which the previous successor of the same block is still present |
| `activity_changes` | Pairs with different successor PCs |
| `activity_periodic_changes` | Changes attributed to a repeating pattern or lookup, version 2 only |
| `activity_write_evictions` | Pages inserted by a dense write stream and evicted before a sampled read, version 2 only |
| `activity_load_delay_x4` | Additional delay for dependent reads, store allocation and indirect dispatch in quarter instruction units, capped at 2,048 per sample, version 2 only |
| `activity_divides` | Integer DIV or IDIV instructions, capped at three per sample within the divide window |
| `activity_overlapped_divides` | Subset of counted divisions whose residual cost overlaps other work, version 2 only |
| `activity_bounded_hops` | Distant serial pairs assigned a local range cost, version 2 only |
| `activity_indirect` | Read operands addressed through an earlier memory-reading instruction's GPR result in the same block, capped at three |
| `activity_excess_x4` | Self-loop cost above four-wide issue, in quarter cycles, capped at 127 per sample within the residual window |
| `activity_addresses` | Samples with an eligible register-based address, at most one per block sample |
| `activity_regions` | Table insertions or replacements for those samples |
| `activity_pressure_x128` | Sum of the length-normalized block costs below, capped at 2,048 per sample |

Bounded hops cannot exceed either serial far pairs or sampled blocks.
Overlapped divides cannot exceed divides. Periodic changes cannot
exceed changes. Changes cannot exceed pairs,
and pairs cannot exceed blocks. Regions cannot exceed addresses.
Addresses plus write evictions cannot exceed blocks. Check addresses
first, then compare write evictions to the remaining blocks. The other
five totals must fit their respective per-block caps. An advertised zero
is an observation. Absence means the capability was unavailable.

The ordinary self-loop estimate uses the recurrence calculation from the
[latency bound](LATENCY_BOUND.md) with the following changes. XOR or SUB of
a general-purpose register with itself defines the written bits independently
of their previous value. Two identical register sources also yield
constant results for the supported vector XOR, AND-NOT, packed integer
subtraction and packed integer equality and greater-than operations.
For partial writes the model tracks the
low byte, the next byte and the remaining bits separately. A read waits
for the parts it consumes. For example, MOVZX from DL after SETcc to DL
can ignore the old high bits of EDX, while DIV by a 32-bit operand still
needs the rest of EDX. A 32-bit write defines the entire register.
The model allows a new integer divide every five cycles with a nominal
latency of ten cycles. For `n` instructions and `d` DIV or IDIV operations, take
the maximum of `n`, `20*d`, the recurrence and the bounds below,
all in quarter cycles. If both issue bounds are below twelve quarter
cycles, the first MOV between distinct GPRs of equal width (32 or 64
bits) has zero latency in each pass. Its source still has to be ready.
Subtract `n` and cap at 127. This uses the full static divide count before
the cap of three in `activity_divides`. The independent optional
`-latency_bound` counter keeps its original version-1 calculation.

In a direct self-loop without division or emulation, let `k` count
SETcc instructions writing a general-purpose register byte immediately
followed by MOVZX from that exact byte into a 32- or 64-bit register.
Use `n + k` as another issue bound. The destination of MOVZX may
differ from the SETcc register. This allowance leaves the separate
byte dependencies intact and overlaps the register and store bounds.

A six- or seven-instruction direct self-loop can perform a reduction.
Require one moving four- or eight-byte read into a vector register,
no stores, divides or indirect reads, and a separate vector register
written by a two-input operation. Its sources must be the loaded
value and its own previous value. Reject another write to the
accumulator or an overwrite of the input before use. Reserve eight
quarter cycles for this loop, allowing a shorter compare and latch to
share one issue slot. This rule does not add to a larger recurrence.

The scalar bound considers a direct self-loop with fewer than 128
instructions, no division, emulation region or separate load-chain
measurement, and one 8-, 16-, 32- or 64-bit register-to-memory MOV.
Look for a preceding load of the same width using the same index
and scale. Require MOV for a 32- or 64-bit load and MOVZX or MOVSX
into a full 32- or 64-bit register for a narrower load. Exclude stack
addresses. The address components must survive from the read through
the write. Trace immediate 64-bit
increments, decrements, additions, subtractions, base-only LEAs and MOV
copies across the edge to establish a nonzero step. For different bases
require two invariant registers, a single read and two recorded streams.
Compare the saved sums without displacement at the sample.

Track the loaded value through GPRs and arithmetic flags up to the
store. Count full register copies as zero cycles, terminate a dependency
at a self XOR or SUB, and drop partial and indirect paths involving
the value. If the store feeds the next iteration's read and its value
depends on the load through `k > 0` cycles, allow `6 + 4*k` quarter cycles.
This includes a nominal 1.5 cycles for store forwarding. When both
recorded streams are reads, subtract two quarter cycles per read
after the first, up to six quarter cycles. Those reads already
contribute to pressure. For an 8- or 16-bit extending reload, retain
the full forwarding term and add seven nominal cycles for zero extension
or eight for sign extension. With one read, a recorded stream and no consumption
of dependent flags, also allow
`8 + 2*p` quarter cycles for a longest dependent GPR path of `p > 0`
cycles before the store. This allows two iterations to overlap. Use
the greater applicable bound. When comparing different bases, cap the
excess for each outcome separately. This limited check does not try
to resolve arbitrary memory aliases.

The first sampling target is instruction zero. Each regular sample
selects the block containing the target. Each gap advances the target
by the same varied interval as locality, independently of block length.
An oversized block consumes all targets it spans in one observation.
A forced successor check alone leaves the target in place.
Live publication has a separate deadline.

The first gap is 4,096 instructions. Thereafter xorshift32, seeded
with one, supplies the high ten bits of each new state after shifts
left 13, right 17 and left 5. Add them to 3,584 for a gap between
3,584 and 4,607 instructions. On the first successful read
of at least one byte from descriptor zero by read or readv, let `b`
be the thread's settled instruction count. In ordinary raw TLS mode
allow one alignment if `b >= 4096`, no replay or invalidation is
pending and the next target is 0–4,607 instructions away. Keep that
target. Aim for `b + 6*4096` in six more gaps if the distance is at
most 2,048, or five otherwise. At each step clamp the random gap to
the interval that leaves a feasible sum for the remaining gaps.
Reseed with one at the aligned target. If no branch trace has
started, measure the first trace's sample and change thresholds
from this point as well. Skip alignment on overflow
or if a skipped target has made the adjustment infeasible. A short
read counts. An empty or failed read leaves the opportunity open.
This can reduce the influence of loader work without fixing the
positions of any data, threads or later reads.

Longer blocks are more likely to contain an instruction sampling target.
Bound the influence of their length on per-entry counts using the
zero-based position of the target in the sampled block. Count excess
when the position is below 4. Count integer divides when the position
is below `16 - min(8, e)` for capped loop excess `e`. The divide
window shrinks from four to two issue cycles in quarter-cycle steps.
A one-unit change from zero excess now removes only the last position.
Pressure uses the full capped excess at each regular sample, subject
to the deferred checks below.
The position windows do not affect indirect reads, branches or locality.

For a direct self-loop of fewer than 12 instructions with one read,
positive excess and no other observation in its read word, the
immediate successor must return to the same PC to confirm that excess.
Require no tracked address, store, division, SETcc materialization or
emulation. Charge the normal entry and read even on an exit. Reserve
the difference between the rounded pressure contributions with and
without the excess, respecting the cap. Add that difference and any
eligible excess only on a confirmed edge. Interruptions discard the
pending difference.

For each sampled block, let `n` be its charged instruction count, `r` the
number of application instructions that read memory (including implicit
reads, excluding prefetch hints, at most once per instruction), and `e`
the block's capped excess before applying the window. The initial contribution is
`min(2048, (128 * (1 + 2*r + e) + n//2) // n)` to `pressure_x128`.
Integer division rounds the scaled cost to nearest, with ties up. One
unit for entry and two per read are fixed proxy weights, not measured
cycle costs. Blocks longer than 255 instructions contribute to `blocks`
and `pressure_x128` with zero excess.

A single DIV or IDIV in a self-loop with positive excess can overlap
reads of a dense record. Require at least two reads of at most eight
bytes each, no stores or other streams and a single span of at most
32 bytes. The same non-stack address expression, apart from displacement,
must be available at entry for every read. A previous completed sample
of this stream at the same PC, block length and stream description
within eight regular samples must have moved by 1 to 32 bytes. Use
`r = 0` for the normalized pressure of this sample. Record a divide
inside the ordinary divide window in both `divides` and
`overlapped_divides`. The estimate charges only the difference. Keep
the full recurrence and the observed read footprint.

A conditional block with two or three 32- or 64-bit unsigned DIVs
and no excess can use the free read fields for table lookups. Each
DIV requires a cleared high half, an unchanged register divisor and
a subsequent read indexed by its remainder in RDX before that
register changes. Require a fixed base or no base. Reject partial
register writes, stack operands for these inputs, emulation, fences,
serializing CPUID or SERIALIZE, locked operations and memory
read-modify-writes. The first dividend must be available through
a register MOV or LEA on unchanged registers.

* If all dividends meet that test, allow one overlapping division
  when the block has at least 20 instructions per division and
  the target is in the first five positions. These cover one
  divider issue interval within the ordinary sixteen-position
  window. The raw count keeps all divisions.
* If a register MOV supplies the first dividend, compute the first
  remainder at the sampled width. Require a full-width copy before
  a 64-bit DIV. Skip a zero divisor and a divisor too large to
  scale in 64 bits. Use the shorter circular distance modulo the
  divisor, then apply the table scale. Compare only at the same
  site, input registers, width, scale and divisor. As for a single
  entry index, require two consecutive steps of at least 32 KiB
  with at most eight samples between observations. Apply 8, 16
  or 32 cycles to the last step at the 32 KiB, 512 KiB and 4 MiB
  thresholds under the same pressure cap. This first index adds
  no region sample of its own.

Two self-loop cases defer `e` to the immediate successor. Start with
`e = 0` and restore the difference of the independently rounded
contributions only if the check confirms the cost. In that event
also include the original excess in the below-four position window.
Keep the divide count and its original position window in either case.

* For one unsigned DIV by a 32-bit or 64-bit operand and no reads,
  require a combined issue and excess of at most 40 quarter cycles
  and a TEST or CMP of the matching EDX or RDX immediately after
  the division and immediately before the flag-consuming branch.
  Allow at most 44 quarter cycles if the short-loop analysis below
  also confirms a carried remainder. This allows one extra cycle for
  a register copy on the path back to the next division.
  Suppress the excess from the third consecutive sampled quotient of
  one at that division site until a different site or quotient interrupts
  this history. The callback compares the saved RAX with one.
* A six-instruction form can overwrite the quotient before the test.
  Require a copy of EDX or RDX to a temporary, a clear of the high
  half of the dividend, unsigned DIV by the temporary, a copy back
  into EAX or RAX, a zero test on the remainder and JNE to the head.
  For an entry dividend `a` and saved divisor `b`, test
  `a >= b && a - b < b` at the operand width. This handles the
  one-quotient run without another division or a doubling overflow.
  This form requires no memory access and more than 20 quarter cycles
  of combined issue and excess.
* For either form above 40 quarter cycles, two previous unit
  quotients at the same site can initiate a length check in one out
  of 16 phases. After 32 uninterrupted visits, including the sampled
  one, remember the matching site and descriptors for up to 512
  regular samples. During that time, on a run of unit quotients
  retain up to `max(0, 20 - n)` quarter cycles of excess for the
  divider issue interval.
* With no division and one read, a memory CMP immediately before CMOVcc
  may use a computed address unavailable at entry. Require no stream,
  a non-stack address and no later change of the address registers.
  Use the successor-address history below. Restore the excess only
  on two consecutive moves of at least 32 KiB. In the pressure formula,
  add 16 more quarter cycles if the latest move reaches 512 KiB and a
  further 64 if it reaches 1 MiB. Keep the pressure cap. These extra
  terms do not change `activity_excess_x4`.

#### Short and dense divisions

The divide count stops at three per target and excess at 127. To account
for saturated costs, the ordinary client can use a spare address slot
in its private description of a block. It credits the excess above 127
and each divide beyond the third in pressure. Each extra divide costs 20
quarter cycles when a recurrence contributed or 32 otherwise. For an
extra cost of `q` quarter cycles, round `8*q/n` to the nearest integer,
cap at 127, then multiply by 16. The total pressure cap still applies.
If both address slots are occupied, the streams take precedence.

A register-only block ending in a direct jump may return through a
two-instruction loop latch. The latch updates a register other than
RAX or RDX by a constant, then branches with JE or JNE. Price the split
recurrence only when the next two entries show that latch and a return
to the original block with the same description. The recurrence uses
the larger of `n + 2` and `20*d` as its issue floor, for `d` divisions.
Add the recurrence above that floor to `20*d`. Deduct
`2 * min(n,16) * min(d,3)` for the existing divide window. Take the
larger of this residual and the saturation adjustment. Keep the latter
even without a return. Round both totals independently.

A conditional backward edge can also carry an unsigned division
through a range check. The five-instruction body clears EDX or RDX,
uses DIV on a 32- or 64-bit register other than RAX, RDX or RSP,
copies that divisor to the low dividend, tests the remainder against
zero and branches with JNE. The copy and test cover at least the
division width. Accept one conditional block of `g` instructions
(`2 <= g < 12`) with no recorded memory access, division, indirect read
or excess. Require the previous divisor in the low dividend and
a positive smaller remainder in RDX. At the next entry require
the original PC and descriptors, the same dividend and the remainder
as the new divisor, all at division width. Use
`(128 * (60 - 3*n - g) + n//2) // n` for the divide contribution,
covering ten latency and five issue cycles with credit for the
instruction and divide windows. Add only the positive difference
from the original divide contribution. A final exit gets no extra cost.

A short register-only self-loop with one divide and a carried dividend
or divisor can overlap independent traversals. The client identifies
a tested result or an independent counter driving JE or JNE. It excludes
partial writes, memory operands, ambiguous input dependencies, branches
using unrelated flags and bodies of 12 or more instructions. It needs
a bound above the issue floor and room for the description. On one in
eight sample phases it checks whether a sampled exit leads to two more
traversals with up to eight intervening blocks and up to 32 visits each.
For each return the low half of the relevant result register must change
across the gap. A variable visit count qualifies only with the
independent counter. A sampled exit invalidates the old observation
when a new check starts. A run observed beyond 32 visits invalidates
a previous short-loop estimate.

For a qualifying loop let `w` be the mean visit count rounded up times
`n`. Limit `n + e` to `max(20, round(20*w/160))` before the divide and
residual windows. In normalized pressure alone, subtract a further
`round(e * max(160-w,0) / 160)` from this reduced excess. The nominal
span of 160 instructions is a model assumption. When the carried
result is the remainder, use `max(w-160,0)` in the subtraction only.
This discounts all of the reduced excess through one span and
linearly tapers the discount to zero at two spans. Both position
windows remain active. A matching observation lasts at most 512
regular samples. These rules estimate overlap from
short runs. They cannot establish that all traversals are independent.

#### Integer and branch pressure

Short conditional blocks (at most 255 instructions) can record a
contribution for integer execution resources if they have no counted
reads, emulation regions, other special descriptor, stream, load chain
or positive excess. Let `u` count MUL, IMUL, MULX, POPCNT, BSF, BSR,
TZCNT and LZCNT. Without division, also count packed integer shifts
in a separate group. Include left and right logical shifts, arithmetic
right shifts, per-element variable shifts and byte shifts of whole
128-bit lanes, including the V-prefixed forms. Use the larger of
the two counts as `u`. With two or more in a group the contribution
is `(512*u + n//2) // n`, otherwise zero. This approximates one cycle per
operation on the four-wide scale when there are several in a block.

When `n < 12`, also check a flag-consuming branch immediately after
TEST or CMP. Follow the tested GPRs backward through 32-bit or 64-bit
MOV copies to the closest DIV or IDIV with a surviving result. Other
writes to any part of a tracked register stop tracking that register.
If a division qualifies, set `d` to five cycles when the block wrote
any part of RAX before the division, or ten cycles otherwise. This
approximates an issue interval for a locally supplied low dividend and
a possible loop-carried latency for an incoming one. Use the larger of
the contribution above and `(512*d + n//2) // n - (512*d) // 12`.
Limit this extra cost to 1,023, add it to the initial contribution and
retain the total cap of 2,048. The window spans three issue cycles.

A block of at most 255 instructions ending without a conditional
branch has no successor-change or self-loop cost. Count its SHL, SHR,
SAR, SHLX, SHRX, SARX, ROL, ROR and RORX instructions as a group.
When there are at least two, apply the same `(512*u + n//2) // n` cost
with this group size as `u`. Exclude emulation regions and blocks with
a SIMD update descriptor. Memory reads, including the implicit one in
RET, retain their usual contribution. The total cap remains 2,048.
The same grouping applies to a conditional branch targeting a block
at an earlier address if the source block has no integer division
and its descriptor is otherwise free. At a higher target address use
only ROL, ROR and RORX under those conditions. One rotate and one
shift therefore give no rotate cost on a forward branch. A self-loop
uses its recurrence alone for these operations. When both a group of
shifts or rotates and the earlier integer execution group qualify,
use the larger group cost once.

At a backward conditional branch with at least two operations in the
earlier group, a register-only body can recur through a separate
low-bit test. Require a carried GPR other than RSP and exclude
partial register writes, division and dependencies on incoming flags.
Let `b` be the supported recurrence bound in sixteenths of a cycle,
including the issue floor `4*(n+2)`. The candidate pressure is
`(32*(b - 4*(n+2)) + n//2) // n`. Subtract the group charge, round a
positive remainder to the nearest 16 units and cap it at 127 such
units. Charge this residual only after a two-instruction register TEST
with mask 1 and JE or JNE, then an immediate return to the original PC
and descriptors. Neither this check nor the split division can cross
another regular sample. Each shares the 2,048-unit cap with the original
body and any successor charge actually incurred.

With two or more rotates and no division, take the larger of this
group size and the longest supported GPR dependence path starting at
a rotate. A rotate adds one cycle. Register copies propagate the
delay. Other dependent operations add their integer latency from
the same table as the recurrence calculation. Independent arithmetic
does not extend the path. If the analysis encounters an unsupported
dependency, keep just the group size.

Repeated small stores can also use the group cost. In a conditional
block with at least two counted reads, count one- and two-byte MOV
stores from GPRs. Require at least two such stores, no division,
emulation region, positive excess, stream or special descriptor.
If the shift group also qualifies, charge just the larger group.

For a conditional block of fewer than 12 instructions with one direct
read address, one counted read and no positive excess, SIMD update or
successor address, a change of successor at the same PC adds
`(512*(12-n) + n//2) // n`, subject to the same total cap. Allow a
single stream in a block without division. The same taper applies to
a lone conditional jump with no read, excess or successor address.
A stream confirmed by the
same successor can spend only the remaining allowance. A forced
successor can settle the preceding sample without starting a new one.
If the single read is a comparison whose address is only available on
exit, apply the same taper when both successors differ from the head.
Exclude divisions and comparisons already priced by a guard trace.
When two long address moves already consume the computed comparison's
pressure allowance, a changing outcome can still expose a separate
delay. In that case add `12 - n` nominal cycles through the normalized
`load_delay_x4` counter. A predictable change incurs neither branch
surcharge.
For an adjacent register TEST with immediate mask one feeding JE or
JNE, use `(512*12 + n//2) // n` for a changed successor. This case
allows zero or one read and needs no entry address. It requires
`n < 12`, no division, no excess, no emulation region and no other
encoded stream or special observation. Exclude AH through BH. The
cap still applies and neither rule changes the successor counts.

#### Repeated branch outcomes

Version 2 retains the raw pair and change counts. It marks a subset of
changes as `periodic_changes` using the checks below. This is a proxy
for predictable changes, including repeated lookups. A marked change
does not use the extra successor allowance above. A change that passes
several checks counts once.

* On one in eight phases a short, previously self-returning branch
  without division can instead reveal two interleaved loops. Follow two
  complete traversals after an exit. Within each 32-entry window require
  a second conditional block repeating at the same location in the gap.
  The number of visits to the first loop must vary, and the entire gap
  change must be accounted for by the other loop changing by the same
  amount in either direction. Keep an observation for up to 512
  samples. A second complete probe from the other loop of the same
  pair can identify the opposite direction. Keep each observation
  across a new exit, removing it on an incompatible complete pair,
  a run exceeding 32 visits, or a change in the sampled description.
  Equal trip counts with an unchanged gap, partner and repeat count
  preserve an existing pair without renewing it. A successful
  observation of a different pair replaces the old one.
* The same exit probe can find a single restarting register loop.
  Require a direct self-loop with positive recurrence, no loads,
  stores, dividers or other special cost, and at most two carried
  general registers, excluding RSP. Exclude partial writes and
  incoming arithmetic flags. Require two complete traversals with
  the same exit and the same gap of one to eight entries, no second
  self-loop, at least four visits each and at most 32 entries per
  traversal including the gap. Compare with the preceding probe of
  that site, exit and gap within 512 samples. If both probes found
  lengths differing by at most one within each pair, allow periodic
  changes for this site.

  Separately, two such probes can support recurrence overlap,
  including for irregular lengths. Compare each register's low
  half on exit and reentry. Every value must change across each gap.
  In each pair require each operand to start at the same value both
  times or equal the corresponding trip count both times. Let `w`
  be the most recent pair's mean length rounded up times the block
  instruction count. Subtract
  `(e * max(0, min(160, 320 - w)) + 160) // 320` from the excess
  before computing pressure and the residual window charge. This
  permits up to two independent recurrences. An observed carry
  retains the full charge. Repeated values are evidence and cannot
  prove that the intervening code broke every dependency.
* For a short conditional with no divide or excess, a CMP or TEST
  can use a direct read or the result of a dependent table lookup.
  Hash the low 32 bits of the displacement-free entry address relative
  to its first observation, together with the low 12 bits of the branch
  location. A 4,096-slot table stores a tag and whether the successor
  matched the first one. Confidence starts at zero, rises by four per
  matching visit, falls by one on a tag miss and falls by 32 for a
  different successor at a matching tag. Clamp to 0–127. A score of at
  least 64 marks the change. An evicted branch loses its confidence.
  This can miss a real dependency or find a correlation by chance.
* An indexed table lookup with an indirect read, confidence of
  at least 64 and a non-self successor can provide an index for
  later branches in the same circuit trace. Compare the full index
  register and stack pointer at each subsequent entry. A change of
  either ends tracking. Another indexed table can replace the
  source. Learn the register at short non-self conditionals with
  existing history, no division and no excess. Both the source and
  the later branch must have fewer than 12 instructions.
  For up to 2,048 samples after observing the relationship, test the
  index at regular samples of the later branch. Reobserving the
  relationship renews this window. Changing the register, losing the
  site or taking a self edge discards the confidence.
  Use a separate 4,096-slot table with the same relative hash,
  keeping 14 tag bits and a bit for the successor. Only a change
  confirmed by a matching entry earns one point. A contradictory
  outcome costs four points and cannot qualify. Saturate at 0–64.
  From 16 points, mark changes at the branch even on a cold tag.
  The lookup's confidence alone never marks a downstream change.
  For either site, if the next block confirms a short direct forward
  jump, allow seven quarter cycles for each of the two transfers.
  Share the cap with any deferred lookup or successor charge, and
  skip this allowance on a recognized circuit, path header or guard.
* At other sampled conditional sites the low 32 bits of the entry
  stack pointer relative to the first visit can distinguish recursion
  depths. Ignore constant depth until a change occurs. Hash as above,
  using the top ten bits to select one of 1,024 slots. Store a tag
  and whether the successor matched the first one. Only a changed
  successor with a matching tag trains confidence. Add one on a
  correct prediction and subtract two on a contradiction, saturating
  at 64 and zero. Require confidence of at least 16 and an actual
  match. These relative positions can also vary outside recursion.
  At sites where the depth has varied and the last successor was not
  the same PC, request a new plain branch observation only for targets
  in the first 12 instructions. This limits length bias. Retain the
  ordinary block, read and address samples. Always keep the first
  observation, divisions, streams and special successor checks.
* Two consecutive short tests can overlap the entry cost of the first.
  Both must have fewer than 12 instructions, a conditional target
  within −512 to +511 bytes of their first PC, zero excess, no divide
  or indirect read, and either zero reads or two plain reads with an
  entry address. At the first test, the previous successor must lie
  ahead by at most 15 bytes per instruction and differ from the branch
  target. Require 16 consecutive observations confirming the same
  successor and a qualifying second test. Exclude a second branch
  targeting the first block, a two-block loop. On subsequent samples omit
  the first block's single entry unit, preserving the read and outcome
  charges. A changed edge, slot collision or failed check resets this
  run. A first change after a long run can still receive the discount.
  A pair of two-instruction memory comparisons can use the same
  rule when their descriptors match. Both branches must test the
  flags of a direct CMP or TEST with one read. Require the first
  branch to fall through by the exact encoded length of its block
  and the second branch to target a different PC from the first
  block. Exclude self-edges and targets at the fall-through PC.
  Retain the ordinary lookup tag for the other path checks.
* One in 16 phases can start a separate check from a short conditional
  with no positive excess, no divide and at most one read. A self-loop
  check has priority. Two direct reads or a store-only loop descriptor
  are also eligible for the single-jump path described below.
  Follow at most two distinct paths, each with up
  to three intermediate blocks of fewer than 12 instructions. A path
  may end with a conditional latch. While one arm is observed,
  a head with a single plain read can continue through consecutive
  conditionals with no additional reads. At least one completed
  traversal must have multiple intermediate blocks, a direct
  jump or a direct near call immediately followed by a block ending in a near return. The
  latter two blocks need no divide, counted shift group or observed
  address. The only counted read is the implicit stack read of the
  return. A call needs two observed arms, since a single repeated
  call may be unconditional. A missing return, a return on its own
  or a nested call rejects the scan. Stop at 32 visits or on an observed exit after
  at least 16 visits. This needs at most 128 extra
  callbacks. Only completed paths are used. Reuse the result for up
  to 512 samples at matching PCs and block descriptions. A direct
  memory test with two distinct one-block conditional latches also
  qualifies with 32 complete visits. It pays the miss allowance
  only, since neither arm needs an unconditional transfer.
* A further case uses a plain load at entry and a CMP or TEST of
  its result immediately before a forward conditional branch.
  Require one direct read, no stores, at most seven instructions,
  an unchanged result register and a target 1–1,023 bytes ahead of
  the block start. An eligible null-tested link below has priority.
  With 32 complete visits through one or two plain, read-free
  conditional latches and at most eight instructions per traversal
  on average, add four quarter cycles per observed forward transfer
  plus the miss allowance. Only an exact period in this probe can
  qualify for the regular path discount. Ignore matches across probes.

A different use of this probe extends the two-read overlap to
a split loop. Start with the same forward load and comparison.
Require 32 uninterrupted fall-through visits, each with one
conditional latch containing a second plain read with an entry
address. From the second visit on, both displacement-free addresses
must move at the same constant signed step of magnitude 1–8 bytes.
Reject a head address equal to this or the previous latch address.
For up to 512 samples, omit the read term in the pressure of the
matching latch, keeping the entry, read footprint and successor
counts. A new probe at the same head ends this discount. The pair
alone gives no branch prediction credit.

For these path checks, record one bit per completed traversal. An exact
period no greater than half the observed length marks the path as
regular. Except in the forward-load case, compare 20-transition
windows at the branch, so a sequence and its complement can match. Twelve bits index a
4,096-slot table and the remaining eight test the suffix. Matching at
least half of the windows, with at least one available, also qualifies.
A separate confidence score decays by one per window and gains 16 per
match when there is no short period and at least one transition per
four visits. Clamp to 0–255. At 64 or above the path qualifies across
windows. The score requires the same recent source and description.

Each sampled block on a recorded path shares the normalized allowance.
Paths with jumps, calls or multiple intermediate blocks use seven
quarter cycles per transfer. For a single path through one direct jump
back to the head, use the actual transfer count when the conditional
destination is known. Plain heads can retain an offset from −512 to
+511 bytes, excluding zero, and some isolated reads already retain a
forward offset. Check the destination on each return. Count the jump
and count the conditional only when it led to its target. On this
route reduce the transfer term by two quarter cycles per direct read
in the head, up to two reads. A backward jump qualifies only as the
sole intermediate block of one such path.

The common miss term uses a nominal
24 cycles per estimated miss. The miss fraction for a regular path
is zero. Otherwise
for transition fraction `t`, use `min(1/2, t/(2*(1-t)))`, taking one half
at `t = 1`. This approximates a two-bit saturating predictor on
independent outcomes. Round the miss cost to whole cycles per visit.
Scale the total quarter cycles by 128 divided by the total recorded
instructions, rounded to nearest. This replaces the head's extra
successor allowance. A register-only jump block of five to eleven
instructions can also carry its own recurrence above issue plus the
seven quarter cycles, capped at 127 extra quarter cycles. The combined
pressure stays capped at 2,048 per sample.

The additional callbacks never advance the regular sample schedule.
After at least 1,024 regular samples and 32 changes, a change between
two non-self successors can trigger a longer check. At each start,
set the next minimum interval to 128 plus the high eight bits of the
current per-thread xorshift32 phase. Thus later starts require 128 to
383 more regular samples and at least 32 new changes since the last
start. A new trace supersedes the previous one, even when it aborts.
Varying the interval reduces aliasing with repeating workloads and
does not advance the xorshift32 sequence or the live work clock.

Observe up to 256 consecutive entries. An online prefix
function rules out periods above 128. A match needs two full copies and
agreement on PC and both descriptors through entry 256. Two distinct
conditional sites in that period must each have two non-self successors.
For up to 1,024 samples from the start of the trace, a matching site can
mark a change and omit the base unit of pressure in blocks of fewer
than 12 instructions without a division or deferred recurrence. The
trace and the 512-slot membership table are private to that thread.

With only one varying conditional, require at least four copies
(period at most 64) and a descriptor at every entry. The conditional
must have two non-self successors, fewer than 12 instructions, no
division and no positive excess. Only a matching visit to this site
can mark a change during the same 1,024-sample window. Preserve
the base pressure. An unknown transfer such as an indirect call
prevents this shortcut.

If the shortest period exceeds 128, use the first 128 complete
transitions. Group conditionals by their exact PC, including
collisions in the lookup table. Collect up to 64 visits to each
candidate with identical descriptors and two non-self successors.
Require at least eight uses of each successor in the first 32 visits.
For lags 1–16 allow at most two disagreements in the first 32
outcomes and at most one per eight comparisons across all outcomes.
For longer lags require at least 20 comparisons, at most one
disagreement per twelve comparisons and at least one matching pair
per eight comparisons for each successor. Round these allowances
and minimum counts down.

All qualifying conditionals must share a lag. The first eligible
site to reach 32 visits must match again, with a common lag, in a
second trace starting within 2,048 samples. A cancelled trace breaks
the comparison. For up to 1,024 samples from the second start, only
that site can use this test to mark changes as periodic. Preserve
base entry pressure.

If that first site has no qualifying lag in either trace, the same
comparison can identify a short irregular branch. Require at least
48 visits, with changes between one third and two thirds of adjacent
outcomes, inclusive. Require one direct read with a known entry
address, fewer than 12 instructions, no excess, indirect read or
divider. For `f` changes and `s` equal pairs allow the smaller of
12 and `(12*f + s//2)//s` nominal cycles from the second trace,
normalized in pressure. Skip this allowance for an active guard,
short path, repeating circuit or periodic branch.

The same trace can measure successive tests of a single loaded
value. Consider at most eight distinct sites, with no division,
excess or self-edge. Require one conditional head with one observed
read at entry or a single computed comparison at exit. Only this head
can reach 12 instructions or more. Require at least 16 visits to it
and no other site
with more than one additional visit. Other sites can be simple
register-only conditional blocks or direct jumps. Even if the whole
route has no short period, a qualifying prefix can continue to the
256-entry cap. Only the complete trace supplies a price.

For that single head count each of the 255 transfers at seven
quarter cycles. The trace also admits two distinct read heads when
each computes its address within the block so that neither can
record a direct address. Require at least 16 visits to each, with
adjacent reads in one consistent order at least as often as the less
frequent head. Use the more frequent head for the visit bound.
In this case a conditional store site can also occur. Keep the
existing read pressure and count only direct jumps at seven quarter
cycles each.

In both cases add the miss allowance for each changing site shorter
than 12 instructions, using its own visits and transitions. With at least 32 visits and four changes,
check the last up to 64 outcomes for a lag of at most 32 with at
least 20 overlapping pairs. Require an exact repeat unless at least
one quarter of the visits changed direction, in which case allow
one mismatch per twelve pairs. A match marks that site's changes
as periodic and removes its miss allowance. Normalize the combined
cost over all instructions in the 255 source blocks. Reuse it at
matching sites within 1,024 samples of the start, replacing the
isolated successor allowance. A matching shorter path takes priority.

A longer route can also repeat shorter fragments. If the trace has
no period of at most 128 and does not qualify for either guard
check, consider its first 128 transitions. Require all sources to
be short conditionals without a self-edge, division or positive excess.
At least 16 must have an indirect read. Require two distinct conditional
sites with two non-self successors each, as for the whole-route check.

For each of the 65 consecutive windows of 64 sources, fold their
12-bit PC offsets with `h = 65599 * h + offset` from zero, then
multiply by `0x9e3779b9`, all modulo 2^32. Use the high 11 bits
to select a slot and the low 16 bits with bit zero set as the tag.
Count a matching tag and replace the slot after each check.
A match on one quarter of these windows records a candidate. A single
long overlap can supply this many hits on an irregular route. Only
apply whole-route prediction rules after confirmation. At the next
fragment check the previous candidate head must still be a matching
member and no more than 2,048 regular samples may have passed. In that
case require hits on one eighth of the windows. A confirmed trace
also seeds the next check. Each fragment check consumes the previous
candidate, including a check that fails the structural requirements.
The history is private. Hash collisions can give false matches.

On a qualifying traversal with fewer hits than required, mark matching
sites as variable for the lifetime of this trace. For a block of `n`
instructions with no pending exit observation, apply the same
`12 - n` cycle allowance for a changed successor as on an isolated
direct read. An existing low-bit test keeps its 12 cycles. Keep the
per-sample cap and the existing exclusions for predictable outcomes
and short paths. An unconfirmed candidate with enough hits gets
neither this extra charge nor whole-route prediction.

For these fragment matches, a final dependent memory CMP or TEST
can use its address at the successor when the block has at least
two reads and no address was available at entry. Require the same
register survival as for the other computed addresses below. Use
a separate four-way table of 16 page sets. After two successive
steps of at least 32 KiB at the site, charge the usual 16-cycle
computed address allowance only on a new page. This retains the
memory cost of a dispersed traversal when its branch outcomes recur.

For a two-read comparison feeding the branch flags, first try to
recover the address of the key at entry. If this fails, distinguish
a fixed register expression from an address dependent on other data.
For this classification only, a fixed eight-byte reload from RSP is
an invariant component when the block has no stores or changes to RSP.
Outside a confirmed fragment, a dependent comparison can still
observe its last address in the shared comparison history below.
Require two successive moves of at least 32 KiB, a last move of at
least 512 KiB and a new page. Charge 16 nominal cycles through
`load_delay_x4`. Keep the separate outcome test.

A fresh regular target ends a pending check. Signal transfers, replay
and accounting relocation cancel pending observations. The thread
retains only bounded local state. No addresses, register values or
branch sequences are emitted.

#### Memory access patterns

Keep eight bits per distance threshold for each serial hop site,
including near hops. Hash the low twelve PC bits times
`0x9e3779b97f4a7c15` modulo 2⁶⁴ and use the high three bits to
select one of eight sets. Keep two sites per set and replace the
older one. A changed description, replacement or gap of more than
256 regular samples starts a fresh history. After a gap of more than
eight sampling intervals the immediate pair check also expires.
Require at least four observations. Count a distant pair as one
`bounded_hops` event in either of these two ranges, using the
largest distance in that history.

* Below 16 KiB, retain only the usual pair cost.
* From 16 KiB up to but excluding 8 MiB, require a single load in
  the chain. Starting at 16, 64, 256, 512 and 1,024 KiB respectively,
  add 8, 16, 32, 48 and 64 nominal cycles to `load_delay_x4` with
  the same normalization as other dependent reads.

On a direct back edge with a non-stack base, omit the delay for the
same pair of addresses in either order on successive observations.
Also keep two source addresses in each of 128 sets, replacing
the older entry on a miss. Require the same PC for reuse. Index them by the high
seven bits of the relative line number times `0x9e3779b97f4a7c15`
modulo 2⁶⁴. Subtract the first changing component of this history
before scaling and shifting right six bits. Compare the entire source
including the invariant register, with displacement omitted at this
same instruction. A match in the current history within eight regular
samples removes the delay. Within 256 samples it limits the delay
to eight cycles. A collision can lose a match. This uses the same
history resets as the distance check.

Neither case changes `serial_pairs` or `serial_far`. The offline
model excludes these hops from the terms that multiply distance
counts by the global footprint. The range of recent steps is a
proxy and does not establish the working set size.

For two direct reads in distinct moving expressions, a recent pair
can overlap. Require a self-loop shorter than 64 instructions, no
division, indirect read or positive excess, and the same block,
expressions, length and read count within eight samples. The previous
immediate successor must have confirmed identical signed steps with
magnitude 1–8 bytes. Then use one read in pressure. This leaves the
address counts unchanged.

A short conditional self-loop can also use the second stream field for
an indexed update. Require fewer than 24 instructions, two reads, one
indirect read, one store, no division or positive excess, and exactly one
moving expression. The second operation must be a four- or eight-byte
integer read, arithmetic and store, or an unlocked memory INC, DEC, ADD
or SUB. For a split operation the stored value must depend on arithmetic
using the load. Match width, displacement, scale and index. Exclude
stack addressing and emulation. A computed address in a single surviving
register serves as the key. Otherwise both base registers must be
invariant. The key register must survive the rest of the loop body.

Keep the scaled key modulo 2^64 at the sampled entry. At its immediate
successor require the same self-loop, the same scaled key and equal
read and write bases. Use scale one for a computed address. This
compares the previous iteration with the sampled iteration. Count six
consecutive confirmations with the same PC, length and description and
no more than eight regular sample intervals between confirmations. From
the sixth match, add `(128 * (24 - n) + n//2) // n` for the earlier
sample, subject to the remaining pressure budget. A mismatch or an
unconfirmed sample breaks the run. Keep both reads and the first
stream's ordinary stride checks. This is a proxy for store forwarding.
Changes between samples can go unseen.

When a conditional block loads a base pointer and indexes through it,
the index may still be observable at entry. Follow 32- and 64-bit
register copies and MOVSXD. For a single narrow index, use a distance
modulo 2³² before scaling. Otherwise compare scaled 64-bit offsets. Require two successive moves of at least 32 KiB, each
within eight samples at the same site. Charge a nominal 8, 16 or 32
cycles for a last move of at least 32 KiB, 512 KiB or 4 MiB respectively.
This check requires a scale of 2, 4 or 8, no divide or positive
excess and an available stream field. An unobserved second index adds
no allowance. A single index can coexist with the table reuse rule.

For **two distinct entry indices** with the same scale, displacement
and extension using the same unmodified loaded base, prefer the pair
over a single retained lookup, even when the last result feeds a
comparison. This requires a direct address in the block.
Record both offsets at entry and use the base at the successor.
If a later write destroys the base, copy it privately just before
the first indexed read. Keep sign and zero extension distinct.
Test each index independently after extension and scaling. When the offsets are
less than 64 bytes apart, use the larger allowance for pressure.
Otherwise sum the two allowances.

For the same pair, track the two displacement-free addresses in a
separate 256-set, four-way table of 4 KiB pages. A new page adds
64 nominal cycles if its index moved at least 32 KiB within eight
regular samples and the base moved at least 32 KiB twice in a row
at that site. Count a shared page once. These are additional waits
for movement across tables. The motion of a single index alone
cannot establish such movement.

Two additional **dependent reads** use a regular conditional sample
and at most two following entries. Require a valid description at
each step. Abort on an interrupted observation. Never issue an
extra load from the application or advance the sample schedule.

* For a pointer, require an initial 64-bit load with an entry base
  and no index, TEST of the intact result against itself, and a
  branch on zero or nonzero. Require fewer than 12 instructions,
  one load, no stores, division or excess. At the next conditional
  block, a nonzero result must supply the base of a read with no
  index. Either input of a recovered two-read comparison or a dense
  output with an adjacent read can confirm the link once. Otherwise
  allow one intervening conditional block before
  returning to the same site with matching descriptors and the
  original base register now holding that result.
* For a row, start with a 64-bit register multiply and allow a column
  adjustment by ADD or unscaled LEA. Require the resulting index in a
  load back into the original row register. Exclude divisions and
  previously classified reads or visible entry addresses. Require
  the same site and descriptors, the same scaled row width and the
  full returned index before scaling at the next entry or across
  one conditional block. A split loop with one read adds the positive remainder of
  nine nominal cycles after subtracting one quarter of the two block
  lengths, rounded to nearest. A self-loop already has a recurrence
  estimate.
* A row can also have a fixed width. In a conditional block that
  branches to another site, track the coefficient of the incoming
  row through 64-bit LEA, register ADD and register copies. Require
  a coefficient of 2 to 64 bytes in the final load back into the
  row register, followed by a register comparison or TEST of the row
  and a flag-consuming branch with no output. Exclude stores, division,
  indirect reads, excess and earlier recoverable addresses. Require
  the same complete index on return. One further two-instruction
  conditional check can intervene if it has no observed reads,
  address, division, indirect reads or excess and the index is still
  available. Use only the row distance and reuse checks below.

Measure the distance between the old and new bases or byte offsets
modulo 2⁶⁴, using the shorter direction. For distances above 64 bytes
add 8 cycles, increasing to 16, 32, 64 and 128 at 4 KiB, 32 KiB,
512 KiB and 4 MiB. Use the new pointer or previous row offset for
the following reuse checks. A match in the last two distinct 64-byte
lines cancels the distance charge. With two prior lines, for a hop
of at least 512 KiB measure the larger distance to the start of
either line. Below 32 KiB limit the charge to 32 cycles, and below
512 KiB limit it to 64 cycles. A hit in a four-way, 64-set page
table caps it at 16 cycles. For a row or an additional hit in a
four-set page table, lower that cap to four cycles. Both use 4 KiB
pages and update on every qualifying distance.

A row traversal may advance across nearby starting rows for each of
several distant destinations. For every confirmed row transition,
multiply the old byte offset minus the new one by
`0x9e3779b97f4a7c15` modulo 2⁶⁴. The top six bits select a slot.
Require an exact match on the difference, PC, both descriptors and
scaled row width. Check the movement of the old offset since that
slot's previous observation. A nonzero movement can qualify within
256 regular samples, up to 64 KiB and at most 4 KiB per elapsed sample.
After two consecutive qualifying movements in the same direction,
cap the distance charge at four cycles. A collision replaces the
slot and loses the direction. This check leaves the arithmetic cost
of a split loop unchanged. Apply the combined delay once, normalized
by the original block length.

For a **linked update** in a block without a conditional branch or a
division, require two 64-bit pointer reads at the same displacement.
The first pointer supplies the second address. Require a 64-bit
store of the result into the first record, possibly at a different
displacement. The original base must be available on entry, the
second base at the immediate successor. Compare their distance on
the 64-bit ring. A call can be the transfer. Check the two base pages
in a separate 64-set, four-way history. Each newly observed page
contributes an allowance only at a distance over 64 bytes.

| Minimum distance | 65 B | 32 KiB | 512 KiB | 4 MiB | 8 MiB | 16 MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Nominal cycles per new page | 4 | 8 | 16 | 32 | 128 | 256 |

The third page check covers keyed table lookups and single-read
comparisons or updates at a computed address as described below. In
a separate 64-set, four-way history, record the displacement-free
address at each eligible successor. On a primary hit, move the page
to the front of its set and leave the second table alone. On a
primary miss, insert the page at the front, check its tag against
slot `tag % 67` in the second table, then write the tag there.
Count a hit if either table contained the tag. Both tables store
the 4 KiB page number plus one. Zero denotes an empty slot. Shifting
all pages by a common amount without wrapping permutes the sets and
slots. A stride of 4,288 pages can still collide in both tables.

Require a new page and two successive moves of at least 32 KiB at
the same site. A last move of at least 512 KiB, 1 MiB or 4 MiB
qualifies for 32, 64 or 128 nominal cycles respectively. Use the
highest threshold reached.
For a single read subtract 16 cycles, since its ordinary pressure
already includes a charge of up to 16 cycles. Exclude the dedicated
divider, conditional move and vector address checks.

For a computed comparison eligible for its own branch allowance, a
single base with no index or displacement identifies the exact address.
Use the otherwise unused scale field to distinguish this case. If both
this and the previous address lie in the most recent range of stores
described below, limit the nominal cycles before the subtraction to
`max(16, (high - low) // 524288)`. This estimates reuse over the range
with a gradual transition from 8 to 64 MiB. Preserve both the page
history and the separate branch allowance. A memory update cannot
use this reduction.

A single computed comparison feeding a short branch can alternate
between distant keys already present in this history. On a page hit,
omit its movement charge for a recognized periodic outcome or after
16 observed transitions to the same successor. Also omit that charge
on a hit if both exact base addresses are in the recent range of
stores described above and the last move is below 512 KiB. Preserve
the separate allowance for a changing branch. A new page still pays
the full movement charge.

For two scalar MOVs using distinct record bases derived from scaled
loaded values, the third check can observe two pages at once. Require
a conditional block with an entry address, no index register on either
MOV, no stores, no division, no positive excess and no competing
stream or entry index. Use the first such MOV and the last one with
a different base and the same displacement. The first base must
survive through the branch. If the second base is overwritten, save
it just before the second read. Insert both displacement-free bases
in order. After two successive moves of the first base of at least
32 KiB at this site, count 64 cycles per newly inserted page. The two
addresses can share a page. The ordinary local lookup discount below
still uses the motion of the first base.

A **scattered store** can require a line fetch. In a qualifying
small-store group above with fewer than 16 operations, require at
least one additional store. The final store must write at least four
bytes using non-stack registers that survive through the branch.
Exclude blocks with a recorded entry address or other address check.
Use the register values at the successor, ignoring displacement.
Insert the page into the independent store history of 256 four-way
sets. On a miss compare to the previous address at the same site.
A move of at least 4 KiB, 512 KiB or 4 MiB contributes 64, 128 or
256 nominal cycles respectively, using the highest threshold reached.
Keep the full read count and the small-store group pressure.

For a **serial chain** mark the start and end buckets of every
completed hop. Use the changing register times its scale, with
scale one for a base register. Each 4 KiB page maps to one of 4,096
bits by its page number modulo 4,096. On a hop of at least 16 MiB,
each newly set bit contributes 256 nominal cycles. A bucket already
visited by a shorter hop adds nothing. Two ends sharing a bucket can
set only one bit. Parallel chains skip this check. This bounded charge
accounts for a large span before a sparse sample has populated the
main region history. It can miss a later change of working set.

The five page checks are mutually exclusive. They contribute
`min(2048, (16 * cycles + n//2) // n)` to `load_delay_x4` at a
confirmed successor. Four instruction equivalents per nominal cycle
times four quarter units gives the factor 16. The separate cap lets
a long dependency remain visible when ordinary pressure has already
saturated. The extra page checks add no addresses to the primary
table. Except for the bitmap they use the same page replacement rule.
The distances and delays are software proxies. A sample can miss
a working set transition or overstate a wait that overlapped other work.

A **sampled indirect transfer** can spend part of the remaining delay
budget. The flat template can mark a block of at most 32 instructions
ending in a near indirect jump or call through a register or an indexed
memory operand. An existing auxiliary flow descriptor takes precedence.
Return instructions and calls through a fixed displacement do not qualify.
Record the successor block PC and require two more visits to the same
block entry with the same width and transfer mark. Each visit must occur
within eight block entries. Discard the trace on a new sample, missing
PC, invalid accounting or pending-sample reset. Extra observations
do not advance the regular sample sequence.

For three consecutive destinations A, B and C, use
`((A & 15) << 4) | (B & 15)` to index a per-thread table. A different
site or third destination replaces the entry, resetting its match count
to one. Otherwise increment the count up to three. Use three nominal
cycles for A = B = C, 19 for A ≠ B = C, and eight for B ≠ C with
three matches including this one. Other changes cost 35 cycles. These
constants approximate target latency and prediction cost. A single slot
can conflate multiple target pairs. Only complete triples contribute.
Accumulate `min(2048, (16 * cycles + n//2) // n)` per triple, where n
is the sampled block width. At aggregation add this delay last, limited
to the unused portion of `2048 * blocks`. A pending-sample reset clears
target history and retains previously completed charges.

A **computed vector address** in a conditional block without an
entry address, divide, excess or competing stream may first become
observable at the next entry. Require a 16-, 32- or 64-byte read with
a vector destination. Use the last eligible operand with a modified
address component. Its registers must survive through the branch,
except that an overwritten index distinct from the base can be
saved just before the read. Count the resulting address in the
ordinary table once. After two successive moves of at least 32 KiB
at this PC, the latest distance adds 16, 32 or 64 nominal cycles
at 32 KiB, 512 KiB or 4 MiB respectively. Convert as
`(512 * cycles + n//2) // n` subject to the ordinary pressure cap.
A scalar move into a vector register cannot qualify. Preserve the
shift or narrow store cost for a group of fewer than 64 operations.
A larger group keeps its integer pressure in place of the address check.

A **comparison of two scalar loads** can use the same distance
schedule. Require exactly two reads, no stores, division, indirect
read, positive excess or competing stream. A register CMP immediately
before a branch must feed its flags. Match each operand to a MOV
load at the same width. Exclude a shared register, clobbered operand,
stack address or branch with a register output.

When both addresses are available from entry registers and no group
cost competes, keep them in CMP operand order. Trace full-width MOVs,
LEA, constant ADD and SUB, INC and DEC. A register ADD can supply a
second term. A constant left shift can supply a scale up to eight.
Reject truncation and any expression outside a base plus scaled index.
Omit constant offsets as for the other address samples. Resolve one
observation at the next entry. Compare each value with its own
previous value at this PC, taking the one with the larger circular
distance. On a tie or the first observation take the lower unsigned
value. This preserves one address, one region check and at most one
distance charge even when the compiler swaps the operands. If the
pair is unavailable, a surviving address can still supply a single
observation unless a different entry address already takes priority.

A direct conditional branch back to the start of a block with at most
255 instructions can add a stride cost. Blocks measured as self-fed
load chains already have their own distance counters and skip this step.
The client considers the first two distinct moving base/index expressions
for memory reads or writes, excluding prefetch hints. A later MOVZX or
MOVSX from a packed byte or word array takes the first slot and
supplies the regular region address if it uses the first eligible
read's index at a smaller scale. Its scale must equal its width.
Require both addresses to be available at entry, both bases invariant
and the index modified in the loop. Exclude divisions, indirect reads
and a first read into a vector register. Prefer the smallest eligible
scale, breaking ties in program order. Resume the ordinary search at
the start of the block for the second distinct expression.

The stride check follows 32- and
64-bit register MOV copies to their block-entry values, including zero
extension. It also follows INC, DEC, ADD and SUB by a constant at these
widths and a 64-bit LEA adding a displacement to its own base. The
proxy drops constant offsets, so a wrap after a 32-bit
operation can distort the distance. A 64-bit MOV from a fixed RSP slot
can contribute a constant placeholder if the block preserves RSP and
contains no explicit stack-relative store. This retains a moving index
without reading the slot. Aliased writes can escape the check.
Other definitions end tracking. Register samples exclude RSP, segment
overrides, short addresses and blocks containing meta instructions.

Each regular sample of this loop and its immediate successor must see
the same block. Keep one stream observation per thread. Require matching
PCs, lengths, read counts and operand descriptions within eight regular
sample intervals. Blocks with no eligible stream can intervene.
For each expression require that the first addresses of the pairs are
at least 32 KiB apart and both steps exceed 32 bytes in the same
direction. In a block with no counted reads the steps must be equal.
All distances use the shorter arc on the 64-bit address ring.

Separately, a single write stream can record the most recent range
traversed. Require no reads, divisions or indirect reads, and an initial
store with one source, one destination and zero displacement through
entry registers. Accept general-purpose MOV stores and the following
ordinary MOV forms with legacy or VEX encoding where available
(`D`, `Q`, `SS`, `SD`, `UPS`, `UPD`, `APS`, `APD`, `DQA` or `DQU`).
Exclude masked and non-temporal stores. A tag in the unused
second stream indicates that this address is available. Require
consecutive regular samples with the same descriptor and the same
signed step of 1 to 256 bytes at both ends. The elapsed instruction
count must be a positive multiple of the block length. Require the
displacement without wrap to equal the signed step times this quotient,
even for a span shorter than 32 KiB.

Use this evidence in two ways.

* Only steps above 32 bytes can warm a later computed comparison.
  If either endpoint lies in the previous unexpired range, take
  the union and keep the original timestamp unless the new interval
  covers the whole range. Otherwise record a new range with the
  current timestamp. Include both endpoints and expire after 4,096
  regular samples or on a sample reset. The ordinary stride charge
  still requires 32 KiB.
* For store allocation, keep a separate span for the lifetime of
  this thread in this image. Treat each verified displacement as
  a half-open interval, lower endpoint first. Count only its bytes
  outside the span of all previous intervals. Extend that span to
  include both endpoints, even across a gap. Neither the gap nor a
  later pass inside it contributes. Resets cancel pending observations
  and retain this span. A fork starts with fresh state.

The store estimate gives more weight to the first 2 MiB, a proxy for
the fragments at large-page boundaries. For each interval split the new
distance into `a` bytes within the first 2 MiB of cumulative new distance
and `b` bytes beyond. Advance the boundary by bytes before rounding or
capping. Accumulate `min(2048, a // 128 + b // 512)` as a floor in
quarter-instruction units. This models two nominal cycles per byte
followed by half a cycle per byte at a 4,096-instruction cadence.
Both rates are fixed. The sampler cannot tell whether an allocation
faulted, used large pages or reused a previous mapping.

At each exec checkpoint and thread completion, allow for work already
counted on this thread. Compute `paid = pressure_x128 // 32 +
16 * (addresses + regions + write_evictions)`. Raise `load_delay_x4`
to `floor - paid` only if greater, then aggregate threads. A failed exec
keeps the amount already recorded. Repeating the settlement without
more work cannot increase it. Only the aggregate delay is exported.

For each qualifying step, let `s` be the byte distance clamped to
`[32, 4096]`. Sum `16 * (min(s, 128) - 32) + (s - 32) // 2` over
the expressions to get `t`. For each contributing expression with a
step over 32 bytes, look up the 4 KiB page of the second regular
sample in a separate table for that expression position. Use the region
insertion rule below with 256 four-way sets per position indexed by
the low eight tag bits. Process
both expressions in order, independently of `addresses` and `regions`.
If either page is inserted, raise that sample's contribution to 2,048.
Otherwise add `(t + n//2) // n` to its initial contribution, keeping
the total at most 2,048. This
proxy ignores steps up to half a 64-byte line, rises more slowly past
two lines and saturates at a page. A large step can still be contiguous
in an unrolled loop. Neither the step nor the separation of samples
measures cache occupancy or latency.

A dense second stream can also miss a page while the ordinary read
revisits a hot page. Use the same immediate successor to measure a
nonzero step up to 32 bytes. Require the streams to start on different
pages and the sampled read to hit a previously read page, at an
address different from the second stream. If the read represents the
first stream, the magnitude of the second step must exceed the first.
A new page in the second position's stride table adds 256 units to
`pressure_x128`, within the same per-sample cap. It does not add an
address or region sample. This check needs only one pair of visits.

Two forms of dense output use the ordinary region table in place
of the secondary stride check.

* In a direct conditional self-loop shorter than 64 instructions,
  require two moving expressions, one store, no division and no
  indirect read. Either copy a scalar from a MOV load through the
  unchanged register to a MOV store, or read two fields before the
  MOV store. The latter reads must share one entry expression and
  span at most 32 bytes. Allow immediate increments and decrements
  of the output pointer. Require equal signed steps of magnitude
  1 to 32 bytes in both expressions at the immediate self-edge.
* For a conditional that targets a different block, require exactly
  two MOV loads before one MOV store, all of equal width (1, 2, 4 or
  8 bytes). Exactly one load must use the store expression displaced
  by one element in either direction. Use the other load for the
  ordinary observation. Require all three address expressions to be
  available at entry and no division, indirect read or excess. Treat
  the block as two ordinary reads for branch history.

In either case skip the extra check if the pages coincide. Otherwise
touch the output page as a read, including promotion of a pending
write-only tag. On insertion or promotion add 256 to `pressure_x128`
within the cap. Update the tag even at the cap. This does not increment
`addresses` or `regions`. Later reads of that page still count as
addresses and use the updated table.

Some conditional blocks first make an address available at the
immediate successor. In a block with at most 255 instructions, no
stream, no emulation region and no SIMD update or load-chain tag, the
client checks the following patterns.

* A CMP or TEST immediately before a branch that reads its flags is
  the block's only counted memory read. Its address was unavailable
  at entry. With a DIV or IDIV, no entry address and no excess, allow
  other reads. Under these conditions also accept a load by a 32-bit
  or 64-bit MOV immediately before the comparison when it uses the
  loaded register at the same width. Exclude a load that overwrites
  its own address.
* The last indirect read described below has a matching write in this
  block, at or after the read, with the same address expression and
  operand width. None of its address registers can change from the
  read through the end of the block.
* A read-modify-write instruction is the only read and the only
  write. Use the same operand and register checks when the address
  cannot be recovered from entry registers, there is no division
  and the block has no positive excess.

Exclude stack addresses and branches with register outputs. Use the
saved base plus scaled index at the immediate successor, without the
displacement. Keep 32 private slots indexed by bits 2 through 6 of
the source PC. A different PC replaces the slot. On two consecutive
changes of at least 32 KiB at the same PC, add
`(128 * 64 + n//2) // n` to the last regular sample's contribution,
up to the same total cap of 2,048. This approximates 16 cycles on
the four-wide scale. A smaller change breaks the run. This history
is separate from `addresses` and `regions`. Replay, signal transfer
or accounting relocation cancels pending checks and breaks both the
stream and successor-address histories.

For the comparisons and matching writes above in a block with a
division, no entry address and no excess, replace the fixed 16-cycle
charge with a distance-dependent one. Require the same two successive
moves of at least 32 KiB. Let `d` be the number of DIV and IDIV
instructions capped at three. Below 512 KiB for the latest move,
charge no extra pressure. Otherwise use `10*d + m` cycles, where
`m` is 16 at 512 KiB, 32 at 1 MiB and 64 at 4 MiB, taking the
highest threshold reached. Convert to pressure with
`(512 * cycles + n//2) // n` and keep the total cap of 2,048.
This assumes that the arithmetic and distant access can serialize.
It does not establish that the quotient or remainder was part of the
address. The divide count, excess and region history keep their
ordinary definitions.

The same history can detect repeated lookups in a small table. The
block must have an entry address, at least two counted reads, zero
excess, and an indirect read with its address registers still intact
at the branch. No memory write may occur from that last indirect read
through the branch. Apply the same operand and branch restrictions as
for a matching write. Compute the initial pressure with `r-1` reads.
For a lookup keyed by a direct read, use `r-2` if the last 16 sampled
transitions at this branch all kept the same successor. Losing the
branch slot or changing successor resets this run. Defer the
difference from the independently rounded full amount.
Charge the difference at the successor unless two successive moves at
that PC were each **less than** 32 KiB. No calculation changes the
count of indirect reads or the region history. Two nearby observations
do not establish cache residency.

For a conditional block with at least two reads and no excess, stream
or special observation, identify an indirect read using a scaled
loaded index. A nontrivial constant left shift, a scaled index in a
LEA or an indexed read with scale greater than one can establish the
scaling. Follow full-width MOV and LEA copies. Use the first direct
read as a proxy for movement, since the lookup may overwrite its
own address registers. From the fourth consecutive move of at least
32 KiB at the same qualifying PC, add `(128 * 64 + n//2) // n`, up to
the pressure cap. A closer move or a different qualifying PC resets
this run. The quotient and scaled-read histories are thread-private
and clear on the same interruptions as the stream history.

For short blocks without a recorded stream or load chain the client also
checks for a possible dependency between SIMD updates. A direct read
into a vector register must feed a store to the same address with
the same width. The address registers must survive until the store.
Skip emulation, prefetches and multiple-source stores. Track the low
128 bits and the upper part separately. A legacy SSE write preserves
the upper part and a VEX or EVEX write to XMM clears it. VZEROUPPER
and VZEROALL affect only registers 0–15. Propagate copies without
adding depth and recognize constant results as above. Let `d` be the
number of dependent multi-input operations after the first, capped at
two. Use zero for a dividing block. Register tracking cannot resolve
arbitrary lane permutations.

Keep the PC, description and displacement-free address. A new site,
a gap of more than eight regular samples, replay or signal delivery
breaks this history. On one in sixteen phases of a conditional update
without division, compare with the next visit, allowing one other
conditional of fewer than twelve instructions with at most one read
and no division between them. A different update, failed check or
new sample during the probe cancels the adjacent evidence. Count
consecutive adjacent matches. Separately, track the most recent two
distinct words, including adjacent visits. A third restarts the
two-word interval. Count regular transitions, including the one
starting a new interval.

After observing an adjacent move, three regular visits in a row to
one word prompt an immediate adjacent check. Skip this extra check
if twenty adjacent checks matched or the two-word interval has
reached twenty transitions. An adjacent match confirms the return
to a stationary word on the next equal sample. Twenty consecutive
equal regular transitions also suffice. Movement breaks that run.

* Before observing a move or twenty adjacent matches, require
  distance at most 64 bytes. Use `q = 40 + 4*d`, or
  `q = 56 + 4*d - 2*r` for an exact match with fewer than eight reads.
* With twenty adjacent matches or a confirmed stationary word, use
  `q = 56 + 4*d - 2*r` even when regular samples are far apart.
* Otherwise after a move, use `q = 28 + 2*d - 2*r` if the two-word
  interval covers at least twenty transitions. For a broader sweep
  retain just the ordinary issue and read costs.

Add `(128 * max(0, q - n - e) + n//2) // n` for a qualifying update
and cap total pressure at 2,048. These checks cannot establish that
a particular store actually delayed a later read.

For a conditional branch to an earlier block, a sampled block with zero
counted reads and no eligible read address may describe its first eligible
store. Use the same restrictions on register components and earlier
definitions as for reads. Exclude emulation regions. Check the 4 KiB page
of the register sum in a third table with 256 four-way sets. The store
does not increment `addresses` or `regions`. If both the current and the
previous eligible store sample inserted a page, their block PCs agree
and at most eight regular sampling intervals elapsed, raise the current
contribution to 2,048. A hit, a signal or a code replay breaks the pair.
This proxy cannot distinguish first-touch stores from recurring eviction.

Eligible blocks describe static instructions at
entry, including those sampled for locality. A replay or signal can
prevent a suffix from executing and cancels any pending successor check.
Successors are compared only across samples in the same thread. An
intervening entry can evict the pair from its 512-slot table. Bits
1 through 9 of the PC select the slot, separating conditional jumps
that start two bytes apart. An indirect
read can use an earlier read's GPR result directly, through 32- or 64-bit
register MOV copies or through a LEA with a supported base or index.
Other register-only writes end this within-block check. A prefetch does
not count as an indirect read. Implicit pointer updates by stack and
string instructions do not carry the loaded value.

For `addresses` and `regions` take the first eligible near read with
unchanged 64-bit base and/or index registers, subject to the preference
for a packed extending read in the stride check. A prefetch can supply this
address only in a block with no counted read. A load chain uses only its
first chain address. A stack base disables region sampling for that
chain and leaves the distance test intact.

For a conditional with no division or self edge, a first read can
use entry registers recovered through MOV copies. A single read
through full-width copies can supply the ordinary address. If no
other address, special read tag or positive excess was recorded,
retain that first read even with additional loads. In this fallback
the index can also pass through a 32-bit MOV or MOVSXD. Use the
extension from the last narrowing copy before scaling, even if the
source is overwritten later. Keep the base full-width. Reject partial
writes, arithmetic, stack sources and emulation. A later directly
observable read takes priority. A narrowed index supplies a region
only. Keep the ordinary path, signed branch target and guard checks
and exclude the narrow index from one-trip chain continuations.
For two recovered CMP addresses or two MOV reads with an adjacent
output, either full-width expression can match the pointer of a
pending chain.

A **single read through a base register** can expose waits across
distant pages. Require an ordinary conditional with one plain read,
no index, division, indirect read or excess. The immediate successor
must differ from the original PC and the base value must be unchanged
there. Keep 64 sites indexed by PC bits 1 through 6. At the same site,
compare observations at most 256 regular samples apart. Two successive
moves of at least 512 KiB in opposite directions can add a delay on
a new page in the ordinary region table. Use 64 nominal cycles, or
128 when the latest move reaches 4 MiB. A shorter move or a stale
sample breaks the direction test. A self-edge or changed base clears
the site. Replay, relocation or a signal transfer clears this history.

When a direct self-loop has at least one counted read and no entry
address, the first
moving expression above can supply the address. Its immediate successor
must confirm the same loop and a step of 1 to 64 bytes in either
direction. Use the earlier address once, including for an address through
a register copy. This check requires just one pair. Larger
steps have the separate pressure test above.

RSP and segment overrides are excluded. The client adds the
base and scaled index modulo 2⁶⁴, ignores the fixed displacement, and
divides by 4,096. The tag is that region number plus one. Each of the
1,024 sets, indexed by the low ten tag bits, keeps its four most recently
used tags. Hits promote a tag. An ordinary read inserting a new tag increments `regions`
once, including when the set is empty. The separate dense output
checks above pay for insertion through pressure instead.

A loop with no reads or existing address observation can also enter
one tag for the first write stream if the next iteration confirms
a step of 1 to 32 bytes. A write-only tag leaves both read counters
unchanged. The first read promotes it to a read tag and counts the
region. A write to an existing read tag preserves that status. Replacing
a write-only tag increments `write_evictions` once. A pending tag at
thread exit costs nothing. This prevents a page initialization and its
first read from each adding the full replacement cost while the page
remains in the table. The client reads no application
data and reports no addresses. Mapping, alignment and thread scheduling
can affect the counts. Neither table models actual hardware misses.
Activity is a terminal diagnostic and never enters live work.

### REP locality

The ordinary counter with raw TLS and requested REP bytes also advertises
`rep_locality_version` 1. This requires activity, the version 1 REP
breakdown and enabled REP bytes throughout the tree. A terminal record
then includes all four unsigned 64-bit fields
`rep_locality_movs_wide_bytes`, `rep_locality_movs_stream_bytes`,
`rep_locality_stos_wide_bytes` and `rep_locality_stos_stream_bytes`.
Collect them as `rep_locality` with `version` 1 and the prefix removed.
Each operation must satisfy `stream_bytes ≤ wide_bytes ≤ requested bytes`
in each segment and in checked process and tree sums. Older records can
omit this capability and its fields together.

The existing REP callback reads the starting destination and, for MOVS,
source registers with the instruction's address width. Keep separate
histories per operation and thread. Ignore empty requests and restarts
already charged. For each threshold (1 MiB and 16 MiB), track the minimum
and maximum start of each operand since the last crossing. If the current
request size plus either operand's spread exceeds the threshold, restart
both ranges at the current starts. Count the next threshold's worth of
requested bytes, starting with this operation. Count a single request
larger than the threshold in full. A new crossing restarts the allowance.
Charge the 16 MiB count to `stream_bytes` and the larger of the two
counts for this request to `wide_bytes`.

These are motion indicators. Distant short transfers can qualify, and
repeated access to the same region can follow a crossing. Neither count
certifies a cache miss or an actual transfer of the requested length.
There are no per-byte callbacks, addresses in the report or new live
clock fields.

### CPU feature violations

An executed forbidden instruction produces `cpu_feature_violation` with
`feature: "avx"` or `"simd"` in its live image, with the normal next sequence
number, before process exit 126. The feature must belong to the announced
policy. This event makes the whole measurement unavailable, without any partial
counter totals, and returns `reason: "disallowed CPU feature: avx"` (or `simd`).
No final `end` is required after this event. Exit code 126 by itself is not a
violation. These events and policy metadata remain application-mutable.

`spawn` is written by the parent only after successful process creation. Fields
are `child_pid`, Linux x86-64 `syscall` number (clone 56, fork 57, vfork 58, clone3
435), and boolean `supported`. Unsupported edges invalidate the total. Failed
creation makes no edge. A child can run/write before its parent's post-syscall
callback, so graph validation must not depend on cross-file write ordering.

`exec_attempt` contains a cumulative checkpoint of the old image's counters.
A successful exec has no old-image process-exit callback: its next event is a
new segment's `start` with sequence 1. The collector then selects the checkpoint
as that old image's terminal value. A multithreaded exec checkpoint is invalid
because other live thread work is not safely snapshotted.

`exec_failed` contains `syscall` (59 or 322) and negative `result`. It cancels the
pending checkpoint. Later cumulative work includes that attempted exec already;
therefore the collector discards the checkpoint and eventually uses `end`.

`end` contains the final cumulative counters, thread completion and application
exit metadata. No event or new start may follow a final end for the same PID.
`detached`, missing final images, dangling exec attempts, missing child records
and forced termination make the entire tree unavailable.

## Terminal/checkpoint fields

Unsigned counters: `instructions`, `rep_bytes`, `rep_entries`,
`unsupported_rep_entries`, `signals_observed`, `threads_started`,
`threads_finished`. A complete selected terminal has positive instruction work,
positive equal thread counts, `threads_complete: true`, `accounting_error: false`
and `valid: true`. REP fields must be zero if REP mode is false.

`quality` is `uninterrupted` for zero observed signals, otherwise
`signals_observed`. The latter preserves a complete **BB-entry** work metric,
not exact retired instructions. `app_exit_seen` must be true for an end;
`app_exit_code` is an integer from 0 through 255. Nonzero exit codes do not discard
completed work. Exec checkpoints do not require an application exit event.

For advertised breakdown version 1, a selected `end` or successful
`exec_attempt` checkpoint also requires these four scalar fields:

```json
{
  "rep_movs_bytes": 65,
  "rep_stos_bytes": 66,
  "rep_movs_entries": 3,
  "rep_stos_entries": 3
}
```

Each counter is an unsigned 64-bit integer. MOVS and STOS bytes must sum exactly
to `rep_bytes`, and their entry counts to `rep_entries`, without overflow.
Nonzero bytes of either kind require a nonzero entry count of that kind. A
zero-RCX instruction contributes one entry and zero bytes. Disabled REP
telemetry emits explicit zeros for all four counters. Unsupported REP operations
remain in `unsupported_rep_entries` and do not enter either supported bucket.

`rep_movs_bytes` is requested copy length, not source reads plus destination writes;
`rep_stos_bytes` is requested fill length. Element widths 1/2/4/8, direction and
RCX/ECX addressing use the same existing byte-demand semantics. These counters
do not assert completed transfers, cache misses, memory bandwidth or elapsed
time. Internal code replay retains each original request once in its original
operation bucket, including partially completed REP retries.

Present raw counters always receive strict unsigned integer type checks.
Capability, required presence and arithmetic checks apply to selected terminal
values. A failed exec checkpoint is discarded as before; its provisional
counters do not enter the final total. Legacy selected terminals omit all four
fields. Raw events retain their scalar-only format and schema/client version 1:
older collectors can still compute
the unchanged combined totals, but cannot claim operation-level telemetry.

## Aggregate

Verify every nonroot process has exactly one successful spawn edge whose parent
PID and parent image match its first start. No missing/unannounced child, duplicate
edge, disconnected cycle, mixed mode, duplicate image or incomplete process is
allowed. Every process must be reachable from the root. Then add each selected
image's terminal counters exactly once, checking unsigned overflow at each sum.

A successful result has `schema: 1`, `authority: "diagnostic_only"`,
`metric: "bb_entry_app_instructions"`, `scope: "process_tree_user_code"`,
`valid: true`, `complete: true`, `root_pid`, `process_count`, `image_count`,
`rep_bytes_enabled`, `quality`, and the five counter totals. `processes` and
`segments` preserve the selected components for auditing. No CPU-ms conversion
is performed. Failure returns `valid: false`, `complete: false` and a bounded
reason; it must not expose partial totals as a valid measurement.

When the complete tree advertises the extension, `rep_breakdown` is also emitted
on the aggregate, every process and every selected image segment. All four
counters are checked and summed at each level. Legacy aggregates omit the object
at every level; failed aggregates expose none of it. `isolate` independently
checks these partitions and component sums before retaining an inner report.
Likewise, a tree advertising the latency bound emits
`"latency_bound": {"version": 1, "cycles_x16": N}` on the aggregate, every
process and every selected image segment, summed at each level; `isolate`
checks its presence and shape against the request.
The aggregate's object is a closed, versioned structure, for example:

```json
"rep_breakdown": {
  "version": 1,
  "movs_bytes": 65,
  "stos_bytes": 66,
  "movs_entries": 3,
  "stos_entries": 3
}
```

## Result contract and consumers

The collector, `run` envelope and `isolate` envelope all emit
`integrity_verified: false` and this locally constructed `measurement_contract`:

```json
{
  "version": 1,
  "backend": "dynamorio",
  "counter_integrity": "application_mutable",
  "trusted_verdict_eligible": false,
  "instruction_semantics": "basic_block_entry",
  "simd_weighting": "one_per_instruction",
  "cpu_time_conversion": null
}
```

These are additive schema-1 result fields; the raw lifecycle event format is
unchanged. They describe semantics, not an attestation. A target can forge a
structurally complete stream. `valid` and `complete` only report structural and
lifecycle consistency; they never imply tamper resistance, exact retired
instructions or an eligible trusted verdict. Successful containment also leaves
the contract unchanged, and so does `--protect-meter`: a protected run keeps
this contract, `authority: diagnostic_only` and `trusted_verdict_eligible:
false`. Its receipt fields (`meter_protection_version` in raw start records,
`meter_protection` in the collected measurement and, after validation, at the
top level with `security.counter_integrity`) and their scope are listed in
[SECURITY.md](../SECURITY.md#optional-in-process-meter-isolation). Unknown or absent contracts must not acquire trust by
default. A caller must not derive TLE, billing or a security decision from these
counts even when all validation fields indicate success. Signal interruption can
charge the unexecuted tail of an entered basic block. SIMD width and active lanes
do not multiply its instruction charge; CPU milliseconds have no defined
conversion.

The prepared runtime distinguishes internal code-modification re-entry from an
application signal. A fault retry rolls back the charged but unexecuted suffix
of the old block, then charges the new entry; a completed sandbox write retains
that write and rolls back only its tail. A sandbox check before client entry has
no charge to undo. Partially completed REP MOVS/STOS retain their original
requested byte demand and entry once across internal retries. These corrections
fix duplicated instrumentation, not general signal-interruption overestimation.
An unknown/mismatched checkpoint, interrupted pending retry or arithmetic error
sets sticky accounting invalidity. Thread completion, exec checkpoints and
shared-address-space vfork child records all preserve that invalidity. Raw schema
and the diagnostic-only contract remain unchanged.

Every aggregate also emits `rep_telemetry_status`, calculated from validated
counters rather than target-supplied labels:

| Value | Meaning |
| --- | --- |
| `disabled` | REP mode is off and all three REP counters are zero. |
| `movs_stos_only` | REP mode is on and no unsupported REP entries were observed; coverage is limited to requested MOVS/STOS bytes. |
| `partial` | REP mode is on and `unsupported_rep_entries` is positive. Instruction accounting can still be complete. |
| `unavailable` | The measurement failed validation or execution; no counter totals are exposed. |

`movs_stos_only` does not certify all REP forms or successful completion of each
requested transfer. A partial result retains its unsupported-entry total, and
`isolate` accepts it only when all component sums and its explicit coverage label
agree. A missing status in an older schema-1 report means unspecified coverage;
it must not be interpreted as complete coverage. Execution status, instruction
validity, REP coverage and counter integrity are separate decisions.

## Operation-breakdown qualification

`tests/smoke.py` checks MOVS/STOS widths and zero-count entries individually.
`tests/rep_breakdown.py` exercises a fixed mixed workload through ordinary
execution, fork, vfork, thread completion, exec and failed exec. Native and
engine-only controls validate memory/output; release/debug counter modes and
the supervisor validate exact per-image, per-process and total operation demand.
The known debug-core CPU-cache-size notice remains visible in stderr and is
classified separately from unexpected diagnostics. The fixed successful-exec
fixture may emit that exact notice twice, once for each engine/image startup;
this exception applies only to its direct debug controls. Other repeated notices,
extra messages, release/native diagnostics and incorrect output or REP counts
still fail. The single-image JIT suite retains its one-notice policy.
The separate code-replay suite checks preserved MOVS/STOS attribution across
partial forward/backward copies, fills and repeated code replacement.

Shared protocol vectors, grammar fuzzing and Rust/Python differential mutation
tests cover the new optional capability and partition arithmetic. The new fields
are a prerequisite for models with different copy/fill coefficients. They do not
provide coefficients or qualify a time conversion; instruction-mix differences
such as branches and sorting remain separate model work.
