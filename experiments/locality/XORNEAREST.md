# Minimum XOR distance to a dictionary

## Fixed before measurement

This problem was written after the [signed-link client](https://github.com/seo-rii/durante/commit/634fbb7a2f923044dd4bbf1835f2a34d3e96132f)
and the [local command](https://github.com/seo-rii/durante/commit/ca46c1276bb4f8fbba4568bedd817aca35ef6929)
were fixed. Keep the same runtime, prices, clock and limits for both
methods and both languages. Count every registered input, including
ones where the newer estimate is further from native.

Draw a dictionary of 2^(b−1) keys with replacement from b-bit
integers. For each of 65,536 queries, find the smallest XOR distance
to a dictionary key. The output is the sum of the distances weighted
by one-based query index and the number of exact matches. A binary
trie chooses the highest matching bit first. The other solver starts
with zero at the keys and propagates distances across pairs of array
entries that differ by one bit, from low bits to high bits.

The [C++](xornearest.cpp) and [Rust](xornearest.rs) implementations
both use xorshift32 with seed 608135816 and shifts 13, 17 and 5.
Use the low b bits for keys. Continue the same stream for queries,
taking either six low bits or all b. Use widths 9, 15 and 19.
The [input registration](xornearest-inputs.json.gz) covers all
six inputs and four builds. The [request registration](xornearest-requests.json.gz)
pins all 24 worker packets and the eight limits per packet.

| Object | SHA-256 |
| --- | --- |
| Original bare client | `6539d71f957f70c923c213dda7d0c1fcbb6750ae28373ae4686f84a764dfd2a2` |
| Signed-link bare client | `28f54edc7eadbf589f755bee984491ac214ccefc0be38434c902747aea44962a` |
| Installed v15r1 client | `8287dcfe51e017fc442cf0bfcccdd0020500d9c40557726ece1102cd72f90ecf` |
| Frozen model | `a30d8beb9a8f1341ca3ba2a0b3a1e78fe8206c399dad13b79e717fdb246206bd` |
| Input plan | `5c1b7d9b7862984cdf2a98f62f43b988fd9edec2d55e8b083c1661adcdeb97c6` |
| Worker requests | `7515e1b23b4f78e8ec5d6fab04e2c27bf16ea7190b1d339f07c0209a043d57e7` |
| Bare input order | `9bd850eea43eebbd363e590055df4992f5b440f2814b69c2c9bf3dfdf6823878` |

Use the two installed CPU orders (0 and 2) and the same eight
powers of two from 2 to 256 ms as the prior transfer experiments.
The first native vote on each CPU is a baseline. Require the other
four votes to agree at that limit. Report both individual inputs
and the result of running all inputs of an executable. Use the mean
of the four later native times at 256 ms as the common time target.
Take the first estimate per CPU and keep the larger error factor.
Check all four predictions separately for stable changes.

On CPUs 1 and 2 compare the two bare clients in alternating order
with four native executions on either side. For that comparison use
the native median on the same CPU. Keep all raw measurements separate
from earlier results. No result from this problem selects a client,
price, clock or deadline. All predictions are diagnostic only.
