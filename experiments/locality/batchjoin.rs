// Sum the numbers of probes matching a category in their own batch.
use std::io::{self, Read};
use std::process::ExitCode;

const BATCH: usize = 8192;
const PROBES: usize = 256;

fn number(token: &str) -> Option<u64> {
    if !token.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    token.parse().ok()
}

fn parameters() -> Option<(usize, bool, u64)> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).ok()?;
    let mut fields = input
        .split([' ', '\t', '\n', '\r', '\x0b', '\x0c'])
        .filter(|s| !s.is_empty());
    let n = number(fields.next()?)?;
    let block = match fields.next()? {
        "uniform" => false,
        "block" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=2097152).contains(&n) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, block, seed))
}

fn draw(state: &mut u64, bound: usize) -> u32 {
    *state = state
        .wrapping_mul(6364136223846793005)
        .wrapping_add(1442695040888963407);
    (((*state >> 32) * bound as u64) >> 32) as u32
}

fn main() -> ExitCode {
    let Some((n, block, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let groups = (n / 3).max(1);
    let mut categories = vec![0u32; n];
    let mut keys = vec![0u32; n];
    for category in &mut categories {
        *category = draw(&mut state, groups);
    }
    for (b, events) in keys.chunks_mut(BATCH).enumerate() {
        let (offset, bound) = if block {
            (b * BATCH, events.len())
        } else {
            (0, n)
        };
        for key in events {
            *key = offset as u32 + draw(&mut state, bound);
        }
    }

    #[cfg(mapped)]
    for key in &mut keys {
        *key = categories[*key as usize];
    }
    let mut stamp = vec![0u32; groups];
    let mut total = 0u64;
    let mut serial = 0u64;
    for (b, events) in keys.chunks(BATCH).enumerate() {
        let current = b as u32 + 1;
        for &key in events {
            #[cfg(mapped)]
            let category = key;
            #[cfg(not(mapped))]
            let category = categories[key as usize];
            stamp[category as usize] = current;
        }
        for _ in 0..PROBES {
            serial += 1;
            if stamp[draw(&mut state, groups) as usize] == current {
                total += serial;
            }
        }
    }
    println!("{total}");
    ExitCode::SUCCESS
}
