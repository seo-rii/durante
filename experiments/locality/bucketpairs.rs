// Count pairs of requests whose keys land in the same bucket.
use std::io::{self, Read};
use std::process::ExitCode;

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
        "global" => false,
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
    let bucket_count = (n / 8).max(1);
    let width = if local { 1024 } else { n };
    let mut buckets = vec![0u32; n];
    let mut requests = vec![0u32; n];
    for bucket in &mut buckets {
        *bucket = draw(&mut state, bucket_count);
    }
    for (block, keys) in requests.chunks_mut(width).enumerate() {
        let first = (block * width) as u32;
        let len = keys.len();
        for key in keys {
            *key = first + draw(&mut state, len);
        }
    }

    let mut histogram = vec![0u32; bucket_count];
    #[cfg(aggregated)]
    {
        let mut frequency = vec![0u32; n];
        for key in requests {
            frequency[key as usize] += 1;
        }
        for (bucket, count) in buckets.into_iter().zip(frequency) {
            histogram[bucket as usize] += count;
        }
    }
    #[cfg(not(aggregated))]
    for key in requests {
        histogram[buckets[key as usize] as usize] += 1;
    }
    let mut total = 0u64;
    for hits in histogram {
        let hits = u64::from(hits);
        if hits > 1 {
            total += hits * (hits - 1) / 2;
        }
    }
    println!("{total}");
    ExitCode::SUCCESS
}
