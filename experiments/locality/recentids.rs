// Sum the numbers of successful membership queries over batches of requests.
use std::io::{self, Read};
use std::process::ExitCode;

const BATCH: usize = 4096;
const QUERIES: usize = 64;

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
    let local = match fields.next()? {
        "uniform" => false,
        "local" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=2097152).contains(&n) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, local, seed))
}

fn draw(state: &mut u64, bound: usize) -> u32 {
    *state = state
        .wrapping_mul(6364136223846793005)
        .wrapping_add(1442695040888963407);
    (((*state >> 32) * bound as u64) >> 32) as u32
}

fn main() -> ExitCode {
    let Some((n, local, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let identities = (n / 4).max(1);
    let mut ids = vec![0u32; n];
    let mut requests = vec![0u32; n];
    for id in &mut ids {
        *id = draw(&mut state, identities);
    }
    for (b, chunk) in requests.chunks_mut(BATCH).enumerate() {
        let (offset, bound) = if local {
            (b * BATCH, chunk.len())
        } else {
            (0, n)
        };
        for key in chunk {
            *key = offset as u32 + draw(&mut state, bound);
        }
    }

    #[cfg(mapped)]
    for key in &mut requests {
        *key = ids[*key as usize];
    }
    let mut last = vec![0u32; identities];
    let mut serial = 0u64;
    let mut total = 0u64;
    for begin in (0..n).step_by(BATCH) {
        let end = (begin + BATCH).min(n);
        for i in begin..end {
            #[cfg(mapped)]
            let id = requests[i];
            #[cfg(not(mapped))]
            let id = ids[requests[i] as usize];
            last[id as usize] = i as u32 + 1;
        }
        for _ in 0..QUERIES {
            let target = draw(&mut state, identities);
            let start = draw(&mut state, end);
            serial += 1;
            if last[target as usize] > start {
                total += serial;
            }
        }
    }
    println!("{total}");
    ExitCode::SUCCESS
}
