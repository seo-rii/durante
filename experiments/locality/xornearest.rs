// Find the minimum XOR with any dictionary key for each query.
use std::io::{self, Read};
use std::process::ExitCode;

#[cfg(not(sweep))]
fn build(bits: u32, keys: impl Iterator<Item = u32>) -> Vec<[u32; 2]> {
    // Zero denotes a missing child. The root has no incoming edges.
    let mut trie = Vec::with_capacity(2usize << bits);
    trie.push([0, 0]);
    for key in keys {
        let mut node = 0usize;
        for shift in (0..bits).rev() {
            let bit = ((key >> shift) & 1) as usize;
            if trie[node][bit] == 0 {
                trie[node][bit] = trie.len() as u32;
                trie.push([0, 0]);
            }
            node = trie[node][bit] as usize;
        }
    }
    trie
}

#[cfg(not(sweep))]
fn minimum(trie: &[[u32; 2]], bits: u32, query: u32) -> u32 {
    let mut node = 0usize;
    let mut distance = 0;
    for shift in (0..bits).rev() {
        let bit = ((query >> shift) & 1) as usize;
        let children = trie[node];
        if children[bit] != 0 {
            node = children[bit] as usize;
        } else {
            distance |= 1 << shift;
            node = children[bit ^ 1] as usize;
        }
    }
    distance
}

#[cfg(sweep)]
fn build(bits: u32, keys: impl Iterator<Item = u32>) -> Vec<u32> {
    let mut costs = vec![1u32 << bits; 1usize << bits];
    for key in keys {
        costs[key as usize] = 0;
    }
    // At each step, allow one more bit to differ from the dictionary key.
    for bit in 0..bits {
        let step = 1usize << bit;
        for block in costs.chunks_exact_mut(2 * step) {
            let (low, high) = block.split_at_mut(step);
            for (a, b) in low.iter_mut().zip(high) {
                let (x, y) = (*a, *b);
                *a = x.min(y + step as u32);
                *b = y.min(x + step as u32);
            }
        }
    }
    costs
}

fn parameters() -> Option<(u32, u32, u32, u32)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input.split_ascii_whitespace();
    let mut number = || {
        let s = fields.next()?;
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        s.parse::<u32>().ok()
    };
    let (bits, count, varying, seed) = (number()?, number()?, number()?, number()?);
    if !(2..=19).contains(&bits)
        || !(1..=65536).contains(&count)
        || varying > bits
        || seed == 0
        || fields.next().is_some()
    {
        return None;
    }
    Some((bits, count, varying, seed))
}

fn main() -> ExitCode {
    let Some((bits, count, varying, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let mut next = || {
        state ^= state << 13;
        state ^= state >> 17;
        state ^= state << 5;
        state
    };
    let key_mask = (1u32 << bits) - 1;
    let keys = (0..(1u32 << (bits - 1))).map(|_| next() & key_mask);
    let table = build(bits, keys);
    let query_mask = (1u32 << varying) - 1;
    let mut sum = 0u64;
    let mut matches = 0u32;
    for i in 1..=count {
        let query = next() & query_mask;
        #[cfg(not(sweep))]
        let distance = minimum(&table, bits, query);
        #[cfg(sweep)]
        let distance = table[query as usize];
        sum += u64::from(i) * u64::from(distance);
        matches += u32::from(distance == 0);
    }
    println!("{sum} {matches}");
    ExitCode::SUCCESS
}
