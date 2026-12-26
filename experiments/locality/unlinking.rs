// Sum gaps as a permutation removes points from a doubly linked line.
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
        "random" => false,
        "local" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=1048576).contains(&n) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, local, seed))
}

fn main() -> ExitCode {
    let Some((n, local, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let mut points: Vec<u32> = (1..=n as u32).collect();
    for chunk in points.chunks_mut(if local { 256 } else { n }) {
        for size in (2..=chunk.len()).rev() {
            state = state
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            let j = ((state >> 32) * size as u64) >> 32;
            chunk.swap(size - 1, j as usize);
        }
    }

    #[cfg(columns)]
    let (mut previous, mut next) = (vec![0u32; n + 2], vec![0u32; n + 2]);
    #[cfg(not(columns))]
    let mut records = vec![(0u32, 0u32); n + 2];
    for i in 1..=n {
        #[cfg(columns)]
        {
            previous[i] = i as u32 - 1;
            next[i] = i as u32 + 1;
        }
        #[cfg(not(columns))]
        {
            records[i] = (i as u32 - 1, i as u32 + 1);
        }
    }

    let mut total = 0u64;
    for point in points {
        let x = point as usize;
        #[cfg(columns)]
        let (left, right) = (previous[x], next[x]);
        #[cfg(not(columns))]
        let (left, right) = records[x];
        #[cfg(columns)]
        {
            next[left as usize] = right;
            previous[right as usize] = left;
        }
        #[cfg(not(columns))]
        {
            records[left as usize].1 = right;
            records[right as usize].0 = left;
        }
        total += u64::from(right - left);
    }
    println!("{total}");
    ExitCode::SUCCESS
}
