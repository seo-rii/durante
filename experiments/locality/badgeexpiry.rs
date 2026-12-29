// Check each issuing office on demand or precompute expiry times by badge.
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

fn requests(state: &mut u64, n: usize, width: usize) -> Vec<u32> {
    let mut badges = vec![0u32; n];
    for (block, items) in badges.chunks_mut(width).enumerate() {
        let first = block * width;
        let length = items.len();
        for badge in items {
            *badge = first as u32 + draw(state, length);
        }
    }
    badges
}

fn main() -> ExitCode {
    let Some((n, local, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let offices = n.div_ceil(7);
    let mut expiry = vec![0u32; offices];
    let mut badges = vec![0u32; n];
    for time in &mut expiry {
        *time = draw(&mut state, n + 1);
    }
    for office in &mut badges {
        *office = draw(&mut state, offices);
    }
    let entries = requests(&mut state, n, if local { 768 } else { n });

    #[cfg(mapped)]
    for office in &mut badges {
        *office = expiry[*office as usize];
    }
    #[cfg(mapped)]
    let expires = |badge: u32| badges[badge as usize];
    #[cfg(not(mapped))]
    let expires = |badge: u32| expiry[badges[badge as usize] as usize];

    let mut denied = 0u32;
    for (i, &badge) in entries.iter().enumerate() {
        denied += u32::from(i as u32 >= expires(badge));
    }
    println!("{denied}");
    ExitCode::SUCCESS
}
