// Sum the last event positions weighted by one-based owner IDs.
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
    let popular = match fields.next()? {
        "uniform" => false,
        "popular" => true,
        _ => return None,
    };
    let seed = number(fields.next()?)?;
    if !(1..=2097152).contains(&n) || fields.next().is_some() {
        return None;
    }
    Some((n as usize, popular, seed))
}

fn draw(state: &mut u64, bound: usize) -> u32 {
    *state = state
        .wrapping_mul(6364136223846793005)
        .wrapping_add(1442695040888963407);
    (((*state >> 32) * bound as u64) >> 32) as u32
}

fn main() -> ExitCode {
    let Some((n, popular, mut state)) = parameters() else {
        return ExitCode::FAILURE;
    };
    let owners = (n / 8).max(1);
    let narrow = (n / 256).max(1);
    let mut owner = vec![0u32; n];
    let mut events = vec![0u32; n];
    for id in &mut owner {
        *id = draw(&mut state, owners);
    }
    for (i, key) in events.iter_mut().enumerate() {
        let bound = if popular && (i + 1) % 16 != 0 {
            narrow
        } else {
            n
        };
        *key = draw(&mut state, bound);
    }

    let mut last = vec![0u32; owners];
    #[cfg(staged)]
    {
        let mut latest = vec![0u32; n];
        for i in 0..n {
            latest[events[i] as usize] = i as u32 + 1;
        }
        for key in 0..n {
            let position = &mut last[owner[key] as usize];
            *position = (*position).max(latest[key]);
        }
    }
    #[cfg(not(staged))]
    for i in 0..n {
        last[owner[events[i] as usize] as usize] = i as u32 + 1;
    }
    let total: u64 = last
        .iter()
        .enumerate()
        .map(|(id, &position)| (id as u64 + 1) * u64::from(position))
        .sum();
    println!("{total}");
    ExitCode::SUCCESS
}
