// Sum shortest-path costs from vertex zero on a weighted ring with jumps.
#[cfg(not(dial))]
use std::cmp::Reverse;
#[cfg(not(dial))]
use std::collections::BinaryHeap;
use std::io::{self, Read};

const MAX_TOLL: u32 = 32;

fn main() -> Result<(), &'static str> {
    let mut input = String::new();
    io::stdin()
        .read_to_string(&mut input)
        .map_err(|_| "stdin")?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        let s = fields.next().ok_or("missing number")?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return Err("invalid number");
        }
        s.parse::<u32>().map_err(|_| "invalid number")
    };
    let (n, span, mut state) = (number()?, number()?, number()?);
    if !(3..=65536).contains(&n) || !(1..=n - 2).contains(&span) || fields.next().is_some() {
        return Err("invalid parameters");
    }

    let mut draw = |width: u32| {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        ((u64::from(state) * u64::from(width)) >> 32) as u32
    };
    let mut roads = vec![[(0, 0); 4]; n as usize];
    for u in 0..n {
        let outgoing = &mut roads[u as usize];
        outgoing[0] = ((u + 1) % n, draw(MAX_TOLL) + 1);
        for arc in &mut outgoing[1..] {
            let v = (u + 2 + draw(span)) % n;
            *arc = (v, draw(MAX_TOLL) + 1);
        }
    }

    #[cfg(dial)]
    let (mut buckets, mut cursor) = {
        // Costs in the queue differ by at most MAX_TOLL.
        let mut buckets = vec![Vec::new(); MAX_TOLL as usize + 1];
        buckets[0].push(0u32);
        (buckets, 0u32)
    };
    #[cfg(not(dial))]
    let mut heap = BinaryHeap::from([Reverse((0u32, 0u32))]);
    let mut distance = vec![n * MAX_TOLL; n as usize];
    distance[0] = 0;
    let mut total = 0u64;
    let mut left = n;
    // Successor arcs guarantee all n vertices can be settled.
    while left > 0 {
        #[cfg(dial)]
        let (cost, u) = loop {
            if let Some(u) = buckets[(cursor % (MAX_TOLL + 1)) as usize].pop() {
                break (cursor, u);
            }
            cursor += 1;
        };
        #[cfg(not(dial))]
        let Reverse((cost, u)) = heap.pop().unwrap();
        if cost != distance[u as usize] {
            continue;
        }
        left -= 1;
        total += u64::from(cost);
        for &(v, toll) in &roads[u as usize] {
            if cost + toll < distance[v as usize] {
                distance[v as usize] = cost + toll;
                #[cfg(dial)]
                buckets[((cost + toll) % (MAX_TOLL + 1)) as usize].push(v);
                #[cfg(not(dial))]
                heap.push(Reverse((cost + toll, v)));
            }
        }
    }
    println!("{total}");
    Ok(())
}
